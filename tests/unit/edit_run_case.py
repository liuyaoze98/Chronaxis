"""CAN-TOOLS-04：波形、相加相乘与分析配置的随机对照共用的办法——在一批帧上整批、分批交错、逐帧套用改写，随机造改写，逐帧的参考做法。

2026-12-22 | [school] liuyaoze。由test_edit_wave、test_edit_apply移出，供它们与test_analysis_edit_values共用。
参考做法都照方案第十五节的式子写，不调用被测代码（取值表的见edit_points_reference）。
数据: test_frame_edit_points里的合成DBC（每个报文一个信号S），两个通道用同一份；帧都是8个字节。
"""

from fractions import Fraction
import json
import math
from pathlib import Path
import random
import struct
import tempfile
import unittest

import numpy as np

import edit_points_reference as reference
import test_frame_edit_points as tables
from edit_points_reference import Layout
from test_frame_edit_points import DBC_TEXT, ORIGIN, SECOND

from chronaxis.legacy.records import LegacyRawFrame
from chronaxis.planning.frame_signals import load_dbc_channels
from chronaxis.results.direct_frames import KIND_DATA, FrameBatch, FrameColumns
from chronaxis.results.frame_edit import FrameEditSet
from chronaxis.results.frame_edit_wave import KINDS


def noise_values(wave: dict, count: int, number: int = 1) -> list:
    """照合同的式子算噪声的前几个值。

    参数: wave (dict): 配置里的wave；count (int): 几个；number (int): 这条改写在摘要里的序号，省略seed时当种子（CAN-TOOLS-04/E3）。
    返回: 浮点数列表。异常: 无。
    """
    raws = [int(item) for item in np.random.PCG64(wave.get('seed', number)).random_raw(count if 'min' in wave else 2 * count)]
    if 'min' in wave:
        low, high = float(wave['min']), float(wave['max'])
        return [low + (high - low) * ((raw >> 11) / 2**53) for raw in raws]
    result = []
    for first, second in zip(raws[::2], raws[1::2]):
        length = math.sqrt(-2 * math.log(((first >> 11) + 1) / 2**53))
        result.append(float(wave['mean']) + float(wave['sigma']) * (length * math.cos(2 * math.pi * ((second >> 11) / 2**53))))
    return result


def exact_value(wave: dict, moment: int) -> Fraction:
    """照合同的式子用分数算pulse、saw的物理值。参数: wave (dict): 配置里的wave，数写成十进制文字；moment (int): t（纳秒）。返回: Fraction。异常: 无。"""
    part = Fraction(moment, wave['period']) + Fraction(wave['phase']) / 360
    part -= math.floor(part)
    low, high = Fraction(wave['low']), Fraction(wave['high'])
    if wave['type'] == 'pulse':
        return high if part < Fraction(wave['duty']) else low
    rise = Fraction(wave['rise'])
    return low + (high - low) * part / rise if part < rise else high - (high - low) * (part - rise) / (1 - rise)


def float_value(wave: dict, moment: int) -> 'float | None':
    """照合同的式子用math算sine、exp的物理值。参数: wave (dict): 配置里的wave；moment (int): t（纳秒）。返回: float；exp在t小于0时为None。异常: 无。"""
    time = moment / 10**9
    if wave['type'] == 'exp':
        return None if moment < 0 else float(wave['to']) + (float(wave['from']) - float(wave['to'])) * math.exp(-time / (wave['tau'] / 10**9))
    return float(wave['offset']) + float(wave['amplitude']) * math.sin(2 * math.pi * time / (wave['period'] / 10**9) + float(wave['phase']) * math.pi / 180)


def take(layout: Layout, payload: bytes) -> 'int | float':
    """按DBC的位号一位一位读出码，与edit_points_reference.put相反。参数: layout (Layout): 信号；payload (bytes): 数据字节。返回: 整数码，浮点信号为那个数。异常: 无。"""
    bits, position = 0, layout.start
    for number in range(layout.length):
        byte, place = divmod(position, 8)
        bit = payload[byte] >> place & 1
        bits |= bit << (number if layout.intel else layout.length - 1 - number)
        position = position + 1 if layout.intel else position - 1 if place else position + 15
    if layout.floating:
        return struct.unpack('<f' if layout.length == 32 else '<d', bits.to_bytes(layout.length // 8, 'little'))[0]
    return bits - (1 << layout.length) if layout.signed and bits >> (layout.length - 1) else bits


class EditRunCase(unittest.TestCase):
    """加载合成DBC，套用改写；没有测试方法，由各测试类继承。"""

    @classmethod
    def setUpClass(cls):
        """写入合成DBC并加载一次，两个通道用同一份。参数: 无。返回: None。异常: OSError、PlanValidationError。"""
        cls._directory = tempfile.TemporaryDirectory()
        root = Path(cls._directory.name)
        (root / 'points.dbc').write_text(DBC_TEXT, encoding='ascii')
        cls.dbcs = load_dbc_channels({'1': 'points.dbc', '2': 'points.dbc'}, root, '$')

    @classmethod
    def tearDownClass(cls):
        """删除临时目录。参数: 无。返回: None。异常: 无。"""
        cls._directory.cleanup()

    @staticmethod
    def batch(frame_id: int, frames: list) -> tuple:
        """把一串8字节的帧组成一批。参数: frame_id (int): 报文ID；frames (list): [(t纳秒, 通道, 数据字节), ...]。返回: (FrameBatch, 写出时刻)。异常: 无。"""
        count, stamps = len(frames), np.array([ORIGIN + moment for moment, _, _ in frames], dtype=np.int64)
        columns = FrameColumns(np.array([channel for _, channel, _ in frames], dtype=np.uint32), np.full(count, frame_id, dtype=np.uint32), np.zeros(count, dtype=np.uint8),
                               np.full(count, 8, dtype=np.uint8), np.array([list(payload) for _, _, payload in frames], dtype=np.uint8).reshape(count, 8))
        return FrameBatch(stamps, np.full(count, KIND_DATA, dtype=np.uint8), columns=columns), stamps

    def run_split(self, requests: tuple, frame_id: int, frames: list, source: 'random.Random | None' = None, spans: 'tuple | None' = None,
                  analysis: 'list | None' = None) -> tuple:
        """整批套用；给了source时随机分成几组，每组再随机分成交错的两段。

        参数: requests (tuple): 改写；frame_id (int): 报文ID；frames (list): 帧，按写出先后；source (random.Random | None): 随机数；
            spans (tuple | None): 各条改写的时间段（分析时间），None表示都不限；analysis (list | None): 各帧的分析时间，省略时与写出时刻相同。
        返回: (改后的数据列表, 各条改写的记录)。异常: ValueError为运行中越界。
        """
        edit_set, state, result = FrameEditSet(requests, spans), {}, []
        cuts = [0, len(frames)] if source is None else sorted({0, len(frames), *(source.randrange(len(frames)) for _ in range(3))})
        for begin, end in zip(cuts, cuts[1:]):
            group = frames[begin:end]
            owners = [0] * len(group) if source is None else [source.randrange(2) for _ in group]
            segments = [[index for index, owner in enumerate(owners) if owner == part] for part in (0, 1)]
            segments = [segment for segment in segments if segment]
            built = [self.batch(frame_id, [group[index] for index in segment]) for segment in segments]
            flat = [index for segment in segments for index in segment]
            order = np.argsort(np.array(flat)) if len(segments) > 1 else None
            stamps = [stamp for _, stamp in built]
            judged = stamps if analysis is None else [np.array([analysis[begin + index] for index in segment], dtype=np.int64) for segment in segments]
            edited = edit_set.apply_group([batch for batch, _ in built], judged, stamps, [None] * len(built), order, state=state, date_line_ns=ORIGIN)
            rows = [row.tobytes() for batch in edited for row in batch.columns.data]
            result += [rows[place] for place in (range(len(rows)) if order is None else order.tolist())]
        return result, [item.record() for item in edit_set.stats]

    def run_frames(self, requests: tuple, frame_id: int, frames: list, spans: 'tuple | None' = None, analysis: 'list | None' = None) -> tuple:
        """逐帧套用。参数: requests (tuple): 改写；frame_id (int): 报文ID；frames (list): 帧，按写出先后；
        spans (tuple | None)、analysis (list | None): 见run_split。返回: 同run_split。异常: ValueError为运行中越界。"""
        edit_set, state, result = FrameEditSet(requests, spans), {}, []
        for index, (moment, channel, payload) in enumerate(frames):
            stamp = ORIGIN + moment
            frame = LegacyRawFrame(stamp / 1e9, frame_id, False, False, False, channel - 1, 8, payload, False, True, False, False)
            result.append(bytes(edit_set.apply_frame(frame, channel, stamp if analysis is None else analysis[index], stamp, state=state, date_line_ns=ORIGIN).data))
        return result, [item.record() for item in edit_set.stats]

    def random_wave(self, source: random.Random, layout: reference.Layout) -> dict:
        """随机造一个波形。参数: source (random.Random): 随机数；layout (Layout): 信号。
        返回: 参数写全的wave：数为十进制文字，时长为纳秒，seed为整数。异常: 无。"""
        low, high = (-2000, 2000) if layout.allowed is None else (max(int(layout.allowed[0]), -4000), min(int(layout.allowed[1]), 4000))
        margin = max(1, (high - low) // 20) if source.random() < 0.5 else 0

        def number(code: Fraction) -> str:
            """把一个码写成物理值的十进制文字。参数: code (Fraction): 码。返回: 例如'12.5'。异常: 无。"""
            return repr(float(round(code * Fraction(layout.factor) + Fraction(layout.offset), 4)))
        first, second = (Fraction(source.randint(2 * (low - margin), 2 * (high + margin)), 2) for _ in range(2))
        span = abs(first - second) / 2
        period = source.choice((source.randint(1, 8) * SECOND // 4, source.randint(1, 5 * SECOND), 10 * SECOND))
        phase = source.choice(('0', '90', '-45', '720', repr(round(source.uniform(-400, 400), 3)), repr(round(source.uniform(0, 360), 6))))
        kind = source.choice(list(KINDS))
        if kind == 'sine':
            return dict(type=kind, offset=number((first + second) / 2), amplitude=repr(round(float(span * Fraction(layout.factor)), 4)), period=period, phase=phase)
        if kind in ('pulse', 'saw'):
            share = {'duty': source.choice(('0.5', '0.25', repr(round(source.uniform(0.01, 0.99), 3))))} if kind == 'pulse' else \
                {'rise': source.choice(('0', '1', '0.5', '0.3', repr(round(source.random(), 3))))}
            return dict(type=kind, low=number(first), high=number(second), period=period, phase=phase, **share)
        if kind == 'exp':
            return {'type': kind, 'from': number(first), 'to': number(second), 'tau': period}
        if source.random() < 0.5:
            ends = sorted((number(first), number(second)), key=float)
            return dict(type=kind, min=ends[0], max=ends[1], seed=source.randrange(10**6))
        return dict(type=kind, mean=number((first + second) / 2), sigma=repr(round(abs(float(span * Fraction(layout.factor))) / 4, 4)), seed=source.randrange(10**6))


class EditReferenceCase(EditRunCase):
    """随机造一条或几条改写，连同逐帧的参考做法；没有测试方法，由各测试类继承。"""

    def random_edit(self, source: random.Random, layout: Layout, apply: str) -> tuple:
        """随机造一条改写。

        参数: source (random.Random): 随机数；layout (Layout): 信号；apply (str): 'set'、'add'或'multiply'。
        返回: (配置, 参考用的取值来源)：('value', 物理值Fraction)、('points', [(时刻, 物理值或None), ...], 选项)或('wave', 参数写全的波形)。异常: 无。
        取值的大小: 替换时在这个信号常用的范围里（越界的一律饱和，免得点越界在检查配置时报错）；加数约正负200个码；倍数约0至2。
        """
        if apply == 'set':
            scale = Layout(layout.start, layout.length, layout.intel, layout.signed, layout.factor, layout.offset, layout.allowed or (Fraction(-2000), Fraction(2000)), layout.invalid)
        else:
            scale = Layout(0, 16, True, True, layout.factor if apply == 'add' else '0.01', '0', (-200, 200) if apply == 'add' else (0, 200))
        overflow = 'clamp' if apply == 'set' else source.choice(('error', 'clamp', 'clamp'))
        edit, kind = dict(apply=apply, overflow=overflow), source.choice(('value', 'points', 'points', 'wave', 'wave'))
        if kind == 'value':
            low, high = (max(int(scale.allowed[0]), -4000), min(int(scale.allowed[1]), 4000))
            code = Fraction(source.randint(low, high)) if apply == 'set' else Fraction(source.randint(2 * low, 2 * high), 2)
            value = code * Fraction(scale.factor) + Fraction(scale.offset)
            written = int(value) if value.denominator == 1 else float(value)
            if apply == 'set':
                del edit['overflow']
            return dict(edit, value=written), ('value', Fraction(str(written)))
        if kind == 'points':
            points, options, _, _ = tables.FrameEditPointsTests.random_case(None, source, scale, connects=('previous', 'linear', 'smooth'), repeats=source.random() < 0.3)
            options = dict(options, overflow=overflow)
            # 参考做法用整数纳秒的时刻与物理值；写进配置的period带单位。
            exact = [(int(Fraction(str(time)) * SECOND), None if value is None else Fraction(str(value))) for time, value in points]
            written = dict(options, period=f"{options['period']}ns") if 'period' in options else options
            return dict(edit, points=points, **written), ('points', exact, options)
        wave = self.random_wave(source, scale)
        times = {key: f'{value}ns' for key, value in wave.items() if key in ('period', 'tau')}
        numbers = {key: json.loads(value) for key, value in wave.items() if key not in ('type', 'period', 'tau', 'seed')}
        return dict(edit, wave=dict(wave, **times, **numbers)), ('wave', wave)

    def random_payload(self, source: random.Random, layout: Layout) -> bytes:
        """一帧随机的数据，这个信号的原码多数在允许的范围里，少数无效或越界。参数: source (random.Random): 随机数；layout (Layout): 信号。返回: 8个字节。异常: 无。"""
        payload = source.randbytes(8)
        if layout.floating:
            return reference.put(layout, payload, source.choice((0.0, round(source.uniform(-40, 40), 3), float(source.randint(-40, 40)))))
        if source.random() < 0.05:
            return payload
        if layout.invalid and source.random() < 0.15:
            return reference.put(layout, payload, source.choice(layout.invalid))
        low, high = max(layout.allowed[0], -5000), min(layout.allowed[1], 5000)
        return reference.put(layout, payload, source.randint(low, high))

    def expected(self, layout: Layout, chain: list, frames: list, times: 'Callable | None' = None) -> 'tuple | None':
        """参考做法：逐帧、逐条照合同算。

        参数: layout (Layout): 信号；chain (list): [(配置, 取值来源), ...]；frames (list): [(t纳秒, 通道, 数据字节), ...]，按写出先后；
            times (Callable | None): times(第几条, 第几帧)给出这条改写在这一帧上的t（纳秒），没有命中时为None；省略时每帧都命中，t取frames里的。
        返回: (各帧最后的数据, 各条的计数, 码离半格不到10⁻⁶、结果可以差1的帧的下标)；有帧越界而overflow是error时为None。异常: 无。
        """
        noises = [iter(noise_values(source[1], len(frames))) if source[0] == 'wave' and source[1]['type'] == 'noise' else None for _, source in chain]
        counts = [dict(changed=0, unchanged=0, original_invalid=0, original_out_of_range=0, clamped=0, overridden=0, skipped=0, missed=0) for _ in chain]
        result, loose = [], set()
        for place, (moment, _, payload) in enumerate(frames):
            written = []
            for index, (edit, source) in enumerate(chain):
                when = moment if times is None else times(index, place)
                if when is None:
                    counts[index]['missed'] += 1
                    continue
                value, own, rough = self.value(source, when, noises[index])
                if value is None:
                    counts[index]['skipped'] += 1
                    continue
                before = take(layout, payload)
                if edit['apply'] == 'set':
                    exact = (value - Fraction(layout.offset)) / Fraction(layout.factor)
                else:
                    own = False
                    if before in layout.invalid:
                        counts[index]['original_invalid'] += 1
                        continue
                    if layout.allowed is not None and not layout.allowed[0] <= before <= layout.allowed[1]:
                        counts[index]['original_out_of_range'] += 1
                        continue
                    physical = Fraction(before) * Fraction(layout.factor) + Fraction(layout.offset)
                    physical = physical + value if edit['apply'] == 'add' else physical * value
                    exact = (physical - Fraction(layout.offset)) / Fraction(layout.factor)
                try:
                    code, cut = reference.settle(layout, exact, own, edit.get('overflow', 'error'))
                except ArithmeticError:
                    return None
                if rough and not layout.floating and abs(abs(exact - math.floor(exact)) - Fraction(1, 2)) < Fraction(1, 10**6):
                    loose.add(place)
                new = reference.put(layout, payload, code)
                counts[index]['clamped'] += cut
                counts[index]['changed' if new != payload else 'unchanged'] += 1
                payload = new
                if edit['apply'] == 'set':
                    for earlier in written:
                        counts[earlier]['overridden'] += 1
                    written = []
                written.append(index)
            result.append(payload)
        return result, counts, loose

    @staticmethod
    def value(source: tuple, moment: int, noise: 'Iterator | None') -> tuple:
        """一条改写在一帧上取到的物理值。参数: source (tuple): 见random_edit；moment (int): t（纳秒）；noise (Iterator | None): 噪声的各个值，按帧的先后。
        返回: (物理值Fraction，不改时为None; 是不是取值表里点本身的值; 是不是浮点算出来的)。异常: 无。"""
        if source[0] == 'value':
            return source[1], True, False
        if source[0] == 'points':
            state, value, own, _ = reference.pick_repeated(source[1], source[2], moment)
            return (value if state == 'value' else None), own, False
        wave = source[1]
        if wave['type'] in ('pulse', 'saw'):
            return exact_value(wave, moment), False, False
        value = next(noise) if noise is not None else float_value(wave, moment)
        return None if value is None else Fraction(value), False, True

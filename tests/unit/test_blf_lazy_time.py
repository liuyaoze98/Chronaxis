"""PERF-READ-01/A：BLF按需读取只精确换算需要的时间，结果与逐帧精确换算完全相同。

用一份按原算法逐帧精确换算的参考实现，与新读取器在同一串报文上逐项对照：交付记录
（序号、纳秒、量化标志）、每次交付后及读完时的首末时间与顺序比较点，以及时间回退、
越界和非有限时间的报错类型与文字。报文串覆盖递增、舍入成同一纳秒的微小浮点回退、
真实回退（目标帧与非目标帧）、跨文件比较点、负数与零、接近int64界限的时间和平移。
"""

from decimal import Decimal
import random
import unittest
from pathlib import Path

import can

from workspace_fixtures import TemporaryDirectory
from chronaxis.execution.can_batch_reader import _float_seconds_ns
from chronaxis.results.budget import ResourceBudget
from chronaxis.sources.blf import BLFRead, BLFSpec
from chronaxis.sources.file_boundaries import boundary_message
from chronaxis.sources.raw_can import CANTextError
from chronaxis.timebase.conversion import checked_add_ns

TARGET, OTHER, CHANNEL = 428, 512, 0


def message(seconds, identifier=OTHER, channel=CHANNEL):
    """构造一条经典CAN报文。

    参数:
        seconds (float): 原始时间秒。
        identifier (int): 报文ID，TARGET为目标帧。
        channel (int): 读取库的零起通道号。
    返回: can.Message。异常: 无。
    """
    return can.Message(timestamp=seconds, arbitration_id=identifier, is_extended_id=False,
                       channel=channel, data=b'\x01\x02\x03\x04\x05\x06\x07\x08')


def reference(path, messages, *, shift, time_check_all, previous_order_ns, anchor):
    """按改动前的逐帧精确换算算法读取同一串报文。

    参数:
        path (Path): 报错文字使用的文件路径。
        messages (list[can.Message]): 报文串。
        shift (int): 分析平移纳秒。
        time_check_all (bool): 是否检查全部帧的顺序。
        previous_order_ns (int | None): 前文件延续的顺序比较点。
        anchor (int | None): 文件日期参照纳秒，报错文字使用。
    返回: (交付列表, 读完时的事实, 报错或None)。交付列表每项为(序号, 纳秒, 量化标志, 交付后的事实)。
    异常: 无；读取中的错误作为返回值第三项。
    """
    first = last = first_order = None
    last_order = previous_order_ns
    delivered = []

    def facts():
        """返回当前(首, 末, 首次顺序点, 最近顺序点)。参数: 无。返回: tuple。异常: 无。"""
        return first, last, first_order, last_order
    try:
        for sequence, item in enumerate(messages):
            selected = item.channel == CHANNEL and item.arbitration_id == TARGET
            raw_ns, quantized = _float_seconds_ns(item.timestamp)
            mapped = checked_add_ns(raw_ns, shift)
            first = mapped if first is None else min(first, mapped)
            last = mapped if last is None else max(last, mapped)
            if time_check_all or selected:
                if last_order is not None and mapped < last_order:
                    if first_order is None:
                        text = boundary_message(Decimal(f'{last_order}e-9'), Decimal(f'{mapped}e-9'), relative=False,
                                                name=path.name, current_anchor=anchor, first_anchor=anchor,
                                                current_fraction=anchor is not None and anchor % 10**9 != 0)
                    else:
                        text = f'Time goes backwards at record {sequence}'
                    raise CANTextError(path, None, text)
                if first_order is None:
                    first_order = mapped
                last_order = mapped
            if selected:
                delivered.append((sequence, mapped, quantized, facts()))
    except Exception as error:
        return delivered, facts(), error
    return delivered, facts(), None


class LazyTimeTests(unittest.TestCase):
    """新读取器与逐帧精确换算在各种时间序列上交付相同记录、事实和报错。"""

    def compare(self, messages, *, offset=0, time_check_all=True, previous_order_ns=None):
        """在同一串报文上运行新读取器与参考实现并逐项比较。

        参数:
            messages (list[can.Message]): 报文串。
            offset (int): BLFSpec的分析平移纳秒。
            time_check_all (bool): 是否检查全部帧的顺序。
            previous_order_ns (int | None): 前文件延续的顺序比较点。
        返回: None。异常: 任一项不同时断言失败。
        """
        with TemporaryDirectory(prefix='blf-lazy-') as area:
            path = Path(area) / 'one.blf'
            with can.BLFWriter(path) as writer:
                writer.on_message_received(message(1.0))
            reader = BLFRead(BLFSpec(path, offset_ns=offset), ResourceBudget(), projection_only=True,
                             emit_frame_ids={TARGET}, channel=CHANNEL, time_scope='source',
                             time_check_all=time_check_all, previous_order_ns=previous_order_ns)
            # 换上本用例的报文串；文件头、平移与日期参照仍来自真实文件。
            # 先关掉原读取库迭代器；生成器有close，读取器关闭时可照常收尾。
            reader._iterator.close()
            reader._iterator = (item for item in messages)
            expected, expected_facts, expected_error = reference(
                path, messages, shift=reader.time_shift_ns, time_check_all=time_check_all,
                previous_order_ns=previous_order_ns, anchor=reader.anchor_ns)
            actual, error = [], None
            try:
                for record in reader:
                    actual.append((record.sequence, record.time_ns, record.time_quantized,
                                   (reader.first_ns, reader.last_ns, reader.first_order_ns, reader.last_order_ns)))
            except Exception as caught:
                error = caught
            facts = (reader.first_ns, reader.last_ns, reader.first_order_ns, reader.last_order_ns)
            reader.close()
            self.assertEqual(actual, expected)
            self.assertEqual(facts, expected_facts)
            self.assertEqual((type(error), str(error)), (type(expected_error), str(expected_error)))

    def test_fixed_cases(self):
        """手工构造的边界序列：同纳秒的浮点回退、真实回退、零与负数、界限附近、非有限。"""
        base = 1783051146.0123456
        tiny = base - 2e-7  # 与base相差不到1纳秒的一半以内时会舍入成同一纳秒。
        cases = [
            [],
            [message(base), message(base + 0.01)],
            [message(base, TARGET), message(base + 0.01), message(base + 0.02, TARGET)],
            [message(base), message(base + 1e-10), message(base, TARGET)],
            [message(base + 1e-6), message(base + 1e-6 - 1e-16), message(base + 2e-6, TARGET)],
            [message(base), message(tiny), message(base + 0.1, TARGET)],
            [message(base, TARGET), message(base - 0.5), message(base + 0.1, TARGET)],
            [message(base), message(base + 1), message(base + 0.5, TARGET)],
            [message(-1.5), message(-0.0), message(0.0, TARGET), message(5e-324), message(1e-9, TARGET)],
            [message(9.2e9), message(9.3e9, TARGET)],
            [message(1.0), message(float('nan'))],
            [message(1.0), message(float('inf'), TARGET)],
            [message(base, TARGET, channel=1), message(base - 1, TARGET, channel=1), message(base, TARGET)],
        ]
        for messages in cases:
            for time_check_all in (True, False):
                with self.subTest(case=[m.timestamp for m in messages], all=time_check_all):
                    self.compare(messages, time_check_all=time_check_all)

    def test_previous_file_and_offsets(self):
        """前文件比较点和平移：首帧回退给出文件交界报错，大平移逼近int64界限。"""
        base = 1000.0
        messages = [message(base), message(base + 0.001, TARGET), message(base + 0.002)]
        for previous in (None, int(base * 1e9) - 5, int(base * 1e9) + 5, int(base * 1e9)):
            for offset in (0, 7, -10**18, 9 * 10**18, -9 * 10**18):
                with self.subTest(previous=previous, offset=offset):
                    self.compare(messages, offset=offset, previous_order_ns=previous)

    def test_random_sequences(self):
        """随机序列：大多递增，夹带不同幅度的回退，目标帧位置随机。"""
        generator = random.Random(20261207)
        for case in range(300):
            seconds = generator.choice((1783051146.0, 0.0, 12.5, 4.0e9))
            messages = []
            for _ in range(generator.randint(1, 40)):
                step = generator.choice((0.0, 1e-10, 1e-9, 1e-6, 0.01, 1.0))
                if generator.random() < 0.08:
                    step = -generator.choice((1e-13, 1e-10, 4e-10, 1e-9, 1e-3))
                seconds += step
                identifier = TARGET if generator.random() < 0.2 else OTHER
                messages.append(message(seconds, identifier, CHANNEL if generator.random() < 0.95 else 1))
            with self.subTest(case=case):
                self.compare(messages, time_check_all=generator.random() < 0.8,
                             previous_order_ns=None if generator.random() < 0.7 else int(messages[0].timestamp * 1e9))


if __name__ == '__main__':
    unittest.main()

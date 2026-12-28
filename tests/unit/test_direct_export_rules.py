"""直接导出与原有导出的逐项对照：写出时间规则、范围与报错（FIX-EXPORT-01/D3）。

输入: 测试内构造的小ASC（手写行，带日期与不带日期）与小BLF（python-can写出，带日期与抹掉日期）。
做法: 同一批文件、同一写出规格、同一范围，分别走两条路径——
    原有路径: 原读取器逐帧读出记录（多文件按运行流程同样的次序接好），交export_can_frames；整会话范围按RecordExports.session()的算法确定。
    直接路径: export_frames_directly。
对照: 都成功时，清单逐字段相同（已知不同的字段单列核对）、实际范围相同、输出内容相同；都失败时，异常类型与文字相同。
输出内容: 目标BLF以及跨格式的ASC，整个文件逐字节相同（各帧时间取0.25秒的整数倍，读取库的浮点换算没有尾数）；
    ASC到ASC直接路径保留原行、原有路径按手册格式重写，两者逐行的时间文字相同、由原读取器读回的帧相同，文件头与结尾相同。
已知不同的清单字段: time_precision（目标BLF时直接路径为integer_ns，原有路径为legacy_float_seconds）；
    format_limited_frames（同格式时直接路径整个保留原行原对象，记0）；files里的字节数（ASC到ASC行内空白不同）。
本模块不重复验证读取器与内核，只验证两条路径对同样输入给出同样结果。
"""

from pathlib import Path
from tempfile import TemporaryDirectory
import json
import unittest

from chronaxis.core.models import Interval
from chronaxis.results.budget import ResourceBudget
from chronaxis.results.direct_frame_export import DirectRange, export_frames_directly
from chronaxis.results.direct_frames import DirectExportUnsupported
from chronaxis.results.frame_exports import FrameExportSpec, export_can_frames
from chronaxis.sources.asc import ASCRead, ASCSpec
from chronaxis.sources.blf import BLFRead, BLFSpec

SECOND = 10**9
BLF_START = 1700000100.25  # BLF文件头的开始时刻（秒）；文件头精确到毫秒。
ALL = ('session', None)  # 整会话、未限定分析范围。


class DirectExportRuleTests(unittest.TestCase):
    """两条路径在各种写出时间规则、范围与错误情形下结果一致。"""

    def setUp(self):
        """建立临时目录与资源账本。参数: 无。返回: None。异常: 缺可选CAN依赖时跳过。"""
        try:
            import can
        except ModuleNotFoundError as error:
            self.skipTest('缺可选CAN依赖: ' + error.name)
        self.can = can
        self.temporary = TemporaryDirectory(prefix='direct-rules-')
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.budget = ResourceBudget()
        self.serial = 0

    # ---- 输入 ----

    def rows(self, tag, *, start=0.0, count=6, step=0.5):
        """生成一组ASC数据行。参数: tag写进ID，区分不同文件的帧；start为第一行的时间（秒）；count为行数；step为间隔（秒）。
        返回: 行文字列表。异常: 无。六行一轮：三行经典数据帧、一行带DLC的远程帧、一行扩展帧发送、一行错误帧。"""
        lines = []
        for index in range(count):
            time, kind = f'{start + index * step:11.6f}', index % 6
            if kind == 3:
                lines.append(f'{time} 1  {0x100 + tag:X}             Rx   r 2')
            elif kind == 4:
                lines.append(f'{time} 2  18FF00{tag:02X}x       Tx   d 8 01 02 03 04 05 06 07 08')
            elif kind == 5:
                lines.append(f'{time} 1  ErrorFrame')
            else:
                size = index % 4
                data = ''.join(f' {(tag + offset) % 256:02X}' for offset in range(size))
                lines.append(f'{time} 1  {0x200 + tag:X}             Rx   d {size}{data}  Length = 100 BitCount = 50 ID = {0x200 + tag}')
        return lines

    def asc(self, name, lines, *, clock=None, **options):
        """写一份ASC。参数: name为文件名；lines为数据行；clock为日期行里的时刻文字（如'03:59:06.250'），None表示不带日期；
        options传给ASCSpec。返回: ASCSpec。异常: I/O错误。"""
        head = ['base hex  timestamps absolute', 'internal events logged']
        if clock is not None:
            head = [f'date Fri Jul 3 {clock} am 2026'] + head + [f'Begin Triggerblock Fri Jul 3 {clock} am 2026']
        path = self.root / name
        path.write_bytes('\r\n'.join(head + lines + (['End TriggerBlock'] if clock is not None else [])).encode('ascii') + b'\r\n')
        return ASCSpec(path, **options)

    def blf(self, name, tag, *, start=BLF_START, first=0.0, dated=True, count=6, special=True, **options):
        """用python-can写一个BLF。参数: name为文件名；tag写进ID；start为文件头开始时刻（秒）；first为第一帧距它的秒数；
        dated为False时把文件头里的日期抹成0（没有日期的BLF）；count为帧数，间隔0.5秒；special为True时夹入带DLC的远程帧、
        错误帧与CAN FD帧；options传给BLFSpec。返回: BLFSpec。异常: 写文件错误。"""
        can, path = self.can, self.root / name
        with can.BLFWriter(str(path)) as writer:
            # 第一条报文决定文件头的开始时刻；first不为0时先写一帧占位再在下面抹掉不现实，这里直接让各帧从start+first起。
            for index in range(count):
                time, kind = start + first + index * 0.5, index % 6
                if special and kind == 3:
                    message = can.Message(timestamp=time, arbitration_id=0x100 + tag, is_extended_id=False, is_remote_frame=True,
                                          dlc=tag % 9)
                elif special and kind == 4:
                    message = can.Message(timestamp=time, is_error_frame=True, channel=1, is_extended_id=False)
                elif special and kind == 5:
                    message = can.Message(timestamp=time, arbitration_id=0x400 + tag, is_extended_id=False, is_fd=True, dlc=12,
                                          data=bytes(range(12)), channel=2, bitrate_switch=True)
                else:
                    message = can.Message(timestamp=time, arbitration_id=0x18FF0000 + tag, is_extended_id=True, dlc=index % 9,
                                          data=bytes((tag + offset) % 256 for offset in range(index % 9)), channel=index % 3,
                                          is_rx=index % 2 == 0)
                writer.on_message_received(message)
        if not dated:
            # 文件头第40字节起的两个16字节时间（开始、结束）清零：读取库据此认为没有日期。
            data = bytearray(path.read_bytes())
            data[40:72] = bytes(32)
            path.write_bytes(bytes(data))
        return BLFSpec(path, **options)

    # ---- 两条路径 ----

    def place(self, kind):
        """给出一个尚不存在的导出目录。参数: kind为'old'或'new'。返回: Path。异常: 无。"""
        self.serial += 1
        return self.root / 'out' / f'{kind}-{self.serial:04d}'

    def records(self, files, merge):
        """用原读取器逐帧读出各文件并接成一个序列。参数: files为文件声明序列；merge为'time_order'或'concatenate'。
        返回: 记录列表。异常: 读取器的异常。time_order按（分析时间、文件先后、文件内先后）排，concatenate按文件先后。"""
        found = []
        for number, spec in enumerate(files):
            reader = (ASCRead(spec, self.budget, retain_original=False, retain_source_time=True) if type(spec) is ASCSpec
                      else BLFRead(spec, self.budget, retain_original=True, retain_source_time=True))
            found += [((record.time_ns if merge == 'time_order' else 0, number, position), record)
                      for position, record in enumerate(reader)]
        found.sort(key=self.first_item)
        return [item[1] for item in found]

    @staticmethod
    def first_item(pair):
        """取二元组的第一项作排序键。参数: pair为(键, 记录)。返回: 键。异常: 无。"""
        return pair[0]

    @staticmethod
    def feed(records):
        """把记录列表包成可关闭的流。参数: records为列表。返回: 生成器。异常: 无。"""
        yield from records

    def session_range(self, records, domain):
        """按RecordExports.session()的算法确定整会话导出的范围。

        参数: records为全部记录；domain为显式分析范围，None表示未限定（运行流程此时把范围取为观测到的首末，没有观测时为(0, 0)）。
        返回: (实际范围或None, 交给导出的范围, 是否包含终点)。异常: 无。
        """
        times = [record.time_ns for record in records]
        explicit = domain is not None
        if domain is None:
            domain = Interval(min(times), max(times)) if times else Interval(0, 0)
        actual, include_end = None, False
        if times:
            start, end = max(domain.start_ns, min(times)), min(domain.end_ns, max(times))
            if start <= end:
                actual = Interval(start, end)
            include_end = actual is not None and (not explicit or max(times) < domain.end_ns)
        return actual, actual or Interval(domain.start_ns, domain.start_ns), include_end

    def existing(self, files, merge, spec, selection):
        """走原有路径。参数: files、merge为来源；spec为写出规格；selection为('session', 范围或None)或('window', 范围)。
        返回: ('ok', 目录, 实际范围)或('error', 异常类型, 文字)。异常: 无（导出的异常收进返回值）。"""
        records = self.records(files, merge)
        if selection[0] == 'window':
            actual, interval, include_end = selection[1], selection[1], False
        else:
            actual, interval, include_end = self.session_range(records, selection[1])
        place, collected = self.place('old'), []
        try:
            export_can_frames(self.feed(records), spec, interval, place, self.budget, source='can', device_label='school',
                              compact=True, integrity=False, file_consumer=collected.extend, include_end=include_end)
        except (ValueError, TypeError, OverflowError) as error:
            return 'error', type(error), str(error)
        return 'ok', place, actual

    def direct(self, files, merge, spec, selection):
        """走直接路径。参数: 同existing。返回: ('ok', 目录, 实际范围)、('error', 异常类型, 文字)或('unsupported',)。
        异常: 无（导出的异常收进返回值）。失败时不应留下输出目录。"""
        place = self.place('new')
        if selection[0] == 'window':
            item = DirectRange.window(selection[1], place)
        else:
            item = DirectRange.whole_session(selection[1] or Interval(0, 0), selection[1] is not None, place)
        try:
            results, _ = export_frames_directly(files, merge, spec, [item], self.budget, source='can', device_label='school')
        except DirectExportUnsupported:
            outcome = ('unsupported',)
        except (ValueError, TypeError, OverflowError) as error:
            outcome = ('error', type(error), str(error))
        else:
            return 'ok', place, results[0].actual
        # 直接路径失败不留输出目录与暂存目录（原有路径失败时保留的暂存目录以.old-开头，不在此列）。
        self.assertFalse(place.exists())
        self.assertEqual([item.name for item in place.parent.iterdir() if item.name.startswith('.new-')] if place.parent.exists() else [], [])
        return outcome

    def frames(self, path):
        """由原读取器读回一份ASC导出。参数: path为frames.asc。返回: [(行时间纳秒, 原帧, DLC码)]。异常: 读取器的异常。"""
        return [(record.time_ns, record.frame, record.dlc_code)
                for record in ASCRead(ASCSpec(path), self.budget, retain_original=False, retain_source_time=True)]

    def compare(self, files, merge, options, selection, *, formats=('asc', 'blf'), expect='ok', text=None):
        """同一输入走两条路径并对照。

        参数: files、merge为来源；options为FrameExportSpec除format外的参数；selection为范围；formats为要对照的目标格式；
            expect为'ok'（都成功且结果相同）、'error'（都失败且异常类型与文字相同）或'fallback'（直接路径不处理、交回原有路径）；
            text为期望出现在报错文字里的片段。
        返回: 各格式下原有路径的结果列表。异常: 断言失败。
        """
        outcomes = []
        for target in formats:
            spec = FrameExportSpec(target, **options, split=False, name='frames')
            old = self.existing(files, merge, spec, selection)
            new = self.direct(files, merge, spec, selection)
            label = (target, merge, options, selection)
            outcomes.append(old)
            if expect == 'fallback':
                self.assertEqual(new, ('unsupported',), label)
                continue
            self.assertEqual(old[0], expect, (label, old))
            if expect == 'error':
                self.assertEqual(new, old, label)
                if text is not None:
                    self.assertIn(text, old[2])
                continue
            self.assertEqual(new[0], 'ok', (label, new))
            self.assertEqual(new[2], old[2], label)
            same = [(type(item) is ASCSpec) == (target == 'asc') for item in files]
            self.compare_outputs(old[1], new[1], target, any(same), all(same), label)
        self.assertEqual(self.budget.ram_bytes, 0)
        return outcomes

    def compare_outputs(self, old, new, target, kept_any, kept_all, label):
        """对照两份成功的导出。参数: old、new为两条路径的导出目录；target为目标格式；kept_any为来源里是否有与目标同格式的文件
        （这些文件的行或对象原样保留）；kept_all为是否全部同格式；label为断言失败时显示的情形。返回: None。异常: 断言失败。"""
        first = json.loads((old / 'manifest.json').read_text(encoding='utf-8'))
        second = json.loads((new / 'manifest.json').read_text(encoding='utf-8'))
        different = {'files'} | ({'time_precision'} if target == 'blf' else set()) | ({'format_limited_frames'} if kept_any else set())
        self.assertEqual({key: value for key, value in second.items() if key not in different},
                         {key: value for key, value in first.items() if key not in different}, label)
        self.assertEqual(second['time_precision'], 'integer_ns' if target == 'blf' else 'integer_ns_text')
        self.assertEqual([item['name'] for item in second['files']], [item['name'] for item in first['files']])
        if kept_all:
            self.assertEqual(second['format_limited_frames'], 0)
        self.assertLessEqual(second['format_limited_frames'], first['format_limited_frames'])
        name = 'frames.' + target
        self.assertEqual(second['files'][0]['bytes'], (new / name).stat().st_size)
        if target == 'blf' or not kept_any:
            # 目标BLF：对象与文件头由两条路径各自生成，整个文件逐字节相同。跨格式的ASC：各行由同一种行写法生成。
            self.assertEqual((new / name).read_bytes(), (old / name).read_bytes(), label)
            return
        # 来源里有ASC、目标也是ASC：这些文件的原行被保留。文件头与结尾相同，各行时间文字相同，读回的帧相同。
        before, after = (old / name).read_bytes().split(b'\r\n'), (new / name).read_bytes().split(b'\r\n')
        self.assertEqual(len(after), len(before), label)
        for one, two in zip(before, after):
            # 程序写出的错误帧行与CAN FD行时间右对齐、行首有空格（BUG-ASC-005、BUG-ASC-007），所以去掉行首空格再认是不是报文行。
            if one.lstrip()[:1].isdigit():
                self.assertEqual(two.split()[0], one.split()[0], label)
            else:
                self.assertEqual(two, one, label)
        self.assertEqual(self.frames(new / name), self.frames(old / name), label)

    # ---- 来源 ----

    def dated_asc(self):
        """两份带日期的ASC，第二份的日期晚10秒并接在第一份之后。参数: 无。返回: 声明元组。异常: I/O错误。"""
        return (self.asc('d1.asc', self.rows(1), clock='03:59:06.250'),
                self.asc('d2.asc', self.rows(2), clock='03:59:16.250', offset_ns=10 * SECOND, file_offset_ns=10 * SECOND))

    def plain_asc(self, *, start=0.0):
        """两份不带日期的ASC，第二份用逐文件偏移接在10秒之后。参数: start为各行时间的起点（秒）。返回: 声明元组。异常: I/O错误。"""
        return (self.asc('u1.asc', self.rows(3, start=start)),
                self.asc('u2.asc', self.rows(4, start=start), offset_ns=10 * SECOND, file_offset_ns=10 * SECOND))

    def dated_blf(self, **options):
        """两份带日期的BLF，第二份晚10秒。参数: options传给BLFSpec。返回: 声明元组。异常: 写文件错误。"""
        return self.blf('b1.blf', 1, **options), self.blf('b2.blf', 2, start=BLF_START + 10, **options)

    def plain_blf(self):
        """两份抹掉日期的BLF，第二份用逐文件偏移接在10秒之后。参数: 无。返回: 声明元组。异常: 写文件错误。"""
        return (self.blf('n1.blf', 3, dated=False),
                self.blf('n2.blf', 4, dated=False, offset_ns=10 * SECOND, file_offset_ns=10 * SECOND))

    # ---- 情形 ----

    def test_recorded_clock_and_overall_shift(self):
        """来源带日期：默认按记录时钟写出；output_offset整体平移（含负值、跨日）；两种文件合并方式结果一致。
        参数: 无。返回: None。异常: 断言失败。"""
        for files in (self.dated_asc(), self.dated_blf()):
            for merge in ('time_order', 'concatenate'):
                self.compare(files, merge, {}, ALL)
            self.compare(files, 'time_order', {'output_offset_ns': 1500000000}, ALL)
            self.compare(files, 'time_order', {'output_offset_ns': -86400 * SECOND - 250000000}, ALL)
            self.compare(files, 'time_order', {'source_time_reference': 'epoch'}, ALL)

    def test_elapsed_and_capture_date(self):
        """经过秒数与采集日期：带日期来源选relative去掉日期；不带日期来源默认写经过秒数，填capture_date后带日期。
        参数: 无。返回: None。异常: 断言失败。

        BLF文件头必须有日期：不带日期又没有capture_date时两条路径报同样的错；relative不带capture_date的BLF规格本身不合法，不在此列。
        """
        for files in (self.dated_asc(), self.dated_blf()):
            self.compare(files, 'time_order', {'source_time_reference': 'relative'}, ALL, formats=('asc',))
            self.compare(files, 'time_order', {'source_time_reference': 'relative', 'capture_date': '2026-03-04'}, ALL)
            self.compare(files, 'time_order', {'source_time_reference': 'relative', 'capture_date': '2026-03-04',
                                               'output_offset_ns': 750000000}, ALL)
            self.compare(files, 'time_order', {'capture_date': '2026-03-04'}, ALL, expect='error', text='capture_date cannot be written')
        for files in (self.plain_asc(), self.plain_blf()):
            for merge in ('time_order', 'concatenate'):
                self.compare(files, merge, {}, ALL, formats=('asc',))
            self.compare(files, 'time_order', {}, ALL, formats=('blf',), expect='error', text='BLF export needs capture_date')
            self.compare(files, 'time_order', {'capture_date': '2026-03-04'}, ALL)
            self.compare(files, 'time_order', {'capture_date': '2026-03-04', 'timezone_offset_minutes': 480,
                                               'output_offset_ns': 250000000}, ALL)
            self.compare(files, 'time_order', {'output_offset_ns': 5 * SECOND}, ALL, formats=('asc',))

    def test_time_zone_start_and_calendar_line_times(self):
        """时区换算、逐文件start、行时间本身是日历时间。参数: 无。返回: None。异常: 断言失败。

        来源按absolute读取（声明时区东八区）时，写出可以换到另一个时区；逐文件start替代或补上文件日期；
        不带日期但行时间是自1970年起秒数的ASC，选epoch后按记录时钟写出。
        """
        zoned = (self.asc('z1.asc', self.rows(5), clock='03:59:06.250', time_reference='epoch', timezone_offset_minutes=480),
                 self.asc('z2.asc', self.rows(6), clock='03:59:16.250', time_reference='epoch', timezone_offset_minutes=480))
        for files in (zoned, self.dated_blf(timezone_offset_minutes=480)):
            self.compare(files, 'time_order', {'source_timezone_offset_minutes': 480}, ALL)
            self.compare(files, 'time_order', {'source_timezone_offset_minutes': 480, 'timezone_offset_minutes': 0}, ALL)
            self.compare(files, 'concatenate', {'source_timezone_offset_minutes': 480, 'timezone_offset_minutes': 540,
                                                'output_offset_ns': SECOND}, ALL)
        begin = 1767225600 * SECOND + 500000000
        started = (self.asc('s1.asc', self.rows(7), start_ns=begin),
                   self.asc('s2.asc', self.rows(8), clock='03:59:16.250', start_ns=begin + 10 * SECOND, offset_ns=10 * SECOND,
                            file_offset_ns=10 * SECOND))
        self.compare(started, 'time_order', {}, ALL)
        self.compare(started, 'concatenate', {'output_offset_ns': -SECOND}, ALL)
        self.compare((self.blf('t1.blf', 9, dated=False, start_ns=begin),
                      self.blf('t2.blf', 10, start_ns=begin + 10 * SECOND, offset_ns=10 * SECOND, file_offset_ns=10 * SECOND)),
                     'time_order', {}, ALL)
        calendar = self.plain_asc(start=1700000000.0)
        self.compare(calendar, 'time_order', {'source_time_reference': 'epoch'}, ALL)
        self.compare(calendar, 'time_order', {'source_time_reference': 'epoch', 'output_offset_ns': 3600 * SECOND}, ALL)

    def test_mixed_dated_and_undated_files(self):
        """带日期与不带日期的文件混在一个来源里：默认拒绝，报同样的说明；epoch下按各自的时钟写出，倒退时同样拒绝。
        参数: 无。返回: None。异常: 断言失败。"""
        dated = self.asc('m1.asc', self.rows(1), clock='03:59:06.250')
        plain = self.asc('m2.asc', self.rows(2), offset_ns=20 * SECOND, file_offset_ns=20 * SECOND)
        self.compare((dated, plain), 'time_order', {}, ALL, expect='error', text='Some source files have a date and some do not')
        self.compare((dated, plain), 'time_order', {'source_time_reference': 'relative'}, ALL, formats=('asc',), expect='error',
                     text='Some source files have a date and some do not')
        # epoch：带日期的文件写出时刻在2026年，不带日期的在1970年之后几十秒，后者排在后面，写出时间倒退。
        self.compare((dated, plain), 'time_order', {'source_time_reference': 'epoch'}, ALL, expect='error', text='Output time goes backwards')
        # 不带日期的文件行时间是日历时间并排在前面：写出时间不减，两种文件一起写出。
        early = self.asc('m3.asc', self.rows(3, start=1700000000.0), offset_ns=-1700000100 * SECOND, file_offset_ns=0)
        self.compare((early, dated), 'time_order', {'source_time_reference': 'epoch'}, ALL)

    def test_write_time_errors(self):
        """写出时间规则的各条报错，两条路径文字相同。参数: 无。返回: None。异常: 断言失败。"""
        plain = self.plain_asc()
        # 不带日期、写经过秒数，整体平移为负：行时间为负。
        self.compare(plain, 'time_order', {'output_offset_ns': -SECOND}, ALL, formats=('asc',), expect='error', text='Output time is earlier than the ASC date line')
        # BLF文件头不能早于1990年。
        self.compare(plain, 'time_order', {'capture_date': '1980-05-06'}, ALL, formats=('blf',), expect='error', text='before 1990')
        self.compare(plain, 'time_order', {'capture_date': '1980-05-06'}, ALL, formats=('asc',))
        self.compare(plain, 'time_order', {'source_time_reference': 'epoch'}, ALL, formats=('blf',), expect='error', text='before 1990')
        # 第二份文件分析时间接在后面，但导出时钟没有逐文件偏移：写出时间从头再来。
        restart = (self.asc('r1.asc', self.rows(1)), self.asc('r2.asc', self.rows(2), offset_ns=10 * SECOND))
        self.compare(restart, 'time_order', {'capture_date': '2026-03-04'}, ALL, expect='error', text='Output time goes backwards')
        self.compare(restart, 'concatenate', {}, ALL, formats=('asc',), expect='error', text='Output time goes backwards')
        # 两份带日期的BLF，第二份文件头更早却用逐文件偏移排到后面。
        back = (self.blf('k1.blf', 1), self.blf('k2.blf', 2, start=BLF_START - 60, offset_ns=120 * SECOND, file_offset_ns=120 * SECOND))
        self.compare(back, 'time_order', {}, ALL, expect='error', text='Output time goes backwards')
        # 写出日期超出范围：整体平移加到记录时钟上越界。
        self.compare(self.dated_blf(), 'time_order', {'output_offset_ns': 2**63 - 1}, ALL, expect='error')

    def test_frames_one_format_cannot_hold(self):
        """目标格式装不下的帧：通道超出BLF范围、远程帧没有DLC时，直接路径报与原有路径相同的错；写ASC不受影响。
        参数: 无。返回: None。异常: 断言失败。"""
        wide = (self.asc('c1.asc', ['   0.500000 65536  123             Rx   d 1 AA'], clock='03:59:06.250'),)
        self.compare(wide, 'time_order', {}, ALL, formats=('blf',), expect='error', text='BLF needs an explicit integer channel from 0 to 65534')
        self.compare(wide, 'time_order', {}, ALL, formats=('asc',))
        bare = (self.asc('c2.asc', ['   0.500000 1  123             Rx   r', '   1.000000 1  124             Rx   d 0'], clock='03:59:06.250'),)
        self.compare(bare, 'time_order', {}, ALL, formats=('blf',), expect='error', text='A remote frame has no DLC')
        self.compare(bare, 'time_order', {}, ALL, formats=('asc',))
        # BLF里标准帧ID超出11位的对象原有导出不写成ASC；直接路径不处理，交回原有路径，由它报错。写BLF不受影响。
        path = self.root / 'c3.blf'
        with self.can.BLFWriter(str(path)) as writer:
            writer.on_message_received(self.can.Message(timestamp=BLF_START, arbitration_id=0x800, is_extended_id=False, dlc=0))
        outcomes = self.compare((BLFSpec(path),), 'time_order', {}, ALL, formats=('asc',), expect='fallback')
        self.assertEqual(outcomes[0][0], 'error')
        self.compare((BLFSpec(path),), 'time_order', {}, ALL, formats=('blf',))

    def test_session_ranges_and_windows(self):
        """整会话的显式分析范围与窗口：选出的帧、清单里的范围、是否包含终点，两条路径相同。参数: 无。返回: None。异常: 断言失败。

        每个来源两份文件各6帧（间隔0.5秒），第二份从10秒开始。范围按距第一帧的秒数给出：
        终点晚于最后一帧（包含终点）、终点落在第二份文件中间、终点恰在最后一帧（该帧不写）、起点恰在某一帧、
        整个范围在所有帧之后或之前（没有可导出的范围）、范围夹在两份文件之间的空隙里。
        """
        for files in (self.dated_asc(), self.dated_blf(), self.plain_asc()):
            first = min(record.time_ns for record in self.records(files, 'time_order'))
            options = {'capture_date': '2026-03-04'} if files[0].path.name == 'u1.asc' else {}
            for low, high in ((1.0, 100.0), (-5.0, 11.25), (0.0, 12.5), (0.5, 12.0), (50.0, 60.0), (-9.0, -1.0), (3.0, 9.0)):
                domain = Interval(first + int(low * SECOND), first + int(high * SECOND))
                self.compare(files, 'time_order', options, ('session', domain))
                self.compare(files, 'concatenate', options, ('window', domain))
            self.compare(files, 'time_order', dict(options, output_offset_ns=SECOND), ('window', Interval(first + SECOND, first + 11 * SECOND)))

    def test_empty_source_and_interleaved_files(self):
        """没有任何帧的来源得到同样的空导出；两份文件时间交错时按时间归并的结果相同。参数: 无。返回: None。异常: 断言失败。"""
        empty = (self.asc('e1.asc', [], clock='03:59:06.250'),)
        self.compare(empty, 'time_order', {}, ALL)
        self.compare(empty, 'concatenate', {}, ('session', Interval(0, SECOND)))
        self.compare(empty, 'time_order', {}, ('window', Interval(0, SECOND)))
        # 第二份文件晚1.25秒开始：两份文件的帧一帧隔一帧。ASC按absolute读取，分析时间才带上各自的日期。
        crossing = (self.asc('i1.asc', self.rows(1), clock='03:59:06.250', time_reference='epoch', timezone_offset_minutes=0),
                    self.asc('i2.asc', self.rows(2), clock='03:59:07.500', time_reference='epoch', timezone_offset_minutes=0))
        self.compare(crossing, 'time_order', {}, ALL)
        self.compare((self.blf('i1.blf', 1), self.blf('i2.blf', 2, start=BLF_START + 1.25)), 'time_order', {}, ALL)
        # ASC与BLF混在一个来源里（都按absolute读取）：BLF在后。
        mixed = (crossing[0], self.blf('i3.blf', 3, start=1783051146.25 + 1.25, timezone_offset_minutes=0))
        self.compare(mixed, 'time_order', {'source_timezone_offset_minutes': 0}, ALL)


if __name__ == '__main__':
    unittest.main()

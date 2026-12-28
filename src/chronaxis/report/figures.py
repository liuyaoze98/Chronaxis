"""报告里的小图（HTML-REPORT-01/A2）：时间轴刻度与色块图，写成直接放进页面的SVG。

2026-12-27 | [school] liuyaoze。
输入: 画图的起止时间与若干行，每行有名称和若干个事件——[起, 止)的一段，或只有一个时刻的点。时间都是整数纳秒。
输出: SVG标签（page.Markup）与图下面的说明。事件时间线、文件覆盖图、差异位置图都用block_chart。
流程: 先算出位置——time_position换算横坐标、time_ticks选刻度、RowShaper逐个收下一行的事件，太多时按像素合并
    （row_shapes是一次给出全部事件的写法）；block_chart只负责把算好的位置写成标签。
坐标: 横坐标与宽度的内部单位是百分之一像素的整数，全程整数运算，不经过浮点数，所以同样的输入在任何电脑上结果相同；
    写进SVG时固定两位小数。画图区的左边界是横坐标0，名称列在它左边。
约束: 不取当前时间，不读写文件；名称一律转义。只用标准库。
"""

from collections.abc import Iterable, Iterator
from datetime import date
from typing import NamedTuple

from .page import Markup, Record, escape
from ..results.readable_text import display_width

SECOND = 1_000_000_000  # 一秒的纳秒数。
DAY = 86_400 * SECOND  # 一天的纳秒数。
UNIT = 100  # 一像素等于多少个坐标单位。
PLOT_WIDTH = 1000  # 画图区的宽度（像素）；一行最多分成这么多个像素列。
LABEL_WIDTH = 200  # 名称列的宽度（像素），画图区从这里开始。共用时间轴的图要用同样的值才能上下对齐。
_RIGHT = 60  # 画图区右边留出的宽度（像素），放得下最后一个刻度的后半截文字。
_ROW = 24  # 一行的高度（像素）。
_AXIS = 38  # 行下面放刻度文字与日期的高度（像素）。
_LABEL_COLUMNS = 26  # 名称列放得下的字符数，中文算两个；更长的截断，全名写在<title>里。
_CHARACTER = 7  # 估计刻度文字时一个字符的宽度（像素），按11像素的字体留有余量。
_TICK_GAP = 14  # 相邻两个刻度的文字之间至少空多少像素。
# 色块的颜色：事件（或差异）用蓝色，输入文件用灰色；每行都有名称，不靠颜色区分。
# 输入文件的一行里按时间先后轮流用两种深浅的灰：分卷首尾相接，只用一种颜色时看不出一个文件到哪里为止。
_COLORS = {'event': ('#257de0',), 'file': ('#8a94a3', '#565f6e')}
# 有日期时，一秒到半天之间用钟表上的整数间隔（秒数）。
_CLOCK_STEPS = (1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 900, 1800, 3600, 7200, 10800, 21600, 43200)


class Tick(NamedTuple):
    """时间轴上的一个刻度。"""

    time_ns: int  # 刻度的时间（纳秒）。
    x: int  # 横坐标，单位是百分之一像素。
    text: str  # 刻度文字，例如'04:02:30'、'8.5 s'。
    date: str  # 第二行的日期；与前一个刻度同一天、没有日期或文字本身就是日期时为空。


class RowShapes(NamedTuple):
    """一行要画的东西，单位都是百分之一像素。"""

    blocks: tuple  # 各色块的(横坐标, 宽度)。
    points: tuple  # 各竖线的横坐标；合并后并入色块，为空。
    merged: bool  # 是否因为超过上限而按像素合并过。


class ChartRow(Record):
    """色块图的一行。"""

    label: str  # 这一行的名称，例如规则名、文件名。
    items: 'Iterable | RowShapes'  # 各事件的(起, 止)纳秒，止为None是点事件，可以是只能走一遍的迭代器；或者已经由RowShaper算好的RowShapes。
    kind: str = 'event'  # 颜色，'event'或'file'；'file'的各段按时间先后轮流用两种深浅的灰。


class Chart(Record):
    """画好的图。"""

    markup: Markup  # SVG标签；一行都没有时为空。
    note: str  # 图下面要写的说明（哪几行合并过）；没有要说明的时为空文字。


def drawn_range(start_ns: int, end_ns: int) -> tuple:
    """实际画出来的时间范围。

    参数:
        start_ns (int): 要画的开始时间（纳秒）。
        end_ns (int): 要画的结束时间（纳秒）。
    返回: (开始, 结束)。两者不同时原样返回；相同时（例如文件里只有一帧）前后各加半秒，这个时刻正好在图的正中。
        已经处理过的范围再处理一遍不变。异常: ValueError为结束早于开始。
    """
    if end_ns < start_ns:
        raise ValueError('The end of a time chart is before its start')
    return (start_ns - SECOND // 2, end_ns + SECOND // 2) if start_ns == end_ns else (start_ns, end_ns)


def time_position(time_ns: int, start_ns: int, end_ns: int, width: int) -> int:
    """把时间换算成横坐标。

    参数:
        time_ns (int): 要换算的时间（纳秒）。
        start_ns (int): 画图范围的开始（纳秒），对应横坐标0。
        end_ns (int): 画图范围的结束（纳秒），对应横坐标width。
        width (int): 画图区宽度（像素）。
    返回: 横坐标，单位是百分之一像素的整数。异常: ValueError为结束早于开始。
    公式: x = (time − start) × width × 100 ÷ (end − start)，四舍五入到整数（正好一半时进一）；整数算法是
        (2 × (time − start) × width × 100 + span) // (2 × span)，span = end − start。
        早于开始的按开始算，晚于结束的按结束算；起止相同时先按drawn_range加宽。
    """
    start_ns, end_ns = drawn_range(start_ns, end_ns)
    span = end_ns - start_ns
    offset = min(max(time_ns, start_ns), end_ns) - start_ns
    return (2 * offset * width * UNIT + span) // (2 * span)


def _steps(dated: bool) -> Iterator:
    """从小到大给出可选的刻度间隔。

    参数: dated (bool): 时间有没有日期。
    返回: 间隔（纳秒）的无穷迭代器。没有日期时全是1、2、5乘以10的整数次方；有日期时不足一秒与超过半天的也是这样
        （后者以天为单位），一秒到半天之间用_CLOCK_STEPS。异常: 无。
    """
    power = 1
    if dated:
        while power < SECOND:
            yield from (power, 2 * power, 5 * power)
            power *= 10
        yield from (step * SECOND for step in _CLOCK_STEPS)
        power = DAY
    while True:
        yield from (power, 2 * power, 5 * power)
        power *= 10


def _tick_text(time_ns: int, step: int, dated: bool) -> tuple:
    """一个刻度的文字与它所在的日期。

    参数:
        time_ns (int): 刻度的时间（纳秒）；有日期时以1970-01-01零点为零。
        step (int): 刻度间隔（纳秒），决定写到时分、秒还是几位小数。
        dated (bool): 时间有没有日期。
    返回: (文字, 日期)。没有日期时例如('8.5 s', '')，单位始终是秒，与结果表里的秒数能直接对照；
        间隔不足一天时例如('04:02', '2026-07-03')，间隔不是整分钟时带秒；间隔为一天以上时例如('2026-07-03', '')。异常: 无。
    """
    digits = 0  # 秒的小数位数：正好写得出这个间隔。
    while step % 10 ** (9 - digits):
        digits += 1
    if not dated:
        whole, fraction = divmod(abs(time_ns), SECOND)
        decimals = f'.{fraction:09d}'[:digits + 1] if digits else ''
        return ('-' if time_ns < 0 else '') + f'{whole}{decimals} s', ''
    days, rest = divmod(time_ns, DAY)
    day = date.fromordinal(date(1970, 1, 1).toordinal() + days).isoformat()
    if step >= DAY:
        return day, ''
    second, fraction = divmod(rest, SECOND)
    text = f'{second // 3600:02d}:{second // 60 % 60:02d}'
    if step % (60 * SECOND):
        text += f':{second % 60:02d}' + (f'.{fraction:09d}'[:digits + 1] if digits else '')
    return text, day


def time_ticks(start_ns: int, end_ns: int, width: int, dated: bool) -> tuple:
    """选时间轴的刻度。

    参数:
        start_ns (int): 画图范围的开始（纳秒）；有日期时以1970-01-01零点为零，是记录里写的当地时间。
        end_ns (int): 画图范围的结束（纳秒）。
        width (int): 画图区宽度（像素）。
        dated (bool): 时间有没有日期；没有时刻度写秒数。
    返回: 各刻度Tick，按时间先后；画图区窄得放不下一个间隔时可能为空。异常: ValueError为结束早于开始。
    规则: 间隔取_steps里第一个满足“间隔 × width ≥ 需要的像素 × (end − start)”的；需要的像素是
        7 × 刻度文字的字符数 + 14，字符数取两端文字里较长的，有日期时至少按日期的10个字符算。
        刻度是间隔的整数倍，从不早于开始的第一个到不晚于结束的最后一个，两端正好是整数倍时都算。
        有日期而间隔不足一天时，第一个刻度和每次换日的刻度另带日期。
    """
    start_ns, end_ns = drawn_range(start_ns, end_ns)
    least = (_CHARACTER * (10 if dated else 3) + _TICK_GAP) * (end_ns - start_ns)  # 没有日期时文字最短是“0 s”。
    for step in _steps(dated):
        # 间隔从1纳秒试起，绝大多数连最短的文字也放不下，不用去写它们的文字。
        if step * width < least:
            continue
        length = max(len(_tick_text(time // step * step, step, dated)[0]) for time in (start_ns, end_ns))
        needed = _CHARACTER * (max(length, 10) if dated else length) + _TICK_GAP
        if step * width >= needed * (end_ns - start_ns):
            break
    ticks, previous = [], ''
    for time_ns in range(-(-start_ns // step) * step, end_ns + 1, step):
        text, day = _tick_text(time_ns, step, dated)
        ticks.append(Tick(time_ns, time_position(time_ns, start_ns, end_ns, width), text, '' if day == previous else day))
        previous = day
    return tuple(ticks)


class RowShaper:
    """逐个收下一行的事件，收完给出要画的色块与竖线；占的内存至多是limit + 1个事件，或每个像素列一个字节，与事件个数无关。

    看得见的事件不超过limit个时原样留着；多出一个就改为只记哪些像素列有事件，已经留着的也并进去。
    与row_shapes一次收下全部事件的结果相同，交来的先后只影响没有合并时各色块写出的先后。
    """

    def __init__(self, start_ns: int, end_ns: int, width: int, limit: int):
        """记下画图范围，还没有事件。

        参数:
            start_ns (int): 画图范围的开始（纳秒）。
            end_ns (int): 画图范围的结束（纳秒）；与开始相同时前后各加半秒。
            width (int): 画图区宽度（像素），也就是合并后像素列的个数。
            limit (int): 最多单独画多少个（色块与竖线合计，画图范围外的不算）。
        返回: None。异常: ValueError为结束早于开始。
        """
        self.start, self.end = drawn_range(start_ns, end_ns)
        self.width, self.limit = width, limit
        self._kept = []  # 没有合并时留着的(起, 止)；合并后为空。
        self._used = None  # 合并后每个像素列一个字节，有事件的为1；没有合并时为None。

    def add(self, begin: int, end: 'int | None') -> None:
        """收下一个事件，看不见的不留。

        参数: begin (int): 开始（纳秒）；end (int | None): 结束（纳秒）；点事件为None。
        返回: None。异常: ValueError为结束早于开始。
        规则: [起, 止)与画图范围有重叠时可见——起 < 范围结束且止 > 范围开始，超出范围的部分裁掉；点事件在范围内（含两端）时可见。
            起止相同的一段没有长度，按点事件画，否则只有一帧的文件会看不见。
        """
        if end is None or end == begin:
            if not self.start <= begin <= self.end:
                return
            end = None
        elif end < begin:
            raise ValueError('A block of a time chart ends before it starts')
        elif begin >= self.end or end <= self.start:
            return
        else:
            # 每个事件都经过这里，比较两次比调用max、min快。
            if begin < self.start:
                begin = self.start
            if end > self.end:
                end = self.end
        if self._used is not None:
            self._mark(begin, end)
            return
        self._kept.append((begin, end))
        if len(self._kept) > self.limit:
            self.merge()

    def merge(self) -> None:
        """改为只记哪些像素列有事件，留着的事件并进去。参数: 无。返回: None；已经合并过的不变。异常: 无。"""
        if self._used is None:
            self._used = bytearray(self.width)
            for begin, end in self._kept:
                self._mark(begin, end)
            self._kept = []

    def _mark(self, begin: int, end: 'int | None') -> None:
        """把一个看得见的事件盖住的像素列记成有事件。

        参数: begin (int): 裁到范围内的开始（纳秒）；end (int | None): 裁到范围内的结束；点事件为None。返回: None。异常: 无。
        规则: 第k列代表时间[start + k × span ÷ width, start + (k+1) × span ÷ width)，span = end − start。
            一段[起, 止)盖住从floor((起 − start) × width ÷ span)到ceil((止 − start) × width ÷ span) − 1的各列，
            只碰到一点的列也算；点事件盖住floor((时刻 − start) × width ÷ span)这一列，正好在范围结束的算最后一列。
        """
        span, first = self.end - self.start, (begin - self.start) * self.width // (self.end - self.start)
        last = first + 1 if end is None else -(-(end - self.start) * self.width // span)
        if last - first > 1:
            self._used[first:last] = b'\x01' * (last - first)
        else:
            # 多半只盖住一列，直接写比切片快；只有正好在范围结束的点会算到最后一列之外。
            self._used[first if first < self.width else -1] = 1

    def runs(self) -> tuple:
        """合并后有事件的各段像素列。参数: 无。返回: 各段的(第一列, 最后一列加一)，从左到右，相邻两段之间至少隔一个没有事件的列；还没有合并时为空。异常: 无。"""
        runs, first = [], -1 if self._used is None else self._used.find(1)
        while first >= 0:
            last = self._used.find(0, first)
            last = self.width if last < 0 else last
            runs.append((first, last))
            first = self._used.find(1, last)
        return tuple(runs)

    def shapes(self) -> RowShapes:
        """给出到现在为止要画的东西；之后还可以再收。

        参数: 无。返回: RowShapes。异常: 无。
        规则: 没有合并时，色块的横坐标是time_position(起)，宽度是time_position(止) − time_position(起)；
            不足1像素的画成1像素宽，否则浏览器里看不见，这时超出右边界的往左移到贴着右边界。合并后每段是runs给出的整列。
        """
        if self._used is not None:
            return RowShapes(tuple((first * UNIT, (last - first) * UNIT) for first, last in self.runs()), (), True)
        blocks, points, right = [], [], self.width * UNIT
        # 留着的时间都已经裁到范围里，这里直接用time_position的算式，不再逐个检查范围。
        start, span, scale, double = self.start, self.end - self.start, 2 * right, 2 * (self.end - self.start)
        for begin, end in self._kept:
            x = ((begin - start) * scale + span) // double
            if end is None:
                points.append(x)
            else:
                size = max(UNIT, ((end - start) * scale + span) // double - x)
                blocks.append((min(x, right - size), size))
        return RowShapes(tuple(blocks), tuple(points), False)


def merged_columns(items: Iterable, start_ns: int, end_ns: int, width: int) -> tuple:
    """按像素合并：找出有事件的像素列，相邻的连成一段。

    参数:
        items (Iterable): 各事件的(起, 止)纳秒；止为None是点事件。可以是只能走一遍的迭代器，不保存在内存里。
        start_ns (int): 画图范围的开始（纳秒）。
        end_ns (int): 画图范围的结束（纳秒）。
        width (int): 画图区宽度（像素），也就是像素列的个数。
    返回: 各段的(第一列, 最后一列加一)，见RowShaper.runs。异常: ValueError为结束早于开始，或某个事件的止早于起。
    """
    shaper = RowShaper(start_ns, end_ns, width, 0)
    shaper.merge()
    for begin, end in items:
        shaper.add(begin, end)
    return shaper.runs()


def row_shapes(items: Iterable, start_ns: int, end_ns: int, width: int, limit: int) -> RowShapes:
    """算出一行要画的色块与竖线。

    参数:
        items (Iterable): 各事件的(起, 止)纳秒；止为None是点事件。可以是只能走一遍的迭代器。
        start_ns (int): 画图范围的开始（纳秒）。
        end_ns (int): 画图范围的结束（纳秒）。
        width (int): 画图区宽度（像素）。
        limit (int): 最多单独画多少个（色块与竖线合计，画图范围外的不算）；多一个就整行按像素合并。
    返回: RowShapes，见RowShaper.shapes。异常: ValueError为结束早于开始，或某个事件的止早于起。
    """
    shaper = RowShaper(start_ns, end_ns, width, limit)
    for begin, end in items:
        shaper.add(begin, end)
    return shaper.shapes()


def coordinate(value: int) -> str:
    """把坐标写成SVG里的数。参数: value (int): 百分之一像素，不为负。返回: 固定两位小数的像素数，例如'12.50'。异常: 无。"""
    return f'{value // UNIT}.{value % UNIT:02d}'


def short_text(label: str) -> str:
    """名称列里的一段文字，放在<text>标签里面。

    参数: label (str): 名称；太长时截断并加省略号，鼠标停在上面能看到全名。返回: 转义好的文字，截断时前面有<title>。异常: 无。
    """
    if display_width(label) <= _LABEL_COLUMNS:
        return escape(label)
    short, used = '', 1  # 省略号占一个字符的位置。
    for character in label:
        used += display_width(character)
        if used > _LABEL_COLUMNS:
            break
        short += character
    return f'<title>{escape(label)}</title>{escape(short)}…'


def axis_markup(ticks: tuple, bottom: int, width: int) -> tuple:
    """画图区下面的时间轴：一条横线，下面是各刻度的文字与日期。

    参数: ticks (tuple): time_ticks选好的刻度；bottom (int): 横线的纵坐标（像素）；width (int): 画图区宽度（像素）。
    返回: (标签, 横线下面占多高)；标签放在画图区自己的<g>里，横坐标从画图区的左边算起。异常: 无。
    """
    out = [f'<line x1="0" y1="{bottom}" x2="{width}" y2="{bottom}" stroke="#7c828c"/>\n<g font-size="11" fill="#4a4f57" text-anchor="middle">\n']
    for tick in ticks:
        out.append(f'<text x="{coordinate(tick.x)}" y="{bottom + 15}">{tick.text}</text>\n')
        if tick.date:
            out.append(f'<text x="{coordinate(tick.x)}" y="{bottom + 29}">{tick.date}</text>\n')
    out.append('</g>\n')
    return ''.join(out), _AXIS


def block_chart(rows: Iterable, start_ns: int, end_ns: int, *, dated: bool, limit: int, label: str, width: int = PLOT_WIDTH) -> Chart:
    """画一张色块图：每行一个名称和若干色块、竖线，下面是时间轴。

    参数:
        rows (Iterable): 各行ChartRow，从上到下；已经算好的行（RowShapes）须是按同样的起止时间、宽度与limit算的。
        start_ns (int): 画图范围的开始（纳秒）。
        end_ns (int): 画图范围的结束（纳秒）；与开始相同时前后各加半秒。
        dated (bool): 时间有没有日期，决定刻度写日期时间还是秒数。
        limit (int): 一行最多单独画多少个，超过时整行按像素合并。
        label (str): 图的文字说明，给读屏软件用。
        width (int): 画图区宽度（像素）。
    返回: Chart；一行都没有时图与说明都为空。
    异常: ValueError为结束早于开始、某个事件的止早于起；KeyError为不认识的颜色；行里迭代器的异常原样传出。
    """
    rows = tuple(rows)
    if not rows:
        return Chart(Markup(''), '')
    ticks, bottom = time_ticks(start_ns, end_ns, width, dated), len(rows) * _ROW
    axis, below = axis_markup(ticks, bottom, width)
    total, height = LABEL_WIDTH + width + _RIGHT, bottom + below
    out = [f'<svg viewBox="0 0 {total} {height}" width="{total}" height="{height}" role="img" aria-label="{escape(label)}">\n',
           '<g font-size="12" fill="#1c1c1c">\n']
    out += [f'<text x="0" y="{index * _ROW + 16}">{short_text(row.label)}</text>\n' for index, row in enumerate(rows)]
    # 画图区整体右移，里面的横坐标就是上面几个函数算出来的数。先画竖格线与行间横线，色块盖在它们上面。
    out.append(f'</g>\n<g transform="translate({LABEL_WIDTH} 0)">\n<g stroke="#e2e4e8">\n')
    out += [f'<line x1="{coordinate(tick.x)}" y1="0" x2="{coordinate(tick.x)}" y2="{bottom}"/>\n' for tick in ticks]
    out += [f'<line x1="0" y1="{index * _ROW}" x2="{width}" y2="{index * _ROW}"/>\n' for index in range(len(rows))]
    out.append('</g>\n')
    merged = []
    for index, row in enumerate(rows):
        shapes = row.items if type(row.items) is RowShapes else row_shapes(row.items, start_ns, end_ns, width, limit)
        top, colors, blocks = index * _ROW, _COLORS[row.kind], shapes.blocks
        if shapes.merged:
            merged.append(row.label)
        if shapes.merged or len(blocks) < 2:
            # 合并后的一段可能是好几个文件，轮流换颜色反而会看错。
            colors = colors[:1]
        elif len(colors) > 1:
            blocks = sorted(blocks)
        for turn, color in enumerate(colors):
            out.append(f'<g fill="{color}" stroke="none">\n')
            out += [f'<rect x="{coordinate(x)}" y="{top + 5}" width="{coordinate(size)}" height="14"/>\n' for x, size in blocks[turn::len(colors)]]
            out.append('</g>\n')
        # 竖线比色块高一点，落在色块里时也看得出来。
        out.append(f'<g stroke="{colors[0]}" stroke-width="1.5">\n')
        out += [f'<line x1="{coordinate(x)}" y1="{top + 2}" x2="{coordinate(x)}" y2="{top + 22}"/>\n' for x in shapes.points]
        out.append('</g>\n')
    out.append(axis + '</g>\n</svg>')
    note = '' if not merged else (f'Rows with more than {limit:,} items are drawn by pixel, and a block there means at least one item in that '
                                  'stretch of time: ' + ', '.join(merged))
    return Chart(Markup(''.join(out)), note)

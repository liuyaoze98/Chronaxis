"""MDF 4测试用的小工具：按字节拼文件，以及一份只用struct、逐条走的参考读法（MF4-01）。

职责: 测试里造各种布局的小文件；参考读法与被测代码不共用任何函数，用来对照。
约束: 只在测试里用；拼出的文件按公开的块说明，不代表别的工具也这样写。
"""
import struct
import zlib


class Block:
    """一个待拼的块。kind为两个字母的标识；links为下级块（None表示没有，整数表示照写这个位置）；data为块里的数据；length可指定错误的长度。"""

    def __init__(self, kind: str, links: list = (), data: bytes = b'', length: 'int | None' = None) -> None:
        """参数: 见类说明。返回: None。异常: 无。"""
        self.kind, self.links, self.data, self.length, self.at = kind, list(links), data, length, 0

    @property
    def size(self) -> int:
        """块的字节数。参数: 无。返回: int。异常: 无。"""
        return 24 + 8 * len(self.links) + len(self.data)


def text(value: str, kind: str = 'TX') -> Block:
    """文字块。参数: value (str): 文字；kind (str): TX或MD。返回: Block。异常: 无。"""
    data = value.encode('utf-8') + b'\0'
    return Block(kind, data=data + b'\0' * (-len(data) % 8))


def assemble(head: Block, version: int = 410, mark: bytes = b'MDF     ', flags: int = 0) -> bytes:
    """从文件头起把全部块排好位置、拼成文件。

    参数: head (Block): HD块；version (int): 版本号；mark (bytes): 文件类型；flags (int): 未完成标志。返回: 文件内容。异常: 无。
    """
    order, seen, waiting = [], set(), [head]
    while waiting:
        block = waiting.pop(0)
        if id(block) in seen:
            continue
        seen.add(id(block)); order.append(block)
        waiting += [item for item in block.links if isinstance(item, Block)]
    at = 64
    for block in order:
        block.at, at = at, at + block.size + -block.size % 8
    out = bytearray(struct.pack('<8s8s8s4xH30xHH', mark, f'{version / 100:.2f}    '.encode(), b'test', version, flags, 0))
    for block in order:
        links = [item.at if isinstance(item, Block) else item or 0 for item in block.links]
        out += struct.pack('<4s4xQQ', b'##' + block.kind.encode(), block.size if block.length is None else block.length, len(links))
        out += struct.pack(f'<{len(links)}Q', *links) + block.data + b'\0' * (-block.size % 8)
    return bytes(out)


def header(first: 'Block | None', start_ns: int = 0, zone: int = 0, daylight: int = 0, flags: int = 0) -> Block:
    """HD块。参数: first (Block | None): 第一个数据组；start_ns (int)、zone (int)、daylight (int)、flags (int): 时间字段。返回: Block。异常: 无。"""
    return Block('HD', [first, None, None, None, None, None], struct.pack('<QhhBBBxdd', start_ns, zone, daylight, flags, 0, 0, 0.0, 0.0))


def channel(name: str, kind: int, data_type: int, offset: int, bits: int, *, bit: int = 0, after: 'Block | None' = None, part: 'Block | None' = None,
            unit: str = '', flags: int = 0, invalid: int = 0, sync: int = 0, conversion: 'Block | None' = None, signal: 'Block | None' = None) -> Block:
    """CN块。参数: name (str)、unit (str): 文字；其余依次为种类、数据类型、字节偏移、位数、位偏移、下一个通道、下级、标志、失效位位置、同步方式、换算块、变长数据。
    返回: Block。异常: 无。"""
    return Block('CN', [after, part, text(name), None, conversion, signal, text(unit) if unit else None, None],
                 struct.pack('<BBBBIIIIBxH6d', kind, sync, data_type, bit, offset, bits, flags, invalid, 0, 0, *[0.0] * 6))


def group(channels: 'Block | None', cycles: int, size: int, *, invalid: int = 0, record_id: int = 0, flags: int = 0, name: str = '',
          source: 'Block | None' = None, after: 'Block | None' = None) -> Block:
    """CG块。参数: channels (Block | None): 第一个通道；其余依次为记录数、数据字节数、失效位字节数、记录编号、标志、采集名、来源、下一个组。返回: Block。异常: 无。"""
    return Block('CG', [after, channels, text(name) if name else None, source, None, None], struct.pack('<QQHH4xII', record_id, cycles, flags, 0, size, invalid))


def data_group(groups: 'Block | None', data: 'Block | None', id_bytes: int = 0, after: 'Block | None' = None) -> Block:
    """DG块。参数: groups (Block | None): 第一个通道组；data (Block | None): 数据；id_bytes (int): 记录编号字节数；after (Block | None): 下一个数据组。返回: Block。异常: 无。"""
    return Block('DG', [after, groups, data, None], struct.pack('<B7x', id_bytes))


def packed(plain: bytes, row: int = 0, kind: bytes = b'DT', method: 'int | None' = None, plain_size: 'int | None' = None) -> Block:
    """DZ块。参数: plain (bytes): 原内容；row (int): 大于0时先按这么多字节一行转置；kind (bytes): 原来的块种类；method、plain_size可指定错误的值。返回: Block。异常: 无。"""
    body = plain
    if row:
        count = len(plain) // row
        body = bytes(plain[line * row + column] for column in range(row) for line in range(count)) + plain[count * row:]
    data = zlib.compress(body, 6)
    return Block('DZ', [], struct.pack('<2sBxIQQ', kind, (1 if row else 0) if method is None else method, row, len(plain) if plain_size is None else plain_size, len(data)) + data)


def listed(parts: list, zipped: bool = False) -> Block:
    """把几段串成DL块，每个DL最多放两段；zipped为True时外面再套HL。参数: parts (list): 段；zipped (bool): 见前。返回: Block。异常: 无。"""
    after = None
    for start in reversed(range(0, len(parts), 2)):
        chunk = parts[start:start + 2]
        after = Block('DL', [after, *chunk], struct.pack('<B3xI', 0, len(chunk)) + struct.pack(f'<{len(chunk)}Q', *[0] * len(chunk)))
    return Block('HL', [after], struct.pack('<HB5x', 0, 1)) if zipped else after


def reference_records(content: bytes, index: int = 0) -> list:
    """参考读法：逐块、逐条，只用struct，取第index个数据组（已排序）的每条记录。参数: content (bytes): 文件；index (int): 序号。返回: bytes列表。异常: struct.error。"""
    def block(at):
        """参数: at为位置。返回: (标识, 链接, 数据)。异常: struct.error。"""
        kind, length, count = struct.unpack_from('<4s4xQQ', content, at)
        return kind[2:], struct.unpack_from(f'<{count}Q', content, at + 24), content[at + 24 + 8 * count:at + length]

    def plain(at):
        """参数: at为数据块位置。返回: 拼好并还原的全部字节。异常: struct.error。"""
        if not at:
            return b''
        kind, links, data = block(at)
        if kind == b'HL':
            return plain(links[0])
        if kind == b'DL':
            return b''.join(plain(item) for item in links[1:]) + plain(links[0])
        if kind != b'DZ':
            return data
        _, method, row, size, stored = struct.unpack_from('<2sBxIQQ', data)
        body = zlib.decompress(data[24:24 + stored])
        if method == 1:
            count = size // row
            body = b''.join(body[line:count * row:count] for line in range(count)) + body[count * row:]
        return body

    at = block(64)[1][0]
    for _ in range(index):
        at = block(at)[1][0]
    _, links, data = block(at)
    _, _, inner = block(links[1])
    _, cycles, _, _, size, invalid = struct.unpack_from('<QQHH4xII', inner)
    size, body = data[0] + size + invalid, plain(links[2])
    return [body[line * size:(line + 1) * size] for line in range(cycles)]

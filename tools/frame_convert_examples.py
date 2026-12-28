"""运行手册“报文文件转换”一章里的例子，核对或填写手册中写出的输出（DOC-CONVERT-01）。

2026-12-17 | [school] liuyaoze。用户要求在文档检查里自动运行这一章的命令并核对手册里的输出，防止程序改了而手册没跟上。
输入：中文或英文章节（Docs/Current/frame-convert.md、Docs/Current/en/frame-convert.md）与随册数据
Docs/Current/examples/data/can/convert。章节里用HTML注释标出要处理的代码块，注释紧挨在围栏代码块前一行：
- `<!-- convert-run -->`：运行下一个代码块。powershell块是一条以`chronaxis `开头的命令；python块是一段Python代码。
  `<!-- convert-run error -->`表示这条命令应当失败（退出码不为0），输出取标准错误与标准输出。
- `<!-- convert-output -->`：下一个text块是上一条命令的终端输出。
- `<!-- convert-file: 文件名 -->`：下一个text块是上一条命令结果目录里这个文件的全部内容（.csv按GBK读，带BOM的按UTF-8读，其余按UTF-8）。
- `<!-- convert-record -->`：下一个text块是上一条命令写出的转换记录；解码导出（chronaxis can decode）时为解码记录decode_record_<时间后缀>.txt。
- `<!-- convert-report -->`：下一个text块是上一条命令写出的比对报告comparison_<时间后缀>.txt（CAN-TOOLS-02，比对一章用）。
- `<!-- convert-run exit 3 -->`：运行下一个代码块，它应当以退出码3结束（比对发现差异时），输出取标准输出。
CAN-TOOLS-02（2026-12-18 | [school] liuyaoze）起“两份报文文件逐帧比对”一章（frame-compare.md）也用这些标记，随册数据相同。
CAN-TOOLS-03（2026-12-20 | [school] liuyaoze）起“报文解码导出CSV”一章（frame-decode.md）与转换一章里按信号改写的例子也用这些标记，
另用随册数据data/can/signals（合成的DBC与ASC）；每条命令的临时目录里两份随册数据都放。
DOC-FRAME-EDIT-01（2026-12-21 | [school] liuyaoze）起按信号改写的例子在“按信号改写报文”一章（frame-edit.md），标记与数据不变。
流程：每条命令在一个新的临时目录里运行，目录里放一份随册数据（data/can/convert），命令里的相对路径与在随册examples目录里
运行时相同；结果目录写在临时目录里。输出里的临时目录换成`<examples>`，结果目录换成`<结果目录名>`（尖括号括起命令里写的名字）。
核对时转换记录文件名里的时间后缀与`created`一行的时刻按格式比较，不比具体数值；其余逐字比较（行尾空白除外）。
用法：python frame_convert_examples.py check|update <章节文件>；update把实际输出写回章节（开发时用），check只核对。
依赖：产品源码在仓库src下；运行例子的解释器取环境变量CHRONAXIS_DOC_PYTHON，没有时用当前解释器。不改随册数据。
BUG-DOC-012（2026-12-28 | [school] liuyaoze）：写成MF4的信号文件里数据是压缩过的，压缩后的字节数随Python自带的压缩库而不同——
Windows上的Python 3.14起自带zlib-ng，同样的内容比Python 3.12（zlib）多出几个字节，解压出来相同。手册里的输出取自Python 3.12；
检查用的解释器带zlib-ng时，这种文件那一行的文件大小不参与比较，组数、记录数与时间范围照常比较。
"""
from __future__ import annotations

import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import zlib

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'Docs/Current/examples/data/can/convert'
SIGNALS = ROOT / 'Docs/Current/examples/data/can/signals'  # 解码导出与按信号改写的随册数据（CAN-TOOLS-03）。
MARK = re.compile(r'^<!-- convert-(run(?: error| exit 3)?|output|record|report|file: (?P<file>[^ ]+)) -->$')
FENCE = re.compile(r'^```(\w*)\s*$')
SUFFIX = re.compile(r'\d{8}_\d{6}_\d{6}')
CREATED = re.compile(r'^(created\s+)\S.*$', re.M)
# 写成MF4的信号文件在输出里的一行：`名字.mf4  6 groups, 21 records, 7,832 bytes  起止时间`；只把其中的文件大小换掉（BUG-DOC-012）。
MF4_SIZE = re.compile(r'(\.mf4\s+[\d,]+ groups?, [\d,]+ records?, )[\d,]+ bytes')
# 当前解释器带的压缩库是不是zlib-ng：Python 3.14起有ZLIBNG_VERSION；兼容方式链接的zlib-ng在运行时版本号里带这个名字。
ZLIB_NG = hasattr(zlib, 'ZLIBNG_VERSION') or 'zlib-ng' in zlib.ZLIB_RUNTIME_VERSION


def blocks(lines: list[str]) -> list[dict]:
    """找出全部带标记的代码块。

    参数: lines为章节按行拆开的文字（不含行尾换行）。
    返回: 列表，每项为dict：kind（run、run error、output、record、file）、file（file时为文件名）、
        lang（围栏后的语言）、start与end（代码块内容的首行下标与结束围栏的下标）。
    异常: ValueError为标记后面不是紧挨着的代码块，或代码块没有结束围栏。
    """
    found = []
    for index, line in enumerate(lines):
        match = MARK.match(line.strip())
        if not match:
            continue
        # 标记必须紧挨着下一行的开始围栏，避免标记与代码块错位时悄悄核对了别的内容。
        opening = FENCE.match(lines[index + 1]) if index + 1 < len(lines) else None
        if opening is None:
            raise ValueError(f'line {index + 1}: a convert mark must be followed by a fenced code block')
        end = next((k for k in range(index + 2, len(lines)) if lines[k].strip() == '```'), None)
        if end is None:
            raise ValueError(f'line {index + 2}: the code block has no closing fence')
        kind = match.group(1)
        found.append(dict(kind='file' if kind.startswith('file') else kind, file=match.group('file'),
                          lang=opening.group(1), start=index + 2, end=end))
    return found


def normalize(text: str, *, zlib_ng: bool | None = None) -> str:
    """去掉每次运行都会不同的部分后再比较。

    参数: text为输出文字；zlib_ng (bool | None)为压缩库是不是zlib-ng，None时按当前解释器判断（测试里显式给出两种情况）。
    返回: 规整后的文字。异常: 无。
    边界: 时间后缀换成固定写法，转换记录created一行只留行首；路径分隔符统一为/（手册在Windows写出，检查也在Linux跑）；
        统一换行并去掉行尾空白与首尾空行。输出里只有路径会含反斜杠，所以整体替换不会改到报文内容。
        压缩库是zlib-ng时，写成MF4的信号文件那一行的文件大小换成固定写法（压缩后的字节数随压缩库不同，内容相同）；
        是zlib时文件大小照常逐字比较。"""
    text = SUFFIX.sub('<suffix>', text.replace('\r\n', '\n').replace('\\', '/'))
    text = CREATED.sub(r'\1<time>', text)
    if ZLIB_NG if zlib_ng is None else zlib_ng:
        text = MF4_SIZE.sub(r'\1<size> bytes', text)
    return '\n'.join(line.rstrip() for line in text.split('\n')).strip('\n')


def run_block(code: str, lang: str, expect_error: bool, work: Path, *, exit_code: int = 0) -> tuple[str, Path | None, Path]:
    """在新的临时目录里运行一个例子。

    参数: code为代码块内容；lang为powershell或python；expect_error为True时这条命令应当失败；work为放临时目录的父目录；
        exit_code (int)为不失败时应得的退出码（比对发现差异时为3），默认0。
    返回: (规整前的终端输出，路径已换成占位写法；结果目录路径或None；本次的临时运行目录)。
    异常: AssertionError为命令该成功却失败、该失败却成功，或代码块不是一条chronaxis命令。
    """
    cwd = Path(tempfile.mkdtemp(dir=work))
    # 每条命令一份随册数据，命令里的相对路径与在随册examples目录运行时相同；互不影响。
    shutil.copytree(DATA, cwd / 'data/can/convert')
    shutil.copytree(SIGNALS, cwd / 'data/can/signals')
    python = os.environ.get('CHRONAXIS_DOC_PYTHON') or sys.executable
    env = dict(os.environ, PYTHONUTF8='1', PYTHONPATH=os.pathsep.join(filter(None, [str(ROOT / 'src'), os.environ.get('PYTHONPATH')])))
    output_dir = None
    if lang == 'powershell':
        command = code.strip()
        assert '\n' not in command and command.startswith('chronaxis '), f'not a single chronaxis command: {command}'
        args = shlex.split(command[len('chronaxis '):])
        if '--output' in args:
            output_dir = cwd / args[args.index('--output') + 1]
        argv = [python, '-X', 'utf8', '-B', '-m', 'chronaxis', *args]
    else:
        assert lang == 'python', f'unsupported code block: {lang}'
        argv = [python, '-X', 'utf8', '-B', '-c', code]
        # Python例子用convert_can_files、decode_can_files的第二个参数（compare_can_files的第三个参数）作结果目录，写成一个文字常量。
        found = (re.search(r"(?:convert|decode)_can_files\([^,]+,\s*'([^']+)'", code)
                 or re.search(r"compare_can_files\([^,]+,[^,]+,\s*'([^']+)'", code))
        output_dir = cwd / found.group(1) if found else None
    done = subprocess.run(argv, cwd=cwd, env=env, capture_output=True)
    out = done.stdout.decode('utf-8', 'replace')
    if expect_error:
        assert done.returncode != 0, f'expected an error: {code}'
        out = done.stderr.decode('utf-8', 'replace') + out
    else:
        assert done.returncode == exit_code, f'{code}\n{done.stderr.decode("utf-8", "replace")[-1500:]}'
    # 绝对路径换成占位写法：结果目录写成<命令里的名字>，临时目录写成<examples>，与手册约定相同。
    if output_dir is not None:
        out = out.replace(str(output_dir), f'<{output_dir.name}>')
    return out.replace(str(cwd), '<examples>'), output_dir, cwd


def read_output_file(output_dir: Path, name: str) -> str:
    """读上一条命令结果目录里的一个文件。参数: output_dir为结果目录；name为文件名。返回: 文字。异常: 文件不存在时FileNotFoundError。"""
    data = (output_dir / name).read_bytes()
    # 解码导出的CSV是UTF-8带BOM（CAN-TOOLS-03）；报文CSV是GBK。
    if data.startswith(b'\xef\xbb\xbf'):
        return data[3:].decode('utf-8')
    return data.decode('gbk' if name.endswith('.csv') else 'utf-8')


def process(path: Path, update: bool) -> list[str]:
    """按标记运行章节里的例子，核对或写回输出。

    参数: path为章节文件；update为True时把实际输出写回章节。
    返回: 不一致之处的说明列表（update时总是空列表）。
    异常: ValueError为标记写法不对；AssertionError为命令运行结果与标记不符；I/O错误原样传播。
    """
    raw = path.read_bytes().decode('utf-8')
    newline = '\r\n' if '\r\n' in raw else '\n'
    lines = raw.replace('\r\n', '\n').split('\n')
    problems, replacements = [], []
    last_out, last_dir, last_cwd = None, None, None
    with tempfile.TemporaryDirectory(prefix='convert-examples-') as temporary:
        work = Path(temporary)
        for block in blocks(lines):
            body = '\n'.join(lines[block['start']:block['end']])
            if block['kind'] in ('run', 'run error', 'run exit 3'):
                last_out, last_dir, last_cwd = run_block(body, block['lang'], block['kind'] == 'run error', work,
                                                         exit_code=3 if block['kind'] == 'run exit 3' else 0)
                continue
            assert last_out is not None, f"line {block['start']}: no command before this output block"
            if block['kind'] == 'output':
                actual = last_out
            elif block['kind'] == 'file':
                actual = read_output_file(last_dir, block['file'])
            else:
                # 转换记录、解码记录或比对报告：文件名带本次时间后缀，按前缀找。
                prefix = ('comparison_' if block['kind'] == 'report'
                          else 'decode_record_' if any(last_dir.glob('decode_record_*.txt')) else 'conversion_record_')
                record, = sorted(last_dir.glob(prefix + '*.txt'))
                actual = record.read_text(encoding='utf-8')
                # 与终端输出相同：结果目录写成<命令里的名字>，再把临时运行目录写成<examples>（源文件一节列的是它下面的路径）。
                actual = actual.replace(str(last_dir), f'<{last_dir.name}>').replace(str(last_cwd), '<examples>')
            if normalize(actual) != normalize(body):
                problems.append(f"{path.name} line {block['start']}: {block['kind']} {block['file'] or ''} differs\n"
                                f"--- manual\n{normalize(body)}\n--- actual\n{normalize(actual)}")
                # 写回时保留实际的时间后缀与created时刻，读起来是真实输出；核对时这两处按格式比较。
                clean = '\n'.join(line.rstrip() for line in actual.replace('\r\n', '\n').split('\n')).strip('\n')
                replacements.append((block['start'], block['end'], clean.split('\n')))
    if update and replacements:
        # 从后往前替换，前面的行号不受影响。
        for start, end, new in sorted(replacements, reverse=True):
            lines[start:end] = new
        path.write_bytes(newline.join(lines).encode('utf-8'))
        return []
    return problems


def main(argv: list[str]) -> int:
    """命令行入口。参数: argv为[check|update, 章节文件...]。返回: 0为全部一致或已写回，1为有不一致。异常: 见process。"""
    mode, paths = argv[0], [Path(item) for item in argv[1:]]
    assert mode in ('check', 'update') and paths, 'usage: frame_convert_examples.py check|update FILE...'
    problems = [item for path in paths for item in process(path, mode == 'update')]
    for item in problems:
        print(item)
    print(f'{len(problems)} difference(s)')
    return 1 if problems else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))

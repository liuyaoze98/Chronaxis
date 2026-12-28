"""核对手册“报文文件转换”一章（中文与英文）里标了运行标记的例子：实际运行后的输出与手册写的一致（DOC-CONVERT-01）。

2026-12-17 | [school] liuyaoze。用户要求在文档检查里自动运行这一章的命令，防止程序改了而手册没跟上。
运行本文件执行unittest。章节检查对每条标了`<!-- convert-run -->`的命令建一个临时目录、复制随册数据后真实运行，
读手册与随册数据，不改它们；临时目录在测试结束时删除。规整规则的测试只处理合成字符串。
"""
import unittest

from frame_convert_examples import ROOT, blocks, normalize, process

CHAPTERS = (ROOT / 'Docs/Current/frame-convert.md', ROOT / 'Docs/Current/en/frame-convert.md')
# CAN-TOOLS-02（2026-12-18 | [school] liuyaoze）：“两份报文文件逐帧比对”一章用同样的标记核对；它的例子比转换一章少。
COMPARE_CHAPTERS = (ROOT / 'Docs/Current/frame-compare.md', ROOT / 'Docs/Current/en/frame-compare.md')
# CAN-TOOLS-03（2026-12-20 | [school] liuyaoze）：“报文解码导出CSV”一章用同样的标记核对。
DECODE_CHAPTERS = (ROOT / 'Docs/Current/frame-decode.md', ROOT / 'Docs/Current/en/frame-decode.md')
# DOC-FRAME-EDIT-01（2026-12-21 | [school] liuyaoze）：按信号改写报文独立成章，例子随章从转换一章搬来，用同样的标记核对。
EDIT_CHAPTERS = (ROOT / 'Docs/Current/frame-edit.md', ROOT / 'Docs/Current/en/frame-edit.md')
# 读写MDF、MF4一章（MF4-01）：概览、转换、解码写成MF4三处输出。
MDF_CHAPTERS = (ROOT / 'Docs/Current/mdf-files.md', ROOT / 'Docs/Current/en/mdf-files.md')


class FrameConvertExamples(unittest.TestCase):
    """手册里的例子输出必须是当前程序的真实输出。"""

    def test_normalize_ignores_only_run_specific_parts(self):
        """时间后缀、created时刻、路径分隔符与行尾空白不参与比较；报文内容的任何差别都要比出来。
        参数: 无。返回: None。异常: 断言。"""
        written = 'record   <结果目录>\\conversion_record_20261217_153225_353633.txt  \ncreated        2026-12-17 15:32:40 +08:00\n'
        actual = 'record   <结果目录>/conversion_record_20991231_000000_000001.txt\ncreated        2099-01-01 00:00:00 +00:00\n'
        self.assertEqual(normalize(written), normalize(actual))
        self.assertNotEqual(normalize('   3.000000 1  200  Rx   d 2 AA 55'), normalize('   3.000000 1  200  Rx   d 2 AA 56'))

    def test_mf4_size_is_skipped_only_with_zlib_ng(self):
        """压缩库是zlib-ng时，写成MF4的信号文件那一行只有文件大小不比；是zlib时照常比；组数、记录数与别的文件的大小任何时候都要比（BUG-DOC-012）。
        参数: 无。返回: None。异常: 断言。"""
        written = '  vehicle_signals.mf4  6 groups, 21 records, 7,832 bytes  2026-07-03 15:59:06.000 ~ 15:59:09.500'
        actual = written.replace('7,832', '7,840')
        self.assertEqual(normalize(written, zlib_ng=True), normalize(actual, zlib_ng=True))
        self.assertNotEqual(normalize(written, zlib_ng=False), normalize(actual, zlib_ng=False))
        self.assertNotEqual(normalize(written, zlib_ng=True), normalize(written.replace('21 records', '22 records'), zlib_ng=True))
        self.assertNotEqual(normalize(written, zlib_ng=True), normalize(written.replace('06.000 ~', '06.001 ~'), zlib_ng=True))
        other = '  out.blf  22 frames, 1,024 bytes'
        self.assertNotEqual(normalize(other, zlib_ng=True), normalize(other.replace('1,024', '1,032'), zlib_ng=True))

    def test_marks_must_sit_on_a_code_block(self):
        """标记下一行不是代码块时报错，不能悄悄跳过一处要核对的输出。参数: 无。返回: None。异常: 断言。"""
        with self.assertRaises(ValueError):
            blocks(['<!-- convert-output -->', 'text without a fence'])

    def test_chapters_match_real_runs(self):
        """中英文章节里每个标记的输出都与实际运行一致；转换两章各至少十处、比对、解码导出与按信号改写各章各至少六处、MDF一章至少六处标记，防止标记被整体删掉而检查空转。
        参数: 无。返回: None。异常: 断言（列出不一致之处）。"""
        for path, least in [(item, 10) for item in CHAPTERS] + [(item, 6) for item in COMPARE_CHAPTERS + DECODE_CHAPTERS + EDIT_CHAPTERS + MDF_CHAPTERS]:
            with self.subTest(chapter=path.relative_to(ROOT).as_posix()):
                lines = path.read_text(encoding='utf-8').replace('\r\n', '\n').split('\n')
                self.assertGreaterEqual(len(blocks(lines)), least)
                problems = process(path, update=False)
                self.assertEqual(problems, [], '\n\n'.join(problems))


if __name__ == '__main__':
    unittest.main()

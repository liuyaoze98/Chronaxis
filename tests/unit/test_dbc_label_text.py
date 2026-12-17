"""FIX-RIGID-01/A1：DBC取值表中文文字按原始字节还原，不再是乱码（用户2026-12-10批准“先做第一优先”）。

运行时按cp1252读DBC，GBK中文“充电中”会读成“³äµçÖÐ”，写`mode == "充电中"`报“枚举字面量不在声明域”；
UTF-8中文里的部分字节（如“停”的0x81）还会被替换成“�”，无法从读出的文字还原。计划编译现在读一次文件字节，
按UTF-8、GBK（只接受GB2312常用字）还原取值表文字；西文cp1252文字（Über、°C）保持原样。
夹具只在临时目录生成DBC与BLF：状态信号Mode 3位，取值表 0 不充电、1 充电中、2 停止、3 Über；
20帧（100ms一帧）中第5—9帧为1（充电中），其余为0。
"""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from chronaxis import AnalysisPlan, AnalysisRunner
from chronaxis.planning.dbc_defaults import readable_label

HEAD = ['VERSION ""', '', 'NS_ :', '', 'BS_:', '', 'BU_: BMS', '',
        'BO_ 300 State: 8 BMS', ' SG_ Mode : 0|3@1+ (1,0) [0|7] "" BMS', '',
        'BA_DEF_ BO_  "GenMsgCycleTime" INT 0 65535;', 'BA_DEF_DEF_  "GenMsgCycleTime" 0;',
        'BA_ "GenMsgCycleTime" BO_ 300 100;']
LABELS = ('不充电', '充电中', '停止', 'Über')
CHARGING = range(5, 10)


def dbc_bytes(encoding):
    """按指定编码写出含取值表的DBC字节。参数: encoding为中文文字所用编码（gbk或utf-8）。
    返回: bytes；“Über”始终按cp1252写，模拟西文DBC文字。异常: 编码错误传播。"""
    head = '\n'.join(HEAD).encode('ascii') + b'\n'
    pairs = b' '.join(f'{code} "'.encode('ascii') + label.encode('cp1252' if label == 'Über' else encoding) + b'"'
                      for code, label in enumerate(LABELS))
    return head + b'VAL_ 300 Mode ' + pairs + b' ;\n'


class DBCLabelTextTests(unittest.TestCase):
    """还原规则、计划中的取值表、按中文文字写条件的运行结果，以及错误提示列出可选文字。"""

    def setUp(self):
        """在临时目录写GBK与UTF-8两份DBC及一份BLF。参数: 无。返回: None。异常: 缺可选CAN依赖时跳过。"""
        try:
            import can
        except ModuleNotFoundError as error:
            self.skipTest('缺可选CAN依赖: ' + error.name)
        self.temporary = TemporaryDirectory(prefix='dbc-label-text-')
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        for encoding in ('gbk', 'utf-8'):
            (self.root / f'{encoding}.dbc').write_bytes(dbc_bytes(encoding))
        with can.BLFWriter(str(self.root / 'state.blf')) as writer:
            for k in range(20):
                writer.on_message_received(can.Message(timestamp=1700000000.0 + k / 10, arbitration_id=300,
                    is_extended_id=False, channel=0, data=bytes([1 if k in CHARGING else 0]) + bytes(7)))

    def config(self, encoding, condition):
        """组成普通分析配置。参数: encoding选DBC；condition为持续时长计算的条件。返回: 配置字典。异常: 无。"""
        return dict(config_version=4, dataset=dict(name='labels'),
                    sources=[dict(paths=[str(self.root / 'state.blf')], dbc_by_channel={'1': str(self.root / f'{encoding}.dbc')})],
                    signals=[dict(name='mode', field=dict(frame_id=300, signal='Mode'), dtype='enum')],
                    calculations=[dict(name='charging', operation='duration', condition=condition)])

    def test_readable_label_rules(self):
        """GBK与UTF-8中文还原；ASCII、西文cp1252与无法还原的文字保持原样。参数: 无。返回: None。异常: 断言。"""
        self.assertEqual(readable_label(None, '³äµçÖÐ'), '充电中')
        self.assertEqual(readable_label('停止'.encode('utf-8'), '?'), '停止')
        self.assertEqual(readable_label('充电中'.encode('gbk'), '?'), '充电中')
        for text in ('Invalid', 'Über', '°C', '充电�'):
            self.assertEqual(readable_label(None, text), text)

    def test_plan_choices_are_readable_for_gbk_and_utf8(self):
        """两种编码的DBC在计划中都得到可读文字；UTF-8中被替换成“�”的字节也能还原。参数: 无。返回: None。异常: 断言。"""
        for encoding in ('gbk', 'utf-8'):
            with self.subTest(encoding=encoding):
                plan = AnalysisPlan.from_dict(self.config(encoding, 'mode == "充电中"'))
                labels = [label for _, label in plan.signals[0].definition.choices]
                self.assertEqual(labels, list(LABELS))

    def test_condition_on_chinese_label_runs(self):
        """按中文文字写的条件与按状态码判断的时长相同（5帧，0.5秒）。参数: 无。返回: None。异常: 断言。"""
        for encoding in ('gbk', 'utf-8'):
            with self.subTest(encoding=encoding):
                result = AnalysisRunner().run(AnalysisPlan.from_dict(self.config(encoding, 'mode == "充电中"')),
                                              work_dir=self.root / f'run-{encoding}')
                try:
                    rows = list(result.iter_calculations())
                finally:
                    result.close()
                self.assertAlmostEqual(rows[0].value, 0.5)

    def test_unknown_label_error_lists_choices(self):
        """写错文字时错误提示列出可选文字。参数: 无。返回: None。异常: 断言。"""
        with self.assertRaises(Exception) as caught:
            AnalysisPlan.from_dict(self.config('gbk', 'mode == "充电"'))
        # FIX-STATE-01起报错直接说明取值表中没有这段文字。
        self.assertIn("the value table has no text '充电'", str(caught.exception))
        self.assertIn("'充电中'", str(caught.exception))


if __name__ == '__main__':
    unittest.main()

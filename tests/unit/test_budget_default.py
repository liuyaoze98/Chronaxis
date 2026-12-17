"""BUG-PERF-005：内存预算默认值与超限报错的说明。

覆盖三件事：配置省略`execution.memory_budget_bytes`时计划采用1GiB；直接构造`ResourceBudget`的默认值与计划一致；
预算不够时报错保留原始字节数，并告诉用户当前预算是多少MiB、该改哪个配置项。
只构造计划和账本，不读取日志、不创建结果文件。device_label: school；liuyaoze。
"""

import unittest

from chronaxis import AnalysisPlan
from chronaxis.results.budget import DEFAULT_MEMORY_BUDGET_BYTES, ResourceBudget
from chronaxis.results.errors import BudgetExceededError


def _minimal_plan(execution=None):
    """构造只含一个内存来源、一个信号和一项积分的最小计划。

    参数: execution为可选的执行选项字典，None表示整段省略。
    返回: 已检查的AnalysisPlan。异常: 配置错误时原样传播。
    """
    # 照手册input-memory-minimal.yaml的写法：两行内存记录、一个功率信号、一项积分。
    raw = dict(config_version=4, dataset=dict(name='budget_default', domain=dict(start='0s', end='1s')),
               sources=[dict(source_type='memory', rows=[dict(time='0s', values=dict(power=2)),
                                                         dict(time='1s', values=dict(power=4))])],
               signals=[dict(name='power', field='power', unit='W', valid_for='3s')],
               calculations=[dict(name='energy', operation='integral', expr='power')])
    if execution is not None:
        raw['execution'] = execution
    return AnalysisPlan.from_dict(raw)


class BudgetDefaultTests(unittest.TestCase):
    """默认预算的取值与超限报错的文字。"""

    def test_default_is_one_gib_everywhere(self):
        """省略预算时计划、账本默认值都是1GiB；显式填写的值原样保留。参数: 无。返回: None。异常: 断言失败。"""
        self.assertEqual(DEFAULT_MEMORY_BUDGET_BYTES, 1024 ** 3)
        self.assertEqual(ResourceBudget().memory_budget_bytes, DEFAULT_MEMORY_BUDGET_BYTES)
        # 整段execution省略、只写其他执行选项两种写法都落到同一个默认值。
        self.assertEqual(_minimal_plan().execution.memory_budget_bytes, DEFAULT_MEMORY_BUDGET_BYTES)
        self.assertEqual(_minimal_plan(dict(process_count=1)).execution.memory_budget_bytes,
                         DEFAULT_MEMORY_BUDGET_BYTES)
        # 用户写了原来的256MiB仍按写的执行，不被默认值覆盖。
        self.assertEqual(_minimal_plan(dict(memory_budget_bytes=268435456)).execution.memory_budget_bytes,
                         268435456)

    def test_over_budget_message_names_the_setting(self):
        """超限报错保留原始字节数，并写出当前MiB与要改的配置项；账本不变。参数: 无。返回: None。异常: 断言失败。"""
        budget = ResourceBudget(268435456)
        budget.reserve_ram(268435000)
        with self.assertRaises(BudgetExceededError) as caught:
            budget.reserve_ram(1000)
        message = str(caught.exception)
        # 前半句是原有的排查信息，后半句是给用户的修改办法。
        self.assertIn('Estimated analysis RAM exceeds the budget: 268435000+1000>268435456', message)
        self.assertIn('The memory budget of 256 MiB', message)
        self.assertIn('execution.memory_budget_bytes', message)
        # 失败的申请不入账，已有的预约保持原值。
        self.assertEqual(budget.ram_bytes, 268435000)


if __name__ == '__main__':
    unittest.main()

"""按独立文件模板的声明顺序汇总同一业务指标。只在请求 --total 时使用。"""

from dataclasses import dataclass
import json
import math
from pathlib import Path


def _semantics(spec):
    """比较业务绑定、计算指令、时间范围及解码选项。单文件路径和展示格式可不同。"""
    settings = {key: value for key, value in spec.items()
                if key not in ('path', 'dbc', 'table_format', '_database', 'inputs')}
    if 'inputs' in spec:
        settings['input_options'] = [{k:v for k,v in item.items() if k != 'path'} for item in spec['inputs']]
    return Path(spec['dbc']).resolve(), json.dumps(settings, sort_keys=True, allow_nan=False)


@dataclass(frozen=True)
class FastTotals:
    """在开始读文件前冻结可求和的指标，以及这些指标应当来自哪些任务。"""

    members: tuple
    metrics: tuple

    @classmethod
    def from_specs(cls, specs, *, template):
        """specs 为按模板输入顺序排列的 job_id→fast 声明。返回只读求和计划。

        只接受同模板、可核实相同绑定和累计口径的不同文件。失败发生在任务分派前。
        """
        if template is not True:
            raise ValueError('--total only supports independent files from one analysis template')
        if not specs:
            raise ValueError('--total has no expected files')
        first = next(iter(specs.values()))
        expected = _semantics(first)
        metrics = tuple((item['name'], item['unit']) for item in first['metrics'])
        if not metrics or len(metrics) != len({name for name, _ in metrics}):
            raise ValueError('A batch total needs calculations without duplicates')
        files = set()
        for job, spec in specs.items():
            if _semantics(spec) != expected:
                raise ValueError(f'{job} differs from the first file in DBC, bindings, formulas, direction or time basis')
            path = Path(spec['path']).resolve()
            if path in files:
                raise ValueError(f'{job} picked the same input file twice')
            files.add(path)
        return cls(tuple(specs), metrics)

    def finish(self, outcomes):
        """按计算项和方向桶分别求和。失败/取消/未运行任务须显式写为 None。

        outcomes 的正常值是 worker 返回的未舍入行。成员或行不符合计划属于协议错误。
        数值缺失导致该项总计不可用。有限加数之和溢出时抛出 OverflowError。
        """
        if set(outcomes) != set(self.members):
            raise ValueError('The batch results do not match the file list frozen before the start')
        schema = dict(self.metrics)
        sums = dict.fromkeys(schema, 0.0)
        unavailable = {}
        partial = {}  # 有成员为部分有效的计算项 → 成员给出的原因集合
        for job in self.members:
            rows = outcomes[job]
            if rows is None:
                for name in schema:
                    unavailable[name] = 'member_not_completed'
                continue
            seen = set()
            for row in rows:
                name = row['name']
                if name not in schema or name in seen or row['unit'] != schema[name]:
                    raise ValueError(f'{job} returned an unknown, repeated or wrong-unit calculation {name}')
                seen.add(name)
                value = row['value']
                if value is None and row['status'] == 'indeterminate':
                    unavailable.setdefault(name, 'member_value_unknown')
                elif row['status'] not in ('complete', 'partial') or type(value) not in (float, int):
                    raise ValueError(f'{job}: {name} value does not match its status')
                elif not math.isfinite(value) or float(value) != value:
                    raise ValueError(f'{job}: {name} cannot be held exactly as a finite float64')
                else:
                    sums[name] += value
                    # 成员排除了无效帧时总计仍可相加，但只能算部分有效（FIX-INVALID-01/E2）。
                    if row['status'] == 'partial':
                        partial.setdefault(name, set()).add(row['reason'])
            if seen != schema.keys():
                raise ValueError(f'{job} is missing an expected calculation')
        result = []
        for name, unit in self.metrics:
            reason = unavailable.get(name)
            value = None
            if reason is None:
                value = sums[name]
                if not math.isfinite(value):
                    raise OverflowError(f'Batch total {name} overflowed')
            status = 'indeterminate' if reason is not None else 'partial' if name in partial else 'complete'
            if reason is None and name in partial:
                # 有成员排除了无效帧时沿用该原因，否则为帧间隔超过有效期（FIX-RIGID-02/D1）。
                reason = 'invalid_frames_excluded' if 'invalid_frames_excluded' in partial[name] else 'data_gaps'
            result.append(dict(name=name, unit=unit, value=value, status=status, reason=reason))
        return result

# `chronaxis.batch.api`

执行一份批量计划，并返回每个任务的状态和结果目录。任务按同一套AnalysisRunner接口运行；批量报告写出失败时，异常上的batch_report仍可用于查看已完成的任务和关闭资源。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[BatchPlan](chronaxis.batch.models.md#api-BatchPlan)、[BatchReport](chronaxis.batch.models.md#api-BatchReport)、[BatchRunner](chronaxis.batch.runner.md#api-BatchRunner)、[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)

## 对象导航

|对象|用途|
|---|---|
|[`run_batch`](#api-run_batch)|执行一批独立分析并写出批量报告。使用spawn工作进程，各任务单独加载、分析、发布和清理；在Python脚本的main保护内调用。|
|[`_published`](#api-_published)|补上已经写出的文件。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from dataclasses import replace
from pathlib import Path
from .models import BatchPlan, BatchReport
from .runner import BatchRunner
from .publication import html_report_path, write_batch_report
```

</details>

<a id="api-run_batch"></a>
## `run_batch`

执行一批独立分析并写出批量报告。使用spawn工作进程，各任务单独加载、分析、发布和清理；在Python脚本的main保护内调用。

```python
run_batch(plan: BatchPlan, output_dir, *, process_count: int | None=None, cancel_event=None, device_label='pending', report: bool=True)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`plan`|[BatchPlan](chronaxis.batch.models.md#api-BatchPlan)|是|无|位置或关键字。指定要执行的批量任务及调度设置。传入load_batch_plan("batch.yaml")取得的BatchPlan，不能直接传文件名或普通分析计划。|
|`output_dir`|str &#124; [Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。可重复使用的批量结果目录；任务子目录带本批时间后缀，已有结果保持。实际路径从报告读取。|
|`process_count`|int &#124; None|否|None|仅关键字。覆盖本次分析工作进程数。填正整数，例如4；None沿用BatchPlan.process_count，不修改原计划。|
|`cancel_event`|[threading.Event](https://docs.python.org/3.12/library/threading.html#event-objects) &#124; None|否|None|仅关键字。可选取消标记；None表示没有。其他线程调用set()后停止派发新任务，正在执行的任务继续收尾。|
|`device_label`|str|否|'pending'|仅关键字。产出记录的设备标签，接受任意非空文本，如lab-pc或试验台一号；省略时使用pending。标签不参与计算，也不根据文件路径猜测。|
|`report`|bool|否|True|仅关键字。是否写HTML报告：批量一份（路径见返回值的html_report），各任务照自己的配置各一份；False时两层都不写。|

### 返回说明

批量报告（BatchReport）：report_path是本次实际写出的批量报告文件，每个任务的manifest_path是它的运行清单。失败或取消的任务照实记在报告里，整批状态见status。

### 异常说明

TypeError：plan不是BatchPlan或取消对象类型不合法。ValueError：并发/后端/任务声明不合法。目录创建、调度或报告发布失败按具体异常类型抛出；若已产生报告，异常batch_report保存实际进度，调用者仍须close处理cleanup_pending。单任务失败通常保存在报告jobs中，不作为整个函数抛错。见[按阶段处理错误](../troubleshooting.md#api-errors)。 worker构造期间KeyboardInterrupt且清理未完成时，原异常还可带batch_worker_cleanup_owner；未完成构造的worker可能不在报告任务中，须对实际存在的该对象重试close。

### 调用示例

```python
from chronaxis import load_batch_plan, run_batch

def main():
    # 先准备batch.yaml；batch-output可以已有结果。
    report = run_batch(load_batch_plan("batch.yaml"), "batch-output")
    try:
        print(report.report_path)
    finally:
        report.close()

if __name__ == "__main__":
    main()
```

源码：[`src/chronaxis/batch/api.py:14`](../../../src/chronaxis/batch/api.py#L14)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_published"></a>
## `_published`

补上已经写出的文件。

```python
_published(batch: BatchReport, path: Path) -> BatchReport
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`batch`|[BatchReport](chronaxis.batch.models.md#api-BatchReport)|是|无|位置或关键字。批量结果；path (Path): 已经写出的汇总JSON，HTML报告先于它写出。|
|`path`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。path (Path): 已经写出的汇总JSON，HTML报告先于它写出。|

### 返回说明

带两个路径的BatchReport。

### 异常说明

无。

返回类型：[BatchReport](chronaxis.batch.models.md#api-BatchReport)。

源码：[`src/chronaxis/batch/api.py:58`](../../../src/chronaxis/batch/api.py#L58)（行号对应 Chronaxis 0.7.0 源码）。

# chronaxis.run_batch

使用`from chronaxis import run_batch`导入。本页只列直接公开成员与必要的构造/上下文协议；内部实现见[模块参考](../reference/chronaxis.batch.api.md)。

返回[公开API索引](../api.md)。参数表中的类型可跳转到定义；先核对必填、默认值与返回/异常说明。

## 成员导航

- [`run_batch`](#api-run_batch)

<a id="api-run_batch"></a>
## `run_batch`

执行一批独立分析并写出批量报告。使用spawn工作进程，各任务单独加载、分析、发布和清理；在Python脚本的main保护内调用。

```python
run_batch(plan: BatchPlan, output_dir, *, process_count: int | None=None, cancel_event=None, device_label='pending', report: bool=True)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`plan`|[BatchPlan](BatchPlan.md#api-BatchPlan)|是|无|位置或关键字。指定要执行的批量任务及调度设置。传入load_batch_plan("batch.yaml")取得的BatchPlan，不能直接传文件名或普通分析计划。|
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

# chronaxis.BatchRunner

使用`from chronaxis import BatchRunner`导入。本页只列直接公开成员与必要的构造/上下文协议；内部实现见[模块参考](../reference/chronaxis.batch.runner.md)。

返回[公开API索引](../api.md)。参数表中的类型可跳转到定义；先核对必填、默认值与返回/异常说明。

## 成员导航

- [`BatchRunner`](#api-BatchRunner)
- [`BatchRunner.__init__`](#api-BatchRunner-__init__)
- [`BatchRunner.run`](#api-BatchRunner-run)

<a id="api-BatchRunner"></a>
## `BatchRunner`

通过有限spawn工作进程执行独立任务；同一任务的连续文件保持原顺序。

```python
BatchRunner(process_count=1, *, fail_fast=False, backend=None)
```


源码：[`src/chronaxis/batch/runner.py:119`](../../../src/chronaxis/batch/runner.py#L119)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-BatchRunner-__init__"></a>
### `BatchRunner.__init__`

配置调度。

```python
BatchRunner.__init__(process_count=1, *, fail_fast=False, backend=None)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`process_count`|int|否|1|位置或关键字。控制最多启动几个分析工作进程。填正整数，例如4；默认1。任务少于该值时按任务数启动，空批次不启动。此数量不包含调度主进程和CAN读取子进程。|
|`fail_fast`|bool|否|False|仅关键字。False时某任务失败仍继续尝试后续任务；True时发现失败后停止启动新任务，但等待已启动任务收尾。|
|`backend`|str &#124; None|否|None|仅关键字。`auto`按整份计划选择reference或numpy，不预读或试跑；`reference`和`numpy`固定使用对应数值实现。None沿用计划设置。详见[运行参数](../execution.md)。|

#### 返回说明

不返回值。只记下同时运行的进程数、遇错是否停止和后端选择；创建时不启动工作进程，也不读取输入。

#### 异常说明

类型、范围或计算后端无效。构造时不读取业务数据，也不启动工作进程。

本函数直接报告的具体错误：

- `ValueError`：`process_count must be a positive int` - `TypeError`：`fail_fast must be bool`

源码：[`src/chronaxis/batch/runner.py:122`](../../../src/chronaxis/batch/runner.py#L122)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-BatchRunner-run"></a>
### `BatchRunner.run`

运行独立任务，原声明顺序返回报告。

```python
BatchRunner.run(jobs, output_dir, *, cancel_event=None, device_label='pending', report: bool=True) -> BatchReport
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`jobs`|tuple|是|无|位置或关键字。提供BatchJob元组，例如load_batch_plan("batch.yaml").jobs；每项含独立分析的ID与计划，顺序决定报告排列。|
|`output_dir`|str &#124; [Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。可重复使用的批量结果目录；任务子目录带本批时间后缀，已有结果保持。实际路径从报告读取。|
|`cancel_event`|[threading.Event](https://docs.python.org/3.12/library/threading.html#event-objects) &#124; None|否|None|仅关键字。可选取消标记；None表示没有。其他线程调用set()后停止派发新任务，正在执行的任务继续收尾。|
|`device_label`|str|否|'pending'|仅关键字。产出记录的设备标签，接受任意非空文本，如lab-pc或试验台一号；省略时使用pending。标签不参与计算，也不根据文件路径猜测。|
|`report`|bool|否|True|仅关键字。report (bool): False时各任务不写HTML报告，随后写汇总文件时也不写批量的HTML报告。|

#### 返回说明

批量报告（BatchReport），任务顺序与传入的jobs相同；每个任务的manifest_path是它实际写出的运行清单。本方法不写批量报告文件，所以report_path为None。有任务清理没有完成时，可以调用报告的close()重试。

#### 异常说明

声明/路径错误在创建工作进程前拒绝；工作进程调度器等基础设施错误收尾后传播，产生报告时附batch_report。若Ctrl+C发生于worker构造且清理仍未完成，原KeyboardInterrupt附batch_worker_cleanup_owner传播；这个未构造完的worker可能不在报告任务中，需要保留恢复对象并重试close。已清理Ctrl+C仍按正常取消流程返回报告。

本函数直接报告的具体错误：

- `TypeError`：`Batch jobs must be a tuple of BatchJob` - `ValueError`：`Batch job_id values must be unique, also ignoring case` - `TypeError`：`cancel_event must be a threading.Event` - `ValueError`：`device_label must be non-empty text`

#### 副作用说明

最多同时启动process_count个工作进程，每个任务各自写出结果。设置cancel_event后，还没派发的任务不再启动，已在运行的任务照常完成。

返回类型：[BatchReport](BatchReport.md#api-BatchReport)。

源码：[`src/chronaxis/batch/runner.py:135`](../../../src/chronaxis/batch/runner.py#L135)（行号对应 Chronaxis 0.7.0 源码）。

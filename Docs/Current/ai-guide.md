# 把当前版本交给 AI 使用

让AI生成配置或Python代码时，先提供AI指南的README，再按任务查示例、配置字段或公开API。根据你已经拥有的文件选择入口：

|已有内容|如何打开指南|
|---|---|
|项目源码|直接打开 `Docs/AI/README.md`；英文版为 `Docs/AI/en/README.md`。保留仓库目录结构，即可跟随链接阅读和查询，不需要下载、构建或导出资料。|
|离线HTML手册或安装包附带的Markdown手册|直接打开与手册一起提供的[中文指南](_build/html/ai-guide/README.md)或[英文指南](_build/html/ai-guide/en/README.md)，文件已展开，无需再取ZIP。|
|只有已安装的Chronaxis包|用下面的命令查看README路径，然后直接用编辑器打开或交给AI。用户手册用`python -m chronaxis manual`查看首页路径。|

```text
python -m chronaxis guide
python -m chronaxis guide --language en
```

命令只显示路径，不生成或解压文件。安装目录中的 `chronaxis/guide` 已包含说明、字段参考和示例。运行示例时，把结果保存到自己的工作目录。

如需另存完整离线副本，可选用 `python -m chronaxis guide --output my-guide.zip`；目标须为新文件，ZIP始终包含中英两版。日常阅读不需要这一步。

阅读指南无需安装Chronaxis；查询脚本只使用Python标准库（按关键词查DBC信号的`lookup.py dbc`除外，它需要已安装Chronaxis的Python）。实际运行分析示例时，使用已安装项目依赖的环境。先按任务索引选取匹配示例，核对输入、时间单位与预期结果，再换成自己的数据；会影响结果的信息缺失时先补齐。

按指南工作的AI会分步和你确认，你已经在请求里写明的内容不会再问：

1. 用哪些日志和DBC文件、多个日志是不是同一次连续记录。AI只用你指定的文件，不会在电脑上自行搜索。
2. 用DBC里的哪些信号。AI只读DBC列出候选，不读日志内容来猜信号含义、电流方向或状态码。
3. 计算口径：条件、表达式（含正负号）、单位、积分起点、边界与无效值怎样处理。
4. 交付配置。你只要配置时到此为止；你要求结果或同意运行后，AI才运行，报错时先说明再改。

进程数只影响速度，不影响结果。任务示例里写的进程上限可以保留；需要提速时，同一ASC、BLF或MF4报文来源的连续分卷可用 `execution.process_count: 4`，独立试验用批量根级 `process_count: 4`、子任务保持1；CSV、内存或多来源计划只能用1。完整规则见[执行配置](execution.md)。

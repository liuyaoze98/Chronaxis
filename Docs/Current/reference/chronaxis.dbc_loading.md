# `chronaxis.dbc_loading`

集中加载DBC文本，不进入第三方持久缓存入口。

调用方负责导入cantools、复用数据库和校验文件身份；这里使用公开load接口，
保留load_file无缓存分支的格式、编码和解析默认值，不读取缓存环境变量。
计划编译另用load_dbc_with_labels：同一次读取额外取出取值表文字的原始字节，供还原中文文字。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 对象导航

|对象|用途|
|---|---|
|[`load_dbc_file`](#api-load_dbc_file)|按文件后缀打开一次文本并交给调用方持有的cantools解析。|
|[`_parse`](#api-_parse)|两个加载入口共用的唯一一次官方load调用，参数固定。|
|[`load_dbc_with_labels`](#api-load_dbc_with_labels)|读一次文件字节，得到与load_dbc_file相同的数据库，并取出取值表文字的原始字节（FIX-RIGID-01/A1）。|

<a id="api-load_dbc_file"></a>
## `load_dbc_file`

按文件后缀打开一次文本并交给调用方持有的cantools解析。

```python
load_dbc_file(path, cantools)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`path`|str &#124; os.PathLike[str]|是|无|位置或关键字。调用方提供的数据库文件路径；按后缀选择格式，dbc/sym 使用 cp1252，其他后缀使用 UTF-8，解码错误替换。只打开并读取一次，不把未知后缀改成自动探测。|
|`cantools`|types.ModuleType|是|无|位置或关键字。调用方已导入的 cantools 模块；使用其公开 database.load 解析已打开的文本流，不调用可读取 CANTOOLS_CACHE_DIR 的 load_file 缓存入口。|

### 返回说明

cantools.database.load 返回的数据库；保留 frame_id_mask=None、prune_choices=False、strict=True 以及该接口的默认排序和其他解析参数。

### 异常说明

文件打开、格式识别、解析及关闭错误原样传播。不会读取缓存环境变量、进入 diskcache、修改进程环境或保存数据库副本；调用方负责数据库复用和输入身份检查。

源码：[`src/chronaxis/dbc_loading.py:13`](../../../src/chronaxis/dbc_loading.py#L13)（行号对应 Chronaxis 0.4.0 源码）。

<a id="api-_parse"></a>
## `_parse`

两个加载入口共用的唯一一次官方load调用，参数固定。

```python
_parse(stream, database_format, cantools)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`stream`|io.TextIOBase|是|无|位置或关键字。已按格式解码的DBC文本流；交给cantools公开load解析一次。|
|`database_format`|str|是|无|位置或关键字。文件后缀给出的格式名，如dbc、sym。|
|`cantools`|types.ModuleType|是|无|位置或关键字。调用方已导入的cantools模块。|

### 返回说明

数据库。

### 异常说明

解析错误原样传播。不启用缓存、不放宽严格检查。

源码：[`src/chronaxis/dbc_loading.py:27`](../../../src/chronaxis/dbc_loading.py#L27)（行号对应 Chronaxis 0.4.0 源码）。

<a id="api-load_dbc_with_labels"></a>
## `load_dbc_with_labels`

读一次文件字节，得到与load_dbc_file相同的数据库，并取出取值表文字的原始字节（FIX-RIGID-01/A1）。

```python
load_dbc_with_labels(path, cantools)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`path`|str &#124; os.PathLike[str]|是|无|位置或关键字。DBC路径；读一次字节，文本解析与load_dbc_file相同，另取VAL_文字原始字节。|
|`cantools`|types.ModuleType|是|无|位置或关键字。调用方已导入的cantools模块。|

### 返回说明

(数据库, 文字表)。文字表以(报文原始ID, 信号名)为键，值为{整数码: 原始字节}；非DBC格式为空dict。

### 异常说明

文件打开、解析错误原样传播。

### 流程说明

字节按与load_dbc_file相同的编码、非法字节替换和换行处理交给cantools，解析结果不变；cp1252读法会把GBK/UTF-8中文写成乱码，UTF-8里的部分字节还会被替换成“�”，事后无法还原，所以另按字节取出VAL_文字，供计划编译还原成可读文字。只供计划编译使用；运行时读取仍用load_dbc_file。

源码：[`src/chronaxis/dbc_loading.py:45`](../../../src/chronaxis/dbc_loading.py#L45)（行号对应 Chronaxis 0.4.0 源码）。

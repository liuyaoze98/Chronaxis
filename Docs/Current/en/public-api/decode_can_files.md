# chronaxis.decode_can_files

Import this object from `chronaxis`. This page covers its directly public members and necessary construction/context protocols. See the [Chinese implementation reference](../../reference/chronaxis.can_decode.md) for internal implementation.

<a id="api-decode_can_files"></a>
## `decode_can_files`

Decode CAN log files with a DBC or by bytes and bits and write the signals of all frames into one CSV (a pair of seconds and value columns per signal), plus a signal list and a record; or into one MF4 file. No analysis is done and the frames are not changed. The same function runs behind `chronaxis can decode`; see [Exporting decoded CAN frames to CSV](../frame-decode.md).

```python
decode_can_files(inputs: 'str | Path | list[str | Path]', output: 'str | Path', *, dbc_by_channel: 'dict | None'=None, name: 'str | None'=None, messages: 'list[str | int] | None'=None, signals: 'list[dict] | None'=None, values: 'str | None'=None, datetime: 'bool | None'=None, ranges: 'list[str | dict] | None'=None, ids: 'list[str | int] | None'=None, exclude_ids: 'list[str | int] | None'=None, channels: 'list[int | str] | None'=None, file_merge: 'str | None'=None, channel_map: 'dict | list[str] | None'=None, time_shift: 'dict | list[str] | None'=None, process_count: 'int | None'=None, check_cancel: 'Callable[[], None] | None'=None, format: 'str | None'=None, report: bool=True) -> DecodeResult
```

| Name | Type | Required | Default | Purpose, choices, and effect |
|---|---|---|---|---|
|`inputs`|str &#124; [Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path) &#124; list[str &#124; [Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)]|Yes|No default|One decode config file (.yaml/.yml/.json), in which case everything else is written in the config file and no other argument may be given; or the ASC, BLF and MF4 files, folders or wildcards to decode (raw frame CSV needs a column mapping and works only with a config file).|
|`output`|str &#124; [Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|Yes|No default|Result folder, created when missing. The table NAME.csv (split into NAME_p1.csv, ... and NAME_g1.csv, ... above the Excel limits), NAME_signals.csv and decode_record_<time>.txt are written into it; with format mf4 the files are NAME.mf4 and the record. Existing files are not overwritten.|
|`dbc_by_channel`|dict &#124; None|No|None|Keyword only. The DBC of each channel, for example {'1': 'car.dbc'}; channels are counted after channel_map and several channels may be given. Can be left out when only bits signals are decoded. None (default) means no DBC.|
|`name`|str &#124; None|No|None|Keyword only. Output file name without extension. None (default) uses the name of the first input file. The signal list of a CSV export is written as NAME_signals.csv.|
|`messages`|list[str &#124; int] &#124; None|No|None|Keyword only. Export all signals of these messages; each item is a frame ID such as '0x1E5' or 485. When messages and signals are both None, all signals of all messages that the DBC defines and the files contain are exported.|
|`signals`|list[dict] &#124; None|No|None|Keyword only. Also export these single signals: a DBC signal as {'frame_id': ..., 'signal': ...}, a bits signal as {'name': ..., 'frame_id': ..., 'bits': {...}} (a position of more than 8 bytes, at most 64, is written as bytes such as '04 05 06') with optional channel and unit. channel may be left out when one channel has a DBC. None (default) means no single signals.|
|`values`|str &#124; None|No|None|Keyword only. What to write: 'physical' physical values (used when None), 'choices' the value-table text for signals with a value table, or 'raw' the codes; the headers of the value columns then end in raw, so that they are read as raw codes when the table is written back. For CSV only: an MF4 file holds all of them.|
|`datetime`|bool &#124; None|No|None|Keyword only. True adds a date-and-time column before the value of each signal; the source must have a date. None or False writes only the seconds. For CSV only: an MF4 file records its start time.|
|`ranges`|list[str &#124; dict] &#124; None|No|None|Keyword only. At most one time range to decode, written like the ranges of convert_can_files (a text START~END or a dictionary with start and end), without a name. None (default) decodes the whole input.|
|`ids`|list[str &#124; int] &#124; None|No|None|Keyword only. Read only these frame IDs, written like the ids of convert_can_files. None (default) means no ID filter.|
|`exclude_ids`|list[str &#124; int] &#124; None|No|None|Keyword only. Do not read these frame IDs, written like ids. None (default) excludes nothing.|
|`channels`|list[int &#124; str] &#124; None|No|None|Keyword only. Read only these channels (from 1, counted after channel_map). None (default) means no channel filter.|
|`file_merge`|str &#124; None|No|None|Keyword only. How several input files are joined in time, the same as in convert_can_files: 'merge_by_time' (used when None), 'strict_validation' or 'move_to_follow'.|
|`channel_map`|dict &#124; list[str] &#124; None|No|None|Keyword only. Put the frames of a file on another channel, written like the channel_map of convert_can_files. None (default) means no mapping.|
|`time_shift`|dict &#124; list[str] &#124; None|No|None|Keyword only. Move all frame times of a file, written like the time_shift of convert_can_files. None (default) means no shift.|
|`process_count`|int &#124; None|No|None|Keyword only. Maximum processes for reading ASC; a positive integer. None uses the config value, or 1.|
|`check_cancel`|Callable[[], None] &#124; None|No|None|Keyword only. Optional callback without arguments that is called while reading and writing; raising an exception stops the run, and the temporary files and written files are deleted.|
|`format`|str &#124; None|No|None|Keyword only. What to write: 'csv' (used when None) or 'mf4'. In the MF4 the signals of one message share a time axis; the codes, the scaling, the units and the value tables are all in the file, so there is no signal list.|
|`report`|bool|No|True|Keyword only. True (default) also writes an HTML report, decode_report_<time>.html, for people to open in a browser; False writes none. A failed decode writes no report.|

Returns a [DecodeResult](DecodeResult.md#api-DecodeResult): the value files, the signal list (None for MF4), the record path, and the record's content as a dictionary.

Raises `PlanValidationError` for invalid arguments or configuration (two kinds of output in one configuration, a message or signal not in the DBC, an unknown `values`, a bits signal without a name or with a repeated name, `datetime` with a source that has no date, files of the same name already in the result folder), reported before anything is written; `ValueError` when the time range has no frames, when no chosen signal ever gets a value, or when the source content is not supported; `OSError` when reading or writing fails. Before any exception leaves the function, the temporary data and the files written so far are deleted.

Side effects: reads the input files; writes the value table `NAME.csv` (split into several files above the Excel limits) and the signal list `NAME_signals.csv`, or one `NAME.mf4`, and one text record `decode_record_<time suffix>.txt` into `output`.

```python
from chronaxis import decode_can_files

if __name__ == "__main__":
    result = decode_can_files(["data/can/signals/vehicle.asc"], "result-folder", name="raw_codes", messages=["0x1E5"], values="raw",
                              dbc_by_channel={"1": "data/can/signals/vehicle.dbc"})
    print([path.name for path in result.tables], result.signals.name)
```

## Source locations

- [`src/chronaxis/can_decode.py:113`](../../../../src/chronaxis/can_decode.py#L113) — line number in the Chronaxis 0.7.0 source.

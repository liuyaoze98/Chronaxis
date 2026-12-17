# chronaxis.convert_can_files

Import this object from `chronaxis`. This page covers its directly public members and necessary construction/context protocols. See the [Chinese implementation reference](../../reference/chronaxis.can_convert.md) for internals. Return to the [public API index](../api.md). Check required parameters, defaults, returns, and exceptions before calling.

<a id="api-convert_can_files"></a>
## `convert_can_files`

Convert CAN log files to ASC, BLF or frame CSV, optionally cutting time ranges or keeping only some frames by message ID or channel. No analysis is done and no DBC is needed. The same function runs behind `chronaxis can convert`; see [Converting log files](../frame-convert.md).

```python
convert_can_files(inputs: 'str | Path | list[str | Path]', output: 'str | Path', *, name: 'str | None'=None, format: 'str | None'=None, merge: bool=False, file_merge: 'str | None'=None, ranges: 'list[str | dict] | None'=None, ids: 'list[str | int] | None'=None, exclude_ids: 'list[str | int] | None'=None, channels: 'list[int | str] | None'=None, channel_map: 'dict | list[str] | None'=None, time_shift: 'dict | list[str] | None'=None, process_count: 'int | None'=None, check_cancel: 'Callable[[], None] | None'=None) -> ConvertResult
```

| Name | Type | Required | Default | Purpose, choices, and effect |
|---|---|---|---|---|
|`inputs`|str &#124; [Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path) &#124; list[str &#124; [Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)]|Yes|No default|Positional or keyword. Input files, folders or wildcards (ASC and BLF may be mixed; a single file is fine), or one conversion configuration file (`.yaml`, `.yml`, `.json`). With a configuration file, `name`, `format`, `merge`, `ranges`, `ids`, `exclude_ids` and `channels` belong in the file and may not be passed here.|
|`output`|str &#124; [Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|Yes|No default|Positional or keyword. Result folder, created if missing. Converted files are written directly into it; existing files are never overwritten.|
|`name`|str &#124; None|No|None|Keyword only. Output file name without extension (added for the format). With several source files written separately it must contain `{source}` (each source file name); with several ranges it must contain `{range}` (the range name).|
|`format`|str &#124; None|No|None|Keyword only. `'asc'`, `'blf'` or `'csv'`. When omitted, all-ASC input is written as ASC and all-BLF input as BLF; required when the input is mixed.|
|`merge`|bool|No|False|Keyword only. False writes one file per source file that has frames in range; True combines everything into one file.|
|`ranges`|list[str &#124; dict] &#124; None|No|None|Keyword only. Time ranges to cut. Each item is a `--range` text `[name=]start~end` or a dictionary with `name`, `start` and `end`; the start is included, the end is not, and an omitted or empty side has no limit. Write times the way the file records them: date and time for files with dates (e.g. `2026-07-03 04:02:30.5`), time of day or numeric timestamps for raw CAN CSV, and for ASC and BLF also the frame seconds `file@seconds` (seconds alone with a single input file). Without am/pm the 24-hour clock applies, with am/pm the 12-hour clock; times are compared with the date and time recorded in the file.|
|`ids`|list[str &#124; int] &#124; None|No|None|Keyword only. Write only these message IDs. Each item is an ID (`'0x1E5'` hexadecimal, `'485'` or `485` decimal) or a range `'0x100-0x1FF'` (both ends included). A standard and an extended frame with the same value both match. Error frames have no ID and are not written when `ids` is given. Omitted: no selection by ID.|
|`exclude_ids`|list[str &#124; int] &#124; None|No|None|Keyword only. Do not write these message IDs, written like `ids`; applied after `ids`. Error frames are not affected.|
|`channels`|list[int &#124; str] &#124; None|No|None|Keyword only. Write only frames of these channels, counted from 1, after any channel_map. Omitted: no selection by channel.|
|`process_count`|int &#124; None|No|None|Keyword only. Maximum number of processes for reading ASC; omitted uses the configuration (1 without one).|
|`check_cancel`|Callable[[], None] &#124; None|No|None|Keyword only. Optional callback without arguments, called during reading and writing; raising an exception stops the conversion and removes its temporary files.|
|`file_merge`|str &#124; None|No|None|Keyword only. How several source files are joined in time (VOLUME-JOIN-01): 'merge_by_time' sorts all frames by time (used when omitted); 'strict_validation' reads them in the given order and stops when a file starts before the previous one ends; 'move_to_follow' moves each later file as a whole so its first frame comes 1 microsecond after the last frame of the file before it.|
|`channel_map`|dict &#124; list[str] &#124; None|No|None|Keyword only. Put the frames of a file on another channel (CHANNEL-MERGE-01): {'B.blf': 2} puts all frames of B.blf on channel 2 (the file may have only one channel); {'B.blf': {1: 3, 2: 4}} maps each channel and leaves other channels unchanged. New channels are 1 to 255. Files are given by name, by path when names repeat, or with * and ? wildcards. A list in command-line form ['B.blf=2', 'B.blf:1=3'] is accepted too. Omitted: no mapping.|
|`time_shift`|dict &#124; list[str] &#124; None|No|None|Keyword only. Move all frame times of a file (CHANNEL-MERGE-01): {'B.blf': '-0.35s'}, with the unit s, ms, us or ns; analysis and written times move together, the same way as move_to_follow. A list ['B.blf=-0.35s'] is accepted too. Omitted: no shift.|

Returns a [ConvertResult](ConvertResult.md#api-ConvertResult): the written files, the conversion record path, how the files were joined, and the record's content as a dictionary.

Raises `PlanValidationError` for invalid parameters or configuration (name, time forms, ranges, format, ID or channel forms, missing files, a file of the same name already in the result folder), reported before anything is written; `ValueError` when a range contains no frames (listing the first and last times recorded in the files), when nothing is left after filtering (listing the IDs and channels actually in the files), or when the content cannot be converted by direct export; `OSError` for read or write failures. Before any exception is raised, the temporary files and any files already moved into the result folder are removed.

Side effects: reads the input files (only the first frame of each file to convert range times, then the frames in range); writes the converted files and one text conversion record `conversion_record_<time suffix>.txt` into `output`.

```python
from chronaxis import convert_can_files

if __name__ == "__main__":
    result = convert_can_files(["C:/data/can_*.asc"], "result-folder", name="{source}_joined", ids=["0x1E5"])
    print(result.files, result.record)
    print([item["frames"] for item in result.details["outputs"]])
```

## Source locations

- [`src/chronaxis/can_convert.py:102`](../../../../src/chronaxis/can_convert.py#L102) — line number in the Chronaxis 0.5.0 source.

# Chronaxis 0.5.0

[中文](release-notes-0.5.0.md)

> This document describes the changes since 0.4.0: configuration and result-reading scripts to update before upgrading, results that can differ without configuration changes, new features, fixes, performance measurements, known issues, supported platforms and dependencies, and how to install.

This release adds the frame file conversion command `chronaxis can convert`, which converts formats, cuts time ranges, keeps only some messages, and combines files that were recorded separately per channel. Raw frame export now reads and writes files directly: on ten real recording files (9.35 million frames in total), export, resampling and time-range cuts drop from hours to between about ten seconds and a little over a minute. All program messages, errors and result files are now in English. How several files follow each other in time is now chosen with three clearly named values. Python 3.14 and 3.15 are supported. Under the [version policy](versioning.md), a 0.x release that adds features and contains incompatible changes raises the minor version, so this release is 0.5.0. Analysis configurations still use the integer `config_version: 4`, but a few configuration entries and result-reading scripts need changes; see the next section.

## Before upgrading

### Configuration changes you must make

- **Frame export needs an output file name, `name`**: a 0.4.0 configuration that contains `outputs.can_frames` now fails the configuration check with `frame export needs name: the output file name without extension, for example name: charge_session`. Add a `name` line (without an extension) under `can_frames`. The exported frame file is no longer always called `frames.asc` or `frames.blf`; it is `<name>.<format>`. To keep the old file name, write `name: frames`. Scripts that look for exported files by the old name need the same change.
- **The `file_merge` values were renamed**: how several files follow each other in time is now chosen with the values below. A configuration that uses an old value fails and names the new value, for example `file_merge: 'concatenate' was renamed to 'strict_validation'`.

  |0.4.0 value|Value in this release|Meaning|
  |---|---|---|
  |`concatenate`|`strict_validation`|Read the files in the order listed in `paths`; fail when a file starts before the previous file ends|
  |`time_order`|`merge_by_time`|Sort all frames by time without changing any time; write a warning when adjacent files overlap by more than 1 second|
  |`auto` (the old default)|Removed; delete the line|When `file_merge` is left out, files are handled as `merge_by_time`; for the details see [How file times are joined](../Current/en/continuous-files.md)|
  |None|`move_to_follow` (new)|Shift each following file as a whole so that its first frame comes 1 microsecond after the last frame of the previous file, accumulating from file to file|

- **Analyses of several sources, independent batch jobs and `reader.decode_scope: all` must state `file_merge`**: in these three cases this release fails when a source has two or more files and `file_merge` is not written (0.4.0 read non-overlapping files in file order). Write `file_merge: strict_validation` to join the files as 0.4.0 did, or write `merge_by_time` or `move_to_follow` as needed.

### Scripts that read results or terminal output must change

- **All program output is now in English**: result file names, table headers, status text, terminal summaries, errors and diagnostics are in English, and the Chinese names are not kept. The table lists the common correspondences; see [Results](../Current/en/results.md) for the full description:

  |Item|0.4.0|This release|
  |---|---|---|
  |Result file names (the actual names also carry a time suffix)|`会话结果`, `事件结果`, `窗口结果`, `配对结果`, `选择结果`, `聚合结果`, `贡献明细`, `输入追溯`|`session_results`, `event_results`, `window_results`, `pair_results`, `selection_results`, `aggregation_results`, `contributions`, `input_trace`|
  |Event result header|`区间,规则,开始时间（s）,确认时间（s）,结束时间（s）,区间状态,说明`|`Event no.,Rule,Start (s),Confirmed (s),End (s),Status,Note`|
  |The three columns of each calculation|`energy（J）,energy：状态,energy：说明`|`energy (J),energy status,energy note`|
  |fast result header|`计算项,结果,单位,状态,说明`|`Calculation,Result,Unit,Status,Note`|
  |Result status|`完整`, `部分有效`, `无法确定`|`complete`, `partial`, `indeterminate`|
  |Example note|`仅统计有效部分（有效覆盖50.00%）；数据过期；数值超出允许范围`|`only the valid part counted (valid coverage 50.00%); expired; out of range`|
  |A passing configuration check|`静态检查通过：当前声明有可用执行路径。`|`Static check passed: the configuration can run as written.`|

  What does not change: run manifest keys and values, and the field names of the explicitly chosen exchange formats (`csv` and `jsonl`); export to raw frame CSV still uses the Chinese header and GBK encoding so that other software can read it; names chosen by the user, such as signal, rule and file names, are written as they are. Scripts that process results by Chinese file names, headers, status text or error text need the changes in the table.
- **`run`, `fast run`, `fast batch` and `batch run` print a text summary by default**: in 0.4.0, `run` printed one line of JSON when it finished. This release prints a readable text summary by default; programs that need JSON add `--format json`, and the JSON keys are unchanged. The text output of `inspect` also changed; programs should read it with `--format json` as well.

### Results that can differ without configuration changes

- **When `file_merge` is left out**: pure BLF files that overlap by more than 1 second failed in 0.4.0; this release sorts them by time and writes an English warning. All other cases behave like the 0.4.0 `auto`.
- **ASC exported to ASC keeps the original source lines**: only the time at the start of each line changes. Hexadecimal letter case, column alignment and statistics fields such as `Length` and `BitCount` are kept, and the file header is taken from the first source file, so the export is about as large as the sources. BLF exported to BLF keeps the original message object type. Times written from BLF sources are taken directly from the integer nanoseconds in the file and differ from 0.4.0 by less than 1 microsecond; the export manifest records `time_precision` as `integer_ns`. BLF exported to ASC is still written in the format the program generates.
- **Files exported per window**: they are now written after all reading has finished (0.4.0 wrote each segment as soon as it was known).
- **Source files are read twice during an export**: once for the analysis and once for writing the frames. Do not modify the source files while a run is in progress.
- **When exporting without analysing**, ASC lines that are malformed or go back in time outside the export range no longer cause an error, because the program reads only the part around the range.
- **Resampling export of a whole session now writes the last frame of the session** (0.4.0 missed this frame). In resampling exports from BLF sources, an original frame and a generated frame at the same instant can appear in the opposite order from 0.4.0, with the same time and content.
- **With `diagnostics.integrity` or `diagnostics.trace` switched on while exporting frames from an ASC source**: the original record numbers in the input trace (column `Record no.`) and the input digest in the run manifest are the same as for analysis alone, and therefore differ from 0.4.0 with export. When exporting without analysing and with `integrity` on, the run manifest no longer contains input diagnostics.
- **A raw frame CSV source without a date that is exported to BLF without `capture_date`**: 0.4.0 failed only after reading all files during the run; this release fails already in `validate`.
- **Classic CAN frames with a data length code (DLC) from 9 to 15**: in 0.4.0, `inspect` read them but the analysis failed with `The payload length of the chosen DBC message does not match`. This release treats such frames as 8 bytes, as the CAN specification defines, and analyses them normally.

## New features

- **Frame file conversion command `chronaxis can convert`** ([Frame file conversion](../Current/en/frame-convert.md)): it needs neither an analysis configuration nor a DBC.
  - The input can be files, directories or wildcards, and ASC and BLF can be mixed; a conversion configuration file (YAML or JSON) can be given instead.
  - `--output` names the result directory (existing files are not overwritten) and `--name` names the output file (without an extension; placeholders such as `{source}` can be used). `--format asc|blf|csv` chooses the format; it defaults to ASC when all inputs are ASC and to BLF when all are BLF, and must be written when the two are mixed.
  - By default each source file is written to its own file. The files share one date line and their times follow each other, so they do not stack on top of each other when loaded together in CANoe. Add `--merge` to write a single file.
  - `--range [name=]start~end` cuts a time range and can be repeated. Times can be a date and time, a time of day only, a numeric timestamp, or `file name@seconds`, and either side of `~` can be empty.
  - `--id`, `--exclude-id` and `--channel` keep only some frames; `--file-merge` chooses how the files are joined; `--process-count` sets the number of processes; `--json` prints one line of JSON.
  - Each conversion writes a text conversion record, `conversion_record_<time>.txt`.
  - From Python, call `chronaxis.convert_can_files(...)`, which returns a `ConvertResult`.
- **Combining files recorded separately per channel**: the conversion command adds `--channel-map file=channel` (or `file:old channel=new channel`) to change the channel number of one file's frames, and `--time-shift file=time` (for example `B.blf=-0.35s`) to shift one file's times as a whole. A conversion configuration can write `channel_map` and `time_shift` in the file items of `paths`. At the end of a conversion, overlaps between files are judged per channel: different channels get a note, the same channel gets a warning that suggests changing the channel number. `inspect` recognises two files that were recorded at the same time and lists each file's channels and the message identifiers (IDs) present in both.
- **Export to raw frame CSV**: `outputs.can_frames.format` adds `csv`, which can be written from ASC, BLF and raw frame CSV sources. The file is GBK encoded with the header `序号,通道,传输方向,时间戳,ID,帧格式,帧类型,长度,数据,`, and the timestamp is written as hours:minutes:seconds.milliseconds.microseconds. Only classic data frames and remote frames are written; an error frame or a CAN FD frame makes the export fail. It cannot be combined with resampling.
- **Filtering exported frames by message identifier or channel**: `outputs.can_frames.filter` takes `ids`, `exclude_ids` and `channels`, at least one of them. An identifier can be written as `485`, `"0x1E5"` or a range `"0x100-0x1FF"`; frames are first selected by `ids` and then removed by `exclude_ids`. The filter affects only the written frames, not the calculations; filtering out a message that resampling must rebuild is an error.
- **Writing one file per source file**: `outputs.can_frames.split: true` writes one file for each source file (the default is still `false`, a single file). A source file without frames in the range produces no empty file, and the export manifest also records the source file and frame count of each written file. ASC and BLF files written this way have been confirmed to load together in CANoe.
- **No DBC needed when only exporting frames**: `dbc_by_channel` is now required only when signals are decoded. A raw frame CSV source without a DBC must map its channel column.
- **Shifting files to follow each other, `file_merge: move_to_follow`**: see the table in the previous section. A warning is written in four cases: the file starts at a time with fractional seconds, the shift is negative (the gap between files is closed), the shift exceeds 1 second, or the file has no date. Each file's shift is recorded in `file_merge_notes` in the run manifest, in the conversion record and in the terminal summary.
- **More information from `inspect`**: the input can be a directory or a wildcard. Each file now shows the start and end date and time of the recording, the counts of each frame type (data frames, CAN FD frames, remote frames, error frames and extended frames) and the frame count per channel. With several files, a new `Volumes` section lists how many seconds adjacent files overlap or leave a gap, how the run will join them, and how far each file would be shifted with `move_to_follow`.
- **Signals with value tables can be resampled**: a signal whose value table contains only invalid codes and numeric descriptions (for example a voltage with `16383 "Invalid"`) can be listed under `continuous`; a signal whose value table contains state names still fails, and the error lists those entries. Invalid codes are not interpolated: when an adjacent frame holds an invalid code, a frame exactly on a grid point holds an invalid code, or the interpolated result converts to an invalid code, that grid point produces no frame and is counted in `skipped_grid_points` with the reason `invalid_result`.
- **Python 3.14 and 3.15 are supported**: the installation requirement is now Python `>=3.12,<3.16`; the NumPy lower bound depends on the Python version, see "Supported platforms and dependencies" below.

## Fixes

- **Classic CAN frames with a data length code (DLC) from 9 to 15 can be analysed**: ASC files that CANoe exports from some BLF logs contain lines such as `d E` followed by 8 data bytes. 0.4.0 accepted these frames when reading, but the length check before the analysis required the data length code to equal the byte count, so everything except "BLF with the `legacy` decoding policy" failed. This release treats such frames as 8 bytes, as the CAN specification defines, in the analysis, in `fast` and in exports that rebuild frames from the DBC. A data length code from 9 to 15 with a byte count other than 8 still fails.
- **Resampling export now works with pure BLF sources sorted by time and one reading process**: 0.4.0 failed with this combination.
- **Resampling export of a whole session no longer misses the last frame.**
- **A raw frame CSV source without `capture_date` fails earlier**: see the previous section.
- **Closing files on Python 3.14 and later**: from Python 3.14 on, a buffered file whose underlying file failed to close is not really closed when it is closed again. If closing a temporary file was interrupted by a cancellation or a system error, the retry left an open file behind, which on Windows can prevent a temporary directory from being deleted. This release checks after closing that the underlying file is closed, so Python 3.12 to 3.15 behave the same; results of normal runs are not affected.
- **Manual correction**: `unknown_policy` in resampling applies only to messages that the DBC does not define; the earlier description was wrong.

## Performance: raw frame export now reads and writes files directly

In 0.4.0, raw frame export first stored every frame one by one, and after the analysis took them out one by one to write the file; resampling, time-range cuts and the analysis of raw frame CSV sources were also processed frame by frame. On ten real recording files this takes hours: measured during the development of this release, the program as of 0.4.0 needed about 2 hours 54 minutes to analyse ten ASC files and export them to BLF (other work was running on the machine at the time, so the figure is on the high side). This release reads the source files directly after the analysis, selects the frames in the export range, rewrites their times and writes them in batches. For ASC sources it reads only the part around the export range and, for large amounts of data, splits the reading across several processes; raw frame CSV sources are read in batches. Export no longer slows down the analysis: the analysis runs as if the plan had no export, and batch processing and several processes are used as usual.

### Measurements

The data are ten real recording files from one session (9,355,304 frames in total). The BLF files are the original recordings; the ASC files were exported from these BLF files with CANoe 10.0.1; the raw frame CSV files were made by merging these ASC files by time and writing one file per million frames (GBK encoded, with the same columns as a table exported by a real device). The machine has an Intel Core i5-9400F (6 cores), 15.9 GB of memory and Windows 10, with Python 3.12.10 and NumPy 2.5.4. Each item measures the whole command from start to finish and was run once on the 0.5.0 candidate code, with 4 reading processes for BLF and ASC, 1 for raw frame CSV, and the default memory budget of 1 GiB.

|Scenario|Time in 0.5.0|
|---|---|
|Analyse ten BLF files only (5 calculations, as a reference)|20.5 seconds|
|Export ten BLF files to BLF only|8.6 seconds|
|Export ten ASC files to ASC only|18.7 seconds|
|Analyse ten ASC files and export them to BLF (about 2 hours 54 minutes as of 0.4.0)|72.6 seconds (1 min 13 s)|
|Resample ten BLF files and export to BLF (one message, 100-millisecond grid)|14.9 seconds|
|Analyse ten raw frame CSV files only (545 seconds measured with the program before the change, whose CSV reading code is the same as in 0.4.0)|27.6 seconds|
|Combine ten BLF files into one BLF file with `chronaxis can convert`|8.5 seconds|

The two older figures in the table were measured during the development of this release with the program before the change, on the same files. The other scenarios are processed frame by frame in 0.4.0 and were not measured in full on ten files. Each item was run once; the figures show the order of magnitude and are not meant as a precise speed comparison.

### Exports that are still processed frame by frame

Most exports now read and write files directly. A few cases are still processed frame by frame, at about the speed of 0.4.0, for example a plan with several sources where the exported source takes no part in the calculations and `dataset.domain` is not written. The full list is in [Direct export and frame-by-frame export](../Current/en/can-exports.md#export-path).

## Documentation and AI guide

- A new chapter, [Frame file conversion](../Current/en/frame-convert.md); [How file times are joined](../Current/en/continuous-files.md) is rewritten for the three values and includes a timeline diagram; the chapters on export, results, the command line and installation follow the changes above, in Chinese and English alike.
- Program output, result tables and errors in the manual and in the bundled AI guide are now in English, as produced by actual runs.
- The AI tools disclosure in the README now states that the project was developed using Codex and Claude (Claude Code).

## Known issues

- The following plans are still processed frame by frame, at about the speed of 0.4.0: analyses of several sources, per-sample signal table output, `diagnostics.trace` and `diagnostics.integrity` themselves, `message_calculations`, transforms (`transforms`), and plans whose expressions contain `where`, host functions or `code()`. A few exports are still processed frame by frame, see the previous section.
- When a signal has its own unit conversion (`scale` or `offset` other than the default), it cannot be compared with state text.
- `dbc_invalid` can only be written per signal; there is no default switch per source.
- In the English public API pages, 15 return type lines end with a Chinese full stop, and 16 pages lack the return type line that the Chinese pages have.
- Combined files written by direct export were not each opened and checked in CANoe; ASC and BLF files written one per source file have been confirmed.
- `inspect` takes about 270 seconds to read ten files; this release does not speed it up.
- Python 3.14 and 3.15 were tested on Windows only; Python 3.13 was not tested again for this release; Linux was not tested.

## Supported platforms and dependencies

Python is `>=3.12,<3.16` (0.4.0: `<3.14`). NumPy is `>=1.26.3,<2.6` on Python 3.12, `>=2.1,<2.6` on Python 3.13, `>=2.3.2,<2.6` on Python 3.14 and `>=2.5.2,<2.6` on Python 3.15. Everything else is as in 0.4.0: python-can `==4.6.1`, cantools `>=39.4.3,<46`, jsonschema `>=4.25.1,<4.27`. For other dependencies see [Installation](../Current/en/installation.md); exact dependency environment snapshots exist only for Python 3.12 and 3.13, see the [constraints file notes](../../requirements/README.md). Python 3.14 and 3.15 were tested on Windows with the lowest and highest allowed version of each dependency.

## Installing this release

Install this release from PyPI in a new environment and check your own tasks (the example uses Python 3.12; for 3.13 to 3.15 replace `-3.12` with that version):

```powershell
py -3.12 -m venv .venv-050
.\.venv-050\Scripts\python.exe -m pip install "chronaxis==0.5.0"
.\.venv-050\Scripts\python.exe -m pip check
.\.venv-050\Scripts\python.exe -m chronaxis guide --language en
.\.venv-050\Scripts\python.exe -m chronaxis manual --language en
```

After upgrading, first run `python -m chronaxis validate <configuration file>` on your configurations: add `name` to frame exports and change the `file_merge` values as the errors say. Then update the scripts that read result files and terminal output as described above (add `--format json` where JSON is needed), and run the analysis.

Maintainer: liuyaoze, work@liuyaoze.com.

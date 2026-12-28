# Chronaxis 0.7.0

[中文](release-notes-0.7.0.md)

> This page describes the changes since 0.6.0: changes in output and results to check before upgrading, new features, fixes, a timing comparison, the supported platforms and dependencies, and how to install.

This release changes three areas. First, it reads and writes MDF and MF4: CAN frames in MF4 can be analysed, converted, decoded and compared like BLF and ASC, physical quantities recorded by measurement software can be analysed directly, and conversion, decode export and the signals of an analysis can be written as MF4. Second, when frames are rewritten, the value written can change over time: a point table, a value file, a built-in waveform or another signal gives the value at every instant, and bytes and bits can be written directly. Third, every task now ends with an HTML report that opens in a browser; the report of an analysis has an event timeline and the signal curves around each event. Several problems are fixed as well, three of which concern working with CANoe: signals of CAN FD messages could not be read from written ASC files, error frames were not shown, and `can decode` did not work with the lowest declared NumPy version.

## Before you upgrade

### What is new in the output

- **The result folder holds one more file, an HTML report**: `chronaxis run`, `batch run`, `can convert` and `can decode` each write a `*_report_<time suffix>.html` by default; `can compare` writes a `comparison_<time suffix>.html` when `--output` is given. The command prints one more line, `html report`, JSON output has one more field, `html_report`, and the `outputs` of the run manifest has one more entry at the end. The result tables, the run records and the rest of the manifest are unchanged. Check this if a script treats every file in the result folder as a result, or compares the screen output line by line. To go without the report, add `--no-report` on the command line or write `outputs.html_report: false` in the analysis configuration; the other output is then byte for byte what it was. See "HTML report" below.
- **Decode export of raw codes: the column headers end with `raw`**: when `chronaxis can decode` writes `values: raw`, a value column header changes from `PackVoltage(1,BMS_Status,vehicle.dbc)` to `PackVoltage(1,BMS_Status,vehicle.dbc,raw)` (byte string columns are not marked). Headers of physical values and of value-table text are unchanged. A script that finds columns by the full header text needs to follow. The mark lets an edited table be written back into frames without `values: raw`; a raw-code table exported by 0.6.0, which has no mark, still needs `values: raw` in the edit when it is written back.

### Results that can differ without a configuration change

- **Signal export of a whole session writes the update at the last instant**: when signals are exported for the whole recording (`outputs.signal_csv` without windows), the update at the instant of the last record is now written, the same rule as for frame export. 0.6.0 did not write this row. When `dataset.domain` gives an end explicitly, and for export by window, the range still includes its start and excludes its end.
- **Resampling of a whole session reaches the last record**: when the last frame of a message is also the last frame of the recording, 0.6.0 did not write the grid frames between its last two frames. This release does: a message with one frame per second from 0 s to 10 s, resampled every 100 ms, gives 100 frames from 0 s to 9.9 s. This holds for frame export and for signal export.
- **Time range boundaries in BLF use the exact time recorded in the file**: cutting and splitting by duration in `can convert`, the `ranges` of edits and of decode export, and `can compare --range` all include the start and exclude the end. In 0.6.0 about half of the BLF frames whose time equals the start exactly were left out; this release writes them. Only frames within 1 microsecond of a boundary can change sides; the times and contents written for each frame are unchanged, and ASC is not affected. With `can compare --range` on an ASC file and a BLF file, 0.6.0 could select no frame at all on one side; this release selects the same range on both.
- **Two kinds of lines in generated ASC files are written differently**: lines of CAN FD data frames now use the column widths that CANoe writes and carry the 8 additional fields of the specification; an error frame line is now written as `   0.500000 1  ErrorFrame` (the time right-aligned to 11 columns, two spaces after the channel), also for an error frame on a CAN FD channel. Both changes make CANoe read the lines (see "Fixes"). Lines of classic data frames and remote frames are unchanged; lines kept as they are when the source is ASC are unchanged; the program reads files written by this release and by earlier ones alike.
- **The layout of CAN FD lines in ASC is recognized when `reader.version` is left out**: see "Input" below. Files that could be read before give the same results. For an analysis configuration without `reader.version`, the `plan_hash` in the run manifest differs from 0.6.0; the analysis results do not.
- **Hexadecimal and binary text of a fixed `raw` in an edit is read as the bit pattern**: on a signed signal, `raw: '0xFF38'` was read by 0.6.0 as 65336 and rejected as out of range; in this release it is the code −200. Everything that could be written before keeps its meaning.
- **When the `edits` of an analysis configuration contain several mistakes, only the first is reported at a time**, as specifically as for a conversion configuration; 0.6.0 listed several at once in general terms.

## New features

### Reading and writing MDF and MF4

MDF is a recording format common in automotive measurement software. Version 4 files usually end in `.mf4`, version 2 and 3 files in `.mdf` or `.dat`. This release reads and writes these files itself; no other software or Python package is needed. The whole chapter is [Reading and Writing MDF and MF4 Files](../Current/en/mdf-files.md).

- **CAN frames in MF4**: wherever a BLF or ASC file can be written, an `.mf4` file can be written too, without `source_type`, also in one list together with BLF and ASC. Analysis, `can convert`, `can decode`, `can compare` and `inspect` all work.
- **Measured signals in a file**: physical quantities recorded by measurement software (vehicle speed, voltage and so on) need no DBC. Write `source_type: signal_mdf` for the source and the channel name in the `field` of a signal; when several groups hold a channel of the same name, write `field: {group: group name or number, channel: channel name}`. MDF 2, 3 and 4 are written the same way. Units, types and state text come from the file.
- **Look at what a file holds first**: `chronaxis inspect file.mf4` lists the frames or channels in it, the time range and the units.
- **Converting to and from MF4**: `chronaxis can convert` with `--format mf4` writes MF4, and an `.mf4` input is read from; cutting, filtering, merging and edits work as usual. Frame export in an analysis configuration accepts `format: mf4` as well. The file written is MDF 4.1, sorted by time and compressed, with times exact to the nanosecond.
- **Writing decoded values as MF4**: in the configuration of `chronaxis can decode`, replace `decoded_csv` with `decoded_mf4` to get one file whose curves measurement software shows directly.
- **Writing the signals of an analysis as MF4**: write `signal_mf4` under `outputs` of the analysis configuration, in the same way as `signal_csv`; both can be written together.
- A layout that is not supported is reported as an error naming it; no unchecked value is returned. The layouts not yet supported are listed in the section "Not supported yet" of that chapter.

### Edits: the value can change over time

An edit in 0.6.0 could only set a signal to one fixed value. In this release each edit can give a value that changes over time, and every frame written takes the value at its own time. The whole chapter is [Editing frames by signal](../Current/en/frame-edit.md), rewritten for the new content.

- **Value sources**, one per edit:
  - `value`, `raw`: a fixed physical value (or state text), or a fixed raw code, as in 0.6.0.
  - `points`: a point table `[[time, value], …]`. A value of `null` means no change from that time on.
  - `table`: a value file. Its layout is the one exported by `chronaxis can decode`, so frames can be decoded, edited in Excel and written back; the headers say what to change, nothing else is written.
  - `wave`: a built-in waveform, one of sine `sine`, pulse `pulse`, sawtooth and triangle `saw`, and exponential approach `exp`.
  - `from`: the value of another signal or derived quantity at the time of the frame (analysis configurations only), for example to move a curve recorded on a test bench into frames, or to write the original value back after limiting it.
- **Between points**: `connect` is `previous` (hold, the default), `linear` (straight lines) or `smooth` (a smooth curve).
- **Outside the time of the table**: `outside` is `keep` (no change, the default) or `hold` (keep the values of the two ends).
- **Repeating**: `repeat` is a count or `forever`, `period` the length of one pass.
- **Where time 0 is**: `origin` is `file` (the start of the file, the default), `range` (the start of each time range, conversion configurations) or `activity` (the start of each time the condition holds, analysis configurations).
- **Adding to or multiplying the original value**: `apply` is `set` (replace, the default), `add` or `multiply`, for example to put a sine disturbance on the original signal or to scale it up by ten percent.
- **Rounding and overflow**: a physical value is rounded to the nearest raw code; outside the range the signal can hold, the default is an error and `overflow: clamp` takes the nearest value that can be written.
- **Writing bytes and bits directly**: `bits` in the `field` locates by byte and bit, without a DBC.
  - `bits` gains the key `bit`: `{byte: 1, bit: 2, bit_count: 3}` means 3 bits from bit 2 of byte 1. It works in signal definitions, decode export and edits.
  - The upper limit of `byte_count` is raised from 8 to 64, so a stretch of more than 8 bytes in a CAN FD frame is written by one edit, with the value as a byte string such as `raw: 'A0 A1 A2 …'`. Positions of more than 8 bytes are for edits and decode export only and cannot be analysis signals.
  - A position located by bits can have `choices: [[code, text], …]`, after which values are written as text.
- **Writing a DBC signal as raw codes**: with `values: raw` in the edit, the numbers in a table are raw codes.
- **Only existing frames are changed**: no frame is added or removed, and time, channel, ID and DLC are not changed. Correcting counters and checksums after an edit works as in 0.6.0.
- The summary and the conversion record give, for each edit, how many frames it matched, how many it actually changed, how many fell outside the table or on empty cells, and the range of the values written. In Python the edits are still passed to `convert_can_files` as `edits`, and `details['edits']` of the result holds the same content.

### HTML report

Every task now leaves one more file in the result folder, a report that opens directly in a browser and puts on one page what the task read, how it was set up, what it produced and what to watch. The report is for people; programs still read the result tables, the run records and the JSON output of the commands. The whole chapter is [HTML report](../Current/en/html-report.md), which links seven sample reports to open.

- **Which commands write it**: `run`, `batch run`, `can convert` and `can decode` by default; `can compare`, `inspect`, `validate` and `explain` when `--output` is given. A failed task writes no report; a batch is the exception: the batch report is written and lists the failed jobs with their error text. The `chronaxis fast` commands have no report.
- **In the report of an analysis**: an event timeline, the signal curves around each event and overview curves of the whole recording. By default the curves are the signals used by the rule conditions.
- **Adjusting the curves**: write `outputs.html_report` as a mapping; `curves: false` draws no curves, `extra_signals` adds signals, and `pre` and `post` set how long before and after an event is drawn (5 s each by default).
- **Turning it off**: `--no-report` on the command line; `outputs.html_report: false` in the analysis configuration; in Python the parameter `report=False` of `convert_can_files`, `decode_can_files`, `compare_can_files` and `run_batch`.
- **Works offline**: the report is one self-contained file with no scripts and no network access, and it can be printed. It contains the full paths of the input files, the configuration file and the result folder; keep that in mind before sending it to someone.
- **The content is limited**: the first 10,000 rows of each result table, and charts for the first 50 events of each rule, 200 charts in all; the report says so when a limit is reached, and the complete content is always in the result files.
- The report uses only what the task has already computed and does not read the input again; writing it or not changes neither the results nor `plan_hash`. For the extra time see "Timing" below.

### Input

- **The layout of CAN FD lines in ASC is recognized** ([Read ASC and raw CAN CSV](../Current/en/text-inputs.md)): some logging tools write CAN FD lines as `time CANFD channel ID direction …`, where CANoe writes `time CANFD channel direction ID …`. To read the first layout, 0.6.0 required `reader: {version: sclicer-asc-v1}` in a configuration, and `inspect` and `can convert` or `can compare` given the file directly could not read it. In this release, when `reader.version` is left out, the program looks at the CAN FD lines in the file before reading and reads accordingly; `inspect` and the frame tools work on the file directly. An explicitly written version is still applied strictly. The program looks at about the first 1 MiB of the file and, when there is no CAN FD line there, at a short piece at 1/4, 1/2 and 3/4 of the file and at its end; CAN FD lines that appear only here and there outside those pieces are not found, and the error message then says what to write in the configuration.
- **A time range can give only its end**: `chronaxis can convert --range ~END` (only `end` in a configuration) cuts from the first frame up to the end. In 0.6.0 this ended with a program exception.

## Fixes

- **`can decode` did not work with the lowest declared NumPy version**: on NumPy 1.26.3 (the lowest version allowed for Python 3.12), `chronaxis can decode` of 0.6.0 ended with an `AttributeError`. The whole test suite of this release was run on NumPy 1.26.3.
- **Signals of CAN FD messages could not be read in CANoe from written ASC files**: 0.6.0 wrote CAN FD data lines with one space between fields; CANoe reads these lines by column, so it showed the messages but could not read their signals. This release writes CANoe's column widths and the 8 additional fields; that the signals are read was confirmed in CANoe.
- **Error frames in written ASC files were not shown in CANoe**: CANoe did not recognize the error frame lines written by 0.6.0. This release writes the layout CANoe recognizes, confirmed in CANoe.
- **Frames on a boundary were left out when cutting BLF, and a range with only an end ended with a program exception**: see above.
- **Classic frames stored as CAN FD objects in BLF**: in 0.6.0, `can decode` got no values from such frames and `can compare` took them for a different kind of message. This release treats them as classic frames.
- **Leftover bytes beyond the DLC of classic frames in BLF**: in 0.6.0, `can compare` reported "different content" because of data that does not belong to the message. This release does not compare those bytes.
- **Decode export was not in time order when one ID has both classic and CAN FD frames**: 0.6.0 listed all classic frames first and the CAN FD frames after them; the values themselves were right. This release writes them in time order.
- **Resampling and signal export of a whole session wrote too little at the end of the recording**: see above.

## Timing

Compared with 0.6.0, the time taken by existing features differs only within measurement variation; the HTML report written by default adds about 0.1 to 0.15 seconds to an analysis with event curves. The table gives the time of whole commands, from start to exit, on ten real log files of one session (9,355,304 frames, about 1 GB); the two versions were measured alternately in the same session, with the machine state calibrated before and after every measurement. Both versions ran with the bytecode cache, as after installation with pip; 0.7.0 wrote its report by default.

|Scenario|0.6.0|0.7.0|
|---|---|---|
|Ten BLF files, analysis only (4 signals, 5 calculations)|5.15 s|5.04 s|
|Ten BLF files, analysis (2 signals: an energy integral, three sample statistics and one duration rule), 1 reader process|6.85 s|6.93 s|
|The same, 4 reader processes|5.29 s|5.39 s|
|Ten ASC files, analysis only (4 signals, 5 calculations)|9.12 s|9.41 s|
|Ten raw-message CSV files, analysis only|12.13 s|11.84 s|
|Ten ASC files, analysis and export to BLF|22.88 s|22.94 s|
|Ten BLF files, export to BLF only|8.41 s|8.29 s|
|Ten ASC files, export to ASC only|14.85 s|13.93 s|
|Ten BLF files, resampled export to BLF (one message, 100 ms grid)|15.18 s|14.63 s|
|`chronaxis can convert` merging ten BLF files into one BLF file|8.02 s|7.96 s|
|`inspect` on ten BLF files|6.20 s|6.09 s|

Each figure is the mean of two rounds and can vary by a few percent with the state of the machine. The tasks in the second and third rows have one rule, and their report draws 50 event charts; the roughly 0.1 seconds more in 0.7.0 is the time to write the report, and with the report turned off the time equals 0.6.0 (5.27 s and 5.26 s as the mean of three rounds with 4 reader processes). The 0.6.0 figures in the previous release notes were measured without the bytecode cache and are therefore slightly higher than here. The machine is an Intel Core i5-9400F (6 cores) with 15.9 GB of memory and Windows 10, with Python 3.12.10 and NumPy 2.5.4.

CAN FD frames are now read and written in batches, no longer frame by frame. The times per frame below were measured on synthetic CAN FD frames of 8 bytes (100,000 to 200,000 frames, without the start-up time of the program):

| Task | 0.6.0 (frame by frame) | 0.7.0 (in batches) |
|---|---|---|
| BLF to ASC | 16.3 µs | 1.28 µs |
| ASC to BLF | 65 µs | 2.13 µs |
| Decode export of one message from ASC | 60 µs | 1.86 µs |
| Analysis of one message from ASC | 48 µs | 3.98 µs |
| `inspect` of BLF | 29 µs | 0.61 µs |

The frames read, the values decoded and the files written are byte for byte the same as with frame-by-frame processing, checked by dedicated tests. CAN FD frames in an irregular layout and error frames are still processed frame by frame.

## Documentation and the AI guide

- Two new chapters: [Reading and Writing MDF and MF4 Files](../Current/en/mdf-files.md) and [HTML report](../Current/en/html-report.md).
- [Editing frames by signal](../Current/en/frame-edit.md) is rewritten and extended, with a new figure comparing the three kinds of `connect`; [Exporting Decoded CAN Frames to CSV](../Current/en/frame-decode.md) gains "Writing a changed table back into the frames".
- [Read ASC and raw CAN CSV](../Current/en/text-inputs.md) explains how the layout of CAN FD lines is recognized; [CAN frame export and resampling](../Current/en/can-exports.md) describes how each kind of line in a generated ASC file is written and which were confirmed in CANoe.
- The AI guide in the package, the field reference and the API reference follow these changes, in Chinese and English alike.

## Supported platforms and dependencies

The same as 0.6.0: Python `>=3.12,<3.16`. NumPy is `>=1.26.3,<2.6` on Python 3.12, `>=2.1,<2.6` on Python 3.13, `>=2.3.2,<2.6` on Python 3.14 and `>=2.5.2,<2.6` on Python 3.15; python-can is `==4.6.1`, cantools `>=39.4.3,<46` and jsonschema `>=4.25.1,<4.27`. For the other dependencies see [Installation and environment](../Current/en/installation.md); exact dependency snapshots exist only for Python 3.12 and 3.13, see the [notes on the constraint files](../../requirements/README.md).

Reading and writing MDF and MF4 needs no additional package.

## Installing this release

Install this release from PyPI in a new environment and check your own tasks (Python 3.12 is the example; for 3.13 to 3.15 replace `-3.12` with the version):

```powershell
py -3.12 -m venv .venv-070
.\.venv-070\Scripts\python.exe -m pip install "chronaxis==0.7.0"
.\.venv-070\Scripts\python.exe -m pip check
.\.venv-070\Scripts\python.exe -m chronaxis guide --language en
.\.venv-070\Scripts\python.exe -m chronaxis manual --language en
```

After upgrading, your configurations run without changes. The result folder holds one more file, the HTML report; when the scripts that process the results do not need it, add `--no-report` on the command line. A script that exports decode tables as raw codes and finds columns by the full header text has to allow for the `,raw` at the end of the header.

Maintainer: liuyaoze, work@liuyaoze.com.

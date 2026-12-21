# Chronaxis 0.6.0

[中文](release-notes-0.6.0.md)

> This document describes the changes since 0.5.0: configuration that must be changed before upgrading, behaviour that can differ without a configuration change, new features, fixes, measured performance, known issues, platform and dependency ranges, and installation.

This release changes four things. First, reading and calculation are faster: on ten real log files (9.35 million frames in total), common analyses of BLF and ASC files drop from twenty seconds to a minute down to under ten seconds, and `inspect` drops from more than four minutes to six seconds. Second, rules can express more: there is a new rule type `transition` that detects a direct change from one state to another, rule conditions can refer to time, and an event report can be written. Third, there are more frame tools: the `chronaxis can` command group can now compare two files frame by frame, decode frames and export the values to CSV, cut a large file into pieces, and edit frames by signal. Fourth, a CAN signal can be defined directly by byte and bit, without a DBC. Under the [version policy](versioning.md), a 0.x release that adds features and changes behaviour gets a new minor version, 0.6.0. Analysis configurations still use the integer `config_version: 4`; the names, headers and existing columns of the result files are unchanged.

## Read before upgrading

### Configuration that must be changed

- **`time`, `elapsed` and `time_of_day` can no longer be used as the name of a signal or a derived quantity**: these three names now mean time in rule conditions (see “Rules and results” below). If a configuration already has a signal or derived quantity with one of these names, checking the configuration reports an error, for example `time is reserved for time conditions in rules (time, elapsed and time_of_day), so a signal cannot be named time`. Rename it (for example `time` to `time_value`) and change the expressions that refer to it.

### Behaviour that can differ without a configuration change

- **Lines of unused messages in ASC and raw-message CSV files are no longer checked one by one**: when a plan uses only some messages, the source's `reader.input_check` is the default `auto`, and raw frames are not exported, only the lines of the messages in use are parsed line by line. In ASC files, lines that are not ordinary data frames (the header, comments, error frames, CAN FD lines and so on) are still parsed as before. The remaining ordinary data lines are only counted and used to find the start and end time of the recording; mistakes in them (wrong data bytes, a wrong length and so on) and time going backwards between them are no longer reported. In 0.5.0 an error in such a line stopped the run and reported the line number. To check every line as before, write `input_check: full` under the source's `reader`. Every line is still checked when raw frames are exported; the other cases in which every line is checked are listed in [Decoding scope versus timestamp-check scope](../Current/en/inputs.md#check-scope) and [Read ASC and raw CAN CSV](../Current/en/text-inputs.md).
- **Control characters in a path are reported when the configuration is checked**: in YAML, `"C:\new\test.blf"` in double quotes is read as text containing a line break and a tab. In 0.5.0 such a configuration failed only when `run` tried to read the file; this release reports it in `validate`, and says what the path was read as and how to write it. On Windows, a path on the command line that contains a quotation mark `"` (usually caused by a quoted path ending in `\`) is also reported directly. See [Writing paths](../Current/en/configuration-language.md#windows-paths).
- **The reading arrangement shown by `explain` has changed**: plans that contain only integrals are now calculated in batches by the main process, so `read_process_limit`, `temporary_merge_files` and other values in `source_execution` can differ from 0.5.0. The calculation results are unchanged.
- **An ASC date line written with `.000` is treated as whole seconds**: the date line of an ASC file exported by CANoe always ends in `.000`. 0.5.0 treated it as “has fractional seconds”, so `file_merge: move_to_follow` wrote a warning for every file; this release no longer warns.

## New features

### Rules and results

- **The state transition rule `transition`** ([State transitions](../Current/en/rules.md#rule-transition)): finds the moment a state changes **directly** into another state, for example a status byte going from `00` straight to `AA`. A change that passes through another value does not count, and neither does one that happens only after the message was interrupted.
  - `from_condition` and `to_condition` describe the starting state and the target state as conditions.
  - `from_minimum_duration` and `to_minimum_duration` require the state to be held for at least that long before and after the change. With neither, the result is a moment; with either, the result is an interval, and the event table gets a column `Jump (s)` with the moment of the change.
  - `from_no_data` and `to_no_data` treat “message lost” (the signal passed its validity period without another update) as a state, to find when a message is lost and when it comes back. When loss is detected, the event table gets a column `Last update (s)` with the time of the last update.
  - In this release the holding durations are measured in actual time only.
- **Rule conditions can refer to time** ([Time in rules](../Current/en/rules.md#rule-time-conditions)): three new names can be used in conditions. They can only be compared with constants using `<`, `<=`, `>` and `>=`, and can be combined with signal conditions using `and`, `or` and `not`.
  - `time` is the date and time recorded in the file, for example `time >= "2026-07-03 15:59:13"`; it is written like the start and end of `--range`, and `FILE@SECONDS` is also accepted.
  - `elapsed` is the number of seconds since the start of the recording, for example `elapsed >= 600`.
  - `time_of_day` is the time of day, for example `time_of_day >= "08:00" and time_of_day < "18:00"`.
  - The result of a time comparison is always known. An activity starts and ends exactly at the moment written, even if there is no frame at that moment.
  - Signal tables and in-memory sources with absolute time can also use `time` and `time_of_day`; with relative time only `elapsed` can be used. When several sources are analysed together, write `time_source` on the rule to say which source's time is meant.
  - Time cannot be written in the `expr` of a derived quantity or a calculation, or in the `condition` of a calculation; the high-performance integrator (`fast run`) does not support it.
- **Event report** ([Event report](../Current/en/results.md#event-report)): with `outputs.event_report: true` in the configuration, or `--event-report` on `chronaxis run`, a text file `event_report_<time>.txt` is also written. It lists how many times each rule occurred, the start, end and duration of each occurrence, the input file it came from, and the time inside that file. When the report is on, the event table gets three more columns after the existing ones: `Duration (s)`, `Start file` and `Start time in file (s)`; when it is off, the results are the same as before. Signal CSV, raw-message CSV and in-memory sources are not located in files.

### Signals

- **Define a CAN signal directly by byte and bit, without a DBC** ([Without a DBC: take bytes and bits straight from the frame](../Current/en/signals.md#signal-bits)): in the signal's `field`, write `bits` instead of `signal`, and give the starting byte (or bit), the size, the byte order, whether it is signed, and `factor` and `offset`. `only_if` limits the signal to frames in which certain bytes have given values, for example a diagnostic response. A bit-field signal has no DBC cycle time, so at least one of `valid_for` and `period` must be written. When all CAN signals of a source are bit fields, `dbc_by_channel` can be left out. Bit-field signals cannot be used in the high-performance integrator or in resampled exports.

### Frame tools (`chronaxis can`)

- **Compare two frame files frame by frame: `chronaxis can compare A B`** ([Comparing Two CAN Log Files Frame by Frame](../Current/en/frame-compare.md)): no DBC is needed. Each side can be a file, a folder or a wildcard, and the two sides can be different formats.
  - By default the channel, ID, frame type, DLC, data and direction are compared; differences are sorted into “different content”, “different time”, “only in A” and “only in B”.
  - `--ignore time`, `--ignore channel` and `--ignore direction` leave one of these out; `--time-tolerance` and `--time-window` set how far apart two times can be.
  - Without `--output`, only the result and the first 20 differences are printed. With it, the report `comparison_<time>.txt` is written, and `--differences-csv` also writes a table of all differences.
  - The exit code is 0 when the two sides are the same and 3 when they differ.
  - From Python, call `chronaxis.can_compare.compare_can_files(...)`.
- **Cut a large file into pieces** ([Cutting a large file into pieces](../Current/en/frame-convert.md#convert-pieces)): `chronaxis can convert` has two new options, `--piece-duration DURATION` (for example `600s`) and `--piece-frames FRAMES`; use one of them. The output file name must contain `{piece}`. All pieces share one date line and their times run on, so loaded together in CANoe they follow each other instead of lying on top of each other. In a conversion configuration write `outputs.can_frames.pieces`; in Python the parameters are `piece_duration` and `piece_frames`.
- **Decode frames and export the values to CSV: `chronaxis can decode CONFIG.yaml --output FOLDER`** ([Exporting Decoded CAN Frames to CSV](../Current/en/frame-decode.md)): without writing an analysis configuration, frames are decoded with a DBC (or bit fields) and all signals are written into one CSV, each signal in two columns, time (seconds) and value.
  - `values` chooses physical values (the default), value-table texts or raw codes; `datetime: true` adds a date-and-time column for each signal.
  - A signal description table `<name>_signals.csv` is also written, with the unit, factor, offset, range, value table and value count of each signal.
  - When the number of rows or columns exceeds the Excel limits, the table is split into several files automatically.
  - From Python, call `chronaxis.decode_can_files(...)`, which returns a `DecodeResult`.
- **Edit frames by signal** ([Editing frames by signal](../Current/en/frame-edit.md)): while a frame file is written, the raw value of a signal in the frames is replaced with a given value, for example to make test data with an abnormal voltage. Only the bits of that signal change; the frame count, order, times, channels, IDs, DLCs and all other bits stay the same.
  - To edit the whole file or some time ranges, write `outputs.can_frames.edits` in a conversion configuration and run it with `chronaxis can convert`.
  - To edit only while a condition holds, write `outputs.can_frames.edits` in an analysis configuration, add `when: {rule: RULE}` or `when: {window: WINDOW}` to each edit, and run it with `chronaxis run`. The condition is evaluated on the values of the original file.
  - `value` gives a physical value or a value-table text, and `raw` gives the code directly. A physical value that does not correspond exactly to one code is an error, and the two nearest values are shown.
  - `fix_counter_checksum: true` together with `protection` corrects counters and checksums after editing. Checksums of 8 bits are supported, with four algorithms: `sum_xor_ff`, `sum`, `xor` and `crc8`. The program first checks the given algorithm against the original file and shows a clear notice when more than half of the frames do not match.
  - Edits are written only in configuration files; there are no command-line options for them. Edits cannot be combined with resampling.
  - In Python, `convert_can_files` has four new parameters: `edits`, `fix_counter_checksum`, `protection` and `dbc_by_channel`.

### Configuration and error messages

- **How to write Windows paths, and clearer errors** ([Writing paths](../Current/en/configuration-language.md#windows-paths)): the manual has a new section on quotes and backslashes in paths in YAML and JSON. When an escape in YAML double quotes is wrong, or JSON reports `Invalid \escape`, the hint now explains what a backslash in double quotes means and how to write the path.

## Fixes

- **`explain` no longer crashes on sample count and similar operations**: in 0.5.0, `chronaxis explain` exited with a `KeyError` when the plan contained `sample_count`, variance, standard deviation, RMS or quantile operations. This release adds the descriptions of these operations.
- **An ASC date line written with `.000` is no longer treated as having fractional seconds**: see “Behaviour that can differ without a configuration change” above.
- **English example results page**: 20 headings and download links in 9 sections that did not match the tables below them are corrected; the tables and numbers are unchanged.

## Performance: reading, decoding and calculation now work in batches

When 0.5.0 read a BLF file, python-can parsed every frame into an object and the frames in use were picked from them; decoding, expression evaluation and statistics also mostly worked on one record at a time. This release changes the following:

- **BLF**: the program decompresses the file itself and picks the frames in use by channel and message ID, and only those frames are processed. For regular signals, the values of a whole batch of frames are taken at once from the position, length, byte order, factor and offset given in the DBC. Irregular signals such as multiplexed ones are still decoded frame by frame.
- **ASC and raw-message CSV**: only the lines of the messages in use are parsed line by line (see the behaviour change above).
- **Signal CSV**: read in blocks of rows.
- **Calculation**: integrals, sample statistics, per-message calculations and rules all work on whole batches of values; the results of several reader processes are merged by time while they are being read.
- **`inspect`**: counts in blocks and no longer builds an object for every frame.

The calculation rules and the result formats are unchanged. In every scenario in the table below, the result tables written by 0.5.0 and by this release are identical byte for byte, and so are the exported frame files and the output of `inspect`.

### Measurements

The data are ten real log files of one session (9,355,304 frames in total): the BLF files are the original recording, the ASC files were exported from them with CANoe 10.0.1, and the raw-message CSV files were made by merging those ASC files by time and writing one file per million frames. The machine is an Intel Core i5-9400F (6 cores) with 15.9 GB of memory and Windows 10, with Python 3.12.10 and NumPy 2.5.4. Each figure is the time of the whole command from start to exit. 0.5.0 and this release were run one after the other in the same session, one round each; the state of the machine was calibrated before and after every measurement, and a measurement was discarded and repeated when the calibration was outside its limits. Unless stated otherwise, the number of reader processes is 4 for BLF and ASC and 1 for raw-message CSV.

|Scenario|0.5.0|0.6.0|
|---|---|---|
|Ten BLF files, analysis only (4 signals, 5 calculations)|21.2 s|5.8 s|
|Ten BLF files, analysis (2 signals: an energy integral, three sample statistics and one duration rule), 1 reader process|52.0 s|7.3 s|
|The same, 4 reader processes|24.0 s|5.9 s|
|Ten ASC files, analysis only (4 signals, 5 calculations)|61.6 s (1 min 2 s)|9.9 s|
|Ten raw-message CSV files, analysis only|27.0 s|12.3 s|
|Ten ASC files, analysis and export to BLF|72.0 s (1 min 12 s)|23.4 s|
|Ten BLF files, export to BLF only|8.4 s|8.5 s|
|Ten ASC files, export to ASC only|13.9 s|14.1 s|
|Ten BLF files, resampled export to BLF (one message, 100 ms grid)|14.4 s|14.8 s|
|`chronaxis can convert` merging ten BLF files into one BLF file|8.0 s|8.0 s|
|`inspect` on ten BLF files|254.9 s (4 min 15 s)|6.0 s|

Each figure is one valid measurement and can vary by a few percent with the state of the machine. Export only, resampled export and `chronaxis can convert` were not changed in this release and take about as long as in 0.5.0. For “Ten ASC files, export to ASC only” the first round differed by about a tenth between the two versions (14.1 s and 15.5 s); the table shows the figures of a second round.

### Which plans still work record by record

Most plans now work in batches. The following still work on one record at a time, at about the speed of 0.5.0: several sources analysed together; expressions that contain `where`, host functions or the function that takes the raw code of an enumeration; plans that request input tracing or integrity diagnostics; temporal transforms (`transforms`); per-record contribution details (`outputs.contributions: full`); and signal exports other than “also write the signal CSV of the whole session”. The full conditions are in [Appendix: how data is handed to the calculations](../Current/en/execution.md#integral-path-conditions).

## Documentation and AI guide

- Three new chapters: [Comparing Two CAN Log Files Frame by Frame](../Current/en/frame-compare.md), [Exporting Decoded CAN Frames to CSV](../Current/en/frame-decode.md) and [Editing frames by signal](../Current/en/frame-edit.md).
- The chapter [Converting CAN Log Files](../Current/en/frame-convert.md) is rewritten: it is organised by what the reader wants to do, every example comes with data shipped with the manual, and the output shown in the examples is checked by a tool that actually runs them.
- [Event detection rules](../Current/en/rules.md): each of the nine rule types has a timeline diagram; there are two new sections, “State transitions” and “Time in rules”.
- [Configuration file syntax](../Current/en/configuration-language.md) has a new section “Writing paths”; [Signal bindings and validity](../Current/en/signals.md) has a new section “Without a DBC: take bytes and bits straight from the frame”; [Understanding analysis results](../Current/en/results.md) has a new section “Event report”; the appendix of [Execution settings and resource management](../Current/en/execution.md) is rewritten as “How data is handed to the calculations”.
- The bundled AI guide, the field reference and the API reference are updated with these changes, in Chinese and English.
- The README now lists the frame tools (`inspect`, `can convert`, `can compare` and `can decode`) under current capabilities, in the command table and in the documentation list.

## Known issues

- The plans that still work record by record are listed above. Two more cases were not made faster: when raw frames are exported by event window, the analysis part still works record by record; and when `dataset.domain` is written, files outside the range are still read to the end.
- `chronaxis can convert`, `can compare`, `can decode`, `validate` and `explain` were not made faster in this release.
- The high-performance integrator (`fast run`) is unchanged in this release and does not support bit-field signals or time in conditions.
- When a frame is shorter than the bytes a bit-field signal needs, that frame does not update the signal; the run does not report how many such frames there were. When a signal never gets a value, the run notes contain `no data for: SIGNAL`.
- Correction after editing supports only 8-bit checksums and the four algorithms; the AUTOSAR E2E profiles and 16-bit and 32-bit CRCs are not supported.
- A decoded export writes at most one time range per run; to export several ranges, run it several times.
- The event report covers one run; batch tasks have no combined event table. The event report cannot be turned on when the result tables are written in the `csv` or `jsonl` exchange formats.
- The holding durations of the `transition` rule are measured in actual time only; “message lost” accepts only signals defined in `signals`, not derived signals.
- The new ways of reading in this release were not tested on real CAN FD logs or on logs that contain error frames; raw-message CSV was tested with one column layout only.
- The files written by editing and by cutting into pieces were not each opened in CANoe.
- When a signal has an additional unit conversion (`scale` or `offset` is not the default), it cannot be compared with value-table texts.
- `dbc_invalid` can only be written per signal; there is no default switch per source.
- On the English public API pages, 15 return-type lines end with a Chinese full stop, and 17 pages lack the return-type line that the Chinese page has.
- All tests of this release were run three times on Windows: with Python 3.12, with Python 3.14 (the lowest allowed version of every dependency) and with Python 3.15 (newer versions of the dependencies). Python 3.13 was not tested again for this release; Linux is not tested.

## Platform and dependency ranges

The same as 0.5.0: Python is `>=3.12,<3.16`. NumPy is `>=1.26.3,<2.6` on Python 3.12, `>=2.1,<2.6` on Python 3.13, `>=2.3.2,<2.6` on Python 3.14 and `>=2.5.2,<2.6` on Python 3.15; python-can is `==4.6.1`, cantools is `>=39.4.3,<46`, and jsonschema is `>=4.25.1,<4.27`. Other dependencies are listed in the [installation guide](../Current/en/installation.md); exact dependency snapshots exist only for Python 3.12 and 3.13, see the [constraint files](../../requirements/README.md).

In this release, part of the BLF reading and of the decoding no longer goes through python-can and cantools frame by frame (see “Performance”). Dedicated tests compare, frame by frame, the frames and values read in both ways; they were run with python-can 4.6.1 and with cantools 39.4.3 and 45.1.2.

## Installing this release

Install this release from PyPI in a new environment and check your own tasks (the example uses Python 3.12; for 3.13 to 3.15 replace `-3.12` with that version):

```powershell
py -3.12 -m venv .venv-060
.\.venv-060\Scripts\python.exe -m pip install "chronaxis==0.6.0"
.\.venv-060\Scripts\python.exe -m pip check
.\.venv-060\Scripts\python.exe -m chronaxis guide --language en
.\.venv-060\Scripts\python.exe -m chronaxis manual --language en
```

After upgrading, first run `python -m chronaxis validate CONFIG` on your configurations: rename any signal or derived quantity called `time`, `elapsed` or `time_of_day` as the error message says. If an ASC or raw-message CSV source should still be checked line by line, write `input_check: full` under the source's `reader`. Then run the analysis.

Maintainer: liuyaoze, work@liuyaoze.com.

# Converting CAN Log Files

`chronaxis can convert` converts ASC, BLF and MF4 files into ASC, BLF, MF4 or frame CSV files. On the way it can cut out one or more time ranges, keep only some message IDs and channels, and merge files that were recorded on separate channels into one. It does no analysis and decodes no signals, so it **does not need a DBC**; only [editing frames by signal](frame-edit.md) needs one. Conversion does not change the ID, data or channel of a frame (unless you write [`--channel-map`](#convert-channels) or [edit by signal](frame-edit.md)), nor the recorded date and time of any frame (unless you write [`--file-merge move_to_follow`](#convert-file-merge) or [`--time-shift`](#convert-channels)); how the times are written in the output follows the rules in [Written times and the date line](#convert-times).

Typical uses:

- Converting BLF to ASC (or back) for another tool; see [Output format](#convert-format).
- A logger split one recording into volumes whose line times each restart at 0. After conversion the files share one date line, so loading them together in CANoe lays them out in their real order; see [Written times and the date line](#convert-times).
- Cutting the time around a fault out of a long recording; see [Cutting time ranges](#convert-range).
- Cutting a long recording into smaller files by duration or frame count, for sending them or opening them in other tools; see [Cutting a large file into pieces](#convert-pieces).
- Keeping only some messages or one channel; see [Filtering by message ID and channel](#convert-filter).
- Merging two buses recorded by two loggers into one file; see [Merging files recorded on separate channels](#convert-channels).
- Setting a signal to a given value, for example to make test data with an abnormal voltage or a speed of 0, with counters and checksums still correct; see [Editing frames by signal](frame-edit.md).
- To see the decoded signal values of frames, use [Exporting decoded CAN frames to CSV](frame-decode.md) (`chronaxis can decode`).

Every example in this chapter can be run as written: open a terminal in the [manual's examples folder](installation.md#find-examples); the bundled data is in `data/can/convert`. `vol1.asc`, `vol2.asc` and `vol3.asc` are three volumes of one recording with the date lines 15:59:06, 15:59:16 and 15:59:26, and the line times of each volume start at 0. Channel 1 has `0x100` every 2 s, channel 2 has `0x1E5` at seconds 1 and 5, and only `vol2.asc` has one `0x200` at second 3. `loggerA.blf` and `loggerB.blf` stand for two loggers recording at the same time. All of this is synthetic data, made for explanation only. In the example output, `<result-folder>` and `<examples>` stand for the actual absolute paths.

<a id="convert-options"></a>
## Command syntax and options

```text
chronaxis can convert INPUT... --output RESULT-FOLDER --name OUTPUT-NAME [other options]
```

|Option|Required|When omitted|What it does|Effect on frame times|Details|
|---|---|---|---|---|---|
|INPUT...|yes|—|ASC, BLF and MF4 files, folders or wildcards, several allowed; or one conversion configuration file|—|[Input files](#convert-input)|
|`--output FOLDER`|yes|—|The result folder, created if missing; existing files are never overwritten|—|[Result folder](#convert-output)|
|`--name NAME`|yes|—|Output file name without extension; may use the placeholders `{source}`, `{range}` and `{piece}`|—|[Output file names](#convert-name)|
|`--format asc\|blf\|csv\|mf4`|when formats are mixed in the input|ASC for all-ASC input, BLF for all-BLF input, MF4 for all-MF4 input|Output format|CSV keeps only microseconds and has no date line|[Output format](#convert-format)|
|`--merge`|no|one file per source file|Writes all frames into one file|—|[One file per source or a single file](#convert-merge)|
|`--range [NAME=]START~END`|no|all frames are converted|Cuts a time range; may be repeated|the date line comes from the first frame written in each range|[Cutting time ranges](#convert-range)|
|`--piece-duration TIME`|no|no pieces|Cuts the output into pieces of at most this long, for example `600s`; use this or `--piece-frames`|all pieces share one date line and their times run on|[Cutting a large file into pieces](#convert-pieces)|
|`--piece-frames FRAMES`|no|no pieces|Cuts the output into pieces of at most this many frames, for example `1000000`|as above|as above|
|`--id ID`|no|no selection by ID|Writes only these message IDs; may be repeated|the date line comes from the first frame written after filtering|[Filtering by message ID and channel](#convert-filter)|
|`--exclude-id ID`|no|nothing excluded|Does not write these message IDs; may be repeated|as above|as above|
|`--channel CHANNEL`|no|no selection by channel|Writes only frames of these channels; may be repeated|as above|as above|
|`--file-merge VALUE`|no|`merge_by_time`, details under Details|How several files are joined in time: `strict_validation`, `merge_by_time`, `move_to_follow`|`move_to_follow` moves the frame times of later files|[Joining files in time](#convert-file-merge)|
|`--channel-map FILE=CHANNEL`|no|channels unchanged|Puts the frames of a file on another channel; may be repeated|—|[Merging files recorded on separate channels](#convert-channels)|
|`--time-shift FILE=TIME`|no|no shift|Moves all frame times of a file; may be repeated|moves the frame times of that file|as above|
|`--process-count N`|no|1, or the value in the configuration file|Maximum number of processes for reading ASC|—|—|
|`--json`|no|a text summary is printed|Prints one JSON line at the end, for programs|—|[Result folder](#convert-output)|

Only the input, `--output` and `--name` are required. Three common examples:

```powershell
chronaxis can convert data/can/convert/vol*.asc --format blf --merge --name all --output result-folder
```

converts the three volumes into one BLF file `all.blf`.

```powershell
chronaxis can convert data/can/convert/vol*.asc --range "2026-07-03 15:59:18~2026-07-03 15:59:28" --merge --name cut --output result-folder
```

cuts out the 10 seconds from 15:59:18 to 15:59:28 (exclusive) into `cut.asc`.

```powershell
chronaxis can convert data/can/convert/vol*.asc --id 0x1E5 --merge --name id_1E5 --output result-folder
```

writes only the frames with ID `0x1E5`, into `id_1E5.asc`.

<a id="convert-input"></a>
## Input files

The inputs follow `can convert` and can be:

- one or more files: `data/can/convert/vol1.asc data/can/convert/vol2.asc`;
- a folder: all ASC, BLF and MF4 (`.mf4`, `.mdf`) files in it are read;
- a wildcard: `data/can/convert/vol*.asc`.

The forms can be mixed, and so can the formats (then `--format` is required). Folders and wildcards are sorted by natural file name order (`vol2` before `vol10`); with `--file-merge strict_validation` this order is the reading order.

With a single input file `--name` needs no placeholder, for example:

```powershell
chronaxis can convert data/can/convert/vol2.asc --name vol2_only --output result-folder
```

writes `vol2_only.asc`.

Raw CAN CSV needs a column mapping, which the command line cannot express, so it can only be converted with a [conversion configuration file](#convert-config). If the only input is one `.yaml`, `.yml` or `.json` file, the program reads it as a conversion configuration.

<a id="convert-format"></a>
## Output format (--format)

Without `--format`, all-ASC input is written as ASC, all-BLF input as BLF and all-MF4 input as MF4; with several formats `--format` is required, otherwise the program reports `The input files have different formats; write --format asc, blf, csv or mf4`.

|Output format|How it is written|
|---|---|
|`asc`|Vector ASC with a date line in the header. When the source is ASC too, each frame line is copied from the original file and only the time at the start of the line changes (the original column widths, spaces and trailing content stay); when the source is BLF or MF4 the program writes its own layout. Times keep nanoseconds: 6 decimals for whole microseconds, otherwise 9|
|`blf`|BLF. When the source is BLF too, the original frame object types are kept; times to nanoseconds|
|`mf4`|MDF 4.1, which measurement programs can open; times to nanoseconds. For frames of different kinds at the same time, the time zone in the header and other details see [Converting to MF4](mdf-files.md#mdf-convert)|
|`csv`|Frame CSV, GBK encoded, with the header `序号,通道,传输方向,时间戳,ID,帧格式,帧类型,长度,数据,` (row number, channel, direction, timestamp, ID, frame format, frame type, length, data). The timestamp is the time of day as "hours:minutes:seconds.milliseconds.microseconds"; anything below 1 microsecond is dropped and there is no date. Only classic data frames and remote frames are written; error frames or CAN FD frames stop the conversion with an error|

For example, writing `vol1.asc` as CSV:

<!-- convert-run -->
```powershell
chronaxis can convert data/can/convert/vol1.asc --format csv --name vol1 --output result-folder
```

The written `vol1.csv` (the Chinese column and cell texts are what the program writes; `接收` means received, `标准帧` standard frame, `数据帧` data frame):

<!-- convert-file: vol1.csv -->
```text
序号,通道,传输方向,时间戳,ID,帧格式,帧类型,长度,数据,
0,1,接收,15:59:06.000.0,0x00000100,标准帧,数据帧,0x08,10 00 00 00 00 00 00 00 ,
1,2,接收,15:59:07.000.0,0x000001e5,标准帧,数据帧,0x04,10 20 30 10 ,
2,1,接收,15:59:08.000.0,0x00000100,标准帧,数据帧,0x08,11 00 00 00 00 00 00 00 ,
3,1,接收,15:59:10.000.0,0x00000100,标准帧,数据帧,0x08,12 00 00 00 00 00 00 00 ,
4,2,接收,15:59:11.000.0,0x000001e5,标准帧,数据帧,0x04,10 20 30 11 ,
5,1,接收,15:59:12.000.0,0x00000100,标准帧,数据帧,0x08,13 00 00 00 00 00 00 00 ,
6,1,接收,15:59:14.000.0,0x00000100,标准帧,数据帧,0x08,14 00 00 00 00 00 00 00 ,
```

<a id="convert-merge"></a>
## One file per source or a single file (--merge)

By default each source file is written to its own output file; with `--merge` all frames go into one file.

|Written as|Output files|`--name`|
|---|---|---|
|no `--merge`, several source files|one per source file; a source file with no frames in range gets no empty file|must contain `{source}`, replaced by each source file name|
|no `--merge`, one source file|one|no placeholder needed|
|`--merge`|one, sorted by time|may not contain `{source}`|
|several ranges (`--range` given more than once)|one set per range, by the rules above|must also contain `{range}`|

Without `--merge` the three volumes give three files:

<!-- convert-run -->
```powershell
chronaxis can convert data/can/convert/vol*.asc --name "{source}_out" --output result-folder
```

<!-- convert-output -->
```text
converted      3 source files -> 3 ASC files
output folder  <result-folder>
  vol1_out.asc  7 frames  2026-07-03 15:59:06.000 ~ 15:59:14.000
  vol2_out.asc  8 frames  2026-07-03 15:59:16.000 ~ 15:59:24.000
  vol3_out.asc  7 frames  2026-07-03 15:59:26.000 ~ 15:59:34.000
record         <result-folder>\conversion_record_20261228_091130_702603.txt
html report    <result-folder>\conversion_report_20261228_091130_702603.html
file order     merge_by_time (frames sorted by recorded time)
note           ASC relative time restarts at each volume's own date; the volumes were joined by the date of the first file: vol2.asc+10 s, vol3.asc+20 s
```

With `--merge` they give one file:

<!-- convert-run -->
```powershell
chronaxis can convert data/can/convert/vol*.asc --merge --name all --output result-folder
```

<!-- convert-output -->
```text
converted      3 source files -> 1 ASC file
output folder  <result-folder>
  all.asc  22 frames  2026-07-03 15:59:06.000 ~ 15:59:34.000
record         <result-folder>\conversion_record_20261228_091132_097785.txt
html report    <result-folder>\conversion_report_20261228_091132_097785.html
file order     merge_by_time (frames sorted by recorded time)
note           ASC relative time restarts at each volume's own date; the volumes were joined by the date of the first file: vol2.asc+10 s, vol3.asc+20 s
```

Both ways write exactly the same frames with the same date line (see [Written times and the date line](#convert-times)); they only differ in how many files. Loaded together in CANoe, the separate files give the same time axis as the single file.

`--merge` and `--file-merge` are different things: `--merge` decides how many files are written, `--file-merge` decides how the source files are joined in time; you can write both.

The `html report` line is the [HTML report](html-report.md) of this conversion: the same content as the conversion record, laid out as a page for a browser; `--no-report` leaves it out.

The `note` line in the terminal is an explanation, not an error: these three ASC volumes each count from their own date line, and the program put them on one time axis by their dates; see [Joining files in time](#convert-file-merge).

<a id="convert-name"></a>
## Output file names (--name)

`--name` is required; the program never invents a name. Give a file name without an extension; the program adds `.asc`, `.blf`, `.mf4` or `.csv` for the output format. You may write the extension if it matches the output format: for ASC output `all.asc` works too, `all.blf` is an error.

When one conversion writes several files, placeholders keep the names apart:

|Placeholder|Replaced by|Required when|
|---|---|---|
|`{source}`|the source file name without extension|several source files without `--merge`|
|`{range}`|the name of a cut range|cutting several ranges|
|`{piece}`|the number of the piece, from 1; with 10 or more pieces in one output the numbers get leading zeros (01 to 12)|`--piece-duration` or `--piece-frames` is given|

No other braces are allowed. Names may not contain `\ / : * ? " < > |`, may not be `.` or `..`, and may have at most 128 characters including the extension. PowerShell treats unquoted braces as a script block, so quote names with placeholders, e.g. `--name "{source}_out"`.

Before running, the program checks every possible output name: no two files of one conversion may share a name (ignoring case), and if the result folder already holds a file with one of these names it reports them and writes nothing. Existing files are never overwritten.

<a id="convert-times"></a>
## Written times and the date line

### The date and time of a frame do not change

Every frame keeps its recorded date and time through the conversion. Only two options move frames in time:

- `--file-merge move_to_follow`: from the second file on, each later file is moved as a whole to follow the one before; see [Joining files in time](#convert-file-merge).
- `--time-shift FILE=TIME`: moves all frames of that file; see [Merging files recorded on separate channels](#convert-channels).

### One date line per conversion

Each line of an ASC file starts with the seconds since the date line, so the same date and time is written as different seconds under different date lines. A conversion therefore **uses one time reference: the date of the file holding the first frame written**. ASC output uses that file's date line; BLF has no date line, and the header start time becomes the millisecond of the first frame written. Without `--merge`, all files written in one conversion use this same reference. With several ranges, each range has its own.

With several source files the seconds at the start of the lines of later files are therefore recalculated. In the example without `--merge` in the previous section, `vol2_out.asc` uses the date line of `vol1.asc` (15:59:06), and the frame at second 0 is written at second 10:

<!-- convert-run -->
```powershell
chronaxis can convert data/can/convert/vol*.asc --name "{source}_out" --output result-folder
```

<!-- convert-file: vol2_out.asc -->
```text
date Fri Jul 03 03:59:06.000 pm 2026
base hex  timestamps absolute
no internal events logged
Begin Triggerblock Fri Jul 03 03:59:06.000 pm 2026
  10.000000 1  100             Rx   d 8 20 00 00 00 00 00 00 00
  11.000000 2  1E5             Rx   d 4 10 20 30 20
  12.000000 1  100             Rx   d 8 21 00 00 00 00 00 00 00
  13.000000 1  200             Rx   d 2 AA 55
  14.000000 1  100             Rx   d 8 22 00 00 00 00 00 00 00
  15.000000 2  1E5             Rx   d 4 10 20 30 21
  16.000000 1  100             Rx   d 8 23 00 00 00 00 00 00 00
  18.000000 1  100             Rx   d 8 24 00 00 00 00 00 00 00
End TriggerBlock
```

In the original `vol2.asc` the date line is 15:59:16 and the first line says `0.000000`. Both mean 15:59:16; the date and time of the frame did not change.

"The first frame written" is the first frame actually written after cutting and filtering, so cutting and filtering can change which file gives the reference:

|Case|Whose date is used|Seconds written at the start of the lines|
|---|---|---|
|several source files, no cutting or filtering|the first file|the first file as in the original; later files recalculated (e.g. second 0 of `vol2` becomes 10)|
|a single file|that file|as in the original|
|cutting time ranges (`--range`)|the file holding the first frame written in each range|as in the original when a range lies in one file; across files, as in the first row|
|filtering by ID or channel (`--id`, `--exclude-id`, `--channel`)|the file holding the first frame written after filtering|when only frames of a later file remain, that file's own date line is used; example below|
|CSV output (`--format csv`)|—|no date line; each line has the time of day|
|source without a date (ASC without a date line, or raw CAN CSV with elapsed time only)|—|no date line, only elapsed seconds|

For example, keeping only `0x200`, which is only in `vol2.asc`: the written file uses the date line of `vol2.asc`, and the line times match the original:

<!-- convert-run -->
```powershell
chronaxis can convert data/can/convert/vol*.asc --id 0x200 --name "{source}_0x200" --output result-folder
```

<!-- convert-file: vol2_0x200.asc -->
```text
date Fri Jul 03 03:59:16.000 pm 2026
base hex  timestamps absolute
no internal events logged
Begin Triggerblock Fri Jul 03 03:59:16.000 pm 2026
   3.000000 1  200             Rx   d 2 AA 55
End TriggerBlock
```

One conversion cannot give each output file its own date line. To keep the original date line of every file, convert the files one at a time, like the `vol2.asc` example in [Input files](#convert-input).

<a id="convert-range"></a>
## Cutting time ranges (--range)

Each `--range` cuts one range and may be repeated:

```powershell
chronaxis can convert data/can/convert/vol*.asc --range "2026-07-03 15:59:18~2026-07-03 15:59:28" --merge --name cut --output result-folder
```

A range is `start~end`: the start is included, the end is not. Whether a frame is in the range is judged by the exact time recorded in the file: a frame exactly at the start is written and a frame exactly at the end is not, the same for ASC, BLF and MF4, so two ranges that meet neither lose a frame nor write one twice. Leave one side empty for no limit: `"2026-07-03 15:59:18~"` runs to the end, and `"~2026-07-03 15:59:18"` starts at the first frame, see [Only an end](#convert-range-end). The cut files write times by the rules in [Written times and the date line](#convert-times): the first frame of the example is in `vol2.asc`, so the date line of `vol2.asc` is used.

### How to write times

Write times the way the file records them:

|Time recorded in the file|Write|Example|
|---|---|---|
|ASC date line, BLF or MF4 header (with date)|date and time, the date is required|`2026-07-03 15:59:18.5`|
|seconds carried by ASC, BLF and MF4 frames|`file@seconds`|`vol2.asc@2.5`|
|raw CAN CSV with date-time column|date and time|`2026-07-03 15:59:18.5+08:00`|
|raw CAN CSV with time-of-day column|time of day only|`15:59:18.5`|
|raw CAN CSV with numeric timestamps|the number as in the file|`1783065558.5`|

**Frame seconds** are the seconds at the start of each ASC line, or the seconds of a BLF or MF4 frame after the file's header start time; they are not seconds since 1970. Every volume starts at 0, so with several input files write `file@seconds`:

- An end without a file name uses the start's file: `vol2.asc@2~6` is 2 to 6 s of the second volume.
- Across volumes write the file on both sides: `vol2.asc@6~vol3.asc@2`.
- With a single input file the seconds alone are enough: `2~6`.

<!-- convert-run -->
```powershell
chronaxis can convert data/can/convert/vol*.asc --range vol2.asc@2~6 --name "{source}_2to6" --output result-folder
```

<!-- convert-output -->
```text
converted      3 source files -> 1 ASC file
output folder  <result-folder>
  vol2_2to6.asc  4 frames  2026-07-03 15:59:18.000 ~ 15:59:21.000
record         <result-folder>\conversion_record_20261228_091136_401523.txt
html report    <result-folder>\conversion_report_20261228_091136_401523.html
file order     merge_by_time (frames sorted by recorded time)
note           ASC relative time restarts at each volume's own date; the volumes were joined by the date of the first file: vol2.asc+10 s, vol3.asc+20 s
```

The date-time column of raw CAN CSV is recorded in UTC; add a time zone to the cut times (or declare `time.timezone` on the source in the conversion configuration).

<a id="convert-range-end"></a>
### Only an end

When the start is empty, the cut runs from the first frame to the end time. This example takes the first 4 seconds of `vol1.asc`:

<!-- convert-run -->
```powershell
chronaxis can convert data/can/convert/vol1.asc --range "~vol1.asc@4" --name head --output result-folder
```

<!-- convert-output -->
```text
converted      1 source file -> 1 ASC file
output folder  <result-folder>
  head.asc  3 frames  2026-07-03 15:59:06.000 ~ 15:59:08.000
record         <result-folder>\conversion_record_20261228_091137_785689.txt
html report    <result-folder>\conversion_report_20261228_091137_785689.html
file order     merge_by_time (frames sorted by recorded time)
```

`vol1.asc` has frames at 0, 1, 2, 4 s and so on. The three frames at 0, 1 and 2 s are written; the frame exactly at 4 s is at the end and is not. The end can also be a date and time: `--range "~2026-07-03 15:59:10"` gives the same result. In a conversion configuration, this item of `ranges` has only `end`:

```yaml
ranges:                          # time ranges to cut
  - end: vol1.asc@4              # only an end: from the first frame up to 4 s (not included)
```

### 12-hour and 24-hour clocks

A time **without am/pm is read on the 24-hour clock**: `15:59:10` is 3:59 pm. A time **with am/pm is read on the 12-hour clock**: `3:59:10 pm` equals `15:59:10`, `12:00:00 am` is midnight and `12:00:00 pm` is noon.

Times are compared with **the date and time recorded in the file**, not with when things really happened. Some loggers record afternoon logs as "03:59:06 am"; to cut such files write the file's time, `2026-07-03 03:59:10` or `2026-07-03 3:59:10 am`. Writing `2026-07-03 15:59:10` reports `No frames in these ranges` and lists the first and last times recorded in the files, so you can correct it.

### Several ranges

With several ranges every range needs a name (before `=`) and `--name` must contain `{range}`:

<!-- convert-run -->
```powershell
chronaxis can convert data/can/convert/vol*.asc --range first=vol1.asc@4~8 --range second=vol3.asc@0~4 --name "{source}_{range}" --output result-folder
```

<!-- convert-output -->
```text
converted      3 source files -> 2 ASC files
output folder  <result-folder>
  vol1_first.asc   3 frames  2026-07-03 15:59:10.000 ~ 15:59:12.000
  vol3_second.asc  3 frames  2026-07-03 15:59:26.000 ~ 15:59:28.000
record         <result-folder>\conversion_record_20261228_091139_176170.txt
html report    <result-folder>\conversion_report_20261228_091139_176170.html
file order     merge_by_time (frames sorted by recorded time)
note           ASC relative time restarts at each volume's own date; the volumes were joined by the date of the first file: vol2.asc+10 s, vol3.asc+20 s
```

Each range takes its own date line, so `vol3_second.asc` uses the date line of `vol3.asc`, and its line times match the original. Without `--merge`, a range spanning volumes writes one file for each source file it touches; ranges may overlap, and the overlap is written in each range; all ranges are written in one read. Range names may not contain `\ / : * ? " < > | = ~ { }` and must be unique.

<a id="convert-pieces"></a>
## Cutting a large file into pieces (--piece-duration, --piece-frames)

A long recording can be cut into several files by duration or by frame count, to send it more easily or to look at it piece by piece in a tool that cannot open large files. Use one of the two options:

- `--piece-duration TIME`: each piece holds at most this long; units `s`, `ms`, `us` or `ns` (10 minutes is `600s`).
- `--piece-frames FRAMES`: each piece holds at most this many frames, a positive whole number; the last piece may hold fewer.

The name must contain `{piece}`, which becomes the number of the piece. Joining the three volumes into one output and cutting it every 10 seconds:

<!-- convert-run -->
```powershell
chronaxis can convert data/can/convert/vol*.asc --merge --piece-duration 10s --name "part_{piece}" --output result-folder
```

<!-- convert-output -->
```text
converted      3 source files -> 3 ASC files
output folder  <result-folder>
  part_1.asc  7 frames  2026-07-03 15:59:06.000 ~ 15:59:14.000
  part_2.asc  8 frames  2026-07-03 15:59:16.000 ~ 15:59:24.000
  part_3.asc  7 frames  2026-07-03 15:59:26.000 ~ 15:59:34.000
record         <result-folder>\conversion_record_20261228_091140_582178.txt
html report    <result-folder>\conversion_report_20261228_091140_582178.html
file order     merge_by_time (frames sorted by recorded time)
note           ASC relative time restarts at each volume's own date; the volumes were joined by the date of the first file: vol2.asc+10 s, vol3.asc+20 s
pieces         every 10 s
```

How the pieces are cut:

- **By duration**: the first piece starts at the start point, and every duration a new piece begins. The start point is the start of the cut range (when `--range` is given with a start), otherwise the first frame of this output. A piece includes its start and excludes its end, judged by the exact recorded times, so a frame exactly on a boundary goes to the next piece. The example starts at 15:59:06, so the frame at 15:59:16 is in the second piece.
- **By frame count**: a new piece begins after every N frames in the written order. Several frames at the same time may land in two pieces.
- **Everything else first**: cutting ranges, filtering by ID and channel, changing channels and moving times, and joining by `--file-merge` all happen before the cut; only written frames are counted.
- **No files for empty stretches**: when the recording stops for a long time and a whole duration has no frame, no empty file is written, and the numbers do not skip. The start and end of each piece are in the conversion record.
- **Leading zeros**: with 10 or more pieces in one output the numbers get leading zeros to the same width (01 to 12 for 12 pieces), so sorting by file name is sorting by time.

Without `--merge` (one output per source file, the default) the output of each source file is cut on its own, and the name also needs `{source}`; with several cut ranges each range is cut on its own, and the name also needs `{range}`. Every 5 frames of each volume:

<!-- convert-run -->
```powershell
chronaxis can convert data/can/convert/vol*.asc --piece-frames 5 --name "{source}_{piece}" --output result-folder
```

<!-- convert-output -->
```text
converted      3 source files -> 6 ASC files
output folder  <result-folder>
  vol1_1.asc  5 frames  2026-07-03 15:59:06.000 ~ 15:59:11.000
  vol1_2.asc  2 frames  2026-07-03 15:59:12.000 ~ 15:59:14.000
  vol2_1.asc  5 frames  2026-07-03 15:59:16.000 ~ 15:59:20.000
  vol2_2.asc  3 frames  2026-07-03 15:59:21.000 ~ 15:59:24.000
  vol3_1.asc  5 frames  2026-07-03 15:59:26.000 ~ 15:59:31.000
  vol3_2.asc  2 frames  2026-07-03 15:59:32.000 ~ 15:59:34.000
record         <result-folder>\conversion_record_20261228_091141_974402.txt
html report    <result-folder>\conversion_report_20261228_091141_974402.html
file order     merge_by_time (frames sorted by recorded time)
note           ASC relative time restarts at each volume's own date; the volumes were joined by the date of the first file: vol2.asc+10 s, vol3.asc+20 s
pieces         every 5 frames
```

All pieces share the date line of this output (BLF: the start time in the file header), and their times run on, as with [one file per source](#convert-merge):

- Loaded together in CANoe, the pieces follow each other instead of lying on top of each other.
- Loaded alone, a piece starts at its place in the whole recording (with pieces of 600 seconds, the third piece starts at 1200 s), not at 0.

The conversion record and the summary get a `pieces` line with the way of cutting; the summary lists only the first 20 files, the record lists them all. In a conversion configuration file write `outputs.can_frames.pieces`; see [Converting with a configuration file](#convert-config).

Cutting still reads the input once. For ten real BLF files (9,355,304 frames) joined into one output, pieces of 600 seconds took about 1.5 seconds longer than no pieces (measured once on the development computer; for orientation only).

<a id="convert-filter"></a>
## Filtering by message ID and channel (--id, --exclude-id, --channel)

To keep only some messages or channels, use these options; each may be repeated:

|Option|Effect|Example|
|---|---|---|
|`--id`|write only these message IDs|`--id 0x1E5 --id 0x100-0x1FF`|
|`--exclude-id`|do not write these message IDs|`--exclude-id 0x7DF`|
|`--channel`|write only frames of these channels, counted from 1|`--channel 2`|

<!-- convert-run -->
```powershell
chronaxis can convert data/can/convert/vol*.asc --id 0x100-0x2FF --exclude-id 0x200 --channel 1 --merge --name ch1 --output result-folder
```

<!-- convert-output -->
```text
converted      3 source files -> 1 ASC file
output folder  <result-folder>
  ch1.asc  15 frames  2026-07-03 15:59:06.000 ~ 15:59:34.000
record         <result-folder>\conversion_record_20261228_091143_376858.txt
html report    <result-folder>\conversion_report_20261228_091143_376858.html
file order     merge_by_time (frames sorted by recorded time)
note           ASC relative time restarts at each volume's own date; the volumes were joined by the date of the first file: vol2.asc+10 s, vol3.asc+20 s
filter         IDs 0x100-0x2FF; excluded IDs 0x200; channels 1
```

How to write an ID: with `0x` it is hexadecimal (`0x1E5`); digits only are decimal (`485`, the same as `0x1E5`); a range is `0x100-0x1FF`, both ends included. Hexadecimal without `0x` (such as `1E5`) is not understood; the error names which `--id` it was.

Rules:

- Only the ID value is compared: a standard and an extended frame with the same value both match.
- With both `--id` and `--exclude-id`, selection comes first, then exclusion: the example selects `0x100`–`0x2FF`, then removes `0x200`.
- Options given together must all match: the example keeps only frames on channel 1.
- Error frames have no ID: with `--id` they are not written; with only `--exclude-id` or `--channel` their channel decides. Remote and CAN FD frames are filtered by ID and channel.
- Filtered-out frames are neither written nor counted; kept frames keep their content and their date and time. The seconds at the start of the lines follow the file holding the first frame written after filtering, and may differ from the unfiltered conversion; see [Written times and the date line](#convert-times).
- If nothing is left after filtering (with time ranges, if any range is left empty), the command stops with an error that lists the message IDs (up to 20) and channels actually in the files, and writes no file:

<!-- convert-run error -->
```powershell
chronaxis can convert data/can/convert/vol*.asc --id 0x7FF --merge --name none --output result-folder
```

<!-- convert-output -->
```text
Conversion failed (this run's files in the result folder were deleted; existing files are unchanged): No frames match the filter (ID 0x7FF) in the whole input. Frame IDs in the files: 0x100, 0x1E5, 0x200 (3 in all); channels: 1, 2; check the filter
```

If you don't know which IDs and channels a file has, look first with [`chronaxis inspect`](cli.md#查看输入概览). The filter is written into the conversion record. In a conversion configuration it goes under `outputs.can_frames.filter`, see [Converting with a configuration file](#convert-config); frame export in an analysis configuration accepts the same `filter`, see [CAN frame export](can-exports.md).

<a id="convert-file-merge"></a>
## Joining files in time (--file-merge)

With several input files, `--file-merge` decides how they are joined in time. The values are the same as `file_merge` in analysis configurations:

|Value|What it does|Frame times|
|---|---|---|
|`merge_by_time` (default)|sorts all frames by recorded date and time; writes a warning when neighboring files overlap by more than 1 s|unchanged|
|`strict_validation`|reads the files one after another in the given order; stops with an error when a file starts before the previous one ends|unchanged|
|`move_to_follow`|the first file stays; from the second file on, each later file is moved as a whole so that its first frame comes 1 microsecond after the last frame of the previous file, file by file|the frame times of later files are moved|

Without `--file-merge` the program uses `merge_by_time`, except in two cases where the times of the files cannot be compared; then it reads them in the given order (like `strict_validation`, still stopping when time goes back) and writes a note: an ASC or MF4 file has no date, or formats are mixed in one conversion.

When several ASC volumes each count from their own date line, the terminal and the `note` of the conversion record say so (see the example in [One file per source or a single file](#convert-merge)): the program put the volumes on one time axis by their dates. Timeline diagrams of the values and when to choose each are in [Choose the file ordering](continuous-files.md#file-merge).

When the dates of the volumes stop at whole seconds and the boundaries overlap, the default `merge_by_time` makes the frames of the two volumes alternate at the boundary, and values jump back and forth in CANoe. Then write `move_to_follow`. In the example below the three volumes have gaps between them; moving closes the gaps, and the program writes warnings:

<!-- convert-run -->
```powershell
chronaxis can convert data/can/convert/vol*.asc --file-merge move_to_follow --merge --name follow --output result-folder
```

<!-- convert-output -->
```text
converted      3 source files -> 1 ASC file
output folder  <result-folder>
  follow.asc  22 frames  2026-07-03 15:59:06.000 ~ 15:59:30.000002
record         <result-folder>\conversion_record_20261228_091146_185625.txt
html report    <result-folder>\conversion_report_20261228_091146_185625.html
file order     move_to_follow (each file moved to follow the one before)
note           ASC relative time restarts at each volume's own date; the volumes were joined by the date of the first file: vol2.asc+10 s, vol3.asc+20 s
               move_to_follow: vol2.asc moved by -1.999999 s
               move_to_follow: vol3.asc moved by -3.999998 s
               Warning: vol2.asc was moved earlier by 1.999999 s. There was a gap after the previous file, and moving closed it.
               Warning: vol3.asc was moved earlier by 3.999998 s. There was a gap after the previous file, and moving closed it.
```

The shift of each file is written in the `note` lines of the terminal summary and the conversion record. In a conversion configuration write `file_merge` in the source.

<a id="convert-channels"></a>
## Merging files recorded on separate channels (--channel-map, --time-shift)

Sometimes the CAN channels of one event are recorded into separate files, for example two loggers each recording one bus. The two files cover almost the same time; merged into one file they can be viewed together in CANoe:

```text
times written in the files (later to the right)
A.blf  |11111111111111111111111111|   logger A records the powertrain bus as channel 1
B.blf  |11111111111111111111111111|   logger B records the chassis bus, also as channel 1

merged, with B.blf put on channel 2
out    |12121212121212121212121212|   sorted by time; frames of A on channel 1, frames of B on channel 2
```

Both loggers usually write their bus as channel 1. A plain merge sorts the frames by time, but both buses are on channel 1 and cannot be told apart, and IDs present on both buses (for example messages forwarded by a gateway) jump between the values of the two buses. So give one file another channel when merging.

### Look at the two files with inspect first

[`chronaxis inspect`](cli.md#查看分卷交界) treats two files that overlap by more than half of the shorter one as recorded at the same time, lists the channels of each, the IDs on both and how to remap. The bundled `loggerA.blf` (`0x100`) and `loggerB.blf` (`0x300`) are both written as channel 1, and `loggerB.blf` starts 0.2 s after `loggerA.blf`:

<!-- convert-run -->
```powershell
chronaxis inspect data/can/convert/loggerA.blf data/can/convert/loggerB.blf
```

<!-- convert-output -->
```text
File: <examples>\data\can\convert\loggerA.blf
  BLF, 5 records: data frames 5, CAN FD 0, remote 0, error 0; extended 0
  Recorded time: 2026-07-03 15:59:06.000 ~ 15:59:10.000
  Date reference: 2026-07-03 15:59:06 (BLF header start time)
  Channels: channel 1: 5 frames
  Analysis time (relative): 1783094346 ~ 1783094350 s; write domain and offset in the config with this time
  (relative time for BLF keeps the timestamps in the file, usually seconds since 1970)
  - channel 1 0x100: 5 frames, 1783094346 ~ 1783094350 s, period 1000.0 ~ 1000.0 ms, DLC [8]
File: <examples>\data\can\convert\loggerB.blf
  BLF, 5 records: data frames 5, CAN FD 0, remote 0, error 0; extended 0
  Recorded time: 2026-07-03 15:59:06.200 ~ 15:59:10.200
  Date reference: 2026-07-03 15:59:06.2 (BLF header start time)
  Channels: channel 1: 5 frames
  Analysis time (relative): 1783094346.200000048 ~ 1783094350.200000048 s; write domain and offset in the config with this time
  (relative time for BLF keeps the timestamps in the file, usually seconds since 1970)
  - channel 1 0x300: 5 frames, 1783094346.200000048 ~ 1783094350.200000048 s, period 1000.0 ~ 1000.0 ms, DLC [2]

Volumes: 2 ASC/BLF files, in the given order
  1  loggerA.blf
     2026-07-03 15:59:06.000 ~ 15:59:10.000
  2  loggerB.blf (overlaps the previous volume by 3.800 s)
     2026-07-03 15:59:06.200 ~ 15:59:10.200
  Without file_merge, chronaxis run and can convert use merge_by_time (frames sorted by recorded time).
  loggerA.blf and loggerB.blf were recorded at the same time (overlap 3.800 s).
  Both use channel 1, and no ID is on both.
  To keep them apart in one file, give one of them another channel: --channel-map loggerB.blf=2
  Merge them with merge_by_time (the default). If they are parts of one recording, check the file order.
  move_to_follow is not suggested: some files were recorded at the same time, and moving them would put frames that happened together at different times.
```

### Changing channel numbers (--channel-map)

Following the suggestion, put `loggerB.blf` on another channel:

<!-- convert-run -->
```powershell
chronaxis can convert data/can/convert/logger*.blf --merge --channel-map loggerB.blf=2 --name two_loggers --output result-folder
```

<!-- convert-output -->
```text
converted      2 source files -> 1 BLF file
output folder  <result-folder>
  two_loggers.blf  10 frames  2026-07-03 15:59:06.000 ~ 15:59:10.200
record         <result-folder>\conversion_record_20261228_091148_899553.txt
html report    <result-folder>\conversion_report_20261228_091148_899553.html
file order     merge_by_time (frames sorted by recorded time)
note           loggerA.blf and loggerB.blf were recorded at the same time on different channels (loggerA.blf: 1; loggerB.blf: 2), so their frames were sorted by time.
channel map    loggerB.blf: all frames -> channel 2
```

- The files are sorted by the default `merge_by_time`. Do not use `move_to_follow`: it would put the whole of `loggerB.blf` after `loggerA.blf`.
- `--channel-map loggerB.blf=2` puts all frames of this file on channel 2; files without a mapping keep their channels.
- For a file with several channels, map each channel: `--channel-map B.blf:1=3 --channel-map B.blf:2=4` puts channel 1 on 3 and channel 2 on 4; other channels stay. Mapping the whole of a file that has several channels stops with an error instead of putting several buses on one channel.
- FILE is a file name; write a path when two inputs have the same name (in different folders); `*` and `?` wildcards work, for example `--channel-map "B_*.blf=2"` puts all volumes of B on channel 2.
- New channels are 1 to 255.
- Only the channel changes: when BLF is copied to BLF only the channel field of each frame object changes, and when ASC is copied to ASC only the channel number of each line changes (widened by one space when it gets longer); message IDs, data and times stay the same. Other output formats and frame CSV use the new channel directly.
- `--channel` selects channels after `--channel-map`.
- Channels are also changed when each source file is written to its own file (without `--merge`).

Without a mapping both files keep their frames on channel 1; the conversion completes, with a warning:

<!-- convert-run -->
```powershell
chronaxis can convert data/can/convert/logger*.blf --merge --name same_channel --output result-folder
```

<!-- convert-output -->
```text
converted      2 source files -> 1 BLF file
output folder  <result-folder>
  same_channel.blf  10 frames  2026-07-03 15:59:06.000 ~ 15:59:10.200
record         <result-folder>\conversion_record_20261228_091150_436577.txt
html report    <result-folder>\conversion_report_20261228_091150_436577.html
file order     merge_by_time (frames sorted by recorded time)
note           Warning: loggerA.blf and loggerB.blf overlap by 3.8 s and both have frames on channel 1. If they come from different buses, give one of them another channel (for example --channel-map loggerB.blf=2, or channel_map: 2 on its file item in a conversion file). If they are parts of one recording, check the file order.
```

### Notes about overlapping files

When two neighboring files overlap by more than 1 s, at the end of the conversion the program looks at the channels of each (after `--channel-map`):

|Channels of the two files|What is written|
|---|---|
|completely different|a note: the files were recorded at the same time on different channels and were sorted by time|
|some channel in common|a warning: both have frames on that channel and cannot be told apart after merging; it shows how to remap, with the new channel being the highest channel used by the two plus 1|
|`move_to_follow` moved a file by more than 1 s and the channels are completely different|besides the "moved by more than 1 s" warning, a hint that they may be recordings of different channels made at the same time and `merge_by_time` should be used|

When a mapping names a channel the file does not have (for example `B.blf:3=5` while `B.blf` has no channel 3), the conversion continues and a warning is written at the end.

### When the two loggers' clocks differ (--time-shift)

Files are merged by the dates and times written in them; how far the clocks of two loggers differ is not in the files, so the program cannot work it out. When you know the difference from the recording log, move one file as a whole with `--time-shift`. For example, if logger B's clock is known to run 0.2 s ahead of A:

<!-- convert-run -->
```powershell
chronaxis can convert data/can/convert/logger*.blf --merge --channel-map loggerB.blf=2 --time-shift loggerB.blf=-0.2s --name aligned --output result-folder
```

<!-- convert-output -->
```text
converted      2 source files -> 1 BLF file
output folder  <result-folder>
  aligned.blf  10 frames  2026-07-03 15:59:06.000 ~ 15:59:10.000
record         <result-folder>\conversion_record_20261228_091152_171113.txt
html report    <result-folder>\conversion_report_20261228_091152_171113.html
file order     merge_by_time (frames sorted by recorded time)
note           loggerA.blf and loggerB.blf were recorded at the same time on different channels (loggerA.blf: 1; loggerB.blf: 2), so their frames were sorted by time.
channel map    loggerB.blf: all frames -> channel 2
time shift     loggerB.blf: -0.200000 s
```

`loggerB.blf=-0.2s` moves all frame times of this file 0.2 s earlier; `+0.2s` moves them later; units are `s`, `ms`, `us` and `ns`. The shift is written in the `time shift` line of the terminal summary and the conversion record. Files are written as for `--channel-map`; the option can be repeated, once per file.

<a id="convert-output"></a>
## Result folder, terminal summary and conversion record (--output, --json)

- Converted files are written directly into the `--output` folder, without a subfolder. The folder may be reused.
- The program first writes into a private temporary folder inside the result folder and moves the files in only when all are complete, again without overwriting. On failure or cancellation it deletes only its own temporary files and the files it already moved in.
- A text conversion record `conversion_record_<time suffix>.txt` is also written into the result folder, describing how this conversion was done.

For example, writing only the frames of channel 2:

<!-- convert-run -->
```powershell
chronaxis can convert data/can/convert/vol*.asc --channel 2 --name "{source}_ch2" --output result-folder
```

The terminal shows:

<!-- convert-output -->
```text
converted      3 source files -> 3 ASC files
output folder  <result-folder>
  vol1_ch2.asc  2 frames  2026-07-03 15:59:07.000 ~ 15:59:11.000
  vol2_ch2.asc  2 frames  2026-07-03 15:59:17.000 ~ 15:59:21.000
  vol3_ch2.asc  2 frames  2026-07-03 15:59:27.000 ~ 15:59:31.000
record         <result-folder>\conversion_record_20261228_091153_584260.txt
html report    <result-folder>\conversion_report_20261228_091153_584260.html
file order     merge_by_time (frames sorted by recorded time)
note           ASC relative time restarts at each volume's own date; the volumes were joined by the date of the first file: vol2.asc+10 s, vol3.asc+20 s
filter         channels 2
```

The conversion record contains:

<!-- convert-record -->
```text
Chronaxis conversion record
created        2026-12-17 15:51:33 +08:00

input          data/can/convert/vol*.asc
source files   3
  1  <examples>\data\can\convert\vol1.asc
  2  <examples>\data\can\convert\vol2.asc
  3  <examples>\data\can\convert\vol3.asc

output folder  <result-folder>
output format  ASC, one file per source file
file order     merge_by_time (frames sorted by recorded time)
note           ASC relative time restarts at each volume's own date; the volumes were joined by the date of the first file: vol2.asc+10 s, vol3.asc+20 s
filter         channels 2

output files   3
  vol1_ch2.asc
    sources    vol1.asc
    frames     2
    from       2026-07-03 15:59:07.000
    to         2026-07-03 15:59:11.000
    date line  2026-07-03 15:59:06.000
    times      recorded date and time
  vol2_ch2.asc
    sources    vol2.asc
    frames     2
    from       2026-07-03 15:59:17.000
    to         2026-07-03 15:59:21.000
    date line  2026-07-03 15:59:06.000
    times      recorded date and time
  vol3_ch2.asc
    sources    vol3.asc
    frames     2
    from       2026-07-03 15:59:27.000
    to         2026-07-03 15:59:31.000
    date line  2026-07-03 15:59:06.000
    times      recorded date and time
```

What the lines mean:

|Line|Meaning|
|---|---|
|`created`|when the conversion ran, with the time zone|
|`device`|device label; only present when given through the Python function or the configuration's `metadata.device_label`|
|`input`, `source files`|the inputs as written on the command line, and the source files read in order after expansion|
|`output format`|the output format; `one file per source file`, or `merged into one file` with `--merge`|
|`file order`|how files were joined in time: `merge_by_time`, `strict_validation` or `move_to_follow`, with a short explanation in brackets; see [Joining files in time](#convert-file-merge)|
|`note`|notes and warnings, copied as written: ASC volumes placed by their own dates, why files were read in order when `--file-merge` was not given, how far `move_to_follow` moved each file, the channel notes for overlapping files (see [Notes about overlapping files](#convert-channels)); absent when there is nothing to note|
|`filter`|the filter: `IDs` is `--id`, `excluded IDs` is `--exclude-id`, `channels` is `--channel`; absent without filtering|
|`channel map`|the channel mapping of each file, one line per file, for example `loggerB.blf: all frames -> channel 2` or `B.blf: channel 1 -> 3, channel 2 -> 4`; absent without `--channel-map`|
|`time shift`|the time shift of each file, one line per file, for example `loggerB.blf: -0.200000 s`; absent without `--time-shift`|
|`ranges`|the cut ranges, one line each: range name and the start `~` end as written; absent without ranges|
|each file under `output files`|`range` it belongs to; `sources` it came from; `frames` count; `from` and `to` are the times written for its first and last frame; `date line` is the ASC date line; `times` is how times were written|

`from`, `to` and `date line` are dates and times (3 decimals when only milliseconds are needed, otherwise down to microseconds); outputs without a date show seconds followed by `s`. `times` is one of `recorded date and time` (the original recorded date and time), `capture date + elapsed time` (the date from `capture_date` plus elapsed time) and `elapsed time only (no date)`.

By default the terminal shows the text above. For programs add `--json`; the command then prints one JSON line: `status`, `output`, `files` (the written frame files), `record` (the conversion record path), `file_merge`, `file_merge_notes`, and `details`, the full content of the conversion record with times as integer nanoseconds (such as `first_ns`, `last_ns`, `date_line_ns`). With a channel mapping or a time shift, `details` also has `channel_map` (items with `file` and `map`, `map` being an integer or `{"old channel": new channel}`) and `time_shift` (items with `file` and `shift_ns`). `--format` already selects the output format, which is why this switch is `--json`.

<a id="convert-config"></a>
## Converting with a configuration file

If the only input is one `.yaml`, `.yml` or `.json` file, it is read as a conversion configuration. It is a subset of the analysis configuration and suits cases the command line cannot express: raw CAN CSV (column mapping), per-file `start` or `offset`; it can also hold a channel mapping and a time shift per file. The bundled [data/can/convert/convert.yaml](../examples/data/can/convert/convert.yaml) (its comments are in Chinese; translated here):

```yaml
sources:                         # the log files to convert; exactly one source
  - paths: vol*.asc              # input files, folders or wildcards; relative to this file's folder
outputs:                         # writing settings
  can_frames:                    # how frame files are written
    name: "{source}_ch1"         # output file name without extension; use placeholders such as {source} when several files are written
    format: asc                  # output format; asc is text, blf is binary, csv is a table with one frame per line
    filter:                      # write only some frames by message ID or channel; omit to write all frames
      channels: [1]              # write only frames of these channels, counted from 1
ranges:                          # time ranges to cut; omit to convert everything
  - start: vol2.asc@2            # start (included); written like --range, omit for the beginning
    end: vol3.asc@4              # end (excluded); across files write the file on both sides, omit for the end
```

<!-- convert-run -->
```powershell
chronaxis can convert data/can/convert/convert.yaml --output result-folder
```

<!-- convert-output -->
```text
converted      3 source files -> 2 ASC files
output folder  <result-folder>
  vol2_ch1.asc  5 frames  2026-07-03 15:59:18.000 ~ 15:59:24.000
  vol3_ch1.asc  2 frames  2026-07-03 15:59:26.000 ~ 15:59:28.000
record         <result-folder>\conversion_record_20261228_091155_106634.txt
html report    <result-folder>\conversion_report_20261228_091155_106634.html
file order     merge_by_time (frames sorted by recorded time)
note           ASC relative time restarts at each volume's own date; the volumes were joined by the date of the first file: vol2.asc+10 s, vol3.asc+20 s
filter         channels 1
```

|Field|Type|Required|Default|Values and meaning|
|---|---|---|---|---|
|sources|list|yes|none|Exactly one source, written as in the analysis configuration's [sources](inputs.md): `source_type`, per-file `start` and `offset`, `time`, `file_merge`, the `reader` column mapping of raw CAN CSV. `dbc_by_channel` only when `edits` are written (see [Editing frames by signal](frame-edit.md)); otherwise it is an error. File items in `paths` may also have `channel_map` and `time_shift` (accepted only in conversion configurations).|
|sources[].paths[].channel_map|integer or object|no|no mapping|Channel mapping of this file item (for a folder or wildcard, of each file in it): an integer puts all frames on that channel (the file may have only one channel); an object maps each channel, keys being the old channel as text and values the new channel, for example `{"1": 3, "2": 4}`. New channels are 1 to 255; same meaning as `--channel-map`.|
|sources[].paths[].time_shift|string|no|no shift|Time shift of this file item, with a unit, for example `-0.35s` or `+200ms`; same meaning as `--time-shift`. For BLF-only input without per-file `offset` or `start`, the program adds `offsets` that are all 0 s so that the files are read with per-file settings; no time changes.|
|outputs.can_frames.name|string|yes|none|Output file name; see [Output file names](#convert-name).|
|outputs.can_frames.format|string|no|`asc` for all-ASC input, `blf` for all-BLF input, `mf4` for all-MF4 input|`asc`, `blf`, `mf4` or `csv`; see [Output format](#convert-format).|
|outputs.can_frames.split|boolean|no|`true`|`true` writes one file per source file; `false` combines them (like `--merge`).|
|outputs.can_frames.output_offset, source_time_reference, capture_date, timezone|—|no|as in analysis configurations|How and with which date times are written; see [CAN frame export](can-exports.md).|
|outputs.can_frames.filter|object|no|all frames are written|Writes only some frames: lists `ids`, `exclude_ids` and `channels`, at least one, with the same meaning as `--id`, `--exclude-id` and `--channel`; see [Filtering by message ID and channel](#convert-filter). IDs are integers (`485`) or text (`"0x1E5"`, `"0x100-0x1FF"`); channels are integers from 1.|
|outputs.can_frames.edits|list|no|no edits|Edit frames by signal: a fixed value, or values that change over time from a table of points, a table file or a built-in wave, also added to or multiplied with the original value; for all fields see [Editing frames by signal](frame-edit.md#edit-fields).|
|outputs.can_frames.fix_counter_checksum, protection|Boolean, list|no|no correction|Correct counters and checksums after editing; see [Correcting counters and checksums after editing](frame-edit.md#edit-fix).|
|outputs.can_frames.pieces|object|no|no pieces|Cuts the output into pieces: one of `duration` (a duration with a unit, for example `600s`) and `frames` (a positive whole number), meaning the same as `--piece-duration` and `--piece-frames`; `name` needs `{piece}`; see [Cutting a large file into pieces](#convert-pieces).|
|ranges|list|no|none|Items `{name, start, end}` written like `--range`; every item needs `name` when there are several; omit a side for no limit. Quote long timestamps as text so no decimals are lost.|
|execution.process_count|positive integer|no|1|Maximum number of processes for reading ASC; `--process-count` on the command line takes precedence.|
|execution.memory_budget_bytes|positive integer|no|1073741824 (1 GiB)|Memory budget of this conversion in bytes, with the same meaning as in an [analysis configuration](execution.md). Write it only when an error says that the memory budget is too small, for example because a table file for editing has very many points. It can only be written in the configuration; there is no command-line option.|

Channel mappings and time shifts go into the file items of `paths`, like `offset` and `start`:

```yaml
sources:                         # the log files to convert; exactly one source
  - paths:                       # input files; a file item can hold this file's channel mapping and time shift
      - A.blf                    # a file without mapping or shift is written as a plain path
      - path: B.blf              # the path of this file; relative to this file's folder
        channel_map: 2           # frame conversion only: put this file's frames on another channel; an integer maps all, {"old": new} maps each channel
        time_shift: -0.35s       # frame conversion only: move all frame times of this file; with a unit, negative moves earlier
outputs:                         # writing settings
  can_frames:                    # how frame files are written
    name: two_buses              # output file name without extension; use placeholders such as {source} when several files are written
    split: false                 # false combines the sources into one file, like --merge
```

Analysis configurations do not accept `channel_map` or `time_shift`; to analyze files recorded on separate channels, write them as two sources in the analysis configuration, each with its DBC.

A conversion configuration has no `config_version` or `dataset`; analysis content such as `signals`, `calculations`, `rules` or `windows` is rejected with a hint to use `chronaxis run`. With a configuration file, `--name`, `--format`, `--merge`, `--file-merge`, `--range`, `--id`, `--exclude-id`, `--channel`, `--channel-map` and `--time-shift` belong in the file and may not be repeated on the command line; `--output`, `--process-count` and `--json` work as usual.

<a id="convert-edit"></a>
<a id="convert-edit-fix"></a>
## Editing frames by signal (edits)

Write `outputs.can_frames.edits` in a conversion configuration to change the value of a signal in the frames while converting: a fixed number, or values that change over time from a table of points, a table file or a wave, for example to make test data with a voltage that follows a curve or a speed with noise; `fix_counter_checksum` and `protection` correct counters and checksums after the edit. Edits are written only in configuration files; the command line has no option for them. How to write them, the examples, which frames are edited and the rules of the correction are in the chapter [Editing frames by signal](frame-edit.md).

## Converting from Python

<!-- convert-run -->
```python
from chronaxis import convert_can_files

result = convert_can_files(['data/can/convert/vol*.asc'], 'result-folder', name='{source}_0x100', ids=['0x100'])
print([path.name for path in result.files])
print([item['frames'] for item in result.details['outputs']])
```

<!-- convert-output -->
```text
['vol1_0x100.asc', 'vol2_0x100.asc', 'vol3_0x100.asc']
[5, 5, 5]
```

The parameters of `convert_can_files` match the command line one to one:

|Parameter|Command line|How to write it|
|---|---|---|
|`inputs`|INPUT...|a list of paths, or the path of one conversion configuration file|
|`output`|`--output`|the result folder|
|`name`|`--name`|keyword only, required|
|`format`|`--format`|`'asc'`, `'blf'`, `'csv'`, `'mf4'`; `None` decides by the input|
|`merge`|`--merge`|`True` or `False` (default)|
|`file_merge`|`--file-merge`|`'merge_by_time'`, `'strict_validation'`, `'move_to_follow'`; `None` means not given|
|`ranges`|`--range`|a list whose items are `--range` texts or dictionaries with `name`, `start` and `end`|
|`ids`, `exclude_ids`|`--id`, `--exclude-id`|lists of ID integers or texts (`'0x1E5'`, `'0x100-0x1FF'`)|
|`channels`|`--channel`|a list of channel integers|
|`channel_map`|`--channel-map`|a dictionary whose keys are file names (or paths, or wildcards) and whose values are a new channel integer or `{old channel: new channel}`, for example `{'B.blf': 2}`|
|`time_shift`|`--time-shift`|a dictionary whose values are texts with a unit, for example `{'B.blf': '-0.35s'}`|
|`piece_duration`, `piece_frames`|`--piece-duration`, `--piece-frames`|a duration text with a unit (`'600s'`) or a positive whole number (`1000000`); use one|
|`dbc_by_channel`|`sources[0].dbc_by_channel` of the configuration|a dict, for example `{'1': 'vehicle.dbc'}`; only with `edits`|
|`edits`|`outputs.can_frames.edits` of the configuration|a list written as in the configuration; see [Editing frames by signal](frame-edit.md)|
|`fix_counter_checksum`, `protection`|the items of the same name in the configuration|`True` and a list written as in the configuration; see [Correcting counters and checksums after editing](frame-edit.md#edit-fix)|
|`process_count`|`--process-count`|a positive integer; `None` means 1 or the value in the configuration|

All parameters except `inputs` and `output` are keyword-only. In the result, `files` are the paths of the written files, `record` is the path of the text conversion record, `file_merge` and `notes` are the actual file joining and its notes, and `details` is the full content of the conversion record (a dictionary with times as integer nanoseconds, the same as `details` of `--json`). Wrong parameters or configuration raise `PlanValidationError`; a range with no frames, nothing left after filtering, or source content that cannot be converted raise `ValueError`; read or write failures raise `OSError`. Before any exception is raised, the files written by this call have been deleted.

## Common errors

**Output file names and result folder**

|Error text|Cause|Fix|
|---|---|---|
|`write an output file name without extension`|no `--name`|add `--name`; with several source files include `{source}`|
|`the file name must contain {source}`|several sources written separately would share one name|add `{source}`, or combine with `--merge`|
|`Placeholder {source} cannot be used here`|`--merge` writes only one file|remove `{source}`|
|`already has files with these names`|the result folder already holds files with these names (for example from an earlier conversion)|choose another `--name` or result folder; existing files are never overwritten|
|`the file name must contain {piece}`|`--piece-duration` or `--piece-frames` is given, but the name has no `{piece}`|add `{piece}`, for example `--name "part_{piece}"`|
|`write only one of the piece duration and the piece frame count`|both ways of cutting are given|keep one|
|`must be a duration longer than 0 with a unit`|`--piece-duration` has no unit or is 0|write a positive duration with a unit, for example `600s`|

**Output format**

|Error text|Cause|Fix|
|---|---|---|
|`The input files have different formats; write --format asc, blf, csv or mf4`|several formats in the input|write `--format asc`, `blf`, `mf4` or `csv`|

**Cutting time ranges**

|Error text|Cause|Fix|
|---|---|---|
|`has only a time of day`|ASC, BLF and MF4 record dates and times|add the date, or write `file@seconds`|
|`is seconds stored in the frames; with several input files write "FILE@SECONDS"`|only seconds written with several inputs|write `vol2.asc@2`|
|`No frames in these ranges`|no frames in the range, often a 12-hour/24-hour mix-up|use the first and last recorded times listed in the error|
|`When cutting several ranges, name each one`|a range without `name=` among several|write `name=start~end` for each and use `{range}` in `--name`|
|`start … is not earlier than end …`|the start is after the end|swap or correct the times|

**Filtering by message ID and channel**

|Error text|Cause|Fix|
|---|---|---|
|`--id[1] … cannot read "1E5"`|hexadecimal written without `0x`|write `0x1E5`|
|`--channel[0] … a channel must be an integer from 1`|0 or not an integer|channels count from 1: `--channel 1`|
|`No frames match the filter … in the whole input`|no such ID or channel in the files, or none inside the cut range|use the IDs and channels listed in the error; with ranges, also check the times|

**Channel mapping and time shift**

|Error text|Cause|Fix|
|---|---|---|
|`no input file matches`|the file name in `--channel-map` or `--time-shift` matches no input|write the input file's name, or a wildcard|
|`matches 2 input files ... write the path`|two inputs have the same name|write the path of the file|
|`would put channels 1 and 2 of B.blf on one channel`|the whole of a file with several channels was mapped|map each channel, for example `--channel-map B.blf:1=3 --channel-map B.blf:2=4`|
|`the new channel must be a whole number from 1 to 255`|the new channel is not 1 to 255|use a whole number from 1 to 255|
|`has more than one channel mapping`, `has more than one time shift`|the same file was given twice (also through overlapping wildcards)|give each file once; map each old channel once|
|`time_shift needs source_type asc_or_blf or can_asc`|a conversion configuration has `source_type: can_blf` and `time_shift`|remove `source_type`; the program chooses it|

**Editing by signal and correction**

The errors about edits and the correction are listed under “Common errors” in the chapter [Editing frames by signal](frame-edit.md#edit-errors).

## Relation to frame export in analysis configurations

`outputs.can_frames` in an analysis configuration also writes frame files, with the same writing rules (date line, time format, original ASC lines kept, BLF header, `filter`, editing by signal and correction), and its file name also comes from `name`. Edits in an analysis configuration can also be limited to the activities of a rule or the segments of a window, so that they change frames only while a condition holds (`when`); see [Editing frames by signal](frame-edit.md#edit-when). The difference is the default: an analysis configuration combines the sources into one file (`split` omitted means `false`), while the convert command writes one file per source file. To change the format, cut a range, keep only some frames or put volumes on one time axis, the convert command is simpler: no signals, DBC or analysis content needed. See [CAN frame export](can-exports.md).

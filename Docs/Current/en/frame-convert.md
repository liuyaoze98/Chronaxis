# Converting CAN Log Files

`chronaxis can convert` converts ASC, BLF or raw CAN CSV files into ASC, BLF or frame CSV files, optionally cutting out only some time ranges. It does no analysis and decodes no signals, so it **does not need a DBC**. Typical uses:

- A logger splits one recording into several files whose line times each restart at 0; loaded together in CANoe, the parts overlap on the same time axis. After conversion the files share one date line and their times continue, so loading them together lays them out in their real order.
- Converting BLF to ASC (or back) for another tool.
- Cutting the minutes around a fault out of a long recording to hand to someone.
- Keeping only some messages, or one channel, in a smaller copy.
- Merging the channels of one event that were recorded into separate files, and giving one of them another channel number; see [Merge files recorded on separate channels](#convert-channels).

Writing follows the same rules as [raw frame export](can-exports.md) in an analysis configuration (date line, time format, original ASC lines kept, BLF header); you just don't write an analysis configuration.

## The most common command

```powershell
chronaxis can convert C:/data/can_*.asc --name "{source}_joined" --output result-folder
```

- `C:/data/can_*.asc`: the input. Files, folders or wildcards, several allowed, ASC and BLF may be mixed; a single file is fine.
- `--name "{source}_joined"`: the output file name. Required, without an extension (added for the output format). `{source}` is replaced by each source file name; see [output file names](#convert-name).
- `--output result-folder`: the result folder, created if missing. Converted files are written directly into it.

With three volumes in `C:/data` the command writes three files:

|Input|Output|
|---|---|
|can_1.asc (date line 03:59:06, line times 0–196 s)|can_1_joined.asc (date line 03:59:06, line times 0–196 s)|
|can_2.asc (date line 04:02:22, line times 0–196 s)|can_2_joined.asc (date line 03:59:06, line times 196–392 s)|
|can_3.asc (date line 04:05:38, line times 0–196 s)|can_3_joined.asc (date line 03:59:06, line times 392–588 s)|

All outputs use one date line (from the file of the first frame) and later files continue the time; every frame keeps the date and time of the original. The result folder also receives a text conversion record `conversion_record_<time suffix>.txt`; see [result folder and conversion record](#convert-output). When it finishes, the command prints the written files, their frame counts and the date and time of their first and last frames.

All-ASC input is written as ASC and all-BLF input as BLF; use `--format` to change the format:

```powershell
chronaxis can convert C:/data/can_*.blf --format asc --merge --name charging --output result-folder
```

`--merge` combines all source files into one file, here `charging.asc`.

<a id="convert-name"></a>
## Output file names (--name)

`--name` is required; the program never invents a name. Give a file name without an extension; the program adds `.asc`, `.blf` or `.csv`. If you do write an extension it must match the output format.

When one conversion writes several files, placeholders keep the names apart:

|Placeholder|Replaced by|Required when|
|---|---|---|
|`{source}`|the source file name without extension|writing one file per source (the default) with several sources|
|`{range}`|the name of a cut range|cutting several ranges|

No other braces are allowed. Names may not contain `\ / : * ? " < > |`, may not be `.` or `..`, and may have at most 128 characters including the extension. PowerShell treats unquoted braces as a script block, so quote names with placeholders, e.g. `--name "{source}_joined"`.

Before writing, the program checks every possible output name: no two files of one conversion may share a name (ignoring case), and if the result folder already holds a file with one of these names it reports them and writes nothing. Existing files are never overwritten.

<a id="convert-range"></a>
## Cutting time ranges (--range)

Each `--range` cuts one range and may be repeated:

```powershell
chronaxis can convert C:/data/can_*.asc --range "2026-07-03 04:02:30~2026-07-03 04:03:00" --merge --name around-fault --output result-folder
```

A range is `start~end`: the start is included, the end is not. Leave one side empty for no limit, e.g. `"2026-07-03 04:02:30~"` to the end.

### How to write times

Write times the way the file records them:

|Time recorded in the file|Write|Example|
|---|---|---|
|ASC date line, BLF header (with date)|date and time, the date is required|`2026-07-03 04:02:30.5`|
|seconds carried by ASC and BLF frames|`file@seconds`|`can_2.asc@8.5`|
|raw CAN CSV with date-time column|date and time|`2026-07-03 04:02:30.5+08:00`|
|raw CAN CSV with time-of-day column|time of day only|`04:02:30.5`|
|raw CAN CSV with numeric timestamps|the number as in the file|`1783051350.5`|

**Frame seconds** are the seconds at the start of each ASC line, or the seconds of a BLF frame after the file header start time; they are not seconds since 1970. Every volume starts at 0, so with several input files write `file@seconds`:

- An end without a file name uses the start's file: `can_2.asc@8.5~38.5` is 8.5 to 38.5 s of the second volume.
- Across volumes write the file on both sides: `can_2.asc@190~can_3.asc@10`.
- With a single input file the seconds alone are enough: `8.5~38.5`.

Raw CAN CSV needs a column mapping, so it can only be converted with a [conversion configuration file](#convert-config). Its date-time column is recorded in UTC; add a time zone to the cut times (or declare `time.timezone` on the source).

### 12-hour and 24-hour clocks

A time **without am/pm is read on the 24-hour clock**: `15:59:10` is 3:59 pm. A time **with am/pm is read on the 12-hour clock**: `3:59:10 pm` equals `15:59:10`, `12:00:00 am` is midnight and `12:00:00 pm` is noon.

Times are compared with **the date and time recorded in the file**, not with when things really happened. Some loggers record afternoon logs as "03:59:06 am"; to cut such files write the file's time, `2026-07-03 03:59:10` or `2026-07-03 3:59:10 am`. Writing `2026-07-03 15:59:10` reports that the range has no frames and lists the first and last times recorded in the files, so you can correct it.

### Several ranges from one file

With several ranges every range needs a name (before `=`) and `--name` must contain `{range}`:

```powershell
chronaxis can convert C:/data/can_*.asc --range first=can_2.asc@8.5~38.5 --range second=can_2.asc@100~150 --name "{source}_{range}" --output result-folder
```

Both ranges lie in the second volume, giving `can_2_first.asc` and `can_2_second.asc`. Writing one file per source is the default; a range spanning volumes writes one file for each source involved. Ranges may overlap, and the overlap is written in each range. All ranges are written in one read. Range names may not contain `\ / : * ? " < > | = ~ { }` and must be unique.

### Times in the cut files

The date line is the date of the file holding the range's first frame. Cutting inside one file therefore keeps every line time exactly as in the original; when a range spans volumes, the later files continue the time.

<a id="convert-filter"></a>
## Keeping only some frames (--id, --exclude-id, --channel)

To keep only some messages or one channel, use these options; each may be repeated:

|Option|Effect|Example|
|---|---|---|
|`--id`|write only these message IDs|`--id 0x1E5 --id 0x100-0x1FF`|
|`--exclude-id`|do not write these message IDs|`--exclude-id 0x7DF`|
|`--channel`|write only frames of these channels, counted from 1|`--channel 2`|

```powershell
chronaxis can convert C:/data/can_*.blf --id 0x1E5 --channel 1 --merge --name channel1-0x1E5 --output result-folder
```

How to write an ID: with `0x` it is hexadecimal (`0x1E5`); digits only are decimal (`485`, the same as `0x1E5`); a range is `0x100-0x1FF`, both ends included. Hexadecimal without `0x` (such as `1E5`) is not understood; the error names which `--id` it was.

Rules:

- Only the ID value is compared: a standard and an extended frame with the same value both match.
- With both `--id` and `--exclude-id`, selection comes first, then exclusion: `--id 0x100-0x1FF --exclude-id 0x1FF` keeps `0x100`–`0x1FE`.
- Options given together must all match; `--id 0x1E5 --channel 1` keeps `0x1E5` on channel 1 only.
- Error frames have no ID: with `--id` they are not written; with only `--exclude-id` or `--channel` their channel decides. Remote and CAN FD frames are filtered by ID and channel.
- Filtered-out frames are neither written nor counted; kept frames are written exactly as without filtering.
- If nothing is left after filtering (with time ranges, if any range is left empty), the command stops with an error that lists the message IDs (up to 20) and channels actually in the files, and writes no file. For example:

```text
Conversion failed (this run's files in the result folder were deleted; existing files are unchanged): No frames match the filter (ID 0x7FF) in the whole input. Frame IDs in the files: 0x100 (1 in all); channels: 1; check the filter
```

If you don't know which IDs and channels a file has, look first with [`chronaxis inspect`](cli.md#查看输入概览). The filter is written into the conversion record. In a conversion configuration it goes under `outputs.can_frames.filter`, see [converting with a configuration file](#convert-config); frame export in an analysis configuration accepts the same `filter`, see [CAN frame export](can-exports.md).

<a id="convert-file-merge"></a>
## How several files are joined in time (--file-merge)

With several input files, `--file-merge` decides how they are joined in time. The values are the same as `file_merge` in analysis configurations:

|Value|What it does|
|---|---|
|`merge_by_time` (default)|sorts all frames by recorded time; file times are not changed|
|`strict_validation`|reads the files one after another in the given order; stops with an error when a file starts before the previous one ends|
|`move_to_follow`|moves each later file as a whole after the previous one, its first frame 1 microsecond after the previous file's last frame|

Timeline diagrams of the values and when to choose each are in [Choose the file ordering](continuous-files.md#file-merge). When the dates of the parts stop at whole seconds and the boundaries overlap, the default `merge_by_time` makes the frames of the two parts alternate at the boundary, and values jump back and forth in CANoe. Then write `--file-merge move_to_follow`:

```powershell
chronaxis can convert C:/data/can_*.blf --file-merge move_to_follow --merge --name joined --output result-folder
```

The shift of each file is written in the `note` lines of the terminal summary and the conversion record, for example `move_to_follow: can_2.blf moved by +0.152403 s`. `--file-merge` and `--merge` are different: `--merge` writes the result into one file, `--file-merge` decides how the source files are joined in time; you can write both. In a conversion configuration write `file_merge` in the source.

<a id="convert-channels"></a>
## Merge files recorded on separate channels (--channel-map, --time-shift)

Sometimes the CAN channels of one event are recorded into separate files, for example two loggers each recording one bus. The two files cover almost the same time; merged into one file they can be viewed together in CANoe:

```text
times written in the files (later to the right)
A.blf  |11111111111111111111111111|   logger A records the powertrain bus as channel 1
B.blf  |11111111111111111111111111|   logger B records the chassis bus, also as channel 1

merged, with B.blf put on channel 2
out    |12121212121212121212121212|   sorted by time; frames of A on channel 1, frames of B on channel 2
```

Both loggers usually write their bus as channel 1. A plain merge sorts the frames by time, but both buses are on channel 1 and cannot be told apart, and IDs present on both buses (for example messages forwarded by a gateway) jump between the values of the two buses. So give one file another channel when merging:

```powershell
chronaxis can convert A.blf B.blf --merge --channel-map B.blf=2 --name two_buses --output result-folder
```

- The files are sorted by the default `merge_by_time`. Do not use `move_to_follow`: it would put the whole of B.blf after A.blf.
- `--channel-map B.blf=2` puts all frames of B.blf on channel 2; files without a mapping keep their channels.
- For a file with several channels, map each channel: `--channel-map B.blf:1=3 --channel-map B.blf:2=4` puts channel 1 on 3 and channel 2 on 4; other channels stay. Mapping the whole of a file that has several channels stops with an error instead of putting several buses on one channel.
- FILE is a file name; write a path when two inputs have the same name (in different folders); `*` and `?` wildcards work, for example `--channel-map "B_*.blf=2"` puts all parts of B on channel 2.
- New channels are 1 to 255.
- Only the channel changes: when BLF is copied to BLF only the channel field of each frame object changes, and when ASC is copied to ASC only the channel number of each line changes (widened by one space when it gets longer); message IDs, data and times stay the same. Other output formats and frame CSV use the new channel directly.
- `--channel` selects channels after `--channel-map`.
- Channels are also changed when each source file is written to its own file.

### Look at the two files with inspect first

[`chronaxis inspect`](cli.md#查看分卷交界) treats two files that overlap by more than half of the shorter one as recorded at the same time, lists the channels of each, the IDs on both and how to remap. An example from a real recording (the files are not shipped with the manual): the frames of one recording other than BMS1 (ID 0x1AC) were saved as `A_others.blf` (channels 1 and 2), and the BMS1 frames as `B_BMS1.blf` (written as channel 1), as if two loggers had recorded them:

```text
python -m chronaxis inspect A_others.blf B_BMS1.blf
```

In the per-file part, `A_others.blf` shows `Channels: channel 1: 5,312,190 frames, channel 2: 3,859,115 frames` and `B_BMS1.blf` `Channels: channel 1: 183,999 frames`. The last section is:

```text
Volumes: 2 ASC/BLF files, in the given order
  1  A_others.blf
     2026-07-03 03:59:06.000109 ~ 04:29:46.029798
  2  B_BMS1.blf (overlaps the previous volume by 1840.030 s)
     2026-07-03 03:59:06.000 ~ 04:29:46.024552
  Without file_merge, chronaxis run and can convert use merge_by_time (frames sorted by recorded time).
  A_others.blf and B_BMS1.blf were recorded at the same time (overlap 1840.024 s).
  Both use channel 1, and no ID is on both.
  To keep them apart in one file, give one of them another channel: --channel-map B_BMS1.blf=3
  Merge them with merge_by_time (the default). If they are parts of one recording, check the file order.
  move_to_follow is not suggested: some files were recorded at the same time, and moving them would put frames that happened together at different times.
```

`A_others.blf` already uses channels 1 and 2, so channel 3 (the highest channel used plus 1) is suggested for `B_BMS1.blf`. Following it:

```text
python -m chronaxis can convert A_others.blf B_BMS1.blf --merge --channel-map B_BMS1.blf=3 --name merged --output result-folder
```

The terminal shows:

```text
converted      2 source files -> 1 BLF file
output folder  <result-folder>
  merged.blf  9,355,304 frames  2026-07-03 03:59:06.000 ~ 04:29:46.029798
record         <result-folder>\conversion_record_20261216_114015_474161.txt
file order     merge_by_time (frames sorted by recorded time)
note           A_others.blf and B_BMS1.blf were recorded at the same time on different channels (A_others.blf: 1 and 2; B_BMS1.blf: 3), so their frames were sorted by time.
channel map    B_BMS1.blf: all frames -> channel 3
```

In the merged file all BMS1 frames are on channel 3 and the other frames stay on channels 1 and 2; compared frame by frame with the original recording, only the channel of BMS1 changed, not the content or the times. With `--channel-map B_BMS1.blf=2` instead, channel 2 would hold frames from both files; the conversion still completes, with a warning:

```text
Warning: A_others.blf and B_BMS1.blf overlap by 1840.03 s and both have frames on channel 2. If they come from different buses, give one of them another channel (for example --channel-map B_BMS1.blf=3, or channel_map: 3 on its file item in a conversion file). If they are parts of one recording, check the file order.
```

### Notes about overlapping files

When two neighboring files overlap by more than 1 s, at the end of the conversion the program looks at the channels of each (after `--channel-map`):

|Channels of the two files|What is written|
|---|---|
|completely different|a note: the files were recorded at the same time on different channels and were sorted by time|
|some channel in common|a warning: both have frames on that channel and cannot be told apart after merging; it shows how to remap, with the new channel being the highest channel used by the two plus 1|
|`move_to_follow` moved a file later by more than 1 s and the channels are completely different|besides the "more than 1 s" warning, a hint that they may be recordings of different channels made at the same time and `merge_by_time` should be used|

When a mapping names a channel the file does not have (for example `B.blf:3=5` while B.blf has no channel 3), the conversion continues and a warning is written at the end.

### When the two loggers' clocks differ (--time-shift)

Files are merged by the dates and times written in them; how far the clocks of two loggers differ is not in the files, so the program cannot work it out. When you know the difference from the recording log, move one file as a whole with `--time-shift`:

```powershell
chronaxis can convert A.blf B.blf --merge --channel-map B.blf=2 --time-shift B.blf=-0.35s --name two_buses --output result-folder
```

`B.blf=-0.35s` moves all frame times of B.blf 0.35 s earlier; `+0.35s` moves them later; units are `s`, `ms`, `us` and `ns`. The written times move too, the same way as with `move_to_follow`; the shift is written in the `time shift` line of the terminal summary and the conversion record. Files are written as for `--channel-map`; the option can be repeated, once per file.

<a id="convert-output"></a>
## Result folder and conversion record

- Converted files are written directly into the `--output` folder, without a subfolder. The folder may be reused.
- The program first writes into a private temporary folder inside the result folder and moves the files in only when all are complete, again without overwriting. On failure or cancellation it deletes only its own temporary files and the files it already moved in.
- A text conversion record `conversion_record_<time suffix>.txt` is also written into the result folder, describing how this conversion was done.

Run in the [manual's examples folder](installation.md#find-examples):

```powershell
chronaxis can convert "fast/data/run*.asc" --id 0x100 --channel 1 --name "{source}_0x100" --output result-folder
```

The terminal shows (`<result-folder>` stands for the absolute path of the result folder):

```text
converted      2 source files -> 2 ASC files
output folder  <result-folder>
  run2_0x100.asc   2 frames  2024-01-01 00:00:00.000 ~ 00:00:00.000
  run10_0x100.asc  1 frame   2024-01-01 00:00:00.000 ~ 00:00:00.000
record         <result-folder>\conversion_record_20261216_173504_312180.txt
file order     merge_by_time (frames sorted by recorded time)
filter         IDs 0x100; channels 1
```

The conversion record contains (`<examples>` stands for the absolute path of the examples folder):

```text
Chronaxis conversion record
created        2026-12-16 17:35:04 +08:00

input          fast/data/run*.asc
source files   2
  1  <examples>\fast\data\run2.asc
  2  <examples>\fast\data\run10.asc

output folder  <result-folder>
output format  ASC, one file per source file
file order     merge_by_time (frames sorted by recorded time)
filter         IDs 0x100; channels 1

output files   2
  run2_0x100.asc
    sources    run2.asc
    frames     2
    from       2024-01-01 00:00:00.000
    to         2024-01-01 00:00:00.000
    date line  2024-01-01 00:00:00.000
    times      recorded date and time
  run10_0x100.asc
    ...
```

What the lines mean:

|Line|Meaning|
|---|---|
|`created`|when the conversion ran, with the time zone|
|`device`|device label; only present when given through the Python function or the configuration's `metadata.device_label`|
|`input`, `source files`|the inputs as written on the command line, and the source files read in order after expansion|
|`output format`|the output format; `one file per source file`, or `merged into one file` with `--merge`|
|`file order`|how files were joined in time: `merge_by_time`, `strict_validation` or `move_to_follow`, with a short explanation in brackets; see [How several files are joined in time](#convert-file-merge)|
|`note`|notes and warnings, copied as written: ASC volume alignment, why files were read in order when `--file-merge` was not given, how far `move_to_follow` moved each file, the channel notes for overlapping files (see [Notes about overlapping files](#convert-channels)); absent when there is nothing to note|
|`filter`|the filter: `IDs` is `--id`, `excluded IDs` is `--exclude-id`, `channels` is `--channel`; absent without filtering|
|`channel map`|the channel mapping of each file, one line per file, for example `B.blf: all frames -> channel 2` or `B.blf: channel 1 -> 3, channel 2 -> 4`; absent without `--channel-map`|
|`time shift`|the time shift of each file, one line per file, for example `B.blf: -0.350000 s`; absent without `--time-shift`|
|`ranges`|the cut ranges, one line each: range name and the start `~` end as written; absent without ranges|
|each file under `output files`|`range` it belongs to; `sources` it came from; `frames` count; `from` and `to` are the times written for its first and last frame; `date line` is the ASC date line; `times` is how times were written|

`from`, `to` and `date line` are dates and times (3 decimals when only milliseconds are needed, otherwise down to microseconds); outputs without a date show seconds followed by `s`. `times` is one of `recorded date and time` (the original recorded date and time), `capture date + elapsed time` (the date from `capture_date` plus elapsed time) and `elapsed time only (no date)`.

By default the terminal shows the text above. For programs add `--json`; the command then prints one JSON line: `status`, `output`, `files` (the written frame files), `record` (the conversion record path), `file_merge`, `file_merge_notes`, and `details`, the full content of the conversion record with times as integer nanoseconds (such as `first_ns`, `last_ns`, `date_line_ns`). With a channel mapping or a time shift, `details` also has `channel_map` (items with `file` and `map`, `map` being an integer or `{"old channel": new channel}`) and `time_shift` (items with `file` and `shift_ns`). `--format` already selects the output format, which is why this switch is `--json`.

## A single input file

With one input file `--name` needs no `{source}`:

```powershell
chronaxis can convert C:/data/can_2.asc --range 8.5~38.5 --name volume2-part --output result-folder
```

This writes `volume2-part.asc`.

<a id="convert-config"></a>
## Converting with a configuration file

If the only input is a `.yaml`, `.yml` or `.json` file, it is read as a conversion configuration. It is a subset of the analysis configuration and suits cases the command line cannot express: raw CAN CSV (column mapping), per-file `start` or `offset`, and so on. It can also hold a channel mapping and a time shift per file (see below):

```yaml
sources:                         # the log files to convert; exactly one source
  - paths: data/can_*.asc        # input files, folders or wildcards; relative to this file's folder
outputs:                         # writing settings
  can_frames:                    # how frame files are written
    name: "{source}_{range}"     # output file name without extension; placeholders such as {source} keep several files apart
    format: asc                  # output format: asc text, blf binary, csv one frame per row
ranges:                          # time ranges to cut; omit to convert everything
  - name: first                  # range name; required for every range when there are several
    start: can_2.asc@8.5         # start (included), written like --range; omit for no lower limit
    end: "38.5"                  # end (excluded); without a file name it uses the start's file; omit for no upper limit
```

```powershell
chronaxis can convert convert.yaml --output result-folder
```

|Field|Type|Required|Default|Values and meaning|
|---|---|---|---|---|
|sources|list|yes|none|Exactly one source, written as in the analysis configuration's [sources](inputs.md): `source_type`, per-file `start` and `offset`, `time`, `file_merge`, the `reader` column mapping of raw CAN CSV. **No** `dbc_by_channel`. File items in `paths` may also have `channel_map` and `time_shift` (accepted only in conversion configurations).|
|sources[].paths[].channel_map|integer or object|no|no mapping|Channel mapping of this file item (for a folder or wildcard, of each file in it): an integer puts all frames on that channel (the file may have only one channel); an object maps each channel, keys being the old channel as text and values the new channel, for example `{"1": 3, "2": 4}`. New channels are 1 to 255; same meaning as `--channel-map`.|
|sources[].paths[].time_shift|string|no|no shift|Time shift of this file item, with a unit, for example `-0.35s` or `+200ms`; same meaning as `--time-shift`. For BLF-only input without per-file `offset` or `start`, the program adds `offsets` that are all 0 s so that the files are read with per-file settings; no time changes.|
|outputs.can_frames.name|string|yes|none|Output file name; see [output file names](#convert-name).|
|outputs.can_frames.format|string|no|`asc` for all-ASC input, `blf` for all-BLF input|`asc`, `blf` or `csv`.|
|outputs.can_frames.split|boolean|no|`true`|`true` writes one file per source; `false` combines them (like `--merge`).|
|outputs.can_frames.output_offset, source_time_reference, capture_date, timezone|—|no|as in analysis configurations|How and with which date times are written; see [CAN frame export](can-exports.md).|
|outputs.can_frames.filter|object|no|all frames are written|Writes only some frames: lists `ids`, `exclude_ids` and `channels`, at least one, with the same meaning as `--id`, `--exclude-id` and `--channel`; see [keeping only some frames](#convert-filter). IDs are integers (`485`) or text (`"0x1E5"`, `"0x100-0x1FF"`); channels are integers from 1.|
|ranges|list|no|none|Items `{name, start, end}` written like `--range`; every item needs `name` when there are several; omit a side for no limit. Quote long timestamps as text so no decimals are lost.|
|execution.process_count|positive integer|no|1|Maximum number of processes for reading ASC; `--process-count` on the command line takes precedence.|

Channel mappings and time shifts go into the file items of `paths`, like `offset` and `start`:

```yaml
sources:                         # the log files to convert; exactly one source
  - paths:                       # input files; a file item can hold this file's channel mapping and time shift
      - A.blf                    # files without mapping or shift are written as paths
      - path: B.blf              # path of this file; relative to this configuration file's folder
        channel_map: 2           # conversion only: put the frames of this file on another channel; an integer maps all, {"old": new} maps each channel
        time_shift: -0.35s       # conversion only: move all frame times of this file; with a unit, negative moves earlier
outputs:                         # writing settings
  can_frames:                    # how frame files are written
    name: two_buses              # output file name without extension; placeholders such as {source} keep several files apart
    split: false                 # false writes one file, like --merge on the command line
```

Analysis configurations do not accept `channel_map` or `time_shift`; to analyze files recorded on separate channels, write them as two sources in the analysis configuration, each with its DBC.

To keep the frames of IDs `0x100` to `0x1FF` on channel 1 but without `0x1FF`, add under `outputs.can_frames`:

```yaml
outputs:                         # writing settings
  can_frames:                    # how frame files are written
    name: channel1-frames        # output file name without extension; placeholders such as {source} keep several files apart
    filter:                      # write only some frames by message ID or channel; omit to write all frames
      ids: ["0x100-0x1FF"]       # write only these message IDs; 0x means hexadecimal, a range is "0x100-0x1FF"
      exclude_ids: ["0x1FF"]     # do not write these message IDs; applied after ids
      channels: [1]              # write only frames of these channels, counted from 1
```

A conversion configuration has no `config_version` or `dataset`; analysis content such as `signals`, `calculations`, `rules` or `windows` is rejected with a hint to use `chronaxis run`. With a configuration file, `--name`, `--format`, `--merge`, `--file-merge`, `--range`, `--id`, `--exclude-id`, `--channel`, `--channel-map` and `--time-shift` belong in the file and may not be repeated on the command line; `--output`, `--process-count` and `--json` work as usual.

## Converting from Python

```python
from chronaxis import convert_can_files

result = convert_can_files(['C:/data/can_*.asc'], 'result-folder', name='{source}_joined', ids=['0x1E5'])
print(result.files, result.record)
print([item['frames'] for item in result.details['outputs']])
```

The parameters of `convert_can_files(inputs, output, *, name, format=None, merge=False, file_merge=None, ranges=None, ids=None, exclude_ids=None, channels=None, channel_map=None, time_shift=None, process_count=None)` match the command line: `inputs` is a list of input paths or one conversion configuration file; `ranges` is a list whose items are `--range` texts or dictionaries with `name`, `start` and `end`; `ids` and `exclude_ids` are lists of ID integers or texts (`'0x1E5'`, `'0x100-0x1FF'`), and `channels` is a list of channel integers; `file_merge` is `'merge_by_time'`, `'strict_validation'` or `'move_to_follow'`, `None` meaning not given; `channel_map` is a dictionary whose keys are file names (or paths, or wildcards) and whose values are a new channel integer or `{old channel: new channel}`, for example `{'B.blf': 2}`; `time_shift` is a dictionary whose values are texts with a unit, for example `{'B.blf': '-0.35s'}`. The result's `files` are the written file paths, `record` is the path of the text conversion record, `file_merge` and `notes` describe how the files were joined, and `details` is the full content of the conversion record (a dictionary with times as integer nanoseconds, the same as `details` from `--json`). Invalid parameters or configuration raise `PlanValidationError`; a range without frames, nothing left after filtering, or content that cannot be converted raises `ValueError`; read or write failures raise `OSError`. Before any exception is raised, the files written by this call are removed.

## Common errors

|Error text|Cause|Fix|
|---|---|---|
|`write an output file name without extension`|no `--name`|add `--name`, with `{source}` for several sources|
|`the file name must contain {source}`|several sources written separately would share one name|add `{source}`, or combine with `--merge`|
|`Placeholder {source} cannot be used here`|`--merge` writes only one file|remove `{source}`|
|`already has files with these names`|converted before|choose another `--name` or result folder; existing files are never overwritten|
|`The input mixes ASC and BLF; write --format asc, blf or csv`|both formats in the input|write `--format asc`, `blf` or `csv`|
|`has only a time of day`|ASC and BLF record dates and times|add the date, or write `file@seconds`|
|`is seconds stored in the frames; with several input files write "FILE@SECONDS"`|only seconds written with several inputs|write `can_2.asc@8.5`|
|`No frames in these ranges`|no frames in the range, often a 12-hour/24-hour mix-up|use the first and last recorded times listed in the error|
|`When cutting several ranges, name each one`|a range without `name=` among several|write `name=start~end` for each and use `{range}` in `--name`|
|`start … is not earlier than end …`|the start is after the end|swap or correct the times|
|`--id[1] … cannot read "1E5"`|hexadecimal written without `0x`|write `0x1E5`|
|`--channel[0] … a channel must be an integer from 1`|0 or not an integer|channels count from 1: `--channel 1`|
|`No frames match the filter … in the whole input`|no such ID or channel in the files, or none inside the cut range|use the IDs and channels listed in the error; with ranges, also check the times|
|`no input file matches`|the file name in `--channel-map` or `--time-shift` matches no input|write the input file's name, or a wildcard|
|`matches 2 input files ... write the path`|two inputs have the same name|write the path of the file|
|`would put channels 1 and 2 of B.blf on one channel`|the whole of a file with several channels was mapped|map each channel, for example `--channel-map B.blf:1=3 --channel-map B.blf:2=4`|
|`the new channel must be a whole number from 1 to 255`|the new channel is not 1 to 255|use a whole number from 1 to 255|
|`has more than one channel mapping`, `has more than one time shift`|the same file was given twice (also through overlapping wildcards)|give each file once; map each old channel once|
|`time_shift needs source_type asc_or_blf or can_asc`|a conversion configuration has `source_type: can_blf` and `time_shift`|remove `source_type`; the program chooses it|

## Relation to frame export in analysis configurations

`outputs.can_frames` in an analysis configuration writes frame files with the same rules (including the `filter`), but combines the sources into one file by default (`split` omitted means `false`), and its file name also comes from `name`. To fix volume times, change the format, cut a range or keep only some frames, the convert command is simpler: no signals, DBC or analysis content needed.

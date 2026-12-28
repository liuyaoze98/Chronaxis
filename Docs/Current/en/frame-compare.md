# Comparing Two CAN Log Files Frame by Frame

`chronaxis can compare` checks whether two ASC, BLF or MF4 log files (or two groups of files) hold the same frames, and lists what differs: which frames are missing, which are extra, which have other data, which are at another time, and where each one is (file and frame number). It does not analyse or decode signals, so **no DBC is needed**.

Typical uses:

- Checking that conversion or export did not change any frame: for example, whether ten volumes and the one file they were joined into hold the same frames.
- Comparing two loggers that recorded the same bus: which one lost frames, and how far apart their clocks are.
- Comparing the results of two exports and finding the few frames that differ.

Every example in this chapter can be run as written: open a terminal in the [manual's examples folder](installation.md#find-examples); the bundled data is in `data/can/convert`. `vol1.asc`, `vol2.asc` and `vol3.asc` are three volumes of one recording (see the chapter [Converting CAN log files](frame-convert.md)); `joined.asc` is the one file the convert command made from them, 22 frames; `joined_edited.asc` is a copy of `joined.asc` with four changes; `joined_later.asc` is a copy of `joined.asc` with every time 0.35 seconds later. All of this is synthetic data for illustration only. `<result-folder>` and `<examples>` in the example output stand for the actual absolute paths.

<a id="compare-options"></a>
## Command syntax and options

```text
chronaxis can compare A B [options]
```

|Option|Required|When omitted|What it does|Details|
|---|---|---|---|---|
|A, B|yes|—|One file, folder or wildcard for each side; or only one comparison configuration file|[The two inputs](#compare-input)|
|`--output FOLDER`|no|only the result and the first 20 differences are printed; no file is written|The result folder for the report, created if missing|[Result, report and exit code](#compare-output)|
|`--differences-csv`|no|not written|Also writes a table of all differences (needs `--output`)|as above|
|`--time-tolerance TIME`|no|`1us`|Two frames at most this far apart are at the same time|[What counts as the same frame](#compare-rules)|
|`--time-window TIME`|no|`1s`|Frames with the same content further apart than the tolerance but at most this far apart are a time difference|as above|
|`--ignore time\|channel\|direction`|no|everything is compared|Do not compare times, channel numbers or directions; may be repeated|[Not comparing time, channel or direction](#compare-ignore)|
|`--time-shift FILE=TIME`|no|no shift|Moves all frame times of a file before comparing|[When the two loggers' clocks differ](#compare-clocks)|
|`--channel-map FILE=CHANNEL`|no|channels unchanged|Puts the frames of a file on another channel before comparing|as above|
|`--id`, `--exclude-id`, `--channel`|no|all frames|Compare only some frames, written like the convert command|[Comparing only a part](#compare-part)|
|`--range START~END`|no|the whole time|Compare only this time range, written like the convert command (one range, no name)|as above|
|`--file-merge VALUE`|no|`merge_by_time`|How several files of one side are joined in time, as for the convert command|[The two inputs](#compare-input)|
|`--process-count N`|no|1|Maximum number of processes for reading ASC|—|
|`--json`|no|text is printed|Prints one JSON line at the end, for programs|[Result, report and exit code](#compare-output)|

The most common form gives only the two inputs:

<!-- convert-run -->
```powershell
chronaxis can compare data/can/convert/vol*.asc data/can/convert/joined.asc
```

<!-- convert-output -->
```text
result             identical
compared           channel, ID, frame type, DLC, data, direction
time               same time when A and B differ by up to 1 us; different time up to 1 s
A                  3 files, 22 frames
  vol1.asc  7 frames  2026-07-03 15:59:06.000 ~ 15:59:14.000
  vol2.asc  8 frames  2026-07-03 15:59:16.000 ~ 15:59:24.000
  vol3.asc  7 frames  2026-07-03 15:59:26.000 ~ 15:59:34.000
  note             ASC relative time restarts at each volume's own date; the volumes were joined by the date of the first file: vol2.asc+10 s, vol3.asc+20 s
B                  1 file, 22 frames
  joined.asc  22 frames  2026-07-03 15:59:06.000 ~ 15:59:34.000
same               22 frame pairs
```

The first line, `result`, is the result: `identical` means the two sides hold the same frames. Below it are what was compared, how times count as the same, the files of each side with their frame counts, and the number of matching frame pairs. The three volumes and the joined file both have 22 frames, and all 22 pairs match. The `note` line under `A` says how the three volumes were joined into one, as for the [convert command](frame-convert.md#convert-file-merge).

<a id="compare-input"></a>
## The two inputs

A and B are each one file, one folder or one wildcard, written like the [input of the convert command](frame-convert.md#convert-input). When a side has several files (for example volumes), they are first joined into one by `--file-merge` (default `merge_by_time`: all frames sorted by recorded time) and then compared with the other side. So "several volumes against one joined file" and "ten BLF files against ten ASC files" can be compared directly, and the two sides may have different formats (for example ASC against BLF, or BLF against MF4).

- When one side needs several files that are not in one folder and cannot be written with one wildcard, use a [comparison configuration file](#compare-config).
- Raw frame CSV needs a column mapping, so it also needs a comparison configuration file.
- **The times recorded in the files** are compared: ASC, BLF and MF4 with a date are compared by date and time, also when the formats differ (ASC against BLF). When one side has dates and the other does not (ASC without a date line), times cannot be compared and a setting error is reported; then compare only the content with `--ignore time`, or give the files without a date a `start` in a comparison configuration file (see [Comparing with a configuration file](#compare-config)).

<a id="compare-rules"></a>
## What counts as the same frame

The content of a frame is: channel number, message ID (a standard and an extended frame are different), frame type (data, remote, error, CAN FD), DLC, data bytes and direction (Rx, Tx); for CAN FD frames also the BRS and ESI flags. For error frames only channel, time and direction are compared.

After each side is sorted by time, frames are paired in three steps, and each frame is paired once:

1. **Same**: identical content, times at most the tolerance apart (`--time-tolerance`, default 1 microsecond).
2. **Different content**: among the frames left, one frame of A and one of B with the same channel, ID and frame type, at most the tolerance apart, but with other data, DLC or direction.
3. **Different time**: among the frames still left, identical content, further apart than the tolerance but at most the time window apart (`--time-window`, default 1 second), and no other frame with the same content between them.

The rest are **only in A** or **only in B**. Each step pairs in time order: both sides start with their earliest frames, and two frames close enough are paired.

The rule "no other frame with the same content between them" in step 3 is for periodic messages: when B misses one frame of a message sent every 10 ms with unchanged data, the missing frame is reported as "only in A", instead of shifting every later frame by one and reporting them all as "different time".

The default tolerance of 1 microsecond is there because ASC records only microseconds: after converting BLF to ASC, the times of one frame differ by less than 1 microsecond and still count as the same. A difference exactly equal to the tolerance counts as the same time.

The next example uses the copy with four changes, `joined_edited.asc`: the `0x200` at 15:59:19 was deleted, the last byte of the `0x1E5` at 15:59:21 was changed from `21` to `2F`, the `0x100` at 15:59:28 was moved to 15:59:28.050, and a `0x300` frame was added at 15:59:33.

<!-- convert-run exit 3 -->
```powershell
chronaxis can compare data/can/convert/joined.asc data/can/convert/joined_edited.asc
```

<!-- convert-output -->
```text
result             different: 1 only in A, 1 only in B, 1 different content, 1 different time
compared           channel, ID, frame type, DLC, data, direction
time               same time when A and B differ by up to 1 us; different time up to 1 s
A                  1 file, 22 frames
  joined.asc  22 frames  2026-07-03 15:59:06.000 ~ 15:59:34.000
B                  1 file, 22 frames
  joined_edited.asc  22 frames  2026-07-03 15:59:06.000 ~ 15:59:34.000
same               19 frame pairs
only in A          1
only in B          1
different content  1
different time     1
  #  Difference         Time                     A (file #frame)  B (file #frame)        Ch  ID     Details
  1  only in A          2026-07-03 15:59:19.000  joined.asc #11   -                      1   0x200  AA 55
  2  different content  2026-07-03 15:59:21.000  joined.asc #13   joined_edited.asc #12  2   0x1E5  10 20 30 21 -> 10 20 30 2F (byte 4)
  3  different time     2026-07-03 15:59:28.000  joined.asc #18   joined_edited.asc #17  1   0x100  B is 50.000 ms later
  4  only in B          2026-07-03 15:59:33.000  -                joined_edited.asc #21  1   0x300  01
```

The result line lists how many of each kind of difference there are; below, each difference has one line:

|Column|Meaning|
|---|---|
|`#`|Number of the difference, in time order|
|`Difference`|Kind: `only in A`, `only in B`, `different content`, `different time`|
|`Time`|Time of the difference (the time on side A when A has the frame); date and time when the files have dates|
|`A (file #frame)`, `B (file #frame)`|File name and frame number in the file (from 1) on that side; `-` when that side does not have the frame|
|`Ch`, `ID`|Channel and message ID; `ext` after the ID for extended frames, and the frame type for remote, CAN FD and error frames|
|`Details`|For a frame on one side only: its data; for different content: the data of both sides and the differing bytes (counted from 1), or the different DLC or direction; for a time difference: how much earlier or later B is|

The exit code is 3, meaning the two sides differ (see [Result, report and exit code](#compare-output)).

<a id="compare-output"></a>
## Result, report and exit code

Without `--output` only the result, the files of both sides, the counts and the first 20 differences are printed; no file is written. With `--output` a comparison report `comparison_<suffix>.txt` (plain text) is written into the result folder as well: time of creation and inputs, the result, what was compared, the files of both sides, the counts, a summary by message (only messages with differences), and the first 1,000 differences. With `--differences-csv` also `differences_<suffix>.csv` is written, one line per difference and no limit. Existing files in the result folder are never overwritten.

By default the same folder also gets `comparison_<suffix>.html`: the [HTML report](html-report.md) with the same content laid out as a page for a browser, a chart of when the differences occur, and the first 200 differences; `--no-report` leaves it out.

<!-- convert-run exit 3 -->
```powershell
chronaxis can compare data/can/convert/joined.asc data/can/convert/joined_edited.asc --output result-folder --differences-csv
```

The comparison report:

<!-- convert-report -->
```text
Chronaxis frame comparison
created            2026-12-18 15:14:11 +08:00
input              data/can/convert/joined.asc
                   data/can/convert/joined_edited.asc

result             different: 1 only in A, 1 only in B, 1 different content, 1 different time
compared           channel, ID, frame type, DLC, data, direction
time               same time when A and B differ by up to 1 us; different time up to 1 s

A                  1 file, 22 frames
  joined.asc  22 frames  2026-07-03 15:59:06.000 ~ 15:59:34.000
B                  1 file, 22 frames
  joined_edited.asc  22 frames  2026-07-03 15:59:06.000 ~ 15:59:34.000

same               19 frame pairs
only in A          1
only in B          1
different content  1
different time     1

By message (only messages with differences)
  Channel  ID     Type  A frames  B frames  Only A  Only B  Content  Time
  1        0x100  data        15        15       0       0        0     1
  1        0x200  data         1         0       1       0        0     0
  1        0x300  data         0         1       0       1        0     0
  2        0x1E5  data         6         6       0       0        1     0

Differences (4)
  #  Difference         Time                     A (file #frame)  B (file #frame)        Ch  ID     Details
  1  only in A          2026-07-03 15:59:19.000  joined.asc #11   -                      1   0x200  AA 55
  2  different content  2026-07-03 15:59:21.000  joined.asc #13   joined_edited.asc #12  2   0x1E5  10 20 30 21 -> 10 20 30 2F (byte 4)
  3  different time     2026-07-03 15:59:28.000  joined.asc #18   joined_edited.asc #17  1   0x100  B is 50.000 ms later
  4  only in B          2026-07-03 15:59:33.000  -                joined_edited.asc #21  1   0x300  01
```

The "By message" section sums up each message: how many frames each side has and how many differences of each kind, to see which messages the differences are in.

The columns of the table of all differences are: number, kind, time A, time B, file A, frame A, file B, frame B, channel, ID, frame type, DLC of both sides, data of both sides, direction of both sides, and B minus A in seconds (only when both sides have the frame). The table is written in UTF-8 (with BOM), so Excel opens it directly.

**Exit code**: 0 when the two sides are the same; 3 when they differ; 1 when a file cannot be read or written; 2 when an option or the configuration is wrong. A batch script can tell "different" from "failed" by the exit code. With `--json` only one JSON line is printed at the end: `identical` (whether the sides are the same), `counts` (matching pairs and the number of each kind of difference), `report` and `differences` (the written files, `null` when none), and `details` (everything, times in integer nanoseconds).

<a id="compare-ignore"></a>
## Not comparing time, channel or direction

- `--ignore channel`: do not compare channel numbers. Use it when two loggers recorded the same bus under different channel numbers.
- `--ignore direction`: do not compare the direction. Use it when the device that sent a frame records it as Tx and other devices record it as Rx.
- `--ignore time`: do not compare times, only the content. For each message (channel, ID and frame type) the frames of both sides are put in two columns in order and lined up like two texts: lines that match are the same; where they do not match and both sides have frames, the first ones are paired as different content and the rest are only on one side. The report still shows the times, but they are not compared. Use this when the times of one side were changed on purpose (for example files joined with `move_to_follow`), to check that no frame is missing or changed.

Two things to know when only the content is compared: when the data of a message never changes, a missing or extra frame cannot be pinned to one frame and is reported at the end of what was lined up for that message; when two frames of one message swapped their order, they are reported as two content differences.

<!-- convert-run -->
```powershell
chronaxis can compare data/can/convert/joined.asc data/can/convert/joined_later.asc --ignore time
```

<!-- convert-output -->
```text
result             identical
compared           channel, ID, frame type, DLC, data, direction
time               not compared: frames of each message are lined up in order
A                  1 file, 22 frames
  joined.asc  22 frames  2026-07-03 15:59:06.000 ~ 15:59:34.000
B                  1 file, 22 frames
  joined_later.asc  22 frames  2026-07-03 15:59:06.350 ~ 15:59:34.350
same               22 frame pairs
```

Every time in `joined_later.asc` is 0.35 seconds later but the content is unchanged, so comparing only the content finds no difference.

<a id="compare-clocks"></a>
## When the two loggers' clocks differ

When two loggers record the same bus at the same time, their clocks are usually a little apart. Comparing by time, frames with the same content within the time window are then reported as "different time"; when most of these differences are about the same size, an extra `hint` line under the result tells how much earlier or later B is, and which `--time-shift` to write:

<!-- convert-run exit 3 -->
```powershell
chronaxis can compare data/can/convert/joined.asc data/can/convert/joined_later.asc
```

<!-- convert-output -->
```text
result             different: 22 different time
compared           channel, ID, frame type, DLC, data, direction
time               same time when A and B differ by up to 1 us; different time up to 1 s
hint               most differences are time differences of about 350.000 ms: B is later than A; if the two loggers' clocks differ, compare again with --time-shift FILE=-0.35s for the files of B
A                  1 file, 22 frames
  joined.asc  22 frames  2026-07-03 15:59:06.000 ~ 15:59:34.000
B                  1 file, 22 frames
  joined_later.asc  22 frames  2026-07-03 15:59:06.350 ~ 15:59:34.350
same               0 frame pairs
different time     22
  #   Difference      Time                     A (file #frame)  B (file #frame)       Ch  ID     Details
  1   different time  2026-07-03 15:59:06.000  joined.asc #1    joined_later.asc #1   1   0x100  B is 350.000 ms later
  2   different time  2026-07-03 15:59:07.000  joined.asc #2    joined_later.asc #2   2   0x1E5  B is 350.000 ms later
  3   different time  2026-07-03 15:59:08.000  joined.asc #3    joined_later.asc #3   1   0x100  B is 350.000 ms later
  4   different time  2026-07-03 15:59:10.000  joined.asc #4    joined_later.asc #4   1   0x100  B is 350.000 ms later
  5   different time  2026-07-03 15:59:11.000  joined.asc #5    joined_later.asc #5   2   0x1E5  B is 350.000 ms later
  6   different time  2026-07-03 15:59:12.000  joined.asc #6    joined_later.asc #6   1   0x100  B is 350.000 ms later
  7   different time  2026-07-03 15:59:14.000  joined.asc #7    joined_later.asc #7   1   0x100  B is 350.000 ms later
  8   different time  2026-07-03 15:59:16.000  joined.asc #8    joined_later.asc #8   1   0x100  B is 350.000 ms later
  9   different time  2026-07-03 15:59:17.000  joined.asc #9    joined_later.asc #9   2   0x1E5  B is 350.000 ms later
  10  different time  2026-07-03 15:59:18.000  joined.asc #10   joined_later.asc #10  1   0x100  B is 350.000 ms later
  11  different time  2026-07-03 15:59:19.000  joined.asc #11   joined_later.asc #11  1   0x200  B is 350.000 ms later
  12  different time  2026-07-03 15:59:20.000  joined.asc #12   joined_later.asc #12  1   0x100  B is 350.000 ms later
  13  different time  2026-07-03 15:59:21.000  joined.asc #13   joined_later.asc #13  2   0x1E5  B is 350.000 ms later
  14  different time  2026-07-03 15:59:22.000  joined.asc #14   joined_later.asc #14  1   0x100  B is 350.000 ms later
  15  different time  2026-07-03 15:59:24.000  joined.asc #15   joined_later.asc #15  1   0x100  B is 350.000 ms later
  16  different time  2026-07-03 15:59:26.000  joined.asc #16   joined_later.asc #16  1   0x100  B is 350.000 ms later
  17  different time  2026-07-03 15:59:27.000  joined.asc #17   joined_later.asc #17  2   0x1E5  B is 350.000 ms later
  18  different time  2026-07-03 15:59:28.000  joined.asc #18   joined_later.asc #18  1   0x100  B is 350.000 ms later
  19  different time  2026-07-03 15:59:30.000  joined.asc #19   joined_later.asc #19  1   0x100  B is 350.000 ms later
  20  different time  2026-07-03 15:59:31.000  joined.asc #20   joined_later.asc #20  2   0x1E5  B is 350.000 ms later
  ... 2 more; write --output to get the report
```

Every frame of `joined_later.asc` is 0.35 seconds later than in `joined.asc`, so all 22 frames are time differences, and the `hint` line says that B is about 350 ms later and suggests moving the files of side B back with `--time-shift` (replace `FILE` with the file name on side B). Comparing again as suggested:

<!-- convert-run -->
```powershell
chronaxis can compare data/can/convert/joined.asc data/can/convert/joined_later.asc --time-shift joined_later.asc=-0.35s
```

<!-- convert-output -->
```text
result             identical
compared           channel, ID, frame type, DLC, data, direction
time               same time when A and B differ by up to 1 us; different time up to 1 s
A                  1 file, 22 frames
  joined.asc  22 frames  2026-07-03 15:59:06.000 ~ 15:59:34.000
B                  1 file, 22 frames
  joined_later.asc  22 frames  2026-07-03 15:59:06.000 ~ 15:59:34.000
same               22 frame pairs
```

After the shift the two sides hold the same frames; the times shown for the files of side B are the shifted times.

- `--time-shift FILE=TIME` and `--channel-map FILE=CHANNEL` are written like for the [convert command](frame-convert.md#convert-channels); the file may be on side A or B, and when both sides have a file of the same name, write the path.
- When the clocks are further apart than the time window (default 1 second), no frame is paired, and the `hint` gives the time between the first frames of the two sides instead.
- When the clocks of two devices slowly drift apart, a fixed shift lines them up only for a while; increase `--time-tolerance`, or compare part by part with `--range`. The program does not line up clocks by itself.

<a id="compare-part"></a>
## Comparing only a part

`--id`, `--exclude-id` and `--channel` compare only these message IDs or channels, written like the [filter of the convert command](frame-convert.md#convert-filter); `--range START~END` compares only this time range, with the start included and the end not; both sides are judged by the exact times recorded in the files, so an ASC side and a BLF side use the same moments. It is written like [cutting time ranges](frame-convert.md#convert-range); only one range is allowed, without a name, and `FILE@SECONDS` may name a file of either side.

<!-- convert-run -->
```powershell
chronaxis can compare data/can/convert/joined.asc data/can/convert/joined_edited.asc --range "2026-07-03 15:59:06~2026-07-03 15:59:12"
```

<!-- convert-output -->
```text
result             identical
compared           channel, ID, frame type, DLC, data, direction
time               same time when A and B differ by up to 1 us; different time up to 1 s
range              2026-07-03 15:59:06 ~ 2026-07-03 15:59:12
A                  1 file, 5 frames
  joined.asc  5 frames  2026-07-03 15:59:06.000 ~ 15:59:11.000
B                  1 file, 5 frames
  joined_edited.asc  5 frames  2026-07-03 15:59:06.000 ~ 15:59:11.000
same               5 frame pairs
```

All changes are after 15:59:19, so the first 6 seconds hold the same frames.

<a id="compare-config"></a>
## Comparing with a configuration file

A comparison configuration file (`.yaml`, `.yml` or `.json`) helps when each side has several files, when files need `start` or `time_shift`, or for raw frame CSV. Give only this file on the command line (plus `--output` and `--process-count` if needed):

```yaml
sources:                                   # The two sources: the first is side A, the second side B
  - name: original                         # Name of this side in the report; A and B when left out
    paths: [vol1.asc, vol2.asc, vol3.asc]  # Files, folders or wildcards of this side; relative to this file's folder
  - name: joined                           # Name of side B
    paths: joined_edited.asc               # Files of side B
compare:                                   # What is compared; every item may be left out
  time_tolerance: 1us                      # Same time when at most this far apart, like --time-tolerance
  time_window: 1s                          # Largest time difference, like --time-window
  ignore: [direction]                      # Not compared: time, channel, direction
  filter:                                  # Compare only some frames: ids, exclude_ids, channels, as in a conversion file
    channels: [1]                          # Compare only frames of these channels; channels count from 1
  differences_csv: true                    # Also write the table of all differences (needs --output)
ranges:                                    # Compare only one time range: start and end
  - start: "2026-07-03 15:59:06"           # Start (included); written like --range
    end: "2026-07-03 15:59:30"             # End (excluded)
```

Each source in `sources` is written like in a [conversion configuration file](frame-convert.md#convert-config): the file items of `paths` may have `offset`, `start` (the recording start of an ASC file without a date), `channel_map` and `time_shift`, and a source may have `file_merge`. With a configuration file all settings go into the file; options such as `--ignore` cannot be given on the command line.

## Comparing in Python

```python
from chronaxis.can_compare import compare_can_files

result = compare_can_files('data/can/convert/joined.asc', 'data/can/convert/joined_edited.asc', 'out')
print(result.identical, result.counts)
```

The parameters of `compare_can_files(a, b, output=None, ...)` match the command line: `time_tolerance`, `time_window`, `ignore` (a list), `ids`, `exclude_ids`, `channels`, `range`, `file_merge`, `channel_map`, `time_shift`, `differences_csv`, `process_count`. With only a comparison configuration file, leave out `b`. In the result, `identical` tells whether the sides are the same, `counts` gives the counts, `report` and `differences` are the written files (`None` when not written), and `details` holds everything.

## Common errors

- `A has dates and B does not, so their times cannot be compared`: the files of one side have dates and the other side's do not. Use `--ignore time`, or give the files without a date a `start` in a comparison configuration file.
- `the time window cannot be shorter than the time tolerance`: `--time-window` is smaller than `--time-tolerance`.
- `--differences-csv needs --output`: the table of all differences is written into the result folder.
- `With a comparison config file, ... must be written in the config file`: with a configuration file, settings and filters go into the file.
- Each side on the command line is one file, folder or wildcard; three or more inputs are rejected as too many arguments.

## Capabilities and limits

- Reading uses the same code as the convert command: it only reads and never changes the input files; memory depends only on the frames within one time window, not on file size. Ten real BLF files (9,355,304 frames) against the one ASC they were joined into took about 28 seconds by time and about 22 seconds by content only (measured once on the development computer; for orientation only).
- The clocks of two devices are not lined up automatically, and drift is not corrected; there is only a hint.
- The report gives the frame number in the file, not the ASC line number.
- Decoded signal values and decoded signal CSV files are not compared.

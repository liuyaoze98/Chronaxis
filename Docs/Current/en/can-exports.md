# CAN frame export and resampling

<a id="can报文导出与重采样"></a>

`outputs.can_frames` exports original frames from one CAN source, or reconstructs frames at requested times using explicitly selected continuous fields. See [Outputs](exports.md) for common scopes, publication, and optional device labels.

<a id="完整最小例与网格扩展"></a>
## Complete minimal and grid examples

[export-can-minimal.yaml](../examples/export-can-minimal.yaml) defines the `joint.asc`/`joint.dbc` source, a `voltage` binding, and frame export. `joint.asc` has no date line, so the export writes elapsed seconds: four original frames at 0, 1, 2, and 3 seconds (a session export includes the last record), in `joint.asc` inside the export directory (the name comes from `name: joint`). The voltage integral is **13 V·s**.

[export-can-grid.yaml](../examples/export-can-grid.yaml) adds a 500 ms frame grid. It reconstructs DBC field `Voltage` while retaining other bits from a base frame. All six target positions, 0, 0.5, 1, 1.5, 2, and 2.5 seconds, are written, giving six frames. The value at 2.5 seconds is interpolated between the frame at 2 seconds and the last record at 3 seconds. The grid excludes the end, so nothing is written at 3 seconds. The integral remains **13 V·s**.

[export-can-all-windows.yaml](../examples/export-can-all-windows.yaml) defines voltage above 5 V as an activity over `[1,2)`, then creates an activity window and another extending 1 second earlier. `can_frames` uses `scope: {windows: all}` to export the two windows separately; `name` is `"{window}_{n}"`, so the two segments are written as active_1.asc and before_1.asc (window name plus the segment number within that window). Run `chronaxis run FILE.yaml --output OUTPUT_DIRECTORY`. Follow `exports.index_file` in this run’s manifest to its timestamped export index, then inspect window/segment identities.

<a id="原can报文导出"></a>
## Export original CAN frames

With one DBC-configured CAN source, `source` can be omitted. Message IDs and fields must match the actual DBC. The device label is optional; see [Outputs](exports.md).

Start from [dual-grid.yaml](../examples/dual-grid.yaml), find root `outputs`, and add or replace only its `can_frames` child. Keep other output settings and root fields; do not paste a second `outputs` key.

```yaml
outputs:         # Additional result files to publish
  can_frames:    # Export the selected original CAN frames
    format: asc  # Text CAN log; use blf for binary BLF output.
    name: joint  # Output file name without extension; placeholders such as {source} keep several files apart
```

`name` is the output frame file name. It is required; the program never invents one. Here it reuses the input name joint and writes joint.asc. The rules are in the table below.

Exporting original frames does not decode them again: after the analysis has finished reading, the program takes the frames in the requested range straight from the source files and writes them. See [Direct export and frame-by-frame export](#export-path).

When you only export original frames and decode no signals, the source may omit `dbc_by_channel`; see [CAN common fields](inputs.md). `resampling` rewrites signals with the DBC and still needs it. To set a signal to a given value while a condition holds, see [Editing frames by signal](frame-edit.md#edit-when). To change the format, cut a time range, keep only some frames or put volumes on one time axis without any analysis, [converting log files](frame-convert.md) is simpler and needs no analysis configuration.

<a id="扩展设置"></a>
### Add a reconstructed frame grid

Replace the preceding `can_frames` child with this version. The two fragments are alternatives, not blocks to append together.

```yaml
outputs:                         # Additional result files to publish
  can_frames:                    # Export the selected original CAN frames
    format: asc                  # Output message file format
    name: joint                  # Output file name without extension
    resampling:                  # Optional output grid and value selection
      period: 500ms              # Independent of the signal CSV grid.
      max_gap: 2s                # Maximum actual gap used for interpolation.
      messages:                  # CAN message definitions selected for output
        - frame_id: 0x100        # Message ID from the DBC.
          continuous: [Voltage]  # DBC signal names, not analysis aliases.
```

These fields are relative to `outputs.can_frames`:

| Field | Type | Required | Default | Choices and effect |
|---|---|---|---|---|
| `source` | String | With multiple CAN sources | The sole CAN source | Source name from `sources[].name`, using `asc_or_blf`, `can_blf`, `can_asc`, `can_mdf`, or `raw_can_csv`, e.g. `"bus"`. |
| `format` | String | Yes | None | `"asc"` for text CAN logs, `"blf"` for binary BLF, `"mf4"` for an MDF 4.1 file (see [Converting to MF4](mdf-files.md#mdf-convert)), or `"csv"` for a table with one frame per line (layout and limits in [Export as CSV](#csv-format)). Choose according to the receiving tool. |
| `scope` | String or object | No | `session` | Whole session, `{window: context}`, or `{windows: all}`. Window names come from `windows[].name`; see [Export scope](exports.md#export-scope). |
| `name` | String | Yes | None | Output frame file name without extension; the program adds `.asc`, `.blf`, `.mf4` or `.csv` for `format` (an extension, if written, must match `format`). Placeholders keep several files apart: `{source}` becomes the source file name without extension and is required with `split: true` and several source files; window exports may use `{window}` (window name) and `{n}` (the segment number within that window, from 1), optional because each segment has its own export directory anyway. No other braces and none of `\ / : * ? " < > |`; at most 128 characters including the extension. Quote values that start with a brace in YAML, e.g. `name: "{source}_joined"`. |
| `split` | Boolean | No | `false` | Whether to write one file per source file. `false`: all source files go into one file named after `name`. `true`: each source file that has frames in the export range gets its own file, kept apart by `{source}` in `name`; for example with `name: "{source}"`, `can_20260703155853_CS_2.blf` exported as ASC becomes `can_20260703155853_CS_2.asc`. The files of one export share one date line (the date of the file holding the first frame written), and the line times of later files are recalculated from it; see [Split-volume export and CANoe playback](#export-split). To replay volumes in CANoe without analysis, [converting log files](frame-convert.md) is simpler. |
| `filter` | Object | No | All frames in the range are written | Writes only some frames by message ID or channel, with one or more of the lists `ids` (write only these IDs), `exclude_ids` (do not write these IDs) and `channels` (write only these channels, counted from 1), for example `filter: {ids: ["0x100-0x1FF"], channels: [1]}`. IDs are integers or text: `0x` means hexadecimal, a range is `"0x100-0x1FF"` (both ends included); a standard and an extended frame with the same value both match; with both `ids` and `exclude_ids`, selection comes first; error frames have no ID and are not written when `ids` is given. It affects only the written frames, not the signals used by calculations; a range left empty by the filter is treated like a range without frames, without an extra error. The export manifest records the `filter`. The rules are those of `--id`, `--exclude-id` and `--channel` in [log file conversion](frame-convert.md#convert-filter). |
| `resampling` | Object or `null` | No | `null` | Omitted/`null` retains original frames. An object enables regular reconstructed frames using the rules below. Rebuilt frames are filtered by `filter` too; a rebuilt message removed by `filter` is rejected before the run. |
| `edits` | List | No | No edits | Edit frames by signal; see [Editing frames while a condition holds](#can-edits) in this chapter; all fields of an item are in [Editing frames by signal](frame-edit.md#edit-fields). Cannot be combined with `resampling`. |
| `fix_counter_checksum`, `protection` | Boolean, list | No | No correction | Correct counters and checksums after editing; only used together with `edits`; see [Correcting counters and checksums after editing](frame-edit.md#edit-fix). |
| `output_offset` | Time string | No | `"0s"` | Adds a fixed positive or negative shift to all written frame times, without changing analysis time. The source-alignment `sources[].time.offset` is not applied to exports. For example, if undated records count from 0 and the test actually started at 08:00, write `"28800s"`; do not use it to add a timezone to times that already carry a date. |
| `source_time_reference` | String | No | `"auto"`; `"epoch"` for absolute raw CAN tables | What the written times are based on; usually omitted. `"auto"`: when the source carries a date (ASC date line, BLF or MF4 header, or per-file `start`), write back the original local date and time, otherwise write elapsed seconds. `"relative"`: drop the date and write elapsed seconds only; BLF and MF4 output still need `capture_date`. `"epoch"`: write the recorded clock as date and time; the source must carry a date, or its times must already be calendar times (absolute raw CAN tables, or ASC line times counted in seconds since 1970). Use it to write a source whose files differ in whether they carry a date. |
| `capture_date` | String or `null` | For BLF or MF4 output from a source without dates | `null` | Local capture date used when writing a source that has no date, as `"YYYY-MM-DD"`, e.g. `"2026-10-23"`, from experiment records. Elapsed seconds count from that day's midnight. Not allowed when the source already carries a date. |
| `timezone` | String or `null` | No | `null` | Fixed timezone of the date and time written into the output file, e.g. `+08:00` or `UTC`. If the source declared an absolute `time.timezone`, original times are converted to this zone; together with `capture_date` it is only recorded in the manifest. Not allowed when the source declares no timezone; omit it when the zones are the same. |

Without resampling, export retains original frames in range, including IDs absent from the DBC and distinct frames at the same time. Each export directory holds the frame files named by `name` (one per source file with `split: true`) and an export `manifest.json`; it does not add a `frames.jsonl` original-frame copy.

With resampling, only messages listed in `messages` and fields listed in their `continuous` arrays are recomputed. Here `Voltage` is a **DBC field name**, not the analysis alias `voltage`.

These fields are relative to `outputs.can_frames.resampling`:

| Field | Type | Required | Default | Choices and effect |
|---|---|---|---|---|
| `period` | Positive duration string or mapping | Yes | None | Fixed spacing, e.g. `500ms`, or `{mode: dbc}` for each target message's own DBC period. No `driver` is accepted. It can differ from the signal export period. |
| `start` | Time string | No | `"0s"` | Shared reference origin for the CAN grids. Alignment works like the signal grid but is configured separately. |
| `max_gap` | Duration string | Yes | None | Positive maximum actual gap between frames used to interpolate the selected continuous fields. Choose according to acceptable missing-data duration. |
| `messages` | Object list | Yes | None | Up to 4096 message rules, each identifying a message and fields that may change. Message identities must be distinct. An empty list is allowed only with `unknown_policy: nearest`. |
| `unknown_policy` | String | No | `"passthrough"` | Controls how unknown messages are output. Unknown messages are those the DBC does not define, and those on a channel other than the DBC channel. `"passthrough"` preserves them unchanged at original times. `"nearest"` selects the nearest entire original frame at each grid point without interpolating its fields. Messages that the DBC defines but `messages` does not list are preserved unchanged at original times under either value. |
| `max_distance` | Duration string | With `nearest` | Unset | Nonnegative maximum distance between a nearest-frame candidate and the grid point. `0` requires an exact-time frame. `passthrough` does not use it; `nearest` has no default distance. |

A mapped period accepts only `period: {mode: dbc}`. It reads each listed message's own period and does not accept the signal CSV `driver` option. A missing or invalid DBC period fails initialization; it does not silently fall back to a fixed value.

<a id="messages每一项的七个字段"></a>
### The seven fields in each `messages` item

These fields belong in `outputs.can_frames.resampling.messages[]`. Message identity follows [CAN signal binding](inputs.md#can-field), but there is no `signal` field here; put DBC fields to reconstruct in `continuous`.

| Field | Type | Required | Default | Meaning and constraints |
|---|---|---|---|---|
| `channel` | Positive integer | No | Selected source's channel | One-based user channel matching the source DBC channel, e.g. `1`. The program converts it to the underlying frame numbering. |
| `frame_id` | Integer or string | Yes | None | DBC message ID, accepting decimal, `0x` hexadecimal, and `0b` binary. Quote prefixed values in JSON. Maximum standard ID: 2047; extended ID: 536870911. |
| `is_extended` | Boolean | No | Automatic detection | `false` restricts to standard frames; `true` to extended frames. Omission uses the DBC and actual frames. Explicit `null` is invalid. |
| `is_fd` | Boolean | No | Automatic detection | `false` restricts to classic CAN; `true` to CAN FD. Omission retains the actual frame type. Explicit `null` is invalid. |
| `continuous` | String list | Yes | None | 1–4096 interpolatable DBC signal names, not aliases, e.g. `["Voltage"]`. Choose using the DBC and the physical meaning of each value. Only their bits are recomputed. |
| `protected` | String list | No | `[]` | DBC fields explicitly prohibited from interpolation, e.g. `["Counter","Checksum"]`. Names must exist in the DBC and cannot also occur in `continuous`. |
| `same_time_policy` | String | No | `"error"` | `"error"` does not interpolate from conflicting same-time frames. `"last_by_sequence"` selects the last by original read order. A conflict is not assumed to be a more accurate update. |

`protected` is an explicit guard against selecting a counter or checksum as continuous. Even when it is empty, all bits outside `continuous` retain their base-frame values; an empty list does not make every field interpolatable. The example reconstructs only `Voltage`. `Counter` and `Checksum` are illustrative names and must be replaced with actual DBC fields if used.

For each reconstructed frame, the program:

1. Chooses the original frame nearest the target time as the base, choosing the earlier one on a tie.
2. Estimates the selected continuous fields from observations on both sides and replaces only their bits.
3. Preserves every other bit from that same base frame, including states, counters, checksums, and bits not defined by the DBC.

For a target at 100 ms with original frames at 80 and 120 ms, the 80 ms frame is the base. Voltage can be estimated, while its counter and state remain those from 80 ms.

Boolean, enum, and multiplexor-selector fields cannot be continuous. Interpolation is also unavailable when endpoints use different multiplexing branches, reliable records are missing, or the gap exceeds `max_gap`.

When the DBC gives a signal a value table (`VAL_`), what matters is what the table contains:

- A table that only marks invalid codes and numeric ranges leaves the signal numeric, so it can be listed in `continuous`. For example, a battery-voltage table may read `0 "0~"`, `8000 "800"`, `8001 "Reserved~"`, `16382 "Reserved"`, `16383 "Invalid"`.
- A table with state names (such as `Normal` or `Level 1 Fault`) or stepped values with units (such as `10%`) makes the signal an enum, which cannot be listed in `continuous`. The error message names the labels concerned.

Codes that the value table marks as invalid take no part in interpolation. They are recognised the same way as when the analysis [identifies invalid DBC codes](signals.md#signal-dbc-invalid). In the example above, voltage codes 8001 to 16383 are invalid:

- If either of two neighbouring frames carries an invalid code, no frame is generated at the grid points between them.
- If a frame carrying an invalid code falls exactly on a grid point, that point is not output either.
- If both neighbours are valid but the interpolated value lands exactly on an invalid code, that point is not generated.

All of these points are counted in `skipped_grid_points` in the manifest.

Integer DBC fields use `nearest_even-v1`: an exact half-step rounds to the even integer, so 2.5 becomes 2 and 3.5 becomes 4. Out-of-range raw codes are rejected, not clipped. Checksums are retained, not recalculated, so **reconstructed frames are not guaranteed safe to replay to a physical device**. The manifest records observed/estimated counts and reasons for skipped frames.

If one automatic rule matches two actual frame types, it asks you to specify the relevant type option. It does not turn a standard frame into an extended frame, or classic CAN into FD because the DBC says FD. Message names come from the loaded DBC; do not supply `message`.

<a id="export-time"></a>
## Date and time of exported frames

Exports write the **original record time**, not analysis time. There are two cases, depending on whether the source carries a date:

- The source carries a date: the ASC `date` or `Begin Triggerblock` line, the BLF or MF4 file header, or a per-file [start](inputs.md#file-start). The export writes back the original local date and time.
- The source has no date, for example an ASC without a `date` line. The export writes elapsed seconds; with several files, each file's per-file offset is added.

For example, if the original ASC date line is `date Fri Oct 23 02:05:40.123 pm 2026` and the first frame is at 0.5 seconds:

| Read → export | Written result |
|---|---|
| ASC → ASC | The date line stays `date Fri Oct 23 02:05:40.123 pm 2026`; the first line still starts at 0.5 seconds |
| ASC → BLF | The BLF header is 2026-10-23 14:05:40.623, the local time of the first frame |
| BLF → ASC | The date line is taken from the BLF header; line times are seconds from the header |
| BLF → BLF | The header start time becomes the millisecond of the first frame written; the date and time of each frame are unchanged |

`sources[].time.offset` only aligns sources for analysis and is not applied to exports: even with `offset: 5s` on the source, the example above still exports 0.5 seconds. To shift written times as a whole, use `output_offset`. ASC date lines and BLF headers are both local times without a timezone, so converting between them needs no timezone. Write `timezone` only to convert into another zone, and only when the source declares an absolute `time.timezone`.

<a id="asc-format"></a>
### ASC output format

The ASC header, trigger block and footer follow Vector's *ASC Logging Format Specification* v1.4.6. The two frame lines in the middle of this example are generated by the program; frame lines are written this way when the source is BLF or when resampled frames are exported:

```text
date Fri Oct 23 02:05:40.123 pm 2026
base hex  timestamps absolute
no internal events logged
Begin Triggerblock Fri Oct 23 02:05:40.123 pm 2026
0.500000 1 100 Rx d 2 01 05
1.250000 1 100 Rx d 2 03 06
End TriggerBlock
```

- The date line uses English weekday and month names, the 12-hour clock with lowercase am/pm, and three millisecond digits. It takes the date of the file that holds the first frame written (the first frame actually written after cutting and filtering), plus `output_offset`; anything below one millisecond goes into the line times. When the export is split by source file, every file of the export uses this one date line. Rules and examples are in [Written times and the date line](frame-convert.md#convert-times).
- A line time is the written time minus the date line. Exporting one file gives the same line times as the original, and so does exporting only part of it, which makes comparison easy.
- Line times use six decimals when exact to the microsecond, otherwise nine, so no precision is lost. Lines end with CR+LF.
- Internal events, `Start of measurement`, and a `// version` line claiming a CANoe version are not written.
- For a source without dates only the `base` and internal-events lines are written, with no date line or trigger block, because the specification requires a date on a trigger block.
- Generated lines of classic data frames and remote frames use one space between fields and lowercase hexadecimal.
- An error frame is written as `   0.500000 1  ErrorFrame`: the time right-aligned to 11 columns and two spaces after the channel. CANoe recognizes only this layout; with one space between fields, as in `0.500000 1 ErrorFrame`, it does not, and the frame is missing from the Trace window.

Lines of CAN FD frames use the column widths that CANoe writes. CANoe reads these lines by column, and with only one space between fields it cannot read the signals of CAN FD messages. The two lines below are two frames on channel 1: 0x401 with 8 bytes and no bit rate switch, and the extended frame 0x18FF1234, transmitted, with 12 bytes and bit rate switch.

```text
   0.020000 CANFD   1 Rx        401                                   0 0 8  8 00 01 02 03 04 05 06 07        0    0     1000 0        0        0        0        0
   0.030000 CANFD   1 Tx   18ff1234x                                   1 0 9 12 00 01 02 03 04 05 06 07 08 09 0a 0b        0    0     3000 0        0        0        0        0
```

- The time is right-aligned to 11 columns, the channel to 3 columns and the ID (with the trailing `x` of an extended frame) to 8 columns. After the ID the position of the "name" column is left blank.
- Then come BRS (bit rate switch), ESI, the DLC code, the number of bytes and the data bytes.
- After the data come the 8 additional fields of the specification: message duration, bit count, flags, CRC and 4 bit-timing values. The flags are hexadecimal: 1000 marks a CAN FD frame, bit rate switch adds 2000 and ESI adds 4000. The other 7 values are known only to the logging hardware; the program writes 0.
- Hexadecimal stays lowercase. This layout was confirmed in CANoe with received standard CAN FD frames of 8, 24 and 64 bytes, whose signals are shown; transmitted frames, extended frames, every combination of BRS and ESI, and frames of 0 and 12 bytes are displayed as well.
- An error frame on a CAN FD channel is written as the same line as a classic error frame (the `   0.500000 1  ErrorFrame` above): CANoe does not recognize the short form `time CANFD channel direction ErrorFrame`. This line cannot hold the CAN FD mark or the direction, so it reads back as an ordinary error frame.

### Original lines are kept when the source is ASC

When the source is ASC and the export is ASC too, frame lines are not regenerated: the program copies each line from the original file and changes only the time at the start of the line. Column widths, spaces and anything appended to the line (for example the `Length = … BitCount = … ID = …` that CANoe writes) are kept, so the export can be compared with the original line by line. The header, trigger block and footer still follow the rules in the previous section.

For example, take two volumes of one recording, part1.asc and part2.asc. Each restarts its line times from its own date line, and the two date lines are 10 seconds apart. part2.asc contains:

```text
date Fri Oct 23 02:05:50.123 pm 2026
base hex  timestamps absolute
internal events logged
Begin Triggerblock Fri Oct 23 02:05:50.123 pm 2026
   0.000000 Start of measurement
   0.500000 1  100             Rx   d 2 01 07  Length = 244000 BitCount = 64 ID = 256
   1.250000 1  100             Rx   d 2 02 08  Length = 244000 BitCount = 64 ID = 256
End TriggerBlock
```

When both volumes are exported together with `split: true` and `name: "{source}"`, each volume gets its own file (see [Split-volume export and CANoe playback](#export-split)), so the export directory holds part1.asc and part2.asc. The written part2.asc uses the date line of part1.asc:

```text
date Fri Oct 23 02:05:40.123 pm 2026
base hex  timestamps absolute
no internal events logged
Begin Triggerblock Fri Oct 23 02:05:40.123 pm 2026
  10.500000 1  100             Rx   d 2 01 07  Length = 244000 BitCount = 64 ID = 256
  11.250000 1  100             Rx   d 2 02 08  Length = 244000 BitCount = 64 ID = 256
End TriggerBlock
```

With `split` omitted (one file) and `name: frames`, the two volumes go into one frames.asc; the first two frame lines come from part1.asc and the last two from part2.asc:

```text
date Fri Oct 23 02:05:40.123 pm 2026
base hex  timestamps absolute
no internal events logged
Begin Triggerblock Fri Oct 23 02:05:40.123 pm 2026
   0.500000 1  100             Rx   d 2 01 05  Length = 244000 BitCount = 64 ID = 256
   1.250000 1  100             Rx   d 2 03 06  Length = 244000 BitCount = 64 ID = 256
  10.500000 1  100             Rx   d 2 01 07  Length = 244000 BitCount = 64 ID = 256
  11.250000 1  100             Rx   d 2 02 08  Length = 244000 BitCount = 64 ID = 256
End TriggerBlock
```

- The two lines from part1.asc are identical to the original file.
- In the two lines from part2.asc only the time changed: 0.5 and 1.25 seconds plus the 10 seconds between the two date lines become 10.5 and 11.25 seconds. The new time is right-aligned in the place of the old one, so the following columns do not move; the line is widened at its start only when the new time does not fit. Each line is written the same way whether the export is split or not.
- Lines that are not frames, such as `Start of measurement`, are not written.
- A line that does not end with CR+LF gets CR+LF; its other characters stay as they are.
- When one source mixes ASC and BLF files, frames from ASC files keep their original lines and frames from BLF files are written in the generated format.
- Original lines are kept only for ASC files that [direct export](#export-path) processes in batches. ASC files that direct export [reads record by record](#export-layouts), and every file under frame-by-frame export, have their frame lines written in the generated format.

### BLF header time

The BLF header holds the original local date and time, the same convention as the ASC date line. Dates before 1990 are not supported. The MF4 header follows the same rules, with the start time kept to the millisecond.

The precision of frame times depends on [how the export is written](#export-path):

- Direct export writes integer nanoseconds without going through float seconds. When the source is BLF too, each message object is copied from the original file with its type and content unchanged and only its time rewritten; when the source is ASC the program generates the objects.
- Frame-by-frame export writes through the writer library's float seconds, so precision around 2026 is about 0.25 µs.

When the analysis reads BLF, frame times still go through float seconds.

### Export data without dates as BLF

A BLF header needs a date. If the experiment is known to have started at 08:00 on 2026-10-23 and original timestamps start at zero, use the following fragment. In [dual-grid.yaml](../examples/dual-grid.yaml), replace only the existing `outputs.can_frames` child and retain other settings.

```yaml
outputs:                        # Additional result files to publish
  can_frames:                   # Export the selected original CAN frames
    format: blf                 # Output message file format
    name: frames                # Output file name without extension
    capture_date: '2026-10-23'  # Local capture date for a source without dates; elapsed seconds start at its midnight
    output_offset: 28800s       # Fixed shift of written times; moves zero to 08:00 that day
```

The written BLF header is 2026-10-23 08:00:00 local time. Use your actual capture date. You may add `timezone: +08:00`; it is only recorded in the export manifest and does not change written times.

If original times are already a time of day such as 14:05:40, do not add another 14 hours; add the known start time only when timestamps start at zero at experiment start. `capture_date` is not allowed when the source carries a date. If a BLF header is invalid (the reader gives times near 1970), write a per-file `start` for that file. Type and combination checks are documented in [FrameExportSpec](../reference/chronaxis.results.frame_exports.md#api-FrameExportSpec) (Chinese implementation reference).

Relative times in raw CAN CSV carry no date. When such a source is exported as BLF or MF4 without `capture_date`, `chronaxis validate` and the start of the run report that the source has no date and that the export needs `capture_date`; the program does not wait until the files have been read.

<a id="export-split"></a>
### Split-volume export and CANoe playback

Some loggers cut one recording into several files, and each file restarts its line times at zero. When these original files are replayed together in CANoe, the segments land on the same stretch of the time axis and the curves overlap. To fix only this, without analysis, [converting log files](frame-convert.md) is simplest; it writes one file per source file by default. In an analysis configuration, `split: true` with `{source}` in `name` gives the same result.

Start from [export-can-minimal.yaml](../examples/export-can-minimal.yaml) and replace its `can_frames` child with this one; keep the other output settings and do not paste a second `outputs` key.

```yaml
outputs:             # Additional result files to publish
  can_frames:        # Export the selected original CAN frames
    format: asc      # Text CAN log
    name: "{source}" # One file per source, named after it
    split: true      # Write one file per source file
```

- Each source file that has frames in the export range gets its own file: `{source}` in `name` becomes the source file name without extension, followed by the export format's extension; e.g. with `name: "{source}_out"`, `can_2.asc` becomes `can_2_out.asc`. Source files without frames in the range get no empty file; when the export has no frames at all, the export directory holds only `manifest.json`.
- The files of one export share one basis for written times: every ASC file has the same header, using the date line of the file that holds the first frame written by the export (the first frame actually written after cutting and filtering); every BLF header starts at the millisecond of that frame. The line times of later files are therefore recalculated from this date line; in the example of the previous section part2.asc is written at 10.5 and 11.25 seconds, and the date and time of the frames do not change. Rules and examples are in [Written times and the date line](frame-convert.md#convert-times).
- Loading the exported files together in CANoe gives one continuous time axis, with one curve per signal.

For example, ten volumes of about 196 seconds each are exported as ten files that start at 0, 196, 392 … 1765 seconds, together covering about 0 to 1839 seconds.

Points to know:

- Times never go backwards within a file. Files may overlap: volume dates are kept only to the second, so neighbouring volumes often overlap by 0.1 to 0.3 seconds at the boundary; the export keeps this as it is and does not move overlapping frames to another file. When CANoe replays the files in order, the time steps back slightly at each file change. For exact boundaries, write a [start](inputs.md#file-start) for each volume from the capture records.
- Split and single-file exports use the same time rules; every frame is written at the same time with the same content, only distributed over different files.
- With window exports, each window segment gets its own directory holding the source files involved in that segment.
- With `resampling`, each new frame goes into the file of the source file that holds the original frame it is based on.
- When two source files would get the same output file name (compared without case, for example `x.asc` in two different folders), or a file name would be longer than 128 characters, the run reports an error before starting; rename the source file, or remove `split` to write one file.
- Output file names contain the source file names. When the result directory is nested very deep and the source names are long, the full path can exceed the default Windows limit of 260 characters and writing fails with "file not found"; use a shallower `--output` directory, or remove `split` to write one file.
- Only [direct export](#export-path) can split; when direct export cannot be used, the run reports an error and suggests removing `split` or writing `false`.
- In the export manifest `manifest.json`, `split` is `true` and `source_files` lists each output file with its source file name and frame count.

With `split` omitted (default `false`) all source files go into one file named after `name`, using the same time rules.

### Several files and write order

Files without dates are joined by per-file offsets: in `paths: [{path: part1.asc, offset: 0s}, {path: part2.asc, offset: 100s}]`, both files count from zero and are written as 0, 1, 100, and 101 seconds. Files with dates all count from the date line of the file that holds the export's first frame; see the previous section.

If written times would go backwards, the export fails and no file is published; exports never reorder original records. One example is relative time joining two files by offsets while the later file has an earlier date. Mixing dated and undated files in one source also fails: write a `start` for the undated files; if their line times are already calendar times (seconds since 1970), you can instead set `source_time_reference: epoch` to write everything on the recorded clock.

### Session exports include the last record

With scope `session`, original frames are exported up to and including the last record; the frame of `joint.asc` at 3 seconds above is written. When an explicit `dataset.domain` ends no later than the last record, the range still includes its start and excludes its end. Window exports and resampling grids keep their ranges. A session export with `resampling` is also written up to the last record: frames kept unchanged at the final instant are written as usual. A frame of a rebuilt message at the final instant is used to compute the grid points before it, while grid points still exclude the end. For example, a message recorded once per second from 0 to 10 seconds and resampled at 100 ms is written as 100 frames from 0 to 9.9 seconds; the points from 9.1 to 9.9 seconds are interpolated between the frames at 9 and 10 seconds.

### Common errors

| Error | Cause | What to do |
|---|---|---|
| Source already carries a date … `capture_date` not allowed | The ASC has a date line, the BLF has a header, or a `start` was written; adding a date would count it twice | Remove `capture_date`; use `output_offset` for a shift |
| BLF header already carries a date … `capture_date` not allowed | Same as above, detected when checking the configuration | Same; for an invalid header write a per-file `start` |
| Source declares no timezone; cannot convert | The export sets `timezone` but the source has no absolute timezone | Add `time_type: absolute` and `timezone` to the source `time`, or remove the export `timezone` |
| Some files have dates and others do not | Files in one source differ | Write `start` for the undated files; if their line times are already calendar times, set `source_time_reference: epoch` |
| Written time goes backwards | Per-file offsets, `start`, or file dates contradict the read order | Check each file's offset and date; use `start` where needed |
| `missing required field: name` | Frame exports have no default file name | Write `name`, e.g. `name: joint`; with several sources written separately use `name: "{source}"` |
| `the file name must contain {source}` | `split: true` with several source files would give equal names | Add `{source}` to `name`, or remove `split` to write one file |
| `Placeholder {…} cannot be used here` | `{window}` or `{n}` in a session export, `{source}` in a single-file export, or `{range}`, which belongs to the convert command | Remove the placeholder |
| When splitting by source file … the same output file name | Two source file names are equal once the extension is removed (ignoring case) | Rename one source file, or remove `split` to write one file |
| Splitting by source file (split: true) … only available with direct export; splitting by source file failed | This export cannot use direct export; see [Direct export and frame-by-frame export](#export-path) | Remove `split` or write `false` to export into one file |
| … needs the DBC to decode … but this source has no dbc_by_channel | A signal, message calculation or `resampling` needs the DBC | Add `dbc_by_channel` to the source; it may be omitted only when exporting original frames |
| Errors about editing frames (`edits`) | — | See “Common errors” in the chapter [Editing frames by signal](frame-edit.md#edit-errors) |

<a id="csv-format"></a>
## Export as CSV

`format: csv` writes the frames as a table, one frame per line. By default everything goes into one file named after `name` with `.csv`; with `split: true` each source file gets its own file. BLF, ASC, MF4 and raw CAN CSV sources can all be exported this way.

Start from [dual-grid.yaml](../examples/dual-grid.yaml), find root `outputs`, and add or replace only its `can_frames` child. Keep other output settings and root fields; do not paste a second `outputs` key.

```yaml
outputs:         # Additional exports; default result tables are always written
  can_frames:    # Original or reconstructed CAN frame export
    format: csv  # One frame per line in a raw CAN CSV table
    name: frames # Output file name without extension
```

The file is GBK-encoded. The first line is the header and each following line is one frame. The header and cell texts are Chinese; the software has no English variant of this layout:

```text
序号,通道,传输方向,时间戳,ID,帧格式,帧类型,长度,数据,
0,1,接收,03:59:06.000.0,0x000001ac,标准帧,数据帧,0x08,66 03 E9 57 7C 7D 18 26 ,
1,2,发送,03:59:06.000.18,0x18daf110,扩展帧,数据帧,0x02,0A FF ,
2,1,接收,03:59:08.250.0,0x00000321,标准帧,远程帧,0x04,,
```

| Column | Content |
|---|---|
| `序号` (sequence) | Starts at 0 and counts frames in the order written; when the export is split, each file counts from 0 on its own. |
| `通道` (channel) | Channel number, starting at 1. |
| `传输方向` (direction) | `接收` (received) or `发送` (sent). |
| `时间戳` (timestamp) | The written time as hours:minutes:seconds.milliseconds.microseconds. Milliseconds always have three digits and microseconds are not zero-padded: `.000.18` is 0 ms plus 18 µs, that is 0.000018 s. It is the same instant that an ASC export expresses as the date line plus the time at the start of the line. When the source has no date it is elapsed time counted from `00:00:00`. |
| `ID` | `0x` followed by the frame ID as 8 hexadecimal digits. |
| `帧格式` (frame format) | `标准帧` (standard) or `扩展帧` (extended). |
| `帧类型` (frame type) | `数据帧` (data frame) or `远程帧` (remote frame). |
| `长度` (length) | `0x` followed by the DLC as 2 hexadecimal digits. A classic frame with DLC 9 to 15 still carries 8 data bytes. |
| `数据` (data) | Two hexadecimal digits per byte, each followed by a space; a remote frame has no data. |

Limits:

- Only classic data frames and remote frames can be written. If the source holds error frames or CAN FD frames, the export stops with an error; it does not drop those frames and carry on. Export such data as `asc`, `blf` or `mf4`.
- It cannot be combined with `resampling`.
- CSV is written only by [direct export](#export-path). In the cases listed in that section's table, the program reports an error that states the reason and writes no file.
- Times are exact to the microsecond; anything finer is dropped.
- The timestamp carries no date. When a recording crosses midnight, the timestamp starts again from `00:00:00`.

To read the file back with this project, declare the source as below; the fields are explained in [raw CSV](text-inputs.md). For a recording that crosses midnight, also add `rollover_min_drop: "43200s"` under `reader`.

Start from your own new analysis file and add or replace root `sources` with this block. The file names are placeholders for your CSV and DBC; the block alone is not a complete task.

```yaml
sources:                           # Input sources
  - path: frames.csv               # The exported table
    source_type: raw_can_csv       # Raw CAN CSV
    dbc_by_channel:                # DBC used for each CAN channel
      '1': sample.dbc              # DBC for channel 1
    time:                          # How times in the file are interpreted
      time_type: relative          # Time of day without a date
      unit: s                      # Required for clock formats
    reader:                        # Parsing and column mapping
      time_format: clock-ms-us-v1  # hours:minutes:seconds.milliseconds.microseconds
      length_base: 16              # The length column is hexadecimal
      channel_origin: 1            # Channels in the table start at 1
      layout:                      # How each column maps to a frame field
        encoding: gbk              # File encoding
        fields:                    # Frame field to column name
          timestamp: 时间戳
          frame_id: ID
          channel: 通道
          is_rx: 传输方向
          is_extended:
            column: 帧格式
            value_map:
              标准帧: false
              扩展帧: true
          is_fd:
            fixed: false
          frame_kind: 帧类型
          dlc_code: 长度
          data: 数据
```

<a id="can-edits"></a>
## Editing frames while a condition holds (edits, when)

Write `edits` under `outputs.can_frames` of an analysis configuration to change the value of a signal in the frames that are written; each edit can have `when` to edit only during the activities of a rule or the segments of a window, for example "set the voltage to 0 only while charging". The value can be fixed or change over time:

| What to do | What to write | See |
|---|---|---|
| One value while a condition holds | `value` or `raw` with `when` | [Editing while a condition holds](frame-edit.md#edit-when) |
| Values from a table of points, a table file or a wave | `points`, `table`, `wave` | [Editing with a table of points](frame-edit.md#edit-points), [Editing with a table file](frame-edit.md#edit-table), [Built-in waves](frame-edit.md#edit-wave) |
| The same curve from its beginning in every activity | also `origin: activity` | [From the beginning in every activity](frame-edit.md#edit-activity) |
| The value of another signal, or a new value worked out from the original | `from: NAME` | [Writing the value of another signal or derived item](frame-edit.md#edit-from) |
| Adding to or multiplying the original value | also `apply: add` or `multiply` | [Adding to or multiplying the original value](frame-edit.md#edit-apply) |

Where `when` starts and ends and the correction of counters and checksums are also in the chapter [Editing frames by signal](frame-edit.md). Edits cannot be written together with `resampling`.

<a id="export-path"></a>
## Direct export and frame-by-frame export

The program has two ways of writing frames. It chooses between them automatically; the configuration neither needs nor accepts a setting for it. Both ways export the same frames with the same times. The order differs only in one minor case under resampling; see [How resampled frames are written](#export-resampling).

**Direct export** is the default, for original frames and for resampling alike. After the analysis has finished reading, the program reads the source files once more, finds the frames inside the export range, rewrites their times and writes them in batches. Exporting many window segments still takes only this one extra pass. Raw CAN CSV sources work the same way: the program reads the frame fields of many lines at once and writes them in batches as ASC lines or BLF objects. The analysis reads and calculates exactly as it would without an export, so [parallel reading](continuous-files.md) remains available. Because the source files are read twice (three times with resampling), do not modify, move or overwrite them while the run is in progress.

Direct export is also used while `diagnostics.integrity` or `diagnostics.trace` is on. The diagnostics on the analysis side are the same as they would be without a frame export; with `diagnostics.integrity`, the export index additionally records the SHA-256 of every frame file. In a configuration that only exports and analyses nothing, the analysis does not read the source files, so the run manifest holds no digest of the input content.

**Frame-by-frame export** keeps every frame while the analysis reads, then writes the frames one at a time. It is much slower than direct export, and the gap grows with file size. ASC frame lines are always written in the [generated format](#asc-format) and original lines are not kept; it can only write one file and cannot split by source file. When writing one file (`split` omitted), frame-by-frame export is used only in the cases below; with `split: true`, these cases end in an error that suggests removing `split` or writing `false`:

| Case | Reason |
|---|---|
| There are several sources, the exported source takes part in no calculation, and `dataset.domain` is not written | Without a written analysis range, the range is determined by the first and last times of the sources; the program keeps the original way of reading so that the time range seen by the analysis does not change. With `dataset.domain` written, direct export is used |
| The raw CAN CSV layout gives no `is_extended`/`is_fd` and relies on the DBC to identify frame types | Direct export reads CSV without the DBC; if the source has no DBC, frame-by-frame export cannot identify them either and the run reports an error asking for the column mapping |
| Another `Begin Triggerblock` appears partway through an ASC file and the line times restart from that block | Direct export requires all line times in a file to share one starting point |
| `resampling` is configured and a named message fails to decode with the DBC, or the actual frame type does not match the DBC definition the rule refers to | Both cases are rare and are still handled by frame-by-frame export in the original way |
| Not enough of `execution.memory_budget_bytes` is left | Direct export needs about 64 MiB of working memory; resampling also has to hold the frames taken out in the first pass, see [How resampled frames are written](#export-resampling) |

The last four cases are discovered only after direct export has started reading. When writing one file, the program then deletes what it has written and reads the source again with frame-by-frame export; no action is needed from the user. With `split: true`, the program deletes what it has written and reports an error. `format: csv` has only the direct way of writing: in the cases in the table above it reports an error that states the reason; see [Export as CSV](#csv-format).

<a id="export-layouts"></a>
### Less common ASC and CSV layouts

When direct export reads a file, common layouts are processed in batches; the layouts below are read record by record instead and then written in batches. The exported frames and times are the same as with batch processing. Reading record by record is much slower than batch processing, but still much faster than frame-by-frame export.

- The ASC file is not `base hex  timestamps absolute`, for example `base dec` or `timestamps relative`.
- The CAN FD lines are not in the standard layout: `reader.version` is `sclicer-asc-v1` or `vector-asc-statistics-v1`, or it is left out and the program recognizes `sclicer-asc-v1`.
- Another `Begin Triggerblock` appears partway through the ASC file and the line times continue from the earlier ones.
- The raw CAN CSV file contains double quotes, or its times are `iso8601` text.

ASC frames read record by record are written in the [generated format](#asc-format) when exported to ASC; their original lines are not kept. When such a layout is met only partway through a file, the frames already processed in batches keep their original lines and the generated format starts from the point where the layout is met. An ASC file read record by record is always read in full and without extra processes: [reading only the part inside the export range](#export-range) and [reading ASC with several processes](#export-processes) do not apply to it.

<a id="export-resampling"></a>
### How resampled frames are written

When `resampling` is configured, direct export reads the source files twice:

1. The first pass takes out only the messages to rebuild and computes the new frame at every grid point. The messages to rebuild are those named in `messages`; when `unknown_policy` is `nearest`, they also include all unknown messages.
2. The second pass writes the output: frames in range that need no rebuilding are written unchanged; the original frames of rebuilt messages are left out, and the new frames are inserted between the others by time.

When an original frame and a new frame share the same time, the original frame is written first. The content of the new frames is the same as frame-by-frame export computes.

BLF sources differ in one minor case. When the time of an original frame is exactly a grid time, direct export always writes the original frame first. Frame-by-frame export reads BLF times through float seconds, and after rounding the time may be less than 1 µs later than the grid time, in which case it writes the new frame first. Neither the times nor the content of the two frames are affected.

The frames taken out in the first pass stay in memory until the new frames have been computed, and each takes about 60 bytes of the memory budget; the computed new frames stay until they are written, about 40 bytes each. With `unknown_policy: nearest` and many unknown messages this share is large: for example, 8 million unknown frames and 1.8 million new frames take about 500 MiB. When the budget is not enough, the program switches to frame-by-frame export, which gives the same result much more slowly; on a machine with enough memory you can raise [`execution.memory_budget_bytes`](execution.md).

When the data of a named message is faulty, direct export reports the same error as frame-by-frame export and no longer reads the source again with frame-by-frame export. Examples are a frame length that differs from the DBC definition, or one frame that satisfies two `messages` rules.

<a id="export-range"></a>
### Reading only the part inside the export range

Exports by window, and session exports with `dataset.domain` set, have a range bounded at both ends. ASC files are then read only near that range. Line times in an ASC file never decrease, so the program bisects the file by time to find the start of the range and reads up to its end; when several windows are far apart, the parts between them are skipped. The larger the file and the smaller the range, the more time is saved.

The skipped parts are no longer checked line by line. In a configuration that only exports and performs no analysis, a malformed line or a backward time step in those parts is not reported. In a configuration with analysis, the analysis still reads the whole file and checks it within the [check scope](inputs.md#check-scope): by default only the messages this run uses, and every line only with `reader.input_check: full`. BLF sources, raw CAN CSV sources and ASC files [read record by record](#export-layouts) are still read in full.

<a id="export-processes"></a>
### Reading ASC with several processes

When [`execution.process_count`](execution.md) is greater than 1 and the ASC files of the source total at least 64 MiB, direct export starts that many extra processes (at most 4) to split the ASC text, which makes the export noticeably faster. The number of processes affects only speed; the exported files are byte-for-byte identical. Each process takes one to two hundred megabytes of additional memory, which is not counted against `execution.memory_budget_bytes`. With `process_count` at 1 (the default) no extra process is started.

<a id="使用dbc周期的完整导出例"></a>
## Complete example using DBC periods

The complete example that exports both a signal CSV and reconstructed CAN frames with DBC periods (downloads, command and row-by-row results) is in [the same section of Signal exports](signal-exports.md#dbc-grid-example).

CAN export uses each message's own DBC period, so `period` contains only `mode: dbc` without a driver: Power gets a 1-second grid and Voltage a 0.5-second grid. The [reconstructed ASC](../examples/dbc-grid/results/grid.asc) has six frames: Power at 0 and 1 seconds; Voltage at 0, 0.5, 1, and 1.5 seconds, with 20, 25, 30, and 35 V. Voltage at 1.5 seconds is interpolated between the frame at 1 second and the last record at 2 seconds. The grid excludes the end, so nothing is written at 2 seconds.

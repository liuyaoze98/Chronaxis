# CAN frame export and resampling

<a id="can报文导出与重采样"></a>

`outputs.can_frames` exports original frames from one CAN source, or reconstructs frames at requested times using explicitly selected continuous fields. See [Outputs](exports.md) for common scopes, publication, and optional device labels.

<a id="完整最小例与网格扩展"></a>
## Complete minimal and grid examples

[export-can-minimal.yaml](../examples/export-can-minimal.yaml) defines the `joint.asc`/`joint.dbc` source, a `voltage` binding, and frame export. `joint.asc` has no date line, so the export writes elapsed seconds: four original frames at 0, 1, 2, and 3 seconds (a session export includes the last record). The voltage integral is **13 V·s**.

[export-can-grid.yaml](../examples/export-can-grid.yaml) adds a 500 ms frame grid. It reconstructs DBC field `Voltage` while retaining other bits from a base frame. Of six target positions, 0, 0.5, 1, 1.5, and 2 seconds produce five frames. The 2.5-second point has no right-hand frame inside the range and is skipped. The integral remains **13 V·s**.

[export-can-all-windows.yaml](../examples/export-can-all-windows.yaml) defines voltage above 5 V as an activity over `[1,2)`, then creates an activity window and another extending 1 second earlier. `can_frames` uses `scope: {windows: all}` to export the two windows separately. Run `chronaxis run FILE.yaml --output OUTPUT_DIRECTORY`. Follow `exports.index_file` in this run’s manifest to its timestamped export index, then inspect window/segment identities.

<a id="原can报文导出"></a>
## Export original CAN frames

With one DBC-configured CAN source, `source` can be omitted. Message IDs and fields must match the actual DBC. The device label is optional; see [Outputs](exports.md).

Start from [dual-grid.yaml](../examples/dual-grid.yaml), find root `outputs`, and add or replace only its `can_frames` child. Keep other output settings and root fields; do not paste a second `outputs` key.

```yaml
outputs:         # Additional result files to publish
  can_frames:    # Export the selected original CAN frames
    format: asc  # Text CAN log; use blf for binary BLF output.
```

<a id="扩展设置"></a>
### Add a reconstructed frame grid

Replace the preceding `can_frames` child with this version. The two fragments are alternatives, not blocks to append together.

```yaml
outputs:                         # Additional result files to publish
  can_frames:                    # Export the selected original CAN frames
    format: asc                  # Output message file format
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
| `source` | String | With multiple CAN sources | The sole CAN source | Source name from `sources[].name`, using `asc_or_blf`, `can_blf`, `can_asc`, or `raw_can_csv`, e.g. `"bus"`. |
| `format` | String | Yes | None | `"asc"` for text CAN logs or `"blf"` for binary BLF. Choose according to the receiving tool. |
| `scope` | String or object | No | `session` | Whole session, `{window: context}`, or `{windows: all}`. Window names come from `windows[].name`; see [Export scope](exports.md#export-scope). |
| `resampling` | Object or `null` | No | `null` | Omitted/`null` retains original frames. An object enables regular reconstructed frames using the rules below. |
| `output_offset` | Time string | No | `"0s"` | Adds a fixed positive or negative shift to all written frame times, without changing analysis time. The source-alignment `sources[].time.offset` is not applied to exports. For example, if undated records count from 0 and the test actually started at 08:00, write `"28800s"`; do not use it to add a timezone to times that already carry a date. |
| `source_time_reference` | String | No | `"auto"`; `"epoch"` for absolute raw CAN tables | What the written times are based on; usually omitted. `"auto"`: when the source carries a date (ASC date line, BLF header, or per-file `start`), write back the original local date and time, otherwise write elapsed seconds. `"relative"`: drop the date and write elapsed seconds only; BLF output still needs `capture_date`. `"epoch"`: write the recorded clock as date and time; the source must carry a date, or its times must already be calendar times (absolute raw CAN tables, or ASC line times counted in seconds since 1970). Use it to write a source whose files differ in whether they carry a date. |
| `capture_date` | String or `null` | For BLF output from a source without dates | `null` | Local capture date used when writing a source that has no date, as `"YYYY-MM-DD"`, e.g. `"2026-10-23"`, from experiment records. Elapsed seconds count from that day's midnight. Not allowed when the source already carries a date. |
| `timezone` | String or `null` | No | `null` | Fixed timezone of the date and time written into the output file, e.g. `+08:00` or `UTC`. If the source declared an absolute `time.timezone`, original times are converted to this zone; together with `capture_date` it is only recorded in the manifest. Not allowed when the source declares no timezone; omit it when the zones are the same. |

Without resampling, export retains original frames in range, including IDs absent from the DBC and distinct frames at the same time. The public execution path writes `frames.asc` or `frames.blf` and an export `manifest.json`; it does not add a `frames.jsonl` original-frame copy.

With resampling, only messages listed in `messages` and fields listed in their `continuous` arrays are recomputed. Here `Voltage` is a **DBC field name**, not the analysis alias `voltage`.

These fields are relative to `outputs.can_frames.resampling`:

| Field | Type | Required | Default | Choices and effect |
|---|---|---|---|---|
| `period` | Positive duration string or mapping | Yes | None | Fixed spacing, e.g. `500ms`, or `{mode: dbc}` for each target message's own DBC period. No `driver` is accepted. It can differ from the signal export period. |
| `start` | Time string | No | `"0s"` | Shared reference origin for the CAN grids. Alignment works like the signal grid but is configured separately. |
| `max_gap` | Duration string | Yes | None | Positive maximum actual gap between frames used to interpolate the selected continuous fields. Choose according to acceptable missing-data duration. |
| `messages` | Object list | Yes | None | Up to 4096 message rules, each identifying a message and fields that may change. Message identities must be distinct. An empty list is allowed only with `unknown_policy: nearest`. |
| `unknown_policy` | String | No | `"passthrough"` | `"passthrough"` preserves unlisted messages unchanged at original times. `"nearest"` selects the nearest entire original frame at each grid point without interpolating its fields. |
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

Integer DBC fields use `nearest_even-v1`: an exact half-step rounds to the even integer, so 2.5 becomes 2 and 3.5 becomes 4. Out-of-range raw codes are rejected, not clipped. Checksums are retained, not recalculated, so **reconstructed frames are not guaranteed safe to replay to a physical device**. The manifest records observed/estimated counts and reasons for skipped frames.

If one automatic rule matches two actual frame types, it asks you to specify the relevant type option. It does not turn a standard frame into an extended frame, or classic CAN into FD because the DBC says FD. Message names come from the loaded DBC; do not supply `message`.

<a id="export-time"></a>
## Date and time of exported frames

Exports write the **original record time**, not analysis time. There are two cases, depending on whether the source carries a date:

- The source carries a date: the ASC `date` or `Begin Triggerblock` line, the BLF file header, or a per-file [start](inputs.md#file-start). The export writes back the original local date and time.
- The source has no date, for example an ASC without a `date` line. The export writes elapsed seconds; with several files, each file's per-file offset is added.

For example, if the original ASC date line is `date Fri Oct 23 02:05:40.123 pm 2026` and the first frame is at 0.5 seconds:

| Read → export | Written result |
|---|---|
| ASC → ASC | The date line stays `date Fri Oct 23 02:05:40.123 pm 2026`; the first line still starts at 0.5 seconds |
| ASC → BLF | The BLF header is 2026-10-23 14:05:40.623, the local time of the first frame |
| BLF → ASC | The date line is taken from the BLF header; line times are seconds from the header |
| BLF → BLF | The header date and time are unchanged |

`sources[].time.offset` only aligns sources for analysis and is not applied to exports: even with `offset: 5s` on the source, the example above still exports 0.5 seconds. To shift written times as a whole, use `output_offset`. ASC date lines and BLF headers are both local times without a timezone, so converting between them needs no timezone. Write `timezone` only to convert into another zone, and only when the source declares an absolute `time.timezone`.

### ASC output format

ASC is written according to Vector's *ASC Logging Format Specification* v1.4.6:

```text
date Fri Oct 23 02:05:40.123 pm 2026
base hex  timestamps absolute
no internal events logged
Begin Triggerblock Fri Oct 23 02:05:40.123 pm 2026
0.500000 1 100 Rx d 2 01 05
1.250000 1 100 Rx d 2 03 06
End TriggerBlock
```

- The date line uses English weekday and month names, the 12-hour clock with lowercase am/pm, and three millisecond digits. It takes the date of the file that holds the first exported frame, plus `output_offset`; anything below one millisecond goes into the line times.
- A line time is the written time minus the date line. Exporting one file gives the same line times as the original, and so does exporting only part of it, which makes comparison easy.
- Line times use six decimals when exact to the microsecond, otherwise nine, so no precision is lost. Lines end with CR+LF.
- Internal events, `Start of measurement`, and a `// version` line claiming a CANoe version are not written.
- For a source without dates only the `base` and internal-events lines are written, with no date line or trigger block, because the specification requires a date on a trigger block.

### BLF header time

The BLF header holds the original local date and time, the same convention as the ASC date line. The writer accepts float seconds only, so precision around 2026 is about 0.25 µs; reading BLF also goes through float seconds. The writer does not support dates before 1990.

### Export data without dates as BLF

A BLF header needs a date. If the experiment is known to have started at 08:00 on 2026-10-23 and original timestamps start at zero, use the following fragment. In [dual-grid.yaml](../examples/dual-grid.yaml), replace only the existing `outputs.can_frames` child and retain other settings.

```yaml
outputs:                        # Additional result files to publish
  can_frames:                   # Export the selected original CAN frames
    format: blf                 # Output message file format
    capture_date: '2026-10-23'  # Local capture date for a source without dates; elapsed seconds start at its midnight
    output_offset: 28800s       # Fixed shift of written times; moves zero to 08:00 that day
```

The written BLF header is 2026-10-23 08:00:00 local time. Use your actual capture date. You may add `timezone: +08:00`; it is only recorded in the export manifest and does not change written times.

If original times are already a time of day such as 14:05:40, do not add another 14 hours; add the known start time only when timestamps start at zero at experiment start. `capture_date` is not allowed when the source carries a date. If a BLF header is invalid (the reader gives times near 1970), write a per-file `start` for that file. Type and combination checks are documented in [FrameExportSpec](../reference/chronaxis.results.frame_exports.md#api-FrameExportSpec) (Chinese implementation reference).

### Several files and write order

Files without dates are joined by per-file offsets: in `paths: [{path: part1.asc, offset: 0s}, {path: part2.asc, offset: 100s}]`, both files count from zero and are written as 0, 1, 100, and 101 seconds. Files with dates are each written by their own date.

If written times would go backwards, the export fails and no file is published; exports never reorder original records. One example is relative time joining two files by offsets while the later file has an earlier date. Mixing dated and undated files in one source also fails: write a `start` for the undated files; if their line times are already calendar times (seconds since 1970), you can instead set `source_time_reference: epoch` to write everything on the recorded clock.

### Session exports include the last record

With scope `session`, original frames are exported up to and including the last record; the frame of `joint.asc` at 3 seconds above is written. When an explicit `dataset.domain` ends no later than the last record, the range still includes its start and excludes its end. Window exports and resampling grids keep their ranges.

### Common errors

| Error | Cause | What to do |
|---|---|---|
| Source already carries a date … `capture_date` not allowed | The ASC has a date line, the BLF has a header, or a `start` was written; adding a date would count it twice | Remove `capture_date`; use `output_offset` for a shift |
| BLF header already carries a date … `capture_date` not allowed | Same as above, detected when checking the configuration | Same; for an invalid header write a per-file `start` |
| Source declares no timezone; cannot convert | The export sets `timezone` but the source has no absolute timezone | Add `time_type: absolute` and `timezone` to the source `time`, or remove the export `timezone` |
| Some files have dates and others do not | Files in one source differ | Write `start` for the undated files; if their line times are already calendar times, set `source_time_reference: epoch` |
| Written time goes backwards | Per-file offsets, `start`, or file dates contradict the read order | Check each file's offset and date; use `start` where needed |

<a id="使用dbc周期的完整导出例"></a>
## Complete example using DBC periods

The complete example that exports both a signal CSV and reconstructed CAN frames with DBC periods (downloads, command and row-by-row results) is in [the same section of Signal exports](signal-exports.md#dbc-grid-example).

CAN export uses each message's own DBC period, so `period` contains only `mode: dbc` without a driver: Power gets a 1-second grid and Voltage a 0.5-second grid. The [reconstructed ASC](../examples/dbc-grid/results/frames.asc) has five frames: Power at 0 and 1 seconds; Voltage at 0, 0.5, and 1 seconds, with 20, 25, and 30 V. Voltage at 1.5 seconds needs the excluded 2-second endpoint, so that point is skipped.

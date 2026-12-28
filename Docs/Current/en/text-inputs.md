<a id="读取asc和原始can报文csv"></a>

# Read ASC and raw CAN CSV

Distinguish two CSV inputs. `signal_csv` already contains physical columns such as time, voltage, and current. A `raw_can_csv` row still contains a message ID and hexadecimal bytes, which need DBC decoding. Equal filename extensions do not imply equal contents.

ASC, BLF and MF4 continuations support `execution.process_count` and an independent `file_merge` choice: sorting by recorded time (`merge_by_time`, default), reading in order (`strict_validation`), or moving each later file after the previous one (`move_to_follow`). See [continuous-file multiprocessing](continuous-files.md) for complete examples and cross-file state. Raw CAN CSV supports neither multiprocess reading nor `file_merge`.

A **DBC** defines CAN message fields: for example, the first byte of ID `0x100` may represent Voltage with scale 1 and unit V. It does not supply acquisition timestamps. It can define message periods used for defaults such as validity, but does not establish measurement points or current direction. ASC is a text message log; BLF and [MF4](mdf-files.md#mdf-frames) are binary logs. All reader paths feed decoded signals into the same analysis engine.

Sources below are items in the root `sources` list; `signals` refers to their decoded fields. Raw CSV reads mapped columns, while ASC reads message lines. Both produce signal updates with a common time representation.

<a id="完整最小例与列映射扩展"></a>
## Complete minimal examples and column mapping

Download [input-asc-minimal.yaml](../examples/input-asc-minimal.yaml), [joint.asc](../examples/data/joint.asc), and [joint.dbc](../examples/data/joint.dbc), keeping the relative `data` layout. From the examples directory:

```powershell
chronaxis run input-asc-minimal.yaml --output asc-minimal-result
```

This binds only Voltage and integrates it. The DBC applies `2 × raw + 1`: bytes 1, 3, 1 become 3, 7, 3 V, each lasting 1 second, giving 13 V·s. Do not repeat the DBC scaling in `signals`.

[input-raw-csv-minimal.yaml](../examples/input-raw-csv-minimal.yaml) reads [raw-can-example.csv](../examples/data/raw-can-example.csv) using the same DBC and signal definition, also producing 13 V·s. Explicit `id_base: 16` reads text `100` as hexadecimal, matching decimal DBC ID 256. Payload text such as `01 05` is bytes, not a voltage value.

[input-raw-csv-mapping.yaml](../examples/input-raw-csv-mapping.yaml) changes direction from a fixed true value to the `direction` column. Its `value_map` maps Rx→true and Tx→false. `strip: true` removes the leading/trailing spaces in the first row's ` Rx ` before matching. All rows are Rx here, so the voltage integral remains 13 V·s. Unlisted text produces a mapping error rather than becoming transmit or receive automatically.

```powershell
chronaxis run input-raw-csv-minimal.yaml --output raw-csv-result
chronaxis run input-raw-csv-mapping.yaml --output raw-mapping-result
```

All three annotated files contain complete source, signal, and calculation declarations. Analysis output directories can be reused; filenames receive a timestamp suffix. The excerpts below adapt real input formats and do not replace those complete examples.

<a id="完整来源字段"></a>
## Complete source fields

Paths are relative to `sources[]`; for example, `reader.decode_policy` is `sources[].reader.decode_policy`. These fields apply to `can_asc` or `raw_can_csv` source items.

| Field | Type and requirement | Default | Meaning and basis |
|---|---|---|---|
| `name` | Optional string | `source_1`, etc. | Unique source name, such as `bus`, referenced by `signals.source`. |
| `source_type` | Required for raw CSV; optional for ASC | `asc_or_blf` | `can_asc` selects ASC; `raw_can_csv` selects raw-message CSV. Choose from contents, not only extension. ASC usually omits it. |
| `path` | Path string/list; exactly one of path/paths | None | File, directory, wildcard, or explicit list using the same selection rules as paths. Relative to the declaring file. |
| `paths` | Path string/list; exactly one of path/paths | None | Expands to 1–4096 continuous files. Explicit lists preserve acquisition order; directories/wildcards use natural order. |
| `dbc_by_channel` | Object, required when decoding signals | None | When written, exactly one channel and DBC per source, such as `{"1":"sample.dbc"}`. Keys are positive decimal strings starting at 1, without leading zeros. Paths are relative to the configuration. It may be omitted when only exporting original frames; a raw CAN CSV without it must map the channel in `layout` (`channel` as a column or `fixed`), otherwise an error is reported. |
| `time` | Optional for ASC; CSV must specify unit | Relative; ASC unit s | Time interpretation and synchronization from acquisition settings, headers, and synchronization evidence. |
| `time.time_type` | Optional string | `relative` | Relative common-origin time or `absolute` calendar time. Do not invent absolute time without a reliable date. |
| `time.unit` | Required for CSV; optional for ASC | s for ASC | s/ms/us/ns or ISO8601 date text. ASC must use s. CSV combinations follow the time-format table below. |
| `time.clock` | Optional for relative; absent for absolute | Source-specific name | An established relative origin, such as `test_start`. Naming does not synchronize devices. |
| `time.offset` | Optional duration string | `"0s"` | Source-wide signed correction from calibration. Original 5 s plus -2s becomes common 3 s. |
| `time.timezone` | String, required for ASC absolute or date text needing a timezone | None | Fixed timezone such as UTC or +08:00. ASC date lines are local times without a timezone, so absolute reading needs the timezone of the recording device. Omit for relative and numeric time. Use equipment/location settings; it cannot supply a missing date. |
| `offsets` | Optional duration-string array | `"0s"` per file | Per-file corrections, with one item per expanded path. Add to source `time.offset`, based on known acquisition origins. |
| `reader` | Required object for raw CSV; optional for ASC | ASC defaults below | ASC dialect or CSV columns/time format. Match the actual exporter; do not copy another layout blindly. |
| `reader.decode_policy` | Optional string | `strict` | strict, partial, or legacy DBC behavior. Usually strict; choose alternatives only for a specific requirement. See [decoding policy](inputs.md#decode-policy) for exact failure and missing-value behavior. |
| `metadata` | Optional object | `{}` | Source notes, such as recorder model. Does not change decoding. |

Explicit files retain order; matched files use natural order. Default sources may mix ASC, BLF and MF4; explicit can_asc selects only ASC. Time regression does not automatically become the next day. If a second file restarts at zero and is known to begin at session second 100, explicitly set its offset to 100s. Run independent experiments separately.

<a id="asc常见格式直接读取"></a>
## ASC: read common formats directly

This excerpt replaces the root `sources` list of a complete analysis. Supply actual `sample.asc` and `sample.dbc`; do not insert a second `sources` parent inside an existing item.

```yaml
sources:               # Input sources used by this analysis
  - path: sample.asc   # Input file path, relative to the configuration
    dbc_by_channel:    # DBC files indexed by user-facing CAN channel
      '1': sample.dbc  # DBC for channel 1; channel keys are strings
```

Fields below are inside `sources[].reader`.

| ASC field | Type and requirement | Default | Meaning and basis |
|---|---|---|---|
| `version` | Optional string | `"auto"` | Layout of CAN FD lines in the ASC file. When left out or set to `"auto"`, the program recognizes the layout from the CAN FD lines in the file; one of the three formats below is applied strictly as written. Usually left out. If the layout is not recognized (see below the table), choose by the actual lines in the log, not by filename. |
| `encoding` | Optional string | `"utf-8-sig"` | utf-8, utf-8-sig, ascii, gbk, cp1252, iso8859-1, or standard aliases. Match the export encoding; no guessing. German dates with `Mär` often need cp1252. |
| `trigger_block_time` | Optional string | `"auto"` | How line times are read when one file has several `Begin Triggerblock` lines. `"auto"` checks each block against its start time and takes the closer reading; `"measurement"` forces time since measurement start; `"block"` forces a restart at each block. See [Trigger blocks](#asc-trigger-blocks); usually omitted. |

| `reader.version` | Supported layout |
|---|---|
| `auto` (default) | No layout chosen. Before reading, the program looks at the CAN FD lines in the file: with the direction (`Rx` or `Tx`) before the ID it reads the file as `vector-asc-v1`, with the direction after the ID as `sclicer-asc-v1`; a file without CAN FD lines is read as `vector-asc-v1`. |
| `vector-asc-v1` | Classic: `0.1 1 123 Rx d 1 FF`, optionally followed by the standard statistics suffix described below; FD: `0.1 CANFD 1 Rx 123 1 0 1 1 FF`. |
| `vector-asc-statistics-v1` | Explicit statistics-format selection remains available and applies the same classic-frame and suffix checks as the default. A suffix alone does not require this setting. |
| `sclicer-asc-v1` | FD: `0.1 CANFD 1 123 Rx 1 0 d 1 1 FF`; classic frames can also appear. |

ASC time unit defaults to s and, if explicit, must be s. Encoding defaults to utf-8-sig; UTF-16/32 are unsupported.

The layout is recognized once, before the file is read, and then applies to the whole file. The program first reads about the first 1 MiB of the file; if there is no CAN FD line there and the file is larger, it reads a short piece (256 KiB) at 1/4, 1/2 and 3/4 of the file and at its end, and decides by the first CAN FD line it finds. `chronaxis inspect` and `can convert`, `can compare` and `can decode` given files directly recognize the layout in the same way, without a config file. Two limits:

- Once the layout is decided, a line that does not match it fails; the reader does not switch to the other layout partway, so one file cannot mix the two layouts.
- CAN FD lines that appear only here and there outside those pieces are not found. The file is then read as `vector-asc-v1`, and a line in the `sclicer-asc-v1` layout is reported as `The ASC direction must be Rx or Tx. This CAN FD line has the ID before the direction, which is the sclicer-asc-v1 layout: …`. When you see this message, write `reader: {version: sclicer-asc-v1}` for the source in a config file.

ASC channel 1 is configuration channel 1. ID suffix `x` marks extended frames; ID magnitude alone cannot decide. FD DLC differs from byte count: DLC 10 means 16 bytes, 15 means 64. A zero-byte FD data frame is not automatically a remote frame. Direction is `Rx` or `Tx` by the specification; some converters write lowercase `rx`/`tx` or all capitals. Case does not change the meaning, so such lines are read directly, and exports always write `Rx`/`Tx`.

A classic data frame normally has DLC 0–8, equal to its byte count. By the CAN specification a classic data frame may also use DLC 9–15 (hexadecimal 9–F), which still means 8 bytes. Exactly eight data bytes must follow; otherwise the line fails with `The ASC payload does not match the stated length`, and a DLC above 15 fails as out of range. The original DLC code is kept, matching what reading the same frame from BLF gives, and raw-frame export to ASC writes the same code. For example, ASC files exported with CANoe/CANalyzer from some BLF logs contain lines such as `0.000401 1  D4  Rx   d E D6 B4 70 80 01 80 60 00`; they are read directly. Classic remote frames still accept only DLC 0–8.

A classic frame may have a suffix such as `Length = 238000 BitCount = 123 ID = 440`. All three fields must be present in that order with nonnegative decimal values. The trailing ID must equal the main message ID: hexadecimal `1B8`, for example, matches decimal `440`. The suffix is recognized during the same read; missing fields, wrong order and inconsistent IDs still fail.

ASC also accepts the following records:

| Record | Handling and limits |
|---|---|
| Classic remote frame, such as `0.5 1 100 Rx r` or `0.5 1 100 Rx r 8` | DLC may be omitted, meaning unknown rather than zero. ASC export keeps it omitted; BLF export fails because the actual DLC is unavailable and must not be invented as zero. Raw CAN CSV still requires an explicit DLC for remote frames. |
| `CAN 1 Status:chip status error active` status event | Supported states are `error active`, `error passive`, `warning level`, `busoff` and `bus off`, optionally followed by complete counters such as `- TxErr: 8 RxErr: 0`. The timestamp advances the file clock before the status is skipped; no signal sample is generated. |
| Classic `ErrorFrame` | Accepts a bare error frame, an eight-bit binary diagnostic such as `ECC: 10100010`, or the complete ordered suffix `Flags = … CodeExt = … Code = … ID = … DLC = … Position = … Length = …`. Values in the latter use decimal or `0x` hexadecimal notation. |
| CAN FD `ErrorFrame` | The standard Vector readers (default and vector-asc-statistics-v1) support bare error frames and the Vector diagnostic layout containing error text, flags/code/codeExt, an Arb./Data. phase, position, diagnostic ID, BRS/ESI, DLC, partial payload and all seven timing fields. Diagnostic DLC need not match the partial payload length; extFlags identifies the actual frame type. The Sclicer FD reader still accepts only its specified data-frame layout. |

Error frames remain error frames: diagnostic IDs, DLCs and possibly damaged data are not decoded as normal messages. Unknown events, incomplete diagnostics and malformed data rows still fail with the file and physical line number.

<a id="asc-time"></a>
### How ASC dates and times are read

Times are read according to Vector's *ASC Logging Format Specification* v1.4.6. A typical header is:

```text
date Fri Oct 23 02:05:40.123 pm 2026
base hex  timestamps absolute
internal events logged
Begin Triggerblock Fri Oct 23 02:05:40.123 pm 2026
0.000000 Start of measurement
0.500000 1 100 Rx d 2 01 05
```

Three meanings of absolute/relative time must be distinguished:

| Location | Meaning |
|---|---|
| ASC header `timestamps absolute` | Each line is the time since measurement start; 0.5 means 0.5 seconds after the start. |
| ASC header `timestamps relative` | Each line is the time since the preceding record; the reader accumulates increments exactly. |
| Configuration `time.time_type="absolute"` | Analysis time is converted to UTC using the date line and the declared `time.timezone`. |

`date` and `Begin Triggerblock` lines hold a local date and time without a timezone, as `<weekday> <month> <day> <h:m:s> [am|pm] <year>`. The English version of the specification uses the 12-hour clock with am/pm, such as `02:05:40.123 pm`; the German version uses the 24-hour clock and German weekday and month names, such as `date Fre Okt 23 14:05:40.123 2026`. A line time added to the date is the record time of that frame: the first frame above is 2026-10-23 14:05:40.623. Frame exports write this time back; see [Date and time of exported frames](can-exports.md#export-time).

<a id="asc-trigger-blocks"></a>
#### Several trigger blocks

The specification defines `timestamps absolute` as seconds since measurement start, so line times in later trigger blocks normally keep growing; some tools, however, restart at zero in each block. The reader uses the start time written on each `Begin Triggerblock` line as a check and takes the reading under which the first record of the block is closer to the block start:

| Block 2 starts 10 s after measurement start; its first line says | Since measurement start | Restart per block | Reader uses |
|---|---|---|---|
| 10.5 | 10.5 s after start, right at the block start | 20.5 s after start | Since measurement start |
| 0.5 | 0.5 s after start, 9.5 s before the block start | 10.5 s after start | Restart per block |

When both are equally close, the specification wins. The first block is checked the same way: in ASC written by python-can, the `date` line is the file creation time and the trigger block is the first frame with line times from zero, so the trigger block date is used; when recording starts some time after measurement start, line times already include that time and the `date` line is used. If you know how a file was written, force the reading with `reader.trigger_block_time`.

#### Continuous files

Each file starts from its own `date` line. With `time_type: absolute`, files join automatically by date. With relative time and no per-file `offset` or `start`, the run reads each file up to its first timed line to see whether the volumes restart timing at their own dates or continue from the measurement start. When the first record is closer to the volume's own date, a per-file offset of that date minus the first volume's date is added automatically (for example, CS_3.asc dated 392 s after the first volume gets 392 s, the same as writing `{path: CS_3.asc, offset: 392s}`); when it is closer to the first volume's date, no offset is added, so nothing is shifted twice. Added offsets are listed in `file_merge_notes` in the run manifest. Any per-file `offset` or `start` you write is used exactly as written. Files whose dates stop at whole seconds may start up to one second before the previous file ends; the default `file_merge: merge_by_time` sorts by time, so this does not stop the run, but the frames of the two volumes alternate at the boundary. To join the volumes end to start write `file_merge: move_to_follow`; when you know the files do not overlap and want to skip the merge spool, write `file_merge: strict_validation`; or give the exact start with a [per-file start](inputs.md#file-start). The specification's split comment `// 60.0000 previous log file: part1.asc` is recognized as a comment and not used for timing.

#### Forms read directly

| Form | Handling |
|---|---|
| English 12-hour or 24-hour clock; am/pm in any case; no milliseconds or up to nine decimals; days without a leading zero such as `Mar 7` | Read by date |
| German weekday and month names, March as `Mär` or `Mrz`; `Start der Messung` for measurement start | Read by date |
| Missing weekday, such as `date Oct 23 02:05:40.123 pm 2026`; weekday not matching the date | The date wins |
| `date` after `base`; `End Triggerblock` without a begin line; tab separators; mixed CRLF and LF | Read normally |
| No `date` line | Relative reading works; absolute reading and BLF or MF4 export need a [per-file start](inputs.md#file-start) |
| Unknown month, impossible time or date, second 60 | Error; nothing is guessed |

Conversion tools sometimes write the conversion time into the `date` line while line times are seconds of the day, so the sum is many hours off. This cannot be detected from the file contents; give the real start with a per-file `start`.

Without a reliable acquisition date, use relative analysis time. Do not substitute today's computer date for the log date.

<a id="原始csv明确每一列代表什么"></a>
## Raw CSV: declare each column's meaning

This partial root `sources` section needs your actual input and DBC plus the rest of the analysis:

```yaml
sources:                      # Input sources used by this analysis
  - path: sample.csv          # Input file path, relative to the configuration
    source_type: raw_can_csv  # Input adapter; CSV or memory must be declared explicitly
    dbc_by_channel:           # DBC files indexed by user-facing CAN channel
      '1': sample.dbc         # DBC for channel 1; channel keys are strings
    time:                     # Input timestamp interpretation
      unit: s                 # Unit of the input timestamp values
    reader:                   # Input-format parsing options
      time_format: numeric    # Format used to parse timestamp text
      id_base: 16             # Unprefixed ID text is hexadecimal
      layout:                 # Columns and fixed values in the raw message table
        fields:               # Column names used to read each raw message field
          timestamp: time     # Original CSV time header
          frame_id: id        # Original CSV ID header
          data: data          # Payload bytes, not decoded values
```

<a id="reader时间id和数据字节怎样读取"></a>
### reader: time, ID, and payload parsing

Fields are inside `sources[].reader`; `layout` is another nested object. Do not place layout encoding/delimiter directly in this reader object. A payload such as `01 FF` contains two bytes; the message ID is separate.

| Field | Type and requirement | Default | Meaning and basis |
|---|---|---|---|
| `time_format` | Required string | None | `numeric`, `clock`, `clock-ms-us-v1`, or `iso8601`, selected using the actual time text below. |
| `layout` | Required object | None | CSV encoding, delimiter, headers, and field mappings from actual export definitions. |
| `id_base` | String `auto` or integer 10/16; optional | `auto` | Auto recognizes 0x hexadecimal, 0b binary, otherwise decimal. Explicit 16 is needed for unprefixed hexadecimal. Fixed integer values are not reparsed by textual base. Text 100 means 100 by default, 256 with base 16. |
| `length_base` | Optional integer | 10 | Base 10 or 16 for length/DLC text. Independent of ID base; base 16 can read text such as 0x08. |
| `channel_origin` | Optional integer | 0 | Original CSV channels start at 0 or 1. Convert internally to zero-based numbering while configuration remains 1-based. Origin 1 maps raw 1 to public 1; origin 0 maps raw 0 to public 1. |
| `payload_style` | Optional string | `"spaced"` | `spaced`: whitespace-separated bytes such as `01 FF`; `contiguous`: an even number of adjacent hexadecimal digits such as `01FF`. |
| `rollover_min_drop` | Optional duration string | Backwards time rejected | Only clock/clock-ms-us-v1: a positive threshold below 86400 s for recognizing a next-day rollover. A backwards drop at least this large advances the date. Twelve hours is `"43200s"`, not 12h. Use only for known continuous time-of-day logs, never to conceal ordinary disorder. |

| `time_format` | Input example | Time settings and interpretation |
|---|---|---|
| `numeric` | `1500` | Explicit s/ms/us/ns; with ms this is 1.5 seconds. No unit inference from digit count. |
| `clock` | `14:05:40.1512` | Relative, unit s. Time since midnight; fractional part is 0.1512 seconds. |
| `clock-ms-us-v1` | `14:05:40.151.2` | Relative, unit s. Final groups are 151 ms and 2 µs: 0.151002 seconds. |
| `iso8601` | `2026-10-23T14:05:40+08:00` | Absolute, unit ISO8601. Text already supplies UTC+08:00; text without a timezone needs `time.timezone`, such as +08:00. |

For a continuous log moving from `23:59:59` to `00:00:01`, the clock drops nearly 24 hours. Explicit `rollover_min_drop: "43200s"` interprets a drop of at least 12 hours as next day, giving a 2-second interval. Without it, this is a regression error. A 1-second regression still fails with this setting.

<a id="最小列映射"></a>
### Minimal column mapping

Common tables need only time, ID, and payload mappings; each column need not be wrapped in `column`:

```yaml
sources:                      # Input sources used by this analysis
  - source_type: raw_can_csv  # Input adapter; CSV or memory must be declared explicitly
    path: data/raw.csv        # Input file path, relative to the configuration
    dbc_by_channel:           # DBC files indexed by user-facing CAN channel
      '1': network.dbc        # DBC for channel 1; channel keys are strings
    time:                     # Input timestamp interpretation
      unit: s                 # Unit of the input timestamp values
    reader:                   # Input-format parsing options
      time_format: numeric    # Format used to parse timestamp text
      layout:                 # Columns and fixed values in the raw message table
        fields:               # Column names used to read each raw message field
          timestamp: time     # Column containing the original timestamp
          frame_id: id        # CAN message identifier; decimal or prefixed hexadecimal/binary
          data: data          # Column containing payload bytes
```

`timestamp: time` equals `timestamp: {column: time}`. Integer shorthand such as `timestamp: 1` selects the first column. Constants require `{fixed: VALUE}`. The unique DBC channel is supplied automatically; frames default to `frame_kind: data`, with length from actual bytes. Omitted direction remains unknown, allowing ordinary numeric analysis; complete raw-frame export needs actual direction. Standard/extended and CAN/FD flags may be omitted only when bindings and DBC identify them uniquely. Explicit lengths, kinds, and flags are strictly checked rather than replaced by defaults.

<a id="layout表头编码和分隔符"></a>
### layout: headers, encoding, and delimiter

Raw CSV uses `sources[].reader.layout.encoding` and `.delimiter`; decoded `signal_csv` places them directly in `reader`. These are different layouts.

| Field | Type and requirement | Default | Meaning and basis |
|---|---|---|---|
| `fields` | Required object | None | Map each frame attribute to a column or fixed value, using the field table below. |
| `encoding` | Optional string | `"utf-8-sig"` | utf-8, utf-8-sig, ascii, gbk, cp1252, iso8859-1, or standard aliases. Use actual export encoding; no auto detection. |
| `delimiter` | Optional string | `","` | One character, such as comma or double-quoted `"\t"`. Newline, double quote, and NUL are forbidden. |
| `has_header` | Optional Boolean | true | True: first unskipped record supplies column names. False: use integer column numbers, not names. |
| `skip_rows` | Optional integer | 0 | Skip 0–100000 CSV records before the header/data. Two leading explanatory records require 2; the reader does not search for a header. |
| `layout_version` | Optional string | `"raw-can-csv-layout-v1"` | The only current layout-structure version. Use that value or omit. |

Standard CSV double quotes are handled by the reader. This version provides no configurable `quotechar` or quoting options.

<a id="fields每个报文字段代表什么"></a>
### fields: frame attributes

The full path is `sources[].reader.layout.fields.<ATTRIBUTE>`. In `frame_id: id`, `frame_id` is the program attribute and `id` is the original CSV header; do not rename the original ID column to `name`.

Types below are obtained after parsing cell text. Select a column directly or use a `column`/`fixed` object. Common direction text Rx/Tx and `接收`/`发送` is recognized directly; use `value_map` for other codes.

| Field | Parsed type and requirement | Meaning and basis |
|---|---|---|
| `timestamp` | Required string/integer | Time column or a reliably constant timestamp, interpreted by time_format and time.unit. |
| `frame_id` | Required string/integer | CAN ID from a column or confirmed constant. Text uses id_base. Standard range 0–2047; extended 0–536870911. Check against DBC. |
| `channel` | String/integer; optional for a unique DBC channel | Original channel, parsed as decimal then reduced by channel_origin; result must be nonnegative. Fixed is valid only for a confirmed single channel. |
| `is_rx` | Boolean; optional for ordinary analysis | True receive, false transmit. Rx/Tx and `接收`/`发送` are recognized; special encodings use value_map. Omission remains unknown, not invented Rx. Complete raw export requests missing direction. |
| `is_extended` | Optional Boolean | False standard, true extended. Use a real column when present; otherwise infer uniquely from binding/DBC or require clarification. An ID below 2048 does not prove standard type. |
| `is_fd` | Optional Boolean | True CAN FD, false classic CAN. Original flags take precedence; omitted type needs unambiguous binding/DBC evidence. It affects payload limits and DLC interpretation. Do not infer from payload length or signal name. |
| `frame_kind` | Optional string; default `data` | `data` carries data, `remote` requests transmission, `error` is an error frame. Map actual kind codes, or use a fixed value only when confirmed constant. Length rules follow below. |
| `data` | Required string | Actual byte text such as `"01 FF"` or `"01FF"`, parsed using payload_style. Empty payload is an empty string, not a decoded physical value. |
| `payload_length` | String/integer; data frames may omit | Actual byte count: classic 0–8, FD at most 64. If declared, it must equal the payload's actual byte count. |
| `dlc_code` | String/integer; data frames may omit, remote requires it | Data length code. Classic data frames 0–15, where 9–15 also mean 8 bytes by the CAN specification; classic remote frames 0–8; FD 0–15, where 9–15 represent 12, 16, 20, 24, 32, 48, 64 bytes. Use actual DLC, not byte count. |
| `bitrate_switch` | Optional Boolean; default false | FD data-phase bitrate switching: true switches, false does not. Classic CAN requires false. Map actual BRS flags rather than invent them. |
| `error_state_indicator` | Optional Boolean; default false | FD transmitting node's ESI: true error-passive, false error-active. Classic CAN requires false. This does not indicate whether analysis failed. |

Omitting type columns works only where analysis bindings and DBC uniquely identify the type. A DBC marked FD may accompany actual classic CAN, so neither DBC marking nor a short payload alone establishes it. Provide binding `is_fd`, or a truthful original column/constant. Standalone raw-frame reading without DBC still needs type information. Exported unbound messages also require reliable type information. ASC/BLF use their actual embedded flags.

Configuration ID syntax does not change file ID syntax: unprefixed ASC IDs may be hexadecimal; CSV follows `id_base`.

Data-frame DLC must correspond to the byte count: a classic DLC of 0–8 equals the byte count, 9–15 requires exactly eight bytes and the original code is kept, and FD follows the mapping above. Remote frames must be classic CAN with empty data and an explicit requested DLC; an explicit payload_length must be zero because no bytes are present. Error frames require empty data and omitted/zero DLC. Zero bytes alone do not make a remote frame.

<a id="每个字段怎样取值columnfixedvalue_mapstrip"></a>
### Value selection: column, fixed, value_map, and strip

These belong inside an individual mapping object, such as `sources[].reader.layout.fields.is_rx.value_map`, not directly under layout or fields. Expand shorthand only when extra settings are needed.

| Field | Type and requirement | Default | Meaning and basis |
|---|---|---|---|
| `column` | String/integer; exactly one of column/fixed | None | Header text, such as `"方向"`, or integer column 1–4096. Integer 1 selects the first column; string `"1"` selects a column named 1. Header names have at most 256 characters. |
| `fixed` | String/integer/Boolean; exactly one of column/fixed | None | A confirmed constant for every record, such as `{"fixed":true}` when all frames are received. It must not conceal an unknown flag. Zero, false, and empty text are actual values. |
| `value_map` | Optional object/null | null: no mapping | 1–256 text-to-value entries, such as `{"Rx":true,"Tx":false}`. Unlisted text is an error. Target types must match the frame attribute. |
| `strip` | Optional Boolean | true | Strip leading/trailing cell whitespace before mapping. False preserves meaningful edge whitespace. Does not remove spaces between payload bytes. |

Mapping keys/string targets are at most 256 characters; fixed strings at most 16384. Fixed integers range from −2⁶³ to 2⁶⁴−1, with smaller ID/length-specific limits still enforced. Never supply both column and fixed. Mapping can transform fixed `"Rx"` to true, though directly supplying Boolean true is clearer.

Unused CSV columns are not parsed; missing required columns fail. When only required messages matter and `reader.input_check` is the default `auto`, raw CSV looks at the message ID of each row first: if it can be read and is not a message this run uses, the row is skipped. Its time, payload, length and frame type are neither parsed nor checked, and mistakes in them are not reported. A row whose message ID cannot be read still fails. When `dataset.domain` is not written, the first and last row of every block of text that is read (1 MiB) are also checked in full, to establish the earliest and latest source time. With midnight rollover enabled (`rollover_min_drop`), the times of these rows are still read so the date transition is not missed; without `dataset.domain` the rest of each row is checked as before too. Target rows always retain format, time, and length checks. Full raw export, or `reader.input_check: full`, requires all read records to be checked. Errors identify record locations; correct the input before rerunning.

<a id="怎样选信号和查看来源"></a>
## Select signals and inspect source information

Signal `field` requires frame_id and signal; unique DBC channels allow omitted channel and frame type can be inferred as described under [CAN fields](inputs.md#can-field). A signal name alone is insufficient because different messages may reuse it. Source information retained in output depends on requested analysis/export features; unrequested records are not kept merely to explain provenance.

Some DBC messages use a selector to alternate signals in the same bytes—for example, temperature in one frame and voltage in another. This is multiplexing. If the declared temperature is absent in the current frame, the reader produces an invalid update rather than retaining the previous temperature as currently valid.

Other valid records still expire according to `valid_for`; after expiry and before the next valid update, the value is unknown. For signals or raw messages as outputs, configure the [two export types](exports.md). Input format does not determine output format.

[ASCSpec/ASCRead](../reference/chronaxis.sources.asc.md), [CANCSVSpec/CANCSVRead](../reference/chronaxis.sources.raw_csv.md), and [CANTextDecodeRead](../reference/chronaxis.sources.text_can_decode.md) are Chinese implementation references with low-level arguments, returns, and exceptions. Usually `AnalysisRunner` handles the files for you.

<a id="无关报文的时间回退"></a>
## Backwards timestamps in unrelated messages

Default `reader.input_check: auto` checks only the lines of the selected ASC channels/IDs: their form must be correct and their times must remain ordered. Lines of other ordinary data frames are not checked line by line; they are only counted and used to establish earliest/latest observation during the same read. An unrelated Tx frame's microsecond regression does not stop analysis and its time is not modified, and a wrong data byte or length in such a line is not reported. The header, comments, trigger blocks, status lines, error frames, CAN FD frames and lines that cannot be recognized as ordinary data frames are still parsed line by line. `reader.input_check: full` checks every line; full checking or raw export requiring complete order still rejects whole-source regression. Required-message regressions, including across continuous files, always fail; no automatic sorting, clamping, or cleaning occurs.

ASC-header relative timestamps are per-record increments and must accumulate, so such files (and `base dec` files) are still parsed line by line in full. They differ from relative analysis time in `time.time_type`. Calendar transitions use explicit ASC dates/trigger blocks rather than guesses from ordinary regressions. Raw CSV keeps its declared time layout and channel_origin interpretation.

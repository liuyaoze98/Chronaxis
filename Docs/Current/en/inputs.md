<a id="数据来源"></a>

# Data sources

Root-level `sources` is a list describing where records come from and how to interpret their original times. With one source, omit its name and `signals[].source`. BLF, ASC and MF4 are detected by extension. After choosing log paths and DBC, configure [signal bindings](signals.md). [dataset](dataset.md) defines analysis identity and the requested range.

For ASC, BLF and MF4 frame sources, optional `file_merge` decides how the files are joined in time: `merge_by_time` (default) sorts frames by recorded time; `strict_validation` reads files in declared order and stops when time goes back; `move_to_follow` moves each later file after the previous one. It rejects null and is unsupported for CSV, memory and measured signals. Set `execution.process_count` independently. See [continuous-file multiprocessing](continuous-files.md).

A reader opens the source and interprets its records. `source_type` selects the format: CSV physical-value text is parsed into values; CAN bytes are decoded through a DBC. Signals then name, optionally convert, and validate those values. “Original value” therefore depends on the stage: in a signal declaration it has already been parsed/decoded and is not necessarily the file's original text or bytes.

When one source has several ASC, BLF or MF4 frame files, `execution.process_count` lets workers read and decode different files and feed one analysis session in the selected order. CSV, memory, measured-signal and multi-source analyses keep 1; run independent experiments in parallel with [batch execution](batch.md). See [continuous-file multiprocessing](continuous-files.md) for values and supported combinations.

<a id="选择输入格式"></a>
## Choose an input format

| Available data | `source_type` | Other requirements |
|---|---|---|
| BLF, ASC or MF4 logs or a continuous log directory | Omit; extensions select the format, including mixed files. | DBC and required message IDs/signal names. |
| CSV rows containing time and signal columns | `signal_csv` | Time column/unit, signal types and units. |
| Raw CSV with IDs and hexadecimal bytes | `raw_can_csv` | DBC, time format, and time/ID/payload column mapping. |
| MDF or MF4 files with physical quantities recorded by a measurement program (no frames, no DBC needed) | `signal_mdf` | Channel names; see [Reading and writing MDF and MF4 files](mdf-files.md#mdf-signals). |
| Times and values already prepared in Python | `memory` | In-memory records and signal definitions. |

`AnalysisRunner` supports the seven explicit types `can_blf`, `can_asc`, `can_mdf`, `raw_can_csv`, `signal_csv`, `signal_mdf`, and `memory`, plus default `asc_or_blf`, which reads ASC, BLF and MF4 (`.mf4`, `.mdf`) by extension. [`chronaxis inspect`](mdf-files.md#mdf-inspect) shows whether an MF4 file holds frames or physical quantities. `signal_csv` reads decoded physical values; it cannot treat message bytes directly as voltage or current.

<a id="先运行一个完整任务"></a>
### Run a complete task first

Start with the supplied ASC and DBC in the [BLF/ASC quick start](quickstart.md) and check 38 J. Replace its path with your own BLF or log directory without an intermediate CSV conversion.

```powershell
chronaxis run analysis.yaml --output can-result
```

Run from the examples directory with an output directory that can be reused. [CSV](../examples/input-csv-minimal.yaml) and [memory](../examples/input-memory-minimal.yaml) examples serve decoded tables and programmatic records; they are not prerequisites for CAN analysis.

The [offset example](../examples/input-csv-offset.yaml) demonstrates a known 2-second shift: original 0 becomes 2 seconds, while energy remains 38 J. Set common `clock` and `offset` values only from established synchronization evidence; defaults do not synchronize clocks.

The following tables adapt examples to your input. Do not substitute null for omission except where explicitly allowed. Unknown fields or wrong structures are rejected when loading; missing files, mismatched headers, and malformed cells are reported when read.

<a id="来源对象的共同字段"></a>
## Fields common to source objects

Paths below are relative to `sources[]`. Thus `sources[].paths` means the `paths` child of each source list item; dots and `[]` describe nesting, not literal YAML keys. See [configuration](configuration.md) and the format-specific [text input](text-inputs.md) fields.

| Field | Type and requirement | Default | Purpose |
|---|---|---|---|
| `name` | Optional string | `source_1`, `source_2`, etc. | Unique plan name. A signal can omit its source only when there is a unique usable source; otherwise choose explicitly. |
| `source_type` | Optional string | `asc_or_blf` | Detect ASC, BLF and MF4 by extension, including mixed input. `can_asc`, `can_blf` and `can_mdf` restrict the format; frame files ending in `.dat` require `can_mdf`. Measured signals in MDF and MF4 require `signal_mdf`, CSV requires `signal_csv` or `raw_can_csv`; memory requires `memory`. |
| `file_merge` | Optional string | `merge_by_time` | How the files of one ASC, BLF or MF4 frame source are joined in time. `merge_by_time`: all frames are sorted by recorded time, file times are not changed, and required records within each file must be ordered; `strict_validation`: files are read one after another in `paths` order and a file starting before the previous one ends stops the run; `move_to_follow`: each later file moves as a whole so that its first frame comes 1 microsecond after the previous file's last frame. Left out, it works as `merge_by_time` with details: one file, or file times that cannot be compared (an ASC or MF4 file without a date, or mixed formats), are read in order; several sources, inside a batch job, or `reader.decode_scope: all` stop with an error suggesting `strict_validation` or `move_to_follow`. The old values `concatenate`, `time_order` and `auto` stop with an error giving the new name. Rejects null; CSV, memory and signal_mdf do not support this field. Worker count is set independently by `execution.process_count`. Timeline diagrams and the full description are in [Choose the file ordering](continuous-files.md#file-merge). |
| `time` | Optional object; CSV still needs a time unit | Relative; CAN/memory unit s | Groups time type, unit, shared origin, and offset. Source origins are independent by default, not implicitly synchronized. |
| `metadata` | Optional object | `{}` | Source notes, such as acquisition-device model. Keys follow your project conventions and do not execute as extra reader options. |
| `path` | Path string or list; exactly one of `path`/`paths` for file sources | None | File, directory, or wildcard with the same selection rules as `paths`. Prefer consistent `paths`; not used for memory. |
| `paths` | Path string or list; exactly one of `path`/`paths` for file sources | None | File, directory, wildcard, or explicit list that expands to 1–4096 files. Files discovered within each directory or wildcard entry use natural order; explicit list entries preserve order without a later global reorder. The default source (ASC, BLF, MF4), explicit `can_asc`, `can_mdf`, `signal_mdf`, and `raw_can_csv` also accept `{path: FILE, offset: 2s}` entries; all of these except `raw_can_csv` can also carry `start` (see [Per-file start time](#file-start)). `signal_csv` and explicit `can_blf` accept neither per-file offsets nor `start`. How several files are joined in time is set by `file_merge` above; by default they are sorted by recorded time (`merge_by_time`). |

`load_analysis_plan` resolves paths from the declaring configuration file. `AnalysisPlan.from_dict` uses `base_dir`, or the current directory when omitted. Windows paths can be written as they are, but in YAML do not put a path with single `\` characters in double quotes; see [Writing paths](configuration-language.md#windows-paths).

<a id="目录与连续文件"></a>
## Directories and continuous files

This is an editing fragment. Starting with [analysis.yaml](../examples/analysis.yaml), replace its root `sources` list with your log directory and DBC, and set `process_count` inside root `execution`. Keep the dataset, signal and calculation sections. The paths must exist and the DBC must contain the signals referenced by the configuration.

```yaml
sources:                # Input sources used by this analysis
  - paths: data/can     # Directory, relative to this configuration
    dbc_by_channel:     # DBC files indexed by user-facing CAN channel
      '1': network.dbc  # DBC for public channel 1
execution:              # Sibling of sources; control how the analysis runs
  process_count: 4      # Up to four file-reading workers, capped by the number of files
```

Files `part1.asc`, `part2.blf`, and `part10.asc` use at most three reading workers. The main process still consumes them in order 1, 2, 10 and retains signal and event state between files. Use `paths: data/can/*.asc` for ASC only and explicit `data/can/**/*.asc` for subdirectories. Empty directories or unmatched patterns are errors, not silently skipped. Explicit `[part10.asc, part2.asc]` retains that order.

When a wildcard pattern ends in the literal extension `.asc`, `.blf`, `.mf4`, `.mdf`, `.csv`, or `.txt`, extension letters are matched without regard to case. For example, `data/can/*.asc` also finds `part10.ASC`, and `*.bLf` also finds `.BLF` files; the source type still filters the accepted formats. Filename stems, directory names, and other wildcard patterns retain the operating system's matching rules. This does not make the whole path case-insensitive. Subdirectory recursion still requires explicit `**`.

For known per-file offsets, write `paths: [{path: part1.asc, offset: 0s}, {path: part2.asc, offset: 100s}]`. They add to source `time.offset`. These offsets apply to the default source (ASC, BLF, MF4), explicit `can_asc`, `can_mdf`, `signal_mdf`, and `raw_can_csv`; `signal_csv` and explicit `can_blf` support only source-wide `time.offset`. Applicable sources also accept an `offsets` array, but not together with embedded file offsets. Use [batch tasks](batch.md) for independent experiments.

<a id="file-start"></a>
An ASC date line, or a BLF or MF4 file header, records the date and time at which the file starts. If it is wrong, or the file has no date at all, give the correct start time in the file entry with `start`, for example `paths: [{path: CS_2.blf, start: '2026-07-03 15:59:06'}]`. Write `start` as local time without a timezone, `YYYY-MM-DD HH:MM:SS` with up to nine decimals, optionally with `T` between date and time; the timezone belongs in the source `time.timezone`. It replaces the file's own date: exports write original times from it, and `time_type: absolute` converts it to UTC; relative analysis time is unchanged. A BLF-only source with `start` is read as a continuous ASC/BLF source automatically. Typical uses:

- A logger wrote afternoon times on a 12-hour clock without PM, for example the file name says 15:58:53 but the BLF header says 03:59:06.
- A conversion tool wrote the conversion time into the date line while line times are seconds of the day.
- An ASC without a date line must be read as absolute or exported as BLF.

<a id="time的全部字段"></a>
### All time fields

These fields are inside `sources[].time`. Time `unit` is not `signals[].unit`.

| Field | Type and requirement | Default | Values and meaning |
|---|---|---|---|
| `time_type` | Optional string | `relative` | `relative` means elapsed time from a start; `absolute` means dated time or time since 1970-01-01 UTC. Establish from acquisition settings, not number magnitude. |
| `unit` | String, required for CSV; optional for CAN/memory | s for CAN/memory | `s`, `ms`, `us`, `ns`, or date text `ISO8601`. CSV 5000 with ms means 5 s. BLF is fixed to s; ISO8601 requires absolute time. |
| `clock` | String; optional for relative, absent for absolute | Source-specific name | Name an established common relative origin, such as `test_button`. Equal names declare synchronization; they do not shift timestamps. |
| `offset` | Optional duration string | `"0s"` | Add after input-time conversion. May be positive or negative, based on clock calibration. A CSV starting 2 seconds before the common origin uses -2s, taking original 5 s to common 3 s. |
| `timezone` | String; signal_csv/memory also allow null; requirement depends on format | No timezone supplied | Absolute time only. signal_csv/memory allow supported region names or fixed offsets; ASC, BLF, and raw CSV allow only UTC or ±HH:MM. ASC date lines and BLF headers are local times without a timezone, so absolute reading requires the timezone of the recording device; to keep the results of 0.1.0 and earlier for BLF, write UTC. MF4 headers usually record the world time, so it can be omitted there; see [Several files and time](mdf-files.md#mdf-files-time). Raw CSV ISO8601 text without timezone also needs it. Omit for relative and raw CSV numeric time. |

The field is always `sources[].time.timezone`, though accepted values depend on format. ASC/raw CSV reject explicit null. For signal_csv/memory, null means no timezone supplement. A date already containing a timezone uses its own offset. Integer minute-offset notation is not accepted.

<a id="can来源与信号定位"></a>
## CAN sources and signal location

Place the first excerpt in root `sources`, the second in root `signals`. These are partial configurations, requiring your actual `trial.blf`, `network.dbc`, and remaining task declarations. Replace existing lists rather than nesting a second parent key inside an item.

```yaml
sources:                # Input sources used by this analysis
  - path: trial.blf     # Replace with your actual input
    dbc_by_channel:     # DBC files indexed by user-facing CAN channel
      '1': network.dbc  # DBC for channel 1; channel keys are strings
```

```yaml
signals:                   # Signals available to expressions
  - name: voltage          # Name used to identify and reference this object
    field:                 # Locate the original input field
      frame_id: 0x100      # CAN message identifier; decimal or prefixed hexadecimal/binary
      signal: PackVoltage  # Actual case-sensitive DBC name
```

This assumes the DBC supplies a unit and message period. Numeric type, unit, and frame type are inferred; validity defaults to three periods. Add `period` or `valid_for` when the needed period is unavailable. Each source must select exactly one channel and its DBC. A signal's `field.channel` cannot select from a source containing two DBC channels. With multiple sources, use the signal's `source` to select its owner. If the same source and message ID still have multiple standard/extended or CAN/FD candidates, add `is_extended` or `is_fd`.

For two channels, declare two named sources, each with one `dbc_by_channel` entry, and use `signals[].source` to select the corresponding source. For example, `channel_one` can read `trial.blf` with `{'1': 'network1.dbc'}`, while `channel_two` reads the same log with `{'2': 'network2.dbc'}`. Bind each signal to its source name; the channel can be inferred from that source's single mapping. Replace these example filenames and DBC signal identifiers with actual inputs. Multiple sources use the default single process: omit `execution` rather than retaining `process_count: 4`. This establishes ownership, not synchronization; joint analysis also needs a shared time basis justified by the acquisition setup, as described in [time and result quality](concepts.md).

Replace root `sources` and `signals` with this excerpt and retain the remaining task settings. Paths are relative to the configuration file. The example files, message IDs, signal names, and validity periods must be adapted to the actual logs and DBCs; this excerpt is not a complete analysis.

```yaml
sources:                       # Declare one source per channel
  - name: channel_one          # Name referenced by signals.source
    path: trial.blf            # Actual log containing the channels
    dbc_by_channel:            # Exactly one channel and DBC per source
      '1': network1.dbc        # Actual DBC for channel 1
  - name: channel_two          # Separate source for channel 2
    path: trial.blf            # Read the other channel from the same log
    dbc_by_channel:            # Do not combine channels in one source
      '2': network2.dbc        # Actual DBC for channel 2
signals:                       # Bind each signal to its source
  - name: voltage_one          # Analysis name for the first voltage
    source: channel_one        # Channel follows this source's single mapping
    field:                     # Locate the signal in its DBC
      frame_id: 0x100          # Replace with the actual channel 1 message ID
      signal: PackVoltage      # Replace with the actual DBC signal name
    valid_for: 1s              # Example validity period; adapt to the device
  - name: voltage_two          # Analysis name for the second voltage
    source: channel_two        # Explicit owner of this signal
    field:                     # Different sources may share message IDs
      frame_id: 0x100          # Replace with the actual channel 2 message ID
      signal: PackVoltage      # Replace with the actual DBC signal name
    valid_for: 1s              # Example validity period; adapt to the device
```

<a id="can共同字段"></a>
### Common CAN fields

Fields are in `sources[]` and apply to BLF, ASC, MF4 frames, and raw-message CSV. `signal_csv`, `signal_mdf` and `memory` do not use DBC.

| Field | Type and requirement | Default | Meaning |
|---|---|---|---|
| `dbc_by_channel` | Object, required when decoding DBC signals | None | Maps decimal channel strings without leading zeros to DBC paths. Identify the input channel from the log display or acquisition-device configuration; configuration channel numbers start at 1. For the first channel, write `{"1":"network.dbc"}`; the program handles internal numbering. Each source currently uses one channel and its DBC. It may be omitted when you only export original frames and decode no signals (for example only `outputs.can_frames`); then no signal, message calculation or frame resampling may use this source, otherwise an error is reported at `$.sources[i].dbc_by_channel`. For converting log files only, use [converting log files](frame-convert.md). It can also be left out when every signal uses the [bit-field notation](signals.md#signal-bits) (`field.bits`); the channel is then written on the signals. |
| `reader` | Object; required for raw CSV, otherwise optional | Format defaults | Reader options. Common `decode_policy` defaults to `strict`. See [text input](text-inputs.md) for layouts; not every format accepts every reader field. |
| `reader.input_check` | Optional string | `"auto"` | `auto` checks only the messages this task uses; `full` checks the whole source: the time order of every message and, for ASC and raw CAN CSV, the form of every line. Applies to all four CAN source types. Under `auto`, ASC and raw CAN CSV lines of messages that are not used are not checked line by line, while earliest/latest source time is still collected during the same read. |

<a id="blf读取入口的额外选项"></a>
### Additional options for the BLF reader entry point

Only the `can_blf` entry point accepts these options: explicit `source_type: can_blf`, or a default source containing only BLF with no per-file offsets. Mixed ASC/BLF, `can_asc`, and `raw_can_csv` do not accept them explicitly.

When `source_type` is omitted or is `asc_or_blf`, the expanded file list and per-file offsets determine the reader route. This table uses `process_count: 1` with files joined in order:

| Expanded inputs | Omit `reader.decode_scope` | Set `requested` | Set `all` |
|---|---|---|---|
| Pure BLF, no per-file offsets | Decode required messages | Accepted | Accepted, with the limits below |
| Pure ASC | Decode required messages | Rejected; omit the field | Rejected; omit the field |
| Mixed ASC/BLF | Decode required messages | Rejected; omit the field | Rejected; omit the field |
| Pure BLF with per-file offsets | Decode required messages | Rejected; omit the field | Rejected; omit the field |

Decoding only required messages is a behavior, not permission to write `requested` on every route. File multiprocessing or sorting by time (`merge_by_time`) for one CAN source also requires this behavior; text routes must still omit the field. Do not add it to enable multiprocessing. The Schema checks structure; plan loading checks these restrictions based on actual file paths. Per-file `offsets` are distinct from the whole-source `time.offset`.


| Field relative to `sources[]` | Type and requirement | Default | Meaning |
|---|---|---|---|
| `legacy_profile` | Optional string | `sclicer-functions-v1` | Retained BLF behavior identifier. The default selects it automatically; normally omit. |
| `reader.decode_scope` | Optional string | `"requested"` | Controls which messages are attempted for decoding. `requested` handles task-required messages; `all` also attempts other ordinary data frames, without guaranteeing a DBC definition or successful decoding for each frame. Usually retain the default. See the behavior table below; `all` does not certify the whole log. |

<a id="decode-policy"></a>
<a id="readerdecode_policycan解码策略"></a>
### reader.decode_policy: CAN decoding policy

This child of each CAN source's `reader` controls DBC decoding in `asc_or_blf`, `can_blf`, `can_asc`, `can_mdf`, and `raw_can_csv`. It is neither interval selection nor signal conversion. The excerpt belongs inside a source item, replacing its reader mapping where appropriate:

```yaml
reader:                  # Input-format parsing options
  decode_policy: strict  # Length checks and decoding-failure behavior
```

| Policy | Purpose and behavior |
|---|---|
| `strict` (default) | Require DBC-compatible length and structure for selected data frames. If structure is valid but a required value cannot be decoded, mark this update invalid and continue. |
| `partial` | Explicitly allow partial decoding of a short payload. Return available values and mark unavailable required values invalid. Corrupt structure is still rejected. |
| `legacy` | Retain the path-specific behavior below. Text CAN strictly checks length and fails on DecodeError; the pure-BLF policy adds no new length check and can produce invalid values after decoding failure. |

Default `asc_or_blf` allows mixed formats; explicit `can_asc`/`can_blf`/`can_mdf` restrict them. Lists preserve order, while directories/wildcards use natural order. Text/column parsing happens first: decoding policy cannot turn malformed text into a valid frame. See [CAN fields](#can-field) for the supported classic-CAN/DBC-FD compatibility.

<a id="解码失败时各读取路径的处理"></a>
### Decoding failures by reader path

These policies apply to selected data frames. Use strict for full-length records, partial for explicitly accepted short records, and legacy only to retain a particular historical path.

| Path and condition | strict | partial | legacy |
|---|---|---|---|
| Text CAN: payload length differs from DBC | Fail. | Allow shorter payload; reject longer payload or DLC/actual-byte mismatch. | Same length checks as strict. |
| Text CAN: cantools raises DecodeError after length checks | Current decoded values invalid; do not hold old values. | Current decoded values invalid; do not hold old values. | Fail the task. |
| can_blf policy: payload length differs from DBC | Fail. | Allow shorter payload; reject longer payload or DLC/actual-byte mismatch. | No added length check; DBC decoder handles it. |
| can_blf policy: cantools raises DecodeError after length checks | Empty decoded result; required values invalid. | Same. | Same. |
| Unselected message (`requested`) | Read only as required by observation/export scope; do not DBC-decode unselected messages. | Same. | Same. |

The decoding-failure rows specifically mean cantools DecodeError. In serial pure-BLF decoding with a unique DBC definition for the ID, other ordinary Exceptions from the decoding function also produce invalid values for that message. Duplicate-ID definitions and file-parallel decoding only handle DecodeError this way; other exceptions propagate. Length checks, malformed text, invalid input time, and I/O errors are not bypassed. Partial does not ignore every error or fill missing short-frame fields with zero.

`reader.decode_scope: all` broadens attempted decoding; it does not mean every frame passes DBC checks. This option is available in the serial pure-BLF entry point. File multiprocessing and sorting by time (`merge_by_time`) require `requested`. Under `all`, frame categories are handled as follows:

| Frame category | Ordinary signal decoding | DBC payload-length check | Decoding failure |
|---|---|---|---|
| Ordinary data frame that actually matches a bound signal | Attempt the selected definition | strict requires equal length; partial permits shorter payloads; legacy adds no such check | DecodeError produces empty decoded values and invalid required signals, without holding the previous value. Other exceptions follow the serial policy above. |
| Unbound ordinary data frame whose ID exists in the DBC | Attempt database decoding by ID | No definition was selected through a bound signal, so the same DBC length check is not guaranteed | An ordinary Exception from that call can become an empty result. With no corresponding analysis signal, no extra per-frame failure report is produced. |
| Ordinary data frame whose ID is absent from the DBC | Still attempt database decoding by ID | No selected DBC definition is available | A missing definition can produce an empty result; task completion does not prove decoding succeeded. |
| Remote frame or error frame | strict/partial skip ordinary signal decoding; legacy may attempt decoding by ID | The bound-data-frame length checks above do not apply | No ordinary signal update; this is not evidence that the frame passed DBC checks. |

This table describes decoding scope. Input structure, required timestamps and I/O errors retain their own rules. `input_check: full` checks whole-source time order; it does not add whole-log DBC certification.

Normalized `source_type` determines the path. `can_asc`, `can_mdf`, `raw_can_csv`, and retained mixed `asc_or_blf` use the text CAN adapter (MF4 follows the text CAN rules of the table). `can_blf` uses the pure-BLF length and DecodeError policies in the table; other exceptions differ between serial and parallel execution as described above. Omitted/`asc_or_blf` normalizes pure ASC to `can_asc` and pure MF4 to `can_mdf`, including with offsets; pure BLF without offsets becomes `can_blf`. Mixed formats, or pure BLF with offsets, retain `asc_or_blf`. A single filename extension therefore does not establish legacy behavior.

<a id="can-field"></a>
<a id="signalsfield选择can报文中的信号"></a>
### signals[].field: select a CAN signal

BLF, ASC, MF4 frames, and raw CAN CSV share the same binding structure. `frame_id` is required, together with either `signal` or `bits`; a unique DBC channel allows omitted `channel`. `message` is not accepted. Channel, ID, and signal name locate the value. When there is no DBC, or the frame is not in the DBC, use `bits` to take bytes and bits straight from the frame; see [Without a DBC](signals.md#signal-bits) for the notation and all keys.

| Field | Type and requirement | Meaning |
|---|---|---|
| `channel` | Positive integer; optional for a unique DBC channel, required when the source has no DBC | Public 1-based channel matching `dbc_by_channel`. ASC channel 1 remains configuration 1; internal conversion is automatic. |
| `frame_id` | Required integer or string | DBC message ID: `0x100`, `0b100000000`, and decimal `256` all mean 256. Unprefixed `010` is decimal 10. Range 0–536870911; explicit standard frames allow at most 2047. |
| `signal` | Nonempty string; either this or `bits` | Exact, case-sensitive DBC signal name such as `PackVoltage`, not the analysis alias `voltage`. |
| `bits` | Object; either this or `signal` | Takes bytes and bits straight from the frame without a DBC. Write the position with `byte` (and `byte_count`) or with `start_bit` and `bit_count`; the other keys are `byte_order`, `signed`, `factor`, `offset` and `only_if`, explained in [bit-field signals](signals.md#signal-bits). Example for bytes 4 and 5 with the high byte first: `{byte: 4, byte_count: 2, byte_order: big_endian}`. |
| `is_extended` | Optional Boolean; automatic when omitted | False selects standard frames; true selects extended frames. Use DBC and actual frame flags. Small IDs can be extended; do not infer type from ID magnitude. Null is invalid. |
| `is_fd` | Optional Boolean; automatic when omitted | False selects classic CAN, true CAN FD. Use actual frame type, not payload length. Null is invalid. |

JSON needs `"frame_id": "0x100"` or `"frame_id": 256`, because prefixed numeric literals are invalid JSON. YAML can use `frame_id: 0x100`. Prefixes are case-insensitive; negatives, floats, Booleans, and octal prefixes are rejected. Omission means automatic frame-type recognition; explicit null does not.

JSON Schema checks ID text syntax; plan loading also converts it to an integer and validates the range. For example, `is_extended: false` with `frame_id: "0x800"` is rejected because 2048 exceeds 2047. Editor schema success does not replace `chronaxis validate analysis.yaml`.

Suppose standard and extended message `0x100` both contain `PackVoltage`. A log containing only the extended frame can resolve the definition using actual flags. If a matching standard frame later appears for the same binding, the program asks for `is_extended` rather than merging both into one signal. Missing IDs or misspelled signal names produce a specific missing-definition error; type flags cannot conceal that problem.

The supported case where the DBC says FD but the actual log is classic CAN remains compatible and records a notice. Explicit type selection does not modify input frames. Each source uses one channel and DBC, continuous files retain order, and DBC factor/offset must not be applied again.

<a id="解码范围与时间检查范围"></a>
<a id="check-scope"></a>
### Decoding scope versus timestamp-check scope

`sources[].reader.decode_scope` applies only to the pure-BLF entry point: default `requested` decodes required messages; `all` broadens attempted decoding. The table above describes skips and failures; it does not establish that every frame passed DBC checks.

`sources[].reader.input_check` applies to all CAN sources and sets the check scope: default `auto` checks only the messages this task uses; `full` checks the whole source (the time order of every message and, for ASC and raw CAN CSV, the form of every line). It does not enable all signal decoding or diagnostic output.

A whole-file fixed-period message-energy sum may not need message times. Activities and time-range selections do. Inspect `input_requirements` in `explain` for required signals and time checks. Unchecked records cannot be called verified.

For ordinary ASC, mixed formats and raw CAN CSV, `auto` checks only the lines of the selected channels and message IDs: their form and data length must be correct and their times must advance in original order. Lines of messages that are not used are not checked line by line. Microsecond regressions in unrelated Tx frames do not block analysis, and a wrong time, data byte or length in such a line is not reported. For MF4, likewise, the data length is checked only for the messages used; the other messages are checked only for ID, channel and time order. Earliest/latest source times are still collected during the same read, separately from ordering checks; original timestamps are unchanged.

Under `auto` these lines are still checked one by one: ASC lines that are not ordinary data frames (header, comments, trigger blocks, status lines, error frames, CAN FD frames, and lines that cannot be recognized as ordinary data frames); raw CAN CSV rows whose message ID cannot be read; and, when `dataset.domain` is not written and the time range comes from the whole file, the first and last row of every block of raw CAN CSV text that is read (1 MiB), so the first and last row of each file are always among them. Explicit `full` checks every line. Full checks and raw export reject whole-source regressions. Target regressions, including across continuous files, always fail; no automatic sorting, clamping, or cleaning occurs.

ASC relative increments still accumulate across all relevant time rows, so such files are read line by line as before: skipping unrelated decoding does not discard increments. When a raw CAN CSV source declares a midnight threshold (`rollover_min_drop`), the time of every row is still read as before.

Rules, windows, calculations, and exports can omit `dataset.domain` and use actual observation. Multiple sources use the union of observed ranges. Empty observation produces no events and null session statistics. A whole-file message sum that needs no time can avoid constructing a time domain, but time filters, events, and other temporal features still require time checks. Omitting domain does not disable them. See [analysis range](dataset.md) and [message calculations](message-calculations.md).

<a id="csv每行是一次明确更新"></a>
## CSV: every row is an explicit update

Signal CSV batches depend on the data actually read and the remaining budget; `execution.batch_rows` is an upper limit, and the default is usually suitable. Insufficient capacity for even the smallest required record and handoff state still causes failure. See [Execution settings](execution.md) for batch behavior and memory limits.

This partial root `sources` section requires actual `part1.csv` and `part2.csv` files containing `time_ms` and the referenced signal columns. Replace the existing root list; do not nest another `sources` key inside an item.

```yaml
sources:                           # Input sources used by this analysis
  - paths: [part1.csv, part2.csv]  # File, continuous file list or directory; relative to this configuration
    source_type: signal_csv        # Input adapter; CSV or memory must be declared explicitly
    time_column: time_ms           # Exact header
    time:                          # Input timestamp interpretation
      unit: ms                     # Unit of the input timestamp values
    reader:                        # Input-format parsing options
      missing_values: ['', NA]     # Invalid updates, not zero
```

| Field relative to `sources[]` | Type and requirement | Default | Meaning |
|---|---|---|---|
| `time_column` | Required string | None | Actual, case-sensitive time header. A mismatch fails when reading the header. |
| `reader.encoding` | Optional string | `"utf-8-sig"` | Reads UTF-8 with or without a file-leading BOM, including Excel's CSV UTF-8 output. Specify another encoding, such as gbk, when required by the exporter. Explicit values take precedence; no encoding is guessed. |
| `reader.delimiter` | Optional string | `","` | Exactly one column-separator character. For tab-separated text, use double-quoted `"\t"`. |
| `reader.missing_values` | Optional string array | `[""]` | Exact cell text denoting an invalid update, such as `["", "NA"]`; whitespace is not stripped. `[]` adds no missing markers; null is not a list. `NA` replaces the previous valid value. |

Choose exactly one of `path` and `paths`. Explicit lists retain order; discovered files use natural order. If part 1 ends at 10 seconds and part 2 restarts at zero, joining them directly fails due to backwards time.

With the example missing tokens, current 5 A followed by `NA` becomes unknown at the latter row, not held at 5 A. Enable `diagnostics.trace` and read `input_trace` only when you need input locations; default summaries do not retain per-cell original positions.

The default encoding removes only a file-leading BOM; `U+FEFF` inside a column name or cell is preserved. Empty names at the end of a header are allowed: `time,power,` accepts rows `0,100,` and `0,100`. The corresponding unnamed cells must be empty; whitespace or other content is an error and requires a column name. Empty names in the middle, duplicate names, missing named cells, and rows wider than the original header still fail. CSV quoting, multiline cells, and physical error-line reporting remain in effect.

Bind original `Current_mA` as `current` with this root `signals` excerpt:

```yaml
signals:               # Signals available to expressions
  - name: current      # Name used to identify and reference this object
    field: Current_mA  # Locate the original input field
    unit: A            # Unit in which this value is interpreted or the result is displayed
    valid_for: 200ms   # Example; establish for actual acquisition
    conversion:        # Optional unit conversion after decoding
      input_unit: mA   # Unit of the parsed or decoded input value
      scale: 0.001     # Explicit mA-to-A conversion
```

This explicitly converts milliamperes to amperes; `dtype` is omitted, and a signal-table CSV then uses `float64`. `valid_for` is illustrative and needs an acquisition-based choice in a real task. Expressions use `current` even though the column has another name.

<a id="内存把记录直接写进配置"></a>
## Memory: put records directly in configuration

This complete [minimal memory configuration](../examples/input-memory-minimal.yaml) defines only power and needs no external files. Its unit and validity are shown in the same example. The example omits `dtype`: for a memory source the type then follows the values written in the rows, so the integers 2 and 4 give `int64`, and a decimal such as 2.5 would give `float64` (see the `dtype` row in the [field reference](signals.md#完整字段参考)). Power is 2 W from 0 to 1 s and 4 W from 1 to 2 s, so the integral is `2×1+4×1=6 J`.

```yaml
config_version: 4          # Current analysis configuration format
dataset:                   # Name and requested analysis interval
  name: memory_power       # Name of this synthetic analysis
  domain:                  # Integrate the half-open interval [0, 2) seconds
    start: 0s              # Include the start
    end: 2s                # Right endpoint is not an extra interval
sources:                   # Explicit records; no external data files
  - source_type: memory    # Read records from this configuration
    rows:                  # Each record updates the stated field
      - time: 0s           # First observation
        values:            # Fields updated at this timestamp
          power: 2         # 2 W, interpreted by the signal below
      - time: 1s           # Replace the previous power value
        values:            # Fields updated at this timestamp
          power: 4         # 4 W for the second interval
      - time: 2s           # Marks the observed endpoint
        values:            # Fields updated at this timestamp
          power: 4         # No duration remains inside the requested interval
signals:                   # Type, unit and validity of the input field
  - name: power            # Name used by the expression
    field: power           # Original key in rows[].values
    unit: W                # Watts
    valid_for: 3s          # Each value remains valid across these one-second intervals
calculations:              # Requested output
  - name: energy           # Result name
    operation: integral    # Value multiplied by its valid duration
    expr: power            # Integrate the declared power signal
execution:                 # Memory input reads in the current process
  process_count: 1         # Memory plans require this limit
```

From the configuration directory run `python -m chronaxis run input-memory-minimal.yaml --output memory-result`. Use the completion manifest to find the session results: `energy (J)` is 6 and `energy status` is `complete`. To add a Boolean signal later, use native true/false values; integer 0/1 inputs instead require `dtype: bool` and `choices: [[0, false], [1, true]]` on that signal before referring to it in a condition.

| Field relative to `sources[]` | Type and requirement | Meaning |
|---|---|---|
| `rows` | Required object array, no default | Time-ordered records prepared in Python or declared as synthetic data. `[]` means no observations, not a normal zero result. |
| `rows[].time` | Required time string, no default | Relative values include units, such as `1s`; absolute values contain explicit date/time. Bare numbers are not interpreted by guessing from `time.unit`. |
| `rows[].values` | Required object, no default | Original fields updated at this time; keys are selected by `signals.field`. Values may be numbers, Booleans, strings, or null. `power: 4000` supplies that value; the signal declaration supplies its unit and validity rules. |

Memory timestamps require units, or an explicit absolute date/time/timezone. The three records above are synthetic, allowing an expected answer before checking the implementation. For large actual inputs, use CSV/BLF streaming instead of placing the whole dataset in configuration. [SourceSpec/MemoryRow](../reference/chronaxis.core.models.md) and [MemorySourceAdapter](../reference/chronaxis.sources.memory.md) are Chinese implementation references for typed interfaces.

<a id="多来源时间同步"></a>
## Synchronize multiple sources

“3 seconds” in two files need not be the same instant. If CAN starts at the experiment button and a CSV instrument started 2 seconds earlier, 3 seconds after the button is CAN 3 seconds and CSV 5 seconds.

Subtract 2 seconds from CSV time to combine them. Conversion first changes units, then adds `offset`, so use `offset: -2s`. If the instrument started 2 seconds later, add 2 seconds instead.

Put this block inside the CAN source item, beside `paths`, replacing its existing `time`:

```yaml
time:                 # Time settings for the CAN source
  clock: test_button  # Established common origin
```

Put this separate block inside the CSV source item, beside `time_column`, replacing its existing `time`:

```yaml
time:                 # Time settings for the CSV source
  unit: ms            # Input time column uses milliseconds
  clock: test_button  # Same established origin as CAN
  offset: -2s         # Instrument started 2 seconds earlier
```

Each block belongs to one source; neither is a complete `sources` list. CSV 5000 ms first becomes 5 seconds, then shifts to common time 3 seconds. See the [CAN/CSV example](examples.md#can-joint-analysis) for a complete configuration.

`clock` declares a known common origin. Assigning the same name to unrelated origins does not synchronize them. Derive offsets from known acquisition starts, synchronization records, or an identifiable simultaneous event. If the offset is unknown, analyze separately rather than combine arbitrarily to calculate power.

If both files contain dated, zoned absolute timestamps, use absolute time normalized to UTC. ASC date lines and BLF headers carry no timezone; for absolute reading, write the timezone of the recording device in `time.timezone`, e.g. +08:00. ASC and BLF files of the same recording declared with the same timezone give the same UTC instant. This version supports known fixed offsets; it does not automatically match waveforms or correct clock drift.

After alignment, signal validity still matters: an expired voltage cannot be multiplied by a new current. See the runnable [joint CAN/CSV example](examples.md#can-joint-analysis).

<a id="asc和原始can-csv"></a>
## ASC and raw CAN CSV

`can_asc` and `raw_can_csv` both read undecoded CAN messages and require a DBC. The former reads the selected ASC dialect; the latter decodes mapped raw-message columns. This differs from `signal_csv`, which already contains voltage/current columns. See [text CAN inputs](text-inputs.md) for all fields, dates/time-of-day, channel origins, and per-file offsets.

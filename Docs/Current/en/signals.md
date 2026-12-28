<a id="信号绑定与有效期"></a>
# Signal bindings and validity

The root `signals` list turns an input column or DBC signal into a named analysis signal. Use `source` to reference `sources[].name` only when several sources are candidates. `field` locates the original field, and `name` is used by expressions. A signal definition controls conversion, validity checks, and how long the latest value can be held; subsequent rules and calculations reference its name.

An **input value** here has already been parsed from CSV text or decoded from CAN using a DBC. Components performing those operations are readers. ASC, BLF and MF4 frames are detected by extension; [measured signals](mdf-files.md#mdf-signals) in MDF, CSV and memory inputs require `sources[].source_type`. The `field` of a measured signal is its channel name. DBC scaling and offsets have already been applied during decoding; conversion in `signals` is an additional step. An **enumeration label**, such as `"idle"`, is the text analysis value assigned to a state code, not a field name in another file.

<a id="数值信号先运行ascblf最小配置"></a>
## Numeric signals: run a minimal ASC or BLF configuration

Use [signal-types.asc](../examples/data/can/signal-types.asc) and [teaching.dbc](../examples/data/can/teaching.dbc). `Current_mA` is measured in mA; `Enabled` codes 0/1 mean off/on. `ModeCode` has DBC enumeration entries 0/7 for idle/running. Decoded teaching data is:

| Time | Current_mA | Enabled | ModeCode |
|---|---|---|---|
| 0 ms | 5000 | 0 | 0 |
| 100 ms | 7000 | 1 | 7 |
| 200 ms | 5000 | 1 | 7 |
| 300 ms | 5000 | 0 | 0 |

The complete [signal-number-minimal.yaml](../examples/signal-number-minimal.yaml) reads only current and calculates its maximum. Type and unit come from the DBC. See [conversion](#signal-conversion) for automatic unit conversion. To display the maximum as mA, the calculation explicitly sets `unit: mA`; omitting that output setting gives the inferred unit A (7 A here). The 200 ms validity is an explicit choice for this example; no additional settings need to be copied.

```yaml
# Synthetic teaching configuration; use the bundled inputs to reproduce this example.
config_version: 4                     # Current analysis configuration version
dataset:                              # Analysis identity and optional input range
  name: signal_example                # Name used to identify and reference this object
sources:                              # Input sources used by this analysis
  - paths: data/can/signal-types.asc  # File, continuous file list or directory; relative to this configuration
    dbc_by_channel:                   # DBC files indexed by user-facing CAN channel
      '1': data/can/teaching.dbc      # DBC for channel 1; channel keys are strings
signals:                              # Signals available to expressions
  - name: current                     # Name used to identify and reference this object
    field:                            # Locate the original input field
      frame_id: '0x101'               # CAN message identifier; decimal or prefixed hexadecimal/binary
      signal: Current_mA              # Exact signal name defined in the DBC
    valid_for: 200ms                  # Maximum time for retaining the latest valid reading
calculations:                         # Requested statistics or selected rows
  - name: maximum_current             # Name used to identify and reference this object
    operation: sample_maximum         # Calculation to apply to the expression
    expr: current                     # Formula using the declared signal or derived names
    unit: mA                          # Output unit; display the maximum current in milliamperes
execution:                            # Execution settings for this analysis
  process_count: 4                    # Up to four file workers; this single ASC runs in the current process
```

From the examples directory, run `chronaxis run signal-number-minimal.yaml --output out-number`. `maximum_current` should be 7000 mA. For BLF, change the log path without changing the signal structure. An ordinary maximum needs no `conversion`, `scope`, or `session` declaration.

<a id="扩展换算成安培并识别无效值"></a>
### Extension: convert to amperes and recognize invalid values

[signal-number-conversion.yaml](../examples/signal-number-conversion.yaml) uses the same log with additional conversion and quality requirements. First replace the previous `signals` section with:

```yaml
signals:                       # Signals available to expressions
  - field:                     # Locate the original input field
      frame_id: '0x101'        # CAN message identifier; decimal or prefixed hexadecimal/binary
      signal: Current_mA       # Exact signal name defined in the DBC
    invalid_values: [65535.0]  # Decoded invalid value, before extra conversion
    name: current              # Name used to identify and reference this object
    valid_for: 200ms           # Maximum time for retaining the latest valid reading
    valid_range: [-100, 100]   # Inclusive range after conversion, in A
    conversion:                # Optional unit conversion after decoding
      input_unit: mA           # DBC-decoded unit
    unit: A                    # Target analysis unit; compatible registered units convert when scale/offset are omitted
```

Then remove `unit: mA` from the previous calculation. The complete `calculations` section is:

```yaml
calculations:                  # Results requested by this example
  - name: maximum_current      # Identify the maximum-current result
    operation: sample_maximum  # Maximum of valid observed samples
    expr: current              # Current converted to A above; omit output unit
```

The signal converts 5000 mA to 5 A, and the calculation displays 7 A using its default output unit. Keeping `unit: mA` on the calculation would still display 7000 mA. These extra fields demonstrate conversion and invalid codes; ordinary calculations do not need them. The DBC scales `Current_mA` by 0.5 and returns a float, so the sentinel is the decoded float `65535.0`. `valid_range` is checked in amperes: 101 A is invalid, while 100 A is valid. The example has no invalid values, so the maximum remains 7 A.

<a id="完整字段参考"></a>
## Complete field reference

This table describes one signal declaration; message groups use the separate structure below. Paths are relative to `signals[]`: `conversion.scale` means `signals[].conversion.scale`, not a `scale` beside `name`. CAN `field` objects are described under [message location](inputs.md#can-field); CSV/memory `field` is a string containing the original field name.

Omitted optional fields use their defaults. Except for metadata explicitly allowing null, do not use `null` instead of omission.

| Field | Type, requirement, and default | Purpose, choices, and effects |
|---|---|---|
| `name` | Required string | Unique analysis name referenced by expressions and calculations, such as `current`. Start with a non-reserved English letter or underscore; no spaces. |
| `source` | String; optional for a unique source | Select an existing `sources[].name`, such as `meter`, not a CSV path. |
| `field` | Required string or mapping | CSV: exact header such as `Current_mA`; memory: a `rows[].values` key; CAN: channel, frame ID, and DBC signal name as described in [CAN fields](inputs.md#can-field). Names are case-sensitive. A CAN signal can also skip the DBC and take bytes and bits straight from the frame with `bits`; see [Without a DBC](#signal-bits). |
| `dtype` | String; optional | `float64`: finite fractional values; `int64`: integers from -2^63 to 2^63-1; `uint64`: integers from 0 to 2^64-1; `bool`: true/false; `enum`: named states. For CAN without explicit `choices`, infer numeric type from the DBC physical range. All-Boolean or all-string explicit mapping targets can imply bool/enum. A DBC enumeration alone does not automatically select enum: `state == 1` remains valid, and the value-table text works too, for example `state == "charging"`; see [state codes and state text](#signal-state-text). A signal-table CSV with omitted `dtype` uses `float64`: configuration checking does not read the file or guess from its content, so declare `int64`/`uint64` for bit operations or integers above 2^53, `bool` for `true`/`false` columns, and `enum` with `choices` for state text. Memory input with omitted `dtype` follows the values of that field: all Boolean gives `bool`; all integers give `int64` (`uint64` when a value exceeds the int64 maximum and none is negative); any fractional value gives `float64`; no value at all gives `float64`. Text values, or Boolean values mixed with numbers in one field, are reported with a hint on what to declare. With `choices` supplied and `dtype` omitted, CSV and memory infer `bool` or `enum` from the targets as CAN does. An explicit `dtype` always wins. |
| `unit` | Nonempty string; optional for CAN | Target analysis unit such as `A` or `V`; quote dimensionless `"1"`. CAN defaults to the DBC unit; missing DBC units become `unknown`, while bool/enum use `"1"`. Version 4 converts compatible known units when both scale and offset are omitted. |
| `valid_for` | Optional positive duration | Maximum time an update can be held, such as `200ms`, chosen from sampling and tolerated age. Zero, negative, null, and infinite durations are invalid. Default: three times `period` or the DBC message period. Missing required period information causes a configuration error. A [bit-field signal](#signal-bits) has no DBC period: write `valid_for` or `period`. |
| `period` | Optional positive duration | Normal update period, used to derive omitted validity. Use acquisition settings or message specifications, such as `100ms`. Overrides the DBC message period; never inferred from adjacent timestamps. Omission can use DBC; zero/null are invalid. Does not create samples. |
| `conversion` | Optional object | Conversion after decoding. Version 4 infers the complete conversion only when both scale and offset are omitted, including in `{}`. If either coefficient is explicit, the other defaults to scale 1 or offset 0, and the complete pair is validated without an additional automatic conversion. Null is invalid. |
| `conversion.input_unit` | Optional nonempty string | Physical unit before extra conversion. In version 4, CAN omission reads it from the DBC; CSV/memory omission inherits `unit`, so supply the input unit when conversion is needed. Omit the field instead of using null: version 4 automatic conversion requires unit text. A nonempty DBC unit must exactly match the resulting input unit. |
| `conversion.scale` | Optional finite number | Formula: input × scale + offset. Version 4 infers the multiplier when both coefficients are omitted, for example 0.001 for mA → A. Otherwise omitted scale is 1. An explicit multiplier must match known units. Bool/enum require 1; Boolean literals cannot be coefficients. |
| `conversion.offset` | Optional finite number | Added after multiplication, in the target unit. Version 4 infers it when both coefficients are omitted, for example 273.15 for degC → K. Otherwise omitted offset is 0. An explicit offset must match known units. Bool/enum require zero. This is not a time offset; Boolean literals are invalid. |
| `code_dtype` | Optional string; version 4 enums only | Original integer type used by enum_code: int64 or uint64. The DBC can supply it for an unscaled integer CAN signal; otherwise declare it when it cannot be inferred. Omit it for label-only comparisons. It must match actual code type and range. |
| `choices` | List of two-item lists; CAN enum may use DBC; otherwise default `[]` | Map `[input code, analysis value]` using equipment definitions. Bool: `[[0,false],[1,true]]`; enum: `[[0,idle],[7,running]]`. Codes may be integers, Booleans, or strings, matched by type. Bool targets must be Boolean; enum targets nonempty text. CAN `dtype: enum` with omitted choices uses the DBC enumeration. Supply a manual table if needed; it replaces rather than merges the DBC table. Float decoded codes, including 0.5 or 1.0, cannot be mapped this way: retain numeric dtype and numeric conditions, without truncating or rescaling again. CSV/memory enums need a manual table. Omitted bool mapping accepts only native Booleans. Numeric signals do not use this field. |
| `valid_range` | Optional two-number list | Inclusive bounds after conversion, such as `[-100,100]` A; lower must not exceed upper. 101 A becomes `OUT_OF_RANGE`, not 100 or zero. Omission adds no physical-range restriction; type and missing-value checks still apply. `[]`/null are invalid. Not applicable to bool/enum. |
| `invalid_values` | Scalar list; default `[]` | Invalid sentinels matched by type and value before extra conversion. Check the parsed/decoded value: integer 65535 uses `[65535]`, not a converted 65.535. Omission/`[]` adds no sentinels; null is invalid. For a CAN signal, configuration checking verifies that each number can result from DBC decoding; a value that can never match (such as 1038.3 for the decoded value 1038.3000000000002, or the raw code 16383) is an error that shows the correct setting. Strings, Booleans and IEEE float DBC signals are not checked. |
| `invalid_raw_codes` | Integer list; default `[]` | Only for CAN signals decoded with a DBC (ASC, BLF, MF4, raw CAN CSV): write invalid raw codes that the data specification defines but the DBC value table does not mark, such as `[16383]`. Codes the value table already marks are [excluded automatically](#signal-dbc-invalid) and need not be written. Configuration checking converts them with the signal's DBC scaling into exactly the decoded values and adds them to `invalid_values`, with the same effect as writing the decoded values there. Codes must fit the signal's bit length; IEEE float DBC signals, decoded CSV and memory sources cannot use it and report an error. A [bit-field signal](#signal-bits) can use it too; the raw codes are scaled with its own `factor` and `offset`. |
| `dbc_invalid` | `auto` or `ignore`; default `auto` | Only for CAN signals decoded with a DBC. `auto`: raw codes whose value-table text means invalid are treated as invalid, and nothing is judged when the table has no such text; see [Invalid codes in the DBC value table](#signal-dbc-invalid). `ignore`: no judgement, these codes take part in calculations as ordinary values; use it when the table text is wrong or the original values are really needed. Decoded CSV, measured signals and memory sources report an error for this field. A bit-field signal has no value table and cannot use this field. |
| `sample_policy` | String; default `backward_hold` | Only `backward_hold` is supported: retain the latest update within validity, without linear interpolation. Usually omit it. |
| `same_time_policy` | String; default `error` | `error` rejects conflicting same-time values, types, validity, quality, or raw enum codes. Identical facts merge using the largest source sequence; `last_by_sequence` selects that sequence even when facts conflict. Choose from duplicate-record requirements, not magnitude or filename. |
| `semantic_id` | Nonempty string or null; default null | Business meaning for preset role lookup or requested tracing. Ordinary calculations can omit it. For auto lookup, use the [role table](presets.md#preset-role-requirements), such as `battery.current`, not a guessed name. Expressions use `name`, not the dotted ID. |
| `semantic_contract_version` | Nonempty string or null; default null | Version of the business meaning named by `semantic_id`. Any nonempty version requires `semantic_id`, for every signal. Ordinary calculations can omit both fields. Project-defined meanings may use other nonempty version strings; preset auto lookup requires string `"1"` and the role table's meaning and units. This independent business version does not follow the integer analysis `config_version`. |
| `mapping_version` | Nonempty string or null; default null | Optional version of the input-to-signal mapping, such as `"meter-map-2026-01"`, assigned by the project maintainer. Update according to project practice when columns/DBC mappings change. Omission neither affects ordinary calculation nor generates a version. |
| `sign_convention` | Nonempty string or null; default null | Physical direction of positive/negative values, established from equipment and data. Charging-preset current requires `positive_is_charge`. Ordinary signals may omit it or use agreed text. It does not negate or calibrate input; incompatible direction requires explicit input handling. |
| `measurement_location` | Nonempty string or null; default null | Actual measurement point from wiring/sensor documentation. `pack_terminal` means the battery-pack terminal. Charging current/voltage roles require it, including explicit bindings. Ordinary signals may omit it or record agreed text. Names do not infer or alter the measurement point. |
| `metadata` | Mapping; default `{}` | Custom notes such as `{sensor_serial: S001}` under the project's own conventions. Omission/`{}` adds nothing. Metadata does not enable conversion or quality features. |

For example, two updates of 10 A at one second merge when their types and quality agree. Updates of 10 A and 20 A fail under error; last_by_sequence selects the larger source sequence, not the worker arrival order. Reusing the same source sequence for one alias is still invalid. This rule concerns ordinary signal updates; per-message accumulation keeps each message contribution even when values are equal.

Add either excerpt to one existing `signals` item; neither is a complete signal definition. The first records a project-defined meaning. The second enables preset role lookup only when the remaining units, direction and measurement location satisfy the [role table](presets.md#preset-role-requirements).

```yaml
semantic_id: example.power       # Project-defined meaning of the power signal
semantic_contract_version: "2"  # Project's version of that business definition
```

```yaml
semantic_id: battery.current     # Current meaning specified by the preset role table
semantic_contract_version: "1"  # Business version required for current preset auto lookup
```

A nonempty version such as `"2"` without `semantic_id` fails configuration loading. `semantic_id` alone may record a business meaning but does not establish eligibility for preset auto lookup.

<a id="signal-field-decisions"></a>
<a id="can信号的默认值与报文集中绑定"></a>
## CAN defaults and grouped message bindings

CAN `dtype` and `unit` can be omitted. DBC lookup infers numeric types for numeric states, so conditions may use `state == 1` or `state == 0x1`; when the DBC has a value table, the text works directly too, for example `state == "charging"`, without changing dtype; see [state codes and state text](#signal-state-text). Declare `dtype: enum` only when result tables should show the state text; omitting `choices` then uses the DBC enumeration, and codes or text both still work. Chinese value-table texts (GBK or UTF-8) are read as written, so if code 2 of `BMS_ChrgSta` is “充电中” the condition can be `state == "充电中"`; the encoding is judged once for the whole DBC, and Western texts such as `Über` or `°C` stay as they are. Text must match the value table exactly; text that is not in the value table is rejected with a list of the available texts, and when only letter case, spaces or full-width/half-width characters differ, the exact spelling is shown. A manual `choices` table replaces the DBC table without merging it.

A float DBC output, even `1.0`, cannot currently be an enum code. Manual `choices` does not remove this restriction. Use a numeric type such as `float64` and a numeric comparison; do not truncate or round to bypass it.

The loader reads the DBC when default metadata is missing and reuses the same database within that load. A missing DBC unit is `unknown`, not a confirmed physical unit. CSV and memory have no DBC and still need `unit`; `dtype` may be omitted as described in the field table above. Reload the plan after changing its DBC.

Signals from one message can share location and period. This example uses separate companion files [pack.asc](../examples/grouped/pack.asc), [pack.dbc](../examples/grouped/pack.dbc), and [analysis.yaml](../examples/grouped/analysis.yaml) in the same directory. Message `0x120` contains `PackVoltage` and `ChargeState`; this excerpt cannot be inserted into the earlier `teaching.dbc` example.

The following section is already in the complete configuration. The DBC period of 100 ms gives voltage a default validity of 300 ms; state overrides it to 200 ms.

```yaml
signals:                     # Signals available to expressions
  - frame_id: 0x120          # Shared message location
    signals:                 # Signals available to expressions
      - name: voltage        # Name used to identify and reference this object
        signal: PackVoltage  # Exact signal name defined in the DBC
      - name: state          # Name used to identify and reference this object
        signal: ChargeState  # Exact signal name defined in the DBC
        dtype: enum          # Use the DBC enumeration
        valid_for: 200ms     # Override only this signal's validity
```

Actual outputs: [session results](../examples/grouped/results/session_results.csv) and [event results](../examples/grouped/results/event_results.csv). From their input/configuration directory run `chronaxis run analysis.yaml --output pack-result`. Voltage is 40, 42, and 41 V at 0, 0.1, and 0.2 seconds; `peak_voltage` is 42 V. State is idle, charging, idle, producing a charging rising edge at 0.1 seconds. An unrelated message at 0.4 seconds only establishes the source endpoint.

Groups can also share `channel`, `is_extended`, `is_fd`, `valid_for`, and `same_time_policy`. Children do not repeat source or message location. Their type, unit, choices, conversion, and quality settings remain independent. Grouping reduces declarations; it does not combine signal values or update times.

<a id="报文组与组内信号的字段位置"></a>
### Fields in a message group and its children

A message group is an alternative item structure in `signals`, not a single signal with group-level `name`/`field`.

| Location | Purpose and requirements |
|---|---|
| `signals[].frame_id` | Required message ID from the DBC, shared by all children. |
| `signals[].signals` | Required nonempty list of the message's selected signals. |
| Group `source` | Select `sources[].name` when the plan has several sources, even if only one is CAN. Omit only when the entire plan has one source. |
| Group `channel`, `is_extended`, `is_fd` | Optional shared channel and frame type; omission uses a unique match. Not allowed in children. |
| Group `period`, `valid_for`, `same_time_policy` | Optional shared defaults. A child's same-named field overrides only itself. |
| `signals[].signals[].signal` | Required DBC signal name belonging to the group's message. |
| `signals[].signals[].name` | Required analysis alias used by expressions. |
| Child type, unit, choices, conversion, quality, and semantic fields | Apply independently; use the single-signal options and the same CAN inference rules. |
| Forbidden child fields | `field`, `source`, `signals`, `frame_id`, `channel`, `is_extended`, and `is_fd`. Use another group for another message. |

For CAN source `bus` plus CSV source `meter`, place `source: bus` beside the group's `frame_id`, not inside each child. Having one CAN source does not mean the whole plan has one source.

<a id="不同来源怎样填写布尔值"></a>
### Boolean input by source

| Source | Without `choices` | For other encodings |
|---|---|---|
| `memory` | Native true/false in `values`. | Integers 0/1 need `[[0,false],[1,true]]`. |
| `signal_csv` | Exact lowercase cell text `true`/`false`. | `True`, `FALSE`, `1`, and surrounding whitespace do not convert automatically; supply matching choices. |
| CAN | Native bool returned by the reader. | Integer DBC codes 0/1 need explicit mapping; float codes cannot use it. |

CSV matches `reader.missing_values` before Boolean parsing. Thus a declared missing token `NA` becomes invalid rather than a Boolean-format error. Input codes must be unique by type and value; several codes may map to the same result, such as `[[0,false],[1,true],[2,true]]`. CSV also rejects text ambiguity: integer 1 and string `"1"` cannot both be input codes.

<a id="signal-bits"></a>
## Without a DBC: take bytes and bits straight from the frame

Some frames are not in the DBC, or there is no DBC at all. Diagnostic replies are the usual case: they are read as "byte so-and-so means this" and are seldom written into a DBC. For these, write `bits` instead of `signal` in the signal's `field`, and say where the value starts, how many bytes it takes, which byte order it uses and how to scale it. After that the signal is used in expressions, rules and calculations like any DBC signal.

### Complete example: a temperature in diagnostic replies

The input [diag.asc](../examples/bits/diag.asc) and the [complete configuration](../examples/bits/analysis.yaml) are in the same folder. The data are synthetic teaching data, not a vehicle measurement.

A controller answers the tester on frame 0x7E8. Several kinds of reply share this frame ID. Bytes are counted from 0:

| Time | Data bytes (byte 0 to 7) | What this frame is |
|---|---|---|
| 0 s | `05 62 F1 90 03 84 00 00` | Reply to reading identifier F190; bytes 4 and 5 are 0x0384 = 900, temperature 50.0 °C |
| 1 s | `05 62 F1 8C 00 2A 00 00` | Reply to reading identifier F18C; the same position holds another quantity |
| 2 s | `05 62 F1 90 03 8E 00 00` | Reply to reading F190; 910, 51.0 °C |
| 3 s | `03 7F 22 31 00 00 00 00` | Negative reply: byte 1 is 0x7F |
| 4 s | `05 62 F1 90 03 98 00 00` | Reply to reading F190; 920, 52.0 °C |
| 5 s | `02 7E 00` | A reply of only 3 bytes |
| 6 s | `05 62 F1 90 03 A2 00 00` | Reply to reading F190; 930, 53.0 °C |

Byte 1 is the service of the reply (0x62 means the read succeeded), bytes 2 and 3 are the data identifier, and bytes 4 and 5 are the data with the high byte first. Temperature = raw value × 0.1 − 40. One unrelated frame at 7 s only marks the end of the recording.

The configuration defines two signals: `coolant_temp` takes the temperature from the replies to reading F190, and `reply_service` takes the service byte of every frame.

```yaml
config_version: 4                     # Analysis configuration version
dataset:                              # Analysis identity
  name: diagnostic_reply              # Name of this analysis
sources:                              # Input sources
  - paths: diag.asc                   # No DBC: dbc_by_channel is left out
signals:                              # Signals available to expressions
  - frame_id: '0x7E8'                 # Shared frame ID
    channel: 1                        # Required because the source has no DBC
    valid_for: 3s                     # Bit-field signals have no DBC period: write valid_for or period
    signals:                          # Signals of this frame
      - name: coolant_temp            # Name used in expressions
        unit: degC                    # Unit of the scaled value
        bits:                         # Take the value straight from the frame, instead of signal
          byte: 4                     # First byte of the value; the first byte of a frame is 0
          byte_count: 2               # Number of bytes
          byte_order: big_endian      # High byte first (Motorola); little_endian is low byte first (Intel)
          factor: 0.1                 # Value = raw × factor + offset
          offset: -40                 # Value = raw × factor + offset
          only_if:                    # Only frames with these byte values carry this signal
            '1': 0x62                 # Byte 1 must be 0x62; byte numbers are quoted
            '2': 0xF1                 # Byte 2 must be 0xF1
            '3': 0x90                 # Byte 3 must be 0x90
      - name: reply_service           # Name used in expressions
        bits:                         # Take the value straight from the frame
          byte: 1                     # One byte needs no byte order
rules:                                # Event rules
  - name: negative_reply              # Rule name
    rule_type: rising_edge            # Event when the condition becomes true
    condition: reply_service == 0x7F  # The reply is a negative reply
calculations:                         # Requested results
  - name: temp_min                    # Result name
    operation: sample_minimum         # Smallest valid sample
    expr: coolant_temp                # Signal to use
    unit: degC                        # Result unit
  - name: temp_max                    # Result name
    operation: sample_maximum         # Largest valid sample
    expr: coolant_temp                # Signal to use
    unit: degC                        # Result unit
  - name: temp_mean                   # Result name
    operation: time_weighted_mean     # Mean weighted by how long each value is held
    expr: coolant_temp                # Signal to use
    unit: degC                        # Result unit
```

Three things differ from a configuration that uses a DBC:

- **The source has no `dbc_by_channel`.** When every signal is written with `bits`, no DBC is needed, and neither checking the configuration nor running it reads one.
- **You write the channel.** The channel normally comes from the key of `dbc_by_channel`. Without it, write `channel` on the signal or on the frame group. The bit-field signals of one source must be on one channel.
- **You write the expire time.** A DBC signal gets its default expire time from the frame period in the DBC. A bit-field signal has no such source, so write `valid_for` or `period`.

In the folder of these two files run `chronaxis run analysis.yaml --output diag-result`. Actual output: [calculation table](../examples/bits/results/session_results.csv), [event table](../examples/bits/results/event_results.csv).

| temp_min (degC) | temp_max (degC) | temp_mean (degC) |
|---|---|---|
| 50.0 | 53.0 | 51.28571428571428 |

How the results come about:

- **Only four frames update the temperature.** The four replies to reading F190 at 0, 2, 4 and 6 s satisfy `only_if` and give 50.0, 51.0, 52.0 and 53.0 °C, so the minimum is 50.0 and the maximum 53.0.
- **The other three frames leave the temperature alone.** The F18C reply at 1 s and the negative reply at 3 s do not satisfy `only_if`; the frame at 5 s has only 3 bytes and does not reach bytes 4 and 5. None of them updates `coolant_temp`, which keeps its last value. Without `only_if`, the frame at 1 s would be read as 0x002A × 0.1 − 40 = -35.8 °C and the frame at 3 s as -40.0 °C, and the results would be wrong.
- **The time-weighted mean** uses how long each value is held: 50.0 for 2 s, 51.0 for 2 s, 52.0 for 2 s and 53.0 for 1 s, so (50×2 + 51×2 + 52×2 + 53×1) ÷ 7 = 359 ÷ 7 ≈ 51.2857.
- **The event table has one `negative_reply`** at 3 s, where `reply_service` changes from 0x62 to 0x7F.

### Three ways to write the position

The position inside `bits` can be written in three ways. Use only one.

**By bytes**: for values made of whole bytes. No bit numbers are needed.

```yaml
field:                      # Location of the signal
  frame_id: '0x7E8'         # Frame ID
  bits:                     # Take the value straight from the frame
    byte: 4                 # First byte; the first byte of a frame is 0
    byte_count: 2           # Number of bytes
    byte_order: big_endian  # High byte first
```

**One bit or several bits inside one byte**: for status bits and flags. Write which byte and which bit of it; no bit numbers of the whole frame are needed.

```yaml
field:                      # Location of the signal
  frame_id: '0x7E8'         # Frame ID
  bits:                     # Take the value straight from the frame
    byte: 3                 # Which byte; the first byte of a frame is 0
    bit: 5                  # First bit inside this byte; the lowest bit is 0, the highest is 7
    bit_count: 2            # Number of bits, counted towards the higher bits; leave out for one bit
```

This takes bits 5 and 6 of byte 3. `bit` plus `bit_count` must stay inside the byte. Byte order plays no part, so `byte_order` is not needed. For bits that cross into another byte use the next form.

**By bits**: for copying from a DBC or a signal matrix. The numbers mean the same as in a DBC file.

```yaml
field:                      # Location of the signal
  frame_id: '0x7E8'         # Frame ID
  bits:                     # Take the value straight from the frame
    start_bit: 39           # Start bit, as in a DBC file
    bit_count: 16           # Number of bits
    byte_order: big_endian  # High byte first: start_bit is the highest bit
```

The block by whole bytes and the block by bits take the same bits (bytes 4 and 5). A bit number is the byte number × 8 plus the bit number inside the byte; inside a byte the lowest bit is 0 and the highest is 7. So the highest bit of byte 4 is 4 × 8 + 7 = 39.

`byte_order` decides how several bytes are joined into one number, and also which end `start_bit` points to:

| `byte_order` | How the bytes are joined | Which bit `start_bit` is | Example: bytes 4 and 5 are `03 84` |
|---|---|---|---|
| `big_endian` (Motorola) | High byte first | The highest bit | 0x0384 = 900, `start_bit: 39` |
| `little_endian` (Intel) | Low byte first | The lowest bit | 0x8403 = 33795, `start_bit: 32` |

When `byte_order` is required: always when the position is written by bits; when written by bytes and the value has more than one byte. A value of one byte does not need it. There is no default, so that a missing `byte_order` cannot silently decode in the wrong order.

Some signal matrices give the lowest bit as the start bit of a high-byte-first signal. That notation is not supported here: convert it to the highest bit, or write the position by bytes. Then check the result as described next.

### Check that the position is right

Bit numbers are easy to get wrong. Run `chronaxis explain analysis.yaml`: under `Input signals:` every bit-field signal has a line, and the part after `bits:` says which bytes and bits it uses, so it can be compared with the frame. The two lines actually printed for this example:

```text
  coolant_temp ← source_1 channel 1, frame 0x7E8 (2024), bits: bytes 4-5, big_endian, unsigned, value = raw * 0.1 - 40; only frames with byte 1 = 0x62, byte 2 = 0xF1, byte 3 = 0x90; unit degC; expire time valid_for=3s; sample policy=hold the latest valid value until it expires (backward_hold) (default)
  reply_service ← source_1 channel 1, frame 0x7E8 (2024), bits: byte 1, unsigned, value = raw; unit unknown; expire time valid_for=3s; sample policy=hold the latest valid value until it expires (backward_hold) (default)
```

The part between `bits:` and the first `; unit` is the layout: which bytes, the byte order, signed or not, the scaling, and the bytes limited by `only_if`.

A value that does not fill whole bytes is shown with the bit numbers inside the byte. For example `byte 1 bits 4-7, byte 2` means the high 4 bits of byte 1 and all of byte 2.

### All keys of bits

| Key | Type | Required | Meaning and values |
|---|---|---|---|
| `byte` | Integer, 0 to 63 | Either this or `start_bit` | The first byte of the value; the first byte of a frame is 0. On its own or with `byte_count` it takes whole bytes, with `bit` some bits of this byte. |
| `byte_count` | Integer, 1 to 64 | Optional, default 1 | Number of bytes. Only together with `byte`, not with `bit`. An analysis signal has at most 8 bytes; 9 to 64 bytes are not a number and can only be used for [exporting decoded frames](frame-decode.md#decode-bits) and [editing frames](frame-edit.md#edit-bytes). |
| `bit` | Integer, 0 to 7 | Optional | First bit inside this byte; the lowest bit is 0, the highest is 7. Only together with `byte`. |
| `start_bit` | Integer, 0 to 511 | Either this or `byte` | By bits: the start bit, as explained above. |
| `bit_count` | Integer, 1 to 64 | Required with `start_bit`; optional with `bit`, default 1 | Number of bits. At most 64 with `start_bit`; at most 8 with `bit`, and inside that byte. |
| `byte_order` | `big_endian` or `little_endian` | Required by bits; required by bytes when there is more than one byte | Byte order. No default. |
| `signed` | Boolean | Optional, default `false` | Whether the raw value is a signed (two's complement) number. For 8 bits, 0xFF is 255 with `false` and -1 with `true`. |
| `factor` | Number, not 0 | Optional, default 1 | Value = raw × `factor` + `offset`. |
| `offset` | Number | Optional, default 0 | As above. |
| `only_if` | Object | Optional | Only frames in which all these bytes have the given values carry this signal. Keys are quoted byte numbers, values are integers from 0 to 255; see the example above. When left out, every frame of this ID carries the signal. |

When `factor` and `offset` are both integers the result is an integer; when one of them has a fraction the result is a decimal number. The scaling is applied once, when the value is taken. `conversion` on the signal is a separate unit conversion step; the two do not repeat each other.

Bit fields may overlap, for example a whole byte and its low 4 bits. On one frame ID, bit-field signals can be used together with DBC signals.

### Which frames update a bit-field signal

Among the frames whose channel, frame ID and frame type match, two kinds do not update the signal. It keeps its last value until the expire time ends:

- **Frames that do not satisfy `only_if`.** This is for a frame ID that carries several kinds of content, as in the example above.
- **Frames shorter than the bytes the value needs.** For example bytes 4 and 5 need at least 6 bytes, and a frame of 3 bytes does not reach them. This is not an error and the run goes on.

This differs from DBC signals: when the frame of a DBC signal cannot be decoded, one invalid update is recorded and replaces the last value.

### Other differences from DBC signals

| Topic | DBC signal | Bit-field signal |
|---|---|---|
| Unit | Read from the DBC when left out | Written in `unit` on the signal; `unknown` when left out |
| Data type | Derived from the DBC when left out | When left out: integer if `factor` and `offset` are both integers, otherwise `float64` |
| Expire time | 3 times the DBC frame period when left out | Write `valid_for` or `period` |
| Invalid values | Codes that the value table marks as invalid are excluded automatically | No value table, so nothing is excluded automatically; write `invalid_raw_codes` or `valid_range` |
| State text | Text from the DBC value table can be written in conditions | No value table; for text write `dtype: enum` and `choices` |
| Intervals with mode `dbc` | Use the frame period in the DBC | Use the `period` declared on the signal; an error when it is not declared |

`dbc_invalid` only has a meaning for DBC signals and cannot be written on a bit-field signal.

### Current limits

- The fast integrator (`chronaxis fast run`) does not read bit-field signals; the same configuration can be run with `chronaxis run`.
- Export rules that rebuild frames from signals (`outputs.can_frames.resampling`) still take DBC signals only. Exporting original frames is not affected.
- Only integer bit fields of 1 to 64 bits are supported; a signal declared as IEEE float in a DBC cannot be written this way.
- Long replies that span several frames (multi-frame diagnostic transport) are not supported; only bytes inside one frame can be taken.
- When all inputs are BLF files, a source with bit-field signals is read by the general ASC/BLF reader, and the configuration needs no change. In that case `source_type: can_blf` cannot be written, nor the options only that reader accepts, `legacy_profile` and `reader.decode_scope`.

<a id="怎样选择转换编码和质量字段"></a>
## Choose conversion, encoding, and quality fields

First establish what CSV parsing or DBC decoding produces. These six settings address different needs. Raw CAN table `value_map` maps frame structure fields, not analysis signal codes.

| Field | When and how to choose it | Example and omission |
|---|---|---|
| `conversion.input_unit` | Use the CSV column or DBC-decoded physical unit; `unit` is the target. | Version 4 can obtain mA from CAN's DBC: target A converts 5000 to 5. CSV/memory need an explicit input mA. See [conversion](#signal-conversion). |
| `conversion.scale` | Usually omit in version 4 to infer a known unit conversion. | mA → A uses 0.001; A → A uses 1. Explicit -1 or 2 does not match A → A and is rejected. |
| `choices` | Map actual parsed codes using equipment definitions. | Bool integers need explicit mapping; CAN enum can use its DBC table. Other enum sources require mapping. See [encoding](#signal-choices). |
| `valid_range` | Use sensor limits or confirmed business limits in converted units; do not enlarge them to force success. | 5 A is within [-100,100]; 101 A becomes `OUT_OF_RANGE` until another valid update. Omission adds no range limit. |
| `invalid_values` | Use invalid sentinels from the specification, confirming decoded type and value. | CSV `65535.0` parses as an integer, so use `[65535]`. Default `[]` adds no sentinels. It does not intercept arbitrary parsing failures. See [original types](#signal-invalid-values). |
| `invalid_raw_codes` | Use when the data specification defines invalid codes that the DBC value table does not mark; copy the raw codes from the specification. Codes the table marks are excluded automatically; when the specification defines a range, use `valid_range` instead. | If the specification says current code 16383 is invalid and the table does not mark it, use `[16383]`; with scale 0.1 and offset −600 it excludes the decoded value 1038.3000000000002. Default `[]` adds nothing. |
| `dbc_invalid` | Keep the default `auto`. If the automatic exclusions listed by configuration checking disagree with the data specification (for example a normal value marked Reserved), write `ignore` and then list the codes to exclude with `invalid_raw_codes` or `valid_range`. | Configuration checking shows that `current` excludes 12001～16381 (Reserved~), 16382 and 16383 from the value table; if that matches the specification, write nothing. |
| `measurement_location` | Use the actual measurement point for required preset checks or requested tracing, not a guessed signal name. | `pack_terminal` means battery-pack terminal. Ordinary omission adds no location restriction; charging current/voltage roles reject missing or wrong location. See [preset roles](presets.md#preset-role-requirements). |

<a id="signal-choices"></a>
<a id="布尔和枚举"></a>
## Booleans and enumerations

Booleans represent true/false. Enumerations represent discrete state names such as `idle` and `running`, chosen according to equipment definitions; expressions must use the same spelling. Neither supports numeric scaling.

Using this page's `signal-types.asc` and DBC, [signal-bool-minimal.yaml](../examples/signal-bool-minimal.yaml) and [signal-enum-minimal.yaml](../examples/signal-enum-minimal.yaml) each contain a complete dataset, source, signals, and rising-edge rule. Run `chronaxis run FILE.yaml --output NEW-DIRECTORY`.

The Boolean example maps `Enabled` integer 0 to false and 1 to true: `condition: enabled` rises at 100 ms. The enum example obtains `ModeCode` 0→`idle`, 7→`running` from the DBC: `condition: mode == "running"` also produces one event at 100 ms. The 300 ms observation is the analysis endpoint and is outside the half-open session range.

[signal-state-combined.yaml](../examples/signal-state-combined.yaml) binds both signals and produces one `enabled_running` event at 100 ms. Replace the numeric example's signals, remove its calculations, and use the rule below. Both fields exist in this page's log/DBC. Manual choices demonstrate overriding DBC mapping; the ordinary minimal enum example omits them.

```yaml
signals:                                      # Signals available to expressions
  - name: enabled                             # Name used to identify and reference this object
    field:                                    # Locate the original input field
      frame_id: '0x102'                       # CAN message identifier; decimal or prefixed hexadecimal/binary
      signal: Enabled                         # Exact signal name defined in the DBC
    valid_for: 200ms                          # Maximum time for retaining the latest valid reading
    choices:                                  # Map input codes to Boolean or enum analysis values
      - [0, false]                            # Input integer → Boolean
      - [1, true]
  - name: mode                                # Name used to identify and reference this object
    field:                                    # Locate the original input field
      frame_id: '0x103'                       # CAN message identifier; decimal or prefixed hexadecimal/binary
      signal: ModeCode                        # Exact signal name defined in the DBC
    dtype: enum                               # Analysis value type
    valid_for: 200ms                          # Maximum time for retaining the latest valid reading
    choices:                                  # Map input codes to Boolean or enum analysis values
      - [0, idle]                             # Input integer → state label
      - [7, running]
rules:                                        # Conditions or transitions that produce events
  - name: enabled_running                     # Name used to identify and reference this object
    rule_type: rising_edge                    # Event detection algorithm
    condition: enabled and mode == "running"  # Boolean expression used to select an activity
```

Each choice has exactly two values: input code and analysis value. `[7,running]` does not mean column 7; `field` selects the column. Bool targets must be YAML Booleans, not string `"true"`; enum targets must be nonempty text. A parseable but unmapped code becomes an invalid update and replaces the old state.

Codes match by type: integer `1`, Boolean `true`, and string `"1"` differ. CSV contains text, so declaring both integer 1 and string `"1"` creates an ambiguous cell representation and is rejected when constructing the source. Normal code text must not also be a missing-value token. Without choices, bool accepts only native Boolean input, never arbitrary nonzero numbers. Enum requires a manual table or readable DBC enumeration. Unparseable CSV text may fail the read; mapping does not turn every malformed value into unknown.

<a id="signal-state-text"></a>
## State codes and state text

A DBC value table (`VAL_`) maps state codes to text. For example, ChargeState in the [grouped example](#signal-field-decisions) has 0 for idle and 1 for charging. Conditions can use either the code or the text, without changing dtype:

| Signal type | Code | Text | Shown in result tables |
|---|---|---|---|
| dtype omitted (numeric) | `state == 1` | `state == "charging"`, replaced by 1 from the value table when the configuration is checked | Number |
| `dtype: enum` | `state == 1`, replaced by the matching text when the configuration is checked | `state == "charging"` | Text |

- Only `==` and `!=` are supported. Text has no order, so `state > "idle"` is rejected.
- When several codes share one text, `==` means equal to any of them and `!=` means equal to none of them.
- When every code for a text is treated as invalid (for example a code marked Invalid; see [invalid codes in the DBC value table](#signal-dbc-invalid)), that text is rejected, because the condition could never hold.
- When an enum signal is compared with a code whose text is also used by another code, comparing by text cannot tell them apart; the check fails and suggests `enum_code(state) == 1`.
- Signals without a value table (decoded CSV, memory data, or a DBC without `VAL_`) accept numbers only. A signal with an extra unit conversion (scale or offset other than the default) also accepts only the converted numbers.
- The charging preset's `mode_value` also accepts codes or text; see [charging preset parameters](presets.md#preset-charge-parameters).

**Text must match the value table exactly.** Letter case, spaces (including leading and trailing spaces), full-width and half-width characters, and punctuation all count; the program does not match approximately. For `"Charging"`, `"charging "` or the full-width `"ｃｈａｒｇｉｎｇ"`, checking the configuration fails, lists the available text, and shows the exact spelling from the value table:

```text
state: the value table has no text 'Charging'; the value table writes it as 'charging' (different case, spaces or full-width/half-width characters); the text must match the value table exactly; choose from: 'idle', 'charging'
```

The safest way is to copy the text from the DBC or from the error message rather than typing it. Chinese value tables in GBK or UTF-8 are compared after decoding, for example `"充电中"`.

**Quotes decide whether text or the code is compared.** The quoted `"2"` is text and is looked up in the value table; the unquoted `2` is a number and compares the state code (the DBC-decoded value) directly. When codes and texts agree in the value table (for example 2 maps to “2”), both forms give the same result; otherwise they differ. For example, with the value table `0 "1"`, `1 "0"`:

| Written as | State code selected |
|---|---|
| `state == "1"` | 0 (text “1” maps to code 0) |
| `state == 1` | 1 |

When the code for a quoted number-like text is not that number, configuration checking and the run output point out each place. For example: `rules[0].condition: state compared with text '1' uses the value table text: text '1' is state code 0, not state code 1; to compare state code 1, remove the quotes; write it as state == 1.` When the value table has no such text, the check fails and suggests removing the quotes to compare the state code. In YAML, the charging preset's `mode_value: 2` is a state code and `mode_value: "2"` is text; in `condition: "state == 2"` the outer quotes are only YAML syntax, and the 2 inside the expression is still a number.

<a id="signal-conversion"></a>
<a id="dbc解码与信号额外换算"></a>
## DBC decoding and additional signal conversion

A CAN reader extracts bit-encoded values, then applies the DBC factor and offset. A CSV reader parses text as numbers or codes. Signal conversion acts on that reader output: `analysis value = reader value × scale + offset`. Do not repeat conversion already performed by the DBC.

| Reader output and target | Signal declaration | Result or check |
|---|---|---|
| Decoded 5000 mA, target A | Version 4: set unit A, omit scale/offset; CAN obtains mA from the DBC, while CSV/memory need conversion.input_unit mA. | 5 A |
| DBC already outputs 5 A, target A | Omit unit and conversion to use the DBC unit. | Remains 5 A |
| Decoded 25 degC, target K | Version 4: set unit K and omit scale/offset; CAN obtains degC from the DBC, while CSV/memory need conversion.input_unit degC. | 298.15 K |
| Known A → A with scale 2 or offset -2 | Rejected by the public entry point | Not an arbitrary calibration interface. |
| Known A → A with scale -1 | Rejected by the public entry point | `sign_convention` declares direction without changing values. |
| Either unit is outside the supported unit table | Finite scale/offset are applied as declared; compatibility is `unverified` | An unchecked unit relationship is not a verified conversion. |
| The DBC gives no unit (e.g. direction, mode, count) and the analysis treats the signal as dimensionless | Set unit='1' and conversion.input_unit='1'; omit scale/offset. | The unit relationship is verified and fast can use the signal. Writing only unit='1' reports `the DBC gives signal … no unit`; with neither, ordinary analysis treats the unit as unknown and marks it unverified, and fast rejects it. |

Registered units include electrical units, time, temperature, temperature differences, angle, rotation speed, pressure, and compound units. See [expression unit rules](expressions.md) for the full scope. For example, degC → K permits offset 273.15; absolute temperatures and temperature differences are distinct.

Version 4 infers a conversion only when both scale and offset are omitted. Supplying either means a complete user-specified conversion, with the other defaulting to 1 or 0 respectively. Different unknown units need explicit, justified coefficients and remain `unverified`. An integer signal is promoted to float64 when its conversion multiplier or offset has a fractional part; an integer that cannot be represented exactly is marked `PRECISION_LOSS`. Public signals have no `direction_factor` field.

If calibration or direction reversal is required, explicitly preprocess input before Chronaxis—for example, multiply confirmed discharge-positive current by -1 into a new CSV column, then bind A → A with scale 1 and offset 0. Preserve the original file and record the formula. See the charging preset's [role requirements](presets.md#preset-role-requirements).

<a id="signal-invalid-values"></a>
<a id="原值类型与无效值"></a>
## Original types and invalid values

Before extra conversion, values have already been parsed/decoded; they may differ from both file text and raw CAN bits. `invalid_values` matches native type and value. Target `dtype: float64` does not first turn every input into a float for matching.

| CSV cell text | Reader value | Matching declaration |
|---|---|---|
| `65535` or `65535.0` | Integer 65535 | `[65535]`; `[65535.0]` does not match the integer. |
| `1.5` | Float 1.5 | `[1.5]` |
| `NA`, declared in `sources[].reader.missing_values` | Missing `None` | Prefer `missing_values` for textual missing markers. |
| `bad`, not a missing marker | Cannot parse as a number | Read error; it may never reach `invalid_values`. |

`missing_values` matches original CSV text; `invalid_values` matches parsed type and value. If DBC decoding converts raw code 65535 to 6553.5, `invalid_values` needs 6553.5; 65535 never matches. It is simpler to list the raw code in `invalid_raw_codes` and let the program apply the DBC scaling. Invalid codes the DBC value table already marks are [excluded automatically](#signal-dbc-invalid); these settings are for codes the specification defines but the table does not mark.

DBC scaling often produces binary floating-point numbers, so a value that looks like a tidy decimal may still be wrong. For example, a current signal has 14 bits, scale 0.1 and offset −600, and its value table contains `16383 "Invalid"`: raw code 16383 decodes to 1038.3000000000002, not 1038.3. The table shows what configuration checking does with each setting:

| Setting | Result of configuration checking |
|---|---|
| No invalid-code setting | Accepted; the value table marks 16383 as Invalid, so the program [excludes it automatically](#signal-dbc-invalid), with the same effect as the next row |
| `invalid_raw_codes: [16383]` | Accepted; the program converts it with the DBC to 1038.3000000000002 and adds it to `invalid_values` |
| `invalid_values: [1038.3000000000002]` | Accepted; same effect as the previous row |
| `invalid_values: [1038.3]` | Error: 1038.3 cannot result from decoding; the hint suggests `invalid_raw_codes: [16383]` or the exact value |
| `invalid_values: [16383]` | Error: 16383 looks like a raw code; the hint gives its decoded value and the `invalid_raw_codes` setting |
| `valid_range: [-600, 600]` | Accepted; 1038.3000000000002 is out of range, is marked OUT_OF_RANGE and is likewise excluded from calculations |

`invalid_raw_codes` and `invalid_values` exclude only the listed codes; `valid_range` excludes every value outside the range. When the data specification defines a range of invalid values that the value table does not mark, use `valid_range` with the valid range; listing individual raw codes would miss that range.

<a id="signal-dbc-invalid"></a>
## Invalid codes in the DBC value table

For CAN signals decoded with a DBC, the program by default judges invalid codes from the value-table text; no setting is needed:

- codes whose text contains Invalid, Reserved, Not Available, SNA, Unused, 无效 or 保留 (case-insensitive, after trailing punctuation is removed) are invalid;
- text ending in `~` covers a range: from that code up to the next listed code, and for the last entry up to the largest code the signal's bit length can hold;
- Fault, Error, Init, Default, Unknown and similar texts are normal values of fault or state signals, not invalid;
- codes the table does not list and IEEE float DBC signals are not judged. Chinese text in GBK encoding is recognised too.

For example, a current signal has 14 bits, scale 0.1 and offset −600, and its value table is `0 "-600~"`, `12000 "600"`, `12001 "Reserved~"`, `16382 "Reserved"`, `16383 "Invalid"`. The program excludes raw codes 12001～16381, 16382 and 16383, i.e. decoded values 600.1000000000001～1038.3000000000002 A. `-600~` and `600` are numeric texts marking the two ends of the valid range; they are not invalid.

An excluded frame is an invalid update: the previous value is not carried forward, it takes no part in calculations, and affected results show `partial`. Enum and Boolean signals are handled the same way; for example charging state `7 "Invalid"` becomes unknown rather than a state named Invalid. The [high-performance integrator](fast-energy.md) excludes these frames by the same rules; its results show `partial` and the run manifest's warnings give the number of excluded frames.

Configuration checking (validate) and runs (run) list the automatically excluded codes per signal, for example:

```text
current: excluded automatically by the DBC value table: raw codes 12001~16381 (Reserved~, decoded value 600.1000000000001~1038.1000000000001 A), 16382 (Reserved, decoded value 1038.2 A), 16383 (Invalid, decoded value 1038.3000000000002 A); if not wanted, write dbc_invalid: ignore for this signal.
```

Signals whose value table marks no invalid codes are listed together in one message, and so are signals whose DBC value table could not be read, with the reason (a run needs the same DBC). Check against the data specification:

| Situation | What to do |
|---|---|
| The listed codes match the specification | Write nothing |
| The specification has individual invalid codes the table does not mark | Write `invalid_raw_codes` with the raw codes from the specification |
| The specification defines an invalid range the table does not mark | Write `valid_range` with the valid range after conversion |
| The table marks normal values as Reserved or similar, or the original values are needed | Write `dbc_invalid: ignore` on the signal, then list the codes to exclude per the specification |

<a id="读取失败和无效更新"></a>
## Read failures and invalid updates

Processing order is: parse/decode → check missing/non-finite values, input quality, and invalid sentinels → extra numeric conversion or bool/enum mapping → target type and range checks. See [Booleans and enumerations](#signal-choices) for code/text details.

| Input | Execution behavior | Action |
|---|---|---|
| Declared missing token `NA` | Invalid update replaces the previous value; analysis continues with missing-data quality. | Inspect affected periods and result completeness. |
| Undeclared invalid numeric text `bad` | CSV reading fails; public execution raises `AnalysisError`, preserving `SourceReadError`, `ValueError`, and the underlying decimal parsing exception in its cause chain. | Correct the cell or, after confirming its meaning, declare it missing. |
| Converted value outside `valid_range` | `OUT_OF_RANGE` invalid update; no clipping or replacement by zero. | Check input, units, and real business limits. |

`PlanValidationError` identifies invalid declaration paths. Invalid values reaching signal normalization are reflected in result `status`, `reason`, and `quality`. Arbitrary read failures cannot all be treated as `UNKNOWN` and ignored. See [troubleshooting](troubleshooting.md) and [results](results.md).

<a id="valid_for最近值可以沿用多久"></a>
## valid_for: how long the latest value can be held

Omitted `valid_for` uses three times the current signal's period: first explicit `period`, otherwise its DBC message period. Decoded CSV and memory signals can declare `period`. If a needed period is unavailable, provide `period` or `valid_for`; the program does not infer it from adjacent records. The ordinary `chronaxis run` and `AnalysisRunner.run` entry points complete validity for used signals at startup, including plans that only perform per-message calculations; they therefore require a usable signal `period`, `valid_for`, or DBC message period. The [high-performance integrator](fast-energy.md) entry `fast run` uses only the current message and holds no previous value, so no signal period or validity is needed for that purpose. A custom formula time parameter, such as `parameters.frame_duration`, does not populate signal `period`.

A 100 ms voltage period gives 300 ms default validity; a 10 ms current period gives 30 ms. Each signal is independent: the driving signal's period does not become every signal's period. Explicit `valid_for: 500ms` overrides the default. Expiry always uses actual message time. Voltage updated at 1 second with 300 ms validity expires at 1.3 seconds, even if fixed-period accumulation advances more slowly.

Signal `period` does not automatically change a calculation's interval selection or an export resampling grid. Configure those features separately when required. There is one case where it is used: a [bit-field signal](#signal-bits) has no DBC period, so when intervals or a signal export use mode `dbc`, they advance by the `period` declared on that signal.

`valid_for: 3s` permits an update to be held for at most 3 seconds while observation supports it. A new update replaces the old one; without an update, the value becomes unknown exactly at expiry. This is neither sample frequency, event timeout, nor `minimum_duration` confirmation time.

Quick-start power updates occur at 0, 1, 3, and 4 seconds with 2, 4, 8, and 10 W. Their gaps are 1, 2, and 1 seconds. The unrelated `0x7FE` frame at 6 seconds establishes the source endpoint, not a fifth power sample. The last `[4,6)` interval holds 10 W when validity permits:

| Latest update | Validity 3 seconds | Validity 1 second |
|---|---|---|
| 0 s: 2 W | Hold 2 W on `[0,1)`, then replace with 4 W. | Same. |
| 1 s: 4 W | Hold 4 W on `[1,3)`. | 4 W on `[1,2)`; invalid on `[2,3)`. |
| 3 s: 8 W | Hold 8 W on `[3,4)`, then replace with 10 W. | Same. |
| 4 s: 10 W | Hold 10 W on `[4,6)`. | 10 W on `[4,5)`; invalid on `[5,6)`. |

The old value excludes its expiry endpoint. An effective new update exactly then supplies the value from that time. If `NA` arrives at 2 seconds, even 3-second validity cannot retain the old 4 W: the value becomes unknown at 2 seconds. Observation ending at 6 seconds does not let validity create data beyond 6 seconds.

Related pages: [inputs](inputs.md), [expressions](expressions.md), and [business presets](presets.md).

## Read an enum's original integer code

Use `mode == 'ready'` for a label comparison; no code type is needed. If a DBC labels both 7 and 9 as ready but only code 9 should count, use `enum_code(mode) == 9` in version 4. This is needed only for a signal declared as `enum`: a CAN signal with `dtype` omitted and no hand-written `choices` is numeric, so write `mode == 9` directly. For an unscaled integer CAN signal the DBC supplies signedness. Otherwise, when the original integer type is not known, declare `code_dtype: uint64` or `int64` on the enum signal to match the data. A text label alone cannot tell you whether its original code was 7 or 9.

Before the first sample arrives, integer, Boolean, and enum signals remain unknown. A choices mapping only explains codes after they arrive. An unmapped code or explicit invalid update replaces the previous valid state. Codes the DBC value table marks as invalid (Invalid, Reserved and similar) are treated as invalid by default and become unknown rather than a state; see [Invalid codes in the DBC value table](#signal-dbc-invalid). With `dbc_invalid: ignore` they are still mapped to states from the table. For invalid codes the specification defines but the table does not mark, copy the raw code into invalid_raw_codes, or write the decoded value before extra conversion in invalid_values. An unscaled raw code does not belong in invalid_values.

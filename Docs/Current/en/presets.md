<a id="业务预设"></a>
# Presets

A preset is a predefined set of rules and calculations. For example, identify which signal represents a request and which represents a response, and a preset creates two rising-edge rules and a pairing definition. A **role** is a signal's purpose within that preset. `role_bindings` maps each role to a name already declared in `signals`.

Presets expand into `derived`, `rules`, `windows`, `sequences`, or `calculations` when the plan loads. Read results through those generated nodes. Prepare signals that meet the role requirements before selecting a preset.

Unless stated otherwise, examples use actual elapsed time. With fixed/DBC intervals, duration confirmation, waiting deadlines, change windows, and pairing `delay_ns` use the selected period. Original timestamps and signal expiry use actual time. See the [duration comparison](intervals.md#timing-basis).

Each preset is an object in the root `presets` list. The table below is relative to `presets[]`, for example `presets[].name`. `parameters` and `role_bindings` differ by preset type.

| Field | Type | Required | Default | Meaning |
|---|---|---|---|---|
| `name` | String | Yes | None | Name this preset instance, for example `cmd`. Generated names use it as a prefix, such as `cmd_request`. It must be unique, and its generated names must not collide with existing rules, windows, or calculations. See [naming conventions](configuration.md). |
| `preset_type` | String | Yes | None | `charge_session`: identify charging periods. `fault_context`: select context around fault onset. `command_response`: match requests and responses. `threshold_excursion`: identify threshold-alarm periods. |
| `parameters` | Object | Yes | None | Business parameters for this preset type, obtained from the analysis requirement or device protocol. Parameters from different types cannot be mixed. Presets have no version field; every capability is chosen through optional parameters here. |
| `role_bindings` | Object | No, except for threshold presets | `{}` | Map each role to an original bound signal's `signals[].name`, for example `request: start_button`. Role requirements still apply. |

Explicit role mappings are recommended. Except for threshold presets, an omitted role is resolved using declarations such as `semantic_id`. Exactly one signal must match. No match or multiple matches is an error; similar signal names are not a selection rule.

A role's requirements describe acceptable inputs: for example, charging current requires the expected type, unit, sign convention, and measurement location. These requirements are also called a semantic contract. Automatic resolution checks these declarations rather than guessing from CSV column names. An explicit mapping chooses the signal but does not waive its requirements.

<a id="完整最小例与扩展例"></a>
## Complete minimal and extended examples

These independent configurations use the included 0–4 s synthetic CAN input and contain all required sources, signals, and presets. Run `chronaxis run filename.yaml --output new-directory`.

| Feature | Minimal example | Extended example | Expected result |
|---|---|---|---|
| Charging periods | [preset-charge-minimal.yaml](../examples/preset-charge-minimal.yaml): mode 1 from 1–3 s, current 10 A; no voltage is bound, so only the charge is calculated by default | [preset-charge-energy.yaml](../examples/preset-charge-energy.yaml): adds 400 V, so energy (kWh) is also calculated by default, plus the totals over all charging periods | Activity [1,3); minimal charge 20/3600 Ah; extended also energy 8000/3600000 kWh, with totals equal to this period. |
| Fault context | [preset-fault-minimal.yaml](../examples/preset-fault-minimal.yaml): alarm rises at 1 s; select 1 s after | [preset-fault-context.yaml](../examples/preset-fault-context.yaml): select 1 s before and 2 s after; allow an initial alarm | Minimal [1,2), extended [0,3). Initial false means enabling `emit_initial` adds no event here. |
| Request/response | [preset-command-minimal.yaml](../examples/preset-command-minimal.yaml): request at 1 s, response at 2 s, explicit roles | [preset-command-automatic.yaml](../examples/preset-command-automatic.yaml): semantic declarations replace explicit bindings | Both produce one pair with a 1 s delay. |
| Threshold alarm | [preset-threshold-minimal.yaml](../examples/preset-threshold-minimal.yaml): temperatures 70, 85, 77, 75, 70 at one-second intervals | [preset-threshold-delay.yaml](../examples/preset-threshold-delay.yaml): 500 ms entry and exit waits | Minimal [1,3); extended [1.5,3.5). Both activities last 2 s. |

<a id="先准备来源和信号"></a>
## Prepare sources and signals

The complete [electrical-base.yaml](../examples/electrical-base.yaml) uses synthetic ASC frames and a DBC and analyzes the observed range. Its relevant signal definitions are reproduced below for reference; do not insert them twice. Dedicated examples above have their own fixed expected results; conceptual timelines below need not all occur in the shared teaching input.

There is one CAN source, so the signals need no repeated `source`. IDs and signal names come from the DBC, which also supplies types and units. The explicit 20 s validity is for sparse teaching records, not a recommended device setting.

```yaml
signals:                                 # Signals available to presets.
  - name: temperature                    # Name used by the threshold role.
    field:                               # Original CAN signal.
      frame_id: '0x11d'                  # Message ID from the DBC.
      signal: Temperature                # Case-sensitive DBC signal name.
    valid_for: 20s                       # Validity for this teaching input.
  - name: voltage                        # Voltage role candidate.
    field:                               # Original CAN signal.
      frame_id: '0x11f'                  # Message ID from the DBC.
      signal: Voltage                    # DBC signal name.
    valid_for: 20s                       # Validity for this teaching input.
    measurement_location: pack_terminal  # Actual measurement is at the pack terminals.
  - name: current                        # Current role candidate.
    field:                               # Original CAN signal.
      frame_id: '0x114'                  # Message ID from the DBC.
      signal: Current                    # DBC signal name.
    valid_for: 20s                       # Validity for this teaching input.
    measurement_location: pack_terminal  # Actual measurement location.
    sign_convention: positive_is_charge  # Positive values mean charging; no sign conversion.
  - name: mode                           # Integer operating-mode signal.
    field:                               # Original CAN signal.
      frame_id: '0x118'                  # Message ID from the DBC.
      signal: Mode                       # DBC signal name.
    valid_for: 20s                       # Validity for this teaching input.
  - name: request                        # Boolean request signal.
    field:                               # Original CAN signal.
      frame_id: '0x11a'                  # Message ID from the DBC.
      signal: Request                    # DBC signal name.
    valid_for: 20s                       # Validity for this teaching input.
    choices:                             # Input code to boolean value.
      - [0, false]
      - [1, true]
  - name: response                       # Boolean response signal.
    field:                               # Original CAN signal.
      frame_id: '0x11b'                  # Message ID from the DBC.
      signal: Response                   # DBC signal name.
    valid_for: 20s                       # Validity for this teaching input.
    choices:                             # Input code to boolean value.
      - [0, false]
      - [1, true]
```

<a id="先判断充电预设是否符合目标"></a>
## Check whether the charging preset matches your objective

`charge_session` combines three kinds of condition with "and" into one sustained condition: the state equals one of the given values, the charging current is compared with a threshold, and an extra condition holds. Each kind is optional, but at least one is required. After the conditions hold for `minimum_duration`, a charging period is confirmed; energy (kWh by default) and charge (Ah) are integrated for each period, and the totals over all periods are available. The table shows how common requirements are written. A name containing "charging" is not enough to choose this entry point; first check that these rules match your objective.

| Requirement | How to write it |
|---|---|
| Specified state, current > 5 A, duration >= 3 s | `mode_value: 1`, `current_min: 5`, `minimum_duration: 3s`; also declare the verified current direction and measurement location. |
| Current >= 10 A, including exactly 10 A | Add `current_comparison: ">="`. The default `>` excludes exactly 10 A. |
| Duration strictly > 60 s | `minimum_duration: 60s` and `duration_comparison: ">"`. Do not approximate with 60.1 s. |
| Several states mean charging, or states given as text | `mode_value: [2, 3]`; the DBC value-table text also works, for example `mode_value: 充电中`. The text must match the value table exactly; see [state codes and state text](signals.md#signal-state-text). |
| Another condition must also hold, such as an AC connection | `extra_condition: connection == 1`, written like a rule condition. |
| Current is negative while charging (positive while discharging) | Give the current signal `sign_convention: negative_is_charge`; the preset negates it internally and the results remain positive charged quantities. |
| Energy in Wh or J | `energy_unit: Wh` or `energy_unit: J`; kWh when omitted. |
| Integrate an explicit voltage × current formula with no direction/location requirement | Ordinary integral; it needs no extra semantic declarations merely to fit a preset. |

In the [energy example](../examples/preset-charge-energy.yaml), mode is 1, current 10 A, and voltage 400 V during 1–3 s. Threshold 5 A selects [1,3), and the energy is 400 × 10 × 2 = 8000 J = 0.002222… kWh. With threshold 10 A, the default `>` finds no qualifying interval; with `current_comparison: ">="` the period is selected again.

Each period starts at `onset` by default, that is, when the conditions first hold, including the part before the duration is reached; `selection_origin: confirmed` starts at confirmation instead. Choose a coverage requirement from the actual task; charging analysis does not automatically imply a 95% threshold.

<a id="充电时段charge_sessionparameters"></a>
<a id="充电时段-charge_session-parameters"></a>
## Preset parameter reference

<a id="preset-charge-parameters"></a>
### Charging periods: `charge_session.parameters`

[Complete example](#preset-charge-example).

`charge_session` is a `preset_type` value, not an additional parent key. These fields belong inside `presets[].parameters`. All may be omitted, but at least one charging condition is required (state, current threshold or extra condition).

| Field | Type | Required | Default | Values and purpose |
|---|---|---|---|---|
| `mode_value` | Integer, text or list | No | State not checked | States that mean charging: one value or a list, any one of which matches, for example `1` or `[2, 3]`. Write integer state codes or text from the DBC value table, for example `充电中`; `2` is a state code and the quoted `"2"` is text, which differ when the table's codes and texts disagree; see [quotes](signals.md#signal-state-text). Text must match the value table **exactly**, including letter case, spaces, full-width or half-width characters and punctuation; otherwise checking the configuration fails and shows the value-table spelling. If given, bind `mode` in `role_bindings`; if `mode` is bound, give this field. |
| `current_min` | Number | No | Current not checked | Charging current threshold in A, compared with the current taken as positive while charging (a charging-negative signal is negated first). |
| `current_comparison` | String | No | `">"` | How the current is compared: `">"` strictly greater, `">="` including the threshold itself. Requires `current_min`. |
| `extra_condition` | Expression string | No | None | An extra condition that must also hold, for example `connection == 1` for an AC connection. Written like `rules.condition`; it may only reference defined signals or derived names. |
| `minimum_duration` | Duration string | No | `"0s"` | How long the conditions must hold before a charging period is confirmed, for example `"3s"`. |
| `duration_comparison` | String | No | `">="` | How the duration is compared with `minimum_duration`: `">="` confirmed on reaching it, `">"` must exceed it. |
| `selection_origin` | String | No | `"onset"` | Where each period starts for the calculations: `"onset"` from the moment the conditions first hold, `"confirmed"` from the moment the duration is confirmed. |
| `energy_unit` | String | No | `"kWh"` | Energy output unit: `"kWh"`, `"Wh"` or `"J"`. The charge is always in Ah. |
| `compute_energy` | Boolean | No | `true` when the voltage role is bound | Whether to calculate charging energy (voltage × charging current integrated over time). |
| `compute_charge` | Boolean | No | `true` | Whether to calculate the charge (charging current integrated over time, in Ah). When both are false, only the charging periods are found. |
| `session_total` | Boolean | No | `false` | Whether to also give the sum of energy and charge over all charging periods, in the aggregation table; the totals include partial periods. Without `dataset.domain` the first and last observed times of the input are the statistics range: the total is complete when every period in that range is complete and the charging condition was always known, and "population incomplete" when a period is partial or the condition was ever unknown. The value is the sum of all periods found. |
| `minimum_coverage` | Number | No | `0` | Inclusive range 0–1. For example, 0.9 requires 90% coverage. Any required coverage below the threshold marks `coverage_status` as `indeterminate`; this does not itself discard a computed value. See [coverage](calculations.md). |
| `partial_policy` | String | No | Inherits `execution.partial_policy` | `report` keeps computable portions and marks incomplete data; `strict` returns null if required time is missing. Applies to the generated energy/charge calculations. See [examples](execution.md). |

For a preset named `"charge"`, the preset generates the rule `charge_activity`; with the charging-negative convention also `charge_charge_current` (the negated charging current); for energy `charge_power` and `charge_energy`; for the charge `charge_charge`; and with `session_total: true` the aggregations `charge_energy_total` and `charge_charge_total`. A different instance name changes the generated prefix.

<a id="故障前后数据fault_contextparameters"></a>
<a id="故障前后数据-fault_context-parameters"></a>
<a id="preset-fault-parameters"></a>
### Fault context: `fault_context.parameters`

[Complete example](#preset-fault-example).

These fields belong inside `presets[].parameters`, with `preset_type: fault_context`.

| Field | Type | Required | Default | Meaning |
|---|---|---|---|---|
| `pre` | Nonnegative duration string | No | `0s` | Context before fault onset. A fault at 10 s with `2s` begins selection at 8 s. |
| `post` | Nonnegative duration string | No | `0s` | Context after fault onset. At least one of pre/post must be positive. `3s` in the example selects up to, but not including, 13 s. |
| `emit_initial` | Boolean | No | `false` | False does not treat an initially active alarm as a new fault. True emits an initial fault point and its context window. |
| `alarm_condition` | Expression string | When given, do not bind the alarm role | None (use the alarm role) | Alarm condition, written like a [rule condition](rules.md); it may reference only defined signals or derived names. Each change from false to true counts as one fault. |

The preset generates `<name>_alarm` as a rising-edge rule and `<name>_context` as a window. Windows from neighboring faults remain separate and are not automatically merged.

<a id="preset-fault-condition"></a>
**Detect faults with a condition.** The alarm role takes only a Boolean signal, so a DBC fault bit needs `dtype: bool` and `choices`. To use fault levels or fault codes, write `alarm_condition` in parameters instead of the alarm role (write only one of the two). For `fault_level >= 2`, a rise from 1 to 2 or from 0 straight to 3 counts once; changes between 2 and 3 do not count again; after falling below 2, the next rise to 2 or more counts again.

<a id="请求与响应command_responseparameters"></a>
<a id="请求与响应-command_response-parameters"></a>
<a id="preset-command-parameters"></a>
### Request/response: `command_response.parameters`

[Complete example](#preset-command-example).

These fields belong inside `presets[].parameters`, with `preset_type: command_response`.

| Field | Type | Required | Default | Meaning |
|---|---|---|---|---|
| `min_delay` | Nonnegative duration string | No | `0s` | Earliest allowed response delay. Zero permits response at the request timestamp. |
| `max_delay` | Duration string | Yes | None | Latest allowed response, not less than `min_delay`. A response exactly at the deadline succeeds. |
| `emit_initial` | Boolean | No | `false` | True permits an initial point independently for initially true request and response signals; false permits neither. |
| `max_pending` | Positive integer | No | `65536` | Maximum simultaneous pending requests. Exceeding it raises an error rather than dropping the oldest request. Choose it from expected concurrency and resource budgets. |
| `request_condition` | Expression string | When given, do not bind the request role | None (use the request role) | Request condition, written like a rule condition. Each change from false to true counts as one request, for example `gear_request == 3`. |
| `response_condition` | Expression string | When given, do not bind the response role | None (use the response role) | Response condition, for example `gear_actual == 3`. One side may use a condition while the other keeps a Boolean signal. |

Generated nodes are `<name>_request`, `<name>_response`, and `<name>_pair`. See [sequences](sequences.md) for queuing, missing data, and timeout behavior.

<a id="preset-command-condition"></a>
**Detect requests and responses with conditions.** The request and response roles take only Boolean signals; for numbers such as the requested and actual gears, write request_condition and response_condition instead of the roles. Example: the requested gear becomes 3 at 1 s and the actual gear at 3 s; with `max_delay: 5s` the pair succeeds with a 2 s delay.

<a id="超阈值时段threshold_excursionparameters"></a>
<a id="超阈值时段-threshold_excursion-parameters"></a>
<a id="preset-threshold-parameters"></a>
### Threshold alarms: `threshold_excursion.parameters`

[Complete example](#preset-threshold-example).

These fields belong inside `presets[].parameters`, with `preset_type: threshold_excursion`.

| Field | Type | Required | Default | Meaning |
|---|---|---|---|---|
| `unit` | String | No | Bound signal's unit | Threshold unit; it must exactly match the signal unit. Usually omit it for a signal already declared in `degC`. |
| `enter_threshold` | Number | Yes | None | For alarms above, enter when the value is at least this threshold; it must be greater than `exit_threshold`, for example 80. With `direction: below`, enter when the value is at most this threshold; it must be less than `exit_threshold`. |
| `exit_threshold` | Number | Yes | None | For alarms above, clear when the value is at most this threshold, for example 75; between 75 and 80, retain known state. For alarms below, clear when the value is at least this threshold. |
| `enter_delay` | Nonnegative duration string | No | `0s` | Continuous entry-condition wait; zero confirms immediately. |
| `exit_delay` | Nonnegative duration string | No | `0s` | Continuous exit-condition wait; zero clears immediately. |
| `direction` | String | No | `above` | `above`: alarm on high values. `below`: enter when the value is at most `enter_threshold` and clear when it is at least `exit_threshold`; `enter_threshold` must be less than `exit_threshold`. |

Numeric thresholds must be finite: NaN and Infinity are invalid. Durations support `ns`, `us`, `ms`, and `s`, such as `200ms`. See [configuration conventions](configuration.md).

<a id="preset-threshold-below"></a>
**Alarms below a threshold.** For undervoltage, low state of charge or low temperature, write `direction: below`. Example: with voltages of 400, 300, 290, 310, 330, 360, 280 and 400 V at one-second steps, `direction: below`, enter 300 and exit 350 give two periods, [1,5) s and [6,7) s: the voltage reaches 300 at 1 s and 360 at 5 s, then 280 at 6 s and 400 at 7 s.

<a id="preset-role-requirements"></a>
<a id="各角色的要求"></a>
## Role requirements

Each mapping value is a string containing an existing signal name, such as `current: pack_current`. Roles select declared signals; they do not introduce extra input columns.

| Preset | Role | When required | Signal requirements | `semantic_id` for automatic lookup |
|---|---|---|---|---|
| `charge_session` | `mode` | When `mode_value` is given | `int64`, `uint64` or `enum`; unit not checked | `battery.mode` |
| `charge_session` | `current` | Always | `float64`; A; `sign_convention` `positive_is_charge` or `negative_is_charge`; `measurement_location: pack_terminal` | `battery.current` |
| `charge_session` | `voltage` | When energy is calculated (by default whenever voltage is bound); an explicitly supplied binding is checked even otherwise | `float64`; V; `measurement_location: pack_terminal` | `battery.voltage` |
| `fault_context` | `alarm` | Unless `alarm_condition` is given | `bool`; unit `"1"` | `fault.alarm` |
| `command_response` | `request` | Unless `request_condition` is given | `bool`; unit `"1"` | `command.request` |
| `command_response` | `response` | Unless `response_condition` is given | `bool`; unit `"1"` | `command.response` |
| `threshold_excursion` | `signal` | Explicit mapping required | `int64`, `uint64`, or `float64`; unit equals `parameters.unit` | No automatic lookup |

Automatic lookup also requires `semantic_contract_version` to be the string `"1"`. Explicit bindings need neither semantic field but still undergo type, unit, and other role checks.

Every role signal requires a positive resolvable validity duration and `backward_hold`. Explicit `valid_for` takes precedence; otherwise it is three times that signal's `period` or its DBC message period. Each role resolves its own period, not the driver's. If held values are needed and no period is available, supply validity explicitly. The latest valid value is held until `valid_for` expires. Missing, nonfinite, and out-of-range values remain subject to quality checks; presets cannot bypass them.

`positive_is_charge` means positive current is charging and `negative_is_charge` means negative current is charging (the charging preset negates it before comparing with the threshold and integrating); `pack_terminal` means measured at the battery pack terminals. Declarations do not replace checking actual wiring, calibration, and units; `sign_convention` only states the direction and does not change the signal values. See [conversion limits](signals.md#signal-conversion).

<a id="业务声明何时填写如何取得"></a>
<a id="业务声明-何时填写-如何取得"></a>
## When to provide semantic declarations

| Use | `semantic_id` | `semantic_contract_version` | Other requirements |
|---|---|---|---|
| Ordinary rules/calculations | Optional | Optional | Expressions refer to `name`. |
| Explicit preset `role_bindings` | Optional | Optional | Still meet role type, unit, direction, location, and validity requirements. |
| Omitted role, resolved automatically | Role-specific string from the table, such as `command.request` | String `"1"` from this release's role definition | Exactly one signal must satisfy all requirements; zero or multiple candidates raise `PlanValidationError`. |
| `threshold_excursion` | Not used for role lookup | Not used for role lookup | Explicit `signal` role required. |

For automatic request/response lookup, add `semantic_id: command.request` and `semantic_contract_version: "1"` to the request signal, and `command.response` / `"1"` to the response. They select signals under this page's request/response role rules; `"1"` numbers that role agreement. The file still uses `config_version: 4`; presets themselves have no version field.

Optional semantic text on original `signals` may be omitted or null. If `semantic_contract_version` is provided, `semantic_id` must also be provided. Optional semantic text on `derived` must be omitted or nonempty, not null. Derived semantic declarations describe results but do not make them candidates for preset roles in this release. Explicit role bindings also select only original `signals`. See [derived fields](expressions.md).

<a id="请求响应"></a>
## Preset examples

<a id="preset-command-example"></a>
### Request/response example

[Parameter reference](#preset-command-parameters).

Add or replace the root `presets` section in [electrical-base.yaml](../examples/electrical-base.yaml). This fragment includes its parent key; do not place that key inside the preset list.

```yaml
presets:                           # Predefined combinations of analysis nodes.
  - name: cmd                      # Prefix for generated node names.
    role_bindings:                 # Select existing signals for each role.
      request: request             # Previously defined boolean request.
      response: response           # Previously defined boolean response.
    parameters:                    # Parameters for command_response.
      max_delay: 2s                # Inclusive maximum response delay.
    preset_type: command_response  # Request/response preset.
```

This generates `cmd_request`, `cmd_response`, and `cmd_pair`. Setting `emit_initial: true` permits initially true values on both ends. Do not define ordinary rules with those same names. See [sequences](sequences.md) for pairing and missing data.

<a id="阈值报警和总持续时间"></a>
<a id="preset-threshold-example"></a>
### Threshold alarms and total duration

[Parameter reference](#preset-threshold-parameters).

Add or replace the root `presets` section in the electrical base:

```yaml
presets:                              # Predefined analysis nodes.
  - name: hot                         # Prefix for generated names.
    role_bindings:                    # Explicit signal selection is required here.
      signal: temperature             # Previously defined numeric signal.
    parameters:                       # Threshold and recovery requirements.
      enter_threshold: 80             # Enter at or above 80.
      exit_threshold: 75              # Clear at or below 75.
    preset_type: threshold_excursion  # Hysteresis alarm preset.
```

This example is the default alarm above: value >= 80 to enter and <= 75 to exit, with entry strictly above exit. For a low-value alarm write `direction: below`; see [alarms below a threshold](#preset-threshold-below). This example uses degC for both input and analysis. You can convert a signal using registered unit relationships, such as degC to K. Preset thresholds must then use the converted signal unit and values, not the original Celsius numbers.

It generates `hot_activity` and `hot_duration`. Read per-activity durations through `iter_calculations()`. The total is in `result.metadata.threshold_durations`, or `run.threshold_durations` in the published `run_manifest_<timestamp>.json`. The public summary uses `value` and `unit`, with unit always `s`; it does not duplicate the duration in nanoseconds.

| Observation | Total-duration result | Reason |
|---|---|---|
| 85 for 3 s, 77 for 6 s, then clears at 75 | 9 s, `complete` | Alarm state is known throughout. |
| Two alarms lasting 2 and 4 s with complete normal data between | 6 s, `complete` | Sum the two activities, excluding the gap. |
| Known non-alarm throughout | 0 s, `complete` | No alarm was observed. |
| First 3 s at 77, then 85 until 9 s | `value=6`, `unit=s`, `status=partial` | Initial state is unknown; only six known alarm seconds are counted. |
| Only 77 throughout, with no preceding known state | None, `indeterminate` | Unknown is not zero. |
| No valid observation interval, such as a single isolated timestamp | None, `no_observation` | There is no duration to summarize. |

For nine observed seconds with the first three unknown and the last six definitely in alarm, the public summary has five fields:

| Field | Example | Meaning |
|---|---|---|
| `preset_id` | `hot` | Preset instance producing the summary. |
| `rule_id` | `hot_activity` | Generated activity rule. |
| `value` | `6.0` | Known accumulated alarm seconds, not a complete total for all nine seconds. |
| `unit` | `s` | Unit of `value`, always seconds. |
| `status` | `partial` | Some intervals are unknown; retain this status when reading the value. |

Ordinary calculation `partial_policy` and the preset total summary are separate interfaces. The preset summary provides only the fields in the table above. In [preset-threshold-partial.yaml](../examples/preset-threshold-partial.yaml), 77 during 0–1 s leaves the preceding alarm state unknown, while 1–3 s is known alarm: `value=2.0`, `status=partial`.

A confirmation wait can also make the initial state unknown. In [preset-threshold-delay.yaml](../examples/preset-threshold-delay.yaml), `exit_delay` is 500 ms: the initial 70°C does not establish a confirmed non-alarm state until 0.5 s. The activity [1.5,3.5) is complete and its per-activity result is 2 s / `complete`, but the session total is 2 s / `partial` because the first 0.5 s is unknown. These statuses describe different ranges.

The summary covers actual observation. If analysis requests through 12 s but the log ends at 9 s, also inspect the manifest's observed range. The summary does not prove there was no alarm during 9–12 s.

<a id="充电与故障前后文"></a>
<a id="preset-charge-example"></a>
### Charging activities and energy example

[Parameter reference](#preset-charge-parameters).

The fragment below requires mode 1, current strictly above 5 A and a continuous duration of at least 3 s; with voltage bound, energy (kWh) and charge (Ah) are calculated for each period by default. Replace the electrical base's root `presets` section:

```yaml
presets:                         # Predefined analysis nodes.
  - name: charge                 # Prefix for generated names.
    role_bindings:               # Existing signals fulfilling the role requirements.
      mode: mode                 # Integer charging-mode signal.
      current: current           # Current in A, charging-positive at pack terminals.
      voltage: voltage           # Voltage in V at pack terminals.
    parameters:                  # Charging requirements.
      mode_value: 1              # State meaning charging: code or exact value-table text.
      current_min: 5             # Strict lower current threshold in A.
      minimum_duration: 3s       # Minimum continuous qualifying duration.
    preset_type: charge_session  # Charging-period preset.
```

The complete runnable [preset-charge-energy.yaml](../examples/preset-charge-energy.yaml) also writes `session_total: true`. The event table has one charging period [1, 3); `demo_preset_energy` is 0.0022222222222222222 kWh (400 V × 10 A × 2 s = 8000 J) and `demo_preset_charge` is 0.005555555555555556 Ah (10 A × 2 s), both complete. In the aggregation table `demo_preset_energy_total` and `demo_preset_charge_total` equal this period; this example declares no `dataset.domain`, so the observed range is used and the totals are complete.

**State text must match the value table exactly.** A DBC value table maps state codes to text, for example code 2 to “充电中” in a charging-state signal. `mode_value: 2` and `mode_value: 充电中` give the same result. Text such as “充电中 ” (an extra space), “Charging” instead of “charging”, or a full-width instead of a half-width character fails the configuration check, which lists the available text and shows the exact spelling from the value table. The program does not match approximately.

<a id="preset-fault-example"></a>
### Fault-context window example

[Parameter reference](#preset-fault-parameters).

`fault_context` instead selects data around fault onset. A fault at 10 s with `pre: 2s` and `post: 3s` selects 8–13 s. If the log does not cover that entire range, results describe the observed portion. It does not measure the duration of the fault; use `condition_duration` or `hysteresis` for that.

See [presets](../reference/chronaxis.presets.md) and [preset models](../reference/chronaxis.planning.preset_models.md) for lower-level types and generated fields (Chinese implementation references). Complete runnable inputs are linked from [examples](examples.md).

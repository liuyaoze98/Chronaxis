<a id="事件检测规则"></a>
# Event detection rules

Rules turn signal values into events. A **point event** has a timestamp, such as a button being pressed. An **activity event** has a start, end, and duration, such as a nine-second temperature alarm. Define rules in the `rules` list. Windows and calculations refer to each rule by its `name`.

Unless stated otherwise, examples use the default `actual` interval. With `fixed` or `dbc`, sustained-condition confirmation, waiting deadlines, change windows, and pairing `delay_ns` use the selected period. Original timestamps and signal expiry still use actual time. See the [three duration bases](intervals.md#timing-basis).

<a id="规则类型选择"></a>
## Choose a rule type

Every rule requires [`name`](#rule-id) and [`rule_type`](#rule-rule_type). Required fields have no default; omission is an error. Optional fields use the listed defaults. Unlisted fields are rejected. Each rule's detailed table below explains its fields; click a field name in this table to jump to its entry.

| `rule_type` | Required fields | Optional fields and defaults | Use it for |
|---|---|---|---|
| [`condition_duration`](#rule-duration) | [`condition`](#duration-condition); with a [`minimum_duration`](#duration-duration) greater than 0 also `duration_comparison`, and [`selection_origin`](#duration-selection-origin) when a calculation or an edit's `when` references the rule | [`minimum_duration="0s"`](#duration-duration); without a threshold `duration_comparison=">="` and `selection_origin="onset"` | Record an activity after a condition remains true for a required duration. |
| [`rising_edge`](#rule-rising_edge) | [`condition`](#rising_edge-condition) | [`emit_initial: false`](#rising_edge-emit-initial) | Record the instant a button changes from released to pressed. |
| [`falling_edge`](#rule-falling_edge) | [`condition`](#falling_edge-condition) | [`emit_initial: false`](#falling_edge-emit-initial); true is forbidden | Record the instant a button changes from pressed to released. |
| [`start_only`](#rule-start-only) | [`condition`](#start-only-condition), [`window_duration`](#start-only-window-duration) | [`emit_initial: false`](#start-only-emit-initial) | Trigger a fixed capture interval and suppress further triggers during it. |
| [`debounce`](#rule-debounce) | [`condition`](#debounce-condition) | [`enter_delay: 0s`](#debounce-enter-delay), [`exit_delay: 0s`](#debounce-exit-delay) | Ignore short true/false fluctuations and change activity state only after a wait. |
| [`hysteresis`](#rule-hysteresis) | [`enter_condition`](#hysteresis-enter-condition), [`exit_condition`](#hysteresis-exit-condition) | [`enter_delay: 0s`](#hysteresis-enter-delay), [`exit_delay: 0s`](#hysteresis-exit-delay) | Start an alarm at 80, clear it at 75, and retain the previous state between them. |
| [`start_end`](#rule-start-end) | [`start_condition`](#start-end-start-condition), [`end_condition`](#start-end-end-condition) | [`timeout: null`](#start-end-timeout), [`emit_initial: true`](#start-end-emit-initial) | Start on a start signal, finish on an end signal, optionally limit the wait. |
| [`window_delta`](#rule-window-delta) | [`signal`](#window-delta-signal), [`window`](#window-delta-window), [`direction`](#window-delta-direction), [`threshold`](#window-delta-threshold) | [`monotonic: false`](#window-delta-monotonic), [`coverage_policy: full`](#window-delta-coverage-policy), [`emit_initial: false`](#window-delta-emit-initial), [`retrigger: edge`](#window-delta-retrigger) | Record a point when voltage rises by at least 5 V over the last 4 s. |
| [`transition`](#rule-transition) | One of [`from_condition`](#transition-from-condition) and [`from_no_data`](#transition-from-no-data); one of [`to_condition`](#transition-to-condition) and [`to_no_data`](#transition-to-no-data) | [`from_minimum_duration: 0s`](#transition-from-duration), [`to_minimum_duration: 0s`](#transition-to-duration) | Count a state only when it goes straight from 00 to AA, not through another value; optionally require a hold before and after, or detect a frame that is lost and returns. |

<a id="每种规则的完整案例"></a>
## Complete examples for every rule

Each file contains its own synthetic input, source, and signals, and only the fields needed for that example. Run `chronaxis run filename.yaml --output new-directory`. Expected times below come from each linked input, not from the shared teaching file later on this page.

| Feature | Minimal configuration | Extended configuration | Independent expected result |
|---|---|---|---|
| `condition_duration` | [Minimal](../examples/rule-condition_duration-minimal.yaml) | [Extended](../examples/rule-condition_duration-extended.yaml) | Minimal activity [1,6), confirmed at 3 s. Extended integrates only [3,6): 10 W × 3 s = 30 J. |
| `rising_edge` | [Minimal](../examples/rule-rising_edge-minimal.yaml) | [Extended](../examples/rule-rising_edge-extended.yaml) | Point at 1 s. Extended selects [1,2) and returns 10 J. |
| `falling_edge` | [Minimal](../examples/rule-falling_edge-minimal.yaml) | [Extended](../examples/rule-falling_edge-extended.yaml) | Point at 5 s. Extended selects [5,6) and returns 10 J. |
| `start_only` | [Minimal](../examples/rule-start_only-minimal.yaml) | [Extended](../examples/rule-start_only-extended.yaml) | Points at 1 and 6 s. Extended creates [1,6) and [6,11); the trigger at 3 s is suppressed. |
| `debounce` | [Minimal](../examples/rule-debounce-minimal.yaml) | [Extended](../examples/rule-debounce-extended.yaml) | Minimal activity [1,5). Extended waits 2 s to enter and 3 s to exit: [3,8). |
| `hysteresis` | [Minimal](../examples/rule-hysteresis-minimal.yaml) | [Extended](../examples/rule-hysteresis-extended.yaml) | Minimal activity [1,6). Extended waits 1 s for both transitions: [2,7). |
| `start_end` | [Minimal](../examples/rule-start_end-minimal.yaml) | [Extended](../examples/rule-start_end-extended.yaml) | Minimal closes normally at [1,5). Extended times out after 2 s: [1,3). |
| `window_delta` | [Minimal](../examples/rule-window_delta-minimal.yaml) | [Extended](../examples/rule-window_delta-extended.yaml) | Minimal suppresses the first already-matching complete window and triggers at 12 s. Extended enables initial emission and monotonic checking, triggering at 4 and 12 s. |
| `transition` | [Example configuration](../examples/transition/analysis.yaml) | The same file holds four transition rules | Direct jump at 2 s; with 2 s holds before and after the result is [0,4); lost at 12 s, back at 13 s |
| Time in conditions | [Example configuration](../examples/time-conditions.yaml) | The same file holds five rules | The activity after 15:59:13 starts at 15:59:13; the one before 15:59:21 ends at 15:59:21 (ended); a period across midnight written with "or" gives two parts; see [Time in rules](#rule-time-conditions) |

[rule_examples.py](../examples/rule_examples.py) checks the 18 rule/derived examples against independent expectations. Run `python rule_examples.py --output new-directory` to check event boundaries, confirmation times, timeout status, selected windows, and integrals.

The `transition` example is not part of that script; its data, configuration and actual results are in [State transitions](#rule-transition). Neither is the time-condition example; see [Time in rules](#rule-time-conditions).

Each section also has a **character timeline figure** that marks which part of the time axis each parameter of the rule covers. All figures read the same way: the first row `time_s` is the time in seconds, one cell per second; the rows below are signal values and condition truth, `T` for true and `-` for false; a row with `|<- … ->|` marks the time range one parameter covers; `^` points at the start, confirmation, end or trigger of an event, and `x` at a moment that is ignored.

<a id="先准备来源和信号"></a>
## Prepare sources and signals

The complete [teaching-base.yaml](../examples/teaching-base.yaml) references synthetic ASC frames and a DBC, and analyzes the entire observed range. Its relevant signal definitions are shown below for reference; do not insert them a second time. Conceptual timelines in individual sections illustrate that rule's behavior. Use the dedicated examples above for fixed, runnable expected results.

There is one CAN source, so individual signal definitions need no repeated `source`. IDs and signal names come from the included DBC; types and units are inferred. The explicit 20 s validity keeps sparse teaching records valid between updates and is not a recommended setting for a real device.

```yaml
signals:                     # Signals used by the rule examples.
  - name: temperature        # Name referenced in expressions.
    field:                   # Original CAN signal.
      frame_id: '0x11d'      # Message ID from the DBC.
      signal: Temperature    # Case-sensitive DBC signal name.
    valid_for: 20s           # Validity for these sparse teaching records.
  - name: power              # Power alias.
    field:                   # Original CAN signal.
      frame_id: '0x100'      # Message ID from the DBC.
      signal: Power          # DBC signal name.
    valid_for: 20s           # Validity for this example.
  - name: voltage            # Voltage alias.
    field:                   # Original CAN signal.
      frame_id: '0x11f'      # Message ID from the DBC.
      signal: Voltage        # DBC signal name.
    valid_for: 20s           # Validity for this example.
  - name: button_pressed     # Boolean button state.
    field:                   # Original CAN signal.
      frame_id: '0x113'      # Message ID from the DBC.
      signal: ButtonPressed  # DBC signal name.
    valid_for: 20s           # Validity for this example.
    choices:                 # Input code to analysis value.
      - [0, false]
      - [1, true]
  - name: start_signal       # Boolean start state.
    field:                   # Original CAN signal.
      frame_id: '0x11c'      # Message ID from the DBC.
      signal: StartSignal    # DBC signal name.
    valid_for: 20s           # Validity for this example.
    choices:                 # Input code to analysis value.
      - [0, false]
      - [1, true]
  - name: end_signal         # Boolean end state.
    field:                   # Original CAN signal.
      frame_id: '0x117'      # Message ID from the DBC.
      signal: EndSignal      # DBC signal name.
    valid_for: 20s           # Validity for this example.
    choices:                 # Input code to analysis value.
      - [0, false]
      - [1, true]
```

<a id="所有规则共用的填写方式"></a>
## Common fields and conventions

The field tables on this page are relative to `rules[]`, for example `rules[].name`. Fields belonging to nested objects are identified explicitly. Do not place these fields directly at the configuration root.

| Field | Type | Required / default | Purpose |
|---|---|---|---|
| <a id="rule-id"></a>`name` | String | Required; no default | Unique rule name, such as `hot`. A window using `rule: hot` selects events produced by this rule. |
| <a id="rule-rule_type"></a>`rule_type` | String | Required; no default | Detection algorithm from the table above. |
| <a id="rule-time-source"></a>`time_source` | String: the `name` of a source in `sources` | Required when a condition compares [time](#rule-time-conditions) and the signals of the conditions come from several sources, or a condition has only time while the configuration has several sources. Otherwise omit it: the source of the signals in the conditions is used, which is the only source when there is one. Writing it on a rule whose conditions have no time is an error; `window_delta` does not take it | The source whose recorded times `time`, `elapsed` and `time_of_day` follow: the recording the user means by "at 15:59" or "seconds after the start". |

Names start with an English letter or underscore, followed by letters, digits, or underscores, for example `hot_1`. Python keywords, `abs`, and `isclose` are reserved. Rule, window, and calculation names must be unique within one plan.

Time-dependent rules may define an `interval`; omission inherits `intervals.default`. Pure rising and falling edges reject `interval`; so does a `transition` without hold durations, and a `transition` with hold durations counts recorded time only (see [Limits](#transition-limits)). See [calculation intervals](intervals.md).

A condition is a boolean expression such as `temperature >= 80`. The name must already exist in `signals` or `derived`. Numeric signals require a comparison; `temperature` alone is not a condition. A declared boolean signal such as `button_pressed` can be used directly. A condition may be true, false, or unknown because a value is missing, expired, or cannot be calculated. Unknown is not false: unknown → true does not prove a false → true transition occurred. See [expressions](expressions.md) for all operators.

A condition can also include time: `temperature >= 80 and time >= "2026-07-03 15:59:13"` looks only after 15:59:13, and `elapsed >= 600` only 10 minutes after the recording started. The writings are in [Time in conditions](expressions.md#time-conditions), and a complete example is in [Time in rules](#rule-time-conditions) on this page. Every condition field of every rule supports it, except `window_delta`, which has no condition field.

Examples use synthetic degC temperatures, V voltages, and boolean switches. Unless a gap is mentioned, values remain valid between records and observation continues through the example's end. Actual input validity comes from `valid_for`. Each fragment below includes its parent key and replaces the corresponding root section of `teaching-base.yaml`; do not nest a `rules` key inside a rule list item.

Durations are strings using `ns`, `us`, `ms`, or `s`, such as `500ms` or `2s`. A bare number `2` is invalid; write one minute as `60s`, not `1min`. Nonnegative durations allow `0s`; positive durations must convert to at least one integer nanosecond. Lower-level typed Python fields ending in `_ns` take integers, for example 2000000000 for 2 s. YAML uses `true`, `false`, and `null`; Python uses `True`, `False`, and `None`. Expressions inside strings have their own syntax. See [configuration language](configuration-language.md).

<a id="rule-duration"></a>
<a id="持续条件检测-condition_duration"></a>
## Sustained conditions: `condition_duration`

To record temperature remaining at least 80 for 2 s, add or replace the root `rules` section in [teaching-base.yaml](../examples/teaching-base.yaml):

```yaml
rules:                             # Event detection rules.
  - name: hot                      # Name used by windows and calculations.
    condition: temperature >= 80   # Condition that must remain true.
    duration_comparison: ">="      # Include the threshold; use > for strictly longer.
    minimum_duration: 2s           # Required continuous duration.
    rule_type: condition_duration  # Sustained-condition detector.
```

| Field | Type | Required / default | Meaning and allowed values |
|---|---|---|---|
| <a id="duration-condition"></a>`condition` | String | Required | Boolean expression using defined signals. Here temperature >= 80 is true; below 80 is false. It may include [time comparisons](#rule-time-conditions). |
| <a id="duration-duration"></a>`minimum_duration` | Duration string | Optional; `0s` | Nonnegative minimum continuous duration. `2s` rejects a 1.9 s activity; `0s` with `>=` removes the wait; `>` still requires a positive duration. |
| `duration_comparison` | String | Required when `minimum_duration` is greater than 0; may be omitted without a threshold, defaulting to `>=` | `>=` includes the threshold; `>` requires strictly longer. Exactly 60 s satisfies only `>=`; 60.000000001 s satisfies both. For “over 60 s”, use `>` rather than changing the threshold to 60.1 s. |
| <a id="duration-selection-origin"></a>`selection_origin` | String | Required when `minimum_duration` is greater than 0 (or the comparison is `>`) and a calculation's `scope.rule` or an edit's `when: {rule}` references the rule; may be omitted without a threshold, defaulting to `onset`; optional when no calculation or edit references the rule | `onset` includes the confirmation wait in event calculations; `confirmed` starts calculation at confirmation. |

<a id="selection_origin事件计算的起点"></a>
<a id="selection_origin-事件计算的起点"></a>
With a `minimum_duration` greater than 0, omitting `duration_comparison` produces a missing-field error when loading the configuration. Choose `">="` to include the threshold or `">"` to require strictly longer; the program does not choose this business rule for you.

Without a threshold (`minimum_duration` omitted or `"0s"`), all three fields may be omitted: an activity starts as soon as the condition holds, the confirmation time equals the start, and `onset` and `confirmed` give the same result, so `">="` and `"onset"` are used. For example, to find discharging periods by “current is positive” and integrate their energy, the rule needs only `name`, `rule_type` and `condition`. `config resolve --defaults` writes out the values used; the run manifest and the `Statistics start (s)` column of the result table still record the statistics start.

<a id="figure-condition-duration"></a>
**Figure: what each parameter covers.** Data from the [extended example](../examples/rule-condition_duration-extended.yaml): temperature is 70 at 0 s, 80 from 1 to 5 s, and 70 from 6 s; `minimum_duration: 2s`.

```text
time_s  0    1    2    3    4    5    6    7
temp    70   80   80   80   80   80   70   70
cond    -    T    T    T    T    T    -    -
             |<- 2 s ->|
             ^         ^              ^
             Start     Confirmed      End
             |<------- onset -------->|
                       |<-confirmed-->|
```

- The `cond` row is the truth of `condition` (`temperature >= 80`) at each moment.
- The `2 s` range is `minimum_duration`: the condition holds from 1 s, reaches 2 s in a row, and is confirmed at 3 s (`Confirmed`). A condition that turns false earlier is not recorded; whether exactly 2 s counts is decided by `duration_comparison`.
- The activity runs from `Start` (1 s) to `End` (6 s, when the condition turns false), 6 s not included.
- The two bottom rows are the ranges chosen by `selection_origin`: per-event statistics start at `Start` with `onset`, and at `Confirmed` with `confirmed`.

### Strictly longer than a duration

`minimum_duration: 60s` with `duration_comparison: ">"` requires strictly more than 60 continuous seconds. The start of statistics comes from `selection_origin`: `onset` integrates the entire qualifying activity, and `confirmed` starts at confirmation.

With 1 ns time precision, actual mode confirms at the first representable instant after 60 s. Fixed/DBC mode advances only on selected messages: exactly 60 s does not qualify, and confirmation waits for the record that takes accumulation beyond 60 s. Continuous file boundaries do not reset the candidate, but invalid updates and expired validity still interrupt continuity.


### `selection_origin`: where an event calculation starts

Suppose temperature reaches 80 at 1 s, remains at or above 80 through 3 s, and falls below 80 at 6 s. The activity meets its 2 s requirement at 3 s, its **confirmation time**.

| Setting | Selected calculation range | Energy at a constant 10 W |
|---|---|---|
| `onset` | 1–6 s, including the confirmation wait: 5 s | 50 J |
| `confirmed` | 3–6 s, excluding the wait: 3 s | 30 J |

The field is required when a calculation's `scope.rule` or the `when: {rule}` of a frame edit (see [Editing while a condition holds](frame-edit.md#edit-when)) references the rule, because the two choices give different results and edit different frames; omitting it fails validation. Rules that no calculation or edit references may omit it. Write `selection_origin: confirmed` to change the calculation start. It does not change the condition that qualifies the activity.

Replace the root `rules` and `calculations` sections of the teaching base with:

```yaml
rules:                             # Detection rules.
  - name: hot                      # Rule selected by the calculation below.
    condition: temperature >= 80   # Required condition.
    selection_origin: confirmed    # Exclude the confirmation wait from calculations.
    duration_comparison: ">="      # Include the threshold; use > for strictly longer.
    minimum_duration: 2s           # Require two continuous seconds.
    rule_type: condition_duration  # Sustained-condition detector.
calculations:                      # Requested results.
  - name: hot_energy               # Calculation name.
    expr: power                    # Previously defined power signal in W.
    operation: integral            # Accumulate energy in J.
    scope:                         # Calculate once for each activity.
      rule: hot                    # Select activities from this rule.
```

For the timeline above, this returns 30 J; changing `confirmed` to `onset` returns 50 J. Both use the same 2 s qualification requirement.

A separate window that includes 1 s before and after the activity spans 0–7 s. `selection_origin` does not change that window: it still follows the activity's actual boundaries. See [activity context and energy](windows.md#activity-context-example).

If the condition starts at 1 s and ends exactly at 3 s, it still qualifies under this example's explicit `>=`. `onset` selects [1,3). With `confirmed`, confirmation and end coincide, so time calculations return null with a zero-length-range reason.

A confirmed activity closes normally when the condition becomes false. Missing or expired input closes it as a data interruption. If the condition remains true when observation ends, the result indicates that observation ended before the activity's actual end was known.

<a id="rule-rising_edge"></a>
<a id="上升沿检测-rising_edge"></a>
## Rising edges: `rising_edge`

Replace the teaching base's root `rules` with:

```yaml
rules:                         # Detection rules.
  - name: pressed              # Point-event rule name.
    condition: button_pressed  # Previously defined boolean signal.
    rule_type: rising_edge     # Detect false-to-true transitions.
```

| Field | Type | Required / default | Meaning |
|---|---|---|---|
| <a id="rising_edge-condition"></a>`condition` | String | Required | Boolean signal name or condition; detect false → true. It may include [time comparisons](#rule-time-conditions). |
| <a id="rising_edge-emit-initial"></a>`emit_initial` | Boolean | Optional; `false` | `true` emits a point when the first known initial value is true; `false` does not. Recovery after a later gap is not another initial observation. |

For false at 0 s, true at 1 and 2 s, false at 3 s, and true at 4 s, the points are 1 and 4 s. If the first value at 0 s is true, only `emit_initial: true` emits at 0 s. Missing → true is not an observed press. A condition that remains true does not emit on every record.

<a id="figure-rising-edge"></a>
**Figure: when the point is recorded.** Data from the [extended example](../examples/rule-rising_edge-extended.yaml): the button is 0 at 0 s, 1 from 1 to 4 s, and 0 from 5 s.

```text
time_s  0    1    2    3    4    5    6
button  0    1    1    1    1    0    0
cond    -    T    T    T    T    -    -
             ^
             point: false -> true

first known value is already true:
time_s  0    1    2
cond    T    T    -
        ^
        point only if emit_initial: true
```

- A point is recorded at the moment the condition turns from false to true (1 s); staying true records nothing more.
- The lower part shows a recording that starts with the condition already true: no change from false to true was seen, so a point is recorded at the first known value only with `emit_initial: true`.

<a id="rule-falling_edge"></a>
<a id="下降沿检测-falling_edge"></a>
## Falling edges: `falling_edge`

Replace the teaching base's root `rules` with:

```yaml
rules:                         # Detection rules.
  - name: released             # Point-event rule name.
    condition: button_pressed  # Previously defined boolean signal.
    rule_type: falling_edge    # Detect true-to-false transitions.
```

| Field | Type | Required / default | Meaning |
|---|---|---|---|
| <a id="falling_edge-condition"></a>`condition` | String | Required | Boolean signal or condition; detect true → false. It may include [time comparisons](#rule-time-conditions). |
| <a id="falling_edge-emit-initial"></a>`emit_initial` | Boolean | Optional; `false` | Only `false` is allowed. An initially released button does not establish that a release just occurred; `true` is a configuration error. |

The preceding 0–4 s button timeline emits only at 3 s. Unknown → false is not a falling edge. An initially true value does not emit a point either.

<a id="figure-falling-edge"></a>
**Figure: when the point is recorded.** Data from the [extended example](../examples/rule-falling_edge-extended.yaml), the same as in the previous section.

```text
time_s  0    1    2    3    4    5    6
button  0    1    1    1    1    0    0
cond    -    T    T    T    T    -    -
                                 ^
                                 point: true -> false
```

- A point is recorded at the moment the condition turns from true to false (5 s).
- This rule has no time parameter; `emit_initial` can only be `false`.

<a id="rule-start-only"></a>
<a id="带重复触发屏蔽的起点检测-start_only"></a>
## Start points with trigger suppression: `start_only`

Replace the teaching base's root `rules` with:

```yaml
rules:                         # Detection rules.
  - name: capture              # Name referenced by the capture window.
    condition: button_pressed  # Trigger on false-to-true transitions.
    window_duration: 5s        # Suppress further triggers for this duration.
    rule_type: start_only      # Start-point detector with suppression.
```

| Field | Type | Required / default | Meaning |
|---|---|---|---|
| <a id="start-only-condition"></a>`condition` | String | Required | Boolean signal or condition. False → true triggers only outside the preceding trigger's suppression interval. It may include [time comparisons](#rule-time-conditions). |
| <a id="start-only-window-duration"></a>`window_duration` | Duration string | Required | Positive suppression duration. A 1 s trigger with `5s` suppresses new triggers before 6 s; exactly 6 s is allowed. |
| <a id="start-only-emit-initial"></a>`emit_initial` | Boolean | Optional; `false` | `true` permits one trigger for an initially true value. Later triggers still require new false → true transitions. |

False → true transitions at 1, 3, and 6 s produce points at 1 and 6 s. The suppressed 3 s trigger is discarded, not postponed to 6 s. If the condition remains true after 1 s, expiry at 6 s does not automatically retrigger.

<a id="figure-start-only"></a>
**Figure: what `window_duration` covers.** Data from the [extended example](../examples/rule-start_only-extended.yaml): the button is pressed once at 1, 3 and 6 s; `window_duration: 5s`.

```text
time_s  0    1    2    3    4    5    6    7    8    9    10   11
button  0    1    0    1    0    0    1    0    0    0    0    0
cond    -    T    -    T    -    -    T    -    -    -    -    -
             |<-window_duration 5 s-->|<-window_duration 5 s-->|
             ^         x              ^
             point     ignored        point
```

- After the trigger at 1 s, new triggers are ignored during the 5 s of `window_duration` (1 to 6 s, 6 s not included), so the press at 3 s is not recorded.
- 6 s is exactly the right end of that range, so it can trigger, and another 5 s of suppression follows.
- `emit_initial` means the same as for a rising edge: whether to trigger once when the recording starts with the condition already true.

The rule outputs points. To select the associated time ranges, retain that rule and add or replace the root `windows` section:

```yaml
windows:                # Windows selected from rule events.
  - name: capture_data  # Window name for calculations or exports.
    rule: capture       # Previously defined start_only rule.
```

Omitted `post` inherits `window_duration`; an explicit `post` must equal it. This yields [1,6) and [6,11). Set `pre` separately to include earlier data. See [window fields](windows.md#window-fields).

<a id="rule-debounce"></a>
<a id="去抖动活动检测-debounce"></a>
## Debounced activities: `debounce`

Replace the teaching base's root `rules` with:

```yaml
rules:                         # Detection rules.
  - name: stable_pressed       # Activity rule name.
    condition: button_pressed  # True enters; false exits.
    enter_delay: 2s            # Require stable true before entering.
    exit_delay: 3s             # Require stable false before exiting.
    rule_type: debounce        # Ignore shorter fluctuations.
```

| Field | Type | Required / default | Meaning |
|---|---|---|---|
| <a id="debounce-condition"></a>`condition` | String | Required | Boolean signal or condition; true prepares entry, false prepares exit. It may include [time comparisons](#rule-time-conditions). |
| <a id="debounce-enter-delay"></a>`enter_delay` | Nonnegative duration string | Optional; `0s` | Continuous true duration before activity starts. True at 1 s with `2s` starts at 3 s. False during the wait cancels it. Zero starts immediately. |
| <a id="debounce-exit-delay"></a>`exit_delay` | Nonnegative duration string | Optional; `0s` | Continuous false duration before activity ends. False at 5 s with `3s` ends at 8 s; those 3 s remain part of the activity. True during the wait cancels exit. Zero ends immediately. |

| Time | Button | Processing |
|---|---|---|
| 1 s | Pressed | Start entry wait. |
| 3 s | Still pressed | Two stable seconds elapsed; activity starts. |
| 5 s | Released | Start exit wait; activity continues. |
| 8 s | Still released | Three stable seconds elapsed; activity ends. |

The activity is [3,8), lasting 5 s. The entry wait is excluded, while the exit wait is included. This differs from `condition_duration`.

Release at 1.5 s prevents entry because the press lasted under 2 s. Pressing again at 6 s cancels the pending exit because release lasted under 3 s. Missing or expired data interrupts the decision; recovery starts a fresh wait, and missing time cannot count as stable.

<a id="figure-debounce"></a>
**Figure: what the two waits cover.** Data from the [extended example](../examples/rule-debounce-extended.yaml): the button is 1 from 1 to 4 s and 0 from 5 s; `enter_delay: 2s`, `exit_delay: 3s`.

```text
time_s  0    1    2    3    4    5    6    7    8    9
button  0    1    1    1    1    0    0    0    0    0
cond    -    T    T    T    T    -    -    -    -    -
             |<- 2 s ->|         |<--- 3 s ---->|
             enter_delay         exit_delay
                       ^                        ^
                       Start                    End
```

- `enter_delay`: the condition is true from 1 s; after 2 s in a row the activity starts at 3 s (`Start`). These 2 s are not part of the activity.
- `exit_delay`: the condition is false from 5 s; after 3 s in a row the activity ends at 8 s (`End`). These 3 s are part of the activity.
- The result is `[3,8)`.

<a id="rule-hysteresis"></a>
<a id="迟滞活动检测-hysteresis"></a>
## Hysteresis activities: `hysteresis`

Using 80 for both alarm entry and exit can repeatedly switch the alarm around that value. Hysteresis can enter at 80 and clear at 75 instead. At 77, an existing alarm stays on and an existing non-alarm state stays off.

Replace the teaching base's root `rules` with:

```yaml
rules:                                  # Detection rules.
  - name: alarm                         # Activity rule name.
    enter_condition: temperature >= 80  # Enter at the upper threshold.
    exit_condition: temperature <= 75   # Clear at the lower threshold.
    rule_type: hysteresis               # Retain known state between thresholds.
```

| Field | Type | Required / default | Meaning |
|---|---|---|---|
| <a id="hysteresis-enter-condition"></a>`enter_condition` | String | Required | Entry condition using defined signals and their units. If `enter_delay` is set, it must remain true for that duration. It may include [time comparisons](#rule-time-conditions). |
| <a id="hysteresis-exit-condition"></a>`exit_condition` | String | Required | Exit condition. Between thresholds, retain the previously known state. Entry and exit must not overlap. It may include [time comparisons](#rule-time-conditions). |
| <a id="hysteresis-enter-delay"></a>`enter_delay` | Nonnegative duration string | Optional; `0s` | Continuous entry-condition wait. With `2s`, reaching 80 then falling to 77 before the wait completes cancels entry. |
| <a id="hysteresis-exit-delay"></a>`exit_delay` | Nonnegative duration string | Optional; `0s` | Continuous exit-condition wait. With `3s`, reaching 75 then returning to 77 before completion cancels exit; the alarm continues. |

| Time | Temperature | Alarm state |
|---|---|---|
| 0 s | 85 | Entry condition met: alarm begins. |
| 3 s | 77 | Neither condition holds: retain alarm. |
| 6 s | 77 | Still in alarm, including when this record belongs to the next continuous file. |
| 9 s | 75 | Exit condition met: alarm ends. |
| 12 s | 70 | No alarm. |

This produces [0,9), lasting 9 s. The square bracket includes 0 s; the parenthesis excludes 9 s, whose value 75 belongs to the state after exit. Mean temperature over the activity is `(85 × 3 + 77 × 6) / 9 = 239/3`.

If the first record is 77, the preceding state is unknown. Missing or expired data interrupts an active alarm; recovery at 77 does not prove it should resume. Both conditions true is an error, not a priority choice. If either condition cannot be evaluated, state becomes unknown.

<a id="figure-hysteresis"></a>
**Figure: what the two conditions and the two waits cover.** Data from the [extended example](../examples/rule-hysteresis-extended.yaml): temperature is 85 at 1 and 2 s, 77 from 3 to 5 s, and 75 from 6 s; enter condition `temperature >= 80`, exit condition `temperature <= 75`, `enter_delay` and `exit_delay` 1 s each.

```text
time_s  0    1    2    3    4    5    6    7    8
temp    70   85   85   77   77   77   75   75   75
enter   -    T    T    -    -    -    -    -    -
exit    T    -    -    -    -    -    T    T    T
             |<1s>|                   |<1s>|
             enter_delay              exit_delay
                  ^                        ^
                  Start                    End
```

- The `enter` and `exit` rows are the truth of the enter and exit conditions. From 3 to 5 s (77) neither holds and the earlier state is kept.
- `enter_delay`: the enter condition holds from 1 s; after 1 s the activity starts at 2 s.
- `exit_delay`: the exit condition holds from 6 s; after 1 s the activity ends at 7 s.
- The result is `[2,7)`.

`debounce` is the corresponding stable-wait rule with entry `condition` and exit `not condition`. Neither debounce nor hysteresis accepts `duration` or `emit_initial`. Here the temperature uses `degC`, so bare thresholds 80 and 75 mean degrees Celsius. Version 4 supports compatible unit conversion; see [expression units](expressions.md).

<a id="rule-start-end"></a>
<a id="开始结束活动检测-start_end"></a>
## Start/end activities: `start_end`

Replace the teaching base's root `rules` with:

```yaml
rules:                             # Detection rules.
  - name: cycle                    # Activity rule name.
    start_condition: start_signal  # Start on the selected condition.
    end_condition: end_signal      # End when this condition is true.
    timeout: 5s                    # Maximum duration from activity start.
    rule_type: start_end           # Start/end detector.
```

| Field | Type | Required / default | Meaning |
|---|---|---|---|
| <a id="start-end-start-condition"></a>`start_condition` | String | Required | Boolean signal or condition. False → true starts an activity; `emit_initial` controls an initially true value. It may include [time comparisons](#rule-time-conditions). |
| <a id="start-end-end-condition"></a>`end_condition` | String | Required | After entry, true ends the activity without requiring a new rising edge. If already true at entry, no zero-length activity is output. It may include [time comparisons](#rule-time-conditions). |
| <a id="start-end-timeout"></a>`timeout` | Positive duration string or null | Optional; `null` | Maximum duration from start. `5s` makes an activity starting at 4 s expire at 9 s. Omission/null means no limit; zero is invalid. Early observation end or missing end data cannot establish a timeout. |
| <a id="start-end-emit-initial"></a>`emit_initial` | Boolean | Optional; `true` | Start if the first known start value is true. With false, wait for a later false → true transition. Its default differs from rising-edge detection. |

An activity starting at 4 s and still unfinished at 9 s produces [4,9) with status `timeout`. If the end condition becomes true exactly at 9 s, normal completion wins and status is `closed`. If observation ends at 7 s, the result indicates incomplete observation rather than a device timeout.

Start signals arriving during an activity are not queued. After it ends, a fresh false → true transition is required. A start condition that stays true from 4 s does not immediately start another activity after the 9 s end. Simultaneous start and end do not produce a zero-length activity.

Once active, missing start data does not directly terminate the activity. Missing end data interrupts it because its end can no longer be determined. A supplied timeout must be positive.

The [runnable example](examples.md#start-end-case) produces normal [0,2), timed-out [4,9), and normal [11,14) activities, with respective signal means 10, 52, and 110. Configurations from older tools may use `start_end` with a different meaning; read [per-message calculations](message-calculations.md) before converting them.

<a id="figure-start-end"></a>
**Figure: start, end and `timeout`.** Data from the [minimal](../examples/rule-start_end-minimal.yaml) and [extended](../examples/rule-start_end-extended.yaml) examples: the start condition is true at 1 s only, and the end condition is true from 5 s.

```text
time_s  0    1    2    3    4    5    6
start   -    T    -    -    -    -    -
end     -    -    -    -    -    T    T
no timeout:
             ^                   ^
             Start               End: ended
timeout 2 s:
             |<timeout>|
             ^         ^
             Start     End: timed out
```

- The `start` and `end` rows are the truth of `start_condition` and `end_condition`.
- Without `timeout`: the activity starts when the start condition turns true (1 s) and ends when the end condition is true (5 s); the result is `[1,5)` with status `ended`.
- With `timeout: 2s`: at most 2 s are waited from the start; at 3 s the end condition has not come, so the result is `[1,3)` with status `timed out`.
- `emit_initial` decides whether an activity starts when the recording begins with the start condition already true; for this rule the default is `true`.

<a id="rule-window-delta"></a>
<a id="滑动窗口变化量检测-window_delta"></a>
## Changes over a sliding window: `window_delta`

Replace the teaching base's root `rules` with this minimal rule:

```yaml
rules:                       # Detection rules.
  - name: change             # Point-event rule name.
    signal: voltage          # Numeric signal or expression to compare.
    window: 4s               # History length used for the change.
    direction: rise          # Detect an increase.
    threshold: 5             # Required change, in the signal's unit.
    rule_type: window_delta  # Sliding-window change detector.
```

To require monotonic movement and permit an initially matching complete window, replace the same section with:

```yaml
rules:                       # Detection rules.
  - name: change             # Point-event rule name.
    signal: voltage          # Numeric value to compare.
    window: 4s               # History length.
    direction: rise          # Detect an increase.
    threshold: 5             # Required change in V.
    monotonic: true          # Reject reversals within the window.
    emit_initial: true       # Emit for the first complete matching window.
    rule_type: window_delta  # Sliding-window change detector.
```

| Field | Type | Required / default | Meaning and allowed values |
|---|---|---|---|
| <a id="window-delta-signal"></a>`signal` | String | Required | Numeric signal or supported numeric expression, such as `voltage * 2`. A boolean expression such as `voltage > 5` is invalid. |
| <a id="window-delta-window"></a>`window` | Positive duration string | Required | History length. Under actual time, a 4 s window at 6 s compares 2–6 s; it is neither a four-record count nor a four-second evaluation frequency. |
| <a id="window-delta-direction"></a>`direction` | String | Required | `rise`, `fall`, or `any`, as explained below. |
| <a id="window-delta-threshold"></a>`threshold` | Finite nonnegative number | Required | Inclusive change threshold in the signal's unit. For voltage, number `5` means 5 V; do not write `"5V"`. This is not a rate in V/s. |
| <a id="window-delta-monotonic"></a>`monotonic` | Boolean | Optional; `false` | False compares endpoints. True also forbids reversals: rise must never decrease, fall must never increase, any must move in one direction. Equal plateaus are allowed. |
| <a id="window-delta-coverage-policy"></a>`coverage_policy` | String | Optional; `full` | Only `full` is accepted: the entire window needs valid data. Valid endpoints cannot compensate for a gap in the middle. |
| <a id="window-delta-emit-initial"></a>`emit_initial` | Boolean | Optional; `false` | True permits a point for the first complete evaluable window if it already matches. It does not fill gaps; recovery after a later gap is not another initial window. |
| <a id="window-delta-retrigger"></a>`retrigger` | String | Optional; `edge` | `edge` emits on each nonmatching → matching transition. `once` emits at most once per session, without relaxing the initial requirements. Neither repeatedly emits while the condition stays true. |

| Direction | Change compared with `threshold` | Change from 2 V to 7 V |
|---|---|---|
| `rise` | End minus start | 5 V |
| `fall` | Start minus end | −5 V, so not a fall of at least 5 V |
| `any` | Absolute endpoint difference | 5 V |

For voltages 0, 0, 5, 5, 0, 0, 5, 5 V at 0, 2, 4, 6, 8, 10, 12, 14 s, the extended rule emits at 4 and 12 s. A window extending 1 s before and after each point has mean voltage 2.5 V.

<a id="figure-window-delta"></a>
**Figure: what `window` looks back over.** Data from the [extended example](../examples/rule-window_delta-extended.yaml): one voltage record per second, 0 V from 0 to 3 s, 5 V from 4 to 7 s, 0 V from 8 to 11 s, and 5 V from 12 s; `window: 4s`, `direction: rise`, `threshold: 5`.

```text
time_s  0    1    2    3    4    5    6    7    8    9    10   11   12
voltage 0    0    0    0    5    5    5    5    0    0    0    0    5
        |<--- window 4 s -->|                   |<--- window 4 s -->|
        last - first = 5 - 0 = 5                last - first = 5 - 0 = 5
                            ^                                       ^
                            point if emit_initial                   point
```

- At 4 s the rule looks back over the 4 s of `window` (0 to 4 s): last minus first is 5 V, which reaches `threshold`. `direction: rise` looks at rises only.
- 4 s is the first complete window: a point is recorded there only with `emit_initial: true` (the extended example); by default it is not (the minimal example).
- At 12 s the condition turns from not met to met again and a point is recorded. With `retrigger: once` only the first point of the session is recorded.
- `monotonic: true` also requires no movement in the opposite direction inside the window; both windows in the figure are flat and then rise, so they pass.

A 4 s history needs four full seconds of valid data. Missing or expired data inside it prevents a decision. The path 0 → 10 → 5 V has a net rise of 5 V but is not monotonically rising. If analysis starts at 10 s, the program does not silently read earlier data to fill the window; the earliest complete window is at 14 s.

In actual mode a moving window can change even without a new record. Suppose voltage is 4 V at 0 s, 0 V at 1 s, and 8 V from 2 s onward, all remaining valid. At 4 s the window includes the 4 → 0 fall and fails monotonic rise. At 5 s it covers 1–5 s, excludes that fall, and can qualify.

This rule outputs points showing when its change condition becomes satisfied. Define a separate window to calculate voltage around those points.

<a id="rule-transition"></a>
<a id="状态跳转检测-transition"></a>
## State transitions: `transition`

A status byte is normally 00, and you want the moments it changes **straight** to AA; a change to some other value first and then to AA must not count. The earlier rules cannot express this: `rising_edge` only sees "becomes AA", whatever came before; `start_end` starts at 00 and waits for AA, and passing through another value still counts. `transition` finds jumps where the moment before is exactly state A and this moment is exactly state B. It can also require a hold before and after the jump, or treat "no data" as a state.

The input [mode.asc](../examples/transition/mode.asc) and the [complete configuration](../examples/transition/analysis.yaml) are in one folder, with the actual result in [event_results.csv](../examples/transition/results/event_results.csv). The data is synthetic teaching data, not a vehicle measurement. Frame 0x123 arrives once per second, and byte 0 is:

| Time (s) | 0 | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10–12 | 13 | 14 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Byte 0 | 00 | 00 | AA | AA | 00 | 55 | AA | AA | 00 | 00 | frame absent | AA | AA |

One unrelated frame at 15 s only marks the end of the recording. The signal `mode` takes byte 0 straight from the frame without a DBC (see [No DBC: take bytes and bits](signals.md#signal-bits)) and is valid for 3 s. This is the complete configuration; save it and run `chronaxis run analysis.yaml --output result_folder`:

```yaml
config_version: 4                 # Configuration structure version.
dataset:
  name: mode_transition           # Name written to the results.
sources:
  - paths: mode.asc               # The frame file, next to this configuration.
signals:
  - name: mode                    # Name used in the conditions below.
    valid_for: 3s                 # A value is used for at most 3 s after its frame.
    field:
      channel: 1                  # CAN channel of the frame; the first channel is 1.
      frame_id: '0x123'           # Frame ID.
      bits:                       # Take the value straight from the frame, without a DBC.
        byte: 0                   # The first byte; bytes count from 0.
rules:
  - name: jump
    rule_type: transition         # A strict jump from one state straight to another.
    from_condition: mode == 0x00  # State before the jump.
    to_condition: mode == 0xAA    # State after the jump; the jump is when this turns true.
  - name: jump_held
    rule_type: transition
    from_condition: mode == 0x00
    to_condition: mode == 0xAA
    from_minimum_duration: 2s     # 00 must have held for at least 2 s before the jump.
    to_minimum_duration: 2s       # AA must hold for at least 2 s after the jump.
  - name: becomes_aa
    rule_type: rising_edge        # For comparison: any change to AA.
    condition: mode == 0xAA
  - name: lost
    rule_type: transition
    from_condition: mode == 0x00
    to_no_data: mode              # State after the jump: this signal has no data.
  - name: back
    rule_type: transition
    from_no_data: mode            # State before the jump: this signal has no data.
    to_condition: mode == 0xAA
```

The configuration has five rules; `becomes_aa` is an ordinary rising edge, included only for comparison.

| Field | Type | Required/default | Effect and choices |
|---|---|---|---|
| <a id="transition-from-condition"></a>`from_condition` | String | Either this or `from_no_data` | The state before the jump: a boolean signal or condition such as `"mode == 0x00"`. The time right before the jump must be in this state. It may include [time comparisons](#rule-time-conditions). |
| <a id="transition-to-condition"></a>`to_condition` | String | Either this or `to_no_data` | The state after the jump, such as `"mode == 0xAA"`. The jump is the moment this condition turns from false to true. It may include [time comparisons](#rule-time-conditions). |
| <a id="transition-from-duration"></a>`from_minimum_duration` | Duration string | Optional; `"0s"` | How long the state before the jump must have held without a break. With `"2s"`, a jump after only 1 s at 00 does not count. Only time seen in the recording counts. Leave it out when no hold is required. |
| <a id="transition-to-duration"></a>`to_minimum_duration` | Duration string | Optional; `"0s"` | How long the state after the jump must hold without a break. With `"2s"`, a jump to AA that leaves after 1 s does not count. Leave it out when no hold is required. |
| <a id="transition-from-no-data"></a>`from_no_data` | String | Either this or `from_condition` | The state before the jump is "this signal has no data"; use it to find the moment a frame returns. Name one signal defined under `signals`. |
| <a id="transition-to-no-data"></a>`to_no_data` | String | Either this or `to_condition` | The state after the jump is "this signal has no data"; use it to find the moment a frame is lost. Name one signal defined under `signals`. |

`from_no_data` and `to_no_data` cannot be used together. Both hold durations are minimums; reaching the value exactly is enough.

<a id="什么算一次跳转"></a>
### What counts as a jump

Every moment falls into one of three cases:

- **In the from state**: `from_condition` is true and `to_condition` is false.
- **In the to state**: `to_condition` is true.
- **Other**: neither condition holds, or one of them cannot be judged (expired signal, invalid value).

The jump is the moment `to_condition` turns from false to true, and the time right before it must be in the from state. If "other" occurs in between, even for a single frame, it is not a jump.

<a id="figure-transition"></a>
**Figure: what counts as a jump, and what the two holds cover.** Seconds 0 to 8 of the data above, drawn for `jump_held` (`from_minimum_duration: 2s`, `to_minimum_duration: 2s`).

```text
time_s  0    1    2    3    4    5    6    7    8
mode    00   00   AA   AA   00   55   AA   AA   00
from    T    T    -    -    T    -    -    -    T
to      -    -    T    T    -    -    T    T    -
        |<- 2 s ->|<- 2 s ->|
        before    after
                  ^                   x
                  jump                not a jump: 55 came before
```

- The `from` and `to` rows are the truth of the two conditions at each moment.
- 2 s is the jump: the time before it (0 to 2 s) is in the from state, and `to` turns true at that moment.
- 6 s is not a jump: the value just before was 55, so neither condition held.
- The `before` range is what `from_minimum_duration` covers and the `after` range is what `to_minimum_duration` covers; together they are the result `[0,4)`.

When the two conditions look at different signals and can hold together, the rule is the same: the from state requires `to_condition` to be false, so the time when both are true is not in the from state.

<a id="结果是一个时刻还是一段"></a>
### An instant or a span

Let T be the jump:

| Configuration | Result | Event table |
|---|---|---|
| Neither hold duration (or both `"0s"`) | One instant, T | `Start (s)` is T, `End (s)` is empty, status `instant` |
| At least one hold duration | One span from "T minus `from_minimum_duration`" to "T plus `to_minimum_duration`", end not included | `Start (s)` and `End (s)` are the ends of the span, status `ended`; the `Jump (s)` column gives T |

In the example `jump` gives the instant 2 s, and `jump_held` gives `[0,4)` with `Jump (s)` 2.

- A rule whose result is an instant is used like `rising_edge`: windows use `anchor: point`, `point_event_count` counts it, and it can be the request or response of a [sequence](sequences.md).
- A rule whose result is a span is used like `start_end`: windows use `anchor: activity`, `activity_count` counts it, and `scope: {rule: name}` computes per-event statistics over exactly that span.
- A jump whose hold is not completed writes no row: the state changed during the hold, the signal expired, or the recording ended first. In the last case the run summary says `not enough data to tell whether an event happened` for the rule.
- The `Jump (s)` column appears only when the configuration has a transition rule whose result is a span or that detects a lost frame. It is added after the existing columns of the event table; rows of other rules leave it empty.

<a id="把没有报文当作一个状态"></a>
### Treat "no data" as a state

`to_no_data` finds a lost frame and `from_no_data` finds it returning. "No data" means the signal had a value and then no update came before the value expired. It begins at "last update plus the expire time" and lasts until the next valid update.

<a id="figure-transition-no-data"></a>
**Figure: when a frame is lost and when it returns.** Seconds 8 to 14 of the data above; `.` means the frame is absent in that second.

```text
time_s  8    9    10   11   12   13   14
mode    00   00   .    .    .    AA   AA
             |<valid_for 3s>|
             ^              ^    ^
             last update    lost back
```

- 9 s is the last frame and the value is valid for 3 s, so "no data" is established at 12 s: the jump of the `lost` rule is 12 s, not 9 s. The event table has one more column, `Last update (s)`, with 9 s; use it to find that last frame in the file.
- At 13 s the frame returns with AA: the jump of the `back` rule is 13 s.
- AA at 13 s is not a jump of the `jump` rule: before it there was no data, not 00.

These three cases are **not** "no data"; the rule treats them as "other":

- From the start of the recording to the first update: nothing is known about before.
- The end of the recording: the recording stopped after the last frame, so it is not a lost frame.
- A frame arrives but its value is invalid (decode failure, invalid code, outside `valid_range`).

A hold duration on "no data" means "gone for at least this long": `to_minimum_duration: 5s` requires another 5 s without data after the loss is established. It is counted from that moment; counted from the last frame it is the expire time plus 5 s.

<a id="运行结果"></a>
### Results

The [event_results.csv](../examples/transition/results/event_results.csv) actually written:

```text
Event no.,Rule,Start (s),Confirmed (s),End (s),Status,Note,Jump (s),Last update (s)
1,back,13,13,,instant,,13,
2,becomes_aa,2,2,,instant,,,
3,becomes_aa,6,6,,instant,,,
4,jump,2,2,,instant,,2,
5,jump_held,0,0,4,ended,,2,
6,lost,12,12,,instant,,12,9
```

| Rule | Result | Why |
|---|---|---|
| `jump` | One instant at 2 s | Only at 2 s does 00 go straight to AA. At 6 s the frame before was 55; at 13 s there was no data before. |
| `jump_held` | `[0,4)`, `Jump (s)` 2 | 00 held from 0 to 2 s, exactly 2 s; AA held from 2 to 4 s, exactly 2 s. |
| `becomes_aa` | Instants at 2 and 6 s | A rising edge ignores the earlier value, so 6 s counts too; at 13 s the value comes from "no value", which is not false to true. |
| `lost` | One instant at 12 s, `Last update (s)` 9 | 9 s is the last frame, plus the 3 s expire time. |
| `back` | One instant at 13 s | The first update after no data, and its value is AA. |

<a id="transition-limits"></a>
<a id="使用限制"></a>
### Limits

- The two hold durations count recorded time only in this version. When the default of [intervals](intervals.md) is not `actual` and the rule has a hold duration, checking the configuration fails; write `interval: {mode: actual}` on the rule.
- `from_no_data` and `to_no_data` accept signals defined under `signals` only, not derived signals.
- One rule judges two states. To find "A to B and then to C", write two rules and link them with a [sequence](sequences.md).

<a id="配窗口和计算项"></a>
<a id="rule-time-conditions"></a>
## Time in rules: look at part of the time only

To look only at "after 15:59:13", "15 seconds after the recording started" or "a time of day", write the time into the rule condition. [`dataset.domain`](dataset.md) cuts the whole analysis; a time in a condition limits only the rule that has it, and other rules and calculations are unchanged. All writings of the three time names, what each source supports, and the rejected writings with their errors are in [Time in conditions](expressions.md#time-conditions).

### The data of the example

The data are the three bundled synthetic ASC volumes [vol1.asc](../examples/data/can/convert/vol1.asc), [vol2.asc](../examples/data/can/convert/vol2.asc) and [vol3.asc](../examples/data/can/convert/vol3.asc), the same files as in the [file conversion](frame-convert.md) chapter: three volumes cut from one recording, for illustration only. Their date lines are 2026-07-03 15:59:06, 15:59:16 and 15:59:26, and the seconds at the start of the lines restart at 0 in each volume. Frame 0x100 on channel 1 comes every 2 seconds; its byte 0 is used as a counter:

| Recorded time (15:59:…) | 06 | 08 | 10 | 12 | 14 | 16 | 18 | 20 | 22 | 24 | 26 | 28 | 30 | 32 | 34 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Volume | vol1 | vol1 | vol1 | vol1 | vol1 | vol2 | vol2 | vol2 | vol2 | vol2 | vol3 | vol3 | vol3 | vol3 | vol3 |
| Counter | 16 | 17 | 18 | 19 | 20 | 32 | 33 | 34 | 35 | 36 | 48 | 49 | 50 | 51 | 52 |

The frame at 15:59:34 is the last one recorded. The volumes are joined by their date lines; second 0 of the analysis time is the first date line, 15:59:06, so a number of seconds in the result tables plus 15:59:06 is the recorded time, for example 7 s is 15:59:13.

### Complete configuration

[time-conditions.yaml](../examples/time-conditions.yaml):

```yaml
config_version: 4                                                                           # Structure version of the analysis config; write the integer 4
dataset:                                                                                    # Name of this analysis and the optional object, session and time range
  name: time_conditions                                                                     # Name of the analysis dataset; written into the result identity
sources:                                                                                    # Input sources: where the data are and how their times are read
  - paths:                                                                                  # Three volumes of one recording, joined by recorded time
      - data/can/convert/vol1.asc                                                           # Date line 2026-07-03 15:59:06
      - data/can/convert/vol2.asc                                                           # Date line 15:59:16
      - data/can/convert/vol3.asc                                                           # Date line 15:59:26
signals:                                                                                    # Input fields turned into named analysis signals
  - name: counter                                                                           # Counter: byte 0 of frame 0x100, one frame every 2 s
    valid_for: 3s                                                                           # A value is used for at most 3 s; frames are 2 s apart, so it never expires between them
    field:                                                                                  # Where the value is: CAN channel, frame ID and position
      channel: 1                                                                            # CAN channel of the frame, as recorded in the log
      frame_id: '0x100'                                                                     # Frame ID that carries the value
      bits:                                                                                 # Take the value straight from bytes and bits, without a DBC; either this or signal
        byte: 0                                                                             # Position by bytes: the start byte; the first byte is 0
rules:                                                                                      # Rules that find activities or instants; each event gets its own ID
  - name: counting                                                                          # For comparison: the counter only, no time
    rule_type: condition_duration                                                           # One activity while the condition holds
    condition: counter >= 18                                                                # Counter at least 18; true from the frame at 15:59:10
  - name: from_13                                                                           # From 15:59:13 on
    rule_type: condition_duration                                                           # One activity while the condition holds
    condition: counter >= 18 and time >= "2026-07-03 15:59:13"                              # Also: the recorded time is not earlier than 15:59:13
  - name: before_21                                                                         # Before 15:59:21
    rule_type: condition_duration                                                           # One activity while the condition holds
    condition: counter >= 18 and time < "2026-07-03 15:59:21"                               # Also: the recorded time is earlier than 15:59:21
  - name: elapsed_15_to_vol3                                                                # From 15 s after the recording started to 4 s into the third volume
    rule_type: condition_duration                                                           # One activity while the condition holds
    condition: counter >= 18 and elapsed >= 15 and time < "vol3.asc@4"                      # elapsed counts from the first date line; vol3.asc@4 is second 4 of the third volume's own frames
  - name: outside_10_to_30                                                                  # Each day from 15:59:30, or before 15:59:10
    rule_type: condition_duration                                                           # One activity while the condition holds
    condition: counter >= 16 and (time_of_day >= "15:59:30" or time_of_day < "15:59:10")    # A period across midnight is two parts joined by "or"; it repeats every day
execution:                                                                                  # Calculation backend, resource limits and incomplete-data handling
  process_count: 4                                                                          # At most 4 file worker processes; never more than the number of input files
outputs:                                                                                    # Extra outputs; the default result tables come from the run entry
  event_report: true                                                                        # Also write an event report: the file and clock time of each activity
```

Read the five rules side by side: `counting` looks at the counter only; the other four add one kind of time each to the same counter condition. The counter is taken from byte 0 without a DBC (see [No DBC: take bytes and bits](signals.md#signal-bits)). The last two lines turn on the [event report](results.md#event-report), which writes the clock time and the volume of every activity, so nothing has to be converted by hand.

### Run

Open a terminal in the [examples folder of the manual](installation.md#find-examples):

```powershell
chronaxis run time-conditions.yaml --output result-time
```

The completion summary (`<result folder>` stands for the absolute path of the result folder, and `<time suffix>` differs in each run):

```text
status         completed
output folder  <result folder>
manifest       <result folder>\run_manifest_<time suffix>.json
tables         events 6 rows
result files   <result folder>\event_results_<time suffix>.csv
               <result folder>\event_report_<time suffix>.txt
outcome        counting: events found (1)
               from_13: events found (1)
               before_21: events found (1)
               elapsed_15_to_vol3: events found (1)
               outside_10_to_30: events found (2)
note           ASC relative time restarts at each volume's own date; the volumes were joined by the date of the first file: vol2.asc+10 s, vol3.asc+20 s
               from_13: time >= 2026-07-03 15:59:13 -> 7 s on the analysis time axis
               before_21: time < 2026-07-03 15:59:21 -> 15 s on the analysis time axis
               elapsed_15_to_vol3: elapsed >= 15 s -> 15 s on the analysis time axis
               elapsed_15_to_vol3: time < vol3.asc@4 -> 24 s on the analysis time axis
               outside_10_to_30: time_of_day >= 15:59:30 -> 24 s on the analysis time axis (once within the data)
               outside_10_to_30: time_of_day < 15:59:10 -> 4 s on the analysis time axis (once within the data)
               Rules with time conditions are checked again at each time written in them, so an activity starts and ends exactly at that time even without a frame there.
preview        first rows of each table: add --format json, or open the result files
```

The first `note` line says how the three volumes are joined. The lines in the middle give the analysis time each time comparison was converted to: `from_13: time >= 2026-07-03 15:59:13 -> 7 s on the analysis time axis` means that 15:59:13 is second 7 of the analysis time. The last line says that the conditions are checked again at these moments.

### Actual results

The `Occurrences` part of the [event report](../examples/results/time-conditions-yaml/event_report.txt) (the rest of the report and its columns are explained in [Event report](results.md#event-report)):

```text
Occurrences
no.  rule                start (s)  end (s)  duration (s)  status                            starts in  at (s)  clock                    ends in   at (s)  clock
1    before_21           4          15       11            ended                             vol1.asc   4       2026-07-03 15:59:10.000  vol2.asc  5       2026-07-03 15:59:21.000
2    counting            4          28       24            still active when the data ended  vol1.asc   4       2026-07-03 15:59:10.000  vol3.asc  8       2026-07-03 15:59:34.000
3    elapsed_15_to_vol3  15         24       9             ended                             vol2.asc   5       2026-07-03 15:59:21.000  vol3.asc  4       2026-07-03 15:59:30.000
4    from_13             7          28       21            still active when the data ended  vol1.asc   7       2026-07-03 15:59:13.000  vol3.asc  8       2026-07-03 15:59:34.000
5    outside_10_to_30    0          4        4             ended                             vol1.asc   0       2026-07-03 15:59:06.000  vol1.asc  4       2026-07-03 15:59:10.000
6    outside_10_to_30    24         28       4             still active when the data ended  vol3.asc   4       2026-07-03 15:59:30.000  vol3.asc  8       2026-07-03 15:59:34.000
```

The [event table](../examples/results/time-conditions-yaml/event_results.csv) (`Start (s)` and `End (s)` are seconds of the analysis time):

```text
Event no.,Rule,Start (s),Confirmed (s),End (s),Status,Note,Duration (s),Start file,Start time in file (s)
1,before_21,4,4,15,ended,,11,vol1.asc,4
2,counting,4,4,28,still active when the data ended,missing,24,vol1.asc,4
3,elapsed_15_to_vol3,15,15,24,ended,,9,vol2.asc,5
4,from_13,7,7,28,still active when the data ended,missing,21,vol1.asc,7
5,outside_10_to_30,0,0,4,ended,,4,vol1.asc,0
6,outside_10_to_30,24,24,28,still active when the data ended,missing,4,vol3.asc,4
```

| Rule | Activity (recorded time) | Why |
|---|---|---|
| `counting` | 15:59:10 to 15:59:34, still active when the data ended | The counter is at least 18 from the frame at 15:59:10 and only grows after that. |
| `from_13` | 15:59:13 to 15:59:34, still active when the data ended | The activity starts at the written 15:59:13, not at the next frame at 15:59:14. |
| `before_21` | 15:59:10 to 15:59:21, `ended` | At 15:59:21 the time comparison turns false and the activity ends at that moment. It is between the frames at 15:59:20 and 15:59:22, with no frame there, but it is still a known end (`ended`), not a data gap. |
| `elapsed_15_to_vol3` | 15:59:21 to 15:59:30, `ended` | The zero of `elapsed` is the first date line, 15:59:06, so `elapsed >= 15` is 15:59:21. `vol3.asc@4` is second 4 of the third volume's own frames: 4 s after its date line 15:59:26, which is 15:59:30. |
| `outside_10_to_30` | 15:59:06 to 15:59:10, `ended`; 15:59:30 to 15:59:34, still active when the data ended | `time_of_day >= "15:59:30" or time_of_day < "15:59:10"` means "each day from 15:59:30 to 15:59:10 the next day". A period across midnight is two parts joined by "or", just as 22:00 to 06:00 is `time_of_day >= "22:00" or time_of_day < "06:00"`; the data here cover only 28 seconds, so the result is one part at each end. |

Still active when the data ended (`still active when the data ended`) means the condition still held at the last frame: the end is the last frame at 15:59:34, not a moment when the condition turned false, and the `Note` of the event table is `missing`.

### Together with other settings

- **Duration thresholds, waits and holds work as before and count from the written moment.** For example, with `minimum_duration: 3s` (and `duration_comparison: ">="`) added to `from_13`, the activity still starts at 15:59:13 and is confirmed at 15:59:16, after 3 seconds. The enter and exit waits of `debounce`, the waits of `hysteresis`, the `timeout` of `start_end` and the hold durations of `transition` count from that moment too.
- **A calculation that takes the activities of a rule counts only the part inside the time.** A calculation with `scope: {rule: from_13}` integrates or averages only the data after 15:59:13. A window takes segments around these activities, and its `pre` and `post` still extend to both sides; a pair that refers to these rules uses these events.
- **Rules timed by a fixed interval or the DBC period** ([calculation intervals](intervals.md) `fixed` or `dbc`): the extra check at a written moment adds no time. "How long it has held" still counts the driving frames times the interval; the start and end of an activity are still the recorded times, and a confirmation happens only on a driving frame. For example, in this data the counter comes every 2 seconds; with `interval: {mode: fixed, value: 1s}`, `minimum_duration: 2.5s` and `duration_comparison: ">="`, `from_13` starts at 15:59:13 with 0 counted, adds 1 s at each frame (1, 2 and 3 s at 15:59:14, 16 and 18), and is confirmed at 15:59:18; `counting` starts at 15:59:10 and is confirmed at 15:59:16.
- **Division of work with `dataset.domain`**: `domain` cuts the whole analysis, a time in a condition limits only this rule, and both can be written together; the zero of `elapsed` does not move with `domain`. See [Dataset and analysis range](dataset.md#domain-and-time-conditions).

### Where to check the conversion

- `chronaxis validate` and `chronaxis explain` do not read the logs. They list each time comparison as written, with its meaning, and say `converted when the files are opened` (signal tables and memory sources have no files to open and say `converted when the run starts`), for example `time >= 2026-07-03 15:59:13 (recorded local time)`.
- After `chronaxis run`, the `note` of the completion summary, `time_condition_messages` with `--format json`, and `time_condition_notes` in the run manifest give the analysis time each comparison was converted to. When a converted moment is before or after the data, it is marked `(before the data starts)` or `(after the data ends)`; for `time_of_day` the analysis times at which the written time of day occurs within the data are given with how often, for example `-> 24 s on the analysis time axis (once within the data)`, `(3 times within the data)` for several, and only the first four with `(the first 4 times within the data)` for more; when it does not occur the line says `does not occur within the data`, a comparison that always holds says `true all day, so it limits nothing`, and one that never holds says `never true`. See [Completion summaries](cli.md#run-summary) and [What the run manifest contains](results.md#run-manifest).

### Limits

- A time is compared with constants only, combined only by `and`, `or` and `not`, and cannot be written in derived items or calculations; see [Time in conditions](expressions.md#time-conditions).
- Signal tables and memory sources support `time` and `time_of_day` only with absolute times (`time.time_type: absolute`); with relative times only `elapsed`. The time zone rules are in [what each source supports](expressions.md#time-conditions). When the signals of a condition come from several sources, or a condition has only time while the configuration has several sources, write [`time_source`](#rule-time-source).
- `time` and `time_of_day` are converted with the times recorded in the files; when the logger clock is wrong or a date line is wrong, the converted moments are wrong too.

## Add windows and calculations

Activity rules use an activity anchor; point rules use a point anchor. A `transition` rule is a point rule when neither hold duration is written, and an activity rule when either is. The appropriate default is inferred from the rule. To include 2 s before and after the earlier `alarm` activity, keep that hysteresis rule and add or replace these root sections in the teaching base:

```yaml
windows:                           # Selected context around events.
  - name: context                  # Window name.
    rule: alarm                    # Previously defined hysteresis rule.
    pre: 2s                        # Include two seconds before activity start.
    post: 2s                       # Include two seconds after activity end.
calculations:                      # Requested results.
  - name: mean_temperature         # Calculation name.
    expr: temperature              # Previously defined signal.
    operation: time_weighted_mean  # Weight each valid value by duration.
    scope:                         # Calculate for each selected window.
      window: context              # Window definition above.
```

This calculates the mean from 2 s before alarm entry to 2 s after exit. Use `scope: {rule: alarm}` for the alarm activity alone. Unobserved context remains missing; temperatures are not invented to fill it.

See [window configuration](windows.md#window-fields) for merging windows from multiple alarms and [sequences](sequences.md) for request/response pairing. Lower-level parameters are described in [stability](../reference/chronaxis.core.stability.md), [window_delta](../reference/chronaxis.core.window_delta.md), and [rule parsing](../reference/chronaxis.planning.nodes.md) (Chinese implementation references).

<a id="严格超过指定时长"></a>

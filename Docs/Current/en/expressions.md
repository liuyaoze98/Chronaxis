<a id="表达式与派生信号"></a>
# Expressions

Expressions combine previously defined signals, for example `voltage * current` for power or `current > 5` for a condition. Define the input signals first; with DBC inputs, the program can infer their types and units. Write formulas in fields such as `derived.<name>.expr`, `calculations[].expr`, and `rules[].condition`.

The language resembles a restricted subset of Python. A numeric expression produces values; a condition produces true, false, or unknown. An enum mapping such as `7: running` lets you write `mode == "running"`; use a string to compare the label. A state signal with a value table accepts either the code or the text: `mode == 7` and `mode == "running"` give the same result without changing the type, and the text must match the value table exactly; see [state codes and state text](signals.md#signal-state-text). When two codes share one text, use `enum_code(mode) == 7` to tell them apart; see [integer states and enum codes](#enum-code) for the code requirements.

<a id="完整最小例与扩展例"></a>
## Complete minimal and extended examples

[expression-minimal.yaml](../examples/expression-minimal.yaml) defines 400 V and 10 A over 0–4 s and returns a maximum derived power of 4000 W. [expression-extended.yaml](../examples/expression-extended.yaml) adds `current > 5 and voltage > 300`, requiring 2 s of continuous agreement. It confirms at 2 s and, with `selection_origin: onset`, integrates the full 0–4 s interval to 16000 J.

<a id="先准备来源和信号"></a>
## Prepare sources and signals

The shared [electrical-base.yaml](../examples/electrical-base.yaml) reads synthetic ASC data through a DBC and analyzes its observed range. The following signal definitions illustrate the names used on this page. They are already in the base configuration: do not append a second `signals` section. The 20 s validity is chosen for these sparse teaching records, not as a production recommendation.

```yaml
signals:                   # Names available to expressions.
  - name: temperature      # Analysis name for the DBC temperature signal.
    field:                 # Locate the original signal.
      frame_id: '0x11d'    # CAN message identifier.
      signal: Temperature  # Signal name in the DBC.
    valid_for: 20s         # Validity for the sparse synthetic example.
  - name: voltage          # Voltage alias.
    field:                 # Original CAN signal.
      frame_id: '0x11f'    # CAN message identifier.
      signal: Voltage      # Signal name in the DBC.
    valid_for: 20s         # Validity for this example.
  - name: current          # Current alias.
    field:                 # Original CAN signal.
      frame_id: '0x114'    # CAN message identifier.
      signal: Current      # Signal name in the DBC.
    valid_for: 20s         # Validity for this example.
  - name: mode             # State alias.
    field:                 # Original CAN signal.
      frame_id: '0x118'    # CAN message identifier.
      signal: Mode         # Signal name in the DBC.
    valid_for: 20s         # Validity for this example.
  - name: request          # Boolean request alias.
    field:                 # Original CAN signal.
      frame_id: '0x11a'    # CAN message identifier.
      signal: Request      # Signal name in the DBC.
    choices:               # Explicit code-to-boolean mapping.
      - [0, false]         # Inactive.
      - [1, true]          # Active.
    valid_for: 20s         # Validity for this example.
  - name: response         # Boolean response alias.
    field:                 # Original CAN signal.
      frame_id: '0x11b'    # CAN message identifier.
      signal: Response     # Signal name in the DBC.
    choices:               # Explicit code-to-boolean mapping.
      - [0, false]         # Inactive.
      - [1, true]          # Active.
    valid_for: 20s         # Validity for this example.
```

<a id="配置片段-功率-工作事件与能量"></a>
## Configuration fragment: power, activity, and energy

For that base file, replace the root-level `derived`, `rules`, and `calculations` sections with this fragment. Do not nest them under `signals` or append duplicate root keys.

```yaml
derived:                                      # Reusable calculated signals, keyed by name.
  power:                                      # Name used by later expressions.
    expr: voltage * current                   # V multiplied by A produces W.
rules:                                        # Event detection rules.
  - name: working                             # Rule name.
    condition: current > 5 and voltage > 300  # Both conditions must be true.
    duration_comparison: ">="                 # Include the threshold; use > for strictly longer.
    selection_origin: onset                   # Start of statistics: onset or confirmed; required when a calculation references the rule.
    minimum_duration: 2s                      # Require two continuous seconds.
    rule_type: condition_duration             # Detect sustained conditions.
calculations:                                 # Requested results.
  - name: energy                              # Calculation name.
    expr: power                               # Reuse the derived signal.
    operation: integral                       # Integrate W over time to obtain J.
    scope:                                    # Restrict the calculation range.
      rule: working                           # Calculate over this rule's activity.
```

If a formula is used only once, write it directly in that calculation's `expr`. A named derived signal is useful when several rules or calculations reuse it.

<a id="derived的全部字段"></a>
<a id="派生信号字段"></a>
## Derived signal fields

`derived` is a mapping from a name to an object, not a list. For example, the full expression path is `derived.power.expr`; `power` is the chosen name. Do not add a second `name` inside that object. Derived and original signal names share a namespace; duplicate names and cyclic dependencies are invalid. Omission or `{}` means no derived signals; `null` is invalid.

| Field under `derived.<name>` | Required | Omission / constraints | Purpose |
|---|---|---|---|
| `expr` | Yes | Nonempty expression; all references must exist and dependencies must be acyclic | Formula used to calculate the derived signal. |
| `unit` | No | Inferred where possible, such as V × A → W; an explicit unit must be nonempty and compatible | Version 4 converts the value to a compatible target unit: 1500 W becomes 1.5 when kW is requested. |
| `semantic_id` | No | Nonempty string when supplied | Optional meaning label, such as `battery.power`. Expressions still use the signal name. Derived signals are currently not preset role candidates. |
| `semantic_contract_version` | No | Nonempty string, such as `"1"`; `null` is invalid | Project-defined semantic version. It is not `config_version` and does not select a preset. |
| `sign_convention` | No | Nonempty string when supplied | Describes the sign, such as `positive_is_charge`; it does not negate the values. |
| `measurement_location` | No | Nonempty string when supplied | Describes where the value was measured, such as `pack_terminal`; it does not alter the measurement. |
| `metadata` | No | Defaults to `{}` | Custom descriptive data, such as `{formula_revision: "1"}`. This is not a container for calculation options. |

Derived signals have no independent `dtype` or `valid_for`: their types and validity follow their inputs. Undefined names, cycles, incompatible types, and incompatible units fail configuration validation. Runtime failures such as division by zero make the affected value invalid and record a reason.

<a id="字面量信号名与括号"></a>
<a id="数字-名字和括号"></a>
## Literals, names, and parentheses

| Syntax | Meaning and restrictions |
|---|---|
| `5`, `-2`, `0x1`, `0b1` | Integer literals. Values used in arithmetic must fit the applicable int64 or uint64 range. |
| `0.5`, `1e3` | Finite floating-point literals; `1e309` is invalid. |
| `True`, `False` | Boolean literals, with this capitalization. |
| `"charge"`, `'charge'` | State text, compared for equality or inequality with a signal that has a value table; it must match the value table exactly. It is not a general string operand. |
| `voltage`, `current` | Case-sensitive names of defined signals. |
| `(voltage * current)` | Grouping; parentheses do not convert the type. |

In YAML, `condition: mode == "charge"` is a string containing an expression. The quotes around `charge` belong to that expression. YAML quoting the entire field is a separate layer.

Analysis aliases start with an ASCII letter or underscore, followed by ASCII letters, digits, or underscores. Chinese characters, dots, and spaces are not allowed in these aliases. Python keywords and function names reserved by the selected configuration version cannot be aliases. All built-in function names listed below are reserved, and so are `time`, `elapsed` and `time_of_day`, which stand for [time in conditions](#time-conditions). Original CSV headers and DBC signal names can contain other characters: bind them to a legal analysis alias.

<a id="算术运算"></a>
<a id="数值运算"></a>
## Arithmetic

Suppose `x = 6.0` and `y = 2.0`, both float64 and dimensionless (unit `1`). These are the supported operators:

| Operator | Example | Result | Meaning |
|---|---|---|---|
| `+` | `x + y` | 8.0 | Addition |
| `-` | `x - y` | 4.0 | Subtraction |
| `*` | `x * y` | 12.0 | Multiplication |
| `/` | `x / y` | 3.0 | Division; dividing integers also returns float64, not floor division |
| Unary `+` | `+x` | 6.0 | Keeps the value |
| Unary `-` | `-x` | −6.0 | Negation |

Arithmetic requires numeric operands; boolean and enum signals are not numeric operands. Integer division also returns `float64`. Division by zero and numeric overflow produce invalid results, not ordinary zero values.

<a id="比较运算"></a>
## Comparisons

With the same `x = 6.0` and `y = 2.0`:

| Operator | Example | Result | Meaning |
|---|---|---|---|
| `==` | `x == y` | False | Equal |
| `!=` | `x != y` | True | Not equal |
| `<` | `x < y` | False | Less than |
| `<=` | `x <= 6` | True | Less than or equal |
| `>` | `x > y` | True | Greater than |
| `>=` | `x >= 6` | True | Greater than or equal |

Numeric values support all six comparisons. Boolean and state operands support only `==` and `!=`; state text must match the value table exactly, and text such as `'Charge'` or `'charge '` that differs from the table is rejected with the table's spelling. Chained comparisons such as `0 <= x < 10` combine the comparisons with `and`. A single `=` is invalid, as is an undeclared enum label.

<a id="布尔组合与未知状态"></a>
<a id="逻辑-and-or-not"></a>
## Boolean combinations and unknown values

Use `and`, `or`, and `not` on boolean conditions. Numeric values are not implicitly treated as booleans. Operators `&`, `|`, `~`, `&&`, `||`, and `!` are not substitutes.

| A | B | `A and B` | `A or B` |
|---|---|---|---|
| True | True | True | True |
| True | False | False | True |
| True | Unknown | Unknown | True |
| False | False | False | False |
| False | Unknown | False | Unknown |
| Unknown | Unknown | Unknown | Unknown |

`not Unknown` remains unknown. Quality and error information is still recorded: a decisive boolean result does not hide undefined names or turn an invalid numeric value into zero.

<a id="time-conditions"></a>
## Time in conditions

A rule condition can combine signals with time, for example "the counter is at least 18 after 15:59:13", "15 seconds after the recording started" or "charging between 22:00 and 06:00 each day". Three names stand for time in a condition:

| Name | What it is | Compared with | Example |
|---|---|---|---|
| `time` | The date and time recorded in the file | A date and time in quotes, or `"FILE@SECONDS"` | `time >= "2026-07-03 15:59:13"`, `time < "vol3.asc@4"` |
| `elapsed` | Seconds since the recording started | A number without quotes, in seconds; use `quantity` for other units | `elapsed >= 15`, `elapsed < quantity(10, "min")` |
| `time_of_day` | The time of day recorded in the file, repeating every day | `"HH:MM"` or `"HH:MM:SS"` in quotes; seconds may have decimals | `"08:00" <= time_of_day < "09:30"` |

A complete example (three volumes, the configuration, the run command, the actual results and how to read them) is in [Time in rules](rules.md#rule-time-conditions).

### How to write them

- **Compare with a constant only.** The operators are `<`, `<=`, `>` and `>=`; the constant may be on either side. Comparisons can be chained: `"2026-07-03 15:59:13" <= time < "2026-07-03 15:59:21"` is the same as `time >= "2026-07-03 15:59:13" and time < "2026-07-03 15:59:21"`.
- **Combine with signal conditions by `and`, `or` and `not`**, for example `counter >= 18 and time >= "2026-07-03 15:59:13"`.
- **Write the constant itself.** `elapsed >= 600` works, `elapsed >= 10*60` does not; for minutes write `elapsed >= quantity(10, "min")`. The unit of `quantity` must be a time unit (`s`, `ms`, `min`, `h` and so on).
- **A period across midnight is two parts joined by "or".** From 22:00 to 06:00 the next day is `time_of_day >= "22:00" or time_of_day < "06:00"`; `"22:00" <= time_of_day < "06:00"` means "not before 22:00 and before 06:00", which is never true.
- **Time is never unknown.** A time comparison is only true or false. So `counter >= 18 and time >= "2026-07-03 15:59:13"` is a known false before 15:59:13, even if the counter has expired then; after 15:59:13 it is the same as `counter >= 18` alone.
- **The written moment is where the activity starts or ends.** Each written moment is converted to the analysis time, and the condition is checked again at that moment even when no frame is there, so an activity starts and ends exactly at the written time, not at the next frame. An activity that ends because a time comparison turns false has the status `ended` (a known end), as when a signal condition turns false.
- The time axis counts whole nanoseconds: `time > T` becomes true 1 ns after T and `time <= T` becomes false 1 ns after T; `>=` and `<` change at T itself.

### How a written time is matched to the data

- **`time`** compares the date and time recorded in the file, written as for the [`--range`](frame-convert.md#convert-range) of file conversion. When an ASC date line, or a BLF or MF4 file header, records the date, write a date and time such as `"2026-07-03 15:59:13"`, or `"2026-07-03 3:59:13 pm"`; without am/pm it is read as 24-hour time. With several files, a date and time is converted with the last file whose recording started at or before it. `"FILE@SECONDS"` uses the seconds stored in that file's frames (the seconds at the start of an ASC line, or the seconds from the start of that BLF or MF4 file); each volume counts from 0. With a single input file the seconds alone are enough, for example `"3"`. The comparison uses the local date and time written in the file and does not convert by the computer's time zone, so no time zone is written for ASC and BLF. Signal tables and memory sources with absolute times take a date and time that may carry a time zone; see the table below.
- **`elapsed`** counts from the start of the recording. Its zero is the start time recorded by the first file, that is the ASC date line, or the BLF or MF4 file header: second 0 at the start of the lines of a converted ASC, and second 0 of the relative time in CANoe. An ASC without a date line uses second 0 inside the file; with several files the earliest start is used; raw frame CSV, signal tables and memory sources use the first record. Measured signals in MDF use the file header, like MF4 frames. `dataset.domain` does not move this zero.
- **`time_of_day`** compares the recorded time of day, which repeats every day. It is converted day by day with the conversion of `time`, only for the days the data cover. For signal tables and memory sources with absolute times, the local time of day follows the source's `time.timezone`.

### What each source supports

| Source | `time` | `elapsed` | `time_of_day` |
|---|---|---|---|
| ASC, BLF or MF4, or measured signals in MDF, with a recorded date | A date and time; `"FILE@SECONDS"` | Yes | Yes |
| ASC without a date line | `"FILE@SECONDS"` only | Yes | No |
| Raw frame CSV | As the time column is written: a date and time with a time zone after the time (not needed when the source sets `time.timezone`); a time of day when the column holds only times of day; a numeric timestamp in quotes, such as `"1783065558.5"` | Yes | Yes when the column holds only times of day, or dates and times with `time.timezone` set on the source; not with numeric timestamps |
| Signal table, memory source, absolute times (`time.time_type: absolute`) | A date and time. A time zone in the constant (such as `"2026-07-03 15:59:13+08:00"`) is used; without one the source's `time.timezone` is used; with neither it is an error | Yes | Yes when the source sets a fixed time zone (`UTC` or `±HH:MM`) |
| Signal table, memory source, relative times | No | Yes | No |

For signal tables and memory sources with absolute times, the analysis time is the recorded UTC time (plus `time.offset`), so dates and times can be converted: the converted moment is the UTC time of the constant plus `time.offset`, and the seconds in the result tables and the run summary are UTC seconds. A source with relative times counts from its own start and has no date, so only `elapsed` can be used with it. `time_of_day` needs a fixed time zone because the offset of a region name (such as `Asia/Shanghai`) can change during the year.

#### Example: a signal table with time zones

A decoded signal table whose time column holds dates and times with a time zone (the first three lines below; 15 rows in all, one every 2 seconds, `x` is 16, 17, 18, 19, 20, 32 … 52):

```text
time,x
2026-07-03T15:59:06+08:00,16
2026-07-03T15:59:08+08:00,17
```

The source sets `time_type: absolute` and also `timezone: '+08:00'`, so dates and times without a time zone in conditions, and `time_of_day`, are read as +08:00:

```yaml
sources:                                                    # Input sources
  - name: tab                                               # Source name
    source_type: signal_csv                                 # A decoded signal table
    path: sig_iso.csv                                       # The table; its time column looks like 2026-07-03T15:59:06+08:00
    time_column: time                                       # Header of the time column
    time:                                                   # How the time column is read
      time_type: absolute                                   # Absolute times: the analysis time is the recorded UTC time
      unit: ISO8601                                         # The time column holds ISO dates and times
      timezone: '+08:00'                                    # Constants without a time zone, and time_of_day, use this zone
signals:                                                    # Analysis signals
  - name: x                                                 # Name used in expressions
    source: tab                                             # Source of the signal
    field: x                                                # Column name in the table
    unit: '1'                                               # No unit
    valid_for: 3s                                           # A row's value is used for at most 3 s
rules:                                                      # Rules
  - name: from_13                                           # From 15:59:13 on
    rule_type: condition_duration                           # One activity while the condition holds
    condition: x >= 18 and time >= "2026-07-03 15:59:13"    # No time zone in the constant, so the source's +08:00 is used
  - name: before_21_each_day                                # Each day before 15:59:21
    rule_type: condition_duration                           # One activity while the condition holds
    condition: x >= 18 and time_of_day < "15:59:21"         # Local time of day in the source's +08:00
```

The event table of an actual run:

```text
Event no.,Rule,Start (s),Confirmed (s),End (s),Status,Note
1,before_21_each_day,1783065550,1783065550,1783065561,ended,
2,from_13,1783065553,1783065553,1783065574,still active when the data ended,missing
```

The analysis time of an absolute source is UTC seconds: 1783065546 is 2026-07-03 15:59:06 (+08:00), so 1783065553 is 15:59:13 and 1783065561 is 15:59:21. `x` is at least 18 from the row at 15:59:10; `from_13` starts at the written 15:59:13 and is still active at the last row; `before_21_each_day` ends at 15:59:21 when its time comparison turns false, `ended`. The `note` of the run summary says `from_13: time >= 2026-07-03 15:59:13 -> 1783065553 s on the analysis time axis`. A constant may carry its own time zone, such as `"2026-07-03 15:59:13+08:00"` or `"2026-07-03 07:59:13+00:00"`; then the constant's zone is used. When the source sets `time.offset`, the converted moment is shifted by that offset as well.


### Several sources

The time of a rule is converted with the recorded times of the source of the signals in its conditions. When those signals come from several sources, or a condition has only time while the configuration has several sources, write `time_source: SOURCE` on the rule (see [`time_source`](rules.md#rule-time-source)). With one source it is not needed. When `time_source` is a signal table or a memory source and the rule compares `elapsed`, at least one of its signals must be used by a result; otherwise the source is not read, its first record is unknown, and the configuration check reports an error. A rule that compares only `time` and `time_of_day` does not need that source to be read.

### Writings that are rejected

| Writing | Error (excerpt) | Write instead |
|---|---|---|
| `time == "2026-07-03 15:59:13"` | `time cannot be compared with == or !=: time runs continuously, so it equals one moment only at a single point; write a range instead, for example "2026-07-03 15:59:13" <= time < "2026-07-03 15:59:14"` | A range |
| `elapsed * 2 > 10` | `elapsed can only be compared with a constant using <, <=, > or >=, for example elapsed >= 600; it cannot be calculated with, compared with a signal or passed to a function` | `elapsed > 5` |
| `time_of_day > counter` | `time_of_day can only be compared with a constant, not with the signal counter` | Compare with a constant |
| `time < elapsed` | `time and elapsed cannot be compared with each other; compare each with a constant` | Compare each with a constant |
| `elapsed >= 10*60` | `elapsed can only be compared with a constant, not with a calculation` | `elapsed >= 600` or `elapsed >= quantity(10, "min")` |
| `elapsed >= "15"` | `elapsed is compared with a number of seconds without quotes` | Drop the quotes |
| `time >= 15` | `time is compared with text in quotes` | Add quotes; to count seconds use `elapsed` |
| `where(elapsed >= 5, counter, 0) > 1`, `(elapsed >= 5) == True` | `a time comparison can only be combined with signal conditions by and, or and not` | Combine with `and`, `or`, `not` |
| Time in the `expr` or `condition` of a derived item or calculation | `elapsed can only be used in rule conditions (condition, enter_condition, exit_condition, start_condition, end_condition, from_condition, to_condition); derived items, calculations and per-message formulas cannot use it` | Put it in the rule condition; a calculation takes that rule's activities with `scope: {rule: RULE}` |
| A signal or derived item named `time` | `time is reserved for time conditions in rules (time, elapsed and time_of_day), so a signal cannot be named time` | Rename it, for example to `time_value` |
| `time_of_day >= "2026-07-03 15:59:13"` | `time_of_day is a time of day without a date; write "15:59:13"` | Only the time of day; to compare a date and time use `time` |
| `time >= "15:59:13"` on ASC, BLF or MF4 | `"15:59:13" has only a time of day; ASC, BLF and MF4 files record dates and times, so write the date too` | Add the date, or use `time_of_day` |
| `time >= "vol9.asc@3"` | `"vol9.asc" is not one of the input files; the input files are: vol1.asc, vol2.asc, vol3.asc` | A file of this source |
| `time >= "3"` with several input files | `"3" is seconds stored in the frames; with several input files write "FILE@SECONDS"` | `"vol1.asc@3"` |
| `time` or `time_of_day` on a signal table or memory source with relative times | `time needs dates and times, but source tab is a signal table with relative times: they count from the source's own start and have no date` | Use `elapsed` |
| A date and time without a time zone on an absolute signal table that sets no time zone | `"2026-07-03 15:59:13" has no time zone, and source tab sets none, so the moment it means is not known` | Add a time zone after the time, or set `time.timezone` on the source |
| `time_of_day` on an absolute signal table that sets no time zone | `time_of_day needs the local time of day, but source tab sets no time zone, so only the UTC time of its records is known` | Set `time.timezone` on the source |
| `time_of_day` when the source's `time.timezone` is a region name | `time_of_day needs a fixed time zone (UTC or ±HH:MM), but source tab sets Asia/Shanghai, whose offset can change during the year` | Use a fixed offset such as `+08:00` |
| `time` with only a time of day on a signal table | `"15:59:13" has only a time of day; source tab records dates and times, so write the date too` | Add the date; to compare only the time of day each day use `time_of_day` |
| `"FILE@SECONDS"` or only seconds on a signal table | `"3" counts seconds within an ASC, BLF or MF4 file, but source tab is a signal table whose times are dates and times` | Write a date and time, or use `elapsed` |
| A dated `time` on an ASC without a date line | At run time: `… has no date (no ASC date line), so time cannot use a date and time; write "FILE@SECONDS" with time, or compare elapsed` | `"FILE@SECONDS"` or `elapsed` |

Each error also gives the position (line and column) and the condition as written. Common cases and fixes are also listed in [Troubleshooting](troubleshooting.md#time-condition-errors).

### Limits

- Only in rule condition fields (`condition`, `enter_condition` and `exit_condition`, `start_condition` and `end_condition`, `from_condition` and `to_condition`); `window_delta` has no condition field. Not in derived items, calculations or per-message formulas.
- This version has no calendar conditions such as the day of the week or a date of the month; time cannot be calculated with or compared with signals. Questions such as "more than one hour after the last charge ended" need [windows](windows.md) or [pairs](sequences.md).
- `time` and `time_of_day` compare the times recorded in the file. When the logger clock is wrong or a date line is wrong (for example an afternoon written as am), the converted moments are wrong too, as with `--range`; `chronaxis inspect` shows the recorded start and end of each file.
- `time_of_day` with a region time zone (whose offset changes during the year) is not supported in this version; on a computer without a time zone database, a region name is already rejected when the configuration is read.
- The fast integrator (`chronaxis fast`) takes no rules, so time conditions do not apply there.

<a id="支持的函数"></a>
<a id="内置函数"></a>
## Supported functions

Set `config_version: 4` (an integer) to use automatic conversion between registered units and the functions below. The current development version accepts configuration version 4 only.

| Task | Expression | How to read the result |
|---|---|---|
| Report power in kW | `to_unit(power, "kW")` | 1500 W becomes 1.5 kW. Both the number and the unit change. |
| Specify a threshold's unit | `voltage > quantity(500, "mV")` | The threshold is 0.5 V whether the signal uses V or mV. |
| Select a power signal using a switch | `where(use_left, left_power, right_power)` | A true Boolean switch selects the left signal. A missing value or an update on the right has no effect. An unknown switch produces an unknown value. |
| Find the smallest or largest value at this instant | `minimum(t1, t2, t3)`, `maximum(t1, t2)` | Compare at least two compatible numbers. A missing required temperature makes this instant's result unknown. |
| Limit a value to a range | `clip(power, quantity(1.25, "kW"), quantity(2, "kW"))` | For inputs of 1 and 3 kW, the two results expressed in kW are 1.25 and 2. Their sample mean is 1.625 kW. |
| Square a signal or take a square root | `square(current)`, `sqrt(square(current))` | −3 A squared is 9 A²; its square root is 3 A. A negative value has no real square root. A value with unit A cannot be square-rooted directly. |

For sample statistics, each actual update of the selected signal counts. Switching branches also counts. Refreshing a switch without changing its state does not add a sample, nor does updating only the inactive signal. Simultaneous updates form one group. Use `where` to select a value and `calculations[].condition` to decide whether a period participates in a calculation.

### Complete built-in function reference

Parameters are positional unless shown as keywords: the tolerances of `isclose` and the options of `lookup` are keyword arguments. Inputs such as `x`, `a`, and `b` can be declared signals or valid expressions. Quote unit and table literals; `"mV"` is not a signal name. Invalid declarations fail loading/validation. Invalid data at one update produces an invalid result with a quality reason.

| Complete call | Parameters and static requirements | Return value, unit, and data errors |
|---|---|---|
| `abs(x)` | One numeric argument; no keywords | Same-type absolute value; the minimum int64 value overflows |
| `isclose(a, b, atol=value, rtol=value)` | Comparable numbers; both tolerances required, as finite nonnegative numeric literals | Boolean; see the comparison rule and tolerance units below. Invalid inputs or intermediates produce unknown |
| `quantity(value, "unit")` | A finite numeric literal, optionally signed; not a signal or `1/10`. Integers must fit the 64-bit range; registered unit literal required | A constant with explicit scale and unit; quantity(500,"mV") means 500 mV and creates no sample update |
| `to_unit(x, "unit")` | Numeric input and a registered, quantity-compatible unit literal | Converts the same physical value; promotes to float64 if needed. Precision/range failure makes the value invalid |
| `where(condition, when_true, when_false)` | Exactly three arguments; Boolean condition and compatible numeric branches. Both branches must have valid names, syntax, types, and units | Uses only the chosen branch's value and quality. Unknown condition gives unknown; an inactive branch cannot hide an undefined name |
| `minimum(a, b, ...)`, `maximum(a, b, ...)` | At least two compatible numeric inputs. A bare constant can be ambiguous when declared scales differ; use quantity | Pointwise minimum/maximum, normally in [canonical units](#canonical-units); a missing required input propagates rather than being ignored |
| `clip(x, lower, upper)` | Three compatible numbers; lower must not exceed upper. Constant inverted bounds fail validation; dynamic inversion is invalid at runtime | Clamps x to the closed interval. Necessary invalid inputs propagate. Use quantity to make bound units explicit |
| `square(x)` | One numeric argument with a unit that can be squared; explicitly convert absolute Celsius to K first | Squared value and unit; integer or floating overflow is invalid |
| `sqrt(x)` | One numeric argument; known quantity exponents must permit square roots. Scale is normalized first | float64 with the square-root unit; negative values are invalid. sqrt(square(current)) is an absolute magnitude |
| `mod(a, b)` | Same-type int64/uint64 inputs, unit 1; bare integers adapt to that type | Same-type remainder, with the divisor's sign; zero divisor is invalid |
| `bit_test(x, bit)` | Unit-1 integer x; integer literal bit in 0–63 | Boolean; signed values use 64-bit two's complement; input invalidity propagates |
| `bit_extract(x, start, width)` | Unit-1 integer x; integer literals start in 0–63 and width in 1–64-start | uint64, unit 1; bit 0 is the least significant bit |
| `to_int64(x)`, `to_uint64(x)`, `to_float64(x)` | Numeric input; explicit to_unit/quantity scale takes precedence, otherwise use canonical units | Requested type and selected unit; fractions are not truncated, overflow never wraps, and inexact conversion is invalid |
| `enum_code(x)` | Enum input retaining its integer code and code_dtype; not a label string | Original int64/uint64 code, unit 1, with its independent code quality; never inferred from a label |
| `lookup(x, "table", mode="linear", bounds="invalid")` | Numeric x; registered table name and option strings must be literals. Two positional arguments; options keyword-only | Table output unit; linear returns float64, step modes use the table type. See [lookup](#lookup-reference) |

For example, `where(enabled, power, missing_name)` fails validation even if enabled is always true. `minimum(v_in_V, v_in_mV, 1)` cannot decide whether 1 means V or mV; write `quantity(1,"V")`. A bare constant inherits a declared scale only when that scale is unambiguous.

<a id="enum-code"></a>

### Integer flags, enum codes and casts (version 4)

Use these expressions in `derived.<name>.expr`, `rules[].condition` or `calculations[].expr`. For a state declared as `int64` or `uint64`, `state == 0x1` works directly without an enum mapping. A state signal with a value table also accepts text, for example `state == "charging"`, which is replaced by the matching code when the configuration is checked. With an `enum`, `mode == "charge"` compares labels, and `mode == 0x1` is replaced by that code's label; when the label is also used by another code, write `enum_code(mode) == 0x1`, which compares the retained integer code.

| Function and arguments | Meaning and requirements |
|---|---|
| `mod(x, y)` | Remainder of dimensionless integers of the same type; a zero divisor gives an invalid value |
| `bit_test(x, bit)` | Boolean test of one bit; bit is a constant integer from 0 through 63, starting at the least significant bit |
| `bit_extract(x, start, width)` | Extract consecutive bits as uint64; start is 0–63 and width is 1–64-start, both integer constants |
| `to_int64(x)`, `to_uint64(x)`, `to_float64(x)` | Explicit numeric casts; fractions are not truncated and overflow does not wrap. An inexact conversion is invalid |
| `enum_code(x)` | Read the retained integer code rather than reverse-mapping its label. Distinct codes sharing a label stay distinct; a valid unmapped code is also available |

Bit functions require unit `1` int64/uint64 input. For flags=6 (binary 110), `bit_test(flags,0)` is False and `bit_extract(flags,1,2)` is 3. Signed integers use 64-bit two’s complement. In-memory enums require `code_dtype` and original codes when using `enum_code`; DBC enums obtain the code type from the signal definition. Invalid records remain invalid.

Casts retain physical meaning and use canonical units by default. For example, 1500 mV becomes 1.5 V and cannot be represented exactly as an integer. To request integer millivolts, write `to_int64(to_unit(voltage, "mV"))`.

<a id="abs-x-取绝对值"></a>
### `abs(x)`: absolute value

`abs(x)` takes exactly one positional numeric argument. It does not accept keywords such as `abs(x=current)`. Taking the absolute value of the minimum int64 value overflows and is invalid.

<a id="isclose-a-b-atol-rtol-允许误差的比较"></a>
### `isclose(a, b, atol=..., rtol=...)`: tolerance comparison

`isclose(a, b, atol=..., rtol=...)` takes exactly two positional arguments and requires both tolerance keywords. Tolerances must be finite, nonnegative numeric literals; they cannot be signals or expressions such as `1/10`.

For example, `isclose(voltage, 400, atol=0.1, rtol=0)` allows an absolute difference of 0.1 V. A bare comparison constant first inherits the other input's declared unit. Both values then convert to canonical units; `atol` is expressed directly in that canonical unit, and `rtol` is dimensionless. The test is:

```text
abs(a - b) <= atol + rtol * abs(b)
```

With voltage declared in mV and equal to 500.0, `isclose(voltage,501,atol=0.1,rtol=0)` compares 0.5 V and 0.501 V using a 0.1 V tolerance: True. To allow 0.1 mV, use `atol=0.0001` (V): False. The equivalent V input uses `isclose(voltage,0.501,atol=0.0001,rtol=0)` and also gives False. Neither quantity nor a signal/expression is accepted for atol. Using to_unit(...,"mV") does not prevent comparison from normalizing to V.

With `a=102`, `b=100`, `atol=0`, and `rtol=0.02`, it returns true. The relative term uses `b`, so the operation is not necessarily symmetric. An invalid operand makes the condition unknown.

<a id="运算优先级"></a>
<a id="运算先后顺序"></a>
<a id="lookup-reference"></a>
### One-dimensional lookup and interpolation

Root `lookups` defines calibration points supplied by the user. Expression `lookup` maps an input coordinate to an output. Obtain the relationship from equipment specifications, measurements, or confirmed data; it is not a built-in voltage-to-power law.

| Field in `lookups[]` | Type and requirement | Meaning |
|---|---|---|
|name|Required unique table name; at most 64 tables|Chosen by the author and referenced as a string in lookup|
|points|Required 2–4096 `[input, output]` pairs|Strictly increasing, nonduplicate input coordinates; finite numbers only, not Boolean or text|
|input_unit|Required registered unit string|Unit of the first column; call input must convert to it|
|unit|Required registered unit string|Unit of the second column and lookup result|

Input coordinates must be exactly representable as float64. Linear-mode outputs must also convert exactly to float64. Step modes can retain int64/uint64 values. If any output is floating point, every output must convert exactly to float64. A negative integer and a positive integer above the int64 maximum cannot share one integer table.

Call `lookup(x, "curve", mode="linear", bounds="invalid")` with exactly two positional arguments. The optional mode and bounds arguments are keyword-only string literals.

| Option | Default and values | Behavior |
|---|---|---|
|mode|linear (default)|Linear interpolation between neighbors; an exact coordinate returns that point|
|mode|previous|Output at the nearest point to the left; an exact coordinate returns that point|
|mode|next|Output at the nearest point to the right; an exact coordinate returns that point|
|bounds|invalid (default)|Out-of-range inputs become invalid; no extrapolation|
|bounds|clamp|Out-of-range inputs use the closest endpoint output|

Unknown tables, unregistered/incompatible units, repeated coordinates, excessive points, dynamic table names, and invalid options fail validation. Missing data, precision loss, and out-of-range values under the default policy are invalid at runtime. The complete [calibration-curve configuration](../examples/lookup-power.yaml) includes ASC input, DBC bindings, and the point table.

#### Example: voltage to calibrated power

Use the [ASC calibration example](../examples/lookup-power.yaml) with its `data/joint.asc` and `data/joint.dbc`. Run `python -m chronaxis run lookup-power.yaml --output result`. The table maps 3 V to 10 W and 11 V to 50 W. At 7 V, `lookup(voltage,'curve')` interpolates to 30 W; `mode='previous'` selects 10 W and `mode='next'` selects 50 W. Out-of-range input is invalid unless you request `bounds='clamp'` to use the nearest endpoint.

From 0 s up to, but excluding, 3 s the three readings are 3, 7 and 3 V. They give 10, 30 and 10 W, so the session result `rated_power` is about 16.67 W: the sample mean of the three power values.

Use `mod`, `bit_test` or `bit_extract` for integer operations. For a flag word of 6 (binary 110), `bit_test(flags,0)` is false and `bit_extract(flags,1,2)` is 3. Use `to_int64`, `to_uint64` and `to_float64` for explicit conversions. Values that cannot be represented exactly are invalid; fractional values are not silently truncated.

## Operator precedence

From highest to lowest: parentheses and function calls; unary `+`/`-`; `*`/`/`; `+`/`-`; comparisons; `not`; `and`; `or`. Arithmetic operators at the same precedence evaluate left to right. For `x=6` and `y=2`, `x + y * 2` is 10, while `(x + y) * 2` is 16. Use parentheses whenever grouping would otherwise be hard to read.

<a id="单位规则"></a>
<a id="单位怎么参与计算"></a>
## Units

A literal in `current > 5` uses the current signal's unit, for example 5 A. Likewise, `voltage + 1` adds 1 V. Multiplication or division by a bare scalar, such as `current * 2` or `current / 2`, retains A.

Supported unit combinations include V × A → W, W × s → J, A × s → A·s, their commutative multiplication forms, and V / V → dimensionless. Version 4 converts compatible registered units: 500 mV + 2 V gives 2.5 V; V divided by A gives Ohm. A supplied scale or offset describes the whole conversion; the unit factor is not applied again. Subtracting two temperatures yields a temperature difference. Convert Celsius explicitly to K before multiplying.

For a custom unknown unit combination, you may explicitly label the derived result, but the unit relationship remains `unverified`: the program has not verified that physical relationship. A label does not prove compatibility.

<a id="类型与整数精度"></a>
<a id="类型-整数精度和错误发生在哪里"></a>
<a id="canonical-units"></a>
### Canonical units

Canonical units are the common calculation scales. Output units can be selected separately; isclose.atol follows this table.

Compound names prefer registered W and J, such as W/s for a power rate, 1/W for reciprocal power and 1/J for reciprocal energy. These names can be parsed again as units. A shorter name does not replace numeric conversion: mA×V retains its factor of one thousandth, N*m remains torque rather than J, and absolute temperatures remain distinct from temperature differences.

| Input | Canonical unit |
|---|---|
|%, 1|1|
|mV, kV, V; mA, kA, A; mW, kW, MW, W|V; A; W|
|Wh, kWh, MWh, kJ, MJ, J; Ah, mAh, A*s|J; A*s|
|ms, us, ns, min, h, s|s|
|degC, K; delta_degC, delta_K|K; delta_K|
|mOhm, kOhm, MOhm, Ohm|Ohm|
|deg, rad; rpm, rad/s|rad; rad/s|
|kPa, MPa, bar, Pa|Pa|
|km, cm, mm, m; km/h, m/s|m; m/s|
|L, mL|m^3|
|kN, N; Nm, N*m; Hz|N; N*m; Hz|

## Types and integer precision

Integer and fractional signals can be combined and compared directly; the result is computed as float64. A `float64` current and an `int64` ratio can simply be multiplied, with no conversion first; `minimum`, `maximum`, `clip`, `isclose` and the two branches of `where` behave the same way. Each integer taking part is first checked for exact representation in float64 (every integer with absolute value up to 2^53 qualifies); when it cannot be represented, that point is invalid rather than rounded to a nearby number. The only numeric mix still rejected is arithmetic between an `int64` signal and a `uint64` signal (comparing them is allowed): convert one of them with `to_int64`, `to_uint64` or `to_float64`. Version 4 unit conversion may also promote integers to float64. Python functions `float()` and `int()` are not supported. A numeric literal, such as integer `2` multiplied by a `float64` signal, is handled as a literal and is allowed.

Comparisons between `int64` and `uint64` signals use exact integer comparisons. Comparing a `float64` signal with an integer signal requires consistent input types. A comparison literal can lie outside the signal's range: for example, `9223372036854775808` is greater than every int64 value. An integer literal used in arithmetic must fit the required numeric range.

<a id="配置错误与运行时无效值"></a>
## Configuration errors and runtime invalid values

Undefined names, incompatible units, and unsupported functions are configuration errors. Missing input values, runtime division by zero, and overflow invalidate the affected value and retain the reason. See [concepts](concepts.md) and [execution](execution.md) for quality, missing data, and result handling.

<a id="不支持的语法及替代方式"></a>
<a id="不支持的写法及替代办法"></a>
## Unsupported syntax and alternatives

| Unsupported syntax | Alternative or explanation |
|---|---|
| `**`, `%`, `//`, `@` | In version 4 use `square(x)` for a square or `mod(x,2)` for an integer remainder. Floor division and matrix multiplication are unsupported. |
| `&`, `\|`, `^`, `~`, `<<`, `>>` | In version 4, use `bit_test(flags,0)` for the lowest bit or `bit_extract(flags,1,2)` for the next two bits. |
| `in`, `not in`, `is None`, `is not None` | Combine explicit enum comparisons with `or`; use the quality rules for missing data. |
| Attributes, indexing, slicing, such as `battery.current`, `x[0]`, or `x[1:3]` | Bind original values to simple signal aliases. Expressions do not expose arrays or arbitrary history indexing. |
| `min`, `round`, `float`, `x.mean()` and other calls | For the smaller value use `minimum(x,y)` in version 4. Use the named functions on this page. |
| `*items`, `**options` argument expansion | Use the fixed signatures above. |
| Containers, comprehensions, `x if flag else y` | Use `where(flag,x,y)` in version 4 for conditional selection. |
| Assignment, `lambda`, `import` | Expressions are not executable Python programs. |
| `None`, complex numbers, bytes, string operations | Use strings for enum labels or literal arguments such as table names and units. |
| Calculations with time, time compared with signals, such as `time + 5`, `elapsed > counter` or `elapsed * 2 > 10` | `time`, `elapsed` and `time_of_day` are compared with constants in rule conditions only; see [Time in conditions](#time-conditions). |

The runnable [expression checks](../examples/readability_examples.py) verify actual results on both calculation backends. They demonstrate the supported expression language, not general Python execution.

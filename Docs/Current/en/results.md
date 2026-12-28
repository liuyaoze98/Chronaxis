# Understanding analysis results

<a id="读取分析结果"></a>

<a id="默认输出直接看区间和数值"></a>
<a id="默认输出-直接看区间和数值"></a>
## Default output: intervals and values together

Ordinary configurations can omit `outputs`. After running, open the readable CSV files. Calculations for the same event or window are already on one row, so you do not need to join IDs or convert nanoseconds yourself. Files use UTF-8 with a BOM so that Windows spreadsheet software reads user names, such as Chinese rule or signal names, correctly. Values are not rounded merely for display.

To see what the output looks like first, open [Example results](example-results.md): each complete configuration has its command, actual result tables and an explanation of the values. This page explains the fields; configuration files and result files have different structures.

For example, the [conditional energy example](conditional-energy.md) produces one qualifying interval. These are the actual output headers and values:

| Event no. | Rule | Start (s) | End (s) | Status | Note | energy_kwh (kWh) | energy_kwh status | energy_kwh note | Statistics start (s) |
|---|---|---|---|---|---|---|---|---|---|
| 1 | eligible | 61 | 122 | ended | | 0.06777777777777777 | complete | | 61 |

This reads: event interval (`Event no.`) 1 for rule `eligible` starts at 61 seconds and ends at 122 seconds, with energy **0.06777777777777777 kWh**. The interval status `ended` means it ended normally, and `Note` is empty; `complete` means this calculation is complete. The interval includes 61 and excludes 122: `[61,122)`. The last column `Statistics start (s)` is where the metrics actually begin, determined by the rule's `selection_origin`; rows without event metrics leave it blank. A whole-event integral does not also display confirmation time. `Confirmed (s)` appears when requested event, window, pairing, or other results need it. Start/end remain actual times; no extra duration is calculated just for presentation.

| Requested result | Default file | How to read it |
|---|---|---|
| Session statistics | `session_results.csv` | Session results: one row combines the session's metrics, each with its own unit column `<name> (<unit>)`, status column `<name> status` and note column `<name> note`. |
| Events and event-scoped statistics | `event_results.csv` | Event results: interval number, rule, and endpoints appear once; metrics follow across the row. |
| Windows and window-scoped statistics | `window_results.csv` | Window results: `Window no.` numbers the windows; `Event no.` refers to interval numbers in the event table, and several numbers mean several parent events. |
| Request/response pairing | `pair_results.csv` | Pairing results: `Request event no.` and `Response event no.` refer to the event table. Decision times and delays use seconds. |
| `select` details | `selection_results.csv` | Selection results: each update's value, unit, validity, and true/unknown selection state. |
| v4 result aggregations | `aggregation_results.csv` | One row per group, with value, unit, candidate and included counts, and exclusions. Published filenames carry the run timestamp. |
| Explicitly requested contributions or input trace | `contributions.csv`, `input_trace.csv` | Contribution details and input trace: requested locations and reasons. Ordinary runs do not produce them. |
| Explicitly requested event report | `event_report.txt` | A text file: per rule the count, start and end times, durations, the input file and the time inside that file. See [Event report](#event-report). |
| Every run (written by default, can be turned off) | `run_report.html` | A page to open in a browser: inputs, settings, rules, event timeline, result tables, data quality and the signal curves around the events. It is for people; programs keep reading the tables above and the run manifest. See [HTML report](html-report.md). |

Shared dataset, entity, and session names are stored once in the publication manifest under `presentation.common_identity`. Identity columns are added to tables only when several values occur. Interval numbers are local to this output and cannot join separate runs. Signal CSV, signal MF4 and ASC, BLF or MF4 frame exports retain their own data formats rather than these result-table layouts.

Time columns use exact decimal seconds, such as `922.346858001`, preserving nanosecond precision. They retain the analysis origin instead of resetting at the first result or inventing a date/timezone. Absolute coordinates also retain their actual numerical meaning; a timestamp lacking a date cannot be interpreted as a clock time on an assumed day.

Read each metric's own status. `complete` means complete, `partial` means only the calculable portion is included, and `indeterminate` means no usable number can be given. A blank cell is not zero. The interval status `data interrupted` differs from `still active when the data ended`; the other interval statuses are `ended`, `timed out` and `instant` for point events. Note columns turn quality flags such as `missing`, `expired` or `decode failed` into text; a blank explanation does not establish real-world input correctness.

When no event exists, the output keeps an empty table and a manifest `result_messages` entry, for example `the condition held, but not long enough`. It does not fabricate a zero-energy row. A rule may encounter unknown periods while still producing a complete calculation for a particular event. One missing metric does not change the status of the others.

In two cases the event table gets more columns **after** the existing ones; the existing columns keep their positions:

| Added columns | When | Meaning |
|---|---|---|
| `Jump (s)` | The configuration has a [transition rule](rules.md#rule-transition) whose result is a span or that detects a lost frame | The jump, in rows of transition rules; empty in other rows. |
| `Last update (s)` | The configuration has a transition rule with `to_no_data` | The last update before the frame was lost; empty in other rows. |
| `Duration (s)`, `Start file`, `Start time in file (s)` | The [event report](#event-report) is on | The duration (end minus start, empty for instants), the input file the start falls in, and its time inside that file. |

With neither in use the event table is exactly as before. A script that reads the event table by column position must allow for the columns added at the end.

<a id="v4-aggregations"></a>
## Read aggregation results

See [result aggregation](aggregations.md) for configuration, sources, and grouping. The readable aggregation table lists name, group, value, unit, status, reason, and candidate/included/excluded counts. Candidates equal included plus definition-excluded plus quality-excluded rows. These counts do not measure time coverage.

included_partial_count counts the included partial values. Pairing counters matched_count, timeout_count, insufficient_observation_count, and pending_count distinguish successful, confirmed-timeout, insufficient-observation, and unresolved requests. discovery_complete states whether observation can establish that all candidates were discovered; it does not merely mean the available numbers are complete.

Read status, reason, and quality together. In the power example, load_mean_p95 is 19.5 W with two candidates and two included values. See [the actual output](example-results.md#power-statistics-yaml).

## Choose an exchange format for other software

The default is `readable_csv`; it need not be written. If another program requires the original flat fields, add this root fragment. If `outputs` already exists, add `tables` inside it instead of adding another root block.

```yaml
outputs:       # Additional result files to publish
  tables: csv  # Original flat fields with integer nanosecond times.
```

The only choices are `readable_csv`, `csv`, and `jsonl`. `csv` writes the original `events.csv`, `calculations.csv`, and related tables. `jsonl` writes corresponding line-delimited JSON records containing `row_schema_version` and `row`. One selected format produces one set of results, not readable and exchange copies together.

Python methods such as `iter_events` and `iter_calculations` always return the original typed rows regardless of file format.

Readable tables are arranged from the computed results without rereading logs. Arranging them adds a little export time; estimate it at your actual scale when results are large.

The remaining field descriptions apply to explicit `csv`/`jsonl` and typed APIs.

An ordinary calculation row directly contains `calculation_id`, `operation`, `scope`, `value`, `unit`, `status`, `reason`, and `quality`, plus dataset/entity/session identity, parent event or segment, and sequence. Access attributes directly, such as `row.value`.

Unless stated otherwise, timing examples below use default `actual` intervals. With `fixed` or `dbc`, confirmation durations, waits, change windows, and pairing `delay_ns` use the chosen period basis. Original time coordinates and signal expiry still use actual record time. See [Timing bases compared](intervals.md#timing-basis).

| Table / API | What each row answers |
|---|---|
| `calculations` / `iter_calculations` | Value, unit, coverage decision, and quality of a calculation in a session, event, or segment. |
| `events` / `iter_events` | Which rule started, was confirmed, and ended at which times, with its status and trigger. |
| `segments` / `iter_segments` | Which window produced which range, and its associated events. |
| `sequences` / `iter_sequences` | Which request matched which response, decision time, and delay. |
| `selections` / `iter_selections` | Explicitly selected sample time, value, type, unit, and validity. |
| `input_trace` / `iter_input_trace` | Input location and record kind when detailed tracing was requested. |
| `contributions` / `iter_contributions` | Per-message contribution or skip reason when `outputs.contributions=full`. |

<a id="coverage-status"></a>

Calculations return `SummaryCalculationRow` or `SummaryCoverageCalculationRow` with `coverage_status`, according to the operation. Ordinary `integral`, `duration`, `min_time`, `max_time`, `time_weighted_mean`, `sample_minimum`, `sample_maximum`, `sample_mean`, and v4 sample counts, variance, standard deviation, RMS and sample quantiles include `coverage_status` when `minimum_coverage > 0`. `sufficient` means the required observation, valid-value, and known-condition ranges meet the threshold; `indeterminate` means they do not, or cannot be determined. This is not a numerical coverage ratio and does not turn sample statistics into time-weighted statistics. Select details and per-message sums are outside this scalar group. An explicit zero or omitted threshold does not add the field.

Full fields are listed in [Summary row models](../reference/chronaxis.results.summary.md) (Chinese implementation reference). Matching CSV and JSONL fields represent the same facts. Exchange CSV includes a timestamped run manifest; JSONL rows include a version and row object. The manifest records the run and tables actually written. Readable `row_counts` count rows after presentation joins. A configuration hash is not an input-content hash and cannot prove two runs used identical data.

<a id="result-publication"></a>
<a id="结果怎样发布"></a>
## How results are published

The output directory can be reused. Every publication uses one local-time suffix, such as `20261103_091500_123456`, for its tables, manifest and requested export directory. For example, two runs into the same directory produce:

```text
results/
  session_results_20261103_091500_123456.csv
  run_report_20261103_091500_123456.html
  run_manifest_20261103_091500_123456.json
  session_results_20261103_092000_654321.csv
  run_report_20261103_092000_654321.html
  run_manifest_20261103_092000_654321.json
```
 A numeric suffix resolves same-time or concurrent collisions. This naming time does not change message times, interval boundaries or energy values. Existing files are never overwritten, and unrequested outputs are not created. Each run also writes `run_report_<suffix>.html`, the [HTML report](html-report.md), next to its manifest unless `--no-report` or `outputs.html_report: false` turns it off.

Files are written and closed in temporary storage, then published individually; the completion manifest is published last. Treat a set as complete only when its manifest exists and reports `completed`. Normal failure cleanup touches only files owned by this publication. An abrupt process termination or power loss may leave files without a completion manifest; they are not completed outputs and subsequent runs do not scan or delete them. The result-publication procedure on this page has been verified on Windows and in the Linux environment listed in [Installation](installation.md). Linux publication requires `renameat2`, target-filesystem support for `RENAME_NOREPLACE`, and a same-filesystem move. See that page for the scope of other systems and filesystems.

Use `manifest` in the CLI summary or `OutputManifest.manifest_path` from Python, then read the manifest's `outputs` list. Do not construct a fixed `run_manifest.json` path or pick an arbitrary/latest CSV from a shared directory. An open `AnalysisResult` can be published again to the same or another directory without rereading input. An explicit `work_dir` must still be new.

Names such as `event_results.csv` and `session_results.csv` in this chapter describe file purposes; actual publications insert the suffix before the extension. Saved teaching results retain their original filenames, so their download links do not imply fixed filenames for new runs.

<a id="event-report"></a>
<a id="事件报告-次数持续时间与所在文件"></a>
## Event report: counts, durations and input files

After finding intervals by a condition you often want to see at a glance how many times each condition occurred, from when to when, for how long, in which input file, and where in that file. The event table has the start and end times, but no totals and no file. With the event report on, the result folder gets one more text file, `event_report_<time suffix>.txt`, that puts these together.

It is written on request. Add one line to the configuration:

```yaml
outputs:
  event_report: true   # Also write the event report; left out or false writes nothing extra.
```

Or leave the configuration alone and add `--event-report` to this one run:

```text
chronaxis run analysis.yaml --output result --event-report
```

Both do the same. When it is off the file is not written and nothing extra is read; the results are exactly as before.

<a id="完整例子-两卷记录上的充电片段"></a>
### Complete example: charging across two volumes

The [complete configuration](../examples/event-report/analysis.yaml) and two volumes of synthetic data, [part-1.asc](../examples/event-report/part-1.asc) and [part-2.asc](../examples/event-report/part-2.asc), with [signals.dbc](../examples/event-report/signals.dbc), are in one folder (the same data as the [conditional energy example](conditional-energy.md)): `part-1.asc` is 0 to 89 s and `part-2.asc` is 90 to 123 s, read as one continuous recording. The state is 2 from 0 to 59 s, 0 at 60 s, and 2 again from 61 s until 122 s.

```yaml
config_version: 4                              # Configuration structure version.
dataset:
  name: charging_report                        # Name written to the results and the report.
sources:
  - paths: [part-1.asc, part-2.asc]            # Two volumes of one recording, in this order.
    dbc_by_channel:
      '1': signals.dbc                         # DBC for channel 1.
signals:
  - name: state
    field:
      frame_id: '0x100'
      signal: State
  - name: current
    field:
      frame_id: '0x100'
      signal: Current
rules:
  - name: charging_long
    rule_type: condition_duration
    condition: state == 0x2 and current >= 10  # State 2 and at least 10 A.
    minimum_duration: 60s
    duration_comparison: ">"                   # Strictly more than 60 s.
  - name: into_charging
    rule_type: transition
    from_condition: state == 0x0               # State before the jump.
    to_condition: state == 0x2                 # State after the jump.
outputs:
  event_report: true                           # Also write the event report.
```

The [event_report.txt](../examples/event-report/results/event_report.txt) actually written:

```text
Chronaxis event report
software  0.7.0
dataset   charging_report
times     seconds on the analysis time axis, not reset to zero
in file   time counted inside that file: the time at the start of an ASC line, or the time shown when the file is opened alone
duration  end minus start; it is not the duration calculation, which adds up only the time a condition was known to be true

Input files (source_1)
no.  file        first frame (s)  last frame (s)  date in file
1    part-1.asc  0                89              none
2    part-2.asc  90               123             none

Rules
rule           result        count  total (s)  shortest (s)  longest (s)
charging_long  events found  1      61         61            61
into_charging  events found  1

Rule definitions
charging_long  condition held; condition state == 0x2 and current >= 10; held for more than 60s; statistics start at the first true time
into_charging  strict jump from one state straight to another; from state == 0x0; to state == 0x2; minimum hold before the jump=0ns (default), minimum hold after the jump=0ns (default); result: one instant at the jump

Count by file (counted in the file where an occurrence starts, or where a transition jumps; in an overlap of two files, the earlier one)
file        charging_long  into_charging
part-1.asc  1              1
part-2.asc  0              0

Occurrences
no.  rule           start (s)  end (s)  duration (s)  status   starts in   at (s)  ends in     at (s)
1    charging_long  61         122      61            ended    part-1.asc  61      part-2.asc  122
2    into_charging  61                                instant  part-1.asc  61

Transitions (the jump of each transition rule; last update is the last frame before a signal was lost)
no.  rule           jump (s)  in file     at (s)  last update (s)  in file  at (s)
2    into_charging  61        part-1.asc  61
```

From top to bottom:

| Block | Content | How to read it |
|---|---|---|
| Header | Software version, dataset name and three notes | `times`: seconds on the analysis time axis, not reset to zero. `in file`: the time inside a file, the one you see when you open it — the seconds at the start of an ASC line, or the time axis of a BLF or MF4 opened alone. `duration`: end minus start. |
| `Input files` | First and last frame of each input file, and whether the file has a date | Neither volume here has a date line, so `date in file` is `none`. |
| `Rules` | One row per rule: result, count, and the total, shortest and longest duration | A rule without events still has a row, with count 0 and the reason under `result`. Instants have no duration, so the last three cells are empty. |
| `Rule definitions` | The type and the condition text of each rule | To see which condition a name stands for. |
| `Count by file` | Files in rows, rules in columns, counts in the cells | An event is counted in the file where it **starts**; a transition rule in the file where it jumps. |
| `Occurrences` | One row per event | `no.` is the `Event no.` of the event table. `starts in` and `at (s)` are the file and in-file time of the start; `ends in` and `at (s)` those of the end. |
| `Transitions` | One row per jump of a transition rule | Present only when the configuration has a [transition rule](rules.md#rule-transition). A rule that detects a lost frame also gives the time and place of the last update. |

`charging_long` here runs from 61 s to 122 s: it starts in the first volume and ends in the second, an interval across files. The line times of the two volumes continue from one to the next, so the in-file times are 61 and 122: in `part-2.asc`, the line that starts with `122` is the frame where it ends.

With the report on, the event table also gets three columns after the existing ones, so a spreadsheet can filter by file and sort by duration:

```text
Event no.,Rule,Start (s),Confirmed (s),End (s),Status,Note,Duration (s),Start file,Start time in file (s)
1,charging_long,61,121.000000001,122,ended,,61,part-1.asc,61
2,into_charging,61,61,,instant,,,part-1.asc,61
```

<a id="几种特殊情况"></a>
### Special cases

| Case | What the report writes |
|---|---|
| An interval across files | The files of the start and the end are written separately; it is counted in the file where it starts. |
| A moment in the overlap of two files | Both files are listed, joined with `+`, each with its own in-file time, for example `a.blf+b.blf` and `196.04+0.04`. The program does not record which frame of which file triggered it and does not guess; it is counted in the earlier file. |
| A moment in a gap between two files, or after the last file ends | The earlier file is written, with `(after last frame)` after the in-file time. Common for an end caused by an expired signal, and for the moment a transition rule finds a lost frame. |
| Files with a date | The detail rows get a `clock` column with the clock time of that moment (the date of the file plus the in-file time), for example `2026-07-03 04:18:42.232`. |
| `file_merge: move_to_follow` | The file is chosen by the moved times; the in-file time stays the file's own time, the one seen when the original file is opened. |
| Several sources in one analysis | File names carry the source name, as in `bus:part-1.asc`. |
| A decoded signal CSV, measured signals in MDF, raw CAN CSV or in-memory source | No file location: the file cell says `not available for this source type`, and the rest is written as usual. |
| No events at all | The report is still written: every rule row has count 0 and its reason, and the detail has only its header. |

<a id="使用限制"></a>
### Limits

- The duration in the report is "end minus start". It is not the `duration` calculation, which adds up only the time a condition was known to be true; with periods that cannot be judged in between, the two differ.
- The event report works with the default readable result tables only. With `outputs.tables` set to `csv` or `jsonl`, checking the configuration fails (the numbers in the report are the `Event no.` of the readable event table).
- This version lists the results of event rules only; windows and [sequences](sequences.md) keep their own result tables. Line numbers and frame indexes are not given.
- In a [batch](batch.md) each job can turn the event report on and writes its own; there is no summary across jobs.
- With the report on, the start and end of each ASC, BLF or MF4 input file are read once more. For one analysis of ten real BLF files (about 120 MiB in total) the report added about 0.6 s (50.5 s without, 51.1 s with, one run each).

<a id="缺失不是零"></a>
## Missing is not zero

When `value` is empty, inspect `status`, `reason`, and `quality`. Invalid updates replace previous valid values; expiry makes a value unknown. Gaps are not filled with zero. `minimum_coverage` checks a coverage requirement. `partial_policy=report` retains a defensible partial value, while `strict` rejects insufficient coverage under the operation's rules. Neither policy makes unobserved time known.

<a id="用实际输出理解partial"></a>
### A concrete partial-result example

In [analysis.yaml](../examples/analysis.yaml), explicitly set `power.valid_for` to `1s`, overriding the 3-second default inferred from the DBC's 1-second period, and set the energy calculation's `partial_policy`. Add the two lines marked “Added” below; keep everything else, including the `[0,6)` range, unchanged:

```yaml
signals:                            # Input fields defined as named analysis signals
  - name: power                     # Name used by expressions and calculations
    field:                          # Original field: message ID and DBC signal name
      frame_id: '0x100'             # Message that contains the signal
      signal: Power                 # DBC signal name, case-sensitive
    valid_for: 1s                   # Added: each power value is valid for 1 second
calculations:                       # Requested statistics or integrals
  - name: energy                    # Unique result name
    partial_policy: report          # Added: keep the known part; use strict for the second row below
    operation: integral             # Multiply valid values by duration and accumulate
    expr: power                     # The signal defined above
```

The `sample_average` and `time_average` calculations and `execution` are unchanged and omitted from the fragment. Power expires without a replacement in `[2,3)` and `[5,6)`, leaving four calculable seconds:

**2 W × 1 s + 4 W × 1 s + 8 W × 1 s + 10 W × 1 s = 24 J.**

| `energy.partial_policy` | `value` | `status` | `reason` | Interpretation |
|---|---|---|---|---|
| `report` | 24.0 | `partial` | `partial_coverage` | Energy for the four known seconds, not a total for all six seconds. |
| `strict` | Empty | `indeterminate` | `insufficient_coverage` | Insufficient data for a value over the requested complete range; do not replace the blank with zero. |

Both rows include `STALE` in `quality`. Check actual update patterns, timestamps, and missing records before changing `valid_for`; do not extend validity solely to remove `partial`. `complete` means the calculation met its requirements; `partial` retains a usable portion; `indeterminate` cannot provide a value under the chosen policy/evidence. The individual `reason` supplies the cause.

<a id="事件与配对"></a>
## Events and pairing

Event `start_ns` is activity start, `confirmed_ns` is when its confirmation requirement was reached, and `end_ns` is the end or empty. Every `_ns` field is integer nanoseconds, not a floating-point count of seconds.

Pairing rows directly provide `request_id`, `response_id`, `decided_ns`, `delay_ns`, and `status`. `matched` means a response was found. `no_response` means the full waiting interval was observable and no response occurred. `indeterminate` means missing data or early observation end prevents a no-response conclusion. No request means no pairing row.

<a id="quality-flags"></a>
<a id="quality把数字还原为质量原因"></a>
<a id="quality-把数字还原为质量原因"></a>
## Decode numerical quality flags

CSV/JSONL `quality` is an integer bit mask that can combine causes. It is neither a severity score nor one error number. Zero means none of these flags was recorded; still inspect `status`, `reason`, or `valid`. For example, missing a right interpolation endpoint can have `quality=0`, `status=missing`, and `reason=missing_right`.

| Value | Name | Meaning and what to check |
|---|---|---|
| 1 | `MISSING` | Required observation/value absent; check input columns and missing markers. |
| 2 | `STALE` | Latest value exceeded `valid_for`; check real update intervals and lost frames. |
| 4 | `DECODE_ERROR` | Source decoding error; check DBC and frame structure. |
| 8 | `NONFINITE` | NaN or infinity; check input values. |
| 16 | `OUT_OF_RANGE` | Outside an allowed range or code mapping; check range and choices. |
| 32 | `ESTIMATED` | Estimated value; the base signal quality policy does not treat it as an actual valid observation. |
| 64 | `OVERFLOW` | Arithmetic exceeded the numerical range; check magnitudes and expression. |
| 128 | `PRECISION_LOSS` | Conversion cannot represent the value exactly; check integer size and target type. |
| 256 | `DOMAIN_ERROR` | Mathematical domain error such as division by zero; check the formula. |

For example, `3 = 1 + 2` combines `MISSING` and `STALE`. Test `quality & 1` for missing, not `quality == 1`, which would overlook 3. Python can use the enum directly:

```python
from chronaxis.core.types import QualityFlag
quality = QualityFlag(3)  # Convert CSV text with int first; unknown bits/negative values raise ValueError.
names = [flag.name for flag in QualityFlag if quality & flag]
print(names)             # ['MISSING', 'STALE']
```

The runnable [quality.yaml](../examples/quality.yaml) uses synthetic [quality.asc](../examples/data/can/quality.asc) and [teaching.dbc](../examples/data/can/teaching.dbc). Power is 10 W at 0 seconds, decodes as `-1e100` at 1 second, and returns to 10 W at 2 seconds. A message without Power arrives at 4 seconds and ends observation. The configuration lists `-1e100` in `invalid_values` and uses `valid_for: 1s`.

Only `[0,1)` and `[2,3)` can be integrated, giving **20 J**, `status=partial`, and `reason=partial_coverage`. `quality=18` combines `OUT_OF_RANGE` (16), from the explicit invalid code in `[1,2)`, with `STALE` (2), after the recovered value expires in `[3,4)`. The invalid update replaces the previous valid value. No zero or invalid carried-forward value is used. Run `chronaxis run quality.yaml --output quality-result` from the example directory. The earlier `quality=3` illustrates bit-mask reading; it is not this example's output.

<a id="result-status"></a>
<a id="各种结果的状态字段"></a>
## Status fields differ by result type

Do not assume every row has `status` and `reason`. Identify the row type first. The model links below are Chinese implementation references with complete fields and constraints.

| Result | Fields and meaning | Model |
|---|---|---|
| Ordinary/per-message summary | `status=complete/partial/indeterminate`; `reason` explains why. When `reason` is `partial_coverage` (only the valid part is counted) or `insufficient_coverage` (not enough valid data), `coverage` gives the share of the statistics range that is both valid and has a known condition, from 0 to 1. The readable table writes it in the note column, for example `only the valid part counted (valid coverage 99.95%)`; csv/jsonl exchange tables add a `coverage` column only when such rows exist; `analysis_outcome.calculations.lowest_coverage` in the run manifest gives the lowest value. | [SummaryCalculationRow](../reference/chronaxis.results.summary.md#api-SummaryCalculationRow) |
| Calculation with coverage threshold | Adds `coverage_status=sufficient/indeterminate`, a threshold decision rather than a numerical ratio. | [SummaryCoverageCalculationRow](../reference/chronaxis.results.summary.md#api-SummaryCoverageCalculationRow) |
| Event | `point`: point event; `closed`: normal end; `interrupted`: interrupted by unknown; `truncated`: observation ended; `timeout`: timed out. `trigger` identifies the trigger. No `reason` column. | [SummaryEventRow](../reference/chronaxis.results.summary.md#api-SummaryEventRow) |
| Window segment | `complete/partial/empty`; `empty` has no actual endpoints. No `reason` column. | [SummarySegmentRow](../reference/chronaxis.results.summary.md#api-SummarySegmentRow) |
| Request/response | `matched/no_response/indeterminate`; no `reason` column. Also read quality and linked events. | [SummarySequenceRow](../reference/chronaxis.results.summary.md#api-SummarySequenceRow) |
| Selection | `valid` describes value validity; `selection=true/unknown` describes the condition. No `status` or `reason`. | [SummarySelectionRow](../reference/chronaxis.results.summary.md#api-SummarySelectionRow) |
| Message contribution | `reason=contributed`, `missing_input`, `condition_false`, `evaluation_error`, or `nonfinite_input`. No `status`. | [SummaryContributionRow](../reference/chronaxis.results.summary.md#api-SummaryContributionRow) |
| Interpolated signal export | `observed/estimated/missing`; a reason such as `missing_right` identifies the unavailable endpoint. | [Signal exports](signal-exports.md) |

For contribution reasons, `contributed` means counted, `missing_input` means an input is missing, `condition_false` means the directional condition did not match, `evaluation_error` means expression evaluation failed, and `nonfinite_input` means an input is not finite.

Ordinary time calculations use these reasons; not every empty value means missing input:

| `reason` | Meaning | What to do |
|---|---|---|
| `ok` | Calculation meets current requirements. | Read alongside unit, scope, and quality. |
| `partial_coverage` | `report` retained the available portion. | Check missing ranges; do not present it as a full total. |
| `insufficient_coverage` | `strict` rejected insufficient coverage. | Supply data or reconsider the actual business acceptance requirement. |
| `zero_length_window` | Window has zero duration. | Check endpoints and event. |
| `no_observation` | No observation. | Check inputs and requested range. |
| `calculation_failed` | Numerical calculation failed. | Decode quality and check formula/range. |
| `empty_selection` | Condition was decidable but selected nothing. | Integral/duration may be zero; means are not fabricated as zero. |
| `unknown_selection` | Selection condition could not be decided. | Check missing or stale condition signals. |
| `no_samples` / `no_valid_selected_data` | No samples/valid selected data for the requested operation. | Check sample selection, type, and quality. |

<a id="result-relationships"></a>
<a id="用实例id关联三张结果表"></a>
## Join result tables by instance ID

A rule named `hot` may produce many events. `rule_id=hot` identifies the definition, not one occurrence. Join `event_id` and `segment_id` within the same run directory. Do not join by row order or by `sequence` alone.

A result row’s sequence is its append sequence for this run, not a stable business identifier across runs or an original CAN message sequence. Compare runs with different batch or worker settings by rule, window, calculation name, actual time and the corresponding parent event. Preserve duplicate counts and compare value, unit, status and quality; per-message details must also retain message order. Changes in run ID, generation time or append sequence do not establish a numerical difference.

The following comes from an actual run of [activity.yaml](../examples/activity.yaml). E1 and S1 are display abbreviations here; actual fields contain the full strings. Read IDs from your own output rather than hard-coding these:

- E1 (`event_id`): `3d7375484e46c0da41755d73629db92c3f87b98da58891b2c238c5a6517b848f`
- S1 (`segment_id`): `127695a43e932e2ceeb70f0319294829572ba84c9af8fb793e9b41eb40013de9`

| Table | Definition name | Instance / parent | Value |
|---|---|---|---|
| `events` | `rule_id=hot` | `event_id=E1` | Start 1 s, confirmed 3 s, end 6 s. |
| `segments` | `window_id=hot_context` | `segment_id=S1`, `parent_event_ids=[E1]` | `[0,7)` seconds. |
| `calculations` | `calculation_id=event_energy` | `scope=event`, `parent_id=E1` | 50 J. |
| `calculations` | `calculation_id=context_energy` | `scope=segment`, `parent_id=S1` | 70 J. |

A merged window can belong to several events, so `parent_event_ids` is a list. Session calculations have `parent_id=None`, an empty CSV cell, or JSONL `null`.

Run this fragment while `AnalysisResult` remains open. It is only suitable for result sets that fit in memory; [activity_relationships.py](../examples/activity_relationships.py) includes the full close lifecycle.

```python
events = {row.event_id: row for row in result.iter_events()}
segments = {row.segment_id: row for row in result.iter_segments()}
for row in result.iter_calculations():
    if row.scope == "event":
        event = events[row.parent_id]
        print(event.rule_id, event.start_ns, row.value, row.unit)
    elif row.scope == "segment":
        segment = segments[row.parent_id]
        parent_events = [events[event_id] for event_id in segment.parent_event_ids]
        print(segment.window_id, len(parent_events), row.value, row.unit)
    else:
        print("session", row.value, row.unit)
```

For large results, use a database or bounded index keyed by full IDs rather than materializing every row. When combining runs, also retain run identity or directory so occurrences from different runs do not mix.

<a id="独立导出"></a>
## Additional exports

Signal CSV and CAN frame exports are explicitly requested through `outputs`, with their actual timestamped index and directory recorded in this run’s manifest as `exports.index_file` and `exports.directory`. Original and interpolated signal values use separate files. Reconstructed CAN frames are distinguished from original input frames. Export grids do not change integration intervals; see [Outputs](exports.md).

<a id="metadata-output"></a>
<a id="运行清单的摘要与详细字段"></a>
<a id="run-manifest"></a>
## What the run manifest contains

The run manifest records basic information about the run: `run_id`, `plan_hash`, `backend`, `config_version`, `started_at`, `device_label`, `software_version`, `source_time_interpretation`, `parsing_policy`, `process_count`, `worker_process_count`, `retain_work` and `detailed_diagnostics`, together with the result files actually written. `process_count` is the effective file-worker limit, including command-line or Python overrides; `worker_process_count` is the number of file workers that actually started and did the work, with 0 meaning everything ran in the main process. When a duration rule is used by event-scoped calculations, `selection_origins` records each rule's start of statistics (`onset` or `confirmed`). Input identities, session boundaries, limitations and similar fields appear only when they apply. Enabling `trace` or `integrity` under `diagnostics` adds the corresponding diagnostics; see [Execution](execution.md).

When the [HTML report](html-report.md) is written, `outputs` in the manifest gets one more entry at the end, the report file; whether a report is written and what it draws changes neither `plan_hash` nor anything else in the manifest.

Ordinary runs need no manifest settings. When reading a manifest, check that an optional key exists before using it. See [RunMetadata](public-api/RunMetadata.md) for the full field definitions.

When the configuration has [transition rules](rules.md#rule-transition), the manifest also has `transition_times`, one entry per transition rule: `jump_after_start_ns` is how many nanoseconds the jump is after the start of the event (when a program reads events, `start_ns` plus this value is the jump); a rule that detects a lost frame also has `last_update_before_jump_ns`, how many nanoseconds the last update is before the jump, `null` when no frame was lost in this run.

When a rule condition has [time](expressions.md#time-conditions), the manifest also has `time_condition_notes`: one English line per time comparison with the comparison as written and the analysis time it was converted to, for example `from_13: time >= 2026-07-03 15:59:13 -> 7 s on the analysis time axis`. A converted moment before or after the data is marked `(before the data starts)` or `(after the data ends)`; for `time_of_day` the analysis times at which the written time of day occurs within the data are given with how often, for example `-> 24 s on the analysis time axis (once within the data)`, `(3 times within the data)` for several, and only the first four with `(the first 4 times within the data)` for more; when it does not occur the line says `does not occur within the data`, a comparison that always holds says `true all day, so it limits nothing`, and one that never holds says `never true`. The seconds use the same time axis as the result tables. Without time comparisons this item is absent. The complete example is in [Time in rules](rules.md#rule-time-conditions).

<a id="为什么运行成功却没有事件"></a>
## Why a successful run can have no events

Command completion means no execution error occurred. CLI `analysis_outcome` and manifest `run.analysis_outcome` describe the business outcome. In Python, read `result.metadata.analysis_outcome.to_dict()`. The summary is accumulated during existing work without another input scan.

| Rule outcome | Meaning and checks |
|---|---|
| `no_observation` | Required observations were absent. Check input, channel, ID, and signal; `unobserved_signals` lists unseen signals. |
| `insufficient_data` | Observations exist, but unknown/invalid intervals prevent a decision. Check missing values, invalid codes, and validity periods. |
| `condition_not_met` | Decidable data exists, but the condition never held. |
| `duration_not_met` | The condition held but did not meet the selected duration requirement. |
| `events_found` | Events were generated. Inspect calculation statuses; this does not imply all data was complete. |
| `no_event` | Another rule produced no event, for example because the required edge never occurred. |

`event_count` counts actual events. `has_unknown` records that the rule encountered unknown state and can coexist with generated events. Under `calculations`, `complete`, `partial`, and `indeterminate` count written rows; `no_observation` counts the subset with no observations, not a fourth mutually exclusive status. The summary helps locate a problem and does not replace row-level `reason` and `quality`.

Event endpoints and energy are related through `event_id` / `parent_id`; each calculation row does not duplicate event timestamps. See [Integrate after a condition lasts more than 60 seconds](conditional-energy.md).

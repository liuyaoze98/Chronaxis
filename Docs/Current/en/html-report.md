# HTML report

When a task ends, the result folder holds one more file besides the result files and the run record: a report that opens in a browser. It puts on one page what the task read, how it was set up, what it produced and what needs attention. For an analysis it also shows an event timeline and the signal curves around the events, so you do not have to open the CSV files and the record one by one.

The report is for people. Programs keep reading the result tables, the run record and the JSON output of the commands; none of those changed.

To see what it looks like, open the sample reports that come with the manual: [analysis](../examples/reports/run/run_report_20261228_090638_154050.html), [batch](../examples/reports/batch/batch_report_20261228_090649_667178.html), [conversion with edits](../examples/reports/convert/conversion_report_20261228_090653_529039.html), [decoding](../examples/reports/decode/decode_report_20261228_090655_241644.html), [comparison](../examples/reports/compare/comparison_20261228_090656_780405.html), [input overview](../examples/reports/inspect/inspect_report_20261228_090658_321938.html) and [configuration explanation](../examples/reports/explain/explain_report_20261228_090659_855970.html). They come from real runs in the examples folder; in your own reports the paths and times differ.

<a id="report-when"></a>
## Which commands write a report

|Command|Report file|When it is written|
|---|---|---|
|`chronaxis run`|`run_report_<suffix>.html`|by default|
|`chronaxis batch run`|`batch_report_<suffix>.html`, plus a `run_report_<suffix>.html` for every completed job|by default|
|`chronaxis can convert`|`conversion_report_<suffix>.html`|by default|
|`chronaxis can decode`|`decode_report_<suffix>.html`|by default|
|`chronaxis can compare`|`comparison_<suffix>.html`|with `--output`|
|`chronaxis inspect`|`inspect_report_<suffix>.html`|with `--output`|
|`chronaxis validate`, `chronaxis explain`|`validate_report_<suffix>.html`, `explain_report_<suffix>.html`|with `--output`|

- The report sits next to the run record of the same run and has the same time suffix, so you can see which files belong together.
- The summary printed at the end gets one more line, `html report`, with the full path; the JSON output (`--format json` or `--json`) gets a field `html_report`. Without a report neither is there.
- A failed task writes no report. A batch is the exception: its report is written, and the failed jobs are listed with their error text.
- `inspect`, `validate` and `explain` without `--output` behave exactly as before and only print.
- The `chronaxis fast` commands write no report.

For example, in the examples folder:

```powershell
chronaxis run power-statistics.yaml --output report-run
```

The result folder then holds:

```text
report-run/
  event_results_20261228_090638_154050.csv
  window_results_20261228_090638_154050.csv
  session_results_20261228_090638_154050.csv
  aggregation_results_20261228_090638_154050.csv
  run_report_20261228_090638_154050.html      the report; double-click to open it in a browser
  run_manifest_20261228_090638_154050.json    the run manifest
```

<a id="report-off"></a>
## Turning the report off

|Where|How|
|---|---|
|This run|Add `--no-report`; `run`, `batch run`, `can convert`, `can decode` and `can compare` have it|
|Always for one analysis configuration|Write `outputs.html_report: false` in it|
|All reports of a batch|`chronaxis batch run --no-report`: neither the batch report nor the job reports are written|
|One job of a batch|Write `outputs.html_report: false` in the analysis configuration of that job; only that job has no report|
|From Python|`report=False` for `convert_can_files`, `decode_can_files`, `compare_can_files` and `run_batch`; an analysis follows `outputs.html_report` of its configuration|

```yaml
outputs:              # Extra outputs; the result tables are written anyway.
  html_report: false  # Do not write the HTML report.
```

When it is off the file is not written and nothing is done for it; every other output is byte for byte the same.

<a id="report-common"></a>
## What every report contains

The headings below are the ones on the page. A line of links at the top jumps to each block; a block without content does not appear.

|Block|Content|
|---|---|
|Header|The kind of task; the result in one sentence, the same as on the screen, with a colour and words for success, failure or differences; when the report was created; the program version|
|`Run`|The configuration file or the command line; start, end and elapsed time; the number of processes; for an analysis also the backend|
|`Input files`|One row per input file: path, format and size; frame count and first and last frame time where the task knows them from reading; the DBC files|
|`Settings`|The settings that applied: time range, how several files were joined, channel mapping, filters, the result folder and so on|
|`Output files`|Every file written: name, size, and rows or frames. The name is a link that opens the file|
|`Notes`|What was skipped, what could not be written to the target format, notes about joining and timing; absent when there is nothing to say|
|`Run record`|The record of the same run, also a link|

All links are relative. Copy or send the whole result folder and they keep working; with only the report file the tables and charts are still there, but the links to the other files lead nowhere.

<a id="report-run"></a>
## What an analysis report adds

The report of `chronaxis run` also has:

|Block|Content|
|---|---|
|`Signals`|One row per signal: name, where it is read from (frame ID and signal, or column), unit and how long a value stays valid|
|`Definitions`|The definitions of derived signals, calculations, windows and pairings, in the words of `chronaxis explain`; kinds that are not used do not appear|
|`Rules`|One row per rule: what it looks for, the result (events found, the condition never held, held but not long enough, no data), the count, and the total, shortest and longest duration|
|`Event timeline`|One chart: the whole recording from left to right, a row for each rule, a block for each event and a line for an event with a single time; the last row shows the time each input file covers. The [overview curves](#report-overview) follow below|
|`Results`|Session, event, window, pairing and aggregation results, with the columns of the [readable result tables](results.md); the number of an event that has a chart is a link|
|`Data quality`|Calculations whose status is not `complete` and why, the result messages, frame format notes, notes about joining volumes and about time conditions|
|`Exports`, `Edits`, `Counters and checksums`|With signal exports, frame exports or edits: the files of each and the counts of every edit and correction|
|`Event charts`|The [event charts](#report-charts), one for each event|

With several sessions the rules, the timeline, the curves and the result tables are given per session.

Times in the report are the same as in the result tables: seconds on the analysis time axis. In one case they are written as date and time: all inputs are the same kind, BLF or MF4, with no time offset and no start time written in the configuration. The analysis time is then the recorded date and time itself (a ten-digit number of seconds), so the ticks of the timeline, the first and last frame times of the input files and the headings of the event charts read like `2026-07-03 15:59:06`; the result tables still hold seconds.

With result tables for programs (`outputs.tables: csv` or `jsonl`) the report still lists the results in the readable layout and says which file has the full content.

<a id="report-charts"></a>
## Event charts

The block `Event charts` at the end of the report has one chart for each event, showing the signals before, during and after it. In the event table the number of an event that has a chart is a link to it; the block also starts with a list of links by rule.

![How to read an event chart: step lines, a break where there is no value, the dashed line of a compared value, the shading of events](../examples/images/report-event-chart.en.svg)

**Which signals**: the ones used in the conditions of the rule. When a condition is written on a derived signal, the signals that the derived signal uses are drawn. For more signals, list them under [`extra_signals`](#report-curve-settings).

**How to read it**:

- The lines are step lines: a value holds until the next one, the way the program sees it when it calculates.
- A break in a line means there is no usable value in that stretch: the value was invalid, or it expired before the next one arrived (the line runs until the value expires). This often shows directly why an event was interrupted at some time.
- Shading marks events: dark for the event of this chart, light for the other events of the same rule. An event with a single time is a vertical line.
- A horizontal dashed line is the number that the condition compares the signal with; the number is written at the right. For the condition `pack_current > 100` there is a dashed line at 100 in the pane of the current. There is no dashed line when the signal goes through a calculation first, or is compared with another signal or with a state text.
- Signals with the same unit share a pane; other units get panes of their own, all above one time axis. A state signal has its own pane with the state texts on the vertical axis.
- The line above the chart gives the event number, the rule, the start and end time and the duration; with the [event report](results.md#event-report) also the file that the start lies in and the time inside that file.

**How long**: from 5 seconds before the start of the event to 5 seconds after its end; change it with `pre` and `post`. Only the part with data is drawn, and nothing outside `dataset.domain` when that is written.

**Which events have a chart**: the first 50 events of each rule. With more than 4 rules, 200 charts are shared equally: each rule gets 200 divided by the number of rules (at least 1); with more than 200 rules only the first 200 rules in the configuration get charts. The other events are still in the event table, without a chart. A rule whose conditions use no signal (for example only `elapsed > 5`) has no charts.

<a id="report-overview"></a>
### Overview curves

Below the event timeline there are overview curves: every signal of the event charts drawn over the whole recording, on the same time axis as the timeline, so you can see in which part of a signal the events happened. The overview has the dashed lines of the compared values and no event shading. Without event charts there is no overview.

A curve with many values is reduced: about 2,000 points per curve, with the time axis split into about 1,000 small stretches that each keep their largest and smallest value, so peaks are not lost; a state signal keeps every state seen in each stretch.

<a id="report-curve-settings"></a>
### Changing the curves

Without any setting the report has curves. To change them, write `outputs.html_report` as a mapping:

```yaml
outputs:                           # Extra outputs; the result tables are written anyway.
  html_report:                     # Write the HTML report, with the curve settings below.
    curves: true                   # Draw the signal curves; false leaves tables and the timeline.
    extra_signals: [pack_voltage]  # More signals to draw besides the ones in the rule conditions.
    pre: 2s                        # Start each event chart this long before the event.
    post: 10s                      # End each event chart this long after the event.
```

|Field|Meaning|Left out|
|---|---|---|
|`curves`|Whether to draw curves. With `false` the report is still written, without event charts and overview|`true`|
|`extra_signals`|Signals to draw in every event chart besides the ones the rule uses. Each name must be a signal defined under `signals`; derived signals and the results of transforms cannot be listed|none|
|`pre`|How long before the start of an event to draw; a non-negative duration with a unit|`5s`|
|`post`|How long after the end of an event to draw; a non-negative duration with a unit|`5s`|

Any of the four can be left out. `html_report: true`, or no `html_report` at all, is the same as leaving out all four. `chronaxis explain` lists the values in effect.

A signal in `extra_signals` that the analysis itself does not use is read just to draw it: the result tables do not change, only the time to read it is added. If its frame has damaged lines, or it has no period and no `valid_for`, that is reported as an error, as for a signal the analysis uses. In three cases it is not read and the `Notes` of the report say why: the analysis reads no signals from its source; the analysis uses only its update times; detailed trace or integrity diagnostics (`diagnostics`) is on.

<a id="report-limits"></a>
## How much the report lists

The report is one file, and a browser opens a very large one slowly, so there are fixed limits. Where a limit is passed the report says how much it lists; the full content is always in the result files.

|Content|At most in the report|Where everything is|
|---|---|---|
|Each result table|the first 10,000 rows|the result CSV|
|Differences of a comparison|the first 200|`differences_<suffix>.csv` (with `--differences-csv`)|
|Signals of a decode export|the first 2,000 signals|`<name>_signals.csv`|
|Events in one row of the timeline|up to 2,000 are drawn one by one; more are merged by pixel, and a block then means at least one event in that stretch of time|the event result table|
|Event charts|the first 50 events of each rule, 200 in all|—|
|Signals in one event chart|8, the ones of the rule first, then `extra_signals`|the chart says which are not drawn|
|Signals in the overview|12|the chart says which are not drawn|
|Points of one curve|about 2,000; more are reduced|—|

The limits are fixed; there is no setting for them.

<a id="report-cost"></a>
## Time and size

Measured on ten real BLF files (about 1 GB together, read as one recording), as a guide:

|Task|Without a report|Default|More|Report size|
|---|---|---|---|---|
|Analysis, two signals and one rule, 4 reading processes|6.07 s|6.11 s|about 0.1 s|555 kB, 50 event charts|
|Analysis, three signals and five rules, 4 reading processes|8.14 s|8.28 s|about 0.15 s|965 kB, 161 event charts|
|Conversion, ten files merged, one message kept|4.03 s|4.10 s|about 0.03 s|9 kB|
|Decoding two messages|9.18 s|9.14 s|not measurable|16 kB|
|Comparing ten BLF with ten ASC files|29.7 s|29.9 s|not measurable|12 kB|

- The report itself, without curves, adds less than one percent; the curves add one to two percent more. The added time is roughly fixed and depends little on the size of the input, so its share is larger for a small task: about three percent for the curves on a single file.
- In a batch every job writes its own report, which adds up for many small jobs: a batch of ten single-file jobs takes 0.14 to 0.27 s longer by default than without reports (3% to 5%).
- With `outputs.tables: csv` or `jsonl` the result tables of the report are arranged in an extra pass, about 0.15 s more.
- The curve data is kept in the temporary folder of the run while the inputs are read and deleted after the report is written; the inputs are not read again. Its memory and temporary disk space count towards `execution.memory_budget_bytes` and `execution.spool_quota_bytes`, but give way as soon as the analysis needs the room: with a very tight budget the analysis completes as usual, and the report has no curves and says why under `Notes`.

## Good to know

- **Works offline**: the report is a single file without scripts and without network access; styles and charts are inside it. Open it in Edge, Chrome or another browser, or print it; the line of links at the top is not printed.
- **It contains paths**: the report shows the full paths of the input files, the configuration file and the result folder. Keep that in mind before you send it to someone.
- **Not another copy of the results**: tables and charts use only what the task has already calculated; beyond the limits the result files are what counts.
- **Run manifest**: `outputs` in `run_manifest_<suffix>.json` gets one more entry at the end, the report file; nothing else changes. Whether a report is written and what it draws does not change `plan_hash`.
- **Same input, same report**: two runs with the same inputs and configuration give the same report, apart from the times and the time suffix in the file names.

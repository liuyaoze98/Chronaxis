# Troubleshooting

<a id="故障排查"></a>

First identify the failing step: installation, configuration loading, input reading, calculation, result reading, or publication. Keep the full exception chain. CLI text diagnostics help locate the error; `validate/explain --format json` provides a report for software. The remedies below do not require editing original logs or overwriting results.

<a id="api-errors"></a>
<a id="python调用按失败阶段处理"></a>
<a id="python调用-按失败阶段处理"></a>
## Handle Python failures at the right stage

`PlanValidationError.diagnostics` contains the errors currently detectable, even for a single error; `blocked_checks` explains checks prevented by invalid dependencies. Each diagnostic contains `path`, `message`, and `code`. `path` is a configuration field location; `source` is a file path. Printing only `$.batch_version` does not explain the problem. Keep the actual constraint in `message`, the machine code, and available source positions and hints.

```python
from chronaxis import load_analysis_plan, PlanValidationError
try:
    plan = load_analysis_plan("analysis.yaml")
except PlanValidationError as error:
    for item in error.diagnostics:
        print(item.source, item.path, item.code, item.message, item.hint)
    print(error.blocked_checks)
    raise  # Preserve the exception chain; a failed load is not an empty plan.
```

| Stage | Common error or result | Caller action |
|---|---|---|
| Load or construct | `PlanValidationError`, with a code such as `unknown_field` | Correct the field using path/message and any source location. |
| Static checking | `ValidationReport.errors` or `execution_ready=False` | Resolve the report; validation does not imply business inputs have been read. |
| Run | `AnalysisError`; `exc.__cause__` can be `SourceReadError`, `BudgetExceededError`, `ValueError`, etc., or None. | Preserve the chain and correct the read/resource/expression cause; do not turn the failure into “no events.” |
| Stream results | `ResultClosedError`, `ContributionsUnavailableError`, or staging read failure | Read while the result is open. Missing contributions require another run with `full`. |
| Publish | `AnalysisError` and `exc.__cause__`, e.g. a non-directory path or write failure; the cause can be None | Check output permissions and fix the environment. An open result can be published again without rereading input. |
| Batch | A normal report can contain failed jobs; an infrastructure exception may carry `batch_report` | Inspect job `error_type`, `error_message`, and `error_chain`. Preserve completed results; close `cleanup_pending` resources. |
| Close | Actual file/resource-close error | Keep the cleanup object supplied by the result or exception, release the obstruction, and retry `close`. |

This fragment follows the earlier code that loads `plan`. After catching an execution or publication error, read the wrapped original exception through `exc.__cause__`. A directly raised error may have no wrapped cause, so this property can be `None`. `AnalysisError` does not promise a common `cause` or `diagnostics` attribute. See [AnalysisRunner exceptions](public-api/AnalysisRunner.md#api-AnalysisRunner-run).

```python
from chronaxis import AnalysisRunner, AnalysisError

try:
    with AnalysisRunner().run(plan) as result:
        result.write("results")
except AnalysisError as exc:
    print(type(exc).__name__, str(exc))
    if exc.__cause__ is not None:
        print(type(exc.__cause__).__name__, str(exc.__cause__))
    raise  # Preserve the exception chain; failure is not an empty result.
```

`KeyboardInterrupt` and `SystemExit` mean cancellation, not success. Exception-chain attributes `runner_cleanup_owner` and `analysis_result_cleanup_owner` appear only when failed cleanup remains pending. Check for their existence before calling `close`; not every error has them.

<a id="环境与配置"></a>
## Environment and configuration

When a calculation is missing `operation`, correct that field first. Checks specific to an operation wait until the operation is known; the report must not ask you to add another operation's `rule`, `window`, or `q`. Errors in independent fields are still reported together.

For `condition_duration`, a missing `duration_comparison` requires a business choice: `">="` includes the threshold and `">"` requires strictly longer.

If a rule referenced by a calculation's `scope.rule` or by the `when: {rule}` of a frame edit has no `selection_origin`, choose `onset` (from the first time the condition becomes true) or `confirmed` (from confirmation); for edits the two starts edit different frames, see [Where when starts and ends](frame-edit.md#edit-when-span). Older configurations that omitted it behaved as `onset`; add `selection_origin: onset` to keep the previous result.


| Symptom | Cause or check | Remedy |
|---|---|---|
| `No module named chronaxis` | The Python you are using is not the one Chronaxis was installed into, or an editable source directory moved. | Use the virtual environment's Python (forms in [Installation](installation.md#run-without-activation)); if that does not help, reinstall using the original method. |
| Missing NumPy, `ruamel.yaml`, or CAN modules | Dependencies are absent or installed in a different environment. | Install using the same Python environment. CAN dependencies are included in the ordinary installation. |
| `PlanValidationError` at e.g. `$.signals[0].source` | Missing field, wrong type, or unknown reference. | Check source/line/column/path; `source` names `sources[].name`, not a file. |
| Duplicate key, unknown field, or old-version error | Structure does not match the current format. | Merge duplicate mappings and check spelling/case. Analysis configurations accept only integer `4`. Migrate older configurations to the current fields and unit rules; changing the version number alone is insufficient. See [Configuration](configuration.md). |
| Rejected YAML anchor/alias/tag | Unsupported YAML feature. | Use ordinary mappings/lists and [imports](imports.md) for shared definitions. |
| Rejected `unit: 1` | YAML parsed `1` as a number, but units require text. | Write dimensionless `unit: '1'`. |
| `found unknown escape character`, `expected escape sequence` or `Invalid \escape` | A Windows path with `\` was copied into YAML or JSON double quotation marks. | In YAML write the path without quotation marks or in single quotation marks; in JSON write `\\` or `/`. See [Writing paths](configuration-language.md#windows-paths). |
| `the path contains control characters (line break, tab)` | `\n`, `\t` and similar inside double quotation marks were read as a line break or a tab, so the path changed. | As above; the message shows what the path was read as. |
| `Argument error: --output has a quotation mark` | A quoted path on the command line ends with `\`, and Windows reads the final `\"` as a quotation mark. | Remove the `\` at the end of the path, for example `"C:\my out"`. |
| Invalid expression | Raw column name, arbitrary Python function, or forbidden attribute access. | Bind a signal `name` and use [Expression syntax](expressions.md). YAML `true` and expression `True` belong to different languages. |

<a id="文件时间与解码"></a>
<a id="文件-时间与解码"></a>
## Files, time, and decoding

| Symptom | What to check | Remedy |
|---|---|---|
| Validation succeeds but run cannot find a file/column | Static validation does not read business files. Relative paths start at the declaring file. | Use `config origins` and check actual `path`, `time_column`, and `field` spelling. |
| Time goes backward across files, or a warning that files overlap by more than 1 second | `paths` are ordered incorrectly, files do not belong to one recording, or `file_merge: strict_validation` was written although volumes overlap at a boundary. | Put only continuous recordings in one source. The default `file_merge: merge_by_time` sorts by time and does not stop on overlaps, and ASC volumes that restart at zero are aligned automatically; when the dates of the volumes stop at whole seconds and values jump at the boundaries, use `move_to_follow` or a [per-file start](inputs.md#file-start). For overlaps above 1 second check the file order and origin first; two files that overlap almost completely were usually recorded at the same time on different channels, see [Merging files recorded on separate channels](frame-convert.md#convert-channels). Do not invent shifts to hide a regression. |
| BLF absolute reading asks for `time.timezone` | A BLF header is local time without a timezone. | Write the timezone of the recording device, e.g. +08:00; write UTC to keep the results of 0.1.0 and earlier. For an invalid header write a [per-file start](inputs.md#file-start). |
| Export says `capture_date` is not allowed | The source already carries a date (ASC date line, BLF or MF4 header, or `start`). | Remove `capture_date`; use `output_offset` for a shift; see [Date and time of exported frames](can-exports.md#export-time). |
| Errors when reading MDF or MF4 | The file holds measured signals but is read as frames, a channel name is wrong, or the file uses an unsupported layout | Follow the [common MDF errors](mdf-files.md#mdf-errors). |
| Exported BLF times are off by some hours | 0.1.0 and earlier wrote the header as UTC, or the header timezone was declared wrongly when reading. | The current version writes the header as the original local time; declare `time.timezone` as the timezone of the recording device. |
| Two sources cannot be analyzed together | Time type, shared clock, unit, or offset does not establish a common instant. | Configure `time.time_type`, `time.clock`, and alignment from real synchronization evidence; see [Inputs](inputs.md). |
| CAN cannot be decoded | Channel, standard/extended type, FD flag, ID, or DBC differs. | Check `field.channel`, `frame_id`, `signal`, and DBC mapping. Types are normally detected; add `is_extended`/`is_fd` only when ambiguity is reported. Check actual frame length too. |
| A bit-field signal (`field.bits`) has wrong values | Start bit, byte order or scaling is wrong; with high byte first (`big_endian`) `start_bit` is the highest bit. | Run `chronaxis explain` and read the layout line of the signal (which bytes and bits, how it is scaled), then compare it with the frame; for whole bytes use `byte` and `byte_count`. See [Check that the position is right](signals.md#signal-bits). |
| A bit-field signal never has a value: its results are empty, and for a rule that uses it the run notes say `no data for: <signal>` | Wrong channel or frame ID; no frame satisfies `only_if`; or every frame is shorter than the bytes the value needs. | Use `chronaxis inspect` to see on which channel this frame ID is and how many bytes its frames have; check the byte numbers (counted from 0) and values in `only_if`. |
| ASC/raw CSV format error | `reader.version`, column mapping, delimiter, or time format differs from the file. | See [Text CAN inputs](text-inputs.md). A partial decoding policy does not excuse structural corruption. |
| Some signals in a decoded CSV have fewer rows, with empty cells below | Each signal has its own number of values, so the rows of different signals do not line up; an empty cell means the signal has no more values | Nothing is missing; read each signal with its own `seconds` column; see [What the table looks like](frame-decode.md#decode-table). |
| Some messages do not appear in a decoded CSV | The message is not in the DBC of that channel, the channel has no DBC, or it is not in `messages` or `signals` | Read the `not in the DBC`, `no DBC` and `not chosen` lines of the summary and add the DBC or change the choice; see [Terminal summary](frame-decode.md#decode-summary). |
| A receiver rejects the checksums of edited frames | The correction was off, so counters and checksums of edited frames kept their old values; or the algorithm or bytes in `protection` are wrong | Turn on `fix_counter_checksum` and write `protection`; read the check of the original file in the `source file` line of the summary: when more than half do not match, the algorithm or the bytes are wrong; see [Correcting counters and checksums after editing](frame-edit.md#edit-fix). |
| With correction on, frames that were not edited changed too | The counter of the original file does not follow on (a lost frame, or volumes sorted by time interleave in their overlap), so every later frame was renumbered | The summary gives how many; for volumes write `file_merge: move_to_follow` in the source, or turn the correction off to keep the counters. |
| Editing with a table of points or a table file changed no frame, and the summary says `outside the table` | The times of the table do not match the frames. Often it is a raw frame CSV, where 0 is midnight while the table starts from 0; or a table exported from a part of several volumes that is written back into the whole recording | Export the signal with `chronaxis can decode` and write the times as in its `seconds` column; see [How to write times](frame-edit.md#edit-time) and [Several files and the time column](frame-edit.md#edit-table-files). |
| After writing back a table file the values are tens of times too large or too small | The table holds raw codes but its headers do not end in `raw` (a raw-code table exported by 0.6.0, or the mark was deleted when changing the table), and the edit has no `values: raw`, so the raw codes were taken as physical values | Export the table again and change that, or write `values: raw` in this edit; check `values written` in the summary, which reads `code ...` when it is right; see [Writing a DBC signal by raw codes](frame-edit.md#edit-values-raw). |
| The table of points has many points, but the written values do not change that fast | Editing adds no frames, so points between two frames fall on no frame; the summary shows `unused points` | Editing cannot change how often a message is sent; see [Which frames are edited](frame-edit.md#edit-hit). |
| An edit by rule in an analysis configuration changed no frame | The rule gives instant events (edges), which edit only frames at exactly that moment; or the rule had no activity | Read the note under that edit in the summary; to edit frames a few seconds around an event, use a window and `when: {window: name}`; see [Where when starts and ends](frame-edit.md#edit-when-span). |

<a id="time-condition-errors"></a>
## Time in rule conditions

All writings are explained in [Time in conditions](expressions.md#time-conditions). Look up the error by the key phrase it contains.

| Error or symptom | Cause | Fix |
|---|---|---|
| `cannot be compared with == or !=` | Time runs continuously; "exactly equal to one moment" holds at a single point only | Write a range, for example `"2026-07-03 15:59:13" <= time < "2026-07-03 15:59:14"`. |
| `can only be compared with a constant` | Time is calculated with, compared with a signal or with another time name, or the constant is a calculation such as `10*60` | Compare each time name with a constant written out; for minutes write `elapsed >= quantity(10, "min")`. |
| `can only be combined with signal conditions by and, or and not` | A time comparison is inside `where(...)` or compared with a boolean by `==` | Join the time comparison and the signal conditions with `and`, `or`, `not`. |
| `can only be used in rule conditions` | Time is written in a derived item, a calculation or a per-message formula | Write it in the rule condition; a calculation takes that rule's activities with `scope: {rule: RULE}`. |
| `is reserved for time conditions in rules` | A signal or derived item is named `time`, `elapsed` or `time_of_day` | Rename it, for example to `time_value`, and change the expressions that use it. |
| `has only a time of day`, `is a time of day without a date` | The writings of `time` and `time_of_day` are swapped | `time` takes a date and time; to compare only the time of day each day use `time_of_day`. |
| `is not one of the input files` | The file in `"FILE@SECONDS"` is not in this source; with several sources the rule may follow another source | Write a file of this source, or set `time_source` to the source that has the file. |
| `with several input files write "FILE@SECONDS"` | Only seconds are written while there are several input files | Write `"vol1.asc@3"`. |
| `needs dates and times, but source … with relative times` | `time` or `time_of_day` is used with a signal table or memory source that has relative times | Use `elapsed` (seconds from the first record); if the time column really holds dates and times, set `time_type: absolute` on the source. |
| `has no time zone, and source … sets none` | On an absolute signal table or memory source, a date and time has no time zone and the source sets no `time.timezone` | Add a time zone after the time, such as `"2026-07-03 15:59:13+08:00"`, or set `time.timezone` on the source. |
| `time_of_day needs the local time of day, but source … sets no time zone` | The absolute signal table or memory source sets no `time.timezone`, so only UTC times are known | Set `time.timezone` on the source, such as `"+08:00"`. |
| `time_of_day needs a fixed time zone` | The source's `time.timezone` is a region name whose offset changes during the year | Use a fixed offset such as `"+08:00"`. |
| `counts seconds within an ASC, BLF or MF4 file, but source … is a signal table` | `"FILE@SECONDS"` or only seconds is written for a signal table or memory source | Write a date and time, or use `elapsed`. |
| At run time: `has no date (no ASC date line)` | The ASC has no date line, so a dated time cannot be used | Write `"FILE@SECONDS"` or `elapsed`. |
| `write time_source to say whose recorded time they follow` | The signals of the conditions come from several sources, or a condition has only time while the configuration has several sources | Write `time_source: SOURCE` on the rule. |
| `time_source is only used when a condition of this rule compares time` | The rule has `time_source` but no time in its conditions | Delete `time_source`. |
| `elapsed is counted from the first record of time_source …, so it is not read` | The rule compares `elapsed`, `time_source` is a signal table or memory source, but no result uses a signal of it, so it is not read (a rule comparing only `time` and `time_of_day` does not get this error) | Use a signal of that source in a condition or calculation, or set `time_source` to a source that is read. |
| The run succeeds without events; in the run summary the comparison is marked `(before the data starts)` or `(after the data ends)` | The written moment is outside the data: a wrong date, 12-hour and 24-hour time mixed up, or a logger that recorded the afternoon as am | Look at the recorded start and end of the files with `chronaxis inspect` and write the time as it is recorded; see [12-hour and 24-hour time](frame-convert.md#convert-range). |
| The `time_of_day` line of the run summary says `never true` | The comparison never holds, for example `time_of_day < "00:00"`, so the rule has no activities | Rewrite the comparison; a period across midnight is two parts joined by "or". |
| The `time_of_day` line of the run summary says `true all day, so it limits nothing` | The comparison holds all day, for example `time_of_day >= "00:00"`, so writing it changes nothing | Delete the comparison, or write the time actually meant. |
| The start and end of activities differ from the real times by whole hours | `time` and `time_of_day` compare the local time recorded in the file and do not convert by the computer's time zone; a wrong logger clock shifts them too | Write the time as recorded in the file; when the clock error is known, shift the constants by it. |

<a id="结果为空或不完整"></a>
## Empty or incomplete results

| Result | Interpretation and checks | Next action |
|---|---|---|
| Empty `value` | Inspect operation, scope, status, reason, and quality. No samples, zero length, unknown data, or strict rejection can all produce blanks. | Compare requested and observed ranges; inspect validity, invalid codes, and conditions. Do not substitute zero. |
| `status=partial` | Only the defensible portion of the requested range was calculated. | Decide whether that portion meets your needs; changing policy does not restore observations. See [Execution](execution.md). |
| No events | Duration too short, no known edge, inadequate validity, or wrong threshold/unit. | Check rule type and `minimum_duration`/`emit_initial`; reproduce with a small hand-checkable input. |
| A `transition` rule has no events although the data shows A and then B | Another value in between, even for one frame; more time between two frames than the signal is valid for, so it expired first; or the states did not hold for `from_minimum_duration` or `to_minimum_duration`. | Export the signal (`outputs.signal_csv`) and look at the values and gaps around the change; increase `valid_for` when it is too short; remove the durations when no hold is required. To find "becomes B" whatever came before, use `rising_edge`. |
| A `to_no_data` rule has no events although the frame did stop | It stopped for no longer than the signal is valid; it stopped at the end of the recording (which is not a lost frame); or the state before was not `from_condition`. | Check the expire time of the signal with `chronaxis explain`; the loss is established at "last frame plus the expire time", and the recording must continue past that moment. |
| The file cell of the event report says `not available for this source type` | The source is a decoded signal CSV, measured signals in MDF, a raw CAN CSV or in memory; this version does not locate files for them. | The rest of the report is usable as it is; use an ASC, BLF or MF4 frame source to get file locations. |
| Pairing `indeterminate` | Waiting interval contains unknown data or observation ends early. | Check response coverage and validity; do not claim the device failed to respond. |
| Coverage field absent | Threshold omitted/zero, or operation not in the relevant group. | Check the actual row model. Public summaries do not provide three numerical coverage ratios. |
| `ContributionsUnavailableError` | Per-message contributions were not retained. | If needed, rerun with `outputs.contributions: full`. |
| `iter_input_trace` raises `AnalysisError` | Input tracing was not enabled. | Rerun with `diagnostics.trace: true`; this is not a complete log backup. |
| `ResultClosedError` | Result/cursor is closed or closing. | Read within the `AnalysisResult` context. Close cursors explicitly in `try/finally`; cursors do not support direct `with` use. |

<a id="资源与发布"></a>
## Resources and publication

| Error | Cause and handling |
|---|---|
| `BudgetExceededError` | Identify the resource named by the error: memory, result buffering, or spool disk. Reduce `batch_rows`/`result_buffer_rows`, or increase the corresponding quota after checking available resources. Required state memory may not shrink with batch size. |
| Output path is unusable | Existing directories can be reused. Select a writable directory if the path names a file or protected location. Timestamp suffixes prevent overwriting previous files. |
| Output is inside the owned work directory | Default close cleans that work directory; place final output outside it. |
| Execution or publication fails because a platform capability is unavailable | Inspect the original exception chain, then check [Linux platform requirements](installation.md#linux-platform) in Installation. Static validation reports capabilities it cannot confirm as warnings without changing configuration validity; execution and publication still perform their checks. Publication EINVAL can also come from an invalid path combination, so it does not by itself prove missing filesystem support. |
| metadata.device_label validation fails | Omit the field to use `pending`, or supply a nonblank string such as `lab-pc` or `试验台一号`. Null, whitespace-only and non-string values are invalid. See [Outputs](exports.md). |
| Corrupt staged format or read `OSError` | Stop using that result, preserve the exception and necessary evidence, and check disk/access. Do not treat the failure as an empty table. |
| The HTML report has no curves | Read the `Notes` of the report first: with too little memory budget or spool quota the curves are left out and the note says which; a configuration without rules, rules whose conditions use no signal, or `curves: false` have none anyway. See [Event charts](html-report.md#report-charts). |
| The HTML report is not wanted | Add `--no-report`, or write `outputs.html_report: false` in the analysis configuration; every other output stays the same. See [Turning the report off](html-report.md#report-off). |
| Batch report includes failed jobs | Inspect each job's status, error, and output path in the actual CLI `report` path. Fix and rerun failed jobs independently without overwriting completed directories. |

If reproducing a problem requires retaining staged files, set `diagnostics.retain_work: true` for the next run. Enable trace separately when input positions are needed. Keep the configuration, command, exception chain, manifest, and a shareable minimal synthetic input for reproduction.

## Fast session failures

A required volume failing in fast run fails the session and prevents successful summary publication. Use fast validate or fast explain for configuration checks; they do not establish that logs can be read.

|Symptom|Check and remedy|
|---|---|
|Invalid process count or nested workers rejected|Use a positive integer for execution.process_count. In an independent batch template omit it or use 1; set batch concurrency with root process_count.|
|Target timestamp regression|Check file times, channels and target IDs. Sorting by time (merge_by_time) checks target candidates before domain filtering. Do not shift times or deduplicate to conceal the error.|
|Required staging quota exhausted|Multi-file sorting by time stages all contributions. Increase execution.spool_quota_bytes and available disk based on input size. Deleting consumed staging files does not refund cumulative quota.|
|Later-volume prefetch paused|Reading in order pauses optional prefetch when quota is unavailable; the file proceeds directly when current. This can reduce speed. Actual disk write failures still fail the session.|
|Missing, corrupt or duplicate blocks, or worker exit|Keep the exception chain and check disk/process conditions before rerunning. Leftover files are not complete results.|
|Python cancellation|cancel_event.set() causes run to raise InterruptedError, reclaim its workers and staging, and omit the successful manifest.|

See [Fast](fast-energy.md) for defaults, complete examples and result states.

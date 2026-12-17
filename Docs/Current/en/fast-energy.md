# High-performance integrator (same-frame per-message accumulation)

This integrator adds the expression result from each matching message. To calculate energy from power, multiply by the duration represented by that message, for example `power * frame_duration`. If each message already supplies an energy contribution, add it directly: contributions of 400 J and 600 J total 1000 J without another time factor.

`frame_duration` is a parameter name chosen for the example, not a required parameter. The runner does not automatically multiply by the actual interval between adjacent messages. Use the [time integral](calculations.md#integrators) when the integral must follow actual elapsed time.

Use fast when one matched power message represents a fixed contribution time, such as 0.1 s. Use one fast session for volumes of one recording and fast batch for independent trials. Use ordinary analysis for held cross-message values, events or elapsed-time integration. The basic plan sets `execution.process_count: 4`: with several volumes, workers read files and evaluate individual contributions in parallel, and the main process accumulates them in order. See the execution field table below for the value.

Download the [ASC plan](../examples/fast/analysis.yaml), [BLF plan](../examples/fast/analysis-blf.yaml), [batch plan](../examples/fast/batch.yaml), [DBC](../examples/fast/data/power.dbc), [first ASC](../examples/fast/data/run2.asc), [second ASC](../examples/fast/data/run10.asc) and [BLF](../examples/fast/data/single.blf).

## Install and run

First install Chronaxis 0.5.0 as described in [Installation](installation.md); `pip install "chronaxis==0.5.0"` is recommended. Then change to the `fast` subdirectory of the manual's [examples directory](installation.md#find-examples), keeping its data subdirectory. The commands below assume an activated environment; otherwise replace `python` with the full path of the environment's `python.exe`, as described in [Installation](installation.md#run-without-activation).

```powershell
python -m chronaxis fast --help
```

```powershell
python -m chronaxis fast validate analysis.yaml
python -m chronaxis fast explain analysis.yaml
python -m chronaxis fast run analysis.yaml --output result-asc
python -m chronaxis fast run analysis-blf.yaml --output result-blf
python -m chronaxis fast batch batch.yaml --output result-batch --total
```

## Single-file plan and result

```yaml
config_version: 4                 # Current analysis configuration version
dataset:                          # Analysis identity and optional input range
  name: energy_demo               # Name used to identify and reference this object
sources:                          # Input sources used by this analysis
  - paths: data/run2.asc          # One ASC file in this example, relative to the configuration
    dbc_by_channel:               # DBC files indexed by user-facing CAN channel
      '1': data/power.dbc         # DBC for channel 1; channel keys are strings
signals:                          # Signals available to expressions
  - name: power                   # Name used to identify and reference this object
    field:                        # Locate the original input field
      frame_id: 0x100             # CAN message identifier; decimal or prefixed hexadecimal/binary
      signal: Power               # Exact signal name defined in the DBC
message_calculations:             # Accumulate one expression result for each matching message
  - name: energy                  # Name used to identify and reference this object
    update_message:               # Message whose arrival triggers this formula
      frame_id: 0x100             # CAN message identifier; decimal or prefixed hexadecimal/binary
    parameters:                   # Named constants used in the per-message formula
      frame_duration:             # Time represented by each matched message
        value: 0.1                # Count 0.1 seconds per message
        unit: s                   # Express this duration in seconds
    expr: power * frame_duration  # Formula using the declared signal or derived names
    unit: J                       # Result unit, compatible with the expression
execution:                        # File-worker limit for this analysis
  process_count: 4                # Up to four; this single-file example runs inline
```

Indentation groups the fields in YAML. The DBC maps message 0x100 on channel 1 to the Power signal in W. The formula calls this signal power. The formula parameter `frame_duration` supplies the duration counted for **each matched message**, 0.1 s. Obtain it from the capture or business definition. This current-message calculation needs no held previous value, so its signal declaration omits `period` and `valid_for`. For a time integral based on actual observed intervals, use the general run command with an integral plan.

The first ASC contains two messages at the same timestamp, each at 4000 W. Each contributes 400 J. The CSV energy row therefore contains **800.0 J**, with status `complete`. The BLF contains the same two power readings and also produces 800 J. The command prints the absolute paths of this run's manifest and result table and lists the result directly: `results        energy  800.0 J`. The CSV holds the same values. With `--format json` it prints one JSON line with manifest_path, `files` and `results`: `[{"name": "energy", "value": 800.0, "unit": "J", "status": "complete", "reason": null}]`. Repeated runs have distinct output filenames. See [completion summaries](cli.md#运行结束摘要).

<a id="fast-actual-interval"></a>
### Accumulate by the actual frame interval

The example above counts every message as 0.1 s. When message intervals are uneven or frames are lost, write the duration parameter as `actual`:

```yaml
    parameters:                   # parameters used for each message
      frame_duration: actual      # each target message lasts until the next one, at most the signal validity period
    expr: power * frame_duration  # same as with a fixed duration
```

- Each target message lasts until the next target message of the same calculation; the last one lasts until the last record of the input (not beyond the end of `dataset.domain` when declared).
- A message lasts at most the validity period of the signals it uses: `valid_for` or `period` on the signal when written, otherwise three times the DBC cycle of the message (as in ordinary analysis). The excess is a gap: it is not counted, the result is marked partial with the explanation that intervals beyond the validity period were not counted, and `warnings` in the run manifest gives the number of gaps and their total seconds. Without either, the configuration is rejected rather than counting without a limit.
- Frames with invalid inputs (invalid codes, `valid_range` and so on) are not counted, and the time until the next target message is treated as unknown and reported in `warnings`.
- The expression must be linear in the parameter: it appears once and is connected to the rest only through multiplication, division as numerator, or negation, for example `power * frame_duration` or `current * voltage * frame_duration / 3600`; `power * frame_duration * frame_duration` is rejected.
- One calculation may have only one `actual` parameter; direction groups (`split_by_sign`) still work, and a message outside the selected direction also ends the previous message's duration.

Example: 10 W power with target messages at 0, 0.1, 0.2, 0.3, 1.0, 1.1 and 1.2 s and a 100 ms DBC cycle (300 ms validity). The message at 0.3 s counts only until 0.6 s, so 0.6–1.0 s is a 0.4 s gap; the valid time is 0.8 s, giving 8 J with partial status. Ordinary analysis with `operation: integral` on the same data also gives 8 J. With a fixed 0.1 s duration the seven messages give 7 J, complete.

Measured on ten BLF volumes of one local recording (about 1839 s, current and voltage message cycle 10 ms): a fixed 0.01 s per frame gives −0.2077231530553665 kWh; `actual` gives −0.2055759161801194 kWh, the same as ordinary `operation: integral` (−0.20557591618010582 kWh), with one frame interval beyond the 30 ms validity period (0.768673 s not counted). The two ways differ by about 1% because actual frame intervals differ from the nominal cycle.

## Multiple volumes from one recording

`sources[].paths` identifies all volumes of one session. `sources[].file_merge` controls their order, while `execution.process_count` controls workers that read, decode and evaluate current-message contributions. The session publishes one summary. File boundaries do not reset accumulation. ASC and BLF may be mixed; directories and globs follow the [input path rules](inputs.md). No timestamps are shifted and no records are automatically removed.

Download the complete [concatenation plan](../examples/fast/session.yaml) or [time-order plan](../examples/fast/session-time-order.yaml). Both contain all signal and calculation definitions. The two messages in run2.asc and one in run10.asc each contribute 400 J, giving **1200J** for the session. A volume without target messages does not invalidate valid contributions in other volumes.

In the complete plan above, replace the root `sources` and `execution` sections with these two sections. Retain `dataset`, `signals` and `message_calculations`; do not duplicate parent keys. The downloads also supply optional resource quotas to demonstrate resource management.

```yaml
sources:                   # Continuous volumes in one source
  - paths:                 # Ordered files contributing to one session result
      - data/run2.asc      # First volume contains two contributions
      - data/run10.asc     # Second volume contains one contribution
    dbc_by_channel:        # Both volumes use the same channel and DBC
      '1': data/power.dbc  # Signal definitions for channel 1
execution:                 # File-worker limit for this fast session
  process_count: 4         # These two files need at most two workers
```

Start with default memory and staging settings; add the corresponding fields below when a resource limit is needed. Omitting `execution` uses the default of one, whereas setting `process_count: 4` explicitly requests parallel work.

|Field or option|Purpose and accepted values|
|---|---|
|`sources[].paths`|One path, directory, glob or list belonging to one source. Explicit lists retain declaration order; directory/glob expansion uses project natural ordering.|
|`file_merge: merge_by_time`|Default. Merge by mapped timestamps, then file position and original record position. Target candidate data messages within each file must be ordered. This check precedes domain filtering and is independent of sign buckets or zero contributions. The rules when it is left out are the same as in ordinary analysis (see [Choose the file ordering](continuous-files.md#file-merge)); notes are written to `warnings` in the run manifest.|
|`file_merge: strict_validation`|Consume files in declaration order and records in their original order. Later files may compute ahead and stage contributions.|
|`file_merge: move_to_follow`|First move each later file after the previous one (its first frame 1 microsecond after the previous file's last frame, the same rule as ordinary analysis), then consume files in order; the shift of each file is written to `warnings` in the run manifest.|
|`execution.process_count`|Positive integer; default 1. API/CLI overrides configuration without editing it. 1 runs inline. Larger values cap workers at the file count and exclude the main process. Reject zero, negatives, fractions, strings, booleans and configuration null.|
|`execution.memory_budget_bytes`|Positive integer; default 1073741824 (1 GiB). Limits estimated managed buffers/state, including merge buffers. It is not a hard whole-process-tree RSS limit. Insufficient space fails explicitly.|
|`execution.spool_quota_bytes`|Positive integer or null; default null. Limits cumulative temporary-storage reservations. Deleting temporary files does not restore this allowance. Null removes this extra quota, not physical disk limits.|

Only these three execution fields are supported by fast. Explicit ordinary-engine options such as `backend` or `batch_rows` are rejected. Changing worker count does not select a merge mode; overlapping BLF volumes are merged by time by default; write `file_merge: move_to_follow` when the volumes should join end to start (see [Choose the file ordering](continuous-files.md#file-merge)).

**Sign buckets.** A sign (direction) bucket divides messages into two groups by the sign of a direction signal and accumulates only one group, for example only messages with positive current. Enable it with the calculation's `split_by_sign` field; see [split_by_sign in message calculations](message-calculations.md#split-by-sign). Without `split_by_sign`, there is no direction filtering, and the direction-related counts and statuses below do not occur.

Staging writes contributions that have been evaluated but are not yet due for accumulation into temporary files owned by this run. The main process reads them later; raw logs are not copied. Managed memory accounts for estimated buffers and state. The Python interpreter and third-party libraries consume additional memory, so a 256 MiB budget does not limit the whole task to 256 MiB.

When optional prefetch while reading in order cannot obtain staging quota, that later file pauses and resumes direct delivery when it becomes current. This can reduce speed. Multi-file sorting by time requires staging; insufficient quota fails. Actual disk errors, damaged blocks or missing contributions fail the whole session. Each format retains its existing input checks.

```powershell
python -m chronaxis fast validate session.yaml --process-count 4
python -m chronaxis fast explain session.yaml --process-count 4
python -m chronaxis fast run session.yaml --output result-session --process-count 4
python -m chronaxis fast run session-time-order.yaml --output result-time-order
```

Check execution in these places:

- `worker_process_limit` in the `explain` output is the planned worker limit, not measured activity; it is 0 for inline execution.
- The completion manifest lists every file in `inputs` and the workers actually started in `execution.worker_pids`.
- `execution.calculation_counts` in the manifest gives per-calculation target, in-domain valid and sign-bucket selected counts (Python: `manifest["execution"]["calculation_counts"]`).
- [Invalid codes](signals.md#signal-dbc-invalid), `invalid_values`, `invalid_raw_codes` and `valid_range` of the signals apply here as well: a message with any invalid input is not accumulated, the result shows `partial` with the note `invalid frames excluded; see warnings in the run manifest for the count`, and the manifest's `warnings` give the number of frames; when every message is invalid the value is empty and the status is `indeterminate`.
- In the default CSV, read the five columns `Calculation`, `Result`, `Unit`, `Status` and `Note`. Only with an explicitly selected exchange format `outputs.tables: csv` or `jsonl` are the columns `name/value/unit/status/reason`.
- Status `complete` means the selected records were all processed; it does not prove the physical recording has no missing messages.

|Whole-session condition for one calculation|Result|
|---|---|
|All inputs contain no records|null, `empty_file`.|
|Records exist but no target messages for this calculation|null, `no_target_frames`.|
|All its target messages are outside the domain|null, `no_target_in_domain`.|
|Valid evaluations exist but none enter the requested direction bucket|0, `no_selected_direction`.|
|Selected contributions are zero or cancel each other|Valid 0, without a missing-data reason. Zero contributions still count as selected.|
|Any required volume fails to read, decode, evaluate or close|The session fails without publishing a normal successful summary.|

Successful runs with the same input, frozen configuration, merge mode and environment have identical unrounded results across worker counts. Different merge modes may add values in different orders and need not match in the last bit. Independent batch tasks still accumulate locally; their totals follow separate missing-member rules.

## Independent files and totals

```yaml
batch_version: 1               # Independent batch configuration version
template: batch-analysis.yaml  # Single-process child template for each independent input
inputs: data/*.asc             # Files or file pattern expanded into independent tasks
process_count: 4               # Up to four independent jobs; two inputs need at most two workers
```

Download [batch-analysis.yaml](../examples/fast/batch-analysis.yaml) as the child template. It uses the same formula as the standalone plan but explicitly sets `execution.process_count: 1`. The outer batch runs files in parallel; children do not start nested pools. The batch CLI accepts `--process-count` to override the root limit.

The report lists run2.asc before run10.asc in natural order; parallel tasks may complete in another order. The first yields 800 J, the second 400 J. The batch command prints the batch report path and each file (input) with its status, result values and result manifest, so the result tables need not be opened one by one (with `--format json`: report_path and `jobs`). With `--total`, the `totals` line in the terminal and `totals` in the batch report contain energy = **1200.0 J** with status = complete. To process independent BLFs, select a BLF template and change inputs to `data/*.blf`. The example keeps the duplicate BLF out of the ASC total.

A complete total requires a valid value from every expected member for that metric. No observed target produces null. Valid targets with no contribution in the requested sign bucket can yield a true zero. An evaluation error such as division by zero fails the file. Fast evaluates the matching formula before selecting its bucket from the original DBC physical reading. Confirm the meaning of current polarity for your device. Multiple paths in an ordinary source describe a continuous recording. Use the batch template when each file is an independent run.

## Check a rejected request

`python -m chronaxis fast validate unsupported.yaml` on the [rejection example](../examples/fast/unsupported.yaml) exits with code 2. Look for `$.outputs.contributions` in errors. The full per-message contribution table, held inputs from other message IDs, duration conditions and time windows require a general analysis plan.

|What the task needs|Entry or setting|
|---|---|
|A number calculated from one message ID on one channel|Use fast with numeric constants, arithmetic and abs. To accumulate only one direction, such as positive current, set `split_by_sign` in the calculation.|
|A named DBC choice, multiplexed or container payload, a held signal from a different ID, or an event window|Use the general engine for the requested feature where supported, or adjust the input format. Fast reports unsupported bindings before it opens the recording.|
|Managed memory/staging budgets or full contribution evidence|Fast streams files and supports the three execution options above. Full per-message evidence requires ordinary analysis. Neither managed budget is a hard whole-process RSS limit.|
|Missing or bad readings|No target gives null. A relevant decoding or numeric failure fails the file. The default batch policy continues other independent files. See the individual jobs in the batch report.|
|A signal without a unit in the DBC|fast accepts only signals whose units can be verified and reports `<signal>: unit or conversion not verified`; the hint names the DBC signal that lacks a unit. For dimensionless signals such as direction or mode, write `unit: '1'` and `conversion: {input_unit: '1'}` in `signals`; see [unit conversion](signals.md#signal-conversion). [inspect](cli.md#查看输入概览) shows which signals have `no unit`.|

## Using Python

```python
from chronaxis.fast import run

if __name__ == "__main__":
    manifest = run("session.yaml", "result-session", process_count=4)
    print(manifest)
```

For independent files, save this as `run_fast_batch.py` and run `python run_fast_batch.py`. The configuration path is relative to the launch directory; paths inside it are relative to that configuration. Windows workers re-import the entry module, so protect the call with `__main__`.

```python
from chronaxis.fast.batch import run_batch

if __name__ == "__main__":
    report_path = run_batch("batch.yaml", "result-batch", total=True)
    print(report_path)
```

The returned value is the batch report path. Read its status before using totals; failed or cancelled members can make a total unavailable.

### Function reference

Import `run` from `chronaxis.fast` and `run_batch` from `chronaxis.fast.batch`. These are separate from the general `chronaxis.run_batch` interface.

| Call | Return value |
|---|---|
| `run(config, output, *, process_count=None, work_dir=None, cancel_event=None)` | `pathlib.Path`: the completed run manifest. Read its `outputs` to locate tables. |
| `run_batch(plan_path, output, *, process_count=None, cancel_event=None, total=False)` | `pathlib.Path`: the batch report, including individual job states and requested totals. |

| Argument | Accepted value and behavior |
|---|---|
| `config`, `plan_path` | A JSON/YAML file path (`str` or path-like), relative to the calling process's working directory. Not an `AnalysisPlan` or dictionary. Paths inside a configuration are relative to that file. |
| `output` | Output directory path. It may already exist; timestamped files preserve earlier runs. |
| `process_count` | Optional positive integer, excluding Boolean values. run uses execution.process_count; run_batch uses the batch root process_count. Both default to 1 and cap workers at the file/job count. |
| `cancel_event` | Optional `threading.Event`. Calling `set()` requests cancellation: no new jobs are dispatched, and active fast workers are asked to stop and then reclaimed. run raises InterruptedError on cancellation without publishing success; run_batch reports individual job states. |
| `work_dir` | run only: optional parent directory for temporary contributions; omission uses the system temporary directory. This invocation owns its temporary files; retry failed cleanup as described below. |
| `total` | Boolean, default `False`. `True` requires a single analysis template expanded over distinct independent files, with matching definitions and DBC bindings; explicit unrelated jobs are rejected. It does not combine arbitrary same-named columns. |

Configuration errors raise before analysis starts. A read, decode, formula or publication failure in any required session file raises rather than publishing a normal successful total. Batch file failures are recorded per job; other jobs continue unless `fail_fast` is enabled. An infrastructure failure can raise with a `batch_report` attribute when a report was saved; a report is not guaranteed for every error. Keyboard interruption performs cleanup and propagates the interruption. For run_batch, requested cancellation can return a report with cancelled jobs, so a returned path is not itself proof that all files succeeded. A metric's total is unavailable when a required member failed, was cancelled or has no numeric result.

The single-session `run` preserves the original read, calculation, or cancellation exception type. If session cleanup has not completed, inspect `getattr(exc, "fast_session_cleanup_owner", None)` on the caught exception and call that object's `close()` after resolving the resource fault; its child resources do not need to be closed separately. Recovery neither reruns calculations nor publishes a partial successful total. The attribute is not guaranteed, and it may refer to an object closed by a later retry. See [batch tasks](batch.md) for batch recovery and cancellation during worker construction.

Full definitions: [run](public-api/fast.run.md), [run_batch](public-api/fast.batch.run_batch.md).

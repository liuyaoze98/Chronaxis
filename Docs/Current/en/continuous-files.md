# Parallel reading for continuous recordings

Place all ASC/BLF files belonging to one charge or experiment in one `sources` entry. Set `execution.process_count` to limit file workers. Workers read, parse and DBC-decode files; the main process preserves analysis state across file boundaries and produces one session result. A file boundary does not end an event or restart integration.

For example, a charge recording spread over ten files can use up to four workers to read and decode several files at once, while producing one result for the charge. For [eligible integrals](#parallel-integrals), ordinary-analysis workers also calculate areas within each file. For same-frame per-message accumulation, the [high-performance integrator](fast-energy.md) evaluates message contributions in those workers.

## Run a minimal example

Use [continuous-parallel.yaml](../examples/continuous-parallel.yaml) with its bundled files in `data/can/session` and `data/can/teaching.dbc`. Run from the examples directory:

```powershell
chronaxis validate continuous-parallel.yaml
chronaxis explain continuous-parallel.yaml
chronaxis run continuous-parallel.yaml --output session-result
```

```yaml
config_version: 4                   # Current analysis configuration version
dataset:                            # Identify the complete analysis session
  name: continuous_charge           # One name for the recording across both volumes
sources:                            # A single continuous CAN source
  - paths:                          # Volumes in their continuation order
      - data/can/session/part1.asc  # First volume
      - data/can/session/part2.asc  # Next volume from the same session
    dbc_by_channel:                 # DBC used to interpret each CAN channel
      '1': data/can/teaching.dbc    # DBC for user-facing channel 1
signals:                            # Named inputs for calculations
  - name: power                     # Formula name for the power signal
    field:                          # Locate the signal in the DBC
      frame_id: '0x100'             # Message containing this signal
      signal: Power                 # Exact DBC signal name
    valid_for: 3s                   # A valid reading can be held for at most 3 seconds
calculations:                       # Requested results
  - name: energy                    # Name of the energy result
    operation: integral             # Integrate using actual elapsed time
    expr: power                     # Use the power signal above
execution:                          # Runtime settings for this session
  process_count: 4                  # At most four file workers, excluding the main process
```

This example requests four workers but has only two files, so at most two file workers run. Four is a recommended starting limit; omission still defaults to one. A single file is not split by raising the limit.

File 1 supplies 2 W at 0 s and 4 W at 1 s; file 2 supplies 8 W at 3 s and 10 W at 4 s, with source observation through 6 s. Holding 4 W across the file boundary gives `2×1 + 4×2 + 8×1 + 10×2 = 38 J`. All holds are within the declared validity.

After completion, locate the session CSV through `outputs` in this run's completion manifest. In its first record, `energy（J）` must be **38** and `energy：状态` must be `完整` (complete), with no reason text. The unit is part of the value column name. The `explain` output's `source_execution` should describe two files and a limit of two read processes. This is a planned limit, not a measured speedup.

<a id="parallel-integrals"></a>
## When file workers also calculate integrals

Ordinary analysis can distribute integral calculations within each file while retaining one continuous session. Keep `process_count: 4` from the example above; no extra switch is needed. The requirements are:

- One ASC/BLF source with at least two continuous files and requested decoding; a worker limit greater than `1` with `file_merge: concatenate`, or any limit including `1` with `file_merge: time_order`.
- The default `backend: auto`, with every calculation a simple session integral of numeric signals from the same physical CAN message. Supported forms include arithmetic and `abs`; every operation in a derived expression must also satisfy the [expression and binding conditions](execution.md#integral-path-conditions). `clip` and `minimum` remain on the main-process calculation path even when their backend is `reference`.
- One shared interval basis for all integrals (all actual elapsed intervals `actual`, all the same fixed interval `fixed`, or all the DBC period `dbc`; for the latter two the timing driver must be a signal referenced by the integral expression) and zero-order hold (`zoh`), without rules, windows, calculation conditions, lookups or analysis tasks other than these session integrals.
- No signal or raw-frame exports, tracing or integrity diagnostics. See [calculation implementation](execution.md#integral-path-conditions) for the complete numeric and binding requirements.

With `concatenate`, workers evaluate expressions and calculate integral areas for time intervals within each file; the main process handles state between the end of one file and the start of the next, then accumulates areas in the original order. With `time_order`, workers group each file's messages that share a timestamp; after every file has been read, the main process merges those groups in time order, then evaluates and accumulates them. This remains one continuous analysis; do not replace it with independent batch jobs whose results are added together.

If the budget does not fit this approach, the original path is retained before reading the first frame. Single-file runs, single-process `concatenate`, explicit `reference`/`numpy`, and other analysis combinations retain their existing processing. They can still use ordinary analysis.

## Choose the file ordering

`sources[].file_merge` controls record ordering independently of the process count. Raising the process count never silently sorts records, shifts timestamps or deduplicates messages.

| Value | Behavior | Use when |
|---|---|---|
| `concatenate`, default | Consume files in declared `paths` order, preserving each file's record order and the task's existing time-check scope. | Files already form a chronological continuation. Directory/glob matches are expanded in natural filename order. |
| `time_order` | Validate each file's required timestamp sequence, then merge by timestamp, declared file position and local record sequence. | Overlapping files have timestamps in a verified common coordinate system. Internal regressions still fail; sorting does not repair a file. |

Two files starting at zero are not evidence of synchronization. Configure a known offset explicitly using the [source time settings](inputs.md); otherwise establish the recording clock first. When every file carries a date, `time_type: absolute` joins them by their dates. With relative time, BLF keeps each file header's date and time, so the volumes join automatically and must not get an offset, which would shift them twice; each ASC volume counts from its own date line, and the boundary error computes the per-file offset from the dates. Files whose dates stop at whole seconds may overlap by less than one second at a boundary; choose `time_order`, or give the exact start from the recording log with a [per-file start](inputs.md#file-start) (a first-frame time read from the file is not such evidence). See [ASC continuous files](text-inputs.md#asc-time). Per-message accumulation retains each message contribution. Ordinary signals merge equivalent updates for the same signal at the same timestamp: the normalized value, value type, validity, quality and captured enum code must agree. Only conflicting updates invoke `same_time_policy`: `error` reports a conflict and `last_by_sequence` uses the last update in source order. Matching raw bytes alone do not define equivalent signal updates.

[continuous-time-order.yaml](../examples/continuous-time-order.yaml) is an extended, complete example: two individually ordered but interleaved files produce the same 38 J and one activity crossing a file boundary. It explicitly defines the event, memory limit, temporary-disk quota and every referenced signal.

## Process settings and interfaces

| Setting | Accepted values and effect |
|---|---|
| `execution.process_count` | Positive integer, default `1`. Rejects zero, negative numbers, fractional numbers, text, Boolean values and `null`. This is the analysis-wide worker limit, excluding the main process, capped by file count. There is no automatic CPU-based increase. |
| Ordinary CLI `--process-count` | Supported by `run`, `validate` and `explain`. Overrides the configuration for this invocation only. |
| `AnalysisRunner.run/validate/explain(..., process_count=...)` | Keyword-only. `None` uses the plan; a positive integer overrides this invocation without modifying the original plan. An invalid override raises `ValueError`. |

Parallel reading and time merging currently support one ASC/BLF CAN source, including mixed files, with `reader.decode_scope: requested`. Multiple sources, CSV/memory sources and `all` decoding are rejected before execution; their existing default single-process concatenation remains available. An independent batch worker cannot start an inner file pool. Run a continuous analysis directly with ordinary `run`.

With default `1` and `concatenate`, pure BLF, ASC, and mixed inputs are read and decoded in the current process without a file-reading worker. With explicit `time_order` and a reader limit of one, a pure BLF source is merged in the current process: every file is opened at once and records are merged by time in memory, without a file-reading worker or temporary merge files. Sources that include ASC, and plans that only compute session integrals and whose integration `auto` hands to file workers (see [execution](execution.md)), still use one file worker and temporary merge files. `time_order` with a limit above one always uses file workers and temporary merge files. `explain.source_execution` reports file count, ordering, reader-process limit and temporary-merge use. These are static facts, not measured worker counts or evidence that the log contents are ordered.

```powershell
chronaxis validate continuous-parallel.yaml --process-count 4
chronaxis explain continuous-parallel.yaml --process-count 4
chronaxis run continuous-parallel.yaml --process-count 4 --output session-result
```

Protect the entry point when starting processes from Python, including on Windows:

```python
from chronaxis import AnalysisRunner, load_analysis_plan

def main():
    plan = load_analysis_plan("continuous-parallel.yaml")
    with AnalysisRunner().run(plan, process_count=4) as result:
        result.write("session-result")

if __name__ == "__main__":
    main()
```

## Resources, failure and performance

`concatenate` permits bounded read-ahead and pauses workers when their buffers are full. `time_order` stages validated per-file records, then merges them after all reads succeed. Staging counts against the cumulative `execution.spool_quota_bytes` allowance. Each merge input also requires bounded memory; insufficient resources cause failure.

Managed worker decoding and integration space, transfer buffers and main-process state share one `memory_budget_bytes` allowance. Each worker does not receive a separate copy of that budget. Python and third-party allocations can exceed the managed estimate. Choosing a less expensive path before reading does not waive resource limits: if the original path still does not fit, or a limit is exceeded during execution, the run reports an error. Input errors, worker crashes and cancellation also cannot masquerade as file EOF or publish a normal result missing later files. Closing reclaims this run's workers and merge staging while preserving inputs and published results.

More processes do not guarantee a faster analysis. Concatenation may wait for the current file, and time merging with workers adds disk I/O; parallel integration still relies on the main process for file boundaries and ordered accumulation. Compare complete 1/2/4/8-process runs with identical inputs, calculations, outputs and ordering. Independent-batch timing is not a substitute for a continuous-session measurement.

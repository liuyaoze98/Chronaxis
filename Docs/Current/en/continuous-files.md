# Parallel reading for continuous recordings

Place all ASC/BLF files belonging to one charge or experiment in one `sources` entry. Set `execution.process_count` to limit file workers. Workers read, parse and DBC-decode files; the main process preserves analysis state across file boundaries and produces one session result. A file boundary does not end an event or restart integration.

For example, a charge recording spread over ten files can use up to four workers to read and decode several files at once, while producing one result for the charge. For [eligible integrals](#parallel-integrals), ordinary-analysis workers also calculate areas within each file. For same-frame per-message accumulation, the [high-performance integrator](fast-energy.md) evaluates message contributions in those workers.

If every volume restarts its line times at zero and the curves overlap when the files are replayed together in CANoe, save a copy with [converting log files](frame-convert.md): by default each volume gets its own file and the times continue from file to file. Original-frame export in an analysis configuration does the same with `split: true`; see [Split-volume export and CANoe playback](can-exports.md#export-split).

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

After completion, locate the session CSV through `outputs` in this run's completion manifest. In its first record, `energy (J)` must be **38** and `energy status` must be `complete`, with an empty `energy note`. The unit is part of the value column name. The `explain` output's `source_execution` should describe two files and a limit of two read processes. This is a planned limit, not a measured speedup.

<a id="parallel-integrals"></a>
## When file workers also calculate integrals

Ordinary analysis can distribute integral calculations within each file while retaining one continuous session. Keep `process_count: 4` from the example above; no extra switch is needed. The requirements are:

- One ASC/BLF source with at least two continuous files and requested decoding; a worker limit greater than `1` when files are read in order, or any limit including `1` when files are sorted by time (both explained in [Choose the file ordering](#file-merge)).
- The default `backend: auto`, with every calculation a simple session integral of numeric signals from the same physical CAN message. Supported forms include arithmetic and `abs`; every operation in a derived expression must also satisfy the [expression and binding conditions](execution.md#integral-path-conditions). `clip` and `minimum` remain on the main-process calculation path even when their backend is `reference`.
- One shared interval basis for all integrals (all actual elapsed intervals `actual`, all the same fixed interval `fixed`, or all the DBC period `dbc`; for the latter two the timing driver must be a signal referenced by the integral expression) and zero-order hold (`zoh`), without rules, windows, calculation conditions, lookups or analysis tasks other than these session integrals.
- No signal exports, tracing or integrity diagnostics. A raw-frame export that uses [direct export](can-exports.md#export-path) does not matter; one that uses frame-by-frame export rules this path out. See [calculation implementation](execution.md#integral-path-conditions) for the complete numeric and binding requirements.

When files are read in order, workers evaluate expressions and calculate integral areas for time intervals within each file; the main process handles state between the end of one file and the start of the next, then accumulates areas in the original order. When files are sorted by time, workers group each file's messages that share a timestamp; after every file has been read, the main process merges those groups in time order, then evaluates and accumulates them. This remains one continuous analysis; do not replace it with independent batch jobs whose results are added together.

If the budget does not fit this approach, the original path is retained before reading the first frame. Single-file runs, a single process reading files in order, explicit `reference`/`numpy`, and other analysis combinations retain their existing processing. They can still use ordinary analysis.

<a id="file-merge"></a>
## Choose the file ordering

`sources[].file_merge` decides how the files of one source are joined in time. It is set independently of the process count; raising the process count never sorts records, shifts timestamps or removes duplicate messages.

One example explains the three values. `a.blf` and `b.blf` are two consecutive parts of one recording. The logger stores the start time in each file header only in whole seconds, so by the times written in the files, the first frame of `b.blf` is 0.2 s earlier than the last frame of `a.blf`: the two files "overlap" by 0.2 s at the boundary:

```text
times written in the files (later to the right)
a.blf  |aaaaaaaaaaaaaaaaaaaa|
b.blf                    |bbbbbbbbbbbbbbbbbbbb|
                         |--| overlap 0.2 s
```

| Value | What it does | Result for the example | Use when |
|---|---|---|---|
| `merge_by_time` (default) | Sorts the frames of all files by recorded time; file times are not changed. | In the 0.2 s overlap the frames of the two files alternate: a cyclic message appears twice and its values jump between the two files, which looks like "flicker" in CANoe. | Parts that do not overlap; files recorded at the same time on different channels (see [Merge files recorded on separate channels](frame-convert.md#convert-channels)). This is what you get when `file_merge` is left out. |
| `strict_validation` | Reads the files one after another in `paths` order; file times are not changed. Stops with an error when a file starts earlier than the previous one ends. | Error: `b.blf` starts before `a.blf` ends. | Parts must join exactly and any step back in time should stop the run. Directory and wildcard matches are expanded in natural file-name order. |
| `move_to_follow` | Moves each later file as a whole so that its first frame comes 1 microsecond after the last frame of the file before it, then reads the files one after another. | `b.blf` moves 0.2 s plus 1 microsecond later and follows `a.blf`; frames no longer alternate. | The dates of the parts stop at whole seconds and the boundaries overlap or leave gaps. |

The result of each value:

```text
merge_by_time
out    |aaaaaaaaaaaaaaaaaaabababbbbbbbbbbbbbbbbbb|
                           frames of a and b alternate in the overlap

strict_validation
out    |aaaaaaaaaaaaaaaaaaaa|
                           stops with an error at the first frame of b.blf; no result

move_to_follow
a.blf  |aaaaaaaaaaaaaaaaaaaa|
b.blf                       |bbbbbbbbbbbbbbbbbbbb|
                           b.blf moved as a whole; its first frame is 1 microsecond after the last frame of a.blf
```

**How move_to_follow moves files**: the first file stays. From the second file on, the shift is the last frame time of the previous (already moved) file + 1 microsecond − the first frame time of this file, so shifts add up file by file. When there is a gap between two files the shift is negative: the file moves earlier and the gap closes. For dated files the written frame times move too; ASC files without a date also work. At the start of the run only a few frames at the start and end of each file are read (for BLF only the last data block is decompressed): about 0.5 s for ten BLF files of about a million frames each. The shift of each file is written in `file_merge_notes` in the run manifest, in the conversion record and in the terminal summary, for example:

```text
move_to_follow: can_20260703155853_CS_2.blf moved by +0.152403 s
```

Your choice is always carried out without limits. In the cases below the run continues and an English warning asks you to check:

| Case | What the warning means |
|---|---|
| The start time of a file has fractions of a second | The file time is probably exact already; moving it may be wrong |
| `move_to_follow` moves a file earlier | There was a gap after the previous file, and moving closed it |
| `move_to_follow` moves a file later by more than 1 s | The file order is probably wrong, or the files are not from the same recording |
| A file has no date | Files can only be joined by the seconds written in them |
| Two neighboring files overlap by more than 1 s under `merge_by_time` | The file order is probably wrong, or the files are not from the same recording |

**When `file_merge` is left out** it works as `merge_by_time`, with these details:

- A single file is simply read.
- When an ASC file has no date, or one source mixes BLF and ASC, the file times cannot be compared: the files are read in the given order (as `strict_validation`; a step back in time still stops the run), with an English note.
- Pure BLF files whose header start and stop times do not overlap are read one after another; the result is the same as sorting by time, without the merge.
- Sorting by time is not possible in three cases: several sources in one analysis, inside an independent batch job, and `reader.decode_scope: all`. Leaving `file_merge` out then stops with an error that suggests `strict_validation` or `move_to_follow`; writing `merge_by_time` stops with an error too.

An explicit `merge_by_time` always sorts by time (also for one file); the result is the same as leaving it out, and the process and staging behavior is described below. The old values `concatenate` and `time_order` were renamed to `strict_validation` and `merge_by_time`, and `auto` was removed; an old name stops with an error that gives the new name. `validate` and `explain` do not read logs; when `file_merge` is left out, `explain` only states the rule.

Below, **reading in order** means `strict_validation`, `move_to_follow` and the cases where a left-out `file_merge` reads in order; **sorting by time** means the cases where `merge_by_time` actually merges by time.

Two files starting at zero are not evidence of synchronization. Configure a known offset explicitly using the [source time settings](inputs.md); otherwise establish the recording clock first. When every file carries a date, `time_type: absolute` joins them by their dates. With relative time, BLF keeps each file header's date and time, so the volumes join automatically and must not get an offset, which would shift them twice. For multi-file relative ASC with no per-file `offset` or `start`, the run reads each file up to its first timed line: when the volumes restart timing at their own date lines, each later volume gets a per-file offset of its date minus the first volume's date, the same as writing the `offset` suggested by the boundary error; when the line times continue from the measurement start (the first record is closer to the first volume's date), no offset is added, so nothing is shifted twice. Added offsets are listed per volume in the run manifest. Any per-file `offset` or `start` you write is used exactly as written. Files whose dates stop at whole seconds may overlap by less than one second at a boundary; sorting by time (the default) then makes the frames of the two files alternate there, and `move_to_follow` joins the files end to start instead. You can also give the exact start from the recording log with a [per-file start](inputs.md#file-start) (a first-frame time read from the file is not such evidence). See [ASC continuous files](text-inputs.md#asc-time). Per-message accumulation retains each message contribution. Ordinary signals merge equivalent updates for the same signal at the same timestamp: the normalized value, value type, validity, quality and captured enum code must agree. Only conflicting updates invoke `same_time_policy`: `error` reports a conflict and `last_by_sequence` uses the last update in source order. Matching raw bytes alone do not define equivalent signal updates.

[continuous-time-order.yaml](../examples/continuous-time-order.yaml) is an extended, complete example: two individually ordered but interleaved files produce the same 38 J and one activity crossing a file boundary. It explicitly selects `merge_by_time` and defines the event, memory limit, temporary-disk quota and every referenced signal.

## Process settings and interfaces

| Setting | Accepted values and effect |
|---|---|
| `execution.process_count` | Positive integer, default `1`. Rejects zero, negative numbers, fractional numbers, text, Boolean values and `null`. This is the analysis-wide worker limit, excluding the main process, capped by file count. There is no automatic CPU-based increase. |
| Ordinary CLI `--process-count` | Supported by `run`, `validate` and `explain`. Overrides the configuration for this invocation only. |
| `AnalysisRunner.run/validate/explain(..., process_count=...)` | Keyword-only. `None` uses the plan; a positive integer overrides this invocation without modifying the original plan. An invalid override raises `ValueError`. |

Parallel reading and time merging currently support one ASC/BLF CAN source, including mixed files, with `reader.decode_scope: requested`. Multiple sources, CSV/memory sources and `all` decoding are rejected before execution; their existing default single-process concatenation remains available. An independent batch worker cannot start an inner file pool. Run a continuous analysis directly with ordinary `run`.

With a limit of `1` and files read in order, pure BLF, ASC, and mixed inputs are read and decoded in the current process without a file-reading worker. When files are sorted by time with a reader limit of one, a pure BLF source is merged in the current process: every file is opened at once and records are merged by time in memory, without a file-reading worker or temporary merge files. Sources that include ASC, and plans that only compute session integrals and whose integration `auto` hands to file workers (see [execution](execution.md)), still use one file worker. Sorting by time with a limit above one always uses file workers. When file workers read and the records are merged by time, each file's records are first held in memory; only the part beyond one eighth of the memory budget (`memory_budget_bytes`) is written to temporary merge files. Plans with per-message calculations, input tracing or integrity diagnostics, plans whose raw-frame export uses [frame-by-frame export](can-exports.md#export-path), and plans whose integration `auto` hands to file workers, write all records to temporary merge files. `explain.source_execution` reports file count, ordering, reader-process limit and whether temporary merge files may be written. These are static facts, not measured worker counts or evidence that the log contents are ordered.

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

Reading in order permits bounded read-ahead and pauses workers when their buffers are full. Sorting by time with file workers merges after all reads succeed: validated per-file records are first held in memory, and the part beyond one eighth of the memory budget is staged in this run's temporary directory (the plan types listed above stage everything). Staging counts against the cumulative `execution.spool_quota_bytes` allowance. Each merge input also requires bounded memory; insufficient resources cause failure.

Managed worker decoding and integration space, transfer buffers and main-process state share one `memory_budget_bytes` allowance. Each worker does not receive a separate copy of that budget. Python and third-party allocations can exceed the managed estimate. Choosing a less expensive path before reading does not waive resource limits: if the original path still does not fit, or a limit is exceeded during execution, the run reports an error. Input errors, worker crashes and cancellation also cannot masquerade as file EOF or publish a normal result missing later files. Closing reclaims this run's workers and merge staging while preserving inputs and published results.

More processes do not guarantee a faster analysis. Reading in order may wait for the current file, and sorting by time with workers starts calculating only after every file has been read, with staging I/O for large inputs; parallel integration still relies on the main process for file boundaries and ordered accumulation. Compare complete 1/2/4/8-process runs with identical inputs, calculations, outputs and ordering. Independent-batch timing is not a substitute for a continuous-session measurement.

# Parallel reading for continuous recordings

Place all ASC, BLF or MF4 files belonging to one charge or experiment in one `sources` entry. Set `execution.process_count` to limit file workers. Workers read, parse and DBC-decode files; the main process preserves analysis state across file boundaries and produces one session result. A file boundary does not end an event or restart integration.

For example, a charge recording spread over ten files can use up to four workers to read and decode several files at once, while producing one result for the charge; the calculation itself runs in the main process (see [below](#parallel-integrals)). For same-frame per-message accumulation, the [high-performance integrator](fast-energy.md) evaluates message contributions in those workers.

If every volume restarts its line times at zero and the curves overlap when the files are replayed together in CANoe, save a copy with [converting log files](frame-convert.md): by default each volume gets its own file, all files share the date line of the first file, and loaded together they are laid out in their real order (see [Written times and the date line](frame-convert.md#convert-times)). Original-frame export in an analysis configuration does the same with `split: true`; see [Split-volume export and CANoe playback](can-exports.md#export-split).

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
## What workers and the main process do

Keep `process_count: 4` from the example above; no extra switch is needed:

- **Workers read the files.** Each worker reads one file, picks out only the channels and messages this run uses and decodes them to numbers; other messages are not decoded.
- **The main process does every calculation.** It joins the data of the files according to [the file ordering](#file-merge), evaluates expressions, accumulates integrals and statistics, advances rules and windows, and keeps the state that crosses files.

Plans that contain only session integrals are divided the same way. Workers used to calculate the integral areas inside each file for such plans; now that the reading side picks the messages and decodes them in batches, calculating in the main process is faster, so they no longer do. No configuration change is needed and the results are the same. This remains one continuous analysis; do not replace it with independent batch jobs whose results are added together. See the [appendix of the execution page](execution.md#integral-path-conditions) for how data is handed to the calculations and which plans are handled record by record.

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
| `merge_by_time` (default) | Sorts the frames of all files by recorded time; file times are not changed. | In the 0.2 s overlap the frames of the two files alternate: a cyclic message appears twice and its values jump between the two files, which looks like "flicker" in CANoe. | Parts that do not overlap; files recorded at the same time on different channels (see [Merging files recorded on separate channels](frame-convert.md#convert-channels)). This is what you get when `file_merge` is left out. |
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
- When an ASC or MF4 file has no date, or one source mixes formats, the file times cannot be compared: the files are read in the given order (as `strict_validation`; a step back in time still stops the run), with an English note.
- Pure BLF files whose header start and stop times do not overlap, and pure MF4 files whose first and last frames do not overlap, are read one after another; the result is the same as sorting by time, without the merge.
- Sorting by time is not possible in three cases: several sources in one analysis, inside an independent batch job, and `reader.decode_scope: all`. Leaving `file_merge` out then stops with an error that suggests `strict_validation` or `move_to_follow`; writing `merge_by_time` stops with an error too.

An explicit `merge_by_time` always sorts by time (also for one file); the result is the same as leaving it out, and the process and staging behavior is described below. The old values `concatenate` and `time_order` were renamed to `strict_validation` and `merge_by_time`, and `auto` was removed; an old name stops with an error that gives the new name. `validate` and `explain` do not read logs; when `file_merge` is left out, `explain` only states the rule.

Below, **reading in order** means `strict_validation`, `move_to_follow` and the cases where a left-out `file_merge` reads in order; **sorting by time** means the cases where `merge_by_time` actually merges by time.

Two files starting at zero are not evidence of synchronization. Configure a known offset explicitly using the [source time settings](inputs.md); otherwise establish the recording clock first. When every file carries a date, `time_type: absolute` joins them by their dates. With relative time, BLF and MF4 keep each file header's date and time, so the volumes join automatically and must not get an offset, which would shift them twice. For multi-file relative ASC with no per-file `offset` or `start`, the run reads each file up to its first timed line: when the volumes restart timing at their own date lines, each later volume gets a per-file offset of its date minus the first volume's date, the same as writing the `offset` suggested by the boundary error; when the line times continue from the measurement start (the first record is closer to the first volume's date), no offset is added, so nothing is shifted twice. Added offsets are listed per volume in the run manifest. Any per-file `offset` or `start` you write is used exactly as written. Files whose dates stop at whole seconds may overlap by less than one second at a boundary; sorting by time (the default) then makes the frames of the two files alternate there, and `move_to_follow` joins the files end to start instead. You can also give the exact start from the recording log with a [per-file start](inputs.md#file-start) (a first-frame time read from the file is not such evidence). See [ASC continuous files](text-inputs.md#asc-time). Per-message accumulation retains each message contribution. Ordinary signals merge equivalent updates for the same signal at the same timestamp: the normalized value, value type, validity, quality and captured enum code must agree. Only conflicting updates invoke `same_time_policy`: `error` reports a conflict and `last_by_sequence` uses the last update in source order. Matching raw bytes alone do not define equivalent signal updates.

[continuous-time-order.yaml](../examples/continuous-time-order.yaml) is an extended, complete example: two individually ordered but interleaved files produce the same 38 J and one activity crossing a file boundary. It explicitly selects `merge_by_time` and defines the event, memory limit, temporary-disk quota and every referenced signal.

To see which volume an interval comes from and where in that volume it is, turn on the [event report](results.md#event-report): it lists the file and the in-file time of the start and end of every event.

[Time in rule conditions](expressions.md#time-conditions) and volumes: `"FILE@SECONDS"` uses the seconds stored in the frames of the named volume, which restart at 0 in each volume; a date and time is converted with the last file whose recording started at or before it; the zero of `elapsed` is the earliest start among the files. With `move_to_follow` the moved times are used, the same conversion as the `--range` of file conversion. See [Time in rules](rules.md#rule-time-conditions) for an example.

## Process settings and interfaces

| Setting | Accepted values and effect |
|---|---|
| `execution.process_count` | Positive integer, default `1`. Rejects zero, negative numbers, fractional numbers, text, Boolean values and `null`. This is the analysis-wide worker limit, excluding the main process, capped by file count. There is no automatic CPU-based increase. |
| Ordinary CLI `--process-count` | Supported by `run`, `validate` and `explain`. Overrides the configuration for this invocation only. |
| `AnalysisRunner.run/validate/explain(..., process_count=...)` | Keyword-only. `None` uses the plan; a positive integer overrides this invocation without modifying the original plan. An invalid override raises `ValueError`. |

Parallel reading and time merging currently support one ASC, BLF or MF4 CAN source, including mixed files, with `reader.decode_scope: requested`. Multiple sources, CSV/memory sources and `all` decoding are rejected before execution; their existing default single-process concatenation remains available. An independent batch worker cannot start an inner file pool. Run a continuous analysis directly with ordinary `run`.

With a limit of `1` and files read in order, pure BLF, ASC, MF4, and mixed inputs are read and decoded in the current process without a file-reading worker. When files are sorted by time with a reader limit of one, a pure BLF or pure MF4 source is merged in the current process: every file is opened at once and records are merged by time in memory, without a file-reading worker or temporary merge files. Sources that include ASC still use one file worker. Sorting by time with a limit above one always uses file workers. When file workers read and the records are merged by time, most plans merge while reading: the part that later data can no longer precede is handed to the main process for calculation at once, and data not yet handed over stays in memory. When that data exceeds one eighth of the memory budget (`memory_budget_bytes`), the run waits until every file has been read and then merges, writing the part beyond one eighth to temporary merge files. Plans that must be handled record by record (with input tracing or integrity diagnostics, with a raw-frame export that uses [frame-by-frame export](can-exports.md#export-path), or with per-message calculations that need per-message contribution details or share a source with other calculations) wait until every file has been read and write all records to temporary merge files. `explain.source_execution` reports file count, ordering, reader-process limit and whether temporary merge files may be written. These are static facts, not measured worker counts or evidence that the log contents are ordered.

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

When files are read in order, idle workers read later files ahead and keep the data in memory; they pause when the total exceeds one eighth of the memory budget and continue when their file's turn comes. Sorting by time with file workers merges while reading for most plans. When the data not yet handed to the calculation exceeds one eighth of the memory budget, and for the record-by-record plans listed above, the merge happens after all reads succeed and records that do not fit the memory share are staged in this run's temporary directory. Staging counts against the cumulative `execution.spool_quota_bytes` allowance. Each merge input also requires bounded memory; insufficient resources cause failure.

Managed worker decoding space, transfer buffers, read-ahead and merge buffers, and main-process state share one `memory_budget_bytes` allowance. Each worker does not receive a separate copy of that budget. Python and third-party allocations can exceed the managed estimate. Choosing a less expensive path before reading does not waive resource limits: if the original path still does not fit, or a limit is exceeded during execution, the run reports an error. Input errors, worker crashes and cancellation also cannot masquerade as file EOF or publish a normal result missing later files. Closing reclaims this run's workers and merge staging while preserving inputs and published results.

More processes do not guarantee a faster analysis. Workers take over reading and decoding, while merging and calculating stay in the main process; when reading is not the larger part, more workers help little, and a merge that has to stage records adds disk I/O. Compare complete 1/2/4/8-process runs with identical inputs, calculations, outputs and ordering. Independent-batch timing is not a substitute for a continuous-session measurement.

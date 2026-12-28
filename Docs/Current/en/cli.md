# Command-line reference

<a id="命令行参考"></a>

Use terminal commands to load and check a configuration, run an analysis, and publish results. Put the analysis definitions in the configuration file; put options such as an output directory or backend override after the appropriate command.

Fast single-session commands `fast validate`, `fast explain` and `fast run` accept `--process-count` to override analysis `execution.process_count`. `fast batch --process-count` overrides its batch-root count. One fast session can contain multiple ASC/BLF volumes and publishes one summary. Workers read, decode and evaluate current-message contributions; the main process accumulates in order. See [fast configuration](fast-energy.md).

<a id="按基础并行配置运行"></a>
## Run the basic parallel configuration

Open a terminal in the manual's [examples directory](installation.md#find-examples). These steps inherit the continuous-volume example's explicit `execution.process_count: 4`:

```text
python -m chronaxis validate continuous-parallel.yaml
python -m chronaxis explain continuous-parallel.yaml --format json
python -m chronaxis run continuous-parallel.yaml --output result-continuous
```

`validate` checks configuration, `explain` describes execution, and `run` reads and analyzes the logs. With two files, `source_execution[].file_count` and `read_process_limit` are both 2; four is only the limit. Use `manifest` in the completion summary to locate this run's actual output files. The integral is 38 J; see the [worked result](example-results.md#continuous-parallel-yaml).

Ordinary `explain` reports `read_process_limit` as a bound derived from configuration and source type, not the number of workers already started. For one ASC and configured limit 4, reading takes place in the current process and `read_process_limit` is 0; two files joined in order with that limit yield 2. When `file_merge` is left out, `explain` assumes files are joined in order; when the run actually sorts them by time, the run is authoritative. With a configured limit of 1, sorting by time (`merge_by_time`) merges a pure BLF source in the current process and reports `read_process_limit` 0; sources that include ASC, or plans that only compute session integrals and whose integration `auto` hands to file workers, still report 1. Fast `worker_process_limit` follows its own scheduling rules and is 0 for inline execution. These are plan facts; actual PIDs can only be established during execution.

Append `--process-count 2` for a temporary override without editing the configuration. A single CSV, memory or multi-source plan uses `process_count: 1`. Independent tasks use the batch-root count; see [execution settings](execution.md).

<a id="全部命令"></a>
## Commands

| Command | Arguments and options | Purpose |
|---|---|---|
| `python -m chronaxis config init/convert/resolve/origins` | See [Configuration tools](configuration-tools.md) and [Shared definitions](imports.md). | Generate templates, convert formats, expand configurations, or inspect declared origins. |
| `python -m chronaxis validate PLAN` | Optional `--backend auto/reference/numpy`, `--process-count INTEGER`, `--output DIR`, `--format text/json`. | Check the plan; readable text is the default, JSON is available for tools. With `--output` an [HTML report](html-report.md) is written as well. |
| `python -m chronaxis explain PLAN` | Same options as `validate`. | List required signals, resource limits, input-check scope, and calculation implementation. |
| `python -m chronaxis run PLAN` | Required `--output`; optional `--work-dir`, `--backend`, `--process-count`, `--event-report`, `--no-report`, `--format text/json`. | Analyze, publish, close, then print a completion summary (text by default, JSON for programs). An [HTML report](html-report.md) is written by default. |
| `python -m chronaxis batch run BATCH` | Required `--output`; optional `--process-count`, `--no-report`, `--format text/json`. | Run independent plans and write a per-job report; by default also an [HTML report](html-report.md) of the batch and of each job; see [Batch execution](batch.md). |
| `python -m chronaxis fast validate PLAN` | Plan path | Check the supported same-frame calculation and DBC bindings; prints JSON. |
| `python -m chronaxis fast explain PLAN` | Plan path | Show the input file, calculation definitions and failure policy as JSON. |
| `python -m chronaxis fast run PLAN` | Required `--output`; optional `--process-count`, `--format text/json` | Compute one session from its ASC/BLF volumes and publish a summary. |
| `python -m chronaxis fast batch BATCH` | Required `--output`; optional `--total`, `--process-count` and `--format text/json` | Compute independent files. `--total` requests totals for comparable template calculations; see [fast batch](fast-energy.md). |
| `python -m chronaxis guide` | Optional `--language zh/en`, `--output new.zip` | Print the existing README path; save a bilingual ZIP only if output is requested. |
| `python -m chronaxis manual` | Optional `--language zh/en` | Print the bundled Markdown user manual home page path; writes no files. |
| `python -m chronaxis can convert INPUT... --name NAME --output DIR` | Optional `--format asc/blf/csv/mf4`, `--merge`, `--file-merge`, `--range name=start~end`, `--id`, `--exclude-id`, `--channel`, `--channel-map`, `--time-shift` (the last six repeatable), `--process-count`, `--no-report`, `--json`; or a single conversion configuration file | Convert ASC, BLF, MF4 or raw CAN CSV into ASC, BLF, MF4 or frame CSV, optionally cutting time ranges, keeping only some frames, or merging files recorded on separate channels; a conversion configuration can also edit frames by signal (fixed values, tables of points, table files, waves) and correct counters and checksums (only editing needs a DBC); no analysis. See [Converting log files](frame-convert.md). |
| `python -m chronaxis can decode CONFIG --output DIR` | Optional `--process-count`, `--no-report`, `--json`; takes exactly one decode configuration file | Decode frames with a DBC or by bytes and bits and write all signals into one CSV (a pair of seconds and value columns per signal, plus a signal list) or one [MF4](mdf-files.md#mdf-decode), and a record; no analysis, frames are not changed. See [Exporting decoded CAN frames to CSV](frame-decode.md). |
| `python -m chronaxis can compare A B` | Optional `--output`, `--differences-csv`, `--time-tolerance`, `--time-window`, `--ignore time/channel/direction` (repeatable), `--id`, `--exclude-id`, `--channel`, `--range`, `--file-merge`, `--channel-map`, `--time-shift`, `--process-count`, `--no-report`, `--json`; or one comparison configuration file only | Compare two ASC, BLF or MF4 log files (or two groups) frame by frame and list the frames only in A, only in B, with different content or at a different time, with their positions; without `--output` nothing is written; exit code 0 when the two sides are the same and 3 when they differ; see [Comparing two CAN log files frame by frame](frame-compare.md) |
| `python -m chronaxis inspect INPUT...` | Optional `--dbc` (repeatable), `--output DIR`, `--format text/json`; for CSV also `--encoding`, `--delimiter` | Read-only overview of ASC, BLF or MF4 frames, [measured signals in MDF](mdf-files.md#mdf-inspect) or decoded CSV: recorded start and end date and time, counts per frame type and per channel, which messages exist, DBC signal units and value ranges; for several volumes of frames also the overlap or gap between neighbours. Writes no files without `--output`; with it an [HTML report](html-report.md) is written. See [Inspect input files](#查看输入概览). |

Replace `PLAN` and `BATCH` with paths. An installed package also provides the `chronaxis` command. Success returns `0` and cancellation returns `130`. Failure codes `1` and `2` depend on the command and stage, as explained in [Exit codes and failure stages](#退出码与错误位置); “file error” alone does not determine the code. Use `python -m chronaxis --help` and each subcommand's `--help`. The full implementation is in the [CLI reference](../reference/chronaxis.cli.md) (Chinese implementation reference).

Ordinary run, validate and explain accept `--process-count` to override file-reading/decoding workers. The same option for batch run limits independent analysis workers. See [continuous multiprocessing](continuous-files.md).

For fast run, execution.process_count controls session workers; fast batch uses the batch-root count. Both accept --process-count overrides, as do fast validate/explain. `--total` is a flag, omitted by default; the report explains any unavailable total. For `guide`, `--language` defaults to `zh`; `en` selects the English README, and an optional ZIP contains both languages.

| Argument or option | Type | Required for | Default when omitted | Accepted values and effect |
|---|---|---|---|---|
| `PLAN` | File path | `validate`, `explain`, `run` | None | Analysis YAML/JSON path; quote paths containing spaces. |
| `BATCH` | File path | `batch run` | None | [Batch YAML/JSON](batch.md), not one child `analysis.json`. |
| `--format` | String | Optional for `validate`/`explain` | `text` | `text` prints readable diagnostics; `json` returns a report object. It does not change result table formats. |
| `--format` | String | Optional for `config resolve` | Terminal: `yaml`; file: suffix | Expanded configuration as `yaml`/`json`; an explicit value must match the output suffix. |
| `--format` | String | Optional for `config origins` | `text` | `text` lists origins; `json` gives a field-origin report, not analysis results. |
| `--format` | String | Optional for `inspect` | `text` | `text` prints a readable overview; `json` returns the same content for programs. |
| `--format` | String | Optional for `run`, `batch run`, `fast run`, `fast batch` | `text` | `text` prints a completion summary for people, one item per line; `json` prints one JSON line for programs; fields in [Completion summaries](#运行结束摘要). |
| `--format` | String | Optional for `can convert` | `asc` for all-ASC input, `blf` for all-BLF input, `mf4` for all-MF4 input | Output format `asc`, `blf`, `mf4` or `csv`; required when formats are mixed. |
| `INPUT...` | One or more files, folders or wildcards | `inspect` | None | ASC, BLF, MDF (`.mf4`/`.mdf`/`.dat`) or decoded signal CSV (`.csv`/`.txt`), which may be mixed. A folder contributes its ASC, BLF, `.mf4` and `.mdf` files; a wildcard takes the extension written, such as `run*.asc` or `signals*.csv`; files expanded from one item are in natural order (file2 before file10). Write options after all inputs. |
| `--dbc` | Text, repeatable | Optional; `inspect` only | No decoding; frame statistics only | A plain DBC path decodes all channels; `CHANNEL=PATH` (e.g. `1=data/power.dbc`) decodes only that channel, counting from 1. Each channel may be given once. |
| `--encoding` | String | Optional; `inspect` CSV only | `utf-8-sig` | CSV encoding, as for the reader `encoding` in an analysis plan. |
| `--delimiter` | String | Optional; `inspect` CSV only | Comma | CSV field separator. |
| `--backend` | String | Optional | Plan's `backend` | `auto` selects from the whole plan; `reference` and `numpy` fix the numerical implementation. This option overrides the plan. Applies to `validate`, `explain`, and `run`. |
|--output|Directory path|Required for run, batch run, fast run/batch, can convert, can decode; optional for can compare, inspect, validate and explain|—|Reusable result directory; each run creates distinct timestamped files. `can convert` writes the converted files directly here, named by `--name`, without overwriting existing files. `can decode` writes the value table, signal list and record; files of the same name already there are an error. `can compare` writes the comparison report only when it is given and otherwise prints the result only. `inspect`, `validate` and `explain` write an [HTML report](html-report.md) here only when it is given and otherwise only print.|
|INPUT...|Files, folders or wildcards|can convert|None|ASC, BLF and MF4 files (may be mixed), or one conversion configuration file (`.yaml`, `.yml`, `.json`).|
|--name|String|can convert (without a configuration file)|None|Output file name without extension; `{source}` becomes the source file name, `{range}` the range name and `{piece}` the number of the piece; see [Output file names](frame-convert.md#convert-name).|
|--merge|Switch without value|Optional, can convert only|One file per source file|Combine everything into one file; see [One file per source or a single file](frame-convert.md#convert-merge).|
|--file-merge|String|Optional, can convert only|`merge_by_time`|How the source files are joined in time: `merge_by_time` sorts by recorded time, `strict_validation` reads in order and stops when time goes back, `move_to_follow` moves each later file after the previous one; see [Joining files in time](frame-convert.md#convert-file-merge). Unrelated to `--merge`.|
|--range|Text, repeatable|Optional, can convert only|Convert all frames|Cut one range as `name=start~end` (`name=` may be omitted for a single range); the start is included and the end is not, judged by the exact times recorded in the file; time forms and 12/24-hour clocks in [Cutting time ranges](frame-convert.md#convert-range).|
|--id|Text, repeatable|Optional, can convert only|No selection by ID|Write only these message IDs: `0x1E5` (hexadecimal), `485` (decimal) or a range `0x100-0x1FF` (both ends included); rules in [Filtering by message ID and channel](frame-convert.md#convert-filter).|
|--exclude-id|Text, repeatable|Optional, can convert only|No ID excluded|Do not write these message IDs, written like `--id`; applied after `--id`.|
|--channel|Integer, repeatable|Optional, can convert only|No selection by channel|Write only frames of these channels, counted from 1; with `--channel-map`, the channels after mapping.|
|--channel-map|Text, repeatable|Optional, can convert only|No mapping|Put the frames of one file on another channel: `FILE=CHANNEL` maps the whole file (it may have only one channel), `FILE:OLD=NEW` maps one channel; FILE is a file name, path or wildcard; new channels are 1 to 255. See [Merging files recorded on separate channels](frame-convert.md#convert-channels).|
|--time-shift|Text, repeatable|Optional, can convert only|No shift|Move all frame times of one file: `FILE=TIME`, the time with a unit, for example `B.blf=-0.35s`; the written times move too.|
|--piece-duration|Duration with a unit|Optional, can convert only|No pieces|Cut the output into pieces by duration, for example `600s`; use this or `--piece-frames`, and put `{piece}` in the name; see [Cutting a large file into pieces](frame-convert.md#convert-pieces).|
|--piece-frames|Positive whole number|Optional, can convert only|No pieces|Cut the output into pieces by frame count, for example `1000000`.|
|--json|Switch without value|Optional, can convert, can compare and can decode|Print a text summary|Print one JSON line for programs instead; for can convert and can decode its `details` is the full content of the conversion or decode record, can compare also gives `identical` and `counts`.|
|CONFIG|File path|can decode|None|One decode configuration file (`.yaml`, `.yml`, `.json`) with `decoded_csv` under `outputs`; options of the conversion command such as `--range` and `--id` cannot be written on the command line and go into the configuration.|
|A, B|Files, folders or wildcards|can compare|None|One for each side; several files on one side are joined by `--file-merge`; B is left out when only a comparison configuration file is given. See [Comparing two CAN log files frame by frame](frame-compare.md).|
|--time-tolerance, --time-window|Duration with a unit|Optional, can compare only|`1us`, `1s`|Frames at most the tolerance apart are at the same time; frames with the same content further apart but within the window are a time difference; see [What counts as the same frame](frame-compare.md#compare-rules).|
|--ignore|`time`, `channel` or `direction`, repeatable|Optional, can compare only|Everything is compared|Do not compare times (only the content, lined up per message), channel numbers or directions.|
|--differences-csv|Switch without value|Optional, can compare only|Not written|Also write all differences to `differences_<suffix>.csv`; needs `--output`.|
| `--no-report` | Switch, no value | Optional; `run`, `batch run`, `can convert`, `can decode`, `can compare` | The HTML report is written | Do not write the [HTML report](html-report.md) for this run; every other output stays the same. With `batch run` neither the batch report nor the job reports are written. |
| `--work-dir` | Directory path | Optional; ordinary `run` only | Create a dedicated work directory | Holds intermediate data and staged results. An explicit path must not already exist. |
| `--event-report` | Switch, no value | Optional; ordinary `run` only | No event report | Also write an event report text file for this run (counts, start and end times, durations, input files), the same as `outputs.event_report: true` in the configuration; the configuration file is not changed. See [Event report](results.md#event-report). |
| `--process-count` | Integer | Optional; run/validate/explain/batch run and fast equivalents | Ordinary analysis: execution.process_count; batch: root process_count; both default 1 | Positive integer. Ordinary analysis limits read/decode workers; fast session workers also evaluate contributions. Both exclude the main process. Batch limits independent analysis workers, excluding their existing CAN subprocesses. |
| `-h` / `--help` | Flag without a value | Optional | Execute the command | Display help for that level and exit without analysis, e.g. `python -m chronaxis run --help`. |

For `config init`, `convert`, and `resolve` options and file-protection rules, see [Configuration tools](configuration-tools.md). For direct reading and optional guide export, see [AI guide](ai-guide.md).

`can convert` and `can decode` take configurations written the same way; only `outputs` differs. A configuration with `can_frames` (frame files, optionally with edits by signal in `edits`) is a conversion configuration and runs with `can convert`; one with `decoded_csv` (decoded values) is a decode configuration and runs with `can decode`. A configuration writes only one of them, and using the wrong command is an error that says which command to use. To see the values after an edit, first write the file with `can convert`, then run `can decode` on it.

<a id="退出码与错误位置"></a>
## Exit codes and failure stages

The exit code tells you whether a command succeeded; diagnostics and batch reports explain why it failed. The same file problem may return different codes through different commands. Account for the command when writing a shell script.

| Command | Common failures returning `2` | Common failures returning `1` |
|---|---|---|
| Ordinary `validate`, `explain`, `run` | Invalid arguments or configuration, an empty source directory, or a glob with no matches | Unreadable configuration or DBC; for `run`, log reading, analysis, publication or close failures |
| Ordinary `batch run` | Invalid batch configuration or arguments; configuration errors while expanding `template`/`inputs` or constructing child plans during loading | Unreadable batch or template configuration files; a `jobs` child configuration rejected after its task starts, or another failure in a started task; output, batch-report or cleanup failures |
| `fast validate`, `fast explain`, `fast run` | Configuration, DBC or input-list preparation failures, including file errors at those stages | For `fast run` only: log reading, calculation or result publication failures after preparation |
| `fast batch` | Batch preflight or output-directory setup failures; a final batch-report write failure without a recoverable report attached to the exception | A failed task report, or an execution failure that already carries the current batch report |
| `can convert`, `can compare` | A wrong option or configuration; one side has dates and the other does not while times are compared | A file cannot be read or written, or its content is not supported; can compare returns 3 (not a failure) when it finds differences |
| All commands (Windows) | An argument contains a quotation mark (this happens when a quoted path ends with `\`); see [Writing paths](configuration-language.md#windows-paths) | — |

Examples:

- A missing configuration returns `1` from ordinary `validate` and `2` from `fast validate`. A missing DBC follows the same distinction.
- An explicitly configured but missing `missing.asc` is not read by static `validate`/`explain`, so those commands may return `0`. The actual `run` reads it and returns `1`. Static success does not prove that the log can be read.
- An ordinary batch using **`jobs`** loads each referenced analysis configuration after its worker starts. If a child configuration references an empty directory or an unmatched glob, that task is marked failed, the batch returns `1`, and a batch task report is available.
- An ordinary batch using **`template`/`inputs`** expands the template and constructs each child plan while loading the batch configuration. For example, a valid template may have two CSV sources, `primary` and `auxiliary`. With `source: primary`, only `primary` is replaced by `inputs`. If the retained `auxiliary` source references an empty directory or an unmatched glob, loading returns `2`: no task has started and no task report exists. This is not limited to expansion errors in batch `inputs` itself. See [`load_batch_plan`](public-api/load_batch_plan.md) for the loading contract.
- **`fast batch`** checks its supported CAN child configurations before dispatch. Preparation errors such as empty directories or unmatched globs return `2`, without starting tasks or producing task reports. It does not support the two-CSV template above.
- If the output path is an existing ordinary file, ordinary `run`, ordinary `batch run`, and `fast run` return `1`; `fast batch` returns `2`. A file error while writing the final fast batch report can also return `2` after child tasks have succeeded. Their completed outputs remain available.

On a nonzero exit, retain stderr and inspect any task reports already written. A nonzero exit does not mean that all published results were rolled back. Failed or cancelled batches must not count unfinished tasks as successes.

## See several configuration errors at once

Run `chronaxis validate plan.yaml --format json`. When fields can be parsed, it lists independently detectable errors together, such as invalid backend, batch_rows and table format. Each diagnostic retains available source, path, line, column, code, message and hint. JSON uses an errors array even for one error; the former singular error field is no longer returned. Text mode numbers the errors.

Repair malformed YAML/JSON syntax first. An invalid source or signal can prevent dependent checks; blocked_checks explains those checks instead of inventing values. Run validation again after repairs. A configuration error prevents run from starting analysis. Static checks may read DBC metadata when configuration defaults require it, but do not read business message contents.

The run summary gives the actual manifest path; batch run gives the actual report path. Output filenames receive a timestamp suffix; see [result publication](results.md#result-publication). Both summaries also list this run's files; with `--format json` they also give the first 20 rows of each result table; see [Completion summaries](#运行结束摘要).

<a id="查看输入概览"></a>
## Inspect input files

Before writing an analysis plan, you can see which messages a log contains, where its time starts and ends, which units the DBC signals use and roughly what values they take, without reading the log line by line or writing a script. In the [manual's examples directory](installation.md#find-examples), run:

```text
python -m chronaxis inspect data/message-direction.asc --dbc data/message-direction.dbc
```

Terminal output (`<examples>` stands for the absolute path of the examples directory):

```text
File: <examples>\data\message-direction.asc
  ASC, 4 records: data frames 4, CAN FD 0, remote 0, error 0; extended 0
  Recorded time: 2024-01-01 00:00:00.000 ~ 00:00:03.000
  Date reference: 2024-01-01 00:00:00 (ASC date line)
  Channels: channel 1: 4 frames
  Analysis time (relative): 0 ~ 3 s; write domain and offset in the config with this time
  - channel 1 0x100 Power: 4 frames, 0 ~ 3 s, period 1000.0 ~ 1000.0 ms, DLC [3]
      Power: W, scale/offset 1/0, range 0 ~ 4000
      Direction: 1, scale/offset 1/0, range -1 ~ 1
```

The lines read: file; ASC with 4 records: 4 data frames, 0 CAN FD frames, 0 remote frames, 0 error frames, of which 0 extended; recorded time 2024-01-01 00:00:00.000 to 00:00:03.000; date reference 2024-01-01 00:00:00 (ASC date line); per channel: channel 1 with 4 frames; analysis time (relative) 0 to 3 s, the coordinate for `domain` and `offset` in a plan; channel 1, ID 0x100, DBC message `Power`: 4 frames from 0 to 3 s, interval 1000 to 1000 ms, DLC 3; each signal with its unit, factor/offset and decoded range.

- **Frame counts**: data frames (classic CAN), CAN FD frames, remote frames and error frames add up to the record count; extended frames describe the ID form, independent of the frame type, and are counted separately.
- **Recorded time** is the time written for the first and last record: with a date, a date and time (the end shows only the clock time on the same day; decimals down to microseconds); without a date, the seconds at the start of each line (ASC), from the file header (BLF) or from the start of the recording (MF4). The `--range` of [log file conversion](frame-convert.md#convert-range) is written in this time.
- **Date reference** is the ASC date line, or the start time in the BLF or MF4 header. These are often only whole seconds, so a volume's date reference can lie slightly before the end of the previous volume; see [volumes](#查看分卷交界) below. Files without a date have no such line.
- **Channels** lists frame counts by channel; error frames count on their channel.
- **Analysis time** uses the default relative coordinate, the same one used by `dataset.domain` and other time settings in a plan. Under relative time a BLF keeps its file timestamps, usually seconds since 1970 (for example 1700000000); write `domain` and `offset` in that coordinate. MF4 also counts from 1970, from midnight local time in the time zone shown after the date reference.
- **period** is the smallest and largest gap between consecutive frames of the same message. A maximum much larger than the minimum means frames are missing.
- **scale/offset** is the DBC factor/offset; **range** is the minimum and maximum after DBC decoding, with the factor already applied. Do not apply it again in the plan.
- A DBC signal with an empty unit is shown as `no unit`. Declare its unit yourself when you bind it; see [unit conversion](signals.md#signal-conversion). fast accepts only signals whose units can be verified.
- Messages present in the log but not in the DBC are marked `(not in the DBC)`; DBC messages absent from this file are listed at the end under `messages not in this file`. Frames whose payload length does not match the DBC are counted in `decode failed for N frames`. Without `--dbc`, only frame statistics are listed.
- For decoded CSV the overview gives the row count, non-empty count per column, and the minimum and maximum of numeric columns. It does not decide which column is time. A raw-frame CSV receives the same column statistics; its frames are not parsed.

<a id="查看分卷交界"></a>
### Volumes: overlap or gap between neighbouring files

With two or more ASC, BLF or MF4 frame files (folders and wildcards allowed), a final section `Volumes` follows: in the given order, each volume's recorded start and end, whether it overlaps the previous volume or how many seconds lie between them, how `chronaxis run` and `chronaxis can convert` join them when `file_merge` is left out, and how far each volume would move with `file_merge: move_to_follow`. It uses the same decision as the start of a run, reading only the starts and ends of the files. These newer lines are in English. In the examples folder run:

```text
python -m chronaxis inspect "fast/data/run*.asc"
```

After the two file overviews comes:

```text
Volumes: 2 ASC/BLF files, in the given order
  1  run2.asc
     2024-01-01 00:00:00.000 ~ 00:00:00.000
  2  run10.asc (right after the previous volume)
     2024-01-01 00:00:00.000 ~ 00:00:00.000
  Without file_merge, chronaxis run and can convert use merge_by_time (frames sorted by recorded time).
  With file_merge: move_to_follow the files would be moved by:
  2  run10.asc  +0.000001 s
```

That is: 2 ASC/BLF files in the given order; run10.asc follows the previous volume directly. The date lines of these two sample files are both the whole second `00:00:00.000` and all their frames are at second 0, so `move_to_follow` would only move run10.asc 1 microsecond later, right after the last frame of run2.asc.

Below is an excerpt from a real recording (ten BLF volumes, not shipped with the manual). CANoe writes the header start time in whole seconds only, so each volume starts 0.15–0.21 s before the previous one ends (overlap), and 0.789 s lie between volumes 6 and 7 (gap):

```text
Volumes: 10 ASC/BLF files, in the given order
   1  can_20260703155853_CS.blf
      2026-07-03 03:59:06.000 ~ 04:02:22.152401
   2  can_20260703155853_CS_2.blf (overlaps the previous volume by 0.152 s)
      2026-07-03 04:02:22.000 ~ 04:05:38.154675
   ...
   7  can_20260703155853_CS_7.blf (gap after the previous volume: 0.789 s)
      2026-07-03 04:18:43.000 ~ 04:21:59.165851
   ...
  Without file_merge, chronaxis run and can convert use merge_by_time (frames sorted by recorded time).
  With file_merge: move_to_follow the files would be moved by:
   2  can_20260703155853_CS_2.blf  +0.152403 s
   3  can_20260703155853_CS_3.blf  +0.307079 s
   ...
  10  can_20260703155853_CS_10.blf  +0.591903 s
```

When either volume has no date or no frames, the line says `cannot be compared with the previous volume`. When two neighboring volumes overlap by more than 1 second, a warning follows (usually a wrong file order or files from different recordings); a run still sorts them by time.

When two files overlap by more than half of the shorter one, inspect treats them as **recorded at the same time** (for example two loggers each recording one bus) instead of as volumes: no overlap warning and no `move_to_follow` shifts (moving them would put frames that happened together at different times); instead it lists the channels of each file, the IDs on both, and how to remap when they share a channel. See the example in [Merging files recorded on separate channels](frame-convert.md#convert-channels).

`--format json` returns the same content. Each item of the top-level `files` array is one file. Items for measured signals in MDF have `path`, `format` (`mdf`), `version`, `date`, `time_zone`, `recorded` and `groups`; each group has `group` (its number), `name`, `records`, `first_s`, `last_s`, `interval_ms` (the usual sampling interval) and `channels`, and each channel has `name`, `unit`, `type`, `choices` (whether it has a table of state texts), `note` and `problem` (why it cannot be used, null when it can). ASC, BLF and MF4 frame items have `path`, `format`, `date`, `first_s`, `last_s`, `recorded` (`start` and `end` as text, `dated` whether the file has a date), `records`, `data_frames`, `fd_frames`, `remote_frames`, `error_frames`, `extended_frames`, `channels` (items `channel`, `frames`) and `messages`. Each message has `channel`, `frame_id`, `extended`, `fd`, `count`, `first_s`, `last_s`, `min_interval_ms`, `max_interval_ms` and `dlc`; with a DBC it also has `dbc_message`, `signals` (`name`, `unit`, `unit_missing`, `scale`, `offset`, `choices`, `decoded`, `min`, `max`) and `decode_errors`, and the file-level `dbc` lists `messages_not_in_file`. CSV items have `columns` (`name`, `non_empty`, `numeric`, `min`, `max`, `first`) and `rows`. A file that cannot be read has only `path` and `error`. With two or more ASC/BLF files there is also a top-level `volumes`: `files` with `path` and `after_previous_s` (this volume's first record minus the previous volume's last, in seconds; negative means overlap, null when not comparable), `move_to_follow_s` (this volume's shift under `move_to_follow`, `"0"` for the first, null when it cannot be worked out or files were recorded at the same time), `file_merge` the value used when `file_merge` is left out (usually `merge_by_time`, `strict_validation` when the times cannot be compared, null when it would fail), `notes` the notes and warnings, `error` the error a run would report, `move_to_follow` with `notes`, `error` and `skipped` (true when files were recorded at the same time and no shifts are given), and `same_time` the pairs of files recorded at the same time, each with `files` (two names), `overlap_s`, `channels` (the channels of each), `shared_channels`, `shared_ids` and `free_channel` (the suggested new channel, null when no channel is shared).

`inspect` is read-only and writes no files. Each call reads the given files completely, so a large file takes about as long as one read (about 4.5 minutes for ten BLF files of about one million frames each). If one file fails, or a folder or wildcard yields no file, the other files are still reported and the exit code is 1.

<a id="运行结束摘要"></a>
<a id="run-summary"></a>
## Completion summaries

After a successful `run`, the terminal prints text by default, one item per line. In the examples folder, `python -m chronaxis run conditional-energy.yaml --output result-conditional-energy` prints (`<result-folder>` stands for the absolute path of the result folder):

```text
status         completed
output folder  <result-folder>
manifest       <result-folder>\run_manifest_20261216_173358_548655.json
html report    <result-folder>\run_report_20261216_173358_548655.html
tables         events 1 row
result files   <result-folder>\event_results_20261216_173358_548655.csv
outcome        eligible: events found (1)
note           file_merge is not set and some ASC files have no date, so their times cannot be compared: the files are read in the given order (strict_validation). Write file_merge to choose another way.
               The DBC value tables of these signals mark no invalid codes, so no value is treated as invalid: state, current, voltage. If the data specification has other invalid codes, write invalid_raw_codes or valid_range.
preview        first rows of each table: add --format json, or open the result files
```

The outcome says one qualifying event was found for rule `eligible`; the first note says the files are read in the given order because a file has no date, and the second that these signals have no invalid codes marked in the DBC value tables.

| Line | Content |
|---|---|
| `status` | `completed` means analysis, publication and closing all finished |
| `output folder`, `manifest` | the result folder and this run's manifest |
| `html report` | the [HTML report](html-report.md) of this run, to open in a browser; absent with `--no-report` or when the configuration turns it off |
| `tables` | row counts of the result tables |
| `result files` | the result files published by this run, one per line |
| `exports` | only with frame or signal exports: one line per export (type, scope, segment number, analysis-time start and end), then its files one per line; beyond 20 exports, a note points to the export index file |
| `edits` | only when the frame export has [edits by signal](frame-edit.md): one line describing each edit and one line of counts; when values change over time also the range of the values written and the largest rounding error; then a line saying whether counters and checksums were corrected. Each item is explained in [The counts in the summary](frame-edit.md#edit-counts) |
| `protection` | only when counters and checksums are corrected: one line per message, then two lines with the counts of the correction and the check of the original file; see [Correcting counters and checksums after editing](frame-edit.md#edit-fix) |
| `WARNING` | only when more than half of the checksums of a message in the original file do not match the given algorithm: the algorithm, the bytes or the signals may be wrong |
| `outcome` | the outcome of each rule and calculation |
| `note` | notes on file joining, DBC invalid codes, value-table texts and so on, copied as written. When a rule condition has [time](expressions.md#time-conditions), one line per time comparison gives the analysis time it was converted to, for example `from_13: time >= 2026-07-03 15:59:13 -> 7 s on the analysis time axis`; the complete example is in [Time in rules](rules.md#rule-time-conditions) |
| `preview` | a reminder that the first table rows need `--format json`, or open the result files |

With `--format json` the command prints one JSON line for programs instead. Besides the existing `status`, `manifest`, `row_counts` and other fields, it lists this run's files and results directly, so you need not search the directory or open the result tables:

| Field | Content |
|---|---|
| `files` | Absolute paths of all files published by this run; the completion manifest comes last. |
| `exports` | Present only when frames or signals are exported. Each item of `items` gives the export `type`, `scope`, `segment_id`, `interval_s` and the absolute paths of that export's `files`; `more` is true when there are more than 20 items, the rest being listed in the export index file. |
| `preview` | The first 20 rows of each result table actually kept by this plan: `events`, `segments`, `sequences`, `calculations`, `aggregations`, `selections`. Each table has `rows` and `more`; `more` is true when the table has more than 20 rows, and the full content is in the result table listed in `files`. |
| `preview_error` | Present only if reading the preview failed. The results were already published completely; open the result tables from `files`. The exit code remains 0. |
| `frame_edits`, `frame_protection` | Present only when the frame export has edits by signal or correction: one item per edit and per message, the same as `run.frame_edits` and `run.frame_protection` in the run manifest. |
| `time_condition_messages` | Present only when a rule condition has time: one item per time comparison with the analysis time it was converted to, and a last item saying that the conditions are checked again at these moments; the same lines as in the `note` of the text summary. |

For the [conditional energy](conditional-energy.md) example with `--format json`, `preview` is:

```json
{"events": {"rows": [{"rule_id": "eligible",
                      "event_id": "f85d837a996d08c1902ecf5bff9fcb9f8d4a39dbaf1de44fd06d555b5fdf0953",
                      "start_s": "61", "confirmed_s": "121.000000001", "end_s": "122",
                      "status": "closed", "trigger": "condition_duration"}], "more": false},
 "calculations": {"rows": [{"calculation_id": "energy_kwh", "operation": "integral", "scope": "event",
                            "parent_id": "f85d837a996d08c1902ecf5bff9fcb9f8d4a39dbaf1de44fd06d555b5fdf0953",
                            "value": 0.06777777777777777, "unit": "kWh",
                            "status": "complete", "reason": "ok"}], "more": false}}
```

Fields ending in `_s` are seconds in the same time coordinate as the result tables, written as text to stay exact. A calculation row's `parent_id` equals the `event_id` of its event or the `segment_id` of its segment, and is null for session-level calculations. `status` uses the same words as the status columns of readable result tables (such as complete); `reason` is a machine value (such as ok) that readable tables write out as a sentence in the note column; see [Results](results.md).

Completion summaries of the other commands (text by default, one JSON line with `--format json`):

**fast run** lists the result values directly. In the examples' `fast` folder, `python -m chronaxis fast run analysis.yaml --output result-asc` prints:

```text
status         completed
manifest       <result-folder>\run_manifest_20261216_173359_944656.json
result files   <result-folder>\results_20261216_173359_944656.csv
results        energy  800.0 J
```

Each `results` line is a calculation name, value and unit; a status other than complete follows in parentheses with its reason. The JSON also returns `files` (result table and manifest) and `results`; each item of `results` is one calculation's `name`, `value`, `unit`, `status` and `reason`, the same values as in the result table, for example `[{"name": "energy", "value": 800.0, "unit": "J", "status": "complete", "reason": null}]`.

**fast batch** lists each job's status, input file, results and manifest, plus `totals` with `--total`. `python -m chronaxis fast batch batch.yaml --output result-batch --total` prints:

```text
status         completed
report         <result-folder>\batch_report_20261216_173401_374613.json
jobs           2 shown
totals         energy  1200.0 J
  job_1  completed
    input      <examples>\fast\data\run2.asc
    results    energy  800.0 J
    manifest   <result-folder>\job_1_20261216_173401_374613\output\run_manifest_20261216_173402_158840.json
  job_2  completed
    ...
```

The JSON also returns `jobs` and `jobs_more`. `jobs` lists the first 20 jobs in report order with `job_id`, `status`, `plan_path`, `input_identity` (the input file of a template job), `manifest_path` and `error_message`; completed jobs also carry that file's `results`. With `--total`, `totals` is added. A failed job shows an `error` line in the text.

**batch run** lists the number of jobs per status and each job (status, plan, manifest or error), without per-job values; read those through each job's manifest. The JSON also returns `jobs` and `jobs_more` with the same fields.

The summaries read only results already computed by this run and this run's export index. They do not read the inputs again and write no extra files.

## AI guide

`chronaxis guide` prints the absolute Chinese README path; `chronaxis guide --language en` selects English. Neither writes files. Optional `--output new-file.zip` saves a complete bilingual copy; its parent must exist and the target must be new. See [AI guide](ai-guide.md).

`chronaxis manual` prints the absolute path of the bundled Markdown user manual's Chinese home page, `index.md`; `chronaxis manual --language en` selects the English home page. Neither writes files. The manual contains the Chinese and English chapters, public API pages and all examples; links to the internal module reference point to the same version's files on GitHub. A source or editable installation returns the home page under the repository's `Docs/Current`. If the installed manual is missing, the command reports a file operation failure with exit code 1.

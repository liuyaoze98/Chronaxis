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

Ordinary `explain` reports `read_process_limit` as a bound derived from configuration and source type, not the number of workers already started. For one ASC and configured limit 4, reading takes place in the current process and `read_process_limit` is 0; two files joined in order with that limit yield 2. With the default `file_merge: auto`, `explain` assumes files are joined in order; when the run chooses merging by time, the run is authoritative. With a configured limit of 1, ordinary `time_order` merges a pure BLF source in the current process and reports `read_process_limit` 0; sources that include ASC, or plans that only compute session integrals and whose integration `auto` hands to file workers, still report 1. Fast `worker_process_limit` follows its own scheduling rules and is 0 for inline execution. These are plan facts; actual PIDs can only be established during execution.

Append `--process-count 2` for a temporary override without editing the configuration. A single CSV, memory or multi-source plan uses `process_count: 1`. Independent tasks use the batch-root count; see [execution settings](execution.md).

<a id="全部命令"></a>
## Commands

| Command | Arguments and options | Purpose |
|---|---|---|
| `python -m chronaxis config init/convert/resolve/origins` | See [Configuration tools](configuration-tools.md) and [Shared definitions](imports.md). | Generate templates, convert formats, expand configurations, or inspect declared origins. |
| `python -m chronaxis validate PLAN` | Optional `--backend auto/reference/numpy`, `--process-count INTEGER`, `--format text/json`. | Check the plan; readable text is the default, JSON is available for tools. |
| `python -m chronaxis explain PLAN` | Same options as `validate`. | List required signals, resource limits, input-check scope, and calculation implementation. |
| `python -m chronaxis run PLAN` | Required `--output`; optional `--work-dir`, `--backend`, `--process-count`. | Analyze, publish, close, then print a completion summary. |
| `python -m chronaxis batch run BATCH` | Required `--output`; optional `--process-count`. | Run independent plans and write a per-job report; see [Batch execution](batch.md). |
| `python -m chronaxis fast validate PLAN` | Plan path | Check the supported same-frame calculation and DBC bindings; prints JSON. |
| `python -m chronaxis fast explain PLAN` | Plan path | Show the input file, calculation definitions and failure policy as JSON. |
| `python -m chronaxis fast run PLAN` | Required `--output`; optional `--process-count` | Compute one session from its ASC/BLF volumes and publish a summary. |
| `python -m chronaxis fast batch BATCH` | Required `--output`; optional `--total` and `--process-count` | Compute independent files. `--total` requests totals for comparable template calculations; see [fast batch](fast-energy.md). |
| `python -m chronaxis guide` | Optional `--language zh/en`, `--output new.zip` | Print the existing README path; save a bilingual ZIP only if output is requested. |
| `python -m chronaxis manual` | Optional `--language zh/en` | Print the bundled Markdown user manual home page path; writes no files. |
| `python -m chronaxis inspect FILE...` | Optional `--dbc` (repeatable), `--format text/json`; for CSV also `--encoding`, `--delimiter` | Read-only overview of ASC/BLF or decoded CSV: which messages exist, the time range, DBC signal units and value ranges. Writes no files; see [Inspect input files](#查看输入概览). |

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
| `--format` | String | Optional for `inspect` | `text` | `text` prints a readable overview (in Chinese); `json` returns the same content for programs. |
| `FILE...` | One or more file paths | `inspect` | None | ASC, BLF or decoded signal CSV (`.csv`/`.txt`), which may be mixed. Write options after all file paths. |
| `--dbc` | Text, repeatable | Optional; `inspect` only | No decoding; frame statistics only | A plain DBC path decodes all channels; `CHANNEL=PATH` (e.g. `1=data/power.dbc`) decodes only that channel, counting from 1. Each channel may be given once. |
| `--encoding` | String | Optional; `inspect` CSV only | `utf-8-sig` | CSV encoding, as for the reader `encoding` in an analysis plan. |
| `--delimiter` | String | Optional; `inspect` CSV only | Comma | CSV field separator. |
| `--backend` | String | Optional | Plan's `backend` | `auto` selects from the whole plan; `reference` and `numpy` fix the numerical implementation. This option overrides the plan. Applies to `validate`, `explain`, and `run`. |
|--output|Directory path|run, batch run, fast run/batch|Required|Reusable result directory; each run creates distinct timestamped files.|
| `--work-dir` | Directory path | Optional; ordinary `run` only | Create a dedicated work directory | Holds intermediate data and staged results. An explicit path must not already exist. |
| `--process-count` | Integer | Optional; run/validate/explain/batch run and fast equivalents | Ordinary analysis: execution.process_count; batch: root process_count; both default 1 | Positive integer. Ordinary analysis limits read/decode workers; fast session workers also evaluate contributions. Both exclude the main process. Batch limits independent analysis workers, excluding their existing CAN subprocesses. |
| `-h` / `--help` | Flag without a value | Optional | Execute the command | Display help for that level and exit without analysis, e.g. `python -m chronaxis run --help`. |

For `config init`, `convert`, and `resolve` options and file-protection rules, see [Configuration tools](configuration-tools.md). For direct reading and optional guide export, see [AI guide](ai-guide.md).

<a id="退出码与错误位置"></a>
## Exit codes and failure stages

The exit code tells you whether a command succeeded; diagnostics and batch reports explain why it failed. The same file problem may return different codes through different commands. Account for the command when writing a shell script.

| Command | Common failures returning `2` | Common failures returning `1` |
|---|---|---|
| Ordinary `validate`, `explain`, `run` | Invalid arguments or configuration, an empty source directory, or a glob with no matches | Unreadable configuration or DBC; for `run`, log reading, analysis, publication or close failures |
| Ordinary `batch run` | Invalid batch configuration or arguments; configuration errors while expanding `template`/`inputs` or constructing child plans during loading | Unreadable batch or template configuration files; a `jobs` child configuration rejected after its task starts, or another failure in a started task; output, batch-report or cleanup failures |
| `fast validate`, `fast explain`, `fast run` | Configuration, DBC or input-list preparation failures, including file errors at those stages | For `fast run` only: log reading, calculation or result publication failures after preparation |
| `fast batch` | Batch preflight or output-directory setup failures; a final batch-report write failure without a recoverable report attached to the exception | A failed task report, or an execution failure that already carries the current batch report |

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

The run summary returns the actual manifest path; batch run returns the actual report path. Output filenames receive a timestamp suffix; see [result publication](results.md#result-publication). Both summaries also list this run's files and the first 20 result rows; see [Completion summaries](#运行结束摘要).

<a id="查看输入概览"></a>
## Inspect input files

Before writing an analysis plan, you can see which messages a log contains, where its time starts and ends, which units the DBC signals use and roughly what values they take, without reading the log line by line or writing a script. In the [manual's examples directory](installation.md#find-examples), run:

```text
python -m chronaxis inspect data/message-direction.asc --dbc data/message-direction.dbc
```

Terminal output (`<examples>` stands for the absolute path of the examples directory; the text overview is printed in Chinese):

```text
文件：<examples>\data\message-direction.asc
  ASC：4条记录（错误帧0，远程帧0），时间 0 ~ 3 s（relative），日期参照 2024-01-01T00:00:00
  - 通道1 0x100 Power：4帧，0 ~ 3 s，间隔 1000.0 ~ 1000.0 ms，DLC [3]
      Power：W，系数1/0，范围 0 ~ 4000
      Direction：1，系数1/0，范围 -1 ~ 1
```

The lines read: file; ASC with 4 records (0 error frames, 0 remote frames), time 0 to 3 s (relative), date reference 2024-01-01T00:00:00; channel 1, ID 0x100, DBC message `Power`: 4 frames from 0 to 3 s, interval 1000 to 1000 ms, DLC 3; each signal with its unit, factor/offset and decoded range.

- **Time** uses the default relative coordinate, the same one used by `dataset.domain` and other time settings in a plan. The date reference is the local date and time recorded by the ASC `date` line or the BLF file header, or “无” (none) when absent. Under relative time a BLF keeps its file timestamps, usually seconds since 1970 (for example 1700000000); write `domain` and `offset` in that coordinate.
- **Interval** is the smallest and largest gap between consecutive frames of the same message. A maximum much larger than the minimum means frames are missing.
- **Factor** (系数) is the DBC factor/offset; **range** (范围) is the minimum and maximum after DBC decoding, with the factor already applied. Do not apply it again in the plan.
- A DBC signal with an empty unit is shown as “无单位” (no unit). Declare its unit yourself when you bind it; see [unit conversion](signals.md#signal-conversion). fast accepts only signals whose units can be verified.
- Messages present in the log but not in the DBC are marked “（DBC中没有）” (not in the DBC); DBC messages absent from this file are listed at the end. Frames whose payload length does not match the DBC count as decode failures (解码失败). Without `--dbc`, only frame statistics are listed.
- For decoded CSV the overview gives the row count, non-empty count per column, and the minimum and maximum of numeric columns. It does not decide which column is time. A raw-frame CSV receives the same column statistics; its frames are not parsed.

`--format json` returns the same content. Each item of the top-level `files` array is one file. ASC/BLF items have `path`, `format`, `date`, `first_s`, `last_s`, `records`, `error_frames`, `remote_frames` and `messages`. Each message has `channel`, `frame_id`, `extended`, `fd`, `count`, `first_s`, `last_s`, `min_interval_ms`, `max_interval_ms` and `dlc`; with a DBC it also has `dbc_message`, `signals` (`name`, `unit`, `unit_missing`, `scale`, `offset`, `choices`, `decoded`, `min`, `max`) and `decode_errors`, and the file-level `dbc` lists `messages_not_in_file`. CSV items have `columns` (`name`, `non_empty`, `numeric`, `min`, `max`, `first`) and `rows`. A file that cannot be read has only `path` and `error`.

`inspect` is read-only and writes no files. Each call reads the given files completely, so a large file takes about as long as one read. If one file fails, the other files are still reported and the exit code is 1.

<a id="运行结束摘要"></a>
## Completion summaries

After a successful `run`, the terminal prints one JSON line. Besides the existing `status`, `manifest`, `row_counts` and other fields, it lists this run's files and results directly, so you need not search the directory or open the result tables:

| Field | Content |
|---|---|
| `files` | Absolute paths of all files published by this run; the completion manifest comes last. |
| `exports` | Present only when frames or signals are exported. Each item of `items` gives the export `type`, `scope`, `segment_id`, `interval_s` and the absolute paths of that export's `files`; `more` is true when there are more than 20 items, the rest being listed in the export index file. |
| `preview` | The first 20 rows of each result table actually kept by this plan: `events`, `segments`, `sequences`, `calculations`, `aggregations`, `selections`. Each table has `rows` and `more`; `more` is true when the table has more than 20 rows, and the full content is in the result table listed in `files`. |
| `preview_error` | Present only if reading the preview failed. The results were already published completely; open the result tables from `files`. The exit code remains 0. |

For the [conditional energy](conditional-energy.md) example, `preview` is:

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

Fields ending in `_s` are seconds in the same time coordinate as the result tables, written as text to stay exact. A calculation row's `parent_id` equals the `event_id` of its event or the `segment_id` of its segment, and is null for session-level calculations. `status` and `reason` are machine values (such as complete and ok) that correspond one-to-one to the words in readable result tables; see [Results](results.md).

Completion summaries of the other commands:

- **fast run** also returns `files` (result table and manifest) and `results`. Each item of `results` is one calculation's `name`, `value`, `unit`, `status` and `reason`, the same values as in the result table. For example, `message-minimal.yaml` gives `[{"name": "energy", "value": 800.0, "unit": "J", "status": "complete", "reason": null}]`.
- **fast batch** also returns `jobs` and `jobs_more`. `jobs` lists the first 20 jobs in report order with `job_id`, `status`, `plan_path`, `input_identity` (the input file of a template job), `manifest_path` and `error_message`; completed jobs also carry that file's `results`. With `--total`, `totals` is added.
- **batch run** also returns `jobs` and `jobs_more` with the same fields but without per-job values; read those through each job's `manifest_path`.

The summaries read only results already computed by this run and this run's export index. They do not read the inputs again and write no extra files.

## AI guide

`chronaxis guide` prints the absolute Chinese README path; `chronaxis guide --language en` selects English. Neither writes files. Optional `--output new-file.zip` saves a complete bilingual copy; its parent must exist and the target must be new. See [AI guide](ai-guide.md).

`chronaxis manual` prints the absolute path of the bundled Markdown user manual's Chinese home page, `index.md`; `chronaxis manual --language en` selects the English home page. Neither writes files. The manual contains the Chinese and English chapters, public API pages and all examples; links to the internal module reference point to the same version's files on GitHub. A source or editable installation returns the home page under the repository's `Docs/Current`. If the installed manual is missing, the command reports a file operation failure with exit code 1.

<a id="用-ai-编写-chronaxis-分析"></a>
# Use AI to write a Chronaxis analysis

Start with this README, select an example from the [task index](tasks.json), and read only the material needed for the task. Reading the guide in a source checkout requires no installation, generated files, or ZIP export; keep the repository layout intact. The standalone documentation ZIP uses the same text with its own complete directory layout.

Give the AI this README and the [documentation version](../../Current/documentation.json), then supply examples, API descriptions, or field references as needed. Relative commands use the directory containing this README unless noted otherwise; installed users can use the working-directory example below. ASC and DBC paths inside a configuration are relative to that configuration file. Running an analysis requires the matching Chronaxis version; check it with `python -c "from importlib.metadata import version; print(version('chronaxis'))"`. The installed package includes the guide as ordinary files. `python -m chronaxis guide --language en` prints this English README path without writing or extracting anything. Open it directly; source documentation is also directly readable. The package also includes the complete Markdown user manual; `python -m chronaxis manual --language en` prints its English home page path. Version metadata and synthetic examples do not establish that private logs have been verified.

## Start here: steps and rules you must follow

**Steps: confirm with the user in this order.** Anything the user has already stated in the request (file paths, DBC, signal names, conditions, formula, units, whether results are wanted) counts as confirmed and is not asked again. At each step ask only about what is still missing and would change the result, and ask all questions of a step at once.

1. **Confirm the input files.** Ask for the paths of the log files or folder and of the DBC, and whether several logs belong to one continuous recording. Use only the files the user names; do not search the user's computer for logs or DBC files. If the user asks you to find them, list the candidates for the user to choose from; do not pick one yourself from file contents.
2. **Confirm signals from the DBC.** Look up candidate signals in the confirmed DBC: `$guide = Split-Path (python -m chronaxis guide)`, then `python "$guide/lookup.py" --language en dbc file.dbc --match keyword` (repeat `--match`, for example `Cur`, `Vol`, `SOC`, `Sta`). It reads only the DBC and lists message ID, signal name, unit, scaling, value table (raw code, decoded value and text), comment and cycle time. Put the candidates in a table for the user to confirm. Ask about facts the DBC does not give but that change the result, such as which current direction means charging, what each state code means, or which of two SOC signals to use. In conditions and presets a state can be written as its code or as its value-table text (for example `state == "charging"` or `mode_value: charging`) without changing dtype; copy the text exactly from the query result: it must match the value table exactly, including letter case, spaces, full-width or half-width characters and punctuation, otherwise checking the configuration fails and shows the exact spelling. A quoted `"2"` is compared as value-table text and an unquoted `2` as the state code; when the table's codes and texts disagree they select different codes, configuration checking points this out, and the form must follow the meaning the user confirmed.
3. **Confirm how to calculate.** In one table give the condition, the expression (including its sign), the result unit, the integration start (`selection_origin`), whether boundaries are inclusive, and how invalid codes or expired signals are handled, and ask the user to confirm. Invalid codes: by default the program excludes codes the DBC value table marks as Invalid, Reserved, Not Available and similar (text ending in `~` covers a range), with no setting needed; `auto_invalid` in the `dbc` query result lists the codes each signal will exclude. Put it, together with the signals whose table marks no invalid codes, into the confirmation table and ask the user to check it against the data specification: write nothing if it matches; for other individual invalid codes in the specification write the raw codes in `invalid_raw_codes` (for example `[16383]`), and for a specified range write `valid_range` (for example `[-600, 600]`); if the table is wrong, write `dbc_invalid: ignore` on that signal and then add the codes from the specification. Do not put raw codes or rounded numbers in `invalid_values`: it compares decoded values exactly, and configuration checking reports such values as errors.
4. **Write the configuration and check it.** Find the task with `python "$guide/lookup.py" --language en task <keyword>` (for example "condition", "message", "continuous", "batch", or "export"); when nothing matches, it lists every task ID and its purpose. Get the task card with `python "$guide/lookup.py" --language en card <task ID>`: in one call it gives the facts to confirm first, when the task applies and when it does not, the complete example configuration, and an outline of the related fields (one line each: position, type, required, default, allowed values and description). Rewrite the example, changing only the fields this task needs and keeping the rest as in the example or at their defaults (see "Which fields to change" below); other forms of a field are shown by `python "$guide/lookup.py" --language en outline <topic> --branch <form>`. Check with `python -m chronaxis validate config.yaml --format json` and change only what the diagnostics name (the `hint` often contains a setting you can copy); use `explain` to see dependencies and budgets. Neither command reads log contents. Give the configuration and the check result to the user. **If the user asked only for a configuration, stop here without running it.**
5. **Run only after the user agrees.** Run `python -m chronaxis run config.yaml --output result-directory` (`fast run` for fast) only when the user asks for results or agrees after seeing the configuration, and run it once. If it fails, tell the user the diagnostics and the change you intend to make; change and run again only after the user agrees. Report as described under "Reading results".

When the request already names the files, DBC, signals and conditions and asks for results, steps 1–3 are satisfied; go straight to steps 4 and 5.

**What not to do.**

- Do not read or scan log contents to decide the configuration: do not pick a DBC by message-ID coverage, infer state meanings, current direction or the SOC signal from values or signs, choose or drop files from the data, or read first-frame times to write `start` or `offset`. `python -m chronaxis inspect` reads logs; use it only when the user asks or agrees, to check something (for example that the files contain the needed messages, or that their times are continuous), report the result truthfully, and do not change the calculation on your own because of it.
- Do not run trial runs, sample runs or repeated runs without the user's agreement, and do not leave intermediate files or debug logs in the user's data folders.
- Do not list the guide directory recursively, print `tasks.json` whole or parse `schemas/*.json` directly: the full validation schemas are large and slow to read, and `task`, `card`, `outline` and `dbc` give what you need. In the installed guide directory, `README.md` is the Chinese guide and `en/README.md` this one; `workflow.md` is the requirement checklist, `semantics.md` explains time and result semantics, `examples/` holds complete examples, `topics/` the topic pages, `api/` the Python interface pages, `tasks.json` and `fields/` are indexes that `lookup.py` queries, and `schemas/` holds the full validation schemas the program uses.

**Which fields to change.**

|Kind|Fields|What to do|
|---|---|---|
|Decided by the user|logs and DBC, file range, signals, conditions, thresholds, comparisons, durations, integration start, expression (including sign), result unit, handling of invalid codes|Fill them in after steps 1–3; ask when something is missing.|
|Changed only at the user's request|`time_type`, `time.timezone`|When the user wants results as calendar times (for example Beijing time), use `absolute` and the time zone the user states; otherwise keep the default `relative`.|
|Keep the default; do not write|`start` and `offset` on file entries, `file_merge`, `memory_budget_bytes`, `spool_quota_bytes`, `backend`|The defaults join the volumes of one recording correctly; do not add or enlarge them "to be safe", for speed, or to get past an error.|
|Change after a diagnostic or the user's explanation, with agreement|`file_merge`, `offset` for volumes, `start` for a file with a wrong date, budget fields|Only when a validate or run diagnostic suggests it, or the user says a file's date is wrong: tell the user the reason and the intended change, and change it after the user agrees.|
|Does not affect results|`execution.process_count`|Keep the value from the task card example; do not change it for data size or machine. Explain it when the user asks for more speed.|

**Rules you must follow.**

- Keep the user's signals, thresholds, comparisons (`>` differs from `>=`), durations, integration start and units; see [from input to results](workflow.md) for the full checklist.
- When a missing fact would change the result, say what is missing and ask; do not guess. For example, when the DBC has no value table, do not infer which state value means "charging" from data patterns such as the sign of the current.
- Fix only the cause of each error; do not modify, move or rewrite input files.

**Time and dates.**

- The default `relative` handles several volumes of one recording; usually no `offset` or `start` is needed:
  - BLF and MF4: reading keeps the date and time from each file header, so the volumes join by their headers. Do not add `offset` to BLF or MF4 volumes; it would shift the times a second time, and events that cross files would be split into one per file.
  - ASC: when the volumes restart timing at their own `date` lines, the run adds a per-file offset of each volume's date minus the first volume's date; when the line times continue from the measurement start, nothing is added. Do not write `offset` by hand: any per-file `offset` or `start` you write is used exactly as written and turns the automatic offset off.
- The default `file_merge: merge_by_time` sorts all frames by recorded time without changing file times. When the dates of the volumes stop at whole seconds, a boundary overlaps by a fraction of a second and the frames of the two volumes alternate there; when the user wants the volumes joined end to start, write `file_merge: move_to_follow` after the user agrees (each later file moves as a whole so that its first frame comes 1 microsecond after the previous file's last frame). `strict_validation` reads in order and stops when time goes back. When it is left out: one file, an ASC or MF4 file without a date, or mixed formats are read in order with a note; several sources, inside a batch job, or `reader.decode_scope: all` stop with an error suggesting `strict_validation` or `move_to_follow`. The old values `concatenate`, `time_order` and `auto` stop with an error. `file_merge_notes` in the run manifest records notes, how far each file moved, and English warnings (neighboring files overlapping by more than 1 second, a start time with fractions of a second, moving a file earlier or later by more than 1 second, a file without a date); mention them when you report the results, and with warnings ask the user to check the file order and whether the files belong to one recording. Do not cover boundary gaps with `start` or `offset`, which move the times of every message in the file.
- With `time_type: absolute`, ASC date lines and BLF headers are local time without a time zone, so `time.timezone` is required (for example `'+08:00'`). MF4 headers usually record the world time, so it can be omitted; it is still required when `inspect` shows `local time without a zone` after the date reference. Times in the result tables are UTC seconds since 1970; convert them to local time when the user asks for it.
- Write `start` on a file entry only when the file has no date, or the user confirms its date is wrong (for example a logger wrote an afternoon time as morning). Raw-frame exports write back the original recording date and time; do not set `capture_date` when the source is dated.

**Reading results.**

- Add `--format json` to `run`, `fast run`, `fast batch` and `batch run` (without it they print text for people), then read the one JSON line printed by the command first: `files` holds the absolute paths of all files of this run, and `preview` gives the first 20 rows of each table (event `start_s`/`end_s`; calculation `value`/`unit`/`status`/`reason`, with `parent_id` matching the event's `event_id`). `fast run` returns `results`; `fast batch` returns each file's `jobs[].results` and, with `--total`, `totals`. Open the result tables in `files` only when `more` is true; do not list directories to find files.
- A calculation that references a rule gives one row per event; for a total, add the rows and say that the total is their sum.
- Check each item's status and explanation columns first. An empty value means there was nothing to compute; it is not 0, and having no events does not mean the energy is 0.

<a id="安装chronaxis及默认运行依赖"></a>
## Use the installed guide directly

Run these PowerShell commands from your own working directory. They read the installed guide and example directly and put results in your working directory, without copying or modifying the installed material:

```powershell
$guide = Split-Path (python -m chronaxis guide)
python "$guide/lookup.py" --language en card CONDITION_ENERGY
python "$guide/run_analysis.py" "$guide/examples/conditional-energy.yaml" result-energy
```

The relative commands below illustrate a source or standalone guide directory. For installed examples, use full input paths and your own output directory as above.

<a id="我该读哪几份文件"></a>
## Which files should I read?

First read [from input to results](workflow.md) to choose a single analysis, preset, or independent batch.

After querying a task, read its `references` when present. If that field is absent, open the complete configuration named by `example` directly, then consult `fields` and `api` as needed. Paths are relative to this language’s README directory. A fragment after `#` in a JSON reference identifies the schema node to read.

Select by calculation meaning, rather than matching only the word “energy”:

| Requested result | Task and entry point |
|---|---|
| Custom analysis operators | `HOST_EXTENSION`; [registry API](../../Current/en/public-api/ExtensionRegistry.md) and the task's host script. |
| Aggregate calculation rows, sequence delays, event counts or segment counts | `POWER_STATISTICS`; [statistics and grouping example](../../Current/examples/power-statistics.yaml). |
| One-dimensional calibration lookup | `CALIBRATION`; [lookup configuration](../../Current/examples/lookup-power.yaml). |
| Accumulate target-message contributions through the general runner, including contribution details | `MESSAGE_ENERGY`, using general `run`; [complete minimal configuration](../../Current/examples/message-minimal.yaml). |
| Integrate over each entire interval whose condition lasts beyond a threshold | `CONDITION_ENERGY`, using general `run` or `run_analysis.py`. |
| In one ASC/BLF source, calculate each target frame's fixed-period contribution using inputs from that frame | `FAST_MESSAGE_ENERGY` in the high-performance integrator (same-frame per-message accumulation), using `fast validate/explain/run`. |
| Process the latter independent files from one template in parallel and total comparable metrics | `FAST_TEMPLATE_TOTAL`, using `fast batch --total`; see [complete batch configuration](../../Current/examples/fast/batch.yaml). |

`run_analysis.py` runs a general analysis; it does not automatically select fast. Follow the task-specific commands for fast. Batch files use root `batch_version: 1`; their referenced analysis files separately declare `config_version`.

1. Search the [task index](tasks.json) for the requested task. Read that entry's example, applicability, and related fields. Start with BLF/ASC plus DBC for CAN tasks; frames in MF4 are written the same way. Decoded CSV tables, and MDF or MF4 signals recorded by a measurement program (`source_type: signal_mdf`), do not need a DBC. For a `.mf4`, `.mdf` or `.dat` file, first ask the user to run `chronaxis inspect` to see whether it holds frames or measured signals. Do not mix configuration or internal functions from another release.
2. Write YAML or JSON using integer `config_version: 4`. Examples are complete files; preserve the layout under `../../Current/examples/data`. Their engineering values apply only to the synthetic inputs. If the real time basis, thresholds, encoding, units, or direction are missing, explain which fact is missing and how it changes the result.
3. For Python, consult the [public API index](../../Current/en/public-api.json), then the individual API page. Use `load_analysis_plan` for files and `AnalysisPlan.from_dict` for expanded dictionaries. Preset construction returns a `PlanFragment`, which cannot be passed directly to `run`. Inspect every task status after a batch returns.
4. Load the configuration, validate declarations, inspect dependencies, run, and write the output. Commands are below; the [complete Python call](../run_analysis.py) provides the executable path. Report actual inputs, units, boundaries, quality, and unverified parts. Returning from calculation is not the same as publishing results.

<a id="一个从输入到结果的任务"></a>
## Choose execution workers

`execution.process_count` affects only speed, not results, and the software default is 1. Keep a limit of 4 when the task card example has it, and do not raise or lower it for data size or machine. When the user asks for more speed and the input is continuous volumes from one ASC, BLF or MF4 frame source, you may suggest adding this block at the analysis root. If `execution` already exists, merge `process_count` into it instead of repeating the parent key:

```yaml
execution:                     # Execution settings for this analysis
  process_count: 4             # File-worker limit 4; creation and count depend on inputs and merge mode
```

In a general analysis, workers read and decode, and the main process performs every calculation and carries events and calculations across files; plans that contain only session integrals are divided the same way (see [execution semantics](semantics.md)). High-performance integrator workers also evaluate same-frame contributions. A single ASC file is read in order in the current process, with ordinary `read_process_limit: 0`. At a limit of 1, sorting pure BLF or pure MF4 by time merges in memory in the current process, while sorting by time with ASC still uses one file child. Plan limits are not measured PIDs. Four is not optimal on every machine: more workers use more resources, so adjust it for your inputs.

Independent trials use batch-root `process_count: 4` and `execution.process_count: 1` in each child plan to avoid nested file pools. A CSV, memory, multi-source or `decode_scope: all` plan currently sets the limit to 1 and reads in the current process. Independent trials can run in an outer batch; do not split a continuous session merely to obtain parallelism. Put Python execution under `if __name__ == "__main__":`; the supplied `run_analysis.py` already does this.

## A complete task

Query the material with standard Python from this README's directory instead of reading the whole specification:

```text
python ../lookup.py --language en task energy
python ../lookup.py --language en api AnalysisRunner
python ../lookup.py --language en field valid_for --schema analysis
python ../lookup.py --language en field source_type --schema analysis --branch can_asc
```

Field tables identify their specification location and branch. See [semantics and diagnostics](semantics.md) and the [complete field reference](../../Current/en/reference/configuration-schema.md). Conditional requirements, references, time units, and engineering requirements depend on the complete specification and runtime validation. Individual field extracts are not standalone validators. A query without matches exits with code 1: check the version, name, or branch instead of inventing an equivalent field.

On Windows with Python 3.12 and the package's default runtime dependencies installed:

```text
python -m chronaxis config init --list
python -m chronaxis validate ../../Current/examples/conditional-energy.yaml --format json
python -m chronaxis explain ../../Current/examples/conditional-energy.yaml --format json
python ../run_analysis.py ../../Current/examples/conditional-energy.yaml result-energy
```

This example reads two continuous ASC volumes and decodes state, current, and voltage with a DBC. It requires `state == 0x2 and current >= 10` for strictly more than 60 seconds, then integrates over the entire qualifying event. The first activity lasts exactly 60 seconds and is excluded. The second crosses the file boundary, covers `[61,122)` seconds, and gives `4000 × 61 / 3600000 = 0.06777777777777777 kWh`. Integration starts at condition onset by default, including the first 60 seconds. `confirmed_ns=121000000001` is the strict-duration confirmation time, not the integration start. Use task `CONDITION_ENERGY`; `CHARGE` is not a replacement when its current comparison differs.

- Result files: the output directory can be reused; this publication uses a common timestamp suffix. Default `readable_csv` output places exact-second boundaries (`Start (s)`, `End (s)`) and `energy_kwh (kWh)` on the same row in `event_results_<run timestamp>.csv`. Check each metric's status column (`energy_kwh status`) and note column (`energy_kwh note`). [View the actual teaching-example result table](../../Current/examples/results/conditional-energy-yaml/event_results.csv).
- Finding this run's files: `files` in the CLI output lists the absolute paths of all files of this run; with the API, read the returned manifest path, then use its `outputs` list.
- HTML report: `run` also writes `run_report_<run timestamp>.html` by default (a batch, a conversion, a decode export and a comparison with `--output` each write one too). It is a page for people to open in a browser: inputs, rules, event timeline, result tables and the signal curves around the events. Keep reading results and checking values from the result tables, the run manifest and `--format json`; do not parse the HTML. In the JSON output of the CLI it is the field `html_report`, not an entry of `files`. If the user does not want it, add `--no-report` or write `outputs.html_report: false`; to draw more signals in the curves or change how long before and after an event is drawn, write `outputs.html_report` as a mapping (`curves`, `extra_signals`, `pre`, `post`).
- Interchange format: to consume original interchange tables linked by `parent_id`, explicitly select `outputs.tables: csv` or `jsonl`.
- No events: CLI and manifest `analysis_outcome` distinguish no observation, unknown conditions, conditions not met, insufficient duration, and detected events. No event does not mean zero energy.

For your own data, replace paths, IDs, signals, and conditions using the actual DBC. Decoded tables can use task `CSV`. Do not treat synthetic thresholds as the user's production parameters.

Validation and explanation establish declaration validity and supported execution paths. Loading may read DBC metadata or enumerate directories as needed, but it does not scan business records. Report success only after actual execution, publication, and cleanup finish. An independent example does not establish that another device has the same business meaning.

## Choose a runner for continuous analysis

Start with `CONTINUOUS_FILES` for ASC/BLF volumes from one recording: one analysis configuration and one source preserve signal state, events and integration across file boundaries. Use ordinary analysis for duration conditions, cross-frame values, events/windows or actual-time integration. The duration-conditioned energy example uses `CONDITION_ENERGY`; splitting its recording into several files does not make it a fast task.

Choose `FAST_CONTINUOUS_SESSION` only when every signal input in a formula comes from the current message, each message provides an independently additive contribution, and none of the capabilities above are needed. Here `execution.process_count` limits read/decode/current-message workers and `file_merge` controls file organization. The main process accumulates in the prescribed order; file partial sums cannot replace ordered session accumulation. Separate trials use ordinary batch or fast `FAST_TEMPLATE_TOTAL` according to their analysis requirements; do not split a continuous session into independent trials.

Cancellation of `fast.run` raises `InterruptedError`. A managed memory budget is not a physical-memory limit for the whole process tree.

## Install Chronaxis and its default dependencies

A normal installation includes the runtime dependencies for BLF, ASC, MF4, raw-message CSV, DBC decoding, measured signals in MDF, decoded-signal CSV, and memory tasks. These Windows PowerShell commands create an environment and install 0.7.0, matching this guide, from PyPI:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install "chronaxis==0.7.0"
.\.venv\Scripts\python.exe -m pip check
```

With the matching wheel, replace `"chronaxis==0.7.0"` with the wheel's actual path. With the matching source tree, run `.\.venv\Scripts\python.exe -m pip install .` from its root containing `pyproject.toml`.

Use the same `.venv\Scripts\python.exe` for subsequent commands; activation is optional. Python 3.12 to 3.15 are allowed (3.14 and 3.15 tested on Windows only). 0.4.0 and earlier accept only 3.12 and 3.13; installing them on 3.14 or 3.15 makes pip report `No matching distribution found`. Default CAN dependencies are `python-can==4.6.1`, `cantools>=39.4.3,<46` and `natsort==8.4.0`, constrained by the installed wheel metadata. NumPy requires `>=1.26.3,<2.6` on Python 3.12, `>=2.1,<2.6` on Python 3.13, `>=2.3.2,<2.6` on Python 3.14 and `>=2.5.2,<2.6` on Python 3.15; jsonschema requires `>=4.25.1,<4.27`. The source `requirements/` directory contains four exact Windows environment snapshots. Allowed ranges do not prove every intermediate or cross-combination was tested. Use the release or wheel requested by the user, and prepare dependency wheels for offline installation. Do not change signals, thresholds or the DBC to fix an installation error.

`dependency_missing` means the environment lacks required CAN dependencies, not that a signal binding is wrong. Reinstall in the same environment using the original method (PyPI, local wheel or source). Even if every signal's metadata is supplied manually and static validation passes, execution still needs the appropriate reading and decoding dependencies.

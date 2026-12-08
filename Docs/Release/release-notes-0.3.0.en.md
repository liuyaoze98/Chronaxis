# Chronaxis 0.3.0

[简体中文](release-notes-0.3.0.md)

> These notes describe the new features, fixes, measured performance and AI guide effects, known issues, installation, and the verified support boundaries since 0.2.0.

This version adds a run summary and a read-only input overview command, corrects reading and exporting classic ASC frames with DLC 9–15, speeds up rule analysis and BLF and ASC reading, and changes the bundled AI guide so that the AI confirms with the user step by step before running anything. Following the [versioning rules](versioning.md), new features in the 0.x series raise the minor version to 0.3.0. Analysis plans still use the integer `config_version: 4`; no incompatible change requires configuration edits.

## New features

- **Run summary**: `run`, `fast run`, `batch run` and `fast batch` print one JSON line when they finish. Existing fields remain, and the line adds:
  - `files`: absolute paths of every file published by this run, with the completion manifest last;
  - `preview`: the first 20 rows of each result table (events, segments, calculations and so on), with `more` true when a table has more rows;
  - `results` from `fast run` (value, unit, status and reason of each calculation); `jobs[].results` for each file from `fast batch`, plus `totals` with `--total`.
  - Results no longer need to be found by listing folders; see [the command line](../Current/en/cli.md).
- **Input overview `inspect`**: `python -m chronaxis inspect log.blf --dbc file.dbc` lists message IDs, frame counts, time range and frame intervals read-only, and with a DBC also signal units and decoded minimum/maximum values; for a decoded-signal CSV it lists the range of each column. It runs no analysis and changes no file.
- **More direct unit errors**: when a fast calculation uses a signal whose DBC gives no unit, the error explains that `unit` and `conversion` can be written for that signal and shows how.

## Fixes

- **Classic ASC data frames with DLC 9–15**: by the CAN specification, a classic data frame with DLC 9–15 also carries 8 bytes. 0.2.0 reported such lines as `经典CAN DLC越界` (classic CAN DLC out of range) and rejected the whole file; ASC files exported with CANoe/CANalyzer from some BLF logs often contain them, for example `d E` followed by 8 bytes. This version:
  - keeps the original DLC code when reading, matching what reading the same frame from BLF gives;
  - accepts `dlc_code` 9–15 for classic data frames in raw CAN CSV as well;
  - writes the original code when exporting raw frames to ASC (0.2.0 reported `ASC经典帧长度不一致`, inconsistent classic frame length).
  - A DLC above 15, a payload that is not exactly 8 bytes, and a remote frame with DLC above 8 still fail as before.
- **Time rules for BLF volumes**: the 0.2.0 AI guide stated an ASC rule (each volume counts from 0, so write the `offset` the error suggests) as if it applied to all files. Under the default `relative`, BLF already joins volumes by the date and time in each file header; adding `offset` shifts the times a second time and splits events that cross files into one per file. The AI guide and manual now distinguish BLF and ASC; the program's behavior is unchanged.

## Performance

Measured on ten real BLF files (one session merged by time, 9.36 million frames, 184,000 target messages; a discharge rule, an integral within the rule and a whole-session integral; 4 GiB memory budget). Each run starts a new interpreter and is timed from start to exit, alternating 0.2.0 and this version:

|Processes|0.2.0 runs (s)|This version runs (s)|Median: 0.2.0 → this version|
|---|---|---|---|
|1|169.5, 159.5, 157.6|94.4, 88.3, 88.8|159.5 → 88.8 s (56%)|
|4|129.8, 116.2, 116.1|73.4, 73.5, 73.1|116.2 → 73.4 s (63%)|

The event and session result files were byte-identical across all 12 runs of both versions. The speed-up comes from removing repeated work when rule analysis processes each group, converting exact times only for the frames that need them, merging pure BLF sources by time in memory in the current process when the reader limit is 1 (no merge spool), and checking only the structure of numeric arrays the program computed itself.

ASC: ten ASC files exported with CANoe from the same BLF logs contain classic frames with DLC 9–15, so 0.2.0 cannot read them and cannot be compared. Against a version with only the DLC fix above, this version takes a median 477.6 → 215.1 s with one process (45%) and 205.8 → 118.4 s with four (58%), with identical results. Lines that end with the `Length = … BitCount = … ID = …` statistics suffix now also use the fast parser, and CANoe adds that suffix to every line.

## Behavior changes (no configuration edits needed)

- With a reader limit of 1, BLF-only sources and `file_merge: time_order` now merge in memory in the current process: `read_process_limit` in `source_execution` of `explain` is 0, `temporary_merge_files` is false, the run manifest reports 0 reader workers, and no merge spool is written. When several files have errors, the first one reported may not be the earliest file in the list; the message for an error in a single file is the same as in 0.2.0.
- ASC files rejected before (classic frames with DLC 9–15) are now read, and raw-frame export to ASC writes such frames with their original code.

## AI guide

Changes to the bundled AI guide:

- **Confirm first, then run**: the AI confirms with the user in the order input files → signals from the DBC → how to calculate → write the configuration and `validate` → run only when the user asks for results or agrees. Anything the request already states is not asked again, and a configuration-only request is not run.
- **What not to do, and which fields to change**: the AI does not search the user's computer, does not read log contents to infer signal meanings, current direction or which files to use, and does not make trial runs. Fields such as `time_type`, `start`, `offset`, `file_merge` and `memory_budget_bytes` stay at their defaults and change only after a diagnostic suggests it and the user agrees.
- **Query tools**: `lookup.py card` gives the task description, a complete example and a field outline in one call; `lookup.py dbc` reads only the DBC and lists candidate signals with units, scaling and value tables (raw code, decoded value and text), with readable Chinese comments.

Measured with deepseek-flash on synthetic data; groups in each comparison ran interleaved in the same batch:

|Evaluation|Comparison|Result|
|---|---|---|
|10 tasks where the user gives everything and asks for results, 3 rounds each|0.2.0 vs. "program changes plus task cards"|30/30 passes in both; mean time 71.7 → 57.4 s (80%)|
|Same|Guide before vs. after the step-by-step flow|30/30 passes in both; mean time 73.0 → 66.3 s (91%)|
|2 interactive tasks modeled on requests such as "write me a configuration that computes the energy charged during AC slow charging", without files or signals, 10 rounds each; a simulated user answers only from facts and wants only the configuration|Guide before vs. after the step-by-step flow|asked the user before writing a configuration 8/20 → 20/20; called `inspect` 20/20 → 1/20; ran an analysis 20/20 → 2/20 (counted by the scoring rules); correct result 10/20 → 16/20; compliant, clean configuration and correct result 0/20 → 14/20|

- The 4 interactive runs the new guide still got wrong all wrote the invalid code as `invalid_values: [1038.3]`; see "Known issues".
- Reviewed one by one: with the earlier guide all 20 runs ran an analysis on user data and 19 read the user's logs with `inspect`. Of the 2 counted runs with the new guide, one was a scoring false positive (a text search in the guide examples and `run --help`), and one called `inspect` and ran only on a test file the AI generated itself, without reading the user's logs.
- Limits: only deepseek-flash was tested; all data is synthetic; the simulated user in the interactive tasks is played by the same model; run times vary with service load, so time differences are approximate.

## Known issues

- **`invalid_values` must equal the decoded value exactly**: a DBC value table gives raw codes (for example current 16383 = Invalid), which decode to `1038.3000000000002`. Neither the raw code `16383` nor the rounded `1038.3` matches, so Invalid frames are still used and the result status still says complete. Until the next version fixes this, exclude invalid codes with the valid range after conversion, `valid_range` (for example `[-600, 600]` for the current).
- When many files are merged by time, the default 256 MiB memory budget may be too small and the run reports that the budget was exceeded; raise `execution.memory_budget_bytes` as the error suggests.
- Exported ASC and BLF files have not yet been checked manually in CANoe/CANalyzer for their displayed times; they were read back with this program and python-can.
- Tested only on Windows with Python 3.12.

## Platform and dependency ranges

Same as 0.2.0: Python `>=3.12,<3.14`; NumPy `>=1.26.3,<2.6` on Python 3.12 and `>=2.1,<2.6` on Python 3.13; cantools `>=39.4.3,<46`; jsonschema `>=4.25.1,<4.27`. See [Installation](../Current/en/installation.md) for the other dependencies and the [constraint file notes](../../requirements/README.md) for exact environment snapshots. Linux worker and publication conditions still follow [Installation](../Current/en/installation.md).

## Install this version

Install this version from PyPI in a new environment and check your own task:

```powershell
py -3.12 -m venv .venv-030
.\.venv-030\Scripts\python.exe -m pip install "chronaxis==0.3.0"
.\.venv-030\Scripts\python.exe -m pip check
.\.venv-030\Scripts\python.exe -m chronaxis guide --language en
.\.venv-030\Scripts\python.exe -m chronaxis manual
```

No configuration edits are needed for this version. After upgrading, still run `python -m chronaxis validate config-file` on your configurations before running analyses.

Maintainer: liuyaoze, work@liuyaoze.com.

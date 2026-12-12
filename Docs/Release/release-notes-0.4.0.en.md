# Chronaxis 0.4.0

[中文](release-notes-0.4.0.md)

> Changes since 0.3.0: configuration and result changes to check before upgrading, new features, fixes, how the performance improvement works and what it measures (with a diagram), known issues, installation and the verified support range.

This release moves the general analysis path from per-record to per-batch processing; on ten real BLF files common plans now take 12%–27% (four processes; about 50% with one process) of the 0.3.0 time. Raw codes that the DBC value table marks as invalid are excluded by default; conditions can use state text directly; multiple files choose between appending and merging by time automatically; the charging preset gains one complete set of parameters; and the default memory budget is now 1 GiB. Under the [versioning rules](versioning.md), new features in the 0.x series raise the minor version to 0.4.0. Analysis plans still use the integer `config_version: 4`, but two changes require configuration edits; see the next section.

## Before upgrading

### Changes that require configuration edits

- **Presets no longer accept `version`.** In 0.3.0 a preset could set `version` (optional, default `1`). Each preset now has a single set of parameters, and `version` is rejected with an error asking you to delete it. Delete that line; the other parameters keep their meaning. The Python API `PresetSpec` and the preset records in the run manifest no longer carry `version`.
- **`invalid_values` entries that could never match are now errors.** In 0.3.0, writing the raw code (for example `16383`) or a rounded decoded value (for example `1038.3`) matched nothing and raised no error, so invalid frames were still used. Validation now reports an error with the correct form: write the exact decoded value, or declare DBC raw codes with the new `invalid_raw_codes` field.

### Results that can change without configuration edits

- **Invalid codes from DBC value tables are excluded by default.** When a value table marks a raw code as Invalid, Reserved or a `~` range, those frames are treated as invalid, left out of calculations, and the result status becomes "partial". `validate` and `run` list the excluded codes for each signal. To get the 0.3.0 result, set `dbc_invalid: ignore` on that signal.
- **Charging preset defaults.** The energy unit changes from Wh to kWh; energy is calculated by default when a voltage is bound; charge is calculated by default (both were off by default in 0.3.0). To keep the old behavior, set `energy_unit: Wh`, `compute_energy: false` or `compute_charge: false`.
- **`file_merge` defaults to `auto`** (0.3.0 defaulted to `concatenate`). Files that do not overlap are still appended in file order with unchanged results. Inputs that 0.3.0 rejected because files overlapped or ASC volumes restarted their time are now merged by time or given an offset automatically; the choice is recorded in `file_merge_notes` of the run manifest.
- **Partial results show the valid coverage.** The readable result tables write descriptions such as "only the valid part counted (valid coverage 99.95%)"; the CSV and JSONL exchange tables gain a `coverage` column when partial rows occur, which programs reading those files should expect.

## New features

- **Automatic exclusion of DBC invalid codes**: signal field `dbc_invalid: auto|ignore`, default `auto`, as described above. Chinese value-table text in GBK or UTF-8 is recognized.
- **Declare invalid values by raw code**: the new `invalid_raw_codes` field (a list of integers) is converted to exact decoded values through the DBC; it applies only to CAN signals decoded with a DBC.
- **State text in conditions**: for example `state == "充电中"`, or `state == 1` on an enumerated signal, converted through the value table. Only `==` and `!=` are supported, and the text must match the value table exactly; the charging preset's `mode_value` accepts text too.
- **Chinese value-table text decoded correctly**: GBK or UTF-8 text no longer appears garbled.
- **fast supports valid ranges and invalid values**: `valid_range`, `invalid_values`, `invalid_raw_codes` and automatic DBC invalid codes now work in fast (0.3.0 rejected them as unsupported). Invalid frames are left out, the result is marked "partial", and the frame count appears in `warnings`.
- **fast timing by actual frame interval**: a duration parameter can be `actual`; each message counts the actual interval to the next target message, capped at the signal validity (three DBC periods by default).
- **Automatic choice of how files join**: with `file_merge: auto`, BLF headers decide—files that do not overlap are appended in file order, overlaps up to 1 s are merged by time, and larger overlaps are errors; ASC volumes with relative time receive offsets automatically when no per-file `offset` or `start` is given.
- **One parameter set for the charging preset**: new `mode_value` (one value or a list, codes or text), `current_comparison`, `extra_condition`, `duration_comparison`, `selection_origin`, `energy_unit` (kWh, Wh, J) and `session_total`; the current role may declare `sign_convention: negative_is_charge` for vehicles whose charging current is negative. At least one of mode, current threshold and extra condition is required.
- **Other preset parameters**: `threshold_excursion` adds `direction: above|below`; `fault_context` adds `alarm_condition`; `command_response` adds `request_condition` and `response_condition`. Each condition parameter replaces the matching role.
- **More common units**: km, cm, mm, min, h, mAh, kJ, MJ, MWh, mW, MW, kV, kA, MPa, kN, Nm and L; km/h works, and integrating vehicle speed over time gives distance directly.
- **Valid coverage**: partial results report their valid coverage; the run manifest adds `analysis_outcome.calculations.lowest_coverage`.
- **`dtype` optional for signal tables and memory sources**: CSV defaults to float64 and memory sources infer it from the values. Integer and float64 signals can be combined directly; points that cannot be represented exactly are marked as precision loss. Arithmetic between int64 and uint64 signals is still rejected.
- **Simpler duration rules**: without a duration threshold, `condition_duration` no longer needs `minimum_duration`, `duration_comparison` or `selection_origin`.

## Fixes

- **Default memory budget raised from 256 MiB to 1 GiB**: 0.3.0 could exceed the budget when many files were merged by time or many signals were used. The error now states the current budget and the `execution.memory_budget_bytes` setting to change. The budget is the program's own accounting of its managed buffers, not a process memory limit; raising it does not make the program use more memory.
- **Aggregations no longer always show "overall incomplete"**: without `dataset.domain`, completeness follows the actual observed range.
- **Each DBC read once**: when several signals omit type or unit and the DBC file is missing, validation no longer tries to open it once per signal.
- **Export timestamps checked in CANoe**: the ASC and BLF export timestamps listed as a known issue in 0.3.0 have been checked by hand in CANoe 10.0 SP5 and match (CANalyzer was not checked separately).

## Performance: per-batch processing on the general path

![0.4.0 performance: per-record versus per-batch processing](release-notes-0.4.0-performance.en.svg)

### How 0.3.0 worked: one record at a time

Reading was already parallel across worker processes; the bottleneck was the main process. After a worker read and decoded the target messages, every message became a full record (raw frame, field values, frame layout, file path), its memory was estimated, and it was written to the merge spool. The main process read the spool back, rebuilt each record and merged them by time in a heap. Each message then went through creating an update object and normalizing, refreshing the latest value and validity, evaluating expressions and conditions, feeding the rule detector, and adding to integrals and durations.

The ten real BLF files contain 184,000 target messages, and each one walked this object chain. Profiling 0.3.0 put about 75 s of main-process time here with no single hotspot (the largest function under 5%), so trimming the per-record chain could save at most about a fifth.

### How 0.4.0 works: a batch of messages as a set of arrays

- **Workers hand over column blocks**: workers store the time, sequence number, frame identity and each signal's decoded value of the target messages as columns, packed into column blocks of up to 4096 rows (about 50 blocks for the ten files). Calls to the reading library and DBC decoding, and their counts, are unchanged.
- **Merging on arrays**: the main process merges the arrays by time, file position and in-file sequence; data stays in memory and only the part beyond one eighth of the memory budget is spooled.
- **One pass per block**: normalization, latest values and validity, expressions and conditions are computed for the whole block at once; rule condition points go to the detector as whole columns; integrals, durations, time extremes and time-weighted means accumulate per batch.
- **Rules that must advance group by group replay only what changes**: debounce, hysteresis, sequences and similar rules receive only the time groups whose condition changed or whose wait expired; groups identical to the previous one are skipped because they cannot change the detector state.
- **Numerical algorithms unchanged**: the array calculations, verified item by item against the reference implementation long ago, are reused; only the hand-over and driving between reading and calculation were rebuilt. The 0.3.0 per-record engine remains and is used automatically when a plan does not fit per-batch processing, with the same results and behavior as 0.3.0.

### Measurements

Measured on ten real BLF files merged by time as one session: 9.36 million frames, 184,000 target messages. Each run starts a new interpreter and is timed from start to exit; 0.3.0 and this release alternate, one run each.

|Plan|Processes|0.3.0 (s)|0.4.0 (s)|0.4.0 time / 0.3.0|
|---|---:|---:|---:|---:|
|Rule + event integral + session integral|1|100.0|49.8|50%|
|Rule + event integral + session integral|4|81.7|21.8|27%|
|4 conditional integrals + 1 duration|4|99.3|20.9|21%|
|Debounce rule + 3 calculations|4|99.0|21.0|21%|
|Two rules + window + aggregation|4|187.6|22.1|12%|
|fast integrator (reference)|4|17.2|17.8|103%|

- Plans: the rule plan has a duration rule on current above 0, an integral within the rule and a session integral; the integral plan has four conditional integrals and one duration; the debounce plan has 1 s enter and exit waits and three calculations; the two-rule plan adds a window around events, four calculations and one aggregation. fast accumulates energy per target message at 0.01 s into positive and negative current buckets.
- Results: numeric results match between the two versions for every plan (event, window, aggregation and session results compared item by item). Only description text differs: 0.4.0 states the valid coverage for partial results, and aggregation rows no longer add "data missing" when no analysis range is declared.
- The debounce and two-rule configurations set `file_merge: time_order`: these ten files overlap by about 0.15 s at their boundaries, so the 0.3.0 default `concatenate` fails, while the 0.4.0 default `auto` switches to merging by time.
- With one process, reading the BLF files alone takes about 30 s, so the total roughly halves; with four processes the workers read in parallel and the main-process calculation, previously the largest cost, gains the most.
- Test machine: Intel i5-9400F (6 cores), Windows, Python 3.12, file cache not cleared; one run each, so the numbers vary normally and should be read as approximate magnitudes.

fast already accumulates directly from the message stream without the per-record object chain, so it gains nothing here; with the new invalid-frame check its time stays close to 0.3.0.

### Plans that still use per-record processing

These cases automatically use the 0.3.0 per-record processing and run at about 0.3.0 speed: several sources analyzed together; raw-frame export, per-sample output and diagnostics (`diagnostics.trace`, `integrity`); `message_calculations`; transforms (`transforms`); expressions with `where`, host functions or `code()`. Plans whose rules advance at a fixed interval or the DBC period, `window_delta` rules, and sequences timed by the record period use per-batch processing, but their rules are still called group by group, so they gain less.

## Documentation and AI guide

- The Chinese and English manuals cover all of the above; the return and side-effect descriptions on the public API pages were rewritten in plain language, type displays lost stray quotes, and the English pages gained the missing cross-links.
- Bundled AI guide: when confirming signals, also check the automatic invalid codes (`auto_invalid`) listed by `lookup.py dbc`; conditions may use state text; the guide no longer asks for hand-written `offset` on ASC volumes, relying on the `file_merge` default `auto`.

## Known issues

- The plans listed under "still use per-record processing" run at about 0.3.0 speed.
- State text cannot be compared when the signal has its own unit conversion (`scale` or `offset` not at the default).
- `dbc_invalid` must be set per signal; there is no source-level default.
- On the English public API pages, 15 return-type lines end with a Chinese full stop, and 15 pages lack the return-type line that the Chinese pages have.
- Tested only on Windows with Python 3.12.

## Platform and dependency ranges

Unchanged from 0.3.0: Python `>=3.12,<3.14`; NumPy `>=1.26.3,<2.6` on Python 3.12 and `>=2.1,<2.6` on Python 3.13; python-can `==4.6.1`, cantools `>=39.4.3,<46`, jsonschema `>=4.25.1,<4.27`. Other dependencies are in the [installation guide](../Current/en/installation.md); exact environment snapshots are described in the [constraints README](../../requirements/README.md).

## Install this version

Install this version from PyPI in a new environment and check your own tasks:

```powershell
py -3.12 -m venv .venv-040
.\.venv-040\Scripts\python.exe -m pip install "chronaxis==0.4.0"
.\.venv-040\Scripts\python.exe -m pip check
.\.venv-040\Scripts\python.exe -m chronaxis guide --language en
.\.venv-040\Scripts\python.exe -m chronaxis manual
```

After upgrading, run `python -m chronaxis validate <config>` on your own configuration first: delete `version` from presets, rewrite any `invalid_values` the errors point to, and review the listed DBC invalid-code exclusions before running the analysis.

Maintainer: liuyaoze, work@liuyaoze.com.

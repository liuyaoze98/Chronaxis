# Public Python API index

<a id="python公开api索引"></a>

Find an entry point by task. Each linked object page gives its full constructor signature, public methods/properties, parameters, return values, and exceptions. General analysis, batch, preset and time entries are imported from `chronaxis`; the integrator and custom operator sections state their respective import modules. See the [result row models](../reference/chronaxis.results.summary.md) and [developer reference](../reference/index.md) (Chinese implementation references). For a complete file-based workflow, start with [Python quick start](api-usage.md).

<a id="计划加载与检查"></a>
## Load and check a plan

| Public name | Reference and purpose |
|---|---|
| `chronaxis.AnalysisPlan` | [AnalysisPlan](public-api/AnalysisPlan.md#api-AnalysisPlan): Stores a session's analysis configuration and the objects produced by static checking. |
| `chronaxis.load_analysis_plan` | [load_analysis_plan](public-api/load_analysis_plan.md#api-load_analysis_plan): Loads JSON/YAML and one level of shared definitions, resolving relative source paths against each declaring file. |
| `chronaxis.validate_analysis_plan` | [validate_analysis_plan](public-api/validate_analysis_plan.md#api-validate_analysis_plan): Reports static configuration validity and current reader, execution, and publication limitations. |
| `chronaxis.explain_analysis_plan` | [explain_analysis_plan](public-api/explain_analysis_plan.md#api-explain_analysis_plan): Lists dependencies, node calculations, required history, and declared budgets. |
| `chronaxis.PlanValidationError` | [PlanValidationError](public-api/PlanValidationError.md#api-PlanValidationError): Contains the configuration path, reason, machine error code, and optional original source location and correction hint. |

<a id="执行与结果"></a>
## Run and read results

| Public name | Reference and purpose |
|---|---|
| `chronaxis.AnalysisRunner` | [AnalysisRunner](public-api/AnalysisRunner.md#api-AnalysisRunner): Runs an analysis plan: `run` returns an AnalysisResult, and `validate` and `explain` perform static checks. A calculation implementation (backend) can be chosen when creating it. Each run uses its own resources. |
| `chronaxis.AnalysisResult` | [AnalysisResult](public-api/AnalysisResult.md#api-AnalysisResult): The result of one run: read rows with methods such as `iter_calculations`, publish them with `write`, and close it when finished. Data stays in staging files rather than being loaded into memory at once. |
| `chronaxis.OutputManifest` | [OutputManifest](public-api/OutputManifest.md#api-OutputManifest): Returned by `write`: the published directory, the run manifest path and the row count of each result table. |
| `chronaxis.ExportManifest` | [ExportManifest](public-api/ExportManifest.md#api-ExportManifest): Provides the actual directory, completion manifest, and data-file paths returned by direct signal-CSV or raw-message exports. |
| `chronaxis.RunMetadata` | [RunMetadata](public-api/RunMetadata.md#api-RunMetadata): Stores run identity, actual backend, time interpretation, session boundaries, and compatibility limitations. |
| `chronaxis.AnalysisError` | [AnalysisError](public-api/AnalysisError.md#api-AnalysisError): Signals an analysis or result-publication failure. The exception alone does not guarantee that old output was rolled back. |
| `chronaxis.ResultClosedError` | [ResultClosedError](public-api/ResultClosedError.md#api-ResultClosedError): Signals that the result has been closed and can no longer create iterators, be read, or be published. |
| `chronaxis.convert_can_files` | [convert_can_files](public-api/convert_can_files.md#api-convert_can_files): Converts ASC, BLF or raw CAN CSV to ASC, BLF or frame CSV, optionally cutting time ranges, keeping only some frames by message ID or channel, and editing frames by signal with counters and checksums corrected; no analysis, a DBC only for editing; the same as `chronaxis can convert`, see [Converting log files](frame-convert.md). |
| `chronaxis.ConvertResult` | [ConvertResult](public-api/ConvertResult.md#api-ConvertResult): Returned by `convert_can_files`: the written files, the path of the text conversion record, how the files were joined, and the record content `details` (with the counts of edits and correction when editing). |
| `chronaxis.decode_can_files` | [decode_can_files](public-api/decode_can_files.md#api-decode_can_files): Decodes frames with a DBC or by bytes and bits and writes all signals into one CSV (a pair of seconds and value columns per signal), plus a signal list and a record; no analysis, frames are not changed; the same as `chronaxis can decode`, see [Exporting decoded CAN frames to CSV](frame-decode.md). |
| `chronaxis.DecodeResult` | [DecodeResult](public-api/DecodeResult.md#api-DecodeResult): Returned by `decode_can_files`: the paths of the value tables, the signal list and the record, and the record content `details`. |

<a id="批量任务"></a>
## Batch execution

| Public name | Reference and purpose |
|---|---|
| `chronaxis.BatchPlan` | [BatchPlan](public-api/BatchPlan.md#api-BatchPlan): Stores batch options and independent jobs. Jobs reference a configuration path or a loaded analysis plan. Keep one continuous session in one job. |
| `chronaxis.BatchJob` | [BatchJob](public-api/BatchJob.md#api-BatchJob): Declares one independent analysis. Continuous files belonging to the same session go in this job's single plan. |
| `chronaxis.BatchJobResult` | [BatchJobResult](public-api/BatchJobResult.md#api-BatchJobResult): Stores the final status of a job. A close failure after publication still means failed, with the published path retained. |
| `chronaxis.BatchReport` | [BatchReport](public-api/BatchReport.md#api-BatchReport): Lists results in original job order. Numerical tables remain in each job directory; values from separate jobs are not added together. |
| `chronaxis.BatchRunner` | [BatchRunner](public-api/BatchRunner.md#api-BatchRunner): Uses process_count to select analysis workers. Each run creates and reclaims its workers; plans and state are not cached across batches. |
| `chronaxis.load_batch_plan` | [load_batch_plan](public-api/load_batch_plan.md#api-load_batch_plan): Loads a batch JSON/YAML file and returns a BatchPlan; configuration errors report their location. |
| `chronaxis.run_batch` | [run_batch](public-api/run_batch.md#api-run_batch): Runs the batch and publishes its report. |

<a id="业务预设"></a>
## High-performance integrator

| Public entry | When to use it |
|---|---|
| [chronaxis.fast.run](public-api/fast.run.md) | Same-frame per-message accumulation; include the time factor in an energy formula. See [the integrator guide](fast-energy.md). |
| [chronaxis.fast.batch.run_batch](public-api/fast.batch.run_batch.md) | Apply that calculation to independent files with optional compatible totals. |

Import these entries with `from chronaxis.fast import run` and `from chronaxis.fast.batch import run_batch`.

## Custom analysis operators

Import `ExtensionRegistry`, `FunctionSpec`, `ReductionSpec` and `TransformSpec` from `chronaxis.extensions`.

| Public entry | When to use it |
|---|---|
| [ExtensionRegistry](public-api/ExtensionRegistry.md) | Pass the same registry when loading and running a plan. |
| [FunctionSpec](public-api/FunctionSpec.md) | Register an element-wise expression function. |
| [ReductionSpec](public-api/ReductionSpec.md) | Register a statistic over the rows in one scope. |
| [TransformSpec](public-api/TransformSpec.md) | Register a time-window calculation. |

Complete contracts and examples are in [custom analysis operators](host-extensions.md).

## Task presets

| Public name | Reference and purpose |
|---|---|
| `chronaxis.PresetSpec` | [PresetSpec](public-api/PresetSpec.md#api-PresetSpec): Stores a preset instance name, task type, template version, role-to-signal bindings, and business parameters. from_dict creates an immutable declaration. |
| `chronaxis.PlanFragment` | [PlanFragment](public-api/PlanFragment.md#api-PlanFragment): Stores the public nodes generated by a preset, without sources, runners, or actual samples. |
| `chronaxis.build_preset` | [build_preset](public-api/build_preset.md#api-build_preset): Validates a v1 preset and expands public declarations, without I/O or numerical analysis. |
| `chronaxis.resolve_preset_roles` | [resolve_preset_roles](public-api/resolve_preset_roles.md#api-resolve_preset_roles): First uses explicit role_bindings. For unassigned roles, uses semantic_id and semantic_contract_version to find the unique signal satisfying each role. |

<a id="时间转换"></a>
## Time conversion

| Public name | Reference and purpose |
|---|---|
| `chronaxis.TimeConversion` | [TimeConversion](public-api/TimeConversion.md#api-TimeConversion): Returned by `convert_time`: the converted integer nanoseconds (`time_ns`) and input-precision information such as `precision_limited`. |
| `chronaxis.TimeOverflowError` | [TimeOverflowError](public-api/TimeOverflowError.md#api-TimeOverflowError): Rejects time coordinates, shifted coordinates, or nonnegative spans outside int64. |
| `chronaxis.checked_add_ns` | [checked_add_ns](public-api/checked_add_ns.md#api-checked_add_ns): Adds a fixed offset to one nanosecond coordinate and checks that the result remains in int64. |
| `chronaxis.convert_time` | [convert_time](public-api/convert_time.md#api-convert_time): Converts an explicitly specified time unit to nanoseconds, rounding the final result to nearest, ties to even. |
| `chronaxis.parse_datetime_ns` | [parse_datetime_ns](public-api/parse_datetime_ns.md#api-parse_datetime_ns): Converts a complete ISO date/time to integer UTC nanoseconds, preserving sub-microsecond fractions. |
| `chronaxis.parse_duration` | [parse_duration](public-api/parse_duration.md#api-parse_duration): Parses a nonnegative duration with a unit, including an explicit zero duration. |
| `chronaxis.shift_times_reference` | [shift_times_reference](public-api/shift_times_reference.md#api-shift_times_reference): Adds a fixed offset to each integer-nanosecond time and checks for overflow. This is a reference implementation for development checks; ordinary analyses do not need it. |
| `chronaxis.time_deltas_reference` | [time_deltas_reference](public-api/time_deltas_reference.md#api-time_deltas_reference): Calculates adjacent spans in nondecreasing integer timestamps, allowing different samples at the same time. This is a reference implementation for development checks; ordinary analyses do not need it. |

<a id="功能与配置关联"></a>
## Related features and configuration

| Configuration or task | Guide | Main API |
|---|---|---|
| Configuration files and shared definitions | [Configuration](configuration.md), [Shared definitions](imports.md) | `load_analysis_plan`, `AnalysisPlan.from_dict` |
| Events, windows, and calculations | [Rules](rules.md), [Windows](windows.md), [Calculations](calculations.md) | `AnalysisRunner.run`, `AnalysisResult` iterators |
| Independent batch jobs | [Batch execution](batch.md) | `load_batch_plan`, `run_batch` |
| Preset role resolution and generation | [Presets](presets.md) | `PresetSpec`, `resolve_preset_roles`, `build_preset` |
| Time units and dates | [Time and result quality](concepts.md) | `parse_duration`, `convert_time`, `parse_datetime_ns` |

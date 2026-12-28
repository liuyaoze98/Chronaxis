# chronaxis.RunMetadata

Import this object from `chronaxis`. This page lists its direct public members and necessary construction/context protocols. See the [module reference](../../reference/chronaxis.results.manifest.md) for internal implementation (Chinese implementation reference).

Return to the [public API index](../api.md). Linked parameter types lead to their definitions. Check required fields, defaults, return values, and exceptions before use.

## Members

- [`RunMetadata`](#api-RunMetadata)
- [`RunMetadata.estimated_bytes`](#api-RunMetadata-estimated_bytes)
- [`RunMetadata.to_dict`](#api-RunMetadata-to_dict)

<a id="api-RunMetadata"></a>
## `RunMetadata`

Stores run identity, actual backend, time interpretation, and diagnostic summaries. Normally read it from an open AnalysisResult.metadata rather than constructing it yourself. Detailed source models are optional and have content only when a caller supplies actual reading details. The public AnalysisRunner currently leaves can_sources and text_can_sources empty; this neither means no CAN files were read nor proves a DBC was validated. See to_dict below for summary and detailed serialization.

```python
RunMetadata(run_id: str, input_identity: str | None, plan_hash: str, backend: str, config_version: int, source_time_interpretation: str, session_boundaries: tuple[tuple[str, int, int], ...], started_at: str, mapping_hashes: tuple[str, ...] = (), dbc_hashes: tuple[str, ...] = (), parsing_policy: str = 'decoded-results', dependency_versions: tuple[tuple[str, str], ...] = (), limitations: tuple[str, ...] = (), software_version: str = <factory>, device_label: str = 'pending', signal_bindings: tuple[chronaxis.core.binding.SignalDefinition, ...] = (), preset_bindings: tuple[chronaxis.results.binding_metadata.PresetBindingMetadata, ...] = (), can_sources: tuple[chronaxis.results.can_metadata.CANSourceMetadata, ...] = (), session_ids: tuple[str, ...] = (), text_can_sources: tuple[chronaxis.results.text_can_metadata.TextCANSourceMetadata, ...] = (), threshold_durations: tuple[chronaxis.results.threshold_metadata.SummaryThresholdDuration, ...] = (), detailed_diagnostics: bool = False, retain_work: bool = False, input_diagnostics: tuple[chronaxis.results.input_diagnostics.InputDiagnostic, ...] = (), trace_requested: bool = False, integrity_diagnostics: bool = False, frame_format_notices: tuple[tuple[str, chronaxis.results.can_metadata.CANFrameFormatNotice], ...] = (), analysis_outcome: chronaxis.results.analysis_outcome.AnalysisOutcome | None = None, aggregation_definitions: tuple = (), process_count: int = 1, worker_process_count: int = 0, selection_origins: tuple[tuple[str, str], ...] = (), file_merge_notes: tuple[str, ...] = (), transition_times: tuple[tuple[str, int, bool, bool, int | None], ...] = (), time_condition_notes: tuple[str, ...] = (), frame_edits: tuple[dict, ...] = (), frame_protection: tuple[dict, ...] = (), event_report: object = None) -> None
```

### Properties and data fields

| Name | Type | Required | Default | Purpose, choices, and effect |
|---|---|---|---|---|
|`run_id`|str|Yes|No default|Unique run identity associated with published manifests and resource records.|
|`input_identity`|str &#124; None|Yes|No default|Trace summary for actual input reading. None means no such summary was supplied, not that content was verified.|
|`plan_hash`|str|Yes|No default|SHA-256 identity of plan declarations. Actual backend overrides are recorded separately.|
|`backend`|str|Yes|No default|Actual backend: reference or numpy. Recorded from effective runner settings; callers normally do not construct this result field.|
|`config_version`|int|Yes|No default|Analysis configuration structure version: native integer 4. This is not the software or preset version. Boolean values and other versions are rejected.|
|`source_time_interpretation`|str|Yes|No default|Description of source time coordinates, units, and conversion conventions.|
|`session_boundaries`|tuple[tuple[str, int, int], ...]|Yes|No default|Actual (session_id, start_ns, end_ns) tuples. Times are integer nanoseconds with half-open ranges. An empty tuple means boundaries were not established, not an observed zero-duration session.|
|`started_at`|str|Yes|No default|Runner-generated timezone-aware ISO 8601 run start, e.g. 2026-10-27T19:00:00+08:00. This is not the first sample timestamp.|
|`mapping_hashes`|tuple[str, ...]|No|()|Recorded mapping-identity digests; empty when not applicable. Empty does not mean verified.|
|`dbc_hashes`|tuple[str, ...]|No|()|Recorded DBC digests; empty when not applicable.|
|`parsing_policy`|str|No|'decoded-results'|Name of the parsing/access policy used.|
|`dependency_versions`|tuple[tuple[str, str], ...]|No|()|Recorded (name, version) dependency tuples.|
|`limitations`|tuple[str, ...]|No|()|Known limitations for this run, retained in published metadata.|
|`software_version`|str|No|调用 software_version() 生成|Software release version; omission uses the current source checkout or installed package version. Separate from design and configuration versions. An explicitly supplied historical version is preserved.|
|`device_label`|str|No|'pending'|Actual content-origin device label; do not infer home/work from a file path.|
|`signal_bindings`|tuple[[SignalDefinition](../../reference/chronaxis.core.binding.md#api-SignalDefinition), ...]|No|()|Complete signal definitions for the run, without samples or input rows.|
|`preset_bindings`|tuple[[PresetBindingMetadata](../../reference/chronaxis.results.binding_metadata.md#api-PresetBindingMetadata), ...]|No|()|Original preset versions and resolved roles.|
|`can_sources`|tuple[[CANSourceMetadata](../../reference/chronaxis.results.can_metadata.md#api-CANSourceMetadata), ...]|No|()|Tuple of CANSourceMetadata. Each item can describe sclicer-functions-v1 single-BLF source name, original/DBC paths, channel, frame count, endpoints, and unit checks. Supplied explicitly by a RunMetadata caller; public AnalysisRunner does not populate it. Default () means details were not supplied, not that CAN input was absent. Check nonempty before reading metadata.can_sources[0].source or .frame_count.|
|`session_ids`|tuple[str, ...]|No|()|Explicit session identities when no time range was requested; does not fabricate boundaries.|
|`text_can_sources`|tuple[[TextCANSourceMetadata](../../reference/chronaxis.results.text_can_metadata.md#api-TextCANSourceMetadata), ...]|No|()|Tuple of TextCANSourceMetadata, describing can-text-v1 source, inputs (path, parser, offset_ns), DBC digests, record counts, and observation times. Explicitly caller-supplied; public AnalysisRunner does not populate it. Default () means details were not supplied. Check nonempty before reading metadata.text_can_sources[0].inputs or .record_count; an empty tuple does not establish empty input.|
|`threshold_durations`|tuple[[SummaryThresholdDuration](../../reference/chronaxis.results.threshold_metadata.md#api-SummaryThresholdDuration), ...]|No|()|Threshold-preset duration summaries. Each SummaryThresholdDuration has preset_id, rule_id, value, unit, and status. A partial value counts only known seconds, not a complete total. Empty when no such preset applies.|
|`detailed_diagnostics`|bool|No|False|Whether extra detailed fields are serialized in the manifest: True includes applicable detail, False uses summaries. This result-model field cannot be edited to retroactively perform missing analysis.|
|`retain_work`|bool|No|False|Explicit request to retain work files; false by default.|
|`input_diagnostics`|tuple[[InputDiagnostic](../../reference/chronaxis.results.input_diagnostics.md#api-InputDiagnostic), ...]|No|()|Requested information about inputs needed in this run.|
|`trace_requested`|bool|No|False|Whether diagnostics.trace was enabled. Actual rows are read through the result trace iterator.|
|`integrity_diagnostics`|bool|No|False|Whether diagnostics.integrity requested input-integrity summaries. Independent of row tracing.|
|`frame_format_notices`|tuple[tuple[str, [CANFrameFormatNotice](../../reference/chronaxis.results.can_metadata.md#api-CANFrameFormatNotice)], ...]|No|()|Verified frame-format differences are always reported, independently of optional diagnostics.|
|`analysis_outcome`|[AnalysisOutcome](../../reference/chronaxis.results.analysis_outcome.md#api-AnalysisOutcome) &#124; None|No|None|AnalysisOutcome accumulated during this run, or None. Reports events, unmet conditions/durations, no observations, or insufficient data per rule, and counts complete/partial/indeterminate calculation rows. None means this path did not supply a summary, not no events; completed means execution finished. No second scan or row trace is performed.|
|`aggregation_definitions`|tuple[[AggregationPlan](../../reference/chronaxis.planning.aggregations.md#api-AggregationPlan), ...]|No|()|The validated [AggregationPlan](../../reference/chronaxis.planning.aggregations.md#api-AggregationPlan) records used by this run. When nonempty, the manifest includes the source, operation, group keys, output unit and participation policy. An empty tuple omits the field during serialization.|
|`process_count`|int|No|1|Effective limit on file worker processes for this run, a positive integer that already includes command-line or Python overrides. It is a limit, not the number of workers that started.|
|`worker_process_count`|int|No|0|Number of file worker processes that actually started and completed reading or calculation, between 0 and `process_count`; 0 means everything ran in the main process.|
|`selection_origins`|tuple[tuple[str, str], ...]|No|()|Duration rules referenced by event-scoped calculations, each as a (rule name, onset or confirmed) tuple giving the actual start of statistics; empty when no such rule exists. In the manifest it is written as an object from rule name to origin.|
|`file_merge_notes`|tuple[str, ...]|No|()|Notes and warnings on how the files were joined in time in this run: why they were read in order when file_merge was left out, how far move_to_follow moved each file, per-file offsets added for relative-time ASC volumes, and so on, one sentence each; an empty tuple when there is nothing to report.|
|`transition_times`|tuple[tuple[str, int, bool, bool, int &#124; None], ...]|No|()|One entry per transition rule: a (rule name, nanoseconds the jump is after the start of the event, whether the result is a span, whether it detects a lost frame, nanoseconds the last update is before the jump or None) tuple; empty when there is no transition rule. In the manifest it is written as an object from rule name to these time differences.|
|`event_report`|object|No|None|Facts needed to write the event report when it was requested (time ranges of the input files and rule descriptions); None when it was not requested. Used only to write the report; not written to the manifest JSON.|
|`time_condition_notes`|tuple[str, ...]|No|()|One line per time comparison in a rule condition (TIME-COND-01): the comparison as written and the analysis time it was converted to, for example "base: time >= 2026-07-03 15:59:13 -> 7 s on the analysis time axis"; for time_of_day, when the written time of day occurs within the data (up to the first 4 times), or that it does not occur, is true all day or is never true. Empty when no rule compares a time; written to the manifest when not empty.|
|`frame_edits`|tuple[dict, ...]|No|()|One entry per edit in the raw frame export (CAN-TOOLS-03): edit (its number), where, text, when, and frames with hit, changed, unchanged, other_branch, not_only_if, too_short, overridden, first_ns and last_ns (edits whose values change over time or use apply also have the entries of the conversion record, such as outside_table, clamped, max_rounding and written), plus an optional table (the table files used) and note; the counts are the same as the conversion command gives. Empty when the export has no edits; written to the manifest when not empty.|
|`frame_protection`|tuple[dict, ...]|No|()|One entry per message listed in protection when fix_counter_checksum is on (CAN-TOOLS-03): protection (its number), where, text, message, algorithm, frames with frames, renumbered, recalculated, short, checked, mismatched, counted and gaps, and warning (set when more than half of the checksums in the source file do not match the algorithm, otherwise None). Empty when counters and checksums are not corrected; written to the manifest when not empty.|

<a id="api-RunMetadata-estimated_bytes"></a>
### `RunMetadata.estimated_bytes`

Estimates metadata and temporary-object cost before asdict/JSON copying.

```python
RunMetadata.estimated_bytes() -> int
```

Parameters: no explicit arguments.


#### Parameter notes

None.

#### Returns

The expected number of bytes for converting the metadata to a dictionary, rounded up rather than down, used to reserve memory budget beforehand.

#### Raises

None expected; types have already been validated.

Return type: int。

<a id="api-RunMetadata-to_dict"></a>
### `RunMetadata.to_dict`

Returns independent JSON-compatible metadata. The caller must reserve estimated_bytes before copying.

```python
RunMetadata.to_dict() -> dict
```

Parameters: no explicit arguments.


#### Parameter notes

None.

#### Returns

A dictionary that can be written as JSON directly. By default (detailed_diagnostics false) it contains only the run summary and the applicable optional summaries; even when signal bindings, preset bindings or CAN source details exist, those keys are omitted. With true, the detailed content is expanded, and empty optional details are still omitted. The keys for both cases are listed in [Run manifest](../results.md#metadata-output).

#### Raises

No expected exception; the caller must account for estimated_bytes before copying.

Return type: dict。

## Source locations

- [`src/chronaxis/results/manifest.py:29`](../../../../src/chronaxis/results/manifest.py#L29) — line number in the Chronaxis 0.7.0 source.
- [`src/chronaxis/results/manifest.py:246`](../../../../src/chronaxis/results/manifest.py#L246) — line number in the Chronaxis 0.7.0 source.
- [`src/chronaxis/results/manifest.py:268`](../../../../src/chronaxis/results/manifest.py#L268) — line number in the Chronaxis 0.7.0 source.

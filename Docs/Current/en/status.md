<a id="支持范围与限制"></a>

# Supported features and requirements

This manual describes Chronaxis 0.7.0. Analysis configurations must use the integer `config_version: 4`. This version supports automatic unit conversion, statistics, rolling calculations and rates of change. Follow [Installation](installation.md) to install the matching version (PyPI recommended) before running the examples, and read the [upgrade notes](../../Release/release-notes-0.7.0.en.md) when moving from an earlier version. YAML suits hand-written plans; JSON is also supported.

One continuous ASC, BLF or MF4 source can use an explicit reading/decoding process limit and stable time merging. See [continuous-file multiprocessing](continuous-files.md) for support and resource limits.

| Area | Supported scope |
|---|---|
| Inputs | In-memory records, decoded-signal CSV, measured signals in MDF 2 to 4, and BLF, ASC, MF4 (MDF 4) and raw CAN CSV with DBC. See [sources](inputs.md) for file, channel and format requirements. |
| Analysis | Expressions, sustained conditions, edges, hysteresis, debouncing, start/end activities, window deltas, request/response matching, event windows, statistics, integration and per-message accumulation; rule conditions can include time (after a moment, seconds after the recording started, a time of day), see [Time in rules](rules.md#rule-time-conditions). |
| Version 4 additions | Automatic unit conversion, conditional expressions, lookups, variance, quantiles, result aggregation, rolling statistics and rates of change. See [Expressions](expressions.md), [Statistics](calculations.md) and [Temporal calculations](temporal-transforms.md). |
| Same-frame accumulation | Fast run supports volumes in one ASC/BLF source, with configured parallel reading, decoding and current-message evaluation, followed by ordered main-process accumulation. Fast batch is for independent trials. See [High-performance integrator](fast-energy.md). |
| Execution | Python API and CLI; `reference` and `numpy` calculation implementations; independent batch tasks; managed memory and temporary-storage budgets. |
| Outputs | CSV or JSONL summaries, run manifests, an [HTML report](html-report.md) written by default (for every kind of task; an analysis report has an event timeline and the signal curves around the events), optional contributions/input provenance, signal CSV, signal MF4 and CAN message exports (ASC, BLF, MF4, CSV); frame exports can edit frames by signal: the value can be fixed or change over time from a table of points, a table file, a built-in wave or another signal, and can be added to or multiplied with the original; also only in the activities of a rule or the segments of a window, and correct counters and checksums (8-bit checksums, algorithms sum_xor_ff, sum, xor and crc8); see [Editing frames by signal](frame-edit.md). |
| CAN tools | `chronaxis can` commands without analysis: converting log files (between ASC, BLF, MF4 and CSV, cutting, filtering, merging, pieces, and [editing frames by signal](frame-edit.md)), see [Converting CAN log files](frame-convert.md); frame-by-frame comparison, see [Comparing two CAN log files](frame-compare.md); exporting decoded frames to CSV with a DBC, see [Exporting decoded CAN frames to CSV](frame-decode.md), or to MF4, see [Writing decoded values to MF4](mdf-files.md#mdf-decode). |
| MDF and MF4 checks | Reading and writing were checked with files written by this software and with a second, independent byte-by-byte reader; not yet with files from other measurement programs or loggers. Unsupported layouts are listed in [Reading and writing MDF and MF4 files](mdf-files.md). |
| Configuration tools | Templates, YAML/JSON conversion, standalone configuration export, one level of shared definitions, field origins. |
| Environment | Python `>=3.12,<3.16` (3.14 and 3.15 tested on Windows only); Windows, and Linux with the required process/filesystem capabilities. The actual review environments and untested platform combinations are listed in [Installation](installation.md). Results are closed before timestamped publication without overwrite; the completion manifest is published last. See [result publication](results.md#result-publication). |

<a id="需要自行确认的条件"></a>
## Information needed from your data

Establish time synchronization, signal units and direction, measurement location, validity periods and engineering thresholds.

Loading a configuration does not read business messages. If signal `dtype`, `unit`, `period` or enum `choices` are omitted, the relevant rules may obtain them from DBC. Supply `frame_id` and `signal`; channel can be omitted only when unique. Standard/extended and CAN/FD flags can be determined automatically when there is one candidate; otherwise specify them. See [signal binding](signals.md) and [sources](inputs.md). DBC metadata does not validate recorded content. Synthetic examples demonstrate calculations, not a particular device's business results.

Memory budgets cover managed resources, not the entire Python process. Parallel tasks and the NumPy implementation should be measured on your actual workload rather than assumed faster for every input.

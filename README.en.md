# Chronaxis

[简体中文](README.md) | **English**

[Repository](https://github.com/liuyaoze98/Chronaxis) · [Issues](https://github.com/liuyaoze98/Chronaxis/issues)

## Why Chronaxis was started

Engineering data analysis often involves repeating similar work: processing another set of logs, adjusting a condition, or recalculating a metric for a particular process. As vehicle variants, test projects, and file formats accumulate, separate scripts tend to duplicate reading and calculation logic, making analysis rules harder to reuse and maintain.

Chronaxis aims to bring log reading, condition filtering, and metric calculation into a reusable Python library. Engineers can describe analysis tasks through configuration, and developers can integrate the same workflows into existing applications, reducing the need to write new scripts whenever data or analysis rules change.

## Intended applications

The project originated from automotive and battery test analysis. Its intended applications include summarizing test results, investigating faults, comparing test batches, and calculating metrics after automated tests. As input formats and analysis methods expand, the project also aims to apply these methods to test data from other equipment.

## Current capabilities

- Find intervals where conditions remain true, such as current exceeding a specified value for one minute.
- Detect when alarms start and clear, match requests with responses, and identify timeouts.
- Calculate integrals, durations, and statistics over selected intervals, or compare values before and after events.
- Analyze consecutive log files as one recording; run independent tests separately and summarize their results.
- Export readable result tables and, when requested, raw message segments around events.
- Write an HTML report at the end of every task that opens directly in a browser; the report of an analysis has an event timeline and the signal curves around each event.
- Work on frame files directly, without an analysis configuration: convert formats, cut out time ranges, filter, merge and cut into pieces, compare two files frame by frame, decode with a DBC and export to CSV or MF4, or edit frames by signal (a fixed value, or values that change over time from a table of points, a table file or a wave).
- Run YAML/JSON configurations or integrate through the Python API.

| Input | How it is used |
|---|---|
| BLF, ASC, MF4, raw-message CSV | Decode signals with the corresponding DBC; raw-message CSV also requires column and format declarations |
| MDF and MF4 signals recorded by measurement programs | Write the channel names; no DBC required |
| Decoded-signal CSV | Configure time and signal columns; no DBC required |
| In-memory data | Pass signal values and timestamps already held by your program through the Python API |

## Installation and environment

This source tree and its documentation correspond to **0.7.0**. Use **Python 3.12 to 3.15** (3.14 and 3.15 tested on Windows only). The commands below use Windows; Linux process and filesystem requirements are described in the [installation guide](Docs/Current/en/installation.md). Interfaces and configuration may still change during 0.x; see the [version policy](Docs/Release/versioning.md) and read the [release notes](Docs/Release/release-notes-0.7.0.en.md) before upgrading.

Create an isolated environment and install this version from PyPI:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install "chronaxis==0.7.0"
.\.venv\Scripts\python.exe -m chronaxis --help
```

To install from the matching source tree, use `python -m pip install .` in the directory containing `pyproject.toml`. The package includes the complete Markdown user manual and the AI guide: `python -m chronaxis manual` prints the manual home page path and `python -m chronaxis guide` prints the AI guide path. Open them directly and run their examples.

If you have a wheel for this version, use its actual file path in this installation command instead:

```powershell
.\.venv\Scripts\python.exe -m pip install ".\chronaxis-0.7.0-py3-none-any.whl"
```

Installation automatically includes the dependencies needed for CAN reading, DBC decoding, and other features. For offline installation, prepare the dependency packages in advance; see the [installation guide](Docs/Current/en/installation.md).

## Quick start: configuration

This example uses the repository's **synthetic ASC and DBC files** to calculate energy. It first finds intervals where the state equals `0x2` and current is at least `10A` continuously for more than `60s`, then integrates current times voltage over each qualifying interval and converts the result to `kWh`.

The configuration and data are included with the source:

| File | Purpose |
|---|---|
| [conditional-energy.yaml](Docs/Current/examples/conditional-energy.yaml) | Complete configuration with signal bindings, conditions, duration threshold, and integration |
| [part-1.asc](Docs/Current/examples/data/can/conditional-energy/part-1.asc), [part-2.asc](Docs/Current/examples/data/can/conditional-energy/part-2.asc) | Two consecutive log files |
| [signals.dbc](Docs/Current/examples/data/can/conditional-energy/signals.dbc) | Matching signal definitions |

Keep the source directory structure and run from the repository root:

```powershell
.\.venv\Scripts\python.exe -m chronaxis validate Docs/Current/examples/conditional-energy.yaml
.\.venv\Scripts\python.exe -m chronaxis run Docs/Current/examples/conditional-energy.yaml --output result-cli
```

`result-cli` can be reused; each publication uses timestamped filenames. Command-line paths are relative to the working directory; data paths inside a configuration are relative to that configuration file.

The example produces one qualifying event. The key columns in `result-cli/event_results_<timestamp>.csv` are shown below:

| Start (s) | End (s) | energy_kwh (kWh) | energy_kwh status |
|---|---|---|---|
| 61 | 122 | 0.06777777777777777 | complete |

The first interval lasts exactly 60 seconds and is excluded. The second spans both files and lasts 61 seconds. Its power is 4000 W, giving `4000 × 61 ÷ 3600000` kWh. Integration includes the first 60 seconds of the qualifying interval.

For your own logs, adjust the signal bindings, conditions, and time settings to match your DBC and analysis goal. See the [full tutorial](Docs/Current/en/conditional-energy.md) for instructions and output details.

## Quick start: Python API

This code runs the same task with the same configuration. Save it as `example_energy.py` at the repository root and run it using the virtual environment above. `result-python` can also be reused.

```python
from contextlib import closing
from chronaxis import AnalysisRunner, load_analysis_plan

if __name__ == "__main__":
    plan = load_analysis_plan("Docs/Current/examples/conditional-energy.yaml")
    with AnalysisRunner().run(plan) as result:
        with closing(result.iter_calculations()) as rows:
            for row in rows:
                print(row.calculation_id, row.value, row.unit, row.status)
        result.write("result-python")
```

Run:

```powershell
.\.venv\Scripts\python.exe example_energy.py
```

It prints the `energy_kwh` value, unit, and status, and writes the same results as the command-line example. Keep the `if __name__ == "__main__":` block, which is required to start the analysis on Windows. See the [Python API guide](Docs/Current/en/api-usage.md) and [public API reference](Docs/Current/en/api.md).

## Commands and documentation

Append these commands to `python -m chronaxis`; add `--help` for their arguments.

| Command | Purpose |
|---|---|
| `config init --list` | List available example scenarios |
| `validate` / `explain` | Validate configuration / explain dependencies and execution settings |
| `inspect` | Show what a frame file or signal table holds: start and end times, frame counts per message, and how several files join |
| `run` | Run one analysis and write results |
| `batch run` | Run independent analysis tasks |
| `can convert` / `can compare` / `can decode` | Work on frame files without analysis: convert and edit / compare two files frame by frame / decode and export to CSV |
| `config resolve` / `config origins` | Inspect expanded configuration / where definitions originate |
| `guide` | Show the directly readable AI guide path; use `--language en` for English |
| `manual` | Show the bundled Markdown user manual home page path; use `--language en` for English |

- [Online HTML manual](https://liuyaoze98.github.io/Chronaxis/en/): configuration, execution, and result interpretation. The [source manual](Docs/Current/en/index.md) is also readable locally.
- [Configuration guide](Docs/Current/en/configuration.md) and [complete field reference](Docs/Current/en/reference/configuration-schema.md).
- [Source AI guide](Docs/AI/en/README.md): read directly and find task examples, APIs, and fields without exporting first.
- [Independent batch tasks](Docs/Current/en/batch.md) and [results](Docs/Current/en/results.md).
- Frame tools: [converting CAN log files](Docs/Current/en/frame-convert.md), [comparing two CAN log files frame by frame](Docs/Current/en/frame-compare.md), [exporting decoded frames to CSV](Docs/Current/en/frame-decode.md) and [editing frames by signal](Docs/Current/en/frame-edit.md).
- [Reading and writing MDF and MF4 files](Docs/Current/en/mdf-files.md) and the [HTML report](Docs/Current/en/html-report.md).
- [Version policy](Docs/Release/versioning.md), [distribution scope](Docs/Release/distribution.md), and [third-party notices](Docs/Release/third-party.md).

## Feedback and contributing

Send questions and suggestions to [work@liuyaoze.com](mailto:work@liuyaoze.com) or [GitHub Issues](https://github.com/liuyaoze98/Chronaxis/issues). When reporting a problem, include the package version, Python and OS versions, a minimal configuration, reproduction steps, and the expected and actual results.

Contributors can start with the [public test commands](Docs/Release/distribution.md) and [documentation maintenance guide](Docs/Current/en/maintenance.md). See the [dependency security notes](Docs/Release/security.md) for known dependency issues.

## AI tools disclosure

Chronaxis was developed using Codex and Claude (Claude Code). Workbuddy and Trae CN were used to test how AI interprets the project's documentation and usage instructions.

## License and maintainer

Chronaxis is licensed under the [MIT License](LICENSE). It is maintained by **liuyaoze**, who can be contacted at [work@liuyaoze.com](mailto:work@liuyaoze.com). Third-party dependencies and bundled resources remain subject to their respective licenses.

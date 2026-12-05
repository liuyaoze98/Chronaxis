# Chronaxis 0.2.0

[简体中文](release-notes-0.2.0.md)

> These notes describe the changes since 0.1.0, what to change when upgrading, the measured effect of the AI guide changes, installation, and the verified support boundaries.

This version corrects how dates and times are handled when reading CAN logs and exporting original frames, following the Vector *ASC Logging Format Specification* v1.4.6, and improves the bundled AI guide. Several of these changes are incompatible, so this release is 0.2.0 under the [version policy](versioning.md): before upgrading from 0.1.0, check your configurations and any programs that read exported files against the next section. Analysis plans still use the integer `config_version: 4`. Interfaces and configuration may still change during 0.x; incompatible changes are listed with migration steps in the release notes.

## What to change before upgrading

|Change|Effect|What to do|
|---|---|---|
|BLF read with `time_type: absolute` requires `time.timezone`|A BLF file header records the recording device's local time without a timezone. 0.1.0 treated it as UTC and ran without a timezone, so a BLF and an ASC of the same recording differed by the timezone's hours (8 hours for UTC+8). This version no longer guesses: validation fails when `time.timezone` is missing, and an invalid header (for example all zeros) is also an error.|Write the timezone of the recording device, for example `+08:00`. To get the same results as 0.1.0, write `UTC`. For a file whose header is invalid, write `start` in its `paths` file item.|
|Exported ASC follows the specification; exported BLF headers use local time|0.1.0 wrote only a `base` header and no date line in exported ASC: relative-time sources lost their date, and absolute-time sources had row times written as seconds since 1970. Exported BLF headers were written as UTC. This version writes back the original local date and time: ASC files get a date line (English, 12-hour clock with 3-digit milliseconds), `base hex  timestamps absolute`, `no internal events logged`, and a single trigger block, with row times counted from the date line using 6 or 9 decimals and CR+LF line endings; BLF headers get the original local time.|Update programs that parse exported files for the new format; Chronaxis and python-can both read the dates back. To shift all written times, use `output_offset`.|
|`capture_date` is rejected when the source already has a date|0.1.0 required `capture_date` for BLF exports, but BLF sources already carry a date, so the date was added twice, for example exporting to the year 2083 without an error. This version exports BLF sources directly and keeps the original date. `capture_date` on a pure BLF source fails validation; on a dated ASC it fails at run time.|Remove `capture_date` from such export configurations, together with any `output_offset` written to compensate for it. `capture_date` is only for sources without a date.|
|Whole-session frame exports include the last record|0.1.0 excluded the end of the export range, so whole-session (`scope: session`) exports always missed the frames at the last time. This version exports up to and including the last record. When an explicit `dataset.domain` end is not later than the last record, the range still includes its start and excludes its end; window exports and resampling grids are unchanged. The minimal export example in the manual now has 4 frames instead of 3.|Adjust programs that check the exported frame count for the extra last frame. To keep the 0.1.0 range, write a `dataset.domain` end that is not later than the last record.|
|Row times in ASC files with several trigger blocks|The specification defines `timestamps absolute` as seconds since the start of measurement. 0.1.0 instead treated every trigger block as restarting at zero, so files written to the specification gained the gap between blocks: a record at 10.5 s was read as 20.5 s. This version checks both interpretations against each block's start time and uses the closer one; when they are equally close, it follows the specification.|Usually nothing. If you know a file restarts timing in each block and want to force the 0.1.0 interpretation, write `trigger_block_time: block` in `sources[].reader`; to force the specification, write `measurement`.|

## Other changes

- ASC reading accepts German date lines (such as `date Fre Okt 23 14:05:40.123 2026`) and dates without a weekday. Lower-case directions `rx`/`tx` made 0.1.0 reject the whole file; they are now accepted, and exports still write `Rx`/`Tx`.
- File items of default ASC/BLF and `can_asc` sources may state `start`, the starting date and time of a file whose header is invalid or that has no date.
- Dated split files read with relative time still need `offset` to align them; the error now suggests a value calculated from the dates.
- Frame exports default `source_time_reference` to `auto`. A source mixing files with and without dates is an error that suggests writing `start` or using `epoch`. If written times would go backwards, the export fails and no file is published. The export manifest records how written times were determined.
- BLF times pass through python-can as floating-point numbers and may be off by less than 1 microsecond (93 ns measured). The manual states this limitation.
- The Chinese and English manuals, AI guides, API reference and example results are updated.

Of the 78 bundled examples, only the 4 that export frames changed: file headers follow the specification, row times use 6 decimals, and the minimal export example has 4 frames instead of 3. All other example results are the same as in 0.1.0. This version changes time parsing in ASC and BLF reading and was not re-benchmarked.

## Effect of the AI guide changes

This version rewrites the entry of the bundled AI guide. The README now opens with a "read this first" section that puts the following up front:

- How to work: find the matching task with `lookup.py`, then run `validate` and `run`.
- Rules to follow: keep the user's meaning; ask when facts are missing; do not infer status codes from data patterns; fix only what an error reports.
- Time and date rules, and how to read results.

The workflow table of requirements to keep gains a row for "status codes and their business meaning", and the English topic's ASC date link now points to the bundled English page. No existing guide content was removed.

To measure the effect, we prepared 10 tasks on synthetic data, covering conditional energy, time alignment, split files, frame export and a missing code table, among others. Each task ran 3 times. The AI worked in an isolated environment with only the installed package, wrote its own configuration, ran it, and submitted an answer; an independent environment then reran the submitted configuration to check the result. Results with the smaller model deepseek-flash:

|Material|Passed|Severe errors|Mean tool calls|Mean time|Mean cumulative tokens|
|---|---|---|---|---|---|
|No guide|24/30|2|48.8|120 s|1.94 M|
|Guide before the changes|29/30|1|32.9|90 s|1.04 M|
|Guide in this version|30/30|0|31.5|69 s|0.80 M|

- Compared with the earlier guide, passes rose from 29/30 to 30/30 and severe errors fell from 1 run to 0; mean time and cumulative tokens both fell by about 23%.
- In the task with a missing code table, all 3 runs with this guide first pointed out the missing information instead of guessing which value means charging; with the earlier guide, 1 run guessed and reported a number.
- Compared with no guide, this guide passed 6 more runs, with about 35% fewer tool calls and about 59% fewer cumulative tokens.
- A top model (Claude Sonnet) passed 30/30 on the same tasks even without the guide; with the earlier guide, its tool calls and time each fell by about 30%.

"Guide before the changes" means the 0.1.0 guide plus this version's time-handling updates. Limitations: only two models were tested, and all data is synthetic, so the results do not describe real logs. The "before" and "this version" groups were not run interleaved at the same time, and run times vary by about 20 s with service load, so read the time difference as an approximate size.

## Not yet verified

- Exported ASC and BLF files have not been checked by hand in CANoe/CANalyzer for their displayed times; they were checked by reading them back with Chronaxis and python-can.
- Verified only on Windows with Python 3.12.

## Platform and dependency scope

Unchanged from 0.1.0: Python `>=3.12,<3.14`; NumPy `>=1.26.3,<2.6` on Python 3.12 and `>=2.1,<2.6` on Python 3.13; cantools `>=39.4.3,<46`; jsonschema `>=4.25.1,<4.27`. See [Installation](../Current/en/installation.md) for other dependencies and [constraints](../../requirements/README.md) for exact environment snapshots. Linux worker and publication requirements still follow [Installation](../Current/en/installation.md).

## Install this version

Install this version from PyPI in a new environment and check your workload:

```powershell
py -3.12 -m venv .venv-020
.\.venv-020\Scripts\python.exe -m pip install "chronaxis==0.2.0"
.\.venv-020\Scripts\python.exe -m pip check
.\.venv-020\Scripts\python.exe -m chronaxis guide --language en
.\.venv-020\Scripts\python.exe -m chronaxis manual --language en
```

After upgrading, run `python -m chronaxis validate <configuration file>` on your own configurations first. If it reports that BLF needs `time.timezone` or that `capture_date` is not allowed, change it as described above before running the analysis.

Maintainer: liuyaoze, work@liuyaoze.com.

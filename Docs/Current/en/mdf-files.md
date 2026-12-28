# Reading and Writing MDF and MF4 Files

MDF is the recording format of many automotive measurement programs. Files of version 4 usually end in `.mf4`; the older versions 2 and 3 usually end in `.mdf` or `.dat`. Chronaxis reads and writes these files itself, without other software or further Python packages:

|What you want to do|What to use|
|---|---|
|See what a file contains|[`chronaxis inspect`](#mdf-inspect)|
|Analyze, convert, decode or compare CAN frames stored in MF4|Write the path as for BLF and ASC; see [CAN frames in MF4](#mdf-frames)|
|Analyze physical quantities recorded by a measurement program (speed, voltage and so on)|`source_type: signal_mdf` in the source; see [Measured signals in the file](#mdf-signals)|
|Turn ASC or BLF into MF4, or MF4 into ASC or BLF|[`chronaxis can convert`](#mdf-convert)|
|Write the values decoded from frames with a DBC to MF4|`decoded_mf4` of [`chronaxis can decode`](#mdf-decode)|
|Write the signals of an analysis to MF4|[`outputs.signal_mf4`](#mdf-export) in the analysis configuration|

Every example in this chapter can be run as written: open a terminal in the [manual's examples folder](installation.md#find-examples); the bundled data is in `data/can/signals` and is synthetic. In the output, `<examples>` stands for the actual path of that folder, and names such as `<mf4-result>` stand for the folder that was written.

> **Not checked yet**: reading and writing follow the published description of the format and were checked with files written by this software and with a second, independent byte-by-byte reader. They have not been checked with files from other measurement programs or loggers. The first time you read a file from elsewhere, look at its channels, times and units with `inspect`, then compare a few values with the original program. A layout that is not understood is reported as an error with its place in the file; nothing is guessed.

<a id="mdf-inspect"></a>
## Look at what the file contains first

An MDF file can hold two entirely different things. Find out which before writing a configuration:

- **CAN frames**: each record is one frame with a channel, an ID and data bytes. A DBC is needed to get physical quantities. This is the same kind of data as in BLF and ASC files.
- **Measured signals**: each channel already is a physical quantity, for example `VehSpd` in `km/h`. This is the same kind of data as a [signal CSV](inputs.md); no DBC is needed.

`chronaxis inspect` says which it is. The bundled `vehicle_signals.mf4` holds measured signals:

<!-- convert-run -->
```powershell
chronaxis inspect data/can/signals/vehicle_signals.mf4
```

<!-- convert-output -->
```text
File: <examples>\data\can\signals\vehicle_signals.mf4
  MDF 4.10 measurement file: 6 groups, 14 channels
  Recorded time: 2026-07-03 15:59:06.000 ~ 15:59:09.500
  Date reference: 2026-07-03 15:59:06 (MDF header start time, local time without a zone)
  Analysis time (relative): 1783094346 ~ 1783094349.5 s; write domain and offset in the config with this time
  Group 1 CAN1.BMS_Status: 5 records, 1783094346 ~ 1783094349.5 s, usually every 1000.0 ms
  - PackVoltage: V, float64
  - PackCurrent: A, float64
  - Mode: no unit, int64, has a value table
  - Temp: degC, float64
  - BMS_Counter: no unit, int64
  - BMS_Checksum: no unit, int64
  Group 2 CAN1.VCU1: 7 records, 1783094346.25 ~ 1783094349.25 s, usually every 500.0 ms
  - VehSpd: km/h, float64
  - Torque: Nm, float64
  - VCU_Counter: no unit, int64
  - VCU_Checksum: no unit, int64
  Group 3 CAN1.MuxMsg: 4 records, 1783094346.1 ~ 1783094349.1 s, usually every 1000.0 ms
  - Page: no unit, int64
  Group 4 CAN1.MuxMsg.Page=0: 2 records, 1783094346.1 ~ 1783094348.1 s, usually every 2000.0 ms
  - ValueA: no unit, int64
  Group 5 CAN1.MuxMsg.Page=1: 1 record, 1783094347.1 ~ 1783094347.1 s
  - ValueB: no unit, float64
  Group 6 CAN1.FloatMsg: 2 records, 1783094346.2 ~ 1783094348.2 s, usually every 2000.0 ms
  - F32: no unit, float64
```

How to read it:

- Channels are listed by **group**; the channels of one group are sampled at the same times. In `Group 2 CAN1.VCU1`, 2 is the group number and `CAN1.VCU1` is the group name; a configuration may use either.
- After the group name come the number of records, the first and last time, and the sampling interval (`usually every 500.0 ms`).
- After each channel come its unit and type. `no unit` means the file gives no unit; `has a value table` means the file stores state texts (for example 1 is Charging), so the channel can be used directly as a [state signal](#mdf-state).
- `cannot be used` after a channel is followed by the reason, for example a conversion written as a text formula.

For a file with CAN frames the output is the same as for BLF and ASC: the first line reads `MF4, 22 records: data frames 22, ...`, followed by the channels, the message IDs and their periods; adding `--dbc 1=vehicle.dbc` also lists the signals. If a file holds both, both parts are listed.

<a id="mdf-frames"></a>
## CAN frames in MF4

`.mf4` can be written wherever BLF and ASC can, without `source_type`:

```yaml
sources:                        # the input sources
  - paths: vehicle.mf4          # an MF4 with CAN frames; may share one list with BLF and ASC files
    dbc_by_channel:             # the DBC of each channel; keys are channel numbers as text
      '1': vehicle.dbc          # decode the frames of channel 1 with this DBC
signals:                        # the signals to use, written exactly as for BLF and ASC
  - name: speed                 # signal name, used in expressions below
    field:                      # choose the message and the signal
      frame_id: '0x2AE'         # message ID
      signal: VehSpd            # signal name in the DBC
    valid_for: 1s               # how long one value may be used
```

Put these two parts into an analysis configuration in place of its `sources` and `signals`. The [conversion command below](#mdf-convert) makes `vehicle.mf4` from the bundled `vehicle.asc`. What the other chapters say about "BLF and ASC", for example [how recording volumes are joined](continuous-files.md#file-merge), reading with several processes, or times in conditions, also applies to MF4.

When the path is a folder, its `.mf4` and `.mdf` files are found. Files ending in `.dat` are read only when the source says `source_type: can_mdf`, because other programs use that extension too. Only version 4 can record CAN frames in the standard way; versions 2 and 3 hold no CAN frames, and reading one suggests `signal_mdf` instead.

The [high-performance integrator](fast-energy.md) (`chronaxis fast`) reads only ASC and BLF, not MF4; the normal `chronaxis run` has no such limit.

Reading MF4 differs from reading BLF in a few points:

- **Times are exact to the nanosecond.** Times in MF4 are whole nanoseconds and are kept as they are; BLF times pass through fractional seconds in an analysis and can differ by less than 1 microsecond. The last digits of an integral can therefore differ between the same recording stored as BLF and as MF4.
- **Files whose header has the world time (UTC) but no time zone**, as many loggers write them: dates and times are shown and converted in UTC, 8 hours behind Beijing time. `inspect` writes `UTC` after the date reference, and a conversion adds a note. For local time write `time: {time_type: absolute, timezone: "+08:00"}` with your own zone in the source (a conversion then needs a [configuration file](frame-convert.md#convert-config)); `time` and `time_of_day` in rules and the dates written are then local.
- **Files without channel numbers**: a single CAN bus counts as channel 1; with several buses an error lists their names, and no number is guessed.
- **Frames without a direction** count as received.
- **Unsorted files**: to write quickly, loggers often mix several kinds of records. Such files can be read directly; a record may be written up to 10 seconds later than its place in time. Beyond that an error is reported; sort the file with the recording software first.
- **Files that were not closed properly** (for example after a power loss): as much as possible is read, and a note says how much was lost.

Records of other buses such as LIN and FlexRay are not read; `inspect` lists their names and record counts in a `Not read` line.

<a id="mdf-signals"></a>
## Measured signals in the file

Physical quantities recorded by a measurement program need no DBC: write `source_type: signal_mdf` in the source and the channel name in the signal's `field`. The example below computes the distance driven from the bundled `vehicle_signals.mf4` and finds the time range of charging. The complete configuration is [input-mdf-minimal.yaml](../examples/input-mdf-minimal.yaml):

```yaml
config_version: 4                               # version of the configuration format; always 4
dataset:                                        # name of this analysis
  name: mdf_example                             # written to the results to tell runs apart
sources:                                        # the input sources
  - source_type: signal_mdf                     # the file holds measured signals, not CAN frames; the same for MDF 2, 3 and 4
    paths: data/can/signals/vehicle_signals.mf4 # input file; relative to the folder of this configuration file
signals:                                        # the signals to use
  - name: speed                                 # signal name, used in expressions below
    field: VehSpd                               # channel name in the file, same upper and lower case; unit and type come from the file
    valid_for: 1s                               # how long one sample may be used; this group is sampled every 0.5 s
  - name: mode                                  # the second signal
    field:                                      # name the group too when several groups have a channel of this name
      group: CAN1.BMS_Status                    # group name, or the group number listed by inspect
      channel: Mode                             # channel name
    dtype: enum                                 # use it as a state signal; the state texts come from the file
    valid_for: 1500ms                           # this group is sampled every 1 s
rules:                                          # the events to find
  - name: charging                              # event name
    rule_type: condition_duration               # the condition holds for some time
    condition: 'mode == "Charging"'             # the state text is Charging
    minimum_duration: 0s                        # no minimum duration
    duration_comparison: '>='                   # a duration equal to or above the value counts
    selection_origin: onset                     # counted from when the condition starts to hold
calculations:                                   # the results to calculate
  - name: distance                              # result name
    operation: integral                         # integrate over time
    expr: speed                                 # the integral of speed is the distance
    unit: m                                     # convert the result to meters
```

```powershell
chronaxis run input-mdf-minimal.yaml --output mdf-result
```

Two tables are written. The session result table `session_results_<run time>.csv`:

|distance (m)|distance status|distance note|
|---|---|---|
|31.947916666666668|partial|only the valid part counted (valid coverage 92.85%); missing|

The event result table `event_results_<run time>.csv`:

|Event no.|Rule|Start (s)|Confirmed (s)|End (s)|Status|Note|
|---|---|---|---|---|---|---|
|1|charging|1783094347|1783094347|1783094348|ended| |

- **Distance**: the speed is sampled every 0.5 s from 0.25 s on: 35.25, 35.30 and so on to 35.55 km/h. Each value is used until the next sample, the last one until the end of the file at 3.5 s. The sum is 0.5×(35.25+35.30+35.35+35.40+35.45+35.50)+0.25×35.55=115.0125 km/h·s, and dividing by 3.6 gives 31.95 m.
- **`partial`**: there is no speed in the first 0.25 s, so the result covers only the part with values (92.85%). This is not a fault; to start where the values start, give the start in [dataset.domain](dataset.md).
- **Charging**: `mode` becomes Charging (1) at second 1 and Ready (2) at second 2, so the activity lasts from second 1 to second 2. The times in the table are seconds since 1970-01-01; 1783094346 is 2026-07-03 15:59:06 from the file header.

### Where units, types and state texts come from

`unit`, `dtype` and `choices` can be left out; they are then taken from the channel description in the file:

|In the file|What is used|
|---|---|
|A unit is given|That unit; common spellings (`km/h`, `°C`, `1/min` and so on) take part in unit conversion|
|The unit is `-`|No dimension, the same as `1`|
|No unit is given|`unknown`; converting it is an error, so write `unit` yourself|
|An integer without conversion|`int64`; `uint64` for unsigned 64-bit numbers|
|A decimal number, or a conversion with factor or formula|`float64`; the value is the converted physical quantity|
|A table of state texts|Used as a number by default; with `dtype: enum` the state texts of the file are used, see the next section|
|Stored as text|Write `dtype: enum` and `choices` listing the texts to use, for example `choices: [["ON", "on"], ["OFF", "off"]]`|

A `unit`, `dtype` or `choices` written in the configuration takes precedence. When several files are read, the unit and the state texts of a channel must be the same in all of them; otherwise an error is reported.

Checking a configuration (`chronaxis validate`) also opens the first file to read the channel descriptions, so a wrong channel name is found at that point; no data is read.

`valid_for` (or `period`) is required: the file does not say how long a value may be used. 1.5 to 3 times the sampling interval is common; `inspect` shows the interval after `usually every`.

<a id="mdf-state"></a>
### State channels

A channel with a table of state texts can be used in two ways:

- With `dtype: enum`, the value is the state text and the condition reads `mode == "Charging"`.
- Without `dtype`, the value is a number and the condition reads `mode == 1`; `mode == "Charging"` works too and is turned into the number with the table in the file.

Samples marked as invalid in the file count as missing; the previous value is not kept. The [automatic exclusion of invalid codes](signals.md#signal-dbc-invalid) for DBC signals is not used for measured signals: when a number itself means invalid (for example 255) and the file does not mark it, exclude it with [`invalid_values` or `valid_range`](signals.md#signal-invalid-values).

<a id="mdf-files-time"></a>
### Several files and time

- Several files are read in the order of the start times in their headers; the order in which you write them does not matter. Overlapping times are an error. A file without a start time can only be read alone, or with a start time given as [`start`](inputs.md#file-start) in `paths`.
- Relative times (the default) are seconds since midnight local time on 1970-01-01, the numbers in the `Analysis time` line of `inspect`. To count from another zero, write `time.offset`.
- With absolute times (`time_type: absolute`), MDF 4 files usually hold the world time in the header, and `time.timezone` can be left out; if the header gives a time zone and the configuration another one, an error is reported. For MDF 2 and 3, and for headers with local time only (`local time without a zone` in `inspect`), write `time.timezone` with the time zone of the recording device.
- The time of a channel must be in seconds; groups without a time channel cannot be used.

<a id="mdf-convert"></a>
## Converting to and from MF4

[`chronaxis can convert`](frame-convert.md) with `--format mf4` writes MF4, and `.mf4` as input is read. Cutting ranges, filtering, merging and editing work as usual.

<!-- convert-run -->
```powershell
chronaxis can convert data/can/signals/vehicle.asc --format mf4 --name vehicle --output mf4-result
```

<!-- convert-output -->
```text
converted      1 source file -> 1 MF4 file
output folder  <mf4-result>
  vehicle.mf4  22 frames  2026-07-03 15:59:06.000 ~ 15:59:09.500
record         <mf4-result>\conversion_record_20261228_091317_973077.txt
html report    <mf4-result>\conversion_report_20261228_091317_973077.html
file order     merge_by_time (frames sorted by recorded time)
```

- The file written is MDF 4.1, sorted by time and compressed, with times exact to the nanosecond. Data frames, CAN FD frames, remote frames and error frames each form a group.
- Without `--format`, MF4 is written when all inputs are MF4; with a mix of formats it is required.
- MF4 needs a date. To convert an ASC without a date line, give the file a [`start`](inputs.md#file-start) in a conversion configuration; otherwise the error is `The source has no date, so MF4 export needs capture_date`.
- The start time in the header is kept to the millisecond. The time zone is taken from `timezone` in the configuration, then from the input MF4; if neither gives one, UTC is written for MF4 input, and the time is marked as local time for ASC and BLF input.
- Frames with the same time but of different kinds (for example a data frame and an error frame) are ordered by kind when the MF4 is read back, so their original order is not guaranteed. The order within one kind is kept.
- The file records when it was converted, so converting the same input twice does not give byte-for-byte equal files; the frames are the same. To check the content, use [`chronaxis can compare`](frame-compare.md) with one file on each side; the formats may differ.

[Frame export](can-exports.md) in an analysis configuration also accepts `format: mf4`.

<a id="mdf-decode"></a>
## Writing decoded values to MF4

In a [`chronaxis can decode`](frame-decode.md) configuration, write `decoded_mf4` in place of `decoded_csv` to get one MF4 file whose curves can be viewed in a measurement program. The bundled `data/can/signals/decode-mf4.yaml`:

```yaml
sources:                         # the frame files to decode; exactly one source
  - paths: vehicle.asc           # input file; ASC, BLF or MF4, relative to the folder of this configuration file
    dbc_by_channel:              # the DBC of each channel; keys are channel numbers as text
      '1': vehicle.dbc           # decode the frames of channel 1 with this DBC
outputs:                         # what to write
  decoded_mf4:                   # write the decoded values as MF4; only one of this and decoded_csv
    name: vehicle_signals        # output file name without extension
```

<!-- convert-run -->
```powershell
chronaxis can decode data/can/signals/decode-mf4.yaml --output decode-mf4-result
```

<!-- convert-output -->
```text
decoded         22 frames read, 18 decoded -> 14 signals in 1 MF4 file
output folder   <decode-mf4-result>
  vehicle_signals.mf4  6 groups, 21 records, 7,832 bytes  2026-07-03 15:59:06.000 ~ 15:59:09.500
record          <decode-mf4-result>\decode_record_20261228_091319_679629.txt
html report     <decode-mf4-result>\decode_report_20261228_091319_679629.html
not in the DBC  3 frames of messages not in the DBC (0x700 on channel 1: 1, 0x7E8 on channel 1: 2)
no DBC          1 frame on channels without a DBC
short frames    1 frame shorter than the DBC; the signals in the bytes that are there were taken (BMS_Status: 1)
mux pages       1 frame with a multiplexer page not in the DBC; the multiplexer was taken, the signals of the other pages have no value in these frames (MuxMsg: 1)
```

- Each message forms a group named `CAN<channel>.<message name>`; each page of a multiplexed message forms its own group, for example `CAN1.MuxMsg.Page=0`.
- The raw codes are stored together with the factor, offset and value table of the DBC, and measurement programs show the converted values and state texts. There is therefore no `values` option; the date is in the file header, so there is no `datetime` option either.
- Signals that a short frame does not reach are marked invalid, not written as 0.
- No signal list is written: units, conversions and state texts are in the file. One file is written however many signals there are.
- `messages`, `signals`, `filter`, `ranges` and the rest are written as for [`decoded_csv`](frame-decode.md#decode-fields).
- The file size depends on the compression library that comes with Python: the output above is from Python 3.12; Python 3.14 and 3.15 write the same content in 7,840 bytes.

The file can be read back for analysis with `signal_mdf`; the [example above](#mdf-signals) reads this very file.

<a id="mdf-export"></a>
## Writing the signals of an analysis to MF4

Write `signal_mf4` under `outputs` in the analysis configuration and list the signal names. It is written like [`signal_csv`](signal-exports.md), and both may be used together. Add this part to the end of `input-mdf-minimal.yaml` above:

```yaml
outputs:                      # further data to export
  signal_mf4:                 # write signals to one MF4 file
    signals: [speed, mode]    # names of the signals to export, as defined in signals
```

After the run, `exports_<run time>/export-00000000/` in the result folder holds a `signals.mf4` with one group per signal. `inspect` shows:

```text
  MDF 4.10 measurement file: 2 groups, 2 channels
  Recorded time: 2026-07-03 15:59:06.000 ~ 15:59:09.500
  Group 1 speed: 7 records, 1783094346.25 ~ 1783094349.25 s, usually every 500.0 ms
  - speed: km/h, float64
  Group 2 mode: 5 records, 1783094346 ~ 1783094349.5 s, usually every 1000.0 ms
  - mode: no unit, int64, has a value table
```

|Field of signal_mf4|Type|Required|Default|Meaning|
|---|---|---|---|---|
|signals|List of strings|Yes|None|The signals to export, by the names defined in `signals`|
|scope|String or mapping|No|`session`|The time range: `session` is the whole session; `{window: window name}` exports [event windows](windows.md), see [shared scopes](exports.md#export-scope)|
|resampling|Mapping|No|No resampling|Interpolate on an even time grid, written as [signal_csv.resampling](signal-exports.md)|

- The values are those used in the analysis: units and signs are already converted, and invalid values are marked invalid. For signals with `resampling`, grid points without a value are marked invalid.
- An export of the whole session runs up to the last record and writes the samples at that instant too, like `signal_csv`: the last sample of `mode` at 3.5 s is included, so there are 5 records (no state could be read at that sample, so it is marked invalid). When the end written in `dataset.domain` is no later than the last record, the end is excluded.
- A signal that never had a value is not written to the file; its name is listed under `without_values` in `manifest.json` in the same folder.
- The [high-performance integrator](fast-energy.md) (`chronaxis fast`) neither writes this file nor reads MF4.

<a id="mdf-errors"></a>
## Common errors

|Error|Cause|What to do|
|---|---|---|
|`this file holds no CAN frames; if it holds measured signals, write source_type: signal_mdf`|A file with measured signals was read as CAN frames|Add `source_type: signal_mdf` to the source and write channel names in `field`|
|`channel ... is in several groups (...)`|Several groups have this channel|Write `field: {group: group name or number, channel: channel name}` as suggested|
|`there is no channel ...; similar names: ...`|The channel name is wrong, or its upper and lower case differs|Use the name as listed by `inspect`|
|`the CAN channel numbers are not recorded, and there are several CAN buses`|The file holds several CAN buses without channel numbers|Export again from the recording software with channel numbers|
|`the records of group ... were written more than 10 s late`|The mixed records are too far apart|Sort the file with the recording software first|
|`time goes backwards in group ...`|The time within one group goes back|Check the file in the measurement program and save it again|
|`the file has no start date, so it cannot be put in order with the other files`|Some of several files have no start time|Give it a `start` in `paths`, or analyze it alone|
|`this MDF 3 file was not closed properly, which is only supported for MDF 4`|A version 3 recording was not finished properly|Open it once in the recording software and save it|
|`the data is compressed with ... (MDF 4.3), which is not supported`|A compression method added in version 4.3 is used|Save it again with deflate compression or without compression|

## Not supported yet

- The compression methods added in MDF 4.3; channels that hold a whole array (for example radar points), and data stored by column.
- Channels whose conversion is a text formula.
- State tables that name every single bit (for example fault words): the whole number is read and not split into texts; `inspect` says so after the channel.
- Text channels of varying length; text of fixed length can be used.
- Writing LIN or FlexRay frames to MF4.

An unsupported layout is reported as an error that says which kind it is; no unchecked value is given.

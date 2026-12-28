# Exporting Decoded CAN Frames to CSV

`chronaxis can decode` decodes the frames of ASC, BLF, MF4 or raw frame CSV files with a DBC and writes the values of the signals into one CSV file that Excel or other tools open directly. It only decodes: there are no signal definitions, rules or calculations to write, and the frame files are not changed. To view curves in a measurement program, write `decoded_mf4` in place of `decoded_csv` to get one MF4 file; see [Writing decoded values to MF4](mdf-files.md#mdf-decode). This chapter describes the CSV.

Typical uses:

- Seeing what some signals actually were in a recording, for example to check the factors, offsets and value tables in a DBC, or to hand the numbers to a colleague who does not use this software.
- After editing frames, decoding the file before and after the edit to compare them; see [Editing frames by signal](frame-edit.md).
- Exporting a signal as a table, changing the numbers in Excel and writing them back into the frame file; see [Writing a changed table back into the frames](#decode-back).
- Reading a quantity that is not in the DBC (for example two bytes of a diagnostic reply) directly by bytes and bits; see [Reading by bytes and bits](#decode-bits).

To find time ranges by a condition, integrate, calculate statistics, or get a table on an even time grid, use an analysis configuration; its signal values are written by [signal CSV export](signal-exports.md). How the two compare:

| |`chronaxis can decode`|`outputs.signal_csv` of an analysis configuration|
|---|---|---|
|What you write|A conversion configuration: the source, the DBC, and which messages or signals to export|An analysis configuration: first give each signal a name and a validity in `signals`, then list the signal names to export|
|Which signals|All signals of the chosen messages, or a few chosen signals, without defining each one|The signals defined in `signals`|
|Table layout|Each signal has its own pair of columns (seconds, value); row n is the signal's n-th value, so the signals' rows do not line up|See [signal CSV export](signal-exports.md)|
|Even time grid|No|`resampling` interpolates on a grid|
|Values|Each value taken from a frame, as it is; physical values exact in decimal, for example `401.2`|Floating-point values of the analysis|

Every example in this chapter can be run as written: open a terminal in the [manual's examples folder](installation.md#find-examples); the bundled data is in `data/can/signals`. `vehicle.dbc` has four messages: BMS_Status (`0x1E5`: voltage, current, mode, temperature, counter, checksum), VCU1 (`0x2AE`: speed, torque, counter, checksum), MuxMsg (`0x3E8`, multiplexed) and FloatMsg (`0x3E9`, single-precision float). `vehicle.asc` holds 22 frames over 4 seconds, with the date line 2026-07-03 15:59:06: BMS_Status once a second with the voltage starting at 401.2 V and rising 0.1 V per frame, plus a short frame of only 4 bytes at 3.5 s; VCU1 every 0.5 s with the speed starting at 35.25 km/h and rising 0.05 per frame; and `0x700` and `0x7E8`, which are not in the DBC, plus one `0x1E5` frame on channel 2. All of this is synthetic data, made for explanation only. In the example output, `<result-folder>` and `<examples>` stand for the actual absolute paths.

<a id="decode-minimal"></a>
## Minimal configuration: all messages

The bundled `data/can/signals/decode.yaml` gives only the input file, the DBC and the output file name:

```yaml
sources:                         # the frame files to decode; exactly one source
  - paths: vehicle.asc           # input files, folders or wildcards; relative to this configuration file
    dbc_by_channel:              # the DBC of each channel; keys are channel numbers as text
      '1': vehicle.dbc           # decode the frames of channel 1 with this DBC
outputs:                         # what to write
  decoded_csv:                   # write the decoded values as CSV; run with chronaxis can decode
    name: vehicle                # output file name without extension; the signal list is vehicle_signals.csv
```

When nothing says which messages to export, all signals of all messages that the DBC defines and the file contains are exported. Run:

<!-- convert-run -->
```powershell
chronaxis can decode data/can/signals/decode.yaml --output result-folder
```

The terminal shows:

<!-- convert-output -->
```text
decoded         22 frames read, 18 decoded -> 14 signals in 1 CSV file
output folder   <result-folder>
  vehicle.csv  7 rows, 28 columns, 1,472 bytes  2026-07-03 15:59:06.000 ~ 15:59:09.500
signal list     <result-folder>\vehicle_signals.csv
record          <result-folder>\decode_record_20261228_091226_158583.txt
html report     <result-folder>\decode_report_20261228_091226_158583.html
not in the DBC  3 frames of messages not in the DBC (0x700 on channel 1: 1, 0x7E8 on channel 1: 2)
no DBC          1 frame on channels without a DBC
short frames    1 frame shorter than the DBC; the signals in the bytes that are there were taken (BMS_Status: 1)
mux pages       1 frame with a multiplexer page not in the DBC; the multiplexer was taken, the signals of the other pages have no value in these frames (MuxMsg: 1)
temporary       1,008 bytes used while decoding, deleted
```

The result folder holds four files: the exported table `vehicle.csv`, the signal list `vehicle_signals.csv`, the record `decode_record_<time suffix>.txt`, and `decode_report_<time suffix>.html`, the [HTML report](html-report.md) with the content of the record laid out as a page for a browser (`--no-report` leaves it out). The exported table:

<!-- convert-file: vehicle.csv -->
```text
seconds,"PackVoltage(1,BMS_Status,vehicle.dbc)",seconds,"PackCurrent(1,BMS_Status,vehicle.dbc)",seconds,"Mode(1,BMS_Status,vehicle.dbc)",seconds,"Temp(1,BMS_Status,vehicle.dbc)",seconds,"BMS_Counter(1,BMS_Status,vehicle.dbc)",seconds,"BMS_Checksum(1,BMS_Status,vehicle.dbc)",seconds,"VehSpd(1,VCU1,vehicle.dbc)",seconds,"Torque(1,VCU1,vehicle.dbc)",seconds,"VCU_Counter(1,VCU1,vehicle.dbc)",seconds,"VCU_Checksum(1,VCU1,vehicle.dbc)",seconds,"Page(1,MuxMsg,vehicle.dbc)",seconds,"ValueA(1,MuxMsg,vehicle.dbc)",seconds,"ValueB(1,MuxMsg,vehicle.dbc)",seconds,"F32(1,FloatMsg,vehicle.dbc)"
0.000000,401.2,0.000000,-12.5,0.000000,0,0.000000,25,0.000000,0,0.000000,145,0.250000,35.25,0.250000,-100,0.250000,0,0.250000,86,0.100000,0,0.100000,4660,1.100000,200,0.200000,1.5
1.000000,401.3,1.000000,-12.5,1.000000,1,1.000000,25,1.000000,1,1.000000,142,0.750000,35.3,0.750000,-100,0.750000,1,0.750000,80,1.100000,1,2.100000,4661,,,2.200000,-0.25
2.000000,401.4,2.000000,-12.5,2.000000,2,2.000000,25,2.000000,2,2.000000,139,1.250000,35.35,1.250000,-100,1.250000,2,1.250000,74,2.100000,0,,,,,,
3.000000,401.5,3.000000,-12.5,3.000000,7,3.000000,25,3.000000,3,3.000000,132,1.750000,35.4,1.750000,-100,1.750000,3,1.750000,68,3.100000,2,,,,,,
3.500000,401.2,3.500000,-12.5,,,,,,,,,2.250000,35.45,2.250000,-100,2.250000,4,2.250000,62,,,,,,,,
,,,,,,,,,,,,2.750000,35.5,2.750000,-100,2.750000,5,2.750000,56,,,,,,,,
,,,,,,,,,,,,3.250000,35.55,3.250000,-100,3.250000,6,3.250000,50,,,,,,,,
```

<a id="decode-table"></a>
## What the table looks like

- **Each signal has two columns of its own**: `seconds` is when the value was taken, and the next column is the value. Row n is the n-th value of that signal, so the rows of different signals do not line up: VCU1 comes every 0.5 s and the speed has 7 rows; BMS_Status comes once a second and the voltage has only 5 rows, with empty cells below. An empty cell means that signal has no more values; it is not 0.
- **The header of a value column** is `signal(channel,message,DBC file)`, for example `PackVoltage(1,BMS_Status,vehicle.dbc)`; signals with the same name on different channels or in different messages stay apart. When raw codes are exported ([`values: raw`](#decode-values)), it ends in `raw`: `PackVoltage(1,BMS_Status,vehicle.dbc,raw)`. The header contains commas, so it is in double quotes as CSV requires; Excel does not show the quotes.
- **Columns are ordered** by channel, message ID and the order of the signals in the DBC.
- **Seconds** have 6 decimal places, the same as the line times written when converting to ASC: counted from the date line of the file (15:59:06 here), and from the date line of the first volume when there are several. When a recorded time is finer than a microsecond, the seconds are written to the nanosecond (9 decimal places). For dates and times, write [`datetime: true`](#decode-choose).
- **Physical values** are calculated exactly from the decimal factor and offset in the DBC and written as the shortest number: the voltage is `401.2`, not `401.20000000000005`, and whole numbers have no decimal point (torque `-100`). Single-precision float signals are written as the shortest number in single precision, for example `1.5` and `-0.25`.
- **Multiplexing**: `Page` of MuxMsg is the multiplexer; `ValueA` is only in frames where `Page` is 0, and `ValueB` only where it is 1. Frames of another branch give no value, so `ValueA` has values only at 0.1 and 2.1 s. The frame at 3.1 s has `Page` 2, a page the DBC does not have: `Page` is written as 2 as usual, `ValueA` and `ValueB` have no value in that frame, and the summary counts the frame.
- **Short frames**: the BMS_Status frame at 3.5 s has only 4 bytes. The voltage and current, which lie in those 4 bytes, are taken as usual; mode, temperature, counter and checksum have no value in that frame.
- The files are UTF-8 with a BOM, so Excel opens them without garbled text.

<a id="decode-signals-table"></a>
## The signal list `<name>_signals.csv`

One row for each exported signal, with where it comes from and how the DBC defines it:

<!-- convert-file: vehicle_signals.csv -->
```text
column,channel,message,frame_id,signal,dbc,unit,factor,offset,minimum,maximum,value_table,value_count,file
"PackVoltage(1,BMS_Status,vehicle.dbc)",1,BMS_Status,0x1E5,PackVoltage,vehicle.dbc,V,0.1,0,0,6553.5,,5,vehicle.csv
"PackCurrent(1,BMS_Status,vehicle.dbc)",1,BMS_Status,0x1E5,PackCurrent,vehicle.dbc,A,0.1,0,-3276.8,3276.7,,5,vehicle.csv
"Mode(1,BMS_Status,vehicle.dbc)",1,BMS_Status,0x1E5,Mode,vehicle.dbc,,1,0,0,15,0=Idle;1=Charging;2=Discharging;15=Invalid,4,vehicle.csv
"Temp(1,BMS_Status,vehicle.dbc)",1,BMS_Status,0x1E5,Temp,vehicle.dbc,degC,1,-40,-40,215,,4,vehicle.csv
"BMS_Counter(1,BMS_Status,vehicle.dbc)",1,BMS_Status,0x1E5,BMS_Counter,vehicle.dbc,,1,0,0,15,,4,vehicle.csv
"BMS_Checksum(1,BMS_Status,vehicle.dbc)",1,BMS_Status,0x1E5,BMS_Checksum,vehicle.dbc,,1,0,0,255,,4,vehicle.csv
"VehSpd(1,VCU1,vehicle.dbc)",1,VCU1,0x2AE,VehSpd,vehicle.dbc,km/h,0.01,0,0,655.35,,7,vehicle.csv
"Torque(1,VCU1,vehicle.dbc)",1,VCU1,0x2AE,Torque,vehicle.dbc,Nm,0.5,0,-1024,1023.5,,7,vehicle.csv
"VCU_Counter(1,VCU1,vehicle.dbc)",1,VCU1,0x2AE,VCU_Counter,vehicle.dbc,,1,0,0,15,,7,vehicle.csv
"VCU_Checksum(1,VCU1,vehicle.dbc)",1,VCU1,0x2AE,VCU_Checksum,vehicle.dbc,,1,0,0,255,,7,vehicle.csv
"Page(1,MuxMsg,vehicle.dbc)",1,MuxMsg,0x3E8,Page,vehicle.dbc,,1,0,0,255,,4,vehicle.csv
"ValueA(1,MuxMsg,vehicle.dbc)",1,MuxMsg,0x3E8,ValueA,vehicle.dbc,,1,0,0,65535,,2,vehicle.csv
"ValueB(1,MuxMsg,vehicle.dbc)",1,MuxMsg,0x3E8,ValueB,vehicle.dbc,,2,0,0,510,,1,vehicle.csv
"F32(1,FloatMsg,vehicle.dbc)",1,FloatMsg,0x3E9,F32,vehicle.dbc,,1,0,,,,2,vehicle.csv
```

|Column|Meaning|
|---|---|
|`column`|The header of this signal in the exported table|
|`channel`, `message`, `frame_id`, `signal`|Channel, message name, message ID, signal name; `message` is empty for bits signals|
|`dbc`|DBC file name; `bits` for bits signals|
|`unit`, `factor`, `offset`, `minimum`, `maximum`|Unit, factor, offset, minimum and maximum in the DBC; empty when not given|
|`value_table`|The DBC value table of the signal, as `code=text` sorted by code and separated by semicolons|
|`value_count`|How many values this signal has, which is its number of rows in the exported table|
|`file`|Which file the signal is in; differs per signal when [the table is split](#decode-split)|

A signal that never got a value is listed only in the signal list (`value_count` 0) and has no columns in the exported table.

<a id="decode-summary"></a>
## Terminal summary and decode record

The first line of the summary gives how many frames were read and decoded, how many signals were exported and into how many files; then one line per file (rows, columns, size, time of the first and last value). The other lines appear only when there are such frames:

|Line|Meaning|
|---|---|
|`not in the DBC`|The message ID is not in the DBC of that channel and is not decoded; the brackets give the frames per channel and message, cut short when long, with the full list in the record|
|`no DBC`|The channel has no DBC and is not decoded; the channel-2 frame in the example|
|`not chosen`|With [`messages` or `signals`](#decode-choose) written: frames of DBC messages that were not chosen|
|`short frames`|Frames shorter than the message length in the DBC: the signals in the bytes that are there are taken|
|`long frames`|Frames longer than the message length in the DBC: decoded as usual, the extra bytes are not read|
|`mux pages`|Frames whose multiplexer value is not in the DBC: the multiplexer is taken, the branch signals have no value in these frames|
|`error frames`, `remote frames`|Error and remote frames carry no data and are not decoded|
|`temporary`|Bytes of temporary storage used while decoding; deleted after the tables are written|

The record holds all of this, plus the input files, the DBC of each channel, how the files were joined and the date line:

<!-- convert-record -->
```text
Chronaxis decode record
created         2026-12-20 01:03:56 +08:00

input           data/can/signals/decode.yaml
source files    1
  1  <examples>\data\can\signals\vehicle.asc
dbc             channel 1: <examples>\data\can\signals\vehicle.dbc

output folder   <result-folder>
values          physical
file order      merge_by_time (frames sorted by recorded time)
date line       2026-07-03 15:59:06.000

frames read     22
decoded         18
not in the DBC  3 frames of messages not in the DBC (0x700 on channel 1: 1, 0x7E8 on channel 1: 2)
no DBC          1 frame on channels without a DBC
short frames    1 frame shorter than the DBC; the signals in the bytes that are there were taken (BMS_Status: 1)
mux pages       1 frame with a multiplexer page not in the DBC; the multiplexer was taken, the signals of the other pages have no value in these frames (MuxMsg: 1)

signals         14 (0 without values)
signal list     vehicle_signals.csv
tables          1
temporary       1,008 bytes
  vehicle.csv
    rows        7
    columns     28
    size        1,472 bytes
    from        2026-07-03 15:59:06.000
    to          2026-07-03 15:59:09.500
```

For programs, add `--json`: at the end one line of JSON is printed instead, with `status`, `output`, `tables` (the exported tables), `signals` (the signal list), `record` (the record path) and `details`, the whole content of the record with times as integer nanoseconds.

<a id="decode-choose"></a>
## Exporting only a few messages or signals

When the DBC has many messages, choose messages with `messages` (all their signals are exported) and pick further signals with `signals`. The bundled `data/can/signals/decode-select.yaml`:

```yaml
sources:                         # the frame files to decode; exactly one source
  - paths: vehicle.asc           # input files, folders or wildcards; relative to this configuration file
    dbc_by_channel:              # the DBC of each channel; keys are channel numbers as text
      '1': vehicle.dbc           # decode the frames of channel 1 with this DBC
outputs:                         # what to write
  decoded_csv:                   # write the decoded values as CSV; run with chronaxis can decode
    name: vcu_mode               # output file name without extension; the signal list is vcu_mode_signals.csv
    messages: ['0x2AE']          # all signals of VCU1 (0x2AE)
    signals:                     # and only these two signals besides
      - frame_id: '0x1E5'        # the BMS_Status message
        signal: Mode             # its Mode signal
      - name: coolant_temp       # name of the bits signal, used as its header
        frame_id: '0x7E8'        # a message not in the DBC, read by bytes and bits
        channel: 1               # channel of the bits signal
        unit: degC               # unit, written into the signal list
        bits:                    # bytes 4 and 5, high byte first; physical = raw x 0.1 - 40
          byte: 4                # starts at byte 4; the first byte is 0
          byte_count: 2          # two bytes long
          byte_order: big_endian # high byte first (Motorola)
          factor: 0.1            # physical = raw x factor + offset
          offset: -40            # physical = raw x factor + offset
    values: choices              # value-table text for signals that have a value table, physical values for the rest
    datetime: true               # one more date-and-time column for each signal
```

<!-- convert-run -->
```powershell
chronaxis can decode data/can/signals/decode-select.yaml --output result-folder
```

<!-- convert-output -->
```text
decoded         22 frames read, 14 decoded -> 6 signals in 1 CSV file
output folder   <result-folder>
  vcu_mode.csv  7 rows, 18 columns, 1,663 bytes  2026-07-03 15:59:06.000 ~ 15:59:09.250
signal list     <result-folder>\vcu_mode_signals.csv
record          <result-folder>\decode_record_20261228_091227_932189.txt
html report     <result-folder>\decode_report_20261228_091227_932189.html
not in the DBC  1 frame of messages not in the DBC (0x700 on channel 1: 1)
no DBC          1 frame on channels without a DBC
not chosen      6 frames of DBC messages not in messages or signals
short frames    1 frame shorter than the DBC; the signals in the bytes that are there were taken (BMS_Status: 1)
temporary       544 bytes used while decoding, deleted
```

<!-- convert-file: vcu_mode.csv -->
```text
seconds,time,"Mode(1,BMS_Status,vehicle.dbc)",seconds,time,"VehSpd(1,VCU1,vehicle.dbc)",seconds,time,"Torque(1,VCU1,vehicle.dbc)",seconds,time,"VCU_Counter(1,VCU1,vehicle.dbc)",seconds,time,"VCU_Checksum(1,VCU1,vehicle.dbc)",seconds,time,"coolant_temp(1,0x7E8,bits)"
0.000000,2026-07-03 15:59:06.000000,Idle,0.250000,2026-07-03 15:59:06.250000,35.25,0.250000,2026-07-03 15:59:06.250000,-100,0.250000,2026-07-03 15:59:06.250000,0,0.250000,2026-07-03 15:59:06.250000,86,0.600000,2026-07-03 15:59:06.600000,85.5
1.000000,2026-07-03 15:59:07.000000,Charging,0.750000,2026-07-03 15:59:06.750000,35.3,0.750000,2026-07-03 15:59:06.750000,-100,0.750000,2026-07-03 15:59:06.750000,1,0.750000,2026-07-03 15:59:06.750000,80,2.600000,2026-07-03 15:59:08.600000,40
2.000000,2026-07-03 15:59:08.000000,Discharging,1.250000,2026-07-03 15:59:07.250000,35.35,1.250000,2026-07-03 15:59:07.250000,-100,1.250000,2026-07-03 15:59:07.250000,2,1.250000,2026-07-03 15:59:07.250000,74,,,
3.000000,2026-07-03 15:59:09.000000,7,1.750000,2026-07-03 15:59:07.750000,35.4,1.750000,2026-07-03 15:59:07.750000,-100,1.750000,2026-07-03 15:59:07.750000,3,1.750000,2026-07-03 15:59:07.750000,68,,,
,,,2.250000,2026-07-03 15:59:08.250000,35.45,2.250000,2026-07-03 15:59:08.250000,-100,2.250000,2026-07-03 15:59:08.250000,4,2.250000,2026-07-03 15:59:08.250000,62,,,
,,,2.750000,2026-07-03 15:59:08.750000,35.5,2.750000,2026-07-03 15:59:08.750000,-100,2.750000,2026-07-03 15:59:08.750000,5,2.750000,2026-07-03 15:59:08.750000,56,,,
,,,3.250000,2026-07-03 15:59:09.250000,35.55,3.250000,2026-07-03 15:59:09.250000,-100,3.250000,2026-07-03 15:59:09.250000,6,3.250000,2026-07-03 15:59:09.250000,50,,,
```

- `messages` and `signals` can be written alone or together; together they export the union, and each signal appears once. The columns are still ordered by channel, message ID and the order in the DBC, not by the order written, so Mode comes before VCU1.
- With `values: choices`, a signal with a value table is written as the text from the table (Mode 0, 1 and 2 as Idle, Charging and Discharging), and as a number when the code is not in the table (the 7 at 3 s).
- With `datetime: true`, each signal gets one more column `time` before its value column, with the local date and time to the microsecond. When the input has no date (an ASC file without a date line, or a raw frame CSV with seconds only), `datetime: true` cannot be written.

<a id="decode-values"></a>
### What the value columns hold (values)

|`values`|What is written|In the example|
|---|---|---|
|`physical` (when left out)|The physical value: code x factor + offset, exact in decimal|voltage `401.2`, temperature `25`, Mode `0`|
|`choices`|Value-table text for signals that have one, a number when the code is not in the table; physical values for the other signals|Mode `Idle`, `Charging`, `7`|
|`raw`|The code, not converted; the header ends in `raw`|voltage `4012`, temperature `65` (25 - (-40))|

Codes that the DBC marks as invalid (such as Mode 15 = Invalid) are written as usual; they do not count as missing values.

<a id="decode-bits"></a>
### Reading by bytes and bits

An item of `signals` with `bits` is a bits signal: the value is read directly by bytes and bits, without the DBC, written the same way as [bits signals in an analysis configuration](signals.md#signal-bits). The position is `byte` with `byte_count` (whole bytes), `byte` with `bit` (one bit or several bits inside one byte) or `start_bit` with `bit_count` (by bits); `byte_order`, `signed`, `factor`, `offset` and `only_if` can be added.

- `name` is required and becomes the header `name(channel,message ID,bits)`, for example `coolant_temp(1,0x7E8,bits)` above, or `coolant_temp(1,0x7E8,bits,raw)` with `values: raw`; bits signals cannot share a name.
- `channel` can be left out when exactly one channel has a DBC; when only bits signals are exported and no channel has a DBC, write it.
- `unit` can be written and goes into the signal list; `valid_for` and `period` are not accepted (they belong to analysis).
- With `only_if`, values are taken only from the frames that satisfy it.
- The message of a bits signal does not have to be in the DBC (`0x7E8` in the example).
- `byte_count` is at most 64. **More than 8 bytes** (in CAN FD frames) are not a number: they are written as hexadecimal bytes separated by spaces, in the order of the frame. Such a position cannot have `byte_order`, `signed`, `factor` or `offset`, and `values` makes no difference to it; its header never gets `raw`.

The next example takes the low 4 bits of byte 1 of `0x700` and bytes 4 to 15 of the CAN FD message `0x123` from the bundled `bytes.asc`:

<!-- convert-run -->
```python
from chronaxis import decode_can_files

signals = [{'name': 'low_bits', 'channel': 1, 'frame_id': '0x700', 'bits': {'byte': 1, 'bit': 0, 'bit_count': 4}},
           {'name': 'payload', 'channel': 1, 'frame_id': '0x123', 'bits': {'byte': 4, 'byte_count': 12}}]
result = decode_can_files(['data/can/signals/bytes.asc'], 'result-folder', name='bytes', signals=signals)
```

<!-- convert-file: bytes.csv -->
```text
seconds,"payload(1,0x123,bits)",seconds,"low_bits(1,0x700,bits)"
0.500000,04 05 06 07 08 09 0A 0B 0C 0D 0E 0F,0.000000,2
1.500000,04 05 06 07 08 09 0A 0B 0C 0D 0E 0F,1.000000,2
2.500000,04 05 06 07 08 09 0A 0B 0C 0D 0E 0F,2.000000,2
3.500000,04 05 06 07 08 09 0A 0B 0C 0D 0E 0F,3.000000,2
```

Byte 1 of `0x700` is `02`, so its low 4 bits are 2; the data of every `0x123` frame are `00 01 ... 0F`, so bytes 4 to 15 are `04` to `0F`.

<a id="decode-back"></a>
## Writing a changed table back into the frames

The exported table (`<name>.csv`) can be used directly as a table file for editing: change the value columns in Excel, then write `table: FILE` in the `edits` of a conversion or analysis configuration, and the changed numbers go back into the frames. All steps, an example and what to watch out for in Excel are in [Editing with a table file](frame-edit.md#edit-table). When exporting, note:

- Export only the signals to change (with `signals` or `messages`). A multiplexer (such as `Page` of MuxMsg) cannot be edited; do not export it, or leave it out with `columns` when writing back.
- A table with any choice of `values` can be written back as it is; the edit does not have to say what the table holds:

|`values` when exporting|The table holds|When writing back|
|---|---|---|
|`physical` (when left out)|physical values|nothing extra|
|`choices`|texts and physical values|nothing extra; the texts are turned into codes by the DBC value table|
|`raw`|raw codes|nothing extra; the program sees the `raw` at the end of the header and reads raw codes|

> When changing a table exported with `raw`, do not delete the `raw` at the end of the headers, or the codes are taken as physical values. Raw-code tables exported by 0.6.0 do not have this mark; to write them back, put `values: raw` in the edit, see [Writing a DBC signal by raw codes](frame-edit.md#edit-values-raw).

- When the input has several volumes and `ranges` cut only a part of a later volume, write `datetime: true`, so that the times still match when the table is written back into the whole recording; see [Several files and the time column](frame-edit.md#edit-table-files).

<a id="decode-fields"></a>
## All fields of the configuration

A decode configuration is written like a [conversion configuration](frame-convert.md#convert-config), with only `decoded_csv` under `outputs`. One configuration writes one kind of output: a configuration with `can_frames` is a conversion configuration and runs with `chronaxis can convert`; writing both is an error.

|Field|Type|Required|When left out|Values and meaning|
|---|---|---|---|---|
|sources|list|yes|—|Exactly one source, written as in a conversion configuration: `paths`, per-file `start`, `offset`, `channel_map`, `time_shift`, `file_merge`, and for raw frame CSV `source_type` and the `reader` column mapping; see [Converting with a configuration file](frame-convert.md#convert-config).|
|sources[].dbc_by_channel|object|yes for DBC signals|no DBC; only bits signals can be exported|The DBC of each channel: keys are channel numbers as text (from 1, counted after `channel_map`), values are DBC file paths (relative to this configuration file). Several channels may be given; a DBC used for several channels is read once.|
|outputs.decoded_csv.name|string|no|the name of the first input file|Output file name without extension; the exported table is `<name>.csv` and the signal list `<name>_signals.csv`.|
|outputs.decoded_csv.messages|list|no|see below|Message IDs (`'0x1E5'` or `485`); all signals of these messages are exported. Each ID must be in the DBC of at least one channel.|
|outputs.decoded_csv.signals|list|no|see below|Further signals. A DBC signal has `frame_id` and `signal`, optionally `channel`; a bits signal has `name`, `frame_id` and `bits`, optionally `channel` and `unit`; see [Reading by bytes and bits](#decode-bits).|
|outputs.decoded_csv.values|string|no|`physical`|`physical`, `choices` or `raw`; see [What the value columns hold](#decode-values). With `raw` the headers end in `raw`.|
|outputs.decoded_csv.datetime|Boolean|no|`false`|`true` adds a date-and-time column `time` for each signal.|
|outputs.decoded_csv.filter|object|no|all frames are read|Read only some frames, by message ID or channel: `ids`, `exclude_ids`, `channels`, written as the [`filter`](frame-convert.md#convert-filter) of a conversion configuration.|
|ranges|list|no|all frames|At most one range `{start, end}`, written as the `ranges` of a conversion configuration, without a name; the start is included and the end is not, judged by the exact times recorded in the file. Seconds count from the date line of the file that holds the first frame written.|
|execution.process_count|positive integer|no|1|At most this many processes read ASC files; `--process-count` on the command line wins.|
|metadata.device_label|string|no|not written|A device label, written into the record.|

When both `messages` and `signals` are left out, all signals of all messages that the DBC defines and the files contain are exported. The command line takes only the configuration file, `--output`, `--process-count` and `--json`; options of the conversion command such as `--range` and `--id` go into the configuration.

<a id="decode-inputs"></a>
## What is shared with conversion configurations

The input part of a decode configuration is the same as for conversion; write these as in the conversion chapter:

- **Several volumes**: write several files or a wildcard in `paths`. By default they are sorted together by recorded time and seconds count from the date line of the first volume; see [Joining files in time](frame-convert.md#convert-file-merge).
- **Only one time range**: write one range with `start` and `end` in `ranges`, as in [Cutting time ranges](frame-convert.md#convert-range); one decode writes one table, so at most one range.
- **Only some frames**: `outputs.decoded_csv.filter`. Unlike `messages`, it removes frames before decoding, and removed frames are not counted in the summary.
- **Files recorded on separate channels**: per-file `channel_map` to change channel numbers and `time_shift` to move times, as in [Merging files recorded on separate channels](frame-convert.md#convert-channels); the keys of `dbc_by_channel` are the channels after the change.
- **Raw frame CSV**: write `source_type: raw_can_csv` and the column mapping; see [Inputs](inputs.md).

<a id="decode-split"></a>
## Splitting files above the Excel limits

An Excel sheet holds at most 1048575 data rows and 16384 columns. A table above that is split into several files on its own; there is no option to write:

- **Too many rows: split by time**. Each file covers one continuous stretch of time with the values of all signals in it. When any signal fills the limit in the current file, the file is cut at that signal's next value; that time and everything after it goes into the next file, and values at the same time are not separated. All files have the same header; a signal without values in a stretch has empty columns. File names get `_p` and a number: `vehicle_p1.csv`, `vehicle_p2.csv`, ...
- **Too many columns: split by signal groups**. The columns of one signal stay together, and the signals of one message stay in one group where possible; a message is split only when it has more signals than a whole group holds. File names get `_g` and a number.
- When both happen, both are added, for example `vehicle_p1_g2.csv`. Numbers are padded with zeros as `{piece}` is in the conversion command.
- The `file` column of the signal list gives the file of each signal; the record lists each file's rows, columns, first and last time.

<a id="decode-python"></a>
## Decoding from Python

The arguments of `decode_can_files` match the configuration file one to one. This example exports only BMS_Status, with codes as values, so every header ends in `raw`:

<!-- convert-run -->
```python
from chronaxis import decode_can_files

result = decode_can_files(['data/can/signals/vehicle.asc'], 'result-folder', name='raw_codes', messages=['0x1E5'], values='raw',
                          dbc_by_channel={'1': 'data/can/signals/vehicle.dbc'})
print([path.name for path in result.tables], result.signals.name)
print(result.details['frames']['decoded'], 'frames decoded')
```

<!-- convert-output -->
```text
['raw_codes.csv'] raw_codes_signals.csv
5 frames decoded
```

<!-- convert-file: raw_codes.csv -->
```text
seconds,"PackVoltage(1,BMS_Status,vehicle.dbc,raw)",seconds,"PackCurrent(1,BMS_Status,vehicle.dbc,raw)",seconds,"Mode(1,BMS_Status,vehicle.dbc,raw)",seconds,"Temp(1,BMS_Status,vehicle.dbc,raw)",seconds,"BMS_Counter(1,BMS_Status,vehicle.dbc,raw)",seconds,"BMS_Checksum(1,BMS_Status,vehicle.dbc,raw)"
0.000000,4012,0.000000,-125,0.000000,0,0.000000,65,0.000000,0,0.000000,145
1.000000,4013,1.000000,-125,1.000000,1,1.000000,65,1.000000,1,1.000000,142
2.000000,4014,2.000000,-125,2.000000,2,2.000000,65,2.000000,2,2.000000,139
3.000000,4015,3.000000,-125,3.000000,7,3.000000,65,3.000000,3,3.000000,132
3.500000,4012,3.500000,-125,,,,,,,,
```

|Argument|In the configuration|How to write it|
|---|---|---|
|`inputs`|`sources[0].paths`|a list of ASC, BLF and MF4 files, folders or wildcards; or the path of one decode configuration file (then everything else is written in it)|
|`output`|`--output` on the command line|the result folder|
|`dbc_by_channel`|`sources[0].dbc_by_channel`|a dict, for example `{'1': 'car.dbc'}`|
|`name`, `messages`, `signals`, `values`, `datetime`|the items of the same name in `outputs.decoded_csv`|as in the configuration|
|`ranges`|`ranges`|at most one item: text written like `--range`, or a dict with `start` and `end`|
|`ids`, `exclude_ids`, `channels`|`outputs.decoded_csv.filter`|as for the conversion function `convert_can_files`|
|`file_merge`, `channel_map`, `time_shift`|the items of the same name in the source|as for `convert_can_files`|
|`process_count`|`execution.process_count`|a positive integer|

All arguments except `inputs` and `output` are keyword only. In the result, `tables` are the exported tables (several when split), `signals` is the signal list, `record` is the record, and `details` is the whole content of the record (a dict with times as integer nanoseconds, the same as `details` of `--json`). Wrong arguments or configuration raise `PlanValidationError`; when the chosen signals never get a value or the files have no frames, `ValueError` is raised. Raw frame CSV needs a column mapping and works only with a configuration file.

<a id="decode-limits"></a>
## Limits

- No analysis, no resampling, no changes to frames; no long-format tables, one file per message, Excel or Parquet files; diagnostic multi-frame messages are not joined.
- Messages not in the DBC, channels without a DBC, error frames and remote frames are not decoded, only counted in the summary; to read a quantity that is not in the DBC, write a [bits signal](#decode-bits).
- When the multiplexer value is not in the DBC, the multiplexer is written as usual and the branch signals have no value in that frame; decoding does not stop.
- In short frames, the signals in the bytes that are there are taken and the others have no value; long frames are decoded as usual.
- Written times going backwards (for example when volumes are read one after another and a later one starts earlier), no frames at all, or no value for any chosen signal are errors, and no file is written. Files of the same name already in the result folder are an error; nothing is overwritten.

Decoding in an analysis gives different results in a few cases; keep them in mind when comparing the two:

|Case|`chronaxis can decode`|Analysis (`chronaxis run`)|
|---|---|---|
|The last frame|written|the analysis session runs from the first frame up to before the last frame, so the value at that last moment is not in the analysis results|
|Short frames|the signals that are in the frame are taken|`decode_policy: strict` (the default) stops with an error; with `partial` the same as on the left; see [Inputs](inputs.md)|
|Multiplexer page not in the DBC|the multiplexer is taken|the frame has no values at all|
|How physical values are written|exact in decimal, for example `401.2`|floating-point arithmetic; the last digit of the text may differ, for example `401.20000000000005`|

## Common errors

|What the error says|Cause|What to do|
|---|---|---|
|`chronaxis can decode needs outputs.decoded_csv`|The configuration has no `outputs.decoded_csv`; when it has only `can_frames`, the message suggests `chronaxis can convert`|Write `outputs.decoded_csv`, or use the conversion command|
|`this config exports decoded values (outputs.decoded_csv); run it with chronaxis can decode`|A decode configuration was run with `chronaxis can convert`|Use `chronaxis can decode`|
|`a config writes one kind of output`|One configuration has both `can_frames` and `decoded_csv`|Make two configurations; to see the values after an edit, first write the file with `can convert`, then run `can decode` on it|
|`is not in the DBC of any channel`, `has no signal`|A message in `messages` or a signal in `signals` is not in the DBC|Correct it from the messages and signals listed in the hint|
|`a bits signal needs a name`, `is already used by`|A bits signal has no `name`, or two bits signals have the same name|Give each bits signal its own name|
|`must be physical, choices or raw`|`values` is misspelled|Write one of them|
|`a source file has no date`|`datetime: true` with an input that has no date|Remove `datetime`, or give the file a date (per-file `start`)|
|`write at most one range`, `the decode range has no name`|`ranges` has several ranges or a name|Write one range without `name`|
|`None of the chosen signals has a value in these frames`|The chosen signals never got a value in these frames|Check `messages`, `signals`, `dbc_by_channel` and the time range|
|`already has files with these names`|The result folder already has files of the same name|Use another `name` or result folder; existing files are not overwritten|
|`takes only a decode config file, --output, --process-count and --json`|An option of the conversion command such as `--range` was written on the command line|Write it into the configuration file|

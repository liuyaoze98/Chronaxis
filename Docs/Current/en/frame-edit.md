# Editing frames by signal

`edits` change the value of a signal (or of some bytes or bits) in the frames to the value you give while a frame file is written. For example, you can make test data in which the voltage follows a curve, the speed carries noise, or a state changes at second 3, and give it to a test bench or another tool.

The value can be one fixed number, or it can change over time: for every frame it writes, the program works out the value for the time of that frame, turns it into a raw code and puts it into the bits of the signal. Only the bits of that signal change; the frame count, order, times, channels, IDs, DLCs and all other bits stay the same. Edits are written only in configuration files; the command line has no option for them.

First choose the kind of configuration, depending on whether there is a condition. Values are written the same way in both:

|What you want|Where to write it|Command|See|
|---|---|---|---|
|Edit the whole file, or only some time ranges|`outputs.can_frames.edits` of a conversion configuration; each edit can have `ranges`|`chronaxis can convert CONFIG.yaml --output result-folder`|[Editing the whole file or some time ranges](#edit-file)|
|Edit only while a condition holds, for example only while charging|`outputs.can_frames.edits` of an analysis configuration; each edit can have `when`|`chronaxis run CONFIG.yaml --output result-folder`|[Editing while a condition holds](#edit-when)|

<a id="edit-choose"></a>
Then find the key for the value you want to write:

|The effect you want|What to write|See|
|---|---|---|
|The same value all the time|`value: 400`; for a state text `value: Charging`|[A fixed value](#edit-fixed)|
|Different values at some times, held, joined by straight lines or by a smooth curve in between|`points` lists the values, `connect` says how they are joined|[Editing with a table of points](#edit-points)|
|One curve repeated again and again|`points` with `repeat`|[Repeating](#edit-repeat)|
|Export the present values, change them in Excel and write them back|`table` names the changed CSV file|[Editing with a table file](#edit-table)|
|Sine, square wave, sawtooth, exponential, noise|`wave`|[Built-in waves](#edit-wave)|
|Add an offset to the original value, multiply it by a factor, or put a wave or noise on top of it|any of the above with `apply: add` or `apply: multiply`|[Adding to or multiplying the original value](#edit-apply)|
|Write one byte as hexadecimal, some bits as binary, or a string of bytes at once|locate it with `bits` in `field` and write `'0xAA'`, `'0b101'` or `'AA BB CC'`|[Writing bytes and bits directly](#edit-bytes)|
|Play the same curve from its beginning in every activity (for example every time charging starts)|in an analysis configuration, `points` or `wave` with `origin: activity`|[From the beginning in every activity](#edit-activity)|
|The value of another signal, or a new value worked out from the original|in an analysis configuration, `from: NAME`|[Writing the value of another signal or derived item](#edit-from)|

Many messages carry a counter and a checksum; to keep them correct after an edit, see [Correcting counters and checksums after editing](#edit-fix).

Editing is not `resampling`: `resampling` rebuilds frames on an evenly spaced grid (see [CAN frame export](can-exports.md)), while an edit adds and removes no frame and only sets the signal to the given value. The two cannot be written together.

Every example in this chapter can be run as written: open a terminal in the [manual's examples folder](installation.md#find-examples); the bundled data is in `data/can/signals`. `vehicle.dbc` has four messages: BMS_Status (`0x1E5`: voltage, current, mode, temperature, counter, checksum), VCU1 (`0x2AE`: speed, torque, counter, checksum), MuxMsg (`0x3E8`, multiplexed) and FloatMsg (`0x3E9`, single-precision float). `vehicle.asc` holds 22 frames over 4 seconds, with the date line 2026-07-03 15:59:06: BMS_Status once a second with the voltage starting at 401.2 V and rising 0.1 V per frame, plus a short frame of only 4 bytes at 3.5 s; VCU1 every 0.5 s with the speed starting at 35.25 km/h and rising 0.05 per frame; and `0x700` and `0x7E8`, which are not in the DBC, plus one `0x1E5` frame on channel 2. All of this is synthetic data, made for explanation only. In the example output, `<result-folder>` and `<examples>` stand for the actual absolute paths.

<a id="edit-file"></a>
## Editing the whole file or some time ranges (conversion configuration)

Write `outputs.can_frames.edits` in a conversion configuration; the frames are edited while `chronaxis can convert` converts them. Give the DBC of each channel with `dbc_by_channel` in the source (writing it without `edits` is an error; when every edit is located with `bits` it is not needed, see [Writing bytes and bits directly](#edit-bytes)). The rest of a conversion configuration (inputs, format, file name, cutting, filtering) is described in [Converting with a configuration file](frame-convert.md#convert-config).

The bundled `data/can/signals/edit.yaml` sets the BMS_Status voltage to 400 V and turns on the correction of counters and checksums (see [Correcting counters and checksums after editing](#edit-fix)):

```yaml
sources:                         # the frame files to convert; exactly one source
  - paths: vehicle.asc           # input files, folders or wildcards; relative to this configuration file
    dbc_by_channel:              # the DBC of each channel; edits look up the signal positions in it
      '1': vehicle.dbc           # signals of channel 1 are looked up in this DBC
outputs:                         # what to write
  can_frames:                    # how to write the frame file
    name: vehicle_400V           # output file name without extension
    edits:                       # edit the raw values of signals in the frames
      - field:                   # the signal to change
          frame_id: '0x1E5'      # the BMS_Status message
          signal: PackVoltage    # its voltage signal
        value: 400               # set to 400 V; without ranges the whole file is edited
    fix_counter_checksum: true   # correct counters and checksums after editing
    protection:                  # messages with a counter and a checksum, and the algorithm
      - frame_id: '0x1E5'        # the BMS_Status message
        counter: BMS_Counter     # counter signal
        checksum: BMS_Checksum   # checksum signal
        algorithm: sum_xor_ff    # add bytes 0 to 6, keep the low 8 bits, XOR 0xFF
      - frame_id: '0x2AE'        # the VCU1 message
        counter: VCU_Counter     # counter signal
        checksum: VCU_Checksum   # checksum signal
        algorithm: sum_xor_ff    # the same algorithm
```

<!-- convert-run -->
```powershell
chronaxis can convert data/can/signals/edit.yaml --output result-folder
```

<!-- convert-output -->
```text
converted      1 source file -> 1 ASC file
output folder  <result-folder>
  vehicle_400V.asc  22 frames  2026-07-03 15:59:06.000 ~ 15:59:09.500
record         <result-folder>\conversion_record_20261228_091253_047335.txt
html report    <result-folder>\conversion_report_20261228_091253_047335.html
file order     merge_by_time (frames sorted by recorded time)
edits          edit 1: PackVoltage in BMS_Status (0x1E5) of vehicle.dbc on channel 1, set to 400 V = code 4000 (0x0FA0), bytes 0-1, little_endian, unsigned
                 5 frames hit, 5 changed, first 2026-07-03 15:59:06.000, last 2026-07-03 15:59:09.500
protection     protection 1: BMS_Status (0x1E5) on channel 1: counter BMS_Counter (byte 6 bits 0-3, 0 to 15), checksum BMS_Checksum (byte 7), sum_xor_ff over every byte except byte 7
                 checksum recalculated in 4 frames, counter renumbered in 0 frames, 1 frame skipped (too short)
                 source file: 0 of 4 checksums do not match the algorithm, 0 counter gaps
               protection 2: VCU1 (0x2AE) on channel 1: counter VCU_Counter (byte 6 bits 0-3, 0 to 15), checksum VCU_Checksum (byte 7), sum_xor_ff over every byte except byte 7
                 checksum recalculated in 0 frames, counter renumbered in 0 frames
                 source file: 0 of 7 checksums do not match the algorithm, 0 counter gaps
note           counters and checksums were corrected for the messages listed in protection: checksums were recalculated only in frames whose content changed
```

The written file:

<!-- convert-file: vehicle_400V.asc -->
```text
date Fri Jul 03 03:59:06.000 pm 2026
base hex  timestamps absolute
no internal events logged
Begin Triggerblock Fri Jul 03 03:59:06.000 pm 2026
   0.000000 1  1E5             Rx   d 8 A0 0F 83 FF A0 41 50 9D
   0.100000 1  3E8             Rx   d 8 00 34 12 00 00 00 00 00
   0.200000 1  3E9             Rx   d 8 00 00 C0 3F 00 00 00 00
   0.250000 1  2AE             Rx   d 8 0D C5 9F 38 00 00 00 56
   0.300000 1  700             Rx   d 8 01 02 03 04 05 06 07 08
   0.400000 2  1E5             Rx   d 8 AC 0F 83 FF A0 41 50 91
   0.600000 1  7E8             Rx   d 8 00 00 00 00 04 E7 00 00
   0.750000 1  2AE             Rx   d 8 0D CA 9F 38 00 00 01 50
   1.000000 1  1E5             Rx   d 8 A0 0F 83 FF A1 41 51 9B
   1.100000 1  3E8             Rx   d 8 01 64 00 00 00 00 00 00
   1.250000 1  2AE             Rx   d 8 0D CF 9F 38 00 00 02 4A
   1.750000 1  2AE             Rx   d 8 0D D4 9F 38 00 00 03 44
   2.000000 1  1E5             Rx   d 8 A0 0F 83 FF A2 41 52 99
   2.100000 1  3E8             Rx   d 8 00 35 12 00 00 00 00 00
   2.200000 1  3E9             Rx   d 8 00 00 80 BE 00 00 00 00
   2.250000 1  2AE             Rx   d 8 0D D9 9F 38 00 00 04 3E
   2.600000 1  7E8             Rx   d 8 00 00 00 00 03 20 00 00
   2.750000 1  2AE             Rx   d 8 0D DE 9F 38 00 00 05 38
   3.000000 1  1E5             Rx   d 8 A0 0F 83 FF A7 41 53 93
   3.100000 1  3E8             Rx   d 8 02 00 00 00 00 00 00 00
   3.250000 1  2AE             Rx   d 8 0D E3 9F 38 00 00 06 32
   3.500000 1  1E5             Rx   d 4 A0 0F 83 FF
End TriggerBlock
```

In the five 0x1E5 frames of channel 1, bytes 0 and 1 change from `AC 0F` and so on to `A0 0F` (400 / 0.1 = 4000 = 0x0FA0, Intel byte order with the low byte first), and the checksums are recalculated; the frame at 3.5 s has only 4 bytes and gets the new voltage too. The 0x1E5 frame on channel 2 does not change: `dbc_by_channel` gives a DBC only for channel 1, and a `field` without `channel` means the channels that have a DBC containing the message. All other lines are the same as in the original file.

<a id="edit-values"></a>
## How to write an edit

An edit says three things: where to write, what value to write, and which frames to edit.

|What it says|Keys|
|---|---|
|Where to write|`field` (the message ID with the DBC signal name `signal`, or with `bits` to locate it by bytes and bits); in an analysis configuration also `signal`, the name of a defined signal; with a table file (`table`) the column headers say it, so nothing is written here|
|What value to write|`value`, `raw`, `points`, `table`, `wave` or `from`; **write only one of them**|
|Which frames to edit|`ranges` in a conversion configuration (by time), `when` in an analysis configuration (by a condition); without them every written frame is edited|

The other keys say how values are joined, how they act and what happens when a value does not fit. All of them can be left out; they are listed in [All fields](#edit-fields). Some examples in this chapter show only the part that starts with `edits:`; it goes under `outputs.can_frames`, level with `name`.

<a id="edit-position"></a>
### Where to write

|Position|How to write it|Example|
|---|---|---|
|A signal in the DBC|`field` with `frame_id` and `signal`|`field: {frame_id: '0x1E5', signal: PackVoltage}`|
|One byte|`field` with `frame_id` and `bits`; `byte` inside `bits`|`bits: {byte: 3}` is byte 3; the first byte is byte 0|
|Several bytes in a row|`byte` with `byte_count`, at most 64 bytes|`bits: {byte: 2, byte_count: 3}` is bytes 2, 3 and 4|
|One bit or several bits inside one byte|`byte` with `bit`; for several bits also `bit_count`, inside this byte|`bits: {byte: 3, bit: 5}` is bit 5 of byte 3; the lowest bit is bit 0|
|Bits that cross into another byte|`start_bit` with `bit_count` and `byte_order`; bit numbers as in a DBC file, at most 64 bits|`bits: {start_bit: 12, bit_count: 10, byte_order: little_endian}`|
|Several places that are not next to each other|One edit for each place|—|

- `bits` does not look at the DBC, so messages that are not in the DBC can be edited too. `signed`, `factor`, `offset` and `only_if` can be written in `bits` with the same meaning as when [defining a bits signal](signals.md#signal-bits); with `factor` and `offset` the value is a physical value.
- `channel` is the channel, counted from 1. When it is left out for a DBC signal, it means all channels that have a DBC containing the message; for `bits` it can be left out when exactly one channel has a DBC, and must be written when no channel or several channels have one. Channels are counted after `channel_map`.
- The multiplexer signal itself cannot be edited: it decides which signals a frame carries.

<a id="edit-fixed"></a>
### A fixed value: value and raw

`value` takes a physical value or a state text, `raw` takes the raw code itself. Write one of them.

- **`value` with a physical value** (a number) must fall exactly on one code: code = (value - offset) / factor, calculated exactly in decimal; for the voltage with factor 0.1, 400 gives 4000. Writing `400.05` is an error that gives the two nearest values that can be written, `400` and `400.1`. A value outside the minimum and maximum in the DBC is also an error; to write such a code on purpose (for example for fault data), use `raw`. Signals with `[0|0]` in the DBC (no range) and `bits` positions have no range check.
- **`value` with a state text** takes a text from the value table of the DBC, for example `Charging`, and writes its code; a text that is not in the table is an error that lists the texts of the table.
- **`raw`** takes the code: a whole number, or quoted text such as `'0x0FA0'`, `'0b101'` or `'-125'` (JSON cannot write hexadecimal numbers, so use text there). It is only checked against the number of bits.
- IEEE float signals are written in single or double precision; when a value cannot be written exactly, the nearest float is taken and the summary shows the value actually written.

<a id="edit-points"></a>
## Editing with a table of points: points

`points` lists some times and the value at each of them; the program fills in what lies between them as `connect` says. It suits curves with few points that can be written by hand; for many points use a [table file](#edit-table).

The bundled `data/can/signals/edit-points.yaml` raises the speed from 0 to 80 km/h in 2 seconds along a straight line and then holds it for 1 second:

```yaml
sources:                         # the frame files to convert; exactly one source
  - paths: vehicle.asc           # input file; relative to this configuration file
    dbc_by_channel:              # the DBC of each channel; edits look up the signal positions in it
      '1': vehicle.dbc           # signals of channel 1 are looked up in this DBC
outputs:                         # what to write
  can_frames:                    # how to write the frame file
    name: speed_ramp             # output file name, without extension
    edits:                       # change raw values of signals in the frames
      - field:                   # the signal to change
          frame_id: '0x2AE'      # message VCU1
          signal: VehSpd         # its speed signal, in km/h
        points:                  # table of points: each point is [time, value]; times are seconds from the start of the recording
          - [0, 0]               # 0 km/h at 0 s
          - [2, 80]              # 80 km/h at 2 s
          - [3, 80]              # still 80 km/h at 3 s; after 3 s the table has ended and nothing is changed
        connect: linear          # straight lines between neighbouring points; when left out, each value is held until the next point
```

<!-- convert-run -->
```powershell
chronaxis can convert data/can/signals/edit-points.yaml --output result-folder
```

<!-- convert-output -->
```text
converted      1 source file -> 1 ASC file
output folder  <result-folder>
  speed_ramp.asc  22 frames  2026-07-03 15:59:06.000 ~ 15:59:09.500
record         <result-folder>\conversion_record_20261228_091254_797188.txt
html report    <result-folder>\conversion_report_20261228_091254_797188.html
file order     merge_by_time (frames sorted by recorded time)
edits          edit 1: VehSpd in VCU1 (0x2AE) of vehicle.dbc on channel 1, set from 3 points (0 s to 3 s, straight lines between points, frames outside the table unchanged), bytes 0-1, big_endian, unsigned
                 7 frames hit, 6 changed, 1 outside the table, first 2026-07-03 15:59:06.250, last 2026-07-03 15:59:08.750
                 values written 10 km/h to 80 km/h, max rounding error 0 km/h (0 code)
note           counters and checksums of edited frames were kept as they were, so their checksums may no longer match
```

VCU1 has a frame every 0.5 s, and each frame takes the value for its own time. The code is the speed divided by 0.01, written into bytes 0 and 1 with the high byte first:

|Second|How it is worked out|Speed (km/h)|Bytes 0 and 1|
|---|---|---|---|
|0.25|0 + 80 × 0.25 / 2|10|`03 E8`|
|0.75|0 + 80 × 0.75 / 2|30|`0B B8`|
|1.25|0 + 80 × 1.25 / 2|50|`13 88`|
|1.75|0 + 80 × 1.75 / 2|70|`1B 58`|
|2.25, 2.75|80 all the way from 2 s to 3 s|80|`1F 40`|
|3.25|after the last point, not changed|35.55 (original value)|`0D E3`|

This is what `7 frames hit, 6 changed, 1 outside the table` in the summary says: all 7 frames of VCU1 were hit, 6 were changed, and the frame at 3.25 s lies outside the times of the table.

A value can be the same things as a fixed value: a physical value (a number), or the text of a state signal, for example `[[0, Idle], [2, Charging]]`. For raw codes and strings of bytes see [What a value can be](#edit-kinds).

<a id="edit-time"></a>
### How to write times

A time can be written in three ways; one table uses either seconds or dates and times, not both:

|Form|Example|Meaning|
|---|---|---|
|A number|`2`, `0.25`|Seconds|
|A duration with a unit|`'500ms'`, `2s`|Turned into seconds; can be mixed with numbers|
|A date and time|`'2026-07-03 15:59:07'`|The local date and time recorded in the file; write the date, in quotes, without a time zone. Not possible when the file has no date|

Where the seconds start from is decided by `origin`. When it is left out it is `file`: **the same seconds as at the start of each line of the ASC file that is written, and the same as the `seconds` column of a table exported with `chronaxis can decode`**. In detail:

|Input files|What second 0 is|
|---|---|
|ASC, BLF or MF4 with a date|The date line of the written file; without cutting and filtering, the date line of the first file (for BLF and MF4, the start time in the file header)|
|ASC without a date|Second 0 of the file|
|Raw frame CSV whose time column has only a time of day|Midnight of that day. 03:59:06, for example, is written as 14346 (3 × 3600 + 59 × 60 + 6), not 0|

> When you are not sure about the times, export the signal to be edited with `chronaxis can decode` first and look at its `seconds` column. This goes wrong most easily with raw frame CSV: when a table starts from second 0, all frames lie after the end of the table and none of them is changed.

Write the times from early to late; they cannot go back.

<a id="edit-connect"></a>
### How points are joined: connect

|`connect`|What is written between two points|Good for|
|---|---|---|
|`previous` (when left out)|The value of the point before is held until the next point|States, switches, steps|
|`linear`|A straight line between neighbouring points|Ramps, trapezoids|
|`smooth`|A smooth curve through every point, without corners|Curves shaped like measured data, set values that should not jump|

The values written from the same table `[[0, 350], [2, 420], [3, 420], [5, 370]]` in the three ways:

![Voltage written from one table of points joined in three ways. previous holds each value until the next point, which gives steps; linear uses straight lines; smooth passes through every point without corners and keeps the plateau from 2 to 3 s flat](../examples/images/edit-connect.en.svg)

|Second|`previous`|`linear`|`smooth`|
|---|---|---|---|
|1|350|385|399.6|
|2.5|420|420|420|
|4|420|395|405.4|

- The `smooth` curve never leaves the range between two neighbouring points, so it does not create values higher or lower than those in the table; between two points with the same value it stays flat. The method is shape-preserving piecewise cubic interpolation (PCHIP).
- State texts and strings of bytes can only use `previous`.

<a id="edit-outside"></a>
### Outside the times of the table: outside

The table covers the time from its first point to its last point, both included.

|`outside`|Before the first point and after the last point|
|---|---|
|`keep` (when left out)|Nothing is changed; the original values stay|
|`hold`|Before: the value of the first point; after: the value of the last point|

Watch out when you use `previous` and leave out `outside`: the last point then acts only at its own moment. With `[[0, 380], [2, 390]]` a frame at exactly 2 s gets 390, but a frame at 2.1 s is no longer changed. To keep writing 390, write `outside: hold`; to write it until second 5, add a point `[5, 390]`.

<a id="edit-empty"></a>
### Leaving a part unchanged, or jumping at one moment

- **Empty point**: the value `null` means that frames are not changed from this time on, until the next point with a value. `[[0, 380], [1, null], [3, 390]]`, for example, writes 380 from 0 to 1 s, changes nothing from 1 to 3 s and writes 390 at 3 s. An empty point splits the table into two parts; each part is joined on its own, and no line crosses the empty point.
- **Jump**: write two points at the same time. `[[0, 380], [2, 400], [2, 350], [3, 370]]` with `connect: linear`, for example, rises from 380 to 400 along a straight line, jumps to 350 at exactly 2 s (the second point counts at that moment) and rises to 370. One time can have at most two points.

<a id="edit-repeat"></a>
### Repeating: repeat and period

|Field|What to write|When left out|
|---|---|---|
|`repeat`|`forever` to repeat until the end of the file, or a positive whole number of passes|One pass|
|`period`|How long one pass is, as seconds or a duration with a unit; only with `repeat`, and not shorter than the time from the first to the last point|The time from the first to the last point|

When `period` is longer than the time from the first to the last point, the rest of the pass holds the value of the last point. This example repeats "up to 60 km/h in 1 s, then hold for 0.5 s" every 1.5 s:

```yaml
edits:                        # change raw values of signals in the frames
  - field:                    # the signal to change
      frame_id: '0x2AE'       # message VCU1
      signal: VehSpd          # its speed signal
    points:                   # the curve of one pass
      - [0, 0]                # 0 km/h at the start of each pass
      - [1, 60]               # 60 km/h after 1 s
    connect: linear           # a straight line between the two points
    repeat: forever           # repeat until the end of the file
    period: 1.5s              # one pass is 1.5 s; the last 0.5 s hold 60 km/h
```

With `vehicle.asc`, the frames at 0.25, 0.75 and 1.25 s get 15, 45 and 60 km/h; the second pass starts at 1.5 s, so 1.75, 2.25 and 2.75 s get 15, 45 and 60 again. Each pass is joined on its own; no line runs from 60 back to 0.

With `repeat: forever`, without `period` and with `previous`, the moment of the last point is already the start of the next pass, so its value is never written, and the summary says that this point had no effect. To hold the last value for a while, write `period`.

<a id="edit-origin"></a>
### Where time 0 is: origin

|`origin`|What second 0 is|Used in|
|---|---|---|
|`file` (when left out)|See [How to write times](#edit-time)|Both kinds of configuration|
|`range`|The start of each range in the `ranges` of this edit; the table is played from its beginning in every range|Conversion configuration; `ranges` is required, every range needs `start`, and the ranges must not overlap|
|`activity`|The start of each activity or window segment; the table is played from its beginning in each of them|Analysis configuration; `when` is required, see [From the beginning in every activity](#edit-activity)|

With `range` and `activity`, times can only be seconds or durations, not dates and times. The next example plays the same ramp once in each of two time ranges:

```yaml
edits:                        # change raw values of signals in the frames
  - field:                    # the signal to change
      frame_id: '0x2AE'       # message VCU1
      signal: VehSpd          # its speed signal
    points:                   # times count from the start of each range
      - [0, 0]                # 0 km/h when the range starts
      - [1, 50]               # 50 km/h 1 s after it starts
    connect: linear           # a straight line between the two points
    origin: range             # the start of each range is second 0
    ranges:                   # edit only the frames in these two time ranges
      - start: vehicle.asc@0  # the first range starts at second 0 of the file (included)
        end: vehicle.asc@1.5  # and ends at second 1.5 (not included)
      - start: vehicle.asc@2  # the second range starts at second 2
        end: vehicle.asc@3.5  # and ends at second 3.5
```

12.5 and 37.5 km/h are written at 0.25 and 0.75 s, and again at 2.25 and 2.75 s; the frames at 1.25 and 3.25 s are more than 1 s after the start of their range, outside the times of the table, and are not changed.

<a id="edit-table"></a>
## Editing with a table file: table

When there are many points to change, or you want to change the numbers that are already there, you do not have to write `points` by hand: export the present values of the signal to CSV, change them in Excel, and point `table` to this file. Three steps:

**Step 1: export.** The bundled `data/can/signals/decode-voltage.yaml` exports only the voltage and the mode:

```yaml
sources:                         # the frame files to decode; exactly one source
  - paths: vehicle.asc           # input file; relative to this configuration file
    dbc_by_channel:              # the DBC of each channel; keys are channel numbers as text
      '1': vehicle.dbc           # frames of channel 1 are decoded with this DBC
outputs:                         # what to write
  decoded_csv:                   # decode the frames and write CSV; run by chronaxis can decode
    name: voltage_mode           # output file name, without extension
    signals:                     # export only the two signals to be changed
      - frame_id: '0x1E5'        # message BMS_Status
        signal: PackVoltage      # its voltage signal
      - frame_id: '0x1E5'        # message BMS_Status
        signal: Mode             # its mode signal, which has a value table in the DBC
    values: choices              # texts for signals with a DBC value table, physical values for the others
```

<!-- convert-run -->
```powershell
chronaxis can decode data/can/signals/decode-voltage.yaml --output result-folder
```

This gives `voltage_mode.csv`; each signal has two columns, `seconds` and the value, and each row is one value of it:

<!-- convert-file: voltage_mode.csv -->
```text
seconds,"PackVoltage(1,BMS_Status,vehicle.dbc)",seconds,"Mode(1,BMS_Status,vehicle.dbc)"
0.000000,401.2,0.000000,Idle
1.000000,401.3,1.000000,Charging
2.000000,401.4,2.000000,Discharging
3.000000,401.5,3.000000,7
3.500000,401.2,,
```

**Step 2: change the numbers.** Change only the numbers or texts in the value columns and save the file as CSV UTF-8. The bundled `voltage_mode_edit.csv` shows the changed file:

```text
seconds,"PackVoltage(1,BMS_Status,vehicle.dbc)",seconds,"Mode(1,BMS_Status,vehicle.dbc)"
0,401.2,0,Idle
1,350,1,Charging
2,360.5,2,Charging
3,,3,7
3.5,401.2,,
```

Four cells were changed: the voltage at 1 s to 350 and at 2 s to 360.5, the voltage at 3 s was emptied, and the mode at 2 s was changed from Discharging to Charging. That `0.000000` became `0` is how spreadsheet programs save numbers; it does not affect the result.

**Step 3: write it back.** `data/can/signals/edit-table.yaml` uses the same frame file with one `table`:

```yaml
sources:                         # the frame files to convert; the same files as when exporting
  - paths: vehicle.asc           # input file; relative to this configuration file
    dbc_by_channel:              # the DBC of each channel; the file name must be the one in the table headers
      '1': vehicle.dbc           # signals of channel 1 are looked up in this DBC
outputs:                         # what to write
  can_frames:                    # how to write the frame file
    name: vehicle_table          # output file name, without extension
    edits:                       # change raw values of signals in the frames
      - table: voltage_mode_edit.csv   # table file: every value column becomes one edit, so field is not written
```

<!-- convert-run -->
```powershell
chronaxis can convert data/can/signals/edit-table.yaml --output result-folder
```

<!-- convert-output -->
```text
converted      1 source file -> 1 ASC file
output folder  <result-folder>
  vehicle_table.asc  22 frames  2026-07-03 15:59:06.000 ~ 15:59:09.500
record         <result-folder>\conversion_record_20261228_091258_318614.txt
html report    <result-folder>\conversion_report_20261228_091258_318614.html
file order     merge_by_time (frames sorted by recorded time)
edit table     voltage_mode_edit.csv (5 rows): 2 columns used as edits 1 to 2
edits          edit 1: PackVoltage in BMS_Status (0x1E5) of vehicle.dbc on channel 1, set from 5 points of table column PackVoltage(1,BMS_Status,vehicle.dbc) (0 s to 3.5 s, each value held until the next point, frames outside the table unchanged), bytes 0-1, little_endian, unsigned
                 5 frames hit, 2 changed, 2 already had the value, 1 after an empty point, first 2026-07-03 15:59:07.000, last 2026-07-03 15:59:08.000
                 values written 350 V to 401.2 V, max rounding error 0 V (0 code)
               edit 2: Mode in BMS_Status (0x1E5) of vehicle.dbc on channel 1, set from 4 points of table column Mode(1,BMS_Status,vehicle.dbc) (0 s to 3 s, each value held until the next point, frames outside the table unchanged), byte 4 bits 0-3, unsigned
                 5 frames hit, 1 changed, 3 already had the value, 1 too short, first 2026-07-03 15:59:08.000, last 2026-07-03 15:59:08.000
                 values written Idle (code 0) to 7, max rounding error 0 (0 code)
note           counters and checksums of edited frames were kept as they were, so their checksums may no longer match
```

Each of the two value columns became one edit. The `0x1E5` frames of channel 1:

|Second|Original file|Written|Explanation|
|---|---|---|---|
|0|`AC 0F 83 FF A0 ...`|`AC 0F 83 FF A0 ...`|The table still has 401.2 and Idle, the same as before|
|1|`AD 0F 83 FF A1 ...`|`AC 0D 83 FF A1 ...`|Voltage 350 V = code 3500 = 0x0DAC|
|2|`AE 0F 83 FF A2 ...`|`15 0E 83 FF A1 ...`|Voltage 360.5 V = code 3605 = 0x0E15; the code of the mode changes from 2 to 1, in the low 4 bits of byte 4|
|3|`AF 0F 83 FF A7 ...`|`AF 0F 83 FF A7 ...`|The voltage cell is empty, so nothing is changed from here on; the mode is still 7|
|3.5|`AC 0F 83 FF`|`AC 0F 83 FF`|The voltage has a value again, 401.2, the same as before; this frame has only 4 bytes and no mode|

`table` stands in for `field` and the value, so this edit has no `field`, `value` or `points`. `connect`, `outside`, `repeat`, `period`, `origin`, `apply` and `overflow` can still be written and act on all columns that are used. The headers say whether the table holds physical values or raw codes; see [How cells are read](#edit-table-cells).

> When a table is written back without any change, the data written must be exactly the same as in the original file (every frame counts as `already had the value`). When you use a table file for the first time, try this first to make sure that the times and signals match.

<a id="edit-table-sources"></a>
### Where a table file comes from

- **Exported and then changed**, as in the example above. When writing back, `sources` must be the same as when exporting: the same files in the same order, otherwise all times are shifted. The export may cut a part with `ranges`.
- **A few rows written by hand**: copy the headers of an exported table, write only the important times, and let `connect: linear` or `smooth` fill in the rest.
- **Worked out with another tool**: Excel formulas, Python or MATLAB can write a CSV file in the same layout.
- **Only the rows to change**: empty the value column of an exported table so that only the times are left, then fill in the rows to change. A cell without a value means that nothing is changed from this time on. When a whole column is empty, it changes no frame, and the summary says `this table column has no values, so it changed no frame`.

The table holds the real times of the file, so it edits the part whose times it holds, and the configuration does not have to repeat them. `ranges` on top of that only narrows it down further. When the table holds a curve that starts from 0, say where it goes with `ranges` or `when`, and write `origin: range` or `origin: activity`.

<a id="edit-table-layout"></a>
### Layout of the table

- Each signal has two columns, `seconds` and the value. The header of the value column says what it is: `PackVoltage(1,BMS_Status,vehicle.dbc)` is PackVoltage of the message BMS_Status in `vehicle.dbc` on channel 1. The DBC file name must be the same as that of this channel in the configuration, otherwise there is an error, so that a wrong table is not used by mistake.
- When the header also ends in `raw`, for example `PackVoltage(1,BMS_Status,vehicle.dbc,raw)`, the column holds raw codes; a decoded export with `values: raw` adds it. A column without `raw` holds physical values. One table can have both kinds of column.
- Columns can have different numbers of rows. When both `seconds` and the value are empty, the column ends there and nothing may follow; when only the value is empty, nothing is changed from this time on.
- A column read by bytes and bits has the header `name(channel,message ID,bits)`, or `name(channel,message ID,bits,raw)` when it holds raw codes. Its position in the frame is written in `signals` of this edit, matched by the name in the header, and written the same way as `signals` in a decode configuration:

```yaml
edits:                              # change raw values of signals in the frames
  - table: coolant_edit.csv         # table file; one of its columns has the header coolant_temp(1,0x7E8,bits)
    connect: linear                 # straight lines for number columns; columns of texts or bytes are always held
    signals:                        # where the columns read by bytes and bits are
      - name: coolant_temp          # the name in the header
        channel: 1                  # the channel
        frame_id: '0x7E8'           # the message ID
        bits:                       # position and scaling, the same as when exporting
          byte: 4                   # starts at byte 4; the first byte is 0
          byte_count: 2             # 2 bytes
          byte_order: big_endian    # high byte first (Motorola)
          factor: 0.1               # physical value = raw value × 0.1 - 40
          offset: -40               # physical value = raw value × 0.1 - 40
```

Each item of `signals` can also have `choices`; see [state texts](#edit-kinds).

<a id="edit-table-columns"></a>
### Using only some columns, or joining columns in different ways

`columns` lists the columns to use, each with its full header (including `raw` at the end when it is there); without it all columns are used. Headers contain commas, so write each column on its own line (inside square brackets they need quotes). When the table has a multiplexer (such as `Page`), it cannot be edited; leave it out with `columns`. When columns need different `connect`, write two edits with the same file, each with its own `columns`:

```yaml
edits:                              # change raw values of signals in the frames
  - table: vehicle_edit.csv         # table file
    columns:                        # use only this column, written as its full header
      - PackVoltage(1,BMS_Status,vehicle.dbc)
    connect: linear                 # straight lines for the voltage
  - table: vehicle_edit.csv         # the same file
    columns:                        # use only this column
      - Mode(1,BMS_Status,vehicle.dbc)
```

<a id="edit-table-files"></a>
### Several files and the time column

- An export above the Excel row limit is split into several files; write `table` as a list, in time order: `table: [vehicle_p1.csv, vehicle_p2.csv]`.
- With `datetime: true` in the export, each signal has one more column `time` with the date and time. When writing back, the program subtracts `seconds` from `time` in every row to find what second 0 was when exporting, and uses that to match the times; every row must give the same moment, otherwise there is an error. So **do not touch the `time` column** when changing the table, and do not let the spreadsheet program rewrite it. When it was saved as something like `2026/7/3 15:59`, there is an error; then delete all `time` columns, or export again and change that.
- When the `time` column is needed: the input has several volumes, and the export cut only a part of a later volume. `seconds` then count from the date line of that volume, which is not second 0 of the whole recording, and `time` is needed to match them. With only one input file, or without cutting, it is not needed.
- With `origin: range` or `origin: activity` the table cannot have `time` columns.

<a id="edit-table-cells"></a>
### How cells are read

|The cell holds|It is read as|
|---|---|
|A number|A raw code when the header ends in `raw`, otherwise a physical value|
|A text|A text from the value table of the DBC (for columns read by bits, from `choices` in `signals`), turned into its code. Spaces at both ends do not count|
|A string of bytes such as `AA BB CC`|Written into the bytes in this order; for columns read by bytes|
|Nothing|Nothing is changed from this time on|

- Some texts in a DBC value table look like numbers themselves, for example when the text of code 1 is `10`. A cell with `10` can then be read in two ways: as the number 10, or as the text of code 1. When both give the same code it is written; when they differ there is an error that shows both codes, and neither is taken silently. The way out is to export again with `values: raw`, so that the cells hold only codes.
- With `apply: add` and `multiply` the cells hold the number to add or the factor, and are always read as numbers.
- When the cells hold raw codes but the headers have no `raw`, as in a raw-code table exported by 0.6.0, write `values: raw` in this edit; all columns are then read as raw codes. See [Writing a DBC signal by raw codes](#edit-values-raw).

### What to watch out for in Excel

- Save as "CSV UTF-8 (Comma delimited)". A plain CSV may use another encoding; when a header has non-English characters it cannot be read, and the error says `is not UTF-8 text`.
- Excel removes zeros at the end of numbers and turns very long numbers into scientific notation; the result is not affected as long as the value stays the same. Seconds must keep enough digits to tell the frames apart.
- Change only the value columns, not `seconds` or the headers, and do not sort the sheet.
- A large table takes memory, about 16 bytes per point, counted in [`execution.memory_budget_bytes`](execution.md). Above it there is an error that tells you to raise it; a conversion configuration accepts this field too.

<a id="edit-wave"></a>
## Built-in waves: wave

`wave` gives the value at every moment by a formula, so no points are needed. `type` chooses the wave; the other keys are its parameters. In the formulas, t is the time of the frame, counted from `origin`; when `origin` is left out, it is the same as the [seconds of a table of points](#edit-time).

|`type`|Parameters (required unless noted)|What each frame gets|
|---|---|---|
|`sine`|`amplitude`, `period`, `offset` the centre value (0 when left out), `phase` (0 when left out)|offset + amplitude × sin(2π × t / period + phase)|
|`pulse`, a square wave or pulses|`low`, `high`, `period`, `duty` the part of a period that is high, more than 0 and less than 1 (0.5 when left out), `phase`|Every period first stays at `high` for duty × period, then at `low`|
|`saw`, a sawtooth or triangle|`low`, `high`, `period`, `rise` the part of a period that rises, 0 to 1 (0.5 when left out), `phase`|Every period first rises from `low` to `high` along a straight line for rise × period, then falls back to `low`. Without `rise` it is a triangle; 1 is a sawtooth that only rises, 0 one that only falls|
|`exp`, approaching a value|`from` the first value, `to` the final value, `tau` the time constant|to + (from - to) × e^(-t / tau); after one `tau` about 63% of the way is done. Frames with t below 0 are not changed|
|`noise`|`mean` and `sigma`, the standard deviation (normal distribution), or `min` and `max` (uniform distribution); write one of the two pairs. `seed` (when left out, the number of this edit)|Each frame gets one random number|

- `period` and `tau` are seconds or durations with a unit (`2s`, `500ms`) and must be more than 0. `phase` is in degrees and moves the wave earlier by phase / 360 of a period. The other parameters are physical values in the unit of the signal; with `values: raw` they are raw codes.
- A wave has a value at every moment, so it acts on all frames of the edit; to use it only for some time, write `ranges` or `when`. It cannot be combined with `connect`, `outside`, `repeat` or the top-level `period`.
- There is no separate wave for trapezoids and steps; write them as a few `points`, with `repeat` when needed.

The values (km/h) written when the speed of `vehicle.asc` is replaced by these waves:

|`wave`|0.25 s|0.75 s|1.25 s|1.75 s|2.25 s|
|---|---|---|---|---|---|
|`{type: sine, offset: 50, amplitude: 20, period: 2s, phase: 45}`|70|50|30|50|70|
|`{type: pulse, low: 20, high: 80, period: 2s, duty: 0.25}`|80|20|20|20|80|
|`{type: saw, low: 0, high: 60, period: 2s}`|15|45|45|15|15|
|`{type: exp, from: 100, to: 20, tau: 1s}`|82.3|57.79|42.92|33.9|28.43|

Take the square wave: a period is 2 seconds, and its first 2 × 0.25 = 0.5 seconds are 80, so 0.25 s and 2.25 s (0.25 s into the next period) are 80 and the others are 20.

**Noise can be repeated.** With the same input files, configuration and `seed`, every run writes the same numbers; another `seed` gives other numbers. Without `seed`, the number of the edit in the summary is the seed: 1 for `edit 1`, 2 for `edit 2` (edits made from the columns of a table file count too), so noise edits without a seed are independent of each other, and the summary shows the seed actually used. Adding, removing or reordering earlier edits changes the numbers and with them the noise; to keep the result independent of that, write `seed` yourself. Two edits with the same explicit `seed` use the same random numbers.

<a id="edit-apply"></a>
## Adding to or multiplying the original value: apply

|`apply`|What goes into the frame|Used for|
|---|---|---|
|`set` (when left out)|The value itself; it replaces the original value|Replacing values by a designed curve|
|`add`|Original value + the value|A fixed offset, a drift over time, ripple or noise on top|
|`multiply`|Original value × the value|Gain errors, fading to 0; the value is a factor without a unit|

`value`, `points`, `table`, `wave` and `from` can all be added or multiplied; `raw`, state texts and strings of bytes can only replace. Some common uses:

- 5 V too high all the time: `value: 5` with `apply: add`. The 401.2 V of `vehicle.asc` become 406.2 V.
- Drifting up by 5 V in one minute: `points: [[0, 0], [60, 5]]`, `connect: linear`, `outside: hold` with `apply: add`.
- Fading to 0 in two seconds: `points: [[0, 1], [2, 0]]`, `connect: linear`, `outside: hold` with `apply: multiply`.
- Noise on top: `wave: {type: noise, mean: 0, sigma: 0.5}` with `apply: add`.

**When one signal has several edits, they act one after another in the order listed**: `add` and `multiply` take the value left by the edits before them as the original value. `data/can/signals/edit-wave.yaml` first sets the voltage to 400 V and then adds a sine with an amplitude of 10 V; its third edit replaces the speed with a sawtooth:

```yaml
sources:                         # the frame files to convert; exactly one source
  - paths: vehicle.asc           # input file; relative to this configuration file
    dbc_by_channel:              # the DBC of each channel; edits look up the signal positions in it
      '1': vehicle.dbc           # signals of channel 1 are looked up in this DBC
outputs:                         # what to write
  can_frames:                    # how to write the frame file
    name: vehicle_wave           # output file name, without extension
    edits:                       # the edits act one after another in the order listed
      - field:                   # edit 1: first set the voltage to 400 V
          frame_id: '0x1E5'      # message BMS_Status
          signal: PackVoltage    # its voltage signal
        value: 400               # a fixed 400 V
      - field:                   # edit 2: add a sine to the result of edit 1
          frame_id: '0x1E5'      # message BMS_Status
          signal: PackVoltage    # the same signal as in edit 1
        wave:                    # built-in wave
          type: sine             # sine: offset + amplitude × sin(2π × t / period)
          amplitude: 10          # amplitude 10 V
          period: 4s             # one period is 4 seconds
        apply: add               # add to the present value of the frame; when left out, replace it
      - field:                   # edit 3: replace the speed with a sawtooth
          frame_id: '0x2AE'      # message VCU1
          signal: VehSpd         # its speed signal
        wave:                    # built-in wave
          type: saw              # sawtooth: straight from low up to high, then back to low
          low: 0                 # lowest value 0 km/h
          high: 60               # highest value 60 km/h
          period: 2s             # one period is 2 seconds
          rise: 1                # rise for the whole period and drop straight back to low; 0.5, a triangle, when left out
```

<!-- convert-run -->
```powershell
chronaxis can convert data/can/signals/edit-wave.yaml --output result-folder
```

<!-- convert-output -->
```text
converted      1 source file -> 1 ASC file
output folder  <result-folder>
  vehicle_wave.asc  22 frames  2026-07-03 15:59:06.000 ~ 15:59:09.500
record         <result-folder>\conversion_record_20261228_091300_081477.txt
html report    <result-folder>\conversion_report_20261228_091300_081477.html
file order     merge_by_time (frames sorted by recorded time)
edits          edit 1: PackVoltage in BMS_Status (0x1E5) of vehicle.dbc on channel 1, set to 400 V = code 4000 (0x0FA0), bytes 0-1, little_endian, unsigned
                 5 frames hit, 5 changed, first 2026-07-03 15:59:06.000, last 2026-07-03 15:59:09.500
               edit 2: PackVoltage in BMS_Status (0x1E5) of vehicle.dbc on channel 1, add to the value in the frame, from wave sine (amplitude 10 V, period 4 s, offset 0 V, phase 0 deg), bytes 0-1, little_endian, unsigned
                 5 frames hit, 3 changed, 2 already had the value, first 2026-07-03 15:59:07.000, last 2026-07-03 15:59:09.500
                 values written 390 V to 410 V, max rounding error 0.0289322 V (0.289322 code)
               edit 3: VehSpd in VCU1 (0x2AE) of vehicle.dbc on channel 1, set from wave saw (low 0 km/h, high 60 km/h, period 2 s, rise 1, phase 0 deg), bytes 0-1, big_endian, unsigned
                 7 frames hit, 7 changed, first 2026-07-03 15:59:06.250, last 2026-07-03 15:59:09.250
                 values written 7.5 km/h to 52.5 km/h, max rounding error 0 km/h (0 code)
note           counters and checksums of edited frames were kept as they were, so their checksums may no longer match
```

The voltage frames (`0x1E5` on channel 1):

|Second|400 + 10 × sin(2π × t / 4)|Voltage written (V)|Bytes 0 and 1|
|---|---|---|---|
|0|400 + 0|400|`A0 0F`|
|1|400 + 10|410|`04 10`|
|2|400 + 0|400|`A0 0F`|
|3|400 - 10|390|`3C 0F`|
|3.5|400 - 7.0711 = 392.9289|392.9|`59 0F`|

The factor is 0.1, so 392.9289 V cannot be written; the nearest value, 392.9 V, is taken. The difference of 0.0289 V is the `max rounding error 0.0289322 V (0.289322 code)` of edit 2 in the summary. The `2 already had the value` of edit 2 are the frames at 0 and 2 s: the sine is exactly 0 there, so adding it changes nothing.

The speed follows the sawtooth: 60 × 0.25 / 2 = 7.5 km/h at 0.25 s (code 750 = `02 EE`), 22.5 at 0.75 s, 37.5 at 1.25 s, 52.5 at 1.75 s, and 7.5 again at 2.25 s.

When adding or multiplying, two kinds of frames are not changed and are counted separately, because their original value means nothing and cannot be calculated with:

- the original value is a code that the value table of the DBC marks as invalid (for example Invalid), or NaN or infinity of a float signal;
- the original value itself is outside the minimum and maximum in the DBC, which is most often a start value or an invalid mark that nobody registered.

With `values: raw` the calculation uses raw codes and makes neither of these checks.

<a id="edit-kinds"></a>
## What a value can be

|To write|How|Where it can be used|
|---|---|---|
|A physical value|A number, for example `400` or `-12.5`|DBC signals; `bits` positions with `factor` and `offset`|
|A state text|A text from the value table of the DBC, for example `Charging`; for a `bits` position first give the codes and texts in `choices`|`value`, `points` and the cells of a table file; it can only replace, and only `previous` can join it|
|A raw code|A number, or quoted text such as `'0x0FA0'` or `'0b101'`|`raw`; `bits` positions without `factor` and `offset`; table columns whose header ends in `raw`; everywhere else `values: raw` is needed|
|A string of bytes|Two-digit hexadecimal numbers separated by spaces, for example `'AA BB CC'`, written into the bytes in the order of the frame|`bits` positions of 2 to 64 bytes given by bytes|

**State texts at a `bits` position** need `choices`, the list of codes and texts (the texts of a DBC signal come from the DBC, so it has no `choices`):

```yaml
edits:                        # change raw values of signals in the frames
  - field:                    # the position to change
      channel: 1              # the channel
      frame_id: '0x1E5'       # the message ID
      bits:                   # located by bytes and bits
        byte: 4               # byte 4
        bit: 0                # starting at the lowest bit
        bit_count: 4          # 4 bits
    choices: [[0, Idle], [1, Charging], [2, Discharging]]   # each item is [code, text]
    points:                   # table of points; with choices the values can be texts
      - [0, Charging]         # Charging, code 1, from 0 s
      - [2, Idle]             # Idle, code 0, from 2 s
    outside: hold             # stay at Idle after 2 s
```

<a id="edit-values-raw"></a>
### Writing a DBC signal by raw codes: values: raw

In `points`, `wave` and `from` of a DBC signal, numbers are physical values by default. With `values: raw`, all numbers of this edit are raw codes: they are not scaled, the minimum and maximum of the DBC are not checked, and texts from the DBC value table cannot be written. For example, codes 4000 and 4200 for the voltage (400 V and 420 V):

```yaml
edits:                        # change raw values of signals in the frames
  - field:                    # the signal to change
      frame_id: '0x1E5'       # message BMS_Status
      signal: PackVoltage     # its voltage signal, factor 0.1
    values: raw               # the numbers below are raw codes; physical values when left out
    points:                   # table of points
      - [0, 4000]             # code 4000, that is 400 V
      - [2, '0x1068']         # a code can also be hexadecimal text; 0x1068 = 4200, that is 420 V
    outside: hold             # hold it after 2 s
```

A table file usually does not need it: the headers of a table exported with `values: raw` end in `raw`, and the program reads such columns as raw codes. Writing `values: physical` when such a column is used is an error; delete `values`.

> **The headers of a raw-code table exported by 0.6.0 do not end in `raw`, so the edit that writes it back must have `values: raw`.** Such a table has the same headers as a table of physical values, and the program cannot tell them apart; when `values: raw` is left out there is no error, and the codes in the table are written as if they were physical values. The code 4012 (401.2 V), for example, is taken as 4012 V and written as the code 40120 (`B8 9C`). After writing back, look at `values written` in the summary: it reads `code 4012 to code 4015` when it is right, and `4012 V to 4015 V` when `values: raw` is missing. You can also export the table again; the new headers end in `raw`.

Hexadecimal and binary texts are read bit by bit: on a signed signal a text whose highest bit is 1 is negative, so `'0xFF38'` for a signed 16-bit current is the code -200. Write the quotes: `0xFF38` without quotes is the number 65336, which does not fit into 16 signed bits; the error says so and tells you to add the quotes, which make it the code -200.

<a id="edit-bytes"></a>
## Writing bytes and bits directly

For messages that are not in the DBC, or when you just want to set a byte to some hexadecimal number, locate the place with `bits`; no DBC is needed. `data/can/signals/edit-bytes.yaml` changes three places in the classic message `0x700`, and 12 bytes in a row in the CAN FD message `0x123`:

```yaml
sources:                         # the frame files to convert; exactly one source
  - paths: bytes.asc             # input file; every place is located by bytes and bits, so no DBC is needed
outputs:                         # what to write
  can_frames:                    # how to write the frame file
    name: bytes_edited           # output file name, without extension
    edits:                       # change raw values in the frames
      - field:                   # edit 1: one byte that changes over time
          channel: 1             # the channel is required without a DBC
          frame_id: '0x700'      # the message ID
          bits:                  # located by bytes and bits
            byte: 0              # byte 0; the first byte is 0
        points:                  # the values are raw codes; hexadecimal text needs quotes
          - [0, '0x00']          # 00 from 0 s
          - [1, '0xAA']          # AA from 1 s
          - [3, '0x00']          # 00 again at 3 s
      - field:                   # edit 2: some bits of one byte
          channel: 1             # the channel
          frame_id: '0x700'      # the message ID
          bits:                  # located by bytes and bits
            byte: 1              # byte 1
            bit: 2               # starting at bit 2 of this byte; the lowest bit is bit 0
            bit_count: 3         # 3 bits: 2, 3 and 4; not needed for one bit
        raw: '0b101'             # set these three bits to 101
      - field:                   # edit 3: several bytes in a row, written in order
          channel: 1             # the channel
          frame_id: '0x700'      # the message ID
          bits:                  # located by bytes and bits
            byte: 2              # starting at byte 2
            byte_count: 3        # 3 bytes
        raw: 'AA BB CC'          # bytes 2, 3 and 4 become AA, BB and CC
      - field:                   # edit 4: more than 8 bytes of a CAN FD message
          channel: 1             # the channel
          frame_id: '0x123'      # a CAN FD message of 16 bytes
          bits:                  # located by bytes and bits
            byte: 4              # starting at byte 4
            byte_count: 12       # 12 bytes; more than 8 bytes can only be written as a string of bytes
        points:                  # strings of bytes can change over time too; each one is held until the next point
          - [1, 'A0 A1 A2 A3 A4 A5 A6 A7 A8 A9 AA AB']   # write these 12 bytes from 1 s
          - [3, null]            # change nothing from 3 s on; the original bytes stay
```

<!-- convert-run -->
```powershell
chronaxis can convert data/can/signals/edit-bytes.yaml --output result-folder
```

<!-- convert-output -->
```text
converted      1 source file -> 1 ASC file
output folder  <result-folder>
  bytes_edited.asc  8 frames  2026-07-03 15:59:06.000 ~ 15:59:09.500
record         <result-folder>\conversion_record_20261228_091301_830025.txt
html report    <result-folder>\conversion_report_20261228_091301_830025.html
file order     merge_by_time (frames sorted by recorded time)
edits          edit 1: bits (byte 0, unsigned, value = raw) in frames 0x700 on channel 1, set from 3 points (0 s to 3 s, each value held until the next point, frames outside the table unchanged)
                 4 frames hit, 4 changed, first 2026-07-03 15:59:06.000, last 2026-07-03 15:59:09.000
                 values written 0 to 170, max rounding error 0 (0 code)
               edit 2: bits (byte 1 bits 2-4, unsigned, value = raw) in frames 0x700 on channel 1, set to code 5 (0x5) = 5
                 4 frames hit, 4 changed, first 2026-07-03 15:59:06.000, last 2026-07-03 15:59:09.000
               edit 3: bits (bytes 2-4) in frames 0x700 on channel 1, set to AA BB CC
                 4 frames hit, 4 changed, first 2026-07-03 15:59:06.000, last 2026-07-03 15:59:09.000
               edit 4: bits (bytes 4-15) in frames 0x123 on channel 1, set from 2 points (1 s to 3 s, each value held until the next point, frames outside the table unchanged)
                 4 frames hit, 2 changed, 2 outside the table, first 2026-07-03 15:59:07.500, last 2026-07-03 15:59:08.500
                 values written A0 A1 A2 A3 A4 A5 A6 A7 A8 A9 AA AB
note           counters and checksums of edited frames were kept as they were, so their checksums may no longer match
```

<!-- convert-file: bytes_edited.asc -->
```text
date Fri Jul 03 03:59:06.000 pm 2026
base hex  timestamps absolute
no internal events logged
Begin Triggerblock Fri Jul 03 03:59:06.000 pm 2026
   0.000000 1  700             Rx   d 8 00 16 AA BB CC 06 07 08
   0.500000 CANFD 1 Rx 123 0 0 a 16 00 01 02 03 04 05 06 07 08 09 0A 0B 0C 0D 0E 0F
   1.000000 1  700             Rx   d 8 AA 16 AA BB CC 06 07 08
   1.500000 CANFD 1 Rx 123 0 0 a 16 00 01 02 03 A0 A1 A2 A3 A4 A5 A6 A7 A8 A9 AA AB
   2.000000 1  700             Rx   d 8 AA 16 AA BB CC 06 07 08
   2.500000 CANFD 1 Rx 123 0 0 a 16 00 01 02 03 A0 A1 A2 A3 A4 A5 A6 A7 A8 A9 AA AB
   3.000000 1  700             Rx   d 8 00 16 AA BB CC 06 07 08
   3.500000 CANFD 1 Rx 123 0 0 a 16 00 01 02 03 04 05 06 07 08 09 0A 0B 0C 0D 0E 0F
End TriggerBlock
```

In the original file every `0x700` frame is `01 02 03 04 05 06 07 08` and every `0x123` frame is `00 01 02 ... 0F`. Compared with the written file:

- Byte 0: `00` at 0 s, `AA` at 1 and 2 s, `00` again at 3 s.
- Byte 1 was `02`, binary 0000 0010. Bits 2, 3 and 4 are set to 101 and the others stay, which gives 0001 0110, that is `16`.
- Bytes 2 to 4: `AA BB CC`.
- Bytes 4 to 15 of `0x123`: 0.5 s is before the first point and is not changed; at 1.5 and 2.5 s they are the 12 bytes given; from the empty point at 3 s on nothing is changed, so 3.5 s has the original bytes.

The summary shows codes as decimal numbers: `0 to 170` of edit 1 is `00` to `AA`.

Rules for writing bytes:

- At a position of at most 8 bytes, the value can be one number (`byte_order` is then needed for more than one byte) or a string of bytes (written in order, without any byte order). A position of more than 8 bytes only takes a string of bytes.
- The string must have as many bytes as `byte_count`. A fixed string goes into `raw`; strings that change over time go into `points` or a table file. One edit cannot mix numbers and strings of bytes.

<a id="edit-overflow"></a>
## Rounding and values out of range: overflow

**Rounding.** Values joined between points, values of waves and the results of adding and multiplying seldom fall exactly on a raw code. The program takes the nearest code (exactly between two codes, the even one), and the summary shows the largest difference (`max rounding error`). IEEE float signals take the nearest float and do not show this item. A fixed `value` that replaces the original value is not rounded; it must be exact.

**Out of range.** When a calculated value is outside what can be written, `overflow` decides:

|`overflow`|What happens|
|---|---|
|`error` (when left out)|An error, and this run leaves no output file. The error says which edit, at what time, the calculated value and the allowed range|
|`clamp`|The nearest value that can be written is written, and counted in the summary (`clamped`)|

"What can be written" is: for a DBC signal, values from the minimum to the maximum in the DBC that are not a code marked as invalid in its DBC value table; for signals without a range in the DBC, `bits` positions and edits with `values: raw`, whatever fits into the bits. A point of a table of points that is out of range itself is reported when the configuration is checked, before the run; a point that names a code marked as invalid in the DBC value table is allowed and is written as it is.

`overflow` is used with `points`, `table`, `wave` and `from`, and with `value` together with `apply: add` or `multiply`.

<a id="edit-fields"></a>
## All fields

These are the keys of an item in `edits`. Write one of `field`, `signal` and `table`; write one of `value`, `raw`, `points`, `wave` and `from`, and none of them with `table`.

|Field|Type|Required|When left out|What to write|
|---|---|---|---|---|
|`field`|object|one of `field`, `signal`, `table`|—|The position to change: `frame_id` with `signal` or `bits`, optionally `channel`; see [Where to write](#edit-position)|
|`signal`|string|as above; only in an analysis configuration|—|The name of a signal defined in `signals`; see [In an analysis configuration](#edit-when-fields)|
|`table`|string or list|as above|—|The path of a table file, or a list of paths, relative to this configuration file; see [Editing with a table file](#edit-table)|
|`value`|number or string|one source of values|—|A fixed physical value, or a state text|
|`raw`|whole number, number or string|as above|—|A fixed raw code, or a string of bytes; a float for float signals|
|`points`|list|as above|—|Table of points `[[time, value], ...]` with at least one point; `null` as the value changes nothing from this time on; see [Editing with a table of points](#edit-points)|
|`wave`|object|as above|—|Built-in wave: `type` and its parameters; see [Built-in waves](#edit-wave)|
|`from`|string|as above; only in an analysis configuration|—|The name of another signal or derived item; see [Writing the value of another signal or derived item](#edit-from)|
|`apply`|string|no|`set`|`set` replaces, `add` adds, `multiply` multiplies; see [Adding to or multiplying the original value](#edit-apply)|
|`values`|string|no|`physical`|`physical`: numbers are physical values; `raw`: numbers are raw codes; see [Writing a DBC signal by raw codes](#edit-values-raw). Table columns whose header ends in `raw` always hold raw codes and do not need it|
|`choices`|list|no|no texts|`[[code, text], ...]`, only with `bits` in `field`; codes are whole numbers, and no code and no text may appear twice|
|`connect`|string|no|`previous`|`previous` holds, `linear` uses straight lines, `smooth` a smooth curve; for `points` and `table`|
|`outside`|string|no|`keep`|`keep` changes nothing outside the times of the table, `hold` keeps the values at its ends; for `points` and `table`|
|`repeat`|`forever` or a positive whole number|no|one pass|How many passes; for `points` and `table`|
|`period`|number or string|no|the time from the first to the last point|The length of one pass, as seconds or a duration with a unit; only with `repeat`|
|`origin`|string|no|`file`|Where second 0 is: `file`, `range` (conversion configuration) or `activity` (analysis configuration); see [Where time 0 is](#edit-origin); for `points`, `table` and `wave`|
|`overflow`|string|no|`error`|For values out of range: `error` stops with an error, `clamp` writes the nearest value that can be written; see [Rounding and values out of range](#edit-overflow)|
|`columns`|list|no|all value columns|Use only these columns, written as full headers; only with `table`|
|`signals`|list|when the table has columns read by bits|—|The positions of these columns: `name`, `frame_id` and `bits` are required, `channel`, `choices` and `unit` can be added; only with `table`|
|`ranges`|list|no|the whole file|Only in a conversion configuration: edit only the frames in these time ranges; items with `start` and `end`, written as the top-level [`ranges`](frame-convert.md#convert-range), without names; the start is included, the end is not|
|`when`|object|no|all written frames are edited|Only in an analysis configuration: `{rule: rule name}` or `{window: window name}`; see [Where when starts and ends](#edit-when-span)|

<a id="edit-hit"></a>
## Which frames are edited

- Frames whose channel and message ID (and the frame type in the DBC) match, and that lie in the `ranges` or `when` of the edit (the whole file when left out), are "hit". `ranges` include the start and not the end, judged by the exact times recorded in the file.
- Among the hit frames, these are not changed: frames shorter than the bytes of the signal (nothing is added); for multiplexed signals, frames of another branch; with `only_if` in `bits`, frames that do not satisfy it; frames outside the times of the table of points (`outside: keep`) or after an empty point; frames at a moment when the source of `from` has no valid value; when adding or multiplying, frames whose original value is invalid or outside the DBC range.
- A frame whose old value already equals the value to write counts as hit, not as changed.
- When a time range is cut (top-level `ranges`) or frames are filtered (`filter`), only the written frames count.

**Editing adds and removes no frames; values only change on the frames that exist.** When the points of a table are closer together than the frames, the points between two frames fall on no frame. Say the voltage has one frame per second and the table has six points at 0, 0.2, 0.4, 1, 1.5 and 2 s (held): the values at 0.2, 0.4 and 1.5 s cannot be written, and the summary says `unused points: 3 of 6 had no effect, ...`. For values that change faster you need a recording with more frequent frames first.

**Several edits** are applied in the order written. When several edits of the same signal hit the same frame, with `apply: set` (when left out) the later one counts and the earlier one counts the frame as overridden; `add` and `multiply` continue from the earlier result. Two signals at different positions whose bits overlap are an error (most likely a wrong signal).

<a id="edit-counts"></a>
## Counts in the summary and the conversion record

Each edit gets one line describing it (signal, message and bits, and where the values come from) and a line of counts:

|In the summary|In the record|Meaning|
|---|---|---|
|`frames hit`|`frames hit`|Frames hit|
|`changed`|`changed`|Frames actually changed (compared with the content just before this edit)|
|`already had the value`|`already set`|Frames whose old value already equalled the value to write|
|`outside the table`|`outside table`|Frames not changed because they are outside the times of the table of points; when the last point of the table is an empty point, the frames after it are counted here too. When all frames are here, the times are most likely counted from the wrong moment, see [How to write times](#edit-time)|
|`after an empty point`|`empty point`|Frames not changed because they lie after an empty point and before the next point with a value; when the last point of the table is an empty point, the frames after it are not counted here but in `outside the table`|
|`before the start of the wave`|`before the start`|Frames not changed because the exponential wave has not started|
|`without a value of the source`|`no source value`|Frames not changed because the source of `from` has no valid value at that moment|
|`with an invalid original value`|`original invalid`|When adding or multiplying: frames not changed because the original value is an invalid code|
|`with an original value outside the DBC range`|`original out of range`|When adding or multiplying: frames not changed because the original value is outside the DBC range|
|`on another multiplexer page`|`other mux page`|Frames of another branch of the multiplexer|
|`not matching only_if`|`not only_if`|Frames that do not satisfy `only_if` of `bits`|
|`too short`|`too short`|Frames shorter than the bytes of the signal, skipped|
|`overridden by a later edit`|`overridden`|Frames written and then overridden by a later edit of the same signal|
|`clamped`|`clamped`|With `overflow: clamp`: frames whose value was moved into the range that can be written|
|`first`, `last`|`first change`, `last change`|Times of the first and last changed frame, as recorded in the file|

Items that are 0 are left out. The frames hit are the sum of the items from `changed` to `too short`; `overridden` and `clamped` are counted separately and are not part of the sum.

When the values change over time, or with `apply: add` or `multiply`, a few more lines follow:

|In the summary|In the record|Meaning|
|---|---|---|
|`values written 350 V to 401.2 V`|`values`|The smallest and largest value actually written; with `values: raw` it reads `code 4012 to code 4015`|
|`max rounding error 0.0289322 V (0.289322 code)`|`max rounding`|The largest rounding difference: first the physical value, in brackets in raw codes|
|`unused points`|`unused points`|How many points of the table had no effect, and why|
|`note`|`note`|This column of the table file has no value at all|

With a table file, the line `edit table` gives the file name, the number of rows and which edits its columns became; the printed summary then lists at most 20 edits, and the conversion record lists all of them.

The conversion record also has the counts of the [correction](#edit-fix). Running `edit.yaml` from the beginning of this chapter once more gives this record:

<!-- convert-run -->
```powershell
chronaxis can convert data/can/signals/edit.yaml --output result-folder
```

<!-- convert-record -->
```text
Chronaxis conversion record
created        2026-12-20 01:05:47 +08:00

input          data/can/signals/edit.yaml
source files   1
  1  <examples>\data\can\signals\vehicle.asc

output folder  <result-folder>
output format  ASC, one file per source file
file order     merge_by_time (frames sorted by recorded time)

edits          1
note           counters and checksums were corrected for the messages listed in protection: checksums were recalculated only in frames whose content changed
  edit 1: PackVoltage in BMS_Status (0x1E5) of vehicle.dbc on channel 1, set to 400 V = code 4000 (0x0FA0), bytes 0-1, little_endian, unsigned
    frames hit    5
    changed       5
    already set   0
    first change  2026-07-03 15:59:06.000
    last change   2026-07-03 15:59:09.500

protection     2
  protection 1: BMS_Status (0x1E5) on channel 1: counter BMS_Counter (byte 6 bits 0-3, 0 to 15), checksum BMS_Checksum (byte 7), sum_xor_ff over every byte except byte 7
    checksum     recalculated in 4 frames
    counter      renumbered in 0 frames
    too short    1 frame skipped: shorter than the counter or checksum byte
    source file  0 of 4 checksums do not match the algorithm, 0 counter gaps
  protection 2: VCU1 (0x2AE) on channel 1: counter VCU_Counter (byte 6 bits 0-3, 0 to 15), checksum VCU_Checksum (byte 7), sum_xor_ff over every byte except byte 7
    checksum     recalculated in 0 frames
    counter      renumbered in 0 frames
    source file  0 of 7 checksums do not match the algorithm, 0 counter gaps

output files   1
  vehicle_400V.asc
    sources    vehicle.asc
    frames     22
    from       2026-07-03 15:59:06.000
    to         2026-07-03 15:59:09.500
    date line  2026-07-03 15:59:06.000
    times      recorded date and time
```

You can check an edited file this way: `chronaxis can compare original edited` should report only the edited frames as "content differs", with the same frame count and times (see [Comparing two CAN log files frame by frame](frame-compare.md)); `chronaxis can decode` on both files shows the target signal equal to the written value in the edited time and all other signals unchanged (see [Exporting decoded CAN frames to CSV](frame-decode.md)).

<a id="edit-fix"></a>
## Correcting counters and checksums after editing

> **Without correction, the checksums of edited frames are wrong.** Many messages carry a counter (one more each frame) and a checksum (calculated from the other bytes), which receivers use to tell whether a frame is valid. An edit changes only the bits of the signal; counters and checksums keep their old values, so receivers see a wrong checksum in edited frames. To keep the edited file valid, turn on the correction: write `fix_counter_checksum: true` and list in `protection` which messages have a counter and a checksum, and the algorithm. To write a wrong checksum on purpose for fault injection, leave the correction off.

The correction is written the same way in conversion and analysis configurations, under `outputs.can_frames`.

Without correction, the last line of the summary says so. This example is the same edit as in [`edit.yaml` above](#edit-file), only without correction:

<!-- convert-run -->
```python
from chronaxis import convert_can_files

voltage = {'frame_id': '0x1E5', 'signal': 'PackVoltage'}
result = convert_can_files(['data/can/signals/vehicle.asc'], 'result-folder', name='plain', edits=[{'field': voltage, 'value': 400}],
                           dbc_by_channel={'1': 'data/can/signals/vehicle.dbc'})
print(result.details['edit_note'])
print([line.split()[-1] for line in result.files[0].read_text().splitlines() if ' 1  1E5 ' in line and ' d 8 ' in line])
```

<!-- convert-output -->
```text
counters and checksums of edited frames were kept as they were, so their checksums may no longer match
['91', '8E', '8B', '84']
```

The second line is the last byte, the checksum, of each 8-byte 0x1E5 frame on channel 1: still the original 91, 8E, 8B and 84, while the edited bytes give 9D, 9B, 99 and 93 (the values `edit.yaml` wrote with correction).

### How to write protection

The DBC does not say how a checksum is calculated, so each message is listed with its algorithm. `protection` has one item per message:

|Field|Required|When left out|What to write|
|---|---|---|---|
|`frame_id`|yes|—|The message ID|
|`channel`|no|all channels that have a DBC containing the message|The channel of the message|
|`counter`|yes|—|The name of the counter signal in the DBC; any number of bits; after the maximum in the DBC it goes back to the minimum (`[0|15]` counts 0 to 15 and then 0 again). Without a range in the DBC, all codes the bits can hold are used|
|`checksum`|yes|—|The name of the checksum signal in the DBC; this version supports only 8-bit signals that fill one byte|
|`algorithm`|yes|—|The checksum algorithm; see the table below|
|`polynomial`, `init`, `xor_out`|yes for `crc8`|—|Generator polynomial, initial value and final XOR value of crc8: whole numbers from 0 to 255, or text such as `'0x1D'`|
|`reflect`|no|`false`|For `crc8`: whether input bytes and the result are bit-reversed|
|`bytes`|no|all bytes except the checksum byte|The bytes in the calculation `[first, last]`, both included, for example `[0, 6]`; must not include the checksum byte|

|`algorithm`|How it is calculated|Example|
|---|---|---|
|`sum_xor_ff`|Add the bytes, keep the low 8 bits, XOR with 0xFF|DBC comments often write "(Byte0+Byte1…+Byte6) XOR 0xFF"|
|`sum`|Add the bytes, keep the low 8 bits|—|
|`xor`|XOR the bytes one after another|—|
|`crc8`|8-bit CRC with `polynomial`, `init` and `xor_out`, optionally `reflect: true`|SAE J1850: 0x1D, 0xFF, 0xFF; AUTOSAR CRC8H2F: 0x2F, 0xFF, 0xFF|

For the first frame written by `edit.yaml`: bytes 0 to 6 `A0 0F 83 FF A0 41 50` add up to 0x362; the low 8 bits are 0x62, and 0x62 XOR 0xFF is 0x9D, the checksum written.

### What the correction does

In each frame, the edits are applied first, then the counter is set, and the checksum is calculated last (the checksum includes the byte of the counter).

- **Checksum**: recalculated only in frames whose content changed, that is, edited frames and frames whose counter was changed. Frames without a change stay as they were, including those whose checksum was already wrong.
- **Counter**: in each output file, each listed message counts up by 1 per frame from the original value of its first frame, wrapping around. Counters that were already continuous do not change; where the original file lost a frame and the counter does not follow on, every later frame is renumbered, including frames that were not edited, and the summary gives how many.
- A frame shorter than the byte of the counter or checksum (or the last byte of `bytes`) skips that item and is counted: the frame at 3.5 s in the `edit.yaml` example has only 4 bytes and got only the new voltage.
- Several output files (one per source file, or pieces) each count from their own first frame.

The bundled `vehicle_gap.asc` is `vehicle.asc` without the VCU1 frame at 1.25 s, so the VCU1 counter is 0, 1, 3, 4, 5, 6. `data/can/signals/edit-range.yaml` sets the speed to 100 km/h only in [0, 0.5) s:

```yaml
sources:                         # the frame files to convert; exactly one source
  - paths: vehicle_gap.asc       # the file that lost the VCU1 frame at 1.25 s
    dbc_by_channel:              # the DBC of each channel; edits look up the signal positions in it
      '1': vehicle.dbc           # signals of channel 1 are looked up in this DBC
outputs:                         # what to write
  can_frames:                    # how to write the frame file
    name: speed_100              # output file name without extension
    edits:                       # edit the raw values of signals in the frames
      - field:                   # the signal to change
          frame_id: '0x2AE'      # the VCU1 message
          signal: VehSpd         # its speed signal
        value: 100               # set to 100 km/h
        ranges:                  # edit only the frames in this time range
          - start: vehicle_gap.asc@0    # start (included): second 0 as recorded in the file
            end: vehicle_gap.asc@0.5    # end (excluded): second 0.5
    fix_counter_checksum: true   # correct counters and checksums after editing
    protection:                  # messages with a counter and a checksum, and the algorithm
      - frame_id: '0x2AE'        # the VCU1 message
        counter: VCU_Counter     # counter signal
        checksum: VCU_Checksum   # checksum signal
        algorithm: sum_xor_ff    # add bytes 0 to 6, keep the low 8 bits, XOR 0xFF
```

<!-- convert-run -->
```powershell
chronaxis can convert data/can/signals/edit-range.yaml --output result-folder
```

<!-- convert-output -->
```text
converted      1 source file -> 1 ASC file
output folder  <result-folder>
  speed_100.asc  21 frames  2026-07-03 15:59:06.000 ~ 15:59:09.500
record         <result-folder>\conversion_record_20261228_091307_044093.txt
html report    <result-folder>\conversion_report_20261228_091307_044093.html
file order     merge_by_time (frames sorted by recorded time)
edits          edit 1: VehSpd in VCU1 (0x2AE) of vehicle.dbc on channel 1, set to 100 km/h = code 10000 (0x2710), bytes 0-1, big_endian, unsigned, 1 time range
                 1 frame hit, 1 changed, first 2026-07-03 15:59:06.250, last 2026-07-03 15:59:06.250
protection     protection 1: VCU1 (0x2AE) on channel 1: counter VCU_Counter (byte 6 bits 0-3, 0 to 15), checksum VCU_Checksum (byte 7), sum_xor_ff over every byte except byte 7
                 checksum recalculated in 5 frames, counter renumbered in 4 frames
                 source file: 0 of 6 checksums do not match the algorithm, 1 counter gap
note           counters and checksums were corrected for the messages listed in protection: checksums were recalculated only in frames whose content changed
```

<!-- convert-file: speed_100.asc -->
```text
date Fri Jul 03 03:59:06.000 pm 2026
base hex  timestamps absolute
no internal events logged
Begin Triggerblock Fri Jul 03 03:59:06.000 pm 2026
   0.000000 1  1E5             Rx   d 8 AC 0F 83 FF A0 41 50 91
   0.100000 1  3E8             Rx   d 8 00 34 12 00 00 00 00 00
   0.200000 1  3E9             Rx   d 8 00 00 C0 3F 00 00 00 00
   0.250000 1  2AE             Rx   d 8 27 10 9F 38 00 00 00 F1
   0.300000 1  700             Rx   d 8 01 02 03 04 05 06 07 08
   0.400000 2  1E5             Rx   d 8 AC 0F 83 FF A0 41 50 91
   0.600000 1  7E8             Rx   d 8 00 00 00 00 04 E7 00 00
   0.750000 1  2AE             Rx   d 8 0D CA 9F 38 00 00 01 50
   1.000000 1  1E5             Rx   d 8 AD 0F 83 FF A1 41 51 8E
   1.100000 1  3E8             Rx   d 8 01 64 00 00 00 00 00 00
   1.750000 1  2AE             Rx   d 8 0D D4 9F 38 00 00 02 45
   2.000000 1  1E5             Rx   d 8 AE 0F 83 FF A2 41 52 8B
   2.100000 1  3E8             Rx   d 8 00 35 12 00 00 00 00 00
   2.200000 1  3E9             Rx   d 8 00 00 80 BE 00 00 00 00
   2.250000 1  2AE             Rx   d 8 0D D9 9F 38 00 00 03 3F
   2.600000 1  7E8             Rx   d 8 00 00 00 00 03 20 00 00
   2.750000 1  2AE             Rx   d 8 0D DE 9F 38 00 00 04 39
   3.000000 1  1E5             Rx   d 8 AF 0F 83 FF A7 41 53 84
   3.100000 1  3E8             Rx   d 8 02 00 00 00 00 00 00 00
   3.250000 1  2AE             Rx   d 8 0D E3 9F 38 00 00 05 33
   3.500000 1  1E5             Rx   d 4 AC 0F 83 FF
End TriggerBlock
```

Only the frame at 0.25 s lies in [0, 0.5): its speed becomes `27 10` (10000 = 0x2710, Motorola byte order with the high byte first) and its checksum is recalculated to F1. The frame at 0.75 s is not edited and its counter 1 follows on, so it stays as it was. The four frames from 1.75 s on are not edited either, but their counters 3, 4, 5, 6 do not follow on from 1; they become 2, 3, 4, 5 and their checksums are recalculated: the summary says `counter renumbered in 4 frames`, and the check of the original file `1 counter gap`.

### The original file is checked against the algorithm first

While writing, every frame of each listed message is first calculated from its original bytes with the given algorithm and compared with its original checksum, and the counter is checked for counting up by 1. The summary and the conversion record give per message how many frames of the original file do not match the algorithm (`source file: N of M checksums do not match the algorithm`) and how many counter gaps there are (`counter gaps`). When more than half do not match, a separate `WARNING` line says the algorithm, the bytes or the signals may be wrong; the correction still uses the given algorithm. This example gives BMS_Status the wrong algorithm `sum` on purpose:

<!-- convert-run -->
```python
from chronaxis import convert_can_files

bms = {'frame_id': '0x1E5', 'counter': 'BMS_Counter', 'checksum': 'BMS_Checksum', 'algorithm': 'sum'}
result = convert_can_files(['data/can/signals/vehicle.asc'], 'result-folder', name='wrong_sum', fix_counter_checksum=True, protection=[bms],
                           edits=[{'field': {'frame_id': '0x1E5', 'signal': 'PackVoltage'}, 'value': 400}],
                           dbc_by_channel={'1': 'data/can/signals/vehicle.dbc'})
print(result.details['protection'][0]['warning'])
```

<!-- convert-output -->
```text
in the original file 4 of 4 frames of BMS_Status (0x1E5) on channel 1 do not match checksum sum: the algorithm, the bytes or the counter and checksum signals in protection may be wrong
```

### Counters are renumbered when volumes are sorted by time

Several volumes are by default sorted together by recorded time ([`merge_by_time`](frame-convert.md#convert-file-merge)). When the recorded times of neighbouring volumes overlap, the frames of the two files interleave in the overlap, and the counter of a message no longer looks continuous; with correction on, these frames are renumbered. This comes from the recorded times of the files, not from the edit. One measurement: in ten consecutive real BLF recordings, neighbouring files overlapped by 160 to 210 ms; sorted by time, the VCU1 counter had 201 gaps and the correction renumbered 262 frames; with `file_merge: move_to_follow` in the source (each later file moved as a whole to follow the one before), there were 0. When editing volumes with correction on, write `file_merge: move_to_follow` in the source, or write one output file per source file (each file counts on its own).

### Rules of the correction

- `fix_counter_checksum` and `protection` are only for editing: writing them without `edits` is an error (`false` too).
- With the switch `true`, `protection` must be written: the DBC has no algorithm, and nothing is guessed; `protection` with the switch not `true` is an error as well, so that it is not mistaken for working.
- Turning on the correction and also editing the counter or checksum itself (overlapping bits) is an error; to write your own counter or checksum, turn the correction off.
- A signal in `protection` that is not in that message, a checksum that is not an 8-bit signal filling one byte, a counter or checksum in a multiplexed branch, and the same message listed twice are errors.
- An edited message that is not in `protection` is not an error: its counter and checksum keep their old values, and the summary notes `not corrected (not in protection)` under that edit.
- Not in this version: AUTOSAR E2E profiles with data IDs, 16- and 32-bit CRCs, checksums across bytes.

<a id="edit-when"></a>
## Editing while a condition holds (analysis configuration)

Write `edits` under `outputs.can_frames` of an analysis configuration to replace the raw value of a signal with a given value while writing the frames; each edit can have `when` to edit only during the activities of a rule or the segments of a window, for example "set the voltage to 0 only while charging". To edit the whole file or a few time ranges without a condition, a [conversion configuration](#edit-file) is simpler and needs no analysis configuration; the rules for the value, which frames are edited, and the correction of counters and checksums are the same as above. The other settings of `outputs.can_frames` (format, file name, export range) are in [CAN frame export](can-exports.md).

The bundled [can-edit-rule.yaml](../examples/can-edit-rule.yaml) reads [vehicle_run.asc](../examples/data/can/signals/vehicle_run.asc) (synthetic data: BMS_Status once a second, mode 0, 1, 2, 7 at seconds 0, 1, 2, 3, voltage 401.2, 401.3, 401.4, 401.5 V; the last frame is `0x700` at 4 s, the end of the session). The rule `working` holds while the mode is not Idle (`mode >= 1`); only in its activities is the voltage set to 0, and counters and checksums are corrected. The complete configuration:

```yaml
config_version: 4                # structure version of the analysis file; write the integer 4
dataset:                         # name of this analysis and optional object, session and time range
  name: edit_while_working       # name of this analysis dataset; written into the result identity
sources:                         # the input sources; each gives the data location, format and time interpretation
  - paths: data/can/signals/vehicle_run.asc   # input file, relative to this configuration; the last frame (4 s) ends the session
    dbc_by_channel:              # the DBC used to decode each CAN channel; keys are channel numbers as text
      '1': data/can/signals/vehicle.dbc       # decode channel 1 with this DBC; relative to this configuration file
signals:                         # input fields defined as analysis signals with name, type, unit and validity
  - name: mode                   # mode signal; the rule uses it
    field:                       # the raw field in the source; for CAN the message ID and DBC signal name
      frame_id: '0x1E5'          # the BMS_Status message
      signal: Mode               # 0 is Idle, 1 and 2 are charging and discharging
    valid_for: 1.5s              # one update is valid for at most 1.5 s; the message comes once a second
  - name: pack_voltage           # voltage signal; the edit names it to change its bits in the frames
    field:                       # the raw field in the source; for CAN the message ID and DBC signal name
      frame_id: '0x1E5'          # the BMS_Status message
      signal: PackVoltage        # bytes 0 and 1, factor 0.1 V
    valid_for: 1.5s              # one update is valid for at most 1.5 s; the message comes once a second
rules:                           # rules that find activities or instant changes; each gives events with their own IDs
  - name: working                # rule name; the edit's when refers to it
    rule_type: condition_duration          # an activity lasts while the condition holds
    condition: mode >= 1         # while the mode is not Idle
    minimum_duration: 0s         # the activity starts as soon as the condition holds, without waiting
    duration_comparison: '>='    # a duration not shorter than minimum_duration counts
outputs:                         # extra exports and their formats; the result tables come from the run entry
  can_frames:                    # write the original frames; without scope the whole session is written
    format: asc                  # an ASC text file
    name: vehicle_edited         # output frame file name without extension
    edits:                       # edit the raw values of signals in the frames
      - signal: pack_voltage     # change the bits of pack_voltage from signals
        value: 0                 # set to 0 V
        when:                    # only in the activities of a rule
          rule: working          # frames in each activity [start, end); conditions use the original values
    fix_counter_checksum: true   # correct counters and checksums after editing
    protection:                  # messages with a counter and a checksum, and the algorithm
      - frame_id: '0x1E5'        # the BMS_Status message
        counter: BMS_Counter     # counter signal
        checksum: BMS_Checksum   # checksum signal
        algorithm: sum_xor_ff    # add bytes 0 to 6, keep the low 8 bits, XOR 0xFF
```

Run `chronaxis run can-edit-rule.yaml --output result-folder`. The activity of `working` is [1, 4) s: it starts at 1 s when the mode becomes 1 and is still going at the end of the session at 4 s. In the written [vehicle_edited.asc](../examples/results/can-edit-rule-yaml/exports/export-00000000/vehicle_edited.asc), 0x1E5 on channel 1 is:

|Second|Original|Written|Why|
|---|---|---|---|
|0|`AC 0F 83 FF A0 41 50 91`|`AC 0F 83 FF A0 41 50 91`|The mode is Idle, outside the activity; not edited|
|1|`AD 0F 83 FF A1 41 51 8E`|`00 00 83 FF A1 41 51 4A`|Voltage set to 0 (bytes 0 and 1 `00 00`), checksum recalculated|
|2|`AE 0F 83 FF A2 41 52 8B`|`00 00 83 FF A2 41 52 48`|The same|
|3|`AF 0F 83 FF A7 41 53 84`|`00 00 83 FF A7 41 53 42`|The same|

The checksum of the frame at 1 s: bytes 0 to 6 `00 00 83 FF A1 41 51` add up to 0x2B5; the low 8 bits are 0xB5, and 0xB5 XOR 0xFF is 0x4A. The 0x1E5 frame on channel 2 has no DBC and is not edited; the frame at 4 s is the end of the session, which runs from the first frame up to before the last one, so it is not in the activity. The run summary lists each edit with its counts under `edits` (`3 frames hit, 3 changed`) and the counts of the correction and the check of the original file per message under `protection`; their meaning is in [Counts in the summary and the conversion record](#edit-counts). `run.frame_edits` and `run.frame_protection` in the run manifest and `--format json` hold the same. `chronaxis validate` and `chronaxis explain` list each edit: the signal, its message and bits, the physical value and code written, and `when`.

<a id="edit-when-fields"></a>
### In an analysis configuration

Values (`value`, `raw`, `points`, `table`, `wave`, `apply`, `values` and so on) are written exactly as in a conversion configuration; [All fields](#edit-fields) lists everything. Only these differ:

|Field|In an analysis configuration|
|---|---|
|`signal`|Can stand in for `field`: the name of a signal defined in `signals`; its position in the frames is what is edited. The signal must come from the CAN source being exported. A signal with a `conversion` (unit conversion or factor) is an error, because the value written would not be the value in the frames; write `field` instead. When the signal definition has `choices`, the values can be those texts|
|`when`|`{rule: rule name}` or `{window: window name}`: edit only in the activities of the rule or the segments of the window; when left out, all written frames are edited|
|`origin`|`file` or `activity`; `range` is not possible|
|`from`|Only in an analysis configuration|
|`ranges`|Not possible. To limit the time, write a rule with a [time condition](rules.md#rule-time-conditions) and use `when: {rule: its name}`, or limit the whole analysis with `dataset.domain`|

<a id="edit-when-span"></a>
### Where when starts and ends

- `when: {rule: name}`: edits the frames in each activity [start, end) of the rule, the same span as the calculation scope `scope: {rule: name}`. The start follows the rule's [`selection_origin`](rules.md#duration-selection-origin): `onset` counts from when the condition first holds, `confirmed` from when the duration is confirmed. When the rule has a threshold (`minimum_duration` greater than 0, or the comparison `>`), `selection_origin` must be written; leaving it out fails validation. Without a threshold both starts are the same and it may be left out. For example, with `minimum_duration: 1.5s` in the rule of the example above, `onset` still edits the three frames at 1, 2 and 3 s; `confirmed` waits until the condition has held for 1.5 s, confirms at 2.5 s and edits only the frame at 3 s. The end is the end of the activity; an activity still going at the end of the data lasts to the end of the session.
- **Instant events edit only frames at the same moment**: events of rules such as `rising_edge` and `falling_edge` have one moment only, and only frames at exactly that moment are edited. Other messages are rarely at that moment, so usually no frame is edited; the summary then notes it under that edit. To edit frames a few seconds around the event, use a window:
- `when: {window: name}`: edits the frames in each segment of the window. For example a window around a rising edge with `pre: 0s` and `post: 1s` edits the frames in the second after the event.
- **Conditions use the original values**: edits change only the written file, not the analysis. For example with the condition `pack_voltage > 401.25` and an edit that sets the voltage to 0, the activity is still the time when the original voltage was above 401.25 V; it does not end early because of the 0.
- When the rule has no activity or the window no segment, the edit changes no frame, and the summary shows 0 frames hit.

<a id="edit-activity"></a>
### From the beginning in every activity: origin: activity

The times of `points`, `table` and `wave` normally count from the start of the recording. With `when` and `origin: activity`, they count from the start of each activity (or window segment) instead, and the same curve is played from its beginning in every activity. For example, every time charging starts, the voltage rises from 380 V to 420 V within 1 second.

The bundled [can-edit-activity.yaml](../examples/can-edit-activity.yaml) reads [vehicle_twice.asc](../examples/data/can/signals/vehicle_twice.asc) (synthetic data: BMS_Status every 0.5 s, the voltage always 401 V, the mode Charging from 1 to 3 s and from 5 to 7 s and otherwise Idle; the last frame is the `0x700` at 8 s, which ends the session):

```yaml
config_version: 4                # version of the configuration format; write the integer 4
dataset:                         # name of this analysis, optionally the object, session and time range
  name: edit_each_charge         # name of this analysis data set; written into the result identity
sources:                         # input sources
  - paths: data/can/signals/vehicle_twice.asc # input file, relative to this configuration; the last frame (8 s) ends the session
    dbc_by_channel:              # the DBC of each CAN channel; keys are channel numbers as text
      '1': data/can/signals/vehicle.dbc       # channel 1 is decoded with this DBC
signals:                         # signals of the analysis: name, position and validity
  - name: mode                   # the mode; the rule uses it
    field:                       # position in the source: message ID and DBC signal name
      frame_id: '0x1E5'          # message BMS_Status
      signal: Mode               # 0 is Idle, 1 is Charging
    valid_for: 1s                # one update is used for at most 1 s; the message comes every 0.5 s
  - name: pack_voltage           # the voltage; the edit names it, so its position in the frames is edited
    field:                       # position in the source: message ID and DBC signal name
      frame_id: '0x1E5'          # message BMS_Status
      signal: PackVoltage        # bytes 0 and 1, factor 0.1 V
    valid_for: 1s                # one update is used for at most 1 s; the message comes every 0.5 s
rules:                           # rules that find activities or moments
  - name: charging               # rule name; when refers to it
    rule_type: condition_duration             # one activity for as long as the condition holds
    condition: mode == 1         # while the mode is Charging
    minimum_duration: 0s         # the activity starts as soon as the condition holds
    duration_comparison: '>='    # counts when it lasts at least minimum_duration
outputs:                         # further outputs
  can_frames:                    # write the original frames; without scope the whole session is written
    format: asc                  # an ASC text file
    name: vehicle_charge_curve   # output file name, without extension
    edits:                       # change raw values of signals in the frames
      - signal: pack_voltage     # change the bits of pack_voltage defined in signals
        points:                  # table of points: each point is [time, value]
          - [0, 380]             # 380 V when the activity starts
          - [1, 420]             # 420 V 1 second later
        connect: linear          # a straight line between the two points
        outside: hold            # stay at 420 V after 1 second, until the activity ends
        origin: activity         # times count from the start of each activity; every activity plays the table from its beginning
        when:                    # edit only in the activities of a rule; required with origin: activity
          rule: charging         # frames in each activity [start, end)
    fix_counter_checksum: true   # correct counters and checksums after editing
    protection:                  # messages with a counter and a checksum, and the algorithm
      - frame_id: '0x1E5'        # message BMS_Status
        counter: BMS_Counter     # counter signal
        checksum: BMS_Checksum   # checksum signal
        algorithm: sum_xor_ff    # bytes 0 to 6 added, low 8 bits, XOR 0xFF
```

Run `chronaxis run can-edit-activity.yaml --output result-folder`. The rule `charging` has two activities, [1, 3) s and [5, 7) s. In the written [vehicle_charge_curve.asc](../examples/results/can-edit-activity-yaml/exports/export-00000000/vehicle_charge_curve.asc) these 8 frames changed:

|After the start of the activity|First activity|Second activity|Voltage written|Bytes 0 and 1|Checksum|
|---|---|---|---|---|---|
|0 s|1 s|5 s|380 V|`D8 0E`|`63`, `5B`|
|0.5 s|1.5 s|5.5 s|halfway between 380 and 420, 400 V|`A0 0F`|`99`, `91`|
|1 s|2 s|6 s|420 V|`68 10`|`CF`, `C7`|
|1.5 s|2.5 s|6.5 s|after the last point; `outside: hold` keeps 420 V|`68 10`|`CE`, `C6`|

The other 8 frames are the same as in the original file. The summary says about this edit:

```text
edit 1: PackVoltage in BMS_Status (0x1E5) of vehicle.dbc on channel 1, set from 2 points (0 s to 1 s from the start of each activity, straight lines between points, first and last value held outside the table), bytes 0-1, little_endian, unsigned; when rule charging
  8 frames hit, 8 changed
  values written 380 V to 420 V, max rounding error 0 V (0 code)
```

- `when` is required. An activity starts where [when](#edit-when-span) starts; when the rule has a threshold, `selection_origin` decides from which moment.
- With `repeat`, every activity starts again from the first pass. When an activity is shorter than the curve, the curve stops where the activity ends.
- When the segments of a window overlap, a frame counts from the segment that contains it and started last.
- Times can only be seconds or durations; a table file cannot have `time` columns.

<a id="edit-from"></a>
### Writing the value of another signal or derived item: from

`from` names an item of `signals` or `derived`; every frame gets its value at that moment. There are two uses:

- **Bringing a curve recorded elsewhere into the frames**, for example a speed table (CSV) recorded by a test bench, or a signal of another message.
- **Working out a new value from the original**: first write an expression in `derived`, for example a limit with `minimum(pack_voltage, quantity(401.3, "V"))`, a choice by a condition with `where(...)`, or a calibration table with `lookup(...)`, and then write it into the frames; see [Expressions](expressions.md).

The bundled [can-edit-from.yaml](../examples/can-edit-from.yaml) does both: it writes the bench table [bench_speed.csv](../examples/data/can/signals/bench_speed.csv) (10, 20, 15 and 15 m/s at 0, 1, 2 and 3 s) into the speed of VCU1, and limits the voltage to 401.3 V:

```yaml
config_version: 4                # version of the configuration format; write the integer 4
dataset:                         # name of this analysis, optionally the object, session and time range
  name: edit_from_values         # name of this analysis data set; written into the result identity
sources:                         # input sources
  - name: bus                    # the frame file; it is what is exported and edited below
    paths: data/can/signals/vehicle_run.asc   # input file, relative to this configuration; the last frame (4 s) ends the session
    dbc_by_channel:              # the DBC of each CAN channel; keys are channel numbers as text
      '1': data/can/signals/vehicle.dbc       # channel 1 is decoded with this DBC
    time:                        # how the times of the input are to be read
      clock: bench               # the same start as the bench table: second 0 of the frame file is second 0 of the table
  - name: bench                  # the speed table recorded by the bench; it gives the values to write
    source_type: signal_csv      # a signal table: one time and the values of the columns per row
    path: data/can/signals/bench_speed.csv    # four rows at 0, 1, 2 and 3 s with 10, 20, 15 and 15 m/s
    time_column: seconds         # the header of the time column
    time:                        # how the times of the input are to be read
      unit: s                    # the time column is in seconds
      clock: bench               # the same start as the frame file
signals:                         # signals of the analysis: name, position and validity
  - name: bench_speed            # speed of the bench; edit 1 takes its value
    source: bench                # from the bench table
    field: speed                 # the column in the table
    unit: m/s                    # in m/s; converted to the km/h of the DBC when written into the frames
    valid_for: 1.5s              # one update is used for at most 1.5 s; the table has a row every second
  - name: pack_voltage           # the voltage in the frames; the derived item below uses it
    source: bus                  # from the frame file
    field:                       # position in the source: message ID and DBC signal name
      frame_id: '0x1E5'          # message BMS_Status
      signal: PackVoltage        # bytes 0 and 1, factor 0.1 V
    valid_for: 1.5s              # one update is used for at most 1.5 s; the message comes every second
derived:                         # new values worked out from the signals
  limited_voltage:               # the limited voltage; edit 2 takes its value
    expr: minimum(pack_voltage, quantity(401.3, "V"))    # the smaller of the original voltage and 401.3 V
    unit: V                      # unit of the result
outputs:                         # further outputs
  can_frames:                    # write the original frames; without scope the whole session is written
    source: bus                  # with several sources, say which one is exported
    format: asc                  # an ASC text file
    name: vehicle_from           # output file name, without extension
    edits:                       # change raw values of signals in the frames
      - field:                   # edit 1: replace the speed in the frames with the speed of the bench table
          frame_id: '0x2AE'      # message VCU1
          signal: VehSpd         # its speed signal, in km/h
        from: bench_speed        # each frame gets the value of bench_speed at that moment; the unit is converted
      - signal: pack_voltage     # edit 2: replace the voltage in the frames with the limited one
        from: limited_voltage    # each frame gets the value of limited_voltage at that moment
```

Run `chronaxis run can-edit-from.yaml --output result-folder`; it writes [vehicle_from.asc](../examples/results/can-edit-from-yaml/exports/export-00000000/vehicle_from.asc).

|Second|Written into|Value at that moment|Written|Bytes|
|---|---|---|---|---|
|0.25, 0.75|speed|10 m/s|36 km/h|`0E 10`|
|1.25, 1.75|speed|20 m/s|72 km/h|`1C 20`|
|2.25, 2.75|speed|15 m/s|54 km/h|`15 18`|
|3.25|speed|the bench table ended at 3 s, no value|not changed|`0D E3`|
|0|voltage|401.2 V, not above 401.3|401.2 V, the same as before|`AC 0F`|
|1|voltage|401.3 V|401.3 V, the same as before|`AD 0F`|
|2, 3|voltage|401.4 and 401.5 V, limited to 401.3|401.3 V|`AD 0F`|

The counts in the summary: `7 frames hit, 6 changed, 1 without a value of the source` for edit 1 and `4 frames hit, 2 changed, 2 already had the value` for edit 2.

**Which value a frame gets.** The same value that a rule condition sees at that moment: the latest update at or before it, used no longer than the `valid_for` of the signal. It is worked out from the original file; an edit does not act back on it.

**Frames without a value are not changed** and count as `without a value of the source`. There is no value before the first update, after `valid_for` has run out, when the value is invalid, and **after the records of the source have ended**: after the last record of a source its signals have no value, however much of `valid_for` is left (at the moment of the last record there still is one). To use the last value of a bench table until the end of the frames, add a row at the time the frames end.

**Units.** When the units of both sides are known they are converted, for example m/s to km/h; when they cannot be converted (for example a speed into a voltage), checking the configuration reports an error. When one side has no unit, the number is written as it is. With `apply: multiply` the source is a factor and is not converted.

**States and true/false values.** When the value of the source is a text, the same text is looked up among the texts of the target position and its code is written; when the target does not have this text, the whole run fails. A true/false value cannot be written directly; turn it into a number with `where` first, for example `expr: where(pack_voltage > 401.3, 1, 0)`.

`from` can be combined with `when`, `apply`, `overflow` and `values`; it cannot be combined with `connect`, `outside`, `repeat`, `period` or `origin`, and it cannot be written into a position that takes strings of bytes. A conversion configuration defines no signals and cannot use `from`; use a [table file](#edit-table) instead.

### Export range, resampling and correction

- `scope` still decides which frames are written: for example `scope: {window: after}` writes only the frames in the window segments, and `when` decides which of them are edited.
- `edits` cannot be written together with `resampling`: rebuilt frames have no original value to edit; this is an error.
- Correcting counters and checksums is written and works as in conversion configurations; see [Correcting counters and checksums after editing](#edit-fix). Without correction, the checksums of edited frames are wrong, and the last line of the summary says so.
- The frames are still written by [direct export](can-exports.md#export-path); when the export falls back to frame-by-frame writing, the edits, the correction and their counts are the same.

<a id="edit-python"></a>
## Editing from Python

- **Edits of a conversion configuration**: the `edits`, `fix_counter_checksum`, `protection` and `dbc_by_channel` parameters of `convert_can_files` correspond one to one to the configuration items of the same name and are written the same way; the two Python examples in [Correcting counters and checksums after editing](#edit-fix) call it this way. `details['edits']` and `details['protection']` of the return value hold the description and counts of each edit and each correction, as in the summary; with table files there is also `details['edit_tables']`. The other parameters are in “Converting from Python” of [Converting CAN log files](frame-convert.md). A table of points is a Python list, and an empty point is `None`:

<!-- convert-run -->
```python
from chronaxis import convert_can_files

speed = {'frame_id': '0x2AE', 'signal': 'VehSpd'}
result = convert_can_files(['data/can/signals/vehicle.asc'], 'result-folder', name='ramp', dbc_by_channel={'1': 'data/can/signals/vehicle.dbc'},
                           edits=[{'field': speed, 'points': [[0, 0], [2, 80], [2.5, None]], 'connect': 'linear'}])
frames = result.details['edits'][0]['frames']
print(frames['hit'], frames['changed'], frames['empty_point'], frames['outside_table'])
print(frames['written']['text'])
```

<!-- convert-output -->
```text
7 5 0 2
10 km/h to 80 km/h
```

- **Edits of an analysis configuration** run with the analysis; there is no separate call. `run.frame_edits` and `run.frame_protection` in the run manifest hold the same content.

<a id="edit-limits"></a>
## Limits

- Only frames that exist are changed: no frame is added or removed, and times, channels, IDs and DLCs stay the same. Where a message has no frames, no value you write creates one.
- There are no bit operations (AND, OR, XOR), and values out of range do not wrap around.
- Shape-preserving piecewise cubic interpolation is the only kind of smooth curve.
- A table file must have the layout of exported decoded frames; a raw frame CSV cannot be used as a table file.
- Edits cannot be combined with `resampling`.
- A position of more than 8 bytes is not a number: it only takes strings of bytes and cannot be an analysis signal.

<a id="edit-errors"></a>
## Common errors

An error says which field of which edit it is about (`$.outputs.can_frames.edits[0].points[1]`, for example, is the second point of the first edit); for a table file it gives the file name, row and column.

**Position and value**

|What the error says|Cause|What to do|
|---|---|---|
|`a DBC is only used to export decoded values … and to edit signals`|`dbc_by_channel` without `edits`|Delete `dbc_by_channel`, or write `edits`; for decoded values use `chronaxis can decode`|
|`is not a value … can hold; the nearest are …`|The physical value cannot be written exactly as a code|Write one of the values in the error, or write the code with `raw`|
|`is outside the DBC range of`|The value, or a point of the table of points, is outside the minimum and maximum in the DBC|Correct the value; to write such a code on purpose use `raw` for a fixed value and `values: raw` for a table of points; to move it into the range write `overflow: clamp`|
|`at 1 s the wave gives …, which is outside the DBC range of …`|A value calculated during the run is out of range; this run leaves no output file|Correct the wave, the curve or the number added, or write `overflow: clamp`|
|`is not in the value table of`, `is not in the choices of`|The text is not in the DBC value table or in `choices`|Write one of the texts listed in the error|
|`does not fit in the … bits`, `is unsigned, so its code cannot be negative`|The raw code does not fit into the bits|Correct the code; to write a signed signal as it looks in hexadecimal, use quotes, for example `'0xFF38'`|
|`is outside the range … can hold`|A code in a table of points is outside what the bits of the position can hold (with `values: raw`, or a `bits` position without `factor` and `offset`)|Correct the code; for a signed position written as hexadecimal without quotes, the error tells you to add the quotes, for example `'0xFF38'` is the code -200|
|`is a code, but the values of this edit are physical values of …`|A code such as `'0x0FA0'` where a physical value belongs|Write `values: raw`, or write the physical value|
|`is a text, but with values: raw every value is a raw code`|`values: raw` with a state text as the value|Write the code given in the error, or delete `values: raw`|
|`is a byte string, which is only used with a position given by byte and byte_count`|A string of bytes at a position that is not given by bytes|Write one number, or locate the position with `byte` and `byte_count`|
|`has 2 bytes, but the position … has 3`|The string does not have `byte_count` bytes|Correct the string or `byte_count`|
|`… is a number, but … bytes are not a number`|One number at a position of more than 8 bytes|Write a string of bytes|
|`3 bits from bit 6 up reach past bit 7`|`bit` and `bit_count` go past this byte|For bits that cross into another byte use `start_bit`, `bit_count` and `byte_order`|
|`choices is only used with a position given by bits`|`choices` for a DBC signal|Delete it; the texts of a DBC signal come from the value table of the DBC|
|`is the multiplexer`|The multiplexer signal itself was edited|Edit a signal in its branch; leave its column out of a table file with `columns`|
|`… and edit … change overlapping bits`|The bits of two edited signals overlap at different positions|Check for a wrong signal|

**Table of points, wave and apply**

|What the error says|Cause|What to do|
|---|---|---|
|`write one of value, raw and points`, `write one of value, raw, points and wave`|One edit has two sources of values|Keep one; to use both one after the other, write two edits|
|`is earlier than point …; write the points in time order`|The times go back|Put them in time order|
|`all have the time …; one time can have at most two points`|Three or more points at one time|Keep at most two; they mean a jump from the first value to the second|
|`has only a time of day; write the date too`|The time has no date|Write the date too, or write seconds|
|`the points have dates and times, but the source has no date`|Points with dates and times, but a file without a date|Write seconds|
|`texts from the value table cannot be connected with straight lines`|State texts with `connect: linear` or `smooth`|Delete `connect`, or write the values as numbers|
|`every point is empty (null)`|All points are `null`, so nothing would change|Give at least one point a value|
|`connect is only used with points … or table` and similar|`connect`, `outside`, `repeat`, `origin` or `overflow` with a source of values that does not use it|Delete it, or use `points`|
|`period is only used with repeat`, `the period of a wave is written inside wave`|`period` without `repeat`; the period of a wave written outside it|Add `repeat`; write the period of a wave inside `wave`|
|`is shorter than the time from the first to the last point`|`period` is shorter than the table|Write a longer one, or leave it out|
|`origin: range counts time from the start of each time range, but this edit has no ranges`|`origin: range` without `ranges`|Write `ranges`, or delete `origin`|
|`this time range overlaps range …`|Two time ranges overlap with `origin: range`, so the overlap would have two seconds 0|Make them not overlap, or write two edits|
|`is a text, and a text can only replace what is in the frame`, `raw is the code to write, so it can only replace …`|A text or `raw` with `apply: add` or `multiply`|Delete `apply`, or write a number|

**Table file**

|What the error says|Cause|What to do|
|---|---|---|
|`the table file … does not exist`|Wrong path|A relative path starts at the folder of the configuration file|
|`is not UTF-8 text`|Saved in another encoding|Save it as "CSV UTF-8 (Comma delimited)" in Excel|
|`is not a header such as PackVoltage(1,BMS_Status,vehicle.dbc) …`|A header was changed, or there are other columns|Restore the header of the export, or list only the columns to use in `columns`|
|`was made with …, but channel 1 uses …`|The DBC file name in the header is not the one in the configuration|Use the right table, or correct `dbc_by_channel`|
|`is a bits column, but signals has no entry named …`|The position of a column read by bits is missing|Write `signals` in this edit, or leave this column out with `columns`|
|`there is content here, but the column ended in row …`|A row in the middle of the column has neither `seconds` nor a value|Delete the empty row; to leave a part unchanged, keep `seconds` and empty only the value|
|`is not a number and not in the value table of the signal`|An unknown text in a cell|Write one of the texts listed in the error|
|`the time … is earlier than the row before it`|The rows are out of order, for example after sorting by value|Sort by `seconds` again; list several files in time order|
|`cannot read the time …`, `the time … minus … is …, but the rows before give …`|The `time` column was rewritten by the spreadsheet program|Delete all `time` columns, or export again and change that|
|`can be read two ways`|A cell looks like a number and is also a text from the DBC value table, with different codes|Export again with `values: raw`, or write these points in `points` of the configuration|
|`is a text, but the header of this column ends in raw …`|A state text in a column whose header ends in `raw`|Write the code given in the error; to write texts and physical values, export again without `values: raw`|
|`values is physical, but column … was exported as raw codes`|`values: physical` with a column whose header ends in `raw`|Delete `values`|
|`has more points than the memory budget of … allows`|The table is too large for the memory budget|Write a larger `execution.memory_budget_bytes`, use fewer columns, or edit in several steps|

**Analysis configuration**

|What the error says|Cause|What to do|
|---|---|---|
|`a conversion config has no rules, so an edit cannot depend on a condition here`|An edit in a conversion configuration has `when`|Use `ranges` to edit by time; to edit by a condition, write it in an analysis configuration and use `chronaxis run`|
|`an analysis config limits edits with when, not ranges`|An edit in an analysis configuration has `ranges`|Write a rule with a time condition and refer to it with `when`|
|`origin: activity counts time from the start of each activity, but this edit has no when …`|`origin: activity` without `when`|Write `when`, or delete `origin`|
|`from takes the value of a signal or derived item of an analysis, and a conversion config defines none`|`from` in a conversion configuration|Use a table file, or an analysis configuration|
|`is not a signal or derived item of this config`|The name in `from` is not in `signals` or `derived`|Write one of the names listed in the error|
|`which cannot be converted to …, the unit of …`|The two sides of `from` are not the same kind of quantity|Take another signal, or work the value out in the unit of the target in `derived`|
|`is true or false, and a frame position holds a number`|`from` takes a true/false value|Turn it into a number with `where(NAME, 1, 0)`|
|`none of the texts of … is a text of …`, `gives the text …, but …`|The target does not have the state texts of the source|Use the same texts on both sides, or turn them into codes in `derived`|
| edit 1 changes frames only while rule … is active (when: {rule: …}) …, so write selection_origin | The duration rule referenced by an edit's `when` has a threshold (`minimum_duration` greater than 0, or the comparison `>`) but no `selection_origin`; the two starts edit different frames | Write `selection_origin: onset` (edit from when the condition first holds) or `selection_origin: confirmed` (edit from confirmation) in this rule; see [Where when starts and ends](#edit-when-span). When a calculation also references the rule, the error names the calculation too |

**Correcting counters and checksums**

|What the error says|Cause|What to do|
|---|---|---|
|`is only used when signals are edited`|`fix_counter_checksum` or `protection` without `edits`|Delete them, or write `edits`|
|`fix_counter_checksum: true needs protection`|Correction on without `protection`|Write `protection`, or turn the correction off|
|`protection is only used when fix_counter_checksum is true`|`protection` with the switch not `true`|Write `fix_counter_checksum: true`, or delete `protection`|
|`this edit changes the bits of the counter …`, `… of the checksum …`|Correction on while editing the counter or checksum itself|Turn the correction off, or do not edit these two signals|
|`the checksum must be an 8-bit signal that fills one byte`|The checksum is not an 8-bit signal filling one byte|This version does not support such a checksum; turn the correction off|
|`is already listed in`|The same message is listed twice|List each message once|
|`the checksum is in byte …, so bytes cannot include it`, `… has 8 bytes in the DBC`|`bytes` includes the checksum byte or goes past the message length|Correct `bytes`|
|`algorithm crc8 needs …`, `… is only used with algorithm crc8`|`crc8` lacks a parameter, or another algorithm has `crc8` parameters|Add or delete them|
|`an edited ASC line does not have its data bytes where they were expected`|When writing ASC from ASC, the data bytes of an original line could not be found in the way it is written|The whole conversion fails and writes no file; write BLF (`format: blf`), or convert the original file once first and edit the result|

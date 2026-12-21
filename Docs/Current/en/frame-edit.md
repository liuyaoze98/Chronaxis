# Editing frames by signal

`edits` replace the raw value of a signal in the frames with a given value while a frame file is written: for example to make test data with an abnormal voltage or a speed of 0 for a test bench or another tool. Only the bits of that signal change; the frame count, order, times, channels, IDs, DLCs and all other bits stay the same. Edits are written only in configuration files; the command line has no option for them. The signal to edit is named as in the DBC, or located directly by byte and bit with `bits`.

There are two ways to write an edit. The rules for the value, which frames are edited, the counts in the summary and the correction of counters and checksums are the same for both:

|What you want|Where to write it|Command|See|
|---|---|---|---|
|Edit the whole file, or only some time ranges|`outputs.can_frames.edits` of a conversion configuration; each edit can have `ranges`|`chronaxis can convert CONFIG.yaml --output result-folder`|[Editing the whole file or some time ranges](#edit-file)|
|Edit only while a condition holds, for example only while charging|`outputs.can_frames.edits` of an analysis configuration; each edit can have `when`|`chronaxis run CONFIG.yaml --output result-folder`|[Editing while a condition holds](#edit-when)|

Many messages carry a counter and a checksum; to keep them correct after an edit, see [Correcting counters and checksums after editing](#edit-fix).

Editing is not `resampling`: `resampling` rebuilds frames on an evenly spaced grid (see [CAN frame export](can-exports.md)), while an edit adds and removes no frame and only sets the signal to the given value. The two cannot be written together.

Every example in this chapter can be run as written: open a terminal in the [manual's examples folder](installation.md#find-examples); the bundled data is in `data/can/signals`. `vehicle.dbc` has four messages: BMS_Status (`0x1E5`: voltage, current, mode, temperature, counter, checksum), VCU1 (`0x2AE`: speed, torque, counter, checksum), MuxMsg (`0x3E8`, multiplexed) and FloatMsg (`0x3E9`, single-precision float). `vehicle.asc` holds 22 frames over 4 seconds, with the date line 2026-07-03 15:59:06: BMS_Status once a second with the voltage starting at 401.2 V and rising 0.1 V per frame, plus a short frame of only 4 bytes at 3.5 s; VCU1 every 0.5 s with the speed starting at 35.25 km/h and rising 0.05 per frame; and `0x700` and `0x7E8`, which are not in the DBC, plus one `0x1E5` frame on channel 2. All of this is synthetic data, made for explanation only. In the example output, `<result-folder>` and `<examples>` stand for the actual absolute paths.

<a id="edit-file"></a>
## Editing the whole file or some time ranges (conversion configuration)

Write `outputs.can_frames.edits` in a conversion configuration; the frames are edited while `chronaxis can convert` converts them. Give the DBC of each channel with `dbc_by_channel` in the source (writing it without `edits` is an error). The rest of a conversion configuration (inputs, format, file name, cutting, filtering) is described in [Converting with a configuration file](frame-convert.md#convert-config).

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
record         <result-folder>\conversion_record_20261220_010547_549918.txt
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

Each edit gives the signal and the value to write:

|Field|Required|When left out|What to write|
|---|---|---|---|
|`field`|yes|—|The signal to change, written as the `field` of a signal in an analysis configuration: `frame_id` with a `signal` in the DBC, or `frame_id` with [`bits`](signals.md#signal-bits) (by bytes and bits, without the DBC). `channel` can be left out when exactly one channel has a DBC; then it means all channels that have a DBC containing the message. A bits position needs `channel` when several channels have a DBC. Channels are counted after `channel_map`.|
|`value`|one of `value` and `raw`|—|The physical value to write, or a text from the value table (such as `Charging`)|
|`raw`|one of `value` and `raw`|—|The code itself: a whole number, or text such as `'0x0FA0'`, `'0b101'` or `'-125'` (JSON cannot write hexadecimal numbers)|
|`ranges`|no|the whole file|Edit only the frames in these time ranges: items with `start` and `end`, written as the top-level [`ranges`](frame-convert.md#convert-range), without names|

The table above is for conversion configurations. In an analysis configuration `value` and `raw` follow the same rules; an edit can also name the signal with `signal` and limit itself with `when`, and has no `ranges`; see [How to write an edit in an analysis configuration](#edit-when-fields).

Rules for the value:

- **A physical value must fall exactly on one code**: code = (value - offset) / factor, calculated exactly in decimal; for the voltage with factor 0.1, 400 gives 4000. Writing `400.05` is an error that gives the two nearest values that can be written, `400` and `400.1`.
- **A value outside the minimum and maximum in the DBC is an error**; to write such a code on purpose (for example for fault data), use `raw`. Signals with `[0|0]` in the DBC (no range) and bits signals have no range check.
- **A value-table text** is replaced by its code; a text not in the table is an error that lists the texts of the table.
- **`raw` is only checked against the number of bits**: signed signals by the two's-complement range, and unsigned signals cannot be negative.
- IEEE float signals are written in single or double precision; when a value cannot be written exactly, the nearest float is taken and the summary shows the value actually written.
- The multiplexer signal itself cannot be edited: it decides which signals a frame carries.

<a id="edit-hit"></a>
## Which frames are edited

- Frames whose channel and message ID (and the frame type in the DBC) match, and that lie in the `ranges` of the edit (the whole file when left out), are "hit".
- Among the hit frames, frames shorter than the bytes of the signal are skipped (nothing is added); multiplexed signals change only frames of their own branch; with `only_if` on a bits position, only frames that satisfy it change.
- A frame whose old value already equals the new value counts as hit, not as changed.
- When a time range is cut (top-level `ranges`) or frames are filtered (`filter`), only the written frames count.

**Several edits** are applied in the order written. When several edits of the same signal hit the same frame, the later one wins and the earlier one counts the frame as overridden; two different signals whose bits overlap are an error (most likely a wrong signal).

<a id="edit-counts"></a>
## Counts in the summary and the conversion record

Each edit gets one line describing it (signal, message and bits, the physical value and the code written) and a line of counts:

|In the summary|In the record|Meaning|
|---|---|---|
|`frames hit`|`frames hit`|Frames hit; the sum of the items below|
|`changed`|`changed`|Frames actually changed (compared with the content just before this edit)|
|`already had the value`|`already set`|Frames whose old value already equalled the new value|
|`on another multiplexer page`|`other mux page`|Frames of another branch of the multiplexer|
|`not matching only_if`|`not only_if`|Frames that do not satisfy `only_if` of the bits position|
|`too short`|`too short`|Frames shorter than the bytes of the signal, skipped|
|`overridden by a later edit`|`overridden`|Frames overridden by a later edit of the same signal|
|`first`, `last`|`first change`, `last change`|Times of the first and last changed frame, as recorded in the file|

Items that are 0 are left out. The conversion record also has the counts of the [correction](#edit-fix):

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
record         <result-folder>\conversion_record_20261220_010550_452641.txt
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
### How to write an edit in an analysis configuration

Each item of `edits`:

|Field|Required|When left out|What to write|
|---|---|---|---|
|`signal`|one of `signal` and `field`|—|A signal name from `signals`; its position in the frames is what is edited. The signal must come from the CAN source being exported. A signal with a `conversion` (unit conversion or factor) is an error, because the value written would not be the value in the frames; write `field` instead|
|`field`|one of `signal` and `field`|—|The signal to change, written as the `field` of a signal (`frame_id` with a `signal` in the DBC, or `bits`); it does not have to be defined in `signals`|
|`value`, `raw`|one of the two|—|The physical value or value-table text, or the code; the rules are in [How to write an edit](#edit-values)|
|`when`|no|all written frames are edited|`{rule: rule name}` or `{window: window name}`: edit only in the activities of the rule or the segments of the window|

An analysis configuration has no `ranges` in edits: to limit the time, write a rule with a [time condition](rules.md#rule-time-conditions) and use `when: {rule: its name}`, or limit the whole analysis with `dataset.domain`.

<a id="edit-when-span"></a>
### Where when starts and ends

- `when: {rule: name}`: edits the frames in each activity [start, end) of the rule, the same span as the calculation scope `scope: {rule: name}`. The start follows the rule's [`selection_origin`](rules.md#duration-selection-origin): `onset` counts from when the condition first holds, `confirmed` from when the duration is confirmed. When the rule has a threshold (`minimum_duration` greater than 0, or the comparison `>`), `selection_origin` must be written; leaving it out fails validation. Without a threshold both starts are the same and it may be left out. For example, with `minimum_duration: 1.5s` in the rule of the example above, `onset` still edits the three frames at 1, 2 and 3 s; `confirmed` waits until the condition has held for 1.5 s, confirms at 2.5 s and edits only the frame at 3 s. The end is the end of the activity; an activity still going at the end of the data lasts to the end of the session.
- **Instant events edit only frames at the same moment**: events of rules such as `rising_edge` and `falling_edge` have one moment only, and only frames at exactly that moment are edited. Other messages are rarely at that moment, so usually no frame is edited; the summary then notes it under that edit. To edit frames a few seconds around the event, use a window:
- `when: {window: name}`: edits the frames in each segment of the window. For example a window around a rising edge with `pre: 0s` and `post: 1s` edits the frames in the second after the event.
- **Conditions use the original values**: edits change only the written file, not the analysis. For example with the condition `pack_voltage > 401.25` and an edit that sets the voltage to 0, the activity is still the time when the original voltage was above 401.25 V; it does not end early because of the 0.
- When the rule has no activity or the window no segment, the edit changes no frame, and the summary shows 0 frames hit.

### Export range, resampling and correction

- `scope` still decides which frames are written: for example `scope: {window: after}` writes only the frames in the window segments, and `when` decides which of them are edited.
- `edits` cannot be written together with `resampling`: rebuilt frames have no original value to edit; this is an error.
- Correcting counters and checksums is written and works as in conversion configurations; see [Correcting counters and checksums after editing](#edit-fix). Without correction, the checksums of edited frames are wrong, and the last line of the summary says so.
- The frames are still written by [direct export](can-exports.md#export-path); when the export falls back to frame-by-frame writing, the edits, the correction and their counts are the same.

<a id="edit-python"></a>
## Editing from Python

- **Edits of a conversion configuration**: the `edits`, `fix_counter_checksum`, `protection` and `dbc_by_channel` parameters of `convert_can_files` correspond one to one to the configuration items of the same name and are written the same way; the two Python examples in [Correcting counters and checksums after editing](#edit-fix) call it this way. `details['edits']` and `details['protection']` of the return value hold the description and counts of each edit and each correction, as in the summary. The other parameters are in “Converting from Python” of [Converting CAN log files](frame-convert.md).
- **Edits of an analysis configuration** run with the analysis; there is no separate call. `run.frame_edits` and `run.frame_protection` in the run manifest hold the same content.

<a id="edit-errors"></a>
## Common errors

|What the error says|Cause|What to do|
|---|---|---|
|`a DBC is only used to export decoded values … and to edit signals`|`dbc_by_channel` without `edits`|Delete `dbc_by_channel`, or write `edits`; for decoded values use `chronaxis can decode`|
|`is not a value … can hold; the nearest are …`|The physical value cannot be written exactly as a code|Write one of the values in the error, or write the code with `raw`|
|`is outside the DBC range of`|The value is outside the minimum and maximum in the DBC|Correct the value; to write such a code on purpose use `raw`|
|`is not in the value table of`|The text is not in the value table|Write one of the texts listed in the error|
|`does not fit in the … bits`, `is unsigned, so its code cannot be negative`|The `raw` code does not fit in the bits|Correct the code|
|`is the multiplexer`|The multiplexer signal itself was edited|Edit a signal in its branch|
|`… and edit … share bits`|The bits of two edited signals overlap at different positions|Check for a wrong signal|
|`a conversion config has no rules, so an edit cannot depend on a condition here`|An edit in a conversion configuration has `when`|Use `ranges` to edit by time; to edit by a condition, write it in an analysis configuration and use `chronaxis run`|
|`is only used when signals are edited`|`fix_counter_checksum` or `protection` without `edits`|Delete them, or write `edits`|
|`fix_counter_checksum: true needs protection`|Correction on without `protection`|Write `protection`, or turn the correction off|
|`protection is only used when fix_counter_checksum is true`|`protection` with the switch not `true`|Write `fix_counter_checksum: true`, or delete `protection`|
|`this edit changes the bits of the counter …`, `… of the checksum …`|Correction on while editing the counter or checksum itself|Turn the correction off, or do not edit these two signals|
|`the checksum must be an 8-bit signal that fills one byte`|The checksum is not an 8-bit signal filling one byte|This version does not support such a checksum; turn the correction off|
|`is already listed in`|The same message is listed twice|List each message once|
|`the checksum is in byte …, so bytes cannot include it`, `… has 8 bytes in the DBC`|`bytes` includes the checksum byte or goes past the message length|Correct `bytes`|
|`algorithm crc8 needs …`, `… is only used with algorithm crc8`|`crc8` lacks a parameter, or another algorithm has `crc8` parameters|Add or delete them|
|`an edited ASC line does not have its data bytes where they were expected`|When writing ASC from ASC, the data bytes of an original line could not be found in the way it is written|The whole conversion fails and writes no file; write BLF (`format: blf`), or convert the original file once first and edit the result|
| edit 1 changes frames only while rule … is active (when: {rule: …}) …, so write selection_origin | The duration rule referenced by an edit's `when` has a threshold (`minimum_duration` greater than 0, or the comparison `>`) but no `selection_origin`; the two starts edit different frames | Write `selection_origin: onset` (edit from when the condition first holds) or `selection_origin: confirmed` (edit from confirmation) in this rule; see [Where when starts and ends](#edit-when-span). When a calculation also references the rule, the error names the calculation too |

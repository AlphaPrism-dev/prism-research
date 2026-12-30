# E2400026 - libObj.so O9R: five exports that start the compass and sensor services and use their settings file replayed

Date: 2026-12-24

Offline Unicorn replay of packaged ILCE-6400 2.00 updater files. No camera, USB, network or live memory capture was
used. Five exports of libObj.so move to `SPEC_READY`: 5 from `LOCATED`.

| Part | Before | After |
| --- | ---: | ---: |
| O9R | 93.21 % | 93.22 % |
| Exported C++ API | 98.17 % | 98.38 % |
| Overall libObj.so | 97.40 % | 97.44 % |

## Inputs and command

The inputs are those of [E3700010](3700010-viewunified2-pas-widget-replay.md).

```
python -m tools.research.libobj_sensor_service_replay --evidence E2400026 --write    # replay, ledger, shard
python -m tools.research.libobj_sensor_service_replay --evidence E2400026 --replay   # replay, compare with ledger
python -m tools.research.libobj_sensor_service_replay --evidence E2400026 --check    # no firmware needed
```

Ledger: [`sensor-service-replay.json`](../libobj-map/sensor-service-replay.json). It lists every address, the case count, and the bytes of each
export that no case executed.

## Observed

### Compass

`compass_init` and `compass_res` have the same code: they get the compass service from `0x7B860C`, which builds it on first use, and
pass it to the start routine `0x7B9434`.

### Sensor requests

`udtr_senser_init` first looks for the file `/root/IAMUPDATER`, which marks an update, and keeps the result.

- It always registers a synchronous callback on queue 0x4B0231.
- Without the mark it reads backup item 0x4B0000. Only if its byte is 1 or 2 does it register a second callback on queue 0x4B0376.
  The rule 1 or 2 is also that of `ud_send_lsi.elf` in E0413.
- If a registration fails, it prints a message and returns the error.

### Settings file

Both exports work on the file `/setting/.hasp` of 0x58 bytes. What the bytes mean was not established.

- `Read_Hasp(buffer)` returns 1 if it read all 0x58 bytes. Otherwise it writes a report and returns 0.
- `Reset_Hasp()` creates or empties the file, writes 0x58 zero bytes, flushes it and returns 1. If the write fails, it writes a
  report and returns 0. On a camera this overwrites the stored file.

## Replay

- All widgets and objects come from their original constructors. No Sony function was replaced.
- 22 of 22 cases passed.
- The harness runs the listed steps one by one from the same state with the original routines, undoes them, and runs the
  export. The export must make the same calls in the same order with the same arguments. All writable library memory and
  the heap must match byte for byte, without the stack.
- The compass ran closed, open and suspended. The file was missing, whole, short, empty or refused by the file system.
- `udtr_senser_init` ran with the backup values 0, 1, 2, 3 and 0xFF, during an update, and with each queue refused.
- As in E3700013, a call that the rule does not list fails the case.
- Five rules were made wrong on purpose (short file accepted, ones written for zeros, backup value 3 accepted, update ignored,
  compass started without its service). All were rejected where the change makes a difference.

## Assumptions and limits

- The rules cover how the exports use other routines, not what these routines do inside.
- The stand-ins of [E3700007](3700007-viewunified2-playback-icon-replay.md) apply. Nothing was drawn, and how this looks on the camera was not established.
- No driver ran, as in E2400024 and E2400025. The harness gave out service numbers in the layout of E0301.
- The settings file existed only in memory, and its test content was made up. No file from a camera was read.
- Backup item 0x4B0000 was set by hand in the storage image, because the original storage code refuses to change it.
- Not run: the message for a backup item that cannot be read.
- The replay compares the arguments that the rule lists. It would not notice an extra argument.
- What the start routine of the compass does inside is not a claim.

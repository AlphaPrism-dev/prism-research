# E2400028 - libObj.so O9R: five exports that open and close the graphics registers and HDMI-CEC replayed

Date: 2026-12-30

Offline Unicorn replay of packaged ILCE-6400 2.00 updater files. No camera, USB, network or live memory capture was
used. Five exports of libObj.so move to `SPEC_READY`: 4 from `LOCATED` and `rm_reg_exit` from `DECOMPILED`.

| Part | Before | After |
| --- | ---: | ---: |
| O9R | 93.22 % | 93.23 % |
| Exported C++ API | 98.38 % | 98.56 % |
| Overall libObj.so | 97.44 % | 97.48 % |

## Inputs and command

The inputs are those of [E3700010](3700010-viewunified2-pas-widget-replay.md). libObj.so has SHA-256
`60ffd2b0f31f4bc139a7c13a4f62c25cdeb6a531ad5ef35df48471e6e36e88b1`.

```
python -m tools.research.libobj_device_service_replay --evidence E2400028 --write    # replay, ledger, shard
python -m tools.research.libobj_device_service_replay --evidence E2400028 --replay   # replay, compare with ledger
python -m tools.research.libobj_device_service_replay --evidence E2400028 --check    # no firmware needed
```

Ledger: [`device-service-replay.json`](../libobj-map/device-service-replay.json). It lists every address, the case count, and the bytes of each
export that no case executed.

## Observed

### Graphics registers

- `rm_reg_init` (`0x72AE20`) does its work once and returns 0 if the word `0x13F084C` is already set. It opens the graphics
  driver and `/dev/mem`, asks the driver for two values with requests `0x80048206` and `0xC0048202`, and maps memory with the
  first as the length and the second as the offset. It then sends request `0x80048263`.
- It returns -1 if a file does not open, -3 if one of the first two requests fails, and -4 if the last request or the
  mapping fails. After every failure it prints a message, closes the files it opened and can be called again.
- `rm_reg_exit` (`0x72AD60`) does nothing if the registers are not in use. Otherwise it unmaps the shared memory of the
  render queue (0x20000 bytes) and the registers, and closes both files.
- After a failed last request `rm_reg_init` does not unmap the registers.

### Helper thread

`rm_kick_thread_init` (`0x72BDA0`) starts the thread with entry `0x72BCE0` through `0x72F100`, passes it to `0x730970` and
returns 0 in both cases. It registers a routine for the end of the process only the first time.

### HDMI-CEC

- `CEC_init` (`0x839050`) loads a driver file and makes a new object of 8 bytes at each call. If the byte `0x1420C5C` is 0, it
  also sets the service up, starts it, listens for messages and sets the byte.
- `CEC_exit` (`0x838FF0`) stops the service if the byte is set, and deletes the object.
- `CEC_exit` does not clear the pointer `0x1420C58`. A second `CEC_exit` without a `CEC_init` between them would use the deleted object.
  A second `CEC_init` replaces the pointer without deleting the old object.

## Replay

- No Sony function was replaced. 22 of 22 cases passed.
- The harness runs the listed steps one by one from the same state with the original routines, undoes them, and runs the
  export. The export must make the same calls in the same order with the same arguments. All writable library memory and
  the heap must match byte for byte, without the stack.
- `rm_reg_init` ran on a new process, a second time, after `rm_reg_exit`, with each file absent, with each request
  refused and with a refused mapping. `rm_reg_exit` ran closed, open, closed twice, with shared memory, and with a length of 0.
- Eleven rules were made wrong on purpose. Ten were rejected. The eleventh, a missing write of 0 to `0x13F0858`, passed,
  because the word already held 0 in every start state. A start state with 1 was added, and the rule was then rejected.

## Assumptions and limits

- The rules cover how the exports use other routines, not what these routines do inside.
- The stand-ins of [E3700007](3700007-viewunified2-playback-icon-replay.md) and E2400024 to E2400026 apply.
- The graphics driver did not run. The harness gave its answers: a length of 0x10000 (or 0), an offset of 0xF4000000 and no
  graphics memory pool. These numbers were made up. No register was read or written.
- The render queue did not run. For one case the harness set the pointer to its shared memory by hand.
- No thread ran. The harness reports that a thread started and gives its priority as class 0, number 0.
- The CEC driver file and the CEC device do not open here, so only the path that logs the failed load ran.
- Not run: the part of `rm_reg_init` for a driver that reports a graphics memory pool. In the harness the original routine
  `0x6BD2DC` ends the process there, because no pool exists. The rule does not cover that part.
- Not run: the clean-up code for C++ exceptions in `CEC_init`.
- The meaning of the word `0x13F0858` was not established.
- The replay compares the arguments that the rule lists. It would not notice an extra argument.

## Repair of the harness

On `main` every replay based on `viewunified2_orientation_requests` stopped at start-up with an `AttributeError`. Commit
`2211e0fe9` had moved the backup start-up into `BackupBridge.initialize_kernel_backup`, but this caller still passed a
stand-in object to the old method. It now calls the new method. The replays of E2400025 and E2400026 then matched
their committed ledgers again.

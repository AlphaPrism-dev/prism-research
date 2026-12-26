# E2400024 - libObj.so O9R: nine exports that suspend, resume and close the input services replayed

Date: 2026-12-24

Offline Unicorn replay of packaged ILCE-6400 2.00 updater files. No camera, USB, network or live memory capture was
used. Nine exports of libObj.so move to `SPEC_READY`: 9 from `LOCATED`.

| Part | Before | After |
| --- | ---: | ---: |
| O9R | 93.18 % | 93.20 % |
| Exported C++ API | 97.64 % | 98.01 % |
| Overall libObj.so | 97.29 % | 97.36 % |

## Inputs and command

The inputs are those of [E3700010](3700010-viewunified2-pas-widget-replay.md).

```
python -m tools.research.libobj_input_service_replay --evidence E2400024 --write    # replay, ledger, shard
python -m tools.research.libobj_input_service_replay --evidence E2400024 --replay   # replay, compare with ledger
python -m tools.research.libobj_input_service_replay --evidence E2400024 --check    # no firmware needed
```

Ledger: [`input-service-replay.json`](../libobj-map/input-service-replay.json). It lists every address, the case count, and the bytes of each
export that no case executed.

## Observed

The camera has one service object each for the buttons, the touch panel, the infrared remote and the accessory shoe. All exports
below also write a line to the trace log.

### Suspend and resume

`infra_input_sus`, `infra_input_res`, `infra_tp_sus`, `infra_hotshoe_sus` and `infra_hotshoe_res` work alike:

- They get the service, which opens it if nobody uses it yet.
- They call virtual function `0x14` (suspend) or `0x18` (resume). `infra_hotshoe_res` calls the routine `0x84BD54` with its
  argument instead. In the other four the argument only goes to the trace log.
- They give the service back. If it had no other user, this closes it again.

### Give a service back

`InfraInput::ReleaseInstance` and `InfraTp::ReleaseInstance` take the lock of the service (0x7A008C, 0x7B80CE), without a time
limit, and count one user less. If the count is then 0 or below and the service exists, they delete it. `InfraInput` also sets the
count to 0. `InfraTp` does not, so a count below 0 stays.

### End of the subsystem

`infra_sircs_exit` (infrared) and `infra_hotshoe_exit` (shoe) delete the service without looking at the number of users, and clear
the pointer and the count. They take no lock.

## Replay

- All widgets and objects come from their original constructors. No Sony function was replaced.
- 78 of 78 cases passed.
- The harness runs the listed steps one by one from the same state with the original routines, undoes them, and runs the
  export. The export must make the same calls in the same order with the same arguments. All writable library memory and
  the heap must match byte for byte, without the stack.
- The original code opened every service. Cases have no user, one, two, and one after a suspend. The two exports that give a service
  back also ran with a count of 0, set by hand, while the service was open.
- As in E3700013, a call that the rule does not list fails the case.
- Six rules were made wrong on purpose (resume for suspend, another lock, service never deleted, touch count cleared, shoe suspend
  for resume, shoe count kept). All were rejected where the change makes a difference.

## Assumptions and limits

- The rules cover how the exports use other routines, not what these routines do inside.
- The stand-ins of [E3700007](3700007-viewunified2-playback-icon-replay.md) apply. Nothing was drawn, and how this looks on the camera was not established.
- No driver ran. Files in `/dev` and `/tmp` did not open and driver queues did not exist, so the services worked as in a camera whose
  drivers do not answer. What a driver does when a service is suspended is not shown.
- No second thread ran. `pthread_create` and `pthread_join` report success, so the end of the worker threads is not shown.
- The replay compares the arguments that the rule lists. It would not notice an extra argument.
- What the virtual functions and `0x84BD54` do inside is not a claim.

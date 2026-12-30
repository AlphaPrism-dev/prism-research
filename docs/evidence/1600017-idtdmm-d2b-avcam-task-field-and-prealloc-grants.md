# E1600017 — `#idtdmm` `D2B`: six units av-cam picks in one function and requests in another

- **Date:** 2026-12-29
- **Status:** Verified offline (Unicorn replay of the original code). No camera, USB or QEMU run.
- **Test:** `tests/test_idtdmm_d2b_avcam_task_field_and_prealloc_grants.py` (8 tests).
- **Inputs:** ILCE-6400 2.00 `av-cam.bin` (`90d515cf…`), `dmm.ko`, `DmmConfig.bin` (`3e68b4f4…`).
- **Follows:** E1600016, whose sweep also listed units that are stored in objects or returned by functions.

## Result

| Unit | Picked in | Requested through | Grant (PA, size) |
| --- | --- | --- | --- |
| `0x341` | `0x638f7e24` | `0x63940c50` | `0x14e90000`, 0x85200 B |
| `0x2f0` | `0x638f816a` | `0x63940c50` | `0x1a000000`, 0x184200 B |
| `0x2d7` | `0x638f81aa` | `0x638f29e0` | `0x1a000000`, 0x8dd800 B |
| `0x31e` | `0x638b6ff2` | `0x638b6b28` | `0x0`, 0x177c900 B |
| `0x31f` | `0x638b6fda` | `0x638b6b28` | `0x0`, 0xbbe480 B |
| `0x320` | `0x638b6fd4` | `0x638b6b28` | `0x0`, 0x2ef9200 B |

The three grants at PA 0 are expected: E2783 showed that these extents sit under root `0x45a`, which
`DmmConfig.bin` places at base 0.

## Path 1: fields of a task object

`0x638f79fc` fills in an object before a task runs:

- `+0x13c` = `0x341` if an input byte (`+0x5d9`) is set, and `0x2f0` if another (`+0x598`) is set. A
  third condition replaces it with `0x2b1`.
- `+0x134` = `0x2d7` for five values of the field at `+0x1b0`.

Task functions such as `0x638fd140` then request both:

- `+0x13c` goes to `0x63940c50`, the AllocUnitRendezvous wrapper of E2803.
- `+0x134` goes to `0x638f29e0(slot, unit, out)`. This calls AllocNew with rule 5, in mode 0x11 for slot 0
  and mode 1 for the others.

## Path 2: pre-allocation

`0x638aede0` picks a unit from the current mode. When its second argument is not 0, it ends with a tail
call to `0x638b6f8c`, which maps the unit:

| Selected unit | Requested unit |
| --- | --- |
| `0x125`, `0x254`, `0x2b3`, `0x3a8`, `0x50505` | `0x31e` |
| `0x229`, `0x50504` | `0x31f` |
| `0x347`, `0x5056e` | `0x320` |

`0x638af028` calls it and passes the result to `0x638b6b28`, which requests it with AllocNewWait in mode 1.

E2791 noted that another function, `0x63d368e8`, only queries the size of `0x320`. The request is this one.

## Replay

- **`0x2f0`, `0x341`:** E2803's replay, with each key, flag and rule variant. The grant does not change.
- **`0x2d7`:** `0x638f29e0` runs for slots 0 and 1. `dmm.ko` answers directly.
- **The map** `0x638b6f8c` runs for all nine inputs.
- **`0x31e`, `0x31f`, `0x320`:** `0x638b6b28` runs with each unit. `0x347`, already mapped, is the control.

**Declared assumption (opt-in), only for `0x638b6b28`:** E2788's receive loop, at E2788's own wait site
`0x63940e58`. Without it the call returns 0 and nothing is granted.

There are no ORIL slot stub hits.

## Not promoted

- **`0x229` and `0x254`.** `0x63d215f8` can request them unmapped, but `dmm.ko` refuses both. E0870 reads their
  extents as missing from this body's `DmmConfig.bin`. They stay `DECOMPILED`.

## Assumptions and limits

- **The setter and the task functions share one object:** this is an inference. `0x638f68ee` registers the setter
  as a callback at `+0x34` of a task object. The setter and `0x638fd140` both read `+0xe94` of their object
  and pass it to `0x63921ccc`. The test checks these instructions, not a run from one to the other.
- **The conditions** that select each unit are read in the code, not run.
- **Which modes of a camera** reach these paths is not shown.
- **Addresses are first placements** on a fresh VM.
- **Replay, not live QEMU.** E0886 asked for live QEMU rows for D2B, so promoting is a reviewer judgement.

## Shard change

`0x2f0` and `0x341` go from `LOCATED`, and `0x2d7`, `0x31e`, `0x31f` and `0x320` from `DECOMPILED`, to
`SPEC_READY`. D2B: 425 `SPEC_READY`, 102 `DECOMPILED`, 65 `LOCATED`. Three of the six are among E1600011's
audited units, so 138 of those 171 still have no proven owner.

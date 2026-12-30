# E1600013 — `#idtdmm` `D2B`: six owners the call-site scans missed

- **Date:** 2026-12-25
- **Status:** Verified offline (static code plus Unicorn replay). No camera, USB or QEMU run.
- **Test:** `tests/test_idtdmm_d2b_register_and_struct_unit_owner_grants.py` (7 tests).
- **Inputs:** ILCE-6400 2.00 `av-cam.bin`, `libObj.so`, `libmpr.so`, `dmm.ko`, `DmmConfig.bin`.
- **Follows:** E1600011, which left 171 units with no proven ILCE-6400 owner, and E1600012, which
  re-owned four of them.

## Method

I searched `av-cam.bin` and 15 user-space libraries for the other 167 unit numbers, and followed each
load forward through register copies to:

- a call to a function that uses `dmm.ko`'s queue `0x0061003c`, or a caller of one (two levels);
- a store that has the shape of an AllocUnitNew request;
- a store into a struct whose pointer is then passed to such a function.

Loads were Thumb `movw`, `mov.w` and PC-relative literals, including those in IT blocks. `add` and
`sub` immediates (units computed as base plus index) and the struct case were followed only in av-cam,
libObj, libmpr, libInfraMakeScenario and libmprctrl. I read the hits;
most were log line numbers or structure offsets. The scan used scratch scripts. The test checks the
instructions of each owner below, not the scan.

## Owners found

| Unit | Owner | How the unit gets there | Grant (PA, size) |
| --- | --- | --- | --- |
| `0x273` | av-cam `0x63a84fac`, `0x63a8525a` | IT block: `0x2de` if the compared value is above 0x400, else `0x273`. Then `0x63a7d834` (E2794), mode 1. | `0x14000000`, 0x1a9000 B |
| `0x2c5` | av-cam `0x63723ac2` | Default in `r8`, passed to `0x637038a0` (E2795), mode 0x11. | `0x1857ae00`, 0x96000 B |
| `0x3de` | av-cam `0x63723ac2` | The same site, when the selector is 2. | `0xfe138700`, 0x96000 B |
| `0x206` | av-cam `0x63618d6c` | The function writes the whole request on its stack, mode 1. | `0x10b1b900`, 0x240 B |
| `0x1dc` | libObj `0x2aeb3c` | Struct word read by `0x2aea40`, then builder `0x2ac198`, mode 0. | `0x10a42000`, 0xe220 B (at Open) |
| `0x3a2` | libmpr `0x71974a` | Argument to builder `0x719174`, mode 0x11. | `0x16e0d000`, 0x1000 B |

`0x206` has an independent check: after the request, its owner compares the size in the reply with
`0x240`, the size `dmm.ko` grants.

`0x2ac198` and `0x719174` are AllocUnitNew builders that earlier D2B records do not list. Both store
opcode 1 at `+0` and the unit at `+4`, and use queue `0x0061003c`.

## Replay

Each unit is sent from av-cam to the original `dmm.ko` with its owner's field values, on a fresh VM.
Mode 1 and 0x11 requests return one extent. The mode 0 request (`0x1dc`) returns no extent, and the
memory is placed when the handle is opened, as in E2795. There are no ORIL slot stub hits.

## Not promoted

- **`0x1e7`–`0x1ff` (25 units).** libmpr `0x712eec` requests every unit from `0x1e7` to `0x201` in a
  loop. After each one it calls `0x7164ec` with the handle. Its only reference is one entry in a console command table, for
  a memory test. That shows the units can be requested. It does not show which feature owns them.
- **`0x210b78`.** libObj `0x2223ba` fills a 0x18-byte block with the unit at `+4`, -1 at `+0xc` and 1
  at `+0x16`, and puts it in a message for another component. The opcode halfword is 0 there, and the
  receiver was not identified.
- **`0x1dd`, `0x50b5f`, `0x50d73`.** libObj writes these next to a handle it already has
  (`0x1dd` at `0x255c5c`, `0x50b5f` at `0x168d32`, `0x50d73` at `0x17b9e8` and `0x140b4a`). They label
  memory; the request itself was not found.
- **Tables.** Runs of these numbers in data (including Backup) were listed. None was tied to a DMM request.

161 of the 171 audited units still have no proven owner.

## Assumptions and limits

- **Message-equivalent replay.** libObj's and libmpr's code is read, not executed.
- **`0x1dc`'s Open** is av-cam's (E2795). libObj's own Open of that handle was not traced.
- **Which paths run on a camera** is not shown. The two `0x273` functions and `0x63723a6e` have no
  direct callers.
- **The scan is not a proof of absence.** Units passed through C++ virtual calls, object fields or
  more than two call levels are not followed.
- **Replay, not live QEMU.** E0886 asked for live QEMU rows for D2B, so promoting is a reviewer judgement.

## Shard change

`0x273`, `0x2c5` and `0x3de` go from `LOCATED`, and `0x206`, `0x1dc` and `0x3a2` from `DECOMPILED`, to
`SPEC_READY`. D2B: 399 `SPEC_READY`, 116 `DECOMPILED`, 77 `LOCATED`. E1600011's test lists the six with
this record.

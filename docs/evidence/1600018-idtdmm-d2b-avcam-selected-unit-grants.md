# E1600018 — `#idtdmm` `D2B`: five units av-cam selects by a condition, an index or a getter

- **Date:** 2026-12-29
- **Status:** Verified offline (Unicorn replay of the original code). No camera, USB or QEMU run.
- **Test:** `tests/test_idtdmm_d2b_avcam_selected_unit_grants.py` (9 tests).
- **Inputs:** ILCE-6400 2.00 `av-cam.bin` (`90d515cf…`), `dmm.ko`, `DmmConfig.bin` (`3e68b4f4…`).
- **Follows:** E1600017.

## Method

I listed every call to a known request wrapper whose unit is not a constant, and traced where the unit
comes from. I also followed each unproven unit forward through branches, conditional moves and stack
slots to those wrappers. Earlier scans dropped a unit at a conditional move. Both scans used scratch
scripts and are not part of the test.

## Result

| Unit | How it is selected | Request | Grant (PA, size) |
| --- | --- | --- | --- |
| `0x2d8` | width (`+0x14e`) above 0x780; otherwise `0x293` | `0x63918dd2` → `0x63940c50` | `0x1c7c1180`, 0x1fa400 B |
| `0x373` | input byte `+4` is 1; `0x370` when it is 0 | `0x639be87e` → `0x639bae00` | `0xa7000000`, 0x1900000 B |
| `0x37b` | getter `0x63d5f496` | `0x639dc6e6` → `0x63c16054` | `0x1a000000`, 0x1000 B |
| `0x37c` | getter `0x63d5f4a6` | `0x639dc74e` → `0x63c16054` | `0x1a003000`, 0x800 B |
| `0x207` | entry 0 of the table at `0x63e220dc` | `0x639ae06e` → `0x63940dc8` | `0x09916300`, 0x18000 B |

- **`0x37b`, `0x37c`:** each getter returns its unit when the word at `+4` of its object is 0, 1 or 2, and 0
  otherwise.
- **`0x207`:** the table holds `0x207`, `0x209` and `0x26d`. `0x639ae948` takes the index from the first word
  of the record that `0x639ae620` returns. In the image the three records hold 2, 1 and 0.

## Replay

- **`0x2d8`:** E2803's replay, with each key, flag and rule variant.
- **`0x373`:** the wrapper `0x639bae00` runs with the unit. `dmm.ko` answers directly.
- **`0x37b`, `0x37c`:** both getters run for index 0, 2 and 3. `0x639dc6a8` then runs from its start on a
  zeroed object until both replies are stored. It sends the two requests itself, and the second grant
  is placed after the first.
- **`0x207`:** `0x639ae050` runs for all three table entries. `0x639ae620` runs for all three records.

**Declared assumption (opt-in), only for `0x207`:** E2788's receive loop, at E2788's own wait site. Without it
the call returns an error and nothing is granted.

There are no ORIL slot stub hits.

## Assumptions and limits

- **The conditions** for `0x2d8` and `0x373` are read in the code, not run.
- **`0x639dc6a8`** runs on a zeroed object, and the test stops it once both units are stored.
- **Which record `0x639ae620` returns** on a camera depends on its argument, which is not traced.
- **Which paths run on a camera** is not shown.
- **Addresses are first placements** on a fresh VM, except the second of the pair.
- **Replay, not live QEMU.** E0886 asked for live QEMU rows for D2B, so promoting is a reviewer judgement.

## Shard change

`0x2d8` and `0x373` go from `LOCATED`, and `0x207`, `0x37b` and `0x37c` from `DECOMPILED`, to `SPEC_READY`.
D2B: 430 `SPEC_READY`, 99 `DECOMPILED`, 63 `LOCATED`. 133 of the 171 audited units still have no proven owner.
E1600011's test lists the five with this record.

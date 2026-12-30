# E1600026 — `#idtdmm` `D2B`: three units from av-cam's table of video picture buffers

- **Date:** 2026-12-29
- **Status:** Offline replay of the original firmware. No camera or USB.
- **Test:** `tests/test_idtdmm_d2b_avcam_picture_table_units.py` (7 tests).
- **Inputs:** ILCE-6400 2.00 `av-cam.bin` (`90d515cf…`), `backup.ko`, `dmm.ko` and `DmmConfig.bin` (`3e68b4f4…`),
  all from the updater.
- **Follows:** E1600017 (`0x2d7`), E1600020 (`0x297`) and E2803 (the AllocUnitRendezvous path).

## Result

| Unit | Table row | Picture | Grant (first PA, size) |
| --- | --- | --- | --- |
| `0x2d9` | 1, second buffer | 3840×2160 | `0x1a000000`, 0x7e9000 B |
| `0x126` | 20, first buffer | 1920×1080 | `0x24000000`, 0x465000 B |
| `0x127` | 20, second buffer | 1920×1080 | `0x1a000000`, 0x3f4800 B |

## How av-cam reaches them

1. `0x638ee394` fills a table of 21 rows, 0x24 bytes each, from offset 0x70. A row holds the width (+0), height
   (+2), first unit (+4), stride (+0xa), lines (+0xc) and second unit (+0x10).
2. `0x638f7de4` chooses a row. If the low three bits of the setting at `+0x685` are 3, it takes row 20. Otherwise the
   video size at `+0x74` decides, and value 4 gives row 1.
3. `0x63d3b4b4` copies the row into a work object: first unit to `+0x134`, second unit to `+0x13c`.
4. Later code requests the first unit through `0x638f29e0` (AllocUnitNew) and the second through `0x63940c50`
   (AllocUnitRendezvous). Example sites are `0x638fd884` and `0x638fd84a`.

**Replay.** The original functions build the table, choose the row, copy it and make the first request on the
seven-binary VM. The second request runs E2803's replay of `0x63940c50`. `dmm.ko` grants all of them. No behaviour is
supplied, no reply is written, and no slot stub is used.

## Why earlier searches missed them

The unit numbers sit in a table that is copied field by field. No code near a request holds the number.

## Assumptions and limits

- **Not a live row.** A 4K clip recorded in full-system QEMU requested `0x2d7`, row 1's first unit, and got the size
  given here. It did not request `0x2d9`. In HD recording, the site `0x6391585a` requested row 2's second unit
  (`0x295`) from the same field. So the field is used live, but the conditions for a request with row 1 or row 20
  were not found.
- **What setting 3 means is not known.** Row 20 was not seen live.
- **The steps are joined by the test**, which passes each function's result to the next. The code between the copy
  and the requests is read, not run.
- First addresses are those of a fresh VM.

## Shard change

`0x126`, `0x127` and `0x2d9` go from `LOCATED` to `SPEC_READY`. D2B: 487 `SPEC_READY`, 58 `DECOMPILED`, 47 `LOCATED`.

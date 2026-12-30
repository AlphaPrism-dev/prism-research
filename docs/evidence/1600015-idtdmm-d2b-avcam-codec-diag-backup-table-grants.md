# E1600015 — `#idtdmm` `D2B`: nine units av-cam's codec diagnostic requests from Backup tables

- **Date:** 2026-12-29
- **Status:** Verified offline (Unicorn replay of the original code). No camera, USB or QEMU run.
- **Test:** `tests/test_idtdmm_d2b_avcam_codec_diag_backup_table_grants.py` (8 tests).
- **Inputs:** ILCE-6400 2.00 `av-cam.bin`, `backup.ko`, `dmm.ko`, `DmmConfig.bin`, and the 11 Backup
  files `CX62600_*.bin` and `CX62601_*.bin` of the updater.
- **Follows:** E1600014, which left 158 of the audited units with no proven owner.

## Result

av-cam has a built-in diagnostic for its picture decoder and encoder. It does not hold its unit numbers
in code. It reads them from Backup, which is why the literal and call-site scans missed them.

| Unit | Used by | Size av-cam's table asks for | Grant |
| --- | --- | --- | --- |
| `0x384` | decoder, encoder | 0x800000, 0x500000 | 0x800000 B |
| `0x380` | decoder | 0x80000 | 0x80000 B |
| `0x38c` | decoder, encoder | 0xb44, 0x50 | 0xa000 B |
| `0x387` | decoder, encoder (twice) | 0x7e9000, 0xfd2000 | 0xfd2000 B |
| `0x38a` | decoder, encoder | 0x24000, 0x31800 | 0x31800 B |
| `0x369` | decoder | 0x7e9000 | 0xfd2000 B |
| `0x39f` | encoder | 0x4000 | 0x80000 B |
| `0x385` | encoder | 0x500000 | 0x500000 B |
| `0x381` | encoder | 0x4000 | 0x80000 B |

The decoder table also lists `0x37e`, which E2801 already covers. Its grant here, 0x24000 B, is the same size.

## The path

1. `0x6362bcb4` picks the decoder or the encoder from a mode byte at `+7` of its object.
2. `0x6362e238` (decoder, 7 areas) and `0x6362e7dc` (encoder, 8 areas) read three Backup items:

   | | Units | Sizes | Share flags |
   | --- | --- | --- | --- |
   | Decoder | `0x0126000e` | `0x01260010` | `0x01260011` |
   | Encoder | `0x0126000f` | `0x01260012` | `0x01260013` |

3. `0x6362ebd0` loops over the areas. `0x6362e9dc` passes each unit to `0x6362e974`, and `0x6362e1a8`
   builds the AllocUnitNew request: opcode 1, the unit at `+4`, timeout 100000 at `+0xc`, `0x1111` at
   `+0x14` and mode 1 at `+0x16`.
4. `0x6362e100` sends it to `dmm.ko`'s queue `0x0061003c` and waits for the reply on `0x00680110`.
5. If the share flag is 1 (`0x369` and `0x37e`), `0x6362eacc` sends opcode 4, FreeUnit, for the new
   handle. The object keeps the address.

av-cam's own log formats for steps 2 and 3 label the three values as unit type, frame size and share
flag. That is what rules out a chance match with other numbers. The tables are the same in all 11 files.

`docs/avcam-map/cdiag-comp-mem-io-consumers.jsonl` already describes these two functions at other
addresses (`0x6363cfa0`, `0x6363d544`). It did not link the Backup values to DMM units.

## Replay

The original constructor and table function run on the seven-binary VM. `backup.ko` serves the items
from `CX62600_UC2.bin`, av-cam builds the requests, and `dmm.ko` answers. No unit, size or reply is
written by the harness.

- Every request is granted one extent, at least as large as the size in av-cam's table.
- The areas that stay allocated do not overlap.
- `dmm_ctrl_FreeUnitHdlr` runs exactly twice for the decoder and never for the encoder.
- There are no ORIL slot stub hits.

**Declared assumption (opt-in):** E2788's receive loop. When av-cam blocks on this reply queue, `dmm.ko`'s
own thread function `dmm_ctrl_Main` runs once. Without it the call fails with 3 and nothing is granted.

## Not promoted

- **`0x91531`, `0x6101c`, `0x6101d`.** These are in item `0x0126001a`, used for the second encoder core.
  There the code loads the items the other way round: it takes the sizes in `0x0126001b` as units and
  the values in `0x0126001a` as sizes. In the replay it asks for units such as `0xd2f00` and `0x31800`,
  and `dmm.ko` refuses all eight. So av-cam 2.00 never requests these three units here. That the items
  were swapped by mistake is an inference.

No other Backup item in `CX62600_UC2.bin` looks like a table of unproven units. That search used a
scratch script and is not part of the test.

149 of the 171 audited units still have no proven owner.

## Backup layout of E1600010 and E1600012

Those records placed items `0x00bd0003`, `0x00bd0004`, `0x00bd0005` and `0x00bd0008` by packing them
after a known item, and listed that as an inference. The test here reads the file's own directory. It
gives `0xadb7c`, `0xadbbc`, `0xadc5c` and `0xaefa0`, the same offsets, in all 11 files.

## Assumptions and limits

- **A diagnostic owner.** These units belong to a test function. Whether normal shooting uses them, and
  whether a retail camera ever runs the diagnostic, is not shown.
- **Chosen by the test:** the object is built alone, and the table functions are called directly rather than
  through `0x6362bcb4`. The constructor receives the core id that `0x6362c188` passes.
- **Addresses are first placements** on the VM. A running camera can place the units elsewhere.
- **Backup values come from the updater file.** A camera's stored Backup could differ.
- **Replay, not live QEMU.** E0886 asked for live QEMU rows for D2B, so promoting is a reviewer judgement.

## Shard change

`0x380`, `0x381`, `0x384`, `0x38a` and `0x39f` go from `DECOMPILED`, and `0x369`, `0x385`, `0x387` and
`0x38c` from `LOCATED`, to `SPEC_READY`. D2B: 411 `SPEC_READY`, 109 `DECOMPILED`, 72 `LOCATED`.
E1600011's test lists the nine with this record.

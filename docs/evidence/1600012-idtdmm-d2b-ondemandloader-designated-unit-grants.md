# E1600012 — `#idtdmm` `D2B`: libOnDemandLoader.so's fixed and designated units

- **Date:** 2026-12-25
- **Status:** Verified offline (static code plus Unicorn replay). No camera, USB or QEMU run.
- **Test:** `tests/test_idtdmm_d2b_ondemandloader_designated_unit_grants.py` (6 tests).
- **Inputs:** ILCE-6400 2.00 `libOnDemandLoader.so` (`e570a81f…232e`), `CX62600_ALLLANG.bin`
  (`04ca34df…5720`), `av-cam.bin`, `dmm.ko`, `DmmConfig.bin`, and the sizes of four program files.
- **Follows:** E1600010 (the loader's size tables) and E1600011, which left these units as a lead.

## Finding

E1600011 took `0x285`, `0x325`, `0x3ef` and `0x3f5` back from `SPEC_READY` because a byte match was
their only owner evidence. They do have an owner: `Odl_MemArea::fixMemUnit(size, alc_mem)` (`0x7e9c`).

| `alc_mem` | Unit choice |
| ---: | --- |
| 3 | `0x285`, a `movw` at `0x7f06`, for programs up to 0x40000 B. Larger programs are refused. |
| 6 | `Odl_Backup::getDesignatedUnitType(client, program)` (`0x5b6e`) searches Backup item `0x00bd0008`. No size check. |

In both cases the secondary unit equals the primary.

`InfraOnDemandLoader::Main` calls `checkPrgFileSize` (`0x57ee`), then passes the returned size and
`alc_mem` to `fixMemUnit` (`0x5808`), then calls `allocMemUnit` (`0x584c`). If the request leaves
`alc_mem` 0, `checkPrgFileSize` takes byte 6 of the program's row in Backup item `0x00bd0002`.

| Client / program | `alc_mem` | Unit | File size (B) | `dmm.ko` grant |
| --- | ---: | --- | ---: | --- |
| `0x93` / `0xc4` | 3 | `0x285` | 228,228 | `0xfe800000`, 0x40000 B |
| `0x93` / `0xde` | 6 | `0x325` | 94,212 | `0xfe2cb680`, 0x20000 B |
| `0x93` / `0x3c` | 6 | `0x3ef` | 86,788 | `0xfe4e6000`, 0x25800 B |
| `0x93` / `0x3e` | 6 | `0x3f5` | 1,075,588 | `0xfe4ce080`, 0x116680 B |

## Replay

1. The loader's original `checkOdlFileInfo`, `getFileAlcMem`, `setClientId`, `setPrgId`, `fixMemUnit`
   and `allocMemUnit` run in Unicorn. The serviced imports are E1600010's five; any other import fails.
   Each program sends one AllocUnitNew per allocation mode, for the unit in the table.
2. Each unit is sent from av-cam to the original `dmm.ko` with the loader's field values (E2800's
   message-equivalent send). Each reply is one extent, as listed above.

The replay also checks the refusals: 0x40001 B with `alc_mem` 3, and a program with no designated
unit with `alc_mem` 6, both return `0xfc00` and select no unit.

## Assumptions and limits

- **Item offset.** Item `0x00bd0008` is placed at file offset `0xaefa0` by packing (items 6 and 7
  before it), not from a directory. The check is independent of the packing: the three keys at that
  offset are exactly the three programs that item `0x00bd0002` marks `alc_mem` 6.
- **File size.** `checkPrgFileSize`'s own open and seek are not replayed. The size is that of the
  extracted file.
- **File list.** Names come from item `0x00bd0000`, which the constructor reads. The loader can
  switch to list `0x00bd0006` by a key in item 7. That list is in a different order and is not covered.
- **Caller override.** A request can carry its own `alc_mem`. Which requests do is not traced.
- **Replay, not live QEMU.** E0886 asked for live QEMU rows for D2B.

## Shard change

`0x285`, `0x325` and `0x3f5` go from `DECOMPILED`, and `0x3ef` from `LOCATED`, to `SPEC_READY`.
D2B: 393 `SPEC_READY`, 119 `DECOMPILED`, 80 `LOCATED`.

E1600011's test now accepts an audited unit as `SPEC_READY` only if it is listed with the later record
that names its owner. Its fixed D2B totals are gone, since they would change with every such record.

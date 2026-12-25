# E1600010 - libOnDemandLoader.so picks DMM units from two Backup size tables: six units granted (D2B)

2026-12-25. Offline static checks and Unicorn replays for shard `D2B` of
[docs/IDTDMM_RESEARCH_MAP.md](../IDTDMM_RESEARCH_MAP.md). No camera, USB,
service mode, QEMU or network access.

E0883 found a table of `0x1c3b00`..`0x1c4500` and `0x801c4300` values in the
Backup file `CX62600_ALLLANG.bin`, but no code that reads it. Six of those
units stayed `DECOMPILED` with no owner. Five more were later promoted by
E9654 on literal hits that are not code references (`bin/openssl` data and a
`libmpr.so` relocation entry). This record finds the reader,
`libOnDemandLoader.so`, and runs its own selection and send code.

## Inputs

| Input | SHA-256 |
| --- | --- |
| ILCE-6400 2.00 `nflasha15/lib/libOnDemandLoader.so` | `e570a81fa51724675026bd00328ea5878830203e469efb808f4e67268e6f232e` |
| ILCE-6400 2.00 `0110_backup/SYSASTRA-DSLR/DX2/CX62600_ALLLANG.bin` | `04ca34dfe47e205aae570abeaa3302338bc24d35010de17126fa40da24235720` |

Also used: the seven-binary VM of E2783 and E2800, with the ILCE-6400 2.00
`av-cam.bin` and `dmm.ko`. No input is committed.

## How the loader picks a unit (read in the code, checked by the test)

`Odl_Backup::Odl_Backup` (`0x5a80`) reads Backup items into the object with
`Backup_nread`:

| Item | Bytes | Object offset | Use |
| --- | --- | --- | --- |
| `0x00bd0003` | `0x40` | `+0x1970` | Flags. Byte `+0x30` == `0xbd` turns on test mode (`checkOdlTestOn`). |
| `0x00bd0004` | `0xa0` | `+0x19b0` | DDR table: 20 entries of (size, unit type). |
| `0x00bd0005` | `0x40` | `+0x1a50` | ESRAM table: 8 entries of (size, unit type). |

The getters index those tables. `getDdrUnitSize(i)` reads `+0x19b0 + 8*i` and
`getDdrUnitType(i)` reads the word after it. The ESRAM getters do the same at
`+0x1a50`.

`Odl_MemArea::fixMemUnit(size, alc_mem)` (`0x7e9c`) chooses the table from
`alc_mem`:

- 2 or 5: the ESRAM table.
- 3: fixed unit `0x285`, if the size is at most `0x40000`.
- 6: a designated table.
- Any other value: the DDR table.

It walks the table and stores the first type whose size is at least the
program size as the primary unit (`+0x10`). The next type goes in as the
secondary unit (`+0x14`), or the primary again at the end of the table or for
`alc_mem` 5. If the walk reaches a size of 0, it records error `0xfc21`,
returns `0xfc00` and leaves both units 0.

`InfraOnDemandLoader::Main` (`0x5784`) calls `fixMemUnit` with the size and
`alc_mem` from `Odl_FileCtrl::checkPrgFileSize`. It then calls
`allocMemUnit(mode)` (`0x835c`), first with mode 0 and again with 1 and 2 on a
failed completion. `reqDmmCmdAlcUnitNew` (`0x82d0`) builds a zeroed 0x18-byte
`dmm_cmd_base`:

| Offset | Value |
| --- | --- |
| `+0` | opcode 1 |
| `+4` | the unit: primary for mode 0 and 2, secondary for mode 1 |
| `+0xc` | 0 for mode 0 and 1; the timeout for mode 2 |
| `+0x10` | `0x00bd017a` (literal `0x8348`) |
| `+0x14` | the program's user id |
| `+0x16` | `0x11` for mode 0 and 1; 1 for mode 2 |

`Odl_MsgManager::SndMsg` (`0x6770`) copies the message into an
`osal_valloc_msg_wait` buffer and sends it with `osal_snd_msg` to `0x0061003c`
(literal `0x67f0`). `Odl_Debug::Odl_DmmCmdLogRecord` first sends a copy to log
queue `0x008f013a`.

## The Backup items in the file

There is no directory parse here. E0881 places item `0x00bd0002` (`0x4b0` B,
150 eight-byte slots) at file offset `0xad6cc`. Items 3, 4 and 5 are taken to
follow it with no gap, at `0xadb7c`, `0xadbbc` and `0xadc5c`. The test checks
that this layout holds together:

- The last slot of item 2 is `(0xffffffff, 0x000100ff)`, like its other slots.
- Item 3's test-mode byte is 0.
- Both tables list increasing sizes and end in a `(0, 0)` entry.
- Every granted size below equals the table's size for that unit.

| Table | Entry | Size | Unit type |
| --- | ---: | --- | --- |
| DDR | 0 | `0x1000` | `0x1c3b00` |
| DDR | 1 | `0x8000` | `0x1c3c00` |
| DDR | 2 | `0x10000` | `0x1c3d00` |
| DDR | 3 | `0x18000` | `0x1c3e00` |
| DDR | 4 | `0x20000` | `0x1c3f00` |
| DDR | 5 | `0x30000` | `0x1c4000` |
| DDR | 6 | `0x40000` | `0x1c4100` |
| DDR | 7 | `0x50000` | `0x1c4200` |
| DDR | 8 | `0x80000` | `0x1c4300` |
| DDR | 9 | `0xa0000` | `0x1c4400` |
| DDR | 10 | `0x100000` | `0x1c4500` |
| ESRAM | 0 | `0x60000` | `0x39c` |
| ESRAM | 1 | `0x80000` | `0x801c4300` |

E0883 paired each unit with the size of the entry after it (for example
`0x1c4300` with `0xa0000`). The loader reads each entry as size first, then
type, so `0x1c4300` belongs with `0x80000`. The shard notes of E0883 keep the
old pairing; E1600010's notes give the loader's.

## Tools

- **Replay 1 (the loader's own code):** `libOnDemandLoader.so`'s loaded segments in Unicorn. The test calls `fixMemUnit` and `allocMemUnit`. Calls through the PLT to the library's own exports run that code: `reqDmmCmdAlcUnitNew`, `SndMsg`, the `Odl_Backup` getters, `Odl_PrgManager` and `Odl_Debug`. The object links are the ones the `associate` methods store. Only five imports are serviced, as declared contracts:
  - `memset` and `memcpy`: real behaviour.
  - `osal_valloc_msg_wait`: returns 0 and a buffer.
  - `osal_snd_msg`: recorded, returns 0.
  - `osal_snd_sync_direct`: the time service is not modelled and returns an error, so the log time stamp stays 0.

  Any other import stops the run and fails the test.
- **Replay 2 (`dmm.ko`):** E2800's `_send`. av-cam `0x63a7d834` sends each unit with all six words of the loader's message written in just before the send (message-equivalent).
- **Test:** `tests/test_idtdmm_d2b_ondemandloader_unit_table_grants.py` (new, 6 tests, about 17 s).

## Commands and results

```powershell
.\venv\Scripts\python.exe -m unittest tests.test_idtdmm_d2b_ondemandloader_unit_table_grants -v
```

6 tests, OK. Run three times, all OK.

- **Selection.** Each DDR size is checked at its exact value and one byte past the entry below. Each ESRAM case is checked with `alc_mem` 2, plus `0x60000` with 5. The loader's own code gives the expected primary and secondary unit in every case. Modes 0, 1 and 2 each send exactly one message to `0x0061003c` (bytes as in the table above, user id and timeout 0) and one log message to `0x008f013a`.
- **Beyond the tables.** Size `0x100001` with the DDR table and `0x80001` with the ESRAM table both return `0xfc00` and set no unit.
- **Grants.** All 13 units give status `0x8001`, one extent with the table's size, and no ORIL slot stub hits. Each unit is sent three ways (the loader's message, av-cam's own message, and the loader's message with user id 5, mode 1 and timeout 1000) with the same result:

| Unit | Grant (PA, size) |
| --- | --- |
| `0x1c3b00` | `0x23fe8000`, `0x1000` |
| `0x1c3c00` | `0x23ee8000`, `0x8000` |
| `0x1c3d00` | `0x23ed8000`, `0x10000` |
| `0x1c3e00` | `0x23ec0000`, `0x18000` |
| `0x1c3f00` | `0x23e60000`, `0x20000` |
| `0x1c4000` | `0x23e00000`, `0x30000` |
| `0x1c4100` | `0x23e00000`, `0x40000` |
| `0x1c4200` | `0x23f00000`, `0x50000` |
| `0x1c4300` | `0x23f00000`, `0x80000` |
| `0x1c4400` | `0x23f00000`, `0xa0000` |
| `0x1c4500` | `0x23f00000`, `0x100000` |
| `0x39c` | `0xfe000000`, `0x60000` |
| `0x801c4300` | `0xfe3d2000`, `0x80000` |

`0x1c3b00`'s replay PA and size equal its live QEMU row
(`pa=0x23fe8000`, `sz=0x1000`).

## Contract (6 units promoted to `SPEC_READY`)

The six units are `0x1c3c00`, `0x1c4100`, `0x1c4300`, `0x1c4400`, `0x1c4500`
and `0x801c4300`. When `libOnDemandLoader.so` loads a program whose size and
`alc_mem` select one of these units, it requests that unit from `dmm.ko`, and
the original `dmm.ko` grants one extent of the listed size. That size is the
unit's allocation budget and equals the loader's table size. As in E2779, the
PA is first placement on the VM's post-build state.

The other seven units in the tables were already `SPEC_READY`. Their notes and
evidence now name this owner.

## Assumptions and limits

- **Backup item layout.** Items 3, 4 and 5 are placed by packing them after E0881's item 2, not by parsing the Backup directory. The checks above would be unlikely to pass with a wrong offset, but this is an inference.
- **The `Backup_nread` data is the file's data.** On the camera, Backup RAM can differ from the updater file if the tables were changed after installation.
- **Inputs not modelled.** `Odl_PrgManager` is zero-filled, so the user id at `+0x14` and the mode-2 timeout at `+0xc` are 0. The grant does not depend on them: the test also sends each unit as av-cam builds it and with user id 5, mode 1 and timeout 1000, and gets the same grant.
- **Message-equivalent for `dmm.ko`.** The loader runs in its own Unicorn instance. Its message is then written into av-cam's send to reach `dmm.ko`.
- **Replay, not live rows.** E0886 asked for live QEMU for D2B, so promoting by replay is a reviewer judgement.
- **Which programs reach which unit is not shown.** The program sizes and `alc_mem` values come from `Odl_FileInfo` and the load commands, which are not traced here.
- ILCE-6400 2.00 only.

## Shard effect (`D2B` only)

The 6 units go from `DECOMPILED` to `SPEC_READY`, and D2B goes from 96.43% to
96.83%. The overall maturity goes from 96.36% to 96.75% (624 items: 18
LOCATED, 17 DECOMPILED, 589 SPEC_READY).

The rendered map on `main` still showed 77.77%, because E9654 changed the
shard without regenerating it. The regeneration in this change also picks up
E9654's counts.

## Delivery ledger

`docs/map/coverage.toml` row `U-10` (map area `dmm-idt`, backlog phrase:
`ERR_DMM 0xe0b00` live-view/capture errors on sony-a7m3) stays **partial**. Its
gap, sony-a7m3 capture-path verification (frontier F02), is unchanged.

## Next boundary

- The designated-unit table (`0x00bd0008`, `alc_mem` 6) and the fixed unit `0x285` (`alc_mem` 3) are not replayed here.
- E9654's literal hits for `0x1c3d00`, `0x1c3e00`, `0x1c3f00`, `0x1c4000` and `0x1c4200` (`bin/openssl` data and `libmpr.so@0x4b040`, an `R_ARM_RELATIVE` entry) are not code references. This record gives those units a real owner. E9654's other literal-only promotions may need the same check.

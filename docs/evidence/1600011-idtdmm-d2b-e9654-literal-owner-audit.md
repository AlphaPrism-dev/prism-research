# E1600011 — `#idtdmm` `D2B`: audit of E9654's literal-only promotions

- **Date:** 2026-12-25
- **Status:** Verified offline. Shard checks run without firmware; the three
  firmware checks run when the unpacked ILCE-6400 2.00 image is present.
- **Test:** `tests/test_idtdmm_d2b_e9654_literal_owner_audit.py` (7 tests).
- **Audits:** E1600002 (`docs/evidence/1600002-idtdmm-d2b-mass-dmm-ko-grant-verification.md`).
  The D2B shard, its note and `tools/research/dmm_d2b_mass_grant_verify.py`
  call that record "E9654". The same number is also an unrelated ILCE-6700
  record in `docs/map/sources/qemu-a6700.toml`; this record means only the
  D2B mass promotion.
- **Inputs:** ILCE-6400 2.00 unpacked `nflasha3_unpacked/` and
  `nflasha15_unpacked/{lib,bin,codec}`, the same roots E9654 scanned. Nothing
  from them is committed.

## What E9654 did

A D2B item's goal is "the owner and allocation budget" of a DMM unit. E9654
promoted a unit to `SPEC_READY` when:

1. the original `dmm.ko` granted it in Unicorn (non-zero PA and size), and
2. the unit number occurred as an aligned 32-bit word in any file under the
   roots above.

The grant settles the budget. The word match was the only owner evidence for
many units, and it stands for an owner only if it is code that asks DMM for
that unit. The tool stops at the first match per unit and does not look at
what the bytes are.

## Which units were audited

234 D2B items still carry E9654. For 63 of them an older record names an
ILCE-6400 caller (E0872, E0876, E0883 or E0884); those are left as they are.

The other 171 have no ILCE-6400 owner from any record:

- 166 notes say "owner unattributed statically";
- 5 (`0x1ee`, `0x1fd`, `0x240`, `0x2c7`, `0x339`) have a caller only on
  ILCE-7M3 or ZV-1. E0886 already called that "cross-body caller lead only".

## Findings

**Small numbers (162 units).** 162 of the 171 unit numbers are below
`0x10000`, in the range `0x115`–`0x3f5`. Each one occurs as an aligned word in
at least 21 distinct firmware files, and 48 to 3,912 times in total. The files
include `bsa_server` and `libInfraBluetooth.so`, `libcrypto.so.1.0.0`,
`openssl` debug sections, `nand.ko`, `emmc.ko`, `vmlinux.bin` and
`initrd.img`. A match on a number this common names no owner.

**Large numbers (9 units).**

| Unit | Where the word occurs | Reading |
| :--- | :--- | :--- |
| `0x41716`, `0x55416` | `.rel.plt` of 11 and 7 ELF files (libObj.so among them), av-cam data, `initrd.img` | The `.rel.plt` words are `r_info` fields: symbol index `0x417` / `0x554`, type 22 (`R_ARM_JUMP_SLOT`). Two libObj `.text` loads of `0x41716` pass it as `r1` to libObj's internal function `0x7132d0` (nearest export `vdf_if_port_init`); no flow to a DMM request is shown. |
| `0x50b5f`, `0x50d73` | libObj.so `.text` literal pools only | Every load into `r1` is followed by a call to `MWF::ParamStd_Template<unsigned int>::ParamStd_Template(unsigned int)`, so the value becomes an `ObjMsg` parameter. The other loads are `r3` arguments next to `BizPrintf` calls. |
| `0x210b78` | libObj.so `.text` literal pools only | Loaded from two literal-pool words; no flow to a DMM request is shown. |
| `0x91531`, `0x91532` | av-cam `.text` literal pools (and one `bsa_server` debug word) | Loaded at six sites; at the sites inspected the value is stored into a structure or stack field. No flow to a DMM request is shown. |
| `0x81228`, `0x8122c` | `viewUnified6.so` `.rel.dyn`, `wl` data, `bsa_server` symbol table | Relocation and symbol data, not code. |

None of the 9 large numbers is built by a Thumb or ARM movw/movt pair in
av-cam or in any ELF file.

## Change

The 171 units return to the state they had in the shard before E9654, read
from the parent of commit 99c6b8b41: 64 to `LOCATED` and 107 to `DECOMPILED`.
Each keeps `E9654` in its evidence and its E9654 note sentence, so the
`dmm.ko` grant (PA, size, handle) stays on record. `E1600011` is appended,
with a note sentence that says why the match names no owner.

- **D2B:** 389 `SPEC_READY`, 122 `DECOMPILED`, 81 `LOCATED`, 0 `UNMAPPED`
  (was 560 / 15 / 17 / 0 with E1600010).
- `tests/test_idtdmm_d2b_mass_grants.py` checked a floor of 546
  `SPEC_READY`. It now checks 389 and cites this record.

## Leads (not claims)

- `0x325`, `0x3ef` and `0x3f5` are in a third libOnDemandLoader unit table
  (Backup item `0x00bd0008`, near file offset `0xaefa0` of
  `CX62600_ALLLANG.bin`), and `0x285` is a fixed unit in the same loader. A
  replay like E1600010's could give them a real owner.
- The libObj and av-cam loads of `0x210b78`, `0x41716`, `0x91531` and
  `0x91532` could be followed into their callees. Nothing here shows they
  reach DMM.

## Boundaries

Offline static analysis and the existing Unicorn `dmm.ko` grant only. No
camera, USB or emulator run. Firmware bytes stay local.

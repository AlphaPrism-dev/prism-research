# E9231 - A6700 CP resource lookup and window map: the contract behind `dmm_module_GetConfigData` (E9217 / F13)

Date: 2026-11-30. Offline static analysis plus previously measured runtime receipts; no
camera, USB, SD, `/dev/mem`, or QEMU was started for this document. Labels: **[O]**
observed (bytes, disassembly, decompilation, or a recorded guest measurement); **[I]**
inference from [O] facts; **[A]** assumption (a chosen value, not derived); **[U]**
unknown.

This record supersedes one conclusion of
[E9217](9217-a6700-cp-standalone-boot-and-unit-config-boundary.md) §1.5: the
runtime address maps at `0x019CA35C..0x019CA370` are **not** empty at the `INIT1`
fault. They are populated at boot (measured, §5.1), and the stock failure is the
missing **segment-4 window**, not a missing map. The rest of E9217 (the `0x019D8070`
null read, the `0x8F013A` traffic, the dead ends) stands.

Companion records, same date: [E9218](9218-a6700-cp-unit-config-stream-and-init1-progress.md)
holds the runtime receipts for §5 (cp-run-036..044) and the constructed-input limits;
[9232-a6700-cp-unit-config.md](9232-a6700-cp-unit-config.md) is the payload/record contract for the
stream and the second/third readers; [9230-a6700-cp-loader-stage.md](9230-a6700-cp-loader-stage.md)
covers the loader containers and the candidate payload slice. This document is the
lookup/window contract those three depend on. One statement in the loader document is
superseded here: its §5.2 says "nothing in `cpapp-b.bin` writes `0x019CA35C`". That came
from Ghidra's xref list, which has no function object at `0x00551F48`; the writer is
`FUN_00551F48` at `0x551F48` (three stores, `0x551F60/0x551F86/0x551FAE`) and its twin
`FUN_00551FC0` for map B. E9218's measurements confirm they run at boot.

Inputs:

| File | Size | SHA-256 |
| --- | --- | --- |
| `artifacts/a6700-boot/cp-fw/cpapp-b.bin` | 17,892,024 | `61b7fe5c0ce227ea865d799b81fe77ae359b7c5dcd39d13c9c2241d9cad23559` |
| `artifacts/a6700-boot/run/fat/Backup.bin` (stock) | 2,351,065 | `63a1f044ff435c8cf8401233ec93828c19fd846676ec833b1a4c3215f8a25823` |
| `artifacts/a6700-boot/analysis/cp-preload-smoke/Backup-mapB.bin` (constructed) | 2,351,065 | `dd90714328fc9eccadf10567c4fefef4a472c1de1774d79e5121a4b287de123e` |
| `artifacts/a6700-boot/cp-fw/DmmCfg.bin` | 43,972 | `c1d7f0aa9032d4db816195985a15749970586a489b36a8ad43c335e54fba65cd` |

Image geometry [O]: flat ARM32/Thumb-2, Ghidra VA = file offset + `0x108000`; image spans
`0x00108000..0x012182B8`, so `0x019Cxxxx`, `0x019Dxxxx`, `0x023Axxxx`, `0x025xxxxx`
are outside the file (zero-initialised DRAM / `.bss`). `0x00CD0960` and `0x011A6CF0` are
inside the file.

Tooling: the shared headless Ghidra (GhidraMCP 7.1.0) via plain HTTP on
`127.0.0.1:8089` (`program=/cp/cpapp-b.bin`, read-only; no rename, comment, reanalyse or
`disassemble_bytes`), capstone 5.0.7 from `~/qemu-a6700-build/venv`, and
`python -m tools.research.cp_image_index`. Ghidra has no
function object for `0x00551C50`, `0x00551F48`, `0x00551FC0`, `0x00BCD2C0`,
`0x00BCD804`, `0x00BCD868` or `0x00628478`; those were found with `cp_image_index
callers`/`xref` and decoded with capstone (Thumb unless stated). They are named here
`FUN_<addr>` only for reference; nothing in the shared program was modified.

---

## 1. The contract in one paragraph

`FUN_00591F04` is `dmm_module_GetConfigData(dst, len)`: it has **no id parameter**. It
resolves the hard-coded 24-bit resource id `0x00FA0182` through the BK4 database whose
three pointers live at `0x019CA35C/360/364`, requires the record to be **type 8** (an
8-byte value), and treats that value as a 64-bit `space:offset` address. Four 32-byte
window records at `0x00CD0960` must contain the address; the record yields
`mapped = addr - src + dst`, which must be a 32-bit value (`mapped >> 32 == 0`).
`mapped` is then validated by `FUN_005F278C` (a page-table walk), and `len` bytes are
copied from `base + cursor` into `dst`, where `cursor` is the global
`[0x019D8078]` and `base` is the global `[0x019D8074]`. The first call returns 0 only
if (a) the id resolves to a type-8 record, (b) the 64-bit value lies inside a window,
(c) the mapped address's high word is zero, and (d) `FUN_005F278C(mapped) != 0`.

---

## 2. Exact function contracts

### 2.1 `FUN_00591f04` — `dmm_module_GetConfigData` (VA `0x00591F04`, 188 B, Thumb)

Behavioral contract (from Ghidra decompile and Thumb disassembly, `LAB_00591f68` / `LAB_00591f74` return paths):

- **Inputs:** `dst` (`r0`, destination buffer) and `len` (`r1`, byte count).
- **Resource resolution:** Calls `FUN_00bcceda(0x00FA0182)` (string table base `0x00FA0164 + 0x1e` = `"FW_..."`) to obtain a 64-bit `space:offset` address `(lo, hi)`.
- **Window lookup (`0x00CD0960`, 4 × 32-byte entries):** Scans entries `0..3` (`{u64 src @ +0x00, u64 dst @ +0x08, u64 len @ +0x18}`) for `src <= addr < src + len`. If none matches, logs via `FUN_001531a0(lo, hi, "dmm_module_GetConfigData" @ 0x00591FC0, 3)`, clears `[0x019D8074] = 0`, and returns `-1`.
- **Address translation & validation:** Computes `mapped = (addr - src) + dst`. If `(mapped >> 32) != 0`, clears `[0x019D8074] = 0` and returns `-1`. Otherwise calls `FUN_005f278c((u32)mapped)` and stores the result in `[0x019D8074]`.
- **Copy & cursor update:** If `[0x019D8074] == 0`, returns `-1`. If `[0x019D8074] == dst`, resets cursor `[0x019D8078] = 0`; otherwise copies `len` bytes from `[0x019D8074] + [0x019D8078]` to `dst` via `FUN_00612240` and advances `[0x019D8078] += len`. Returns `0`.

Key instructions [O]:

| Address | Instruction | Meaning |
| --- | --- | --- |
| `0x00591F0E` | `movw r0,#0x182` | id low half |
| `0x00591F14` | `movt r0,#0xfa` | r0 = `0x00FA0182`, **the only resource id this function ever reads** |
| `0x00591F0C` | `mov sb,r0` | the caller's r0 (destination buffer) is saved *before* r0 is overwritten |
| `0x00591F18` | `bl 0xbcceda` | resolve id → (r0=lo, r1=hi) |
| `0x00591F2A` | `ldrd r5,r4,[r2]` | record word 0 = address low, word 1 = address high |
| `0x00591F36` | `ldrd r6,ip,[r2,#0x18]` | length low/high at record +0x18 |
| `0x00591F5A` | `ldrd r2,r3,[r2,#8]` | destination low/high at record +0x08 |
| `0x00591F62/64` | `adds r0,r0,r2` / `adcs r1,r3` | mapped = addr - src + dst |
| `0x00591F66` | `beq 0x591f7e` | continue only if the mapped **high word is 0** |
| `0x00591F7E` | `blx 0x5f278c` | validate the 32-bit mapped address |
| `0x00591FA4` | `blx 0x612240` | `memcpy(dst, base+cursor, len)` |
| `0x00591F50` | `adr r2,#0x6c` | `0x591FC0` = `"dmm_module_GetConfigData"` for the error log |

Correction of an evidence artefact [O]: the Ghidra expression
`s_FW__TDL_o2i_align_rightend___o2i_00fa0164 + 0x1e` is only Ghidra symbolising the
constant `0x00FA0182` by the nearest string (`0x00FA0164` is the log format
`"FW: TDL o2i align rightend : o2i input pos clip ..."`). The instruction pair
`movw r0,#0x182; movt r0,#0xfa` proves the operand is the immediate `0x00FA0182`, not a
pointer into the string. The value is a resource id: `(id & 0xFFFFFF) >> 16` = `0xFA`
(module 250), `id & 0xFFFF` = `0x182` (item 386). Other callers of `FUN_00bcceda` pass
ids from the same module space (`0x00FA0009` at `0x3E8736`, `0x00FA006C` at `0x44C4DC`,
`0x00FA017C` at `0x35FF64`, `0x00FA017D` at `0x35E958`, and `0x00FA0179`+`0x99/0x9A/
0x9C/0x9D/0x9F/0xA0` at `0x508A74..0x508C06`), so the module id is a real 8-bit
namespace, not an address. The collision of a few item numbers with the `.rodata`
address of that one format string is what produced the `+0x1e` display.

Return value [O]: `sVar8` starts at `-1` (`movw sl,#0xffff` / `sxth.w r0,sl` at
`0x00591F74`), and is set to 0 only after a successful copy or the `base == dst`
cursor-reset branch. On any failure the function also writes 0 to `[0x019D8074]` and
leaves `[0x019D8078]` unchanged.

Callers [O]: only `thunk_FUN_00591f04` at `0x00BFE4E6` (`b.w 0x591f04`, 4 bytes), called
from four sites inside `FUN_00C00FA8`: `0xC01062` (len `0x14`), `0xC0108E` (len `0x50`),
`0xC0126A` (len `0x14`), `0xC0129A` (len `0x50`). `0x00BFE4EA` is a second veneer
(`r0=0x01A69824, r1=0x2C`, then `b.w 0x591f04`) with **no** xref: dead code. `0x00BFE4F8`
is a getter returning `0x01A69824` (a separate static buffer, used by `FUN_005926a4`).

### 2.2 `FUN_00bcceda` — type-8 read by id (VA `0x00BCCEDA`, 84 B, Thumb)

Behavioral contract:

- **Input:** `id` (`u32`, 24-bit resource ID); module index is `(id & 0xffffff) >> 16`.
- **Locking & lookup:** Locks the module via `FUN_005e8c74((&DAT_011a6cf0)[module])`, looks up the BK4 record via `FUN_00bcd466(id)`, and checks `FUN_00bcd4fc(rec) == 8`.
- **Read & return:** If missing or not type 8, returns `0` (`(u64)0`); otherwise resolves the payload pointer via `FUN_00bcd530(rec)`, loads two 32-bit words (`ldrd`: `lo`, `hi`), unlocks via `FUN_005e8fbc((&DAT_011a6cf0)[module])`, and returns `(hi << 32) | lo`.

`0x00BCCEE8: ubfx r6,r4,#0x10,#8` is the module index; `0x00BCCF08: cmp r0,#8` is the
type test; `0x00BCCF12: ldrd r4,r5,[r0]` is the 8-byte read [O].

### 2.3 `FUN_00bcd466` — BK4 directory lookup (VA `0x00BCD466`, 150 B, Thumb)

Behavioral contract:

- **Input:** `id` (`u32`, 24-bit resource ID); `module = id >> 16`, `entry_idx = id & 0xffff`.
- **Bounds checks:** Verifies `module < u32[[0x019ca35c] + 0x10]` (header directory count), then fetches the 6-byte directory entry `dir = [0x019ca360] + module * 6` and verifies `entry_idx < u16[dir + 0]`.
- **Record resolution:** Computes `rec = [0x019ca364] + (entry_idx + i32[dir + 2]) * 6`. Returns `0` if `i32[rec + 2] == -1` (sentinel) or if either bounds check fails; otherwise returns `rec`.

* `[0x019CA35C]` = block base; `u32[base+0x10]` = directory entry count [O].
* `[0x019CA360]` = directory array, 6 bytes per entry: `{u16 count; u32 first_index}`
  (the code reads the `u32` unaligned at entry+2) [O].
* `[0x019CA364]` = record array, 6 bytes per record: `{u16 tag; u32 value}` where
  `value = (type << 24) | data_offset` [O].
* Record index = `(id & 0xFFFF) + u32(dir+2)`; record = `records + index*6` [O].
* `u32(record+2) == 0xFFFFFFFF` means "no record" (`0x00BCD4F0: adds r1,#1 / it eq /
  moveq r0,#0`) [O].

### 2.4 `FUN_00bcd4fc` — record type (VA `0x00BCD4FC`, 52 B, Thumb)

Behavioral contract:

- **Input:** `rec` (pointer to 6-byte BK4 record).
- **Logic:** Reads `val = u32[rec + 2]` (`(type << 24) | data_offset`) and extracts `t = val >> 24`. If `t == 0` or `t == 0xff` (indirect type), reads `u16[[0x019ca35c] + (val & 0xffffff)]` instead. Returns `t`.

Types seen in the shipped volume: 1 (1-byte), 4 (4-byte, `FUN_00bcce8c`), 8 (8-byte,
`FUN_00bcceda`), plus 0/0xFF indirection [O]. `GetConfigData` accepts **only 8**.

### 2.5 `FUN_00bcd530` — record payload pointer (VA `0x00BCD530`, 62 B, Thumb)

Behavioral contract:

- **Input:** `rec` (pointer to 6-byte BK4 record).
- **Logic:** Reads `val = u32[rec + 2]` and sets an indirection skip `adj = 4` if `(val >> 24) == 0`, `adj = 2` if `(val >> 24) == 0xff`, or `0` otherwise. Returns `[0x019ca35c] + (val & 0xffffff) + adj`.

For type 8 the payload is exactly `base + data_offset`; `FUN_00bcceda` reads two words
there.

### 2.6 `FUN_005f278c` — translated-address check (VA `0x005F278C`, 64 B, **ARM**)

Behavioral contract:

- **Input:** `va` (candidate 32-bit address).
- **Logic:** Zero-initializes a stack attribute word `attr = 0` and calls `FUN_00605a10(va, &attr)` (page-table walk + attribute lookup). If `FUN_00605a10` returns non-zero or `(attr & 4) != 0` (attribute bit 2 vetoes), returns `0`; otherwise returns `va`.

ARM disassembly (`0x005F278C..0x005F27CB`) [O]: `push {r4,r5,fp,lr}`, `str r5,[sp,#4]`
(local=0), `bl 0x605a10`, `cmp r0,#0`, `ldrb r0,[sp,#4]`, `tst r0,#4`,
`movwne r4,#0`. Only the low byte of the attribute word is tested, so only bit 2
matters.

`FUN_00605a10` (VA `0x00605A10`, 376 B, ARM) is an ARMv7 short-descriptor walk rooted in
the MMU context at `0x019DF844` (`L1 = *(u32*)(0x019DF844 + (va>>20)*4)`, `L2 =
*(u32*)(0x019DF848 + ...)`, second-level base `0x019DFA54`); it returns `0` on success
and fills the attribute word, `0xFFFFFFE6` for a faulting/absent descriptor and
`0xFFFFFFEF` for a null output pointer [O decompile]. `0x019DF844` is passed as a
parameter to the MMU initialisers (`FUN_00605d74`, `FUN_00605eb4`, `FUN_006052f8`, ...),
i.e. the context is built at runtime [O xrefs; population is [I] because the tables are
`.bss`].

Consequence for a simulator [I]: `FUN_005f278c` returns 0 — and `GetConfigData` fails —
if the guest MMU is off/zero, or if the mapped page decodes with attribute bit 2 set.

### 2.7 Lock helpers

`FUN_005e8c74` (VA `0x005E8C74`, 524 B, Thumb) and `FUN_005e8fbc` (VA `0x005E8FBC`,
348 B, Thumb) take the lock id (`1..256`), index a 0x34-byte object table at
`0x01A75B48 + (id-1)*0x34`, read a per-core slot from
`*(u32*)(DAT_01a79e3c + (CP15-id & 3)*4) + 0x40`, and call `software_hlt(0xb)` on an
owner mismatch [O decompile]. `DAT_00e91804 = 0x100` bounds the ids (in file at
`0x00E91804`) [O]. `FUN_005e8e80` is the variant used by `FUN_0055009c` (backup write).

The ids come from the module lock table (§3.1), so a module index must satisfy
`1 <= module+1 <= 0x100`, i.e. module `0..0xFF` [O]. `FUN_00bccbbc` (VA `0x00BCCBBC`)
takes all 256 ids in a loop (0x100 iterations) and `FUN_0054ff0c` takes/releases per
module while walking an id list, which confirms both the table extent and the call
discipline [O].

### 2.8 Exact call sequence for one `GetConfigData` call

For `FUN_00591f04(dst, len)` with the stock image:

1. `movw/movt` id `0x00FA0182`; `bl FUN_00bcceda`.
2. `FUN_00bcceda`: `ubfx module = (id>>16)&0xFF` = `0xFA`; `ldr r0,[0x011A6CF0 +
   module*4]` = `0xFB`; `bl FUN_005e8c74(0xFB)`.
3. `FUN_00bcd466(0x00FA0182)`: `base=[0x019CA35C]`, `count=u32[base+0x10]`, `dir=[0x019CA360]`,
   `recs=[0x019CA364]`, check `0xFA < count`, read `dir+0xFA*6`, check `0x182 < n`,
   `rec = recs + (0x182 + first_index)*6`, sentinel check.
4. `FUN_00bcd4fc(rec)`: type must be 8.
5. `FUN_00bcd530(rec)`: payload address; `ldrd` two words.
6. `FUN_005e8fbc(0xFB)` (unlock).
7. Back in `FUN_00591f04`: scan the four 32-byte records at `0x00CD0960`; on a match
   compute `mapped` and require `mapped >> 32 == 0`.
8. `FUN_005f278c(mapped)` must return nonzero; store it in `[0x019D8074]`.
9. `memcpy(dst, [0x019D8074] + [0x019D8078], len)`; `[0x019D8078] += len`; return 0.

---

## 3. Table layouts

### 3.1 Module lock-id table — `0x011A6CF0` (in file, VA `0x011A6CF0`, file `0x0109ECF0`)

`u32[256]`, exactly `{1, 2, 3, ... 256}`; entry `m` is the lock id for module `m`
(`0x00BCCEE8`/`0x00BCCEF0`) [O]. Index `0xFA` = `0xFB` (251). The array ends at
`0x011A70F0`; the next word (`0xFA6FD3`) belongs to unrelated data, and the mount
routine loads `0x011A70F0` as a separate table at `0x00551CD4` [O].

This table is **not** the resource table (a common mis-reading of the E9217 text): its
values are passed to the lock routine, and the resource directory is reached through
`0x019CA35C/360/364` (§3.3).

### 3.2 Window table — `0x00CD0960` (in file, file `0x00BC8960`), 4 x 8 words

| rec | +0x00 src_lo | +0x04 src_hi | +0x08 dst_lo | +0x0C dst_hi | +0x10 w4 | +0x14 w5 | +0x18 len_lo | +0x1C len_hi |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 0 | `0x00000000` | `0x00000005` | `0x80000000` | `0x00000000` | `0x80000000` | 0 | `0x7E000000` | 0 |
| 1 | `0x00000000` | `0x00000008` | `0x00000000` | `0x00000000` | 0 | 0 | `0x80000000` | 0 |
| 2 | `0xFE000000` | 0 | `0xFE000000` | 0 | `0xFE000000` | 0 | `0x00500000` | 0 |
| 3 | `0xFE800000` | 0 | `0xFE800000` | 0 | `0xFE800000` | 0 | `0x00500000` | 0 |

Meaning [O]: source 64-bit start at `+0x00..+0x07`, destination 64-bit start at
`+0x08..+0x0F`, length 64-bit at `+0x18..+0x1F`. `+0x10..+0x17` is a per-record
attribute word that `FUN_00591f04`, `FUN_0045bac0` and `FUN_001fb580` never read; it
duplicates the destination in records 0/2/3 and is 0 in the `0xCD0FE0` copy [O]. A
record matches when `src <= addr < src + len`, and the mapped value is
`addr - src + dst` (`0x00591F2A..0x00591F66`).

So the table expresses: space 5 → `0x80000000` (length `0x7E000000`), space 8 → 0
(length `0x80000000`), and `0xFE000000` / `0xFE800000` identity windows of `0x500000`
each. **A space-4 window does not exist.**

Two byte-identical copies exist at `0x00CD08E0` and `0x00CD0FE0` (only `+0x10..0x17`
differs) [O]. Consumers confirm the field layout independently: `FUN_0045bac0`
(`0x0045BAC0`, JPEG `AddSoi`) uses the same four-record scan and then writes `FF D8`
through the translated pointer; `FUN_001fb580` (`0x001FB580`) scans `0xCD0FE0`, then
`0xCD08E0`, then `0xCD0960` with the same arithmetic [O].

Provenance [O]: `0x00CD0960` has 230 xrefs from 125 functions and **all are READ**
(`get_xrefs_to` paged); `0xCD08E0` 158/158 and `0xCD0FE0` 38/38 READ. The tables are
constant data in `cpapp-b.bin`, not patched at runtime.

### 3.3 BK4 resource block and the registration functions

`FUN_00551F48` (VA `0x00551F48`, 0x70 B, Thumb, no Ghidra function) registers map A:

| Address | Instruction | Effect |
| --- | --- | --- |
| `0x551F4C` | `movw r1,#0xA35C` | |
| `0x551F5C` | `movt r1,#0x19C` | |
| `0x551F60` | `str r0,[r1]` | `[0x019CA35C] = base` |
| `0x551F62..0x551F78` | byte loop against `"BK4\0"` (literal at `0x551FBC`) | mismatch -> return -1 |
| `0x551F7A..0x551F86` | `movw/movt r2,#0x19CA360`; `add.w r1,r0,#0x100`; `str r1,[r2]` | dir = base+0x100 |
| `0x551F88..0x551FAE` | count = `u32[base+0x10]`; `records = dir + count*6`; `str` to `0x019CA364` | record array |
| `0x551FB0` | `movs r0,#0` | success |

`FUN_00551FC0` (VA `0x00551FC0`, 0x70 B, Thumb) is byte-identical except for the targets
`0x019CA368` / `0x019CA36C` / `0x019CA370` (map B). (The operator note names
`0x00551FBC`; that address is the `"BK4\0"` literal in the code stream immediately
before the second function, `0x00551FBC: 42 4b 34 00`. The writer is `0x00551FC0`.)

`FUN_00551C50` (VA `0x00551C50`, 0xA6 B, Thumb), whose log string is
`"Backup_init_cpapp"` at `0x00551CF8`, performs the mount [O]:

```
0x551C56  bl 0x00BCD2C0                       ; backup subsystem init (counters/lock)
0x551C6E  mov.w r0,#0x04000000
0x551C72  bl 0x00551F48                       ; map A <- BK4 block at PA 0x04000000
0x551C8A  mov.w r0,#0x04000000 ; r1=0
0x551C90  bl 0x00BCD774                       ; validate the next block is BK4
0x551C98  mov.w r0,#0x04000000
0x551C9C  bl 0x00BCD804                       ; returns block[+0x00] + round4k(u32[+0x18]+u32[+0x1C])
0x551CA0  bl 0x00551FC0                       ; map B <- that block
0x551CB8  bl 0x00BCD868                       ; post-init
0x551CD0  movw/movt r0,#0x011A70F0 ; blx 0x005F39E4
```

`FUN_00BCD804` (VA `0x00BCD804`) computes `next = u32[base+0] + ((u32[base+0x18] +
u32[base+0x1C] + 0xFFF) & ~0xFFF)` [O]. `FUN_00BCD774` (Ghidra `FUN_00bcd774`, 144 B)
accepts the chain only if `FUN_00551ED4(next) > 3`, i.e. the next block's magic is
`BK4` (`FUN_00551ed4` returns 4/3/2/1 for BK4/BK3/BK2/other) [O]. `FUN_00551C50` is
listed in the init descriptor table at `0x00E91578` as entry `0x00551C51` (Thumb
pointer, kind word `0xFFFFFFFE`) at `0x00E91688`, and is reached through the dispatcher
`FUN_00628478` invoked at `0x00628AB0` with the table, its end `0x00E915E0` and a count
read from `0x00E915DC` [O]. That table is the `"IF U "`/`"IF B "` init chain, not the
`"UIN B/E"` user-init chain in the E9217 boot log.

Block header fields observed in both shipped blocks [O], meaning of the unread fields
[U]:

| Offset | Type | Block 0 | Block 1 | Used by |
| --- | --- | --- | --- | --- |
| `+0x00` | u32 | `0x04000000` | `0x04000000` | `FUN_00bcd804` (self/load address) |
| `+0x08` | u32 | `0x00000101` | `0x00000100` | [U] |
| `+0x0C` | char[4] | `"BK4\0"` | `"BK4\0"` | register + validate |
| `+0x10` | u32 | 819 | 819 | directory count |
| `+0x14` | u32 | `0x9131` | `0x7FDA` | [U] |
| `+0x18` | u32 | `0x37B60` | `0x31360` | block size (`+0x18`+`+0x1C`) |
| `+0x1C` | u32 | `0xABEE5` | `0x128C79` | block size |
| `+0x20` | u32 | `0x1EFABC2` | `0x948E0B6` | [U] (checksum?) |
| `+0x24` | u32 | `0x30` | `0x30` | [U] (header size?) |
| `+0x28` | u32 | 1 | 0 | [U] (generation/valid?) |
| `+0x100` | dir | 819 x 6 B | 819 x 6 B | lookup |
| `+0x100+count*6` | records | 6 B each | 6 B each | lookup |

Both blocks claim load address `0x04000000`; their size fields are `0xE4000` and
`0x15A000`, and `0xE4000 + 0x15A000 = 0x23E000`, exactly the file length rounded to
4 KiB, i.e. the two blocks form one chained volume [O].

### 3.4 The 64-bit address and the mapping arithmetic

`FUN_00bcceda` returns `(word1 << 32) | word0` from the type-8 payload. `FUN_00591f04`
does 64-bit unsigned compares and a 64-bit subtract/add, then requires the result's high
word to be 0 (`adcs r1,r3` followed by `beq`) [O]. So:

```
value  = (hi << 32) | lo                 ; from the two payload words
src    = (src_hi << 32) | src_lo         ; window record +0x00/+0x04
dst    = (dst_hi << 32) | dst_lo         ; window record +0x08/+0x0C
len    = (len_hi << 32) | len_lo         ; window record +0x18/+0x1C
inside = src <= value < src + len
mapped = (value - src + dst) mod 2^64 ; accepted only if mapped < 2^32
```

For the stock shipped values this is a segmented form: `hi` is a *space id* (5, 8, or 0
for the `0xFE...` windows) and `lo` is the offset. That reading is [I]; only the
arithmetic is [O]. Concrete consequences [O]: `0x00000008_09A08E00` maps to
`0x09A08E00` through record 1, `0x00000005_xxxxxxxx` maps to `0x80000000 + xxxxxxxx`
through record 0, and `0x00000004_110C4000` matches no record.

---

## 4. Provenance of every table and pointer

| Object | Address | In `cpapp-b.bin`? | Writer / origin | Status |
| --- | --- | --- | --- | --- |
| Window table | `0x00CD0960` (+copies `0xCD08E0`, `0xCD0FE0`) | **yes**, file `0x00BC8960` | none (230/158/38 xrefs, all READ) | [O] |
| Module lock table | `0x011A6CF0`, `u32[256]` | **yes**, file `0x0109ECF0` | none found; static data | [O] |
| Map A pointers | `0x019CA35C/360/364` | no (beyond image end `0x012182B8`) | `FUN_00551F48` only: stores at `0x551F60`, `0x551F86`, `0x551FAE` | [O] |
| Map B pointers | `0x019CA368/36C/370` | no | `FUN_00551FC0` only: stores at `0x551FD8`, `0x551FFE`, `0x552026` | [O] |
| BK4 block content | PA `0x04000000` onward | **no** (no `BK4` block anywhere in the image; the only `BK4` bytes are the code literals at `0x551F44/0x551FBC/0x552034`) | loader places a backup volume there; measured with `Backup.bin` | [O] at boot (measured), loader stage [U] |
| Stream state | `0x019D8074` (base), `0x019D8078` (cursor) | no | `FUN_00591f04` only (write xrefs `0x591F72/0x591F8C` and `0x591F9E/0x591FBC`) | [O] |
| Unit node tables | `0x023A3C60` (phase 1), `0x023A3D00` (phase 2) | no | `FUN_00C00FA8` | [O] |

`cp_image_index xref 0x019CA35C` returns 11 reference sites: one in `FUN_00551F48`
(`0x551F4C`, the `movw`/`movt`+`str` that installs map A) and ten in the
`0x00BCD4xx..0x00BCD7xx` accessor cluster, which resolve to seven reader functions
(`0x00BCD466`, `0x00BCD4FC`, `0x00BCD530`, `0x00BCD578`, `0x00BCD6F6`, `0x00BCD726`,
`0x00BCD74E`). There is no other writer in the image, so a runtime value of 0 can only
mean the mount did not run. The measured boot proves it did.

---

## 5. Measured resource values for id `0x00FA0182`

### 5.1 Boot-time pointers (measured, [E9218](9218-a6700-cp-unit-config-stream-and-init1-progress.md) §2)

```
[0x019CA35C]=0x04000000  [0x019CA360]=0x04000100  [0x019CA364]=0x04001432   ; map A
[0x019CA368]=0x040E4000  [0x019CA36C]=0x040E4100  [0x019CA370]=0x040E5432   ; map B
```

These match the register arithmetic exactly: `0x04000000 + 0x100`; `0x04000100 +
819*6 = 0x04001432`; `0x04000000 + 0xE4000 = 0x040E4000`; `+0x100`; `+819*6 =
0x040E5432` [O measured + O static]. **E9217 §1.5 is corrected: the maps are populated
after `BACKUP_INIT` reads `Backup.bin` at PA `0x04000000`; `[0x019D8070]` is 0 because
`GetConfigData` still returns -1, not because the map is absent.**

### 5.2 The record in each map (measured in E9218 §2, reproduced statically by `lookup.py`)

| | Map A (block 0) | Map B (block 1) |
| --- | --- | --- |
| dir entry `0xFA` | file `0x6DC`: `54 02 06 51 00 00` -> n=596, first=20742 | file `0xE46DC`: n=602, first=29006 |
| record index | 386+20742 = 21128 | 386+29006 = 29392 |
| record | file `0x20362`: `00 00 64 03 07 08` (type 8, off `0x070364`) | file `0x110512`: `00 00 34 bc 06 08` (type 8, off `0x06BC34`) |
| payload | file `0x70364`: `00 40 0c 11 04 00 00 00` -> `{0x110C4000, 4}` | file `0x14FC34`: `00 8e a0 09 08 00 00 00` -> `{0x09A08E00, 8}` |
| RAM payload | `0x04070364` -> `0x00000004_110C4000` | `0x0414FC34` -> `0x00000008_09A08E00` |
| window | none (segment 4 absent) | record 1: `0x09A08E00` |
| `GetConfigData` | log + return -1 | return 0, copy from `0x09A08E00` |

The adjacent id `0xFA0183` in map B is a type-8 record with value `0x19000` (a
candidate size of the region; [I], not a mapping).

### 5.3 Constructed experiment (not stock) — [A]/[I]

`artifacts/a6700-boot/analysis/cp-preload-smoke/Backup-mapB.bin` is the stock file with
the 8 bytes at file `0x70364` (and the same value at the map-B copy `0x14FC34`) changed
from `{0x110C4000, 4}` to `{0x09A08E00, 8}`; `DmmCfg.bin` was preloaded at
`0x09A08E00`; plain windows at `0xF1040000`/`0xF4830000`/`0xF4840000`/`0xF4850000`/
`0xF4930000` were added. Runs (receipts under `artifacts/a6700-boot/`):

| Run | Input | Observation |
| --- | --- | --- |
| `cp-run-041-control-stockmap` | stock Backup + DmmCfg preload | `[0x019D8070]=0` (control) |
| `cp-run-042-devwindows` | patched Backup + preload + dev windows | stream consumed, `[0x019D8074]=0x09A08E00`, `[0x019D8078]=0x0000ABC4`, `[0x019D8070]=0x025B6A68`, `[0x023A3D00][0]!=0`, no UNMAPPED |
| `cp-run-043-init1-running` | same as 042 | core 0 sampled at `0x005E94F8 -> 0x00602360 -> 0x00602F68` (not the `0x001521FC` exception monitor) |
| `cp-run-044-control-nopayload` | patched Backup, **no** DmmCfg preload | `[0x019D8070]=0`, `[0x019D8074]=0x09A08E00`, `[0x019D8078]=0x00000550`, no UNMAPPED (finished; E9218 §3) |
| `cp-run-045-image-patch` | 4-byte `0xAABBCCDD` preload at `0x011A6CF0` | the patch survived the boot, no ROM-overlap error: the `cp-preload` image-patch path works for targets inside the cp image (E9218) |

Control arithmetic [O]: `0x550 = 0x50 + 0x40 * 0x14`, i.e. with a zero page the parser
copies the `0x50` header and exactly 64 `0x14` records and then reaches the phase-1
record cap (`0xC01054: cmp r8,#0x41`); zeros never contain the `0xFFFFFFFF` terminator,
so the next iteration takes the `FUN_00C00E4C` assert path at `0xC0105A`, which does not
return when its queue-0x8F0139 reply flag is 0 (§7). This is why the no-payload control
leaves the registry at 0 while still resolving the address — the resolved address alone
is not the input, the bytes at it are. `cp-run-045` only proves the preload *mechanism*
for an image address; it does not by itself validate a write to a `.bss` address such as
`0x019CA35C`.

`[0x019D8074] = 0x09A08E00` proves the id resolved to the segment-8 record and that
`FUN_005f278c` accepted the mapped address. `[0x019D8078] = 0x0000ABC4 = 43,972` equals
the preloaded file size; §7 shows the three readers that consume it (the `0x50`/`0x14`
parser to `0x9600`, the group/member reader to `0xAB98`, the `0x2C` trailer to `0xABC4`).
The patch and the preload are constructed inputs, not stock behaviour; they show that the
*code* is complete once the address resolves, and they do not prove what the real loader
supplies.

---

## 6. Simulator input contract

Goal: `FUN_00591F04(buf, 0x50)` returns 0 and copies the first `0x50` bytes of the
unit-config stream, then subsequent calls stream `0x14`-byte records.

### 6.1 Preferred route (faithful): a backup volume at PA `0x04000000`

Order of operations:

1. **Guest RAM.** PA `0x04000000` must be mapped (it is `cp.dram` in `sony-a6700-cp`),
   and the whole BK4 volume must be loaded there before `BACKUP_INIT` runs (the
   scaffold's `backup=` option does this with `rom_add_blob_fixed`).
2. **Block 0 bytes at `0x04000000`**: `+0x0C = "BK4\0"`, `+0x10 = 0x333` (any count
   `> 0xFA`), `+0x18/+0x1C` chosen so `+0x00 + round4k(sum)` is the address of block 1
   (the mount calls `FUN_00bcd774` and skips map B if block 1 is not `BK4`).
3. **Block 0 directory** at `0x04000100`: entry `0xFA` = `{u16 n >= 0x183; u32
   first_index}`, so record index `0x182 + first_index` is inside the record array.
4. **Block 0 record** for `0xFA0182` must be `{u16 tag; u24 data_offset; u8 type=0x08}`
   (the `u32` at record+2 is `0x08xxxxxx`), and the 8 bytes at `0x04000000 +
   data_offset` must be a 64-bit value that one window accepts. The known-good value is
   `{lo=0x09A08E00, hi=0x00000008}` -> `0x00000008_09A08E00`.
5. **Blob** at the mapped address: `0x09A08E00` must hold the unit-config stream
   (`DmmCfg.bin` bytes, §7). The page must be mapped and pass `FUN_005f278c`.
6. **Stream state** `[0x019D8074] = 0`, `[0x019D8078] = 0` at entry (both are `.bss`,
   zero at reset; do not pre-set them).
7. **MMU**: `0x019DF844`/`0x019DF848`/`0x019DFA54` must be a valid page-table context for
   `0x09A08E00`, or the guest must take the identity-mapped path that makes
   `FUN_005f278c` return the address (`FUN_00605a10` returns 0 and attribute bit 2 is
   clear).

Acceptance: `[0x019D8074] = 0x09A08E00`, `[0x019D8078] > 0` after the parser returns,
`[0x019D8070] != 0` after the registry install (E9217 §1.4, `FUN_00C02BEE`), and
`[0x023A3D00][0] != 0` (the measured 042/043 signature).

With the stock `Backup.bin` as-is this route fails at step 4: block 0's payload is
`{0x110C4000, 4}` = `0x00000004_110C4000`, segment 4 has no window, and
`FUN_00591f04` returns -1 (`0x00591F50` log). That is the stock boundary.

### 6.2 Minimal diagnostic route: write the three pointers directly

Skip the mount (or run it first and overwrite afterwards) and place a synthetic table in
free DRAM, e.g. base `0x04000000`:

| Address | Value |
| --- | --- |
| `0x019CA35C` | `0x04000000` |
| `0x019CA360` | `0x04000100` |
| `0x019CA364` | `0x04000100 + 6*count` (count = `u32[0x04000010]`) |
| `0x0400000C` | `"BK4\0"` (only needed by the register function) |
| `0x04000010` | `0x00000100` (>= `0xFB`) |
| `0x040006DC` (dir[0xFA]) | `n = 0x0183`, `first_index = 0` |
| `0x04000700 + 0x182*6` (record) | `00 00 <off24> 08` |
| `0x04000000 + off24` | 8 bytes `00 8e a0 09 08 00 00 00` (`0x00000008_09A08E00`) |

with `off24 >= 0x1012` (past the record at `0x100C`). `FUN_00bcceda` then returns
`0x00000008_09A08E00`, window 1
maps it to `0x09A08E00`, and the copy proceeds as in 6.1. `0x019CA368/36C/370` may stay
0 for this path (only map A is read by `GetConfigData`; map B is used by the
`Backup_nread`/`write` APIs).

This route is for diagnosis only: it bypasses the loader contract that the real machine
must satisfy. `cp-run-045` shows the harness can patch a 4-byte word at an image address
(`0x011A6CF0`) without a ROM-overlap error; a `.bss` target such as `0x019CA35C` is a
different path (`cp-preload` only accepts `cp_ram`/`cp-loader` targets outside the
image), so the pointer route still needs its own receipt.

A second declared variant is in
[9230-a6700-cp-loader-stage.md](9230-a6700-cp-loader-stage.md) §7.2: put the stream at a free
address inside the `0xFE000000` identity window (e.g. `0xFE030000`) and make the
type-8 entry hold `{0xFE030000, 0}`. It is equivalent for the resolver, with one
correction from §3.3: the header count at `base+0x10` must be at least `0xFB`, because
`FUN_00bcd466` rejects `module >= count` before it reads the page entry; a
"one page 0xFA" table must therefore still declare 251+ directory entries.

### 6.3 What must *not* be needed

No host-side navigation, no fabricated device-registry content, and no patch to
`cpapp-b.bin`: the code path is complete; only the input volume / window selection is
missing. The constructed runs confirm this by consuming the whole stream.

---

## 7. `DmmCfg.bin` as the unit-config stream

`FUN_00C00FA8` (VA `0x00C00FA8`, 810 B) allocates a `0x50` stack buffer
(`0x00C00FB4` `movs r1,#0x50`; `0x00C00FB8` memset), zeroes `0x1200` bytes at
`0x0257A502` (`0x00C00FBC..0x00C00FC8`), and then loops:

* read `0x50` bytes (`0xC0108E`, `0xC0129A`) into a node header,
* if header `+0x08 == 0xFFFFFFFF` -> switch to the second (device-registry) table at
  `0x023A3D00` (`0xC01098..0xC010CA`),
* else read `0x14`-byte records (`0xC01062`, `0xC0126A`) until a record's `+0x08` is
  `0xFFFFFFFF`; a record `+0x08 >= 0x900`, a header `+0x0C > 0x400`, or a counter cap
  calls `FUN_00C00E4C` (`bl` sites `0xC01048`, `0xC01174`, `0xC011D6`, `0xC01258`,
  `0xC01262`, plus the record/unit caps at `0xC0105A`, `0xC01086`, `0xC01292`). That
  routine sends one message on OSAL queue `0x8F0139` and, if the reply flag byte is 0,
  calls a bad pointer and does not return; otherwise it returns and the loop continues
  [O]. The no-payload control's cursor `0x550` is consistent with the first case (65th
  record iteration) [O measured + O static].
* returns 0 only if every `GetConfigData` call succeeded; `FUN_00BFFA2E` calls it at
  `0x00BFFB22` and uses that return to decide whether to build the registry [O].

Validated against `DmmCfg.bin` (script `check_stream.py` in the working dir; zero
violations) [O]:

* phase 1 starts with the `0x50` header at `0x000` (`+0x10 = 0x100`), then **eleven**
  `0x14` records, then a terminator record at `0x12C`;
* phase 1 reads a second header at `0x140`; its `+0x08 = 0xFFFFFFFF` is the switch to the
  second table (`0x023A3D00`). The parser does not read records after that header;
* phase 2 starts with the `0x50` header at `0x190` (`+0x08 = 0x1F`, `+0x0C = 1`),
  continues with headers whose `+0x0C` runs `1..176` (0xC = a unit index, matching
  `cmp #0x400` at `0xC0112C`), 1016 records in total, and stops on the header at
  `0x95B0` (`+0x08 = 0xFFFFFFFF`); the last read therefore ends at `0x9600`;
* `0x9600..0xABC4` is a third section that the `0x50`/`0x14` walk never enters: 345
  group records of `{8-byte group, 4-byte member}` ending with `0xFFFFFFFF` at `0xAB90`,
  followed by the ASCII string `"for ilc8g8g26m-ipsxcp    2025/01/16 15:20:57"` at
  `0xAB98..0xABC4` [O bytes; the group/member decode is from the companion contract
  [9232-a6700-cp-unit-config.md](9232-a6700-cp-unit-config.md) §8, which rebuilt the file
  byte-exactly from it].

The measured cursor reached `0xABC4`, i.e. the end of that third section, while the
`0x50`/`0x14` walk alone stops at `0x9600`. This is consistent with the companion
contract in [9232-a6700-cp-unit-config.md](9232-a6700-cp-unit-config.md) §1/§8: the same global
cursor is continued by `FUN_00C02BEE` (8-byte group records plus 4-byte member lists,
`0x9600..0xAB98`) and then by the `0x2C`-byte trailer read through the dead-looking
veneer at `0x00BFE4EA` into `0x01A69824`. That trailer read is the one I can check
independently: the veneer requests `0x2C` bytes and `0xAB98 + 0x2C = 0xABC4`, exactly the
measured cursor. So the three readers tile the file `[0, 0x9600)`, `[0x9600, 0xAB98)`,
`[0xAB98, 0xABC4)` and one `FUN_00591F04`-family stream explains the whole receipt; the
parser in `FUN_00C00FA8` itself only requires the first section.

---

## 8. Open questions, controls and the exact next probe

1. **Which BK4 block is the real `0x04000000` content?** [U] The stock file has block 0
   = `0x04000000` with the segment-4 value, block 1 = `0x040E4000` with the segment-8
   value. The mount registers block 0 as map A unconditionally. The working boot must
   therefore have a block whose `0xFA0182` value is segment 5/8 at `0x04000000`; the
   loader's selection rule (header `+0x08` `0x101` vs `0x100`, `+0x28` 1 vs 0, or an
   external bank flag) is not decoded. **Next probe:** at the first `0x04000000` read
   by `BACKUP_INIT`, dump `0x04000000..0x04000010` and `0x04000028`, and dump the
   loader's own copy of the volume if it selects a bank; compare with the two headers.
2. **What is segment 4?** [U] `0x00000004_110C4000` is not in any shipped window. The
   unit-config blob cannot live there under this code. Determine whether segment 4 is a
   loader-only space that gets rewritten into segment 8/5 before `INIT1`, or whether the
   real volume never contains it. **Next probe:** read `0x04070364` in a *stock* boot
   where `[0x019D8070] != 0` (no such run yet); if it is `{0x09A08E00, 8}`, the loader
   (not the code) supplies the rewrite.
3. **Where does `0x09A08E00` come from?** [U] The address appears only in the backup
   volume, never in `cpapp-b.bin` (`cp_image_index xref` 0 hits). Its size is unknown:
   `0xFA0183 = 0x19000` is a candidate but `DmmCfg.bin` is `0xABC4`. **Next probe:**
   identify the loader record that fills `0x09A08E00` (search the loader images for the
   literal or for a `0x09A08E00` destination), and dump `0x09A08E00..+8` and
   `0x09A08E00..+0x50` at `BACKUP_INIT` time.
4. **`FUN_005f278c` under the scaffold.** It passed in 042/043 (the copy happened), but
   the MMU context at `0x019DF844` is `.bss` built at runtime; a future run with the MMU
   off would fail at this gate even with a correct address. **Next probe:** dump
   `0x019DF844` and the walked descriptors for `0x09A08E00` in the 042/043 configuration.
5. **`cp-run-044` control resolved.** The finished control (patched volume, no payload)
   measured `[0x019D8070]=0`, `[0x019D8074]=0x09A08E00`, `[0x019D8078]=0x550`, so the
   address resolves but the zero page stalls the parser at the 64-record cap and the
   registry stays 0. The remaining discriminator is therefore closed: the blob *content*
   at the resolved address is part of the required input, not just the address. `cp-run-045`
   additionally shows the `cp-preload` image-patch mechanism is sound for an image address;
   a future direct `.bss` write (route 6.2) still needs its own receipt.
6. **Knowledge map.** The map has already moved F13 to `done` and opened F14 (loader
   selection / post-config device boundary). The map should also link this document as
   the lookup/window contract behind E9218/F14 (out of scope here: this worker owns only
   `docs/evidence/9231-a6700-cp-resource-contract.md` and
   `artifacts/a6700-boot/analysis/cp-resource/`).
7. **`0x019D8078 = 0xABC4` accounted for.** [O] `0x9600` (parser) + `0xAB98`
   (group/member section, [9232-a6700-cp-unit-config.md](9232-a6700-cp-unit-config.md) §8) + the
   `0x2C` trailer read through the `0x00BFE4EA` veneer = `0xABC4`. The remaining check is
   only to log `(offset, len, caller)` per `FUN_00591f04` call in one observer-free run
   if a receipt ever needs the exact per-call split; it is not a boundary.

---

## 9. Receipts

Static (this session):

```sh
# Ghidra, read-only, plain HTTP on the shared server
curl -s 'http://127.0.0.1:8089/get_functions?program=/cp/cpapp-b.bin&function=0x591F04&fields=decompiled_code,signature,callers,callees'
curl -s 'http://127.0.0.1:8089/get_xrefs_to?program=/cp/cpapp-b.bin&address=0x019CA35C'
curl -s 'http://127.0.0.1:8089/get_xrefs_to?program=/cp/cpapp-b.bin&address=0x00CD0960&offset=0&limit=100'
# raw bytes / disassembly (capstone 5.0.7, Thumb-2 except FUN_005f278c which is ARM)
~/qemu-a6700-build/venv/bin/python artifacts/a6700-boot/analysis/cp-resource/dump.py dis 0x591F04 190
~/qemu-a6700-build/venv/bin/python artifacts/a6700-boot/analysis/cp-resource/dump.py dis 0x551C50 0xE0
~/qemu-a6700-build/venv/bin/python artifacts/a6700-boot/analysis/cp-resource/dump.py dis 0x5F278C 0x44 arm
# byte-level xref / caller index
python3 -m tools.research.cp_image_index artifacts/a6700-boot/cp-fw/cpapp-b.bin --base 0x108000 query xref 0x019CA35C
python3 -m tools.research.cp_image_index artifacts/a6700-boot/cp-fw/cpapp-b.bin --base 0x108000 query callers 0x551F48
python3 -m tools.research.cp_image_index artifacts/a6700-boot/cp-fw/cpapp-b.bin --base 0x108000 query callers 0x551FC0
# arithmetic model (bit-exact transcript of the decompiled code)
python3 artifacts/a6700-boot/analysis/cp-resource/lookup.py 0xFA0182
python3 artifacts/a6700-boot/analysis/cp-resource/check_stream.py
```

Working-directory outputs (git-ignored, `artifacts/a6700-boot/analysis/cp-resource/`):
`lookup.py`, `lookup_fa0182.txt`, `check_stream.py`, `dump.py`, `dis_00591F04.txt`,
`dis_00C00FA8.txt`, `dec_*.json` (Ghidra decompiles of 20+ functions).

Runtime receipts cited (measured by the session owner, not re-run here; details in
[E9218](9218-a6700-cp-unit-config-stream-and-init1-progress.md)):
`artifacts/a6700-boot/cp-run-027` (E9217 boot boundary), `cp-run-041-control-stockmap`,
`cp-run-042-devwindows`, `cp-run-043-init1-running`, `cp-run-044-control-nopayload`,
`cp-run-045-image-patch`;
the constructed volume is `artifacts/a6700-boot/analysis/cp-preload-smoke/Backup-mapB.bin`
(`dd907143…`), a copy of the stock `Backup.bin` with file `0x70364` and `0x14FC34`
changed to `{0x09A08E00, 8}`.

Corrections recorded: E9217 §1.5 ("nothing in `cpapp-b.bin` fills them", "the first
`GetConfigData` returns -1 because the map is empty") is superseded by §5.1/§5.2: the
maps are populated, and the -1 comes from the segment-4 window miss. The E9217 statement
that `0x011A6CF0` is a "resource table" is superseded by §3.1: it is the module lock-id
table.

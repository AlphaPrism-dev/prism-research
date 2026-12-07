# E9272 - ILCE-6700: read-only Ghidra cross-check of the open questions in E9247, E9249, E9260, E9262 and E9264

Date: 2026-11-30. **Static analysis only.** No QEMU run, no camera, USB, SD or host
`/dev/mem` access, no service mode, no machine/runner/test/document edit. The five records
of this round ([E9247](9247-a6700-cp-f348-group.md), [E9249](9249-a6700-pciedma-cp-transfer.md),
[E9260](9260-a6700-cp-f580-block.md), [E9262](9262-a6700-cp-f340-block.md),
[E9264](9264-a6700-cp-f3a2e800-block.md)) were written with capstone only because the
Code Mode Ghidra tools were unavailable. This record re-asks *their own* listed unknowns
of the read-only Ghidra programs and records which ones are now resolved, corrected or
still open.

Labels: **[O]** observed in instruction bytes, data words, a decompile or a recorded
guest measurement; **[I]** inference from [O] facts; **[A]** assumption (a chosen value,
not derived); **[U]** unknown.

**Result in one paragraph.** Eleven questions were re-asked. Four close (the `0x5401DC` TBB
scaling; the `0xF580` constructor-to-class binding; `0x786B14`'s base, to an [I] whose last
link is a RAM pointer; the `0x8C36B0` caller chain). Three are confirmed exactly as the
records state (the `CamTdl` vtable binding; the `icdt.ko` ioctl -> core ->
`pcidma_transfer_async` and its type/direction queue table; the `0xF348` SGC1 identity and
its 50-word census). Three are **corrected** (`0x76DE84` is a `DdxAif` vtable slot, not a
`CamTdl` helper; `FUN_0076DE6E`'s third argument is `0xF3C00000` for the third group, a
register page and not RAM; the four `FUN_0026568C` instances are `Iif, Iif, IifClv,
IifZpd`, without `IifPre`). Two stay open but bounded (the `0xF3A2Exxx`/`0xF382Exxx` alias;
the `aspmctrl.c:281` line number, whose instruction is confirmed but whose file:line is
not in the programs). Two of the corrections change a *contract note*: the CLV group's
control page `0xF3C00000` is CP MMIO that E9262 recorded as RAM, and the `0xF580` block is
a 64 KiB device with a 32 KiB CPU-filled table at `+0x8000..+0xFFDF`.

## 0. Programs, address conventions and tools

| Program (Ghidra path) | Language | Ghidra image base | Convention used in this record |
| --- | --- | --- | --- |
| `/cp/cpapp-b.bin` | `ARM:LE:32:v7` | `0x00108000` | **flat**: guest VA = Ghidra address; file offset = VA - `0x108000` |
| `/icdt.ko` | `AARCH64:LE:64:v8A` | `0x00100000` | ET_REL: **Ghidra address = `.text` offset + `0x100028`**; ELF VAs are section-relative |
| `/vmlinux-kallsyms.elf` | `AARCH64:LE:64:v8A` | `0xffffff8008080000` | ET_EXEC, slide 0: **Ghidra address = linked kernel VA** |

`tools/research/a6700_address_map.py` is the authority for the slides above
(`cpapp-b.bin`: kind `flat`, `file_offset_to_ghidra = 0x108000`, `image_size = 17,892,024`;
`icdt.ko` resolved from `usr_full/kmod`, ET_REL, `.text` ELF VA `0x0` / file offset `0x68`,
so `elf_va_to_ghidra = file_offset_to_ghidra = 0x100028`; `vmlinux-kallsyms.elf`:
`ghidra_image_base = 0xffffff8008080000`, `elf_va_to_ghidra = 0x0`). Every address below is
tagged with its program; for `cpapp-b.bin` "VA" and "Ghidra address" are the same number,
which is why the E92xx records' capstone VAs can be fed to Ghidra unchanged.

Tools (all read-only, no write API called):

* Code Mode `tools.ghidra.{get_metadata, force_decompile, get_functions, read_memory,
  disassemble_bytes, search_strings}`.
* HTTP `GET http://127.0.0.1:8089/get_xrefs_to?address=<hex>&program=/cp/cpapp-b.bin`
  (and `/icdt.ko`, `/vmlinux-kallsyms.elf`) on the shared `a6700-headless` project.
* `grep` over the recorded receipts under `artifacts/a6700-boot/cp-run-*/` (read-only).

No `rename_*`, `set_variable_type`, `save_program`, `reanalyze`, `open_program` write or
server restart was issued; the servers' own `unsaved_changes` flag was already set by
other sessions and was neither read nor written by this round. `knowledge_map build` and
`render_research_status --write` were not run.

## 1. Summary

| Record | Question (the record's own [U]) | Status | Contract effect |
| --- | --- | --- | --- |
| E9264 §9.5 | Is `0x5401DC` TBB or TBH, and why are the case deltas 2x the table bytes? | **RESOLVED** | none - census unchanged |
| E9264 §9.1 | Do `0xF3A2Exxx` and `0xF382Exxx` alias? | **STILL OPEN** (re-bounded to a quantified [I]) | none now; a future two-page model must couple them |
| E9260 §9.1 | Which class does each of the five `0xF580` constructors instantiate? | **RESOLVED** | §4.3 class column becomes [O] |
| E9260 §9.3 | Is `0x786B14`'s `arg0+4` the `0xF5800000` block? | **RESOLVED** to [I]+[O] chain (one RAM-pointer link stays [U]) | the block is 64 KiB; pages 8..15 are CPU-written plain storage |
| E9260 (caller) | The `0x8C36B0` caller relation | **RESOLVED** | none |
| E9262 §2 | The `CamTdl` class binding | **CONFIRMED [O]** | none |
| E9262 §9.3 | `0x76DE84` callers / `+0x1000` reach | **CORRECTED** | `0xF3401000` is *not* reachable by that method |
| E9262 §9.5 | `FUN_0076DE6E`'s overloaded third argument | **CORRECTED** | add `0xF3C00000`/`+0x08` to the static MMIO census |
| E9249 §2.5 | `icdt.ko` ioctl -> `pcidma_transfer_async`, queue selection | **CONFIRMED [O]** | none |
| E9249 (aspmd) | Can `aspmctrl.c:281` be bounded from the programs? | **PARTIALLY BOUNDED** (instruction yes, line number no) | none |
| E9247 §4 | Census/identity spot-check (CamCore IIF/SGC) | **CONFIRMED** (two annotation corrections) | none |

Counts: 4 resolved, 3 confirmed as recorded, 3 corrected, 2 still open or only partially
bounded (11 rows; the E9247 row is "confirmed with two corrections" and is counted under
both).

## 2. E9264 - the `0xF3A2E000` block

### 2.1 §9.5 - TBB vs TBH at `0x5401DC` (RESOLVED)

Question (E9264 §9.5): "capstone 5.0.7 decodes `df e8 00 f0` as `tbb [pc, r0]` ..., but the
five case bodies are at `0x5401E6/20A/22E/254/28C`, i.e. the deltas are twice the table
bytes; the exact TBB-vs-TBH scaling is [U]."

Program `/cp/cpapp-b.bin` (flat), addresses are VA = Ghidra address.

Bytes at `0x005401DC` (Ghidra `read_memory 0x5401d0 0x30`):

```
0x005401D0  c4 f8 14 b0   str.w r2, [r4, #0x1dc]
0x005401D4  d4 f8 e0 01   ldr.w r0, [r4, #0x1e0]
0x005401D8  04 28         cmp   r0, #4
0x005401DA  66 d8         bhi   #0x005402aa
0x005401DC  df e8 00 f0   tbb   [pc, r0]        ; halfwords 0xE8DF 0xF000
0x005401E0  03 15 27 3a   the byte table (0x03, 0x15, 0x27, 0x3a, 0x56, 0x00)
0x005401E4  56 00
0x005401E6  40 46         mov   r0, r8          ; case 0 body
```

Ghidra's own disassembler returns `005401dc tbb [pc,r0]`, length 4, and its instruction
flow places the first real instruction at `0x005401E6` - i.e. Ghidra, independently of
capstone, skips the six-byte table and computes `0x005401E0 + 2*0x03`.

Finding **[O]**:

* The encoding is TBB, not TBH: Thumb-2 `TBB [PC,Rn]` = `0xE8DFF000` (bytes `df e8 00 f0`),
  `TBH [PC,Rn,LSL #1]` would be `0xE8DFF010` (bytes `df e8 10 f0`). Bit 4 of the second
  halfword is 0.
* The table base is `PC` = instruction address + 4 = `0x005401E0`, and the byte index is
  counted in **halfwords** (the A-profile Thumb rule), so the target is
  `0x5401E0 + 2*byte`:
  `03 -> 0x5401E6`, `15 -> 0x54020A`, `27 -> 0x54022E`, `3a -> 0x540254`,
  `56 -> 0x54028C` - exactly the five bodies.
* The record's "deltas are 2x the table bytes" is therefore **correct and expected**, not
  a disassembler artifact, and the decompile of the enclosing function confirms the case
  order (`case 0..4` = the same five bodies, §2.2 below).

Impact: none on the census. E9264 §9.5 can be closed; the five bodies stay identified by
the port ids they register, and the "exact TBB-vs-TBH scaling" is no longer an unknown.

### 2.2 `FUN_00540130` re-read (supports §4.2; no change)

`force_decompile 0x540130` (`FUN_00540130`) reproduces E9264 §4.2 statement for statement
**[O]**: `param_1[0x77] = base` (`+0x1DC`), `param_1[0x78] = idx` (`+0x1E0`);
`idx < 3 -> 0x440`, `idx == 3 -> 0x660`, `idx == 4 -> 0x19E`, otherwise
`param_1[0x7d] = 0x802` and the value stored to `base+0x804` is 0; `*(base+0x808) &=
~1`; `*(param_1[0x77]+0x808) &= ~0x10` (the base reloaded from `+0x1DC`);
`*(base+0x818) = 1`; `*(base+0x828) = 1`; the switch registers ports
`0x18/0x19/0x0A/0x0B`, `0x1A/0x1B/0x0C/0x0D`, `0x1C/0x1D/0x0E/0x0F`, `0x43..0x48`,
`0x51/0x52/0x53` through `FUN_00b930a4`; finally `*param_1 = &param_1[6]` (`obj+0x18`).

`force_decompile 0xb4486e` (`FUN_00b4486e`) confirms the AIC field write **[O]**: it looks up `base = u32[0x010e391c + port * 0xc]` (12-byte stride); when `base != 0`, it performs a read-modify-write on `u32[base + 8]` placing `(val & 0xf) << (u8[0x010e3925 + port * 0xc] << 2)`, and mirrors the resulting `u32[base + 8]` value into `.bss` shadow `_DAT_019bfd8c`.

So `entry[0]` is the port base, `entry[9]` the 4-bit field index, and the RMW target is
always `base + 0x08` (E9264 §4.2's `shift = 4*field`), with a RAM shadow at `0x019BFD8C`.

### 2.3 §9.1 - do `0xF3A2Exxx` and `0xF382Exxx` alias? (STILL OPEN, re-bounded)

Question (E9264 §9.1): "the port table gives the CAMTDL0 ports the base `0xF382E000` and
secondaries `0xF382E200/280/300/380`; the dump reads the same four descriptor blocks at
`0xF3A2E200/280/300/380` ... whether these are two decodes of one register file, or two
register files, is [U]."

New [O] evidence - the port table itself (`cpapp-b.bin` VA, read with `read_memory` at
`0x010E391C + 12*port`; layout `{u32 base, u32 sec, u8, u8 field, u8 tag, u8 pad}`):

| Port | Entry VA | `base` | `sec` | field | AIF page (E9264/this record) |
| --- | --- | --- | --- | ---: | --- |
| `0x18` CAMTDL0 R0 | `0x010E3A3C` | **`0xF382E000`** | `0xF382E200` | 0 | `0xF3A2E000` |
| `0x19` CAMTDL0 R1 | `0x010E3A48` | `0xF382E000` | `0xF382E280` | 1 | `0xF3A2E000` |
| `0x0A` CAMTDL0 W0 | `0x010E3994` | `0xF382E000` | `0xF382E300` | 2 | `0xF3A2E000` |
| `0x0B` CAMTDL0 W1 | `0x010E39A0` | `0xF382E000` | `0xF382E380` | 3 | `0xF3A2E000` |
| `0x1A`..`0x0D` CAMTDL1 | `0x010E3A54`.. | `0xF382F000` | `0xF382F200/280/300/380` | 0..3 | `0xF3A2F000` |
| `0x1C`..`0x0F` CAMTDL2 | `0x010E3A6C`.. | `0xF3858000` | `0xF3858200/280/300/380` | 0..3 | `0xF3A58000` |
| `0x43`..`0x48` G3_TDL | `0x010E3C40`.. | **`0xF40A0000`** | `0xF40A0200/280/300/380/400/480` | 0..5 | `0xF40A0000` |
| `0x51`..`0x53` G4_TDLLV | `0x010E3CE8`.. | **`0xF3C80000`** | `0xF3C80200/280/300` | 0,2,3 | `0xF3C80000` |

and the AIF dump, which is `FUN_007654E4` (the block E9264 quotes at `0x0025E58E`; Ghidra
resolves it as a basic block *inside* `FUN_007654E4`, not a function entry) **[O]**:

```
_DAT_f3a2e200 / _DAT_f3a2e204   "CAMTDL0 AifR0"
_DAT_f3a2e280 / _DAT_f3a2e284   "CAMTDL0 AifR1"
_DAT_f3a2e300 / _DAT_f3a2e304   "CAMTDL0 AifW0"
_DAT_f3a2e380 / _DAT_f3a2e384   "CAMTDL0 AifW1"
_DAT_f3a2f200 ... , _DAT_f3a58200 ...   CAMTDL1/2
_DAT_f40a0200/0280/0300/0380/0400/0480  TDL_DST AifR0/R1/W0/W1/W2/W3
_DAT_f3c80200/0280/0300                 TDL_DST_LV AifR0/W0/W1
```

Two facts follow, both [O]:

1. **The port table's `sec` field is the AIF descriptor block of that same port** in all
   five groups: `sec = page + 0x200 + 0x80*i` where `i` is the port's descriptor index.
   For groups 3 and 4 (`G3_TDL`, `G4_TDLLV`) `sec` lies on the *same page* as the port
   `base`; for groups 0..2 it lies on the `0xF382E000`/`0xF382F000`/`0xF3858000` page.
2. **The two views differ by exactly `0x200000` for exactly the three CAMTDL groups**
   (`0xF3A2E000 - 0xF382E000 = 0xF3A2F000 - 0xF382F000 = 0xF3A58000 - 0xF3858000 =
   0x200000`), and by **0** for the two TDL groups.

Reading **[I]**: one 4 KiB page layout (AIC field word at `+0x08`; AIF control words at
`+0x800..+0x874`; four descriptor blocks at `+0x200 + 0x80*i`) is reachable through two
apertures that are 2 MiB apart for the CAMTDL groups and coincide for the TDL groups. A
uniform 2 MiB offset repeated across three groups, with the `sec` field landing on the
*AIF* descriptor address of the same port, is much more consistent with a hardware alias
than with two independent register files of identical layout.

Bound **[U]**: no instruction, table or string in the CP image says the two decode to one
register file, and no measured run reads both views of the same word (the only measured
`0xF382xxxx` accesses are `+0x08` reads at `0xB44894`; the only `0xF3A2Exxx` accesses are
`+0x804/+0x808/+0x818/+0x828`). The question therefore stays open for hardware, but is no
longer "unknown relationship": it is "`AIF page` and `AIC aperture` are `+0x200000` apart,
`sec` proves the descriptor identity, and the firmware uses one base for both roles in two
of five groups".

Impact on the contract: E9264 §7's "no aliasing claim - the contract models one address,
not a pair" stands unchanged, and so does the expected next stop `0xF382E008`. Add one
sentence to the not-modelled list: **if a later change ever maps both `0xF3A2E000` and
`0xF382E000`, they must be coupled (one storage or one fail-closed refusal), never held as
two independent 4 KiB storages** - two copies would fabricate a register file the image
never asked for.

### 2.4 Two small corrections to E9264 §4.5/§4.7 (no contract effect)

* `0x0025E58E` is not a function entry; it is a block inside `FUN_007654E4`
  (`cpapp-b.bin` VA `0x007654E4`), the single "dump every AIF descriptor block" routine.
  Besides the `_DAT_f3axxxx` descriptor words listed above, it reads the same
  `+0x200 + 0x80*i` words of the `0xF341`, `0xF351`, `0xF358`, `0xF382`, `0xF383`,
  `0xF392`, `0xF393`, `0xF3C1`, `0xF3C2`, `0xF3C3` and `0xF3C8` families - one code path,
  one page layout, twelve register groups.
* `FUN_0049706E` (`cpapp-b.bin` VA, the second absolute `0xF40A0000` reader of §4.7) is a
  **TDL core dump**: its literal at `0x00497178` is `"FW: TDL CORE(%x)"`, and it prints
  `0xF40A0000+0x800/0x804/0x808/0x80c/0x830..0x83c/0x844..0x84c/0x854..0x874` - i.e. the
  whole AIF window of group 3, the same offsets as groups 0..2. That names the page
  `0xF40A0000` as the TDL core page (a useful label for the next frontier).

## 3. E9260 - the `0xF5800000` block

### 3.1 §9.1 - constructor -> class binding (RESOLVED)

Question (E9260 §9.1): "The exact `constructor -> class` binding is [U], and with it the
question of which family methods really run against `0xF5800000`."

The vptrs are not written by the five constructors; they are written by
`FUN_00772A5E` (`cpapp-b.bin` VA `0x00772A5E` .. `0x00773117`, single caller
`FUN_007743A4`), which runs after construction **[O]**. Its stores, each confirmed by
`/get_xrefs_to`:

| Object (ctx-relative, ctx = `0x012592E0`) | Constructor | vptr stored | vptr store PC | Typeinfo -> name |
| --- | --- | --- | --- | --- |
| `+0x2E80` (and `+0x2E8C`) | `FUN_007722F4` | `0x00D34704` / `0x00D34724` | `0x773108` / `0x77310E` | name word `0x00CBAC30` = `18ZpdPreInterruptionE` (full name at `0x00CBAC10` = `N6Camera7CamCore18ZpdPreInterruptionE`) |
| `+0x2D58` | `FUN_00774F78` | `0x00D34A94` | `0x773096` | `0x00D34AB4` -> `0x00CBB070` = `N6Camera7CamCore6ZpdPreE` |
| `+0x2E14` | `FUN_00774DB4` (idx 0) | `0x00D34A64` | `0x7730CE` | `0x00D34A80` -> `0x00CBB050` = `N6Camera7CamCore6ZpdAifE` |
| `+0x2E38` | `FUN_00774DB4` (idx 1) | `0x00D34A64` | `0x7730E0` | same (`ZpdAif`) |
| `+0x2E5C` | `FUN_00774DB4` (idx 2) | `0x00D34A64` | `0x7730F2` | same (`ZpdAif`) |

**[O] / [I] split:** the vptr values, their store PCs and the RTTI name strings are [O];
the reading of the `0xD34704` table as "{offset-to-top, name-ptr}" is [I], because unlike
the `0xD34A60`/`0xD34A90` tables (which use the usual `{vptr, name}` typeinfo struct at
`0xD34A80`/`0xD34AB4`), the two words before `0xD34704` are `0x00000000` and
`0x00CBAC30`, i.e. the second word points at the length-prefixed suffix
`18ZpdPreInterruptionE` inside the mangled string at `0x00CBAC10`. The class name is
nonetheless unambiguous and matches the object's role: it is created immediately before
the `ZpdPre` object and passed to `FUN_00774F78` as its third argument (`obj+0x0C`).

Corroboration that the §4.3 attributions are the right classes: the vtable slots are the
method PCs that table lists. `ZpdAif` slots (`0xD34A64..`) = `0x00774DCD`, `0x00774E2D`,
`0x00774E55`, `0x00774E75`, `0x00774E87`; `ZpdPre` slots (`0xD34A94..`) = `0x007750E3`,
`0x00774F9D`, `0x00774FB9`, `0x00774FE1`, `0x00774FEB`, `0x00774FF7`, `0x00775003`
**[O]**. So the "class" column of E9260 §4.3, marked **[I]**, becomes **[O]**.

Impact: §9.1 closes; the record's "which family methods really run against `0xF5800000`"
is now answered for the `0xF580` instances: `ZpdAif` (3 units), `ZpdPre` (1)
and its `ZpdPreInterruption` helper. Nothing in the measured census changes (the one
measured word is still `+0x818 = 1` from the `ZpdPre` constructor).

### 3.2 §9.3 - is `0x786B14`'s `arg0+4` the `0xF5800000` block? (RESOLVED to [I]+[O] chain)

Question (E9260 §9.3): "Its `memset(0xF5808000, 0xFF, 0x7FE0)` and its `*(obj+4)+0xE18`
store cannot both be satisfied by a 4 KiB window; the object identity of `arg0` is [U]."

`force_decompile 0x786b14` (`FUN_00786B14`) **[O]**: calls `FUN_00612924(0xf5808000, 0x7fe0, 0xff)` (`memset(0xF5808000, 0xFF, 0x7FE0)`), writes `u32[u32[obj + 4] + 0xe18] = 1` (`obj->base + 0xE18 = 1`), and runs a fill loop starting at `0xF5808000` (`-0xa7f8000`) calling `FUN_00268e3c(idx, base + idx * 4, cursor, arg3)`,

and `FUN_00268E3C` (`force_decompile 0x268e3c`) carries the **absolute** table bound
`0xF580FFE1` / `0xF580FFE0` in its own code (`if ((param_3 < (uint *)0xf580ffe1) ...`;
`if ((uint *)0xf580ffe0 < param_3) break;`; else `BUG` at
`"CamCore: img_dc_setter::padding..."` `0x00268EE8`) **[O]**. So the 32 KiB fill is
bounded by a constant, not by the object.

The object's `+4` field is a *register base*, and the chain is **[O]** except the last
link:

1. `FUN_008C36B0`'s object (`param_2`) is passed to `FUN_00786B14`, `FUN_00268F18`,
   `FUN_00786BC4` and `FUN_00786AF4`; every one of them reads `*(obj+4)` and writes
   `+0xE18` / `+0xE1C` / `+0xE80..+0xEBC` / `+0xEC4` **[O]**. `FUN_00268F18` is
   `"CamCore: ZpdDcsetter::setPupilNu..."` (`0x00268F44`) - a ZPD class.
2. The object is a **stack temporary** built in `FUN_008C4388`: `local_20 =
   &PTR_LAB_..._00D766E0` (vptr; typeinfo `0xD766E8` -> name `0x00CC6190` =
   `N6Camera7CamCore11ZpdDcSetterE`) and `local_1c = *(int *)(param_3 + 0x624)`; the
   object is `{vptr, base}` so **`obj+4 == *(descriptor + 0x624)`** **[O]**.
   `FUN_008C445A` does the same with `iVar2 = *(int *)(param_1 + 0xBF0)`, `local_1c =
   *(int *)(iVar2 + 0x624)` **[O]**.
3. The **only** writer of field `+0x624` in the whole image is `FUN_00788DEC`
   (`cpapp-b.bin` VA, the block containing `0x788E26`): `if (-1 < (int)(cfg << 0xf))
   *(param_1+0x624) = 0xf5800000;` (bit 16 of the per-slot config word clear) and
   `*(param_1+0x644) = 0xf5800000;` (next to `+0x604 = 0xF3470000`,
   `+0x64/+0x6C/+0x74 = 0xF3820000/0xF3920000/0xF3A20000`, ...) **[O]**. `0xF5800000` is
   the **only** value ever assigned to `+0x624`.
4. Both call paths guard on non-zero before reaching `0x786B14`: `FUN_008C4388` tests
   `local_1c != 0` and `FUN_008C445A` tests `*(iVar2+0x624) != 0` **[O]**, so the
   `obj+4 == 0` case (the `.bss` default) never reaches the fill.

Residual **[U]**: the descriptor instance is loaded from RAM (`_DAT_015C0880` in
`FUN_008C4328`, `*(param_1+0xBF0)` in `FUN_008C445A`), and `/get_xrefs_to 0x015C0880`
returns only two readers (`FUN_008C4328` `0x008C4366`, `FUN_0035C750` `0x0035C76A`) and
**no writer** - so "the descriptor initialised by `FUN_00788DEC` is that instance" is [I].

Reading: `arg0+4` is `0xF5800000` (a ZPD register base - every method on the object writes
ZPD page-0 words), and the block is therefore **64 KiB**, pages 0..15, with a 32 KiB
CPU-written table at `0xF5808000..0xF580FFDF` and page-0 fields
`+0xE18/+0xE1C/+0xE80..+0xEBC/+0xEC4` in the ZpdDcSetter family.

Impact on `cp-zpd-window`: the "exactly one 4 KiB page" decision stays the right
fail-closed choice, and §5.1's `[U]` row for `+0xE18` becomes [O]-by-chain. Add to the
contract comment: pages 8..15 are not device registers but a **plain-storage table the CP
writes itself**; if that region is ever mapped it must be plain storage with no side
effects, and `+0x904` must remain the only discard rule. Nothing in the measured window
changes (the single measured word is still `0xF5800818`).

### 3.3 The `0x8C36B0` caller relation (RESOLVED)

`get_functions` **[O]**: `FUN_00786B14` has exactly one caller, `FUN_008C36B0`; and
`FUN_008C36B0` has exactly one caller, `FUN_008C4388` (`caller_count = 1`), which is in
turn called from `FUN_008C4328` (`SYS_EVENT_START` handler, passing `_DAT_015C0880`) and
`FUN_008C445A`. Chain:
`FUN_008C4328` / `FUN_008C445A` -> `FUN_008C4388` -> `FUN_008C36B0` -> `FUN_00786B14`.
E9260 §4.2's "reached from `0x8C36B0` only" is confirmed, and the display/OSD role of
`FUN_008C36B0` (it composes a rect from its `param_4`/`param_5` arguments and calls
`FUN_008C3656`/`FUN_008C31DC`/`FUN_008C31FC`) is unchanged. No contract effect; this path
is not reached in the measured window.

## 4. E9262 - the `0xF3400000` block

### 4.1 The `CamTdl` class binding (CONFIRMED [O])

`read_memory` at `0x00D3427C` (`cpapp-b.bin` VA) gives exactly E9262 §2's table:
`0xD3427C = 0` (offset-to-top), `0xD34280 = 0x00D342A0` (typeinfo),
`0xD34284 = 0x0076C0A9`, `0xD34288 = 0x0076DE6B`, `0xD3428C = 0x0076DC4D`,
`0xD34290 = 0x0076DC9B`, `0xD34294 = 0x00263E15`, `0xD34298 = 0x0076DCFB`,
`0xD3429C = 0x0076DD01`; typeinfo `0xD342A0 = {0x00E85FC4, 0x00CBAA60}`, and the string at
`0x00CBAA60` is `N6Camera7CamCore6CamTdlE` **[O]**. `FUN_00772A5E` stores this vptr into
`ctx+0x2CB4/0x2CDC/0x2D04` (`0x77300A..0x773038` region), matching §2. No change.

### 4.2 §9.3 - `0x76DE84`'s callers and the `+0x1000` reach (CORRECTED)

Question (E9262 §9.3): "Two stores to the same `base+0x1000` ... no direct caller found;
if a later path reaches it with a `CamTdl` base, page 1 becomes a real frontier [U]."

Evidence **[O]**:

* Ghidra has **no function** at `0x0076DE84` (it is the 2-byte-aligned address directly
  after `FUN_0076DE6E`, which ends at `0x0076DE82`), yet the code there is real:
  `ldr r2,[r0,#0x20]; ldr r1,[r0,#0x4]; movs r3,#1; mov.w r12,#0x1000; lsl.w r2,r3,r2;
  str r2,[r1,#0x8]; ... str.w r2,[r1,r12]; str.w r0,[r1,r12]; bx lr` - base = `[obj+4]`,
  idx = `[obj+0x20]`, two stores to `base+0x1000` (`2|idx<<2` then `1|idx<<2`, last wins).
* `/get_xrefs_to 0x0076DE85` returns **one** reference:
  `00d342d4:DATA` - a **vtable slot**. The vtable is at `0x00D342C4`:
  `0xD342C4 = 0` (offset-to-top), `0xD342C8 = 0x00D342E8` (typeinfo),
  slots `0xD342CC = 0x0076C0A9`, `0xD342D0 = 0x0076E01B`, `0xD342D4 = 0x0076DE85`,
  `0xD342D8 = 0x0076DEBB`, `0xD342DC = 0x0076DEDB`, `0xD342E0 = 0x0076DF03`,
  `0xD342E4 = 0x0076DF17`; typeinfo `0xD342E8 = {0x00E85FC4, 0x00CBAA80}`, and
  `0x00CBAA80` is `N6Camera7CamCore6DdxAifE`.

So `0x76DE84` is **`DdxAif` vtable slot 2**, not a caller-less CamTdl helper. The `DdxAif`
vptr `0xD342CC` is stored by the per-group initialisers `FUN_00773C9A` (`0x773D70`,
`0x773D7C`) and `FUN_00774056` (`0x774138`, `0x774144`) at `param_1[0x7C]` and
`param_1[0x86]`, i.e. `obj+0x1F0` and `obj+0x218` of every group object. Those are exactly
the two words `FUN_0076DE6E` initialises with `obj+4` = `0xF3410000` (`ctx+0x1F0`,
`ctx+0x218`), `0xF3510000` (`ctx+0xD60`, `ctx+0xD88`) and `0xF3C10000` (`ctx+0x18D0`,
`ctx+0x18F8`) **[O]** - never `0xF3400000`.

Consequence: the `+0x1000` word this method writes is a word of a **DdxAif group page**
(`0xF3411000`, `0xF3511000`, `0xF3C11000`, ...), not `0xF3401000`. E9262 §5.1's page-1 row
("the per-unit mask/enable a `CamTdl` start would set") and §9.3 are therefore wrong about
the owner: `0xF3401000` is **not reachable** through `0x76DE84`, and the `CamTdl` page's own
methods only use `+0x00..+0x0C` and `+0xA0..+0xB4`.

Impact on `cp-camtdl-window`: the contract is unaffected (it already refuses page 1), and
the reason gets stronger: no class method on the `CamTdl` page reaches `+0x1000`. Remove
the `0xF3401000` frontier from §11 item 3; the `+0x1000` word belongs to the `DdxAif`
group census of a later record.

### 4.3 §9.5 - `FUN_0076DE6E`'s overloaded third argument (CORRECTED)

Question (E9262 §9.5): "It is MMIO for the `0xF341`/`0xF351` groups and a `.bss` pointer
(`+0x3E0000`) for the `0xF392` group; only the `idx == 0` branch writes."

`force_decompile 0x76de6e` **[O]**: stores `u32[obj + 4] = own_base`, `u32[obj + 0x20] = idx`, and `u8[obj + 0x24] = 1` (`started`); if `idx == 0`, writes `u32[arg3 + 8] = 8` and `u32[arg3] = 8`.

`get_functions` reports a single caller, `FUN_0077311A`. The decompile shows **six** call
sites, and the disassembly of the last two settles the bases **[O]**:

| Call PC | Object | `r1` (own base) | `r2` (third argument) | idx |
| --- | --- | --- | --- | --- |
| `0x7732AC` | `ctx+0x1F0` | `0xF3410000` | `0xF3400000` | 0 (writes) |
| `0x7732BA` | `ctx+0x218` | `0xF3410000` | `0xF3400000` | 1 |
| `0x773540` | `ctx+0xD60` | `0xF3510000` | `0xF3400000` | 0 (writes) |
| `0x77354E` | `ctx+0xD88` | `0xF3510000` | `0xF3400000` | 1 |
| `0x773822` | `ctx+0x18D0` | **`0xF3C10000`** | **`0xF3C00000`** | 0 (writes) |
| `0x773832` | `ctx+0x18F8` | `0xF3C10000` | `0xF3C00000` | 1 |

The last pair is built by `movw r10,#0x0` at `0x7736C0` + `movt r10,#0xf382` at `0x7736CE`
(`r10 = 0xF3820000`), `add.w r5, r10, #0x3f0000` (`0x7737BA` -> `r5 = 0xF3C10000`),
`add.w r6, r10, #0x3e0000` (`0x773816` -> **`r6 = 0xF3C00000`**), `mov r2, r6` (`0x773820`),
`bl 0x76de6e` (`0x773822`). So the "`.bss` pointer `sl+0x3E0000`" of E9262 §4.3 row 5 is
**not RAM**: `0xF3C00000` is the CLV group's control page, and the `idx == 0` call writes
`8` to `0xF3C00000` and `0xF3C00008` **[O]**.

The measured `0xF3400000`/`0xF3400008` pair is still the `0x7732AC` call (§4.3's reading is
right for that pair); the `0x773540` call rewrites the same two words later, and the CLV
pair is never reached in a recorded run (`grep -a f3c0` over `artifacts/a6700-boot/cp-run-*/`
finds nothing; `cp-run-192`'s 64-entry list is full) **[O for the receipt grep]**.

Impact: the third argument is never RAM - it is the group's control page. Add
`0xF3C00000` (`+0x00`, `+0x08`, both `8`) to the static MMIO census of the CLV group
before any run can reach the `0xF3C1` construction, and correct E9262 §4.3 row 5 and §9.5.
No change to `cp-camtdl-window` itself.

## 5. E9249 - the `icdt.ko` transfer path

### 5.1 ioctl -> `pcidma_transfer_async`, queue selection (CONFIRMED [O])

Question (E9249 §2.5): the decoded ioctl/core path and the type/direction queue table.

Program `/icdt.ko`, base `0x00100000`, `.text` + `0x100028`: ioctl/sync entry
`.text 0xf40` = Ghidra `0x00100F68`; core `.text 0xa50` = `0x00100A78`.

`force_decompile 0x100f68` (`FUN_00100f68`) **[O]**: validates `p_req`, allocates the
0x18-byte reply message on qid `0x282078f`, saves the caller's callback/context, sets
`req+0x18 = FUN_001002b0`, calls `FUN_00100a78(req[0], req[1], len, type, FUN_001002b0, ctx)` and stores the return value in `req[5]` (`req + 0x28`), so the ioctl entry and the async entry both go through the same core.

`force_decompile 0x100a78` (`FUN_00100a78`) **[O]**, in the order E9249 §2.5 lists:
chip type = bit 15 of each handle (`uVar7 = *param_1 >> 0xf & 1`), equal -> error 2
(`"ChipType Error"`); `len == 0` -> error 1; resolve both handles with `FUN_001002f0`
(failure -> error 6); direction `cVar9 = 1` for AP(src, bit15=0) -> CP(dst, bit15=1),
`0` for the reverse, otherwise error `0x27f`; size check `FUN_00100028(&src, len)` then
`(&dst, len)` with error 6 and the two `interchip_dmm_size_check` prints - **both before**
the `kmalloc`; node = 0x1000 bytes: `node[0] = 0` (channel 0), `node[2] = cVar9` (bank),
queue = `switch (type)`: `1 -> 4` or **`5`** when `cVar9 != 0`, `2 -> 6` or error `0x449`
when dir 0, `3 -> 2`, `4 -> 3` or `7`, default error `0x450`; list builder
`FUN_001005f8(len, cVar9, src, dst, node+0x70)`; `node+4 = 0` (list mode);
`node+8 = arch_va_to_phys(node+0x70)`; `node+0x18 = FUN_001000f8`; `node+0x20 = node`;
`node+0x40/0x48 = caller cb/ctx`; message on qid `0x2820772`; then
`pcidma_transfer_async(puVar3)` with error 7 on a non-zero return.

Everything in E9249 §2.5 is confirmed including "channel 0, bank A (byte 1), queue 5,
len 0 (command-list mode)" and "the core returns 6 before allocating the node". Two
nuances worth recording: a **resolve** failure also returns 6 (not 1 - 1 is the
NULL/`len == 0` case), and the chip-type/`len` checks precede the resolve. No contract
change.

### 5.2 Can the `aspmd`/`aspmctrl.c:281` claim be bounded? (PARTIALLY)

The kernel **is** available in the Ghidra project: `/vmlinux-kallsyms.elf`
(base `0xffffff8008080000`, 20,859 functions, kallsyms names present). `get_functions` and
`disassemble_bytes` give **[O]**:

* `aspmd` is a symbol at `0xffffff80083231d0` (size reports as 1: kallsyms-only symbol, no
  analysed body), `is_l0` at `0xffffff8008323098`.
* `0xffffff80083236fc`, i.e. **`aspmd + 0x52c`**, is `brk #0x800`, on the failure path:
  `bl 0xffffff8008323b88` (timeout dump) -> `mov x0,x19` -> `bl 0xffffff80083225f8` ->
  `brk 0x800` -> continuation `mov x0,x21; bl 0xffffff800849c23c; b ...`.

What Ghidra **cannot** bound: the file/line `drivers/misc/pciedma/aspmctrl.c:281` and the
strings `aspmctrl` / `wait for L0`. `search_strings` returns 0 matches for both in
`/vmlinux-kallsyms.elf` and in `/vmlinux.bin` (neither program carries the kernel
`.rodata` text; the kallsyms ELF has symbol names only). So the source-line attribution
rests on the guest's own panic print, and the instruction-level bound is
"a `brk #0x800` at `aspmd+0x52c` on the L0-wait failure path". That bound is exactly
E9259's decode (`aspmd 0xffffff80083231d0`, `brk` at `0xffffff80083236fc`), so E9249's
"the call chain into `aspmctrl.c` was not decoded" is superseded, not contradicted, and
the `:281` number stays guest-reported rather than Ghidra-verified. No contract change:
`cp-dmatx` remains gated on that path (E9259 already implements the L0 model).

## 6. E9247 - census and identity spot-check

### 6.1 `FUN_007743D0` and `0x7744BC` (CONFIRMED)

`force_decompile 0x7743d0` (`FUN_007743D0`, `cpapp-b.bin` VA) reproduces E9247 §4.1 line
for line **[O]**: `*(base+0x10) |= 1` and `*base |= 1` (the `0x7744BC`/`0x7744C6` reads),
`*(base+0x70) = 0`, `*(base+0x38) = 0x10`, `*(base+0x1004) = 1`, `*(base+0x1060) = 0x80000`,
the `cfg[2]`/`cfg[3]` -> `+0x1040/+0x1044` compose, the `cfg[4]`/`cfg[5]` -> `+0x1048`
compose, `+0x1054 = +0x1050 = 0x3FFE3FFE`, `+0x103C &= 0xFFFCFFFF`,
`+0x1038 &= 0xFFFEFFFF`, `+0x108C |= 0x1000000` then `&= 0xFFEFFFFF`,
`_DAT_01705918 = cfg[0x1C]`, `FUN_00b57eac(1)` when `cfg[0x18] == 1`. The two stored
method words are `0x007745D7` and `0x007746C5` (Thumb bit set; functions at `0x007745D6` /
`0x007746C4`) - a cosmetic correction to §4.1's even addresses.

Identity **[O]**: the object `FUN_007743D0` initialises at `ctx+0x27A8` receives vptr
`0x00D349A4` from `FUN_00772A5E` (`0x772DA0`); the table is
`{0x0, 0x00D349C0, 0x0076C0A9, 0x00774BB1, 0x0077474F, 0x002668D1, 0x00774793, 0x007747A3,
0x007747B1}` and typeinfo `0x00D349C0 = {0x00E85FC4, 0x00CBAFD0}`, whose string is
`N6Camera7CamCore4Sgc1E`. So the SGC1 attribution of the block is the image's own name, not
a map label.

### 6.2 The four `FUN_0026568C` variants (CORRECTED)

E9247 §3: "The four `FUN_0026568c` objects match the image's four IIF variants (`Iif`,
`IifClv`, `IifZpd`, `IifPre`)."

`FUN_00772A5E` binds the vptrs, and `/get_xrefs_to` confirms each store **[O]**:

| Call (k) | Object | vptr | Typeinfo -> name |
| ---: | --- | --- | --- |
| 0 | `ctx+0x2A20` | `0x00D34480` (`0x772EDC`) | `0x00D344D0` -> `0x00CBAB60` = `N6Camera7CamCore3IifE` |
| 1 | `ctx+0x2AC4` | `0x00D34480` (`0x772F2E`) | same (`Iif`) |
| 2 | `ctx+0x2B68` | `0x00D344E4` (`0x772FA8`) | `0x00D34534` -> `0x00CBAB80` = `N6Camera7CamCore6IifClvE` |
| 3 | `ctx+0x2C10` | `0x00D34548` (`0x772FF8`) | `0x00D34598` -> `0x00CBABA0` = `N6Camera7CamCore6IifZpdE` |

So the four instances are **Iif, Iif, IifClv, IifZpd** - `IifPre` is *not* among them.
The `IifPre` RTTI name exists at `0x00CBABD0` (`N6Camera7CamCore6IifPreE`) but
`/get_xrefs_to 0x00CBABD0` returns **0** references, i.e. no vtable or code in the image
points at it (in this import; an address built by arithmetic would not be a data
reference, so this is a bound, not a proof). This also matches the `stsel` table
`{0,0,1,2}` (`DAT_0026567C`): the first two variants share bit 0, and they are both
`Iif`.

`force_decompile 0x26568c` confirms `FUN_0026568C` writes no vptr (it stores
`obj+4 = base`, `obj+0x20 = base + k*0x100`, `obj+0x24 = base + k*0x1000`, the RAM tables
`DAT_002656FC/DAT_0026570C/DAT_0026571C`, and `*(base+0x84) = 0x11111111` only for `k == 0`)
**[O]** - so the `FUN_00772A5E` binding is the class binding.

Impact: the 50-word census and the four-page `cp-f348-window` contract are unaffected;
only the class annotations change (`Iif` twice instead of `Iif` + `IifClv`, and `IifPre`
moves out of the list). E9247 §3 should read "Iif, Iif, IifClv, IifZpd".

## 7. What was not targeted (still open in the five records)

For completeness, the record unknowns this round did **not** touch (they need other
programs, a run, or hardware):

* E9264 §9.2 (mode-word bit meanings), §9.3 (when the mode/stop/close family runs),
  §9.4 (`SetParamAif` in the boot window), §9.6 (`+0x200` producer), §9.7
  (`0x00FD2594` table owner).
* E9260 §9.2 (`0xF5800904` producer), §9.4 (field-word meanings), §9.5 (`+0xF28`/`+0xF34`
  rate pair), §9.6 (the `0x7724C4` ack dispatch).
* E9262 §9.1 (`+0xA0..+0xB4`/`+0x00/+0x08` hardware meanings), §9.2 (when the start/stop
  methods run), §9.4 (AP/CP shared-page semantics), §9.6 (slots 0/1 and `0x263E14`).
* E9249 §7 items 1-7 (AP DMM extent PA, CP reply address form, real OSD handle, memory
  type, CP consumer, AP frame relation, short-extent shape).
* E9247 §8 items 1-5 (later-path reach, cfg runtime values, GIC id, `+0x3100/+0x3400`,
  extent beyond `+0x5E38`).

## 8. Exact commands (read-only)

```text
# Code Mode Ghidra tools (programs opened on first use, no save)
tools.ghidra.get_metadata        program=/cp/cpapp-b.bin | /icdt.ko | /vmlinux-kallsyms.elf | /vmlinux.bin
tools.ghidra.read_memory         0x5401d0:0x30, 0x010e391c+12*p (p=0x0a..0x53),
                                 0xd3427c:0x38, 0xd34478:0x20, 0xd344d0:0x10,
                                 0xd34534:0x10, 0xd34598:0x10, 0xd346e0:0x60,
                                 0xd349a0:0x160, 0xd766d0:0x40, 0xcbaa60:0x20,
                                 0xcbac20:0xa0, 0xcbabb0:0xa0, 0x497178:0x30
tools.ghidra.disassemble_bytes   0x5401d4:0x20, 0x7734c0:0x60, 0x7737f0:0x60,
                                 0x76de84:0x40, 0x5223a0:0x20,
                                 0xffffff80083236e8:0x30 (vmlinux-kallsyms.elf)
tools.ghidra.force_decompile     0x540130, 0xb4486e, 0x25e58e, 0x49706e,
                                 0x7722f4, 0x774f78, 0x786b14, 0x8c36b0, 0x8c4388,
                                 0x786bc4, 0x786af4, 0x268f18, 0x268e3c, 0x788dec,
                                 0x772a5e, 0x77311a, 0x7743d0, 0x26568c,
                                 0x100f68, 0x100a78 (icdt.ko)
tools.ghidra.get_functions       fields=signature,entry_point,callers,callees for
                                 0x8c36b0, 0x786b14, 0x7722f4, 0x774f78, 0x76de6e,
                                 0x77311a, 0x788e26, 0x8c4388, 0x7654e4;
                                 0x76de84 returns "no function at or containing that
                                 address" (recorded as the bound, not as an error)
tools.ghidra.search_strings      "aspmctrl", "wait for L0", "LTSSM" in
                                 /vmlinux-kallsyms.elf and /vmlinux.bin

# shared read-only HTTP (no rename/retype/save/re-analyze)
GET 127.0.0.1:8089/get_xrefs_to?address=<hex>&program=/cp/cpapp-b.bin
  addresses: 0xD349A0 0xD349A4 0xD349D0 0xD34A00 0xD34A30 0xD34A60 0xD34A64 0xD34A90
             0xD34A94 0xD34480 0xD344D0 0xD344E4 0xD34534 0xD34548 0xD34704 0xD34724
             0xD342CC 0xCBABD0 0x76DE84 0x76DE85 0x015C0880 0x015C0884
GET 127.0.0.1:8089/list_open_programs
GET 127.0.0.1:8090/list_open_programs

# receipts (read-only; no run made here)
grep -ac UNMAPPED artifacts/a6700-boot/cp-run-192-zpd-diag/stderr.log        # 64 (list full)
grep -a  UNMAPPED artifacts/a6700-boot/cp-run-192-zpd-diag/stderr.log | grep -E "f340|f3a2|f580"
grep -a  f3c0 artifacts/a6700-boot/cp-run-*/stderr.log                       # none
```

## 9. Next boundary

1. E9264: implement nothing from this record - `cp-tdlaif-window` is unchanged. When the
   AIC port page family is taken up (§11 item 2 of E9264), use the port-table table in
   §2.3 above: the five port bases, their `sec` descriptors, and the `0x200000` aperture
   relation to the AIF pages. Decide alias-vs-pair explicitly and do not map both as
   independent storage.
2. E9260: keep `cp-zpd-window` at one page; when the display path is ever reached, the
   first `0xF58xxxxx` touch after `+0x818` will be the 32 KiB fill at `0xF5808000`, which
   needs its own record and must be modelled as CPU-written plain storage, not registers.
3. E9262: correct §4.3 row 5 and §9.5 (`0xF3C00000`/`0xF3C00008` are MMIO) and drop
   `0xF3401000` as a `CamTdl` frontier (`0x76DE84` is `DdxAif`); both are annotation-only
   changes that do not alter the mapped page.
4. E9247: correct the variant list to `Iif, Iif, IifClv, IifZpd`; no other change.
5. E9249: no change; the `aspmctrl.c:281` line number stays guest-reported.

# E9301 - A6700 CP `CAM_INIT`: consumer contract of BK4 item `0x00FA007B`; no code-derivable overlay value

Date: 2026-11-30. Static analysis only: read-only Ghidra queries on the imported `cpapp-b.bin`
(`127.0.0.1:8089`), measured input files, and one git-ignored check script
(`artifacts/a6700-boot/analysis/caminit-overlay/item7b_consumer_check.py`, exit 0, all pins pass).
No QEMU run, no camera, USB, SD, `/dev/mem`, or service mode. No Ghidra rename, retype, function
creation, save, or re-analysis. No map registration, no shared doc, no commit.

Labels: **[O]** observed (a Ghidra read or decompile, a file byte, a measured klog or run);
**[I]** inference from [O]; **[A]** assumption or chosen value; **[U]** unknown.

Builds on [E9297](9297-a6700-caminit-fault.md) (the `0x6C` NULL store) and
[E9300](9300-a6700-caminit-overlay.md) section 5 (the `0x7B` NULL read at `0x002F95A6`).

## Summary

- The `0x7B` consumer is **not** the `0x6C` pattern. `FUN_0044C4D0` (E9297) only **stores** the
  translated pointer. The `0x7B` resolver at `0x002F9550` **dereferences** the translated pointer
  twice: a 32-bit `ldr` (NULL read on a miss) and a 16-bit `ldrh`, and it tests that halfword
  against **`0x003D`** [O, Ghidra bytes and the Thumb decode in section 2].
- So the contract for `0x7B` is: the translated address `P` must be readable, must pass the guest
  page-table gate (`FUN_005F278C`), and must hold the **u16 value `0x003D`** at `P`. The name
  string of the resolver is `idt_top_check_sa_version`, and its failure format is
  `[IDT]: IDT : Init NG : address = %llx` [O, Ghidra strings at `0x002F95C4` and `0x002F9528`].
- A window-table overlay alone cannot satisfy it. The value of `P` is a memory fact (a `0x3D`
  halfword at the address), and no measured input places a `0x3D` halfword at a windowed address
  that is also the intended IDT block [O, section 5].
- **Refusal:** no overlay value for `0x7B` is derived from code. Every candidate is one of 565
  equally unsupported addresses (section 5). A value is not chosen (AGENTS section 4: no fabricated
  resources). The measurement needed is in section 6.
- **Sentinel scope (section 7):** the sentinel items do not share one fix. `0x6C` (pointer store),
  `0x7B` (pointer + 16-bit compare), `0x17C` (soft-fail with a later assert), `0x179` (a second window
  table with all-zero destinations), and `0x17D` (raw value, no window) are five different contracts.

## 0. Tool attribution and capability gaps

| Question | Answered by | Notes |
| --- | --- | --- |
| Window table `0xCD0960` (rows 0-3) and `0xCD0EE0` | Ghidra `read_memory` [O] | decoded in section 4 |
| `FUN_0044C4D0`, `FUN_00BCCEDA`, `FUN_00605A10`, `FUN_005F278C` | Ghidra `get_functions` (decompile, callers, call sites) [O] | the walk's output and bit semantics in section 3 |
| Consumers of `0x179`, `0x17C`, `0x17D` | Ghidra decompile of `FUN_00508A68`, `FUN_0035FF5C`, `FUN_0035E93C` [O] | section 7 |
| Bytes of `0x002F946C..0x002F95C7` | Ghidra `read_memory` (352 bytes) [O], equal to the file bytes [O, checked] | pin |
| Thumb listing of `0x002F946C..0x002F95C7` | **capstone** on the pinned file [fallback, stated below] | see the gap |
| Strings `[IDT]...`, `idt_top_check_sa_version` | Ghidra `read_memory` [O] | section 2 |

**Missing capability, stated before the fallback [O]:** Ghidra cannot give a Thumb listing of
`0x002F946C` or `0x002F9550` here. (a) `get_functions` returns "Function not found" for both
addresses: no function is defined there, and `create_function` is a program write this brief does
not authorize. (b) `disassemble_bytes` has no mode or context parameter and decodes the bytes as
**ARM**: its output for `0x002F946C` is nonsense (`swige`, `bleq`, `vmin.s8`, ...), confirmed in this
round; no Thumb context tool exists in the `ghidra` catalog (search: "thumb", "tmode", "context
register"). Therefore the Thumb listing below is capstone output on the file, and every byte it
rests on is pinned to the Ghidra `read_memory` bytes in the check script. The `FUN_005F278C` body is
defined and ARM, so Ghidra decompiled it directly.

## 1. Inputs and identities

| Input | SHA-256 | Role |
| --- | --- | --- |
| `artifacts/a6700-boot/cp-fw/cpapp-b.bin` | `61b7fe5c0ce227ea865d799b81fe77ae359b7c5dcd39d13c9c2241d9cad23559` | CP image, flat base `0x00108000`; Ghidra program `cpapp-b.bin` (ARM:LE:32:v7, variant `v7` flagged ambiguous by Ghidra) |
| `artifacts/a6700-boot/run/fat/Backup.bin` (stock) | `63a1f044ff435c8cf8401233ec93828c19fd846676ec833b1a4c3215f8a25823` | BK4 map-A, captured; item `0x7B` read [O] |
| `artifacts/a6700-boot/analysis/cp-preload-smoke/Backup-mapB.bin` | `dd90714328fc9eccadf10567c4fefef4a472c1de1774d79e5121a4b287de123e` | baseline for CP runs (E9218); item `0x7B` identical to stock [O] |
| `artifacts/a6700-boot/cp-fw/loader_spi.bin` | `314d372d0d2b9883c3b9dc04b40389edb3100e6d5ef529633cc427c3d0cab72e` | preload at `0xFE049000` (E9300 runs) |

Address convention: Ghidra address = file offset + `0x108000` = VA [O]. The `blx` target
`0x005F278C` is ARM (the `blx` form switches to ARM state, and the Ghidra function `FUN_005F278C` is
ARM [O]).

## 2. The chain around `0x002F946C` and the resolver `0x002F9550`

Entry `0x002F946C` (caller; push `{r4,r5,r6,r7,lr}`, Thumb, [O, capstone + pinned bytes]):

```text
002f9490  movs  r0,#0x7b ; movt r0,#0xfa        ; resource 0x00FA007B
002f9496  bl    0x00bcceda                         ; FUN_00BCCEDA(resource) -> (r1:r0) = V
002f949e  bl    0x002f9550                         ; resolver: r0 = result (0 or 1)
002f94a6  cmp   r0,#1
002f94ae  bne   0x002f950c                         ; not 1 -> "[IDT] ... Init NG" path
002f94b0..  bl  0x00b45860 x4 (ids 0xB6..0xB9), then 0x797ade, 0x85210c, 0x797ada, tail 0x8552e8
002f950c  adr r0,"[IDT]: IDT : Init NG : address = %llx"; log(V); tail 0x00b28796(6, 0, 7)
```

The caller stores `r0` to the debug global `0x017AF0D8` before the test. `0x002F94A3` (the return
of the `bl` at `0x002F949E`) is a frame in the E9300 fault dump, so this caller is on the `CAM_INIT`
stack [O, E9300 section 5].

Resolver `0x002F9550` (Thumb, [O, capstone + pinned bytes]):

```text
002f9550  push {r4,r5,r7,lr} ; add r7,sp,#8
002f9554  movw r2,#0x960 ; movs r3,#0 ; movt r2,#0xcd          ; window table 0xCD0960
002f955e  ldrd lr,ip,[r2]                                      ; src
          (loop, four records, stride 0x20)
          if V < src (64-bit unsigned) -> next record           ; blo 0x2f9580
          if V >= src+len -> next record                        ; len at [r2,#0x18]
002f9592  ldrd r2,r3,[r2,#8]                                   ; dst
          r0:r1 = V - src + dst                                  ; subs/sbc, adds/adcs
          beq 0x2f95be          ; taken only when the HIGH word of the result is 0
002f95a4  movs r0,#0                                           ; no match: P = NULL
002f95a6  ldr  r1,[r0]                                         ; NULL READ (fault site of E9300)
002f95a8  movw r2,#0xf0e0 ; movt r2,#0x17a ; str r1,[r2]      ; debug global
002f95b2  ldrh r1,[r0]                                         ; u16 at P
002f95b4  movs r0,#0
002f95b6  cmp  r1,#0x3d ; it eq ; moveq r0,#1                  ; result = (u16 == 0x003D)
002f95bc  pop  {r4,r5,r7,pc}
002f95be  blx  0x005f278c                                      ; FUN_005F278C(out_lo) -> P
002f95c2  b    0x002f95a6                                      ; P then goes to the same tail
```

The no-match branch at `0x002F958C` calls the log with the string at `0x002F95C4`
(`idt_top_check_sa_version`), with `r3 = 3`, then `b 0x002F95A4` [O].

**Consumer contract (what the resolver does with the translated pointer) [O]:**

1. `P` is the window output (section 4) **only** if the high word of `V - src + dst` is 0.
2. `P = FUN_005F278C(out_lo)` (second gate, section 3). A zero result sends `P` to NULL and the
   `ldr r1,[P]` at `0x002F95A6` faults. This is the **same class of fault** as E9300's read at
   `0x002F95A6`.
3. `ldr r1,[P]` (32-bit) is stored to the debug global `0x017AF0E0`, and `ldrh r1,[P]` (16-bit) is
   compared with `0x003D`. The 16-bit value `0x003D` at `P` is therefore the **functional
   requirement**. A different value returns 0, and the caller takes the `[IDT] Init NG` failure path,
   which is a logged fail-closed tail call and **not** a memory fault [I, from the branch structure].

Naming [I]: the strings name the check `idt_top_check_sa_version`, and the `[IDT]` prefix is the
firmware's own label. Read as "the block at `address` must carry SA version `0x3D` in its first
halfword". This reading is an inference from the string and the compare. No table or header parse
confirms it (section 8, Q2).

## 3. The second gate: `FUN_005F278C` and the walk (Ghidra decompile) [O]

`FUN_005F278C` (ARM, defined, Ghidra behavioral contract): zero-initializes a stack attribute word `attr = 0` and calls `FUN_00605a10(addr, &attr)`; if `FUN_00605a10` returns `0` and `(attr & 4) == 0`, returns `addr`, otherwise returns `0`.

So `FUN_005F278C(x)` returns `x` when the walk returns 0 **and** output bit 2 is clear, otherwise 0.
The walk `FUN_00605A10` (Ghidra decompile, 7 callers, all in the `FUN_005F278C` family; reads a two-level descriptor
at `_DAT_019DF844`/`_DAT_019DF848`) returns non-zero (`0xFFFFFFE6`, `0xFFFFFFEF`) for a missing or
invalid descriptor. It also returns 0 in some descriptor-shape cases with the output unset [O].
Bit 2 of the output is derived from descriptor attribute bits; its exact meaning is **[U]**
(section 8, Q3).

**Measured in the model (E9300 section 4) [O]:** `0x80000000` passed this gate for the `0x6C` store
(the store of `0x400` landed there in runs 03 and 05). No walk read was taken, so this is a result,
not a table decode.

## 4. Window rows (Ghidra `read_memory` of `0xCD0960`, 128 bytes) [O]

Each record is `0x20` bytes: `src` at `+0x00`, `dst` at `+0x08`, an unused word at `+0x10`, and
`len` at `+0x18` (the resolver reads `ldrd` at `[r2]`, `[r2,#8]`, `[r2,#0x18]`).

| rec | src | dst | len | window covers | output for item `0x7B` candidates |
| --- | --- | --- | --- | --- | --- |
| 0 | `0x5_00000000` | `0x80000000` | `0x7E000000` | `[0x5_00000000, 0x5_7E000000)` | `0x80000000 + x`, high word 0 |
| 1 | `0x8_00000000` | `0x00000000` | `0x80000000` | `[0x8_00000000, 0x8_80000000)` | `x`, identity into `[0, 0x80000000)`, high word 0 |
| 2 | `0xFE000000` | `0xFE000000` | `0x00500000` | `[0xFE000000, 0xFE500000)` | `x` (identity), high word 0 |
| 3 | `0xFE800000` | `0xFE800000` | `0x00500000` | `[0xFE800000, 0xFED00000)` | `x` (identity), high word 0 |

The `0xCD0EE0` table used by `FUN_00508A68` (section 7) has the same `src`/`len` shape but **all
`dst` values are `0`** [O].

Space-4 values (`0x4_xxxxxxxx`) match no window. Module `0xFA` items `0x76`, `0x77`, `0x79`,
`0x7A`, `0x7C`, `0x7E`, `0x7F` and `0x6A`, `0x6B`, `0x6D`, `0x6E`, `0x70` are space-4
(`0x4_01000000`, `0x4_03E21050`, ...) and fault the same way if a resolver of this kind consumes
them [O, BK4 read in section 5 and the check script]. `0x78`, `0x7B`, `0x7D`, `0x6C` are sentinels.
Among measured module `0xFA` items, the non-sentinel windowed values are `0x6F = 0xFE000000` and
`0x1D6..0x1F1 = 0xFE300000..0xFE3C0000` (E9297 section 4) [O, E9297].

## 5. Item `0x7B` and the candidate `P` values [O]

BK4 module `0xFA`: directory `n = 0x254`, `first = 0x5106`, record table at `0x1432` (E9297). Item
`0x7B` record `00 00 4c d9 06 08` (`off24 0x6D94C`, type 8), payload `ff*8` in **both** stock and
mapB. Neighbours (both files [O]):

| item | off24 | V (type 8) | window? |
| --- | --- | --- | --- |
| `0x76` | `0x6D924` | `0x4_01000000` | no |
| `0x78` | `0x6D934` | `-1` | sentinel |
| `0x7A` | `0x6D944` | `0x4_00006000` | no |
| **`0x7B`** | `0x6D94C` | **`-1`** | sentinel |
| `0x7C` | `0x6D954` | `0x4_01000000` | no |
| `0x7D` | `0x6D95C` | `-1` | sentinel |
| `0x7E` | `0x6D964` | `0x4_03E21050` | no |

The neighbourhood has **no windowed value**, so it does not reveal an intended value family for
`0x7B` [I]. Candidate `P` values that a window can produce and that hold a `0x3D` halfword [O, check
script]:

- **Window 1 (`dst 0`) into the CP image:** `V = 0x8_00000000 + VA`, `P = VA`. The image holds
  **562** 2-aligned `u16 0x003D` values (first `VA 0x00131790`, `0x00131796`, `0x001447B0`, ...). None
  is structurally identified as an IDT block start, and none lies in the `0x11C79E8` table.
- **Window 2 (identity) into the preload `loader_spi.bin` at `0xFE049000`:** three hits,
  `P = 0xFE04BD70`, `0xFE050CB0`, `0xFE0511FC`. A loader stream, not an IDT header; not identified.
- **Window 0 into RAM `0x80000000 + x`:** no measured `0x3D` at any address. The model's
  `0x80000000` holds the word `0x00000400` from the `0x6C` store (E9300 table 3.1), so the halfword is
  `0x0400`, which **fails** the compare. Reusing the `0x6C` target for `0x7B` is therefore ruled out.
- **Window 3 and BK4 itself:** no measured `0x3D` header. BK4 sits at PA `0x04000000` (space 4),
  which no window maps (section 4).

Count: 562 + 3 = 565 candidates, and the check is a 16-bit equality, so the count is the *number of
addresses that would pass the compare*, not the number that the firmware intends. Picking one would
be an invented value [A, rejected].

## 6. Proposed value: none; refusal and the measurement needed

**Refusal [O, derived].** No value for the `0x7B` overlay is derivable from code. The contract needs
(a) a windowed address `P` whose content is the IDT block with halfword `0x003D` at its start, and
(b) a passing gate (section 3). Neither the block location nor its content is in any measured input.
The `0x6C` overlay pattern (a pointer to RAM) does not transfer: RAM at the window-0 target already
holds `0x0400`.

**Measurement that would settle it (each needs its own go-ahead; none is in authorization):**

1. **Retail map-A value of item `0x7B`** (E9297 Q1 extended). If the retail unit holds the same
   sentinel, the retail `CAM_INIT` faults here too, and the captured file is not the gap. This needs
   the unit's own BK4 map-A dump; the internal flash `B:/` is excluded (AGENTS section 2).
2. **Producer of the IDT block:** which firmware path writes or places the block whose first
   halfword is `0x3D`. Ghidra cannot name the caller of `0x002F946C` because no function is defined
   there. Defining it (`create_function`) is a program write not in this brief. An observer-free
   write-watch run on `P` would also need a go-ahead (E9211).
3. **Only after 1 or 2:** the second gate (section 3) for the chosen `P`, read from the guest page
   tables, not inferred.

## 7. Sentinel family scope [O from Ghidra decompile unless marked]

| item | consumer | window table | no-match behaviour | class |
| --- | --- | --- | --- | --- |
| `0x6C` | `FUN_0044C4D0` (caller `FUN_00AC4DE0`, E9297) | `0xCD0960` | log, `ptr = NULL`, `*ptr = 0x400` (**NULL store**, E9297) | A: pointer store |
| `0x7B` | `0x002F9550` (caller `0x002F946C`) | `0xCD0960` | log, `ptr = NULL`, `ldr [ptr]` (**NULL read**, E9300) | B: pointer + u16 compare |
| `0x17C` | `FUN_0035FF5C` (caller `FUN_008C4C8E`) | `0xCD0960` | log `SetCamZitBinAddr`, sets `_DAT_017BD9EC = 0`, **returns** (no memory fault) | A': soft fail; the later assert is `FUN_0035E93C` (`IMG_binMemAddr_is_NULL`, `FUN_00B287B4`, does not return) |
| `0x179` | `FUN_00508A68` (caller `FUN_00B38E38`) | `0xCD0EE0` (all `dst = 0`) | not decoded; same loop shape | C: second table |
| `0x17D` | `FUN_0035E93C` (callers `FUN_008C54B4`, `FUN_008C584A`) | none: `iVar2` (the raw low word) is used directly | not applicable | D: raw value |
| `0x17A` | not identified in this round | not identified | not identified | unknown |

Scope [I]: the overlay family is **not one fix**. A `0x6C`-style pointer overlay fixes class A only.
Class B needs a `0x003D` halfword at the target (section 6). Class A' can fail later, in an assert,
without a memory fault (so its CAM_INIT effect is a different question). Class C needs a dst rule
for `0xCD0EE0`, which the measured data does not give. Class D is a raw value with no window
translation at all.

## 8. Open questions

- **Q1 [U] (decisive, unchanged):** retail value of `0x7B` (and `0x6C`); section 6.1.
- **Q2 [U]:** whether the `0x3D` halfword is the SA version of an IDT block (the reading of section
  2). Needs the block's location and a second measured block to compare.
- **Q3 [U]:** the meaning of walk output bit 2 (section 3). The check reads it as a gate, not a
  decoded attribute.
- **Q4 [U]:** the caller of `0x002F946C` (no Ghidra function there; capstone cannot name callers
  without a full-image scan, which is not done here). Its place in the `CAM_INIT` run is known only
  from the E9300 frame.
- **Q5 [U]:** items `0x17A` and `0x179`'s no-match path (section 7).

## 9. Commands

Static pins (read-only, git-ignored, stdlib only):

```sh
$HOME/qemu-a6700-build/venv/bin/python -I artifacts/a6700-boot/analysis/caminit-overlay/item7b_consumer_check.py
```

Output: 53 `[PASS]` lines and `static checks: ALL PASS`, exit 0 (run at record time). Ghidra queries,
all read-only, on `program=cpapp-b.bin`: `read_memory` (`0x002F946C` 352 bytes; `0x00CD0960` 128
bytes; `0x00CD0EE0` 128 bytes), `disassemble_bytes` (`0x002F946C..0x002F95C4`, ARM decode: rejected,
section 0), `get_functions` (`FUN_005F278C`, `FUN_00605A10`, `FUN_00BCCEDA`, `FUN_0044C4D0`, and
the addresses `0x00508A74`, `0x0035FF64`, `0x0035E958`, which resolve to the named functions in
section 7). Not run: no `create_function`, no `save_program`, no QEMU, no `knowledge_map build`.

## 10. Next boundary

`0x7B` has no code-derivable overlay value. The next step is measurement (section 6), not another
overlay. Any future overlay for `0x7B` must (a) name the block location and its `0x3D` header, (b)
pass the second gate, and (c) use a pinned input SHA. The sentinel family must be scoped per class
(section 7) before any one overlay is generalized.

## 11. Addendum 2026-11-30 (round 2): the producer of the `0x3D` block

Question: who writes the block whose first halfword must be `0x003D` at the address item `0x7B`
points to? Static only. Labels as above; **Ghidra** is the primary tool for every decode claim in this
section, and each claim names the query that answered it.

### 11.1 Tool state, writes, and save status [O]

| Program | Language and mode | Writes made in this round | Saved? |
| --- | --- | --- | --- |
| `/cp/cpapp-b.bin` (shared, the program named `cpapp-b.bin` before round 2) | `ARM:LE:32:v7`, variant ambiguous. Ghidra has **no Thumb mode control** in this server: `disassemble_bytes` decodes the bytes as ARM (verified), and `create_function` has no mode option | `create_function` dry-run only (0x2F946C: success; 0x2F946D: refused; 0x2F9550: "already exists"). A non-dry `disassemble_bytes` (ARM decode) ran in round 1 | **No.** Change token `1795986884919:d3826770:9159809`, `unsaved_changes: true`, modification number unchanged across all reads in round 2. Function count reads 48731 at the start of round 1 and 48734 later. The three extra functions are not identified; `FUN_002f9550` is one (its origin is unconfirmed, and it most likely came from the round-1 ARM listing) |
| `/e9301-cortex/cpapp-b.bin` (my isolated copy, new project folder, `auto_analyze: false`) | `ARM:LE:32:Cortex` (Thumb by default; confirmed by a correct `push {r4,r5,r6,r7,lr}` decode at copy offset `0x1F146C`) | see 11.2 | **No.** `close_program` (name form) then `open_program` (path form) was used. Reopened with base `0` (the base change was unsaved and reverted) |

Mistake disclosed [O]: `set_image_base` on the copy timed out and started Ghidra auto-analysis on the
copy (function count rose to about 38.7k before I closed it). That is a bulk analysis of the copy, not of
the shared program. The shared program is not analyzed by these calls. After reopening, the copy shows
`analyzing: false` and 0 functions, so the copy is a clean base-0 import plus my own functions.

Naming hazard [O]: the name `cpapp-b.bin` is now ambiguous (two programs match). Every call must use the
full project path (`/cp/cpapp-b.bin` or `/e9301-cortex/cpapp-b.bin`). Copy addresses are file offsets
(`VA - 0x108000`), and copy function names are offset-based (copy `FUN_00ac4eda` = VA `0xBCCEDA`, as
the capstone `bl` decode in section 2 predicted).

### 11.2 Functions created, and why [O]

Created only in the copy `/e9301-cortex/cpapp-b.bin`. None in the shared program.

| Copy address (file offset) | VA | Name given | Size | Why |
| --- | --- | --- | --- | --- |
| `0x001F146C` | `0x002F946C` | `e9301_resolver_caller` | 358 B | the caller of the `0x7B` resolver (the decode target) |
| `0x001F1550` | `0x002F9550` | `e9301_resolver_idt_check` | 116 B | the resolver itself |
| `0x003A2F3C` | `0x004AAF3C` | `e9301_init_seq_entry` | 1736 B | the function containing the raw call site `0x004AB2DE`, found by a backward search for a `push {r4-r7,lr}` prologue |
| `0x0031B3A4` | `0x0041B3A4` | `e9301_task_entry_B` | body `0x31B3A4..0x340539` | the entry of the task-table record that holds stack `0x02C48000` (11.5); **decode inconclusive**: the decompile has an empty callee list |

Pre-existing in the copy, not created by me: `FUN_003a2db8` (VA `0x4AADB8`), a CamUser messaging
wrapper, present from the copy's partial auto-analysis. `create_function` at `0x003A2DB8` refused with
"Function already exists" for that reason.

Ghidra refused none of the Thumb creations; the copy accepted them and decompiled them correctly.

### 11.3 Upward chain, with the Ghidra query that answered each step [O]

1. `e9301_resolver_caller` (VA `0x2F946C`): decompile (`get_functions`) shows `FUN_00ac4eda(&DAT_00fa007b)`
   (= VA `0xBCCEDA`, the resource read), `e9301_resolver_idt_check(...)`, then if the result is 1,
   four calls `FUN_00a3d860(0xb6..0xb9, 0x11c79e8, ...)` (= VA `0xB45860`). The `xrefs` field has
   `from 003a32de UNCONDITIONAL_CALL`, so the copy's xref engine confirms the call site.
2. `e9301_init_seq_entry` (VA `0x4AAF3C`): the decompile is an ordered sequence of named init steps,
   each a log string plus a call. The log strings, read from `/cp/cpapp-b.bin` with `read_memory`, are in
   order: `Init_TDL`, `Init_PRC`, `Init_APL`, `Init_DCVP`, `Init_MBL`, `Init_SPC`, `Init_MVS`,
   `Init_LensPre`, `Init_LIF`, `Init_CAIF`, `Init_Lens`, `Init_IsCbList`, `Init_STRB`, `Init_Adam`,
   `Init_Resource E`, `Init_Util S`, `Init_AVDDS`, `Init_ADJ_MAIN`, `Init_BNB_ADJ`, `Init_Adjust`,
   `Init_DevRateCon`, `Init_SyncUtilityUpmImager`, `Init_Util E`, `Init_Infra S`, **CAM_INIT entry**
   (`func_0x009bdf58` = VA `0xAC5F58`), `Init_Detect`, `func_0x006d255c` (= VA `0x7DA55C`),
   **`e9301_resolver_caller`** (VA `0x2F946C`), then `Init_Orient`, `Init_Recognit`, `Init_Infra E`,
   `Init_Biz S`, `SetInitMode`. The `Init_*` strings are the names of CP init phases [I].
3. Callers of `e9301_init_seq_entry`: Ghidra reports none (`callers: []`). A raw scan of the image for
   `bl`/`blx` to VA `0x4AAF3C` finds none (this scan is a byte scan, not a Ghidra query). The only
   reference is a **literal pointer** `0x004AAF3D` at VA `0x00E8F8E4` (a task table, 11.5). So the
   sequence is entered through a function-pointer table, not a direct call.
4. Raw call sites near the resolver (byte scan, Ghidra undefined there): `bl FUN_00AC5F58` at VA
   `0x4AB24C` (after the `Init_Infra S` log, which matches the decompile) and **again at VA `0x4AB2D2`**,
   which returns to `0x4AB2D6`. The dump's frame 5 `0x004AB2D7` is that return address with the Thumb bit
   (E9297 called it "not code"; that statement is **corrected**: it is the return address of the second
   CAM_INIT call). The decompile's pre-resolver list shows one `func_0x009bdf58` call only, so the second
   raw call is not reproduced in the decompile [U]. The klog frame favours the second call as the path
   that ran.

### 11.4 The producer: what the code does and does not show [O, I, U]

- The `0x7B` check runs **after** `Init_Infra S`, CAM_INIT, and `Init_Detect` in the same init sequence
  [O, 11.3 step 2]. Any producer of the `0x3D` block that CAM_INIT needs would have to run before the
  check, which means in the `Init_TDL`...`Init_Detect` span or inside CAM_INIT itself [I].
- No decoded callee writes a halfword `0x003D`. The decompiles that were read (the resolver caller, the
  resolver, `FUN_005F278C`, `FUN_00BCCEDA`, `FUN_00AC5F58`, `FUN_00B27816`, `FUN_00AC47AA`,
  `FUN_00BCCE8C`) do not write the IDT block. `FUN_00B27816` only starts an object (its callees
  `FUN_005FA028` and `FUN_005E2A60` are not decoded here). So **the producer is not identified** [U].
- The block's address is not known. Window row 1 (`dst 0`, the 562 image candidates), row 2
  (`loader_spi.bin`, 3 candidates), and rows 3/4 (identity) remain candidates only. No producer decode
  selects one [U].
- The most plausible class is a **runtime-written RAM block** (window 0 target, `0x80000000+`), written by
  an init step before `0x2F946C` [I]. Nothing measured shows the block in a loaded input.

### 11.5 Task-table observation and its conflict [O, U]

Words at VA `0x00E8F8C0..0x00E8F920` (Ghidra `read_memory`, `/cp/cpapp-b.bin`). Read as 0x24-byte task
records [I, record shape inferred from the entry offsets]: record A starts at VA `0xE8F8C0` with stack
`0x02C46000` and entry `0x004AAF3D` (VA `0xE8F8E4`). Record B starts at VA `0xE8F8E8` with stack
`0x02C48000` and entry `0x0041B3A5` (VA `0xE8F90C`).

- The klog's CAM_INIT stack is `0x02C48000` (E9297), so under this reading CAM_INIT's entry is `0x41B3A5`,
  not the init sequence.
- But the CAM_INIT stack frames contain return addresses into the init sequence (`0x4AB2D7`), so the
  init sequence runs on that stack.
- These two readings conflict. Either the record shape is wrong or the task that runs the init
  sequence is not the one named by the record. The copy's decode of `0x41B3A4` (`e9301_task_entry_B`)
  is inconclusive, so this is **[U]** and not settled here.

### 11.6 Answer to the four questions [O/I/U]

1. **Who calls `0x2F946C`:** the init sequence `e9301_init_seq_entry` (VA `0x4AAF3C`) at raw site
   `0x4AB2DE`, after the second CAM_INIT call and `FUN_007DA55C` (11.3). That sequence is reached through a
   task-table pointer (11.3 step 3, 11.5).
2. **Expected address/region of the `0x3D` block:** not determined. The producer is not identified
   (11.4), so no window row is supported over the others [U].
3. **Exact fix class:** not stated. The fix class depends on the producer, which is unidentified. The
   constraints any input must satisfy are unchanged from section 3: a readable `P` in a window row, the
   `FUN_005F278C` gate (walk returns 0 and output bit 2 clear), and the `u16 0x003D` requirement at `P`.
4. **Bounded runtime observation (NOT run; needs a separate go-ahead):** one opt-in run of the E9300
   overlay configuration (mapB plus the `0x6C` overlay, since the unpatched run stops earlier at
   `0x44C536`). The run must reach `0x2F946C`, which the overlay does. Observe, with a TCG-level observer
   (no gdbstub, E9211), every **store whose low halfword is `0x003D`** whose PC lies in
   `[0x4AAF3C, 0x4AB2DE)` or in the callees of that span, and log `(PC, address, width, value)`. The
   output names the producer PC and the block address `P`. The 45 s bound of E9300 applies. The run does
   not choose any overlay value. Caveat: the `0x7B` sentinel still faults at `0x2F95A6` after the check,
   so the run reveals the block address only if a store happens before that fault.

### 11.7 Corrections to earlier records [O]

- E9297 "`FUN_00AC5F58` has no direct callers": **corrected.** Two raw `bl` call sites (`0x4AB24C`,
  `0x4AB2D2`) exist, both in the init sequence. Ghidra did not see them because the caller is undefined in
  the shared program.
- E9297 "stack frame 5 (`0x004AB2D7`) is not code": **corrected.** It is the return address of the
  `bl` at `0x4AB2D2`.

### 11.8 Checks [O]

`item7b_consumer_check.py` gained 8 pins in this round (raw call bytes at `0x4AB24C`, `0x4AB2D2`,
`0x4AB2DE`; the init-sequence prologue at `0x4AAF3C`; the task-table words at `0xE8F8E4`, `0xE8F8F0`,
`0xE8F90C`; and the `Init_Detect` string). Output: 62 `[PASS]`, `static checks: ALL PASS`, exit 0.
Git-ignored under `artifacts/`; not committed.

### 11.9 State at the end of round 2 [O]

- Shared `/cp/cpapp-b.bin`: unchanged by round 2 (token `9159809`, `unsaved_changes: true`, not saved).
- Copy `/e9301-cortex/cpapp-b.bin`: holds the four functions of 11.2, unsaved, base `0`. It exists only in
  the Ghidra project. Its save state was not changed, and it can be closed or deleted by the owner.
- `docs/evidence/` gained this addendum only. No commit, no map registration, no QEMU run, no AP-side
  file touched. The tracked `emulators/qemu-a6700/hw/arm/sony-a6700.c` change visible at the start of
  round 1 is no longer in `git status`; this round did not edit it.

### 11.10 Next boundary

Decide the observation in 11.6 item 4 (a separate go-ahead). Until it runs, the producer and the block
address stay unknown, and no overlay for `0x7B` should be built. A second static step, if wanted, is to
resolve the task-record conflict in 11.5 (decode the task entry `0x41B3A4` properly).

### 11.11 Correction: the shared program's state before round 2 and the cleanup (2026-11-30) [O]

Corrects 11.1 and 11.9. The shared program `/cp/cpapp-b.bin` was not in a "saved plus my debris"
state when round 2 began. Its in-memory state was an analysis session with base `0x00108000` and
48731 functions (read by the first `list_open_programs` of round 1, before my dry runs). Its
change token then was unsaved. The round-1 debris was limited to my ARM-mode `disassemble_bytes`
listing and possibly `FUN_002f9550`; the dry runs wrote nothing. The 48731-function state is **not**
mine, and I did not identify who created it.

Part A cleanup, as run in round 3 (`close_program` with `save: false`, then `open_program`):

| State | Before (round 2 end) | After (round 3 cleanup) |
| --- | --- | --- |
| Base | `0x00108000` | `0x00000000` |
| Function count | 48734 | 0 (`analyzed: false`) |
| Change token | `1795986884919:d3826770:9159809`, unsaved | `1795986884919:ebd8071b:3`, `unsaved_changes: false` |
| `saved_time` | `1795986884919` | `1795986884919` (same saved file) |

**Mistake [O]:** `close_program` with `save: false` discarded **all** unsaved in-memory state, not only
my debris. The reopened program is the saved state: a raw import with no analysis. `dry_run` is not
supported for `close_program`, so the discard could not be previewed, and I did not check the state
before discarding it. The 48731-function state cannot be recovered from the server. Restoring it needs
`set_image_base 0x108000` plus full auto-analysis (bulk; unsaved). That work is not done: it needs an
explicit go-ahead. The renames and labels that the previous session may have made are unknown and
cannot be restored.

Isolated copy `/e9301-cortex/cpapp-b.bin`: its auto-analysis reached 5318 functions after the earlier
`create_function`. It was closed with `save: false` (`analyzing: false` before the close). It remains in
the project as an unsaved import.

### 11.12 Section 11 cross-check and scope of the non-correction [O]

The raw-byte facts in 11.3 (call sites `0x4AB24C`, `0x4AB2D2`, `0x4AB2DE`) and the task-table reading in
11.5 do not depend on the discarded state. They rest on the image bytes and the pinned checks.

# 12. Store-trace run on the E9300 overlay configuration (2026-11-30)

Goal: one bounded run that records every guest store of a value whose low halfword is `0x003D`
while the init-sequence span `[0x4AAF3C, 0x4AB2DE)` or its callees run. The run tests whether the
producer of the IDT block runs before the `0x7B` check, and where it writes.

Labels: **[O]** observed in the receipt, the log, or the image bytes; **[I]** inference; **[A]** choice;
**[U]** unknown; **[O-neg]** negative observation.

## 12.1 Build decision and lock [O]

No QEMU rebuild was made. The snapshot binary `qemu-system-aarch64-226a2520` (E9299/E9300, the binary
the E9300 overlay runs used) already supports QEMU TCG plugins (`-plugin help` lists `file=`). So the
observer is a **TCG plugin** loaded with `-plugin`, built against the QEMU 10 plugin header (API v4)
in `$HOME/qemu-a6700-build/qemu-10.0.0/include/qemu/`. No source of QEMU was changed, and no shared build
lock was needed. Before the run, `ps` showed no builds of mine. Two processes of another agent were
running (a `unittest` for `test_a6700_cp_svc909a` and a `qemu-system-aarch64-4ba003a6` run). I did not
touch them. The branch was `feat/a6700-post935-dev`. Nothing was committed or pushed.

## 12.2 Observer design [O]

Source: `tools/research/qemu_plugins/cp_store_trace.c` (new, untracked). Built with
`clang -bundle -undefined dynamic_lookup -fPIC -O2 -I<qemu>/include/qemu` plus the glib cflags
(`${=GF}` under zsh) into `artifacts/a6700-boot/qemu-snapshots/cp_store_trace.so`.

- **Window in time, which covers callees.** At translation time the plugin checks each instruction's
  virtual address. At `lo = 0x4AAF3C` a per-vCPU exec callback sets `in_window[vcpu] = 1`. At
  `hi = 0x4AB2DE` (the call to the resolver caller) a second callback clears it. Every instruction the
  vCPU executes between the two is "in the span", including the callees (the image has no reliable
  function ranges here, see 11.2).
- **Store filter.** A memory callback on every instruction (`QEMU_PLUGIN_MEM_W`, no register reads)
  calls `qemu_plugin_mem_is_store`. It reads the stored value with `qemu_plugin_mem_get_value` (QEMU 10
  reports the value for stores). It logs the event when the low 16 bits equal `val = 0x003D`. For byte
  stores it requires the whole value to equal `0x3D`.
- **Output.** One line per matching store: `HIT in=<0|1> vcpu pc addr width value`. `WINDOW enter/leave`
  lines and `SUMMARY` lines at exit (QEMU atexit callback). Lines for stores outside the window are capped
  at `maxlog=200`; the counts are kept in full.
- **Observer-free.** No gdbstub, no breakpoint, no guest memory write. The plugin reads values QEMU has
  already computed.

## 12.3 Wrapper and command [O]

`artifacts/a6700-boot/qemu-snapshots/cp_store_trace_wrap.sh` (sha256 `66f8009e...c64d6`) is a shell
wrapper that `exec`s the pinned binary with `-plugin "file=<cp_store_trace.so>,out=<rundir>/store-trace.log,lo=4aaf3c,hi=4ab2de,val=3d,maxlog=200"`
ahead of the runner's arguments. The runner takes `QBIN` from the environment, so the wrapper needs no
change to the runner. The runner recorded the wrapper hash as `qemu_sha256`; the binary hash is in 12.4.

```sh
A=artifacts/a6700-boot; R=$PWD/$A/analysis/run-7b-store-trace-01; W=$PWD/$A/qemu-snapshots/cp_store_trace_wrap.sh
QBIN=$W $HOME/qemu-a6700-build/venv/bin/python -m tools.research.a6700_cp_run $R \
  --loader-exec --pcie-ep-respond --cp-timer-irq --cp-dma-window --cp-aif-window --cp-aif-window2 \
  --cp-aif-family 9 --cp-f348-window --cp-zpd-window --cp-camtdl-window --cp-tdlaif-ports 3 --cp-camtdl-ports 5 \
  --preload 0x9a08e00=$PWD/$A/cp-fw/DmmCfg.bin --preload 0xfe040050=$PWD/$A/analysis/cp-loader-exec/rec-table.bin \
  --preload 0xfe048800=$PWD/$A/analysis/cp-loader-exec/bksb.bin --preload 0xfe049000=$PWD/$A/cp-fw/loader_spi.bin \
  --preload 0xfe080000=$PWD/$A/cp-fw/MIS.bin \
  --cp-backup-overlay $PWD/$A/analysis/caminit-overlay/Backup-caminit-overlay-mapB.bin \
  --cp-backup-overlay-sha256 ccb63c7bca11770f044934ccb52692bdc3df49598b6d62ba2d052933e867144e \
  --cores 4 --timeout 180 --no-hmp-sample --mmio-stop off --dump-klog --dump-after 20
```

The flags are the E9300 `run-caminit-03-ovl-mapb` set (its `summary.json` command and section 3). The
bound is `--timeout 180` (seconds, wall). The run exited with status `0`, verdict `exited`, and
`stop: write addr=0xf3410158 pc=0x0076ca86` (the same first `UNMAPPED` line that E9300 recorded, the run
continued under `--mmio-stop off`). The run was not repeated.

## 12.4 Receipt [O]

Run dir `artifacts/a6700-boot/analysis/run-7b-store-trace-01/` (fresh; git-ignored). Files: `summary.json`,
`store-trace.log`, `klog.bin`, `klog.strings.txt`, `boottime.*`, `ram80000000.*`, `cp-uart.log`,
`stdout.log`, `stderr.log`.

| Item | sha256 |
| --- | --- |
| QEMU binary (real, `226a2520`, E9299/E9300) | `226a2520c8f78dfb1d9dc206b1678d217a29d25f9a6b2ea60ad6510e1983b9b1` |
| Wrapper `cp_store_trace_wrap.sh` (`QBIN` of the run) | `66f8009e09b3480ae64d5bedd3c1eefe6eeee7fbe33566286c1799f49d9c64d6` |
| Plugin `cp_store_trace.so` | `c4e744ee2f06077e7f7281aeee54ae0a9d8386b5764a5c107d706b5b119b5b06` |
| CP image `cpapp-b.bin` | `61b7fe5c0ce227ea865d799b81fe77ae359b7c5dcd39d13c9c2241d9cad23559` |
| Overlay `Backup-caminit-overlay-mapB.bin` (pinned) | `ccb63c7bca11770f044934ccb52692bdc3df49598b6d62ba2d052933e867144e` |
| `store-trace.log` | `125234b2da3363886c171bfd23d3d9e39555b039acbea4217b88c20a6913ba7b` |
| `summary.json` | `55caa0c6d45a0c59c79a7c59fff230587d89a960b40af35680cd49938acee0a4` |

Klog [O] (`klog.strings.txt`, the same as E9300 run 03): `Running Task: CAM_INIT (tid:0x0000009a)`,
`cause: 4(data abort)`, `translation fault, page (DFSR: 0x00000007, DFAR: 0x00000000)`, and the register
dump `pc: 0x002f95a6`, `lr: 0x002f9591`. So the run reproduces E9300 run 03: the abort is the NULL read
inside the `0x7B` resolver. Reaching it proves that `0x2F946C` and `0x2F9550` run in this run.

Plugin log [O] (`store-trace.log`, 258 lines: 1 config, 2 `WINDOW` lines, 53 in-window hits, 50186
outside-window hits, of which 200 lines are logged, and the summary):

- `WINDOW enter vcpu=2` and `WINDOW leave vcpu=2`, once each. The span `[0x4AAF3C, 0x4AB2DE)` ran on vCPU 2,
  and the window closed before the resolver caller ran. Because `leave` is logged at the call to
  `0x2F946C`, the producer window precedes the check.
- In-window stores: 469 248. In-window hits: **53**. Byte hits (`width 1`, value `0x3D`): 2, both on the
  stack. Word hits: 51.
- **48 of 53 hits** are in `0x02C48000..0x02C4A000`, the stack of CAM_INIT (klog stack `0x2000 @ 0x02c48000`).
  These are the task's own locals, not candidate blocks.
- **5 non-stack in-window hits**, the only candidates:

| # | PC | Address | Width | Value | Window row for `P` (if `V = 0x8_<addr>`) |
| --- | --- | --- | --- | --- | --- |
| 1 | `0x006122A4` | `0x036109D8` | 4 | `0x000D003D` | row 1 (`dst 0`) |
| 2 | `0x00C0012E` | `0x022D66E8` | 4 | `0x0000003D` | row 1 |
| 3 | `0x00C00130` | `0x022B4D1C` | 4 | `0x0000003D` | row 1 |
| 4 | `0x00C00DB4` | `0x022CF2C0` | 4 | `0x0000003D` | row 1 |
| 5 | `0x00C0016C` | `0x022B3AF4` | 4 | `0x0000003D` | row 1 |

All five are on vCPU 2, inside the window. None is in row 0 (`0x80000000`), row 2 (`0xFE000000`), or row 3
(`0xFE800000`). Row 2 (`loader_spi.bin`) has no in-window store at all. Hits 2 to 5 write the exact word
`0x3D`, so the bytes at each address are `3D 00 00 00`, the first halfword the check tests. Hit 1 writes
`0x000D003D`, whose halfword is also `0x003D`.

## 12.5 Outcome, classified [O-positive, with the caveats of 12.6]

The result is outcome (i): hits exist. The producer PCs and the block addresses are **measured** as
candidates. What the run does not measure:

- **Persistence.** Whether the value at each address is still `0x3D` when the resolver reads it at
  `0x2F95B2`. The run logs stores of `0x3D`, not later overwrites, and it dumps no memory at check time.
- **Identity.** Which of the five is the IDT block. Only one structure can satisfy `P` for `0x7B`; the
  run cannot say which. Hit 1 is a single word `0x000D003D` at a different PC from the other four.
- **The check did not read any candidate.** `V = -1` faults at `0x2F95A6` before `P` exists. So this
  run does not show whether a candidate passes the check.

## 12.6 Interpretation [I, with [A] marked]

- **Producer PCs [I].** The four `0x00C00xxx` stores (hits 2 to 5) come from the code around `0x00C0012E`
  to `0x00C00DB4`. The stock run aborted at `0x00C0135E` in `INIT1` (E9300 run 00), which is in the same code
  area. So this is plausibly a boot-time routine that writes header words of runtime tables. The fifth hit
  (`0x006122A4`) is the only store of a `0x000D` high half, so it is a different producer. Neither is
  named as a function: the shared program's Ghidra analysis was discarded (11.11), and the isolated copy
  would need Thumb decoding that is not in place.
- **Block region [I].** The candidates sit at `0x022B…`–`0x022D…` and `0x0361…`. That is the CP's low DRAM
  (the CAM_INIT stack is `0x02C48000`), not the `0x80000000` RAM of the `0x6C` overlay. So the block, if it
  is the candidate, is reached through **window row 1** (`dst 0`, space `0x8_00000000`). Row 0 is ruled out
  by measurement, and row 2 (the 3 `loader_spi` hits) is ruled out for the in-window producer.
- **Fix class [I].** The emulator input for `0x7B` is therefore a **runtime-written CP DRAM block**, not a
  BK4 static value. A static BK4 overlay cannot carry it, because the value must be stored by the
  producer before the check. The input the emulator must supply is the producer's store, or the same
  store-order contract, which the emulator already executes when the producer runs. This is more
  informative than the earlier refusal: the block is produced inside the modelled run, so the missing
  value is a **runtime** contract, not an unobserved BK4 constant.
- **Overlay candidate [A].** A test overlay would set `V = 0x8_022B3AF4` (hit 5, the last store before the
  resolver) and need the second gate (walk and bit 2 of `FUN_005F278C`), which is unmeasured for CP DRAM.
  This is a choice among five measured addresses, not a derivation, and it is **not run here**.

## 12.7 Negative observations [O-neg]

- **Not seen:** any `0x003D` halfword store (width 2) inside the window. All in-window hits are 4-byte or
  1-byte or 8-byte writes that contain `0x3D` in their low half.
- **Not seen:** any `0x003D` store to row 0 (`0x80000000`) in the window. That is consistent with the
  `0x6C` overlay's RAM (`0x80000000`, which holds `0x0400`) not being the `0x7B` block.
- **Not seen:** any store with low halfword `0x003D` outside the window that writes into the `0x022…`/`0x036…`
  candidates. The out-of-window count (50186) was not recorded per address, so this is not established.

## 12.8 Limits [O]

- One run, one seed, one vCPU (vCPU 2) inside the window. No second run. The result is a measured
  candidate, not a repeated one.
- The observer filters by value, not by structure. A word `0x3D` may be an unrelated field. The five
  candidates are measured stores of the right value, not proven block headers.
- The window is time-based: it covers all code run on vCPU 2 between entry and the call to `0x2F946C`.
  Stores by other vCPUs are not in the window (they are logged only as out-of-window hits).
- The model's CP DRAM and its MMU are not validated here (the second gate is open, E9297 section 6).
- `--mmio-stop off` continued the run past the `UNMAPPED` write at `0x0076CA86` (E9300 section 3).

## 12.9 Next boundary [O/A]

Any overlay for `0x7B` needs a separate go-ahead, with the second gate checked (walk and bit 2 for the
chosen address), and it should test one candidate. The next static step is to name the producer PCs:
`Ghidra` decode of `0x006122A4` and `0x00C00xxx` needs the shared program's analysis, which is currently
discarded (11.11). Restoring it (`set_image_base 0x108000` plus full analysis) is bulk and needs an explicit
go-ahead.

## 12.10 Checks [O]

`item7b_consumer_check.py` gained the section-12 pins: the plugin sha, the wrapper sha, 53 in-window hits, 5
non-stack hits with the `0x006122A4 -> 0x036109D8` candidate, one window enter and one leave, and the klog
`pc: 0x002f95a6` with `DFSR 0x7`. Output: 69 `[PASS]` lines, `static checks: ALL PASS`, exit 0.

### 11.13 Restore of the shared program (2026-11-30; numbered 11.13 because 11.12 is the cross-check above) [O]

**What was lost.** Section 11.11: the Part A cleanup (`close_program` with `save: false`, then
`open_program`) discarded the shared `/cp/cpapp-b.bin` program's unsaved in-memory analysis. That
analysis had base `0x00108000` and 48731-48734 functions and was not mine.

**What was restored** (all on `127.0.0.1:8089`, program `/cp/cpapp-b.bin`; writable mode confirmed by a
successful `save_program`). This bulk action was explicitly authorized.

| Step | Call | Result |
| --- | --- | --- |
| 1 | `set_image_base(address=0x00108000)` | the HTTP POST timed out, but the base changed from `0x00000000` to `0x00108000` and auto-analysis started [O: `get_metadata`, `analysis_status`] |
| 2 | `analysis_status` polls, about 8 min wall | the function count rose 853 -> 31512 -> 36978 -> 40574 -> 45070 -> 48704 -> 48721, then `analyzing: false` |
| 3 | `save_program()` | `{"success": true, "saved": true, "message": "Program saved successfully"}` |

**Final program state** [O: `get_metadata`, `get_change_token`]:

- Base `0x00108000`, language `ARM:LE:32:v7`, function count **48721** (the pre-loss class was 48731-48734;
  the 10-13 function difference is not reconciled, and the earlier figure included the extra functions that
  my round-1 listing and another session added [U]).
- Change token `1796054278861:ebd8071b:9158389`, `unsaved_changes: **false**`, `saved_time:
  1796054278861` (epoch ms; the pre-loss saved_time was `1795986884919`).
- The save persists the analysis, so a future `close_program` cannot discard it again.

**Spot-checks against known pins** [O]:

| Pin | Expected (source) | Restored program |
| --- | --- | --- |
| `FUN_0076CA60` exists, with the E9291 method-A store `str.w r5,[r4,#0x158]` at `0x0076CA86` | E9291 section 4.2, E9272 | function `0076CA60..0076CA8B` (44 B); listing at `0x0076CA86` is `str.w r5,[r4,#0x158]` |
| `FUN_00773C9A` stores the `DdxAif` vptr at `+0x1F0` and `+0x218` | E9272 section 4.2 | `0x00773D70 str.w r0,[r4,#0x1f0]`, `0x00773D7C str.w r0,[r4,#0x218]`; `r0 = 0xD342C4 + 8 = 0xD342CC` from `movw/movt` plus `adds r0,#8` at `0x00773D68` |
| vtable slot 0 at `0xD342CC` | E9272: `0x0076C0A9` | `read_memory 0x00D342CC` = `A9 C0 76 00` = `0x0076C0A9` |
| `FUN_00BCCEDA` exists (the BK4 resource read) | E9297 | function `00BCCEDA..00BCCF2D` (84 B) |
| Resolver span `0x002F946C` | undefined before the loss (E9300 section 5) | **still undefined** (`Function not found`). The analysis reproduced the prior state: the shared program decodes the span as ARM, so a Thumb function is not created. The Thumb decode remains the capstone listing of section 2 [I, unchanged] |

**Scratch import.** `/e9301-cortex/cpapp-b.bin` is still listed by `list_project_files` (folders
`/cp`, `/e9301-cortex`). The MCP API exposes **no delete-program tool** (the searches for "delete
program" and "remove import" return function, tag, bookmark, property and option tools only), so the import
was **not removed**. The owner can delete the `/e9301-cortex` folder in the Ghidra GUI. The copy's content
is reproducible: it is a raw `ARM:LE:32:Cortex` import of the same image at base 0.

**Not done in this round:** no QEMU run, no camera access, no commit, no map registration, and no other
program on the server was written. Only `/cp/cpapp-b.bin` was written, and it was saved.

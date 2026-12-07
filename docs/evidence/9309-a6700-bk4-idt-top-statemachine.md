# E9309 - A6700 BK4 item `0x00FA007B`: the IDT TOP state machine consumes the `0x003D` block and never produces it

Date: 2026-11-30. Static analysis only: read-only Ghidra queries plus the explicitly authorized TMode
context and function creation on the shared `/cp/cpapp-b.bin` (`127.0.0.1:8089`), byte scans of the
pinned inputs, and one git-ignored check script extended (`artifacts/a6700-boot/analysis/caminit-overlay/item7b_consumer_check.py`,
397 `[PASS]`, exit 0). No QEMU run, no camera, USB, SD, `/dev/mem`, or service mode. No map
registration, no shared doc, no commit; this record is left **untracked** for the owner.

Labels: **[O]** observed (a Ghidra listing/decompile, a pinned file byte, a measured log line);
**[I]** inference from [O]; **[A]** assumption or chosen value; **[U]** unknown.

Builds on [E9308](9308-a6700-bk4-idt-sa-init.md) (measurement M4 of its section 11 is this round),
[E9301](9301-a6700-bk4-item-7b-consumer.md) (the `0x7B` consumer contract, the window table, the
section 11.3 init-sequence order) and [E9306](9306-a6700-bk4-idt-block-discriminate.md) (the five
`0x003D` producer candidates, all rejected).

## Summary

- **What this round decoded.** The IDT TOP block `VA 0x002F95E0..0x002F99B1` is a **four-state command
  dispatcher with a version gate**, not an imaging path: `IdtTopSetStateCommand` (`0x2F9634`),
  `IdtTopLogStateError` (`0x2F95E0`), `IdtTopGetCapAspect` (`0x2F9844`), `IdtTopAdvanceYcRing`
  (`0x2F9890`), `IdtTopTranslateYcAddress` (`0x2F9908`) [O].
- **The `0x003D` block is an input, not an output.** `IdtTopSetStateCommand` refuses every command with
  `[IDT]: IDT : TOP IDT_SA_MODE_NG` unless the global gate `0x17AF0D8 == 1`, and the **only writer** of
  that gate in the whole image is the `0x7B` check result (`str r0,[r1]` at `0x2F94AC` inside
  `IdtTopSaVersionInitCaller`, `0x2F946C`) [O]. The state machine therefore cannot produce the block:
  it is gated *by* the block.
- **No code path in the span computes or stores `u16 0x003D`.** All six decoded bodies contain no
  `0x3D` byte; inside the whole IDT span `0x270000..0x2FA000` the only instruction that compares
  against `0x3D` is the resolver's own `cmp r1,#0x3D` at `0x2F95B6` [O].
- **The checked pointer `P` is the only use of the value.** The 32-bit word read at `P` is cached at
  `0x17AF0E0` and read back only by `IdtTopBuildStatus` (`0x85495E`), which packs it as status bytes
  `0..3`; no decision reads it [O]. The decision is the 16-bit equality, and its single consumer is
  the gate [O/I].
- **Same table, same task, different role.** `IdtTopTranslateYcAddress` walks the **same** `0xCD0960`
  window table and calls the **same** `FUN_005F278C` gate as the `0x7B` resolver, for descriptor
  addresses taken from IDT work records [O]. So `V` being an external 64-bit window address is the
  IDT module's normal address convention, not an anomaly.
- **Fix class (labelled derivation, no value chosen).** The emulator must supply **two** things: a
  BK4 item `0x7B` value inside a window range, and the object that value resolves to — either a
  **mapped SA/peripheral page** whose low halfword is the SA version (`0xF3590000` is reachable through
  row 0 with `V = 0x5_73590000`, E9308 section 6's residual, now grounded in the SA register block
  that this image programs at 102 `movt #0xF359` sites), or a **CP DRAM block** already carrying
  `0x003D`. Which of the two is real is **[U]**; no measurement selects it, and no `V` is chosen.

## 0. Tool state, the TMode writes made, and what is now saved [O]

`/run_script_inline` is enabled on `127.0.0.1:8089` and was used for every decode below. The shared
program `/cp/cpapp-b.bin` was written **only** in the ways this round's brief authorizes: TMode context
on three byte ranges, the disassembly of those ranges, and three function creations. It was then saved.

| Item | Before this round | After this round |
| --- | --- | --- |
| base / language | `0x00108000`, `ARM:LE:32:v7` (variant `v7`, ambiguous) | unchanged |
| function count | 48721 | **48724** |
| change token | `1796054278861:83c207be:3`, `unsaved_changes: false` | **`1796058712823:83c207be:577`, `unsaved_changes: false`** |
| saved_time | `1796054278861` | `1796058712823` |

Writes made, in order [O]:

1. `disassemble` of `0x2F95E0..0x2F95FA` (8 Thumb instructions). This ran with **no** explicit context
   write and still produced the correct Thumb listing, so `TMode` was already 1 there (most plausibly
   left by the analysis that created the neighbouring Thumb functions); why it was 1 at `0x2F95E0` but
   0 at `0x2F946C`/`0x2F9550` is **[U]**. After the later writes, `getRegisterValue(TMode)` reports the
   "set" sentinel at `0x2F95E0`, `0x2F946C`, `0x2F9550` and `0x2F9634`, and `0` at `0x2F97CA`.
2. `disassemble` at `0x2F946C` and `0x2F9550` with no context set: both decoded as **ARM garbage**
   (`swige 0x3b5f0`, `swige 0x2b5b0`) — the documented ARM-vs-Thumb limitation of E9301/E9308 [O].
3. `clearListing` of `0x2F946C..0x2F954F` and `0x2F9550..0x2F95D7` (removes the two bogus ARM
   instructions; both ranges were undefined before them).
4. `ProgramContext.setRegisterValue(start, end, new RegisterValue(TMode, 1))` over `0x2F946C..0x2F954F`
   and `0x2F9550..0x2F95D7` (TMode=1).
5. `disassemble` of `0x2F946C..0x2F954F` (82 instructions) and `0x2F9550..0x2F95C2` (41 instructions);
   the listings (section 3) match the capstone decode of the same bytes instruction for instruction.
6. `createFunction`: `IdtTopSaVersionInitCaller` `0x2F946C` (body `0x2F946C..0x2F9527`, 188 B),
   `IdtTopCheckSaVersion` `0x2F9550` (body `0x2F9550..0x2F95C3`, 116 B), `IdtTopLogStateError`
   `0x2F95E0` (body `0x2F95E0..0x2F95F9`, 26 B).
7. `clearListing` of `0x2F9528..0x2F954F` (the failure-path format string, which step 5 had decoded as
   instructions because the linear sweep ran past the `b.w` at `0x2F9524`).
8. `save_program` -> `{"saved": true}`.

The four functions the analysis had already defined in the span (`FUN_002f9634` `0x2F9634..0x2F97C9`
6, `FUN_002f9844` `0x2F9844..0x2F986D`, `FUN_002f9890` `0x2F9890..0x2F98E3`, `FUN_002f9908`
`0x2F9908..0x2F99B1`) were **not** created, renamed, or re-analysed by me; they were read and
decompiled [O]. Their names are still `FUN_...`; the descriptive names used in this record are mine and
exist only in the prose, not in the program [O].

Tool limitation observed [O], recorded because it changed the method: `run_script_inline` accepts
**statements only** (no class, no imports; `run_script_inline` of a full `extends GhidraScript` class
returns `ClassNotFoundException`). A compile failure also surfaces as `ClassNotFoundException`, so
"script failed to compile" and "class not found" are indistinguishable from the response. The
`ProgramContext.setRegisterValue(Register, Address, Address, BigInteger)` overload did not compile in
this server; the `setRegisterValue(Address, Address, RegisterValue)` overload worked. Every script
edit was therefore kept small and its console output checked before the next step.

Ghidra's **reference table does not see the register-indirect stores** this record relies on: the write
of the gate at `0x2F94AC` is `str r0,[r1]` with `r1` built by `movw/movt`, and the tables at `0xD578BC`
/ `0xD578FC` are indexed by register. `getReferencesTo` reports 0 refs for `0x17AF0E8`, `0xD578BC` and
`0xD578FC` [O]. The ownership claims below therefore rest on **byte scans** of the pinned image, as in
E9306/E9308, and every byte is pinned in the check script.

## 1. Inputs and identities

| Input | Identity | Role |
| --- | --- | --- |
| `artifacts/a6700-boot/cp-fw/cpapp-b.bin` | `61b7fe5c0ce227ea865d799b81fe77ae359b7c5dcd39d13c9c2241d9cad23559` | CP image, flat base `0x00108000`; Ghidra `/cp/cpapp-b.bin` |
| `artifacts/a6700-boot/cp-fw/DmmCfg.bin` | `c1d7f0aa9032d4db816195985a15749970586a489b36a8ad43c335e54fba65cd` | preloaded at `0x09A08E00` by the E9300 configuration; candidate scan in section 6 |
| `artifacts/a6700-boot/cp-fw/loader_spi.bin` | `314d372d0d2b9883c3b9dc04b40389edb3100e6d5ef529633cc427c3d0cab72e` | preload at `0xFE049000`; 3 `0x3D` hits (E9301) |
| `artifacts/a6700-boot/analysis/run-7b-store-trace-01/store-trace.log` | `125234b2da3363886c171bfd23d3d9e39555b039acbea4217b88c20a6913ba7b` | E9301 section 12 receipt; **not** re-run here |
| `artifacts/a6700-boot/analysis/run-7b-dumpmem-01/*` | E9306 section 12.3 | the CAM_INIT-stop dump; **not** re-run here |

Address convention: Ghidra address = file offset + `0x108000` = VA [O].

## 2. The span, function by function [O]

| VA range | size | how it was obtained | what it is |
| --- | --- | --- | --- |
| `0x2F946C..0x2F9527` | 188 B | **created by me** (section 0) | `IdtTopSaVersionInitCaller` - resets state, reads BK4 `0x7B`, calls the resolver, stores the gate |
| `0x2F9550..0x2F95C3` | 116 B | **created by me** | `IdtTopCheckSaVersion` - the `0x7B` resolver (E9301 section 2, now in-program) |
| `0x2F95E0..0x2F95F9` | 26 B | **created by me** | `IdtTopLogStateError` - tail-call logger for state/command |
| `0x2F9634..0x2F97C9` | 406 B | pre-existing `FUN_002f9634` | `IdtTopSetStateCommand(command)` - the state machine |
| `0x2F9844..0x2F986D` | 42 B | pre-existing `FUN_002f9844` | `IdtTopGetCapAspect(aspect, ctx)` |
| `0x2F9890..0x2F98E3` | 84 B | pre-existing `FUN_002f9890` | `IdtTopAdvanceYcRing(rec, delta)` |
| `0x2F9908..0x2F99B1` | 170 B | pre-existing `FUN_002f9908` | `IdtTopTranslateYcAddress(rec)` - window translate + `0x5F278C` gate |

The brief named `0x002F95F0` as the TMode-set point. `0x2F95F0` is the second halfword of
`movt r0,#0x17A` (`0x2F95EE..0x2F95F1`) inside the logger stub; the enclosing function entry is
`0x002F95E0` [O]. The unresolved Thumb entries in the span were `0x2F946C` and `0x2F9550` [O].

## 3. Decode

### 3.1 `IdtTopSaVersionInitCaller` (`0x2F946C`) [O, Ghidra listing + decompile]

```text
2f946c  push {r4,r5,r6,r7,lr} ; add r7,sp,#0xc ; push {r8,r9,r11}
2f9474  bl 0x008550AC                     ; helper(0x015B64E8, 0x2060) via the thunk 0x612934 - effect [U]
2f9478  movw r0,#0xF0DC ; movs r1,#0 ; movt r0,#0x17A
2f9482  str r1,[r0]                       ; state (0x17AF0DC) := 0
2f9484  bl 0x00855164                     ; b.w 0x00B27816(0x017B1188) - start a CAM object (E9301 11.4)
2f9488  bl 0x00796294
2f948c  bl 0x0079A480
2f9490  movs r0,#0x7b ; movt r0,#0xfa      ; resource 0x00FA007B
2f9496  bl 0x00BCCEDA                     ; (r0:r1) = V  (the BK4 read of E9297)
2f949a  mov r5,r0 ; mov r4,r1
2f949e  bl 0x002F9550                     ; IdtTopCheckSaVersion(V)
2f94a2  movw r1,#0xF0D8 ; movt r1,#0x17A
2f94ac  str r0,[r1]                       ; mode gate (0x17AF0D8) := result  (THE ONLY WRITER)
2f94ae  bne 0x002F950C                     ; result != 1 -> failure path
        ... success: 4 BK4 writes 0xB6..0xB9 (pointers 0x11C79E8 / 0x11C79F4 / 0x11C79FE),
            3 calls, then b.w 0x008552E8, which registers 8 vectors (0x7989EC..0x798A94 with
            0x855170..0x8552A5) and calls 0x5D8C0C with 0x6C..0x71, tail 0x5223A0(0x72)
2f950c  adr r0,"[IDT]: IDT : Init NG : address = %llx" ; log(V)
2f9524  b.w 0x00B28796(6,0,7)             ; fail-closed tail
```

### 3.2 `IdtTopCheckSaVersion` (`0x2F9550`) [O, matches E9301 section 2 instruction for instruction]

Behavioral contract of `IdtTopCheckSaVersion(vLo, vHi)` (from Ghidra decompile):

- Scans the 4-entry window table at `0x00CD0960` (stride `0x20`) for `src <= v < src + len`.
- On match: computes `out = v - src + dst` (`ldrd dst` at `+0x08`). If the high word of `out != 0` (`beq 0x2F95BE` fails), falls through to `p = 0`; otherwise calls `p = FUN_005f278c(out)` (second gate).
- On miss: logs `FUN_001531a0(vLo, vHi, "idt_top_check_sa_version", 3)` and sets `p = 0`.
- Dereferences `p`: caches `*(u32 *)p` into `_DAT_017af0e0` and returns `(*(u16 *)p == 0x3d)` (the functional requirement).

### 3.3 `IdtTopLogStateError` (`0x2F95E0`) [O]

```c
void IdtTopLogStateError(void) {
  log("[IDT]: IDT : TOP STATE ERROR, state = %d, command = %d ",
      _DAT_017af0dc /*state*/, _DAT_017af0e4 /*command*/);
}
```

It is the `0x2F95E1` entry that fills **8 of the 16** handler-table slots (the invalid transitions) [O].

### 3.4 `IdtTopSetStateCommand` (`0x2F9634`) [O, decompiled]

Behavioral contract of `IdtTopSetStateCommand(command)` (from Ghidra decompile):

- **Mode gate:** Checks `_DAT_017af0d8 == 1`. If not `1`, logs `"[IDT]: IDT : TOP IDT_SA_MODE_NG, state = %d command = %d "` (with `state = _DAT_017af0dc`, `command`) and returns `4`.
- **Command validation & semaphore:**
  - `command == 2` or `3` (`(command | 1) == 3`): acquires async semaphore via `FUN_00557028(0x60522, 30000)`.
  - `command == 0` or `1` (`(command | 1) == 1`): acquires sync semaphore via `FUN_00557028(0x60522, 0)`.
  - Any other command logs `"TOP Invalid Command"` and returns `3`.
  - If semaphore acquire returns non-zero, logs sync/async sem error and returns `1` or `4`.
- **Transition table & handlers:** Reads `old = _DAT_017af0dc`, looks up `next = *(int *)(old * 0x10 + 0xD578BC + command * 4)`, and writes `_DAT_017af0e4 = command`.
  - If `next == -1`: logs `"TOP Command Warning"`, releases semaphore, returns `2`.
  - If `next == -2`: logs `"TOP Command Error"`, releases semaphore, returns `3`.
  - Otherwise invokes entry handler `(*(code **)(0x00D578FC + old * 0x10 + command * 4))()` (`PTR_FUN_00854708_1_00d578fc`), invokes optional callback `cb = *(code **)(old * 0x10 + 0x17AF0E8 + command * 4)` if non-null, updates `_DAT_017af0dc = next`, releases semaphore, and returns `0` on release success (or logs `"TOP Not Sig Sem"` and returns `4`).

### 3.5 `IdtTopGetCapAspect`, `IdtTopAdvanceYcRing`, `IdtTopTranslateYcAddress` [O]

- `IdtTopGetCapAspect(aspect, ctx)`: `ctx[0x1558] = 0x04010002 >> (8 * aspect)` for `aspect < 4`, else
  logs `[IDT]: Cap: Unknown aspect %d` and writes `2`. Callers: `0x49B650`, `0x49BDF2`, `0x49C0D2`.
- `IdtTopAdvanceYcRing(rec, delta)`: `rec` is `{cur (@+0x00), desc (@+0x04), limit (@+0x08),
  maxCount (@+0x0C), index (@+0x10), used (@+0x14)}`. It advances `cur`/`used` by `delta` and, on
  overflow, calls `IdtTopTranslateYcAddress(rec)` until the record fits; if `index >= maxCount` it logs
  `[IDT]: ## Error : No Space to shift`. Callers: `0x2F9AF8`, `0x2F9B3A`, `0x2F9B52`, `0x2F9E4C`,
  `0x2F9E96`, `0x2F9EAE`.
- `IdtTopTranslateYcAddress(rec)`: reads the 64-bit address `*(u64 *)rec[1]`, walks **the same
  `0xCD0960` window table**, and on a match whose high word is zero calls **`FUN_005F278C`** — the same
  second gate as the `0x7B` resolver — then writes the translated address to `rec[0]`, advances
  `rec[1]` by `0x10`, copies `desc[2]` to `rec[2]` (size) and increments `rec[4]`. Failure logs
  `SetExtentAddrAndSize` or `[IDT]: YC Set address: %llx %x` and zeroes `rec[0]`. Callers: one `bl`
  (`0x2F98B6`) and one `b.w` tail call (`0x85541A`).

## 4. The state machine tables [O]

Transition table `0xD578BC` (rows = state `0..3`, columns = command `0..3`; `-1` = warning,
`-2` = command error):

| state \ command | 0 | 1 | 2 | 3 |
| --- | --- | --- | --- | --- |
| 0 | 1 | -1 | 2 | -1 |
| 1 | -1 | 0 | 3 | -2 |
| 2 | 3 | -2 | -1 | 0 |
| 3 | -1 | 2 | -1 | 1 |

Entry-handler table `0xD578FC` (same layout, Thumb pointers):

| state \ command | 0 | 1 | 2 | 3 |
| --- | --- | --- | --- | --- |
| 0 | `0x854708` | stub | `0x8547E4` | stub |
| 1 | stub | `0x85474C` | `0x854790` | stub |
| 2 | `0x85484C` | stub | stub | `0x854818` |
| 3 | stub | `0x854886` | stub | `0x8547BA` |

The real handlers share one shape: log an event id (`4,5,8,6,10,9,11,7` via `0x796448`), then check the
flag byte `0x17B3CC8+0xFE` and call one of `0x27322C`, `0x273530`, `0x2771E0`, `0x277248`. Those four
build a 3-byte IDT face message and post it with token `0x900B047E` through `0x271A98`
(`{0,0,0}`, `{0,0,8}`, `{1,0,0}`, `{1,0,1}` respectively) [O for the messages; I for "face command"].
Two transitions (`state1+cmd2`, `state3+cmd3`) only log, when the byte at `0x19EFA3B+5` is non-zero [O].

So the commands are: **0/1 = synchronous** start/stop (semaphore timeout 0), **2/3 = asynchronous**
open/close (timeout `0x7530` = 30000). The four callers confirm the naming their own strings use:
`FUN_002a6c38` logs `IDT_AsyncOpen_ERROR:%d` and calls command 2, `FUN_002a6e10` logs
`IDT_AsyncClose_ERROR:%d` and calls command 3, and two `CamSyncResource` paths call 0 and 1 [O].

## 5. The globals: who writes and who reads [O, byte scans + xrefs]

| Address | role | writers | readers |
| --- | --- | --- | --- |
| `0x17AF0D8` | **mode gate** (`== 1` required) | `0x2F94AC` only (the `0x7B` result) | `0x2F9646` (state machine), `0x85497A` (status) |
| `0x17AF0DC` | state `0..3` | `0x2F9482` (reset to 0), `0x2F979E` (next state) | 19 sites (log/status/handlers) |
| `0x17AF0E0` | 32-bit word read at `P` | `0x2F95B0` only (resolver) | `0x854976` only (status packer) |
| `0x17AF0E4` | last command | `0x2F9718` only (state machine) | `0x2F97AA`, `0x2F95E8`, 8 handler logs |
| `0x17AF0E8` | exit-callback table (4x4) | `0x8548D8` (`IdtTopSetExitCallback`, 6 callers `0x2AFFEC..0x2B003C`) | `0x2F9794` (state machine) |
| `0xD578BC` | transition table (flash) | none | `0x2F9720` |
| `0xD578FC` | entry-handler table (flash) | none | `0x2F9782` |

Three `movw/movt` pairs build `0x17AF0D8` in the whole image (`0x2F94A2`, `0x2F963E`, `0x854966`) and
only the first is followed by a store [O]. The globals live in BSS beyond the file image, so there are
no file bytes to pin [O].

**How `P` relates to the state machine [I, from the [O] map above]:** `P` is read exactly once, its
32-bit word is cached for status reporting, and its 16-bit comparison produces one boolean that is
stored in the gate. That boolean is the *precondition* of every IDT TOP command. The block is
therefore an **input the IDT TOP module consumes**; it is not a table the module fills, not a per-task
scratch block, and no IDT code writes it.

## 6. Does anything in the span produce a `u16 0x003D`? No [O-negative]

- Bodies of `IdtTopLogStateError`, `IdtTopSetStateCommand`, `IdtTopGetCapAspect`, `IdtTopAdvanceYcRing`,
  `IdtTopTranslateYcAddress` and `IdtTopSaVersionInitCaller` contain **no `0x3D` byte at all** [O].
  The resolver is the one function that contains one, in `cmp r1,#0x3D` — a check, not a producer [O].
- The whole span `0x2F95F0..0x2F9850` holds **six** `0x3D` bytes, every one the ASCII `=` of a
  `state = %d` / `command = %d` format string [O].
- A `cmp rX,#0x3D` scan over the entire IDT span `0x270000..0x2FA000` finds five decodable sites
  (`0x2ACFF0`, `0x2B4130`, `0x2D38E6`, `0x2D3E9E`, `0x2F95B6`); the first four sit inside printable
  text, so **`0x2F95B6` is the only code comparison against `0x3D` in the module** [O].
- The SA register block `0xF3590000` is programmed from 102 `movt #0xF359` sites across the image, all
  address/command/control writes (for example `0x79849E: str r1,[0xF3590110]`,
  `0x7984BA: str.w r0,[0xF3590104]` followed by `str r0,[0xF3590000]` with `r0 = 1`); none reads or
  writes a version halfword [O].
- Candidate checked and **set aside**: `DmmCfg.bin` (preloaded at `0x09A08E00` in the E9300 flag set)
  carries exactly one even-aligned `u16 0x3D`, at file offset `0x4C24` = VA `0x09A0DA24`. It is the
  middle field of a `{0x649, n, 0x101, ...}` record whose neighbour record carries `0x3E` — an
  id/count field of the DMM config table, not a version header; no CP code builds the literal
  `0x09A08E00` and no IDT string references the preload [O for the bytes and the shape; I for the
  "id/count" reading]. `MIS.bin`, `cpImg.dat`, `DGU.bin_` and `pcie_phy_fw.bin` hold **zero** even
  `u16 0x3D`; `loader_spi.bin` holds the three known ones [O].

Consequence for E9308's M3: a dump of `0x09A00000:0x20000` would show the DmmCfg field above and
nothing else of this shape, so M3 is **predicted and devalued**, not decisive [I].

## 7. Phase and caller context against E9301 section 11.3 [O/I]

E9301 section 11.3 order: ... `Init_Infra S`, CAM_INIT, `Init_Detect`, `FUN_007DA55C`, **the
`0x2F946C` caller at raw site `0x4AB2DE`**, `Init_Orient`, ...

- The check caller has exactly **one** caller: `0x4AB2DE`, inside the init sequence [O].
- Before the check, the caller itself resets the IDT TOP state to 0, calls the helper
  `0x008550AC(0x015B64E8, 0x2060)` (effect **[U]**, a work-area clear is plausible but the callee is a
  thunk table), and starts a CAM object at `0x017B1188` [O]. At that moment the gate is still 0,
  so **every** `IdtTopSetStateCommand` issued before this point returns 4 with `TOP IDT_SA_MODE_NG` [I].
- Every state-machine caller is either an IDT async open/close (`0x2A6D82` = cmd 2, `0x2A6E3E` = cmd 3)
  or a `CamSyncResource` path (`0x4AF8E0` = cmd 0, `0x4B051A` = cmd 1). Those are post-`CAM_INIT`
  services: no IDT TOP command can have run before the check in this boot, which matches the measured
  absence of any `0xF359xxxx` access in the two E9308 runs [O for the callers; I for "post-init service"].
- Phase verdict: the `0x7B` check sits in the **`Init_Biz` phase** of the CP init sequence (the
  `Init_Infra S`/`Init_Biz S` group of E9301 section 11.3), i.e. **after** CAM_INIT and **before**
  `Init_Orient`; the block must already exist at that point [I].

## 8. Fix-class derivation (labelled), and the value still refused

What the emulator must supply, derived from [O] facts and not chosen [I]:

1. **A BK4 item `0x7B` value inside a window range.** Retail and both captured maps hold `-1`
   (E9301 section 5), which is not in any row, so the resolver returns NULL and the fail-closed tail
   `0x00B28796(6,0,7)` runs. Any fix needs a non-sentinel `V`: space `0x8_` (row 1, identity below
   `0x80000000`), space `0x5_` (row 0, into `0x80000000+`), or the identity rows `0xFE000000` /
   `0xFE800000`.
2. **The object `V` resolves to, with `u16 0x003D` at its start and passing `FUN_005F278C`.** Two
   readings survive the decode, and they are mutually exclusive:
   - **[I] (a) a mapped SA/peripheral page.** The IDT module treats external 64-bit addresses this way
     (section 3.5). `0xF3590000`, the SA register block this image programs at 102 sites, is exactly
     reachable through row 0 with `V = 0x5_73590000` (E9308 section 6's residual). Then `P` is a
     device page and the low halfword read is the SA unit's own version/id field. The emulator would
     have to model that register with the value `0x003D` (61).
   - **[I] (b) a CP DRAM block.** A block below `0x80000000` (row 1) whose first halfword is `0x003D`,
     written before `INIT_Biz` by a phase not decoded here or published by the AP over PCIe DMA
     (E9239/E9226). Then `P` is that DRAM address and the emulator must supply the block *and* the
     matching `V = 0x8_<address>`.
   - **[U]** which one. Nothing measured distinguishes them: no `0x3D` producer exists in the CP code
     decoded so far, no measured input file carries a `0x3D`-headed block at a window-reachable
     address, and the SA register specification is not available under this authorization.
3. **[A] no value is chosen.** Selecting `V = 0x5_73590000` (or any of the 565 addresses of E9301
   section 5, or the DmmCfg field) would make the compare pass while pointing at an address no
   measurement identifies. That is a fixture, not a derivation (AGENTS section 4). The gate would flip
   to 1 and the state machine would start issuing face messages against an unmodelled SA unit, which
   is a further, unmeasured contract.

So the honest statement of the fix class is: **an input the CP consumes before `INIT_Biz`, of which the
CP image is not the producer** — a device-page version field or a pre-existing DRAM/preload block —
and the emulator's obligation is to supply both the item value and its target. No overlay is proposed.

## 9. Corrections and supersessions [O]

- **E9308 section 11 item 4 (M4):** executed. It named `idt_top_set_state()`, `IDT_SA_MODE_NG` and
  `TOP STATE ERROR` as decode targets; all three are decoded (sections 3.2-3.4), and the answer to
  "who owns the block" is negative for the CP and structural for the gate.
- **E9301 section 2:** "the caller stores `r0` to the debug global `0x017AF0D8` before the test" is now
  exact: the store is `0x2F94AC`, *after* `cmp r0,#1` at `0x2F94A6`, and `0x17AF0D8` is the gate that
  `IdtTopSetStateCommand` tests. Refined, not contradicted.
- **E9301 section 0 and E9308 section 0** ("Ghidra has no Thumb mode control; `create_function` is a
  program write that is not authorized"): **superseded** for this server. Inline scripts are enabled;
  `ProgramContext.setRegisterValue` + `disassemble` + `createFunction` produce correct Thumb functions
  in the shared program. The isolated-copy workaround (`/e9301-cortex`, `/e9308-thumb`) is no longer
  needed and was not used this round.
- The check script carries **two** E9309 sections: this round's reconciled block and an earlier block
  from the interrupted E9309 attempt (which states that its listing came from the isolated Cortex
  copy). The earlier block had a transposed `0xD578FC` row 3 and a BL scanner that missed `b.w`; both
  are corrected here and its unique pins are merged into this round's block. The old block itself was
  **not deleted** (it may be another worker's work); the owner can dedupe it. Both sections pass.
- **E9306 section 12.6 / E9301 section 12.6** stand: no `0x3D` producer was found in the CAM_INIT
  window, and this round adds that no `0x3D` producer exists in the IDT TOP code either.

## 10. Checks

The git-ignored check script gained the E9309 pins: 97 instruction-byte pins for the seven functions
and the eight transition handlers, the two `4x4` tables (`0xD578BC`, `0xD578FC`) with the
"handler iff next >= 0" invariant, 16 strings (state machine, sem, `IDT_TOP_ERR`,
`SetExtentAddrAndSize`), the no-`0x3D`-byte pins for the six bodies, the span `0x3D`-byte pin, the
`cmp #0x3D` census, four Thumb call-site sets plus the `b.w` tail call, the gate-ownership census
(three build sites, one writer), the no-literal-pointer pin, and the `DmmCfg.bin` candidate pins.

```sh
cd "$(git rev-parse --show-toplevel)"
$HOME/qemu-a6700-build/venv/bin/python -I artifacts/a6700-boot/analysis/caminit-overlay/item7b_consumer_check.py
```

Output: **397 `[PASS]` lines, `static checks: ALL PASS`, exit 0** (run at record time). Git-ignored
under `artifacts/`; not committed.

## 11. Commands

Ghidra, all on `program=/cp/cpapp-b.bin`: `get_metadata`, `get_change_token`, `get_function_count`,
`read_memory` (`0x002F95C8` 512 B, `0x002F97F0` 256 B), `get_functions` (`0x002f9634`, `0x002f9844`,
`0x002f9890`, `0x002f9908`, then `0x002f946c`, `0x002f9550`, `0x002f95e0`, then
`0x002a6c38`, `0x002a6e10`, `0x004aff60`), `run_script_inline` (sections 0), `save_program`.
Not run: no `reanalyze`, no `close_program`, no QEMU, no camera access, no `knowledge_map build`.

Byte scans on the pinned image: Thumb `bl`/`blx`/`b.w` target scans, raw `u32` pointer scans, `movw`/
`movt` immediate-pair scans for `0x17AF0D8/DC/E0/E4/E8`, `0xD578BC`, `0xD578FC`, `0xF359`, and a
`cmp/movs #0x3D` census; plus `u16 0x3D` scans of the five preload files.

## 12. Open questions

- **Q1 [U]:** which reading (a) device page or (b) DRAM block is the real `0x003D` carrier.
- **Q2 [U]:** the retail BK4 map-A value of item `0x7B` (E9301 Q1) - unchanged and still decisive.
- **Q3 [U]:** whether the SA unit exposes a version/id register at all, and at which offset. The
  accessor cluster `0x798xxx`/`0x799xxx` was not decoded.
- **Q4 [U]:** what `FUN_00271a98` does with the 3-byte face message (register write? queue?), and
  whether any handler can write the `0x003D` block (it cannot have done so before the check, since the
  gate blocks it).
- **Q5 [U]:** the meaning of state 3 and of the flag byte `0x17B3CC8+0xFE`.

## 13. Next boundary (named, not run)

1. **M5a (decisive, outside this authorization):** retail BK4 map-A item `0x00FA007B`. Determines
   whether the captured `-1` is the gap or the retail value.
2. **M5b (one observer-free run, needs a go-ahead):** E9308's M2 - a **whole-boot** TCG store watch
   with **no time window**, filtered to `width == 2 && value == 0x003D` and to low-halfword matches,
   **plus** a log of every access to a `0xF359xxxx` page. It distinguishes (a) from (b) directly: an
   SA-register read before the fault would support (a); a DRAM `0x3D` store would name (b).
3. **M5c (static, read-only, next round):** decode the SA register accessor cluster (`0x798xxx`,
   `0x799xxx`, 0x79A5xx) for a *version/id read* of `0xF359xxxx`; if one exists, reading it in the
   model is the natural fix for (a).
4. **Not before M5a/M5b:** any `0x7B` overlay value. No overlay is proposed by this record.

# E9308 - A6700 BK4 item `0x00FA007B`: `dgi_idt_sa_init` is the SA register-block init, not the `0x003D` producer (negative)

Date: 2026-11-30. Static analysis only: read-only Ghidra queries on the shared `/cp/cpapp-b.bin`
(`127.0.0.1:8089`), one isolated Cortex import (`/e9308-thumb/cpapp-b.bin`) for the native Thumb
decode, the measured receipts of E9301 section 12 and E9306 section 12, and one git-ignored check
script extended (`artifacts/a6700-boot/analysis/caminit-overlay/item7b_consumer_check.py`,
167 `[PASS]`, exit 0). No QEMU run, no camera, USB, SD, `/dev/mem`, or service mode. No write to the
shared program: its change token is identical before and after (section 7). No map registration, no
shared doc, no commit; this record is left untracked for the owner.

Labels: **[O]** observed (a Ghidra read/decompile/listing, a pinned file byte, a measured log line);
**[I]** inference from [O]; **[A]** assumption or chosen value; **[U]** unknown.

Builds on [E9306](9306-a6700-bk4-idt-block-discriminate.md) (its Q1 named the `dgi_idt_sa_init`
string) and [E9301](9301-a6700-bk4-item-7b-consumer.md) (the `0x7B` consumer contract, the window
table, and the init-sequence phase order).

## Summary

- **Where it lives.** `dgi_idt_sa_init` is the Thumb function **VA `0x00277964`..`0x00277A18`**
  (182 B, file offset `0x16F964`) in `cpapp-b.bin`. The string at VA `0x00277A1C` is its own
  no-match log message, referenced by `adr r2,[0x277A1C]` at `0x002779CC` [O]. The name does not
  occur in `appFw.so`, the kernel image, `av-cam` or the kernel modules [O].
- **What it does.** It initializes the **IDT SA register block at `0xF3590000`** for a caller-supplied
  64-bit address: it clears and sets an enable bit, writes the constant `0x80000000`, translates the
  input through a 4-record table at `0xCD07E0`, then stores the translated low word at `0xF3590030`,
  the high word's low two bits at `0xF3590060[1:0]`, and sets the enable bit [O, native Thumb
  decompile]. Every write is a 32-bit word store; **there is no `u16` field and no version field**,
  and the function body contains no `0x3D` byte [O].
- **Input.** Two function arguments (the 64-bit address). Not a BK4 item, not a firmware blob, not a
  hardcoded block [O].
- **When it runs.** There is **no direct caller anywhere in the image**: a Thumb `bl`/`blx` scan
  (0), an ARM `bl`/`blx` scan (0) and a raw little-endian pointer scan for `0x277964`/`0x277965`
  (0) find nothing [O]. In both E9300-configuration runs the emulator logged **zero** accesses in
  `0xF359xxxx` (the block is unmapped and the catch-all logs every such access) and the klog has
  **no** IDT/SA line, so the function did not run before the `0x7B` check in either run [O, under
  the identity-mapped device-page assumption of section 5].
- **Verdict.** `dgi_idt_sa_init` is **not** the producer of the IDT SA-version block. It programs a
  register block; it does not write a memory block, and it cannot be shown to run before the check.
  E9306's Q1 is answered negatively: the string names the SA-unit initializer, not the block writer
  [O for the decode; I for the exclusion from the producer set].
- **Fix class.** Still not derivable. No overlay value for item `0x7B` is chosen (section 6). Four
  bounded next measurements are named and not run (section 11).

## 0. Tool attribution, the Thumb-mode remediation, and its gap

| Question | Answered by | Notes |
| --- | --- | --- |
| String ownership and function bytes | `list_instances`, `get_metadata`, `read_memory`, `disassemble_function` [O] | bytes equal the pinned file bytes |
| Function decode (Thumb) | **native Ghidra decompile + listing in the Cortex copy** (`/e9308-thumb/cpapp-b.bin`), created with `create_function` at copy offset `0x16F964` [O] | see the remediation below |
| Callers | byte scans of the pinned image (Thumb and ARM `bl`/`blx`, raw pointers) [O] | no Ghidra xref is possible in the shared program (no Thumb analysis) |
| Run receipts | `run-7b-store-trace-01` and `run-7b-dumpmem-01` `stderr.log`, `klog.strings.txt` [O] | artifacts are git-ignored |
| Emulator map | working-tree read of `emulators/qemu-a6700/hw/arm/sony-a6700-cp.c` [O] | `0xF3580000`/`0xF3582000` mapped, `0xF3590000` not |

Thumb-mode remediation, in the order it was attempted [O]:

1. `check_tools("run_script_inline,run_ghidra_script,...")` reported **4/4 callable**, but the first
   actual call was refused: `Script execution disabled. Set GHIDRA_MCP_ALLOW_SCRIPTS=1 ...`. Inline
   scripts are **not** usable on this server [O].
2. Fallback A (the E9301 section 11.1 pattern): `import_file` of the same image as
   `/e9308-thumb/cpapp-b.bin`, language `ARM:LE:32:Cortex` (Thumb by default), base `0`,
   `auto_analyze: false`. `create_function` at copy offset `0x16F964` (= VA `0x277964`) produced a
   182-byte body that matches the capstone boundary exactly; `get_functions` then decompiled it
   natively [O].
3. No capstone fallback was needed for the decode; capstone was used only to find the function
   boundaries and to cross-check the listing before the copy existed.

Disclosed mistake [O]: the first `create_function` calls used copy offsets `0x1F1964`/`0x1F18DC`
(an arithmetic slip: those are VA `0x2F9964`/`0x2F98DC`). Both functions were deleted in the copy
before the correct creations; the copy is unsaved (`auto_analyze: false`, 2 functions). This touched
only the new copy, never the shared program.

## 1. Inputs and identities

| Input | Identity | Role |
| --- | --- | --- |
| `artifacts/a6700-boot/cp-fw/cpapp-b.bin` | `61b7fe5c0ce227ea865d799b81fe77ae359b7c5dcd39d13c9c2241d9cad23559` | CP image, flat base `0x00108000`; Ghidra `/cp/cpapp-b.bin` and the copy `/e9308-thumb/cpapp-b.bin` |
| `artifacts/a6700-boot/analysis/usr_full/lib/appFw.so` | `e65fd595052be5d0e98ce8000dfcb94f90a2f8309de70ef140375052009b0ef3` | AP app image; **0** `dgi_idt` strings [O] |
| `artifacts/a6700-boot/vmlinux.bin`, `av-cam-a6700.elf`, `av-cam-a6700-v2.elf`, `analysis/*.ko` | (E-state pins) | **0** `dgi_idt` strings [O] |
| `artifacts/a6700-boot/analysis/run-7b-store-trace-01/stderr.log` | `cf1fe77772fb9fb95a18fe99fdfe0437d300bdf3b32b8cf3f34daf5408cd682c` | 0 lines matching `f359` [O] |
| `artifacts/a6700-boot/analysis/run-7b-dumpmem-01/stderr.log` | `877d045e27ba6d8f839cc585b848ef08515c74bc3b8adbdbdbbf21fb15a0d937` (E9306 12.3) | 0 lines matching `f359` [O] |
| `artifacts/a6700-boot/analysis/run-7b-dumpmem-01/klog.strings.txt` | `dc10165963bfde2d91f1cd6d4db87e03ada49900f040a20aae8c2c35463b6629` | no `IDT` line before the fault [O] |

Address convention: Ghidra address = file offset + `0x108000` = VA; copy address (base 0) =
file offset = VA − `0x108000` [O].

## 2. Where the function lives

- The string `dgi_idt_sa_init` is at file offset `0x16FA1C` = **VA `0x00277A1C`** (15 chars + NUL)
  [O, byte read]. It is the only `dgi_idt_sa_init` occurrence in the image [O, byte scan].
- It is referenced by `adr r2,[0x16FA1C]` at copy `0x16F9CC` = **VA `0x002779CC`** (PC `0x2779D0`,
  immediate `0x4C`), in the function that starts at `0x277964` [O, native listing].
- The function body is `0x00277964..0x00277A18`: prologue `f0 b5 03 af 2d e9 00 07`
  (`push {r4-r7,lr}; add r7,sp,#0xC; push.w {r8,r9,r10}`), epilogue `bd e8 00 07 f0 bd`, 182 B
  (182 = 0xB6; body ends `0x277A18`, NOP at `0x277A1A`, string at `0x277A1C`) [O].
- The shared program (language `ARM:LE:32:v7`) has **no function** at or containing `0x277964`
  (`get_functions`: "Function not found"), and `find_functions(name_pattern="dgi_idt")` returns 0
  [O]. That is the ARM-vs-Thumb limitation documented in E9301 section 0; it is why the copy was
  used.

## 3. Decode of `dgi_idt_sa_init` (native Thumb)

Behavioral contract of `dgi_idt_sa_init(lo, hi)` (64-bit address; copy helper targets map to true VAs via `+ 0x108000`) [O]:

- **Setup:** Calls `0x51EF4C(0x4F)` (copy offset `0x00416F4C`; see §3.3), clears bit 0 of `0xF3590004` (disable), sets bit 0 of `0xF3590000` (ctrl bit 0), and writes `0x80000000` to `0xF3590008`.
- **SA translation table scan (`0x00CD07E0`, 4 × 32-byte entries):** Scans entries `0..3` (`{u64 src @ +0x00, u64 dst @ +0x10, u64 len @ +0x18}`) for `src <= addr < src + len`.
- **On match:** Computes `translated = dst + (addr - src)`, sets `0xF3590030` to the low 32 bits and `0xF3590060[1:0]` to bits `[33:32]` of `translated` (`& 3`).
- **On miss:** Logs `"dgi_idt_sa_init"` (`0x0016FA1C`) via `0x0004B1A0(lo, hi, 0x16fa1c, 0)` and writes `0` to `0xF3590030` and `0xF3590060[1:0]`.
- **Completion:** Sets bit 0 of `0xF3590004` (re-enable) and returns.

Selected listing (copy addresses; VA = copy + `0x108000`) [O, `disassemble_function`]:

```text
16f964  push {r4,r5,r6,r7,lr}
16f96e  movs r0,#0x4f
16f972  bl 0x00416f4c                 ; helper(0x4F)
16f976  movw r9,#0x0                  ; \
16f97c  movt r9,#0xf359              ; / r9 = 0xF3590000
16f980  ldr.w r0,[r9,#0x4]            ; enable word
16f984  bic r0,r0,#0x1
16f988  str.w r0,[r9,#0x4]
16f98c  ldr.w r0,[r9,#0x0]
16f990  orr r0,r0,#0x1
16f994  str.w r0,[r9,#0x0]
16f998  mov.w r0,#0x80000000
16f99c  str.w r0,[r9,#0x8]
16f9a0  movw r0,#0x7e0 ; movt r0,#0xcd     ; table 0xCD07E0
16f9a8  ldrd r3,r2,[r0,#0x0]          ; src
16f9b4  ldrd r6,r4,[r0,#0x18]         ; len
16f9e2  ldrd r0,r3,[r0,#0x10]         ; dst at +0x10
16f9cc  adr r2,[0x16fa1c]             ; "dgi_idt_sa_init"
16f9d8  bl 0x0004b1a0                 ; log(lo, hi, string, 0)
16f9f6  str.w r8,[r9,#0x30]           ; translated address low word
16f9fa  ldr.w r1,[r9,#0x60]
16f9fe  bic r1,r1,#0x3
16fa02  orrs r0,r1
16fa04  str.w r0,[r9,#0x60]           ; attr bits 1:0
16fa08  ldr.w r0,[r9,#0x4]
16fa0c  orr r0,r0,#0x1
16fa10  str.w r0,[r9,#0x4]            ; enable
16fa14  pop.w {r8,r9,r10}
16fa18  pop {r4,r5,r6,r7,pc}
```

### 3.1 The written object: the SA register block at `0xF3590000` [O]

| Offset | Width | Value written | Source |
| --- | --- | --- | --- |
| `+0x00` | u32 | `old \| 1` | read-modify-write (ctrl bit 0) |
| `+0x04` | u32 | `old & ~1`, later `\| 1` | enable: cleared at entry, set at exit |
| `+0x08` | u32 | `0x80000000` | constant |
| `+0x30` | u32 | translated low word (0 on no match) | arg 64-bit address via `0xCD07E0` |
| `+0x60` | u32 | `(old & ~3) \| (translated high word & 3)` | translation carry/attributes |

- **No `u16` store exists** in the body (five fields, six `str.w` stores: the enable word is written
  twice; all pinned in section 7) and the body contains **no `0x3D` byte** [O]. There is therefore
  **no version field**, and the function never *computes* `0x003D`: at `+0x00` it only sets bit 0 of
  the existing value (`old | 1`).
- The value `0x003D` could therefore appear there only (a) if the caller's translated address
  happened to have low halfword `0x3D` (data, not a version) or (b) if the block's pre-existing
  value at `+0x00` were `0x003C`, so that `old | 1` reads back `0x003D` [I]. Neither is measured
  (section 6).
- The input is the two function arguments only; the function reads no BK4 item, no global block and
  no firmware blob [O].
- The no-match path logs the function name and its 64-bit argument, then writes `0` to `+0x30` and
  `0` to the two attr bits [O].

### 3.2 The translation table `0xCD07E0` is the SA table, not the consumer's window table [O]

Each record is `0x20` bytes: `src` (u64) at `+0x00`, **`dst` (u64) at `+0x10`**, `len` (u64) at
`+0x18`. The consumer's table `0xCD0960` has `dst` at `+0x08`. Values read from the pinned image:

| rec | `0xCD07E0` (used here) | `0xCD0960` (used by `0x7B`) |
| --- | --- | --- |
| 0 | `0x5_00000000` → `0x1_00000000`, len `0x1_00000000` | `0x5_00000000` → `0x80000000`, len `0x7E000000` |
| 1 | `0x8_00000000` → `0x0`, len `0x1_00000000` | `0x8_00000000` → `0x0`, len `0x80000000` |
| 2 | `0xFE000000` → `0x3FE000000`, len `0x500000` | `0xFE000000` → `0xFE000000`, len `0x500000` |
| 3 | `0xFE800000` → `0x3FE800000`, len `0x500000` | `0xFE800000` → `0xFE800000`, len `0x500000` |

So the SA driver converts between the CP's address space and the **SA unit's** view (space 5 → 1,
space 8 → 0, `0xFE..` → `0x3FE..`), while the `0x7B` consumer uses the resource window table
(space 5 → `0x80000000`, space 8 → 0, `0xFE..` identity) [O, both tables read].

### 3.3 The helper call `func(0x4F)` [U]

`bl 0x51EF4C` with `r0 = 0x4F`. The target (VA `0x51EF4C`, Thumb) takes the small id and calls
VA `0xB57E06` with `(1, id)`, `(1, id)`, `(2, id)`, then dispatches on `id > 0x56` and
`id-0x76 <= 4` (a table branch). It is a driver state/sequence query; its role in the SA init is
**not decoded** [U]. The first `0x44` bytes make no `0xF359xxxx` access; the rest of the function
was not decoded [O for the prefix only].

## 4. The sibling `dgi_idt_sa_conv_phys64_to_mmu` (VA `0x002778DC`) [O]

Same table, same record shape; no MMIO writes. Native behavioral contract (`dgi_idt_sa_conv_phys64_to_mmu(lo, hi)`):

- If `lo == 0 && hi == 0`, returns `0` immediately.
- Scans the 4-entry table at `0x00CD07E0` (`src <= v < src + len`); on the first match, returns `((lo - src + dst) >> 2) | (high_part << 30)`.
- If all 4 entries miss, logs `"dgi_idt_sa_conv_phys64_to_mmu"` (string VA `0x277944`) with `v` and returns `0`.

So it returns an **MMU word index** (`physical >> 2` with the high two bits carried into bits 30-31),
zero input returns 0, and a no-match logs and returns 0 [O]. It has 33 direct Thumb callers in the
IDT code (`0x271FE0`, `0x271FEE`, `0x271FFC`, `0x27200A`, `0x272018`, `0x2720EC`, ... `0x7986C8`;
E9306 already saw the `0x2774FE`/`0x27769E`/`0x27786A` sites in the three `SetApbRam*Setting`
functions). The initializer itself has none (section 5).

The three setters in the same driver write **configuration blocks into the same peripheral**:
`idt_face_fat_SetApbRamAttrSetting` (`0x277390`) `memcpy`s `0xCC` bytes to `0xF3591100`;
`idt_face_fdt_SetApbRamMoniSetting` (`0x277544`) copies `0x38` bytes to `0xF3591100` and then to
`0xF3591138`; `idt_face_fdt_SetApbRamImmeSetting` (`0x277710`) has the same shape [O]. None writes
`0x003D` and none is the version block [O for the stores; I for the peripheral identification].

## 5. When it runs relative to the `0x7B` check

- **No caller.** Byte scans of the whole image find no `bl`/`blx` to `0x277964` or `0x277965` in
  Thumb mode (0), no ARM `bl`/`blx` (0), and no little-endian word `0x277964`/`0x277965` in the
  image (0), so it is not reached by a direct call or a function-pointer table [O]. It could only be
  reached through a register-indirect `blx` whose target is computed at run time [U].
- **Phase order (E9301 section 11.3).** The init sequence runs `Init_TDL`...`Init_Detect`,
  `FUN_007DA55C`, then the `0x7B` resolver caller at `0x2F946C`, then `Init_Orient` [O, E9301].
  The E9301 section 12 store trace covers the whole span `[0x4AAF3C, 0x4AB2DE)` on vCPU 2, i.e.
  every instruction of that sequence including its callees [O].
- **Measured absence of the driver.** The CP model logs every unmapped CP access
  (`a6700-cp: UNMAPPED read/write addr=...`) and logs the first one as the run's stop. Both
  E9300-configuration runs (`run-7b-store-trace-01`, `run-7b-dumpmem-01`) contain **0** lines with
  `addr=0xf359....` in `stderr.log`, while the log is demonstrably active (64 UNMAPPED lines in the
  dumpmem run) [O]. The emulator maps only `0xF3580000`/`0xF3582000` of that group as plain storage
  (`cp_aif_family_bases` in `sony-a6700-cp.c`); `0xF3590000` is unmapped [O, source read]. The
  `run-7b-dumpmem-01` klog also has no `IDT` line before the fault [O].
- **Therefore:** on the evidence, neither `dgi_idt_sa_init` nor its `SetApbRam*Setting` siblings
  executed before the `0x7B` check in either measured run [O, with one caveat], and the function
  cannot be shown to run at all [O, no caller]. **Caveat [U]:** the no-access argument assumes the
  guest page table maps the SA VA to the same unmapped PA (identity-style device mapping). A VA
  mapped to a DRAM page would be a silent write invisible to the UNMAPPED log; the MMU tables were
  not decoded here. The no-caller result does not depend on this caveat. The `0x003D` halfword is
  not an SA register value either (section 3.1; except the `old = 0x003C` residual of section 6), so
  even a run of this function would not normally create the block [I].

## 6. What an input fix would have to supply (refusal, with the reachability arithmetic)

- **Contract, unchanged** (E9301 sections 2-4): the value `V` of BK4 item `0x00FA007B` must match a
  `0xCD0960` row, the output `P` must pass the `FUN_005F278C` gate (walk returns 0 and output bit 2
  clear, so the CP page tables must map `P`), and `u16 [P]` must equal `0x003D`.
- **The SA register block is not a candidate** [O, derived]: `0xF3590000` is outside every row's
  `src` range, so it cannot be used as `V` directly; it is reachable as an **output** only through
  row 0 (`P = 0x80000000 + (V - 0x5_00000000)` covers `[0x80000000, 0xFE000000)`), which would
  require `V = 0x5_73590000` for the block base or `0x5_73590030` for the address register. The
  block base holds no version: its first `u16` after this init is `old | 1` (the ctrl bit 0 set on
  the pre-existing value), and the address register's low halfword is the translated caller
  address. No `V` of this family satisfies the compare for this block unless the pre-init low
  halfword was `0x003C` (the residual case below) [O for the arithmetic; I for the block content
  being exactly the writes of section 3.1].
- **What is left** [I]: (a) the **SA accelerator engine** (hardware/firmware outside the CP image)
  writing its version into a DRAM block by DMA - consistent with the IDT code's own vocabulary
  (`[IDT]: AsyncOPD.start SA working:%x %x` at `0x2F58D0`, `S:A_KickIDTSA` at `0x2F4C30`,
  `S:AFMAP_SA_CP` at `0x2F6934`, `[IDT]: IDT : TOP IDT_SA_MODE_NG...` at `0x2F97CC`) and with the
  CP programming the unit with translated addresses; (b) an **AP-side publisher** via PCIe DMA
  (E9239/E9226); (c) a **static/preloaded** block selected by the retail item `0x7B`.
- **Residual possibility, stated as [U] and not as a derivation:** the consumer reads `ldrh [P]`
  after a 32-bit `ldr [P]`, so `P` may be a mapped peripheral VA. If retail item `0x7B` were
  `0x5_73590000` (row 0 → `P = 0xF3590000`, the SA block) and the SA control word's value before
  this init had low halfword `0x003C`, then `[+0x00] |= 1` would read back `0x003D`. Nothing
  measures that reset value (the block is unmapped in the model and no hardware access is
  authorized), and no measured BK4 item uses the space-5 family, so this is a possibility, not
  evidence. It is the one path by which this function could participate; it would be settled only
  by M1 (the retail value) or by an SA register specification.
- **[A] no value chosen.** Any `V` that makes the compare pass today would point at one of the 565
  addresses of E9301 section 5 or at an SA register; that is a fixture, not a derivation (AGENTS
  section 4). The honest answer is that the fix class still needs the block's identity.

## 7. Checks and tool state

The git-ignored check script gained the E9308 pins: 33 instruction-byte pins for
`dgi_idt_sa_init`/`dgi_idt_sa_conv_phys64_to_mmu` (including all six `str.w` stores), the two
strings and the ADR arithmetic, the SA-table records and the `+0x08`-is-zero shape (versus the
consumer table's `dst` at `+0x08`), the no-`0x3D`-byte pins for this function and for the three
`SetApbRam*Setting` siblings, four string pins that identify SA as the IDT accelerator, and the two
run receipts (their `stderr.log` SHA-256 pins, no `0xF359xxxx` access, UNMAPPED logging active, and
the `klog.strings.txt` SHA-256 pin with no IDT line).

```sh
$HOME/qemu-a6700-build/venv/bin/python -I artifacts/a6700-boot/analysis/caminit-overlay/item7b_consumer_check.py
```

Output: 167 `[PASS]` lines and `static checks: ALL PASS`, exit 0 (run at record time). Git-ignored
under `artifacts/`; not committed.

Ghidra state [O]:

| Program | State |
| --- | --- |
| `/cp/cpapp-b.bin` (shared) | base `0x00108000`, `ARM:LE:32:v7`, 48721 functions; change token `1796054278861:ebd8071b:9158389`, `unsaved_changes: false` - **identical to E9306 section 7**. No function was created, renamed or saved here; only reads |
| `/e9308-thumb/cpapp-b.bin` (copy) | `ARM:LE:32:Cortex`, base `0`, `auto_analyze: false`; 2 functions created by me (`dgi_idt_sa_init` at `0x16F964`, `dgi_idt_sa_conv_phys64_to_mmu` at `0x16F8DC`); two mistaken creations at `0x1F1964`/`0x1F18DC` deleted; unsaved (`token 1796057073161:12c5b141:22276`, `unsaved_changes: true`). It remains in the project as an unsaved import (the MCP exposes no delete-program tool); the owner can delete the `/e9308-thumb` folder in the Ghidra GUI |

The Cortex variant is a Ghidra guess (the server flags 10 candidate variants). Mitigation: the
capstone Thumb listing of the same bytes (E9306 section 0 method) agrees instruction-for-instruction
with the native listing, and every byte the listing rests on is pinned against the shared file.

## 8. Open questions

- **Q1 [U]:** the helper at `0x51EF4C` (called with `0x4F`) and its role in the SA init.
- **Q2 [U]:** how `dgi_idt_sa_init` is dispatched, if at all (no direct caller, no pointer). Its
  siblings are called from the IDT face code (`0x2739C6`, `0x274A02`, `0x274FBE`, `0x274C34`), so
  an indirect driver table is plausible.
- **Q3 [U]:** the producer of the `0x003D` block is still unidentified; E9306's Q1 is now answered
  only in that `dgi_idt_sa_init` is not it.
- **Q4 [U]:** retail BK4 map-A value of item `0x7B` (E9301 Q1) - unchanged and still decisive.

## 9. Corrections to earlier records [O]

- **E9306 section 8 Q1 / section 11 route 2:** answered negatively. `dgi_idt_sa_init` is decoded
  (section 3) and is the SA register-block initializer; it writes no memory block, has no `u16`
  field, holds no `0x3D` constant, and has no caller. The producer remains unidentified
  (section 8, Q3).
- **E9306 section 12.6, route 2 ("static half is the read-only decode of `dgi_idt_sa_init`"):**
  executed here; it does not advance the fix class. The section-12 conclusion (no `0x003D`-headed
  block in the two dumped windows; the CP producer does not run before the check in this
  configuration) stands and is now strengthened by the independent no-`0xF359`-access observation.

## 10. Commands

Static pins (read-only, git-ignored, stdlib only):

```sh
cd "$(git rev-parse --show-toplevel)"
$HOME/qemu-a6700-build/venv/bin/python -I artifacts/a6700-boot/analysis/caminit-overlay/item7b_consumer_check.py
```

Ghidra queries, all read-only on `program=/cp/cpapp-b.bin`: `list_instances`, `get_metadata`,
`find_functions` (`dgi_idt`), `get_functions` (`0x002778DC` found; `0x00277964` and the four
`0x00277xxx` neighbours "Function not found"), `read_memory` (`0x00277940` 256 B, `0x00CD07E0`
160 B, `0x00CD0960` 160 B, `0x0011C79E8` 128 B), `get_xrefs_to` (`0x00277A1C` 0 refs, `0x00277944`
1 ref from `FUN_002778dc`), `get_change_token`. Then `check_tools` and one refused
`run_script_inline` (scripts disabled), and on the copy `/e9308-thumb/cpapp-b.bin`: `import_file`
(Cortex, base 0, no analysis), `create_function`/`delete_function` (section 0),
`disassemble_function`, `get_functions` (decompile), `read_memory`, `get_metadata`. Not run: no
`save_program` on the shared program, no `reanalyze`, no QEMU, no `knowledge_map build`.

Byte scans on the pinned image (Thumb and ARM `bl`/`blx` target scans, raw pointer scans for
`0x277964`/`0x277965`, `movt #0xF359` scan, `strh`-of-`0x3D` heuristic), and a read of
`emulators/qemu-a6700/hw/arm/sony-a6700-cp.c` (`cp_aif_family_bases`).

## 11. Next boundary (named, not run)

1. **M1 (decisive, outside this authorization):** the retail BK4 map-A value of item `0x00FA007B`.
   If retail also holds `-1`, retail `CAM_INIT` faults at the same NULL read and the captured file
   is not the gap (E9301 section 6.1).
2. **M2 (one observer-free run):** a **whole-boot** TCG store watch with **no time window**, filtered
   to `width == 2 && value == 0x003D` (and a second pass on low-halfword matches), excluding the two
   CAM_INIT stacks. Same E9300 mapB flag set, stop at the `0x002F95A6` fault (~8 s). It tests every
   vCPU and every task from reset to the fault, which the E9301 section 12 window cannot.
3. **M3 (read-only dump):** one wider `--dump-mem` at the same fault over the regions E9306 did not
   observe (for example `0x09A00000:0x20000`, which contains the `DmmCfg.bin` preload at
   `0x09A08E00`, and the IDT work-buffer neighbourhoods), scanning for a `0x003D`-headed block at
   `2`-aligned starts. `0x09A08E00` is CP DRAM and was not in the two E9306 windows.
4. **M4 (static, read-only):** decode the IDT TOP state machine around `0x2F95F0..0x2F9850`
   (`idt_top_set_state()`, `IDT_SA_MODE_NG`, `TOP STATE ERROR`) to name the intended owner of the
   SA-version block and the consumer of its `0x3D` value; the copy pattern of section 0 makes this
   a native Thumb decode.

None of M2-M4 is run here; each needs its own go-ahead. No overlay value for `0x7B` should be built
before M1 or M2/M3 names the block.

## 12. Addendum 2026-11-30 (round 2): M2 whole-boot store watch - every `0x3D` write is an index or a stack counter [O-negative]

M2 (section 11 item 2) was run **once** and is post-processed here. One QEMU run, no gdb, no
repeat; the plugin binary is unchanged. Labels as above.

### 12.1 Mechanism and receipt [O]

- **Plugin unchanged.** `tools/research/qemu_plugins/cp_store_trace.c` and its built artifact
  `artifacts/a6700-boot/qemu-snapshots/cp_store_trace.so`
  (`c4e744ee2f06077e7f7281aeee54ae0a9d8386b5764a5c107d706b5b119b5b06`) were used byte-identically.
  Only the arguments differ from E9301 section 12, through a new git-ignored wrapper
  `artifacts/a6700-boot/qemu-snapshots/cp_store_trace_full_wrap.sh`
  (`270f59eafac74c010d088a69b03fe3f593ccf4086135e76a7c8fd991bb4521e0`):
  `lo=108000 hi=2f946c val=3d maxlog=2000000`, `out=store-trace.log` (relative to the rundir).
  The window opens on each vCPU's first CP instruction (`0x00108000`, the loader's eret target)
  and the CAM_INIT core closes it at the `0x7B` resolver caller (`0x002F946C`). So `in=1` means
  "after the CP application entry and before the check on that vCPU"; `in=0` is the loader stage
  (before the entry) or, on vCPU 2, after the check. No time window: the run itself ends at the
  fault, so the log is the whole boot up to the stop.
- **Command (repository-relative).**

```sh
cd "$(git rev-parse --show-toplevel)"
A=artifacts/a6700-boot; R="$PWD/$A/analysis/run-7b-storetrace-full-01"
QBIN="$PWD/$A/qemu-snapshots/cp_store_trace_full_wrap.sh" \
$HOME/qemu-a6700-build/venv/bin/python -m tools.research.a6700_cp_run "$R" \
  --loader-exec --pcie-ep-respond --cp-timer-irq --cp-dma-window --cp-aif-window --cp-aif-window2 \
  --cp-aif-family 9 --cp-f348-window --cp-zpd-window --cp-camtdl-window --cp-tdlaif-ports 3 --cp-camtdl-ports 5 \
  --preload 0x9a08e00=$PWD/$A/cp-fw/DmmCfg.bin \
  --preload 0xfe040050=$PWD/$A/analysis/cp-loader-exec/rec-table.bin \
  --preload 0xfe048800=$PWD/$A/analysis/cp-loader-exec/bksb.bin \
  --preload 0xfe049000=$PWD/$A/cp-fw/loader_spi.bin \
  --preload 0xfe080000=$PWD/$A/cp-fw/MIS.bin \
  --cp-backup-overlay $PWD/$A/analysis/caminit-overlay/Backup-caminit-overlay-mapB.bin \
  --cp-backup-overlay-sha256 ccb63c7bca11770f044934ccb52692bdc3df49598b6d62ba2d052933e867144e \
  --cores 4 --timeout 300 --dump-klog --no-hmp-sample --dump-after 100000 --mmio-stop off &
RUNNER=$!
$HOME/qemu-a6700-build/venv/bin/python -m tools.research.cp_dump_on_fault "$R" --watch 260 \
  --window 0x01D00000:0x00200000:heap_lo \
  --window 0x02200000:0x00C00000:reg \
  --window 0x03610000:0x00020000:node
QEMU_PID=$(pgrep -P "$RUNNER" | head -1); kill -TERM "$QEMU_PID"; wait "$RUNNER"
```

- **Stop mechanism.** `cp_dump_on_fault` polled the guest klog window for the firmware's own
  `pc: 0x002f95a6` line, dumped the three windows, and the shell ended QEMU by its exact PID
  `22329`; the runner reaped it (`exit_status 0`, `verdict "exited"`, stop
  `write addr=0xf3410158 pc=0x0076ca86`, the E9300 first UNMAPPED line). The fault was seen at
  **7.41 s**; the klog reproduces `Running Task: CAM_INIT`, `cause: 4(data abort)`,
  `DFSR 0x00000007 / DFAR 0x00000000`. The run ends at `0x002F95A6`, i.e. **before** the
  resolver's `ldrh` compare at `0x002F95B6`: every logged store precedes that compare by
  construction.
- **Dump windows** (the only memory observed at the stop): `heap_lo` `0x01D00000`+`0x200000`,
  `reg` `0x02200000`+`0xC00000`, `node` `0x03610000`+`0x20000`.

| Item | SHA-256 |
| --- | --- |
| `store-trace.log` (217604 B, 3330 lines) | `73779e527287e014d1ac9d04e0e9e36b813331f9dde4a87ace29894020161fc9` |
| `klog.bin` | `ce46ae61a5b6ffff0fc53983bfa8ad124c4285e1cca53fdd1af8941da5586781` |
| `heap_lo.bin` | `c88b2ad7c04fd290dd9085ce40970e95b4712889070c5d80fa3fb1cded00c34c` |
| `reg.bin` | `67b53a0b9890e0cdf54ab812639531605e0ccffaf6d3360df647686377de0f33` |
| `node.bin` | `cfcf67a9da7517877fdc373fbd817613e3521ea5905915274e3a2ec23c95f83e` |
| `dump-on-fault.json` | `11f48c9f70ec4d01e778c873c18b881ec8a3c175f23f9d1464d4df83795e3328` |
| `summary.json` | `a63600fa0a6b87a02f0d57aed3dc099b9b42935b4db5f195155b784b37fa9fef` |
| `stderr.log` | `3c87407f6cd1f2f0fca1c4af091b90cff6268512b614644270405dcd6506a42e` |

### 12.2 Shape of the log [O]

3319 `HIT` lines: width 4 = 3198, width 2 = **14**, width 1 = 102, width 8 = 5; **613 distinct
addresses**, of which 61 are written more than once. Plugin `SUMMARY`: 4 window enters, 1 leave
(vCPU 2), `hits_in_window=2861`, `hits_outside=457`, `byte_hits_in_window=16`. My parse counts
2862 `in=1` lines against the plugin's 2861; the one-line difference is a counter read at exit
while a vCPU callback was still in flight [U, benign].

### 12.3 Multi-hit addresses: counters, array fields and stack locals, not blocks [O]

| Addresses | Hits | Writer PC (function) | What the instruction writes | At the stop | Block start |
| --- | --- | --- | --- | --- | --- |
| `0x01AF1FE8`, `0x01B03FE8`, `0x01B15FE8`, `0x01B27FE8` (one per vCPU, stride `0x12000`; three further hits `0x01AF1F84`, `0x01B12E6C`, `0x01B12E7C` are the same core stacks) | 60 / 380 / 609 / 1364 | `0x005DBDE0` (`FUN_005dbd8c`, MPIDR barrier) | `str r3,[sp,#4]`: the **spin counter** of a 0..0x64 delay loop; the value is 61 | not dumped (per-core stacks `0x01AF0000`/`0x01B02000`/`0x01B14000`/`0x01B26000`) | no (stack local) |
| `0x01A74B44`, `0x01A74B50`, `0x01A74B68` | 11 / 20 / 12 | `0x005E40C0`, `0x005E45D0`, `0x005E410C` (`FUN_005e405c`, array insert) | third word of a 12-byte array entry | not dumped | no (array element) |
| `0x01AE2ECC`..`0x01AE2F70` (4 addrs) | 2..14 | `0x005D8658`, `0x005D86BC`, `0x00612A74` | object fields (the function stores its own code pointers `0x005D86BC`/`0x005D8658` at `+0x10`/`+0x18`) | not dumped | no (fields) |
| `0x02D30B58`..`0x02D30F3C` (30 addrs) | 2..28 | `0x0014B4D4`, `0x00BCCEDA`, `0x0061656C`, `0x00591F04`, ... | a heap-allocated thread stack/scratch (`0x02D30F10` holds the text `tsk_init begin`; saved code pointers around) | all 30 covered read **not** `0x3D` | no (frame/scratch) |
| `0x02D20F98`..`0x02D20FC0` (5 addrs) | 2..21 | `0x005E9348`, `0x005DC9B0`, `0x005D95F4`, ... | the same kind of scratch (saved pointers `0x005F6534`, `0x011C71C0`) | all read **not** `0x3D` | no |
| `0x02C494FC`..`0x02C49E80` (10 addrs), `0x02C86F5F` | 2..8 | `0x00619264`, `0x00617C8C`, `0x0014A3A8`, ... | CAM_INIT stack locals | moved on | no (stack) |

**Persistence test:** 46 of the 61 multi-hit addresses lie inside a dump window; **none** of the 46
still has low halfword `0x003D` at the stop (for example `0x02D30E0C` -> `0x00000000`,
`0x02D30F3C` -> `0x00000000`, `0x02D20FC0` -> `0x011C71C8`, `0x02C4955C` -> `0x0000002E`). The
repeated writes are transient values (counters, indices, frame slots) - the same behaviour as the
five E9306 candidates.

Two width-8 stores are also structural fields, not blocks: the E9301 descriptor build at
`0x00A59FBE` (`0x02C49ED4`, stack) and four `strd r8,r9,[r6,#0x10]` stores at `0x005F7C6C`
(`0x03434DBC`, `0x034A7CCC`, `0x034B58F4`, `0x034C707C`; a 64-bit structure field set to 61).

### 12.4 The width-2 pass (M2's strict filter): 14 hits, 14 addresses, all indices [O]

| Address | Writer PC | Instruction and structure | Block start |
| --- | --- | --- | --- |
| `0x01208A60`, `0x0120F9E0`, `0x012169D0`, `0x0121D950`, `0x01224908`, `0x0122B8B8` | `0x006C1D4A` (`FUN_006c1d20`) | `strh r4,[r5,#0x18]` with `r5 = base + i*0x28`: the **record index** `i` at `+0x18` of 0x28-byte records, `i = 61` | no (mid-record; `base+0xA00`) |
| `0x01242FC8` | `0x006C9ADA` (undefined; capstone) | the same idiom with 0x38-byte records: `strh r4,[r5,#0x28]`, `i = 61` | no (`+0x28`) |
| `0x016797A8`, `0x01679FBC`, `0x0167A7D0`, `0x0167AFE4` | `0x00A3D68E` / `0xA3D714` / `0xA3D788` / `0xA3D806` (`FUN_00a3d550`, four inlined instances) | `strh.w r1,[r0,r6,lsl #1]`, `r1 = i+1`: an **ascending u16 index array** element 61 | no (array element) |
| `0x02579D7C` | `0x00C01154` (`FUN_00c00fa8`) | `strh.w r6,[0x02579D00 + r0*2]`: u16 index array element | no (array element) |
| `0x022B3332` | `0x00C01F68` (`FUN_00c01f28`) | `strh.w r0,[id_array + r2*2]`: id-list append, element 61 | no (mid-array) |
| **`0x022B4D80`** | **`0x00BFFB82` (`FUN_00bffa2e`, the config parse of E9220)** | **`strh r6,[r5],#0x50`: config record 61's index at the record's first halfword** | **yes (record start)** |

The six `0x0120xxxx` addresses are in the image's zero-filled data tail / BSS (the pinned file bytes
there are `0x00`), so the store *creates* the `0x3D`. In the dumps, three of the fourteen persist:
`0x022B4D80 = 0x0000003D`, `0x022B3332 = 0x003E003D`, `0x02579D7C = 0x003E003D` (the last two are
neighbouring id values in their arrays); the rest are outside every dump.

### 12.5 The one persisting block start is a record ordinal, not a version [O]

`0x022B4D80` is the first word of **config record 61** in the 0x50-byte record array at
`0x022B3AC0` (E9220's `[0x019D7BAC]` is that array's record 1). Verified in `reg.bin`: for every
`n = 1..0x50`, the record at `0x022B3AC0 + (n-1)*0x50` holds `u16 n` as its first halfword
(**80/80**): record 60 = `0x003C`, record 61 = `0x003D`, record 62 = `0x003E`. So a `P` at
`0x022B4D80` would pass `ldrh [P] == 0x003D`, but the value is the record's **ordinal**, written by
the parser; the neighbouring records pass the same test for 60 and 62. It carries no version
identity and is not an IDT block.

This also refines E9306 section 2/12.4 for that address: `0x022B4D80` is the first word of config
record 61, not a "node +0x3C" field. The E9301 run's 4-byte store from `0x00C00130` landed on the
same word (a serial); in this run the parser's u16 index write is the one measured there [O].

### 12.6 Verdict and what an overlay would have to supply

- **[O-negative] (outcome ii).** No stable block carrying the value `0x003D` was written before the
  check anywhere the watch covers. Of 3319 stores: every multi-hit address is a counter, an index
  array element or a stack/scratch local (46/46 dumped addresses no longer hold `0x3D`), and every
  width-2 `0x3D` is an **index** (record index, array element, id). The single persisting
  block-start `0x3D` is a record ordinal (12.5).
- **The producer does not run before the check in the traced space.** The watch covers every vCPU
  from reset to the fault (the loader stage is logged with `in=0`), so a `0x3D`-headed block written
  by any code path in this configuration would have appeared. None did.
- **Window-row mapping, if a value were ever needed.** Every hit address is below `0x80000000`, so
  row 1 of the E9301 section-4 table (`src 0x8_00000000`, `dst 0`, `len 0x80000000`) maps
  `V = 0x8_<addr>` to `P = <addr>`. Pointing `V` at `0x8_022B4D80` would pass the halfword compare
  on a record ordinal and still needs the unmeasured `FUN_005F278C` gate; it is an **[A] hack, not a
  derivation**, and it is not proposed.
- **Remaining routes.** (1) the retail BK4 value of item `0x00FA007B` (M1, user-level, outside this
  authorization); (2) an input the emulator does not supply - the IDT block may be published by the
  AP (the AP writes CP DRAM through `pciedma`, E9239 C10 / E9226) or by a later CP phase.

### 12.7 Limits [O/U]

One run, one configuration, no repeat. Only the three dump windows were observed at the stop; the
`0x0120xxxx`, `0x0167xxxx`, `0x01Axxxxx` and `0x034x` families are classified by their writer code
only (their post-store memory is unobserved). The log is value-filtered (low halfword `0x3D`), which
is the plugin's defined filter; a wider value whose low halfword is not `0x3D` is out of scope. The
dumps are ~0.3-0.8 s after the fault, so a same-value rewrite in that window would be
indistinguishable - but no such block was being written at all. Static blocks already present in the
image are not stores and stay in E9301 section 5's 562-candidate count.

### 12.8 Next boundary

M2 is closed negative. The next measurement that can move the `0x7B` question is **M1** (retail BK4
map-A value of `0x00FA007B`), which needs the unit's own dump and is outside this authorization. M4
(static decode of the IDT TOP state machine at `0x2F95F0..`) remains available read-only. M3 (a wider
dump at `0x09A00000`) is less attractive now: the width-2 family shows the passing `0x3D` addresses
are indices, so a dump is likely to find more of the same. No overlay value for `0x7B` should be
built.

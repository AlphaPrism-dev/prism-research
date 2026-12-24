# E6700041 - ILCE-6700 CP boot-path pages after the CamCore stop: PBL arbiter, IDT SA storage, TPU units 3..6 (plan AH)

**Date:** 2026-12-16 (session) · **Round:** E6700041 · **Type:** device model (emulator model, default on with an `=off` control) and an evidence record for the next CP stop. Follows E6700040. Emulators commit `ce78732` (`cp-reg-store`, `cp-tpu`; file-scope, no new struct field, no new qdev property). Build `BUILD_ID=ce78732dcadc-c8cbc6c8`. **Acceptance pending:** no power-on run was made for this record (plan AH: one run, owner-scheduled).

Labels: [O] observed in a log, a run summary, bytes or decoded code (source given), [O-neg] searched and absent, [I] inferred, [A] assumed, [U] unknown.

## 1 The stop [O]

- Run `ag-accept` (E6700040 §8, build 397df2c, cp-camcore on) stops at CP guest about 459.6 ms: `UNMAPPED read addr=0xf30024a4 size=4 pc=0x00b44bfa` (cp.log line 844).
- PC 0x00B44BFA is `ldr r2,[r0]` in `FUN_00B44BE8`, the PBL arbiter word A setter. Chain: `Liro_Start` 0x4AAF3C > `Init_Detect` 0x2F946C > `0xB45860` (port 182) > `0xB44BE8`.

## 2 Census method [O cross-check, I rest]

- Static census of the Liro_Start inits and the task entries after the stop (`cp-boot-census2.md`, scratchpad, plan AH). It is a Capstone Thumb-2 constant-propagation walker over `artifacts/dumps/a6700-ram-20261213/cp_ram_va0_512MiB.bin`, with RAM reads limited to code, rodata and values the walker wrote itself.
- **Walker fix:** the index shift of `ldr rX,[rB,rI,lsl #n]` came from `mem.lshift`, which is always 0 in this Capstone, so every table-indexed load computed `base + index`. The fixed walker reads the shift from `operand.shift`.
- **Exact reproduction [O]:** the fixed walker run on Init_Detect (0x2F946C) reproduces the measured stop: first MMIO access `R 0xF30024A4` at `pc 0xB44BFA`, chain 0x2F946C > 0xB45860 > 0xB44BE8. The old walker gave `F3000000 +0x8C4/+0x944` for the same code (wrong indices).
- Limits [I]: conditional paths are taken as the walker reaches them; wide-mode budgets miss some sub pages that the CamCore census (E6700040 §2) already covers. This record does not change the CamCore page list.

## 3 Identity of F3000000..F3003FFF: PBL AIC port arbiter [O, meaning U]

- A 16 KiB register file of the PBL bandwidth/priority limits of the AIC ports. Not CamCore; not the CP GPE.
- Three tables of 253 register addresses each: word A at 0x010E44F8 (setter `FUN_00B44BE8`, get `0xB44C7C`), word B at 0x010E48EC (`0xB44CCE` set, `0xB44D78` get), word C at 0x010E4CE0 (bit 31 tested by `0xB44EC6`/`0xB44EE0`). Port names come from the table at 0x010E50D4 (`PBL_AIC_PORT_G<group>_<unit>_<R|W><n>`); ports 0xB6..0xB9 are `PBL_AIC_PORT_G9_IDT_R0/R1/R2/W0`.
- Layout [O]: word A at `0xF3000080 + 0x400*group + 4*n`, word B at +0x80, word C at +0x100 above A. Port 182 (IDT_R0): A 0xF30024A4, B 0xF3002524, C 0xF30025A4.
- Setters use read, bit-field write, read-back into a debug word. Nothing is branched on except the word C bit 31 "disabled" test in the AIF enable API (runtime, mode driven [I]).
- Boot writes [O]: `Init_Detect` calls `0xB45860` four times for ports 0xB6..0xB9. Each call does A read, A write, A read-back and B read, write, read-back. No poll and no timeout on these words.
- Other PBL registers of the same page (+0x200, +0x230, +0x338, +0x530, +0x730, +0x800, +0x830, +0xE80..0xEB0) have single sites only [I]. F3000338 is written 0xFFFF by task 0x54F828 (below).
- The 0xE5795C table (`0xB09888`, gated by byte 0x0199EEA0[0x63]) stores 0x101 to F3000E80..EB0, F3001280..98 and F30016B8..22D0 when the gate is set [O table, I gating]. The gate byte is 0 in the dump, so these stores are skipped on that board state [U whether the runtime sets it].

## 4 Other pages of this record [O/I/A]

- **F3010000, F3015000** (PBL port pages, [I]): written by task 0x54F828 "SYS_EVENT_START" through `0xBA9332` (called from `0x545FB4`/`0xBCC2C2`): if `0xBB749E()==1` and byte 0x02267732 == 0: F3015000 := 1, F3000338 := 0xFFFF, F3010304 := 0xFFFF, F3010344 := 0xFFFF, F500E000 := 2, byte := 1. Stores of constants, nothing tested.
- **F500E000** [A]: owner unknown; one constant store from the same task. Plain storage.
- **F3590000 / F3591000** (IDT SA block and APB RAM, [I]): init only on the boot path (`dgi_idt_sa_init` 0x277964 from Init_Detect; bank init 0x798A94 writes 0xFF to status words and 0 to others). No poll and no job start on the boot path (census: no candidates). The job model (`cp-idt-sa=on`) completes a job without a DSP, so it stays opt-in.
- **F100E000, F1011000** (TPU units 3 and 6, [I-low]): units 4 and 5 are reached by the firmware; 3 and 6 only on conditional paths (Init_Mecha 0xAA913A and Init_Lens 0xA52BF2 respectively). Same accessors as the existing units (`0xBDE98A`, `0xBDEA58`, `0xBDEA00`, `0xBDE9F2`, base `0xF100B000 + unit<<12`).
- Units 7 and up are not mapped: F1012000 is `cp-i2c` (5 pages F1012000..F1016FFF) and F1017000 is SPI0.
- Not modelled [U]: the hardware meaning of every PBL bit and the reset values (reset 0 is consistent with all code read); F101C000 (OS-level block, task entry 0x164184, [U]); the 98 class-method tasks and ISRs (not resolvable statically); mode-driven PBL words beyond these pages.

## 5 Model and layout

- `cp-reg-store` (default on, `=off` restores the unmapped pages): six pages added to the existing list, plain 4 KiB storage, reset 0, reads return the last write: `0xF3000000`, `0xF3001000`, `0xF3002000` (PBL arbiter), `0xF3010000`, `0xF3015000`, `0xF500E000`. `0xF3003000` was already there. Its neighbours are unmapped before this record and none overlaps an existing mapping: the CamCore list, `cp-aif-family` (F3C11000, F3822000, F3580000, F3582000 ...), `cp-jpeg` (F300B000, decode only) and `cp-clk` (F5400000..F540FFFF) were checked.
- **`cp-idt-sa=off`** (the default): `0xF3590000` and `0xF3591000` are plain storage from the same `cp-reg-store` block (`if (!s->cp_idt_sa)`), so no page is mapped twice. `cp-idt-sa=on` maps them with its existing model unchanged. A job start therefore never completes with the default, and no DSP result is fabricated; no interrupt is raised.
- **`cp-tpu`** (default on): units 3..6, `0xF100E000`, `0xF100F000`, `0xF1010000`, `0xF1011000` (the range check in `cp_tpu_read` is `0xF100E000..0xF1011000`). Previously units 4 and 5. Checked against `cp-sio-window` (ends at 0xF100B000) and `cp-i2c` (from 0xF1012000).
- Layout: list entries and one conditional block; no new struct field, no new qdev property. `a6700-layout-src check-source --base HEAD` reports layout-neutral. `options_manifest.py --check` passes (group tags unchanged).
- Emulators unit suite: 138 tests run, OK, 10 skipped (the existing real-QEMU skips). The one compiler warning in the unit log is in a test fixture.

## 6 Predicted first-touch order (after the stop is passed) [I]

1. F3002000 is no longer the stop (plain storage). The next PBL words of F3000000..F3002FFF are stored with no further stop in Init_Detect [I].
2. F3590000, F3591000 (same Init_Detect tail) are storage with cp-idt-sa off.
3. The rest of Liro_Start: F100E000 only if Init_Mecha takes the TPU path (0x4AB4F0); F3000000/F3001000 with the 0xE5795C gate set.
4. Task 0x54F828 (SYS_EVENT_START), event driven: F3015000, F3000338, F3010304/0344, F500E000.

The run that follows will show the first UNMAPPED stop after these pages, or the next wait. Nothing in this record predicts a specific PC.

## 7 Unknowns and rung note

- [U] whether SYS_EVENT_START runs before the first front-media notify, and whether the gate byte is non-zero on this board state.
- [U] whether the GPE unit-1 sync queued just before the old stop completes (the model completes it after the 1000 ns drain; the log ends before the drain).
- [U] the PBL bit meanings, F101C000, and the ISR-driven waits outside the walker's reach.
- **Rung note:** the new `cp-regs` snapshot sections (one per new base, plus F3590/F3591 when cp-idt-sa is off) change the layout identity of the CP machine. Older CP and pair rungs load only with `A6700_REBIND_QEMU=<rung qemu sha256>`, then save and re-pin (`emulators/qemu-a6700/AGENTS.md` section 10). One rebuild covers AF, AG and AH (BUILD_ID `ce78732dcadc-c8cbc6c8`).

## 8 Acceptance run ah-accept (2026-12-16) [O]

- Run `artifacts/a6700-runs/ah-accept`, build ce78732dcadc-c8cbc6c8, budget 5 s.
- The CP passes Init_Detect: no UNMAPPED stop on the PBL, IDT SA or TPU pages. It then runs CP SIO channel 4 block transfers to the SIO peer (frames 0..30, INTID 448) and GPE (690 a6700-cpgpe lines).
- Next stop at CP guest about 463.3 ms (epoch 29160, wall 236 s): `UNMAPPED read addr=0xf1054018 size=4 pc=0x0015f958`. That page is not on the census-2 path (the walker does not follow vcalls or tasks through objects).
- The plan AF 5 s wall check is still open (the run stopped before 5 s).

## 9 Checks

- Build `a6700-build` at emulators `ce78732`: rc 0, `BUILD_ID=ce78732dcadc-c8cbc6c8`. The binary carries the new page names and descriptions. The one compiler warning is in unchanged code (`sony-a6700-cp.c` line 9494, `CP_DMAC_PEER_SIZE` format).
- prism-research tests: `tests.test_a6700_default_on`, `tests.test_a6700_power_on`, `tests.test_a6700_model_inventory`: 117 tests run, OK. `knowledge_map build` and `check`: OK.
- Model files updated in the same change: `docs/a6700-cp/models/C26-cp-model-less-pages.md` (PBL arbiter, F3010000/F3015000/F500E000, idt-sa off), `C23-cp-pbl-tpu.md` (units 3..6), `C25-cp-idt-sa.md` (off = storage); INVENTORY rows C23, C25, C26 (Block text only, Status and Audit unchanged).

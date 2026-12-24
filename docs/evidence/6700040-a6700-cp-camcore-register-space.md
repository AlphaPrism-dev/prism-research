# E6700040 - ILCE-6700 CamCore register space as one model: 45 pages and the L2 +0x810 poll (plan AG)

**Date:** 2026-12-16 (session) · **Round:** E6700040 · **Type:** device model (emulator model, default on with an `=off` control) and an evidence record for the CamCore stop. Follows E6700039. Emulators commit `17fc8d8` (`cp-camcore`, file-scope static, file-scope `+0x810` hook, `a6700_options.json` regenerated). Build: `BUILD_ID=397df2c32401-2155aeae`. The acceptance power-on run of plan AG is not part of this record yet (section 8).

Labels: [O] observed in a log, a run summary, bytes or decoded code (source given), [O-neg] searched and absent, [I] inferred, [A] assumed, [U] unknown.

## 1 The stop [O]

- Runs `af-det3` and `af-det4` (build `dcbc649`, plan AF) end at CP guest 455.633 ms, as recorded in E6700039 §6.
- The CP machine exits fail-closed on `UNMAPPED write addr=0xf3410158 size=4 val=0x1 pc=0x0076ca86`.
- PC 0x76CA86 is `str.w r5,[r4,#0x158]`, the last store of the CamHead constructor `FUN_0076CA60`, called during CamCore construction: `Liro_Start` 0x4AAF3C -> `FUN_00760B70` -> `FUN_0077311A`. The next instruction is `pop {r4,r5,r7,pc}` [O].
- Decode: `cp-rdcl0-contract.md` (scratchpad, plan AG). Nothing reads or waits after the store on the boot path [O].

## 2 Census method [O cross-check, I rest]

- A static census of every page the construction touches (`cp-camcore-census.md`, scratchpad, plan AG). It uses a Capstone Thumb-2 constant-propagation walker over `artifacts/dumps/a6700-ram-20261213/cp_ram_va0_512MiB.bin`. The walker follows direct `bl` and vtable `blx` calls into the CamCore code ranges, explores both arms of each conditional (path-insensitive), and records every load and store whose address is a constant at or above 0xF0000000. It never executes instructions.
- Cross-check [O]: the walker's first-touch order of the unmapped pages equals the measured prefix of cp-run-251 (E9281 §12, 64-entry cap): F3410000, F3412000, F3820000, F382C000, F3823000, F3830000, F3833000, F3510000. Per-page offsets and PCs equal E9291 §4.1 and E9280 §5.
- Limits [I]: conditional paths are all taken, so a page reached only under a runtime condition is [I]; the port-table pages (FUN_0076F654) come from E9237 (measured, cp-run-119); the later Liro_Start inits (census §6) are a budget-limited wide walk with stale-object false positives and are low confidence.

## 3 Page counts [O/I]

- Construction touches **64** pages: 50 container and sub-block pages (walker), 11 AIF/AIC port pages (E9237) and 3 CAMTDL AIC views.
- Mapped default-on today: **25**. Unmapped by default: **39**.
  - Of the 39, **4** are covered only by the opt-in stand-in `cp-rdcl0-groups` (F3410000, F3412000, F3510000, F3512000); **35** have no property.
  - Needing non-storage behaviour: **3** (F3830000, F3930000, F3C30000: the `+0x810` poll). Every other access is store or RMW storage; no read is branched on.
- The plan-AG family is **45** pages: the 39 above plus **6** same-unit pages of census §4, the B+0x3000 and B+0x5000 pages of the three L0 groups. F3413000, F3513000 (RdcL0 slot 8, census §4 and cp-rdcl0-contract §2) and F3415000, F3515000, F3C15000 (CUC/VATR reads, FUN_00ABD714) are [I] from census §4. F3C13000 is [I] by analogy with F3413000 and F3513000; census §4 does not list it.
- The B+0x1000 port pages of the L0 groups (F3411000, F3511000, F3C11000) are not in the family and stay with `cp-aif-window`, `cp-aif-window2` and `cp-aif-family`. No overlap with the existing default-on mappings.

## 4 The +0x810 poll [O code, I semantics]

- `FUN_00262E34` (called at 0x773446, 0x773704 and the CLV call; CAM0 F3830810, CAM1 F3930810, CLV F3C30810): `0x262E9A ldr r0,[+0x810]; 0x262E9E orr #1; 0x262EA2 str`, then `0x262EA8: ldr; tst #1; bne 0x262EA8`, then `0x262EB2: ldr; tst #0x10000; bne 0x262EA8`.
- Plain storage keeps bit 0 set after the guest's own write, so the loop never exits: the CAM_INIT thread spins at 0x262EA8 with **no UNMAPPED line** (a silent wedge). This is why the write alone cannot be left as storage.
- Model [I semantics, A timing]: a write stores the value with bits 0 and 16 cleared (`cp_camcore_written`, sony-a6700-cp.c). Both bits read 0; the operation completes at once. The `+0x808` RMW and the `+0x800` and `+0x880` words stay storage.

## 5 E9291 correction [O]

- E9291 §4.5 attributed the store at 0x76CA86 (`+0x158`) to the RdcL0 units. The store is in the CamHead constructor `FUN_0076CA60` (0x76CA60..0x76CA8A). The RdcL0 units are built by `FUN_0076D154` (writes +0x000 and +0x008 of the unit's page, cp-rdcl0-contract §2); the CTRL-L0 unit (`FUN_0076C290`) writes +0x0A0..+0x0B0.
- The same `+0x158` store recurs in the CamHead constructor of every container: F3820158 (L1, PC 0x76C0EC, E9299 run-rdcl0-01/02) and F3830158 (L2, PC 0x76CC02). E9291 is not edited; this record and C35 carry the correction.

## 6 Hardware-facing model and layout

- One file-scope register-file family, `cp_camcore_pages` (45 entries, each `cp_create_regs(..., false)`, plain 4 KiB storage, reset 0, reads return the last write, byte and half writes merge). Owner and [O]/[I] label per row in the source table.
- `cp-rdcl0-groups` is ignored with one log line while `cp-camcore=on`; its two pages per group are part of the family. With `cp-camcore=off` it keeps its E9291 meaning.
- Not modelled: interrupt sources (INTIDs 0x30..0x34, 0xBC and 0x68..0x6B are enabled without a source; no boot-path wait is known [I]; whether the first front notify needs one is [U]); the hardware meaning of every word; F3C24000 [U]; F3000000, F3010000 and F341A000 (census §6, low confidence, not CamCore). CamHead `+0x410` stays plain storage (the stop loop exits on reset 0).
- Layout: a file-scope static (`cp_camcore`, the `parallel-time` pattern of plan AF) and a file-scope hook called from `cp_regs_write`. `a6700-layout-src check-source --base HEAD` reports layout-neutral.

## 7 Rungs and checks

- Rungs: the new default-on regions add `cp-regs` snapshot sections (one per base). Older CP and pair rungs load only with `A6700_REBIND_QEMU=<rung qemu sha256>` and are then saved and re-pinned (`emulators/qemu-a6700/AGENTS.md` section 10).
- Parallel time (E6700039) already moves every rung, so this is one rebuild, not an extra one: build `BUILD_ID=397df2c32401-2155aeae` contains both.
- Emulators unit suite: 138 tests run, OK, 10 skipped (the existing real-QEMU skips).
- Build `a6700-build` at emulators `17fc8d8`: rc 0, `BUILD_ID=397df2c32401-2155aeae`, binary under `artifacts/toolchains/qemu-a6700-build/bins/397df2c32401-2155aeae/`. The one compiler warning is in unchanged code (`sony-a6700-cp.c` line 9469, the `CP_DMAC_PEER_SIZE` format, also present at `dcbc649`); none in the added lines.
- prism-research unit tests: `tests.test_a6700_default_on` (`cp-camcore` added to `CP_HW_ON_FILE_SCOPE`) and `tests.test_a6700_power_on`: 108 tests run, OK. `tests.test_a6700_model_inventory`: 8 of 9 pass; the one failure is in `docs/a6700-cp/models/A6-i2c-designware.md` (a table cell with a `|` inside backticks; the file is not touched by this round, and it is not in the C35 change).

## 8 Acceptance run ag-accept (2026-12-16) [O]

- Run `artifacts/a6700-runs/ag-accept`, build 397df2c32401-2155aeae (cp-camcore on, parallel-time on), budget 5 s.
- The CP passes CamCore construction: no UNMAPPED stop in the 0xF34/0xF35/0xF38/0xF39/0xF3C ranges and no wedge in FUN_00262E34. It then enables the CP GPE units (583 a6700-cpgpe lines).
- Next stop at CP guest about 459.6 ms (epoch 29160, wall 233 s): `UNMAPPED read addr=0xf30024a4 size=4 pc=0x00b44bfa`. That is the F3000000 page the census (section 6) listed as outside CamCore and as the next census item.
- The plan AF 5 s wall check (<= 850 s) is still open: the run stopped before 5 s.

## 9 Open [U]

- Whether the first front notify needs an interrupt from the CamCore blocks [U].
- Who calls CamHead slots 2..6 and RdcL0 slots 3/4/8, and when [U].
- Parameter dependence of the 0x773BD0 sub-blocks (census §3 item 7) [U].

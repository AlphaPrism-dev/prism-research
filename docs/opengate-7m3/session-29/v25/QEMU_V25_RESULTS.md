# v25 QEMU validation (P800, P780, P760, T1, T1b, restores, A3rL17 control, Probe)

Date: 2026-12-18/19. QEMU only.
- Strictly one instance at a time (`batch_v25.sh` runs passes in sequence; `runmode_v25.sh` waits for any running
  QEMU and never kills one it did not start). Every instance was started and quit by this session.
- No USB, camera, sudo or git operation.
- Card `~/a7m3-media/sd32-v25.img` (`282bc15c...`, mod `41a79315...`), steps `v25/steps_v25.txt`. Each run used its
  own APFS clone.
- Same capture as v24: rcprobes + MMIO `fc000000-fc200000`, `f3000000-f3400000`, `f3500000-f4000000`, MAXEV
  150000000, slow wizard. 4K24 runs use the v24 4K 24p setup; T1/T1b use `setup4k30_slow.sh` (XAVC S 4K 30p 60M).
- Every mode run also dumps the written pages with the QEMU monitor (`pmemsave`, read only) before ON, after ON,
  during REC and (restore runs) after OFF; `qemu_words_v25.py` compares each written word against the expected
  stock/target value (`qemu/words_*.txt` are reproducible from the run folders).
- Register tables: `qemu/regs_p33_<mode>.txt` (`qemu_regs_v25.py`, REC window).

Inputs re-checked after the last run, unchanged: `sd32-v24.img` `4ac7418a...`, `sd31-v23.img` `e3983b59...`, v24 pack
`MLV2.TAR` `5a508f54...`, `v24/steps_v24.txt` `88660657...`; `sd32-v25.img` `282bc15c...` (runs used clones).

**What QEMU proves and what it does not.** QEMU has no cache model and no sensor/DFE timing model. It shows that
the mod writes and restores exactly what was designed, that the firmware takes the new values into its own
programming (registers in the REC window), and that REC starts and stops. It cannot show whether the hardware
delivers a clean picture at a shorter period (the floor), nor whether the Cortex-A5 I-cache serves the patched
code bytes. Those are camera questions.

## 0. Verdict

| check | P800 | P780 | P760 | T1 (4K30) | T1b (4K30) |
| --- | --- | --- | --- | --- | --- |
| menu selection (Pace test, page 1) | PASS `pace=1` | PASS `pace=2` | PASS `pace=3` | PASS `pace=4` | PASS `pace=5` |
| apply | `units=209 bytes=406 batches=16 tbb=14->33 maps=63 st=ok` | `units=211 bytes=408 ... code_units=2 icache=unverified tbb=14->33 st=ok` | `units=211 bytes=410 ... code_units=2 icache=unverified tbb=14->33 st=ok` | `units=5 bytes=9 batches=4 maps=39 st=ok` | same as T1 |
| table | `tbl=4475ea5768473617` | same | same | same | same |
| pre-apply segments | 27 stock | 28 stock | 28 stock | 4 stock | 4 stock |
| written words (pre / ON / REC) | all stock / all target / all target | same | same | same | same |
| DFE transfer 0xFC0A1520 in REC | **0x031F0E68** (P 800, 3689 lines) | **0x030B0EC4** (780) | **0x02F70F0C** (760) | **0x02C20B26** (707, 2855 lines) | **0x02770B26** (632) |
| lead 0xFC0A1524 | 0x27B (as A3rL) | 0x27B | 0x27B | **0x1FA** | **0x1AF** |
| D14 mask origin ch0/ch1 | **0x00C20101** | **0x00940101** | **0x00700101** | 0x025E0101 (stock 4K30) | same |
| FE0 +1210 V step | **6250** (0x186A1889) | **6408** | **6531** | 4858 (stock 4K30) | same |
| FE0 +1204 V in | 3644 (= 3392 + 252; A3rL 3540 = 3392 + 148) | 3736 (3392 + 344) | 3808 (3392 + 416) | 2828 (stock 4K30) | same |
| CalcRC (FitAspect in / out) | 3000.67 x 1814.34 -> 15:9, out 1969.89 x 1181.94 | 3000.67 x 1860.11 -> **16:10**, out 1969.89 x 1231.18 | 3000.67 x 1896.36 -> **11:7**, out 1969.89 x 1253.57 | stock 4K30 (1645.52 x 925.60) | same |
| RC0 +18 H step | 0x104C | 0x102A | 0x1030 | 0x104C (stock 4K30) | same |
| sgc1 0xF3120360 hi | 2133 | 2080 | 2026 | 1885 | 1685 |
| camcore 0xF3021548 hi | 0x4000 | **0x6666** | **0x6666** | 0x5555 (stock 4K30) | same |
| 4K REC entry, REC, stop | PASS (REC screen, 0 exceptions) | PASS | PASS | PASS (XAVCS 4K **30p**, 0 exceptions) | PASS |
| restore-only run | **PASS** `units restored=209 stock=0 skipped=0 err=0 maps=18`, `st=off` | **PASS** `211 ... err=0` | **PASS** `211 ... err=0` | **PASS** `units restored=5 ... err=0 maps=6` | **PASS** `5 ... err=0` |
| words after OFF | all stock | all stock | all stock (incl. both body bytes, tbb 0x14) | all stock (incl. boot-built twin 0x320, derived 0x2C) | all stock |
| exception after OFF | none | none | none | none | none |

A3rL17 control and Probe: section 4.

**Overall.**
- Every new mode is selected from the Pace test item, applies with the designed counts, reads back, programs the
  hardware with the designed values, records and stops in QEMU, and restores to stock with `err=0`.
- T1 / T1b change only the pace (transfer word, lead, timing-ROM twin, derived byte). FE, RC, D14, 1120 and the
  CalcRC input in REC are identical to the stock 4K30 discovery run `p33_dev4k30`. No 4K 23.976 word changes
  (the 4K24 transfer 0x03430D6C / lead 0x27B read back unchanged before, during and after T1/T1b).

## 1. Runs

Run directories are `~/a7m3-runs/<name>-<boot timestamp>-mem`.

| run | kind | REC window (trace lines) | exceptions |
| --- | --- | --- | --- |
| `p33_dev4k30-20261218T220427Z` | stock 4K 30p (mod never ON) | 6062982-6206742 | 1 after REC stop: PC 0x639357b0, the known stock S-Ele NULL crash (v22/v23), mod not involved |
| `p33_P800-20261218T233657Z` | P800 REC | 8604369-8877426 | 0 |
| `p33_P780-20261218T235601Z` | P780 REC | 8656925-8914603 | 0 |
| `p33_P760-20261219T001510Z` | P760 REC | 9038890-9302101 | 0 |
| `p33_T1-20261219T003426Z` | T1 REC at 4K30 | 9120620-9351252 | 0 |
| `p33_T1b-20261219T005404Z` | T1b | none | **invalid run**: after screen g2 (Pace test still Off, mod never applied) the next key group produced no screenshot and the QEMU monitor stopped answering (no guest exception logged). The instance (this session's) was stopped by PID; QEMU environment stall, rerun below |
| `p33_T1b-20261219T011602Z` | T1b REC at 4K30 (retry) | 9249572-9575492 | 0 |
| `p33_P760_off-20261219T013545Z` | P760 restore-only | none | 0 |
| `p33_T1_off-20261219T015613Z` | T1 restore-only | none | 0 |
| `p33_P800_off-20261219T021704Z` | P800 restore-only | none | 0 |
| `p33_P780_off-20261219T023719Z` | P780 restore-only | none | 0 |
| `p33_T1b_off-20261219T025740Z` | T1b restore-only | none | 0 |
| `p33_A3rL17-20261219T031838Z` | A3rL17 control REC | 8550720-8891416 | 0 |
| `p33_P-20261219T033736Z` | Probe | none | 0 |

Earlier failed attempts with the first build (Pace test on page 2): `p33_P800-20261218T222239Z` and
`p33_P800-20261218T231533Z` ("wrong mode selected", nothing applied); exploration runs `p33_menu-...224211Z`
(invalid: no 4K setup) and `p33_menu2-...225639Z` (the finding below).

## 2. Menu: page 2 is not reachable with the buttons

`menu_explore_v25.sh` with a screenshot per key, in the Open Gate 7M3 submenu:
- down from the last row of page 1 (then PAL B) goes to the page header (no row highlighted), then wraps to
  "< Back"; up is symmetric. Page 2 never appears.
- right on the header switches to the next menu tab (Camera 1, "Quality/Image Size1" 1/14), not to page 2/2.
- Every camera log so far shows `rcfit=auto` (166 lines): page 2 (RC fit) has never been changed on the camera either.

Consequence: the Pace test item was moved to page 1 (fourth item, after DFE log); PAL B and RC fit, which stay at
their defaults, moved to page 2. Rebuilt (BUILD.md 2.4). All runs in sections 0, 3 and 4 use the rebuilt card.
Screens of every P/T run confirm page 1 = `< Back, Mod Status, Mode, Guard 0x40, DFE log, Pace test`.

## 3. DESIGN_DRAFT §8 questions answered by QEMU

**Q2 - does the firmware accept periods 760-800 without clamping?** Yes, in QEMU. 0xFC0A1520 carries exactly the
written period (799 / 779 / 759 = P-1) and line count in every REC window; the lead is the written 0x27B. The
firmware derives sgc1 0xF3120360 from the period: hi = 2133 x P / 800 (v24 A3rL P823 2194, P800 2133, P780 2080,
P760 2026, T1 1885, T1b 1685; each within 0.5 of the formula), i.e. it follows the new period instead of clamping it. The
1120 SGC words are the 4K24 / 4K30 stock pairs (not period-dependent). Whether the hardware delivers a clean frame
at that period is a camera question.

**Q3 - 0xF3021548 in the taller modes.** It switches with the height: A3rL (v24) and P800 keep 0x4000; P780 and
P760 get **0x6666**, the value A2 produced (A2 was the only earlier mode with it). Stock 4K30 (and T1/T1b) use
0x5555. So the firmware's own driver changes this camcore value somewhere between +252 and +344 extra rows (field
H 1814 -> 1860). Its meaning (a scaling/threshold factor 0.25 -> 0.40) is still unknown; it is the firmware's
reaction, not a written value, and it is the same reaction A2 had on the camera.

**Q6** (exact units) and **Q7** (c = 0 term) are answered by the build (DESIGN.md 5): 209/406, 211/408, 211/410,
5/9; c = 2 in every v25 window.

## 4. A3rL17 control and Probe

**A3rL17 (control, REC, v25 card) = v24.**
- Apply `tbl=4475ea5768473617 ... chk segs=27 stock=27 ... final_rb=ok units=208 bytes=260 batches=15 code_units=2
  icache=unverified tbb=14->33 maps=61 st=ok` (v24: same units/bytes; maps 60 there, a forecast value).
- REC window: transfer 0x03360E00, lead 0x27B, D14 0x00F60101, FE V step 6072, FE V in 3540, RC H step **0x1046**,
  RC0 H start 0x287D, sgc1 2194, camcore 1548 0x4000: identical to v24 `p32_A3rL17`.
- CalcRC: FitAspect in 2349.90 x 1762.42 ... out 1969.89 x 1158.76 = **17:10**, as v24.
- Written words pre / ON / REC: all stock / all target (`qemu/words_p33_A3rL17.txt`). 0 exceptions.
- A3rL itself was not rerun: its units and segments are byte-identical in the v25 table (generator check
  "construction reproduces A3rL", test V25Tables), and A3rL17 = A3rL + the two body bytes.

**Probe** (`qemu/oglog_p33_P.txt`): read-only.
- `probe tbl=4475ea5768473617 ... prot=read`, `tbb=14 rc159=0f09` (stock body), every mode's segments stock,
  including `P800 stock=27`, `P780 stock=28`, `P760 stock=28`, `T1 stock=4`, `T1b stock=4`.
- New lines: `probe verdict25 P800=would_apply P780=would_apply P760=would_apply` and
  `probe verdict25t T1=would_apply T1b=would_apply`.
- `probe maps=236 stores=0 st=probe_done nothing_written`. Longest line < 199 characters.

## 5. Not covered by QEMU (camera only)

- Whether 800 / 780 / 760 (24p) and 707 / 632 (30p, T1/T1b) give a clean picture: QEMU has no DFE/sensor timing.
- Whether the I-cache serves the patched 16:10 / 11:7 immediates (P780 / P760) on apply. If it does not, the picture
  is framed 15:9 (top/bottom cropped 3.3 % / 5.2 %), not broken. The A3rL17 control clip of the same load answers it.
- Page 2 navigation on the real camera (MenuTouchFull.mod is in the camera TAR, not on the QEMU card). v25 no longer
  depends on it: everything the owner sets is on page 1.
- QEMU uses DFE log Every start (runner default, as v24); the LEEME uses Off. Counts do not depend on it except
  `maps=`.

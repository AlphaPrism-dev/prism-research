# opengate v26 design: full-width height rungs (R1), FHD pace test (T2), v26 open items

Date: 2026-12-19. Desk + QEMU only (no camera, USB, sudo or /dev/mem on hardware; no git operation).
Inputs: `v26_fullheight/DESIGN.md` (read-side crop design), `alt_routes/ALTERNATIVES.md` (route R1),
`limit_model/LIMIT_MODEL.md` (T2), v25 pack/results. QEMU evidence: `QEMU_V26_RESULTS.md`. Build: `BUILD.md`.

Tags: [O] observed (firmware bytes or QEMU trace), [HW] camera result, [I] inference, [H] hypothesis.

## 0. What v26 contains, and why

Priority set by the lead after the desk studies: **R1 full-width rungs > T2 > W-modes (read-side crop)**.
T2 was built and QEMU-validated mechanically, then removed from the camera protocol (section 4).

| menu | option | what it is | lines | P | words/clk | height (3:2) | width |
|---|---|---|---|---|---|---|---|
| Full height (cfg[3], page 1) | R750 +496 20:13 | A3rL rule at +496 rows, P750 | 3933 | 750 | 1.013 | 96.4 % | 99.6 % (RC 20:13: -0.7 %) |
| | R739 +556 3:2 | +556 rows, P739 | 3993 | 739 | 1.028 | 97.9 % | 99.6 % (RC 3:2: -1.7 %) |
| | R731 +600 3:2 | +600 rows, P731 (a6400 C0311 pace) | 4037 | 731 | 1.040 | 99.0 % | 99.6 % (RC 3:2: -0.9 %) |
| | R726 +624 3:2 | +624 rows (kit test 24 / A2 window), P726 | 4061 | 726 | 1.047 | 99.6 % | 99.6 % (RC 3:2: ~0 %) |
| | R739m o34 3:2 | R739 with the alternative mask origin (bracket) | 3993 | 739 | 1.028 | 97.9 % | as R739 |
| Mode (cfg[0], index 5) | T2 FHD24 P580 | **inert, not in the camera protocol** (section 4: the P880 list it changes is not used by FHD 24p) | 2219 | 580 | - | - | - |

Mode item keeps Off | A3r | A3rL | A3rL17 (control) | Probe. The v25 P800/P780/P760/T1/T1b leave the tables (they
are camera-tested with v25 before v26 is loaded); D2 (camera-tested v23) leaves the tables to free bit 10 for T2.
Height % = transfer lines / 4078, the convention of `alt_routes/fullwidth_pace_out.txt` (A3rL17 3586 = 88.0 %,
4066 = 99.7 %); width 99.6 % = 760-word lines as A3rL17 (same source). R739 is the 98 % rung of that table rounded
down to a multiple of 4 rows (3994 -> 3993 lines).

**W-modes (W720/W696/W664, read-side crop) are not in the v26 pack.** Reasons: (1) priority (lead); (2) the
submenu page 1 holds 4 items and all option slots are used (Mode 6/6, Full height 6/6; page 2 is not reachable with
the buttons, v25 QEMU p33_menu2); (3) their design still has residual unknowns (section 2a: two FE u16 left stock
without a formula, s92 readers, centre seam) and they are only useful if T1/T1b are clean while P760 breaks
(`ALTERNATIVES.md` 2.2). The research for them is recorded in section 2 so a v27 can build them if that case occurs.

## 1. R1: full-width pace rungs

### 1.1 Construction (generator `v25_modes()` path, renamed data `V25_MODES` = the v26 rung table)

Each rung is exactly the v25 P-mode construction carried past the c = 2 range:
- `rule_targets(rows, {"ntsc": P}, triple="rule")`: every word kit test 24 changes, rebuilt for `rows` (all
  linear line-count words +rows, the 312/156 half/quarter words +rows/2, +rows/4, FE V step
  round(5818 + 1070 rows / 624), of0 total 95(3437+rows)-1, mux total 760(3426+rows), transfer list period P-1 and
  lines 3436+rows, timing ROM + boot-built twin H2 = P and pair-2 lines, derived byte round(24P/525), reglist window
  373 - rows/2 .. 1706 + rows/2, block triple by the stock rule);
- lead 0xFC0A1524 kept at stock 635 (as A3rL and every v25 P mode; A1 at P707 with lead 635 and A2 with 506 broke
  the same way on hardware, so the lead is not the variable under test);
- D14 mask origin (two words, `0xFC0A1D14` / `0xFC0A2D14` lists) = (324 - S) << 16 | 0x0101.
- CalcRC: R750 = tbb[0] 0x33 + 15:9-body immediates 20:13 (class 6 code bytes, as A3rL17/P780/P760); R739/R731/
  R726/R739m = tbb[0] 0x0E (3:2 case, data only, as A2).
- Rows per period = largest multiple of 4 with P x (3437 + rows) <= 0.983 x 3,003,000 (the occupancy cap that
  reproduces every earlier rule-built mode). No rung exceeds +624 (first row 61, the largest window ever read on
  the camera).

Fail-closed checks (generator): the construction reproduces A3rL byte for byte at +148/823; each rung's word set =
A3rL's words + exactly {derived byte, the two reglist window high bytes} (+ the two body bytes for R750); period x
lines under the cap; rows <= 624; tbb target = the mode's case byte; D14 units = the rule origin; every stock
byte = av-cam.bin. Tests: `test_v26_extra.py` (hand-derived key words, R726 = A2 except pace/lead/D14).

**R726 = A2 (kit test 24) except period 726 (A2 707), lead 635 (A2 506) and the D14 origin**: every geometry word
(sensor window, FE, DFE line counts, ports, RC 3:2) is the A2 set that already ran on the camera and produced a
correctly scaled top 2/3 [HW]. R726 therefore isolates pace (707 -> 726) on a known geometry.

### 1.2 Line-count word audit (lead item 2: the a6400 32-word list)

The a6400 6K clip stopped at stock 3396/3466 lines because 32 DFE line-count words stayed stock. Our check
(`QEMU_V26_RESULTS.md` 2): every MMIO word written in the 4K24 REC window of a stock run (`p29L_stock`) holding a
value in the 3380..3540 family (or x2, or 760/95 x family) was compared with the REC value of P760 (+416) and A2
(+624). Result:
- every such word moves by exactly +rows (lo or hi half), +rows/2 for the half-line words, and the totals by
  760 x rows (mux 0xFC0A7018) / 95 x rows (of0 0xFC0AD314). This includes the a6400 list's equivalents: DrvSGC1
  `0xFC0A1224`/`1244`/`125C` (3519/3517 -> +rows), `0xFC0A1320`/`1344`/`1354`/`137C`/`13BC`, Ifmt `0xFC0A1420..1454`,
  `0xFC0A1D20..1ECC`, `0xFC0A2420..2ECC`, `0xFC0A1520/1564`, DFE_70 `0xFC0A7018`, `0xFC0A922C/92AC`, port 9 lines
  `0xFC0AC32C`, of0 `0xFC0AD620/D62C/D63C/D314`, camcore/FE/sgc1/sif blocks (`0xF300xxxx`, `0xF301120x`,
  `0xF302xxxx`, `0xF310xxxx`, `0xF312xxxx`, `0xF3203E08`);
- only six family-valued words do not move, and they are not line counts: `0xF3017310/7710` and
  `0xF3217310/7710` (0x00120D72) and `0xFC0982B0/B8` (0xFFFE0D40) hold the same values in the stock 4K 30p crop
  run (2855 lines, T1 trace), i.e. they are mode-independent constants.
- Conclusion [O, QEMU]: the rule sets every line-count word consistently; R1 does not carry the a6400 ceiling
  defect. Caveat: QEMU does not model the sensor or the pixel pipeline; only words the firmware writes are seen.

### 1.3 D14 mask origin at c = 0 (open item e)

Rows >= +420 put the window first row below 164, so the block triple is c = 0 (0/21/27, the A2 triple). The mask
origin shift S = rows/2 + term was measured only for c = 2 (term 4, A3rL S = 78 [HW]). Two c = 0 candidates:
- term 8 = 2(4 - c), the continuation of the measured rule; at +624 it gives 0x00040101, which is the value the
  a6400 full-gate mod uses (`ALTERNATIVES.md` 2.1; its rule differs, weak support) -> used by R750/R739/R731/R726;
- term 12 (A3 fit S = 86 alternative) -> R739m (origin 34).
QEMU cannot decide (no sensor/PD model). **Decision: both, as a camera bracket: R739 vs R739m.** A wrong origin
shows as regularly spaced defect rows (PD rows not masked/replaced), not as a crash. Note: the DFE receives
3519 + rows lines (`0xFC0A1224`) against a 4096-row mask; at +600/+624 the last ~23-47 rows are beyond the mask
range for either origin (bottom-edge risk, already true for A2 on hardware).

### 1.4 RC fit (open item d)

FitAspect input model (QEMU Q12, `RCBODY_QEMU_A3R_Q12`): W 3000.67, H = 1762.42 + 0.5 (rows - 148). R750 H 1936.4
(field 1.550): 3:2 would crop 3.2 % of the width, so the 15:9 body with 20:13 (1.538, keeps the height, 0.7 % width
margin). R739 H 1966.4 (1.526): no num:den with num <= 24 (torn-mix bound) fits in (1.5, 1.518], so 3:2 (crops
1.7 % width). R731 1988.4 (1.509): 3:2 crops 0.6 %. R726 2000.4 (1.500): 3:2 exact (Q12 margin 131/12290724).
QEMU REC (clmp probe, FitAspect H in / output): R750 1936.35 -> 1969.89 x 1280.43 (20:13), R739/R739m 1966.08 ->
1969.89 x 1313.26 (3:2), R731 1988.58 -> 3:2, R726 2000.02 -> 3:2 (full output height in every 3:2 rung): the
model holds to < 0.4 Q12 px.
Expected desqueeze (encoder 3840 x 2160): output aspect / (16/9): R750 0.865 (x 1.156 vertical stretch, i.e.
desqueeze horizontally by 20:13 / 16:9 = 0.865), R739/R731/R726 0.844 (3:2 / 16:9).

### 1.5 What R1 tests (and stop rules)

`ALTERNATIVES.md` 2.2 / `LIMIT_MODEL.md`: with v25 P760 clean (1.000 w/clk), the open question is where the a7 III
breaks between 1.000 and 1.075 (D1/A2 broken, 2/3 picture). R750 (1.013) is the safety rung, R739 (1.028) is the
98 % rung (97.9 % after rounding rows to 4), R731 (1.040) = the a6400 proven rate, R726 (1.047) = 99.7 %. Load only if v25 P760 was clean; test from
R750 upward and stop at the first rung that shows the 2/3 (k = 1.5) picture.

## 2. v26 open items of the read-side-crop design (W-modes), resolved for the record

### 2a. FE u16 values (20 unresolved in `v26_fullheight/work/fe_changed.txt`)

Structural model [O from the 4K24 and C30 records]: the W-mode keeps the 4K24 FE geometry and narrows each half's
input by D = 4(760 - W) px; output side and the right-half output start kR = 1912 stay stock.
- Resolved by exact stock-mode identities (hold in both 4K24 and C30): +0x0EA = start - 32 (IW), +0x0EC = +0x0EA +
  (kR mod 16) (IW), +0x13A R = +0x0EA/4 - 1 (HW4), +0x23C R = +0x0EC/2 (HW2), +0x264 = mean of the halves' +0x014
  (IW: 3012 - 4D, not the design's 2856), L +0x22A = (L+0x080 - 2)/2 (HW2), +0x3BA/+0x3C2 = +0x080/4 - 1 and
  +0x3CE = +0x080/4 - 23 (HW4); right phase +0x210 = (kR x step) mod 16384 (exact in both modes).
- Keep stock: +0x0D8 R / +0x0DC L,R (functions of kR mod 16, unchanged), +0x3D6 R (C30-only field; the design's
  interpolation would write garbage), +0x514 R / +0x524 R (the +-12 group the design keeps).
- No formula found: +0x2C4 / +0x2C8 R (38/15100 vs 10/11764) and +0x2D0 (259/341) -> kept stock; the H step was
  chosen so that the right half's local geometry stays stock (kR s'/4096 - start' in [48, 52)): W720 s' 5938 /
  phase 15728, W696 5732 / 15072, W664 5458 / 15472 (design's 5956/5762/5502 rejected). Residual risk: the three
  stock-kept words if they depend on the step.

### 2b. mux / of0 / l54: read or write side of port 9 [O, QEMU p33_A3rL17]

In live view l54 carries 760 words (0x03000029: offset 41) while of0 `0xFC0AD620` = 520 words and mux 701C = 520 /
7068 = 2080 px, and l54's offset follows the link block (lnk 0x1C20 46 in LV / 37 in REC, l54 41 / 33). mux total
lines 3426 = FE input lines; of0 D314 = lines x W/8 - 1 holds in LV. => **l54 is sensor/write side: keep stock.
mux0 and of0 are read/output side: change with W.** REC programming order: l54 -> of0 -> mux0 -> ports 5/6/9.
No stock mode programs a port-9 sub-window (read crop is new territory); DMA x/width are 64-byte multiples
(x0 multiple of 64; W720 x0 = 128 is 32 px off-centre, W712 x0 = 192 is centred).

### 2c. s92 block

Never written to MMIO in the captured ranges; in C30 its values describe the sensor crop window in 4-px units of
the full 6080 line (start 128 -> 512 px, size 1264 -> 5056). => sensor-side descriptor, **keep stock**. A REC run
with a RAM trace range on the block was added to R739: the block 0x03E4DD4C..57 is only read (59x per halfword,
av-cam 0x63ce981e..0x63ce9832), never written after boot (`qemu/derived_s92_R739.txt`).

### 2d. FitAspect width

For the W-modes the FitAspect input would be 3000.67 x 2000.4 at H100 (the model above); the read-side crop does
not change the FitAspect input width in the model (it is derived from the FE output, which stays 3928). => 3:2
case keeps the full height for H100. Not measured (no W-mode built).

### 2e. D14 origin at first row 61

Same as 1.3: c = 0, candidates 0x00040101 (term 8) / 0x00000101 (term 12). QEMU cannot decide; in v26 the bracket
is carried by R739 / R739m (same c = 0 question at first row 95).

## 3. Re-questioning the design (task 2)

- Write-side crop instead of read-side: no gain. The write side already runs at sensor pace (525 clk/line,
  ~1.45 words/clk per the two write ports) and is not the suspected limit; only the read side (port 9 -> mux -> of0
  -> FE) runs at the transfer period.
- Fewer words: R1 needs **no** horizontal words at all (only the A2-family vertical set), which is why it is now
  first. It is also the only route whose geometry (R726 = A2) already ran on the camera.
- Widths 736/744 (W-modes): W744 needs >= 1.025 w/clk at H100, i.e. the same rate R739 tests at full width, with
  more new words; it only makes sense after R1 has located the floor. W712 (x0 192, centred, 93.4 %) is a better
  aligned alternative to W720 if W-modes are ever built.
- Narrow lines are not validated by T1/T1b (`ALTERNATIVES.md` 0.3: stock modes scale the sensor line with the
  width); T2 was meant to separate a rate floor from a sensor-line-relative floor (`LIMIT_MODEL.md` 7.6), but it
  targets a list FHD 24p does not use (section 4), so that question stays open in v26.

## 4. T2: FHD pace-only test - built as specified, then dropped from the protocol

**Result [O, QEMU]: the P880 list is not the FHD 24p list.** Stock XAVC S HD 24p 50M REC (run `p33_stockfhd24`,
full frame) programs 0xFC0A1520 = **0x038D0481** (P 910, 1154 lines; list 0x63E1C230, record ref 0x646EF9A8, timing
ROM rows 18/19 = (455, 2640/3300, 910, 1154)). With APS-C/Super 35mm = Manual/On (run `p33_T2s35x`) it is
**0x038D045F** (P 910, 1120 lines; list 0x63E1F404, rows 21/22). The T2 REC run (T2 applied, st=ok, all 8 words at
target through REC) shows the same 0x038D0481 / lead 0x2C5 as stock: no DFE, imager, FE or RC word differs from the
stock FHD 24p REC (`qemu/recdiff_stockfhd24_vs_T2.txt`). So T2 as specified does not change the FHD 24p transfer;
the P880 / 2219-line list (rows 24/25) belongs to another mode that was not identified (not FHD 24p full frame, not
FHD 24p S35). Every stock value in the brief did agree with av-cam.bin; the premise (which list FHD 24p uses) did
not. Per the brief's rule, T2 is dropped: it stays in the binary (Mode index 5, a rebuild would have invalidated
the R-rung QEMU validation of this exact .mod) but the LEEME tells the owner not to select it, and it is not part
of any test. If selected it is harmless for FHD 24p (proved above) and restores err=0 (`p33_T2_off`).

Retarget data for a v27 T2 (not built): FHD 24p full frame = list 0x63E1C230 (transfer word VA 0x63E1C24C
0x038D0481, lead VA 0x63E1C254 0x2C5 = 709 = 910 - 201), ROM rows 18/19 H2 at VA 0x63E21114 / 0x63E2112C (910),
boot-built twins and derived bytes of rows 18/19 at the row-24/25 strides (T14 0x78, derived 0x30: expected
0x04200900 / 0x04200978 and 0x04201A4C / 0x04201A7C; to be confirmed in a QEMU pm dump before use). The P for a
rate test must be recomputed for 1154 lines and the binned line width (unknown).

Original T2 specification (as built):

Stock FHD 23.976p/29.97p (XAVC S HD, NTSC): transfer list 0x63E1ED74 (the only 0xFC0A1520 list with period 880;
referenced once, by record 0x646EF5B0 +0x4C), P 880, 2219 lines, lead 679 = P - 201; timing ROM rows 24 (30p, VMAX
2640) and 25 (24p, VMAX 3300), both H 455, H2 880, 1109 [O av-cam.bin]. Both rows share the list, so both move.
Boot-built twins (T14 row + 0x68) 0x04200BA8 / 0x04200C20 = (880, 1109) and derived bytes 0x04201AAC / 0x04201ADC =
0x2E [O QEMU pm_pre_rt of p33_P760; row 28 0x04201B6C = 0x26, 30 bytes per row].

| site | PA | stock | T2 |
|---|---|---|---|
| transfer word | 0x03E1ED90 | 0x036F08AA | 0x024308AA (P 580, 2219 lines) |
| lead | 0x03E1ED98 | 0x2A7 | 0x17B (P - 201) |
| ROM row 24 H2 | 0x03E211A4 | 880 | 580 |
| ROM row 25 H2 | 0x03E211BC | 880 | 580 |
| T14 row 24 twin | 0x04200BA8 | 880 (boot-built) | 580 |
| T14 row 25 twin | 0x04200C20 | 880 (boot-built) | 580 |
| derived row 24 | 0x04201AAC | 0x2E (boot-built) | 0x1F |
| derived row 25 | 0x04201ADC | 0x2E (boot-built) | 0x1F |

8 units / 14 bytes, NTSC only, no segment shared with any other mode (generator + tests check it). The lead's
brief listed rows 24 and 25; `LIMIT_MODEL.md` said "5 units" counting one row: both rows are written because they
share the list. Occupancy 2219 x 580 = 43 % of the 24p frame. Camera use: set FHD 24p before the mod applies;
FHD 30p also uses the list (expected to run at the same pace; not part of the protocol).

Derived byte and hardware registers (lead question): in the REC windows of P760 (derived 0x26 -> 0x23) and A2
(0x26 -> 0x20), no MMIO word in 0xFC000000-0xFC200000 / 0xF3000000-0xF3400000 / 0xF3500000-0xF4000000 changes
between those values (`QEMU_V26_RESULTS.md` 3). **No: the derived byte does not reach a captured hardware register
directly** (R739 run with a RAM trace on the derived bytes: written once at boot by av-cam 0x63ced812, rewritten by the mod,
read 182x as part of word 0x04201B6C by av-cam 0x63ced4bc; `qemu/derived_s92_R739.txt`).

## 5. Menu, selection, refusal rules (unchanged mechanics)

- Page 1: Back, Mod Status, Mode, Guard 0x40, DFE log, **Full height** (the v25 "Pace test" slot; the log key stays
  `pace=`). Page 2 (unreachable): PAL B, RC fit (defaults Refuse / Auto).
- Full height != Off applies that rung only while Mode = Off; both set -> `st=refused_two_selections
  nothing_written`.
- All v26 modes NTSC only (`st=refused_ntsc_only` on 50 Hz), apply in stills only, restore on Mod Status OFF in
  stills, fail closed on any non-stock segment (`refused_not_stock` / `refused_mixed`), writes only the listed
  av-cam pages (PA = VA - 0x60000000, inside memrsv 0x02E68000-0x048C6000, never the first MiB).

## 6. Risks

- R rungs: the 2/3 (k = 1.5) picture at some rung = the floor (expected failure class of D1/A1/A2). The camera keeps Guard 0x40 set (`ALTERNATIVES.md` 0.4), so lost sync stutters instead
  of restarting.
- c = 0 mask origin unmeasured (bracket R739/R739m); bottom ~23-47 rows beyond the 4096-row mask at +600/+624.
- R750 writes two av-cam code bytes without I-cache maintenance (as A3rL17/P780/P760).
- T2: inert for FHD 24p (section 4); do not select it.
- QEMU does not model the image path; all "clean" statements are about register programming and exceptions only.

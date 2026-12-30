# v26 candidate: full 3:2 height at 4K 23.976p with narrower lines (desk design)

Date: 2026-12-18. Desk only:
- no QEMU started (the one running instance, `p33_dev4k30`, belongs to the v25 agent and was not touched); no camera,
  USB, sudo, `/dev/mem` or git;
- read only: av-cam.bin (sha256 `e1b0f84e...bbe7`), the v24 lab-generator snapshot, the kit header, existing QEMU
  traces in `~/a7m3-runs/` (`p29L_stock-20261216T182026Z-mem`, `p29L_A2-...`), `v23/qemu/`, `v23/inv/a2_scratch/`;
- written: only this folder and the session scratchpad.

Tags: [O] observed in firmware bytes or a saved QEMU trace, [HW] camera result, [I] inference, [H] hypothesis.
PA = VA - 0x60000000; file offset = VA - 0x635C6000.

Files (`work/`, hashes in `work/SHA256SUMS`):
- `v26_words.py` -> `v26_words_out.txt`: timing table, vertical set (lab generator, read-only import), horizontal set
  with stock bytes re-read from av-cam.bin and register-address checks (`checks failed: 0`). Authoritative word list.
- `dslot.py` -> `slots_4k24_c30.txt`: every DFE descriptor slot of 4K24 (`0x646EEED0`) vs 4K30 crop (`0x646EFC18`).
- `ferec.py` -> `ferec_out.txt`: FE records 10/26 (4K24 left/right) vs 20/2 (4K30 crop), every u16.
- `fe_changed.txt`: the FE horizontal u16 that the design changes (Appendix A2).

## 0. Short answer

1. **100 % height at 23.976p is plausible only in one branch: T1 says "rate limit"** (the 4K30 crop runs clean at
   period 707 with 632-word lines). Then a full-height mode with lines of W < 760 words fits, because the period
   needed for full height (P 726 at the 98.3 % occupancy cap, 4061 transfer lines) is the same for any width and only
   the words per clock fall with W. If T1 breaks (2/3 signature), the limit is a minimum period and **no line width
   reaches 100 % at 23.976p**; only a lower frame rate does (section 4).
2. **Design choice (new): crop on the read side, at port 9.** [O] Port 9 (descriptor slot +112, registers
   `0xFC0AC320/24/28/2C`) is a separate DMA channel that reads the 6080-byte frame-memory lines with explicit
   x / width / skip fields (bytes, written as words x 8 by `0x63CE88EA/88F8/8906`). The two write channels (ports 5/6,
   `0xFC0A9220..` / `0xFC0A92A0..`) already use x and skip to place the halves. Reading x0..x0+8W instead of 0..6080
   narrows every downstream line while the sensor, receivers, link, image/defect stage and the frame-memory writes
   stay exactly as in the hardware-run A2 set. Two consequences:
   - the Mode C failure class (sensor/receiver layout out of step with the DFE programs, kit test 22) is avoided,
     because nothing upstream of memory changes horizontally;
   - the phase-detect/defect correction runs before the crop, so **no PD-column x-origin problem** (the open risk of
     FINDINGS 3.4) [I].
3. **Mode table** (H100 = A2 vertical set, +624 rows, 4061 lines, P 726; width % of the stills frame):

   | mode | W words | line px | height | width | words/clk | px/clk | needed floor |
   |---|---|---|---|---|---|---|---|
   | v26-W720 | 720 | 5760 | 99.7 % | 94.4 % | 0.992 | 7.93 | >= 0.992 (between P760 and P770 of v25) |
   | v26-W696 | 696 | 5568 | 99.7 % | 91.2 % | 0.959 | 7.67 | >= 0.959 (P780 clean covers it) |
   | v26-W664 | 664 | 5312 | 99.7 % | 87.0 % | 0.915 | 7.32 | >= 0.915 (**below the proven 0.923**) |
   | H98 variant | same W | | 98.0 % (+556 rows, P 739) | same | 0.974 / 0.942 / 0.899 | | relaxes the rate by 1.8 % |

4. **New territory:** every horizontal word (2 port-9 words, 3 mux, 3 of0, 4 l54, 138 FE-record u16 by rule plus
   20 FE u16 whose rule is unresolved). None was changed by any earlier version. The vertical set is the
   hardware-run A1/A2 set (kit test 24) except three values: period 726 (inside the hardware-run range 707..823),
   derived byte 0x21, and the mask origin for first row 61 (4 or 0: the unresolved c = 0 term).
5. **Period-floor audit (task B): no firmware floor exists.** No clamp, `min()` or alternative configuration on the
   transfer period anywhere in the code path; the FE/sgc1 line generator very probably runs a 420-clk period in live
   view [O value, I state]; no stock mode runs the channel-1 transfer generator below 800. So a period floor, if any, is a hardware
   property of the transfer generator / read DMA, which only T1 can reveal (section 2).
6. **Other routes (task C): no new viable route.** The one new idea worth keeping is a fallback: a 4K30-crop clone at
   24p (stock-consistent C30 horizontal chain, 82.8 % width, 0.871 words/clk at P 726). Everything else is either a
   small trim (+1-2 %) or rejected (section 3).

## 1. Task A: full-height narrow-line mode

### 1.1 Timing [O constants, I model]

- Frame 3,003,000 clk (SGC `0xFC0A1120` = 524/5719 in every 4K capture). Transfer lines = 3437 + R.
- H100: R = 624 (A2 window, first row 61, count field 2018), 4061 lines. P at cap 0.983 = **726** (98.18 %);
  P at 100 % = 739. H98: R = 556 (first row 95), 3993 lines, P **739** at the cap.
- Words/clk and px/clk per width (from `v26_words_out.txt` section 1):

  | W | width % | P726 w/clk | P739 w/clk | FE active px/half/clk at P726 |
  |---|---|---|---|---|
  | 760 | 99.6 | 1.047 | 1.028 | 4.26 |
  | 744 | 97.5 | 1.025 | 1.007 | 4.18 |
  | 720 | 94.4 | 0.992 | 0.974 | 4.04 |
  | 696 | 91.2 | 0.959 | 0.942 | 3.91 |
  | 664 | 87.0 | 0.915 | 0.899 | 3.74 |
  | 632 | 82.8 | 0.871 | 0.855 | 3.56 |

- Width % = 8W/6080 x 99.6 % (stock 6080 px = 99.6 % of the stills width [HW]). W is a multiple of 8 so that every
  64-byte burst count stays integral (`0xFC0AD314` = lines x W/8 - 1 [O rule, stock and C30]).
- Proven [HW]: 0.923 clean (P823), 1.075 broken (P707). v25 brackets the floor at full width.

### 1.2 How stock narrows a line: 4K24 vs 4K30 crop [O]

The 4K30 crop (record `0x646EFC18`) narrows in the **sensor** (mode byte `0x0001` 0x16 -> 0x18, cbreak 2.2), so
every horizontal list moves: receivers (`0x220/0x244/0x25C/0x26C/0x2B0`, rcv1 also `0x258/0x290/0x294/0x2A0`), links,
image lists, ports 5/6/9 (stride 6080 -> 5056; halves 2816/3264 -> 2432/2624), of0, mux, l54, the FE records and the
s92 block (`slots_4k24_c30.txt`, `ferec_out.txt`). It also widens the FE output (2016 -> 2088 per half, H step
6281 -> 5238), so its post-FE chain differs from 4K24. Copying C30 words into the 4K24 sensor layout is exactly the
mixture that failed as Mode C. The read-side crop takes from C30 only the **form** of the read-side words (which
fields scale with W) and keeps the 4K24 write side and the 4K24 FE output.

Words that set the line width on the read side, with their observed scaling [O: both stock points satisfy the rule]:

| word (stock PA) | register | 4K24 | C30 | rule |
|---|---|---|---|---|
| `0x03E17974` port 9 w0 | `0xFC0AC320` x / stride | x 0, stride 6080 | x 0, stride 5056 | x0 << 16 \| 6080 (stride kept: buffer unchanged) |
| `0x03E17978` port 9 w1 | `0xFC0AC324` width (`+0x28` skip = stride - width) | 6080 | 5056 | 8W << 16 |
| `0x03E1BF24` mux0 | `0xFC0A701C` words/line | 760 | 632 | W |
| `0x03E1BF54` mux0 | `0xFC0A7068` px/line | 6080 | 5056 | 8W |
| `0x03E1BF1C` mux0 | `0xFC0A7018` total | 760 x 3426 | 632 x 2852... | W x (3426 + R) |
| `0x03E17584` of0 | `0xFC0AD620` | 760 / 3436 | 632 / 2854 | W << 16 \| (lines - 1) |
| `0x03E17594` of0 | `0xFC0AD62C` | 759 / 3436 | 631 / 2854 | (W - 1) << 16 \| (lines - 1) |
| `0x03E17604` of0 | `0xFC0AD314` | 3437 x 95 - 1 | 2855 x 79 - 1 | lines x W/8 - 1 |
| `0x03E1B1E0/1F0/200/210` l54 | `0xFC099120/2C/34/3C` hi | 768/759/759/760 | 640/631/631/632 | W+8 / W-1 / W-1 / W |
| FE rec +0x12C (-> sgc1 `0xF312034C`) | active, 4-px units of the full line | 1520 | 1256 | 2-point interpolation (S4 class) |

- l54 low halves 33 (4K24) vs 25 (C30): one of cbreak's "start offsets 8 units smaller in crop", tied to the sensor
  line layout. Kept at 33 [I].
- s92 block (`0x63E4DD4C`, 12 words, groups {total, start, size} = {42/1520, 4/0, 34/1520} in 4K24, {42/1520, 8/128,
  26/1264} in C30): it describes the crop window in 4-px units of a 1520-wide field (C30: x 128..1392 = the centred
  5056-px crop) [O values, I meaning]. No hardware-run mode ever changed it (A3rL/A3rL17 run with it stock). Possibly
  the "EE frame / crop frame ratio" input of CalcRC. **Keep stock in the first build**; QEMU must show whether CalcRC or
  the FitAspect input reads it.

### 1.3 Mode design (word level)

**Vertical set (all three widths):** `rule_targets(624, {"ntsc": 726}, triple="rule")` of the lab generator =
kit test 24 (the A1 set that ran on hardware) with only these differences [O, `v26_words_out.txt` section 2]:

| PA | stock | A1/A2 (hardware-run) | v26 H100 | v26 H98 |
|---|---|---|---|---|
| `0x03E19CE4` transfer (P-1, lines-1) | 0x03430D6C | 0x02C20FDC | **0x02D50FDC** (725/4060) | 0x02E20F98 (738/3992) |
| `0x03E19CEC` lead | 635 | 635 (A1) / 506 (A2) | 635 (keep, A1 precedent) or 525 (P - 201) | 635 or 538 |
| `0x03E21204` + runtime `0x04200D88` H2 | 836 | 707 | **726** | 739 |
| `0x04201B6C` derived byte round(24P/525) | 0x26 | 0x20 | **0x21** | 0x22 |
| triple 0x0012/0x002C/0x002E | 23/4/17 | 27/0/21 | 27/0/21 (first row 61, c = 0) | 27/0/21 (first row 95) |
| FE V step | 5818 | 6888 | 6888 (D2: obeyed [HW]) | 6771 |
| D14 `0x03E16AEC` / `0x03E17B68` | 0x01440101 | 0x01440101 (never corrected; A2 never clean) | **0x00040101** (c = 0 term 8) or **0x00000101** (term 12) | 0x00260101 or 0x00220101 |

- D14 origin = 324 - S, S = R/2 + (c = 0 term). The c = 0 term is 8 by the A3r-derived formula 2(4 - c), or 12 by the
  alternative A3 fit (S 86 instead of 82). Both origins are >= 0 and the mask end (origin + lines = 4065 / 4061) stays
  inside 4096. **Budget a bracket clip** (both origins in one load; `rowhf.py` Cb row HF decides; the A3r site-fit
  method `shift_fit.py` gives the residual if both show lines).
- Origin 0 is the edge of the mask table. If S came out larger than 324 for any reason, the rule has no solution
  (negative origin): a hard limit of the mask approach at full height [I].

**Horizontal read-side set (new territory)** — full list in Appendix A; values per W from `v26_words_out.txt`:

| item | W720 | W696 | W664 |
|---|---|---|---|
| port 9 x0 (px, 64-byte aligned) / width | 128 / 5760 | 256 / 5568 | 384 / 5312 |
| port 9 w0 / w1 | 0x008017C0 / 0x16800000 | 0x010017C0 / 0x15C00000 | 0x018017C0 / 0x14C00000 |
| mux `0x7018` / `0x701C` / `0x7068` | 0x002C7EA0 / 720 / 5760 | 0x002B02F0 / 696 / 5568 | 0x002908B0 / 664 / 5312 |
| of0 `0xD620` / `0xD62C` / `0xD314` | 0x02D00FDC / 0x02CF0FDC / 0x000593B1 | 0x02B80FDC / 0x02B70FDC / 0x0005641A | 0x02980FDC / 0x02970FDC / 0x000524A6 |
| l54 `0x120/0x12C/0x134/0x13C` | 0x02D80021 / 0x02CF0021 x2 / 0x02D00021 | 0x02C00021 / 0x02B70021 x2 / 0x02B80021 | 0x02A00021 / 0x02970021 x2 / 0x02980021 |
| FE0 input 0..L, FE1 input from 8W-R (overlap 288 kept) | 0..3008, 2720..5760 | 0..2912, 2624..5568 | 0..2784, 2496..5312 |
| FE active px/half (stock 3096) | 2936 | 2840 | 2712 |
| FE H step `+0x20C` (stock 6281) | 5956 | 5762 | 5502 |
| FE output per half | 2016 x 2388 (stock) | same | same |

FE-record rule classes (rec 10 = FE0 left at `0x03E0D798`, rec 26 = FE1 right at `0x03E12B98`; u16 counts over both):
- IW (56): half input widths (3168, 3156, 3016, 3004, 3096, 3104, 3092, 3200, 3176 ...): stock - 4(760 - W).
- HW4 (42): half widths in 4-px units (792, 807, 791, 815, 799, 773 ...): stock - (760 - W).
- HW2 (19): half widths in 2-px units (1583, 1567, 1549, 1522, 1536): stock - 2(760 - W).
- S4 (17): full-line widths in 4-px units (1512, 1519, 1520, 1518, 1527): two-point interpolation 4K24 <-> C30.
  These feed the sgc1 line generator `0xF3120320..035C` through `0x637868BC` [O QEMU: rec +0x108/+0x10A ->
  `0xF3120320` = 1527/3426, rec 26 +0x13A 711 -> `0xF312135C` hi].
- 1.5 x half input (2): `+0x258` 4752 = 1.5 x 3168: stock - 6(760 - W).
- HSTEP (2): `+0x20C` = round(6281 x active/3096).
- KEEP (40): small offsets/margins (34, 42, 12, 8, 40 ...). C30 changes them with the sensor mode; the read crop does
  not move the sensor layout, so they stay [I].
- OUT (236): output-side values (2016, 2388, 1968, 1912, 16380 ...): stay stock, so everything after the FE (RC
  input, strips, encoder) stays the 4K24/A2 chain.
- **UNRESOLVED (20)**: right-half phase `+0x210` (16184 vs C30 4128), `+0x0EA/0x0EC` (2848/2856 vs 2304),
  `+0x23C` 1428, `+0x2C8` 15100, `+0x264` 3012 (both), `+0x0D8/+0x0DC`, `+0x22A` L, `+0x3BA/3C2/3CE` L, `+0x13A` R
  711 (right start/4 - 9 by the 4K24 numbers but not by C30's), `+0x3D6` R, `+0x2D0`, `+0x514`, `+0x524`. The two-point
  interpolation is printed only as a starting value. The right-half phase and start must make the two FE halves
  stitch at the centre: **derive them from the FE geometry, or the seam will be visible**. A QEMU run does not check
  stitching; a single camera clip at the centre seam does.

**RC:** with the FE output kept at 2016 x 2388 per half, RC case 3:2 (byte 0x0E at PA `0x035D6432`, hardware
precedent v21 A2 + 3:2) keeps the whole field **if** the FitAspect input stays 3000.7 x 2000.4 as in A2 [I]. Field
aspect in stills pixels = 8W x 0.983 / 3989: 1.419 (W720), 1.372 (W696), 1.309 (W664). Post desqueeze (vertical):
x1.253 / x1.296 / x1.358 (3840x2160 -> 3840x2705 / 2799 / 2934). If QEMU shows the FitAspect width following the
field, set the exact aspect with the A3rL17 CalcRC-immediates route (proven on hardware, v24).

**Expected log size:** about 206 vertical words + 12 list words + about 160 FE halfwords; units must be computed by
the build (many FE u32 words carry a vertical and a horizontal half that both change).

### 1.4 QEMU gate for a v26 build (not run here)

1. Readback: `0xFC0AC320/24/28/2C` = x0 / 8W / 6080 - 8W / 4060; `0xFC0A701C/7068`, `0xFC0AD620/D314`; FE
   `0xF3011200..`/`0xF3111200..` input widths and H step; sgc1 `+0x34C` = the S4 value and `+0x360` hi = floor(8 x 726/3)
   = 1936.
2. FitAspect input / clmp rect (decides the RC case), and whether anything reads s92.
3. Whether any write-side word (ports 5/6, img/lnk, rcv) is recomputed by firmware from the read-side words (it
   must not change).
4. The usual: restore `err=0`, setdiff against A2 only on horizontal words + period.
QEMU cannot show the rate limit, the stitching, or PD artefacts.

### 1.5 Risks

| risk | signature | bound |
|---|---|---|
| period/rate beyond the floor | D1/A2 picture (2/3, stale left, wrapped right) | D1/A1/A2 restored err=0 at P707 [HW] |
| read-side set inconsistent | Mode C class: no valid frames / stale sheared buffer | RAM-only, battery pull |
| FE stitch (unresolved words) | visible seam or doubled column band at the centre | cosmetic; fix the phase/start words |
| mask origin (c = 0 term) | yellow/blue row lines | bracket clip; cosmetic |
| FE step 6888 with a full clean picture | never seen clean above 6072 | D2 obeyed 6888 [HW] |
| RC crops the height | sy smaller than predicted | QEMU FitAspect check; immediates route |

## 2. Task B: period-floor audit

| # | candidate | finding | evidence |
|---|---|---|---|
| B1 | code clamp/min on the transfer period | none: `0xFC0A1520`/`0x1524` appear only as data in the six channel-1 lists (`0x63E16D80, 19CE0, 1C248, 1E638, 1ED8C, 1F41C`); written only by the generic list applier `0x637AE312` in stock and A2 traces (A2: 0x02C20FDC accepted unchanged) | [O bytes + trace] |
| B2 | clamp in the sgc1 derivation | none: `0x6377EB40..EB5C` computes 0xC0 x P / clk (`0x635DFF40` = unsigned divide; clk from the global read by `0x63779698`) and stores it with the plain setter `0x63CD1BBE`; D1 shows hi 0x75D (1885) at P707 | [O code + QEMU gate_D1] |
| B3 | clock/divider/lane word set alongside `0x1520/1524` | none: transfer list words `0x1508..0x15B0` identical in all 6+2 lists except period, lines, lead (and `0x1508` on channel 2); SGC clock 72 MHz fixed | [O] (FINDINGS 4, re-checked list addresses) |
| B4 | sgc1 / FE line generator has a minimum period | **probably not**: before the 4K switch the same register holds hi 0x460 = 1120 = floor(8 x 420/3), i.e. a 420-clk line (the LV line), far below 707 | [O value in QEMU `v23/qemu/gate_D1.txt` "base0 0x4600000"; I that it is the LV state, since 420 is the LV H]; LV lines are 2016 px, so this bounds the period of this block, not the rate |
| B5 | sgc1 active width is fixed at 1520 | **no**: it comes from FE record +0x12C (1520 in 4K24, 1256 in C30), so it follows the line width; at narrow W the duty 1520/(8P/3) falls with W | [O bytes; QEMU for 4K24] |
| B6 | any mode with channel-1 transfer period < 800 or a higher transfer clock | none: periods 823 / 836 / 910 / 800 / 880 / 910; channel 2 800. HFR/LV/stills-hi run without the channel-1 generator (H2 = H, mult 1) | [O lists; QEMU LV: no `0x1520` write before the 4K switch] |
| B7 | per-line fixed overhead (affine limit P_min = a + b W) | cannot be excluded: the port-9 read DMA (`0xFC0AC300`, `+0x04` = 0x40000000) and the transfer engine may have per-line setup cost | [I]; T1 + T1b + v25 give two points of the line (section 4 of DECISION_TREE) |
| B8 | `0xF3120354` = 880/1 constant in every capture | unknown role; not a blanking minimum (1520 + 880 > stock 2229) | [O QEMU], [I] |

Verdict: the firmware imposes no floor; the only blocks with no stock precedent below P 800 are the channel-1 transfer
generator and the port-9 read DMA. Rate vs period (vs affine) is a hardware question for T1.

## 3. Task C: other routes to 100 % at 23.976p

| route | evidence | effort | risk | deciding test | verdict |
|---|---|---|---|---|---|
| C1 read-crop narrow lines (this design) | port-9 x/width/skip [O]; rate model [I] | high (about 180 new words) | Mode C class, seam | T1, then one v26 load | **main route if T1 clean** |
| C2 4K30-crop clone at 24p: sensor mode 0x18 + every C30 horizontal list/FE record (stock-consistent), A2-style vertical, 24p timing (the 455/3300 or 525/2860 sensor pairs both give exactly 23.976) | all horizontal values are stock [O]; Mode C failed by mixing, not by this | very high (descriptor pointers, sync programs `+0x14/+0x1C`, FE records, post-FE 2088 chain) | Mode C class | T1, then QEMU | fallback only; 82.8 % width, 0.871 w/clk at P726 (inside the proven rate) |
| C3 occupancy/blanking/overhead trims | cap 0.983 -> 1.0 gives P 739; -25 overhead lines +0.6 % | low | black level if OB lines cut | none needed | trim only: about +13 words of W, not a route |
| C4 dual-channel split (ch2 transfer for the right half) | ch2 engine exists [O], no stock template | very high | high | none cheap | park |
| C5 denser pixel format | only codes 0x2C/0x2D/0x31; 0x31 is the densest [O] | - | - | - | rejected |
| C6 vertical pre-decimation before memory (filtered, not skipping) | no DFE vertical scaler before memory found in any 4K/stills list [I] | unknown | quality | - | no evidence; rejected |
| C7 full width at full height | needs floor >= 1.047; D1 broke at 1.075 | low (pace only) | D1 class | C30 pace series at P 605/615 | about 10 % chance |
| C8 lower frame rate | sure to fit | moderate (timing) | non-standard rate | - | the only route if T1 breaks |

No other viable route was found.

## 4. Open items

1. T1/T1b results (rate vs period vs affine).
2. FE right-half phase `+0x210` and the other 19 unresolved FE u16: derive from the FE scaler geometry before a build.
3. Dataflow order of mux / of0 / l54 relative to port 9 [I]: the design assumes they are on the read side because
   they are single-stream (760 words) like port 9, while the write side is split in two halves (ports 5/6, rcv0/1,
   lnk0/1, img0/1). If QEMU shows they belong to the write side, leave them at 760.
4. s92 role; FitAspect width at narrow lines.
5. The c = 0 mask term (4 rows).

## Appendix A. Word lists (copies from `work/v26_words_out.txt`)

### A1. Read-side list words

```
PA | size | block | field | stock 4K24 | C30 | rule | W720 | W696 | W664
0x03e17974 | u32 | port9 | x<<16|stride | 0x000017c0 | 0x000013c0 | x0<<16|6080 (stride kept) | 0x008017c0 | 0x010017c0 | 0x018017c0
0x03e17978 | u32 | port9 | width<<16 | 0x17c00000 | 0x13c00000 | 8W<<16 | 0x16800000 | 0x15c00000 | 0x14c00000
0x03e1bf1c | u32 | mux0 0xFC0A7018 | W*(3426+R) total | 0x0027baf0 | 0x001b80e0 | W*(3426+624) | 0x002c7ea0 | 0x002b02f0 | 0x002908b0
0x03e1bf24 | u32 | mux0 0xFC0A701C | words/line | 0x000002f8 | 0x00000278 | W | 0x000002d0 | 0x000002b8 | 0x00000298
0x03e1bf54 | u32 | mux0 0xFC0A7068 | px/line | 0x000017c0 | 0x000013c0 | 8W | 0x00001680 | 0x000015c0 | 0x000014c0
0x03e17584 | u32 | of0 0xFC0AD620 | W<<16|lines-1 | 0x02f80d6c | 0x02780b26 | W<<16|(lines-1 from vertical) | 0x02d00fdc | 0x02b80fdc | 0x02980fdc
0x03e17594 | u32 | of0 0xFC0AD62C | W-1<<16|lines-1 | 0x02f70d6c | 0x02770b26 | (W-1)<<16|.. | 0x02cf0fdc | 0x02b70fdc | 0x02970fdc
0x03e17604 | u32 | of0 0xFC0AD314 | lines*W/8-1 | 0x0004fb72 | 0x00037108 | 4061*W/8-1 | 0x000593b1 | 0x0005641a | 0x000524a6
0x03e1b1e0 | u32 | l54 0xFC099120 | (W+8)<<16|33 | 0x03000021 | 0x02800019 | (W+8)<<16, lo 33 kept [C30 25, I] | 0x02d80021 | 0x02c00021 | 0x02a00021
0x03e1b1f0 | u32 | l54 0xFC09912C | (W-1)<<16|33 | 0x02f70021 | 0x02770019 | (W-1)<<16, lo 33 kept [C30 25, I] | 0x02cf0021 | 0x02b70021 | 0x02970021
0x03e1b200 | u32 | l54 0xFC099134 | (W-1)<<16|33 | 0x02f70021 | 0x02770019 | (W-1)<<16, lo 33 kept [C30 25, I] | 0x02cf0021 | 0x02b70021 | 0x02970021
0x03e1b210 | u32 | l54 0xFC09913C | (W+0)<<16|33 | 0x02f80021 | 0x02780019 | (W+0)<<16, lo 33 kept [C30 25, I] | 0x02d00021 | 0x02b80021 | 0x02980021

```

### A2. FE-record horizontal u16 changed by the design (OUT/KEEP classes omitted; vertical halves come from the generator set)

```
PA | half | +off | stock 4K24 | C30 (rec 20/2) | class | W720 | W696 | W664
0x03e0d798 | L | +0x000 | 3168 | 2752 | IW (half input width, -4(760-W)) | 3008 | 2912 | 2784
0x03e0d7a0 | L | +0x008 | 3168 | 2752 | IW (half input width, -4(760-W)) | 3008 | 2912 | 2784
0x03e0d7a8 | L | +0x010 | 3156 | 2746 | IW (half input width, -4(760-W)) | 2996 | 2900 | 2772
0x03e0d7ac | L | +0x014 | 3016 | 2512 | IW (half input width, -4(760-W)) | 2856 | 2760 | 2632
0x03e0d7b4 | L | +0x01c | 3016 | 2512 | IW (half input width, -4(760-W)) | 2856 | 2760 | 2632
0x03e0d7bc | L | +0x024 | 3004 | 2506 | IW (half input width, -4(760-W)) | 2844 | 2748 | 2620
0x03e0d7c0 | L | +0x028 | 3096 | 2680 | IW (half input width, -4(760-W)) | 2936 | 2840 | 2712
0x03e0d7c8 | L | +0x030 | 3096 | 2680 | IW (half input width, -4(760-W)) | 2936 | 2840 | 2712
0x03e0d7d0 | L | +0x038 | 3084 | 2674 | IW (half input width, -4(760-W)) | 2924 | 2828 | 2700
0x03e0d7d4 | L | +0x03c | 3168 | 2752 | IW (half input width, -4(760-W)) | 3008 | 2912 | 2784
0x03e0d7dc | L | +0x044 | 3168 | 2752 | IW (half input width, -4(760-W)) | 3008 | 2912 | 2784
0x03e0d7e4 | L | +0x04c | 3156 | 2746 | IW (half input width, -4(760-W)) | 2996 | 2900 | 2772
0x03e0d818 | L | +0x080 | 3104 | 2768 | IW (half input width, -4(760-W)) | 2944 | 2848 | 2720
0x03e0d820 | L | +0x088 | 3104 | 2752 | IW (half input width, -4(760-W)) | 2944 | 2848 | 2720
0x03e0d828 | L | +0x090 | 3092 | 2746 | IW (half input width, -4(760-W)) | 2932 | 2836 | 2708
0x03e0d840 | L | +0x0a8 | 3168 | 2752 | IW (half input width, -4(760-W)) | 3008 | 2912 | 2784
0x03e0d848 | L | +0x0b0 | 3168 | 2752 | IW (half input width, -4(760-W)) | 3008 | 2912 | 2784
0x03e0d850 | L | +0x0b8 | 3156 | 2746 | IW (half input width, -4(760-W)) | 2996 | 2900 | 2772
0x03e0d854 | L | +0x0bc | 3168 | 2752 | IW (half input width, -4(760-W)) | 3008 | 2912 | 2784
0x03e0d85c | L | +0x0c4 | 3168 | 2752 | IW (half input width, -4(760-W)) | 3008 | 2912 | 2784
0x03e0d864 | L | +0x0cc | 3156 | 2746 | IW (half input width, -4(760-W)) | 2996 | 2900 | 2772
0x03e0d874 | L | +0x0dc | 344 | 360 | UNRESOLVED (2-point interp shown, must be derived) | 349 | 352 | 356
0x03e0d898 | L | +0x100 | 3168 | 2752 | IW (half input width, -4(760-W)) | 3008 | 2912 | 2784
0x03e0d8a2 | L | +0x10a | 1527 | 1263 | S4 (full line, 4-px units; 2-point interp) | 1444 | 1395 | 1329
0x03e0d8ae | L | +0x116 | 1519 | 1255 | S4 (full line, 4-px units; 2-point interp) | 1436 | 1387 | 1321
0x03e0d8b6 | L | +0x11e | 1519 | 1255 | S4 (full line, 4-px units; 2-point interp) | 1436 | 1387 | 1321
0x03e0d8bc | L | +0x124 | 1512 | 1256 | S4 (full line, 4-px units; 2-point interp) | 1432 | 1384 | 1320
0x03e0d8be | L | +0x126 | 1519 | 1255 | S4 (full line, 4-px units; 2-point interp) | 1436 | 1387 | 1321
0x03e0d8c4 | L | +0x12c | 1520 | 1256 | S4 (full line, 4-px units; 2-point interp) | 1438 | 1388 | 1322
0x03e0d8d0 | L | +0x138 | 792 | 688 | HW4 (half width, 4-px units, -(760-W)) | 752 | 728 | 696
0x03e0d8d2 | L | +0x13a | 1518 | 1254 | S4 (full line, 4-px units; 2-point interp) | 1436 | 1386 | 1320
0x03e0d8de | L | +0x146 | 807 | 703 | HW4 (half width, 4-px units, -(760-W)) | 767 | 743 | 711
0x03e0d8e6 | L | +0x14e | 791 | 687 | HW4 (half width, 4-px units, -(760-W)) | 751 | 727 | 695
0x03e0d8ee | L | +0x156 | 791 | 687 | HW4 (half width, 4-px units, -(760-W)) | 751 | 727 | 695
0x03e0d8f6 | L | +0x15e | 791 | 687 | HW4 (half width, 4-px units, -(760-W)) | 751 | 727 | 695
0x03e0d8fa | L | +0x162 | 803 | 699 | HW4 (half width, 4-px units, -(760-W)) | 763 | 739 | 707
0x03e0d910 | L | +0x178 | 791 | 687 | HW4 (half width, 4-px units, -(760-W)) | 751 | 727 | 695
0x03e0d92a | L | +0x192 | 807 | 703 | HW4 (half width, 4-px units, -(760-W)) | 767 | 743 | 711
0x03e0d932 | L | +0x19a | 791 | 687 | HW4 (half width, 4-px units, -(760-W)) | 751 | 727 | 695
0x03e0d93a | L | +0x1a2 | 791 | 687 | HW4 (half width, 4-px units, -(760-W)) | 751 | 727 | 695
0x03e0d942 | L | +0x1aa | 791 | 687 | HW4 (half width, 4-px units, -(760-W)) | 751 | 727 | 695
0x03e0d94a | L | +0x1b2 | 791 | 687 | HW4 (half width, 4-px units, -(760-W)) | 751 | 727 | 695
0x03e0d952 | L | +0x1ba | 753 | 627 | HW4 (half width, 4-px units, -(760-W)) | 713 | 689 | 657
0x03e0d956 | L | +0x1be | 738 | 634 | HW4 (half width, 4-px units, -(760-W)) | 698 | 674 | 642
0x03e0d95a | L | +0x1c2 | 800 | 696 | HW4 (half width, 4-px units, -(760-W)) | 760 | 736 | 704
0x03e0d95e | L | +0x1c6 | 805 | 701 | HW4 (half width, 4-px units, -(760-W)) | 765 | 741 | 709
0x03e0d966 | L | +0x1ce | 791 | 687 | HW4 (half width, 4-px units, -(760-W)) | 751 | 727 | 695
0x03e0d97e | L | +0x1e6 | 773 | 669 | HW4 (half width, 4-px units, -(760-W)) | 733 | 709 | 677
0x03e0d986 | L | +0x1ee | 773 | 669 | HW4 (half width, 4-px units, -(760-W)) | 733 | 709 | 677
0x03e0d990 | L | +0x1f8 | 3096 | 2680 | IW (half input width, -4(760-W)) | 2936 | 2840 | 2712
0x03e0d998 | L | +0x200 | 3096 | 2680 | IW (half input width, -4(760-W)) | 2936 | 2840 | 2712
0x03e0d99c | L | +0x204 | 3096 | 2680 | IW (half input width, -4(760-W)) | 2936 | 2840 | 2712
0x03e0d9a4 | L | +0x20c | 6281 | 5238 | HSTEP | 5956 | 5762 | 5502
0x03e0d9b2 | L | +0x21a | 1583 | 1375 | HW2 (half width, 2-px units, -2(760-W)) | 1503 | 1455 | 1391
0x03e0d9ba | L | +0x222 | 1583 | 1375 | HW2 (half width, 2-px units, -2(760-W)) | 1503 | 1455 | 1391
0x03e0d9c2 | L | +0x22a | 1551 | 1375 | UNRESOLVED (2-point interp shown, must be derived) | 1496 | 1463 | 1419
0x03e0d9c6 | L | +0x22e | 1567 | 1359 | HW2 (half width, 2-px units, -2(760-W)) | 1487 | 1439 | 1375
0x03e0d9ca | L | +0x232 | 1549 | 1341 | HW2 (half width, 2-px units, -2(760-W)) | 1469 | 1421 | 1357
0x03e0d9ea | L | +0x252 | 1506 | 1256 | S4 (full line, 4-px units; 2-point interp) | 1428 | 1381 | 1318
0x03e0d9ee | L | +0x256 | 1506 | 1256 | S4 (full line, 4-px units; 2-point interp) | 1428 | 1381 | 1318
0x03e0d9f0 | L | +0x258 | 4752 | 4128 | 1.5 x half input | 4512 | 4368 | 4176
0x03e0d9f2 | L | +0x25a | 3168 | 2752 | IW (half input width, -4(760-W)) | 3008 | 2912 | 2784
0x03e0d9fc | L | +0x264 | 3012 | 2512 | UNRESOLVED (2-point interp shown, must be derived) | 2856 | 2762 | 2637
0x03e0da68 | L | +0x2d0 | 259 | 341 | UNRESOLVED (2-point interp shown, must be derived) | 285 | 300 | 320
0x03e0db52 | L | +0x3ba | 775 | 691 | UNRESOLVED (2-point interp shown, must be derived) | 749 | 733 | 712
0x03e0db5a | L | +0x3c2 | 775 | 691 | UNRESOLVED (2-point interp shown, must be derived) | 749 | 733 | 712
0x03e0db62 | L | +0x3ca | 773 | 673 | HW4 (half width, 4-px units, -(760-W)) | 733 | 709 | 677
0x03e0db66 | L | +0x3ce | 753 | 669 | UNRESOLVED (2-point interp shown, must be derived) | 727 | 711 | 690
0x03e0db78 | L | +0x3e0 | 3104 | 2768 | IW (half input width, -4(760-W)) | 2944 | 2848 | 2720
0x03e0db8e | L | +0x3f6 | 1583 | 1375 | HW2 (half width, 2-px units, -2(760-W)) | 1503 | 1455 | 1391
0x03e0db96 | L | +0x3fe | 1583 | 1375 | HW2 (half width, 2-px units, -2(760-W)) | 1503 | 1455 | 1391
0x03e0db9e | L | +0x406 | 1583 | 1375 | HW2 (half width, 2-px units, -2(760-W)) | 1503 | 1455 | 1391
0x03e0dba2 | L | +0x40a | 1522 | 1314 | HW2 (half width, 2-px units, -2(760-W)) | 1442 | 1394 | 1330
0x03e0dba6 | L | +0x40e | 1536 | 1328 | HW2 (half width, 2-px units, -2(760-W)) | 1456 | 1408 | 1344
0x03e0dbb8 | L | +0x420 | 3168 | 2752 | IW (half input width, -4(760-W)) | 3008 | 2912 | 2784
0x03e12b98 | R | +0x000 | 3200 | 2720 | IW (half input width, -4(760-W)) | 3040 | 2944 | 2816
0x03e12ba0 | R | +0x008 | 3176 | 2720 | IW (half input width, -4(760-W)) | 3016 | 2920 | 2792
0x03e12ba8 | R | +0x010 | 3164 | 2714 | IW (half input width, -4(760-W)) | 3004 | 2908 | 2780
0x03e12bac | R | +0x014 | 3008 | 2512 | IW (half input width, -4(760-W)) | 2848 | 2752 | 2624
0x03e12bb4 | R | +0x01c | 3008 | 2512 | IW (half input width, -4(760-W)) | 2848 | 2752 | 2624
0x03e12bbc | R | +0x024 | 2996 | 2506 | IW (half input width, -4(760-W)) | 2836 | 2740 | 2612
0x03e12bc0 | R | +0x028 | 3096 | 2672 | IW (half input width, -4(760-W)) | 2936 | 2840 | 2712
0x03e12bc8 | R | +0x030 | 3096 | 2672 | IW (half input width, -4(760-W)) | 2936 | 2840 | 2712
0x03e12bd0 | R | +0x038 | 3084 | 2666 | IW (half input width, -4(760-W)) | 2924 | 2828 | 2700
0x03e12bd4 | R | +0x03c | 3168 | 2720 | IW (half input width, -4(760-W)) | 3008 | 2912 | 2784
0x03e12bdc | R | +0x044 | 3168 | 2720 | IW (half input width, -4(760-W)) | 3008 | 2912 | 2784
0x03e12be4 | R | +0x04c | 3156 | 2714 | IW (half input width, -4(760-W)) | 2996 | 2900 | 2772
0x03e12c18 | R | +0x080 | 3104 | 2736 | IW (half input width, -4(760-W)) | 2944 | 2848 | 2720
0x03e12c20 | R | +0x088 | 3104 | 2720 | IW (half input width, -4(760-W)) | 2944 | 2848 | 2720
0x03e12c28 | R | +0x090 | 3092 | 2714 | IW (half input width, -4(760-W)) | 2932 | 2836 | 2708
0x03e12c40 | R | +0x0a8 | 3168 | 2720 | IW (half input width, -4(760-W)) | 3008 | 2912 | 2784
0x03e12c48 | R | +0x0b0 | 3168 | 2720 | IW (half input width, -4(760-W)) | 3008 | 2912 | 2784
0x03e12c50 | R | +0x0b8 | 3156 | 2714 | IW (half input width, -4(760-W)) | 2996 | 2900 | 2772
0x03e12c54 | R | +0x0bc | 3168 | 2720 | IW (half input width, -4(760-W)) | 3008 | 2912 | 2784
0x03e12c5c | R | +0x0c4 | 3168 | 2720 | IW (half input width, -4(760-W)) | 3008 | 2912 | 2784
0x03e12c64 | R | +0x0cc | 3156 | 2714 | IW (half input width, -4(760-W)) | 2996 | 2900 | 2772
0x03e12c70 | R | +0x0d8 | 304 | 296 | UNRESOLVED (2-point interp shown, must be derived) | 302 | 300 | 298
0x03e12c74 | R | +0x0dc | 352 | 360 | UNRESOLVED (2-point interp shown, must be derived) | 354 | 356 | 358
0x03e12c82 | R | +0x0ea | 2848 | 2304 | UNRESOLVED (2-point interp shown, must be derived) | 2678 | 2576 | 2440
0x03e12c84 | R | +0x0ec | 2856 | 2304 | UNRESOLVED (2-point interp shown, must be derived) | 2684 | 2580 | 2442
0x03e12c98 | R | +0x100 | 3176 | 2720 | IW (half input width, -4(760-W)) | 3016 | 2920 | 2792
0x03e12ca2 | R | +0x10a | 1527 | 1263 | S4 (full line, 4-px units; 2-point interp) | 1444 | 1395 | 1329
0x03e12cae | R | +0x116 | 1519 | 1255 | S4 (full line, 4-px units; 2-point interp) | 1436 | 1387 | 1321
0x03e12cb6 | R | +0x11e | 1519 | 1255 | S4 (full line, 4-px units; 2-point interp) | 1436 | 1387 | 1321
0x03e12cbc | R | +0x124 | 1512 | 1256 | S4 (full line, 4-px units; 2-point interp) | 1432 | 1384 | 1320
0x03e12cbe | R | +0x126 | 1519 | 1255 | S4 (full line, 4-px units; 2-point interp) | 1436 | 1387 | 1321
0x03e12cc4 | R | +0x12c | 1520 | 1256 | S4 (full line, 4-px units; 2-point interp) | 1438 | 1388 | 1322
0x03e12cd2 | R | +0x13a | 711 | 575 | UNRESOLVED (2-point interp shown, must be derived) | 668 | 643 | 609
0x03e12cde | R | +0x146 | 815 | 695 | HW4 (half width, 4-px units, -(760-W)) | 775 | 751 | 719
0x03e12ce6 | R | +0x14e | 799 | 679 | HW4 (half width, 4-px units, -(760-W)) | 759 | 735 | 703
0x03e12cee | R | +0x156 | 799 | 679 | HW4 (half width, 4-px units, -(760-W)) | 759 | 735 | 703
0x03e12cf6 | R | +0x15e | 799 | 679 | HW4 (half width, 4-px units, -(760-W)) | 759 | 735 | 703
0x03e12cfa | R | +0x162 | 811 | 691 | HW4 (half width, 4-px units, -(760-W)) | 771 | 747 | 715
0x03e12d10 | R | +0x178 | 799 | 679 | HW4 (half width, 4-px units, -(760-W)) | 759 | 735 | 703
0x03e12d2a | R | +0x192 | 815 | 695 | HW4 (half width, 4-px units, -(760-W)) | 775 | 751 | 719
0x03e12d32 | R | +0x19a | 799 | 679 | HW4 (half width, 4-px units, -(760-W)) | 759 | 735 | 703
0x03e12d3a | R | +0x1a2 | 793 | 679 | HW4 (half width, 4-px units, -(760-W)) | 753 | 729 | 697
0x03e12d42 | R | +0x1aa | 793 | 679 | HW4 (half width, 4-px units, -(760-W)) | 753 | 729 | 697
0x03e12d4a | R | +0x1b2 | 793 | 679 | HW4 (half width, 4-px units, -(760-W)) | 753 | 729 | 697
0x03e12d52 | R | +0x1ba | 793 | 679 | HW4 (half width, 4-px units, -(760-W)) | 753 | 729 | 697
0x03e12d56 | R | +0x1be | 746 | 626 | HW4 (half width, 4-px units, -(760-W)) | 706 | 682 | 650
0x03e12d5a | R | +0x1c2 | 808 | 688 | HW4 (half width, 4-px units, -(760-W)) | 768 | 744 | 712
0x03e12d5e | R | +0x1c6 | 813 | 693 | HW4 (half width, 4-px units, -(760-W)) | 773 | 749 | 717
0x03e12d66 | R | +0x1ce | 793 | 679 | HW4 (half width, 4-px units, -(760-W)) | 753 | 729 | 697
0x03e12d7e | R | +0x1e6 | 773 | 667 | HW4 (half width, 4-px units, -(760-W)) | 733 | 709 | 677
0x03e12d86 | R | +0x1ee | 773 | 667 | HW4 (half width, 4-px units, -(760-W)) | 733 | 709 | 677
0x03e12d90 | R | +0x1f8 | 3096 | 2672 | IW (half input width, -4(760-W)) | 2936 | 2840 | 2712
0x03e12d98 | R | +0x200 | 3096 | 2672 | IW (half input width, -4(760-W)) | 2936 | 2840 | 2712
0x03e12d9c | R | +0x204 | 3096 | 2672 | IW (half input width, -4(760-W)) | 2936 | 2840 | 2712
0x03e12da4 | R | +0x20c | 6281 | 5238 | HSTEP | 5956 | 5762 | 5502
0x03e12da8 | R | +0x210 | 16184 | 4128 | UNRESOLVED (2-point interp shown, must be derived) | 12416 | 10156 | 7142
0x03e12db2 | R | +0x21a | 1583 | 1359 | HW2 (half width, 2-px units, -2(760-W)) | 1503 | 1455 | 1391
0x03e12dba | R | +0x222 | 1583 | 1359 | HW2 (half width, 2-px units, -2(760-W)) | 1503 | 1455 | 1391
0x03e12dc2 | R | +0x22a | 1583 | 1359 | HW2 (half width, 2-px units, -2(760-W)) | 1503 | 1455 | 1391
0x03e12dc6 | R | +0x22e | 1567 | 1343 | HW2 (half width, 2-px units, -2(760-W)) | 1487 | 1439 | 1375
0x03e12dca | R | +0x232 | 1549 | 1325 | HW2 (half width, 2-px units, -2(760-W)) | 1469 | 1421 | 1357
0x03e12dd4 | R | +0x23c | 1428 | 1152 | UNRESOLVED (2-point interp shown, must be derived) | 1342 | 1290 | 1221
0x03e12dea | R | +0x252 | 1506 | 1256 | S4 (full line, 4-px units; 2-point interp) | 1428 | 1381 | 1318
0x03e12dee | R | +0x256 | 1506 | 1256 | S4 (full line, 4-px units; 2-point interp) | 1428 | 1381 | 1318
0x03e12df0 | R | +0x258 | 4752 | 4080 | 1.5 x half input | 4512 | 4368 | 4176
0x03e12df2 | R | +0x25a | 3168 | 2720 | IW (half input width, -4(760-W)) | 3008 | 2912 | 2784
0x03e12dfc | R | +0x264 | 3012 | 2512 | UNRESOLVED (2-point interp shown, must be derived) | 2856 | 2762 | 2637
0x03e12e60 | R | +0x2c8 | 15100 | 11764 | UNRESOLVED (2-point interp shown, must be derived) | 14058 | 13432 | 12598
0x03e12e68 | R | +0x2d0 | 259 | 341 | UNRESOLVED (2-point interp shown, must be derived) | 285 | 300 | 320
0x03e12f52 | R | +0x3ba | 775 | 683 | HW4 (half width, 4-px units, -(760-W)) | 735 | 711 | 679
0x03e12f5a | R | +0x3c2 | 775 | 683 | HW4 (half width, 4-px units, -(760-W)) | 735 | 711 | 679
0x03e12f62 | R | +0x3ca | 775 | 679 | HW4 (half width, 4-px units, -(760-W)) | 735 | 711 | 679
0x03e12f66 | R | +0x3ce | 753 | 661 | HW4 (half width, 4-px units, -(760-W)) | 713 | 689 | 657
0x03e12f6e | R | +0x3d6 | 0 | 679 | UNRESOLVED (2-point interp shown, must be derived) | 212 | 340 | 509
0x03e12f78 | R | +0x3e0 | 3104 | 2736 | IW (half input width, -4(760-W)) | 2944 | 2848 | 2720
0x03e12f8e | R | +0x3f6 | 1583 | 1359 | HW2 (half width, 2-px units, -2(760-W)) | 1503 | 1455 | 1391
0x03e12f96 | R | +0x3fe | 1583 | 1359 | HW2 (half width, 2-px units, -2(760-W)) | 1503 | 1455 | 1391
0x03e12f9e | R | +0x406 | 1583 | 1359 | HW2 (half width, 2-px units, -2(760-W)) | 1503 | 1455 | 1391
0x03e12fa2 | R | +0x40a | 1522 | 1298 | HW2 (half width, 2-px units, -2(760-W)) | 1442 | 1394 | 1330
0x03e12fa6 | R | +0x40e | 1536 | 1312 | HW2 (half width, 2-px units, -2(760-W)) | 1456 | 1408 | 1344
0x03e12fb8 | R | +0x420 | 3168 | 2720 | IW (half input width, -4(760-W)) | 3008 | 2912 | 2784
0x03e130ac | R | +0x514 | 310 | 298 | UNRESOLVED (2-point interp shown, must be derived) | 306 | 304 | 301
0x03e130bc | R | +0x524 | 13749 | 13797 | UNRESOLVED (2-point interp shown, must be derived) | 13764 | 13773 | 13785
```

The vertical set (206 words for H100/H98) is section 2 of `work/v26_words_out.txt`.

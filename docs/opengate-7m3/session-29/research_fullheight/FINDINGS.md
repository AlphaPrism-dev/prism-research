# Full 3:2 height at 4K 23.976p without lowering the frame rate: routes other than pace alone

Date: 2026-12-18. Desk only:
- no QEMU started, no camera, no USB, no sudo, no `/dev/mem`, no git;
- read only: av-cam.bin (sha256 `e1b0f84e8323005a34b43de6dd0083fca712d2c654f0d9716512e0a54631bbe7`, copy in
  `~/a7m3-runs/p31_A3rL-20261217T214000Z-20261217T214000Z/`), saved QEMU traces in `~/a7m3-runs/` (A2 and stock);
- written: only this folder (`research_fullheight/`).

Tags: [O] observed in firmware bytes or a saved QEMU trace, [HW] measured on the camera (earlier reports),
[I] inferred, [H] hypothesis. VA = PA + 0x60000000; file offset = VA - 0x635C6000.

Inputs read first: `OPENGATE_STATUS_AND_ROADMAP.md`, `v25/DESIGN_DRAFT.md`, `v23/inv/a2_readout.md`,
`v23/DESIGN.md`, `static/fullheight.md`.

## 0. Short answer

Ranking of the leads (best first):

| # | lead | verdict | best result at 23.976p | confidence |
|---|---|---|---|---|
| 1 | **Narrower lines + full height** (lead 3) | viable, **but only if the limit is a rate and not a minimum period**. One cheap stock-based test settles that (section 3.2) | **100 % height x 87-94 % width** (87 % at the proven 0.923 words/clk; 94 % if v25 P760 is clean) | medium-low (about 35 %) |
| 2 | Full width at full height (pace only, v25 extended) | needs the floor at >= 1.047 words/clk; D1 broke at 1.075 | 100 % x 99.6 % | low (about 10-15 %) |
| 3 | Blanking / overhead / occupancy (lead 4) | real but small | +1 to +2 % height at any pace | medium (that it helps a little) |
| 4 | Dual-channel split (lead 5) | hardware blocks exist, no stock template, large redesign | unknown | speculative |
| 5 | **ADC / bit depth** (lead 1) | **not a lever**: the limiting stage counts fixed 8-pixel words; no denser format exists in firmware | none | medium-high (that it does not help) |

Key points:
1. [O] The 4K realtime stream already uses a **2x denser word format** than every stills/LV stream: mux format code
   `0x31` = 8 pixels per word (4K24 760 words / 6080 px, 4K30 crop 632 / 5056, FHD 488 / 3904), against codes
   `0x2C`/`0x2D` = 4 pixels per word everywhere else (stills 1519 / 6076, LV 520 / 2080, ...). Words per line = pixels / 8,
   whatever the ADC depth. Lowering the ADC bit depth would not reduce the words, and the sensor link is not the
   bottleneck anyway (sensor line 525 clk, transfer line 836 clk).
2. [O] All eight stock transfer lists (`0xFC0A1500..15B0` and the channel-2 twin) are identical except period, lines
   and lead. There is no clock divider, lane count or interface-rate field that any stock mode switches.
3. [O, QEMU] Live view runs **without the transfer generator** (no `0xFC0A1520` write before the 4K switch) and feeds
   **one FE (FE0 only)** with 2016-px lines at the sensor line pace 420 clk: about 4.8 px/clk on one FE and
   1.24 mux words/clk (4-px words). A2 needed only 4.53 px/clk per FE. So neither a generic per-FE pixel rate nor a
   generic mux word rate explains the 707 break [I, medium]. What remains: the memory-read transfer engine (channel 1),
   the 8-px-word path behind it, or a **minimum transfer period**. No stock transfer list ever uses a period below 800.
4. **This decides lead 3.** With 4061 lines the period must still drop to <= 726, whatever the width. Narrow lines help
   only if the limit is words (or pixels) per clock. If the limit is a minimum period near 800, no width helps and
   only a lower frame rate reaches 100 %.
5. **Recommended next test (cheap, single variable, stock geometry):** the stock **4K 29.97p crop mode** (632-word lines)
   with only its transfer period shortened (section 3.2). At P 707 it runs 0.894 words/clk, *below* the proven 0.923,
   at a period never used in stock. Clean means a rate limit: the narrow-line route is open, and further C30 periods map
   the floor with no row, mask or FE-step change. A 2/3 break means a period limit: the route is closed.

## 1. Where the bottleneck sits (re-checked)

- Sensor: 4K24 reads one row per 525 clk (SGC `0xFC0A1120` = 524/5719) [O]. 4036 rows use 70.6 % of the frame
  [O, a2_readout]. Receiver widths are the same in 4K24 and stills FF (`rcv 0x244` hi 762 in both) [O]. The
  sensor-to-DFE link carries full-width lines at sensor pace without trouble. **It is not the limit.**
- The 4K path is memory-buffered. Ports 5/6/9 are frame-memory ports, and a transfer generator (`0xFC0A1520`
  period/lines, `0x1524` lead, channel 1 only) re-reads lines at period P over about 95-98 % of the frame
  [O, fullheight 2.3/3.2]. The break at P 707 lives in that re-read path or downstream of it [HW D1].
- sgc1 `0xF3120360` hi = floor(8P/3) and `+0x34C` = 1520 = 2 x 760 (active cycles at a clock 8/3 faster) [O, v25 2.1].
  At P 707 the line still has 1885 - 1520 = 365 cycles of horizontal blanking, against 709 in stock.

## 2. Lead 1: ADC / readout bit depth

### 2.1 Evidence

1. **Word formats** (all mux lists `0xFC0A7000..70FF` in av-cam.bin, `work/mux_lists_out.txt`) [O]:

   | list (VA) | words `0x701C` | fmt `0x7064` | px `0x7068` | px/word | flags 706C/7070 | use |
   |---|---|---|---|---|---|---|
   | `0x63E1BF18` | 760 | **0x31** | 6080 | **8** | 1/0 | 4K24 NTSC and PAL (records `0x646EEED0`, `0x646EF4E8`) |
   | `0x63E1F34C` | 632 | **0x31** | 5056 | **8** | 1/0 | 4K30 crop (`0x646EFC18`) |
   | `0x63E16980` | 488 | **0x31** | 3904 | **8** | 1/0 | FHD 24/30, transfer 880/2219 (`0x646EF5B0`) |
   | `0x63E1BD44` | 1519 | 0x2C | 6076 | 4 | 0/1 | full-width stills stream |
   | `0x63E16C88`, `0x63E19C10`, `0x63E1B7F0` | 504 | 0x2C | 2016 | 4 | 0/1 | stills realtime 1/3 stream (stills records `0x646EF22C`/`0x646EF3F8`) |
   | `0x63E19E28` and 4 others | 520 | 0x2C | 2080 | 4 | 0/1 | LV (QEMU: written in LV) and HD (record `0x646EF95C`) |
   | `0x63E1893C` | 760 | 0x2D | 3040 | 4 | 0/0 | other |
   | second mux input (`0x7034/7084/7088`) | 384 | 0x31 / 0x2C / 0x2D | 3072 / 1536 | 8 / 4 | | other modes |

   - Only three codes exist: 0x2C, 0x2D (4 px/word) and 0x31 (8 px/word). The word count register is the same for
     all, so the word size is presumably the same. Then the 4K stream carries half the bits per pixel of the stills
     stream [I]. With 64-bit words that is 8 bits/px: a packed or compressed format, not plain 12/14-bit samples
     [H; the word size is not observed].
   - The 4K `of0` output list agrees: `0xFC0AD620` = 760 words / 3437 lines, and `0xFC0AD314` = lines x words/8 - 1
     (4K24 3437 x 95 - 1, C30 2855 x 79 - 1, FHD 2219 x 61 - 1) [O].
   - Checked and dropped: `0xFC0AD008`/`0xFC0AE008` = 0x00100010 appears in both 8-px and 4-px lists with identical
     geometry (`0x63E1A068` vs `0x63E1B574`). It is not a packing flag [O].
2. **Sensor ADC families** (reglist `0x646F0320`, `work/reglist_diff_out.txt`) [O]: the analog/timing registers
   form three families:
   - S (cols 0, 2, 13; 1120 clk; 14-bit stills);
   - C (cols 1, 3, 4, 16-18; 637 clk; stills-hi/continuous, the 12-bit class [I]);
   - V (cols 5-12, 14, 15; 420-525 clk; live view, **4K24 (col 14)** and 4K30 (col 15)).

   4K is already in the fastest family. Line time ratios are 1120 : 637 : 525. The C-to-V step (0.82) is much smaller
   than the S-to-C step (0.57) that a 14-to-12-bit change gives. So V is more likely 12-bit with shorter timing than
   10-bit [I, low]. The 4K ADC depth is **not determined** from the bytes. No register value is unique to a
   "10-bit" class. Registers `0x0236/0x0237/0x023C` take values only in cols 14/15 (4K); their meaning is unknown.
3. **What the limiting stage counts.** The transfer, the mux and of0 count 8-pixel words. The receiver counts the same
   762 units in 14-bit stills and in 4K. No stock list ties the word count to the ADC depth [O].

### 2.2 Verdict

- Words per line in the limiting stage = pixels / 8, fixed by format 0x31. A 10-bit ADC would change the sensor
  timing, which is not the bottleneck, and not the 760 words [I, medium-high].
- A denser stream format would help: 10 px/word would give 608 words and fit 4061 lines at 0.84 words/clk. But no such
  code exists in any of the 21 stock mux lists. Trying unknown codes in `0x7064` is a blind hardware probe that also
  needs matching decoder settings. Not recommended.
- The 8-bit XAVC output point is moot: no lever exists to test.
- Image cost: none (nothing to change). Risk if probed anyway: high (unknown format, garbage frames, Mode C-like).

## 3. Lead 3: narrower lines with full height (best route)

### 3.1 The logic, and why it needs one gate test first

- The number of transfer lines is set by the height: 4061 for full height (A2 window 61/2018, +624 rows) [O].
  At the 0.983 occupancy cap a 23.976p frame (3,003,000 clk) then needs **P <= 726** (<= 739 at 100 %) **for any
  width**.
- So narrow lines do not avoid a short period. They only lower the words per clock at that period. They help if, and
  only if, the 707 break is a rate limit (words or pixels per clock in the read/transfer path). They do not help if the
  transfer generator (or the FE line sequencer) has a minimum period. Stock never programs a period below 800 on any
  width [O, 8 lists].
- The evidence so far cannot separate the two:
  - D1 (707, full width) broke [HW];
  - v25 changes the period and the rate together at full width;
  - LV shows high rates only on a path without the transfer generator (section 1, point 3 of section 0).

### 3.2 Gate test T1: 4K 29.97p crop at a shorter period (single variable, stock geometry)

The stock 4K30 crop mode (sensor code 0x13, column 15, record `0x646EFC18`) already uses 632-word lines (5056 px, the
1.2x crop) at period 800, lead 599 (= P - 201), 2855 lines [O]. Change only the pace. Every other word, rows and FE
included, stays stock.

| PA | VA | meaning | stock | T1 (P 707) | T1b (P 632, optional) |
|---|---|---|---|---|---|
| `0x03E1E63C` | `0x63E1E63C` | transfer `0xFC0A1520` (period-1, lines-1) | `0x031F0B26` (799/2854) | `0x02C20B26` (706/2854) | `0x02770B26` (631/2854) |
| `0x03E1E644` | `0x63E1E644` | lead `0xFC0A1524` (P - 201 rule) | `0x00000257` (599) | `0x000001FA` (506) | `0x000001AF` (431) |
| `0x03E211D4` | `0x63E211D4` | timing ROM row 26 H2 (row = {440, 2730, 0, 800, 1427, 0} at `0x63E211C8`) | `0x00000320` (800) | `0x000002C3` (707) | `0x00000278` (632) |
| boot-built | unknown | runtime twin of row-26 H2, and the derived byte (the 4K24 twins are `0x04200D88` / `0x04201B6C`) | runtime | find in QEMU | find in QEMU |

Rates:
- T1 = 632/707 = **0.894 words/clk** (< 0.923 proven) and 5056/707 = 7.15 px/clk (< 7.39 proven).
- T1b = 1.000 words/clk.
- Occupancy: 2855 x 707 = 84 %; 2855 x 632 = 75 %.

Predictions:
- **Rate limit:** T1 clean, a normal 4K30 crop clip. T1b clean if the floor is at least 1.0 w/clk.
- **Period limit (somewhere in (707, 800]):** T1 shows the D1/A2 signature: content ends near 2/3 of the frame, left
  half stale, right half wraps.
- These are far apart, so one clip each is enough.
- The pace-only C30 series (P 707, 685, 660, 632, 608, 588) maps the rate floor with **no row, mask-origin or
  FE-step confound**. That is cleaner than v25's full-width modes, which raise rows and pace together. If v25 has not
  run yet, consider giving T1 (+ T1b) priority. It also answers v25's question as a by-product, provided the floor is a
  words/clk limit.
- Caveat: FE per-half widths scale slightly differently from the words (C30 FE inputs 2752/2720 vs 3168/3200). So a
  px/clk-per-FE floor and a words/clk floor map onto 4K24 with about a 3 % difference.

Risk and checks:
- This is the D1 risk class: D1 ran 707 on hardware, broke the picture, did not freeze and restored with err=0 [HW].
- Unknown: whether the 4K30 code path accepts the shorter period. QEMU must show:
  - `0xFC0A1520` = 0x02C20B26 and `0x1524` = 0x1FA in a 4K30 run;
  - the sgc1 pair `0xF3120360` hi = floor(8 x 707/3) = 1885;
  - `+0x34C`: it should read 2 x 632 = 1264 if the "active = 2 x words" model holds. That is a free check of the model;
  - the runtime H2 twin and the derived byte for row 26. Search RAM for the 0x320/0x593 pair; fit the derived formula
    from the stock value.
- No 4K30 QEMU run exists in `~/a7m3-runs/` as far as I found, so the whole 4K30 path needs a first QEMU pass.
- NTSC 4K 29.97p (crop) must be selectable. Run in the same load as a stock 4K30 crop clip.

### 3.3 Full-height narrow-line mode (after T1 is clean)

- Lines 4061 (+624 rows, the A2 vertical set), P 726, lead 525 (P - 201), FE V step 6888 (D2: obeyed [HW]).
- Width W from the floor that T1/T1b/v25 establish (`work`, arithmetic):

| floor (words/clk) | W (words, multiple of 8) | line px | stills width | field aspect (W/H) | stills area | vs v25 P760 (94.5 x 94.5 = 89.3 %) |
|---|---|---|---|---|---|---|
| 0.923 (proven at 823) | 664 | 5312 | 87.0 % | 1.31 (about 4:3) | 87.0 % | less area, but 100 % height |
| 0.950 | 688 | 5504 | 90.2 % | 1.35 | 90.2 % | +0.9 |
| 0.974 | 704 | 5632 | 92.3 % | 1.38 | 92.3 % | +3.0 |
| 1.000 | 720 | 5760 | 94.4 % | 1.42 | 94.4 % | +5.1 |
| 1.028 (above this, full width needs only overhead trims) | 744 | 5952 | 97.5 % | 1.46 | 97.5 % | |

- Width % = 8W/6080 x 0.996 (stock 4K covers 99.6 % of the stills width with 6080 px [HW]). Height = 100 % (A2 rows).
  The granularity of 8 words (64 px) follows the stock half widths: 2816 / 3264 / 2432 / 2624 are all multiples of 64.

### 3.4 Which words set the line width

Template: the stock 4K24 to 4K30-crop diff (`work/diff_4k24_c30.txt`, every DFE list of records `0x646EEED0` vs
`0x646EFC18`; this diff also contains line-count changes, which belong to the vertical set).
- **Keep at full width:** sensor mode byte 0x16 and all receiver words (rcv0 `0x63E1B2CC`, rcv1 `0x63E1C500`: `0x220`,
  `0x244` hi 762, `0x258`, `0x25C`, `0x26C`, `0x290..0x2A4`, `0x2B0`).
  - Reason: Mode C (kit test 22) changed the sensor mode byte and the horizontal lists together, and got no valid
    frames [HW/O, fullheight 4].
  - The sensor and link have spare time (525 vs 726). Crop inside the DFE.
- **Narrow, per half, centred crop** (the C30 diff lists them with their stock values):
  - lnk0/lnk1 (`0x63E1AB1C`, `0x63E1BA4C`): `0x320/0x324/0x344/0x368..0x37C/0x39C`, `0xC00/0xC20/0xC2C/0xC44/0xC48`;
  - img0/img1 (`0x63E16A38`, `0x63E17AB4`): `0x420..0x470` widths/x, the `0xD2C/0xD48/0xD5C/0xD78/0xEA0/0xE88/0xECC`
    hi/lo widths. In img the line counts move with rows, as in A2;
  - of0 `0x63E17570`: `0xD620/0xD62C` hi = W, W-1; `0xD314` = lines x W/8 - 1;
  - mux `0x63E1BF00`: `0x701C` = W, `0x7068` = 8W, `0x7018` = W x (FE lines);
  - l54 `0x63E1B1B4`: `0x120/0x12C/0x134/0x13C` hi;
  - ports p5/p6/p9 (`0x63E1ADF4`, `0x63E1BD0C`, `0x63E17974`): stride 6080, x and width per half (stock 0/2816 and
    2816/3264);
  - dfe_drv row `0x63E15610`: per-half widths 0x0BD4/0x0CAC and related;
  - FE records 10/26 (`0x63E0D798`, `0x63E12B98`): input widths 3168/3200, crop 3156/3164, x offsets, H phase
    (`+0x210`), x origins (`+0x48..+0x98`) and the H step low half (0x1889 = 6281).
- **FE H step:** lower it to keep the FE output at least 3840 wide, so the RC does not upscale.
  - W 664: 5312 px -> step about 5533 (FE output about 3930).
  - The output stays 3840x2160 after the RC. Horizontal sampling 5312 -> 3840 (x0.72) and vertical 4000 -> 2160
    (x0.54) give a vertical desqueeze of about 1.33-1.40.
- **RC aspect:** the field is 1.31-1.42, so no stock enum fits exactly.
  - 4:3 (tbb byte 0x1B at PA `0x035D6432`) keeps the full height and crops the width to 1.333.
  - 3:2 would crop the height: wrong.
  - An exact aspect needs the v24 A3rL17 immediates route (`0x035D649A/0x035D649C`) if that proves safe on hardware.
- **sgc1 `+0x34C`** (1520 = 2 x 760) is written by firmware. Check that it follows W, i.e. 2W. If it is fixed at
  1520, the downstream line generator expects 760 words: stop.
- **Unknown horizontal risk [H]: the PD/defect mask in x.**
  - The row mask is solved (D14 hi = 324 - S).
  - The column positions of PD pixels inside a masked row are presumably referenced to an x origin. Cropping in img0/img1
    could misplace them and give dot or short-segment artefacts on PD rows.
  - D14's low half 0x0101 is the same in 4K24 and C30, and C30's crop is done in the sensor. So no x-origin field is
    known yet.
  - Look for it in QEMU: the DFE writes that differ between full-width and DFE-cropped runs.
- Vertical set: as A2 (+624). The mask origin for first row < 164 needs the **c = 0 triple term** (v25 open item 7,
  82 vs 86 ambiguous). Full height cannot avoid it. Budget one mask-origin bracket clip (`shift_fit.py` method).

### 3.5 Rating

- Evidence: medium. The rate-vs-period question is open, and T1 answers it.
- Feasibility: moderate to hard. About 100 horizontal words plus the A2 vertical set. A generator extension is needed
  (a horizontal analogue of `rule_targets`), with QEMU first.
- Image cost:
  - 5-13 % of the width is lost (field 4:3 to 1.42:1 instead of 3:2);
  - full-pixel readout (no skipping/binning);
  - FE vertical 4000 -> 2388 as in A2/A1.
- Risk:
  - pace class as D1 (break without freeze);
  - horizontal rebuild: new territory, Mode C-like "no valid frames" if inconsistent (recoverable by battery pull,
    RAM-only);
  - PD column artefacts (cosmetic).

## 4. Lead 2: transfer clock, lanes, interface rate

- [O] The 8 transfer lists (`work/transfer_lists_out.txt`) are identical in `0x1508..0x15B0`, except:
  - `0x1520` (period/lines) and `0x1524` (lead);
  - `0x1508` = 1 on the channel-2 lists.

  Words `0x1540 = 0x00020004`, `0x1544..0x154C = 0x00280003` and `0x1550 = 0x00380010` never change. No stock mode
  switches a clock divider, burst or lane setting in the transfer engine.
- [O] SGC H/V is 524/5719 in all 4K captures. The sgc1 period is always floor(8P/3), so the downstream clock ratio
  is fixed.
- Stock rates through the channel-1 transfer generator:

  | mode | words | period | words/clk |
  |---|---|---|---|
  | 4K25 PAL | 760 | 823 | **0.923** (max) |
  | 4K24 NTSC | 760 | 836 | 0.909 |
  | 4K30 crop | 632 | 800 | 0.790 |
  | FHD 24/30 | 488 | 880 | 0.555 |
  | HD | 520 | 910 | 0.571 |

  **No stock mode exceeds 0.923 through the transfer generator.** No stock list has a period below 800.
- Higher rates in stock, on paths **without** the channel-1 transfer generator [O QEMU A2 trace,
  `work/qemu_A2_fmt_writes.txt`; I for the burst reading]:
  - LV (SGC 420/2860): mux 520 words x 2080 px (4-px words), ofmt0 520 words, FE0 only (input 2016 x 802), no
    `0xFC0A1520` write. That is 1.24 words/clk and about 4.8-4.95 px/clk on one FE, if one line arrives per 420-clk
    H period.
- Correction to earlier notes (`a2_readout.md` 1.1, v25 2.1 item 6):
  - "stills of0 moves 1517 words in 800 clk (1.90 words/clk)" is **not established**.
  - The stills record `0x646EF22C` uses the channel-2 transfer (`0x63E1F214`, period 800). But its realtime mux is the
    504-word stream (2016 px), and `0xFC0AD314` for stills of0 = 4067 x 63 - 1, which is 504 words in 64-byte bursts
    [O].
  - Which stream the 800 period paces is not shown. Do not cite 1.90 words/clk as a proven rate.
- Verdict: no faster clock or extra lanes to select. The proven ceiling stays 0.923 words/clk through the transfer
  generator. Image cost: none. Feasibility: none found.

## 5. Lead 4: blanking, overhead, occupancy

- Frame budget for full height: 4061 lines x P + transfer blanking <= 3,003,000.
  - Stock PAL runs 58.7 periods of blanking (98.3 %) [O]; A3r ran 64 [HW].
  - The cap 0.983 corresponds to about 64-70 periods.
- Overhead lines: transfer lines = sensor rows + 25; FE input = rows - 20. For 4000 output rows the FE needs about
  4016 input rows. The +25 / -20 margins (OB or embedded lines, filter margins) are 45 lines out of 4061 (1.1 %).
- Gains:

  | change | P max for full height |
  |---|---|
  | as now (cap 0.983) | 726 |
  | 100 % occupancy | 739 |
  | cap 0.99 + 20 fewer lines | 735 |
  | everything at once (unrealistic) | about 747 |

  These are +1-3 % on the pace. With full-width lines that moves the needed rate from 1.047 down to at best 1.02-1.03
  words/clk: still above 1.0. It matters only if the floor lands in 1.00-1.05.
- Words: only the transfer lines/period (`0x03E19CE4`) and the window. Trimming the +25/-20 margins means touching OB
  and FE filter margins: risk of black-level or edge artefacts [H].
- Verdict: a finishing trim, not a route. Image cost: none if only blanking is cut; a black-level risk if OB lines are
  cut.

## 6. Lead 5: other

1. **Dual-channel split** [O/H].
   - The DFE has a second transfer engine (`0xFC0A25xx`, used by the stills records) and a second mux input
     (`0x7030/7034/7084/7088`). Format 0x31 is also seen there (384 words x 3072 px, lists `0x63E18CAC`,
     `0x63E1B6BC`).
   - 4K runs both halves through one mux input (760 words) paced by the channel-1 engine only (no `0xFC0A25xx` write in
     any 4K capture [O, a2_readout]).
   - If the limit is per engine, feeding the right half (3264 px, 408 words) through channel 2 and the left (352 words)
     through channel 1 would halve the per-engine rate. Full width and full height at P 726 would then run at about
     0.56 words/clk per engine.
   - But no stock record among the 24 descriptor slots examined (`desc.py` scan) sets both transfer slots (+76 and +80) at once, the
     FE0/FE1 split sits downstream of the single mux, and the halves overlap (3168/3200 FE inputs). This is a topology
     redesign with no template. Very high effort and risk. Park it unless T1 shows a rate limit *and* lead 3's width
     loss is unacceptable.
   - Rebalancing the 2816/3264 split alone changes nothing if one engine carries both halves [I].
2. **Full-width bracket below 760** (after v25): P 740 (1.027 w/clk) and P 727 (1.045).
   - Full width at full height needs 1.047 at the cap, or about 1.03 with the section 5 trims.
   - D1 proves 1.075 broken. The window is narrow, about 10-15 % likely [H].
   - Do it with the C30 series instead (C30 at P 615 = 1.028, P 605 = 1.045): pace only, no rows.
3. **On-sensor or DFE compression:** format 0x31 is already the dense format (section 2). There is no denser code to
   select.
4. **Frame rate:** 23.976 is the lowest standard rate. 24.00 and 25 give less time per frame (PAL 4K25 would need P <= 708
   at full height).

## 7. Recommended sequence

1. **QEMU (one instance, when free):**
   - a first 4K29.97 crop run to read stock `0xFC0A1520` (0x031F0B26), `0x1524` (0x257), sgc1 `+0x360/+0x34C`, the
     runtime H2 twin of timing row 26 and its derived byte;
   - then T1 (P 707) and T1b (P 632) as RAM patches with the same reads;
   - expect `+0x34C` = 1264 (2 x 632).
2. **Camera, one load** (the D1 risk class, A3rL as the usual control):
   - stock 4K30 crop, T1, T1b (and optionally P 685 / 608 / 588 for a full floor map);
   - check each C30 clip for the 2/3 signature (per-row temporal std left/right, as for D1).
3. **Decision:**
   - T1 broken: the limit is a period (in (707, 800]). No width helps; 100 % at 24p is not reachable. The best 24p mode
     stays the v25 winner; 100 % only through the lower-frame-rate route.
   - T1 clean: rate limit. The floor from the C30 series fixes W (section 3.3 table). Build the full-height narrow mode
     (QEMU first): A2 vertical set + horizontal set + RC 4:3 + mask origin with the c = 0 term.
   - Also, if the C30 floor is >= 1.05, try full width at P 726 (lead 2 of the ranking).
4. v25 (P800/780/760) stays useful as the full-width ceiling. If T1 runs first, v25 can be reduced to the single mode
   the C30 floor predicts to be clean.

## 8. What must be checked where

| item | QEMU | camera |
|---|---|---|
| 4K30 path accepts P 707/632 (transfer word, lead, sgc1) | yes | |
| sgc1 `+0x34C` follows the line words (2W) | yes (C30 stock: 1264?) | |
| runtime H2 twin and derived byte of timing row 26 | yes | |
| rate vs period limit | no (QEMU does not model the limit) | T1 |
| words/clk floor | no | C30 pace series |
| horizontal DFE/FE rebuild consistent (no Mode C) | yes (all lists read back, FE widths) | full-height narrow mode |
| PD column x-origin (any DFE x field that must move with the crop) | search for it | lines/dots check (`rowhf.py`, PD rows) |
| c = 0 mask-origin term | | bracket clip |
| clean full picture at FE V step 6888 | | first full-height clip |

## 9. Files (`research_fullheight/work/`)

Scripts (read-only on av-cam.bin, each checks its sha256 prefix):
- `scan_lists.py`: finds every `{addr, value}` list entry for a register range;
- `group.py`: groups the entries per list;
- `rawlist.py`: dumps one list;
- `lst.py`: side-by-side diff of lists;
- `desc.py`: DFE descriptor slots;
- `reglist_dump.py`: sensor reglist rows that differ between columns.

Outputs:
- `mux_lists_out.txt`, `of0_lists_out.txt`, `of1_lists_out.txt`;
- `transfer_lists_out.txt`, `descriptors_out.txt`, `diff_4k24_c30.txt`, `reglist_diff_out.txt`;
- `qemu_A2_fmt_writes.txt`: ordered writes to `0xFC0A1120/1520/1524/2520/2524`, `0xFC0AD004/D008/D620`,
  `0xFC0A701C/7064/7068` from `~/a7m3-runs/p29L_A2-20261216T183556Z-mem/trace.jsonl`. It shows LV with SGC 420/2860,
  mux 520 words fmt 0x2C, no transfer write, then 4K with fmt 0x31.

SHA-256 values are in `work/SHA256SUMS`.

# A2 readout diagnosis: why A2 is consumed 1.5x faster, and whether full height is reachable at 4K 23.976p

Date: 2026-12-17. Desk work only:
- no USB, no camera, no sudo, no `/dev/mem`;
- no QEMU started (`pgrep -f qemu-system-ar[m]` was empty). Only existing captures were read.
- No input was modified (av-cam.bin, packs, cards, results docs, lab sources).

New files are all under `v23/inv/`: this report and `a2_scratch/` (scripts and outputs, hashes in section 8).

Tags used below:
- [O] observed in bytes or in a QEMU capture;
- [HW] measured on the camera (earlier reports);
- [I] inferred;
- [3P] third-party.

## 0. Short answer

1. **The 1.5 is an exact digital ratio, not a timing ratio.**
   - The measured effective factor is 1.775 / (6888/5818) = **1.4993 ± 0.0008**.
   - Every period or clock ratio on offer misses it. For example 2 x HMAX / period = 1050/707 = 1.485 is about 18 sigma off.
   - **The lead word is excluded** [O + HW]. A1 (lead 635) and A2 (lead 506) give the same 2/3 content height: 66.0-66.8 % against 66.7 %.
   - The left half keeps normal colour (Cb 125.5 on the reference wall). So whatever discards a third of the rows keeps the Bayer row parity: either it is inside the FE's Bayer-aware vertical scaler, or it works in row pairs. A transfer engine dropping single rows would break the colour on both halves [I, medium].
2. **Three confounds remain, all monotone together:**
   - **FE V step:** 6888 > 6144.
   - **Transfer pace:** period 707 for 760-word lines, i.e. 1.075 words/clk. The highest stock realtime rate is 0.923 (PAL 823), and A3p was 0.949.
   - **Rows:** +624.

   No captured register separates them. Specifically:
   - every vertical word in the FE, DFE and post-FE chain scales consistently (+624, or stays stock after the FE);
   - the only A2-unique firmware reaction is camcore `0xF3021548` hi 0x4000 -> 0x6666 (0.25 -> 0.40);
   - every other A2-only difference I examined is capture-phase noise.
3. **Per-half words: nothing vertical differs between the halves.**
   - FE rec 10 (`0x63E0D798`) programs the **left** FE0 (`0xF3011200`, input stage `0xF3000xxx`). FE rec 26 (`0x63E12B98`) programs the **right** FE1 (`0xF3111200` / `0xF3100xxx`).
   - This is confirmed by value: rec 26 +0x210 = 16184 lands only in FE1 `+0x1218`, and rec 26 +0x23C = 1428 lands only in `0xF3100980`.
   - **Every** rec 10 / rec 26 difference is horizontal: x offsets, H phase and x origins. That includes +0x210 and +0x48..+0x98 (+0x48 = 12/0, +0x5C = 8/40, +0x70 = 4/0, +0x78 = 12/40, +0x8C = 12/0, +0x98 = 4/0, all low halves of {x, y} pairs whose y is the same on both halves).
   - In the A2 capture both halves get the same vertical values everywhere. That covers FE input/crop 4016, step 6888, out 2388, the input-stage counts and the DFE ch1/ch2 line counts.
   - So the asymmetry (the left stops at row 1429, the right wraps) is **not programmed**. It is run-time frame-end handling.
   - The one structural asymmetry found: **the transfer generator block (`0xFC0A1500..155C`, period/lines/lead) exists only on DFE channel 1 (left, 2816 px)**. Channel 2 (right, 3264 px) gets no `0xFC0A25xx` write in any 4K run.
4. **The third-party "post-scaler lines per strip" lead does not apply to our A2.**
   - Every post-FE line count is identical in stock and A2, in both halves. That covers FE out 2388, the FE writer 2388, 2376 at `0xF30150D0/0xF3015854`, RC out 2376, the RC buffer 2376 and 1194 at `0xF3215C8C/0xF32143B4`.
   - The lead matters for taller outputs (their 3840x2560, our Mode B). It does not matter for a squeeze into 3840x2160.
5. **Full height at 23.976p.**
   - The sensor fits: 4036 rows x 525 clk = 70.6 % of the frame, with H/V unchanged (`0xFC0A1120` = 524/5719 in every run).
   - The transfer does not fit inside the stock envelope: 4061 lines need a period of **≤ 739** (100 %) or ≤ 727 (98.3 %).
     - The shortest stock period for full-width lines is 823 (PAL); the global stock minimum is 800, and that is for 632-word lines.
     - At period ≥ 800 a 23.976p frame holds at most 3689 lines (+252 rows, 3664 sensor rows).
     - At ≥ 760 (one word per clk) it holds 3884 lines at 98.3 % (+447 rows).
   - So **full height at 24p is reachable only if the realtime path accepts a pace below 739 clk per 760-word line**. A1 and A2 ran at 707 without freezing, but with the 2/3 effect, and that is exactly the open question.
6. **Two single-variable diagnostic modes on the A3s base** settle the trigger (exact words in section 6). Both values have already run on hardware (A1, A2) without freezing.
   - **D1 = A3s + A2 pace** (period 707, lead 506): 5 words. It isolates the pace.
   - **D2 = A3s + A2 FE step** (6888): 2 words. It isolates the step.

   Their predicted outcomes do not overlap (section 6.3). A conditional third mode, D1b (period 760), brackets the pace floor if D1 reproduces the 2/3.

## 1. Readout timing budget

Clock: 72 MHz [I]. Frame at 23.976 = 525 x 5720 = 3,003,000 clk. The SGC register `0xFC0A1120` = (HMAX-1) << 16 | (VMAX-1) = 524/5719 in the stock, A2, A3 and A3s captures [O]. No mode changes sensor line timing.

Transfer register `0xFC0A1520` = (period-1) << 16 | (lines-1); lead `0xFC0A1524`.

| Mode | sensor rows | sensor readout (x 525 clk) | transfer lines | period / lead | transfer frame | occupancy | transfer blanking (periods) | words/clk (760/P) | FE px/clk per half (3096/P) | FE V step (Q12) |
|---|---|---|---|---|---|---|---|---|---|---|
| stock | 3412 | 59.7 % | 3437 | 836 / 635 | 2,873,332 | 95.68 % | 155 | 0.909 | 3.70 | 5818 (1.420) |
| A3 / A3r | 3560 | 62.2 % | 3585 | 823 / 635 | 2,950,455 | 98.25 % | 64 | 0.923 | 3.76 | 6072 (1.482) |
| A3s | 3500 | 61.2 % | 3525 | 836 / 635 | 2,946,900 | 98.13 % | 67 | 0.909 | 3.70 | 5969 (1.457) |
| A3p (froze LV) | 3656 | 63.9 % | 3681 | 801 / 600 | 2,948,481 | 98.18 % | 68 | 0.949 | 3.87 | 6236 (1.522) |
| A1 (v19, 2/3) | 4036 | 70.6 % | 4061 | 707 / 635 | 2,871,127 | 95.61 % | 187 | 1.075 | 4.38 | 6888 (1.682) |
| A2 (v21, 2/3) | 4036 | 70.6 % | 4061 | 707 / 506 | 2,871,127 | 95.61 % | 187 | 1.075 | 4.38 | 6888 (1.682) |

Captured values [O]:
- A2 `0xFC0A1520` = 706/4060 and `1524` = 506;
- A3 822/3584 / 635;
- A3s 835/3524 / 635;
- stock 835/3436 / 635.

Maximum transfer lines in one 23.976 frame (`3,003,000 / P`):

| Period P | 100 % | 98.3 % (rule cap) | extra rows at 98.3 % |
|---|---|---|---|
| 823 | 3648 | 3586 | +149 (= A3) |
| 800 (stock minimum) | 3753 | 3689 | +252 |
| 760 (1 word/clk) | 3951 | 3884 | +447 |
| 739 | 4063 | 3994 | +557 |
| 727 | 4130 | 4060 | +623 (full height) |
| 707 (A1/A2) | 4247 | 4175 | +738 |

### 1.1 Sensor "VMAX/HMAX" equivalents and the minimum stock line period

These come from the mode table (`0x63E20978` codes, `0x63E20F58 + 0x18n` {H, V, -, H2, V2, -}, mult at `0x63E20398 + 0x20n + 0x12`; `a2_scratch/timing.py`) [O].
- H/V is the sensor line and frame (HMAX/VMAX in 72 MHz clk).
- H2 is the transfer period. For mult-1 modes H2 = H, i.e. the transfer is locked to the sensor line.
- V2 is the transfer lines (pairs when mult = 2).

| Class | Codes (col) | H (sensor) | H2 (transfer) | Lines / frame | Realtime line width | Note |
|---|---|---|---|---|---|---|
| 4K24 NTSC | 0x1f (14) | 525 (V 2860 x2) | **836** | 3437 | 760 words (6080 B) | occupancy 95.7 % |
| 4K25 PAL | list `0x63E16D80` | - | **823** | 3437 | 760 words | 98.3 %, highest stock rate 0.923 w/clk |
| 4K30 crop | 0x13 (15) | 440 | **800** | 2855 | 632 words | stock minimum transfer period |
| HD 60/48 | 0x05/0x07, 0x32/0x33 | 455 | 910 | 1154/1120 | 2016 px | |
| HD 30/24 | 0x4c/0x4d (16) | 455 | 880 | 2218 | | |
| LV / high fps (1/3 width) | 0x01, 0x12, 0x08, 0x03, 0x44, ... (5, 7, 8, 11) | **420** | = H (420) | ≤ 2860 | 2016 px (FE rec 28 etc.) | fastest stock line, subsampled |
| APS-C LV / 0x30 class | 0x45, 0x30, ... (6, 9, 10, 12) | 525 | = H | ≤ 2288 | 1344 px | |
| stills-hi | 0x68/0x4e (1) | 637 | = H (637) | **4064** | FE rec 24: 2016 px realtime | 4064 lines at 637 clk/line run continuously (25.1 Hz) |
| stills | 0x0b/0x37/0x50 (0) | 1120 | = H | 4064 | | |
| stills one-shot | 0xac.. (0) | 800, V = 1 | 256-330 | 16002/8001/... | | not a continuous mode |

What this means [I]:
- **Line *rate* is not the limit.** The realtime FE already takes 4064 lines at 637 clk/line in stills-hi 0x68, which is faster than A2's 707. Those lines are only 2016 px wide, though.
- **Word/pixel *rate* is untested.** The highest stock realtime rate on full-width 760-word lines is 0.923 words/clk (3.76 FE px/clk per half). A2 needs 1.075 (4.38).
- The stills full-frame `of0` path moves 1517 words in 800 clk (1.90 words/clk). It does so on transfer channel 2 (`0xFC0A2520`) into memory, not through the realtime FE. So the bus as such is not proven to be the limit.

## 2. The confounds, separated as far as the data allow

| Candidate trigger | A3 (ok) | A3s (ok) | A3p (froze) | A1 / A2 (2/3) | Status |
|---|---|---|---|---|---|
| Lead `0x1524` | 635 | 635 | 600 | 635 / 506 | **excluded**: A1 and A2 differ only in the lead, and both show 2/3 [O + HW] |
| Block triple | 0/21/27 | 4/17/23 | 0/21/27 | 0/21/27 (rule-consistent at row 61) | not a geometry lever (v22: A3r/A3s geometry exactly as predicted) |
| FE V step > 6144 | 6072 | 5969 | 6236 | 6888 | confounded |
| Pace (words/clk > 0.923, period < 800) | 823 | 836 | 801 (0.949) | 707 (1.075) | confounded |
| Rows (+624) / lines > ~3700 | +148 | +88 | +244 | +624 | confounded |
| `0xF3021548` hi 0x4000 -> 0x6666 | 0x4000 | 0x4000 | ? | 0x6666 (A2 run) | firmware reaction to one of the three; driver unknown |

Notes:
- **`0xF3021548`**: setter `0x6379A60E` is a plain bit-field writer (bit 0 enable, bits 16..31 value; `a2_scratch/avd.py`), and its caller is indirect.
  - Whichever of D1 / D2 reproduces 0x6666 in QEMU shows what the firmware reacts to. This discriminator costs nothing; probe `0x6379A60E` r1/lr.
- **Ruled-out "A2-only" differences** [O, `a2_scratch/st_*.json`]. These all show the same 0/1 toggle or value set in A3 or A3s, so they come from where the capture window ends in the DMA cycle:
  - `0xFC0A3508..3514` = 0xFFFFFFFC (also in A3 and A3s);
  - the `0xFC0A3D00/4D00/5D00/6D00` and `0xF302154C..54` 924/926 values (missing in A2 and A3, present in stock and A3s);
  - `0xF3102200/2300/2480` 2 <-> 3 toggles;
  - `0xF3102400` bit 16.
- **Why 2/3 and not a timing value [I].** A per-line overrun (lines arriving faster than they can be taken) gives a delivered fraction P/T. That fraction depends on the period and is generally not rational. Also, the stock 836 and 823 rates must then be fully accepted.
  - For 2/3 at 707 you need T = 1060 clk, which would already drop lines at 836. So a simple overrun is inconsistent.
  - An exact 3:2 points to a **discrete mode switch**: for example an FE vertical pre-decimation that engages beyond a threshold (step or rate) while the programmed step still applies, or a row-pair skip in the transfer engine.
- **A structural hint for the FE-step reading [O].**
  - The four "4K-class" FE records (2, 10, 20, 26) carry their own margin/class words, which go to `0xF3000980..0998` / `0xF3100980..0998`:
    - `+0x23E` = -6 (14-bit);
    - `+0x240/+0x244/+0x246` = 6;
    - `+0x24A` = 24, `+0x24C` = 511, `+0x25C` = 5.
  - Every record that uses a V step above 6144 (9598 and 14637; recs 4, 7, 15, 22, 24, 27, 29) is in the other class (-12 / 12 / 30 / 1279 / 0).
  - So **no stock configuration ever runs a 4K-class FE above step 5818**. The large-step precedent from VERIFY F15 does not carry over to this class.
- **A3p.** A3p's freeze is not what the 1.5x rule predicts: 6236 x 1.5 would give a 2/3 picture plus a wrap, as in A2. It points to a different failure:
  - the period/lead pair 801/600, never run on hardware; or
  - a failure mode specific to the step value.

  D1 and D2 bound this. If both run, the freeze is not "pace below 823" and not "step above 6144" alone.

## 3. Left stops, right wraps

The measurements [HW] (`lines/artefact_model.md` 2.2-2.4):
- left live to output row 1429, then a stale stock-geometry frame;
- right live to row 1442, a dark band 1442-1453, then a copy of the squeezed image from the sensor top, with D = 1453.5 -> 1457.7;
- the seam is exactly at x = 1920.

What the captures show [O]:
- FE0 (left) and FE1 (right) get identical vertical programming (section 0.3). The DFE channels get identical vertical counts:
  - ch1 `0xFC0A1224/1244/125C/1320/1344/1354/137C/13BC/1420/1434/143C/1454`;
  - ch2 `0xFC0A2xxx`, same offsets: 4143/4129/4113/4065/4060/4049 in A2, the same on both.
- The widths differ, which is expected:
  - ch1 = 2816 px (port 5, `143C` hi 710);
  - ch2 = 3264 px (port 6, `243C` hi 818).
- Only channel 1 owns a transfer generator (`0xFC0A1500..155C`). No `0xFC0A25xx` register is written in any 4K capture.

Reading [I, medium]: the left path is paced by the transfer generator and closes at its frame end. Under the 2/3 consumption, its FE has written only about 1592 of 2388 rows by then, so the rows below stay stale. The right path has no own frame-end close: its FE keeps consuming lines until its 2388 rows are complete. Two variants fit the data, and the earlier noise test could not tell them apart:
- (a) it continues into the next frame's lines after the inter-frame gap; or
- (b) it re-reads its port 6 ring from the start.

One number argues against (a) as a timing gap. At period 707 the transfer blanking is 131,873 clk, which is 187 periods. At 2/3 consumption that is about 124 input rows, i.e. about 45 output rows of gap. The measured gap is about 11 output rows (about 30 sensor rows). That is closer to the 4061 - 4016 = 45-line margin between port lines and FE input rows, which a ring re-read (b) would show. [I, low]

Consequence: the asymmetry needs no fix of its own. It is a symptom of the FE being under-fed relative to its 2388-row output. If the 2/3 consumption is removed, the left path finishes before frame end and the right path has nothing to wrap into. A2's right-half Cb -7 cast and lines are a separate right-path issue (lines `artefact_model.md` 2.5). They are not addressed here.

## 4. "Post-scaler lines per strip" (third-party lead)

Searched [O, `a2_scratch/fe_regs.py`, `findval.py`]: all of `0xF3000000-0xF3400000` and `0xF3500000-0xF4000000` for 540, 1080, 2160, 2376, 2388, 1188, 1194, 594, 1920 and 1968, stock against A2.
- Hits: `0xF3000A90/AA0/CA0`, `0xF301120C`, `0xF3013008`, `0xF30150D0`, `0xF301584C/854`, the matching `0xF31xxxxx` right-half copies, `0xF32143B4`, `0xF3215C8C`, and RC `0xF3883028/2C/3C`, `0xF388C02C`, `0xF39812A4`, `0xF3983028/2C/3C`, `0xF398C028/2C`.
- **All of them are identical in stock and A2, in both halves.**
- In av-cam the post-scaler strip height sits at `0x63E4C228` / `0x63E4C2C0` (540 = 2160/4; the B-A10 site), and our modes do not touch it.
- So the per-strip post-scaler line counts are correct for any mode that keeps the 3840x2160 output, and **"A2 with corrected per-strip line counts" has nothing to correct**. The lead is relevant only to Mode B or another taller output.

## 5. Is full height (4000+ rows) at 4K 23.976p reachable?

| Requirement | Status |
|---|---|
| Sensor: window 61/2018 in mode 0x16 at H 525 / V 5720 | fits (70.6 % of the frame) [O] |
| Memory: ports 6080 x 4061 | same class as the stills FF port [O] |
| Transfer pace ≤ 739 (100 %) / ≤ 727 (98.3 %) for 760-word lines | **outside every stock list**. A1/A2 at 707 ran and recorded, but with 2/3 consumption. D1 decides whether the pace is the cause |
| FE vertical squeeze 4016 -> 2388 (1.68) in the 4K-class FE | **unprecedented** (section 2). D2 decides it |
| Post-FE chain | unchanged, correct (section 4) |

Outcomes:
- **D1 clean, D2 clean.** The 1.5x needs the combination or the row count. Next: A2 with the FE step capped (FE crop) and the pace kept, as a later mode.
- **D1 clean, D2 1.5x.** The step is the trigger. Full height then needs the vertical reduction split:
  - FE ≤ 6072, so FE output 4016 x 4096/6072 = 2709 rows;
  - RC/YC squeeze 2709 -> 2160 (x 1.254);
  - grown post-FE buffers (`static_resizer.md` 7 (iii); costly; QEMU first).

  The pace is then not the limit, so full height at 24p is feasible in principle.
- **D1 2/3.** The pace is the trigger. Full height at 23.976p is **not reachable** with 760-word lines unless a pace between 707 and 800 works (D1b at 760 brackets it).
  - The largest height inside the demonstrated envelope stays **+148 rows at 823** (A3, 3560 rows = 89 % of 4000).
  - +252 at 800 is formally inside the stock period range, but that is A3p's pace class, and A3p froze.

## 6. Diagnostic modes (exact words)

Base: **A3s** as built in v22 (window 329/1750, stock triple 4/17/23 at first row 329, pre = 1, period 836 / lead 635, FE step 5969, CalcRC tbb 0x33; `units=199 bytes=221`; QEMU-validated in `v22/QEMU_V22_RESULTS.md`).

Both modes keep the geometry rules:
- the triple follows the stock rule;
- the window start + count stays 2079;
- D1's step stays below 6072;
- D2 exceeds 6072 only because the step is what it tests, and 6888 has already run on hardware twice (A1, A2).

The words were generated with the lab generator's own `rule_targets` / `lead_fix` (read-only import, `a2_scratch/modes.py`; output `a2_scratch/modes_out.txt`). Every target below already exists as an A2 unit in v22 `og_avcam_sites.h`, except the D1 transfer word, which combines A3s lines with the A2 period.

### 6.1 D1: A3s + A2 pace (single variable: transfer period / lead)

| PA (unit) | block | stock | A3s target | **D1 target** | meaning |
|---|---|---|---|---|---|
| `0x03E19CE4` | dfe_trs_ntsc | `0x03430D6C` | `0x03430DC4` | **`0x02C20DC4`** | period-1 = 706 (707), lines-1 = 3524 (A3s) |
| `0x03E19CEC` | dfe_trs_ntsc | `0x0000027B` | (stock) | **`0x000001FA`** | lead 506 = 707 - 201 (= A2 unit) |
| `0x03E21204` | timing_rom_ntsc | `0x00000344` | (stock) | **`0x000002C3`** | H2 707 (= A2 unit) |
| `0x04200D88` | timing_rt_ntsc (boot-built, runtime stock 836) | `0x00000344` | (stock) | **`0x000002C3`** | H2 707 (= A2 unit) |
| `0x04201B6C` (u8) | timing_derived_ntsc | `0x26` | (stock) | **`0x20`** | round(24 x 707/525) = 32 (= A2 unit) |

- Everything else is A3s: V2 `0x03E21208` / `0x04200D8C` = `0x6E2` (1762); FE step 5969; window; triple; RC 0x33.
- Predicted log (derived, not run): `units=203 bytes=230 tbb=14->33` (RC fit Auto), i.e. A3s + 4 units / + 9 bytes.
- Occupancy 707 x 3525 = 2,492,175 = 83.0 %.
- Pace: 1.075 words/clk and 4.38 FE px/clk per half, both equal to A2.

### 6.2 D2: A3s + A2 FE step (single variable: FE V step)

| PA (unit) | block | stock | A3s target | **D2 target** |
|---|---|---|---|---|
| `0x03E0D9A4` | fe_rec_0a (left, FE0) | `0x16BA1889` | `0x17511889` | **`0x1AE81889`** (V 6888 / H 6281) |
| `0x03E12DA4` | fe_rec_19 (right, FE1) | `0x16BA1889` | `0x17511889` | **`0x1AE81889`** |

- Everything else is A3s: FE input/crop 3480, pace 836/635.
- Predicted log: `units=199 bytes=221 tbb=14->33`.
- The FE is deliberately under-fed. 3480 rows at step 6888 fill only 2069.4 of the 2388 FE rows, even if the step is obeyed. The bottom band is the measurement, not a defect.

### 6.3 Predictions (output rows of the 3840x2160 clip; RC maps FE rows x 2160/2376)

| Hypothesis | D1 | D2 |
|---|---|---|
| **Pace triggers 2/3** | content ends at FE row 2388 x 2/3 = 1592 -> **output row ~1447**; stale left / wrapped right below (A2-like) | programmed: content ends at FE row 2069 -> **output row ~1881**; sy vs A3s = 5969/6888 = 0.867 |
| **Step > 6144 triggers 1.5x** | identical to A3s (SIFT vs stock about sx 1.039, sy 0.975); no band | content ends at FE row 3480 x 4096 / (6888 x 1.5) = 1380 -> **output row ~1254**; sy vs A3s 0.578 |
| **Neither (rows or the combination)** | = A3s | output row ~1881 |

The three end rows (1447, 1881, 1254) are hundreds of rows apart, so one clip per mode is enough. Measure as in `artefact_model.md` 2.2: per-row temporal std, left and right separately, plus SIFT sy in the top band against the A3s clip.

QEMU checks before the camera (QEMU phase only; one instance):
- the apply log as predicted;
- **D1:** `0xFC0A1520` = 706/3524, `0xFC0A1524` = 506, all FE/RC as A3s;
- **D2:** `0xF3011210` / `0xF3111210` = 6888/6281, the transfer as A3s;
- `setdiff.py` against `p30_A3s-20261216T200540Z-mem` shows only those;
- read `0xF3021548`: 0x4000 or 0x6666, and in which mode. Probe `0x6379A60E` r1/lr.

### 6.4 Conditional D1b: pace floor (only if D1 reproduces 2/3)

This is D1 with period 760, i.e. one 760-word line per 760 clk. At this pace 4061 lines do not fit in one frame (760 x 4061 = 3,086,360 > 3,003,000), so D1b only answers "is the pace floor at 760 or at 800". All targets follow the same rules:

| PA | D1b target |
|---|---|
| `0x03E19CE4` | `0x02F70DC4` (759 / 3524) |
| `0x03E19CEC` | `0x0000022F` (lead 559 = 760 - 201) |
| `0x03E21204`, `0x04200D88` | `0x000002F8` (760) |
| `0x04201B6C` | `0x23` (round(24 x 760/525) = 35) |

Even if D1b is clean, full height still needs ≤ 739. A clean D1b raises the reachable height to at most +447 rows (98.3 % at 760), and that needs an FE squeeze within the D2 result.

### 6.5 Build constraints for these modes (for the build phase)

- `og_unit_t.modes` is a u8. Bits 0-5 are used (A2, A3, B, A3p, A3r, A3s) and bit 7 is `OG_BIT_RCFIT`, so **only bit 6 is free**.
  - Two new modes need either reuse of a non-menu bit (A2 / B / A3p are already out of the menu, but their units and Probe classification use those bits) or a wider field.
- The SMNU menu holds 6 options. Off, A3s, D1, D2 and Probe fit; A3 or A3r can be the 6th.
- Both modes belong in `ntsc_only()`. Restore works unchanged: a unit is written stock only where it holds its target.
- The generator needs an explicit FE-step override for D2. `rule_targets` interpolates the step from the row count, so D2 must bypass that, and the A3s fail-closed check "FE step 5969" must not be applied to D2.
- D1 is `lead_fix(rule_targets(rows=88, {"ntsc": 707}, triple="rule"), {"ntsc": 707})`.

## 7. Open items

1. What drives `0xF3021548` 0.25 -> 0.40 (QEMU, D1/D2; probe `0x6379A60E` caller via lr).
2. The FE-side mechanism of an exact 3:2. The 4K-class margin words (`0xF3000980..0998`: -6/6/6/6/24 against -12/12/12/12/30 in the large-step class) are the first candidates if D2 shows 1.5x. Do not change them before then.
3. A3p's freeze: after D1 and D2, the remaining suspects are the lead 600 / period 801 pair or the 6236 value specifically.
4. The A2 right-half Cb -7 and lines are not explained by any per-half vertical word. The right half's H phase (`0xF3111218` = 16184 = -200 in 14-bit) and x origin (`0xF3100980` lo 1428) are the only programmed per-half differences.

## 8. Files (new)

`v23/inv/a2_scratch/`:

| file | sha256 |
|---|---|
| `dump_state.py` (one pass over a trace, full write state up to the REC-window end) | `f43f749a2ea7a1831471e7d4558be4be253bb51178aba1c493b5334508996af3` |
| `fe.py` (rec 10 vs rec 26 u16 dump) | `56297d74ef7c7822ae6a69a3458be9a3f3974d85db5c504f389e7129ddb9cba2` |
| `fe_10_26.txt` | `5a7eaa5808f594d0a22670dae66673b932c59bff4569fd2a511f31a44602837f` |
| `feall.py` (key fields of all FE records) | `fc99c70c474e3cd9d3195a3fbb5181334305a94952ec333f00bfb7ba64aa061a` |
| `fe_regs.py` (side-by-side register states, 4 runs, left vs right) | `85357b5764b7ec65e60ed82bf30789b997bca081af5cf8b62ae0a4bd75d56e92` |
| `findval.py` | `34c307b4186dabfc89f0e237bccc5189cb8430dbbbb0f46c0221c88dc676a15f` |
| `avd.py` (capstone Thumb disassembler; run with `~/.venvs/a7m3-usb/bin/python -I`) | `32f7f54f0e0049e224426ed26b16e510e549c5b0897d901c37ce7ece39596b2a` |
| `timing.py` (mode timing table) | `1c37154169523bc5fe83f4508a591556009108a2de5e11f5eb18a0f6b9eb406c` |
| `modes.py` (D1/D2/D3 bytes via the generator) | `767ff48abccaf131ed0a51b1b316c1b61234a8037751c0b42a5a3bcd385e5769` |
| `modes_out.txt` | `7182db78d344d913ace2a9a1fd357d3a8b2c4a2df5dac8f497792816c12d9dc3` |

- `st_stock.json`, `st_A2.json`, `st_A3.json` and `st_A3s.json` are the derived state dumps of `p29L_stock-20261216T182026Z-mem`, `p29L_A2-20261216T183556Z-mem`, `p29L_A3-20261216T180125Z-mem` and `p30_A3s-20261216T200540Z-mem`. They are regenerable with `dump_state.py` and not hashed.
- Inputs used: av-cam.bin sha256 `e1b0f84e8323005a34b43de6dd0083fca712d2c654f0d9716512e0a54631bbe7`; kit header `m3og_design.h` sha256 `d6cdbae1501a5432b16f402498563090b9e6ac52b17f303f82d749b5cea38a5a`.

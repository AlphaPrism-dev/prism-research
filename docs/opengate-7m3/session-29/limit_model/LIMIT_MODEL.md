# Transfer-pace limit model: what the stock modes and D1 already say about T1 (devil's advocate)

Date: 2026-12-19. Desk only:
- no QEMU started, no camera, USB, sudo, `/dev/mem` or git;
- read only: av-cam.bin (sha256 `e1b0f84e...bbe7`), the v23 D1 frames in `packs/a7m3-fw404-opengate-v23/medida-v23`,
  the earlier session reports (v23 `inv/a2_readout.md`, `research_fullheight/`, `v25/`, `v26_fullheight/`), the
  saved QEMU state dumps, and `arcane-kit/README.md`;
- written: only this folder.

Tags: [O] firmware bytes or a saved QEMU trace, [HW] our camera, [3P] ArcaneLantern (AL) camera reports,
[M] measured here from saved frames, [I] inference, [H] hypothesis. Clock 72 MHz. P = transfer period
(`0xFC0A1520`), W = 8-pixel words per line, H = sensor line time (`0xFC0A1120`).

## 0. Short answer

1. **No stock mode answers T1 directly.** Every stock mode that uses the channel-1 transfer generator runs
   P >= 800 and <= 0.923 words/clk. Shorter lines exist only on paths without that generator (live view, 120p, AF
   modes: line = sensor line, 420-525 clk; stills development pass: 256-330 clk). They clear the sensor, the DRAM
   and probably the camera core / FE as the limit, but not the transfer/port-9 read chain.
2. **New point: T1 cannot tell a words/clk limit from a limit that scales with the sensor line time.** Sony's 4K30
   crop shortens the sensor line in proportion to the width (440/525 = 0.838, 632/760 = 0.832). So in (words/clk,
   P/H) space T1 sits next to stock 4K24 (0.894 / 1.607 vs 0.909 / 1.592), and T1b next to v25 P760 (1.000 / 1.436
   vs 1.000 / 1.448). **T1 is a clean test of "pure minimum period" only.** If the real rule is "P >= c x H" (c
   between 1.35 and 1.55), T1 and T1b come out exactly as under a rate limit, and v26 (H stays 525, P 726, P/H 1.383)
   still breaks. The DECISION_TREE step "T1 clean -> build v26" therefore has a hole: about 17 % probability
   (model, section 5) of "T1 clean but v26 fails".
3. **D1 re-measured [M].** P707 at 3525 lines and FE step 5969 gives the same picture as A2 (4061 lines, step 6888):
   vertical over-squeeze k = 1.497 (SIFT, 1000+ inliers), uniform from the top band to the break (1.49-1.52), left
   stops at output row ~1423, right wraps with offset D = 1455 (A2: 1429 / 1453-1458). The break is **per line and
   time-invariant**, a discrete 1-of-3 line loss. It is not DRAM bandwidth, not frame time, not the sensor.
4. **Probabilities** (model with stated priors; section 5): T1 clean **~65 %** (only a pure period floor breaks it);
   T1b clean ~25-30 %; P800 clean ~85 %, P780 ~65 %, P760 ~45 % (after a 5 % "other failure" allowance); the
   full-height v26-W664 physically possible ~55 % (~35 % including build risk); full width at full height ~15 %.
5. **Realistic maximum at 23.976p:** most likely full-width result 92.7 % (P780); 99.7 % height only through v26
   (87-91 % width) and only if T1 clean **and** the limit is not tied to H. Otherwise 100 % needs 21.8-22.9 fps.
6. **Cheap sharpeners:** run the 30p block (stock 30p, T1) before the P-modes so a P800 freeze cannot cost the T1
   answer; read T1b and P760 as a matched pair; measure k and the break row on every clip; and, for the next build,
   a 5-unit pace-only **FHD test T2 (P580)** that separates rate from sensor-line-relative limits (section 7).

## 1. Stock modes (`work/limit_model.py`, `work/limit_model_out.txt`)

### 1.1 Through the channel-1 transfer generator (memory re-read: ports 5/6 write, port 9 read, `0xFC0A1520`)

Lists, mux widths and timing rows re-read from av-cam.bin [O]. w/clk in 8-px-word units. occ = lines x P / frame.
"sens px/clk" = line pixels / sensor H (rate on the sensor-to-memory write side).

| mode | lines | P | lead | W (px) | sensor H | P/H | w/clk | px/clk | occ | frame/P | sens px/clk | src |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 4K 23.976 FF (0x1f) | 3437 | 836 | 635 | 760 (6080) | 525 | 1.592 | 0.909 | 7.27 | 95.7 % | 3592 | 11.58 | O, HW |
| 4K 25 FF PAL | 3437 | 823 | 635 | 760 (6080) | 525.5 | 1.566 | **0.923** | 7.39 | 98.2 % | 3499 | 11.57 | O |
| 4K 29.97 1.2x crop (0x13) | 2855 | **800** | 599 | 632 (5056) | 440 | 1.818 | 0.790 | 6.32 | 95.1 % | 3003 | 11.49 | O, QEMU `p33_dev4k30` |
| FHD 29.97 / 23.976 (0x4c/0x4d) | 2219 | 880 | 679 | 488 (3904) | 455 | 1.934 | 0.555 | 4.44 | 81 / 65 % | 2730 / 3412 | 8.58 | O |
| FHD 25 PAL | 2219 | 880 | 679 | 488 | 525.5 | 1.674 | 0.555 | 4.44 | 68 % | 3272 | 7.43 | I (list shared) |
| HD 59.94 / 47.95 col17 (0x05/0x07) | 1154 | 910 | 709 | 520 x 4-px (2080) | 455 | 2.000 | 0.286 | 2.29 | 87 / 70 % | 1320 / 1650 | 4.57 | O |
| HD 59.94 col18 (0x32) | 1120 | 910 | 709 | (2080) | 455 | 2.000 | 0.286 | 2.29 | 85 % | 1320 | 4.57 | I (record not dumped) |
| stills (channel 2, `0xFC0A2520`) | 0 (free) | 800 | 599 | 504 x 4-px realtime | 1120 / 637 | - | - | - | - | - | - | O |

- Every stock channel-1 period is >= 800; the highest stock rate is 0.923 (4K25). Stock P/H is always >= 1.566.
- 4K24 and the 4K30 crop both run the sensor-to-memory side at ~11.5 px/clk (1.45 8-px words/clk, split over two
  write ports of 352/408 words: 0.67/0.78 per port). The single read port 9 carries 0.909-0.923.
- 4K30 crop: frame/P allows P 827 at the 98.3 % cap, Sony uses 800. A rate limit of 0.923 would have allowed a 1.09x
  crop at 30p; Sony chose 1.2x at exactly P 800. Weak hint for a period-type rule (or just a product choice).

### 1.2 Sensor-paced modes (no `0xFC0A1520` write; H2 = H) [O timing tables `0x63E20F58` NTSC, `0x63E213C0` PAL]

| class | H (clk) | lines/frame | fps | readout | line content |
|---|---|---|---|---|---|
| LV / stills LV / 60p class | 420 (PAL 400) | 2860 (3600) | 59.94 (50) | 16.7 (20.0) ms | 2016-2080 px, 4-px words, FE0 only [O QEMU] |
| 120p / 240p / S&Q / AF | 420, 455, 525 (PAL 400, 525, 576) | 1430 / 1320 / 1144 / 715 / 572 ... | 119.88 / 239.76 / 252-264 | 3.8-8.3 ms | subsampled lines |
| APS-C LV class | 525 (PAL 576) | 2288 (2500) | 59.94 (50) | 16.7 ms | 1344 px |
| stills-hi (0x68/0x4e, 12-bit class) | 637 | 4064 | 25.12 | **36.0 ms** | full width 6076 px |
| stills (0x0b..) | 1120 | 4064 | 14.29 | 63.2 ms | full width |
| stills development pass (0xac..0xc9) | camera-core H2 256 / 293 / 330 | 16002 / 8001 / 7812 / 3906 | one-shot | - | 384 words: 1536 px (fmt 0x2C/0x2D) or 3072 px (fmt 0x31) |

- 120p does not read the sensor at full resolution: 1320 lines per 8.3 ms with about 1/3 of the rows and width. In
  pixels per second it is below 4K24. It proves nothing about full-width lines.
- The development pass is the only stock case with lines much shorter than 707 that carry 8-px words: 384 words per
  330 clk = **1.16 words/clk** (9.3 px/clk) through mux input 2 into the camera core [O values, I that the camera core
  paces it at H2]. It uses channel 2 (P 800) on the DFE side, not the channel-1 generator. So it clears the camera
  core / FE ingest rate as the limit [I, medium-low], not the read chain.

## 2. Does any stock mode answer part of T1?

| question | answer | evidence |
|---|---|---|
| channel-1 period < 726 at any width? | **no** (min 800) | [O] 6 lists |
| channel-1 rate above 0.915 (v26-W664)? | **yes, 0.923** (4K25 PAL) | [O]; so W664 is inside a proven *rate* (not a proven period) |
| channel-1 rate >= 0.959 / 0.992 (W696 / W720)? | no | [O] |
| any line period < 707 anywhere? | yes, but only on paths without the channel-1 generator (LV 420, 120p 420-455, development pass 256-330) | [O] |
| sgc1 (FE line generator) period below the D1 value? | yes: LV runs sgc1 1120 cycles with 503 active (blank 617); D1 had 1885 / 1520 (blank 365) | [O QEMU `st_stock.json` pre-4K state] |
| DRAM write side above the read rates in question? | yes: 1.45 words/clk on ports 5/6 in every 4K mode | [O] |

So the stock modes clear the sensor, the DRAM system and (probably) the camera-core line generator. What remains
untested in stock is exactly the chain T1 probes: channel-1 generator + port-9 read + mux input 1 + of0 handoff.

## 3. D1 re-examined [M], and ArcaneLantern's test 24

### 3.1 New measurements on the saved v23 frames (`work/d1_*.py`, outputs next to them)

D1 = A3s window (3500 rows, 3525 transfer lines), FE V in 3480, step 5969, P 707 / lead 506, occupancy 83 %.

| quantity | D1 (C0110 v23) | A2 (v21, `lines/artefact_model.md`) | prediction for exactly 1.5x |
|---|---|---|---|
| top-band SIFT, stock rows per D1 row | 1.537 (left 1.536, right 1.534; 3 frames, ~300 inliers each) | 1.775 / (6888/5818) | 1.0267 x 1.5 = 1.540 |
| implied loss factor k | **1.497** | 1.4993 | 1.5 |
| k per band (rows 0-350 / -700 / -1050 / -1420) | 1.495 / 1.493 / 1.504 / 1.523 | - | constant |
| left live end (output row) | ~1423 (seam spike rows 1421-1425) | 1429 | 1447 |
| right half wrap offset D | 1455 (12 bands, 1454-1458) | 1453.5-1457.7 | - |

Reading:
- Same k, same break rows, same left/right structure at 3525 and 4061 lines, 83 % and 96 % occupancy, step 5969 and
  6888, lead 506 and 635. Only the pace is common. The effect is **per line**, not per frame.
- k is constant down to the bottom of the live band. The last ~26 % of D1's transfer lines (output rows ~1050-1420)
  are read after the sensor has finished writing (3500 rows x 525 = 1.84 M clk; line 2600 x 707 = 1.84 M clk). The loss
  does not relax there (if anything +2 %). **No write/read DRAM contention mechanism fits.**
- The whole sensor window is present in the top 2/3, squeezed 1.5x: every sensor row reached memory, and one transfer
  line in three never reached the FE.

### 3.2 Which failure class fits

| mechanism | fit | why |
|---|---|---|
| sensor-side timing violation | **no** | sensor H/V unchanged (`0xFC0A1120` 524/5719 in D1 and A2 [O]); full window content delivered; A1/A2 read 4036 rows at H 525 |
| DRAM bandwidth | **no** | D1 average traffic (3500 + 3525 lines x 6080 B x 23.976) = 1024 MB/s, below stock 4K25 (1041 MB/s, clean); overlap peak only +6 % over 4K25; loss unchanged after writes stop; a bandwidth limit would be noisy, not an exact 3:2 every frame |
| continuous FIFO overflow (consumer slower than producer, drops the excess) | **no, as such** | a cap >= 0.934 w/clk would lose at most 13 % at 1.075, not 33 %; AL's PAL P696 (faster) lost slightly *fewer* lines (3.3) |
| per-line underrun with a discrete cadence (a line or pair slot missed in a fixed 1-of-3 pattern, e.g. pair-wise or 3-slot arbitration at the port-9/transfer -> FE handoff) | **yes** | time-invariant, exact rational, per-line, independent of N/occupancy/step/lead, Bayer parity kept (pairs) |

The left-stale / right-wrap geometry is a consequence, not a cause: channel 1 owns the transfer generator and closes
at its frame end, channel 2 has no generator and keeps consuming (a2_readout 3). It says nothing about rate vs period.

Practical consequence: **outcomes are binary.** A P or T mode should either be clean or show the ~2/3 picture. A
partial result (k between 1.0 and 1.5, or a break row other than ~1420-1460) would falsify this model: stop and
analyse.

### 3.3 ArcaneLantern test 24 (PAL, P 696, 4061 lines, 1.092 w/clk, P/H 1.324)

- Reported [3P]: 1,492 of 2,160 rows refreshed on the left, about 1,516 on the right; below, left stale, right repeats
  its top. Same class and same left/right offset (AL 24 rows; ours 26-32) as our NTSC P707.
- With our mapping (same window, FE step and squeeze 1.185), 1492 / 1516 imply k ~1.43-1.46, against 1.50 at NTSC
  P707. If the numbers are accurate, the faster PAL pace lost **fewer** lines. That contradicts every continuous
  rate-overload model (they predict k >= 1.5 x 707/696 = 1.52) and supports a threshold mechanism whose ratio is set by
  structure, not by how far the pace is below the floor. The 4 % could also be their counting method.
- `Lost CAMOUT_V` / `S-Ele Refresh!` in AL's README belong to line-count mismatches (v12 tests 9-11, ports at 3437;
  test 22 crop), not to test 24's pace. Nothing in their report ties these prints to the pace break.
- AL v11 also concluded "full height at 24p needs lines ~15 % shorter, below what the front end allows (761 words per
  line)", i.e. the same "about 1 word per clock" picture [3P, I].
- AL v11/v12 test 11 (NTSC, P 814, 760 words = 0.934 w/clk, P/H 1.550) showed no 2/3 squeeze (its frame ended for a
  port-count reason): **clean pace at 814** [3P, medium]. AL test 7 (P 815) likewise.

## 4. Sensor side: not the limit [HW + O]

- Budget at 23.976p for 4061 rows: 41.7 ms / 4061 = 10.3 us per row; 4K24 uses 525 clk = 7.29 us per row.
- 4036 rows x 525 = 2.119 M clk = 29.4 ms = 70.6 % of the frame, with the stock H/V (524/5719). A1, A2 and D1 ran this
  on our camera, and the top 2/3 of A2 contains the whole 4036-row window [HW]. The sensor delivered all rows.
- Stock stills-hi (0x68) reads 4064 full-width rows at 637 clk: 36.0 ms continuously at 25.1 fps [O].
- The a7 III has no full-width 4K30: the 4K30 crop reads 2830 rows x 440 clk = 17.3 ms. Even full width at 30p would fit
  the sensor (4036 x 525 = 29.4 ms < 33.4 ms); the transfer would not (P <= 581).
- Rolling shutter: stock 4K24 3412 x 525 = 24.9 ms; full height 29.4 ms (+18 %), unless the sensor line is shortened.

## 5. Hypotheses and predictions

Let X = the lowest clean period at 760 words and H 525. Known: broken at 707 [HW], clean at 814 [3P] and 823 [HW].

| id | rule | why it is plausible |
|---|---|---|
| HP | P >= X, independent of W and H | Sony never programs < 800 on either transfer channel; 4K30 crop leaves rate headroom unused |
| HR | W / P <= 760 / X (words per clock) | the single read port carries 0.92 while the writes are split over two ports; "1 word per 72-MHz clock" is a natural engine size (AL's "761 words") |
| HH | P >= X x H / 525 (scales with the sensor line) | the transfer generator lives in the same DFE timing block as the sensor generator (`0xFC0A1120` / `0x1520`); the firmware derives a byte = round(24 x P / H) for every mode; all stock modes have P/H >= 1.566, all failures <= 1.347 |
| HA | P >= a + b W (fixed per-line overhead + rate) | DMA/handshake overhead per line; the FE-blank version (`sgc1 8P/3 - 2W >= B`) is one instance |

Key fact: **HR and HH make the same prediction for every point of tomorrow's load** (section 0 point 2). Only a
test that changes W and H differently separates them: v26 itself, or FHD (488 words, H 455: 0.642 vs 0.867).

Per-point quantities (`work/limit_model_out.txt` section 2):

| point | P | W | w/clk | P/H | sgc1 blank | 4K24-equivalent P under HR / HH | status |
|---|---|---|---|---|---|---|---|
| stock 4K24 / 4K25 | 836 / 823 | 760 | 0.909 / 0.923 | 1.592 / 1.566 | 709 / 674 | - | clean [HW] |
| AL test 11 | 814 | 760 | 0.934 | 1.550 | 650 | - | clean [3P] |
| v25 P800 / P780 / P760 | 800 / 780 / 760 | 760 | 0.950 / 0.974 / 1.000 | 1.524 / 1.486 / 1.448 | 613 / 560 / 506 | same | tomorrow |
| D1/A1/A2; AL test 24 | 707; 696 | 760 | 1.075; 1.092 | 1.347; 1.324 | 365; 336 | - | broken |
| **T1** | 707 | 632 | 0.894 | 1.607 | 621 | **850 / 844** (easier than stock 4K24) | tomorrow |
| **T1b** | 632 | 632 | 1.000 | 1.436 | 421 | **760 / 754** (= P760) | tomorrow |
| v26 W720 / W696 / W664 @726 | 726 | 720 / 696 / 664 | 0.992 / 0.959 / 0.915 | 1.383 | 496 / 544 / 608 | 766 / 793 / 831 (HR); 726 (HH) | design |
| full width @726 | 726 | 760 | 1.047 | 1.383 | 416 | 726 | design |
| T2 FHD @580 (proposed) | 580 | 488 | 0.841 | **1.275** | 570 | 903 / 669 | proposed |

Monte Carlo (priors HP 0.25, HR 0.35, HH 0.20, HA 0.20; X uniform on (707, 814], HP on (707, 800] because the stock
4K30 crop runs 800 clean; HA overhead 20-80 % of X). P(clean), before any non-pace risk:

| point | HP | HR | HH | HA | mixture |
|---|---|---|---|---|---|
| T1 | 0.00 | 1.00 | 1.00 | 0.61 | **0.67** |
| T1b | 0.00 | 0.49 | 0.44 | 0.03 | 0.27 |
| v25 P800 / P780 / P760 | 1.00 / 0.78 / 0.57 | 0.87 / 0.68 / 0.49 | same as HR | same as HR | **0.90 / 0.71 / 0.51** |
| v26 W720 / W696 / W664 | 0.20 | 0.55 / 0.80 / 1.00 | 0.18 | 0.36 / 0.48 / 0.64 | 0.35 / 0.46 / **0.56** |
| full width @726 | 0.20 | 0.18 | 0.18 | 0.18 | 0.19 |
| T2 FHD @580 | 0.00 | 1.00 | 0.00 | 0.23 | 0.40 |

- P(W664 works | T1 clean) = 0.75, W696 0.61, W720 0.45. **P(T1 clean but W664 fails) = 0.17.**
- The priors are judgement. Moving HP to 0.40 lowers T1 clean to ~0.50; the qualitative conclusions do not change.
- Non-pace risks for the P-modes (allow ~5 % each): P800 is the closest mode to A3p (801/600, +244 rows), which froze
  live view in a load with a lost log; P780/P760 get the A2 camcore value `0xF3021548` 0x6666 (QEMU), unknown role (D1
  broke with 0x4000, so it is not the pace trigger); P780/P760 depend on the I-cache serving the RC immediates.
- Modal single scenario ("about one word per 72-MHz clock plus a small per-line overhead", HR/HA with X 765-790):
  P800 clean, P780 clean, P760 broken or marginal, T1 clean, T1b broken, v26 W696/W664 clean, W720 marginal.

## 6. Height at 23.976p (cap 0.983, 4052 rows = 100 %)

| full-width floor | best full-width height | full height needs |
|---|---|---|
| > 800 (P800 broken) | 87.9 % (A3rL17 [HW]) | 21.2-21.8 fps |
| 780-800 | 89.7 % (P800) | 21.8-22.3 fps |
| 760-780 | 92.7 % (P780) | 22.3-22.9 fps |
| <= 760 | 94.5 % (P760); about 95-96 % with a later P750 | 22.9 fps |
| <= 726 | 99.7 % at full width (P726, A2 vertical set) | 24 fps |

- Full-width probabilities from the model: >= P760 clean 0.51, best P780 0.20, best P800 0.19, none 0.10. Expected
  full-width height about 92-93 %.
- 99.7 % height at 87-91 % width (v26-W664/W696) physically ~55 % / ~45 %; times a v26 build/stitch success of maybe
  0.6-0.7 (about 180 new horizontal words, 20 unresolved FE values), **~35 % to see it working**.
- Full width at full height (P <= 726): ~15 %.

## 7. Test tweaks

Tomorrow (v25 pack as built, no new code):

1. **Run the 30p block first** (stock 30p, T1; then the log read), then the 24p block, and T1b last. T1 is the most
   conservative test of the load under HR/HH/HA (4K24-equivalent P ~845, easier than stock) and the only one that
   tests HP. The LEEME ends the load on a P800 freeze, which would cost the T1 answer if T1 stays last. T1b
   (equivalent to P760) belongs after the P-modes.
2. **Read T1b and P760 as a matched pair** (both exactly 1.000 w/clk, P/H 1.436 vs 1.448):
   - both clean or both broken: consistent with HR/HH; the pair fixes the floor at 760 words;
   - T1b broken, P760 clean: HP or a per-line overhead (HA): narrow lines help less than proportionally (choose W one
     step narrower in v26);
   - T1b clean, P760 broken: the P760 extras are to blame (+416 rows, FE 6531, 0x6666, mask origin, RC immediates),
     not the pace: worth a P760 variant without the RC patch.
3. **Correct the LEEME reading of "T1 LIMPIO"**: it shows that the period alone is not the limit. It does not yet
   open the narrow-line route (HH remains); that needs T2 or the v26 clip itself.
4. **Measure every T/P clip the same way**: SIFT sy of the top band against the stock clip of the same mode
   (k = expected sy / measured sy), the left live-end row and the right wrap offset D. Expected for a pace break:
   k 1.5, left ~1420-1430, D ~1455 (24p); report any other k or break row as a model failure. Put some motion in the
   lower third of the scene (stale vs live is then unambiguous; the D1 frames were nearly static).
5. Watch P800 for the A3p-type freeze specifically (live view stuck) and note it separately from a 2/3 picture.

Next build (cheap, pace-only, the T1 template):

6. **T2 = stock FHD 23.976p (XAVC S HD 24p), P 880 -> 580.** 488-word lines, sensor H 455: w/clk 0.841 (below every
   proven value), P/H 1.275 (below the broken D1 1.347), P far below 707. HR predicts clean; HH and HP predict broken.
   With T1 it separates all three: (T1 clean, T2 clean) = rate -> build v26; (T1 clean, T2 broken) = sensor-line-relative
   or overhead -> v26 at H 525 will break, go to the lower frame rate or a shorter sensor line; (T1 broken) = period.
   Words [O]: transfer `0x03E1ED90` 0x036F08AA -> 0x024308AA (579/2218); lead `0x03E1ED98` 0x2A7 -> 0x17B (P - 201);
   timing row 25 H2 `0x03E211BC` 880 -> 580 (row 24, `0x03E211A4`, for HD 30p); runtime twin and derived byte (stock
   round(24 x 880/455) = 46 = 0x2E -> 31 = 0x1F) to be found in QEMU, as for T1. Lines 2219 x 580 = 43 % of the frame.
   Optional T2b P640 (P/H 1.407) brackets an HH constant.
7. Optional C30 points between T1 and T1b (P 670 / 650) map the floor without row, mask, FE-step or RC confounds;
   under HR/HH they reproduce P800/P780 (4K24-equivalent 806 / 782), so they only add a confound check.
8. QEMU (other agent, when free): confirm that the derived byte `0x04201B6C` is consumed only by firmware (v23 setdiff
   shows no MMIO difference for it in D1). If it reaches a DFE/camcore register, HH gains weight.

## 8. Files (`work/`, hashes in `work/SHA256SUMS`)

- `limit_model.py` -> `limit_model_out.txt`: stock-mode table (re-read from av-cam.bin, sha-checked), per-point
  quantities, Monte Carlo, height table. `python3 -I limit_model.py <av-cam.bin>`.
- `timing_rows.py` -> `timing_rows_out.txt`: scan of the NTSC (`0x63E20F58`) and PAL (`0x63E213C0`) timing rows.
- `d1_rows.py`, `d1_sift.py`, `d1_bands.py` -> `*_out.txt`: D1 break rows, wrap offset, SIFT k and per-band k from the
  saved v23 frames (`~/.venvs/a7m3-usb/bin/python -I <script> <medida-v23 dir>`). The original D1 clip (C0110, v23) is
  no longer on the Desktop; only the three saved frames were available.

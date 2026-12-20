# QEMU: imaging-pipeline MMIO at the 4K24 REC entry, stock vs v21 A3 (15:9) vs v21 A2 (3:2)

Date: 2026-12-16. QEMU only. No USB or camera access, and no input file was modified.
Card `sd29-v21`, steps `steps_v21.txt`, probes `rcprobes.txt`. Mode applies: A3 `units=204 bytes=254 tbb=14->33 st=ok`
and A2 `units=208 bytes=407 tbb=14->0e st=ok`.

## 0. Short answer

- **The resizers are in the camera core (0xF3xxxxxx), not in the DFE window.**
  - FE, the Bayer-domain front-end scaler: one unit per image half, at `0xF3011200` and `0xF3111200`.
  - RC, the movie resize/crop engine: `rc0`/`rc1` at `0xF3883000` and `0xF3983000`, channel block 0x3000.
  - Live view uses RC channel 0x2000 instead.
  - FE and RC are the only units with in/out size plus step registers on the 4K movie path.
- **A3 (15:9).** These are the only resizer values that change, and they reproduce the hardware geometry:
  - FE vertical input/crop goes 3392 -> 3540.
  - FE vertical step goes 5818 -> 6072, so 3540 rows are squeezed into the unchanged 2388 FE output rows.
  - RC horizontal step goes 4172 -> 4084, and the RC horizontal start goes 0 -> 40.8 px.
  - Predicted sx 1.0215 / sy 0.958; hardware gave 1.0213 / 0.9575.
  - No vertical register in the RC changes. That includes V step `+0x1C` = 5818, V start, and the out sizes 2376.
  - No FE phase/start register changes either; they are 0 in all runs.
- **A2 (3:2).**
  - FE vertical input/crop goes to 4016 and the FE vertical step to 6888, which squeezes 4016 rows into 2388.
  - The RC is horizontally stock (step 4171, start 0.4 px) and vertically stock. The 3:2 CalcRC case does
    **not** reach the RC registers as any crop.
  - As programmed, this is a coherent full-height squeeze: 1.85 sensor rows per output row.
  - Hardware shows 2.76 sensor rows per output row, with content in about 2/3 of the frame. That is exactly 1.5x
    the programmed FE step: 6888 x 1.5 = 10332, i.e. 2.52 sensor rows per FE row. With the x1.1 RC margin that is
    2.78 sensor rows per output row and about 1590 FE rows (about 1445 output rows) of content.
  - No captured register carries this factor. The over-squeeze is not programmed by any resizer/crop register the
    ARM writes. It is hardware behaviour, or a unit not visible to the CPU-store trace, at the large FE step (or the
    sensor/DFE line delivery).
- **The A3 lines (C0114).** No register exists that differs only "vertically and in phase" between stock and A3,
  apart from the FE step/crop.
  - The two QEMU-visible candidates are below. Both are inferences [I].
  - (a) **The FE Bayer-domain vertical squeeze at step 6072 itself.** The rest of the FE block (filter/phase/tap
    words `+0x1214..+0x1230`, `+0x1400..`) stays at the stock 5818 setup.
  - (b) **The RC `+0x1C` word.** It equals the FE V step in stock (5818 = 5818) but stays 5818 while the FE runs
    6072 (A3) or 6888 (A2). If the RC uses it as the FE row pitch, for example for vertical Bayer/chroma siting,
    it is stale in both modes.
  - Note: v19 A3 had the same FE step 6072 and was clean, while v21 A3 adds the RC horizontal upscale
    (step 4084 < 4096), a fractional H start and `+0x0C` 251 -> 256.
  - So the decisive next QEMU run is **v19 A3 vs v21 A3** with the same windows.

## 1. Runs

| run | dir (`~/a7m3-runs/`) | REC window (trace lines) | events | crash after REC |
| --- | --- | --- | --- | --- |
| stock | `p29L_stock-20261216T182026Z-mem` | 5041459-5179377 | 5.19 M | 1 (known no-guard S-Ele crash; window shorter) |
| A3 v21 | `p29L_A3-20261216T180125Z-mem` | 7824358-8069882 | 8.48 M | 0 |
| A2 v21 | `p29L_A2-20261216T183556Z-mem` | 7550088-7721957 | 7.97 M | 0 |

**Capture windows:**
- `mem=0xfc000000:0xfc200000` (DFE/imager/p2s);
- `mem=0xf3000000:0xf3400000` (FE units, FE AIF, camcore f302/f303, f320x/f321x);
- `mem=0xf3500000:0xf4000000` (f350, ccnr, RC0/RC1 core + pbl, f381/f391, AIF groups).

Audio `0xF34xxxxx` was skipped. `MAXEV=150000000` was set and never reached.

**Run notes:**
- The broad capture slows the guest about 2x. The stock `runmode2.sh` key timing then drops keys: the first
  `p29L_stock-20261216T163806Z` landed on "60p 50M" (s3.png), and A3 attempts 1-4 never reached the MODS page.
- Those runs are discarded.
- The three valid runs use `lines/runmode3.sh`. It is a copy of `runmode2.sh` that calls `lines/wiz_slow.sh`
  (wizard waits x2) and `lines/setup4k_slow.sh` (KW 7), with mode keys at KW 7.
- All three show XAVC S 4K / 24p 60M in s3.png.

**Tables:**
- `lines/diff_A3.md`, `lines/diff_A2.md`: every PA whose REC-time state or window value set differs. Built by
  `lines/mmio_diff3.py`; machine-readable `lines/diff.json`.
- `lines/setdiff_A3.txt`, `lines/setdiff_A2.txt`: written in both REC windows with a different value set. AIF,
  evsel, fopd, sgc1, unmodelled and ccnr are filtered out. Built by `lines/setdiff.py`.
- Many rows in `diff_*.md` exist only because the stock window is shorter (crash): ccnr `0xF385xxxx`, RC core
  state counters. Use `setdiff_*.txt` for real value changes.

## 2. Resizer register map (as written at the 4K24 REC entry, stock)

Format: hi16/lo16 decimal. "x2" means the same register exists in both halves: FE `0xF301xxxx`/`0xF311xxxx`,
RC `0xF388xxxx`/`0xF398xxxx`.

### FE (campig) per half, writer PC `0x63783524` (record copy), 0x63CD32xx

| reg | stock | meaning [I unless noted] |
| --- | --- | --- |
| `+0x1200` | 0 | start/phase (0 in every run) |
| `+0x1204` | 3392/3096 | V input / H input (per half) |
| `+0x1208` | 3392/3096 | V crop / H crop |
| `+0x120C` | 2388/2016 | V out / H out |
| `+0x1210` | **5818/6281** | **V step / H step (Q12)** = FE record +0x20E/+0x20C [O] |
| `+0x1214` | 256/160 | filter/tap config (unchanged in all modes) |
| `+0x1218`, `+0x121C` | 0 | phase/offset (0 in all; FE1 `+0x1218` = 0x3F38 in all) |
| `+0x1224..+0x1230` | 2/2, 3967/3967, 1983/1983, 7/7 | clip/limits (unchanged) |
| `+0x2060/+0x2064` | 1506/848 | quarter-size sub-image (6024/4, 3392/4) |

### RC movie channel (rc0/rc1 pbl, channel block 0x3000), setters `0x63D73Ex..0x63D73Fx`

The values come from the RC param struct (+0x30 = H step, +0x34/+0x38 = V step word, +0x3C = H start; call sites
`0x63D754F0..0x63D75646`, `0x63A3BAF8..`).

| reg | stock rc0 | stock rc1 | meaning |
| --- | --- | --- | --- |
| `+0x0C` | 251/256 | 251/256 | filter/phase config (hi changes 251 -> 256 in A3) |
| `+0x10` | 256/256 | 256/256 | |
| `+0x18` | 4172 | 4172 | **H step** Q12, in FE-output px (1968 x 4172/4096 = 2004 of 2016) [I, consistent in all 3 runs] |
| `+0x1C` | **5818** | 5818 | "V step" word, equal to the FE V step in stock. Not a plain FE-row step (see section 4) |
| `+0x20` | 0 | 0xFB30 (15.70 px) | **H start**, Q12 FE px |
| `+0x24` | 0 | 0 | V start (0 in all runs) |
| `+0x28/+0x2C/+0x3C` | 1968/2376, 1924/2376, 1968/2376 | 1968/2376, 1916/2376, 1968/2376 | out W/H |
| `0xF388C028/2C` | 1984 / 2376 | 1920 / 2376 | output buffer size |

The live-view channel (0x2000) for comparison:
- step 4021/4778, start 5210/569, out 1008x798 and 1024x684.

The stock FE output is 2016x2388 per half, and the RC is vertically 1:1 on it: 2376 out rows from 2388 FE rows.

## 3. Resizer values that change

| PA (both halves) | stock | A3 v21 | A2 v21 | note |
| --- | --- | --- | --- | --- |
| FE `+0x1204/+0x1208` V | 3392 | **3540** | **4016** | H 3096 unchanged |
| FE `+0x120C` out | 2388/2016 | 2388/2016 | 2388/2016 | unchanged by design |
| FE `+0x1210` V step | 5818 (1.4204) | **6072 (1.4824)** | **6888 (1.6816)** | 3540 x 4096/6072 = 2388.0; 4016 x 4096/6888 = 2388.1 |
| FE `+0x2060/64` | 1506/848 | 1506/885 | 1506/1004 | quarter heights |
| RC `+0x0C` | 251/256 | **256**/256 | 251/256 | A3 only |
| RC `+0x18` H step | 4172 | **4084** | 4171 | A3: 2937.4/3000.7 x 4172 = 4084 (< 4096: horizontal upscale) |
| RC `+0x1C` | 5818 | 5818 | 5818 | **unchanged** |
| RC0 `+0x20` H start | 0 | **0x28D35 (40.83 px)** | 0x6A1 (0.41 px) | A3: (3000.7-2937.4)/2 = 31.6 half-units = 63.3 sensor px x 2016/3096 = 41.2 FE px |
| RC1 `+0x20` H start | 0xFB30 (15.70) | 0xF305 (15.19) | 0xFA4D (15.64) | right half |
| RC `+0x24`, `+0x28..+0x3C` | 0, 2376 rows | same | same | no vertical change in any mode |

Geometry check against the hardware (FE-row/RC model, all [I] from the registers above):

| mode | sensor rows in RC output (2376 x FE step / 4096) | predicted sy vs stock | HW sy | RC H read (FE px) | predicted sx | HW sx |
| --- | --- | --- | --- | --- | --- | --- |
| stock | 3374.9 | 1 | 1 | 2004.5 | 1 | 1 |
| A3 v21 | 3522.2 | **0.958** | **0.9575** | 1962.2 | **1.0215** | **1.0213** |
| A2 v21 | 3995.6 (1.85 rows/out row) | 0.845 | content 1.00 of 4000 rows in ~67 % of rows: **2.76 rows/out row** | 2004 | 1.0 | 1.0 (0.419 = stock) |

- A3 matches to 0.1 %. This confirms the FE step is the only vertical scaler and the RC is vertically 1:1.
- A2 differs by a factor 2.76/1.85 = 1.49, i.e. **1.5**. QEMU contains nothing that programs this factor:
  - every FE/RC size, step and start is as above;
  - the AIF line counts/pitches show no geometry difference (only ctrl/enable bits in `F3102x00`);
  - the DFE/imager differences are the expected +624-row line counts (section 5).

## 4. What RC `+0x1C` can and cannot be

- If `+0x1C` = 5818 were an RC vertical step in FE rows, stock would be squeezed twice (1.42 x 1.42) and the RC
  would need 3375 FE rows from a 2388-row FE output. So it is not that.
- Its stock value equals the FE V step exactly (5818, the FE record +0x20E). In A3 and A2 it stays 5818 while the FE
  step becomes 6072/6888, so the "same value as the FE" relation is broken in both modes.
- If the RC uses it as the FE row pitch (sensor rows per FE row), for example for vertical Bayer/chroma siting or a
  sensor-referenced V coordinate, it is stale in A3 and A2. That fits A3's pure-Cb row defect on a fixed
  input-side lattice (`artefact_model.md`, about 6 sensor rows pitch) [I, low-medium].
- Its source is the RC param struct field +0x38/+0x54, depending on the caller. It was not traced back to a table:
  5818 is not computed from the RC rectangle, because A3's 1762.4 height would give about 6076.
- A cheap test: probe `0x63D73F02` (r1 and lr) in the next A3 run to find the caller and its struct.

## 5. Other blocks that change (not resizers, listed for completeness)

All of these scale with the input height and are consistent with A3 (x1.044) and A2 (x1.184); none is a crop or
step:
- **Sensor/DFE** (`0xFC088xxx` p2s, `0xFC0A1xxx..0xFC0ADxxx`):
  - mode-byte register write `0xFC0883B4` 0x17 -> 0x1B (A2 and A3);
  - sensor writes `0xFC088398/9C/5FC/604/608`;
  - receiver/link/image/ofmt line counts +148 (A3) / +624 (A2);
  - A2 only: transfer `0xFC0A1520` 835 -> 706 and `0xFC0A1524` 635 -> 506 (the lead fix).
  - Same picture as `../QEMU_MMIO_RESULTS.md`.
- **FE input stage** (`0xF3000420..0xF3000B90`, `0xF3100xxx`, `0xF3122418`/`0xF3123418` sif): line counts
  3425-3429 -> 3573-3577 / 4049-4053.
- **Grid/statistics units**, all proportional:
  - FE `+0x3508..+0x3D0C`: 2385/1010 -> 2493/1054 / 2827/1196;
  - `+0x390C..`: 1696 -> 1770 / 2008;
  - camcore `0xF3021A14..0xF3021A50`: lens-shading-like grid 845 -> 882 / 1001 rows, 1932 -> 2024 / 2254;
  - camcore `0xF3021720..0xF3021E40` and `0xF3020620/2C`: 3387-3392 -> 3535-3540 / 4011-4016;
  - `0xF3203E08` 3388 -> 3536 / 4012.
- **A2 only:** camcore `0xF3021548` hi 0x4000 -> 0x6666 (0.25 -> 0.40, enable bit 0).
  - Written once per REC entry by setter `0x6379A60E` (indirect call, caller not found).
  - Purpose unknown; it is the only non-proportional camcore value unique to A2. Worth a probe.
- **Not geometry:** `0xF3015300..0xF30154B4` (a 0..1023 monotonic 110-entry curve, rewritten per scene) and
  `0xF3215xxx` (small AE/AWB-like values) differ with scene/timing.

## 6. Conclusions and next steps

1. **A2's over-squeeze is not a resizer programming error.**
   - The ARM programs a coherent full-height squeeze. The extra x1.5 happens downstream of the register writes.
   - It could be FE behaviour at a V step > 1.5 (6888 > 6144), consistent with A3p's 6236 freezing. Or the
     sensor/DFE could deliver about 2/3 of the expected lines over the full height, leaving the rest of the FE
     input stale.
   - QEMU cannot see either one. `static_resizer.md` reaches the same 1.5x / 6144 rule statically.
   - Practical rule until it is understood: keep the FE V step <= 6144. Get more rows by raising the FE output
     height (and the RC/YC chain), not by a bigger FE step.
2. **A3's lines.** The QEMU-visible levers are:
   - (a) the FE V step 6072 with stock FE filter words;
   - (b) the stale RC `+0x1C` = 5818;
   - (c) the RC horizontal upscale mode (step 4084 < 4096, `+0x0C` 256, fractional H start). This is the only RC
     difference between the clean v19 A3 and the lined v21 A3 that is visible here [I].
3. **Next QEMU runs (one at a time, same windows, `lines/runmode3.sh`):**
   - v19 A3 (clean on hardware) vs v21 A3 (lines). Expect to isolate the RC fields.
   - Add probes `0x63D73F02` (RC `+0x1C` writer, lr) and `0x6379A628` (`F3021548` writer, lr).
4. **Hardware A/B suggestion:**
   - A3 rows with the RC fit kept at full width: no horizontal crop, so RC `+0x18` stays 4172 >= 4096. For example
     a 15:9 variant that crops vertically instead.
   - If the lines vanish, the cause is (c). If they stay, poke RC `+0x1C` to 6072 to test (b).

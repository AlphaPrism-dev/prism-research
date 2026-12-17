# ZV-E10 2.03 Stage 1 ISP0 field map

Offsets are hexadecimal bytes from `0xf3000000`. This map covers CamHead, its test pattern generator (TPG) and selected adjacent ISP0 controls. AIF3 is the observation point. Neither synthetic pixels nor activity at an input proves that upstream timing and flow control are correct. The location of the multi-frame stop is undetermined.

## Measured constant-pattern output at unity gain

With `0100[0]` set, `0478=1`, `3300[0]=1`, `3300[22:20]=0`, `3300[16]=0` and the other TPG registers initially zero, the following model matched all 18,095,616 samples in eight 2016 × 1122 frames. Coordinates start at the first captured 16-bit little-endian sample. The color names refer to the observed RGGB positions.

```python
levels = [(reg >> 16) & 0xfff for reg in (reg3314, reg3318, reg331c)]
enabled = (reg3300 >> (7 - (x & 3))) & 1
sample = (levels[(y & 1) + (x & 1)] << 2) if enabled else 0
```

| x modulo 4 | 0 | 1 | 2 | 3 |
| --- | --- | --- | --- | --- |
| Enable bit in 3300 | 7 | 6 | 5 | 4 |
| Even y | R, 3314 | G, 3318 | R, 3314 | G, 3318 |
| Odd y | G, 3318 | B, 331c | G, 3318 | B, 331c |

A disabled phase supplies zero to the gain stage while keeping its pixel position. At unity gain this gives a zero output. In this configuration the upper 12-bit values drive bits 13:2 of the observed W0 samples. The lower fields were populated with different tags. In the spatial tests below these fields supplied a base value before the upper clamp. The physical location of the two-bit shift remains unknown.

[Measured vectors](../../research/device/zve10_ram_boot/stage1_tpg_evidence.csv) record the control and level readbacks. For example, `0123089a / 04560bcd / 07890ef0` gave even-row samples `048c 1158` and odd-row samples `1158 1e24`. The single-bit clears each changed 565,488 words relative to repeating the first word of each row parity. The phase-aware model had zero errors. The alternating mask `a1` retained phases 0 and 2. Each vector is one observed frame. No exhaustive claim is made for all possible level codes.

Use `test_bayer_senser.py --mode stage1-tpg --tpg-vector tags --out <new-directory>` for a live test. The eight local evidence directories are `.local/out/stage1-tpg-<vector>-02`. Require a completed frame, matching readback, `bad_pixels=0`, successful DMA stop, AIF4 recovery and buffer release. The initial `no5-01` run did not complete a frame and is excluded. Each vector uses the existing capture harness and restores the saved TPG configuration.

## Gain after the phase mask

The [gain model](../../research/device/zve10_ram_boot/stage1_gain.py) predicts the W0 sample from the selected 12-bit TPG level. With 01c0 = 68b4 and 3418 = 0, use the following arithmetic. All shifts of signed intermediates are arithmetic.

```python
code = (levels[(x & 1) + (y & 1)] if reg3300 & (0x80 >> (x & 3)) else 0)
g = registers[0x3400 + 4 * (2 * (x & 1) + (y & 1))]
adjusted = 128 + (((code - 128) * g + 128) >> 8)
sample = max(0, min(4095, adjusted)) << 2
```

The zero-gain result is 512 in the capture. Gain 256 is unity. Halfway cases round toward positive infinity, including negative differences from the pivot. In gain6, a masked phase with half gain produces 256, which distinguishes masking before gain from zeroing afterward. Gain0 gives the mapping below with all three input levels set to 1152.

| Location in tile | Offset | Gain code | W0 sample, decimal |
| --- | --- | --- | --- |
| top left | 3400 | 64 | 1536 |
| top right | 3408 | 128 | 2560 |
| bottom left | 3404 | 96 | 2048 |
| bottom right | 340c | 160 | 3072 |

3410 and 3414 were 192 and 224 in that run. Their roles remain open. The [gain captures](../../research/device/zve10_ram_boot/stage1_gain.csv) contain observed tiles and full-frame counts. The runner's historical `bad_pixels` counter measures differences from unity gain. The gain checker verifies each tile against the formula and requires zero mismatches against that tile across the entire frame. It rejects stale coefficient values, mismatched readbacks and incomplete captures. The first gain5 attempt saw five values return to unity and is excluded.

### Processing controls and latch observations

[Raw-frame experiments](../../research/device/zve10_ram_boot/stage1_probes.csv) varied one register at a time in profile 0. Halving 3400 changed exactly the 565,488 top-left samples. Changing 3000, 3010, 3024 or 01c0 individually gave the baseline frame. The latter probes used unity in 3400–3414. The separate half-frame tests changed the three level words or the mask around row 561. The new words read back immediately, yet every captured pixel still matched the initial pattern. These observations exclude an immediate per-pixel update under the tested conditions. They do not identify the precise sampling edge.

The raw checker requires requested, active and end-of-transfer probe values to agree and checks restoration. Runs 3400-02 and 3400-03 sampled unity, and 01c0-04 sampled 6fbc instead of 7fbc. A USB read failed for 3010-01 and 3000-05 had no completed frame. The CSV uses successful retries only. The runner allows at most two reapplications before the first busy sample.

### Firmware coefficient conversion

Routine `0x63d15400` computes a signed 16-bit exponent from `4096 - code`, calls `0x6396f998` with scale 256, narrows the result to 16 bits, and writes it to all six 3400–3414 words. It then sets bit 0 of 3418 from its second argument and clears bits 1 and 4 in separate updates. The [integer model](../../research/device/zve10_ram_boot/stage1_registers.py) reproduces lookup, truncation, overflow and underflow. The verifier checks the 512 halfwords at `0x6462626c` and compares all 65,536 input codes with the original routine. This exhaustive check applies to the firmware conversion only.

Routines `0x63d15876` and `0x63d158ba` load two arrays of unsigned halfwords. The first writes 3000–300c and 3020. The second writes 3010–301c and 3024–302c. The corresponding second-array getter `0x63d15916` masks the first four values to 14 bits and the last three to 10 bits.

Routine `0x63d0c0b6` writes 7fbc for a nonzero Boolean argument. Otherwise it writes 68b4 plus the saved flag at object +16a shifted by 12. Routine `0x63d0c120` saves that flag and updates bit 12 directly only if object byte +169 permits it. The offline verifier substitutes returns for the OS lock calls during these eight transition tests. No firmware file is modified.

## Bit routing from coded frames

With 3300 = `f1`, seven independent single-frame tests placed a different seven-bit signature on each of the 72 input bits in the six 12-bit fields. For register index `k=0..2` and bit index `b=0..23` (low 12 first, high 12 second), the code is `53 * (1 + 24*k + b) mod 128`. Frame i carries bit i of every code. The decoder reconstructs the input signatures from register readback and compares them with both 16-bit lanes on both row parities. Zero is reserved for output bits that never asserted.

| Sample position (x parity, y parity) | Source for sample bits 13 down to 2 |
| --- | --- |
| (0,0) | 3314 bits 27 down to 16 |
| (1,0), (0,1) | 3318 bits 27 down to 16 |
| (1,1) | 331c bits 27 down to 16 |

Bits 15:14 and 1:0 were always zero. No output bit matched a low-field signature. Each frame repeated its observed tile exactly and matched the pixel model across 2,261,952 samples. This verifies the direct mapping for these inputs. It cannot exclude a nonlinear dependency under other settings.

[Seven measured frames](../../research/device/zve10_ram_boot/stage1_tpg_bits.csv) can be decoded offline using the following command. The live equivalents use `--mode stage1-tpg --tpg-vector bit0` through `bit6` with separate output directories. Each trial requires a completed slot, successful stop and recovered preview.

```powershell
$d = "research/device/zve10_ram_boot"
python "$d/decode_stage1_tpg_bits.py" --csv "$d/stage1_tpg_bits.csv"
```

## Firmware interface

[The executable register table](../../research/device/zve10_ram_boot/stage1_registers.py) indexes 187 routines by byte offset from `0x63d00000`. The [verifier](../../research/device/zve10_ram_boot/verify_stage1_camhead.py) checks the firmware digest, runs one-hot and mixed inputs against the actual instructions, and checks stores, getter results and field preservation on emulated memory.

```powershell
uv run research/device/zve10_ram_boot/verify_stage1_camhead.py .local/dumps/firmware/av-cam.bin
```

The 52 packers add shifted arguments modulo 2³². Callers must constrain values to avoid carries. The 61 raw stores take a whole word. The 33 read-modify-write routines preserve bits outside the insertion mask in software. The 31 scalar and 10 paired readers extract the listed bits. None of these counts imply silicon writable masks, reset values or access permissions.

| Offset | Firmware encoding and evidence |
| --- | --- |
| 0000/04/08/0c | CamHead uses shift 6. Sibling gate accessors use 8, 9, 10, 13. Each writes a shifted argument to one address. |
| 0090 | Three inputs at shifts 0, 8, 16. In the reference LiveView capture the word was zero. |
| 0100/0104 | Six inputs at 0, 2, 4, 6, 7, 8. Boolean mask `01d5`. TPG tests set bit 0 through 0100 and clear it through 0104. |
| 0160 / 01c0 | 0160 has a raw store. 01c0 packs 2–5 and 7–14, mask `7fbc`. B9C8 changes bit 12 alone. Individual processing functions remain open. |
| 0400 / 0408 / 040c | 0400 takes a whole word. BFE6 writes 040c first, then updates 0408 bit 0. For `r1=0` the pair is (3,1). Otherwise it is (1,0) or (2,0) for zero or nonzero r2. Physical sync sources are unresolved. |
| 0410 | BA36 reads bit 0, BA52 reads bit 16, BA6E reads the full word. BA74 writes a word. BAF2 packs shifts 0,8,16. BFC8 uses `1 + (object_byte_168 << 8)`. No continuous-mode interpretation is assumed. |
| 0478 | BC94 replaces bit 0 alone. BCA2 packs shifts 0,8,16. BFE6 writes this after 040c and 0408. W0 data observed with value 1. The exact latch edge remains open. |
| 0904 | AD64 extracts bits 9:8. AD6E updates only those bits. Hardware meaning of each encoding remains open. |
| 0810/0910/0c10/0d10/0e10/0f10 | See READ for the individual status getters. Bit 0 and bit 16 have separate readers on several blocks. A repeated value alone cannot identify which block initiated a stall. |

### CamHead coordinate words

Pairs below are high then low, in decimal. The paired getters return low to the first pointer and high to the second, masking each to 14 bits. Whole-pair writers use shifts 0 and 16 without masks. Values come from `stage1-camout-01`. Its nonzero-only dump cannot distinguish an omitted register from a zero value without checking the sampled range.

| Offset | Sample | Confirmed accessor |
| --- | --- | --- |
| 0420 | 520,1165 | Observed word only |
| 0428 / 042c | — / 504,1161 | Paired getters |
| 0430 / 0434 | 1,28 / 504,1161 | Low and high at 0430, high at 0434, each 14 bits with read and update |
| 0438 / 043c | 1,28 / 504,1161 | Paired getters and stores, separate updates to both fields at 0438 and high at 043c |
| 0440 / 0444 | 1,28 / 502,1161 | Paired getters and stores |
| 0448 / 044c | 1,28 / 502,1161 | Paired getters and stores |
| 0450 / 0454 | 451,1163 / 513,1165 | Observed words only |
| 0458 / 045c | 1,28 / 501,1161 | Paired getters and stores, extra high getter at 0458 |

### Window programming and live readback

The [ordered write model](../../research/device/zve10_ram_boot/stage1_windows.py) reproduces the MMIO trace of Sony routine `0x63d0c938`. The verifier executes the whole routine with synthetic object, configuration and sensor descriptor buffers. It compares every write in order across 1,024 deterministic cases and checks that pending translations and the resize flag clear on return. The two descriptor ratio denominators are zero in these tests. The model predicts register writes only. It does not emulate the object metadata or the pixel datapath.

* `0x6377c724` loads 21 words from config + `0x88` using the offset table at `0x645ba5a0`. The order matters. In particular 0490 precedes 0458 and the last three writes are 0408, 040c and 3c80.
* The high field is X and the low field is Y in the firmware calculation. At `0x63d0cc30`, object byte +150 hex selects a new 0438/043c span. The inclusive ends are `x + (width >> 2) - 1` and `y + height - 1` from object +dc/e0. The signed X displacement at +d4 divides by four toward zero. Y at +d8 is used directly. This establishes the four-to-one horizontal conversion in software.
* 0428/042c are the lower and upper limits. Each axis translates as a unit, preserving span. The lower edge takes priority if both limits would be exceeded. Object +148/14c normally moves 0438, 0440 and 0448 together, with independent clamping. Resize overrides that translation for 0438 alone. Object +154/158 moves 0458 separately.
* Before translation, config +640 enables an X adjustment aligned down to eight groups. Object bytes +15d and +15c independently suppress it for the 0430 and 0438 pairs. The descriptor word +44 XOR the nonzero test of byte +48 selects the start or end adjustment. Object +164 and +160 subtract from the corresponding Y starts with saturation at zero.
* At `0x63d0cf0e` **any nonzero 0410 word** skips both enable writes. For zero status, object +16c equal to ff hex gives 0100/0104 = 01d4/1. Other values give 01d5/0.

The verifier also checks all 32 ordered writes by `0x63d0c78e`, including four 0400 hex values at 3010–301c, three 03ff values at 3024–302c and six 0100 values at 3400–3414. These are firmware defaults. Hardware reset values remain open. The live experiments below identify the two coefficient banks.

In `stage1-map-0-win01` the harness sampled 0428 through 045c sequentially while AIF3 was busy, without writing the windows. The full sample, including the previously omitted zero, was

```text
0428  00000000 01f80489 0001001c 01f80489 0001001c 01f80489
0440  0001001c 01f60489 0001001c 01f60489 01c3048b 0201048d
0458  0001001c 01f50489
```

Under the inclusive convention, 0438/043c spans 504 groups × 1134 rows (X 1–504, Y 28–1161). The requested W0 transfer was 2016 × 1122, with zero sample differences and the same SHA-256 as the profile sweep below. The 12-row difference is between a configured span and a requested transfer length. This experiment does not measure the maximum available rows. A later controlled translation below identifies a window that moves W0. [Regression tests](../../tests/test_stage1_windows.py) reuse these words with synthetic shifts and sizes.

### TPG controls

| Offset | Fields established by firmware |
| --- | --- |
| 3300 | Bit 0 enable, bits 7:4 phase mask in the tested mode, bit 16 and bits 22:20 select pattern variants. |
| 3304 | Separate updates for 3:0, 16 and 24. |
| 3308/330c/3310/3328 | Paired 13-bit updates at 12:0 and 28:16. The spatial sweep below measures the periods of specific presets. |
| 3314/3318/331c | Paired 12-bit updates at 11:0 and 27:16. See measured upper-field mapping above. |
| 3320 / 3324 | BDE0 stores a full word at 3320. B940 inserts `200` hex into 3324 bits 11:0. |

The verifier prints the register images produced by `0x63d0c15e` from zeroed TPG memory for selectors 0–10, fd, fe and ff. Selector ff clears bit 0. Selector 3 sets the lower 3318 level to `0x050`. Selectors 0, 10 and fd produced the same initial image in this replay, as did 6 and fe. The object retains the selector, and later frame handling may differ. The replay describes the initial register image. The following measurements cover the first frame in a tagged variant of each profile.

## First-frame hardware sweep

[Ten tagged captures](../../research/device/zve10_ram_boot/stage1_tpg_profiles.csv) used the non-level settings produced by Sony selectors 0 through 9. The three high fields stayed at `123 / 456 / 789` hex. The low fields were deliberately set to `89a / bcd / ef0` to make the two banks distinguishable. This also replaces selector 3's usual low green value. Each test programmed a fresh profile, observed the eleven words from 3300 through 3328 while AIF3 was busy, then restored the registers before downloading the first slot. The sample is a sequence of reads, not an atomic snapshot.

All 110 sampled register words matched the tagged firmware images. Each raw frame matched the upper-field RGGB tile at every sample. All ten SHA-256 hashes were identical. This includes the controlled pair 2 and 8, where the only programmed difference was 3304 bit 16. The lower tags exceeded the upper tags in every channel. The later spatial sweep explains the constant images by clipping. These ten runs alone cannot resolve spatial transitions or later frames. No upstream trigger experiment is needed to reproduce this result.

| Selector | 3300 | Distinguishing writes in the zero-seed image, hex |
| --- | --- | --- |
| 0 | 000000f1 | 330c = 00040000 |
| 1 | 001000f1 | 330c and 3320 = 20 |
| 2, 8 | 002000f1 | 3308 and 330c = 00200010, 3310 = 00600060. Only selector 2 sets 3304 bit 16. |
| 3 | 003000f1 | 3308 = 02580096, 330c = 03200170, 3310 = 03200258, 3320 = 10 |
| 4 | 004000f1 | All geometry words zero |
| 5, 9 | 005000f1, 005100f1 | 3304 = 2, 3310 = 00800000, 3324 = 200. 3328 = 00400000 or 00000040 respectively. |
| 6 | 000100f1 | 3308 = 00010000 |
| 7 | 001100f1 | 3308 and 3320 = 20 |

The [frame checker](../../research/device/zve10_ram_boot/check_stage1_tpg.py) reads the capture folders and emits CSV. A USB transfer timeout in `stage1-map-5-03` left no complete frame. The successful retry `stage1-map-5-04` is used instead. The original per-run `rdcw0_nonzero` fallback could report zero for a missing text marker. The frame checker reads raw bytes directly. New profile runs count nonzero samples from those bytes.

```powershell
$d = "research/device/zve10_ram_boot"
$captures = Import-Csv "$d/stage1_tpg_profiles.csv"
$folders = $captures | ForEach-Object { ".local/out/$($_.run)" }
python "$d/check_stage1_tpg.py" @folders
uv run "$d/verify_stage1_camhead.py" .local/dumps/firmware/av-cam.bin --captures "$d/stage1_tpg_profiles.csv"
```

To capture one profile with a connected ZV-E10, use the existing Senser harness with `--mode stage1-tpg --tpg-profile 2 --out <new-directory>`. The raw data are in `tpg.raw`. The command changes the live camera state temporarily. The two offline commands above require no camera.

## Spatial profiles and W0 window selection

The [spatial model](../../research/device/zve10_ram_boot/stage1_patterns.py) reproduced all 4,523,904 bytes of each of [43 captures](../../research/device/zve10_ram_boot/stage1_patterns.csv). Ten replay Sony's zero-seed programming order with upper levels 123/456/789 hex and Sony's original low fields. Five vary programming order or levels, three translate a window, twelve change geometry and seven sweep gain inputs. Six more exercise 3418 bit 0 and need an initial phase. The offline verifier with `--check-runner` compiles the C writer against a recording function and compares the ordered writes to the Thumb routine for all ten profiles.

The earlier constant images resulted from setting each low field above its high field. In these presets, select the color by RGGB parity and compute `min(high, low + pattern)` before masking and gain. In profile 3, setting low values to 17, 81 and 145 raised the starting values of the ramps and green background. The peaks stayed capped. Profile 2 produced identical frames using Sony's write order and direct programming with the same levels. This controls for order in that pair.

The table uses decimal coordinates X = x + 4 and Y = y + 28 in the reference capture. It describes the measured presets only. The formulas do not predict arbitrary untested geometry settings.

| Profile | Pattern before adding low and clipping to high |
| --- | --- |
| 0 | High when the selected X bit is clear. R, G, B use masks 8, 16, 4 respectively. Otherwise zero. |
| 1, 7 | Zero throughout the measured frame. The stock low fields were all zero. |
| 2, 8 | Horizontal test is 16 ≤ X mod 100 < 48. Vertical test is 16 ≤ Y mod 97 < 48. With 3304 bit 16 set (2), both must pass. With it clear (8), either suffices. |
| 3 | Red ramps by 16 per X after 368, repeating every 804. Blue ramps by 16 per Y after 150, repeating every 601. Green has zero increment. |
| 4 | High only when X mod 4 is zero. |
| 5 | A 528-sample horizontal cycle centered at 2048. The white-level run resolves the endpoints and plateaus. See `pattern()` for the piecewise calculation. |
| 6 | As in 0, using Y masks 2, 4, 1. |
| 9 | 2048 + 4 × (Y + 64). With upper 4095 it saturated at Y = 448. |

**Geometry tests.** For profiles 1, 2, 3, 7 and 8 the measured coordinate calculations are

```python
dx = X % ((reg3310 >> 16) + 4) - (reg330c & 0x1fff)
dy = Y % ((reg3310 & 0x1fff) + 1) - (reg3308 & 0x1fff)
horizontal = 0 <= dx < (reg330c >> 16)
vertical = 0 <= dy < (reg3308 >> 16)
```

The alternate 2 and 3 captures changed the horizontal and vertical periods to 132 and 65, starts to 12 and 8, spans to 48 and 24. In 3 the red contribution was `dx * reg3320` inside the horizontal interval and the blue contribution was `dy * reg3320` inside the vertical interval, with zero contributions outside. Changing 3320 from 16 to 32 doubled the slope. In 1 and 7 the stock span is zero. Changing the period alone still gave zero. Adding a span of 48 produced the corresponding horizontal (1) or vertical (7) ramp across all colors. Changing the span in 0 from 4 to 8 or in 6 from 1 to 4 retained the original bytes.

**Window test.** In profile 2, moving the 0438/043c pair from Y = 28–1161 to 26–1159 shifted every observed transition down two rows. The first edges changed from 20, 85, 117 to 22, 87, 119. Moving 0430/0434 alone by the same amount produced the reference bytes. Both changed pairs were read during transfer, checked again at EOF and restored. The first 0438 attempt reverted before sampling and was excluded. In a third capture, moving the high fields of 0438/043c from 1–504 to 0–503 shifted W0 transitions right by four pixels, exactly as predicted. These measurements establish both origin fields and their units on this W0 path. The 12-row gap between the configured span and the requested transfer remains unresolved.

**Triangle profiles.** In 5 and 9 the axis selects the high and low fields respectively of 3310 (limit) and 3328 (offset). Add the offset to X or Y. With a nonzero limit, divide that position into quadrants of length limit + 4 horizontally or limit + 1 vertically. Even quadrants use the remainder, odd quadrants use max(0, limit − remainder), and quadrants 2 and 3 negate the result. A zero vertical limit gave an increasing ramp. The measured contribution is `((reg3324 + ramp) << 4) >> (reg3304 & 15)`. The two new geometries per axis used (limit, offset, center, shift) of (64, 32, 256, 1) and (96, 16, 256, 2). Both gave exact full frames. Only shifts 1 and 2 were exercised.

**Gain coverage.** The 15 constant tests include individual changes to 01c0 bits 3, 8, 9, 10 and 12. Each produced the same non-unity tile as gain0. Seven profile 1 runs with `--tpg-sweep 0` through `6` covered every 12-bit input on each of four RGGB positions at respective Q8 gains 129, 257, 255 and 511 in raster order. The horizontal ramp increments by one. Starting levels 0, 1, 2016, 2017, 4032 and 4033 expose both parities. Segment 6 adds leading zeroes for odd columns. The regression checks code coverage separately from the frame hashes. This does not exhaust the coefficient space.

## 3418 bit 0 and quarter-code dither

Two profile 0 captures at unity with the flag set, `stage1-probe-3418-07` and `-08`, had identical sampled TPG, window and processing registers. Every aligned group of four samples was either unchanged or reduced by four in all lanes. The two runs reduced 212,852 and 211,598 groups respectively, and differed at 1,059,736 samples. The directly observed call at 0x63c2dee8 supplies zero for this flag.

The quarter-gain profile 1 ramp isolates the offset. Each four-sample group g would span 96 + g through 96 + g + 0.75 before quantization. Subtracting 96 + g from each lane in 12-bit units and summing yields an integer D from −3 to 3. Its low bit b follows a 25-bit shift register. For the reference origin and transfer size, group g on row y uses index n = 521 × y + g. Thus 17 steps per row fall outside W0. Both quarter-gain frames matched the recurrence across every row with the following arithmetic.

```python
b[n] = b[n-3] ^ b[n-25]
index = 4*b[n-16] + 2*b[n-8] + b[n]
D = (0, 1, 2, 3, 0, -3, -2, -1)[index]
value = 128 + (((code - 128) * gain + 64*D) >> 8)
sample = min(4095, max(0, value)) << 2
```

The seed column stores b[0] through b[24] oldest bit first. The model runs the recurrence backward to obtain negative indices. The two quarter-gain captures resolve the seed directly from 100 samples each. Observed phases 28040423, 13305032 and 30373055 are separated by 607492 steps and twice that distance respectively. The checker uses this spacing to generate six candidate phases near the second quarter-gain capture. This is a calibration for these preview runs. An independent frame clock or reset value has yet to be established.

Without `--phases`, the checker uses only the first 100 samples of a flagged frame for calibration and predicts the remaining 2,261,852. With `--phases "$d/stage1_patterns.csv"` it uses the recorded seeds. Both tagged frames, both quarter ramps, a mixed-gain ramp and a separate high ramp starting at 2016 matched in full. The high ramp selected an existing phase and exercised saturation. The first mixed ramp attempt reverted to unity gain and is excluded. To reproduce the probes use `--tpg-profile 1 --tpg-probe 3418` with either `--tpg-quarter`, `--tpg-high` or neither.

## Live CamHead input with the pattern generator disabled

The [live model](../../research/device/zve10_ram_boot/stage1_live.py) uses an internal reference at the right edge. In normal preview geometry the last pair at columns 2002 and 2003 repeats six times at 2004–2015. The first pair undergoes 3000–302c processing. The six copies only undergo the later gain stage among the two tested banks. Equality of the copies is checked for every row used. At unity gain, use a copy directly as P. At gain 512, check for clipping and invert the known gain via `P = (copy + 512) // 2`. P is in W0 units and the reference samples are divisible by four. The physical width of the incoming bus remains unknown.

For the measured even window origins, the following arithmetic matched [40,392 edge pairs](../../research/device/zve10_ram_boot/stage1_pairs.csv) across 18 captures. The two green positions use different register orders in the two banks.

| Position | Subtract | Q10 scale | Ceiling | Q8 gain |
|---|---|---|---|---|
| R | 3000 | 3010 | 3024 | 3400 |
| Gr | 3004 | 3014 | 3028 | 3408 |
| Gb | 3008 | 3018 | 3028 | 3404 |
| B | 300c | 301c | 302c | 340c |

```python
scaled = ((P - subtract) * scale + 2048) >> 12
code = min(4 * ceiling + 3, max(0, scaled + reg3020))
bias = 64 * D if reg3418 & 1 else 128
value = 128 + (((code - 128) * gain + bias) >> 8)
W0 = min(4095, max(0, value)) << 2
```

The offset acts before multiplication. The shared pedestal acts after scaling and before clipping. The negative test kept values below the subtraction threshold, which still contributed to the final output after adding the pedestal. The double-gain test used scales 513, 985, 1201 and 1777 and confirmed the rounding stage before the later gain. A zero ceiling left code 3 in the tested scene. Independent RGB ceilings 17, 33 and 65 limited samples to 284, 540 and 1052 in W0 units at unity.

With all four scales zero, pedestal 300, ceiling words 17/33/65 and gains 129/255/257/511 in register order, the corrected area reproduced the RGGB tile 396/540/540/1588. Setting 01c0 to 7fbc preserved that tile. The dither-enabled variant matched with phase 30373055. The variant with only 3410/3414 zero still carried scene data at all four parities. Their roles elsewhere remain open.

**Window selection.** The default correction interval is [0,2004) in W0 columns. Translating 0458/045c left by one group changed it to [0,2000). Translating 0438/043c left instead gave [4,2008). These were measured with zero scales, using all 1122 rows. The first horizontal probes reverted and were excluded. The first 7fbc transfer had a USB read failure and was also excluded.

The vertical tests resolved both correction boundaries. Moving 0438/043c up four rows left rows 0–3 uncorrected. Moving 0458/045c up 16 rows left rows 1118–1121 uncorrected. In the latter case, the inclusive last row became 1145, which is W0 row 1117 after subtracting 28. The first trial reverted by EOF and is excluded. This accounts for the 12 rows of correction coverage beyond the requested transfer. It does not establish why the firmware requests a shorter transfer.

**Verification boundary.** Across 29 [live captures](../../research/device/zve10_ram_boot/stage1_live.csv), the model reproduced 29,812,338 samples whose values were independent of the scene, including two dither runs calibrated from their first 100 samples. These counts overlap with some edge comparisons. For other pixels the checker verifies membership in the set of attainable outputs. Membership alone cannot establish bit equality. The input before correction is inferred from repeated pixels at the edge. No independent trace covers the entire input raster, and no observed reset establishes the initial dither phase. The fault location is still open.

The function `live_frame(samples, regs, gains, seed, window)` takes 2016 × 1122 W0-aligned input samples in the observed reference units, twelve words from 3000–302c, six words from 3400–3414, an optional phase and a half-open correction rectangle (left, right, top, bottom). It returns little-endian W0 bytes. This interface assumes the tested input domain, rectangular coverage and even Bayer origins.

To replay the live checks offline, use the captured directories.

```powershell
$d = "research/device/zve10_ram_boot"
$live = Import-Csv "$d/stage1_live.csv" | ForEach-Object { ".local/out/$($_.run)" }
python "$d/stage1_live.py" @live
```

For a live measurement, `--mode stage1-tpg --live-gain <case>` uses the bounded single-frame harness with both TPG switches off. The checker requires 0100 = 1d4, zero TPG readbacks, processing registers as requested, completed transfer, gain restoration, three preview frames and DMA buffer release.

To replay the spatial, gain and variable-output checks offline, use the saved capture directories.

```powershell
$d = "research/device/zve10_ram_boot"
$frames = Import-Csv "$d/stage1_patterns.csv" | ForEach-Object { ".local/out/$($_.run)" }
python "$d/stage1_patterns.py" @frames
$gains = Import-Csv "$d/stage1_gain.csv" | ForEach-Object { ".local/out/$($_.run)" }
python "$d/stage1_gain.py" @gains
python "$d/check_stage1_probes.py" --compare-3418 .local/out/stage1-probe-3418-07 .local/out/stage1-probe-3418-08
uv run "$d/verify_stage1_camhead.py" .local/dumps/firmware/av-cam.bin --check-runner --captures "$d/stage1_tpg_profiles.csv"
```

# opengate v23: design

Date: 2026-12-17. Desk synthesis only: no USB, no camera, no QEMU started, no input modified.

Sources:
- `v23/inv/lines_static.md` (firmware: DFE row mask and its row-origin field);
- `v23/inv/a2_readout.md` (A2 1.5x consumption, timing budget, D1/D2);
- `v23/inv/clip_template.md` (per-site line measurements in physical sensor rows);
- CAMERA_V22_RESULTS.md, lines/VERIFY.md, v22/BUILD.md.

New desk analysis in this design (section 1.2), in `v23/design_work/`:

| file | sha256 |
|---|---|
| shift_fit.py | 950edc1d70004438d571bff5aa5f65c48ff5a59c6ee32d261702a9ff821f1c88 |
| shift_fit_out.txt | 8be98a611f116eb8ff4ccc884c13e30422b88e9d18bd022247feb8d8f7f21b38 |
| scan.py | f6078c466fca0610076a459c4a3584038e981e74712b38d3f97751244c0eb327 |
| scan_out.txt | 8fa0ab9e24f821d9e51edbf28b79b73e5595dd5e9119c0f3d13faf5bead9798e |
| pred.py | 7ec68451244c01fc6c9acc2a998d2a4cb3dd8b1853490851d9606bcd08aa9461 |
| pred_out.txt | a0923818513b708ccf9742accf11eb07fb7d23b316d50ba90c37b2ebe6ad6b7d |

Inputs: av-cam.bin sha256 `e1b0f84e8323005a34b43de6dd0083fca712d2c654f0d9716512e0a54631bbe7` (read only). The per-site
strong/weak/clean strings for A3, A3r and A3s come from the clip_template s6 classification. I re-ran it from that
investigation's saved `wave.npz` in the session scratchpad; the strings are copied verbatim into shift_fit.py.

Tags: [O] observed, [HW] camera-measured, [I] inferred, [H] hypothesis.

## 1. Root-cause status

### 1.1 Lines: established

1. [O] The 4K24 PD/defect row correction is a fixed 4096-bit-per-row mask. Three tables exist:
   - 0x63E19024 "single": 336 bits, rows ≡ 5 mod 6;
   - 0x63E1DAF8 and 0x63E1D270: the pair tables.

   They are copied verbatim to 0xFC0B3000/5000/6000 and 0xFC0BB000/D000/E000 in every run.
2. [O] The single table's occupancy is the line template: 35 of 70 sites, corr 0.922, null p99 0.40.
3. [HW] The lines are fixed physical sensor rows, with the same template index (±1 row) in A3, A3r, A3s, the A2 right
   half and the stills raw.
4. [O] The mask's placement field is the high half of 0xFC0A1D14 / 0xFC0A2D14. It equals start - 59 in every full-res
   mode, and 4K24 = 324 (+10). It is 0x01440101 in every run: stock, A3, A3r, A3s and A2. The mod moves the window but
   never moves the mask.

### 1.2 Lines: new in this design. The mis-registered-mask model fits all three clips site by site.

clip_template judged that A3r "contradicts H-L3": A3r has the same window and the same D14 as A3, but loses 15 of 35
sites. That contradiction goes away once the effective shift of the readout against the mask is allowed to depend on
the block triple. `shift_fit.py` tests it directly.

Definition: S = how many rows the mask index for a fixed physical row has moved compared with stock. A physical PD
site k is corrected iff the single table has a bit at stock-index(k) + S.

| mode | window Δstart | triple 0x002C (c) | best S | evidence |
|---|---|---|---|---|
| A3r | 74 | 2 | **78** (unique in 0..419) | Predicted corrected set = measured vanished set, **15/15 sites, 0 extra, 0 missing**. No other S matches. S ≡ 0 mod 6, so no misplaced bit lands 2 rows from a PD row. That predicts 0 strong sites; measured 0. |
| A3 | 74 | 0 | **82** (or 86) | S ≢ 0 mod 6, so 0 sites corrected (measured 35/35 lined). "Strong" = a misplaced single-table bit lands on the same-colour neighbour row (±2 rows) of an uncorrected PD row. **33/35 sites agree** at S = 82 (dr +2) or 86 (dr -2), against ≤ 29 for every other S. S = 74 gives 24/35. |
| A3s | 44 | 4 (stock) | **44** (or 40) | 0 corrected (measured 35/35 lined). Strong/weak **32/35 agree** at S = 44 (dr -2), against ≤ 27 for other S. |
| stock | 0 | 4 | 0 | the single table covers 35/35 line sites (clean) |

Reading:
- [I, high] The lines are PD rows the mask no longer covers, because the readout moved and the mask origin did not.
- [I, high] The strong/weak levels are explained as a second-order effect: a correction misapplied to the same-colour
  row next to an uncovered PD row interpolates from the defective row and deepens the dip.
- [I, medium-high] The triple shifts the effective first row: A3r reads 4 rows earlier than A3.
  - The simplest rule that fits is S = Δstart + 2·(4 − c), i.e. 2 rows per unit of 0x002C (A3s +0, A3r +4, A3 +8).
  - This rule picks S = 82 over 86 for A3.
  - It is independently consistent with clip_template section 5: A3r sits about 3.5-4 rows off A3/A3s in output
    position.
- Correction rule: **D14 hi = 324 − S**.
  - A3r: S is measured directly as 78, so the target is **246 = 0x00F60101**. Neither the A3r value nor the A3s value
    depends on the 2-rows-per-unit rule.
  - A3s: **280 = 0x01180101**.
  - A3: 242 (238 if S = 86).
  - A2 (c = 0, Δstart 312): 4, rule-dependent.
- Correction to lines_static: its P1 value for A3r (250) assumes S = 74. Under this fit that leaves a residual S = 4
  (≢ 0 mod 6), so all 35 sites stay lined, 9 of them strong. The predicted amplitude is about 1.8 against A3r's 1.32,
  which makes 250 **worse** than A3r. Its P1b values 252 and 248 are also off the fit. Use 246.

### 1.3 Lines: not established

- [H] **That writing D14 actually moves the mask.**
  - The D14 unit is inferred from cross-mode fits, not from a disassembled consumer.
  - The sign (origin is added) is inferred from "D14 = start − 59" across FF/APS-C/crop/S35.
  - The meaning of the low half 0x0101 is unknown; it is kept.
- Whether D14 is latched once per REC start or per frame, and whether live view uses the same list. (Only recorded
  clips are measured.)
- The extra +10 in stock 4K24 D14. It may be the stock form of the triple term (c = 4); unexplained numerically.
- The 2-rows-per-unit rule is fitted on three points, one of them ambiguous (A3 82/86). Only A3r's 78 is unique.
- The A2 left half shows no template although its D14 is equally stale (S ≈ 320, ≢ 0 mod 6 → it should be lined). The
  mask model does not explain this. It is probably tied to A2's anomalous left-path consumption (section 1.5); open.

### 1.4 A2: established

- [HW+O] The over-consumption is an exact 3:2 (1.4993 ± 0.0008). It is not a timing ratio, and the lead word is
  excluded (A1 and A2 agree).
- [O] Both halves get identical vertical programming (FE, DFE, post-FE). The left-stops / right-wraps asymmetry is
  run-time frame-end behaviour:
  - only DFE channel 1 has the transfer generator 0xFC0A1500..155C;
  - it is a symptom of the under-fed FE and needs no fix of its own.
- [O] Every post-FE "lines per strip" count is identical in stock and A2. The third-party lead has nothing to correct at
  3840x2160.
- [O] The sensor side of full height fits at 23.976p (70.6 % of the frame). Transfer lines of 760 words need a period
  ≤ 739 (≤ 727 at the 98.3 % cap), below every stock list (min 823 full-width, 800 overall).

### 1.5 A2: not established (one camera battery should settle it)

The 1.5x trigger is one of three confounded candidates:
- **FE V step > 6144 in the 4K-class FE** (6888 has never run in that class in stock);
- **transfer pace** (707 clk / 760-word line = 1.075 words/clk, against a stock maximum of 0.923);
- **row count / the combination.**

D1 (pace only) and D2 (step only), both on the A3s base, separate them with non-overlapping predictions (section 2).

The user question "why fix lines at 88 % if A2 is the goal" has this answer:
- The lines fix is needed for any moved window, A2 included (A2 target D14 ≈ 4).
- The A2 trigger test fits in the same battery, so v23 runs both.
- The full-height verdict depends only on D1/D2:
  - D1 shows 2/3: full height at 24p is not reachable with 760-word lines; the ceiling stays A3r (+148 rows, 89 %).
  - D1 clean and D2 shows 1.5x: full height is feasible in principle via a split vertical reduction (FE ≤ 6072, then
    RC squeeze, then grown post-FE buffers; a large, QEMU-first job).
  - Both clean: the combination or row count is the trigger (next: A2 with a capped FE step).

## 2. v23 menu

SMNU Mode (6 options): **Off | A3r | A3rL | D1 | D2 | Probe**.
- A3 and A3s leave the menu. Their code and units stay: A3s units are the base of D1/D2, and Probe still classifies
  them.
- All new modes are `ntsc_only()`, RC fit Auto as in v22.

Unit format (PA = VA − 0x60000000, as in `og_avcam_sites.h`). Log counts are predicted with the v22 rule: units =
distinct stores, bytes = bytes that differ from stock.

### 2.1 A3r (unchanged, stable fallback and in-session control)

- v22 bytes exactly: window 299/1780, triple 0x19/2/0x13, period 823/635, FE step 6072.
- Log `units=204 bytes=254 tbb=14->33` (camera maps=59).
- SIFT vs the session stock clip: sx 1.0210, sy 0.9575.
- Lines: Cb row HF ≈ 1.32 (v22 C0124), 20 weak sites.

### 2.2 A3rL: LINES candidate (A3r + mask origin), single variable vs A3r

| PA (unit) | block | width | stock | target | meaning |
|---|---|---|---|---|---|
| `0x03E16AEC` | dfe_img0 (list 0x63E16A38, entry {0xFC0A1D14, ·}; file 0x850AEC) | 4 | `0x01440101` | **`0x00F60101`** | ch0 mask origin 324 → 246 |
| `0x03E17B68` | dfe_img1 (list 0x63E17AB4, entry {0xFC0A2D14, ·}; file 0x851B68) | 4 | `0x01440101` | **`0x00F60101`** | ch1 mask origin 324 → 246 |

- Stock bytes checked in av-cam.bin: both words = 0x01440101, preceded by 0xFC0A1D14 / 0xFC0A2D14.
- These lists are shared by the 4K24 and 4K25 descriptors. That is acceptable because the mode is NTSC-only and is
  restored on Off; tag the units sys = 1.
- Both PAs fall in pages already mapped for dfe_img0/1.
- Everything else is A3r.
- Predicted log: **`units=206 bytes=258 tbb=14->33`** (A3r + 2 units, + 2 bytes each: 0x44→0xF6, 0x01→0x00); maps as
  A3r.
- Predicted SIFT: **identical to A3r** (sx 1.0210, sy 0.9575). D14 is not a geometry word. Any geometry change is a
  FAIL.

Predicted outcomes (Cb row HF, `rowhf.py`, mean of t = 2/5/8). Per-site analysis follows clip_template s1-s6 against
the session stock clip.

| result | meaning |
|---|---|
| ≤ 0.10 (stock 0.034) and no template site | **PASS.** The model is confirmed; the origin rule becomes part of every moved-window mode. |
| ≈ 1.32 with the same 20 sites as A3r | D14 is not consumed (or is overwritten later): the mask did not move. Next: P2 (repoint descriptor slots +0x94..+0xB0 to mod-owned rotated copies) after a QEMU readback check. |
| ≈ 1.25, 18 weak sites (a set different from A3r's) | D14 consumed but with the opposite sign (S = 156). Next: 402 = 0x01920101. |
| ≈ 1.8, 35 sites with about 9 strong | D14 consumed, but the effective S is about 74, not 78 (the lines_static model). Next: 250. |
| anything else partial | Solve for the actual S from the site pattern (`shift_fit.py`: any S ≡ 0 mod 6 has a unique vanished set; otherwise the strong/weak pattern pins S to ±2). Then set D14 = 324 − S. |

A3rL is self-calibrating: one clip either clears the lines or gives the correction.

### 2.3 D1: A2 DIAGNOSTIC, pace (A3s + A2 transfer pace), single variable vs A3s

| PA (unit) | block | stock | A3s target | **D1 target** |
|---|---|---|---|---|
| `0x03E19CE4` | dfe_trs_ntsc | `0x03430D6C` | `0x03430DC4` | **`0x02C20DC4`** (period 707, lines 3525) |
| `0x03E19CEC` | dfe_trs_ntsc | `0x0000027B` | stock | **`0x000001FA`** (lead 506) |
| `0x03E21204` | timing_rom_ntsc | `0x00000344` | stock | **`0x000002C3`** (H2 707) |
| `0x04200D88` | timing_rt_ntsc (boot-built) | `0x00000344` | stock | **`0x000002C3`** |
| `0x04201B6C` (u8) | timing_derived_ntsc | `0x26` | stock | **`0x20`** |

- Everything else is A3s: window 329/1750, stock triple, FE step 5969, V2 0x6E2, RC 0x33.
- No D14 change, so D1 stays lined (S = 44). That is intended: it keeps D1 single-variable.
- Predicted log: **`units=203 bytes=230 tbb=14->33`**. maps = A3s, or +1 if the 0x04201000 page is not already in the
  A3s map; QEMU settles this.

| outcome | content end (output row) | SIFT sy vs stock (top band) | meaning |
|---|---|---|---|
| = A3s | none (full frame) | 0.974 (sx 1.039) | the pace is not the trigger |
| 2/3 (A2-like: stale left, wrap right) | **≈ 1447** | ≈ 0.649 | **the pace is the trigger.** Full height at 24p is not reachable with 760-word lines; D1b (period 760) is next |
| freeze | | | the pace is a freeze trigger (and probably A3p's cause too) |

### 2.4 D2: A2 DIAGNOSTIC, FE step (A3s + A2 FE V step), single variable vs A3s

| PA (unit) | block | stock | A3s target | **D2 target** |
|---|---|---|---|---|
| `0x03E0D9A4` | fe_rec_0a (left FE0) | `0x16BA1889` | `0x17511889` | **`0x1AE81889`** (V 6888 / H 6281) |
| `0x03E12DA4` | fe_rec_19 (right FE1) | `0x16BA1889` | `0x17511889` | **`0x1AE81889`** |

- Everything else is A3s: FE input 3480, period/lead 836/635.
- Both targets already exist as A2 units in v22.
- Predicted log: **`units=199 bytes=221 tbb=14->33`**, the same counts as A3s. This is expected and not an error: the
  same stores carry different bytes. Verify by QEMU readback, not by the counts.

| outcome | content end (output row) | SIFT sy vs stock | meaning |
|---|---|---|---|
| step obeyed | **≈ 1881** (FE under-fed by design; dark/stale band below) | ≈ 0.844 (sx 1.039) | the step is not the trigger |
| step > 6144 triggers 1.5x | **≈ 1254** | ≈ 0.563 | **the step is the trigger.** Full height needs a split reduction (FE ≤ 6072, RC squeeze) |

Combined reading: D1 = A3s and D2 = 1881 → neither alone; the row count or the combination is the trigger.

### 2.5 Build notes for the build phase

- `og_unit_t.modes` and `og_seg_t.modes` are u8, with only bit 6 free (bit 7 = RCFIT). Widen both to `uint16_t`:
  - A3rL = bit 8, D1 = bit 9, D2 = bit 10;
  - keep bits 0-5 and bit 7 as they are;
  - update the hosttest and Probe classification.
  - Do not reuse the A2/B/A3p bits.
- Generator (`opengate_7m3_plan.py`):
  - A3rL = A3r unit set + the 2 D14 units (target computed as `(324 − S) << 16 | 0x0101` with S = 78, written as an
    explicit A3r-geometry constant, not derived from the 2-rows-per-unit rule);
  - D1 = `lead_fix(rule_targets(rows=88, {"ntsc": 707}, triple="rule"), {"ntsc": 707})`;
  - D2 = A3s + an explicit FE-step override 6888 (bypass the A3s "step 5969" fail-closed check for D2 only).
- `menu_mode()`: 0 Off, 1 A3r, 2 A3rL, 3 D1, 4 D2, 5 Probe. Out of range = Off.
- Snapshot the v22 sources to `v23/v22_source_snapshot/` before any edit. Record every new sha256 (pack, MLV2.TAR,
  libJit.so, card `~/a7m3-media/sd31-v23.img`).

### 2.6 QEMU gate (before the card is written; one instance, runs `~/a7m3-runs/p31_*`)

- A3rL:
  - `0xFC0A1D14` = `0xFC0A2D14` = **0x00F60101** after REC start (writer 0x637AE312);
  - FC0B3000/B000/5000/D000/6000/E000 unchanged;
  - `setdiff.py` against `p30_A3r-20261216T194329Z-mem` shows **only** D14/2D14.
- D1:
  - `0xFC0A1520` = 706/3524 and `0xFC0A1524` = 506;
  - the FE/RC as A3s;
  - setdiff against `p30_A3s-20261216T200540Z-mem` shows only the transfer/timing words.
- D2:
  - `0xF3011210` = `0xF3111210` = 6888/6281;
  - transfer as A3s;
  - setdiff shows only those.
- All modes:
  - the apply log matches section 2;
  - restore shows `restored=N stock=0 skipped=0 err=0`;
  - read `0xF3021548` (0x4000 or 0x6666) in D1 and D2, and record which mode reproduces A2's 0x6666;
  - optionally probe `0x6379A60E` r1/lr.
- Any extra difference stops the build.

## 3. Camera test plan

One battery load, NTSC 4K 23.976p, RC fit Auto. Use the v22 scene (same tripod position as C0123) plus a flat grey
card filling the frame.

Procedure per mode: select the mode **while OFF**, toggle ON, record 10 s of the scene, then 5 s of the grey card.
Toggle OFF, then check that the restore log line is clean before the next mode (the v22 lesson: selection alone writes
nothing).

Order (lowest risk first; stop at the first freeze or unexpected log):
1. **Off**: stock clip (anchor for SIFT and the rowhf baseline in this session).
2. **A3r**: control. It must reproduce v22: Cb row HF 1.32 ± 0.15, sx/sy 1.0210/0.9575.
3. **A3rL**: the lines candidate. Its only difference from step 2 is two DFE list words.
4. **D2**: FE step only. Timing is unchanged, and 6888 has run on hardware (A1, A2).
5. **D1**: pace last, because a transfer-timing change is the class that froze A3p. 707/506 ran on hardware as A2
   (with more lines), so the risk is low but nonzero.
6. If D1 shows 2/3 and the camera is healthy, stop. D1b is a v24 mode.

Why one load is acceptable:
- v22 already ran two modes in one load with clean restores.
- Every value in A3r, D1 and D2 has run on hardware before (A3r, A2/A1).
- A3rL changes only a data word in a DFE list that the firmware rewrites at every start.
- The mod is RAM-only, so a freeze is recovered by a battery pull, as with A3p. The order puts the only new timing
  combination last, so a freeze costs nothing that was not already recorded.

Pass/fail metrics:

| mode | metric | PASS | FAIL / branch |
|---|---|---|---|
| A3r | `medida-v22/rowhf.py` Cb row HF; SIFT vs Off | 1.32 ± 0.15; sx 1.021 / sy 0.9575 ± 0.002 | otherwise the session is not comparable; stop |
| A3rL | Cb row HF (whole and middle 40 %), per-site template (clip_template s1-s6); SIFT | ≤ 0.10, no template site; SIFT = A3r | see the 2.2 outcome table; compute S with `shift_fit.py` |
| D2 | content end row (per-row temporal std, left and right separately, `artefact_model.md` 2.2); SIFT sy in the top band | end ≈ 1881 ± 30, sy ≈ 0.844 | ≈ 1254 / sy ≈ 0.563 means the step is the trigger |
| D1 | same | no band, sy ≈ 0.974 (= A3s) | ≈ 1447 / sy ≈ 0.649 means the pace is the trigger |

Also record:
- the Cb mean (the A2 cast was −7 on the right half);
- the apply/restore lines of every mode (read over USB after the battery session, in a separate step allowed by the
  owner; this design does not use USB).

## 4. Risks

1. **D14 has no proven consumer.** If D14 is ignored, A3rL equals A3r: no harm, just no fix. Mitigation: the QEMU
   readback gate; P2 (rotated mask copies through the descriptor slots) is ready as the v24 fallback.
2. **D14 latched only at boot or descriptor load, or overwritten after REC start.** QEMU checks the value after REC
   start. A write that applies at the next start only would show up as "A3rL = A3r" on the first clip; record two
   clips.
3. **The low half 0x0101 or the +10 offset hide another term.** In that case A3rL is partial. The site pattern then
   gives the residual S (A3rL is self-calibrating), at the cost of one more battery.
4. **Shared list with 4K25.** It is only active while an NTSC-only mode is applied; restore returns it to stock.
5. **D1 freezes live view or REC** (new combination 707 with 3525 lines). It runs last; recovery is a battery pull.
6. **D2 counts equal A3s counts.** A mis-built D2 (A3s targets) would pass the log check. Rely on the QEMU readback of
   0xF3011210/0xF3111210.
7. **The mode-field widening touches every unit and segment.** Run the hosttest round trip (apply/restore per mode) and
   check that Probe's classification of all v22 modes is unchanged in QEMU before the card.
8. **Inputs at risk outside the project.** C0110/C0111/C0114/C0115 and IMG07315.ARW sit in the iCloud trash. The A2
   and template analyses depend on them; the owner should restore them before the trash is emptied. (Not moved by this
   design.)
9. **The A2 left-half absence of lines is unexplained** by the mask model. It does not affect v23's tests, but any
   future A2 lines fix (D14 ≈ 4, and the 4143 lines exceed the 4096-row mask at the bottom) is unverified.

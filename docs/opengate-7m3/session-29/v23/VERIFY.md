# opengate v23: adversarial verification of DESIGN.md and the three inv/ reports

Date: 2026-12-17. Desk work only. There was no USB, no camera, no sudo, no `/dev/mem` and no QEMU started. Existing
QEMU traces were only read with `rg`. No input was modified: av-cam.bin, packs, cards, results docs and lab sources
are untouched.

New files are in `v23/verify_work/` (all read-only analyses):

| file | sha256 |
|---|---|
| words.py | 3e34ebd1f9a0b7c180b315ed6f7aea08f846ad05882d6d1b69b229137dd76459 |
| words_out.txt | c581e387df33a3b12a3d665cea1707b33734ee3268250028a8c2e7231164a2eb |
| shiftcheck.py | 0a8e68283591a8ceec4cce4343bc41f322acaf94ea3e3d72bc1190961590d76d |
| shiftcheck_out.txt | 2e8f6f3aab2abc2e404ea078459e63b0abcd4e8ec4a144fa1e75c68f24faacea |
| d14desc.py | 8da4a47c810e55712c8f38263cf0dd936f814cfbc959d6ddadd91c8568193f77 |
| d14desc_out.txt | 524aa228f609a814c2d71b85dd4ffb65e170d3615ea7e6a34f2724bca9a53920 |

Inputs:
- av-cam.bin sha256 `e1b0f84e8323005a34b43de6dd0083fca712d2c654f0d9716512e0a54631bbe7`. This matches DESIGN.md.
- `design_work/*` hashes all match the table in DESIGN.md. `shift_fit.py` was re-run and its output is
  byte-identical to `shift_fit_out.txt`.

## 0. Verdicts

| mode | verdict | short reason |
|---|---|---|
| Off | GO | |
| A3r | GO | Unchanged v22 units, re-confirmed in the QEMU trace. |
| A3rL | **GO** | Both target words and their stock bytes are confirmed. The S = 78 fit reproduces and is unique. The list is used only by the 4K24/4K25 descriptors. A neighbour word in the same list is already patched by v22 and does reach the register. Gate wording needs a noise allowance (G1). |
| D1 | **FIX** | The words are correct. The QEMU gate as written would stop on firmware-derived period registers that must change (G2). The maps prediction can be fixed to A3s + 1. Two plan items need wording fixes (C1, C3). |
| D2 | **FIX** | The words are correct. The QEMU gate as written would stop on firmware-derived FE-step registers that must change (G3). |
| Probe | GO | Needs the classification update for the new bits (B1). |

There are no DROP verdicts. No safety problem was found that blocks a mode. The FIX items concern the gate and
the build, not target values.

## 1. Target words re-derived from av-cam.bin (`words_out.txt`)

| PA | VA / file | bytes in av-cam.bin | preceding register | design stock | design target | check |
|---|---|---|---|---|---|---|
| 0x03E16AEC | 0x63E16AEC / 0x850AEC | 0x01440101 | 0xFC0A1D14 at 0x63E16AE8 | 0x01440101 | 0x00F60101 = (324-78)<<16 \| 0x0101 | OK |
| 0x03E17B68 | 0x63E17B68 / 0x851B68 | 0x01440101 | 0xFC0A2D14 at 0x63E17B64 | 0x01440101 | 0x00F60101 | OK |
| 0x03E19CE4 | 0x63E19CE4 / 0x853CE4 | 0x03430D6C (period 836, lines 3437) | 0xFC0A1520 | 0x03430D6C | D1 0x02C20DC4 = 706/3524 (707 / 3525) | OK |
| 0x03E19CEC | 0x853CEC | 0x0000027B (635) | 0xFC0A1524 | 0x0000027B | D1 0x000001FA (506 = 707-201) | OK |
| 0x03E21204 | 0x85B204 | 0x00000344 (836) | (timing row 28, H2) | 0x344 | D1 0x2C3 (707) | OK |
| 0x04200D88 | boot-built RAM (0 in file) | n/a | | 0x344 (boot-built, header fnv) | 0x2C3 | OK, same as the v22 A2 unit |
| 0x04201B6C | boot-built RAM | n/a | | 0x26 = round(24·836/525) = 38 | 0x20 = round(24·707/525) = 32 | OK |
| 0x03E0D9A4 | 0x8479A4 (FE rec 10 + 0x20C) | 0x16BA1889 (V 5818 / H 6281) | | 0x16BA1889 | D2 0x1AE81889 (V 6888) | OK |
| 0x03E12DA4 | 0x84CDA4 (FE rec 26 + 0x20C; rec 26 = rec 10 + 16·0x540) | 0x16BA1889 | | 0x16BA1889 | D2 0x1AE81889 | OK |

Further checks:
- **Every D1/D2 target except one already exists as an A2 unit** in v22 `og_avcam_sites.h`. Those are 0x1AE81889
  at both FE PAs, 0x1FA, 0x2C3 at both H2 PAs, and 0x20. The exception is 0x02C20DC4: A2 has 0x02C20FDC, and the
  design correctly calls this word new.
- **Log counts reproduced.**
  - A3rL is +2 units and +4 bytes: LE `01 01 44 01` becomes `01 01 F6 00`, which is 2 bytes per word. That gives
    206 units / 258 bytes.
  - D1 is +4 units. Bytes: 19CE4 adds 2 (3 bytes differ against A3s's 1), 19CEC adds 2, 21204 adds 2, 04200D88
    adds 2 and 04201B6C adds 1, so +9. That gives 203 / 230.
  - D2 bytes: the A3s and D2 words both differ from stock in 2 bytes, so D2 = 199 / 221. Identical counts are
    expected.
- **Pages and segments.**
  - 0x03E16AEC lies inside the existing segment `dfe_img0` (0x03E16A38, 560 B) and 0x03E17B68 inside `dfe_img1`
    (0x03E17AB4, 560 B). Both are already in A3r's maps, so A3rL maps = A3r.
  - D1's 0x04201B6C sits in segment `timing_derived_ntsc`, whose v22 modes are 0x0D (A2 | B | A3p, not A3s). No
    other A3s segment shares page 0x04201000. **D1 maps = A3s + 1**: camera 58 against 57, QEMU 59 against 58.
    This replaces the design's "A3s, or +1".
- **Who uses the D14 lists** (`d14desc_out.txt`). Only descriptor slots 0x646EEEEC/0x646EEEF0 (4K24, descriptor 2)
  and 0x646EF504/0x646EF508 (4K25, descriptor 9) point to 0x63E16A38/0x63E17AB4. Stills descriptors (6/8/22 FF,
  1/13/20 APS-C) use their own lists (D14 0 / 546). **Patching the list cannot change stills.**
- **Other D14 values in the firmware** are 106 (descriptors 14/19, D20 1153) and 462 (11/15, D20 1119). Those are
  the reduced-line HD class, not full-res modes. The design's law "D14 = start − 59 in every full-res mode" is not
  contradicted. Its qualifier "full-res" is needed.

## 2. MMIO claims against the raw traces (`rg` over `trace.jsonl`, writes only)

| claim | stock 182026Z | A3 p30 | A3r p30 (and A3rB) | A3s p30 (and A3sB) | A2 183556Z | verdict |
|---|---|---|---|---|---|---|
| 0xFC0A1D14 = 0xFC0A2D14 = 0x01440101, writer 0x637AE312 | yes (12 writes) | yes | yes | yes | yes | CONFIRMED |
| neighbour 0xFC0A1D20 (same list, same writer) follows geometry | 0x0D71 | 0x0E05 | 0x0E05 | 0x0DC9 | 0x0FE1 | CONFIRMED |
| 0xFC0A1520 / 1524 | 0x03430D6C / 0x27B | 0x03360E00 / 0x27B | same as A3 | 0x03430DC4 / 0x27B | 0x02C20FDC / 0x1FA | CONFIRMED |
| 0xF3011210 = 0xF3111210 (REC value) | 0x16BA1889 | 0x17B81889 | 0x17B81889 | 0x17511889 | 0x1AE81889 | CONFIRMED |
| 0xF3021548 REC value | 0x40000001 | 0x40000001 | 0x40000001 | 0x40000001 | **0x66660001** | CONFIRMED |
| triple 0xFC0883B4/841C/8424 | 0x17/4/0x11 | 0x1B/0/0x15 | 0x19/2/0x13 | 0x17/4/0x11 | 0x1B/0/0x15 | CONFIRMED (c = 4/0/2/4/0) |
| mask banks 0xFC0B3000 / 0xFC0BB000 first word 0x20020800 (bits 11, 17, 29 = table 0x63E19024) | 1 write (boot) | same | same | same | same | CONFIRMED; written once at boot, so the mask is static and D14 is the per-start variable |
| 0xFC0A1120 includes 0x020C1657 (524/5719) | yes | yes | yes | yes | yes | CONFIRMED (other boot/LV values are also present) |
| no 0xFC0A25xx write | none in the whole trace | | | | none | CONFIRMED |

**The most important result for A3rL:**
- 0xFC0A1D20 sits in the same static list as D14, is written by the same writer at every start, and v22 already
  patches it in RAM (unit 0x03E16AF4).
- Its new value reaches the register in every mode.
- So a RAM patch of 0x03E16AEC will reach 0xFC0A1D14. Whether the hardware *uses* it as the mask origin remains the
  open question that the camera answers.

## 3. Line model (DESIGN 1.2) re-checked (`shiftcheck_out.txt`)

- **Class strings.** The strings in shift_fit.py reproduce every number in clip_template.md:
  - A3 23 S / 12 w; A3r 0 S / 20 w; A3s 22 S / 13 w;
  - the A3r vanished and present lists;
  - the cross-tabs A3 to A3r (S to w 16, S to clean 7, w to w 4, w to clean 8) and A3 to A3s (14/9/8/4);
  - k = 0 and k = 3 swaps.
- **Stock alignment.** At S = 0 the single table covers 35/35 line sites and 0 of the 35 clean sites.
- **A3r S = 78 is unique and exact.**
  - The next-best S ≡ 0 mod 6 differ by a symmetric difference of 7 sites (S = 246, 330).
  - The pair tables also match exactly at 77-79.
  - This is strong evidence. The probability of an exact 15-of-35 subset match by chance across 70 lattice shifts
    is negligible.
- **Direction of the shift and sign of D14 (stronger than the design states).**
  - A3s fits at +44/+40 and not at −44 (376), so the mask index for a fixed row grows when the start moves up.
  - The same unshifted table family serves FF stills (D14 0), APS-C (546), 4K30 (606), S35 (924) and 4K24 (324).
    A fixed physical mask is therefore only consistent with index = row-in-window + D14 (additive).
  - So **246 is the right sign**. The 402 branch is still worth keeping in the outcome table, but it is unlikely.
- **The triple rule S = Δstart + 2·(4 − c)** gives A3 82, A3r 78 and A3s 44, which equals the best fits. There is
  independent corroboration in clip_template section 5:
  - A3s sits centred (1080.0, 0 extra rows);
  - A3r is 2.1 px (about 3.5 rows) off centre (rule: 4);
  - A3 is 5.2 px (about 8.6 rows) off centre, but cross-session (rule: 8).
  - Sign: the stock-centre scene point appears lower, so these modes start reading *higher* than nominal.
- **Wording error (nit).** "A3r reads 4 rows earlier than A3" has the direction reversed. Under the rule, A3 reads
  8 rows above its nominal start and A3r 4 rows above, so A3r's first row is 4 rows *below* A3's. The numbers and
  the target 246 are unaffected.
- **Failure branches reproduced.**

  | case | covered | uncovered | strong |
  |---|---|---|---|
  | residual 0 | 35 | 0 | |
  | sign flip, S = 156 | 17 | 18 | 0 |
  | residual ±4 (lines_static P1 = 250, or a true S of 74/82) | 0 | 35 | 9 |

  The amplitude estimate for ±4, scaled from the A3 depths (9 × 13.7² + 26 × 9², against A3), is 2.17 × 0.85 ≈ 1.84.
  This matches the design's "about 1.8".
- **Not established (agreed with DESIGN 1.3).**
  - There is no disassembled consumer of D14.
  - The A2 left half has no template although its D14 is stale. That is real counter-evidence that the model is
    incomplete for A2.
  - It does not undercut A3rL, because A3 and A3r are lined over the full width under the same D14.

## 4. A2 / timing arithmetic re-checked

- 1.775 / (6888/5818) = 1.4993. OK.
- The frame is 525 × 5720 = 3,003,000 clk = 23.976 Hz at 72 MHz. OK.
- Line limits: 739.5 at 100 % and 726.9 at 98.3 % for 4061 lines; 3884 lines at 760 and 98.3 %. OK.
- D1 occupancy is 707 × 3525 = 2,492,175 = 83.0 %. The transfer stays slower than the sensor line (525), so it
  never overtakes the sensor's DRAM writes. The sensor H/V is unchanged. Inside the envelope already run by A2.
- D2 FE fill: 3480 × 4096 / 6888 = 2069.4 FE rows, which is output row 1881.3. Under 1.5x it is 1379.6, which is
  output row 1254.2.
  - sy vs stock = 0.9741 × 5969/6888 = 0.844, or ÷1.5 = 0.563.
  - D1 under 2/3: 2388 × 2/3 = 1592, which is output row 1447, with sy 0.649. All OK.
- **Remark, not a fix.** a2_readout itself found that only the left channel owns the transfer generator. A pure pace
  trigger therefore has to explain why the right half, which has no generator, also consumes at 1.5x. That makes the
  pace the less likely trigger a priori. D1 is still a valid single-variable test.

## 5. Corrections

### G1 (A3rL gate, small)

"setdiff against p30_A3r shows only D14/2D14" will trip on capture-phase noise. lines_static found 136 PAs that
disagree between the replicates A3r and A3rB.

Correction: flag only PAs that differ from **both** `p30_A3r-20261216T194329Z-mem` and
`p30_A3rB-20261216T205241Z-mem`, or that are outside the replicate-noise set of `lines_static_work/classify.py`.
Expected: 0xFC0A1D14 = 0xFC0A2D14 = 0x00F60101 (writer 0x637AE312) and nothing else, with 0xFC0A1D20 = 0x0E050000
unchanged.

### G2 (D1 gate)

These registers are derived by the firmware from the period. They are not mod units, and they **must** change in D1:

| register | stock / A3s | A3r | A2 | expected D1 |
|---|---|---|---|---|
| 0xF3021A14 hi | 0x1C | 0x1D | 0x21 | 0x21 (or near it) |
| sgc1 0xF3120360 / 0xF3121360 hi (setdiff skips sgc1; check it explicitly) | 0x8B5 (2229) | 0x892 | 0x75D (1885) | 0x75D |
| 0xF3215AD0 hi | 0x8A | 0x89 | 0x8C | 0x8C-ish (may also depend on lines) |
| 0xF3021548 hi | 0x4000 | 0x4000 | 0x6666 | either (this is the measurement) |

Correction: the allowed D1 diff set versus A3s/A3sB is:
- 0xFC0A1520 = 0x02C20DC4 and 0xFC0A1524 = 0x1FA (the mod's own words);
- plus the four rows above.

Any *other* difference that persists across both A3s replicates stops the build. Also record the D1 values of the
period class to compare with A2.

### G3 (D2 gate)

These FE-step-derived campig registers change with the step:

| register | stock | A3s/A3r | A2 |
|---|---|---|---|
| 0xF3003518 / 0xF3103518 (REC lo) | 0x17 | 0x18 | 0x1C |
| 0xF300352C / 0xF310352C | 0x16 | 0x15 | 0x12 |
| 0xF3003514 / 0xF3103514 | | 0x3B/0x3A pattern | 0x3A |

lines_static also lists the campig curve table 0xF30153xx as geometry/step-dependent.

Correction: the allowed D2 diff set versus A3s/A3sB is:
- 0xF3011210 = 0xF3111210 = 0x1AE81889;
- the campig step words above (expected to equal the A2 values);
- 0xF30153xx;
- 0xF3021548.

The transfer words must stay A3s (0x03430DC4 / 0x27B). Anything else stops the build.

### B1 (build notes, applies to every new mode)

Widening `og_unit_t.modes` / `og_seg_t.modes` to u16 is not enough on its own. Every path that carries a mode bit
is u8 or masked with 0x7F today:
- `mode_bit()` and `run_bit()` return `uint8_t`;
- `unit_on()`, `seg_on()` and `seg_state()` take `uint8_t bit` and mask with `& 0x7fu`;
- `OG_BIT_RCFIT` = 0x80 is OR-ed into the same byte;
- the Probe verdict loops use the same bit.

If any one of these stays 8-bit, bits 8-10 truncate to 0. The new mode would then apply nothing, or classify wrongly.

Correction:
- carry the run mask as `uint16_t` everywhere;
- replace `& 0x7fu` with `& (uint16_t)~OG_BIT_RCFIT` (keep RCFIT at 0x80; the new bits are 0x100/0x200/0x400);
- extend the `OG_MODE_*` enum and `OG_N_MODES`, `mode_bit()`, `ntsc_only()` (A3rL, D1, D2), `menu_mode()`
  ({Off, A3r, A3rL, D1, D2, Probe}) and the lb_mode names;
- the generator must OR the new bits into the segment `modes` of every segment that holds one of their units. That
  covers all A3r segments for A3rL, all A3s segments for D1/D2, and `timing_derived_ntsc` for D1.
- The hosttest must assert, per mode, the unit count and byte count from section 1, plus restore to fnv-stock.

### C1 (camera plan, procedure)

"Check that the restore log line is clean before the next mode" cannot be done in the field, because the log is
read over USB afterwards.

Correction: rely on the mod's own fail-closed apply. It refuses when any segment of another mode is not stock, so
a dirty restore shows as a mode that does nothing. Read the apply/restore lines over USB after the battery session,
as the design already says.

Add a first step: confirm on the camera that the Mode menu lists `A3rL`, `D1` and `D2`. This proves v23 is the
build in RAM (the v22 lesson: a stale v21 stayed resident). Remind the owner that menu index 3, which was A3s in
v22, is now D1.

### C2 (camera plan, A3rL)

DESIGN risk 2 says "record two clips", but the procedure records one. Make it explicit: for A3rL, stop REC and
start REC again (two clips). A value latched at the next start only then shows up.

### C3 (camera plan, D1/D2)

The content-end measurement uses per-row temporal std. On a static tripod scene, live rows and frozen rows differ
only by sensor noise, and a wrapped right half is a static copy.

Correction: include 3-4 s of motion that spans the full frame height (for example a hand or a card moved vertically
through the frame) in each D1 and D2 clip. Keep the tripod scene for SIFT.

## 6. Safety review

- **Gating.**
  - All new modes are NTSC-only and refused in PAL (`st=refused_ntsc_only`).
  - The D14 lists serve only 4K24/4K25, and 4K25 is a PAL mode.
  - The D1 transfer list (0x63E19CC8) is referenced only by the 4K24 descriptor (0x646EEF1C).
  - Timing row 28 and the derived byte are the same NTSC 4K rows that A2 wrote on hardware.
  - No risk to stills.
- **Small residue after Off.**
  - Stills descriptors have no ch0 (+0x18) list, so 0xFC0A1D14 keeps its last 4K value until the next 4K start.
    Stock already leaves 0x0144 there, so stills evidently ignore it.
  - With A3rL it would be 0x00F6 until the next 4K start. The risk is low. The QEMU OFF-in-stills restore check
    covers the list word.
- **Out-of-envelope timing.**
  - A3rL changes no timing.
  - D2 timing is A3s.
  - D1 uses 707/506 (A2's pace, run on hardware twice) with fewer lines (83 % occupancy against A2's 95.6 %). It is
    a new combination but not a new rate.
  - The order D2 then D1, last, is right. A3p's untested 801/600 pair is not reused.
- **Restore.** All new targets are restored through the existing unit/fnv mechanism. The boot-built rows
  (0x04200D88, 0x04201B6C) use the boot-built stock fnv as in v21 A2, which restored cleanly. The predicted lines
  are A3rL `restored=206` and D1 `restored=203`.
- **Bounds.** For A3rL, D14 + D20 = 246 + 3585 = 3831, inside the 4096-row mask (stock 3765, A3r today 3909). The
  402 fallback gives 3987, also inside. A future A2 fix (4 + 4143) exceeds 4096, as the design notes.
- **Inputs at risk.** I confirm DESIGN risk 8: the clips C0110/C0111/C0114/C0115 and IMG07315.ARW are only in the
  iCloud trash. The owner should restore them.

## 7. What was not verifiable at the desk

- The D14 hardware consumer and its latch point. Only the camera answers this. A3rL is built to answer it in one
  clip and to self-calibrate.
- The A2 left-half absence of lines.
- The meaning of the D14 low half 0x0101 and of the stock +10.
- Whether D1/D2 reproduce 0xF3021548 = 0x6666. That is the QEMU phase.

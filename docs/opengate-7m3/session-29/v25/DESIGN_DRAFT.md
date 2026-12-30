# opengate v25: transfer-pace floor experiment (desk design draft)

Date: 2026-12-18. Desk work only:
- no QEMU started, no camera, no USB, no sudo, no `/dev/mem`, no git;
- nothing outside `v25/` was written. The mod source, `v23/`, `v24/`, packs and firmware files were only read.

Tags: [O] observed in firmware bytes or QEMU traces, [HW] measured on the camera, [I] inferred, [H] hypothesis.

Helper files (`v25/design_work/`, hashes in section 9):
- `v25_units.py`: imports the v23 lab generator read-only from `v24/v23_source_snapshot` and builds the modes with the
  generator's own `rule_targets` / `v22_modes` / `v23_modes`. It checks the sha256 of the generator, the kit header
  and av-cam.bin first. It re-reads every stock word from av-cam.bin.
- `v25_units_out.txt`: its output. This is the authoritative word list; Appendix A is a copy.

## 0. Short answer

- **Recommended modes** (on the A3rL base; A3rL stays as the in-load control):
  - **P800**: period 800, +252 rows, RC 15:9. Expected **89.7 % of the stills height, 99.7 % of the width**.
  - **P780**: period 780, +344 rows, RC 3:2. Expected **92.7 % height, 92.7 % width** (a true 3:2 crop).
  - **P760**: period 760, +416 rows, RC 3:2. Expected **94.5 % height, 94.5 % width**.
  - For reference, A3rL is 87.8 % height and 97.6 % width [HW].
- **Floor estimate:**
  - The break is a threshold on one quantity: line words per 72 MHz clock, 760/P.
  - Proven good: 0.923 (P 823) [HW]. Proven broken: 1.075 (P 707) [HW].
  - Firmware does not switch any configuration between them (section 2). So the floor is a hardware run-time limit
    somewhere in (707, 823].
  - Best estimate [H]: the floor sits at or just above **P 760** (1 word/clk), with a second likely candidate at
    **P 800** (the lowest period stock firmware ever uses).
  - Full height needs P ≤ 726 at the occupancy cap (≤ 739 at 100 %). That lies below the 1-word/clk point, so
    **full 3:2 height at 23.976p with 760-word lines is unlikely** [I]. The realistic ceiling at 24p is about 95 %, if
    P760 is clean.
- **One load of three clips brackets the floor** into four intervals (section 6).
- **Risk:** each mode raises the pace and the rows together.
  - The expected failure is the D1/A2 picture: content ends at about 2/3 of the frame height, the left half is stale
    and the right half wraps. Recording continues and the restore is clean (D1 restored with err=0).
  - The residual freeze risk comes from A3p (801/600, +244 rows), whose freeze is unattributed. P800 is the closest
    mode to it.

## 1. Timing budget: maximum rows per period

### 1.1 Formula

```
lines(P)  = floor(CAP * FRAME / P)
R_max(P)  = 4 * floor((lines(P) - L0) / 4)
height(R) = min(1, (3365 + R) / 4000)      (stills rows; valid while the RC case does not crop height)
```

| constant | value | source |
|---|---|---|
| FRAME | 525 x 5720 = 3,003,000 clk per 23.976p frame | SGC `0xFC0A1120` = 524/5719 in every run [O] (`v23/inv/a2_readout.md` §1). Clock 72 MHz [I] (same) |
| L0 | 3437 stock transfer lines | `0xFC0A1520` lo = 3436 = lines - 1 in stock [O]; `LINES_FIELD` in the generator |
| lines = L0 + R | transfer lines track extra rows 1:1 | A3r 3585 = 3437 + 148, A3s 3525, A2 4061 [O] |
| CAP | 0.983 | generator `OCC_CAP`. It reproduces A3 823 (+148), A3p 801 (+244), stock 836 [O]. A3r runs at 98.25 % [HW]. Equivalent to transfer blanking ≥ about 64 periods (A3r 64, A3s 67 [HW]) |
| R mod 4 = 0 | alignment | `rule_targets` (raises otherwise); `lines/SYNTHESIS.md` §4.3 |
| 3365 rows | stills rows covered by stock 4K | C0116 on IMG07318.ARW: y 317-3682 of 4000 = 84.1 % [HW] |
| +1 stills row per extra sensor row | A3rL +148 rows gives 3514 rows (87.8 %) [HW], +149 measured | `CAMERA_V23_RESULTS.md`; also the FitAspect input grows 0.5 half-unit per row (stock 1688.4, A3s 1732.3, A3 1762.4 [O QEMU]) |
| 760 words per line | full-width realtime line | `a2_readout.md` §1.1 [O] |

### 1.2 Table (`v25_units_out.txt` section 1)

| P | words/clk (760/P) | FE px/clk/half (3096/P) | lines at cap | R_max (mult. of 4) | blanking (periods) | stills height |
|---|---|---|---|---|---|---|
| 836 (stock) | 0.909 | 3.70 | 3531 | 92 | 63 | 86.4 % |
| 823 (A3r/A3rL, proven) | 0.923 | 3.76 | 3586 | 148 | 64 | 87.8 % |
| **800** | 0.950 | 3.87 | 3689 | **252** | 65 | **90.4 %** |
| 790 | 0.962 | 3.92 | 3736 | 296 | 68 | 91.5 % |
| **780** | 0.974 | 3.97 | 3784 | **344** | 69 | **92.7 %** |
| 770 | 0.987 | 4.02 | 3833 | 396 | 67 | 94.0 % |
| **760** | 1.000 | 4.07 | 3884 | **444** (416 used, 7.3) | 70 | **95.2 %** (94.5 % at 416) |
| 750 | 1.013 | 4.13 | 3935 | 496 | 71 | 96.5 % |
| 739 | 1.028 | 4.19 | 3994 | 556 | 71 | 98.0 % |
| 727 | 1.045 | 4.26 | 4060 | 620 | 74 | 99.6 % |
| 707 (D1/A2, broken) | 1.075 | 4.38 | 4175 | 736 | 75 | 100 % |

- Full height means the A2 window: +624 rows, 4061 transfer lines.
  - P ≤ floor(3,003,000 / 4061) = **739** at 100 % occupancy (no transfer blanking; not used by any working mode).
  - **P ≤ 726** at the cap.
  - That is the "739" figure of `a2_readout.md`.
- The sensor side is not the limit: 3412 + R rows x 525 clk is at most 70.6 % of the frame (A2) [O].
- Height is the stills fraction while the RC rectangle keeps the full field height. Section 3.4 adds the RC crop.

## 2. What separates 707 from 823

### 2.1 Facts

1. [HW] The pace alone triggers the break. D1 = A3s rows (3525 lines, 83 % occupancy) at 707 broke exactly like A2
   (4061 lines). So the row count and the occupancy are not the trigger, at least from 3525 to 4061 lines.
2. [HW] The lead word is not the trigger: A1 (707/635) and A2 (707/506) agree.
3. [HW] The FE step is not the trigger: D2 (step 6888 at 836) was obeyed (sy 0.843 against the 0.844 prediction).
4. [O, QEMU `v23/qemu/gate_D1.txt`, `setdiff_D1_vs_A3sB.txt`] D1 differs from A3s only in:
   - the transfer word and the lead;
   - the period-derived sgc1 pair `0xF3120360/0xF3121360`.

   Every FE, RC, DFE and camcore word, including `0xF3021548`, keeps its A3s value. **The firmware does not switch to
   any alternative configuration at 707.** The break therefore happens in the hardware at run time, and there is no
   firmware table or branch to read a threshold from.
5. [O, new: `v23/inv/a2_scratch/st_*.json` re-read] The sgc1 block (`0xF3120300..0364`, the same at
   `0xF3121300..1364`) is a downstream line generator programmed per mode:
   - `+0x360` hi = floor(P x 8/3): 2229 (836), 2194 (823), 1885 (707). It is a period counted in a clock 8/3 faster,
     i.e. 192 MHz if the base is 72 MHz [I].
   - `+0x34C` = 1520 = 2 x 760, a fixed active width in all modes.
   - `+0x364` hi = 3425 + R (lines).
   - The active fraction 1520/(P x 8/3) is just 570/P, i.e. 0.75 x 760/P: the same quantity as words/clk.

   So every rate model (words/clk, FE px/clk, sgc1 duty) is one variable, **760/P**. The models differ only in where
   the threshold sits.
6. [O] Stock never runs a full-width (760-word) line faster than 823 (PAL 4K25, 0.923 w/clk). The global stock minimum
   period is 800, but that is 4K30 crop with 632-word lines (0.79 w/clk).
   - The stills `of0` path moves 1517 words in 800 clk (1.90 w/clk), but into memory on channel 2, not through the
     realtime FE.
   - So 1 w/clk is not a proven bus limit; it is only the natural rate of a 1-word-per-clock realtime port [I].
7. [I] The exact 3:2 (1.4993 ± 0.0008) is a discrete event, not a ratio of rates (`a2_readout.md` §2). A
   simple "lines arrive faster than they are taken" overrun gives P/T, which is not rational in general. So the
   threshold behaves like a switch: below it the picture breaks completely (2/3), above it the picture is clean. No
   graceful degradation is expected in between [I, medium].

### 2.2 Threshold candidates and the floor estimate

| model | threshold | predicted floor P | status |
|---|---|---|---|
| M1: realtime port moves at most 1 word per 72 MHz clk | 760/P ≤ 1 | **760** (exactly at the edge: zero spare clocks, so the test is marginal there) | [H] most physical; no hardware document |
| M2: stock-proven envelope for any line width | P ≥ 800 | **800** | [O] the firmware never programs less; nothing says the hardware fails below it |
| M3: only full-width rates seen in stock | 760/P ≤ 0.923 | **823** | [HW] proven safe; pessimistic bound |
| M4: anything above D1's rate | 760/P < 1.075 | 708 | ruled out as the floor only by D1 itself; nothing supports a floor this low |

**Best estimate:** the floor lies in (707, 823], most probably at about 760-800.
- Subjective weights [H]: about 40 % that P760 is clean; about 70 % that P780 is clean; about 80 % that P800 is clean.
- The uncertainty is irreducible at the desk: no firmware evidence moves it, and QEMU does not model the hardware
  rate limit.
- **Full height (≤ 726 at the cap) would need the floor below the 1-word/clk point. Unlikely [I].**

## 3. Mode design

### 3.1 Common choices (all three modes)

1. **Base = A3rL.** The modes are built by the same `rule_targets(rows=R, {"ntsc": P}, triple="rule")` as A3r/A3rL.
   - The window, triple, DFE line counts, FE input/crop and FE step, transfer lines/period, timing pair H2/V2, derived
     byte, of0/mux totals and every row-dependent word follow the generator's checked rules.
   - The generator raises on any word that the rule does not explain. It did not raise for any of the three modes.
2. **Lead word `0xFC0A1524` kept at stock 635, as in A3r/A3rL.**
   - The alternative is the generator's `lead_fix` (P - 201: 599 / 579 / 559).
   - Reasons for 635:
     - (a) It brackets proven values: 823/635 (A3r) and 707/635 (A1) both ran without freezing [HW]. A1 broke 2/3 only
       through the pace.
     - (b) It avoids repeating A3p's untested 801/600 pair, one of the suspects of its freeze.
     - (c) It needs one unit fewer.
   - The lead is excluded as the 2/3 trigger (A1 = A2) [HW]. The P-201 variant words are listed in Appendix A in case
     QEMU or the owner prefers them.
3. **Mask origin D14** = (324 - S) << 16 | 0x0101, with S = Δstart + 2 x (4 - c), where Δstart = R/2 and
   c = `0x002C`.
   - All three modes keep **c = 2**, as A3rL does: the window first row stays ≥ 164.
   - So S is A3rL's measured S = 78 [HW: A3rL Cb row HF 0.037 = stock] plus the window shift difference only:
     S = R/2 + 4. That shift term is the plain 1:1 row shift, and the A3r fit confirmed it exactly [O+HW].
   - This is why **P760 uses +416 and not +444**: +444 would put the first row at 151 (c = 0). The c = 0 triple term is
     fitted only from A3 (S = 82 or 86, ambiguous), which would make the mask origin uncertain by 4 rows. The cost is
     0.7 % of height.
4. **RC case** (CalcRC tbb byte, PA `0x035D6432`, stock 0x14):
   - The 15:9 case (0x33) caps the field height at FitAspect H = 3000.7 x 9/15 = 1800.4, i.e. R ≤ 224.
   - P800 (+252) loses only 14 of 1814 half-units with 15:9 and keeps the full width, so it keeps **0x33**, the same
     case as the control.
   - P780 and P760 use **3:2 (0x0E)**. This keeps the full field height and crops the width to a true 3:2 shape (height
     % = width %, because the stills are 3:2). Post desqueeze: 3840x2160 -> 3840x2560 (x1.1852 vertically).
   - 3:2 is a data byte (table read by tbb, no I-cache issue) with hardware precedent: v21 A2 + 3:2 recorded the
     predicted geometry [HW], plus a third-party dev build.
   - If v24's 17:10 immediates patch (A3rL17) works on hardware, a later version can set the exact field aspect per
     mode and recover the width (P760: field W/H 1.582, about 19:12). This is not part of v25.
5. **Alignment** (`lines/SYNTHESIS.md` §4.3):
   - R is a multiple of 4.
   - The window first row stays odd (247 / 201 / 165, like 373 and 299).
   - start + count/2 = 2079 is kept.
   - FE crop offsets change by R/4 or R/2 steps, so they stay even, by the generator's scale rule.
6. **FE step** (round(5818 + 1070 x R/624)): 6250 / 6408 / 6531.
   - That is above the old "6144 unproven edge" of `lines/VERIFY.md` and above A3p's 6236, but **below 6888, which D2
     proved is obeyed** in the 4K-class FE [HW].
   - A2/A1 also ran 6888 with 4016 input rows, without freezing [HW].
   - Flag: no clean full picture has been recorded above 6072 yet. The value itself is inside the hardware-run range.
7. **Mask length:** (324 - S) + lines ≤ 4096.
   - P800: 194 + 3689 = 3883.
   - P780: 148 + 3781 = 3929.
   - P760: 112 + 3853 = 3965.
   - All are inside the mask (A3rL: 3831).

### 3.2 Per-mode parameters (`v25_units_out.txt` section 2)

| item | A3rL (control) | **P800** | **P780** | **P760** |
|---|---|---|---|---|
| extra rows R | 148 | 252 | 344 | 416 (max 444) |
| window first / count-2 field (reglist) | 299 / 1780 | 247 / 1832 | 201 / 1878 | 165 / 1914 |
| triple 0x0012/0x002C/0x002E | 25/2/19 | 25/2/19 | 25/2/19 | 25/2/19 |
| pre = first - 82c | 135 | 83 | 37 | 1 (A3s also ran at pre 1) |
| FE input/crop rows (3392 + R) | 3540 | 3644 | 3736 | 3808 |
| FE V step | 6072 | 6250 | 6408 | 6531 |
| transfer `0x1520` | 0x03360E00 (822/3584) | **0x031F0E68** (799/3688) | **0x030B0EC4** (779/3780) | **0x02F70F0C** (759/3852) |
| lead `0x1524` | 635 | 635 | 635 | 635 |
| H2 / V2 (timing pair) | 823 / 1792 | 800 / 1844 | 780 / 1890 | 760 / 1926 |
| derived byte round(24P/525) | 0x26 (stock; round(37.6) = 38) | 0x25 | 0x24 | 0x23 |
| occupancy / blanking | 98.25 % / 64 | 98.28 % / 65 | 98.21 % / 69 | 97.51 % / 98 |
| words/clk | 0.923 | 0.950 | 0.974 | 1.000 |
| sgc1 `+0x360` hi expected (floor 8P/3) | 2194 | 2133 (0x855) | 2080 (0x820) | 2026 (0x7EA) |
| D14: S, origin, word | 78, 246, 0x00F60101 | 130, 194, **0x00C20101** | 176, 148, **0x00940101** | 212, 112, **0x00700101** |
| RC case (byte) | 15:9 (0x33) | 15:9 (0x33) | 3:2 (0x0E) | 3:2 (0x0E) |
| FitAspect in -> out (Q12 half units) | 3000.7x1762.4 -> 2937.3x1762.4 | 3000.7x1814.4 -> 3000.7x1800.4 | 3000.7x1860.4 -> 2790.6x1860.4 | 3000.7x1896.4 -> 2844.6x1896.4 |
| SIFT stock->mode sx / sy (model) | 1.0216 / 0.9577 (measured 1.0198-1.0212 / 0.9562-0.9575) | 1.0000 / 0.9375 | 1.0753 / 0.9073 | 1.0549 / 0.8901 |
| anamorphic factor (sx/sy) | 1.0667 | 1.0667 | 1.1852 | 1.1852 |
| % of stills height x width | 87.8 x 97.6 [HW] | **89.7 x 99.7** | **92.7 x 92.7** | **94.5 x 94.5** |

Notes:
- The derived byte: in A3rL it stays stock because round(24 x 823/525) = 38 = 0x26, the stock value. In the new modes
  it changes, as in D1 (0x20) [HW precedent].
- The geometry model reproduces A3rL within 0.2 % (sx) and 0.15 % (sy). It inherits that bias.

### 3.3 Words: delta against A3rL (full list in Appendix A)

- Every row-dependent word that A3rL changes also changes in the v25 modes: 205 aligned words.
  - FE records rec 0a / rec 19: 65 words each.
  - DFE lists: about 60 words.
  - Transfer, timing pair, D14, reglist window.
- Three words are **new against A3rL** (A3rL leaves them stock). All three have hardware precedent:

| PA | block | stock | v25 target | precedent |
|---|---|---|---|---|
| `0x04201B6C` (u8) | timing_derived_ntsc (boot-built; av-cam.bin file holds 0, runtime stock 0x26 [O QEMU]) | 0x26 | 0x25 / 0x24 / 0x23 | D1 0x20, A2 0x20 [HW] |
| `0x046F13E0` | reglist, window first-row high byte (byte at VA 0x646F13E2) | 0x02010000 | 0x02000000 | A2/A1 (first row 61 < 256) [HW] |
| `0x046F1410` | reglist, count high byte (byte at VA 0x646F1412) | 0x05060000 | 0x05070000 | A2/A1 (2018 > 1791) [HW] |

- The CalcRC byte changes from 0x33 to 0x0E for P780 and P760. It is the same unit as A3rL with a different value.
- Changed bytes against stock: 405 (P800, P780) and 407 (P760) in blocks, plus the CalcRC byte. A3rL has 257 + 1 = 258,
  equal to its log `bytes=258`.
- Expected log: `bytes=406 / 406 / 408`.
- `units` will be about A3rL's 206 + 3 = 209. The exact number depends on how the writer splits stores where a 16-bit
  field now changes both bytes. The build must compute it; do not hand-predict it.
- `maps` is expected to be 60 (A3rL 59 + the 0x04201000 page, as for D1) [I].

### 3.4 Stock bytes check

- `v25_units.py` compares every block's header stock bytes with av-cam.bin
  (sha256 `e1b0f84e...bbe7`, file offset = PA - 0x035C6000).
  - All blocks match except the five boot-built NTSC blocks and their PAL twins (`timing_rt`, `timing_derived`,
    `size_rt`, `readout_a/b`). Those are 0 in the file and filled at boot.
  - Their runtime stock values (0x344 / 0x6B6 at `0x04200D88/8C`, 0x26 at `0x04201B6C`) come from QEMU and from the v21
    A2 / v23 D1 restores (err=0) [O+HW].
- The CalcRC table at `0x035D6432` reads `14 1b 0e 24 2d 33 3c 00` in av-cam.bin. That confirms case 2 = 0x0E (3:2)
  and case 5 = 0x33 (15:9).
- D14 stock 0x01440101 at `0x03E16AEC` / `0x03E17B68` is confirmed by the generator's fail-closed check.

## 4. Risk assessment

| mode | most likely failure | what it looks like | worst case | why it is bounded |
|---|---|---|---|---|
| all | pace beyond the floor | D1/A2 picture: content to about output row 1447 (2/3), left half stale below, right half wraps from the top; colour of the left half normal; REC continues | as D1: broken clip, clean restore | D1 (707, 3525 lines) and A1/A2 (707, 4061 lines) ran and restored with err=0 at a faster pace than any v25 mode [HW] |
| all | mask origin off | yellow/blue row lines (Cb row HF ≫ 0.04), picture otherwise fine | cosmetic | S = R/2 + 4 uses only the c = 2 term measured by A3rL. A residual S is solvable from the site pattern (`shift_fit.py`), as in v23 |
| all | rows-related failure at a pace that is fine (confound: each mode raises both) | anything other than the exact 2/3 signature, e.g. a bottom band, wrong sy, garbage rows | broken clip | +624 rows were delivered by the sensor, DFE and FE in A2 [HW]. The 2/3 signature identifies the pace (D1); any other signature points to rows |
| P800 | freeze like A3p (801/600, +244, FE 6236) | live view stuck, mode changes ignored | battery pull (RAM-only mod; done once in v21) | A3p's freeze is unattributed (v21 load 1, log lost, B refused REC just before). P800 differs from A3p in the lead (635, not 600), the triple (rule c = 2, not the kit's c = 0 at row 251) and the mask origin. Pace 707 itself never froze (D1, A1, A2) [HW], and FE step 6888 never froze (D2, A2) |
| P780/P760 | as above plus the RC 3:2 case | geometry 3:2 with sides cropped | none beyond the above | 3:2 byte used on hardware (v21 A2) [HW] |
| all | REC refused | REC button refused (like B) | none (no write to storage) | B changed the descriptor and libmpr size tables. v25 keeps the 3840x2160 output and every post-FE count, as A3r/D1 do [O] |

Order in the load: slowest first (P800, then P780, then P760). Stop at the first freeze or unexpected log line. A
freeze at P800 makes P780/P760 pointless anyway, because they are faster and taller.

## 5. QEMU gate for the build phase (not run here)

One instance only; use the v23 runners. For each mode check:

- `0xFC0A1520` = 0x031F0E68 / 0x030B0EC4 / 0x02F70F0C, and `0xFC0A1524` = 0x27B.
- sgc1 `0xF3120360/0xF3121360` hi = 0x855 / 0x820 / 0x7EA, and `+0x364` hi = 3677 / 3769 / 3841. This confirms that the
  firmware keeps accepting the period (D1's 0x75D precedent).
- FE `0xF3011210` = `0xF3111210` = 0x186A1889 / 0x19081889 / 0x19831889, and `0xF3011204` V = 3644 / 3736 / 3808.
- p2s triple `0xFC0883B4/841C/8424` = 0x19 / 2 / 0x13. p2s window low bytes 0xF7/0x28, 0xC9/0x56, 0xA5/0x7A, plus the
  high-byte registers (new against A3rL).
- `0xFC0A1D14` = `0xFC0A2D14` = 0x00C20101 / 0x00940101 / 0x00700101 after the REC start (writer 0x637AE312).
- clmp rect: 3000.7x1800.4 / 2790.6x1860.4 / 2844.6x1896.4.
- `0xF3021548` hi: 0x4000 or A2's 0x6666. Its driver is unknown; it may react to rows above some count.
- Apply log as in 3.3; restore `err=0`; `setdiff` against p31_A3rL shows only row/pace/D14/RC words.

Build notes:
- Mode bits 0x1000 / 0x2000 / 0x4000 (v24 uses 0x800 for A3rL17).
- Menu (6 options): **Off | A3rL | P800 | P780 | P760 | Probe**. A3r and A3rL17 leave the menu; their units stay.
- All three modes are NTSC-only.
- Generator: `lead` not fixed; D14 = (324 - (R/2 + 4)) << 16 | 0x0101, with a fail-closed check that c == 2;
  RCFIT_MODE_CASE P800 = 5, P780/P760 = 2.

## 6. Camera plan and predictions (one load, three new clips)

Procedure as in the roadmap §1:
- 4K 23.976p NTSC, RC fit Auto.
- Order: stock -> A3rL -> P800 -> P780 -> P760, about 10 s each, on the same tripod scene.
- Read the log over USB before the battery pull.

Measurements:
- SIFT against the session stock clip.
- Per-row temporal std, left and right halves separately (`artefact_model.md` 2.2).
- `rowhf.py` Cb row HF.

Per-clip expectation:

| clip | clean (floor ≤ P) | broken (floor > P) |
|---|---|---|
| P800 | full frame; sx 1.000, sy 0.9375; Cb row HF ≈ 0.035 | content ends at output row about 1447; SIFT top band sy ≈ 0.625; stale left / wrapped right |
| P780 | full frame; sx 1.075, sy 0.907; no band | end about row 1447; top-band sy ≈ 0.605 |
| P760 | full frame; sx 1.055, sy 0.890; no band | end about row 1447; top-band sy ≈ 0.593 |

Assuming the break is monotonic in pace, the three clips give four outcomes:

| P800 | P780 | P760 | floor interval | best usable mode | next step |
|---|---|---|---|---|---|
| clean | clean | clean | ≤ 760 | **P760: 94.5 % x 94.5 %** | v26: P744-P750 (R ≤ 496, needs the c = 0 mask term) and/or P760 with R 444. 100 % still needs ≤ 726 |
| clean | clean | broken | (760, 780] | **P780: 92.7 % x 92.7 %** | optional P770 (R 396) |
| clean | broken | broken | (780, 800] | **P800: 89.7 % x 99.7 %** | optional P790 (R 296) |
| broken | broken | broken | (800, 823] | A3rL stays best (87.8 %) | P810-P815 only gives about +1 % |

Any non-monotonic result, or a failure that is not the 2/3 signature, means the pace model is wrong. Stop and analyse
before the next load. A freeze ends the load: pull the battery, and the later modes are moot.

## 7. Beyond v25 (not designed here)

- **Narrower lines** [H].
  - Under any words/clk model the floor scales with the words per line.
  - A 3:2 RC crop already discards width. Reading 726 words instead of 760 (95.5 % of the width) would let 4061 lines
    fit at P 726 with the same words/clk as P760: full height, about 95 % width.
  - This needs the horizontal DFE/FE/RC chain resized: new territory, QEMU first.
- **Lower frame rate** (roadmap item 3): about 21 fps for 100 % at 760-word lines.

## 8. Open questions (need QEMU or the camera)

1. Where the floor really is (camera only; QEMU does not model the hardware rate limit).
2. Whether the firmware accepts periods 760-800 without rejecting them or clamping (QEMU: sgc1 and `0x1520` read back).
3. `0xF3021548` 0x4000/0x6666: its driver, and whether the taller modes reproduce A2's value (QEMU).
4. Whether a full picture above FE step 6072 is clean. D2 only proved the step is obeyed with partial content (camera).
5. A3p's freeze cause. P800 is the closest test and runs first.
6. Exact log `units` for the new modes (build).
7. The c = 0 triple term of the mask origin (82 vs 86 in the A3 fit). It is needed for any mode with first row < 164
   (R > 418), which includes all full-height modes.

## 9. Files

| file | sha256 |
|---|---|
| `design_work/v25_units.py` | `cc2f562f3afafeff697e9fea9e9b9ccb07bd5ab558898951b6e446f3208e9c79` |
| `design_work/v25_units_out.txt` | `25d34def9d11f51e1b62111cd95cd781a3d1bb6bb9d5400ff6488298c3fcad70` |

Inputs (read only):
- av-cam.bin sha256 `e1b0f84e8323005a34b43de6dd0083fca712d2c654f0d9716512e0a54631bbe7`;
- kit header `m3og_design.h` `d6cdbae1501a5432b16f402498563090b9e6ac52b17f303f82d749b5cea38a5a`;
- generator `v24/v23_source_snapshot/tools/research/opengate_7m3_plan.py`
  `979de03374cc04c211654817eb57d7bcef1c3bdcb595949ddb70b6659f6938ec` (equal to its SHA256SUMS entry);
- `v23/inv/a2_scratch/st_*.json` (sgc1 values, section 2.1 item 5).

## Appendix A. Every changed word (copy of `v25_units_out.txt` section 3)

Columns:
- PA (u32 aligned) | block | stock (av-cam.bin; boot-built rows flagged) | A3rL | P800 | P780 | P760 | lead-rule
  variant if it differs.
- `*` marks a word that differs between A3rL and at least one v25 mode.

```
== 3. words (aligned u32) changed vs stock; PA = VA - 0x60000000; stock re-read from av-cam.bin
PA | block | stock(av-cam) | A3rL | P800 | P780 | P760 | lead-rule (P-201) if different
0x03e0d798 | fe_rec_0a | 0x0d620c60 | 0x0df60c60 | 0x0e5e0c60 | 0x0eba0c60 | 0x0f020c60  *
0x03e0d7a0 | fe_rec_0a | 0x0d400c60 | 0x0dd40c60 | 0x0e3c0c60 | 0x0e980c60 | 0x0ee00c60  *
0x03e0d7a8 | fe_rec_0a | 0x0d300c54 | 0x0dc40c54 | 0x0e2c0c54 | 0x0e880c54 | 0x0ed00c54  *
0x03e0d7ac | fe_rec_0a | 0x0d400bc8 | 0x0dd40bc8 | 0x0e3c0bc8 | 0x0e980bc8 | 0x0ee00bc8  *
0x03e0d7b4 | fe_rec_0a | 0x0d400bc8 | 0x0dd40bc8 | 0x0e3c0bc8 | 0x0e980bc8 | 0x0ee00bc8  *
0x03e0d7bc | fe_rec_0a | 0x0d300bbc | 0x0dc40bbc | 0x0e2c0bbc | 0x0e880bbc | 0x0ed00bbc  *
0x03e0d7c0 | fe_rec_0a | 0x0d400c18 | 0x0dd40c18 | 0x0e3c0c18 | 0x0e980c18 | 0x0ee00c18  *
0x03e0d7c8 | fe_rec_0a | 0x0d400c18 | 0x0dd40c18 | 0x0e3c0c18 | 0x0e980c18 | 0x0ee00c18  *
0x03e0d7d0 | fe_rec_0a | 0x0d300c0c | 0x0dc40c0c | 0x0e2c0c0c | 0x0e880c0c | 0x0ed00c0c  *
0x03e0d7d4 | fe_rec_0a | 0x0d400c60 | 0x0dd40c60 | 0x0e3c0c60 | 0x0e980c60 | 0x0ee00c60  *
0x03e0d7dc | fe_rec_0a | 0x0d400c60 | 0x0dd40c60 | 0x0e3c0c60 | 0x0e980c60 | 0x0ee00c60  *
0x03e0d7e4 | fe_rec_0a | 0x0d300c54 | 0x0dc40c54 | 0x0e2c0c54 | 0x0e880c54 | 0x0ed00c54  *
0x03e0d818 | fe_rec_0a | 0x0d400c20 | 0x0dd40c20 | 0x0e3c0c20 | 0x0e980c20 | 0x0ee00c20  *
0x03e0d820 | fe_rec_0a | 0x0d400c20 | 0x0dd40c20 | 0x0e3c0c20 | 0x0e980c20 | 0x0ee00c20  *
0x03e0d828 | fe_rec_0a | 0x0d300c14 | 0x0dc40c14 | 0x0e2c0c14 | 0x0e880c14 | 0x0ed00c14  *
0x03e0d840 | fe_rec_0a | 0x0d400c60 | 0x0dd40c60 | 0x0e3c0c60 | 0x0e980c60 | 0x0ee00c60  *
0x03e0d848 | fe_rec_0a | 0x0d400c60 | 0x0dd40c60 | 0x0e3c0c60 | 0x0e980c60 | 0x0ee00c60  *
0x03e0d850 | fe_rec_0a | 0x0d300c54 | 0x0dc40c54 | 0x0e2c0c54 | 0x0e880c54 | 0x0ed00c54  *
0x03e0d854 | fe_rec_0a | 0x0d400c60 | 0x0dd40c60 | 0x0e3c0c60 | 0x0e980c60 | 0x0ee00c60  *
0x03e0d85c | fe_rec_0a | 0x0d400c60 | 0x0dd40c60 | 0x0e3c0c60 | 0x0e980c60 | 0x0ee00c60  *
0x03e0d864 | fe_rec_0a | 0x0d300c54 | 0x0dc40c54 | 0x0e2c0c54 | 0x0e880c54 | 0x0ed00c54  *
0x03e0d8a0 | fe_rec_0a | 0x05f70d62 | 0x05f70df6 | 0x05f70e5e | 0x05f70eba | 0x05f70f02  *
0x03e0d8ac | fe_rec_0a | 0x05ef0d61 | 0x05ef0df5 | 0x05ef0e5d | 0x05ef0eb9 | 0x05ef0f01  *
0x03e0d8b4 | fe_rec_0a | 0x05ef0d61 | 0x05ef0df5 | 0x05ef0e5d | 0x05ef0eb9 | 0x05ef0f01  *
0x03e0d8dc | fe_rec_0a | 0x03270d62 | 0x03270df6 | 0x03270e5e | 0x03270eba | 0x03270f02  *
0x03e0d8e4 | fe_rec_0a | 0x03170d61 | 0x03170df5 | 0x03170e5d | 0x03170eb9 | 0x03170f01  *
0x03e0d8ec | fe_rec_0a | 0x03170d61 | 0x03170df5 | 0x03170e5d | 0x03170eb9 | 0x03170f01  *
0x03e0d8f4 | fe_rec_0a | 0x03170d61 | 0x03170df5 | 0x03170e5d | 0x03170eb9 | 0x03170f01  *
0x03e0d8f8 | fe_rec_0a | 0x03230d62 | 0x03230df6 | 0x03230e5e | 0x03230eba | 0x03230f02  *
0x03e0d928 | fe_rec_0a | 0x03270d65 | 0x03270df9 | 0x03270e61 | 0x03270ebd | 0x03270f05  *
0x03e0d930 | fe_rec_0a | 0x03170d61 | 0x03170df5 | 0x03170e5d | 0x03170eb9 | 0x03170f01  *
0x03e0d938 | fe_rec_0a | 0x03170d61 | 0x03170df5 | 0x03170e5d | 0x03170eb9 | 0x03170f01  *
0x03e0d940 | fe_rec_0a | 0x03170d61 | 0x03170df5 | 0x03170e5d | 0x03170eb9 | 0x03170f01  *
0x03e0d948 | fe_rec_0a | 0x03170d61 | 0x03170df5 | 0x03170e5d | 0x03170eb9 | 0x03170f01  *
0x03e0d950 | fe_rec_0a | 0x02f10d61 | 0x02f10df5 | 0x02f10e5d | 0x02f10eb9 | 0x02f10f01  *
0x03e0d954 | fe_rec_0a | 0x02e20d63 | 0x02e20df7 | 0x02e20e5f | 0x02e20ebb | 0x02e20f03  *
0x03e0d958 | fe_rec_0a | 0x03200d65 | 0x03200df9 | 0x03200e61 | 0x03200ebd | 0x03200f05  *
0x03e0d95c | fe_rec_0a | 0x03250d65 | 0x03250df9 | 0x03250e61 | 0x03250ebd | 0x03250f05  *
0x03e0d964 | fe_rec_0a | 0x03170d61 | 0x03170df5 | 0x03170e5d | 0x03170eb9 | 0x03170f01  *
0x03e0d96c | fe_rec_0a | 0x00000d65 | 0x00000df9 | 0x00000e61 | 0x00000ebd | 0x00000f05  *
0x03e0d97c | fe_rec_0a | 0x030506af | 0x030506f9 | 0x0305072d | 0x0305075b | 0x0305077f  *
0x03e0d984 | fe_rec_0a | 0x0305069f | 0x030506e9 | 0x0305071d | 0x0305074b | 0x0305076f  *
0x03e0d998 | fe_rec_0a | 0x0d400c18 | 0x0dd40c18 | 0x0e3c0c18 | 0x0e980c18 | 0x0ee00c18  *
0x03e0d99c | fe_rec_0a | 0x0d400c18 | 0x0dd40c18 | 0x0e3c0c18 | 0x0e980c18 | 0x0ee00c18  *
0x03e0d9a4 | fe_rec_0a | 0x16ba1889 | 0x17b81889 | 0x186a1889 | 0x19081889 | 0x19831889  *
0x03e0d9b0 | fe_rec_0a | 0x062f0d4f | 0x062f0de3 | 0x062f0e4b | 0x062f0ea7 | 0x062f0eef  *
0x03e0d9b8 | fe_rec_0a | 0x062f0d3f | 0x062f0dd3 | 0x062f0e3b | 0x062f0e97 | 0x062f0edf  *
0x03e0d9c0 | fe_rec_0a | 0x060f0d3f | 0x060f0dd3 | 0x060f0e3b | 0x060f0e97 | 0x060f0edf  *
0x03e0d9c4 | fe_rec_0a | 0x061f0d4f | 0x061f0de3 | 0x061f0e4b | 0x061f0ea7 | 0x061f0eef  *
0x03e0d9c8 | fe_rec_0a | 0x060d0d49 | 0x060d0ddd | 0x060d0e45 | 0x060d0ea1 | 0x060d0ee9  *
0x03e0d9d8 | fe_rec_0a | 0x0d400006 | 0x0dd40006 | 0x0e3c0006 | 0x0e980006 | 0x0ee00006  *
0x03e0d9e8 | fe_rec_0a | 0x05e20350 | 0x05e20375 | 0x05e2038f | 0x05e203a6 | 0x05e203b8  *
0x03e0d9ec | fe_rec_0a | 0x05e20350 | 0x05e20375 | 0x05e2038f | 0x05e203a6 | 0x05e203b8  *
0x03e0db50 | fe_rec_0a | 0x03070d46 | 0x03070dda | 0x03070e42 | 0x03070e9e | 0x03070ee6  *
0x03e0db58 | fe_rec_0a | 0x03070d3f | 0x03070dd3 | 0x03070e3b | 0x03070e97 | 0x03070edf  *
0x03e0db60 | fe_rec_0a | 0x03050d3f | 0x03050dd3 | 0x03050e3b | 0x03050e97 | 0x03050edf  *
0x03e0db64 | fe_rec_0a | 0x02f10d42 | 0x02f10dd6 | 0x02f10e3e | 0x02f10e9a | 0x02f10ee2  *
0x03e0db7c | fe_rec_0a | 0x0d400004 | 0x0dd40004 | 0x0e3c0004 | 0x0e980004 | 0x0ee00004  *
0x03e0db8c | fe_rec_0a | 0x062f0d46 | 0x062f0dda | 0x062f0e42 | 0x062f0e9e | 0x062f0ee6  *
0x03e0db94 | fe_rec_0a | 0x062f0d3f | 0x062f0dd3 | 0x062f0e3b | 0x062f0e97 | 0x062f0edf  *
0x03e0db9c | fe_rec_0a | 0x062f0d3f | 0x062f0dd3 | 0x062f0e3b | 0x062f0e97 | 0x062f0edf  *
0x03e0dba0 | fe_rec_0a | 0x05f20d40 | 0x05f20dd4 | 0x05f20e3c | 0x05f20e98 | 0x05f20ee0  *
0x03e0dba4 | fe_rec_0a | 0x06000d42 | 0x06000dd6 | 0x06000e3e | 0x06000e9a | 0x06000ee2  *
0x03e0dbbc | fe_rec_0a | 0x0d3f0004 | 0x0dd30004 | 0x0e3b0004 | 0x0e970004 | 0x0edf0004  *
0x03e0dbc8 | fe_rec_0a | 0x0d3f0002 | 0x0dd30002 | 0x0e3b0002 | 0x0e970002 | 0x0edf0002  *
0x03e12b98 | fe_rec_19 | 0x0d620c80 | 0x0df60c80 | 0x0e5e0c80 | 0x0eba0c80 | 0x0f020c80  *
0x03e12ba0 | fe_rec_19 | 0x0d400c68 | 0x0dd40c68 | 0x0e3c0c68 | 0x0e980c68 | 0x0ee00c68  *
0x03e12ba8 | fe_rec_19 | 0x0d300c5c | 0x0dc40c5c | 0x0e2c0c5c | 0x0e880c5c | 0x0ed00c5c  *
0x03e12bac | fe_rec_19 | 0x0d400bc0 | 0x0dd40bc0 | 0x0e3c0bc0 | 0x0e980bc0 | 0x0ee00bc0  *
0x03e12bb4 | fe_rec_19 | 0x0d400bc0 | 0x0dd40bc0 | 0x0e3c0bc0 | 0x0e980bc0 | 0x0ee00bc0  *
0x03e12bbc | fe_rec_19 | 0x0d300bb4 | 0x0dc40bb4 | 0x0e2c0bb4 | 0x0e880bb4 | 0x0ed00bb4  *
0x03e12bc0 | fe_rec_19 | 0x0d400c18 | 0x0dd40c18 | 0x0e3c0c18 | 0x0e980c18 | 0x0ee00c18  *
0x03e12bc8 | fe_rec_19 | 0x0d400c18 | 0x0dd40c18 | 0x0e3c0c18 | 0x0e980c18 | 0x0ee00c18  *
0x03e12bd0 | fe_rec_19 | 0x0d300c0c | 0x0dc40c0c | 0x0e2c0c0c | 0x0e880c0c | 0x0ed00c0c  *
0x03e12bd4 | fe_rec_19 | 0x0d400c60 | 0x0dd40c60 | 0x0e3c0c60 | 0x0e980c60 | 0x0ee00c60  *
0x03e12bdc | fe_rec_19 | 0x0d400c60 | 0x0dd40c60 | 0x0e3c0c60 | 0x0e980c60 | 0x0ee00c60  *
0x03e12be4 | fe_rec_19 | 0x0d300c54 | 0x0dc40c54 | 0x0e2c0c54 | 0x0e880c54 | 0x0ed00c54  *
0x03e12c18 | fe_rec_19 | 0x0d400c20 | 0x0dd40c20 | 0x0e3c0c20 | 0x0e980c20 | 0x0ee00c20  *
0x03e12c20 | fe_rec_19 | 0x0d400c20 | 0x0dd40c20 | 0x0e3c0c20 | 0x0e980c20 | 0x0ee00c20  *
0x03e12c28 | fe_rec_19 | 0x0d300c14 | 0x0dc40c14 | 0x0e2c0c14 | 0x0e880c14 | 0x0ed00c14  *
0x03e12c40 | fe_rec_19 | 0x0d400c60 | 0x0dd40c60 | 0x0e3c0c60 | 0x0e980c60 | 0x0ee00c60  *
0x03e12c48 | fe_rec_19 | 0x0d400c60 | 0x0dd40c60 | 0x0e3c0c60 | 0x0e980c60 | 0x0ee00c60  *
0x03e12c50 | fe_rec_19 | 0x0d300c54 | 0x0dc40c54 | 0x0e2c0c54 | 0x0e880c54 | 0x0ed00c54  *
0x03e12c54 | fe_rec_19 | 0x0d400c60 | 0x0dd40c60 | 0x0e3c0c60 | 0x0e980c60 | 0x0ee00c60  *
0x03e12c5c | fe_rec_19 | 0x0d400c60 | 0x0dd40c60 | 0x0e3c0c60 | 0x0e980c60 | 0x0ee00c60  *
0x03e12c64 | fe_rec_19 | 0x0d300c54 | 0x0dc40c54 | 0x0e2c0c54 | 0x0e880c54 | 0x0ed00c54  *
0x03e12ca0 | fe_rec_19 | 0x05f70d62 | 0x05f70df6 | 0x05f70e5e | 0x05f70eba | 0x05f70f02  *
0x03e12cac | fe_rec_19 | 0x05ef0d61 | 0x05ef0df5 | 0x05ef0e5d | 0x05ef0eb9 | 0x05ef0f01  *
0x03e12cb4 | fe_rec_19 | 0x05ef0d61 | 0x05ef0df5 | 0x05ef0e5d | 0x05ef0eb9 | 0x05ef0f01  *
0x03e12cdc | fe_rec_19 | 0x032f0d62 | 0x032f0df6 | 0x032f0e5e | 0x032f0eba | 0x032f0f02  *
0x03e12ce4 | fe_rec_19 | 0x031f0d61 | 0x031f0df5 | 0x031f0e5d | 0x031f0eb9 | 0x031f0f01  *
0x03e12cec | fe_rec_19 | 0x031f0d61 | 0x031f0df5 | 0x031f0e5d | 0x031f0eb9 | 0x031f0f01  *
0x03e12cf4 | fe_rec_19 | 0x031f0d61 | 0x031f0df5 | 0x031f0e5d | 0x031f0eb9 | 0x031f0f01  *
0x03e12cf8 | fe_rec_19 | 0x032b0d62 | 0x032b0df6 | 0x032b0e5e | 0x032b0eba | 0x032b0f02  *
0x03e12d28 | fe_rec_19 | 0x032f0d65 | 0x032f0df9 | 0x032f0e61 | 0x032f0ebd | 0x032f0f05  *
0x03e12d30 | fe_rec_19 | 0x031f0d61 | 0x031f0df5 | 0x031f0e5d | 0x031f0eb9 | 0x031f0f01  *
0x03e12d38 | fe_rec_19 | 0x03190d61 | 0x03190df5 | 0x03190e5d | 0x03190eb9 | 0x03190f01  *
0x03e12d40 | fe_rec_19 | 0x03190d61 | 0x03190df5 | 0x03190e5d | 0x03190eb9 | 0x03190f01  *
0x03e12d48 | fe_rec_19 | 0x03190d61 | 0x03190df5 | 0x03190e5d | 0x03190eb9 | 0x03190f01  *
0x03e12d50 | fe_rec_19 | 0x03190d61 | 0x03190df5 | 0x03190e5d | 0x03190eb9 | 0x03190f01  *
0x03e12d54 | fe_rec_19 | 0x02ea0d63 | 0x02ea0df7 | 0x02ea0e5f | 0x02ea0ebb | 0x02ea0f03  *
0x03e12d58 | fe_rec_19 | 0x03280d65 | 0x03280df9 | 0x03280e61 | 0x03280ebd | 0x03280f05  *
0x03e12d5c | fe_rec_19 | 0x032d0d65 | 0x032d0df9 | 0x032d0e61 | 0x032d0ebd | 0x032d0f05  *
0x03e12d64 | fe_rec_19 | 0x03190d61 | 0x03190df5 | 0x03190e5d | 0x03190eb9 | 0x03190f01  *
0x03e12d6c | fe_rec_19 | 0x00000d65 | 0x00000df9 | 0x00000e61 | 0x00000ebd | 0x00000f05  *
0x03e12d7c | fe_rec_19 | 0x030506af | 0x030506f9 | 0x0305072d | 0x0305075b | 0x0305077f  *
0x03e12d84 | fe_rec_19 | 0x0305069f | 0x030506e9 | 0x0305071d | 0x0305074b | 0x0305076f  *
0x03e12d98 | fe_rec_19 | 0x0d400c18 | 0x0dd40c18 | 0x0e3c0c18 | 0x0e980c18 | 0x0ee00c18  *
0x03e12d9c | fe_rec_19 | 0x0d400c18 | 0x0dd40c18 | 0x0e3c0c18 | 0x0e980c18 | 0x0ee00c18  *
0x03e12da4 | fe_rec_19 | 0x16ba1889 | 0x17b81889 | 0x186a1889 | 0x19081889 | 0x19831889  *
0x03e12db0 | fe_rec_19 | 0x062f0d4f | 0x062f0de3 | 0x062f0e4b | 0x062f0ea7 | 0x062f0eef  *
0x03e12db8 | fe_rec_19 | 0x062f0d3f | 0x062f0dd3 | 0x062f0e3b | 0x062f0e97 | 0x062f0edf  *
0x03e12dc0 | fe_rec_19 | 0x062f0d3f | 0x062f0dd3 | 0x062f0e3b | 0x062f0e97 | 0x062f0edf  *
0x03e12dc4 | fe_rec_19 | 0x061f0d4f | 0x061f0de3 | 0x061f0e4b | 0x061f0ea7 | 0x061f0eef  *
0x03e12dc8 | fe_rec_19 | 0x060d0d49 | 0x060d0ddd | 0x060d0e45 | 0x060d0ea1 | 0x060d0ee9  *
0x03e12dd8 | fe_rec_19 | 0x0d400006 | 0x0dd40006 | 0x0e3c0006 | 0x0e980006 | 0x0ee00006  *
0x03e12de8 | fe_rec_19 | 0x05e20350 | 0x05e20375 | 0x05e2038f | 0x05e203a6 | 0x05e203b8  *
0x03e12dec | fe_rec_19 | 0x05e20350 | 0x05e20375 | 0x05e2038f | 0x05e203a6 | 0x05e203b8  *
0x03e12f50 | fe_rec_19 | 0x03070d46 | 0x03070dda | 0x03070e42 | 0x03070e9e | 0x03070ee6  *
0x03e12f58 | fe_rec_19 | 0x03070d3f | 0x03070dd3 | 0x03070e3b | 0x03070e97 | 0x03070edf  *
0x03e12f60 | fe_rec_19 | 0x03070d3f | 0x03070dd3 | 0x03070e3b | 0x03070e97 | 0x03070edf  *
0x03e12f64 | fe_rec_19 | 0x02f10d42 | 0x02f10dd6 | 0x02f10e3e | 0x02f10e9a | 0x02f10ee2  *
0x03e12f7c | fe_rec_19 | 0x0d400004 | 0x0dd40004 | 0x0e3c0004 | 0x0e980004 | 0x0ee00004  *
0x03e12f8c | fe_rec_19 | 0x062f0d46 | 0x062f0dda | 0x062f0e42 | 0x062f0e9e | 0x062f0ee6  *
0x03e12f94 | fe_rec_19 | 0x062f0d3f | 0x062f0dd3 | 0x062f0e3b | 0x062f0e97 | 0x062f0edf  *
0x03e12f9c | fe_rec_19 | 0x062f0d3f | 0x062f0dd3 | 0x062f0e3b | 0x062f0e97 | 0x062f0edf  *
0x03e12fa0 | fe_rec_19 | 0x05f20d40 | 0x05f20dd4 | 0x05f20e3c | 0x05f20e98 | 0x05f20ee0  *
0x03e12fa4 | fe_rec_19 | 0x06000d42 | 0x06000dd6 | 0x06000e3e | 0x06000e9a | 0x06000ee2  *
0x03e12fbc | fe_rec_19 | 0x0d3f0004 | 0x0dd30004 | 0x0e3b0004 | 0x0e970004 | 0x0edf0004  *
0x03e12fc8 | fe_rec_19 | 0x0d3f0002 | 0x0dd30002 | 0x0e3b0002 | 0x0e970002 | 0x0edf0002  *
0x03e15644 | dfe_drv | 0x001c0d40 | 0x001c0dd4 | 0x001c0e3c | 0x001c0e98 | 0x001c0ee0  *
0x03e15658 | dfe_drv | 0x00000d40 | 0x00000dd4 | 0x00000e3c | 0x00000e98 | 0x00000ee0  *
0x03e15664 | dfe_drv | 0x00000d40 | 0x00000dd4 | 0x00000e3c | 0x00000e98 | 0x00000ee0  *
0x03e15678 | dfe_drv | 0x00000d40 | 0x00000dd4 | 0x00000e3c | 0x00000e98 | 0x00000ee0  *
0x03e15684 | dfe_drv | 0x00080d40 | 0x00080dd4 | 0x00080e3c | 0x00080e98 | 0x00080ee0  *
0x03e15688 | dfe_drv | 0x000c0d30 | 0x000c0dc4 | 0x000c0e2c | 0x000c0e88 | 0x000c0ed0  *
0x03e15698 | dfe_drv | 0x0d400000 | 0x0dd40000 | 0x0e3c0000 | 0x0e980000 | 0x0ee00000  *
0x03e156a0 | dfe_drv | 0x00000d6d | 0x00000e01 | 0x00000e69 | 0x00000ec5 | 0x00000f0d  *
0x03e156a8 | dfe_drv | 0x00080d40 | 0x00080dd4 | 0x00080e3c | 0x00080e98 | 0x00080ee0  *
0x03e156ac | dfe_drv | 0x00000d30 | 0x00000dc4 | 0x00000e2c | 0x00000e88 | 0x00000ed0  *
0x03e156bc | dfe_drv | 0x0d400000 | 0x0dd40000 | 0x0e3c0000 | 0x0e980000 | 0x0ee00000  *
0x03e156c4 | dfe_drv | 0x00000d6d | 0x00000e01 | 0x00000e69 | 0x00000ec5 | 0x00000f0d  *
0x03e16a4c | dfe_img0 | 0x035a0d71 | 0x035a0e05 | 0x035a0e6d | 0x035a0ec9 | 0x035a0f11  *
0x03e16a64 | dfe_img0 | 0x02fb0d71 | 0x02fb0e05 | 0x02fb0e6d | 0x02fb0ec9 | 0x02fb0f11  *
0x03e16a74 | dfe_img0 | 0x02c60d6c | 0x02c60e00 | 0x02c60e68 | 0x02c60ec4 | 0x02c60f0c  *
0x03e16aa4 | dfe_img0 | 0x02fb0d61 | 0x02fb0df5 | 0x02fb0e5d | 0x02fb0eb9 | 0x02fb0f01  *
0x03e16aec | dfe_img0 | 0x01440101 | 0x00f60101 | 0x00c20101 | 0x00940101 | 0x00700101  *
0x03e16af4 | dfe_img0 | 0x0d710000 | 0x0e050000 | 0x0e6d0000 | 0x0ec90000 | 0x0f110000  *
0x03e16b24 | dfe_img0 | 0x0d3f0000 | 0x0dd30000 | 0x0e3b0000 | 0x0e970000 | 0x0edf0000  *
0x03e16b3c | dfe_img0 | 0x0d710000 | 0x0e050000 | 0x0e6d0000 | 0x0ec90000 | 0x0f110000  *
0x03e16b6c | dfe_img0 | 0x0d3f0000 | 0x0dd30000 | 0x0e3b0000 | 0x0e970000 | 0x0edf0000  *
0x03e16bac | dfe_img0 | 0x0d710000 | 0x0e050000 | 0x0e6d0000 | 0x0ec90000 | 0x0f110000  *
0x03e16bd4 | dfe_img0 | 0x02fb0d3f | 0x02fb0dd3 | 0x02fb0e3b | 0x02fb0e97 | 0x02fb0edf  *
0x03e16be4 | dfe_img0 | 0x0d710000 | 0x0e050000 | 0x0e6d0000 | 0x0ec90000 | 0x0f110000  *
0x03e16c5c | dfe_img0 | 0x02fb0d3f | 0x02fb0dd3 | 0x02fb0e3b | 0x02fb0e97 | 0x02fb0edf  *
0x03e17584 | dfe_of0 | 0x02f80d6c | 0x02f80e00 | 0x02f80e68 | 0x02f80ec4 | 0x02f80f0c  *
0x03e17594 | dfe_of0 | 0x02f70d6c | 0x02f70e00 | 0x02f70e68 | 0x02f70ec4 | 0x02f70f0c  *
0x03e175a4 | dfe_of0 | 0x3ffe0d62 | 0x3ffe0df6 | 0x3ffe0e5e | 0x3ffe0eba | 0x3ffe0f02  *
0x03e17604 | dfe_of0 | 0x0004fb72 | 0x0005325e | 0x000558f6 | 0x00057b1a | 0x000595d2  *
0x03e1797c | dfe_port9 | 0x00000d6d | 0x00000e01 | 0x00000e69 | 0x00000ec5 | 0x00000f0d  *
0x03e17ac8 | dfe_img1 | 0x03910d71 | 0x03910e05 | 0x03910e6d | 0x03910ec9 | 0x03910f11  *
0x03e17ae0 | dfe_img1 | 0x03320d71 | 0x03320e05 | 0x03320e6d | 0x03320ec9 | 0x03320f11  *
0x03e17af0 | dfe_img1 | 0x03320d6c | 0x03320e00 | 0x03320e68 | 0x03320ec4 | 0x03320f0c  *
0x03e17b20 | dfe_img1 | 0x032a0d61 | 0x032a0df5 | 0x032a0e5d | 0x032a0eb9 | 0x032a0f01  *
0x03e17b68 | dfe_img1 | 0x01440101 | 0x00f60101 | 0x00c20101 | 0x00940101 | 0x00700101  *
0x03e17b70 | dfe_img1 | 0x0d710000 | 0x0e050000 | 0x0e6d0000 | 0x0ec90000 | 0x0f110000  *
0x03e17ba0 | dfe_img1 | 0x0d3f0000 | 0x0dd30000 | 0x0e3b0000 | 0x0e970000 | 0x0edf0000  *
0x03e17bb8 | dfe_img1 | 0x0d710000 | 0x0e050000 | 0x0e6d0000 | 0x0ec90000 | 0x0f110000  *
0x03e17be8 | dfe_img1 | 0x0d3f0000 | 0x0dd30000 | 0x0e3b0000 | 0x0e970000 | 0x0edf0000  *
0x03e17c28 | dfe_img1 | 0x0d710000 | 0x0e050000 | 0x0e6d0000 | 0x0ec90000 | 0x0f110000  *
0x03e17c50 | dfe_img1 | 0x032a0d3f | 0x032a0dd3 | 0x032a0e3b | 0x032a0e97 | 0x032a0edf  *
0x03e17c60 | dfe_img1 | 0x0d710000 | 0x0e050000 | 0x0e6d0000 | 0x0ec90000 | 0x0f110000  *
0x03e17cd8 | dfe_img1 | 0x032a0d3f | 0x032a0dd3 | 0x032a0e3b | 0x032a0e97 | 0x032a0edf  *
0x03e18c60 | dfe_lnkw11 | 0x03320db1 | 0x03320e45 | 0x03320ead | 0x03320f09 | 0x03320f51  *
0x03e19008 | dfe_lnkw30 | 0x02fb0db1 | 0x02fb0e45 | 0x02fb0ead | 0x02fb0f09 | 0x02fb0f51  *
0x03e19ce4 | dfe_trs_ntsc | 0x03430d6c | 0x03360e00 | 0x031f0e68 | 0x030b0ec4 | 0x02f70f0c  *
0x03e19cec | dfe_trs_ntsc | 0x0000027b | 0x0000027b | 0x0000027b | 0x0000027b | 0x0000027b | 0x00000257 0x00000243 0x0000022f
0x03e19d5c | dfe_trs_ntsc | 0x0d6c0000 | 0x0e000000 | 0x0e680000 | 0x0ec40000 | 0x0f0c0000  *
0x03e1ab38 | dfe_lnk0 | 0x03550db1 | 0x03550e45 | 0x03550ead | 0x03550f09 | 0x03550f51  *
0x03e1ab70 | dfe_lnk0 | 0x02fb0db1 | 0x02fb0e45 | 0x02fb0ead | 0x02fb0f09 | 0x02fb0f51  *
0x03e1abc0 | dfe_lnk0 | 0x02fb0da1 | 0x02fb0e35 | 0x02fb0e9d | 0x02fb0ef9 | 0x02fb0f41  *
0x03e1ac40 | dfe_lnk0 | 0x0db10000 | 0x0e450000 | 0x0ead0000 | 0x0f090000 | 0x0f510000  *
0x03e1adfc | dfe_port5 | 0x00000d6d | 0x00000e01 | 0x00000e69 | 0x00000ec5 | 0x00000f0d  *
0x03e1b2e0 | dfe_rcv0 | 0x00000dbf | 0x00000e53 | 0x00000ebb | 0x00000f17 | 0x00000f5f  *
0x03e1b310 | dfe_rcv0 | 0x02fa0dbf | 0x02fa0e53 | 0x02fa0ebb | 0x02fa0f17 | 0x02fa0f5f  *
0x03e1b340 | dfe_rcv0 | 0x017d0dbd | 0x017d0e51 | 0x017d0eb9 | 0x017d0f15 | 0x017d0f5d  *
0x03e1ba68 | dfe_lnk1 | 0x038c0db1 | 0x038c0e45 | 0x038c0ead | 0x038c0f09 | 0x038c0f51  *
0x03e1baa0 | dfe_lnk1 | 0x03320db1 | 0x03320e45 | 0x03320ead | 0x03320f09 | 0x03320f51  *
0x03e1baf0 | dfe_lnk1 | 0x032a0da1 | 0x032a0e35 | 0x032a0e9d | 0x032a0ef9 | 0x032a0f41  *
0x03e1bb70 | dfe_lnk1 | 0x0db10000 | 0x0e450000 | 0x0ead0000 | 0x0f090000 | 0x0f510000  *
0x03e1bd14 | dfe_port6 | 0x00000d6d | 0x00000e01 | 0x00000e69 | 0x00000ec5 | 0x00000f0d  *
0x03e1bf1c | dfe_mux0 | 0x0027baf0 | 0x00297250 | 0x002aa710 | 0x002bb830 | 0x002c8df0  *
0x03e1c214 | dfe_lnkw31 | 0x03320db1 | 0x03320e45 | 0x03320ead | 0x03320f09 | 0x03320f51  *
0x03e1c514 | dfe_rcv1 | 0x00000dbf | 0x00000e53 | 0x00000ebb | 0x00000f17 | 0x00000f5f  *
0x03e1c544 | dfe_rcv1 | 0x02fa0dbf | 0x02fa0e53 | 0x02fa0ebb | 0x02fa0f17 | 0x02fa0f5f  *
0x03e1c574 | dfe_rcv1 | 0x02f90dbd | 0x02f90e51 | 0x02f90eb9 | 0x02f90f15 | 0x02f90f5d  *
0x03e1ca44 | dfe_lnkw10 | 0x02fb0db1 | 0x02fb0e45 | 0x02fb0ead | 0x02fb0f09 | 0x02fb0f51  *
0x03e21204 | timing_rom_ntsc | 0x00000344 | 0x00000337 | 0x00000320 | 0x0000030c | 0x000002f8  *
0x03e21208 | timing_rom_ntsc | 0x000006b6 | 0x00000700 | 0x00000734 | 0x00000762 | 0x00000786  *
0x04200d88 | timing_rt_ntsc | 0x00000344 | 0x00000337 | 0x00000320 | 0x0000030c | 0x000002f8  *  [av-cam 0x00000000 != header stock 0x00000344: boot-built]
0x04200d8c | timing_rt_ntsc | 0x000006b6 | 0x00000700 | 0x00000734 | 0x00000762 | 0x00000786  *  [av-cam 0x00000000 != header stock 0x000006b6: boot-built]
0x04201b6c | timing_derived_ntsc | 0x00000026 | 0x00000026 | 0x00000025 | 0x00000024 | 0x00000023  *  [av-cam 0x00000000 != header stock 0x00000026: boot-built]
0x046f04e0 | reglist | 0x1317ae15 | 0x1319ae15 | 0x1319ae15 | 0x1319ae15 | 0x1319ae15
0x046f0660 | reglist | 0x08040006 | 0x08020006 | 0x08020006 | 0x08020006 | 0x08020006
0x046f0678 | reglist | 0x0d11000f | 0x0d13000f | 0x0d13000f | 0x0d13000f | 0x0d13000f
0x046f13c8 | reglist | 0x99750000 | 0x992b0000 | 0x99f70000 | 0x99c90000 | 0x99a50000  *
0x046f13e0 | reglist | 0x02010000 | 0x02010000 | 0x02000000 | 0x02000000 | 0x02000000  *
0x046f13f8 | reglist | 0x87aa0000 | 0x87f40000 | 0x87280000 | 0x87560000 | 0x877a0000  *
0x046f1410 | reglist | 0x05060000 | 0x05060000 | 0x05070000 | 0x05070000 | 0x05070000  *
0x035d6432 (u8) | calcrc_tbb0 | 0x14 | 0x33 | 0x33 | 0x0e | 0x0e

'*' = word differs between A3rL and at least one v25 mode

```

Section 4 of the output (delta per mode):

```
== 4. per mode: words that differ from A3rL
P800: 205 words differ from A3rL (+ CalcRC byte if case differs); words not changed by A3rL: ['0x4201b6c', '0x46f13e0', '0x46f1410']
P780: 205 words differ from A3rL (+ CalcRC byte if case differs); words not changed by A3rL: ['0x4201b6c', '0x46f13e0', '0x46f1410']
P760: 205 words differ from A3rL (+ CalcRC byte if case differs); words not changed by A3rL: ['0x4201b6c', '0x46f13e0', '0x46f1410']
```

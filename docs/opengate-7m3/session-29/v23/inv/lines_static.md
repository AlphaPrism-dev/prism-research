# v23 LINES investigation, static/firmware side

Scope: why the yellow row lines appear in 4K24 when the sensor window start moves (373 -> 299 A3/A3r, 373 -> 329 A3s),
and which firmware word(s) to patch. Desk work only: existing MMIO traces, av-cam.bin, disassembly listing. No QEMU
was started, no camera access, no inputs modified.

Tags: [O] observed directly in data/trace/binary, [I] inferred, [H] hypothesis to be tested.

Inputs (read only): av-cam.bin sha256 `e1b0f84e8323005a34b43de6dd0083fca712d2c654f0d9716512e0a54631bbe7`
(VA = file offset + 0x635C6000); MMIO traces of runs p29L_stock, p29L_A3, p29L_A2, p30_A3, p30_A3r, p30_A3rB, p30_A3s,
p30_A3sB; listing `a7m3-opengate-lab/artifacts/opengate-v17/scratch/a2/full.lst`.

Work files (all new): `v23/inv/lines_static_work/` -- extract_writes.py (w_<run>.json), classify.py (classify_out.md),
deltas.py, rowmask.py, overlap.py, alltables.py, fopd_table.txt, reglist_full.txt.

## 1. Answer in one paragraph

The camera applies a fixed row mask for PD/defect rows: three 512-byte (4096-bit, one bit per sensor row) tables in
av-cam.bin, copied verbatim into the imager/DFE banks 0xFC0B3000/5000/6000 and 0xFC0BB000/D000/E000. The main table
(0x63E19024) has a 420-row period on a 6-row lattice and its occupancy is the C0114 line template (35/70 sites,
corr 0.922 vs null p99 0.40). The mask is in full-sensor coordinates (it covers 4031 rows = FF stills active height)
and the readout window is placed in it by a per-mode **row-origin field: FC0A1D14 / FC0A2D14 high halfword**
(4K24/4K25 = 324, FF stills = 0, 4K30 crop = 606, S35 = 924, APS-C stills = 546). That value comes from a static DFE
register list. The mod moves the sensor window start (0x0728/29) but leaves this origin at 324 (observed in all
runs: stock, A3, A3r, A3s, A2). So after the move, the mask hits the wrong rows. When the shift is not a multiple of 6
the mask misses every PD row (A3 74, A3s 44 -> amplitude 1.0). When the effective shift lands on the 6-row lattice
but at the wrong 420-phase, about 60-70 % stays uncorrected (A3r 0.61, see 5). Candidate fix: write the origin as
324 - (373 - new_start), so 250 for A3/A3r and 280 for A3s, or rotate the masks by the same amount.

## 2. MMIO diff, DFE / sensor / SIO / defect blocks (task a)

Method: extract_writes.py takes every MMIO write per PA up to the end of the REC window. It records the last value
before the window, the ordered distinct values inside it, the writer PCs and the sizes. classify.py treats a PA as
noise when the replicate pairs (A3r vs A3rB, A3s vs A3sB) disagree. It then classifies each PA over
(stock, A3, A3r, A3s). Total 13291 PAs, 136 noise.

| class | rule | count | content [O] |
|---|---|---|---|
| geom | stock != A3 == A3r != A3s | 224 | Vertical line counts only. Every DFE/FE value moves by +148 (A3/A3r), +88 (A3s), +624 (A2), or by half those numbers in pair-unit fields. Example: 0xFC0A1D44 3391 -> 3539/3479/4015. Also 0xFC0A550C..6524 1696 -> 1770/1740/2008 and the p2s window registers 0xFC0885FC/8604 (start lo 0x75 -> 0x2B / 0x49, A2 0x3D). |
| triple | stock == A3s, A3 != A3r | 3 | 0xFC0883B4 (0x0012), 0xFC08841C (0x002C), 0xFC088424 (0x002E). Values: stock 0x17/4/0x11; A3 0x1B/0/0x15; A3r 0x19/2/0x13; A3s 0x17/4/0x11; A2 0x1B/0/0x15. |
| period | stock == A3s, A3 == A3r | 4 | Transfer period 0xFC0A1520 (835/3436 -> 822/3584; A3s 835/3524); 0xF3021A14 hi 28/29/29/28 (A2 33); sgc1 0xF3120360/0xF3121360 2229/2194/2194/2229 (A2 1885); 0xF3215AD0. |
| geomAS | changed in all moved modes | 101 | campig curve table 0xF30153xx (one extra value, tone/AE, not row-indexed [I]); 0xFC0A3508..3514 0 -> 0xFFFFFFFC; campig 0xF3003518/352C (FE step). |
| other | | 2 | campig 0xF3003514/0xF3103514 59 (A3s 58). |
| FOPD | 0xF3020850..0xF3020F70 | (geom/noise) | OPD/AF statistic frames, geometry-dependent and sometimes non-monotonic (0xF3020F50 43/37/32, A2 43). Not row correction [I]. |

Mask banks [O]: in every run, 0xFC0B3000/0xFC0BB000 = table 0x63E19024, 0xFC0B5000/0xFC0BD000 = 0x63E1DAF8 and
0xFC0B6000/0xFC0BE000 = 0x63E1D270, byte for byte (128 words, one distinct value per word). The DFE line-pattern
banks 0xFC0B1000 (202 bits, rows ≡ 1/5 mod 6; = 0x63E1B13C) and 0xFC0B2000 (67 bits; = 0x63E172A8) are also
identical in every run.

Row-origin field [O]: 0xFC0A1D14 = 0xFC0A2D14 = 0x01440101 (hi 324, lo 0x0101) in stock, A3, A3r, A3rB, A3s,
A3sB and A2. Writer PC 0x637AE312 (the generic DFE list writer). Its neighbours in the same list do follow the
geometry: 0xFC0A1D44 3391 -> 3539/3479/4015 (A3/A3s/A2), 0xFC0A1D20 total lines. So **324 is the one row-origin
value that the mod leaves unchanged.** No other written DFE/sensor word equals a 373/45/0x175 derivative that the
mod fails to change. Every hit of that kind (for example 0xF3100450 hi 746) turned out to be a horizontal size or a
constant.

## 3. Firmware tables and registers with an origin (task b)

### 3.1 Row masks [O]
4K24 descriptor R = 0x646EEED4 (DFE code 4). 4K25 is 0x646EF4EC and has the same lists.

| slot (VA) | stock value | table | bits | lattice residues |
|---|---|---|---|---|
| +0x94 0x646EEF68 / +0x98 0x646EEF6C | 0x63E19024 | single | 336 | 5 mod 6 |
| +0xA4 0x646EEF78 / +0xA8 0x646EEF7C | 0x63E1DAF8 | pair | 672 | 4,5 mod 6 |
| +0xAC 0x646EEF80 / +0xB0 0x646EEF84 | 0x63E1D270 | pair | 672 | 5,0 mod 6 |

- All three tables are 420-periodic. The only exception is rows 3617-3660 (5 mismatches in the single table).
- First set bits: 11, 10 and 11. Last set bit: about 4031.
- Copy path: 0x637A8B8C reads slots +0x94/+0x9C/+0xA4/+0xAC (ch0) or +0x98/+0xA0/+0xA8/+0xB0 (ch1). It then calls
  0x637A8B3C -> memcpy 0x63CEC162 (store PC 0x63CEC172; plain source pointer, 128 words). The copy runs only when the
  pointer differs from the cached one.
- alltables.py: the same unshifted 0x63E19024 family serves FF stills (descriptors 6/8/22), APS-C stills (1/13/20),
  4K24/25 (2/9), 4K30 crop (17), S35 4K (10) and 18. So **the tables must not be patched in place.**

### 3.2 Template identity [O]
- Occupancy of 0x63E19024 over 420 rows: 35 of 70 lattice sites.
- Against the C0114 template string (`#`=1, `+`=0.5, `.`=0), best shift 38: corr 0.922. Null from 2000 permutations:
  median 0.275, p99 0.404, max 0.534.
- Every set site is a template `#` or `+` (22 `#`, 13 `+`). No `#`/`+` site is missing, and all 35 `.` sites are
  clear.
- The yellow lines are therefore exactly the rows this mask is meant to correct.

### 3.3 Origin register [O]

`FC0Ax D14` hi per descriptor, from the static lists at +0x18 (ch0) and +0x1C (ch1):

| mode | stock start | D14 hi | D20 lines | (4071 - D20)/2 | start - 59 |
|---|---|---|---|---|---|
| FF stills / capture | 59 | 0 | 4071 | 0 | 0 |
| APS-C stills | 605 | 546 | 2979 | 546 | 546 |
| 4K30 crop | 665 | 606 | 2859 | 606 | 606 |
| S35 4K | 983 | 924 | 2223 | 924 | 924 |
| **4K24 / 4K25** | **373** | **324** | 3441 | 315 | **314** |

- D14 hi is the vertical offset of the readout inside the full-sensor mask frame. It equals start - 59 in every
  full-res mode, except 4K24, which carries an extra +10 [O; cause unknown].
- Its unit matches the sensor start register (crop, S35 and APS-C fit exactly). That makes the start register a
  row count and the mask frame a row frame [I].
- The window moves are therefore 74 rows (A3/A3r) and 44 rows (A3s). The DFE count grows by 2x that (+148/+88),
  which means the window grows at both ends [I].
- This value comes only from the static list, so it is the "origin field derived from 373" that the task asked for.

Word locations (data only, shared by the 4K24 and 4K25 descriptors):
- ch0: list 0x63E16A38, entry 0x63E16AE8 {0xFC0A1D14, 0x01440101}, value at **VA 0x63E16AEC (file 0x850AEC)**
- ch1: list 0x63E17AB4, entry 0x63E17B64 {0xFC0A2D14, 0x01440101}, value at **VA 0x63E17B68 (file 0x851B68)**

Other checks:
- Reglist col 14 (4K24, start 373) and col 15 (start 665) differ only in 0x0001, the triple, 0x023C (0x30 only in
  col 14) and the window. So the sensor has no hidden origin register.
- FE records 10/25 hold 328/45 only as constants unrelated to the window.
- The link register 0xFC0A13B0 = 0x002D0025 is the same in all 24 descriptors, so its 45 is a coincidence.

## 4. Residual model [I]

overlap.py rolls the template-weighted PD rows by S against the 420-row mask period and reports the rms of the
uncorrected line energy:

| S (rows) | residual |
|---|---|
| any S ≢ 0 mod 6 (70, 74, 44, 40, 308, 310 ...) | 1.00 |
| S ≡ 0 mod 6, wrong 420 phase | 0.41-0.87, typically about 0.7 |
| 72 | 0.70 / 0.68 (sign +/-) |
| 42 | 0.72 |
| 48 | 0.71 |
| 60 | 0.55 |
| 84 | 0.41 / 0.61 |
| 312 | 0.72 |

Fit to the amplitudes:
- **A3 1.00 and A3s 0.99:** the window shifts are 74 and 44 rows, both ≡ 2 mod 6. The mask is off the lattice, so it
  misses every PD row and both modes show full amplitude. This is consistent [I].
- **A3r 0.61:** it has the same window as A3 but a different triple (0x002C = 2 vs 0). A3 and A3r do not differ in the
  DFE, so the triple must move the rows the sensor delivers by a lattice-relevant amount.
  - The simplest rule that fits all three modes: effective shift S = Δstart_rows − Δ0x002C, i.e. 1 row per unit of
    0x002C (equivalently Δ(start + 0x0012)).
  - That rule gives A3 70 (≢0 mod 6 -> 1.0), A3r 72 (≡0 -> about 0.70) and A3s 44 (-> 1.0) [H]. The 0.70 vs the
    measured 0.61 is acceptable for a template-weight model.
  - Alternative [H]: the triple changes the raw PD-row amplitude directly. Not resolved from static data.
- The 4K24 extra +10 in D14 may be the stock version of this triple term (stock c = 4, stills c = 0). It does not fit
  numerically yet [open].
- A2: Δstart = 312 rows, so the origin target is 12. Its 4143 receiver lines exceed the 4096-row mask, so the bottom
  rows of A2 have no mask coverage whatever the origin.

## 5. Candidate patches (task c)

Each candidate is one word per channel, data only, and is set from the generator according to the mode's start.

- **P1 (primary): origin field.**
  - Change 0xFC0A1D14 and 0xFC0A2D14 from 0x01440101 to (324 − Δ) << 16 | 0x0101, where Δ = 373 − start.
    - A3r/A3 (start 299): **0x00FA0101** (250)
    - A3s (329): **0x01180101** (280)
    - A2 (61): 0x000C0101 (12)
  - Where: the list values at VA 0x63E16AEC / 0x63E17B68. Better to point descriptor +0x18/+0x1C to a mod-owned copy
    of the two lists, so 4K25 is not affected. A post-write of the PA after writer 0x637AE312 also works.
  - Unit check: if the start were in 2-row units, A2 would need origin −300, which is impossible. This supports rows.
- **P1b (triple-aware variant).** If P1 leaves lines in A3r, use 324 − (Δ + Δc), where Δc = stock c − new c.
  - A3r: c 4 -> 2 gives 252 = 0x00FC0101 (also try 248 = 0x00F80101).
  - A3: c = 0 gives 254 = 0x00FE0101.
- **P2 (alternative to P1): rotated masks.**
  - Repoint 0x646EEF68/6C/78/7C/80/84 (stock 0x63E19024/0x63E19024/0x63E1DAF8/0x63E1DAF8/0x63E1D270/0x63E1D270) to
    mod-owned 512-byte copies rotated by Δ rows (T'[i] = T[i + Δ]).
  - Use this only if writing D14 is rejected by the hardware.
- **P3 (diagnostic): lattice-wide mask.** Point +0x94/+0x98 to a table with every row of residue r (r = 0..5) set.
  The residue that kills the lines gives the S mod 6 phase directly and separates the P1 and P1b models.

Single-variable tests: change only the listed word versus the same base mode, and measure Cb row HF on a flat grey
clip.

| test | change (vs base) | prediction |
|---|---|---|
| T1 | A3r + P1 (D14 = 0x00FA0101) | Lines drop to stock level (< 0.1 of A3 amplitude). If only partial, the triple term exists -> T2. |
| T2 | A3r + D14 = 0x00FC0101 (then 0x00F80101) | One of these clears the lines (P1b). |
| T3 | A3s + D14 = 0x01180101 | Clears (A3s has the same triple as stock, so P1 and P1b agree). **Cleanest discriminator of the origin model.** |
| T4 | stock + D14 = 0x014A0101 (+6 rows) | Lines appear in stock at a residual of about 0.7 (lattice-aligned, wrong phase). Positive control for the mechanism, with no window change. |
| T5 | QEMU phase | Confirm that D14/2D14 read back the patched value after REC start and that the FC0B3000/B000 masks stay unchanged. |

Caveats:
- The meaning of the D14 low half (0x0101) is unknown. Keep it.
- Bits 3617-3660 break the period, so rows near the bottom of A2 are uncovered regardless.
- The unit of D14 is inferred from cross-mode fits, not from a disassembled consumer.

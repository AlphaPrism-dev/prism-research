# Routes to >= 98 % sensor height at 4K 23.976p (full-pixel readout): what we may have missed

Date: 2026-12-19. Desk only:
- no QEMU, no camera, no USB, no sudo, no git commit/push;
- read-only `git fetch` of `arcane-kit` (origin + `refs/pull/*/head`);
- `bionz-x-research` read through refs only (`git log/show/grep`), working tree untouched.

Written: this folder only. `models.py` -> `models_out.txt` (floor models vs tests/routes), `fullwidth_pace.py` ->
`fullwidth_pace_out.txt` (full-width height per period). Run with `python3 -I <script>`.

Tags: [HW] camera result on our a7 III, [HW-a6400] camera result on an ILCE-6400 (upstream), [AL] ArcaneLantern
camera result, [O] observed in firmware/trace, [I] inference, [H] hypothesis.

## 0. Bottom line

1. **New and important: a sister body already ran 760-word lines faster than 1.0 word/clk.** [HW-a6400]
   - Upstream `bionz-x-research` (`docs/avcam-map/og-6k-vmax-spec.md`, `docs/evidence/0896-*.md`, on `origin/main`
     since 2026-12-11; not referenced anywhere in our docs) reports that the ILCE-6400 `6K Full-Gate v3` clip `C0311`
     ran at DrvSGC0 `0xFC0A1120 = 0x02DA1007`, i.e. **731 clk per line**, with 760-word lines (`0xFC0A7018 = 760 x n`).
   - In that clip, rows 0..1829 show the frame at the correct full-height scale (FE in_h 4016, step 6888). That covers
     the first 3396 lines. The rest failed only because 32 DFE line-count words stayed stock (3395/3466). Patch B v4
     fixes those words; its physical test is pending upstream.
   - So 1.040 words/clk and 4.24 FE px/clk per half delivered correct lines on BIONZ X silicon with the same DFE
     register map and the same FE half width (3096). That is closer to our full-height need (P726: 1.047 / 4.26) than
     anything proven on the a7 III (0.923).
   - Caveats:
     - The a6400 4K path is sensor-locked: the sensor line equals the transfer line, with no separate re-read
       generator [I from its timing pair (862, 1740) = DrvSGC0]. The a7 III reads the sensor at 525 clk/row and
       re-reads frame memory at P through the channel-1 transfer generator, which the a6400 may not use.
     - The evidence is one frame-0 analysis (medium confidence).
2. **This changes the reading of tomorrow's v25.** If the a7 III limit were the generic DFE/FE word rate, the
   a6400 bound (>= 1.040) predicts **P800, P780 and P760 all clean** (P760 = 1.000).
   - **P760 clean** -> the next build should be **full width at P739/P735/P731 (98.0 / 98.6 / 99.1 % height x 99.6 %
     width)**: a vertical-only build of the v25 kind. There are no horizontal (new-territory) words and it meets the
     >= 98 % goal. This beats every narrow-line v26 variant on area.
   - **P760 broken** -> the a7 III limit is weaker than the a6400's. It is then specific to the decoupled channel-1
     re-read path (or to a period), not a DFE word-rate property.
3. **T1/T1b cannot validate the v26 read-side crop.**
   - In every stock-consistent mode the sensor line time scales with the line width: 4K24 6080 px at 525 clk, 4K30
     crop 5056 px at 440 clk, both about 11.5 px/clk. So a "words/clk" floor and a "transfer period / sensor line
     time" (P/Hs) floor give nearly the same predictions for v25, T1 and T1b.
   - The v26 read-side crop keeps the sensor at 525 and runs P726: P/Hs 1.383. That is close to D1's broken 1.347
     and far below anything proven (1.568).
   - The **C30 clone (v26 DESIGN route C2: sensor crop mode at full height, 24p)** is the only narrow-line route that
     stays inside the *proven* envelope under every model except a pure period floor: 0.871 w/clk, sgc1 blanking
     680, P/Hs 1.650 (table 3.1).
4. **Safety finding: the "never force restart" bit 0x40 (our Guard, AL's "no restart") is persistently set on the
   owner's camera.**
   - Every load since v22 logs `guard=40+already` on the first apply after a battery pull. Examples:
     `packs/a7m3-fw404-opengate-v24/recibo-v24-c/tmp_bt__mods__opengate_7m3.log`, `.../v23/recibo-v23/...`.
     In v17 it still read `guard=00+set` / `cleared`.
   - The mod only clears bits it set itself, so it never clears this one. ArcaneLantern saw exactly this on two
     cameras ("can outlive a battery pull"; README v18).
   - It helps the tests (D1-class breaks stutter instead of restarting). But the stock camera now never
     force-restarts after a lost output sync. The owner should know, and decide later whether to clear it.
5. Nothing new from ArcaneLantern since 2026-12-10 (`fd0f5f8`, kit 2 v19). The PR refs are old (#1 initial import,
   #15 serial masking). The upstream `bionz-x-research` commits `f84a955cf..origin/main` (54) are all libmpr/tooling.
   The three named branches are a6400/a6100/tag work. The fork `research/a7m3-avcam404-*` branches are already
   merged into `origin/main` (sessions 18-24). Their useful content is summarised in section 2.

## 1. Sources checked

| source | state | relevant content |
|---|---|---|
| `arcane-kit` `origin/main` | `fd0f5f8` 2026-12-10 = local; fetch found no new commits | README v3-v19, K2_TEST v19: recorder size table (`libmpr.so` 0x94f884/0x94f890, width compare 0x7bbf12), dmm.ko frame table (5 x 3840x2560 frames in 48 MiB), test 24 results, "no restart" bit persistence |
| `arcane-kit` `origin/pr/1`, `origin/pr/15` | ancestors of main | nothing new |
| `bionz-x-research` `f84a955cf..origin/main` | 54 commits | libmpr research batch, tier-1 tooling: nothing on a7 III height |
| `origin/feat/arrivederci-live-opengate-gui` | 2026-12-12 | a6400 OpenGate v3 (`mods/opengate_v3/README.md`): 5.1K 3:2 crop at stock height + **live `tkhd` 3:2 DAR hook in libmpr**; a6400 QEMU "FE CAMOUT_V limits" model (modelled assumption, 3445 lines, not silicon) |
| `origin/docs/a6100-b3-3200-offline-proof` | 2026-12-05 | a6100 libmpr 3200x2160: not relevant |
| `origin/research/avcam-v12-v13-v14-s2a-tags` | 2026-12-07 | decompilation tags: not relevant |
| fork `research/a7m3-avcam404-*` | merged into origin/main | `docs/avcam-map-a7m3/SENSOR_WINDOWS_AND_EE_RATE_404.md`: FE window records (full-frame stills 6048x4064 -> 6000x4000, APS-C stills 4032x2976 -> 3936x2624 at row 174, 1/3-width full-height records 22/24/27), sensor columns (4K24 col 14 H525, 4K30 col 15 H440, stills H1120/H637/H1300, HD k = 3) |
| `origin/main` a6400 open gate | E0895-E0898, `og-6k-vmax-spec.md`, `og-4k-mode15-and-rsz-audit.md` | **6K Full-Gate at 731 clk/line (section 0)**, DFE line-count ceilings (Y_SIZE + k rules), mask origin `0xFC0A1C14/1D14 hi = Y_START - 26` (full gate **0x00040101**), FE `HD_sync < x_end` invariant -> Lost CAMOUT_V -> S-Ele Refresh 4.8 fps stutter |
| `origin/main` `docs/evidence/0825-*` | 2026-12-01 | old a7 III VTOTAL lead from a third fork: superseded by our A3rL work |
| our `scripts_locales/sesion-29` | v21-v26, research_fullheight | baseline (not repeated here) |

## 2. Findings in detail

### 2.1 a6400 6K Full-Gate: pace evidence from a sister body [HW-a6400, medium]

- Timing. a6400 stock 4K24 pair (862, 1740) and PAL (827, 1740) (`og-4k-mode15-and-rsz-audit.md`) equal DrvSGC0
  `0xFC0A1120` = 862 x 3480: the sensor line equals the "cycle pair" line [I].
  - Patch B v3 scaled both to (731, 2052): DrvSGC0 `0x02DA1007` (731 x 4104), SGC1 `0xF3120220 = 0x02DA0803`.
  - The firmware itself derived SGC1 `0xF3120320/0420` = 4066 (QEMU) [O-a6400].
- Lines. 760 words: `DFE_70 0xFC0A7018 = 760 x (Y_SIZE + 48)`, the same register and rule as our mux0 total.
  FE half input 3096 (same as ours).
- Result `C0311` (E0896 section 2): rows 0..1829 show the full-height picture compressed 4016 -> 2160 (step 6888)
  from Y_START 30. Then 26 black rows (3402 lines = stock 3396 active), then the top repeats from row 1862 (3466 =
  stock DrvSGC1 count).
  - Upstream reads this as "the DFE line-count ceilings, not the pace". The ceilings are 32 words in DrvSGC1 /
    Ifmt0 / Ifmt1 / DFE_D6 / DFE_70, each a linear function of Y_SIZE and Y_START.
  - No 2/3 compression is reported at 731.
- What it means for us:
  - 1.040 w/clk (4.24 FE px/clk/half) through the same DFE mux/output blocks and the same FE did not show our
    2/3 effect, at least for the first 3396 lines.
  - Our break: D1/A1/A2 at 1.075 (4.38). AL test 24 PAL: 1.092.
  - If the a7 III limit is a generic DFE/FE rate, it lies in (1.040, 1.075].
- Why it may not transfer:
  - (a) The a7 III 4K is decoupled (sensor 525, re-read at P by the channel-1 generator `0xFC0A1520`, port 9). The
    a6400 4K appears sensor-locked (mult 1), so the a7 III-specific re-read engine may be what limits.
  - (b) One-frame evidence, written up by an AI-heavy pipeline; the v4 physical test is still pending.
- Cross-check of our v26 open items:
  - The a6400 mask-origin register (`0xFC0A1C14/1D14 hi`, the same DFE PD-row mask idea as our D14 rule) takes
    **0x00040101** at full gate. That equals our v26 candidate for the c = 0 term 8. This is weak support for trying
    0x00040101 first in the bracket (the a6400 rule differs: Y_START - 26).
  - Its 32-word list is a checklist for any a7 III full-height mode. A2/A3rL already move our equivalents (mux0
    total, of0 `0xFC0AD620/D62C/D314`, the ports at 4061). Before a full-width H98/H99 build, run a QEMU diff for
    any a7 III `0xFC0A12xx/13xx/1Cxx/1Dxx/1Exx` word still holding 3436/3437-family values in REC (the a6400 QEMU
    did not model these blocks; ours may not either).

### 2.2 Floor models and what tomorrow can and cannot tell (`models.py`)

Proven clean [HW]: A3rL P823 (760 w), stock 4K24 P836, stock 4K30 crop P800 (632 w, sensor H 440).
Broken [HW]: D1/A2 P707 (760 w).

| model | metric | proven clean | broken | physical idea |
|---|---|---|---|---|
| M1 period floor | P | 800 | 707 | transfer engine minimum period |
| M2 rate floor | W/P (words/clk) | 0.923 (a6400: 1.040) | 1.075 | port-9 read DMA / mux throughput (64-bit x 72 MHz = exactly 1.0 w/clk is a natural ceiling) |
| M3 FE-line blanking | floor(8P/3) - active(2W) | 674 | 365 | FE line generator needs a minimum blank (a6400 `HD_sync < x_end` class) |
| M4 ratio | P / sensor H | 1.568 | 1.347 | coupling between the write (sensor-paced) and read (P) sides; no buffer mechanism found [H, low] |
| M5 FE px rate | 3096/P per half | 3.76 (a6400: 4.24) | 4.38 | FE half pipeline throughput |

Tomorrow's points (`models_out.txt`):

| test | P | words/clk | sgc1 blank | P/Hs | M1 | M2 (a6400-calibrated) |
|---|---|---|---|---|---|---|
| P800 | 800 | 0.950 | 613 | 1.524 | clean | clean |
| P780 | 780 | 0.974 | 560 | 1.486 | ? | clean |
| P760 | 760 | 1.000 | 506 | 1.448 | ? | clean |
| T1 | 707 | 0.894 | 629 | 1.607 | **broken** | clean |
| T1b | 632 | 1.000 | 429 | 1.436 | **broken** | clean |

How to read the combinations:
- **T1 broken** -> M1 (period floor in (707, 800]). This is the only model that predicts it. The v26 narrow-line
  routes and C2 are dead at 24p.
- **T1 clean** -> M1 is dead as a width-independent floor. But T1 does *not* separate M2 from M4: the 4K30 crop runs
  its sensor at 440 (P/Hs 1.607, easier than stock 4K24).
- **T1b vs P760** (both exactly 1.000 w/clk):
  - both clean, or both broken: consistent with M2;
  - T1b broken while P760 clean: not M2. Either M3 (blank 429 < 506) or a period floor in (632, 760];
  - P760 broken while T1b clean: not M2. Either M3 inverted (no) or M4 (1.436 < 1.448 makes no sense)
    -> a width-dependent effect specific to 760-word lines (affine, M5-like).
- **All five clean** -> a7 III floor >= 1.0 w/clk, consistent with the a6400. Go to route R1 (full width, P739..731).
- Broken-clip measurement (no protocol change, analysis only):
  - Measure the live fraction per half, f = last live output row / 2160, as for D1.
  - D1/A2: f = 0.662 [HW]. AL test 24 PAL at the faster P696: 0.691 / 0.702 [AL].
  - If f stays near 2/3 at P760/P780, the break is the discrete 1.5x mode switch (v23 `a2_readout.md`: exact
    1.4993).
  - If f follows P (f ~ P/Pmin), it is a continuous overrun and one broken clip gives Pmin = P / f directly.
  - AL's larger fraction at a faster pace already argues against a continuous overrun.

### 2.3 Other items worth keeping

- **Guard bit persistence** (section 0 item 4). Our log line `guard=40+already` = pre-apply value 0x40. Address
  `0x6433CD5E` = AL `GUARD_VA` (`m3og_design.h:1197`). AL: "On both cameras the bit came back set after battery
  pulls while every other byte was stock" (README v18). The source of persistence is unknown (settings backup?).
- **FE horizontal sync invariant** (a6400 E0897/E0898, `og-4k-mode15-and-rsz-audit.md`).
  - The FE stage HD/VD sync positions (e.g. 1567/1549 against x_end 1583, in 2-px units) are generated by firmware
    from the input width.
  - A crop that leaves them beyond the line end gives Lost CAMOUT_V and S-Ele Refresh at a 5-frame cadence (4.8 fps
    stutter). Our Guard prevents the forced restart, not the stutter.
  - For v26 this means: the "HW2" class (1583/1567/1549) must move together, and the 20 unresolved FE u16 are
    exactly where a stutter would come from.
  - a6400 lesson: keeping FE `in_w` stock and cropping after the resizer (SyncRCCalc case byte) avoided it. That is
    our A3rL17/CalcRC route, but it does not reduce the transfer words.
- **ArcaneLantern test 24** (= our A1/A2 vertical set; PAL P696, 4061 lines, 1.092 w/clk, sgc1 blank 336): same
  signature (left stale, right repeats its top). Their 24p camera froze on movie entry, while our A1/A2/D1 did not
  freeze (Guard on; lead/list differences).
- **ArcaneLantern recorded-size route** (3456x2304 / 3840x2560):
  - It needs `libmpr.so` (size table 0x94f884/0x94f890, width compare 0x7bbf12) and, for 3840x2560, dmm.ko's frame
    table (5 frames in 48 MiB).
  - v18 on the PAL camera: Record hung on "Recovering data"; the 3840x2560 tests stood still. v19 is untested.
  - It changes nothing upstream of the FE, so **it cannot raise the height limit**. Its only gain is vertical detail
    (2560 rows instead of 2160).
  - The a6400 "Path A" gets the 3:2 display without any encoder change: keep 3840x2160 and rewrite the MP4 `tkhd` to
    the 3:2 (or 17:10) display size in libmpr (one relocation hook). That is worth porting later for automatic
    desqueeze of A3rL17 / P-mode clips (comfort, not height).
- **Memory**: the port block 0x324 is 0x1800000 B = 4139 lines of 6080 B [AL]. Full height (4061) fits; this is the
  absolute line cap for full-width modes.
- **Sensor**: full height is never the sensor's problem at 4K24 timing (4036 x 525 = 70.6 % of the frame). Stills-hi
  reads 4064 lines at 637 continuously.
  - This rests on QEMU (`0xFC0A1120 = 524/5719`) and AL's "about 25 ms" statement. **It has not been checked on our
    camera**: physical test X1 below does that for free.

## 3. Ranked routes to >= 98 % height at 23.976p (full-pixel)

Heights/widths are % of the 3:2 stills frame. Full-width height at the 0.983 cap per period: `fullwidth_pace_out.txt`.

### 3.1 Envelope check per route (`models_out.txt`; "in" = inside the proven-clean value on the a7 III)

| route | words/clk | sgc1 blank | P/Hs | M2 | M3 | M4 | M1 |
|---|---|---|---|---|---|---|---|
| FW full height P726 | 1.047 | 416 | 1.383 | ? (a6400 1.040 just below) | ? | ? | ? |
| FW H99 P731 | 1.040 | 429 | 1.392 | = a6400 | ? | ? | ? |
| FW H98 P739 | 1.028 | 450 | 1.408 | inside a6400 | ? | ? | ? |
| v26-W720 P726 | 0.992 | 498 | 1.383 | ? | ? | ? | ? |
| v26-W664 P726 | 0.915 | 614 | 1.383 | in | ? (= P800) | ? | ? |
| C2 C30-clone full height P726 | 0.871 | 680 | 1.650 | in | in | in | ? |
| S35 3:2 read crop P823 | 0.598 | 1210 | 1.568 | in | in | in | in |
| lower rate 21.2p P823 | 0.923 | 674 | 1.568 | in | in | in | in |

### 3.2 Ranking

| # | route | mechanism | evidence | expected h x w | risk | effort | gate |
|---|---|---|---|---|---|---|---|
| **R1** | **Full width, pace only: P739 / P735 / P731 (H98 / H98.6 / H99)** | v25-style vertical set (A2 family: rows +557..601, FE step ~6771-6860, D14 origin per rule, 3:2 RC via CalcRC immediates as in P760). No horizontal word changes | a6400 C0311 at 1.040 [HW-a6400]; D1 1.075 broken; v25 P760 (1.000) is the bridge | **98.0-99.1 % x 99.6 %** | D1 class (picture break, no freeze, err=0 restore); a7 III-specific re-read limit | low-medium: the generator already supports it (`rule_targets(R, {"ntsc": P})`); same QEMU gate as v25 | **P760 clean tomorrow** (+ T1b clean preferred). Build P750 (96.6 %) as the safety rung plus P739 and P731 |
| R2 | v25 winner as-is | proven pace rungs | tomorrow | P760 94.5 x 94.5 (3:2 RC), P780 92.7, P800 89.7 x 99.7 | known | none | tomorrow |
| R3 | C2: 4K30-crop clone at 24p, full height (sensor crop mode, H440) | stock-consistent narrow chain (sensor 0x18 + C30 lists/FE records) with A2-style vertical and 24p timing | every horizontal value is stock [O]; inside the proven envelope under M2/M3/M4 | 99.7 % x 82.8 % | Mode C class if any list is mixed; big build | very high | T1 clean |
| R4 | v26 read-side crop W720/696/664 at P726 | port-9 x/width crop, sensor unchanged | design ready, 20 FE u16 unresolved, FE sync invariant (2.3) | 99.7 x 94.4 / 91.2 / 87.0 | M4 untested (P/Hs 1.383 ~ D1); seam/stutter | high | T1 clean **and** P760/P780 result; ideally a read-crop pre-test at A3rL height and P707 (W632) to separate M2 from M4 |
| R5 | Lower frame rate, conform in post | longer frame, proven pace | sure under every model | 100 x 99.6 at 21.2 fps (P823), 22.3 (P780), 22.9 (P760) | non-standard rate; encoder/audio timing; frame-rate redesign (VMAX, timing ROM, encoder clock) | medium-high | none. Conform 22.93 -> 23.976 = +4.6 %, like the old film -> PAL 4.2 % speed-up |
| R6 | Sensor-locked 4K (mult 1, a6400 style): sensor H = P ~ 731, no channel-1 re-read | what the a6400 does | a6400 C0311; a7 III LV/stills-hi are mult 1 [O] | 99.1-99.7 x 99.6 | rolling shutter ~41 ms instead of ~29 ms; sensor timing registers (IMX410 HMAX/VMAX) are new territory | high | only if P760 breaks (a7 III re-read limit) and a6400 v4 passes physically |
| R7 | S35/APS-C 3:2 open gate (3936x2624, about 1.025x oversample) | read crop at a stock-like pace; window rows ~174..2800 | APS-C stills record 15/29 [O]; every model in envelope | 100 % of the APS-C height, 1.5x crop | new horizontal territory (as v26) | medium-high | none; a different product (not FF) |
| R8 | Blanking/overhead trims | cap 0.983 -> 0.99/1.0, fewer margin lines | FINDINGS 5 | +0.5-1.5 % | black level if OB cut | low | combine with R1 (e.g. P739 at cap 0.99 gives about 98.7 %) |
| R9 | Dual-channel transfer split | channel 2 for the right half | no stock template | 100 x 99.6 | very high | very high | park |

Rejected (reason):
- **ADC bit depth / packing**: the realtime 4K stream already uses the densest 8-px word (mux code 0x31, words =
  px/8) whatever the ADC depth. The 760 words are 6080 px at 8 bit-equivalent per px (6080 B/line), not 14-bit
  [O FINDINGS 2]. No denser code exists.
- **3:2 encode (3840x2560)**: post-FE only, no height gain (2.3). Use the `tkhd` DAR flag for convenience instead.
- **Stills-hi / LV / HFR / S&Q / HD as a source**: full height only at 1/3 width (records 22/24/27) or 1/3 x 1/3
  (HD). The full-width stills path goes to memory for offline processing, not through the realtime FE.
- **Sensor vertical k = 2 modes**: skipping/additive, soft (the owner rejected the FHD look).
- **DRAM bandwidth**: the 2/3 break is an exact-ratio signature, not random tearing. Full height adds about
  180 MB/s to streams of about 0.5 GB/s, and the a6400 ran more.
- **FE input height**: D2 obeyed step 6888 / FE in 4016 [HW]; the a6400 too [HW-a6400].
- **Transfer clock/lanes**: no field in any stock list [O FINDINGS 4].
- **Interleaving/alternate-field tricks**: temporal artefacts.

## 4. Physical tests that fit tomorrow (no new build, v25 pack as is)

**X1 - sensor row time (rolling shutter) check. Cheap; tests the most basic assumption.**
- Question. Every model assumes the sensor reads one row per 525 clk (7.29 us) in 4K24, independent of the transfer
  period. If instead the sensor were paced by the transfer (836 clk = 11.6 us), the 707 break could be the sensor's
  own row-time floor. Then no DFE/width route would help and R6/R1 would be pointless.
- How (pick one):
  - (a) **Flicker bands.** A plain wall lit only by a lamp that flickers on mains (non-flicker-free LED or
    fluorescent), manual exposure, shutter **1/1000**, 3 s per clip, tripod. Clips: stock 4K24, stock 4K30 (already
    in the 30p block: just add 3 s under the lamp), and the last clean P-mode (or A3rL17).
  - (b) Without such a lamp: a 3 s steady horizontal pan across a vertical pole or door edge in the same clips. The
    skew of the edge over the frame height, divided by its motion per frame, gives the readout time.
- Expected band period in output rows (bands come from 2 x mains frequency):

  | clip | sensor rows per output row | 120 Hz flicker (60 Hz mains) | 100 Hz (50 Hz mains) | if sensor slaved to P instead |
  |---|---|---|---|---|
  | stock 4K24 (H525) | 1.563 | **731** | **877** | 459 / 551 (P836) |
  | stock 4K30 crop (H440) | 1.306 | **1044** | **1253** | 574 / 689 (P800) |
  | A3rL17 (H525) | 1.648 | **694** | **832** | 442 / 531 (P823) |

- Pan readout time (full output height): stock 4K24 about 24.9 ms (3412 x 7.29 us); 4K30 about 17.3 ms; A3rL17
  about 26.0 ms. Slaved alternatives: 39.6 / 31.4 / 40.7 ms.
- Read: a band spacing or skew equal for stock and P-mode in sensor rows confirms the decoupled model. The 4K30/4K24
  ratio 525/440 = 1.19 calibrates the method.
- Cost: about 1 minute, no extra mod step, no risk.

**X2 - make every P/T clip measurable for the live fraction.** The protocol is a static tripod scene. Keep it, but
add 2 s of slow pan at the end of each P/T clip (before the 5 s flat surface). The stale and wrapped areas are then
unambiguous per half, and f can be measured to a few rows (section 2.2).

**X3 - keep T1 and T1b even if a P-mode breaks.** The LEEME already runs the 30p block after the 24p block; the
stopping rule only skips faster P modes. T1b is the only point at exactly 1.000 w/clk with a different width. With
P760 it separates M2 from M3. Do not drop it to save time.

**X4 - nothing new to load.** Every route above needs a new build (QEMU first). Do not add RAM writes to tomorrow's
session.

## 5. What to build after tomorrow (replaces the first branch of `v26_fullheight/DECISION_TREE.md` where noted)

| tomorrow | meaning | next build |
|---|---|---|
| all v25 clean, T1 + T1b clean | floor >= 1.0 w/clk on the a7 III (a6400-like) | **R1: P750 (96.6 %), P739 (98.0 %), P731 (99.1 %) at full width**, plus a QEMU check of the a6400 32-word list equivalents. If P731 is clean: P726 (99.7 %) |
| all v25 clean, T1 clean, T1b broken | M3 (blank) or a period floor in (632, 760] | R1 rungs P750 / P745 / P739 (blank 480 / 466 / 450); v26 only if R1 fails |
| P760 broken, P780 clean, T1 clean | a7 III re-read path weaker than the a6400 | R2 (P780, 92.7 %) now. For more: R3 (C2, robust) or R4 W696 after a read-crop pre-test; R6 if a6400 v4 passes |
| P780/P800 broken | floor near stock | A3rL17/P800 stays; R5 (lower rate) or R3 |
| T1 broken | period floor (M1) | 24p ceiling = v25 winner; 100 % only via R5 (or R6 if the floor belongs to the channel-1 generator) |

## 6. To watch upstream

- `bionz-x-research`: the a6400 Patch B v4 physical test (6K Full-Gate, 4090 lines at 731). A clean full-height
  a6400 clip would make R1 (and R6) much more likely.
- `arcane-kit`: v19 results (recorded 3:2 size). Not a height route, but they show whether 3840x2560 records.

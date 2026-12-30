# Open Gate on the a7 III (ILCE-7M3, FW 4.04): status and roadmap

Last updated: 2026-12-18 (session 29). This file is the single entry point for the Open Gate work: read it first,
then the files it links. Keep it current after every camera load or build round.

## 1. Goal and rules

- Goal: record 4K with more sensor height than stock, ideally the full 3:2 height, with clean image quality.
- The owner rejects line-skipped/binned readouts (Full HD open gate looks too soft). 4K full-pixel readout only.
- Binding rules (from `SIGUIENTE_SESION_OPENGATE.md` §3-4, `INICIO_A7III.md`, `bionz-x-research/AGENTS.md`):
  - Nothing touches the camera (USB, service mode, `run_a7m3_ram_test.py`, `leer_logs.py`, `/dev/mem`) without
    the owner's OK, command by command: show the command, say read/write, say what happens on failure, wait.
    The owner runs sudo commands (password, `YES`, battery, menus, clips).
  - Prohibited: bulk `/dev/mem` scans, installing the native USB debugger, flashing, USB mode changes, loading
    kernel modules, writing internal storage, copying .mod/addresses from other bodies, running Sony updaters.
  - SMOD mods may write fixed, pre-verified av-cam DRAM addresses via `/dev/mem` (single 4 KiB pages inside
    verified images, PA = VA - 0x60000000). Each camera load needs the owner's OK.
  - No commit/push/PR/issue unless asked. Do not modify inputs; results go to new folders. One QEMU at a time.
  - Owner-facing answers in Spanish; repo content in English (camera README `LEEME_FASE_D.txt` and
    `SUMMARY_ES.md` are the Spanish exceptions).
  - If anything fails: stop and explain; no retries with variants, never refresh hashes silently.
- Camera procedure lessons (all proven by mistakes):
  1. Pull the battery before `--check`/`--run`: the mod stays in RAM across power-off, and an old version blocks
     the new one.
  2. Run the commands from the pack folder of that version.
  3. Apply a mode only in stills mode: Mod Status OFF -> choose Mode -> Mod Status ON. Choosing a mode while ON
     writes nothing (`OG_CFG ... nothing_written`). OFF also only in stills.
  4. Read the log over USB (`sudo ~/.venvs/a7m3-usb/bin/python leer_logs.py <folder>`) before pulling the battery.
  5. Check the menu text, not the position (the mode list changes between versions).
  6. Keep DFE log = Off, Guard 0x40 = On, PAL B = Refuse, RC fit = Auto. NTSC (59.94 Hz) 4K 23.976p only.
  7. Name every clip with its mode; record the stock clip of the same scene in the same load.

## 2. Pipeline and established facts

- Sensor window -> DFE -> FE (Bayer vertical scaler, step Q12/4096) -> RC (resize/crop; CalcRC aspect case from
  the TBB byte at PA 0x035D6432: 0x14 = 16:9, 0x33 = 15:9, 0x0E = 3:2) -> encoder, always 3840x2160 16:9.
- Stock 4K24: sensor first row 373, 84.1 % of the stills height, 99.6 % of the width (measured against
  IMG07318.ARW, 6000x4000).
- Sensor block triple rule: `0x002C = 2*floor(first/164)`, `0x002E = 21 - 0x002C`, `0x0012 = 27 - 0x002C`,
  pre = first - 82*0x002C (kit `emu_m3og.py`, verified on stock columns).
- **Yellow/blue row lines: SOLVED (v23).** They come from the DFE phase-detect/defect row mask (4096-bit-per-row
  tables at 0x63E19024 / 0x63E1DAF8 / 0x63E1D270, copied to 0xFC0B3000.. and 0xFC0BB000..). The mask is placed in
  full-sensor coordinates by the high half of 0xFC0A1D14 / 0xFC0A2D14 (stock 324, static DFE list words at
  PA 0x03E16AEC / 0x03E17B68 = 0x01440101). Moving the window without moving the origin misplaces the mask.
  Correction rule: origin = 324 - S (S = effective row shift; A3r S = 78 -> 246 = 0x00F60101). Any new window
  position needs its own origin.
- **A2 full height: diagnosed (v23).** With the transfer pace of A2 (period 707 < stock 823), the hardware
  consumes rows 1.5x faster: picture ends near 2/3 height and wraps (D1 reproduced it). The FE step 6888 alone
  does not (D2: sy 0.843, content to about 87 %, then a black band). So the limit is the transfer pace: at
  23.976p with full-width (760-word) lines, 4061 lines would need period <= about 739.
- Known good envelope: period 823 with +148 rows (A3 family). Untested gap: periods 708-822.
- RC fit = Stock 16:9 gives back the stock field (v19); useless.
- Power-off does not clear the RAM mod; only a battery pull does.

## 3. Version history (camera-tested)

| version | key modes | camera result | files |
|---|---|---|---|
| v17-v21 | C, A1, A2, A3, A3p, B | A3 +148 rows works but has yellow lines; A2 full height broken (2/3 + wrap); B refused REC; A3p froze | `CAMERA_V21_RESULTS.md`, `lines/` |
| v22 | A3r (rule triple), A3s | A3r lines 0.61x of A3; A3s same as A3 | `CAMERA_V22_RESULTS.md`, `v22/` |
| **v23** | A3r, **A3rL**, D1, D2, Probe | **A3rL: no lines** (Cb row HF 0.037 = stock), geometry sx 1.020 / sy 0.956; D1 = pace triggers the A2 break; D2 = FE step does not; all restores err=0 | `CAMERA_V23_RESULTS.md`, `v23/`, pack `packs/a7m3-fw404-opengate-v23` |

v23 clips: `~/Desktop/Test` (C0107 stock, C0108 A3r, C0109 A3rL, C0110 D1, C0111 D2) and `~/Desktop/TEST 2`
(C0116 stock, C0117 A3rL, IMG07318.ARW stills reference). Log: `packs/a7m3-fw404-opengate-v23/recibo-v23/`.
Measurements: `packs/a7m3-fw404-opengate-v23/medida-v23/` (rowhf.py from medida-v22; SIFT scripts were in the
session scratchpad, re-create from the description in CAMERA_V23_RESULTS.md if lost).

Current best mode (2026-12-18, v24): **A3rL17** = 4K 23.976p, 87.9 % height x 99.6 % width (stock width), no lines; desqueeze vertically x1.0458 (17:10). Previous best: **A3rL** = 4K 23.976p, 87.8 % of the sensor height, 97.6 % of the width, no lines. Output is a
15:9 field squeezed into 16:9: stretch vertically by 106.65 % in post (3840x2304).

## 4. In progress

**v24** (build running 2026-12-18, background agent; outputs `scripts_locales/sesion-29/v24/`,
`packs/a7m3-fw404-opengate-v24/`, QEMU card `~/a7m3-media/sd32-v24.img`):
- New mode A3rL17 = A3rL + CalcRC 15:9 case immediates changed to 17:10 (PA 0x035D649A `movs r7,#0xF` 0x0F->0x11,
  PA 0x035D649C `movs r1,#9` 0x09->0x0A). Goal: recover the 2 % side crop (predicted ~99.4 % width, same height).
- Risk: these are instruction bytes and the writer does not maintain the av-cam I-cache. Worst acceptable case:
  camera ignores it and the clip equals A3rL. The agent must stop with NO-GO if a crash cannot be excluded.
- Menu: Off | A3r rule triple | A3rL mask 246 | A3rL17 mask 246 17:10 | Probe read-only.
- Camera protocol: stock, A3rL, A3rL17 x2, log read, then confirmation of A3rL vs stock in low light/high ISO,
  bright outdoor with sky, saturated colours, S-Log (if used), final log read.
- Before giving the owner commands: verify pack hashes, menu strings in the .mod, target/stock bytes in
  av-cam.bin, QEMU results and the LEEME, as done for v23.

**v25 desk draft (2026-12-18):** `v25/DESIGN_DRAFT.md` (desk only, not yet verified/QEMU). Proposed modes on the A3rL
base: P800 (+252 rows, 15:9, about 89.7 % h x 99.7 % w), P780 (+344, 3:2 RC, about 92.7 % x 92.7 %), P760 (+416,
3:2 RC, about 94.5 % x 94.5 %). Key finding [H]: the limit reduces to 760/P words per clock (823 = 0.923 good,
707 = 1.075 broken); floor likely between 760 and 800. Full height needs P <= 726 with full-width lines, below one
word per clock: unlikely. Alternative (section 7): narrower lines (about 726 words, about 95 % width) to reach full
height. Needs owner decision on the width/height trade-off before building.

Owner decision 2026-12-18: build v25 with all three modes (P800, P780, P760) and A3rL as control; test v24 first. A desk research agent is looking for other routes to 100 % at 24p (bit depth, transfer clock/lanes, narrower lines, blanking): `research_fullheight/FINDINGS.md`. Owner guide image: `guia_opengate.jpg`.

**Full-height research (2026-12-18, desk only):** `research_fullheight/FINDINGS.md`. ADC bit depth is NOT a lever
(4K already uses the dense mux code 0x31, 8 px/word; words = px/8). No faster transfer clock/lane config in stock
(all 8 transfer lists identical except period/lines/lead). Best route: narrower lines at full height
(100 % h x 87-94 % w) but only if the 707 break is a rate limit, not a minimum period. Decisive single-variable test
T1 on the stock 4K29.97p crop mode (632-word lines): period 707 = 0.894 words/clk (below proven 0.923). Words
(stock verified 2026-12-18): PA 0x03E1E63C 0x031F0B26 -> 0x02C20B26, PA 0x03E1E644 0x257 -> 0x1FA, PA 0x03E211D4
0x320 -> 0x2C3; optional T1b P632: 0x02770B26 / 0x1AF / 0x278. Runtime twins of the H2 row and derived byte still to
be found in QEMU. T1 clean -> rate limit -> narrow full-height mode; T1 broken (2/3) -> minimum period -> 100 % needs
a lower frame rate.

**v24 built and QEMU-validated (2026-12-18):** pack `packs/a7m3-fw404-opengate-v24` (MLV2.TAR 5a508f54...,
libJit.so 3f2186d5..., OpenGate7M3.mod 7bd7ea6e...; verified by the main session: hashes, runner pins, menu strings
"A3rL17 246 17:10", stock bytes 06 23 0f 27 09 21 at PA 0x035D6498). QEMU: A3rL17 apply/REC/restore PASS with 17:10
in CalcRC; A3rL control units/RC identical to v23 (its gate failed only on QEMU timing); Probe PASS. Log line adds
`code_units=2 icache=unverified`. Predicted SIFT: applied sx ~1.000 / sy ~0.956; ignored = A3rL; torn 17:9 sy ~1.06.
LEEME reordered by the main session so the A3rL confirmation block runs BEFORE A3rL17 (stale I-cache could
reframe later A3rL clips). Details: `v24/QEMU_V24_RESULTS.md`, `v24/DESIGN.md`.

## 5. Roadmap

1. **v24 camera load** -> A3rL17 result + A3rL confirmation under varied conditions. Outcome: a usable
   "partial open gate" mode (about 88 % height, about 99 % width if 17:10 works).
2. **v25: find the transfer-pace floor** (agreed with the owner 2026-12-18). Modes on the A3rL base with more rows
   and faster pace, e.g. periods 800 / 780 / 760, each with the matching window start, triple, FE step, transfer
   lines, lead/H2 timing and **its own mask origin** (origin = 324 - S). Rough expectation: about 90-92 % height
   at about 790, about 93-95 % at about 760; 100 % would need about 739, close to the failing 707. Design on the
   desk and in QEMU first; D1 at 707 broke the picture but did not freeze, so intermediate paces are a moderate
   risk. Watch the FE step envelope (6072 proven; 6144 unproven edge) and the mask length (4096 rows).
3. **Last resort for 100 % height in 4K:** lower frame rate (about 21 fps) to give the transfer more time per
   frame. Non-standard rate, delicate timing change; only if v25 falls short and the owner prefers full height
   over exact 24p.
4. Later: other frame rates and PAL 25p (A3rL is NTSC-only), live-view behaviour check, desqueeze in live view
   (`LiveViewDesqueeze.mod`).
- Mod compatibility (owner asked 2026-12-18, deferred until full open gate): `Cine422.mod` (bitrate/4:2:2) and
  `Arrivederci.mod` (the owner's "ARRI Color") ship in the same MLV2.TAR. Check their write sites against Open
  Gate's units for overlap, then test one combined clip.
- Rejected: Full HD line-skipping open gate (owner: too soft); RC fit Stock 16:9 (stock field);
  permanent install (would need internal storage writes: prohibited). The mod is loaded into RAM over USB per
  battery load, by design.

## 6. Environment

- QEMU sony-a7m3: `~/sony-a6400-qemu-11.1.3/build/qemu-system-arm`, runs in `~/a7m3-runs/`, TCG trace plugin
  `~/a7m3-runs/libtcg_trace.dylib`; the slow-setup 4K procedure (`lines/runmode3.sh`, `setup4k_slow.sh`,
  `wiz_slow.sh`; v23 runners `v23/runmode_v23.sh`, `runoff_v23.sh`). After REC the MENU key is often not accepted
  in QEMU: validate restore in restore-only runs. Gate: `v23/qemu_gate_aligned_v23.py`
  (`f3115810` toggles 0/3 in stock: noise).
- Python with USB, OpenCV, Unicorn: `~/.venvs/a7m3-usb`.
- Mod source: `a7m3-opengate-lab/mods/opengate_7m3/opengate_7m3.c` (uncommitted v23/v24 edits; snapshots in
  `v23/v22_source_snapshot`, `v24/v23_source_snapshot`).
- av-cam.bin sha256 `e1b0f84e8323005a34b43de6dd0083fca712d2c654f0d9716512e0a54631bbe7`;
  file offset = VA - 0x635C6000 = PA - 0x035C6000.
- Camera commands (from the pack folder): `~/.venvs/a7m3-usb/bin/python run_a7m3_ram_test.py --check` (read only),
  `sudo ~/.venvs/a7m3-usb/bin/python run_a7m3_ram_test.py --run` (RAM write, type YES, expect 49/49),
  `sudo ~/.venvs/a7m3-usb/bin/python leer_logs.py <folder>` (read only).

## v25 build and v26 research (2026-12-18)

**v25 pack** `packs/a7m3-fw404-opengate-v25/` (built and QEMU-validated; not yet on the camera):
- MLV2.TAR f17a2ad65ac6dcdfa771d6b669e5bf5946e00e718f8e724c03bc7789c13261a0 (1013760 B, `--run` uploads 50/50);
  libJit.so f2161a6ed2c9f1638667655867926edb561b385198f5afd4a9e105020ba60996; OpenGate7M3.mod 41a79315…; tbl=4475ea5768473617.
- Only OpenGate7M3.mod differs from v24 (the other 12 TAR members are byte-identical).
- New "Pace test" item on menu page 1 (page 2 is unreachable with buttons; PAL B and RC fit moved there at defaults).
  Mode and Pace test are mutually exclusive (`st=refused_two_selections`).
- Modes: P800 (89.7 % h, stock 15:9 RC), P780 (92.7 %, 16:10 body patch), P760 (94.5 %, 11:7 body patch),
  T1/T1b (stock 4K30 crop, pace only: P707 / P632). All: apply st=ok, REC ok, restore err=0 in QEMU.
  A3rL17 control identical to v24. Stock bytes of the T1 sites and the CalcRC bytes re-checked against av-cam.bin.
- QEMU findings: the firmware does not clamp the period (sgc1 hi = 2133*P/800); 0xF3021548 = 0x6666 for P780/P760
  (meaning unknown). Details: `scripts_locales/sesion-29/v25/QEMU_V25_RESULTS.md`.

**v26 research** `scripts_locales/sesion-29/v26_fullheight/` (DESIGN.md, DECISION_TREE.md):
- 100 % height is plausible only if T1 is clean (rate limit, not a period floor).
- Design: crop at the port-9 read DMA, P726, 4061 lines: W720 99.7 % h x 94.4 % w, W696 x 91.2 %, W664 x 87.0 %.
- Open before a build: 20 unresolved FE u16 values, read/write side of mux/of0/l54, s92 block, FitAspect width,
  D14 origin candidates (0x00040101 / 0x00000101, bracket on camera).
- T1 broken: the best clean v25 P-mode is the ceiling at 24p.

## Desk studies and v26 pack (2026-12-19)

- **a6400 evidence** (upstream `docs/avcam-map/og-6k-vmax-spec.md`): 760-word lines ran at 731 clk/line on an a6400. It was clamped only by 32 stock DFE line-count words. The v26 QEMU audit shows all 166 words of that family follow our row count.
- **Guard 0x40** is persistently set on this body (`guard=40+already` in every v2x log). A lost sync therefore stutters instead of restarting.
- **T1 reinterpretation:** stock 4K30 uses shorter sensor lines. "T1 clean" only means "the period alone is not the limit". It does not validate narrow-line (W) modes. T1b and P760 (both 1.000 words/clk) are the discriminating pair.
- **Probabilities (limit model):**

  | mode | P(clean) |
  |---|---|
  | P800 | ~85 % |
  | P780 | ~65 % |
  | P760 | ~45 % |
  | T1 | ~65 % |
  | T1b | ~25–30 % |

- **v26 pack** `packs/a7m3-fw404-opengate-v26/`:
  - Hashes: MLV2.TAR `97a7967d…`, libJit.so `475a04d1…`, .mod `b276998d…`, tbl `44d34e4115ae650a`.
  - Full-width R rungs. All five passed QEMU: apply st=ok, REC with 0 exceptions, restore err=0.

    | rung | period | lines | height |
    |---|---|---|---|
    | R750 | P750 | 3933 | 96.4 % |
    | R739 | P739 | 3993 | 97.9 % |
    | R731 | P731 | 4037 | 99.0 % |
    | R726 | P726 | 4061 | 99.6 % |
    | R739m | P739 | 3993 | 97.9 % (mask origin 34) |

  - The A3rL17 control is identical to v25.
  - I verified independently: SHA256SUMS, the runner (pins only), the TAR (only the .mod differs), the menu strings and the CalcRC stock bytes.
  - **T2 is dropped:** FHD 24p uses list 0x63E1C230 (P910, 1154 lines), not the P880 list. The retarget is in `v26/DESIGN.md` §4.
  - W modes are deferred to v27. They are only needed if T1/T1b come out clean and P760 breaks.
- **Camera protocol for 2026-12-19:** `PRUEBAS_MANANA_2026-12-19.md`. It reorders v25 (30p block before the P modes, T1b last) and loads v26 only if P760 is clean.

## Camera results 2026-12-19 (v25 + v26) — R726 works

- **v25** (Desktop/TEST, C0155..C0162): stock24, A3rL17, stock30 ok. T1 (C0158) and T1b (C0162) BROKEN, with the D1-style 2/3 wrap. P800, P780 and P760 (C0159..C0161) are clean. Log recibo-v25-a/b: all applies st=ok, all restores err=0.
- **v26** (Desktop/TEST 2, C0163..C0169: stock, A3rL17, R750, R739, R739m, R731, R726): every rung is clean, with no wrap at any timestamp.
  - **R739m (mask origin 34) shows strong yellow PD row lines** (Cb row high-pass 2.84 vs 0.003). The term-8 origin (R739, 0x00040101 family) is correct.
  - Correction: there is no bottom-row PD residual. Measured in 128-row bands, R726 row high-pass is 0.002-0.038, the same as stock (0.001-0.041). An earlier note claiming a residual in the bottom ~15 rows was wrong.
- **Coverage vs the 3:2 stills photo (SIFT, IMG07324):**

  | clip | width | height |
  |---|---|---|
  | stock 4K24 | 99.7 % | 84.2 % |
  | A3rL17 | 99.5 % | 87.8 % |
  | R750 | 99.1 % | 96.7 % |
  | R739 | 98.1 % | 98.0 % |
  | R731 | 99.4 % | 99.5 % |
  | **R726** | **99.9 %** | **99.8 %** |

  **R726 = full open gate at 4K 23.976p.** The output is 3:2 squeezed into 3840x2160; desqueeze vertically by 1.185 (or horizontally by 0.844).
- **Limit:** full-width 760-word lines are clean at P726. T1/T1b break at P707/P632 on narrow lines. A2 at P707 broke. So the break lies between P707 and P726.
- **Open:**
  - Done: recibo-v26-c shows `restore mode=R726 units restored=209 err=0`, `st=off`.
  - Long-take thermal and stability test.
  - Real-scene check.
  - Done in v27 (below): R726 packaged as the default mode.

## v27 pack (2026-12-19): clean menu, R726 default

- Pack `packs/a7m3-fw404-opengate-v27/`. Only the menu and mode set change; R726, R731, R739 and A3rL17 write byte-identical units to v26 (identity_v27.txt PASS; same store sequences on the ARM emulator; QEMU word and register tables equal to v26).
- Menu page 1: Mod Status, Mode (OpenGate R726 3:2 | R731 3:2 | R739 3:2 | A3rL17 17:10 | Probe read-only; default R726), Guard 0x40, DFE log, PAL B. RC fit on page 2. Removed: Full height, T2, R750, R739m, P/T pace modes.
- Hashes: MLV2.TAR 1003520 bytes cb08612f...3369, libJit.so 3ff673ed...726f, OpenGate7M3.mod 2ce1ae47...e7be, writer table 95c68890281ff8ac. Upload is 49/49 chunks.
- QEMU (v27/QEMU_V27_RESULTS.md): every mode apply st=ok, 4K24 REC 0 exceptions, restore err=0, words stock after OFF. Probe writes nothing.
- Not yet verified on the camera. First-load protocol: stock 10 s, R726 10 s, R726 5 min, then `leer_logs.py recibo-v27-a`.

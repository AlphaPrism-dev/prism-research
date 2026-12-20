# Open Gate on the ILCE-7M3 (a7 III, FW 4.04): research hub

Status (2026-12-19): **full open gate works on the camera.** Mode `R726` records 4K 23.976p with a full-pixel
readout of 99.9 % of the width and 99.8 % of the height of the 3:2 stills frame, squeezed into a 3840x2160 file,
with no row lines and no wrap (v26 pack, camera test of 2026-12-19). The v27 pack packages R726 as the default of a
clean daily-use menu; v27 writes byte-identical units to v26 and passed QEMU, but **has not been loaded on the
camera yet**.

This page is the entry point. It summarizes the goal, the pipeline, every version from v17 to v27, the failures and
retracted claims, the safety rules, the recommended configuration and the desqueeze. The per-version research notes
are copied verbatim (paths sanitized) under [`session-28/`](session-28/) and [`session-29/`](session-29/); the
[index](#index-of-copied-research-notes) lists them all. Camera instructions: [CAMERA_USAGE.md](CAMERA_USAGE.md).
The earlier offline analysis of the third-party kit is [../ILCE_7M3_OPENGATE_V17_ANALYSIS.md](../ILCE_7M3_OPENGATE_V17_ANALYSIS.md).

Labels follow the repository convention: **[O]** observed, **[E]** emulated (Unicorn / QEMU `sony-a7m3`, says nothing
about hardware), **[H]** hardware (owner's camera), **[I]** inferred, **[A]** assumed.

Path placeholders: `<A7III>` is the owner's working folder that contains this repository checkout
(`a7m3-opengate-lab`), the camera packs (`<A7III>/packs/...`) and the session notes
(`<A7III>/scripts_locales/sesion-NN/`, outside the repository). `~` is the owner's home directory.

---

## 1. Goal

- Record **4K 23.976p** (XAVC S, NTSC 59.94 Hz system) with a **full-pixel readout** (no line skipping, no binning)
  that covers the **full 3:2 sensor height** (6000x4000 stills frame), i.e. a true open gate for anamorphic and
  vertical reframing work.
- The output container stays **3840x2160**: the encoder path is fixed at 16:9, so the taller field is squeezed
  vertically and restored in post ([section 8](#8-desqueeze)).
- Rejected as goals: line-skipped/binned Full HD open gate (too soft for the owner), 1080/60 oversampling paths,
  any permanent install (would need internal storage writes, which are prohibited).

Stock 4K24 reads sensor rows from first row 373: **84.1-84.2 % of the stills height**, 99.6-99.7 % of the width
[H, SIFT against IMG07318/IMG07324].

## 2. Pipeline

```
sensor window (IMX, SLVS-EC) -> DFE (sensor front end, transfer lists, PD/defect row mask)
  -> FE (Bayer vertical scaler, step in Q12/4096)
  -> RC (resize/crop; CalcRC aspect case from the TBB byte at PA 0x035D6432:
         0x14 = 16:9 (stock), 0x33 = 15:9, 0x0E = 3:2)
  -> encoder, always 3840x2160 16:9
```

Established facts [H + E]:

- The sensor block triple rule: `0x002C = 2*floor(first/164)`, `0x002E = 21 - 0x002C`, `0x0012 = 27 - 0x002C`,
  pre-scan `= first - 82*0x002C`.
- Adding sensor rows is not enough: the RC aspect case inscribes 16:9 again unless the TBB byte selects a taller
  case (v19/v21: A3 with the stock 16:9 case recorded the stock field, SIFT `sx = sy = 1.000`).
- The **DFE phase-detect (PD) / defect row mask** (4096-bit-per-row tables at `0x63E19024` / `0x63E1DAF8` /
  `0x63E1D270`) is placed in full-sensor coordinates by the high half of `0xFC0A1D14` / `0xFC0A2D14` (stock 324,
  static DFE list words at PA `0x03E16AEC` / `0x03E17B68` = `0x01440101`). Moving the window without moving the
  origin produces **yellow/blue row lines**. Correction rule: `origin = 324 - S` (S = effective row shift).
- The **transfer pace** limits the height: with full-width 760-word lines, the period must stay at or above a floor
  that lies **between 707 and 726** clocks per line (P726 clean with 4061 lines; P707 breaks with the 2/3 wrap).
- Guard `0x40` is persistently set on this body (`guard=40+already` in every log): a lost sync stutters instead of
  restarting.
- The mod lives only in RAM, loaded over USB per battery load; power-off does not clear it, a battery pull does.

## 3. Timeline v17 -> v27

| version | date | what it tried | QEMU / emulation | camera [H] |
|---|---|---|---|---|
| v17 | 2026-12-08 | Offline audit of the third-party "ArcaneLantern" Kit 2 v17 open-gate tests 22-27; first `OpenGate7M3.mod` (Probe, DFE log) and `LiveViewDesqueeze.mod` | Unicorn + QEMU: tests apply, geometry chain programmed [E] | A1 (kit test 24): picture truncated at ~69 % of the rows (clip C0023); turning A1 OFF in movie mode was followed by a camera restart -> rule "apply and OFF only in stills" |
| v19 | session 28 | Modes C (test 22 crop), A1, A3 (+148 rows, period 823), B (3456x2304), Probe | Phase C: all apply; B gives 3456x2304 OPEN/AVC; stock QEMU crashes at REC on the known S-Ele NULL (no guard); no clip files in QEMU (codec HLE) | Probe OK (49/49 upload, `nothing_written`). **Mode C: garbage** (static diagonal stripes, no scene) -> stop criterion. A3 (C0108) recorded the stock field plus yellow lines (understood only in v21). Dev `tbb[0]` patch: a 1.185x digital crop, not open gate |
| v20 | - | Menu decided by v19: C removed, A1 -> A2 (A1 + `0xFC0A1524` lead fix 635 -> 506), A3p (+244 rows, period 801) | Unicorn | not loaded by itself |
| v21 | 2026-12-16 | `RC fit` item: CalcRC TBB byte per mode (A2 -> 3:2, A3/A3p -> 15:9) | QEMU predicted A3+15:9 `sx 1.022 / sy 0.958`, A2 = full 3:2 | **A3 + 15:9: +4.4 % vertical field (sx 1.021, sy 0.957) but dense yellow/blue row lines.** **A2: full height squeezed into the top ~2/3, bottom 1/3 wraps.** B: REC refused. A3p: live view frozen, battery pull |
| v22 | 2026-12-17 | A3r (A3 with the rule triple 2/19/25), A3s (+88 rows, stock triple) | QEMU apply/restore OK; first A3s OFF abandoned (QEMU menu timing) | A3r lines at 0.61x of A3; A3s = A3 amplitude. All applies `st=ok`, restores `err=0` |
| v23 | 2026-12-18 | **A3rL** (A3r + PD mask origin 324 -> 246), D1 (A3s at the A2 pace 707), D2 (A3s with FE step 6888) | Strict gate: D2 FAIL (47 PAs, explained: FE-step consequences + timing), A3r control FAIL on timing only | **A3rL: no lines** (Cb row HF 0.037 = stock), 87.8 % h x 97.6 % w. D1 reproduces the A2 2/3 wrap -> the pace is the trigger. D2 (FE step alone) does not |
| v24 | 2026-12-18 | **A3rL17**: CalcRC 15:9 case immediates patched to 17:10 (two av-cam code bytes, I-cache not maintained) | A3rL17 PASS; A3rL control gate FAIL on QEMU timing | **A3rL17 works: stock width (99.5 %) + 87.8 % height, no lines.** First "best mode" |
| v25 | 2026-12-18/19 | Pace floor: P800 / P780 / P760 (full-width lines) and T1 (P707) / T1b (P632) on the stock 4K30 crop lines; new "Pace test" item | All modes apply `st=ok`, REC OK, restore `err=0`; first build put Pace test on page 2, unreachable with the buttons ("wrong mode selected" runs) | stock24, A3rL17, stock30 OK. **P800 / P780 / P760 clean. T1 (P707) and T1b (P632) broken with the D1-style 2/3 wrap.** All applies `st=ok`, all restores `err=0` |
| v26 | 2026-12-19 | Full-width height rungs R750 / R739 / R731 / R726 (period, lines, lead/H2 timing, own mask origin), R739m (alternative origin), T2 (FHD pace test) | All five rungs: apply `st=ok`, REC 0 exceptions, restore `err=0`. T2 dropped: FHD 24p uses another transfer list | **Every rung clean, no wrap.** R739m: strong yellow PD row lines. **R726 = 99.9 % w x 99.8 % h.** Restore `units restored=209 err=0`, `st=off` |
| v27 | 2026-12-19 | Daily-use menu, R726 default; R731/R739/A3rL17 kept; Full height, T2, R750, R739m and P/T modes removed | Writes byte-identical to v26; every mode apply `st=ok`, REC 0 exceptions, restore `err=0`, words stock after OFF; Probe writes nothing | **Not yet loaded on the camera** |

Pack folders: `<A7III>/packs/a7m3-fw404-opengate-v19` ... `-v27`. Per-version notes:
[v22](session-29/v22/), [v23](session-29/v23/), [v24](session-29/v24/), [v25](session-29/v25/),
[v26](session-29/v26/), [v27](session-29/v27/); camera reports
[v19](session-28/FASE_D_RESULTS.md), [v21](session-29/CAMERA_V21_RESULTS.md),
[v22](session-29/CAMERA_V22_RESULTS.md), [v23 and v24](session-29/CAMERA_V23_RESULTS.md); the v25/v26 camera
results are in [OPENGATE_STATUS_AND_ROADMAP.md](session-29/OPENGATE_STATUS_AND_ROADMAP.md) (last two sections).

## 4. Results

### 4.1 Coverage against the 3:2 stills frame (v25/v26 load of 2026-12-19, SIFT affine vs IMG07324) [H]

| clip | mode | period / lines | width | height | row lines | wrap |
|---|---|---|---|---|---|---|
| stock 4K24 | - | 836 (stock) | 99.7 % | 84.2 % | no | no |
| A3rL17 | v24 | 823 | 99.5 % | 87.8 % | no | no |
| R750 | v26 | P750 / 3933 | 99.1 % | 96.7 % | no | no |
| R739 | v26 | P739 / 3993 | 98.1 % | 98.0 % | no | no |
| R739m | v26 | P739 / 3993, origin 34 | 98.2 % | 98.3 % | **strong yellow PD lines** (Cb row high-pass 2.84 vs 0.003) | no |
| R731 | v26 | P731 / 4037 | 99.4 % | 99.5 % | no | no |
| **R726** | v26 / v27 | P726 / 4061 | **99.9 %** | **99.8 %** | no (128-row bands 0.002-0.038 vs stock 0.001-0.041) | no |

### 4.2 Pace floor (v23 + v25 + v26) [H]

| mode | line width | period | words/clk | result |
|---|---|---|---|---|
| stock / A3 family | 760 words | 823-836 | <= 0.92 | clean |
| P800 / P780 / P760 | 760 | 800 / 780 / 760 | up to 1.00 | clean |
| R750 / R739 / R731 / R726 | 760 | 750-726 | up to 1.05 | clean |
| A2, D1 | 760 | 707 | 1.075 | broken: content ends near 2/3 height, wraps |
| T1 / T1b | 632 (stock 4K30 crop) | 707 / 632 | 0.89 / 1.00 | broken: same 2/3 wrap |

The break lies between P707 and P726 for full-width lines. T1/T1b show that narrow lines at a short period also
break, so the "rate only" model (words per clock) does not hold on its own; a minimum period near 707-726 is the
simplest reading [I].

### 4.3 Earlier partial-height modes [H]

| mode | width | height | squeeze | note |
|---|---|---|---|---|
| A3 + 15:9 (v21) | as A3rL (SIFT vs stock sx 1.021) | as A3rL (sy 0.957) | 15:9 in 16:9 | yellow/blue lines (PD mask origin) |
| A3r (v22) | as A3 (sx 1.021) | as A3 (sy 0.958) | 15:9 | lines at 0.61x |
| A3rL (v23) | 97.6 % | 87.8 % | 15:9 (stretch V 1.0665) | clean |
| A3rL17 (v24) | 99.5-99.6 % | 87.8-87.9 % | 17:10 (stretch V 1.0458) | clean |

## 5. Errors, dead ends and retracted claims

Kept on purpose: every item cost a camera load or a build round.

### 5.1 Image failures on the camera [H]

- **Mode C (kit test 22) gave garbage** (v19, C0084): static diagonal stripes, no scene. Cause [E + static]: the
  sensor is switched to the crop readout mode while line timing and transfer pacing stay at 4K24 values, so no valid
  frame reaches the consumer ([QEMU_MMIO_RESULTS.md](session-29/QEMU_MMIO_RESULTS.md),
  [static/cbreak.md](session-29/static/cbreak.md)). Mode C was removed in v20.
- **A1 truncated at ~69 %** (C0023) and **A2 squeezed into the top 2/3 with a wrapped bottom third** (v21, C0111):
  the hardware consumes rows 1.5x faster at period 707. D1 (v23) reproduced it with the pace alone; D2 (FE step
  alone) did not. Same signature later for **T1 (P707) and T1b (P632)** in v25.
- **A3 / A3 + 15:9 yellow/blue row lines** (v19 C0108, v21 C0114): the PD row mask stayed at the stock origin after
  the window moved. Solved by A3rL (origin 246) in v23.
- **R739m (v26, origin 34): strong yellow PD row lines.** The alternative origin term (c = 0 family with origin 34)
  is wrong; the term-8 origin (`0x00040101` family, used by R739/R731/R726) is correct.
- **B (3456x2304): REC refused** (v21). **A3p (+244 rows, period 801): live view frozen**, battery pull (v21).
- RC fit = Stock 16:9 gives back the stock field (v19): useless as a mode.

### 5.2 Rejected routes

- **Full HD line-skipping open gate:** rejected by the owner as too soft.
- **1080/60 oversampling:** rejected (same reason; not a full-pixel 4K readout).
- **Lower frame rate (~21 fps) for full height:** kept only as a last resort; not needed after R726.
- **Narrow-line W modes (v26_fullheight design):** deferred, then unnecessary after R726.
- **T2 (FHD pace test):** dropped before the camera because FHD 24p uses transfer list `0x63E1C230` (P910, 1154
  lines), not the list T2 patched ([v26/DESIGN.md](session-29/v26/DESIGN.md) section 4).
- **Cine422.mod / Arrivederci.mod coexistence:** deferred until full open gate is settled; their write sites must
  be checked against Open Gate's units before a combined clip.
- ADC bit depth and alternative transfer clocks/lanes are not levers (4K already uses the dense mux code; all 8
  stock transfer lists are identical except period/lines/lead) ([research_fullheight/FINDINGS.md](session-29/research_fullheight/FINDINGS.md)).

### 5.3 Retracted or corrected claims

- **"Bottom-row PD residual" in R726 (retracted).** An early note claimed a PD-line residual in the bottom ~15 rows.
  Measured in 128-row bands, R726 row high-pass is 0.002-0.038, the same as stock (0.001-0.041). There is no residual.
- **"The CalcRC 15:9 byte does not change the field on hardware" (v21 second load, retracted).** The log showed that
  nothing had been applied (the mode was selected while the mod was ON). The A/B was invalid, not negative. The third
  load confirmed the byte works (sx 1.021 / sy 0.957).
- **"The 15:9 byte causes the yellow lines" (retracted).** v19 A3 (stock 16:9 RC) already had the same lines; the
  lines come from the +148-row DFE programming (PD mask origin), not from the byte.
- **"T1 clean would validate narrow full-height lines" (reinterpreted before the test).** Stock 4K30 uses shorter
  lines, so T1 only tests the period; T1b and P760 (both 1.000 words/clk) were the discriminating pair.
- **"Window-start-relative PD mask indexing" (refuted,** [v23/inv/clip_template.md](session-29/v23/inv/clip_template.md)).
- The a6400 OpenGateA1 libmpr hooks (different body, earlier work) targeted unreachable functions; not reused here.

### 5.4 Procedure mistakes (camera sessions) [H]

- **Battery not pulled before a new upload** (v22): the camera still had v21 in RAM, so the first v22 upload went
  unused. Rule: pull the battery before `--check` / `--run`.
- **Mode selected while the mod was ON** (v21 second load, v22 first toggles): selection alone writes nothing
  (`OG_CFG ... nothing_written`); clips recorded then were stock.
- **Battery pulled before the log was read** (v21 first load): the applied state of those clips stayed unconfirmed.
- **Mislabelled clip** (v24 C0126, labelled "nothing"): its geometry was A3rL17's and the log confirmed an A3rL17
  ON. Always name clips by mode and confirm with the log.
- **`leer_logs.py` run from the wrong folder** (2026-12-19): the receipt did not land in the version's pack folder
  (the v26 pack holds only `recibo-v26-b` / `recibo-v26-c`). Rule: run every command from the version's pack folder.
- **Log read with the mode still applied** (2026-12-19, `recibo-v26-b`): the log ends with `apply mode=R726 ...
  st=ok` and no restore line. The restore was confirmed only by the later read `recibo-v26-c`
  (`restore mode=R726 units restored=209 stock=0 skipped=0 err=0`, `st=off`). Rule: stills, Mod Status OFF, then
  read the log.
- `~/.venv-a7m3` lacks `libusb_package`; the camera commands use `~/.venvs/a7m3-usb`.

### 5.5 Emulation and tooling failures [E]

- **v27 QEMU test runner bug:** `runmode_v27.sh` built Enter presses with `seq 1 $n`; on macOS `seq 1 0` prints
  `1` and `0`, so index 0 pressed Enter twice and the first "R726" run applied **R739**. Fixed with a counted
  `while` loop; R726 rerun. Kept as evidence that two presses land on R739 as designed.
- **v25 first build:** the Pace test item sat on menu page 2, which the buttons cannot reach (down wraps to
  `< Back`, right switches menu tab); two QEMU runs selected the wrong mode and applied nothing. Moved to page 1.
- **QEMU accepts no MENU key after REC** in many runs; restores are validated in separate restore-only runs.
- **Strict QEMU gates failed on timing** (v23 A3r control / A3rLB / D1B, v24 A3rL control): REC-phase event blocks
  and `0xF311581x` toggles that also differ between identical runs. D2's 47-PA failure was explained by FE-step
  consequences the gate did not list.
- **v26 intermediate build** (`3514cd3e...`) used the C file before the T2 patch applied (pattern miss); superseded
  before packing and never used.
- **Stale lab test pins:** from v22 to v27 the lab tests kept older menu strings, unit counts and segment counts
  (5 -> 11 -> 10 known failures). Updated to the v27 values in this commit (see
  [section 10](#10-repository-artefacts-and-tests)).
- QEMU writes no clip file (movie codec HLE) and its live view is a test pattern: QEMU proves programming and the RC
  geometry chain, never that the sensor delivers rows.

## 6. Safety rules

- **Camera access needs the owner's OK, command by command:** show the command, say whether it reads or writes, say
  what happens on failure, wait. The owner runs every `sudo` command (password, `YES`, battery, menus, clips).
- Prohibited: bulk `/dev/mem` scans (E0314 rebooted the camera), the first MiB and unmapped holes of `/dev/mem`
  (E0647: PA `0x000F8000` external abort -> warm reboot), `read()` on `/dev/mem`, installing the native USB
  debugger, flashing, USB mode changes, kernel modules, internal-storage writes, Sony updaters, copying `.mod` files
  or addresses from other bodies.
- The mod writes only fixed, pre-verified av-cam DRAM addresses through single 4 KiB `/dev/mem` pages inside verified
  images (`PA = VA - 0x60000000`), checks every segment is stock before writing (fail closed:
  `refused_not_stock` / `refused_mixed`), reads every page back, and rolls back on any mismatch.
- **Apply and OFF only in stills mode**, never in movie mode or while recording (A1 OFF in movie mode was followed
  by a restart). To change mode: stills, Mod Status OFF, choose the mode, Mod Status ON.
- **Pull the battery before each load** (`--check` / `--run`): the mod survives power-off.
- NTSC (59.94 Hz) 4K 23.976p only; at 50 Hz the mod refuses (`st=refused_ntsc_only`). Keep Guard 0x40 = On,
  DFE log = Off, PAL B = Refuse, RC fit = Auto.
- **Stop criteria:** warm reboot, frozen live view, exception/error screen, "Recovering data", card error, black
  screen, REC refused, battery below 50 %, hot body; any log line with `err` not 0, `st=refused...`, or an
  unexpected `tbl=`. Then: note what happened; if the camera responds, stills, Mod Status OFF, read the log over USB,
  then pull the battery; if not, pull the battery (everything returns to stock).
- No retries with variants after a failure; never refresh hashes silently.

## 7. Current recommended configuration

- Pack: `<A7III>/packs/a7m3-fw404-opengate-v27/` (once its first camera load passes; until then v26 R726 is the
  camera-verified build).
  - `MLV2.TAR` 1003520 bytes, sha256 `cb08612f5a5c6c112d6086db7d370e3ad05a3c0bab17d454799ce84f12443369`
  - `libJit.so` sha256 `3ff673ed801482d70a3ba44815c1cf4cbb811771638fbbcad0c5bf20ef88726f`
  - `OpenGate7M3.mod` (inside the TAR) sha256 `2ce1ae47b2d4dd25c48bf7537bbca05f7d78b357bd6519c86ca191baccc6e7be`
  - writer table `95c68890281ff8ac`; upload 49/49 chunks
- Menu (MENU -> Mods -> Open Gate 7M3), page 1: Mod Status OFF | ON; Mode `OpenGate R726 3:2` (default) |
  `R731 3:2` | `R739 3:2` | `A3rL17 17:10` | `Probe read-only`; Guard 0x40 On; DFE log Off; PAL B Refuse.
  Page 2 (not reachable with the buttons): RC fit Auto.
- Camera: XAVC S 4K, 24p (23.976), NTSC; Mode **R726**.
- Expected log: `apply mode=R726 tbl=95c68890281ff8ac ...`, `final_rb=ok units=209 bytes=409 batches=16
  tbb=14->0e ... st=ok`; on OFF `restore mode=R726 ... units restored=209 stock=0 skipped=0 err=0` and `st=off`.
- Fallbacks: R731 (99.4 x 99.5 %), R739 (98.1 x 98.0 %), A3rL17 (partial height, 17:10, proven since v24).

Usage, install and stop criteria in detail: [CAMERA_USAGE.md](CAMERA_USAGE.md).

## 8. Desqueeze

R726, R731 and R739 record the 3:2 field inside a 3840x2160 (16:9) file, squeezed vertically.

| target | operation | result |
|---|---|---|
| keep full width (recommended for 3:2 delivery) | scale vertically x1.185 (Y = 118.5 %) | 3840x2560 |
| keep file height | scale horizontally x0.844 (X = 84.4 %) | 3240x2160 |
| 1080-class export | 3:2 at 1080 lines | 1620x1080 |

Use a 3:2 timeline/canvas in the editor (DaVinci Resolve / Premiere: clip scale Y 118.5 % or X 84.4 %).
A3rL17 is 17:10: x1.046 vertical (3840x2259) or x0.956 horizontal. A3rL (v23) was 15:9: x1.0665 vertical.
`LiveViewDesqueeze.mod` ([../ILCE_7M3_OPENGATE_V17_ANALYSIS.md](../ILCE_7M3_OPENGATE_V17_ANALYSIS.md) section 5)
is the live-view counterpart; the live view itself has not been checked with R726.

## 9. Open items

1. **v27 first camera load** (protocol in [CAMERA_USAGE.md](CAMERA_USAGE.md) section 4): stock 10 s, R726 10 s,
   R726 5 min continuous, Mod Status OFF in stills, then `leer_logs.py recibo-v27-a`. Expected: identical image to
   v26 R726, `tbl=95c68890281ff8ac`, all `st=ok`, restore `err=0`.
2. **Long-take thermal and stability test** with R726 (several minutes to the recording limit, hot environment).
3. **Real-scene check**: low light / high ISO, bright sky, saturated colours, S-Log, motion (rolling shutter is
   longer with 4061 lines at P726 than stock).
4. Later: live-view behaviour and desqueeze in live view, other frame rates / PAL 25p (R726 is NTSC-only),
   coexistence with Cine422.mod and Arrivederci.mod, and the narrow side of the pace floor (P707-P726).

## 10. Repository artefacts and tests

- Mod source lives in [`AlphaPrism-dev/prism-mods`](https://github.com/AlphaPrism-dev/prism-mods):
  `mods/opengate_7m3/` (`opengate_7m3.c`, generated `og_avcam_sites.h`, `og_libmpr_sites.h`, host simulator under
  `hosttest/`) and `mods/liveview_desqueeze_7m3/`. The generator below writes the two headers there
  (`--c-header` / `--avcam-header`).
- Table generator: `tools/research/opengate_7m3_plan.py` (WRITER_MODES, writer tables, CalcRC units);
  pack builder `tools/research/build_opengate_v17_pack.py`; footprints `tools/research/opengate_v17_footprints.py`;
  SMOD checks `tools/research/smod_build_checks.py`.
- Tests: `tests/test_opengate_7m3_mod.py`, `tests/test_opengate_7m3_plan.py`, `tests/test_build_opengate_v17_pack.py`,
  `tests/test_opengate_v17_footprints.py`, `tests/test_liveview_desqueeze_7m3_mod.py`. They need the Kit 2 design
  header (`OG_KIT_HEADER`), the extracted 4.04 firmware (`A7M3_FW_DEV`), the mod source (`PRISM_MODS_DIR` = a
  prism-mods `mods/` folder, default: a sibling `prism-mods` checkout) and, for the ARM release tests, the v27 build
  (`OPENGATE_7M3_MOD`, default `build/opengate-v27/mods/opengate_7m3/OpenGate7M3.mod`); without them they skip. They
  never touch USB, a camera, QEMU or the host's `/dev/mem`.
  - The host simulator is compiled from a copy of `opengate_7m3.c` whose `menu_mode()` is the identity (test seam,
    as in the v24-v27 lab runs), so every internal mode (A2 ... R726) stays testable; `TestV27Menu` pins the real
    v27 menu map. ARM release tests select modes by their v27 menu index and skip modes the v27 menu no longer
    exposes.
- Binaries, packs, clips, logs and firmware are not in the repository (`build/` is git-ignored; packs live in
  `<A7III>/packs/`).

## Index of copied research notes

Copies of the English session notes (absolute paths replaced by `<A7III>` and `~`). Not copied: Spanish owner
summaries (`*_ES.md`, `PRUEBAS_MANANA_*.md`, the `LEEME_FASE_D.txt` files, translated in
[CAMERA_USAGE.md](CAMERA_USAGE.md)), source snapshots, scratch folders, generated MMIO diff tables
(`v22/qemu/diff_*.md`, `v23/qemu/diff_*.md`, `lines/diff_A2.md`, `lines/diff_A3.md`,
`v23/inv/lines_static_work/classify_out.md`; summarized in the QEMU results and [mmio_diff.md](session-29/mmio_diff.md)),
QEMU logs and text tables, run folders, card images, clips, stills, camera receipts and all binaries.

| file | title |
|---|---|
| [`session-28/FASE_C_RESULTS.md`](session-28/FASE_C_RESULTS.md) | Session 28, phase C: OpenGate7M3 (Kit 2 v19 pack) in QEMU sony-a7m3 [E] |
| [`session-28/FASE_D_RESULTS.md`](session-28/FASE_D_RESULTS.md) | Phase D (camera) results - session 28, Open Gate v19 pack |
| [`session-29/OPENGATE_STATUS_AND_ROADMAP.md`](session-29/OPENGATE_STATUS_AND_ROADMAP.md) | Status and roadmap (session 29 entry point, includes the v25/v26 camera results) |
| [`session-29/CAMERA_V21_RESULTS.md`](session-29/CAMERA_V21_RESULTS.md) | v21 camera results (2026-12-16) |
| [`session-29/CAMERA_V22_RESULTS.md`](session-29/CAMERA_V22_RESULTS.md) | Camera results, v22 (2026-12-17) |
| [`session-29/CAMERA_V23_RESULTS.md`](session-29/CAMERA_V23_RESULTS.md) | v23 camera results (2026-12-18), plus v24 camera results |
| [`session-29/QEMU_MMIO_RESULTS.md`](session-29/QEMU_MMIO_RESULTS.md) | QEMU MMIO comparison (stock / Mode C / dev tbb[0]) at the 4K 24p REC entry |
| [`session-29/mmio_diff.md`](session-29/mmio_diff.md) | MMIO write diff around 4K REC entry (baseline stock) |
| [`session-29/alt_routes/ALTERNATIVES.md`](session-29/alt_routes/ALTERNATIVES.md) | Routes to >= 98 % sensor height at 4K 23.976p (full-pixel readout) |
| [`session-29/limit_model/LIMIT_MODEL.md`](session-29/limit_model/LIMIT_MODEL.md) | Transfer-pace limit model (devil's advocate on T1) |
| [`session-29/research_fullheight/FINDINGS.md`](session-29/research_fullheight/FINDINGS.md) | Full 3:2 height at 4K 23.976p without lowering the frame rate |
| [`session-29/lines/SYNTHESIS.md`](session-29/lines/SYNTHESIS.md) | A3 yellow/blue lines, A2 over-squeeze and wrap: synthesis |
| [`session-29/lines/VERIFY.md`](session-29/lines/VERIFY.md) | Adversarial verification of the lines synthesis |
| [`session-29/lines/artefact_model.md`](session-29/lines/artefact_model.md) | v21 hardware artefacts: quantitative model |
| [`session-29/lines/external_findings_leads.md`](session-29/lines/external_findings_leads.md) | Leads from a third-party findings file (another tester of the same kit) |
| [`session-29/lines/qemu_resizer_diff.md`](session-29/lines/qemu_resizer_diff.md) | QEMU imaging-pipeline MMIO, stock vs v21 A3 vs v21 A2 |
| [`session-29/lines/static_resizer.md`](session-29/lines/static_resizer.md) | From the CalcRC rectangle to the movie RC engine |
| [`session-29/static/SYNTHESIS.md`](session-29/static/SYNTHESIS.md) | Mode C failure, the dev tbb[0] value, and the route to a full-height readout |
| [`session-29/static/cbreak.md`](session-29/static/cbreak.md) | Why Mode C gives no frames while the dev patch works |
| [`session-29/static/descriptors.md`](session-29/static/descriptors.md) | Sensor/DFE drive descriptors, full enumeration |
| [`session-29/static/fullheight.md`](session-29/static/fullheight.md) | Can the body do a coherent full-height (3:2) readout at 24p? |
| [`session-29/static/rcgeom.md`](session-29/static/rcgeom.md) | Where the RC input geometry comes from, and why it stays 16:9 |
| [`session-29/static/tbb0.md`](session-29/static/tbb0.md) | What the dev "SyncRCCalc tbb[0]" patch actually is |
| [`session-29/static/vchain.md`](session-29/static/vchain.md) | Vertical size along the 4K24 movie chain (stock vs A3) |
| [`session-29/v22/BUILD.md`](session-29/v22/BUILD.md) | v22 build record |
| [`session-29/v22/QEMU_V22_RESULTS.md`](session-29/v22/QEMU_V22_RESULTS.md) | v22 QEMU validation (A3r, A3s, A3 control) |
| [`session-29/v22/REVIEW.md`](session-29/v22/REVIEW.md) | Adversarial review of v22 |
| [`session-29/v23/DESIGN.md`](session-29/v23/DESIGN.md) | v23 design |
| [`session-29/v23/VERIFY.md`](session-29/v23/VERIFY.md) | v23 adversarial verification |
| [`session-29/v23/BUILD.md`](session-29/v23/BUILD.md) | v23 build record |
| [`session-29/v23/QEMU_V23_RESULTS.md`](session-29/v23/QEMU_V23_RESULTS.md) | v23 QEMU validation (A3rL, D1, D2, A3r control, Probe) |
| [`session-29/v23/REVIEW.md`](session-29/v23/REVIEW.md) | Adversarial review of v23 |
| [`session-29/v23/inv/a2_readout.md`](session-29/v23/inv/a2_readout.md) | A2 readout diagnosis (1.5x consumption) |
| [`session-29/v23/inv/clip_template.md`](session-29/v23/inv/clip_template.md) | Line positions in physical sensor rows |
| [`session-29/v23/inv/lines_static.md`](session-29/v23/inv/lines_static.md) | v23 lines investigation, static side |
| [`session-29/v24/DESIGN.md`](session-29/v24/DESIGN.md) | v24 design: A3rL17 |
| [`session-29/v24/BUILD.md`](session-29/v24/BUILD.md) | v24 build record |
| [`session-29/v24/QEMU_V24_RESULTS.md`](session-29/v24/QEMU_V24_RESULTS.md) | v24 QEMU validation |
| [`session-29/v25/DESIGN_DRAFT.md`](session-29/v25/DESIGN_DRAFT.md) | v25 pace-floor experiment, desk draft |
| [`session-29/v25/DESIGN.md`](session-29/v25/DESIGN.md) | v25 pace-floor experiment, final design |
| [`session-29/v25/BUILD.md`](session-29/v25/BUILD.md) | v25 build record |
| [`session-29/v25/QEMU_V25_RESULTS.md`](session-29/v25/QEMU_V25_RESULTS.md) | v25 QEMU validation (P800, P780, P760, T1, T1b) |
| [`session-29/v26_fullheight/DESIGN.md`](session-29/v26_fullheight/DESIGN.md) | Full 3:2 height with narrower lines (desk design, not built) |
| [`session-29/v26_fullheight/DECISION_TREE.md`](session-29/v26_fullheight/DECISION_TREE.md) | v26 decision tree after v25 + T1 |
| [`session-29/v26/DESIGN.md`](session-29/v26/DESIGN.md) | v26 design: full-width height rungs, T2, open items |
| [`session-29/v26/BUILD.md`](session-29/v26/BUILD.md) | v26 build record |
| [`session-29/v26/QEMU_V26_RESULTS.md`](session-29/v26/QEMU_V26_RESULTS.md) | v26 QEMU validation (R750, R739, R731, R726, R739m, T2) |
| [`session-29/v27/DESIGN.md`](session-29/v27/DESIGN.md) | v27 design: daily-use menu, same image |
| [`session-29/v27/BUILD.md`](session-29/v27/BUILD.md) | v27 build record |
| [`session-29/v27/QEMU_V27_RESULTS.md`](session-29/v27/QEMU_V27_RESULTS.md) | v27 QEMU validation |

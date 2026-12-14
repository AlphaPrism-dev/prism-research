# Cross-platform compatibility audit — mods & loader (2026-12-08)

Scope: every C/H/ASM source under `mods/` (51 source directories, census in §5), the
Mod Loader v2 core/shim/guard (`tools/native_camera/mlv2/`), the SMOD v2 packer
(`tools/research/pack_mod_v2.py`), and the FilmSimulations host packer
(`apps/isp-studio/crates/bionz-preset/`). Method: scripted census of sources/build
scripts/tests, plus call-site reading of the transfer mechanisms and direct parsing
of shipped `.mod` binaries. No camera runs were made for this audit; runtime claims
rest on the per-mod Unicorn harnesses cited.

## 1. Verdict

Transferability is **already engineered, not accidental** — but it is uneven. The
loader, packer, and the two flagship mods (FilmSimulations, FilmPost) support
one-file-many-bodies; most utility mods are one-source/multi-build (same C,
per-body `.mod`); a single-target cluster (Recipe Lab, FilmSims3D, probes,
forked focus-bracket/open-gate copies, the A6000 legacy tree) is locked to one
firmware build. The binding constraint is never the mod logic — it is per-body
*evidence*: a reference layout (firmware dump), hook/prologue verification, ISP
register addresses, and stock-table extraction for each body+firmware. Where that
evidence exists, ports are mechanical; where it does not, mods fail closed by
design (see the unverified ILCE-7C 2.00 stub profile).

Grading by layer:

| Layer | Grade | Basis |
|---|---|---|
| Loader (core/shim/guard) | Strong | 9 compile-time targets, FNV-pinned guard identity, runtime base relocation via `/proc/self/maps`, ORIL-based target selection |
| Packing/relocation (RLC1) | Strong | One `.mod` runs at any load base of the same library builds; fails the build on ambiguous literals |
| FilmSimulations | Strong mechanism; universal file carries 4 targets (a6400, a6400_8257, a7c_203, a7m3_404), 3 sensor banks | TGT1 trailer + LVT1 payload table (≤16 targets, ≤4 sensor banks); verified profiles exist for 6 bodies |
| FilmPost | Strong mechanism, universal build is macOS-script-only | TGT1 with 5 targets; WSL build is per-target |
| WiFiSync | Strongest runtime design | 10 firmware profiles, matched at runtime by library FNV; refuses ON when unmatched |
| Utility mods (page pokes, unlocks, UI) | Adequate | One source, `--target` builds; shipped for 3–6 bodies each |
| Single-target cluster | Locked | Recipe Lab/FilmSims3D (A7M3 4.04), probes, forks |
| ILCE-7RM4A | Loader-ready, mod-empty | Loader target + layout + guard test exist; zero shipped mods in `mods/ilce_7rm4a/` (README only) |

## 2. Hardware/firmware baseline

All current targets share the **CXD90045 (BIONZ X)** SoC; the only other SoC in
the tree is CXD90014 (ILCE-6000/A6000), kept in a separate registry
(`src/a6400/targets/profile.py`). The loader is built per firmware target
(`MLV2_TARGET_*` in `tools/native_camera/mlv2/mlv2.h`, packaged by
`package.py --target`): ILCE-6400 (default), ILCE-6400A, ILCE-6100/A6100,
ILCE-7C, ILCE-7C 2.03, ILCE-7M3, ILCE-7RM3A, ILCE-7RM4A, ZV-E10. Guard harnesses
exist for a7c, a7c_203, ilce7m3, ilce7rm3a, ilce7rm4a, zve10 plus the host guard
for the 6400 family.

Committed reference layouts in `tools/native_camera/mlv2/` (`reference_layout_*.txt`, the
identity anchor for relocation): `ilce6400`, `ilce6400a`, `a6100`, `ilce7c_203`,
`ilce7m3`, `ilce7rm4a`. Every layout referenced by any build script resolves to one of
these, or to a copy inside the mod's own directory (focus_bracket_a6100 and
focus_bracket_a7c carry their `ilce6100`/`ilce7c` layouts in-dir — verified in the
§10 pass; an earlier draft of this audit wrongly called those builds broken).
`.bss.json` caps (per-library ELF-bss ends, `layout_bss_caps.py`) exist for `ilce7m3`
and `ilce7rm4a` only. Generator scripts (`*_layout.py`) also exist for `zve10` and
`ilce7rm3a`, but no build script references their (uncommitted) `.txt` products —
those targets pack hook addresses absolutely per target instead.

## 3. The four transfer mechanisms

### 3.1 RLC1 relocation (same firmware build, any load base)

`pack_mod_v2.py` lists every 32-bit literal word in `$d` regions whose value lies
inside a library of the reference layout, tagged by library, in an `RLC1`
trailer. The loader rebases them by (runtime − reference) base, taking live
bases from `/proc/self/maps` (published in `ShimState` view/testcmd biases).
Hook targets take their library the same way. This makes a per-target `.mod`
load-base-independent (camera vs QEMU), but it does **not** move between
firmware builds: addresses are authored against one reference layout, and the
build refuses ambiguous literals (long `$d` regions must be named via
`--data-symbol`). The guard additionally FNV-pins each library build it accepts.

### 3.2 Per-target builds (one source, N `.mod` files)

The dominant pattern. Build scripts take `--target`, select `-DTARGET_*`
defines, hook addresses/prologue bytes, a reference layout, and BSS size.
Examples: MenuTouchFull (7 script targets), RearLcd60fps, ModsUI (3),
Cine422, SilentShutterUnlock, photon_bin. Per-target binaries land in
`mods/ilce_<target>/`. This is proven portable at the harness level —
e.g. ModsUI's Unicorn suite replays the same checks at three targets with
different RLC1 deltas, and MenuTouchFull passes on ilce_6400 and ilce_7m3
builds. Cost: one artifact per body; the C logic is shared verbatim.

### 3.3 TGT1 trailer + LVT1 payload (one file, loader/mod selects the body)

`FLAG_TARGETS` (64): the `.mod` carries a `TGT1` trailer with per-target hook
records and word patches, keyed by the ORIL identity words at
PA `0x035C6000+0xB8/+0xBC`, read by the loader (`core.c:read_oril_id`,
fail-closed: no match → mod invalid). FilmSimulations adds an in-payload
`LVT1` table: up to 16 target descriptors (ORIL id, EC/FC/A0/A1/B2/CC/RefAdr
PAs, OSD A/B PAs, sensor-bank index, per-target EC stride) plus up to 4 sensor
banks of preset tables — the template itself never changes
(`mods/film_sims/live_picker/film_sim_live_payload.h`,
`apps/isp-studio/crates/bionz-preset/src/smod_v2.rs:emit_universal_live_smod_v2`).

Users today:

- **FilmPost universal** (`film_post_mod/build_macos.sh --target universal`):
  5 targets (6400, 6400_8257, 6400A, 7M3_404, 7C_203), differing only in hook
  offsets/prologues/resume words. The WSL build script has no universal arm —
  it packs per-target. Same file otherwise.
- **FilmSimulations shipped universal** (`mods/film_sims/FilmSimulations.mod`,
  flags `0x40`, TGT1): rebuilt 2026-12-08 from the current skeleton via
  `bionz-cli live-mod mods/film_sims/presets --target a6400
  --targets a6400,a6400_8257,a7c_203,a7m3_404` — 4 targets (ILCE-6400 2.00
  `oril 0x644F1000`, ILCE-6400 8.2.5.7 `0x644D3380`, ILCE-7C 2.03 `0x64588400`,
  ILCE-7M3 4.04 `0x64696C80`), 3 sensor banks, 13 looks, 174,036 B,
  SHA-256 `140739b0…`. The A7C_203/A7M3_404 payload PAs are byte-identical to
  the previous single-target files (`mods/ilce_7c_203/FilmSimulations.mod`,
  `mods/ilce_7m3/FilmSimulations.mod`, both flags `0x14` RLC1-only), which are
  retained but now redundant. Still out: ILCE-6100 (verified profile, no
  shipped file requested yet) and ILCE-7C 2.00 (fail-closed stub, §3.3). The
  mechanism supports 16 targets in one file.

### 3.4 Runtime profile matching (WiFiSync pattern)

WiFiSync ships one `.mod` for 10 firmware profiles
(`mods/wifisync/camera_profiles/*.json`: 6400 8257+8260, 6400A, 6100, 6600,
7C 2.00+2.03, 7M3, 7RM3A, ZV-E10). At runtime it matches the loaded profile by
library bases + FNV-1a of the bytes at the profile's offsets and refuses ON
when nothing matches. It is the only mod that also *discovers its hook at
runtime*. Gap: its ILCE-6600 profile has **no loader target** (`package.py`
has no `ilce_6600` choice), so that profile cannot currently load.

## 4. What actually differs per body/firmware (measured)

Parsed from shipped binaries, not inferred:

| Body/FW | ORIL b8 | EC PA | CC PA | RefAdr PA | OSD A/B PA | Notes |
|---|---|---|---|---|---|---|
| ILCE-6400 2.00 | `0x644F1000` | `0x03E55330` | `0x0444A19E` | `0x044ACD27` | `0x23A80000/0x23B16000` | universal payload target 0 |
| ILCE-6400 8.2.5.7 | `0x644D3380` | `0x03E3E6CC` | `0x0442D8C2` | `0x04490025` | `0x23A80000/0x23B16000` | same body, new FW: every ISP PA moved |
| ILCE-7M3 4.04 | `0x64696C80` | `0x03E7F7E2` | `0x04627320` | `0x04686235` | `0x22A80000/0x22B16000` | EC table is u16[96] here (u32 elsewhere) |
| ILCE-7C 2.03 | `0x64588400` | `0x03EC0E84` | `0x044DEC38` | `0x04544F9A` | `0x22AB2000/0x22B48000` | different OSD bases again |

Beyond ISP/OSD PAs, per-target data includes: hook VA + 12-byte prologue +
resume offset (FilmPost TGT1 entries differ per target; prologues are mostly
identical bytes at different offsets); nav-key ID classification (template
switches on `oril_b8`: 7M3 and 7C_203 have their own key maps); menu struct
field offsets (loader: `MLV2_MENU_TAB` is `0x1f0` on 6400-family vs `0x1d4` on
7M3/7RM3A, row stride `0x1118` vs `0x10a8`, etc.); `setText`/`setMode`/menu-
refresh offsets per target in `mlv2.h`; flush CPU mask (A7C keeps cacheflush
off CPUs 2–3); shim cave address (6400A differs: `0x05D76800` vs `0x05662800`).

So "same sensor, same hardware" does **not** mean same addresses: even a
firmware update on one body re-bases every ISP table. What *is* shared across
the 24 MP bodies is the table *geometry* (EC 96 entries, RefAdr 1215 entries,
A0/A1/B2 9 entries) and the preset calibrations — one sensor bank covers
6400+8.2.5.7 in the shipped universal. Measured on the generated stock modules
(`stock_*.rs`): EC/FC are 96 entries and A0/A1/B2 are 9 entries on all four
verified bodies (6400, 6400_8257, 7C_203, 7M3 — only the EC element type
differs, u16 on 7M3). At the sensor front end the sharing is stronger still:
`dfe_dat.bin`/`dfe_app.bin` are bit-identical across ILCE-6400 2.00,
ILCE-6400A 1.01 and ZV-E10 2.02/2.03, and the DrvSgc/SyncSeq programming
replays identically on all three (knowledge-map C23). Payload geometry is
fixed-size in `film_sim_live_payload.h`; there is no in-repo evidence for the
42 MP (7RM3A) or 61 MP (7RM4A) table sizes, and no FilmSimulations profile for
those bodies — they would need a fresh bank extraction and possibly a payload
geometry change, not just new addresses. (FilmPost, by contrast, is
dimension-driven from the JPEG header and already targets 7M3_404/7C_203 in
its universal table.)

## 5. Mod census (51 source directories)

Tiers: **U** = universal single file (runtime/loader selection); **M** = one
source, per-target builds; **S** = single-target as committed. "Shipped"
counts `.mod` copies under `mods/ilce_*/` + `mods/zv_e10_202/`.

| Mod (dir) | Tier | Shipped bodies | Notes |
|---|---|---|---|
| film_sims/FilmSimulations (live_picker) | U | 4 targets in universal file (a6400 ×2 FW, a7c_203, a7m3_404) + now-redundant single-target 7M3/7C copies | profiles verified for 6 bodies (§3.3) |
| film_sims/film_post_mod | U/M | per-target builds; universal via macOS script | 5-step TGT1 table; WSL script is per-target only |
| wifisync | U | 1 file, 10 runtime profiles | most portable design in tree; 6600 profile ahead of loader |
| menu_touch_full | M | 4 | 7 script targets incl. 7RM4A (no shipped 7RM4A copy) |
| mods_ui | M | 2 (+ base 6400 build in mods_ui/) | harness-verified on 3 targets |
| rear_lcd_60fps | M | 4 | script arms for 6400/6400A/7M3/7C_203/7RM4A |
| arrivederci (arri_isp/) | M | 6 | widest shipped coverage |
| bitrate_boost | M | 5 | per-target builds via -D row-base defines |
| slog3_ext | M | 5 | `TARGET_*` PA blocks in C |
| cine422 | M | 3 | `--target` 6400/7C_203/7M3/6100 |
| silent_shutter_unlock | M | 3 | |
| photon_bin_6mp | M | 3 | 6100/6400A/ZV-E10 shipped |
| movie_nr | M | 4 | |
| dcv_soft | M | 3 | |
| open_gate / opengate_a1 / opengate_a2 / opengate_5400_test | M/S | 2 / 2 / 2 / 1 | three generations of one feature, 6400-family only |
| film_sims/liro_cc | M | — | per-target headers `a6400_8257/a7c_203/a7m3_404.h`; kernel-context hook (userspace install refuted, C7939) |
| mods_tab_look | M (asset) | 5 | no C source in tree; 2,000 B binaries differ per target (hashes), 7C/7M3 copies are 1,992 B |
| ilce_7m3/color/recipe_lab | S | 7M3 only | A7M3 4.04 reference layout + hardcoded OSD/hook VAs |
| ilce_7m3/color/film_sims_3d | S | 7M3 only | same; GPL-3.0 upstream port |
| focus_bracket_a6100 / focus_bracket_a7c | S (forked) | — | separate source trees per body; each carries its own in-dir reference layout |
| classic_chrome | M | — | `--target a6100\|a6400` via make_data.py |
| film_texture | M (path-based) | — | bind-mounts over `/usr/sabin/`; ILCE-6100+6400 by identical paths, no firmware addresses |
| pp_unlock (+PictureProfileUnlock) | S | a6100 | |
| liveview_quality | M | — | define-selected (`TARGET_ILCE7C_203` / `TARGET_ILCE7M3_404` in lvqguard.c) |
| usb_pc_remote | M | — | `--target` a7c_203/ilce_7m3 (+a6400 alias) |
| film_sims/movie_smnu | template | — | skeleton + Rust packer-filled payload (`emit_movie_live_smod_v2`), same pattern as live_picker |
| perf_fix, silent_flash_unlock, hd_comp0 | S | 6400 | header-comment single-target |
| rcraw_enable_test, rcraw_w2_probe, usb_streaming_test | S | 6400A | probes |
| iso_min_ss | S | ZV-E10 constants | ported feature, addresses hardcoded |
| remote_keypad, arri_color_mod, arri_gamma_mod, still_detail | S | 6400 | no target selection in source/build |
| codec10, gamma_poke | n/a | — | host/QEMU tools (benchmark / PA-argument writer), not SMOD mods |
| a6000/{look,mods_menu,photon_bin_6mp} | legacy | — | CXD90014, one-shot process model; separate registry by design |

Bodies by shipped-mod count: 6100 (11), 6400_8257 (11), 6400A (11),
7C_203 (11), 7M3 (9, incl. the HelloA7M3 test mod), ZV-E10 (6),
**7RM4A (0)**, 7RM3A (0 shipped; loader + WiFiSync profile only),
6600 (0; WiFiSync profile only).

## 6. What porting one mod to a new body/FW requires

Reusable verbatim: all C logic, UI, preset/sensor-bank tables (same sensor
class), and — via RLC1 — every firmware literal, *provided* a reference layout
for that firmware exists.

Must be re-derived per body+FW (the actual work):

1. Reference layout from a firmware dump (+ `.bss.json` caps) — gates everything.
2. Hook VAs with verified-unique prologue patterns and resume offsets.
3. ISP/OSD/register PAs (payload target descriptor / TGT1 word patches).
4. Stock tables extracted from that firmware's `av-cam.bin`
   (`tools/research/emit_stock_rs_*.py` precedent exists per body).
5. Nav-key/event ID classification and struct field offsets where used.
6. Loader target block in `mlv2.h` + guard FNV identities + boot scripts
   (only when the *loader itself* is new to that body).
7. Per-target Unicorn harness run (the existing harnesses are target-aware).

Estimated effort by mod class: page-poke/unlock mods = items 1–3 only (small,
hours-to-a-day with a dump); UI mods (ModsUI/MTF) = 1–3 + menu-offset checks;
colour mods (FilmSimulations/FilmPost) = 1–4 + 7, but the TGT1/LVT1 machinery
means the *output* is one universal file instead of N artifacts.

## 7. Debt and inconsistencies found

1. **Non-centralised layouts**: focus_bracket_a6100/a7c carry private in-dir
   layout copies instead of the shared `tools/native_camera/mlv2/` set, and
   zve10/ilce7rm3a layouts exist only as generator scripts (no committed
   `.txt`, nothing references them). Consolidating removes a whole class of
   "which layout did this build use" ambiguity.
2. **Forked mods**: `focus_bracket_a6100`/`focus_bracket_a7c` and
   `open_gate`/`opengate_a1`/`opengate_a2` duplicate logic per body instead of
   the `--target` pattern used by their neighbours.
3. **Universal mechanisms underused**: shipped universal FilmSimulations
   carried only 2 targets until the 2026-12-08 rebuild (§3.3; now 4 of 6
   profiles — a6100 verified-but-unshipped, a7c 2.00 stub); FilmPost's
   universal build exists only in the macOS script; every other multi-target
   mod still ships N files.
4. **7RM4A is loader-ready but mod-empty** (layout, loader target, guard test,
   MTF/RearLcd script arms — zero shipped `.mod`s). 7RM3A/6600 similar at the
   profile level only.
5. **ILCE-7C 2.00** is deliberately fail-closed everywhere (Rust stub profile);
   the loader has a target but no mod ships for it.
6. Single-target colour mods (Recipe Lab, FilmSims3D) hardcode the A7M3 4.04
   layout, OSD PAs and hook chain; porting them is a new-target project, not a
   rebuild flag.

## 8. Recommendations (priority order)

1. **Centralise the layout set**: move the focus_bracket in-dir layouts into
   `tools/native_camera/mlv2/` (scripts already take a path) and commit
   zve10/ilce7rm3a layout products if those targets gain mods — one canonical
   layout per firmware, no ambiguity about which dump a build used.
2. **Extend the shipped universal FilmSimulations.mod** to the already-verified
   profiles (6100, 7C_203, 7M3_404) via `emit_universal_live_smod_v2`, retiring
   the per-body copies; one file to distribute/test. (Done 2026-12-08 for
   7C_203 + 7M3_404; 6100 still outstanding, per-body copies retained.)
3. **Port FilmPost's WSL build to the universal arm** (share the macOS
   script's `targets.json`) so both toolchains emit the same one-file build.
4. **Adopt TGT1 for the page-poke cluster** (bitrate_boost, slog3_ext,
   movie_nr, dcv_soft, cine422): their per-target deltas are a handful of word
   patches; this collapses 3–5 artifacts per mod into one.
5. **Merge the forks** (focus_bracket, open_gate generations) onto the
   `--target` pattern of their sibling mods.
6. **Decide 6600/7RM3A**: either add loader targets or drop the WiFiSync
   profiles, so profiles never promise bodies the loader can't boot.
7. **7RM4A**: treat as a new-sensor project (bank extraction + table-geometry
   verification) rather than a repackage; start with FilmPost (dimension-
   generic) and the already-armed MTF/RearLcd builds.

## 9. Method and limits

Census script enumerated 51 source directories under `mods/` with their build
scripts, tests, target strings and layouts (artifact: mod census run output in
session). Shipped-binary claims come from parsing `.mod` headers/trailers and
the LVT1/LVL1 payloads directly (offsets from the skeleton's offsetof record).
Per-body PA values in §4 are read from the shipped universal file and the
7M3/7C_203 single-target files. Runtime behaviour is cited from existing
Unicorn harnesses (ModsUI 3-target, MenuTouchFull 6400+7M3, FilmPost,
FilmSimulations suites) — no camera was used for this audit, and sensor-model
identity beyond the tree's own records (SoC, table geometry, banks) is out of
scope.

## 10. Verification pass (2026-12-08, second pass)

Every load-bearing claim above was re-derived from current-state evidence;
corrections from the first pass are marked inline (§2, §5, §7.1, §8.1). New
confirmations:

- **Census recount**: an independent walk recounts exactly 51 source
  directories under `mods/`; shipped-body counts were recounted from the
  `mods/ilce_*/` + `mods/zv_e10_202/` trees (§5 corrected: 6100/6400A/7C_203
  carry 11 mods each, ZV-E10 carries 6, 7M3 carries 9 incl. HelloA7M3).
- **Layout existence audit**: every `reference_layout_*.txt` named by any build
  script or packer resolves (33 files reference `ilce6400`; the only two names
  absent from `tools/native_camera/mlv2/` are the focus_bracket in-dir copies,
  which exist). No committed layout is unreferenced.
- **TGT1 ↔ LVT1 cross-check** (shipped universal `FilmSimulations.mod`):
  trailer parses to 2 entries whose ORIL ids exactly match the payload targets
  (`0x644F1000/0x0D0798`, `0x644D3380/0x0CEE64`), with `bss_idx_off=0x30`
  (the word the loader uses to hand `target_idx` to the mod). The entries are
  not symmetric: 6400/2.00 installs 1 hook + 1 word patch, 6400/8.2.5.7
  installs 3 hooks + 6 word patches — per-target hook *sets* differ, not just
  addresses. File ends exactly at the trailer FNV (97,940 B), no slack.
- **Loader consistency**: `mlv2.h` carries 8 named `MLV2_TARGET_*` blocks plus
  the ILCE-6400 default = 9 targets; `package.py` choices match (with
  a6100/ilce_6100 and a7c/ilce_7c aliases); guard Unicorn tests exist for
  a7c, a7c_203, ilce7m3, ilce7rm3a, ilce7rm4a, zve10 + host guard.
- **WiFiSync fail-closed**: `camera_profile_none` refusal and the generated
  profiles header confirmed in source; 10 profile JSONs on disk.
- **FilmPost universal**: `build_wsl.sh` contains no universal arm (verified
  by grep) — universal packaging remains macOS-script-only, as §3.3 states.
- **Stock geometry**: `stock_*.rs` declarations measured identical across the
  four verified bodies (EC u32[96] except 7M3 u16[96]; FC u16[96]; A0/A1/B2
  i16[9]); DFE front-end bit-identity across 6400/6400A/ZV-E10 is map C23.

Remaining unknowns (unchanged in kind): 42/61 MP table geometry has no in-repo
evidence either way; ILCE-6600 has a WiFiSync profile but no loader target;
whether the shipped universal FilmSimulations.mod's 2-target subset is a
deliberate release choice cannot be settled from the tree alone.
- **Universal rebuild (2026-12-08, user-requested)**: `bionz-cli` rebuilt in WSL
  (skeleton is `include_bytes!`-embedded, so the binary had to be refreshed to
  pick up the current template), then
  `live-mod mods/film_sims/presets --targets a6400,a6400_8257,a7c_203,a7m3_404`
  packed 13 looks with none skipped; installed over
  `mods/film_sims/FilmSimulations.mod` (174,036 B, SHA-256 `140739b0…`).
  Verified by independent parse (4 TGT1 entries ≡ 4 LVT1 targets, trailer ends
  exactly at EOF) and `cargo test -p bionz-preset` (55 passed). The previous
  2-target subset is superseded; §3.3/§5 updated accordingly.

# E0823: Physical ILCE-6400 (8.2.5.7) Hardware Verification of Hookless `SMNU` `MovieFilmSims.mod` (13 Looks in `PP8`)

- **Date:** 2026-12-02
- **Scope:** Physical Sony `ILCE-6400` FW 2.00 (`8.2.5.7`, live `oril_id 644d3380`) hardware verification of hookless `SMNU` `MovieFilmSims.mod` (`MVS2`, 0 hooks, 0 relocations, 13 Fujifilm & film looks) in Movie `PP8` (`S-Log3` + `S-Gamut3.Cine`), including BT.709 `Record-31 EC` exposure/contrast calibration (`GAMMA_ARRI`-anchored) and 4-row `SMNU` submenu simplification.
- **Inputs & Tool Identities:**
  - Physical camera: Sony `ILCE-6400` FW 2.00 retail `8.2.5.7` (`oril_id 644d3380`, USB `054C:0CA7`) running `mlv2` (`core.bin` + `mlv2_guard_arm`) alongside `FilmSimulations.mod` and `MenuTouchFull.mod`.
  - Template: `mods/film_sims/movie_smnu/movie_smnu_template.c` (`MVS2`, 0 hooks, 0 relocs) -> `apps/isp-studio/crates/bionz-preset/assets/movie_smnu_template.mod` (`58,916 B`, SHA-256 `7df55a3ffb0b6f560065bc3c37487d61b332c28a4ca8b243b72174e2d248c1e4`).
  - Built mod: `mods/film_sims/MovieFilmSims.mod` (`59,476 B`, SHA-256 `9dd25059ea9320e9edefbfa284132d2e979f58e7bb0f3e7bb7ef52f999a02f2a`, 13 looks: `Acros`, `Astia`, `Classic Chrome`, `Classic Neg`, `Eterna Bleach Bypass`, `ETERNA`, `Gold 200`, `Nostalgic Neg`, `Portra 400`, `Pro Negative`, `Reala Ace`, `Velvia`, `Vision3 800T`).
  - Camera log receipt: `/tmp_bt/mods/movie_film_sims.log` (`995 B`, captured via `tools/camera_debugger.py exec "cat /tmp_bt/mods/movie_film_sims.log"`).

## 1. Hardware Findings & Calibration History

1. **Hookless `SMNU` solves Movie-mode `ACTION` popup & `COLOR_B8` refresh:**
   - Earlier `ACTION`-mode Movie experiments (`LVM1`) triggered Sony's Movie-mode *"This operation or setting is not available as follows"* popup and did not trigger Sony's `E0555` menu-exit `COLOR_B8` recompute while scrolling in Live View.
   - Converting `MovieFilmSims.mod` to a hookless `SMOD_V2_FLAG_SUBMENU` (`SMNU`, 0 hooks, 0 relocs) eliminated the popup, ran without conflict alongside Photo `FilmSimulations.mod` and `MenuTouchFull.mod`, and updated all four `8.2.5.7` Movie `PP8` ISP targets cleanly upon pressing `MENU` to return to Live View:
     - `Record-31 EC`: `0x03E3C9D8` (`96 × u32`)
     - `COLOR_B8`: `0x0442E8F8` (`9 × i16`, composed via `compose_movie_b8`)
     - `RefAdr[0]`: `0x04490025` (`1215 B`)
     - `MOV/MON LutMode`: `0x0442D8B8` / `0x0442D8BA` (`+0x150/+0x152`, `E9287`)

2. **BT.709 `Record-31 EC` exposure & contrast calibration (`srgb_eotf` -> `bt709_oetf`, `KNEE = 0.18`):**
   - Un-remapped `compiled_movie` EC (~2.85 stops dark, knot 32 = `125`) and the first `scale=1.0, knee=0.50` remap (knot 16 = `320`, knot 32 = `462`, knot 56 = `882`) were bracketed on real hardware; the `knee=0.50` curve looked washed out in `PP8` (especially on `Acros`).
   - Anchoring `remap_slog3_ec_camera_scale()` in `apps/isp-studio/crates/bionz-preset/src/smod_v2.rs` to hardware-verified `Arrivederci` `GAMMA_ARRI` (`E0555`/`E0610`) via `srgb_eotf` -> `bt709_oetf` and `KNEE = 0.18` (`Acros`: `k16 = 259`, `k32 = 408`, `k56 = 761` vs `GAMMA_ARRI` `261 / 401 / 704`) eliminated the washout on real hardware.

3. **4-row `SMNU` submenu UX:**
   - Removed the redundant `Group` row; `MovieFilmSims >` now exposes 4 rows (`Mode` defaulting to `S-Log3 (PP8)`, `Fuji Classic`, `Fuji Modern` with `---` at index 0, and `Film & B&W` with `---` at index 0) so 1 tap selects `ETERNA` or `Acros` and cycling back to `---` cleanly falls back to the active group.

## 2. Physical Hardware Observation (`/tmp_bt/mods/movie_film_sims.log`)

- Confirmed `/tmp_bt/mods/MovieFilmSims.mod` (`59,476 B`) loaded and logged clean transitions across **all 13 looks** (`0x00`–`0x0c`) in Movie `PP8` (`mode=0x00`):
  - Initial `movie_on 00000001` (`Astia`) -> cycled `00000002` (`Classic Chrome`), `00000003` (`Classic Neg`), `00000009` (`Pro Negative`), `0000000b` (`Velvia`).
  - 1-tap `Film & B&W` (`00020000` `Acros`), `00020006` (`Gold 200`), `00020008` (`Portra 400`), `0002000c` (`Vision3 800T`).
  - `Fuji Modern` (`00010004` `Eterna Bleach Bypass`, `00010005` `ETERNA`, `00010007` `Nostalgic Neg`, `0001000a` `Reala Ace`).
  - Clean `OFF` / `ON` cycle: `movie_off 00000000` restored stock tables, and re-enabling (`movie_on 00020000`) cleanly resumed `Acros`.
  - User confirmed visually on the live camera that colors/monochrome changed across looks and the `PP8` washout issue was resolved.

## 3. Offline Verification (Post-Build `9dd25059...`)

- `cargo test --manifest-path apps/isp-studio/Cargo.toml -p bionz-preset -p bionz-cli --quiet`: **66/66 PASS** (`51` + `15`).
- `./venv/bin/python -m unittest mods.film_sims.live_picker.test_mod_v2_unicorn tests.test_mod_manager tests.test_repository_layout -q`: **101/101 PASS**.
- `./venv/bin/python -m tools.research.knowledge_map check`: **OK**.
- `./venv/bin/python -m tools.research.ci_check --summary`: **6/6 PASS** (`129/129` guardrail tests).

## 4. Remaining Opens

- Record an in-camera XAVC S MP4 clip in Movie `PP8` to measure baked-in MP4 color/exposure parity alongside the Live View verification.
- Verify Movie `Mode: Standard (PP Off)` on physical hardware (`E0822` noted Movie `PP Off` bypasses Photo's `Standard` Creative Style `A0/A1/B2` + `EC_REC28`, so Movie `PP Off` may use its own matrix/EC slot).
- Long-term UX (`unified_ribbon_touch_ux_plan.md`): single-list radio submenu in `mlv2` (`1`-tap auto-exit) and unified Photo + Movie + `FilmPost` ribbon with profile auto-gating.

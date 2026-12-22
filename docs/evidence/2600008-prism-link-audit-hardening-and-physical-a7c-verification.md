# E2600008 — Prism Link Audit Hardening, Camlink Reuse, and Physical ILCE-7C FW 2.03 Verification

- **Date:** 2026-12-22
- **Target:** Physical `ILCE-7C` FW 2.03 (`a7c_203`, `im.elf` `pid=162`); `ILCE-6400` remains QEMU-only.
- **Scope:** Volatile RAM / PC Remote verification of rebuilt `PrismLink.mod` (`31,432 B`, `code_bytes=27,800` mod 8 == 0, `sha256: 0a7615a14ef735f32b974afbaf0caf918086b8127d42983af4ec11210962de4f`), `tools/research/camlink/`, `tools/research/prism_check.py`, `tools/research/prism_link.py`, and `prism_usb_debugd.elf` (`7,452 B`, `sha256: d7d3545c...`).
- **Artifacts (local, git-ignored):**
  - `artifacts/tests/prism-link-a7c203/live_audit_usb_all.json` (`sha256: 0e462cf3571d8d696342d60ecbb3d5c9c5a3d78f37920813307246cfc67c5024`)
  - `artifacts/tests/prism-link-a7c203/live_audit_stage.json`

## 1. Summary

1. **Offline & Unicorn verification (4-iteration audit hardening, `T-01`–`T-148`, 0 Open):**
   - `mods/prism_link/test_prism_link_unicorn.py`: **7/7 OK** (`25.7 s`), including multi-target Phase 2 (`tgt_idx in (1, 3, 6)`), `live_view == 0` HUD gating, multi-chunk `PLR0` EOF auto-disarm + re-seek, out-of-order `PLU0` abort (`plu0_errs`), `vfork` failure (`ERR_IO`), and both `pl_off()` clean-exit (`thread_alive == 0` -> `magic == 0`, `status.json` unlinked) and timeout (`thread_alive == 1` -> `ERR_THREAD thread_timeout`) paths.
   - 9 targeted host modules (`test_camlink`, `test_prism_check`, `test_prism_link_mod`, `test_flash_ram_fast_watch`, `test_reload_mod`, `test_install_mlv2`, `test_camera_transport`, `test_camera_telemetry`, `test_build_mod`): **118/118 OK** (`skipped=2`, WSL Windows-only).
   - `prism_check --backend sim --suite all`: **18/18 PASS**; `ci_check --summary`: **7/7 PASS** (`216` guardrail tests).

2. **Physical `ILCE-7C` FW 2.03 verification (`054C:0D2B` PC Remote + `054C:0D29` Senser):**
   - **Live PC Remote `prism_check --backend usb --ptp-pid 0x0D2B --suite all`** (`pid=162`, monotonic `uptime_ms 429710 -> 452640 -> 457260 -> 459660 -> 485040`, zero reboots): **15/18 PASS**, **1 SKIPPED** (`usb_switch_msc_roundtrip`, requires `--allow-usb-switch`), **2 FAIL** (`mods_json` `ev_thread_mismatch`, `events_uxc` `bytes=0` — both caused by persistent boot loading an older `21,900 B` `core.bin` with `bus_caps=63`, missing `MLV2_BUS_CAP_UI_DISPATCH`).
   - **First physical silicon proof of:**
     - `plu0_uxc_roundtrip`: `PLU0` `.uxc` upload (`16 B`) into `/tmp_bt/mods/uxc/` + readback (`rd='483516715 OK read 16' bytes=16`).
     - `shot cancel` (`482789375 OK shot_cancelled` over Senser; `483549053 OK shot_cancelled` in `74.49 ms` via `shell --jsonl`).
     - Persistent single-handshake `prism_link shell --jsonl` (`status --brief` `72.29–91.13 ms`, `read /proc/uptime 0 64` `92.93 ms`).
     - New `status.json` telemetry fields (`usb_got=1`, `usb_hits=286`, `dbg_pid=0`, `shot_bytes=0`, `cmd_drops=0`, `plu0_errs=0`, `last_msg`) and structured `--json` error + hint output.
   - **Live Senser (`054C:0D29`) checks:** `doctor --json` (`ok=true`, `avail_kib=67064`, `tmp_bt_mounted=true`), `selftest --mode live` (`SUMMARY 6/6`, `helper tid=819`).

## 2. Hardware Hazards & Host Fixes Surfaced

1. **Senser `debugger on` `/dev/usb/usb_extcmd` contention:** Launching `prism_usb_debugd.elf` directly via `prism_link --msc-pid 0x0D29 debugger on` while Senser (`054C:0336`) holds `/dev/usb/usb_extcmd` returned `482795451 OK dbg_running` and immediately triggered a USB disconnect (`"Check the connected device"` on LCD; subsequent cable unplug crashed the camera). **Fix:** `prism_link.py` now refuses `debugger on` over an active Senser session (exit `2`, pointing to `prism_link --ptp usb msc --apply --debugger` from PC Remote; override via `--allow-senser-debugger`).
2. **`sudo` receipt mode `0600`:** `atomic_write_bytes()` in `tools/research/camlink/receipts.py` used `tempfile.mkstemp()` (`0600` root-owned under `sudo`), causing a subsequent non-`sudo` `prism_check --compare` to fail with `PermissionError`. **Fix:** `os.chmod(tmp_path, 0o644)` before `os.replace()` on POSIX.
3. **Cold-boot `install-a2` with `AUTO_ON` `BUS1` mods:** When persistent boot loads `AUTO_ON` `BUS1` mods (`auto_on 12c3b000`, `063bc000`), `EventManager::push` (`libObj.so+0x8a1894`) is already hooked by `BUS1`, so `usb_pc_remote_bin install-a2` refuses cleanly (`rc=-13`) and `prism_autoboot_jit.c` logs `PRISM_AUTOBOOT_ERR install-a2`. Upgrading boot `core.bin` to `BUS1 v2` (`bus_caps=127`) avoids `install-a2` entirely.

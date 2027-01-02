# External receipt: ILCE-7RM4 FW 1.20 Jiritsu USB-chunk RAM launch and Mod Loader v2 verification

Date: 2026-12-30. External contributor receipt. It is not a numbered upstream milestone and does not
advance the ILCE-6400 status snapshot or recorded test count.

Body / Firmware: Sony **ILCE-7RM4** (original a7R IV, distinct from ILCE-7RM4A), firmware **1.20**,
`/version.txt` `39110_04.2020071501`, `fdat.model 0x91030010`, Sony CE Linux `8.2.6.0` (CXD90045
Cortex-A5, VFPv3-D16, no NEON).

Labels: **[P]** physically observed on one ILCE-7RM4 FW 1.20 body, **[U]** ARMv7 Unicorn execution
against locally unpacked FW 1.20 binaries, **[S]** static offline analysis of Sony's public
`Update_ILCE7RM4V120.exe` package. No firmware binaries, camera dumps, compiled `.mod`/`.so`
artifacts, or `.TAR` payloads are included.

## 1. Source firmware and library identities [S]

All hashes were measured locally on files extracted from Sony's public `Update_ILCE7RM4V120.exe`
updater (`358,542,344` B, SHA-256 `0eccb51bf15e8c58c8a06eac51e3ab2c88a2d4f679888d81dc3acec570e0044e`):

| File | Partition | SHA-256 | Notes |
| --- | --- | --- | --- |
| `vmlinux.bin` | `nflasha3` | `a2cf963b25e69a083d97324c381dec22f920ce6438ac3cdd189725f536304ca0` | 4,109,440 B; 24,466 kallsyms |
| `av-cam.bin` | `nflasha3` | `3bef948899700830fb9da4dce716e3197e50f990395ab6a4f42e28d1fa70827c` | 17,404,856 B; ORIL `0x6458D180` / `0x000C7228` |
| `viewUnified2.so` | `nflasha15` | `62a1c21941e54c40e6840a5866d05df1b534f54b9af4e8eb416505b09a7c2e9e` | RX `0x9C98F4`, `.bss` end `0xC2FDC8` |
| `libObj.so` | `nflasha15` | `5b3a17ca22a959e369f65884690b115584b69921859278303b700aee22919999` | Direct `g_pEvtMgr +0x145ED18` |
| `libtestcmd.so` | `nflasha15` | `ec48b60a6714d669001678913d9f23f17caa7154d56c67de8c5a08461fa5a49c` | Shim cave `+0x2800` (2,048 B) |
| `libJiritsu.so` | `nflasha15` | `e25d58df79e4f6ebd4934c8e434048cf4031d64e1d4ab2f50cb0ff4d9ec0cec5` | `cmd_mask 0x4000`, `SET_FILE2 -> dlopen` |
| `libInfraUsbCmn.so` | `nflasha15` | `0c76cfc895cee2b10ea0970ebb83f3e0f803e8ba5530b88ba7c670c8f1dccf34` | `ptbl_did` at `0x1BFAC` |
| `accel.ko` | `nflasha15` | `77dbec66a79302a170f89c4e3187616722ce939a5cefce530eb51c707272eb56` | `psm_dig_level_m` kernel-wait thread |

## 2. USB identity and `libJiritsu.so` command map [S][P]

- **[S] BK4 DID-to-PID trace:** Decoding `libInfraUsbCmn.so` against all 28 packaged BK4 presets maps
  DID `0x00` (unit `0x00E7002E`) to Mass Storage PID **`0x0CCA`** (also listed in `config.yaml`),
  DID `0x0B` (`0x00E7002F`) to MTP `0x0CCB`, and DID `0x3B` (`0x00E70035`) to PC Remote `0x0CCC`.
  ILCE-7RM4A PIDs `0x0D9C`/`0x0D9D` are absent.
- **[S] `libJiritsu.so` disassembly (`e25d58df...`):**
  - Literal strings `/tmp/jiritsu/libJit.so` (`0x9978`), `/tmp/jmode` (`0x90F4`), and `@JIRITSU_MODE`
    (`0x226D3`) are present.
  - `CImJiritsu::jit_thread` (`0x74B9`) masks the command word at `0x7580`/`0x7584`
    (`and r3, r3, #0xf000; cmp.w r3, #0x4000`), confirming **`cmd_mask = 0x4000`** (identical to
    ILCE-7M3 FW 4.04 in E0811 and ILCE-7RM4A FW 1.13 in E0897).
  - Top and inner `tbb` dispatchers match the E0811/E0897 command map: `MOUNT` (`0x02` -> `0x64F1`),
    `SET_FILE_PATH` (`0x0F` -> `0x52C9`), `SET_FILE2` (`0x10` -> `0x5B21`, calling `dlopen@plt` at
    `0x5DC0` on `"/tmp/jiritsu/libJit.so"`), `GET_FILE2` (`0x11` -> `0x6009`), and `FILE_DELETE2`
    (`0x12` -> `0x5F39`).
- **[P] Physical USB enumeration:** Connecting the ILCE-7RM4 FW 1.20 body in Mass Storage mode
  enumerated `054C:0CCA`, authenticated into Senser Service Mode as `054C:0336`, and accepted
  `JIRITSU_MOUNT` (`0x4002`) under stock service authentication.

## 3. Volatile USB-chunk RAM launch, Mods tab, and cold-restart rollback [U][P]

- **[U] Offline Mod Loader v2 layout and guard:** Hook sites (`set_root +0x6D7AB4`, `refresh +0x6D7EF8`,
  `open_item +0x6D84BC`, `MENU_REFRESH +0x6D8588`, `.bss` anchor `+0xC2FDC8`) and guard freeze skip
  (`psm_dig_level_m`) were verified in ARMv7 Unicorn against the unpacked FW 1.20 libraries, including
  cross-target refusal against `ilce_7rm4a`, `ilce_7m3`, `a7c_203`, and `ilce_6400`
  (`AlphaPrism-dev/prism-loader#10`).
- **[P] Physical volatile USB-chunk RAM launch:** Using the USB-chunk route (`card_route=False`,
  `cmd_mask=0x4000`, 16,000 B `SET_FILE2` chunks to `../../tmp_bt/mlv2/p000..pNNN`, reader-free
  `libJit.so` under 64 KiB removed via `FILE_DELETE2` after `dlopen`):
  - The on-camera launcher (`ram_launch_ilce7m3_usb.sh`) reassembled and verified `MLV2.TAR` in
    `/tmp_bt` tmpfs with `/bin/busybox sha256sum`, passed stock pre-check
    (`STATE hooks=stock v1_build=-1 shim=zero`), and installed the v2 shim and core in RAM.
  - Polling `../../tmp_bt/mlv2/receipt` over `GET_FILE2` (`0x4011`) succeeded on FW 1.20 and returned
    the terminal marker **`A7M3_RAM_USB_DONE`**, confirming parent-traversal receipt reads on this body.
  - The pre/post persistence audit reported `/etc/ld.so.preload` absent and the `/setting` manifest
    unchanged (`A7M3_RAM_PERSISTENT_UNCHANGED`).
  - The 7th **Mods** tab rendered in the camera menu and loaded runtime mods from `/tmp_bt/mods`.
- **[P] Stock cold-restart rollback:** As recorded for ILCE-6400 (E0895) and ILCE-7RM4A (E0902),
  the body's power switch enters suspend-to-RAM and preserves `/tmp_bt`. Pulling the battery performs
  a true cold restart, clearing `/tmp_bt` and returning `im.elf` and the camera menu cleanly to stock
  with no persistent flash modifications.

## 4. Target ID, alias ownership, and companion PRs

- Canonical target ID: **`ilce_7rm4`** (`ILCE-7RM4`, FW `1.20`, `39110_04.2020071501`).
- Alias ownership (zero cross-table collision):
  - `ilce_7rm4` owns `("ilce_7rm4", "a7rm4", "a7r4", "ilce_7rm4_120")`.
  - `ilce_7rm4_usb` owns `("ilce_7rm4_usb", "a7rm4_usb", "a7r4_usb", "ilce_7rm4_120_usb")`.
  - Existing `"a7riv"` -> `"ilce_7rm4a"` and `"a7riv_usb"` -> `"ilce_7rm4a_usb"` mappings in
    `tools/research/jiritsu_ram_install.py` stay unchanged.
- Companion PR series and merge order:
  `AlphaPrism-dev/devices#3` -> `AlphaPrism-dev/prism-loader#10` -> `AlphaPrism-dev/prism-mods#24` ->
  this `prism-research` PR -> `AlphaPrism-dev/prism-manager#7`.

## 5. Limits and non-claims

- Observed on one physical ILCE-7RM4 body running FW 1.20 (`39110_04.2020071501`); earlier firmware
  revisions (e.g., 1.00 or 1.10) were not analyzed and must not be assumed offset-compatible.
- Native Senser FileControl persistent debugger installation stays fail-closed (`"unverified"` digests
  in `usb_debugger_compat.py`); only the volatile Jiritsu USB-chunk RAM route is enabled.
- Direct on-camera SD-card reading (`card_route=True`) was not used; both `ilce_7rm4` and
  `ilce_7rm4_usb` select the USB-chunk transport (`card_route=False`).
- Physical observations are contributor-reported and have not yet been independently reproduced by
  upstream maintainers.

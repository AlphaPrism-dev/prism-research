# Sony BIONZ X Mods & Camera Emulator

Reversible mods for Sony **BIONZ X** cameras (a6400, a6400A, a6100, ZV-E10), and emulators
that boot the real camera firmware on a PC. Every claim below links to a dated evidence record.

**[Install mods](#install-in-5-minutes)** · **[What works](#what-works-today)** · **[Is it safe?](#is-it-safe-how-do-i-undo-it)** · **[Help us test](#help-us-test)** · **[Developers](docs/DEVELOPERS.md)** · **[All docs](docs/INDEX.md)**

---

## What works today

Status labels ([definitions](docs/STATUS_LABELS.md)): **Verified on camera** · **Emulator only** (Unicorn/QEMU) · **Not run on a camera yet**.

| Mod | What it does | Status |
| :--- | :--- | :--- |
| **[Fujifilm Film Simulations & FilmPost](mods/film_sims/README.md)** | 13 film looks and companion JPEG effects | **Verified on camera** on `ILCE-6400` 2.00 `8.2.5.7` ([E0822](docs/evidence/0822-a6400-8257-physical-hardware-filmsims-and-mlv2-post-menu-fix.md), [E0823](docs/evidence/0823-a6400-8257-physical-hardware-movie-film-sims.md)). FilmSimulations on `ILCE-7C` 2.03 covered stills and Movie PP Off / PP8 live view ([E0888](docs/evidence/0888-ilce-7c-203-automated-filmsims-verification.md)). The [ILCE-7M3 4.04 LCC1 results](docs/evidence/notes/2026-12-08-multibody-liro-cc-and-zerotouch-learnings.md) cover stills only. **Emulator only** on `ILCE-6400` `8.2.6.0` ([Unicorn target selection](mods/film_sims/live_picker/test_mod_v2_unicorn.py)). |
| [MenuTouchFull](mods/menu_touch_full/README.md) | Tap tabs, swipe pages and use dropdowns in Sony's menu with the touchscreen | **Verified on camera:** `ILCE-6400` ([E0520](docs/evidence/0520-mtf2-full-menu-touch-verified-on-a6400.md)), `ZV-E10` by direct RAM injection ([guide](tools/native_camera/zve10/README.md)) |
| [SilentShutterUnlock](mods/silent_shutter_unlock/README.md) | Picture Profile, Picture Effect, Auto HDR/DRO, Multi Frame NR and exposure modes during Silent Shooting | A physical `ILCE-6400` running 2.00 was tested with v5. **Emulator only** for combined v6 (24 unlocked and four preserved cases). |
| [Arrivederci](mods/arri_isp/arrivederci/README.md) | ARRI LogC3 Classic tone curve and fitted color matrix for PP S-Log3 / S-Gamut3.Cine | **Verified on camera:** `ILCE-6400` RAM stage ([E0556](docs/evidence/0556-arrivederci-classic-fitted-matrix.md)). **Turn it OFF before power-off** (see below) |
| PhotonBin 6MP | 6 MP low-light 16-bit `.ARW` with high conversion gain | **Verified on camera:** `ILCE-6100` ([E9104](docs/evidence/9104-a6100-photonbin-6mp-port.md)); **Emulator only** on `ILCE-6400A` ([E0680](docs/evidence/0680-photonbin-6mp-and-mlv2-nested-submenus.md)) |
| [Rear LCD 60 fps](docs/evidence/0740-rear-lcd-60fps-high-quality-mod.md) | 59.94 fps live view on the rear LCD with Display Quality High | [E0740](docs/evidence/0740-rear-lcd-60fps-high-quality-mod.md) covers offline and Unicorn checks. The owner [reported one ILCE-6400 `8.2.5.7` trial](mods/rear_lcd_60fps/README.md) on 2026-12-04 without a log. The camera result remains unverified. |
| [Remote Keypad](mods/remote_keypad/README.md) | Press MENU, Fn, C1, Enter, Play and the four arrows from a computer over PC Remote (PTP) | **Emulator only** (QEMU, [E0820](docs/evidence/0820-qemu-pc-remote-0x9207-controls-and-remote-keypad.md)); never run on a camera |
| [WiFiSync](mods/wifisync/README.md) | Background JPEG and RAW transfer over Wi-Fi | An `ILCE-6400` 2.00 (`8.2.6.0`) served JPEG and RAW files with test build `4b582710` ([E0894, physical camera](docs/evidence/0894-wifisync-capture-hook-fires-in-qemu-on-ilce-6400-8260.md)). Transfer speed and clean hook removal remain unverified on hardware. |
| [Open Gate 3:2](mods/open_gate/README.md) | Experimental 3:2 movie recording | [E0741](docs/evidence/0741-open-gate-32-mode10-smod-v2.md) tested `OpenGate32.mod` in emulation. Separate `OpenGate.mod` trials on `ILCE-6400` `8.2.6.0` recorded [HD](docs/evidence/0895-a6400-opengate-v3-4k-wrap-and-5k1-fixes.md) and [cropped 4K](docs/evidence/0896-a6400-opengate-v3-6k-vmax-and-lcd-desqueeze.md) with 3:2 display metadata on 16:9 video. [4K cadence issues](docs/evidence/0897-a6400-opengate-5k1-v3-smooth-24p.md) and [native 3:2 encoding](docs/map/coverage.toml) remain open. |

More mods, formats and per-build notes: [mods/README.md](mods/README.md).

### Cameras

| Camera | Level |
| :--- | :--- |
| `ILCE-6400` | Mods and SD auto-boot verified on camera; full-system QEMU + user-space Unicorn emulation (HLE codecs, synthetic sensor data) |
| `ILCE-6400A` | Mods and SD auto-boot verified in QEMU ([`mods/ilce_6400a/`](mods/ilce_6400a/README.md)) |
| `ILCE-6100` | PhotonBin 6MP and Mod Loader v2 SD boot verified on camera |
| `DSC-RX100M7` | Firmware 1.00, build `29110_03.2021050601`. The build CLI selects the original Phase B menu core. Verified offline against the owner's release. [Target guide](docs/evidence/mods/rx100m7-phase-b-core.md) |
| `ZV-E10` | Direct RAM touch tests ran on camera. [Mod Loader v2 for 2.02](docs/evidence/2770-zve10-202-mod-loader-v2-target-and-two-hand-resolved-sites.md) has offline checks. Physical loader qualification remains open. |
| `ILCE-7C` | [Physical FilmSimulations tests on 2.03](docs/evidence/0888-ilce-7c-203-automated-filmsims-verification.md) and [experimental QEMU support](docs/evidence/9203-ilce-7c-qemu-and-mlv2-port.md) |
| `ILCE-7M3` | [Physical RAM loader and stills tests on 4.04](docs/evidence/0867-ilce-7m3-404-android-ram-loader-colour-folder-exclusion-and-film-sims-3d-err22.md). The [movie colour path](docs/evidence/0870-ilce-7m3-404-film-sims-3d-movie-colour-path.md) was traced in QEMU. |
| `ILCE-7RM4A` | [Volatile installer tested in QEMU on 1.13](docs/evidence/0899-ilce-7rm4a-113-card-route-run-installer-and-qemu-revalidation.md). Physical installation remains unverified. |
| `ILCE-6600` | Reference profile with offline symbol and USB ID mapping |
| `ILCE-6700` (BIONZ XR) | Research only. [AP-only QEMU probes](docs/evidence/9452-a6700-m0-input-gpe-spc-texture-wrap-main-menu-navigated-across-pages-menu-back-and-play-no-card-screen.md) rendered the shooting display and navigated menus with stand-in CP replies. In [AP/CP co-simulation](docs/a6700-cp/NEXT_SESSION.md), E9772 still waits for the lens interface to settle (F31-H18). See [milestones](docs/a6700-cp/MILESTONES.md) and the [evidence index](docs/a6700-cp/FINDINGS.md). |

Another Sony body? See [Adding a BIONZ X camera](docs/ADDING_A_BIONZX_CAMERA.md).

---

## Install in 5 minutes

Windows, `ILCE-6400` / `ILCE-6400A` / `ILCE-6100`, no coding:

1. Install [Python 3.11+](https://www.python.org/downloads/) with **"Add python.exe to PATH"** (or use a `BionzX-Mod-Manager.exe` release).
2. Double-click [`scripts/launch_mod_manager.bat`](scripts/launch_mod_manager.bat) (macOS/Linux: [`scripts/launch_mod_manager.sh`](scripts/launch_mod_manager.sh)).
3. Click **Download Official Release** when asked.
4. On the camera: `MENU → Setup → USB Connection` → **Mass Storage**. Connect USB and click **Scan Camera**.
5. Switch the mods you want **ON**, click **1-Click Install to Camera**, unplug, and open `MENU → Mods`.

Full guide: [Mod Manager](docs/MOD_MANAGER_GUI.md).

---

## Is it safe? How do I undo it?

- **Nothing is flashed.** Mods live in camera RAM through Mod Loader v2. Internal firmware partitions are never written.
- **Power-off can preserve mod state.** On one `ILCE-6400` `8.2.6.0`, [WiFiSync survived twelve OFF/ON cycles](docs/evidence/0895-ilce-6400-8260-power-switch-off-is-suspend-to-ram-with-ddr-self-refresh.md) because the switch suspends the camera to RAM. Sony also saves some settings at power-off. **Arrivederci's color matrix is one of them**, so turn Arrivederci **OFF** in `MENU → Mods` before you switch the camera off. A battery pull does not undo it. If you forget, follow the [verified recovery](mods/arri_isp/arrivederci/README.md#color-matrix-persistence-reversible-by-design): ON, OFF, a Color Mode round trip, then a normal power-off.
- **Check the camera and firmware build.** Use only loader and mod packages that list your exact target. Some packages support multiple builds.
- **Read-only first.** Check [camera access rules](AGENTS.MD) before diagnostics. Writes and mode changes require explicit scope. Bulk memory scans have rebooted a camera.

---

## Help us test

Most rows above say **Not run on a camera yet** because nobody has run them on that body.
If you have the camera:

1. Run the mod or kit as its README says.
2. Open a **[Physical test report](.github/ISSUE_TEMPLATE/physical-test-report.yml)** issue: camera, firmware version, kit commit, what each step printed, what the screen showed, and the log zip.
3. A failed run is as useful as a working one. Say exactly what happened.

---

## For developers

About 90 % of the work runs offline: a QEMU machine family that boots captured firmware to the real
Sony menu ([`emulators/qemu-a6400/`](emulators/qemu-a6400/README.md)) and a fast Unicorn engine
that checks mods and OS contracts in CI ([`src/a6400/`](src/a6400/README.md)). Start with
the **[Interactive Contributor Portal](https://ivica00.github.io/bionz-x-research/)** or
[docs/DEVELOPERS.md](docs/DEVELOPERS.md); USB video work is in [UVC / PTP](docs/CONTRIBUTING_UVC_PTP.md).

```bash
pip install -r requirements.txt
python -m unittest discover -s tests -q
```

The last recorded full offline suite had 4616 tests (2026-11-30, [`docs/TOOLCHAIN.md`](docs/TOOLCHAIN.md)); skips are never counted as passes. Latest Tier 1 RE record: [`E9889`](docs/evidence/9889-libmpr-retained-media-evidence-accounting.md).

![Research status: demonstrated results and remaining boundaries](docs/images/research-status.svg?v=aa151cc5f10c)

[Test suite growth over time](docs/images/test-growth.svg) · [av-cam.bin deep-analysis progress](docs/images/avcam-status.svg) · [DFE output-path progress](docs/DFEOUT_RESEARCH_MAP.md) · [Current technical state](docs/CURRENT_STATE.md) · [Knowledge map](docs/map/README.md)

### Repository map

| Folder | What's inside |
| :--- | :--- |
| [`mods/`](mods/README.md) | Camera mods and install guides |
| [`apps/`](apps/README.md) | BIONZ Look Lab, LUT converter, Android clients, camera daemon |
| [`emulators/`](emulators/README.md) | QEMU machines (`sony-a6400` family, a6700, a6000) |
| `src/a6400/` | Python package: Unicorn engine, camera profiles, Mod Manager logic, USB debugger |
| `tools/` | Research tools (`python -m tools.research.<tool>`), Mod Manager UI, native helpers |
| `tests/` | Offline test suite |
| `scripts/` | Launchers and build scripts (Windows + macOS/Linux) |
| [`research/`](research/README.md) | Preserved prototypes, read-only probes, telemetry captures |
| [`docs/`](docs/INDEX.md) | Guides, [knowledge map](docs/map/README.md), [evidence records](docs/evidence/README.md) |

Layout details: [docs/REPOSITORY.md](docs/REPOSITORY.md).

---

## Credits

- [taylptrsn](https://github.com/taylptrsn): flagship [Fujifilm Film Simulations & FilmPost](mods/film_sims/README.md) mods and BIONZ Look Lab hardware calibration.
- [ma1co/Sony-PMCA-RE](https://github.com/ma1co/Sony-PMCA-RE): the USB service-mode switch the Mod Manager builds on.
- [ma1co/fwtool.py](https://github.com/ma1co/fwtool.py) and [DavidBuchanan314/fwtool.py](https://github.com/DavidBuchanan314/fwtool.py): firmware unpacking.
- [Oein/a5000-emulator](https://github.com/Oein/a5000-emulator) by Park SungHyun (Oein): clean-room reference for DMP SMAPH/P3D GPU commands, interrupt pre-routing and `im.elf` UI bring-up.
- Everyone who sent physical test reports. More upstream work: [docs/RELATED_REPOSITORIES.md](docs/RELATED_REPOSITORIES.md).

Independent research; not affiliated with or endorsed by Sony. Sony, a6400, ILCE-6400 and BIONZ X
are trademarks of their respective owners. [Contributing](CONTRIBUTING.MD) · [Roadmap](docs/ROADMAP.md) · [Agent rules](AGENTS.MD)

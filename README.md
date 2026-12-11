# Sony BIONZ X Mods & Camera Emulator

Reversible mods for Sony **BIONZ X** cameras (a6400, a6400A, a6100, ZV-E10), and emulators
that boot the real camera firmware on a PC. Every claim below links to a dated evidence record.

**[Install mods](#install-in-5-minutes)** · **[What works](#what-works-today)** · **[Is it safe?](#is-it-safe-how-do-i-undo-it)** · **[Help us test](#help-us-test)** · **[Developers](docs/DEVELOPERS.md)** · **[All docs](docs/INDEX.md)**

---

## What works today

Status labels ([definitions](docs/STATUS_LABELS.md)): **Verified on camera** · **Emulator only** (Unicorn/QEMU) · **Not run on a camera yet**.

| Mod | What it does | Status |
| :--- | :--- | :--- |
| **[Fujifilm Film Simulations & FilmPost](mods/film_sims/README.md)** | 13 Fujifilm & film looks across Photo & Movie (`PP Off` + `S-Log3 PP8`) with Live View ribbon, plus companion in-camera JPEG grain, halation & Color Chrome (`FilmPost`), built in [BIONZ Look Lab](docs/BIONZ_LOOK_LAB.md) | **Verified on camera:** `ILCE-6400` 2.00 (`8.2.5.7`; [E0822](docs/evidence/0822-a6400-8257-physical-hardware-filmsims-and-mlv2-post-menu-fix.md), [E0823](docs/evidence/0823-a6400-8257-physical-hardware-movie-film-sims.md)), `ILCE-7C` 2.03 & `ILCE-7M3` 4.04 (`LCC1` Photo + Movie `PP Off`/`PP8`; [multibody notes](docs/evidence/notes/2026-12-08-multibody-liro-cc-and-zerotouch-learnings.md)); **Emulator only:** `ILCE-6400` `8.2.6.0` ([E9316](docs/evidence/9316-m4-filmsims-round4-hardening-and-qemu-follow-ipc.md)) |
| [MenuTouchFull](mods/menu_touch_full/README.md) | Tap tabs, swipe pages and use dropdowns in Sony's menu with the touchscreen | **Verified on camera:** `ILCE-6400` ([E0520](docs/evidence/0520-mtf2-full-menu-touch-verified-on-a6400.md)), `ZV-E10` by direct RAM injection ([guide](tools/native_camera/zve10/README.md)) |
| [SilentShutterUnlock](mods/silent_shutter_unlock/README.md) | Picture Profile, Picture Effect, Auto HDR/DRO, Multi Frame NR and Auto/SCN while **Silent Shooting** is on | **Verified on camera:** `ILCE-6400` 2.00, RAM-only |
| [Arrivederci](mods/arri_isp/arrivederci/README.md) | ARRI LogC3 Classic tone curve and fitted color matrix for PP S-Log3 / S-Gamut3.Cine | **Verified on camera:** `ILCE-6400` RAM stage ([E0556](docs/evidence/0556-arrivederci-classic-fitted-matrix.md)). **Turn it OFF before power-off** (see below) |
| PhotonBin 6MP | 6 MP low-light 16-bit `.ARW` with high conversion gain | **Verified on camera:** `ILCE-6100` ([E9104](docs/evidence/9104-a6100-photonbin-6mp-port.md)); **Emulator only** on `ILCE-6400A` ([E0680](docs/evidence/0680-photonbin-6mp-and-mlv2-nested-submenus.md)) |
| [Rear LCD 60 fps](docs/evidence/0740-rear-lcd-60fps-high-quality-mod.md) | 59.94 fps live view on the rear LCD with Display Quality High | **Emulator only** ([E0740](docs/evidence/0740-rear-lcd-60fps-high-quality-mod.md)); tried once on a real `ILCE-6400` `8.2.5.7` (owner's observation, 2026-12-04, no log collected, so not Verified on camera) |
| [Remote Keypad](mods/remote_keypad/README.md) | Press MENU, Fn, C1, Enter, Play and the four arrows from a computer over PC Remote (PTP) | **Emulator only** (QEMU, [E0820](docs/evidence/0820-qemu-pc-remote-0x9207-controls-and-remote-keypad.md)); never run on a camera |
| [WiFiSync](mods/wifisync/README.md) | Background `.JPG`/`.ARW` transfer over 5 GHz Wi-Fi | **Not run on a camera yet:** camera half verified offline ([E0698](docs/evidence/0698-wifisync-camera-side-mod.md)); the 5 GHz AP gate is open |
| [Open Gate 3:2](https://github.com/AlphaPrism-dev/prism-mods/tree/de2a2232cf26df3fb9859702fe468336f4f24d78/mods/opengate_v3) | Taller 3:2 movie framing with 3:2 display metadata | **Verified on camera:** HD Mode 10 on `ILCE-6400` 2.00 (`8.2.6.0`, [E0895](docs/evidence/0895-a6400-opengate-v3-4k-wrap-and-5k1-fixes.md)). The sibling project reports physical 4K 5.1K OpenGate clips at 23.976 fps on the same build ([C0335/C0336](https://github.com/AlphaPrism-dev/prism-mods/blob/de2a2232cf26df3fb9859702fe468336f4f24d78/mods/opengate_v3/README.md)). Both paths keep stock encoded dimensions. The 6K Full-Gate revision and rear LCD/EVF desqueeze remain [offline results](docs/OPEN_GATE_RESEARCH_HANDOFF.md#2-verification-status--open-boundaries). |

More mods, formats and per-build notes: [mods/README.md](mods/README.md).

### Cameras

| Camera | Level |
| :--- | :--- |
| `ILCE-6400` | Mods verified on camera ([E0822](docs/evidence/0822-a6400-8257-physical-hardware-filmsims-and-mlv2-post-menu-fix.md), [E0895](docs/evidence/0895-a6400-opengate-v3-4k-wrap-and-5k1-fixes.md)). Full-system QEMU and user-space Unicorn run offline. |
| `ILCE-6400A` | Mods and SD auto-boot verified in QEMU ([E0679](docs/evidence/0679-ilce-6400a-mod-loader-v2-and-mods-port.md), [E0681](docs/evidence/0681-ilce-6400a-standalone-sd-boot-and-exfat-reader.md)). Physical Senser entry is a separate [read-only result](docs/evidence/0668-a6400a-live-senser-entry-and-recovery.md). |
| `ILCE-6100` | PhotonBin 6MP and Mod Loader v2 SD boot verified on firmware 1.00 ([E9104](docs/evidence/9104-a6100-photonbin-6mp-port.md)). |
| `DSC-RX100M7` | Firmware 1.00, build `29110_03.2021050601`. The build CLI selects the original Phase B menu core. Verified offline against the owner's release. [Target guide](docs/evidence/mods/rx100m7-phase-b-core.md) |
| `ZV-E10` | [Touch menu](tools/native_camera/zve10/README.md) verified on camera by direct RAM injection. Mod Loader v2 for firmware 2.02 was [verified offline in Unicorn](docs/evidence/2770-zve10-202-mod-loader-v2-target-and-two-hand-resolved-sites.md). |
| `ILCE-7C` | Film Simulations verified in RAM on firmware 2.03 ([E0888](docs/evidence/0888-ilce-7c-203-automated-filmsims-verification.md)). The experimental [QEMU machine and Mod Loader port](docs/evidence/9203-ilce-7c-qemu-and-mlv2-port.md) are separate offline work. |
| `ILCE-7M3` | Film Simulations verified in RAM on firmware 4.04 ([multibody notes](docs/evidence/notes/2026-12-08-multibody-liro-cc-and-zerotouch-learnings.md)). A RAM-loaded reader opened the slot 2 SD card. The experimental preload loader did not start after warm-boot resume ([E0866](docs/evidence/0866-ilce-7m3-404-slot2-card-reader-and-preload-loader-not-reached-after-resume.md)). |
| `ILCE-6600` · `ILCE-7RM4A` | [Reference profiles](docs/PLATFORM_MODEL.md). The ILCE-7RM4A has a [read-only camera identity receipt](docs/evidence/0646-ilce-7rm4a-physical-usb-identity-and-getmodelinfo.md) and an [offline Mod Loader port](mods/ilce_7rm4a/README.md). |
| `ILCE-6700` (BIONZ XR) | **Offline QEMU research.** AP-only probes render the firmware OSD and navigate MENU with stand-in CP replies ([E9452](docs/evidence/9452-a6700-m0-input-gpe-spc-texture-wrap-main-menu-navigated-across-pages-menu-back-and-play-no-card-screen.md)). AP/CP co-simulation reaches OSD presentation with an opt-in MTG tick ([E9551](docs/evidence/9551-a6700-cosim-mtg-recv-tick-model-unblocks-adf-mode-2-hdmi-parked-frame-drains-and-ap-leaves-init-hdmi-next-boundary-icdt-pcidma-q5-refused.md)). In the recorded frontier the AP waits in AWAIT<1> for the `0x0119` reply parked on the CP ([E9620](docs/evidence/9620-a6700-0x0119-request-parks-in-the-devpanel-pool-release-needs-a-second-message-on-0x90590819.md)). Follow the [research handoff](docs/a6700-cp/NEXT_SESSION.md) and [QEMU repository layout](docs/A6700_SESSION_SETUP.md#0-repository-layout-split-of-2026-12-09). |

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

- **Runtime mods execute in RAM.** Some setup paths write persistent files and Mod Manager also offers [persistent firmware tweaks](docs/MOD_MANAGER_GUI.md#what-you-can-toggle). In a separate ILCE-7M3 experiment, the preload installer wrote to internal `/setting` and `/etc`. The loader did not start after warm-boot resume, and the experiment restored the stock files ([E0866](docs/evidence/0866-ilce-7m3-404-slot2-card-reader-and-preload-loader-not-reached-after-resume.md)).
- **Power-off normally returns the camera to stock.** One exception: Sony saves some settings to its own backup at power-off. **Arrivederci's color matrix is one of them**, so turn Arrivederci **OFF** in `MENU → Mods` before you switch the camera off. A battery pull does not undo it. If you forget, follow the [verified recovery](mods/arri_isp/arrivederci/README.md#color-matrix-persistence-reversible-by-design): ON, OFF, a Color Mode round trip, then a normal power-off.
- **Each camera and firmware build gets its own loader and mods.** Never copy `.mod` files between bodies.
- **Read-only first.** Diagnostic tools read; anything that writes says so and asks first. Bulk `/dev/mem` scans that can reboot a camera are banned ([AGENTS.MD](AGENTS.MD)).

---

## Help us test

A test applies to the camera, firmware build, and feature in its receipt.
The table links to the available camera and emulator results.
If you have the camera:

1. Run the mod or kit as its README says.
2. Open a **[Physical test report](.github/ISSUE_TEMPLATE/physical-test-report.yml)** issue: camera, firmware version, kit commit, what each step printed, what the screen showed, and the log zip.
3. A failed run is as useful as a working one. Say exactly what happened.

---

## For developers

Most development checks run offline. A QEMU machine family boots captured firmware to the real
Sony menu ([`emulators/qemu-a6400/`](emulators/qemu-a6400/README.md)) and a fast Unicorn engine
that checks mods and OS contracts in CI ([`src/a6400/`](src/a6400/README.md)). Start with
the **[Interactive Contributor Portal](https://ivica00.github.io/bionz-x-research/)** or
[docs/DEVELOPERS.md](docs/DEVELOPERS.md); USB video work is in [UVC / PTP](docs/CONTRIBUTING_UVC_PTP.md).

```bash
pip install -r requirements.txt
python -m unittest discover -s tests -q
```

The [2026-12-11 full offline CI run](docs/TOOLCHAIN.md#full-offline-ci-run-on-2026-12-11) reported 6,181 run with 1,013 skipped on Linux, 6,166 run with 1,079 skipped on Windows, and 6,166 run with 1,018 skipped on macOS. The dashboard below shows the 2026-11-30 macOS snapshot of 4,616 tests, including 500 skips. Latest Tier 1 RE record: [`E9631`](docs/evidence/9631-libmpr-m2b-mmgr-playctrl-xavc-proxy-tags.md).

![Research status: demonstrated results and remaining boundaries](docs/images/research-status.svg?v=7148053ad45e)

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

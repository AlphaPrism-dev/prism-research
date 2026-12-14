# AlphaPrism Research (`prism-research`)

Reverse engineering, hardware contracts, dated evidence records, firmware maps, and clean-room analysis tools for Sony **BIONZ X** (`a6400`, `a6400A`, `a6100`, `a6000`, `a5000`, `ZV-E10`, `a7C`, `a7 III`, `a7R IVA`, `RX100 VII`) and **BIONZ XR** (`ILCE-6700`) cameras. Every claim below links to a dated evidence record.

**[AlphaPrism Ecosystem](#alphaprism-ecosystem--which-repo-do-i-need)** · **[What works](#what-works-today)** · **[Install mods](#install-in-5-minutes)** · **[Is it safe?](#is-it-safe-how-do-i-undo-it)** · **[Developers](docs/DEVELOPERS.md)** · **[All docs](docs/INDEX.md)**

---

## AlphaPrism Ecosystem — Which repo do I need?

`AlphaPrism-dev` is split into focused repositories. **Please open issues and pull requests in the owning repository** (see [`CONTRIBUTING.md`](CONTRIBUTING.md)):

| If you are looking for… | Repository |
| :--- | :--- |
| **Reverse engineering, evidence records, firmware maps, research tools** | [`AlphaPrism-dev/prism-research`](https://github.com/AlphaPrism-dev/prism-research) *(this repo)* |
| **Camera mods, manifests, and mod releases** | [`AlphaPrism-dev/prism-mods`](https://github.com/AlphaPrism-dev/prism-mods) |
| **Mod Manager desktop client & installer** | [`AlphaPrism-dev/prism-manager`](https://github.com/AlphaPrism-dev/prism-manager) |
| **SD ELF Loader, payloads, hook tables, Mod Loader v2 SDK** | [`AlphaPrism-dev/prism-loader`](https://github.com/AlphaPrism-dev/prism-loader) |
| **BIONZ Look Lab (desktop/Android) & LUT converter** | [`AlphaPrism-dev/look-lab`](https://github.com/AlphaPrism-dev/look-lab) |
| **QEMU & software emulators (`sony-a6400`, `sony-a6700`, etc.)** | [`AlphaPrism-dev/emulators`](https://github.com/AlphaPrism-dev/emulators) |
| **Sony camera firmware identity database & capabilities** | [`AlphaPrism-dev/devices`](https://github.com/AlphaPrism-dev/devices) |
| **User guides, per-body support pages, mod catalogue** | [`AlphaPrism-dev/website`](https://github.com/AlphaPrism-dev/website) |
| **Multi-repo developer/agent workspace (`repos.lock`)** | [`AlphaPrism-dev/workspace`](https://github.com/AlphaPrism-dev/workspace) |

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
| [Open Gate 3:2](mods/open_gate/README.md) | Full-sensor 3:2 movie recording | **Emulator only:** Unicorn + QEMU ([E0741](docs/evidence/0741-open-gate-32-mode10-smod-v2.md)). Live RAM tests on `ILCE-6400` restore cleanly but no 3:2 clip is recorded yet ([E0752](docs/evidence/0752-a6400-open-gate-a12-to-a19-dual-pipe-live.md)). Guarded [test kit](mods/opengate_a1/kit/README.md) ran once on `ILCE-6400`: OpenGateA1 applies and restores cleanly but the **output stays 16:9** and its MP4 hooks are not on the recording path ([E0757](docs/evidence/0757-opengate-a1-captured-libmpr-hooks-and-fast-loop-kit.md)) |

More mods, formats and per-build notes: [mods/README.md](mods/README.md).

### Cameras

| Camera | Level |
| :--- | :--- |
| `ILCE-6400` | Mods (`FilmSimulations`, `FilmPost`, `Arrivederci`, `OpenGate v3`, `Cine422`, `MenuTouchFull`, `SilentShutterUnlock`, `ModsTabLook`) and SD auto-boot verified on camera; full-system QEMU + user-space Unicorn emulation |
| `ILCE-6400A` | Mods (`11` `SMOD v2` ports) and standalone SD auto-boot verified in QEMU ([`mods/ilce_6400a/`](mods/ilce_6400a/README.md)) |
| `ILCE-6100` | `PhotonBin 6MP` and Mod Loader v2 SD boot verified on camera; `PPUnlock` & `FocusBracket` offline |
| `ILCE-6000` | `Look` (LogC3/S-Log2/B&W/Classic Chrome), `Mods menu` and `PhotonBin 6MP` verified on camera ([receipt](docs/evidence/external-a6000-mods/README.md)); QEMU machine available |
| `ILCE-5000` | Mods menu, `LD_PRELOAD` SD autostart and `SMOD v2` loader verified in emulator ([receipt](docs/evidence/external-a5000-mods/README.md)) |
| `DSC-RX100M7` | Firmware 1.00 (`29110_03.2021050601`): Phase B menu core verified offline against owner's dump ([target guide](docs/evidence/mods/rx100m7-phase-b-core.md)) |
| `ZV-E10` | `MenuTouchFull` (direct RAM injection) and `ISO Min SS` verified on camera; `mlv2 --target zv_e10` offline ([E2770](docs/evidence/2770-zve10-202-mod-loader-v2-target-and-two-hand-resolved-sites.md)) |
| `ILCE-7C` | `FilmSimulations` (`LCC1` Photo + Movie `PP Off`/`PP8`) & `ModsTabLook` verified on camera ([E0888](docs/evidence/0888-ilce-7c-203-automated-filmsims-verification.md)); `sony-a7c` QEMU machine ([E9203](docs/evidence/9203-ilce-7c-qemu-and-mlv2-port.md)) |
| `ILCE-7M3` | `FilmSimulations` (`LCC1` stills) verified on camera via Jiritsu RAM launch ([notes](docs/evidence/notes/2026-12-08-multibody-liro-cc-and-zerotouch-learnings.md)); `FilmPost` offline |
| `ILCE-7RM4A` | Volatile USB-chunk MLv2 install, `ModsTabLook`, and `FilmSimulations` (`13` looks) verified on camera ([E0900](docs/evidence/0900-ilce-7rm4a-113-physical-run-probe-ok-card-read-eio.md)–[E0904](docs/evidence/0904-ilce-7rm4a-113-filmsimulations-on-hardware.md)); `sony-a7rm4a` QEMU |
| `ILCE-6600` | Reference profile: symbols and USB IDs mapped offline, waiting for testers |
| `ILCE-6700` (BIONZ XR) | Research only: AP boots kernel through userspace & first GPE draw; standalone CP AArch64 EL3 loader + `tsk_init` + co-sim link, first OSD post and GO in co-sim (`E9230`–`E9883`). Details: [CP reports](docs/a6700-cp/README.md), [qemu-a6700 map](docs/map/qemu-a6700.md), [milestones](docs/a6700-cp/MILESTONES.md) |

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
- **Power-off normally returns the camera to stock.** One exception: Sony saves some settings to its own backup at power-off. **Arrivederci's color matrix is one of them**, so turn Arrivederci **OFF** in `MENU → Mods` before you switch the camera off. A battery pull does not undo it. If you forget, follow the [verified recovery](mods/arri_isp/arrivederci/README.md#color-matrix-persistence-reversible-by-design): ON, OFF, a Color Mode round trip, then a normal power-off.
- **Each camera and firmware build gets its own loader and mods.** Never copy `.mod` files between bodies.
- **Read-only first.** Diagnostic tools read; anything that writes says so and asks first. Bulk `/dev/mem` scans that can reboot a camera are banned ([AGENTS.md](AGENTS.md)).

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
the **[Interactive Contributor Portal](https://alphaprism-dev.github.io/prism-research/)** or
[docs/DEVELOPERS.md](docs/DEVELOPERS.md); USB video work is in [UVC / PTP](docs/CONTRIBUTING_UVC_PTP.md).

```bash
pip install -r requirements.txt
python -m unittest discover -s tests -q
```

The last recorded full offline suite had 4616 tests (2026-11-30, [`docs/TOOLCHAIN.md`](docs/TOOLCHAIN.md)); skips are never counted as passes. Latest Tier 1 RE record: [`E9905`](docs/evidence/9905-uxc-runtime-loading-and-native-widget-contracts.md).

![Research status: demonstrated results and remaining boundaries](docs/images/research-status.svg?v=fb5c634830ce)

[Test suite growth over time](docs/images/test-growth.svg) · [av-cam.bin deep-analysis progress](docs/images/avcam-status.svg) · [DFE output-path progress](docs/DFEOUT_RESEARCH_MAP.md) · [Current technical state](docs/CURRENT_STATE.md) · [Knowledge map](docs/map/README.md)

### Repository map

| Folder | What's inside |
| :--- | :--- |
| [`mods/`](mods/README.md) | Frozen pre-split copy — active home: [`AlphaPrism-dev/prism-mods`](https://github.com/AlphaPrism-dev/prism-mods) |
| [`apps/`](apps/README.md) | Frozen pre-split copy — active homes: [`look-lab`](https://github.com/AlphaPrism-dev/look-lab), [`prism-manager`](https://github.com/AlphaPrism-dev/prism-manager) |
| [`emulators/`](emulators/README.md) | Frozen pre-split copy — active home: [`AlphaPrism-dev/emulators`](https://github.com/AlphaPrism-dev/emulators) |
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
are trademarks of their respective owners. [Contributing](CONTRIBUTING.md) · [Roadmap](docs/ROADMAP.md) · [Agent rules](AGENTS.md)

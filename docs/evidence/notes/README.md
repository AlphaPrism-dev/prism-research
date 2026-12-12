# Unnumbered notes

Dated investigation notes and status summaries that are not numbered evidence records but
carry findings worth keeping. Each note is listed in a knowledge-map area, so it shows up in
that area's record index. A numbered record supersedes a note on the same subject.

| Note | Area |
| :--- | :--- |
| [2026-11-06 motion sensor findings](2026-11-06-motion-sensor-findings.md) | [hardware-live](../../map/hardware-live.md) |
| [2026-11-21 L3 OSD progress](2026-11-21-l3-osd-progress.md) | [l3-userspace](../../map/l3-userspace.md) |
| [a6100 Picture Profiles status](a6100-picture-profiles.md) | [platform-multidevice](../../map/platform-multidevice.md) |
| [ILCE-6400 FW 2.00 (8.2.5.7) macOS patch notes](ilce6400-fw200-8257-macos-patch-notes.md) | [platform-multidevice](../../map/platform-multidevice.md) |
| [ILCE-7RM3A QEMU boot profile](ilce-7rm3a-qemu.md) | [platform-multidevice](../../map/platform-multidevice.md) |
| [a6400 menu inventory](a6400-menu-inventory.md) | [menu-touch-ui](../../map/menu-touch-ui.md) |
| [2026-12-08 multi-body LIRO CC & zero-touch learnings](2026-12-08-multibody-liro-cc-and-zerotouch-learnings.md) | [platform-multidevice](../../map/platform-multidevice.md) |

## Scope corrections

For the [multi-body notes](2026-12-08-multibody-liro-cc-and-zerotouch-learnings.md), the PC Remote PIDs are
`054C:0CAA` (ILCE-6400), `054C:0D2B` ([ILCE-7C 2.03](../0888-ilce-7c-203-automated-filmsims-verification.md))
and `054C:0C34` (ILCE-7M3). Both [live view](../../../tools/research/ptp_liveview_client.py) and the
[RAM utility](../../../tools/native_camera/mlv2/flash_ram_fast.py) list these values.
The ILCE-7C 2.00 [external receipt](../external-ilce7c-usb-ids/README.md) reports `0D2A` for MTP.

The [ZV-E10 native color reference](zve10-color-pipeline/zve10-native-color-porting-reference.md)
covers v0.3.3. Its ConvSD offset `0x539280` maps to `0x63AFF280` at base `0x635C6000`.
The [four-stage note](zve10-color-pipeline/zve10-four-stage-color-pipeline.md) gives `0x63B01280`.
Treat the generator address as unresolved until checked against the same 2.02 image.

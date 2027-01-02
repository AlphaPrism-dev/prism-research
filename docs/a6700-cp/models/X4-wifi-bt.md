# X4 Wi-Fi/BT module Type1DR (Murata)

Status: model
Audit: partial

Index: [INVENTORY.md](../INVENTORY.md), section 4. Row text moved here unchanged on 2026-12-15 (plan S); the index keeps one compact row.

## Identity

- Side: Aux MCU or module.
- Block: Wi-Fi/BT module Type1DR (Murata).
- Identity (as recorded): Broadcom/Infineon class.
- Bus and side (as recorded): AP UART3 + SDIO.
- Clocks, resets and nets: not recorded in the old row; [U] until a stop names them.

## Status and options

- Status: **model**, default on. `bcm-wlan`: BCM4339 as an SDIO card on the MMC2 host `0xF10D8000`, INTID 210 (not
  MMC1) [O GPL `platform.c`, live dmesg `[MMC2][SDIO]`]. `bt-hci`: H4 controller on uart3 `0xF1003000` [I index].
  No radio and no network backend: scans find nothing, data frames are dropped.
- Driver contract [O klog, emulator]: `bcmdhd.ko` with in-band SDIO interrupt, dongle RAM 0xC0000 at 0x180000,
  `libWlanResource` asserts when `insmod` fails.

## Sources audited

- Not complete: live hardware inventory (MMC2, firmware version) and the driver klog in the emulator.

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |
| CIS, CCCR, backplane, EROM, firmware download, F2 ready | driver klog "Firmware up" | bcmdhd.ko | yes | [O] in emulator |
| CDC ioctls (MAC, version, bands, channels, capability) | "Register interface [wlan0]" | bcmdhd.ko | yes | [I] |
| scan-complete events (empty) | driver event format; not seen in a run | wpa_supplicant | yes | [A] |
| glom (`bus:rxglom`), UHS 1.8 V, WL_REG_ON pin | live chip has them | bcmdhd.ko | no | [A] |

## Code

- emulators `hw/arm/a6700-bcm-wlan.h`, `hw/arm/a6700-bcm-bt.h`, host and option wiring in `hw/arm/sony-a6700.c`

## Open

- Which GPIO is WL_REG_ON (Backup 0x00F905ED/EE) on this body; card power is not modelled.

## Records

- R3
- E6700057

# E6700057 - ILCE-6700 simulator: the BCM4339 Wi-Fi and Bluetooth halves are modelled, default on, and idle

**Date:** 2026-12-24 · **Type:** hardware models (SDIO card and HCI).

Labels: [O] observed in a run, dump or source; [I] inferred; [A] assumed; [U] unknown; [W] upstream lead.
Run ids name directories under `artifacts/a6700-runs/` (git-ignored).

Emulators commits `fe6e879`, `7857e7b`, `d899cd6`..`9bf6765`; prism-research `90335fa12`.

- [O] The live camera has the WLAN card on MMC2 (`0xF10D8000`, INTID 210), firmware 6.37.39.137, op_mode 0x0005.
- `bcm-wlan` (default on): SDIO card, backplane, firmware download and the CDC ioctls the driver uses. `bt-hci` (default on):
  H4 controller on AP uart3 (UART index [I], confirmed in effect).
- [O] The driver brings `wlan0` up at about 2.6 s; with airplane mode the card is removed and reloaded (run `wl-4`).
- [O] The model refuses SDIO glom [A]: with it accepted the unparsed frames timed out the next ioctl and the camera reset.
- [O] With both halves, default settings reach live view, and the network stop event arrives at power-off (E6700056).
- Open: op_mode reads 0x0001 (live 0x0005) [U]; no scan was seen and scan-complete events are untested; no radio or network
  backend; the card power pin is not known; the model state is not in vmstate.
- The earlier build ran `wl-3`/`wl-4`; the landed HEAD of this package was built but not run.

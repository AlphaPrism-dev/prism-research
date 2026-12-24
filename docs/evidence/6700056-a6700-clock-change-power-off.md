# E6700056 - ILCE-6700 simulator: the CP clock change completes, and power-off runs up to the AP's wait for the C2M_OFF line; the supply is not cut yet

**Date:** 2026-12-24 · **Type:** clock, USB power and switch models; open result.

Labels: [O] observed in a run, dump or source; [I] inferred; [A] assumed; [U] unknown; [W] upstream lead.
Run ids name directories under `artifacts/a6700-runs/` (git-ignored).

Emulators commits include `5b471b9`, `8cb295f`, `4524a11`, `d77777e` (`scu-cmd`, `cp-scu-cmd`), `cb5ca50` (CCG command
answers); prism-research `1b7ee53b3`, `db5067a9a`, `cda755b83`.

## 1 Power switch [O unless marked]

- The switch is Darwin P2A (low = on). `power on|off` is a key; the launcher ends with stop reason "powered-off" when
  Darwin drops its supply pin P68.
- XPWR_OFF is AP GPIO 18.6 (kernel `pm.poff=18,6`), wired over the SIO link (version 5) to Darwin P5B [I net].

## 2 Clock change

- AP `upm.ko` writes the mode to SCU +0xF5C, starts it at +0xF58 and polls +0xF60 until it reads the mode. The CP runs the
  same command with its own poll on +0xF58. With both modelled the CP clock state reaches 2 as in the real RAM, the live view
  buffer type is 0x296 again, and the AP's "stop live view" request 0x3007 is answered (runs `pw-s`, `pw-t`).
- Before this the CP answered 0x3007 only after its own timeout of 180 frames.

## 3 Power-off chain [O unless marked]

Run `po-6` with default storage (Wi-Fi and Bluetooth models on, E6700057):

1. `sequence_prepare_power_off` and `sequence_power_off::run` run.
2. All modules' `.inact` calls return (the USB power driver needed CCG command responses).
3. `upm` runs `inacting_cp`: it saves the CP backup and sends request 0x92015d to the CP.
4. It then loops until AP GPIO port 1 bit 3 (C2M_OFF) reads 1. **This is the current stop.**

XPWR_OFF and P68 are not reached. Who raises C2M_OFF is [U]; probably the CP when it has powered down [I]. No level was
added by the host. Work on it continues.

## 4 Storage

- A second start with `--storage-from RUN` kept a changed shutter speed (runs `pw-a`, `pw-b`) although that run never powered
  off. When it was written is [U]. A second start after a clean power-off has not been possible.

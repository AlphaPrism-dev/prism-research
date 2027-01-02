# E6700060 - ILCE-6700 simulator: the power switch ends in "powered-off", a setting is kept on the second start, and the start keys are UP at 3.0 s and ENTER at 4.0 s

**Date:** 2026-12-24 · **Type:** Darwin MFS fix, CP power-off wire, run receipts. Supersedes E6700056 section 3 (the stop at C2M_OFF).

Labels: [O] observed in a run, dump or source; [I] inferred; [A] assumed; [U] unknown; [W] upstream lead.
Run ids name directories under `artifacts/a6700-runs/` (git-ignored).

Emulators commits `af627a5` (`cp-off-net`), `d907b36` (Darwin MFS), `d4c0115`, `8906696`; prism-research `14b8701aa`.

## 1 Chain [O unless marked]

- After request 0x92015d the CP's `upm_cp` task sets GPIO P1.3 (`tomco.txt` `xpoweroff_port_ch=1`, `xpoweroff_port_bit=3`)
  and halts. The AP's `upm.ko` loops in `inacting_cp` until AP port 1 bit 3 (C2M_OFF) reads 1. `cp-off-net` (default on,
  `=off`) carries P1.3 to C2M_OFF over the SPI0 link; a level driven before the link's HELLO is sent once it is open
  (`d4c0115`). That both pins are one board wire is [I]: without the model the AP stays in the wait (runs `po-6`, `po-7`),
  with it the AP goes on (runs `po-8`, `po-9`, `po-16`).
- AP then clears XPWR_OFF, suspends, and Darwin P5B falls. Darwin still did not drop its supply pin P68: every read of the
  PMBus STATUS_WORD ended with a byte count mismatch because the MFS model cleared a threshold-set RDRF too early, so the
  off handler's queue stayed full (run `po-9`). A threshold-set RDRF now stays until FIFO2 is read empty (`d907b36`, [A] as
  the unit's behaviour; the driver relies on it, [O]). This also changes the other multi-byte Darwin I2C reads.

## 2 Receipts [O]

| Run | Keys | Result |
| --- | --- | --- |
| `po-16` | rear dial +3 at 10.5 s, `power off` at 11.0 s (no start keys) | XPWR_OFF line 0 at 15.744 s, P68 off, stop "powered-off" at AP 15.842 s |
| `po-17` | standard start keys, rear dial +3 at 8.0 s (1/60 to 1/125), MENU at 9.5 s, `power off` at 11.0 s | "powered-off" at 15.890 s from the menu; 21 host s per guest s |
| `po-18` | `--storage-from po-17`, standard start keys, PLAY at 9.0 s, `power off` at 11.0 s | shutter speed 1/125 kept; the no-card message on PLAY; "powered-off" at 15.891 s; 18 host s per guest s |

## 3 Start keys [O]

With `d907b36` the battery question ("continue with this battery?") is on the panel from about 2.3 s, before the older
script's ENTER at 5.0 s, and Cancel is preselected: that script now switches the camera off (runs `po-13`, `po-14`, which
did nothing else wrong). The standard start keys are `3000 up tap 100` and `4000 enter tap 100`. The question is asked
again on a second start. [I] It comes earlier because Darwin's queue no longer backs up.

## 4 Limits

- Not tried: power-off while a card picture is shown.
- In `po-18` the exposure compensation value beside the +/- box is empty where `po-17` shows 0.0 [U].
- The kernel log's "not properly unmounted" lines appear on the first start too, so they come from the image [I].

## 5 Commands

```
python -m tools.research.a6700 power-on --run-dir artifacts/a6700-runs/<a> --budget 22 --max-wall 6800 --keys <keys>
python -m tools.research.a6700 power-on --run-dir artifacts/a6700-runs/<b> --budget 22 --storage-from artifacts/a6700-runs/<a> --keys <keys>
```
`<keys>`: the two start keys above, then `8000 dial-rear +3`, `9500 menu tap 100`, `11000 power off`.

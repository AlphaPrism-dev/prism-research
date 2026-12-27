# External receipt: A6000 silent shutter from RAM (ILCE-6000 FW 3.21) — 2026-12-23

External contributor receipt. It is not a numbered upstream milestone and does not advance the a6400
status. Research by voxivoid ([Recipe Lab](https://github.com/voxivoid/recipe-lab-sony-pmca)). One **ILCE-6000**, firmware **3.21**. The body has no
silent shooting in its menu.

Labels: **[P]** physically observed on the camera, **[U]** Unicorn execution of the original code,
**[S]** static analysis, **[I]** inference.

Credit: the two exposure values (shutter mode 0 and the start-line fit) come from
[nicolvus/a6000-fw-decomp](https://github.com/nicolvus/a6000-fw-decomp), whose modified firmware first
showed them. New here: the route needs no flashing, and the blades are stopped by a stock service message.

> **Hazard.** Queue `0x2804BE` also switches power rails. Send only command `0x22`, index 0. Do not use
> the chip's raw memory write commands (`0x12`/`0x16`).

## Inputs

| File | SHA-256 |
| --- | --- |
| `av-cam.bin` (`Update_ILCE6000V321`) | `b60c845ccb90c0ff86b7f62f1f3f2ecda714aa20c37805959ebee2b429e56bb9` |
| `darwin_core.bin` (`0640_darwin`, shutter/power chip) | `5f2be06d9885d154e8e0df46a611d6830d29754b4353f6e82cecfe66dd6a0bf4` |

## 1. The shutter unit

The stock `/usr/bin/sndcmd.elf --sync` sends a `0x140`-byte message to OSAL queue `0x2804BE`, which
av-cam forwards to the shutter/power chip.

| Offset | Value |
| --- | --- |
| `0x00` | `01 01` |
| `0x02` | two sequence bytes (the chip drops a repeat of the last one) |
| `0x08` | `40` |
| `0x18` | `21` (run command) |
| `0x1A` | `22` (command) |
| `0x1C`, `0x1D` | unit `0`; state `0` = off, `1` = on |

- [U] The chip's own request parser (`0x1B8CC`, image based at `0x4200`), given `{0,0}`, clears unit 0's
  flag and reports no shutter unit, coils and motor off. `{0,1}` restores it. The fitted unit type was
  assumed (`0x13`), not read.
- [P] The camera accepted `off`. A shot without the exposure patch was over-exposed, as expected with no
  blade closing the exposure.

## 2. The exposure

av-cam's sensor "set exposure" function (VA `0x436D6F6C`) is hooked at PA `0x836D6FC4` (stock
`58 f8 03 00`, `ldr.w r0, [r8, r3]`), branching into the body of its power-save log branch at PA
`0x836D6F84`. Only when the sensor mode (`[r4+0x170]`) is `0x0B` (stills) it sets ShutMode (`r9`) to 0 and
the start line (`r5`) to `4252 - T/17.135 us`.

- [U] At 1/50, 1/250 and 1/1250, mode `0x0B` behaves as stock code handed ShutMode 0 and that line, and 13
  other modes are unchanged.
- [P] A first version forced the values in every mode and over-exposed live view, because the function
  runs for each live view frame.

## 3. On the camera

- [P] Blades off plus the patch: silent, and photos well exposed by eye at 1/60, 1/250 and 1/1000, with 10
  of 10 at 1/250. Live view normal.
- [P] Still silent after sleep. Normal again after a battery pull. Removing the patch and sending `on` read
  back stock without a reboot.

## 4. Limits

- One body, one firmware, judged by eye. Not tried: bursts, movies, long exposures, autofocus modes,
  other speeds.
- The speed is fixed by the patch and does not follow the dial.
- [I] A full-sensor readout takes about 1/15 s, so moving subjects should skew, and LED or fluorescent
  light may band. Not measured.
- [S] The image holds remains of Sony's own silent shutter setting (command `0x40E3`), but no code was
  found that acts on the stored value.

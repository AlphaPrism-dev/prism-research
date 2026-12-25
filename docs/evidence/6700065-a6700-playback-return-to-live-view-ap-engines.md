# E6700065 - ILCE-6700 simulator: live view returns after playback; the AP's av-cam runs the VGA-cache resize on AP engines

**Date:** 2026-12-24 · **Type:** two AP engine models; runs. Corrects E6700061 section 2.

Labels: [O] observed in a run, dump or source; [I] inferred; [A] assumed; [U] unknown; [W] upstream lead.
Run ids name directories under `artifacts/a6700-runs/` (git-ignored). av-cam addresses are runtime addresses.

Emulators `d029f10`, `9d77f99` (`apsabin`), `6a2a714`, `cd31a72` (`aprc`); both default on with `=off`.

## 1 Who executes the resize

- [O] The CP pulls decode messages of 0xAC bytes and display-resize messages of 0x108 bytes with the appFw reply ids;
  no pulled message has the size of the appFw requests on queue 0x82830752 (0x58 decode, 0x44 resize) (run `pf-1`).
- [I] The receiver of 0x82830752 is the AP's av-cam: it accepts, forwards decodes to the CP and runs the VGA-cache
  resize itself. av-cam code first runs at the request time and starts a hardware job [O].
- [O] With no engine model the job never ended; av-cam's watchdog dumped the registers 0.43 s later and no done message
  came.

## 2 SABIN vector units, `apsabin`

- [O] Units 0xF3070000, 0xF3080000, 0xF3170000, 0xF3180000. Program address at +0x30, header 0x100 below it (magic
  0x91130AAA and a name). Parameter block words at +0x110 are word addresses. Channel interrupts: INTID
  0x2A + 3 x unit + channel.
- [O] The one job of the playback resize is SA_FILL_0x01: a black fill of the 640x480 destination, not the resize.
- [I] Fill block layout (destination, pitch, width, height, pattern). [A] pending bit 0 is the job end, 1 GB/s. Other
  programs are reported and not completed.

## 3 Resize engines, `aprc`

- [O] Units 0xF30A0000, 0xF30B0000, 0xF30C0000, 0xF31A0000, 0xF31B0000, 0xF31C0000 (table of av-cam's RC driver).
  Engine page +0x1000, scaler page +0x2000, the same block and port words as the CP's rc engines.
- [O] The playback job is 1616x1080 to 640x480 on unit 0, format code 0, pixels C then Y.
- [I] INTID 0x22 + unit; only unit 0 has run. Copy jobs, the reverse direction and formats 2 and 3 keep GO and are
  reported [U].

## 4 Results

- [O] Run `eb-5`: the fill completes; av-cam then programs 0xF30A0000 and stops there.
- [O] Run `eb-7` (untraced): PLAY, wheel +1 and -1, half press to a moving live view, PLAY and half press again, PLAY,
  MENU, MENU back to playback, half press to a moving live view.
- [O] One frame (about 67 ms) at the first return shows a zeroed video plane (dark green). [U] whether the camera shows
  anything there.

## 5 Corrections of E6700061

- "The CP accepts the resize request" and "its handler never gets it": **the CP is not the receiver**; av-cam is.
- The missing done message 0x18 was not a CP queue or link fault: av-cam's own hardware job never ended.
- "Live view does not return" no longer holds; MENU from playback and a second return are now run.

## 6 Command

```
python -m tools.research.a6700 power-on --sd-card <card.img> --keys <keys> --budget 19
```
`<keys>`: the two start keys, then `play tap 100`, wheel turns and `shutter-half press`/`release` as in E6700061.

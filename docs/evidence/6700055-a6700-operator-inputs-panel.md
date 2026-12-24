# E6700055 - ILCE-6700 simulator: keys, dials, touch, eye sensor, hinge and the panel's reversal work on the firmware's own paths

**Date:** 2026-12-24 · **Type:** input and panel models; launcher key script.

Labels: [O] observed in a run, dump or source; [I] inferred; [A] assumed; [U] unknown; [W] upstream lead.
Run ids name directories under `artifacts/a6700-runs/` (git-ignored).

Emulators commits include `54cee78`, `996849c`, `a57828d`, `7126164`, `5998c08`, `c95145a`, `d60d161`, `b846cf7`, `e543341`,
`64c7da4`, `dcabfc5`, `c118090`, `78f0c62`; prism-research `4aa3a351d`, `590a1bc6c`.

## 1 Routes [O unless marked]

- Control wheel and C1: AP ADC and GPIO, through the AP's `ap-keys-live` channel, as on the camera (E6700017).
- MENU and PLAY: Darwin pins. Fn, MOVIE, C2, C3, S2, mode dial, lever, hinge and eye pin: CP pins or ADC codes
  (`cp-gpio-pin`, `cp-adc-port`). Shutter half and AF-ON drive the Darwin pin and their CP pin ([I] one switch, two lines).
- `power-on --keys FILE` applies a key script at lockstep boundaries; the web panel uses the same socket.

## 2 Results [O]

| Input | State |
| --- | --- |
| MENU, PLAY, Fn, DISP, mode dial S/M/A, S1 | act on the panel |
| Rear dial, control wheel (`cp-input`) | work |
| Front dial | one detent is one 1/3 step (21 counts per revolution from the real RAM ring configuration) |
| Touch | works from the first tap; the model pulses INT 5 ms [A] after the driver releases reset. A tap on a footer icon opens it |
| Tap on the live view | draws nothing; touch focus needs a lens [I] |
| Eye sensor (i2c0 0x38) | covered switches to the viewfinder layout |
| S2 | reaches the AP as key 0xA7 |
| Hinge | CP sends the reversal to the panel as DCS commands (`cp-panel-dcs`) |

## 3 Panel reversal

- [O] The CP sends DCS 0x36 (selfie 0x40, turned 0xC0, otherwise 0x00) and, when stowed, 0x28 and 0x10 (black panel).
- [I] Bit 6 is top/bottom and bit 7 left/right of the glass. In selfie the OSD is read line-reversed (VPH 0xF42AE208 bit 0 and
  the line gap), so the viewer sees readable text.
- [O] Turned: the firmware turns touch by 180 degrees. Selfie: it does not, and taps then open icons at the opposite corners
  of the model's picture. [U] This conflicts with the axis choice above. A real-camera check would decide it: in selfie,
  does a tap on a footer icon open that icon?
- The web panel shows the picture as a viewer sees it (not looked at in a browser).
- DSI host +0x74 done bit is set after a header write [A]; before, each panel transfer timed out in the firmware.

## 4 Battery

- The launcher default includes a battery stand-in (`darwin-battery-sim`, default on, `=off`). With it the camera asks its
  own question once per start; the key script answers it. No percentage is shown; why is not decoded [U].
- With `=off` the camera blocks with its own message.

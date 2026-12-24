# E6700058 - ILCE-6700 simulator: S2 with a card runs the capture sequence and writes a full raw frame of the test pattern into CP RAM

**Date:** 2026-12-24 · **Type:** sequencer, shutter and still-frame models; development, encoding and the file are not reached.

Labels: [O] observed in a run, dump or source; [I] inferred; [A] assumed; [U] unknown; [W] upstream lead.
Run ids name directories under `artifacts/a6700-runs/` (git-ignored).

Emulators commits include `1bf1ffc`..`c592de5`, `3bc0f20`, `e1f0563`, `056596b`..`2ba0063`, `637f966`, `2a5689e`, `5a5597c`,
`0082b36`, `572d568`, `7de8ac5`; prism-research `401779714`, `b43780a8a`, `ee3ef301a`, `7442162bc`, `d32821489`.

## 1 Sequence [O unless marked]

- The card mounts; the camera writes its database and folders (run `df-capture` series). S2 must be held at least 1 s.
- Lines modelled between CP and Darwin: CAP_REQ (CP P11.26 to Darwin P29), CA reply, EXP_READY, CA_BEFORE_EXP, shutter
  pins and timer. Darwin's shutter sequence runs through exposure and recharge.
- The CP's SGC sequencer interrupts (`cp-sgc-irq`) and the ZPD pre-read events (INTID 0xA2, part of `cp-camcore-events`)
  satisfy the capture function's waits.

## 2 Raw frame

- [O] Raw writer ports 0xF3411380 and 0xF3511380 (two halves of 3136 bytes per line). The camera's ARW tags give 6272 x 4168,
  14 bit, black 512, white 16383 and Sony compressed raw.
- The model writes the test scene in that format (`hw/misc/a6700-arw2.h`: format [W], tone curve points [O], nearest code [A])
  into AIF space 1 (CP physical 0x80000000).
- [O] Run `rw-1`: both halves are written; an independent decoder shows the bars, ramp, frame, corner mark and square.
- [A] The trigger (first SGC frame with the raw port armed) and the readout timing; [U] the sensor register that starts it.

## 3 Not reached

- After the raw frame the CP waited for the ends of FOPD, PRC and Trans. Emulators `98b73ce` models those job ends without
  output data (model file C35): ReadEndBase and the next wait pass and the CP capture sequence ends [O runs dv-3..dv-5].
- The panel then shows the camera error screen, as before that change in run `rw-3`, and no development stage runs [O].
  Who raises the error is [U].
- Development, JPEG encoding, the file on the card and the review picture are not modelled. Work on them is in progress.
- Lens and focus are not modelled.

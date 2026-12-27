# External receipt: keeping ISP gamma and matrix across a power cycle (ILCE-6000 FW 3.21) — 2026-11-20

External contributor receipt. It is not a numbered upstream milestone and does not advance the a6400
status. Research by voxivoid ([Recipe Lab](https://github.com/voxivoid/recipe-lab-sony-pmca)). One **ILCE-6000**, firmware **3.21**. Writing the gamma
and matrix tables through `/dev/mem` follows this repository's `mods/arri_isp`; this record is about
making it survive power-off from a PlayMemories (PMCA) app, without flash writes to system partitions.

Labels: **[P]** physically observed on the camera, **[I]** inference.

Full design, every failed approach and the test steps:
[`docs/PICTURE-PROFILES.md`](https://github.com/voxivoid/recipe-lab-sony-pmca/blob/5b89933da7f555c3539742109ed7929d1dba45ad/docs/PICTURE-PROFILES.md).

## Inputs and command

- Firmware 3.21 `av-cam.bin` from `Update_ILCE6000V321.exe`, SHA-256
  `b60c845ccb90c0ff86b7f62f1f3f2ecda714aa20c37805959ebee2b429e56bb9` (the image in
  [external-a6000-mods](../external-a6000-mods/README.md)). It identifies the release; it was not read
  back from the camera.
- Boot command, from the full notes (`$h` is the `rlisp` helper, `$d` the card folder `RECIPLAB/ISP`):

```sh
h=<helper>;d=<card dir>;$h apply $d;
for a in 1 2 3 4 5 6;do for b in 1 2 3 4 5 6 7 8 9 0;do
  sleep 2;[ -f $d/stop -o -f $d/app ]&&exit;$h reapply $d;
done;done
```

`apply` patches the two setters to `bx lr` and writes the tables. `reapply` compares the 96 gamma words and
runs a full `apply` only if they differ. The hash of the helper binary used was not recorded.

## Findings

- [P] Gamma and matrix are ISP SRAM and are stock after a cold start.
- [P] ISP init rewrites **gamma** 30-60 s after boot, directly into SRAM, past a patched setter. The
  **matrix** is not rewritten. One apply at boot is therefore lost.
- [P] A quick power cycle can keep the DDR patches and skip the full init, so a broken boot path can look
  like it works. Test with a real power-off and wait.
- [P] `BOOT_COMPLETED` is never delivered to a PMCA app.
  `com.android.server.DAConnectionManagerService.BootCompleted` is, about 20-25 s after power-on, and also
  on each app open, after `onResume`.
- [P] The OSAL root shell runs one command at a time and silently drops others. Detached children do not
  survive.
- [P] What works: the boot receiver runs one foreground shell command that applies, then checks and
  reapplies every 2 s for about 2 minutes, and gives way when the app opens.
- [P] Stock tables before ISP init look invalid (gamma above 10 bits, identity matrix), so a writer must
  not refuse on live table contents; check the setter bytes instead.

## Limits

- Proven on one A6000 3.21.

# External receipt: keeping ISP gamma and matrix across a power cycle (ILCE-6000 FW 3.21) — 2026-11-20

External contributor receipt. It is not a numbered upstream milestone and does not advance the a6400
status. Research by voxivoid ([Recipe Lab](https://github.com/voxivoid/recipe-lab-sony-pmca)). One **ILCE-6000**, firmware **3.21**. Writing the gamma
and matrix tables through `/dev/mem` follows this repository's `mods/arri_isp`; this record is about
making it survive power-off from a PlayMemories (PMCA) app, without flash writes to system partitions.

Labels: **[P]** physically observed on the camera, **[I]** inference.

Full design, every failed approach and the test steps:
[`docs/PICTURE-PROFILES.md`](https://github.com/voxivoid/recipe-lab-sony-pmca/blob/5b89933da7f555c3539742109ed7929d1dba45ad/docs/PICTURE-PROFILES.md).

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

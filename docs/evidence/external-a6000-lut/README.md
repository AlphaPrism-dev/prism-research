# External receipt: A6000 3D LUT write and persistence (ILCE-6000 FW 3.21) — 2026-12-16 to 2026-12-26

External contributor receipt. It is not a numbered upstream milestone and does not advance the a6400
status. Research by voxivoid, from [Recipe Lab](https://github.com/voxivoid/recipe-lab-sony-pmca). Body: **ILCE-6000** (`CXD90014`), firmware
**3.21**; section 5 lists other bodies, tested by their owners.

Labels: **[P]** physically observed on a camera, **[S]** static analysis, **[I]** inference.

Full notes, including the failed earlier attempts and their corrections:
[`docs/A6000_3D_LUT.md`](https://github.com/voxivoid/recipe-lab-sony-pmca/blob/c9088bdef720bb739e14159698e75a79847b8835/docs/A6000_3D_LUT.md). Helper:
[`jni/rlisp/rlisp.c`](https://github.com/voxivoid/recipe-lab-sony-pmca/blob/c9088bdef720bb739e14159698e75a79847b8835/jni/rlisp/rlisp.c).

Input: `av-cam.bin` from `Update_ILCE6000V321.exe`, SHA-256
`b60c845ccb90c0ff86b7f62f1f3f2ecda714aa20c37805959ebee2b429e56bb9` (the image in
[external-a6000-mods](../external-a6000-mods/README.md)). Loaded at VA `0x43541000`, PA = VA + `0x40000000`.

## 1. Path in the firmware

- [S] `0x437A24FC` picks the input from LutMode (`owner+0x7E`). RefAdr goes to `owner+0xD4`, the kind
  (1 = 3D, 2 = 2D) to `owner+0xD8`.
- [S] Create3DLUT `0x437A1D7C`: RefAdr is three int8 planes of 405 (dY, dCb, dCr). Deltas are scaled by
  Level, clamped to [-64, 63], packed 7 bits each, permuted, and written to slot
  `work+0x8C8 + 0x654*n`.
- [S] Selector `0x43B67A68` enables the banks and makes eight copies. `0x43B7F878`, its copy routine, is a
  Thumb-to-ARM veneer to plain `memcpy` (`0x439C5320`).
- [P] REF0 is at VA `0x43F9943E`, zero in the image and filled at run time. Slot 0 (`0x43EA2F08`) holds
  REF0 exactly (Level 8), in the same permutation as the a6400 profile of `lut-converter` (405 of 405).
- [P] Standard, Vivid, B/W, Movie and Pop Color leave REF0, LutMode and both slots byte-identical. On this
  body the table is one fixed correction, built at boot.
  This does not conflict with the bank `0x17300` change in
  [ISP_REGISTER_MAP.md](../../a6000/ISP_REGISTER_MAP.md): its section 8.5 shows that bank reads as one
  word repeated 60 times, with bit `0x100` set when a style parameter is not at its default. That is a bank
  readback, not the table. [I] Its "neutral (identity)" conclusion rests on the same readback, so it does
  not show what REF0 holds.
- [P] Node order: `y*81 + i*9 + j`, i = Cb and j = Cr, ascending, step 32 (photographed patch chart).

## 2. Write and rebuild

No code is patched. RAM only until the next normal power-off (section 3).

1. [P] Write 3 x 405 int8 to REF0 through `/dev/mem` and read back.
2. [P] Invert the controller's cached copy of `ctrl+0x30`, at `work+idx+0x8C4` (work `0x43EA2640`, idx 0).
   With live view running, the controller sees the difference, restores the byte, rebuilds slot 0 from
   REF0 (state 0, 2, 3, 0) and publishes it, within 250 ms.
3. [P] A warm test table (Cb -30, Cr +30 on every node) turned live view, a photo and a video warm. Writing
   the saved original back and triggering again returned them to normal.
4. [P] Without live view there is no rebuild.

Do not use the ISP bank readback to check the result: it read the old test value after the picture was
already back to normal.

## 3. Persistence

- [P] A normal power-off is a suspend (uptime keeps counting) and rebuilds nothing on resume.
- [P] The firmware saves REF0 to `Backup.bin`/`Backup.bak` at offset `0x1ad18` (1215 bytes, Backup unit
  `0x00030004`) at power-off. A test table survived a battery pull, and so did the restored original.

**This is a write to the settings store.** A bad table persists until the original is written back. Save
REF0 before the first write, and wait after power-off before pulling the battery.

## 4. What it can do

- [P] One hue band can be rotated while others stay (orange -30 degrees read redder), which a 3x3 matrix
  cannot do.
- Limits: the Cb/Cr grid steps by 32, so bands narrower than about 25 degrees cannot be isolated, and a
  delta stops at -64/+63.

## 5. Other bodies

- [P] Owners' tests with the same trigger, including a battery-pull cold start and a restore:
  **ILCE-6300 2.01**, **ILCE-7M2 4.01**, **ILCE-6500 1.06**. State and cache offsets differ per body.
- [S] Per-body layouts for the other `CXD90014` bodies and the NEX-5R/5T/6 are in the full notes. They
  are **not** verified on a camera.

## 6. Limits

- [I] The exact moment the ISP banks are written after a publish is not known.
- The A6000 results are from one camera.

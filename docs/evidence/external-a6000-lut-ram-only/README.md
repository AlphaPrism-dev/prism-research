# External receipt: A6000 RAM-only 3D LUT pointer-redirect hook & CXD90014 static map (ILCE-6000 FW 3.21) — 2026-12-22 to 2026-12-30

External contributor receipt. It is not a numbered upstream milestone and does not advance the a6400
status. Research by Linh D Nguyen ([`nzzlinh/recipe-lab-sony-pmca`](https://github.com/nzzlinh/recipe-lab-sony-pmca)),
based on [Recipe Lab](https://github.com/voxivoid/recipe-lab-sony-pmca) by André Domingues (`GPL-3.0`)
and following the `/dev/mem` helper pattern from `mods/arri_isp`.

Labels: **[P]** physically observed on a camera, **[S]** static analysis, **[I]** inference.

Complements [`external-a6000-lut`](../external-a6000-lut/README.md) (`REF0` write, which firmware saves
to `Backup.bin` at power-off): this path never modifies `REF0` or `Backup.bin` and stays **100% RAM-only**
(a power cycle or battery pull restores stock firmware).

Input: `av-cam.bin` from `Update_ILCE6000V321.exe`, SHA-256
`b60c845ccb90c0ff86b7f62f1f3f2ecda714aa20c37805959ebee2b429e56bb9` (loaded at VA `0x43541000`,
PA = VA + `0x40000000`). Implementation reference:
[`jni/rlisp/rlisp.c`](https://github.com/nzzlinh/recipe-lab-sony-pmca/blob/d80632c/jni/rlisp/rlisp.c) and
[`jni/rlisp/lut3d_bodies.h`](https://github.com/nzzlinh/recipe-lab-sony-pmca/blob/d80632c/jni/rlisp/lut3d_bodies.h).

## 1. Hardware 8-bank SRAM write & Still Capture pointer redirect (`ILCE-6000 3.21`)

- [P] Direct MMIO writes to the 8 parity-interleaved 3D LUT SRAM banks (`0xF3217000..0xF3217880`,
  bank lengths `{75, 60, 60, 48, 50, 40, 40, 32}` = 405 words, 21-bit packed `dY/dCb/dCr` signed 7-bit
  deltas) take effect immediately in Live View when bracketed by `0xF3215D40 = 1` (CPU access) and `0`
  (hand back to ISP).
- [P] Patching `lut_3d_wr` (`+0x626a68`) to `bx lr` freezes Live View, but 24MP Still Capture reloads
  the stock LUT or diverges from Live View unless the capture path feeds our packed 405-word table to
  Sony's untouched `lut_3d_wr`.
- [S][P] Leaving `lut_ctrl_wr` (`+0x626988`) and `lut_3d_wr` (`+0x626a68`) **unpatched**, `av-cam.bin`
  has a single `bl lut_3d_wr` callsite (`+0x2dc308`). Immediately preceding the branch (`+0x2dc2fa`,
  aligned window `cap_off = +0x2dc2f8`, shift 2), the caller executes:
  ```text
  movs r3, #0 ; str r3, [sp, #8] ; ldr.w r3, [r5, #0xc4]
  ```
  followed by storing `r3` into `[sp, #12]` (`lut_3d_wr` reads only `[r5, #4]`, never `[r5, #0]`).
- [P] Replacing those 8 bytes via uncached `O_SYNC` `/dev/mem` `mmap` + `dsb sy` with
  `movw r3, #lo(buf_va) ; movt r3, #hi(buf_va)` redirects `lut_3d_wr` to a 4K-page-aligned 1,620-byte
  `.rodata` debug-string buffer (`buf_off = +0x6e4000`, VA `0x43c25000`, PA `0x83c25000`) holding our
  405 packed words. Both Live View and 24MP Still Capture then load the exact same 3D LUT table.
- [P] Verified across 9 handheld indoor 24MP RAW+JPEG captures (`DSC09701`–`DSC09709`) on one physical
  `ILCE-6000 3.21` body paired with 96-knot 1D Gamma (`0xF3215300`) and 3×3 Q14 Matrix (`0xF321550C`):
  Live View matched saved SOOC 24MP JPEGs, RAW files stayed untouched, median CIEDE2000 against reference
  LUTs measured `2.14–2.56` across the 9 looks, and restoring the original 12 bytes + power-off returned
  stock firmware cleanly.
- [P] Cold-boot `STATE.BIN` guard: on early boot before ISP init, `0xF321550C` can read as an identity
  matrix (`1024,0,0 / 0,1024,0 / 0,0,1024`); requiring non-zero off-diagonal entries (`stock_ok()`) prevents
  capturing an uninitialized matrix as stock during boot-loop reapply.

## 2. Static CXD90014 multi-body table (not physically tested beyond ILCE-6000)

- [S] Scanning official Sony firmware updater `av-cam.bin` images confirms the same CamCore MMIO map
  (`0xF3215D00`, `0xF3217000`), single `bl lut_3d_wr` callsite (`cap_shift = 2`, `lut_3d_wr` reading only
  `[r5, #4]`), and 4K-page-aligned `.rodata` string slot (`0 + 1620 <= 4096`) across 15 additional
  `CXD90014` rows:

| Model | FW | `lut_ctrl_wr` | `lut_3d_wr` | `cap_off` | `buf_off` (`.rodata`) | Verification |
|---|---|---|---|---|---|---|
| `ILCE-6000` | `3.21` | `0x626988` | `0x626a68` | `0x2dc2f8` | `0x6e4000` | **[P]** 1 physical body |
| `ILCE-6300` | `2.01` | `0x6eae90` | `0x6eaf70` | `0x3a2870` | `0x7df000` | **[S]** static updater only |
| `ILCE-6500` | `1.06` | `0x70d280` | `0x70d360` | `0x426174` | `0x82c000` | **[S]** static updater only |
| `ILCE-5100` | `3.10` | `0x5fd590` | `0x5fd670` | `0x2dd50c` | `0x6bc000` | **[S]** static updater only |
| `ILCE-5000` | `1.10` | `0x58f7d2` | `0x58f8b2` | `0x2a3294` | `0x64e000` | **[S]** static updater only |
| `ILCE-7` | `3.20` | `0x5f0f14` | `0x5f0ff4` | `0x2d82fc` | `0x6c1000` | **[S]** static updater only |
| `ILCE-7R` | `3.20` | `0x5e0af2` | `0x5e0bd2` | `0x2d4604` | `0x696000` | **[S]** static updater only |
| `ILCE-7S` | `3.20` | `0x620f2a` | `0x62100a` | `0x2f6880` | `0x6f8000` | **[S]** static updater only |
| `ILCE-7M2` | `4.01` | `0x6720aa` | `0x67218a` | `0x329eb4` | `0x747000` | **[S]** static updater only |
| `ILCE-7RM2` | `4.01` | `0x6e551a` | `0x6e55fa` | `0x381e88` | `0x7df000` | **[S]** static updater only |
| `ILCE-7SM2` | `3.01` | `0x6ca1a4` | `0x6ca284` | `0x33ce1c` | `0x79f000` | **[S]** static updater only |
| `DSC-RX100M3` | `2.00` | `0x5eb996` | `0x5eba76` | `0x2e1118` | `0x6eb000` | **[S]** static updater only |
| `DSC-RX100M4` | `2.00` | `0x6b45a6` | `0x6b4686` | `0x358410` | `0x7e8000` | **[S]** static updater only |
| `DSC-RX100M5` | `2.00` | `0x70eb5e` | `0x70ec3e` | `0x42671c` | `0x880000` | **[S]** static updater only |
| `DSC-HX60V` / `DSC-HX60` | `2.10` | `0x5a47e6` | `0x5a48c6` | `0x2a51e8` | `0x68a000` | **[S]** static updater only |

## 3. Hazards & limits

- Writes `/dev/mem` directly to live `av-cam` DDR (`cap_off` and `buf_off`). All 32-byte signatures
  (`lut_ctrl_wr`, `lut_3d_wr`, `cap_sig`), the 16-byte `buf_sig`, and single-page 4K `O_SYNC` bounds
  are checked fail-closed before any write.
- Physical verification covers **one `ILCE-6000 3.21` body only**. The other 15 rows are static analysis
  from Sony updaters and have not been run on physical cameras yet (and alternate factory builds such as
  `ILCE-5100 3.10` shifted `+0x0C` may fail the signature check until probed).
- Overwriting `.rodata` debug strings at `buf_off` is safe only while those diagnostic strings are not
  consumed by runtime logic; verified on `ILCE-6000 3.21`, inferred on the remaining 15 rows.
- `CXD90014` offsets and bank layouts do not transfer to `CXD90045` (`ILCE-6400`, `ILCE-7M3`, `ILCE-7C`).

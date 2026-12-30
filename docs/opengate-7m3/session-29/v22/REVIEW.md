# Adversarial review of Open Gate 7M3 v22 (before the camera test)

Date: 2026-12-16. This was desk work only:
- no USB, no camera, no sudo and no `/dev/mem`;
- no QEMU was started (`ps aux | grep [q]emu-system-arm`: none running);
- no git operation (only a read-only `git status`);
- no input file was modified.

Scratch work went to the session scratchpad and is not kept. The only new file is this one.

Every claim was re-derived from primary data:
- `av-cam.bin`, sha256 `e1b0f84e8323005a...`, file offset = VA - 0x635C6000;
- the generated header and the v21 snapshot header (unit tables parsed and compared);
- the pack and card bytes;
- the raw QEMU traces and console logs in `~/a7m3-runs/p30_*`.

Verdicts:
- **CONFIRMED**: re-derived or re-measured here, and it holds.
- **PLAUSIBLE**: consistent, but not proven here.
- **REFUTED**: contradicted by the data.

## 0. Bottom line

No defect was found that makes v22 unsafe in a way v21 was not.

- v22 A3 writes exactly the bytes of v21 A3.
- A3r differs from A3 only in the three intended triple words.
- A3s writes a set that is a clean proportional subset of A3 (+88 rows instead of +148), with the stock triple, the stock period and the stock lead.
- All new modes are NTSC-only. No mode bit collides with another bit.
- The pack, the card and the binaries are the ones built from the reviewed source. I rebuilt the `.mod` here byte-identically.

**One blocking item, for interpretability rather than safety:**
- `LEEME_FASE_D.txt` in the v22 pack is a placeholder, and the menu positions changed from v21. The v21 loads were lost twice for procedural reasons (the log was not read before the battery was pulled, and a selection was made without an OFF/ON toggle).
- The camera procedure must be written before the pack goes to the owner (section 6).

## 1. Target words against av-cam.bin and the triple rule

| Claim | Verdict | Re-check |
|---|---|---|
| Stock u32 `0x646F04E0` = `0x1317AE15`, `0x646F0660` = `0x08040006`, `0x646F0678` = `0x0D11000F` | CONFIRMED | Read from the file. Each word holds columns 12..15. The column-14 bytes are at `0x646F04E2` / `0662` / `067A` = 0x17 / 0x04 / 0x11. |
| A3r targets `0x1319AE15` / `0x08020006` / `0x0D13000F` change only the column-14 byte | CONFIRMED | Parsed from `og_avcam_sites.h`. The A3r unit set minus the A3 unit set is exactly these 3 units. The A3 set minus the A3r set is exactly the 3 A3 versions (`0x131BAE15` / `0x08000006` / `0x0D15000F`). |
| Triple rule `0x002C = 2*floor(first/164)`, `0x002E = 21 - 0x002C`, `0x0012 = 27 - 0x002C` | CONFIRMED | Checked on every column of the file that has a window, with the first row read as lo row `0x646F13B8` plus hi row `0x646F13D0`. The rule holds exactly in columns 0-4, 14, 15 and 16. Columns 6, 17 and 18 have 0x0012 one lower (the `0x0717 > 2` exception). |
| A3r first row 299 gives (2, 19, 25), pre = 135 | CONFIRMED | floor(299/164) = 1. Window lo byte 0x2B with hi byte 1 gives 299. |
| A3s first row 329 gives (4, 17, 23) = stock, pre = 1 | CONFIRMED | floor(329/164) = 2. Lo byte 0x49 with hi byte 1 gives 329. Count lo byte 0xD6 with hi byte 6 gives 1750. 329 + 1750 = 2079. |
| A3s has no unit at the three triple words | CONFIRMED | No unit with mode bit 0x20 at `0x046F04E0` / `0660` / `0678`. |
| Every unit's stock value equals av-cam.bin | CONFIRMED | 0 mismatches over 854 units, except 16 runtime units (classes 2, 3 and 4: T14 rows, derived byte, descriptor halves). Those are boot-built and zero in the file, as the header says. |
| A3s = 199 units: A3's 204, minus the 3 triple units, minus the 2 timing-pair word-0 units | CONFIRMED | Unit-set diff. Every A3s target equals stock + 88/148 of A3's delta: lines +88 (`0xD40 -> 0xD98` vs A3 `0xDD4`), `dfe_of0` +88 x 95, `dfe_mux0` +88 x 760, T14 V2 `0x6B6 -> 0x6E2` (+44). The `dfe_trs_ntsc` period half stays 0x343 (= 836 - 1). |
| Occupancy rule: 837, capped to 836 | CONFIRMED | floor(0.983 x 3003000 / 3525) = 837. The same rule gives 823 for +148 and 801 for +244. FE step 5818 + 1070 x 88/624 = 5968.9, rounded to 5969. |

## 2. C diff (`opengate_7m3.c`)

| Item | Verdict | Re-check |
|---|---|---|
| `ntsc_only()` covers A3r and A3s | CONFIRMED | Used in apply (`st=refused_ntsc_only`, before any write) and in the Probe verdict. |
| No mode-bit collision | CONFIRMED | A2 0x01, A3 0x02, B 0x04, A3p 0x08, A3r 0x10, A3s 0x20; OG_BIT_RCFIT 0x80; 0x40 unused. `unit_on` / `seg_on` mask with `& 0x7f`, so RCFIT is never taken as a mode bit. |
| Class-5 rcfit unit mask 0x3A | CONFIRMED | One `rcfit_tbb` unit `0x14 -> 0x33`, modes 0x3A (A3, A3p, A3r, A3s). The A2 unit `0x14 -> 0x0E` is 0x01. The segment mask is 0x3B. |
| `order[]` covers the new modes | CONFIRMED (Probe only) | `order[]` is the Probe list, not the restore list. It now has 6 entries, and `mcls[6][...]` matches. Restore does not use it: `og_restore` restores `run_bit(applied, applied_cfg[3])`, so A3r and A3s are restored through their own bits. QEMU logs `restore mode=A3r ... restored=204` and `restore mode=A3s ... restored=199`, both err=0. |
| Menu indices | CONFIRMED | `menu_mode`: 0 Off, 1 A3, 2 A3r, 3 A3s, 4 Probe, anything else Off. The SMNU strings in `build_macos.sh` follow the same order, and the strings in the built `.mod` match. `lb_mode` names: string size 32 = 4 x 8, with a `_Static_assert`. |
| OFF path | CONFIRMED | Unchanged. OFF restores the held mode, then `st=off`. On a restore failure nothing new is applied (`held_off`). Mode switches always restore first, and only units that hold their target go back to stock. |
| `#if !OG_A3_ENABLED` covers A3r and A3s | CONFIRMED | It is not active in this build (`OG_A3_ENABLED 1`). |
| No regression of the A3 control | CONFIRMED | The parsed v22 unit set (PA, stock, target, width, sys, class) for bit 0x02 equals the v21 snapshot set for 204 units. A2 (208), B (248) and A3p (208) are also identical. The QEMU A3 control is register-identical to v21 A3 (section 4). |
| The menu index changed meaning versus v21 | PLAUSIBLE (procedural risk only) | v21 index 2 was A3; in v22 it is A3r. The loader keeps option values only in the mod's `.bss`: no option file was found in `core.c`. A fresh boot therefore starts at the default, Off. The `OG_ON ... mode=` and `apply mode=` log lines name the mode, so a wrong selection is visible in the log. The procedure must state the new positions. |

## 3. Pack and card integrity

| Claim | Verdict | Re-check |
|---|---|---|
| All BUILD.md sha256 values (pack, lab build, source, card, steps, helper scripts) | CONFIRMED | Re-hashed here; every value matches. |
| `.mod` is built from the reviewed source | CONFIRMED | Rebuilt here with `MOD_PY=~/.venv-a7m3/bin/python bash mods/opengate_7m3/build_macos.sh <scratch>`. The `.mod` is `6e0720b2...` and the `.elf` is byte-identical to the lab build. |
| MLV2.TAR contents | CONFIRMED | 13 members in the same order as v21. Only `OpenGate7M3.mod` differs (36808 B, `6e0720b2...`). The other 12 hash identically to v21. |
| libJit.so changes only the TAR pin | CONFIRMED | 59 differing bytes, all inside the 64-hex `set --` pin at offset 9905: v21 `2c971c74...`, v22 `e5ea5475...` = the v22 TAR. |
| Runner, manifest and `leer_logs.py` | CONFIRMED | `run_a7m3_ram_test.py` differs only in the two pins. The manifest differs only in version, pins and the mod size/sha. `leer_logs.py` is identical. |
| Card: LAUNCH.SH changes only the pin | CONFIRMED | Re-read from sector 12448: sha `2e3e71bd...`. The diff against sd29-v21 is the `set --` line only, which equals the card TAR sha `d2d8ad7c...`. The card TAR (sector 12512) holds the v22 `.mod`. The card launcher equals the libJit.so-embedded script, apart from the pin. |
| `steps_v22.txt` changes only the two sha fields | CONFIRMED | Diff against `steps_v21.txt`. |
| `LEEME_FASE_D.txt` | **Placeholder** (265 B) | See section 6. |

## 4. QEMU evidence (raw traces and console logs opened)

I extracted the REC-window writes with `marks.txt` lines from `trace.jsonl` myself, without using `qemu_regs_v22.py`.

| Claim in QEMU_V22_RESULTS.md | Verdict | Raw evidence |
|---|---|---|
| Apply A3r / A3s / A3: `units=204/199/204 bytes=254/221/254 tbb=14->33 final_rb=ok st=ok`, table `193e4dcd72743b56` | CONFIRMED | `oglog-on.txt` and `.out` of all five runs. |
| A3rB p2s triple 0x19 / 2 / 0x13; window 0x2B / 0xF4 | CONFIRMED | 59 writes each by pc `0x637b0426`. The other values at these addresses (0x2E/0x36, and 0x1A/0/0x15) are the interleaved other images. 0x1A/0/0x15 equals reglist columns 5/7/8 and is present in every run. |
| A3sB triple stock 0x17 / 4 / 0x11; window 0x49 / 0xD6 | CONFIRMED | 62 writes each. |
| FE in 3540 (A3r) / 3480 (A3s); step 6072 / 5969, both halves | CONFIRMED | `0xF3011204` = `0x0DD40C18` / `0x0D980C18`; `0xF3011210` = `0xF3111210` = `0x17B81889` / `0x17511889`. |
| RC H step 4084 / 4014; RC0 H start 0x28D35 / 0x498B6 | CONFIRMED | `0xF3883018` = 0xFF4 / 0xFAE; `0xF3883020` = 0x28D35 / 0x498B6. |
| Transfer 822/3584 (A3r), 835/3524 (A3s), lead 635 | CONFIRMED | `0xFC0A1520` = `0x03360E00` / `0x03430DC4`; `0xFC0A1524` = 0x27B. |
| A3 control = v21 A3 (triple 0x1B, window 0x2B/0xF4, FE 3540/6072, RC 4084/0x28D35, transfer 822/3584) | CONFIRMED | p30_A3 trace. |
| Stock confirms the triple addresses (0x17 / 4 / 0x11, window 0x75 / 0xAA, FE 3392/5818, transfer 835/3436) | CONFIRMED | p29L_stock-20261216T182026Z trace, REC window from `marks.txt`. |
| setdiff A3r vs v21 A3: only the three triple values among programmed registers | CONFIRMED with a caveat | `setdiff_v22_A3rB.txt` has 15 lines: the 3 triple lines plus noise classes that also appear in the A3 control. Caveat: setdiff compares value sets (first 32 per PA). The direct trace extraction above closes that gap for the registers that matter. |
| Restore `restored=204/199 err=0` (A3, A3rB, A3sB) | CONFIRMED | Console lines, followed by `st=off`. |
| `crash.txt` = 0 in every run (REC was clean) | CONFIRMED | |
| The crash after OFF at PC 0x639357b0 is the known stock no-guard crash | CONFIRMED | The same PC appears in `p29L_stock-20261216T163806Z.out`, `p29L_stock-20261216T182026Z.out`, `p29stock-...003332Z.out` and `p29dev-...005542Z.out`. On hardware v21 OFF in stills was clean (`CAMERA_V21_RESULTS.md`, third load). |
| First A3s OFF abandoned (menu did not appear 51 s after stop) | PLAUSIBLE as a QEMU timing artefact | Unexplained. The apply was clean, no restore was logged, and every later run worked with a 90-110 s wait. It does not affect the camera (the camera's UI timing is real time). |

## 5. Hardware risk assessment (what QEMU cannot show)

- **A3r.** The only change from the hardware-proven v21 A3 is a sensor triple that no stock mode uses. However, kit test 17 (first row 281, triple 2/19/25) ran on a camera in the kit's v14 run. According to `m3og.py` v15 notes (M3-F067), tests 16 and 17 "stood still like 12 to 15": the first frame passed and the freeze was the link-generator window, which was fixed later. So the sensor accepted this triple. Risk: low. The worst plausible case is a stuck live view, recovered by OFF or by a battery pull. All writes are RAM-only.
- **A3s.** There are two new elements: pre-window scan = 1 (the stock minimum is 9), and 3500 rows at the stock period 836. Its occupancy is 98.13 %, which is below the 98.25 % of v21 A3, which runs on hardware. Kit test 16 (row 329, stock triple, pre = 1) ran on a camera with the same "first frame passes" result. Unlike A3p, which froze on hardware at period 801 with lead 600, A3s changes neither period nor lead. Risk: low to medium. The failure mode is a freeze or garbage top rows, recovered as above.
- **Interpretation notes.**
  - A3s is not a single-variable test against A3. It changes the triple, the pre value (1 vs 299), the row count (+88 vs +148) and the FE step.
  - Its row offset from stock (44) has the same value mod 6 as A3's (74): both are 2. So A3s does **not** test the H-L3 lattice-phase idea. A clean A3s points to the triple/pre family. A lined A3s points away from it.
  - A3s has a distinct geometry signature (predicted sx 1.040, sy 0.975, with 15:9 cropping the width by 3.8 %). That signature, together with the log, confirms on the clip that A3s was really applied.
  - A3r has the same geometry as A3, so for A3r **only the log** proves that it applied.

## 6. Blocking item and required procedure points

`LEEME_FASE_D.txt` must be written before the camera test. As a minimum it should state the following:

1. **Menu positions.** v22: Mode = Off | A3 | A3r | A3s | Probe. These are not the v21 positions: v21 position 2 (A3) is now A3r. Check the `OG_ON ... mode=` line.
2. **Order of operations.**
   - Select the mode in stills, then toggle the mod OFF/ON to apply it. A menu press alone writes nothing (v21 second load).
   - Then go to movie 4K 23.976 at 59.94 Hz, with RC fit = Auto.
3. **OFF only in stills.**
4. **Read the log over USB before any battery pull.** Check `leer_logs.py` for `final_rb=ok units=204/199`, `restored=...` and `err=0`.
5. **Suggested order:**
   - stock clip;
   - A3 (the control, which must reproduce the C0114 lines);
   - A3r;
   - A3s.
6. **Exact pack hashes to verify:**
   - MLV2.TAR `e5ea5475...`;
   - libJit.so `af2784e2...`.

Non-blocking items:
- 5 lab test pins and the mod README are not updated.
- RC fit = Stock was not run in QEMU for A3s (198/220 is derived).

## 7. Final verdict per mode (camera)

| Mode | Verdict | Condition |
|---|---|---|
| A3 (control) | **GO** | Byte-identical to v21 A3 (hardware-proven, clean apply and restore). Use it as the same-load reference. |
| A3r | **GO** | After `LEEME_FASE_D.txt` is written (section 6). The log is the only proof of the apply. |
| A3s | **GO (after A3r, with a freeze plan)** | After `LEEME_FASE_D.txt`. Expect a possible stuck live view (pre = 1). Read the log over USB before any battery pull. |
| A2 / B / A3p | Not selectable in v22 | - |

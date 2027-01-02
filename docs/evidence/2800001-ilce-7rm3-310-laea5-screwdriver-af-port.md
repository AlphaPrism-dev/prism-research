# E2800001: ILCE-7RM3 3.10 — LA-EA5 screwdriver A-mount AF porting (RAM-only, AF-S / AF-C verified on hardware)

- **Date:** 2026-12-27
- **Status:** [D] physical hardware (still-photo AF-S / AF-C verified on a single `ILCE-7RM3` FW 3.10 body with `LA-EA5` + screwdriver A-mount and SSM lenses) + [S] static cross-version diff (`ILCE-7RM3` v3.10 vs. `ILCE-7RM4` v1.10 / v1.20).
- **Safety:** RAM-only kernel module + code patches loaded into volatile memory; zero flash writes, no `Backup.bin` modification. Reboot restores stock behavior. Camera binaries stay out of the repo.

Tags: [S] static, [D] dynamic, physical camera (`ILCE-7RM3`, FW 3.10, `build 37113_08.2019110603`), `LA-EA5`, cross-generation porting.

## 1. Summary

Sony added official `LA-EA5` screwdriver A-mount AF support to `ILCE-7RM4` in FW 1.20 (`09-03-2020`), while `ILCE-7RM3` stopped at FW 3.10 without it. Cross-generation comparison of `ILCE-7RM3` v3.10, `ILCE-7RM4` v1.10, and `ILCE-7RM4` v1.20 shows that the E-mount adapter protocol binary (`lif_app.bin`) is **byte-identical across all three**, and all `LA-EA5` additions live inside `av-cam.bin` (plus one `libObj.so` exclusion value ID).

With a RAM-only patch set on `ILCE-7RM3` v3.10 (BodyCap spoof `7f 01 -> 3f 03` + 22 patch sites + 2 hooks, ~4.78 KB `.ko`), physical hardware tests confirmed:

- `supports_cmd(0x5A) == 1` and spoofed `BodyCap` (`cmd 0x51` payload) accepted by `LA-EA5` after lens/adapter remount.
- Still-photo **AF-S and AF-C** drive screwdriver A-mount lenses normally.
- **SSM** A-mount lens autofocus remains functional (regression check passed).

Remaining open boundaries (not solved in this record): `AF-A` mode selection silently reverts to `AF-S` on the tested body/lens combination; automatic screwdriver shaft retraction when switching to `MF` in-body is not yet replicated; `DMF` remains intentionally disabled for screwdriver lenses.

## 2. Firmware baseline comparison [S]

All three unpacked trees were compared locally (sizes and 16-hex-char digest prefixes recorded; firmware images are excluded from the repository):

| Component | `ILCE-7RM3` v3.10 | `ILCE-7RM4` v1.10 | `ILCE-7RM4` v1.20 | Finding |
| :--- | ---: | ---: | ---: | :--- |
| `lif_app.bin` | `6,716 B` (`5e1ebaa18e498e32…`) | `6,716 B` (`5e1ebaa18e498e32…`) | `6,716 B` (`5e1ebaa18e498e32…`) | Byte-identical across all three; low-level E-mount adapter protocol needs no change. |
| `ldr_drv.bin` | `6,796 B` (`d5cec3780a459f49…`) | `7,012 B` (`63b615f9e312ace2…`) | `7,012 B` (`63b615f9e312ace2…`) | Unchanged between R4 v1.10 and v1.20 (unrelated to `LA-EA5` enablement; do not swap across bodies). |
| `av-cam.bin` | `18,268,416 B` (`35e3ff3f931fa725…`) | `17,390,680 B` (`ca1956fa09ac8aa0…`) | `17,404,856 B` (`3bef948899700830…`) | All `LA-EA5` runtime logic additions live here (`+14,176 B` from R4 v1.10 to v1.20). |
| `libObj.so` | `19,483,804 B` (`94ce6ec47c2b394a…`) | `21,093,540 B` (`5e309946cc21df62…`) | `21,097,612 B` (`5b3a17ca22a959e3…`) | Adds `VALUEID_LENS_AF_AREA_CENTER_ONLY_EXC_CONF_LENS_CHANGEABLE_EMOUNT` (`0x3000`). |

## 3. `ILCE-7RM4` v1.10 -> v1.20 `LA-EA5` behavioral contract [S]

Scanning all reads of `[lens_info + 0x1e8]` in `av-cam.bin` shows only **2 new sites** in R4 v1.20 (53 vs. 51 in v1.10). These define three predicates:

1. **`isLAEA5()`** (`R4 v1.20 @ 0x638887f4`): returns true when `getMountType() == 5` (LA-EA mount adapter), `supports_cmd(0x5A)` is true, `g_lens_info` is non-null, and `(lens_info[0x1e8] & 0x08) != 0` (bit 3).
   - Callers (3): writes capability flag `[lens_caps + 0x13]` (`0x638810be`); sets bit 0 of AF capability word when `(lens_info[0x9a] & 0x40) == 0` (`0x638888d0`); thunk inside `isLAEA5_ScrewdriverLens()` (`0x63d55178`).
2. **`isLAEA5_bit4()`** (`R4 v1.20 @ 0x63888938`): same mount and `cmd 0x5A` checks, testing `(lens_info[0x1e8] & 0x10) != 0` (bit 4).
   - Single caller (`0x6384b2fe`): selects threshold `4` vs. `8` when signed `lens_info[0x1cc] < 0` (else `0x1c`; stock non-LA-EA5 path uses `0x10` / `0x14`).
3. **`isLAEA5_ScrewdriverLens()`** (`R4 v1.20 @ 0x63d55176`): returns `isLAEA5() && ((lens_info[0x4e] & 0x0f) == 0)`.
   - Reaches 12 substantive functions across `Camera::LC`, `R1_LC_1` / `MarioAfcState`, `LC_move_peak`, focus travel boundary checks, and `wait_init_mode` (34 direct calls + 1 thunk `0x63d447c6` with 10 callers).

### 3.1 Body-to-lens capability handshake (`BodyCap`, `cmd 0x51`) [S]

All three firmwares share an isomorphic 16-byte `BodyCap` builder (`R3 @ 0x6388a788`, called from `0x6388dcae`, wrapped in `cmd 0x51` with tail bytes `0xff, 0x03`; falls back to `cmd 0x0a` if `0x51` is unsupported). The last transmitted 16 bytes are cached at `0x64659222` on R3.

| Firmware | `r5_5a` table address | Bytes sent when `supports_cmd(0x5A) != 0` | Dynamic mutation |
| :--- | :--- | :--- | :--- |
| `ILCE-7RM3` v3.10 | `0x63efcda0` | `7f 01 00 00 00 00 00 00` | None |
| `ILCE-7RM4` v1.10 | `0x63f65347` | `7f 01 00 00 00 00 00 00` | None |
| `ILCE-7RM4` v1.20 | `0x63f68431` | `3f 01 00 00 00 00 00 00` | If `lens_info[0x15d] & 0x10`, sets `r5[1] |= 0x02` (`3f 03 ...`), else clears bit 1 (`0x63880aca..0x63880ae6`). |

The remaining static 8-byte masks are byte-identical across all three firmwares. On R3, `0x63efcda0` has a single code reference (`0x6388a87e`).

### 3.2 Key `ILCE-7RM4` v1.20 <-> `ILCE-7RM3` v3.10 address map [S]

Note: one struct field shifted `-4 B` between R4 (`0x638425c0` return struct `+0xcc`) and R3 (`0x6384ed2c` return struct `+0xc8`).

| Role / predicate | `ILCE-7RM4` v1.20 | `ILCE-7RM3` v3.10 |
| :--- | :--- | :--- |
| `getMountType()` (`5` = LA-EA) | `0x63887998` | `0x638913a8` |
| `supports_cmd(cmd)` (covers `0x5A`) | `0x6387d00c` | `0x6388722c` |
| `g_lens_info` pointer slot | — | `0x6472e364` (initial static target `0x6430fb98`) |
| `focus_actuator_type()` (`[lens_info+0x4e] & 0x0f`) | `0x638887c0` | `0x6389228c` |
| `cmd 0x5A` + `0x1e8 & 1` + `0x1cc >> 7` predicate | `0x63850884` (thunk `0x63d4ea08`, 5 callers) | `0x6385c4b4` (thunk `0x63d007ee`, 5 callers) |
| `[lens_info+0x1e8]` bit 2 predicate | `0x638508bc` | `0x6385c4e4` |
| `lens_af_cap` (`[0x9a] & 0x40` branch) | `0x638888d0` | `0x63891f1a..0x63891f30` |
| `Camera::LC` `actuator == 1` reuse sites (7) | `0x63849af0`, `0x6384a5d2`, `0x6384a5fe`, `0x6384a724`, `0x6384a7b2`, `0x6384ab5c`, `0x6384ad72` | `0x63855c3c`, `0x6385671c`, `0x6385673c`, `0x6385683c`, `0x638568c0`, `0x63856c4c`, `0x63856e72` |
| `R1_LC_1` AF-C convergence cluster | `0x63800b18..0x63801946` | `0x6380e144..0x6380ebe8` |
| `LC_move_peak` | `0x63809ed4` | `0x63819b96` (string ref `0x63819d2a`) |

## 4. Physical hardware verification on `ILCE-7RM3` v3.10 [D]

1. **Handshake spoof confirmed:** Patching R3 `0x63efcda0` from `7f 01` to `3f 03` (clearing bit 6, setting bit 9) and remounting the `LA-EA5` resulted in cache `0x64659222` recording `r4 = ff 7f 00 00 00 00 00 00`, `r5 = 3f 03 00 00 00 00 00 00`, with `supports_cmd(0x5A) == 1`.
2. **Focus-mode popup root cause:**
   - `caps_4d49e (0x64655b8f) + 8` (`0x63891f1a`) == `1` triggers `libObj.so` `0x20b1` (`VALUEID_LENS_AFMF_SW_MF`).
   - `caps_4d49e (0x64655b8f) + 9` (`0x63891f22`) == `1` triggers `libObj.so` `0x20b2` (`VALUEID_LENS_AF_IMPOSSIBLE`).
   - Clearing both flags and updating the 4 `Camera::Lens` `+0x4e` branches (`0x63891c3a`, `0x63892b62`, `0x63892c7c`, `0x63892caa`) eliminated the popups and enabled `AF-S` / `AF-C` switching.
3. **Focus-drive command stream:** Observed `0x638540e8` issuing `cmd 0x1D`, `0x1F`, `0x1C`, and `0x22` packets during focus attempts (SSM sample: `cnt=60`, `1d 2f 1a 00 …`; screwdriver sample after unlock: `cnt=254`, `1d a2 23 00 .. 1d b7 23 00`).
4. **Lens capability compare (`c1` / `c2`):** `c1 (0x64655b8f)` was all zeros for both lenses; `c2 (0x6430fe7a)` matched on all capability bytes (`+0x0e=0x01`, `+0x0f=0x00`, `+0x10=0x01`), differing only in lens ID (`+0x08..0x09`: SSM `35 00` vs. screwdriver `d3 64`).
5. **Final baseline:** A consolidated pure-RAM `.ko` (`4,780 B`, 22 patches + 2 hooks at `0x6388cfbc` and `0x6388cfe8`) runs still-photo **AF-S / AF-C** reliably on screwdriver A-mount lenses and preserves **SSM** AF. When loaded post-boot, one lens/adapter remount is required to trigger the spoofed handshake.

## 5. Lens transport & movie-mode boundary findings [S][D]

### 5.1 Exclusion matrix (`DefInh::sm_refTbl`) & movie AF

- `libSysDef.so sm_refTbl`:
  - `ILCE-7RM3` v3.10: offset `0x164fc`, `3,195 x 6,124` (stride `192` u32, `2,453,760 B`). `ExcValueIdToFactorId` (`libObj.so @ 0xc1dc10`, table `0xff0e5c`) max ID is `0x2c20`.
  - `ILCE-7RM4` v1.20: offset `0x1a528`, `3,878 x 6,351` (stride `199` u32, `3,086,888 B`). `ExcValueIdToFactorId` (`0xd3e6fc`, table `0x115bdac`) max ID is `0x3000`.
- Full diff R4 v1.10 -> v1.20 (`24.6M` bits): only 3 factor IDs changed (`fid=6349 / 0x18cd` for `0x3000`, `fid=6350 / 0x18ce` for external flash powersave, and `fid=3553 / 0x0de1` `-3` slots).
- `0x2cae` (`VALUEID_EXC_LENS_FOCAL_PLANE_PHASE_DETECTION_LENS_CONTRAST_AF_SUPPORT_LENS_AMOUNT_MOVIE_LENS_CHANGEABLE_EMOUNT`, `fid=4985`) exists in R4 v1.20 and restricts `PARAMID_FOCUS_MODE (0x95df)` to MF (`0x137`), **but does not exist in R3 v3.10** (table ends at `0x2c20`). Per official Sony R4 v1.20 documentation, movie mode forces MF even on native `LA-EA5` support.

### 5.2 Body -> lens message queues (traced on hardware) [D]

Tracing OSAL `snd_msg` (`R3 @ 0x635e454c`):

- Queue `0x008f0313` (`0x63864058` / `0x6388898c`): actual body -> lens/adapter command queue.
- Queues `0x00920550` (`0x6388d2cc`, fixed `0x00920111`) and `0x011006e9` (`0x6388db88` / `0x63887c30`, header `0x000d`): lens driver -> system event notifications, not hardware lens commands.
- Queue `0x0061003c`: high-rate (~60 Hz+) periodic heartbeat; tracers must filter it out to avoid serial/USB log flooding.
- Native E-mount lens `AF-S -> MF -> AF-S` toggle produced **0 messages** on `0x008f0313` (only 1 each on `0x00920550` and `0x011006e9`).
- A-mount SSM physical switch (`AF -> Limit -> MF -> Limit -> AF`) emitted 4 identical toggle pulses (`07 bf bf 70 00 00 01` followed ~16 ms later by `07 bf bf 70 00 00 00`).

### 5.3 Second variable-length sender (`send_urgent_cmd`) & ruled-out MF-retract tests

- `send_urgent_cmd()`: R3 `0x638890b0` (13 callers), R4 v1.10 `0x6387d454` (19 callers), R4 v1.20 `0x6387f158` (19 callers).
- Ruled out under controlled A-B-A testing (verifying AF-S lock after remount before issuing the candidate command):
  1. Re-sending `cmd 0x5A` with AF bits cleared: focus ring remained locked.
  2. Sending `(5, 0x3c, 1)` + `[0x53, 0x80, 0x00, 0x00]`: focus ring remained locked.
  3. Sending `(5, 0x0b, 1)` + `[0x0d, 0x01]` (calling `0x6388d02d(1)` directly returned `ret=2`): focus ring remained locked.

### 5.4 `AF-A` open boundary [S][D]

- In `libObj.so`, focus-mode requests map `1..7 -> 0x7a..0x7e, 0x2c5, 0x2c6` (`0x4bfd7a -> 0x489188`) and send `PARAMID 0x9557` (`0x4bfd9e -> 0x477c3c`); completion (`pvt_ProcessFocusModeCmpEvt`, `0x4a4280..0x4a4420`) maps back via `0x4891f0`.
- Live `av-cam` state readback showed `AF-S` -> `fbac=2, fbb8=2` and `AF-C` -> `fbac=4, fbb8=4` (both `mt=5`, compatibility flag `0x637e9800() == 1`).
- Even with active exclusion factors `2948` and `3553` cleared in both `sm_refTbl` and live `mp_inhTbl`, selecting `AF-A` silently reverted to `AF-S` with no popup while `AF-C` succeeded. Tracing the `0x9557` command/completion path is left for follow-up work.

## 6. Operational note & non-claims

- **Avoid hot `rmmod` of active `av-cam.bin` code patches:** RTOS concurrent execution can reboot the camera; reboot to revert cleanly.
- Single `ILCE-7RM3` v3.10 body tested. Heavy screwdriver-lens peak current draw, long-term AF-C hunting/damping tuning, and MF shaft retraction sequence are not yet characterized.
- No proprietary binaries, disassembly dumps, or firmware payloads are included in this record.

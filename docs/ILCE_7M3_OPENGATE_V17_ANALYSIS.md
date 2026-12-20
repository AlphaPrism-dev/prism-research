# ILCE-7M3 4.04: analysis of ArcaneLantern Kit 2 v17 (open gate tests 22-27) and LiveView desqueeze

> **Superseded status (2026-12-19):** this is the v17 record. The later versions v19-v27, their camera results
> (full 3:2 open gate with mode R726) and every failure since are in the hub
> [opengate-7m3/README.md](opengate-7m3/README.md).

Status: **research record, offline only.** Nothing in this document was run on a camera. No step used USB, service
mode, Senser, `/dev/mem` or a physical body. Every camera step in section 8 is a proposal that needs the owner's
explicit OK for each command.

Round 3 update (same date): section 6 records round 3a (static investigations), 3b (adversarial verifiers) and 3c
(QEMU campaigns). Sections 7-9 replace the round-1/2 package, risk and test-order sections: the rebuilt
`OpenGate7M3.mod` now **writes** av-cam RAM (owner decision, 1.1). Sections 1-5 are the round-1/2 record; where
round 3 changed a statement there, a short note points to section 6.

Date: 2026-12-08. Branch `feat/a7m3-opengate-desqueeze` (base `0271220c`). Working records (git-ignored) are under
`artifacts/opengate-v17/`. This document summarises them and, where a verifier corrected an investigator, uses the
corrected statement and says so.

Labels used throughout:

| Label | Meaning |
| :--- | :--- |
| **[O]** | Observed: bytes or disassembly read from a named file at a named offset, or console/trace output read from a run |
| **[E]** | Emulated: result of a bounded Unicorn replay or a QEMU `sony-a7m3` run (says nothing about real hardware) |
| **[I]** | Inferred from observed code or emulation, not executed on hardware |
| **[A]** | Assumed: not verified by us |
| **[3P]** | Claim of the third-party kit, not verified by us |

Contents:

1. Scope, inputs and identities
2. Address-by-address audit of Kit 2 v17 tests 22-27
3. The three kit unknowns, and the dmm.ko route question
4. QEMU and Unicorn validation
5. LiveView desqueeze
6. Round 3 results (write route, DFE timing, Mode B, desqueeze design)
7. Built package (round 3 build)
8. Risk map and proposed physical test order
9. Open questions and next boundaries

---

## 1. Scope, inputs and identities

### 1.1 Scope and boundary

- The work audits the patch bytes of ArcaneLantern's "Kit 2 v17" open-gate tests 22-27 against our local ILCE-7M3
  4.04 binaries. It also answers the three unknowns the kit lists, validates what can be validated in emulation, and
  designs/builds a LiveView desqueeze mod.
- **Offline-only boundary.** Static analysis (Capstone, pyelftools, our own parsers), Unicorn replays of original
  firmware code, and QEMU `sony-a7m3` runs. Firmware was read from the main checkout's 4.04 extraction and never
  copied into Git-tracked paths.
- **Third-party repository = data.** Nothing from the kit was executed or imported. Its Python and C were read as
  text, and its `.so` helpers were hashed and disassembled only. Its `AGENTS.md`/`CLAUDE.md` address its own agents
  and were ignored as instructions.
- **Forbidden mechanism, analysed but not reproduced.** The kit's helper writes av-cam DRAM with
  `pread64`/`pwrite64` on `/dev/mem`. In v17 it also walks the kernel's two-level page tables through `/dev/mem`
  and writes `dmm.ko` `.bss`. Our rules forbid this: AGENTS.md `E0314` (bulk `/dev/mem` scans and
  page-table/kernel-memory sweeps rebooted the camera) and `E0647` (DRAM and `read()` on `/dev/mem` are forbidden;
  every access goes through `tools/devmem_policy.py`). No deliverable here contains that mechanism.
- **Round 3 owner decision.** The owner authorised av-cam RAM writes for the Open Gate mod with the Cine422-style
  single-page `/dev/mem` mapping method (stock check before writing, readback, full restore on OFF). The rebuilt
  mod uses that method with one change of attribute (no `O_SYNC`, 6.2). Still excluded: `read()`/`pread`/`pwrite`
  on `/dev/mem`, scans, page-table walks, kernel or `dmm.ko` writes (tests 26/27), and any persistent write.

### 1.2 Third-party input

ArcaneLantern/a7iii-open-gate-test, commit `79214aa13bdd47a7fff9bdd614c286dcb5b1f5a0` (2026-12-07), kit
`m3kit2_v17`, `N_STEPS 27`. Diff base: the v16 clone at commit `d679075` (`N_STEPS 21`).

| Kit file | SHA-256 [O] |
| :--- | :--- |
| `K2_TEST.md` | `c3648191b3a78a61a7c7fa9d9e8418f0eb1f2d239a70c1804bd284dc462bba70` |
| `README.md` | `2ff7618effbea593e73ebadb50c33c6b84cf07bd91a8f5b7ccf9dc21f2cf2d97` |
| `PROVENANCE.json` | `c24774bb0eac29c8711dc5b831522b49b0a03f1822b0b8279ccbac7805e383b0` |
| `K2_open_gate/m3og.py` | `a346154dd8e3d467dab89f805095ec904c385913ee34341ca73da77f5167ffb8` |
| `K2_open_gate/predictions.json` | `9041e716341a4cdc14f88b4aec367da8a0ddca12bbebef7d6db5c436fd5731bd` |
| `helper/m3og.c` | `ff66e2d41accb8168120dc6261de1eeef6b1c521783b0da3539295c71378f460` |
| `helper/m3og_design.h` | `7b97f07b7e8e204bd98d452d57538bd10fc16fb72fd86b6f4fef4a636295b82d` |
| `helper/libJit_m3og_test22.so` | `f7b247ed428491f83ba37043988c43f87e964b6e87071dc5170b0e204245d97e` |
| `helper/libJit_m3og_test23.so` | `60a1432e24443d721ed74ee0888fb9353a08a41619cd8713fd731ec44bbc547a` |
| `helper/libJit_m3og_test24.so` | `de0bb44af6871d2f01cd7d196ff87eea33109482b80f29fcce15ebb2b5e76849` |
| `helper/libJit_m3og_test25.so` | `9fb653e3ba6741145dc956aacd1d5bc005e4d2362ddef3408251ac8828cac4f2` |
| `helper/libJit_m3og_test26.so` | `0a88c10f4c0e614eaa0a38aa6ee8591d53e7a4d47dcee2c36a21710ef0eaac72` |
| `helper/libJit_m3og_test27.so` | `519f09e9db033563c799e09e4251a940585148ba01e7be6289f00a96ed765fb5` |

[O] All 73 SHA-256 entries in `PROVENANCE.json` match the clone (VERIFY_A1 tests 26/27). `PROVENANCE.json` pins
kit files only. The full av-cam file is pinned elsewhere in the kit (`K1_readonly/expected_404.json`, 18,449,784 B,
`e1b0f84e...`), which equals ours (VERIFY_A1 tests 23/25 correction 4). The kit identifies firmware by its `IDENT`,
`PAGE_SHA` and `MPR_IDENT` tables. All of them match our files [O]. The 16 `PAGE_SHA` pages are reported by the
helper, not required (m3og.c comment), so they are a consistency check, not a gate.

### 1.3 Our 4.04 binaries

All read from `firmware/extracted_a7iii_v4.04/firmware.tar_unpacked/` in the main checkout (read-only). Re-hashed
for this document [O].

| Binary | Size (B) | SHA-256 | Address rule |
| :--- | ---: | :--- | :--- |
| `nflasha3_unpacked/av-cam.bin` (= QEMU `data/av-cam.bin`) | 18,449,784 | `e1b0f84e8323005a34b43de6dd0083fca712d2c654f0d9716512e0a54631bbe7` | file = VA - `0x635C6000`; PA = VA - `0x60000000` |
| `nflasha15_unpacked/lib/libmpr.so` | 12,516,292 | `16b0260a33748838ba05fdb79e11392e7562052f79ed072123b1bf991bab966d` | file = VA (first PT_LOAD off 0, filesz `0xBC9124`, R+X) |
| `nflasha15_unpacked/lib/libObj.so` | 19,825,596 | `1117453a969c9dedeb9bf6b006514fd9c2644a79085590a797189df109d64d23` | ELF VA; reference base `0x062C0000` |
| `nflasha15_unpacked/lib/libBizFw.so` | 317,892 | `5ae5eaf81286d99214e14d640bd276277fd22a1d137aec502f508022b3409910` | ELF VA; reference base `0x05596000` |
| `nflasha15_unpacked/lib/viewUnified2.so` | - | `f561a1e5...5e5129` (pinned in `ilce7m3_layout.py`) | ELF VA |
| `nflasha15_unpacked/bin/im.elf` | - | `de26c4b208d9d4524a0d0e76474b626ddd5902a868c2b271d19ec1c7caffdbe5` | launcher; not patched by the kit |
| `nflasha15_unpacked/kmod/dmm.ko` | 83,320 | `f0df6a0e335e8a1bf71c01b9a7d1caeefdb8c7353f96ec8c699a0b3c8d6e1ae6` | ET_REL; `.bss` NOBITS `0x2EC888` |
| `0800_appli/setting/DmmConfig.bin` | 76,524 | `3de50aead57d7ceb4d39e0ba75073d0c8c316707d65cbeb42c46faa326685262` | parsed by dmm.ko at module init |
| `nflasha3_unpacked/vmlinux.bin` (= QEMU `nflasha3-Image`) | - | `175df4fc47ddf51c1677cb71066e76552c62cfbe0df1ea5fe752589098a06f4d` | file 0 = VA `0x60108000` |
| Backup `0110_backup/.../CX62200_UC2.bin` | - | `e85849b2...9b30bbce2` | parsed with `research/zve10/pmca/backup.py` |

[O] av-cam file offset 0 = `0a 00 00 ea 4f 52 49 4c 04 00 00 00 44 60 5c 63`, which equals the kit's `LIROHDR`.

### 1.4 Tools

- Capstone 5.0.7 (Thumb/ARM, skipdata), pyelftools, `tools/research/arm_plt.py`, `tools/research/decode_kernel_kallsyms`.
- Unicorn 2.1.4 in `~/.venv-a7m3`: original-code replays of av-cam, libmpr and dmm.ko functions
  (`tools.research.dmm_config_trace.DmmConfigProbe` for the dmm parser).
- QEMU 11.1.3-based `qemu-system-arm`, machine `sony-a7m3` (binary SHA-256 `124f1765...7f48c9`), started through the
  worktree's `emulators/qemu-a6400/run.sh`, plus the `libtcg_trace` plugin and a gdbstub RSP client in physical mode.
- Build: LLVM 22.1.8 `clang`/`ld.lld` from the venv's `ziglang` wheel (Homebrew `llvm@22` was not installed),
  Cine422 flags (`thumbv7-linux-gnueabi`, cortex-a5, `vfpv3-d16`, `-mno-movt`, `-fpie`).

### 1.5 Records this document is built from

| Record (`artifacts/opengate-v17/`) | Subject | Verifier |
| :--- | :--- | :--- |
| `A1_tests22_24_frontend.md` | tests 22/24 (front end, camera core) | `VERIFY_A1_tests22_24_frontend.md` |
| `A1_tests23_25_recorder.md` | tests 23/25 (3456x2304 output) | `VERIFY_A1_tests23_25_recorder.md` |
| `A1_tests26_27_3840x2560.md` | tests 26/27 (3840x2560, dmm.ko) | `VERIFY_A1_tests26_27_3840x2560.md` |
| `A2_unknown1_encoder_start.md` | kit unknown 1 | `VERIFY_A2_unknown1_encoder_start.md` |
| `A2_unknowns2_3_dmm_buffers_pagetable.md` | kit unknowns 2 and 3 | `VERIFY_A2_unknowns2_3_dmm_buffers_pagetable.md` |
| `A2c_qemu_validation.md` | QEMU runs of tests 24/25 | (cross-checked by round 2) |
| `A3_liveview_scaler.md` | LiveView display scaler | `VERIFY_A3_liveview_scaler.md` |
| `round2/*/VERIFY.md`, `round2/r2-mpr-gates/REPORT.md` | libmpr gates, av-cam write route, boot descriptors, desqueeze AUTO path, S-Ele refresh in QEMU | self-verifying (see notes) |
| `round2/ROUND2_PLAN.md` | synthesis of rounds 1-2 and an offline next-step list (Q0-Q8) | none (synthesis) |
| `A3b_build_report.md` | package build | `REVIEW_build.md` |
| `build/opengate-v17/COMPATIBILITY.md` | package matrix | corrected by `REVIEW_build.md` |
| `CRITIC.md` | completeness review of this document and the records; independent byte re-audit (2.10) | - |
| `round3/r3-coherent-write_REPORT.md` | av-cam write route (kernel `/dev/mem` path, cache attributes) | `round3/r3-coherent-write_VERIFY.md` |
| `round3/r3-dfe-timing_REPORT.md` | test 24 front-end timing, SGC0 block, A1/A2/A3 variants | `round3/r3-dfe-timing_VERIFY.md` |
| `round3/r3-modeB-yc_REPORT.md` | Mode B (3456x2304): OPEN key, YC pin, APL, FE | `round3/r3-modeB-yc_VERIFY.md` |
| `round3/r3-desqueeze-fix_REPORT.md` | desqueeze In/Out semantics, gates, column hook | `round3/r3-desqueeze-fix_VERIFY.md` |
| `round3/qemu/q1_REPORT.md` (`q-dfe-1524`) | QEMU: last writer of `0xFC0A1520/1524` at 4K 24p REC | `round3/qemu/VERIFY.json` [0] |
| `round3/qemu/q2_REPORT.md` (`q-modeB-yc`) | QEMU: Mode B encoder input, APL, strip stage | `round3/qemu/VERIFY.json` [1] |
| `build/opengate-v17/COMPATIBILITY.md`, `mods/opengate_7m3/README.md` | round 3 build | - |

Note: four round-2 subjects (`r2-avcam-write-route`, `r2-boot-descriptors`, `r2-desqueeze-auto`,
`r2-sele-refresh-qemu`) have only a `VERIFY.md`. Their investigator reports were returned inline and never written
to disk, so only the verifier's version of those findings is used here.

Short names used in this document and in the records: A1 22/24 = `A1_tests22_24_frontend.md`; A1 23/25 =
`A1_tests23_25_recorder.md`; A1c (also "A1 26/27") = `A1_tests26_27_3840x2560.md`; A2 = `A2_unknown1_encoder_start.md`;
A2b = `A2_unknowns2_3_dmm_buffers_pagetable.md`; A2c = `A2c_qemu_validation.md`; A3 = `A3_liveview_scaler.md`;
A3b = `A3b_build_report.md`. `VERIFY_<name>` is the verifier of the same record.

Naming clash: `round2/ROUND2_PLAN.md` calls 3840x2560 "Mode C". In the built `OpenGate7M3.mod` and in this document,
Mode C is kit test 22 (1.185x crop) and 3840x2560 (tests 26/27) is not a mode.

---

## 2. Address-by-address audit of Kit 2 v17 tests 22-27

### 2.1 How the kit encodes and applies a test [O]

- `m3og_design.h` holds 41 `u8` arrays, a `PATCHES[8058]` pool and 48 block records
  `{name, va, len, stock*, u16 poff[27], u16 npatch[27]}`: 26 common, 2 x 8 TV-system (`BLK_SYS`), 4 libmpr
  (`BLK_MPR`), 2 dmm (`BLK_KDM`). Test N uses index N-1. Its bytes are `npatch[N-1]` triplets
  `{off_lo, off_hi, value}` at `PATCHES + poff[N-1]`, applied over the stock array. `TEST_IDX = LEVEL - 40`.
- There is **no bit mask** in any block. Whole bytes are replaced. The only read-modify-write bytes are two flag
  bytes (2.6).
- Precondition: every byte of every block must hold either stock or this test's byte, else nothing is written.
  Runs of up to 64 B are written, each run is read back, and any failure undoes everything written.
- Write paths:
  - av-cam: `pwrite64` on `/dev/mem` at PA = VA - `0x60000000`, no pattern search, no I-cache maintenance;
  - libmpr: in-process `mprotect(RWX)`, byte stores, `mprotect(RX)`, ARM `cacheflush` (`0xF0002`). These are
    copy-on-write pages of the process that loads the helper;
  - dmm.ko: page-table walk from PA `0x104000` and `pwrite64` on `/dev/mem` (2.5, 3.3).
- TV system: picked at run time from the runtime table `T14 = 0x64200000` (stride `0x78`): slot 28 = 59.94
  (drive `0x1f`), slot 27 = 50 (drive `0x89`).
- [O] Source vs compiled helpers: every `.so` embeds all 41 arrays and all 48 block structs byte-exact. Builds
  differ only in level-dependent constants. No source-vs-binary mismatch was found by any investigator or verifier.

Per-test totals, per camera (one TV system; corrected by VERIFY_A1 26/27 C4):

| Test | Kit name | av-cam bytes | libmpr bytes | dmm bytes | Total |
| ---: | :--- | ---: | ---: | ---: | ---: |
| 22 | 1.185x crop squeezed into 3840x2160 | 629 | 0 | 0 | 629 |
| 23 | 22 + 3456x2304 output | 729 | 9 | 0 | 738 |
| 24 | full frame squeezed into 3840x2160 (= v16 test 21) | 404 (419 counting both TV-system sets) | 0 | 0 | 404 |
| 25 | 24 + 3456x2304 output | 504 | 9 | 0 | 513 |
| 26 | 22 + 3840x2560 | 905 | 4 | 18 | 927 |
| 27 | 24 + 3840x2560 | 674 | 4 | 18 | 696 |

Derived from the verified per-block counts: 927 - 629 = 2 x 113 + 50 + 4 + 18; 696 - 404 = 2 x 110 (net from
stock) + 50 + 4 + 18. All of these tests also write the two flag bytes of 2.6.

### 2.2 Local 4.04 match (all tests) [O]

- Every stock byte of every ROM-resident block that tests 22-27 require equals our av-cam/libmpr file at the rule
  in 1.3. Each of three investigators and three verifiers checked this independently. The reviewer re-checked it
  across all 84 plan sites, with 0 mismatches.
- The only non-matching "stock" bytes are **runtime RAM blocks**: `timing_rt_ntsc` `0x64200D88`, `timing_rt_pal`
  `0x64200D10`, `timing_derived_ntsc` `0x64201B6C`, `timing_derived_pal` `0x64201B3C` (and, for other tests,
  `size_rt_*`, `readout_*` near `0x6460B000`). They are `00` in the file, so they cannot be checked statically.
- [E] QEMU closed part of this gap: at boot, av-cam itself fills `0x64200D88/8C` with 836/1718 and `0x64201B6C` with
  `0x26`. These equal the kit's stock values (4.1).
- dmm.ko `.bss` records: the stock bytes were checked by running the original 4.04 parser in Unicorn [E] and by a
  QEMU host-side page walk [E] (3.2).

### 2.3 Test 24 (full frame squeezed into 3840x2160)

Binary av-cam unless stated. VA / file offset; values are u16 LE unless stated; mask "exact" = whole bytes under
the all-or-nothing precondition. Local 4.04 = MATCH for every static row.

| Address (VA) | Len | Original | New | Mask | Local 4.04 | Meaning | Conf. |
| :--- | ---: | :--- | :--- | :--- | :--- | :--- | :--- |
| `0x646F04E2` (file `0x112A4E2`) | 1 | `17` | `1b` | exact | MATCH | sensor register `0x0012`, reglist column 14 (drive `0x1f`/`0x89`) | high |
| `0x646F0662` | 1 | `04` | `00` | exact | MATCH | register `0x002C` | high |
| `0x646F067A` | 1 | `11` | `15` | exact | MATCH | register `0x002E` | high |
| `0x646F13CA`, `0x646F13E2` | 1+1 | 373 (`75`,`01`) | 61 (`3d`,`00`) | exact | MATCH | registers `0x0728/0x0729`: vertical window start (line pairs) | high |
| `0x646F13FA`, `0x646F1412` | 1+1 | 1706 (`aa`,`06`) | 2018 (`e2`,`07`) | exact | MATCH | registers `0x072A/0x072B`: window count (3412 -> 4036 rows) | high |
| `0x63E0D798` (file `0x847798`) `fe_rec_0a` | 1344 (128 B, 65 u16 changed) | heights 3426/3392/3376 (+ 5 sub-heights 3391..3429), half heights 1711/1695, quarter height 848, step `+0x20E` 5818 | 60 words +624 (4050/4016/4000 ...), 2 words +312 (2023/2007 at `+0x1E4/+0x1EC`), 2 words +156 (1004 at `+0x250/+0x254`), step 6888 | exact | MATCH | FE window record 10, kit "key 0x0a" (selector `0x637872C4`: drive `0x1f`/`0x89` sub-index 10 -> record 10) | high bytes / medium roles |
| `0x63E12B98` `fe_rec_19` | 1344 (128 B, 65 u16) | as above | as above (same offsets) | exact | MATCH | FE window record 26, kit "key 0x19" (sub-index 25 -> record 26) | high / medium |
| `0x63E1B2CC` / `0x63E1C500` `dfe_rcv0/1` | 280 each | 3519/3519/3517 | 4143/4143/4141 | exact | MATCH | receiver generator lines [3P naming] | medium |
| `0x63E1AB1C` / `0x63E1BA4C` `dfe_lnk0/1` | 560 / 456 | 3505/3505/3489/3505 | +624 | exact | MATCH | link generator lines [3P] | medium |
| `0x63E16A38` / `0x63E17AB4` `dfe_img0/1` | 560 each | 12 words (3441, 3436, 3425, 3391) | +624 | exact | MATCH | image generator lines [3P] | medium |
| `0x63E17570` `dfe_of0` | 152 | 3436/3436/3426; u32 `+0x94` `0x0004FB72` | +624; `0x0005E302` | exact | MATCH | output-format lines; frame total = 95 x lines - 1 | medium |
| `0x63E1BF00` `dfe_mux0` u32 `+0x1C` | 200 | `0x0027BAF0` (3426 x 760) | `0x002EF770` (4050 x 760) | exact | MATCH | mux total | medium |
| `0x63E1CA38`, `0x63E18C54`, `0x63E18FFC`, `0x63E1C208` `+0x0C` | 32 each | 3505 | 4129 | exact | MATCH | link-to-image windows | medium |
| `0x63E15610` `dfe_drv` | 192 | 3392 x8, 3376 x2, 3437 x2 | +624 | exact | MATCH | front-end drive table row | medium |
| `0x63E1ADF4`, `0x63E1BD0C`, `0x63E17974` `+8` | 12 each | 3437 | 4061 | exact | MATCH | frame-memory port line count | high (layout) |
| `0x63E21204` (file `0x85B204`) `timing_rom_ntsc` | 8 (u32 x2) | 836, 1718 | 707, 2030 | exact | MATCH | camera-core timing pair, slot 28; frame time kept (1,436,248 vs 1,435,210) | medium |
| `0x64200D88` `timing_rt_ntsc` | 8 | 836, 1718 (kit stock) | 707, 2030 | exact | file `00` (runtime) | runtime copy in T14 row 28 | high [E] (4.1) |
| `0x64201B6C` `timing_derived_ntsc` | 1 | `0x26` | `0x20` | exact | file `00` (runtime) | round(24 x 836/525) -> round(24 x 707/525) | high [E] (4.1) |
| `0x63E19CC8` `dfe_trs_ntsc` `+0x1C/+0x1E/+0x96` | 280 | 3436, 835, 3436 | 4060, 706, 4060 | exact | MATCH | transfer generator lines / period-1 | medium |
| `0x63E21654`, `0x64200D10`, `0x64201B3C`, `0x63E16D68` (PAL set) | 8/8/1/280 | 823/1718, 38, 822 | 696/2030, 32, 695 | exact | ROM MATCH; RT runtime | 50 Hz slot 27 | medium (PAL path [I]) |

Plus the two flag bytes (2.6). Not touched: `dfe_l54`, encoder/format tables, libmpr, dmm.

Port memory: the ports are `{stride 6080, x, 0, width, lines, 0}`, so 6080 x 4061 = 24,690,880 B per port buffer
[O arithmetic]. The kit says this fits "the 25.17 MB block" [3P]; 25.17 MB = `0x1800000` (24 MiB), leaving 474,944 B
(78 lines) of margin. The parsed 4.04 DmmConfig.bin has 25 extent child records of exactly `0x1800000`
(`scratch/a1c/dmm_tables_404.json`), and which of them backs ports 5/6/9 was **not traced** by us. Test 24 changes
no DMM byte, so this fit is the only memory argument for test 24 and it is [3P]/unverified.

VERIFY_A1 note: column 0 (stills) uses window 59/2021, not 61/2018. Test 24 starts 2 line pairs later and is
3 pairs shorter than the stills window. On the a6400 the Bayer phase depended on start alignment (E0721), so this
detail matters.

### 2.4 Test 22 (1.185x crop squeezed into 3840x2160)

| Address (VA) | Len | Original | New | Mask | Local 4.04 | Meaning | Conf. |
| :--- | ---: | :--- | :--- | :--- | :--- | :--- | :--- |
| `0x646F034A` | 1 | `16` | `18` | exact | MATCH | register `0x0001` (mode byte) = column 15 (4K 30p crop) value | high |
| `0x646F0AFA` | 1 | `30` | `6d` | exact | MATCH | register `0x023C` = column 15 value | high |
| `0x63E0D798` `fe_rec_0a` | 1344 (236 B, 132 words) | 4K 24p widths | values of FE record 20 (`0x63E10C18`) | exact | MATCH | crop-composite record (crop widths, full-frame heights) | high (132/132 words equal record 20) |
| `0x63E12B98` `fe_rec_19` | 1344 (268 B, 158 words) | as above | values of FE record 2 (`0x63E0AD98`) | exact | MATCH | as above | high (158/158) |
| `0x63E1B1B4` `dfe_l54` | 96 | 768/759/759/760 | 640/631/631/632 | exact | MATCH | list at descriptor slot +88 | medium |
| rcv0/1, lnk0/1, img0/1 lists | 280-560 | 4K 24p horizontal words | crop descriptor's list words | exact | MATCH | horizontal generator quantities | high values / medium roles |
| `0x63E17570` `dfe_of0` | 152 | 760, 759; `0x0004FB72` | 632, 631; `0x000424A2` (79 x 3437 - 1) | exact | MATCH | output widths, recomputed total | medium |
| `0x63E1BF00` `dfe_mux0` | 200 | `0x0027BAF0`, 760, 6080 | `0x002109F0`, 632, 5056 | exact | MATCH | mux total, words/line, stride | medium |
| `lnkw10/11/30/31` | 32 each | 763 / 818 / 763,37,759 / 818 | 634 / 657 / 634,29,631 / 657 | exact | MATCH | horizontal link windows | medium |
| `0x63E15610` `dfe_drv` | 192 (17 words) | 4K 24p row | next row `0x63E156D0` (17/17) | exact | MATCH | drive table widths | high values |
| ports 5/6/9 | 12 each | stride 6080, widths 2816/3264/6080 | 5056, 2432/2624/5056 | exact | MATCH | frame-memory port stride/width | high |

Plus the flag bytes. No TV-system block, so it applies structurally on both systems. The kit says the crop mode
exists only on 59.94 [3P]. Corrections and additions from VERIFY_A1:

- That descriptor `0x646EFC18` belongs to drive `0x13` is [I]: no code path from `0x13` to it was traced.
- **Possible missed site:** every descriptor also has a slot `+92`. The crop descriptor points to `0x63E4DD1C`, whose
  values differ horizontally from the 4K 24p list `0x63E4DD4C`. Test 22 leaves that list stock. Its role is unknown
  (candidate, not a confirmed bug). The crop transfer list `0x63E1E620` also differs at `+0x24`. Neither test
  touches it.
- The kit pairs the crop mode's register `0x0001`/`0x023C` with the 4K 24p vertical window and timing. The kit
  itself flags the different line time (6.1 vs 7.3 us) [3P].
- Tests 22 and 24 are almost orthogonal: 22 changes horizontal quantities, 24 vertical ones. They share only two
  frame totals (`dfe_of0 +0x94`, `dfe_mux0 +0x1C`), and those conflict. A "crop + full height" combination does
  not exist in the kit.

### 2.5 Tests 23 and 25 (3456x2304 output)

Test 23 = test 22 + 109 bytes; test 25 = test 24 + the same 109 bytes (0 differing bytes elsewhere). The 109 are
**100 av-cam bytes** (4 row tables x 6 rows x 4 B = 96, plus the 4 immediate bytes in `enc_ch_size` and
`fmt_4k_size`) and **9 libmpr bytes** (2 + 2 + 1 + 4), re-counted from the header by the critic (2.10). Size word
`0x08700F00` (2160<<16 | 3840) -> `0x09000D80` (2304<<16 | 3456); Thumb-2 modified immediate imm8 `70`->`58`
(`#0xF00`->`#0xD80`) and `07`->`10` (`#0x870`->`#0x900`). Register and encoding are unchanged.

| Binary | Address | Len | Original | New | Mask | Local 4.04 | Meaning | Conf. |
| :--- | :--- | ---: | :--- | :--- | :--- | :--- | :--- | :--- |
| av-cam | `0x63E34058 + r*0x64`, r = 0..5 | 6x4 | `00 0f 70 08` | `80 0d 00 09` | exact | MATCH | `config_start_param_avc` rows 0-5, `+0x04` = size; AVC row-match key | high |
| av-cam | `0x63E34ECC + k*0x64` (rows 37-42) | 6x4 | same | same | exact | MATCH | rows 37-42 (type 5) | high bytes / medium use |
| av-cam | `0x63E389F0 + r*0x28` (records 0-5) | 6x4 | same | same | exact | MATCH | create_ch table (base `0x63E389D8`), `+0x18` size; match key | high |
| av-cam | `0x63E38FB8 + k*0x28` (records 37-42) | 6x4 | same | same | exact | MATCH | same table, records 37-42 | high |
| av-cam | `0x639F4566`, `0x639F456C` | 1+1 | `70`, `07` | `58`, `10` | exact | MATCH | `mov.w r3,#0xf00/#0x870` in create_ch builder `0x639F44EC` | high |
| av-cam | `0x6392A914`, `0x6392A91C` | 1+1 | `70`, `07` | `58`, `10` | exact | MATCH | `mov.w r1/r2` in `Initialize/StaticSetInfo.cpp` `0x6392A844` (`fmt_4k_size`) | high bytes |
| libmpr | `0x85D7D4`, `0x85D7DA` | 1+1 | `70`, `07` | `58`, `10` | exact | MATCH | `MprLibCore::GetPictureSize` case 3 | high |
| libmpr | `0x3D718C`, `0x3D7190` | 1+1 | `07`, `70` | `10`, `58` | exact | MATCH | track-size getter `0x3D7150` (only caller `RecMovieMulti::SetMovieInfo`) | high |
| libmpr | `0x7BD09A` | 1 | `70` | `58` | exact | MATCH | `mp4FileLib_Rec::AddVideoSampleDes` width switch | high |
| libmpr | `0x7BB5A8` | 4 | `00 0f 70 08` | `80 0d 00 09` | exact | MATCH | `SetRecAttribute` allow-list literal (only real reference `0x7BB3EC`) | high |

Corrections applied (verifiers):

- In the create_ch builder, for stream types other than 5..7 (which includes the AVC type-4 rows), the
  `enc_ch_size` immediates are the **primary** source of the CREATE_CH maximum size. The row's `+0x18` is only the
  match key. The investigator had called the immediates the fallback (VERIFY_A2 4.2). The kit patches both, so the
  test bytes are unaffected.
- The type tag is 5 for AVC rows **37-65**, not 37-49 (VERIFY_A1 23/25).
- Kit 2's block check covers Cine422's bytes of rows/records 0-4, not row/record 5 (VERIFY_A1 23/25). The
  conclusion is unchanged: Kit 2 refuses whenever Cine422 is ON.
- `libJiritsu.so` is referenced from `libIMDB.so` (a DT_NEEDED of im.elf), not from im.elf itself.

What tests 23/25 leave at 3840x2160 (bytes [O], consequence [I] unless marked [E]):

- **av-cam encoder input (YC pin):** see 3.1. No kit byte is on the copier chain.
- **libmpr gates** (`round2/r2-mpr-gates`, verified):
  - G1 `AviSeqCommon` size->id `0x26D8C8`, table `0x94F884` (miss -> `0x32000002`) [E];
  - G2 `CreateNewMovieResource` width chain `cmp.w r2,#0xf00` at `0x7BBF12` (else `0xB0810001`) [E];
  - G3 `xavcIfo_DbGlobal` classifier `0x8D7F6C`, literal `0x8D8064` (else `0xB0810001`) [E];
  - MRec size producer `0x3DB2BC` case 3 (`0x3DB3BE/0x3DB3C2`), the source of the writer's w/h [O]/[I].
  - With the kit-25 bytes alone, the Unicorn chain `SetRecAttribute -> CNMR` fails at `0x7BBF12` with `0xB0810001`
    [E, 360-run matrix].
  - A proposed FULL25 set (kit 9 bytes + 13 more one-byte/one-word edits) passes the chain [E]. It was not built
    into any mod.
  - VERIFY corrections:
    - the G4 avcC sites are not gates (only header level/profile metadata);
    - `0x7BE746` is on the HEVC path and is not needed;
    - a missed METAMGR size table `0xA41088` (row id `0xF`, w at `0xA41128`, h at `0xA4112C`) leaves the codec
      metadata unset.
- **Further unpatched 4K constants:** an av-cam type-14 group (`0x63E33E74`, `0x63E33ED4`, create_ch records 93/94),
  an "is 4K" predicate `0x6368630C` (literal `0x6368631C`), `apl_mov_get_table` `0x637791B8` (table `0x63E08B3C`),
  and about 17 more `mov.w #0x870` sites. None of these was shown to be on the 7M3 4K movie path. They are leads,
  not proven gaps.
- **`fmt_4k_size` runs only at boot.** Its function has a single caller inside the "Liro Start" task. In QEMU it
  hit once at boot and never after a live write [E]. A post-boot write of its immediates cannot change the request
  side. The RAM descriptor it fills (`0x6433A378..0x6433A385`) is read in 4K after a post-boot write [E] (4.3).
- **Emulated failure mode for 23/25 [E]:** after a post-boot write of the 100 av-cam bytes, every AVC
  start-parameter search and every create_ch search in 4K REC missed. The create_ch builder `0x639F44EC` was never
  called (4.2).

### 2.6 Flag bytes written by tests 12-27 (levels 51-66) [O]

| Address | PA | Operation | Meaning (traced in our 4.04 file) |
| :--- | :--- | :--- | :--- |
| `0x6433CD5E` | `0x0433CD5E` | `|= 0x40` | Read by `FUN_63935730` ("S-Ele Refresh"). Bit 1 skips the loop. Bit 6 skips the forced exception `str r7,[r7]` (r7 = 0) at `0x639357B0` after counter `0x643548DC` > 10. It **hides** a refresh failure. It does not fix one. |
| `0x6404D242` | `0x0404D242` | `|= 0x0F` | Read by `FUN_637A35BC`: enables the `[DrvSgc0Start]mode%d,syncMode%d,H%d,V%d,VdNum%d` print and three dump calls on drive-mode change. Diagnostic, but not passive: the first dump helper (`0x637A2B50`) reaches a DFE latch-register store (`0x637AB694`, `regbase+0xA1114`) at call depth 2, so the `Mode change` setting (menu index 2, active/diagnostic; not the default since 2026-12-08) writes that register at every drive-mode change (7.1.2). |

v16 test 21 also set these flags, so they are not a v16/v17 difference.

Refinements from `round2/r2-sele-refresh-qemu/VERIFY.md` [O]:
- `FUN_637A35BC` tests two bytes. `0x6404D243` bits 0-3 log on **every** DrvSgc0Start call; the kit's
  `0x6404D242` logs only when the drive mode differs from the last one (`0x646EE8C4`). DrvSgc0Start ran only 3-4
  times per QEMU run against hundreds of refreshes, so neither byte logs the refresh moment.
- Bit `0x02` of `0x6433CD5E` (`0x63935760`) is a second bypass: it skips the whole refresh and clears the request
  byte, so it would hide a stall too. A second refresh trigger, `[0x6433AA40+0xF] & 0x81` (`0x63935782`), does not go
  through `0x63935AAC`; its writers were not traced.
- The forced exception comes on the 12th request, after 11 refreshes (`cmp r3,#0xa; bls` before the increment).

### 2.7 Tests 26 and 27 (3840x2560)

Test 26 = test 22 + 13 blocks; test 27 = test 24 + the same 13 blocks. The site list is complete (VERIFY_A1 26/27).

| Binary | Address | Len | Original | New | Mask | Local 4.04 | Meaning | Conf. |
| :--- | :--- | ---: | :--- | :--- | :--- | :--- | :--- | :--- |
| av-cam | `fe_rec_0a` `0x63E0D798`, `fe_rec_19` `0x63E12B98` | 1344 each; 61 u16 changed | 2376 (x5), 2381..2402: +456; 389..411: +76; step `+0x20E` 5818 (t26) / 6888 (t27) | 2832 etc.; step 4885 / 5783 | exact | MATCH | kit "post-scaler, 2832 lines per strip" [3P naming] | high bytes / [3P] roles |
| av-cam | `enc_ch_rows_a/b`, `enc_avc_rows_a/b` (same rows as 2.5) | 4 x 12 B | height half `70 08` | `00 0a` (2560) | exact | MATCH | encoder table heights | high |
| av-cam | `0x639F456C` | 1 | `07` | `20` | exact | MATCH | `mov.w r3,#0xa00` | high |
| av-cam | `0x6392A91C` | 1 | `07` | `20` | exact | MATCH | `mov.w r2,#0xa00`; the same descriptor call also names DMM units `0x2D7/0x2D9` | high |
| libmpr | `0x85D7DA` | 1 | `07` | `20` | exact | MATCH | GetPictureSize height | high |
| libmpr | `0x3D718C` | 1 | `07` | `20` | exact | MATCH | track-size getter height | high |
| libmpr | `0x7BB5AA` | 2 | `70 08` | `00 0a` | exact | MATCH | allow-list height | high |
| dmm.ko | `.bss+0x13C480` (`dmm_u3ef`) | 40 (4 B) | 2 x `{0,7,0x3ef,0x008DD800,0x10f}` | size `0x00A9E000` | exact | MATCH [E] (parser output == kit stock; source DmmConfig.bin `0x666C`) | extent `0x3EF` (unit `0x2D7`) | high |
| dmm.ko | `.bss+0x13C908` (`dmm_u3f1`) | 120 (14 B) | 6 x `{0,7,0x3f1,0x007E9000,0x10f}` | records 0-4 size `0x00960000`; record 5 id -> `0xFFFFFFFF` | exact | MATCH [E] (source `0x70E4`) | extent `0x3F1` (unit `0x2D9`): 6 x 3840x2160 B -> 5 x 3840x2560 B | high |

Counts against the kit's text (re-counted by the critic, 2.10):

- Post-scaler: 61 u16 per record, of which 51 get +456 (2376 -> 2832, the kit's "2832 lines per strip"), 9 get +76,
  and 1 is the step word. The kit's "40 size halves per record move, none left behind" is a claim about its own
  camera-core emulator [3P] and was not reproduced by us.
- Output size: 4 row tables x 6 rows x 2 B (heights `70 08` -> `00 0a`) = 48, plus `0x639F456C` and `0x6392A91C`
  = **50 av-cam bytes**. libmpr: 1 + 1 + 2 = **4 bytes**. dmm.ko: 4 (`dmm_u3ef`) + 14 (`dmm_u3f1`) = **18 bytes**.
- Memory: `0x960000` = 3840 x 2560 = 9,830,400 B, i.e. the kit's "9.83 MB" (decimal) = 9.375 MiB. 5 x = 46.875 MiB
  <= 48 MiB (`0x3000000`); 6 x = 56.25 MiB does not fit. Unit `0x2D7` (leaf `0x3EF`) grows from `0x8DD800` to
  `0xA9E000` (11,132,928 B) in both records.

Corrections applied (VERIFY_A1 26/27):

- **C1:** test 27 writes 113 bytes per FE record relative to test 24, the same as test 26. Its net count of
  bytes differing from stock rises by 110 per record.
- **C2:** the step word is exactly `floor(base x 2388 / 2844)`, not `x 2376 / 2832`.
- **C3:** `enc_ch_rows_b` is distinguished by its `+0x00` word (5 vs 4), not by `+0x10`.
- **C4:** per-camera totals are as in 2.1.
- "No static reader of `enc_avc_rows_a/b` or `enc_ch_rows_b`" (VERIFY_A1 26/27) is **superseded**:
  - A2/VERIFY_A2 found the AVC row matcher `0x639F1E78`, which walks rows from `0x63E34054`;
  - the create_ch matcher loop `0x639F4690` walks `0xA8` records from `0x63E389D8`, which include records 37-42;
  - QEMU run 8 observed reads of AVC rows 0-5/37-42 and create_ch records 0-5/37-42 [E].
- **H.264 level risk (r2-mpr-gates VERIFY):** 3840x2560 = 38,400 macroblocks, above MaxFS 36,864 for levels 5.1/5.2.
  The declared level would be non-conformant.
- **Height doubling:** when `[r6+0x1c] != 0`, the create_ch builder doubles the table height (`0x639F4548`). With
  the patch this gives 5120, an unexplored mode.

### 2.8 v16 -> v17 differences [O]

- `N_STEPS` 21 -> 27; blocks 36 -> 48. The 12 new blocks are `enc_ch_rows_a/b`, `enc_avc_rows_a/b`, `enc_ch_size`,
  `fmt_4k_size`, `mpr_picsize`, `mpr_tracksize`, `mpr_sampledes`, `mpr_allowlist`, `dmm_u3ef`, `dmm_u3f1`. All 36
  shared blocks have identical stock arrays, and v16 tests 1..21 are byte-identical in v17.
- v17 test 24 = v16 test 21 byte for byte, and touches none of the new blocks.
- v17 test 22 = v16 test 20 except 17 words in `fe_rec_0a`/`fe_rec_19` (for example rec `0x0a` `+0x124` 1512->1256,
  `+0x264` 3012->2512, `+0x3C6` 0->4; rec `0x19` `+0x3D6` and `+0x454/+0x45C/+0x464/+0x4D6` back at stock).
  - The kit attributes this to its private findings BX-F004/BX-F013 [3P].
  - Which word belongs to which finding is unresolved (the findings are not public).
  - [O] (critic, 2.10) The 17 words fall into two classes. (a) 12 words that test 20 left stock although the crop
    record differs: rec `0x0a` `+0x124/+0x1BA/+0x252/+0x256/+0x264/+0x3C6` and rec `0x19`
    `+0x19E/+0x1A6/+0x1AE/+0x252/+0x256/+0x264`; test 22 now takes them from records 20/2 (for example 1512 -> 1256,
    3012 -> 2512, 2 -> 0). (b) 5 words of rec `0x19` that test 20 took from record 2 and test 22 returns to stock:
    `+0x3D6` (679 -> 0) and `+0x454/+0x45C/+0x464/+0x4D6` (4 -> 6). After v17, all 132/158 changed words equal
    records 20/2. That the two classes are BX-F004 and BX-F013 is a guess [A].
  - v16 test 20 is kept in v17 as a withdrawn, still-checkable test.
- **Behavioural change:** the v17 helper runs `mpr_find()`, `kdm_find()` and `read_blocks()` at **every** level,
  including 22 and 24, whenever the LIRO header matches.
  - It therefore reads `/sys/module/dmm/sections/.bss`, reads PA `0x105800` (L1 entry for `0x60000000`) and walks
    L2 entries and dmm `.bss` pages through `/dev/mem`, even when the test writes nothing there.
  - v16 has none of this. But v16 was not compliant with our rules either: it already did `pread`/`pwrite` on
    av-cam DRAM through `/dev/mem` (VERIFY_A1 correction).

### 2.9 Relation to E0741 / E0752 / E0757 (a6400 OpenGateA1 hooks off the real path)

The a6400 analogue is used for analogy only. No a6400 address is carried to the 7M3.

- **a6400 lesson:**
  - OpenGateA1 hooked libmpr `tkhd` (`+0x8612AC`) and `stsd` (`+0x8615F4`) name writers. These had no `bl` caller
    and no pointer (E0795/C424), and never ran during a real recording (E0757: no `HOOK` line).
  - The output stayed 16:9 because the id-0 output descriptors stayed 3840x2160 (E0752/E0753).
  - E0752 also showed that a missed hard-coded 3840 in `.text` gives dual-pipe artefacts or black frames.
- **7M3 v17, static reachability [O]:**
  - Unlike the a6400 hooks, every kit libmpr site has a direct `bl` caller on the record setup path
    (`PreProc/EncOpen/EncStart`, `RecMovieMulti::SetMovieInfo`, `mp4FileLib_If -> SetRecAttribute`,
    `AddVideoSampleDes`).
  - The av-cam reglist, FE records 10/26, timing rows, encoder row tables and create_ch builder are read on the 4K
    path in emulation [E].
  - The E0757 failure mode (dead code) therefore does not apply.
- **The E0752 failure mode (a missed size source) does apply [I]:**
  - Tests 22/24 change no output-side size. The squeeze depends on the camera core scaling the whole FE output into
    3840x2160 from the FE record's own scaler words. If a later stage takes its size elsewhere, a 16:9 crop could
    result instead of a squeeze.
  - The a6400 Patch B v1 wrap-around came from an unpatched CamPig `v_step` (OPEN_GATE_RESEARCH_HANDOFF). On the
    7M3 that resizer is not mapped, and test 24 changes only the FE record step (5818 -> 6888).
  - For 23/25/26/27, the YC pin geometry (3.1), the libmpr gates (2.5) and the unpatched constants are the
    concrete E0752-type gaps.

### 2.10 Independent critic re-audit of all six tests [O]

`artifacts/opengate-v17/scratch/critic/audit.py` (and `audit2.py`..`audit4.py`) parses `m3og_design.h` as text (no
kit code imported or run), decodes all 48 blocks and the `PATCHES[8058]` triplets, and compares every block of every
test 22-27 with av-cam.bin (`e1b0f84e...`, file = VA - `0x635C6000`) and libmpr.so (`16b0260a...`, file = VA):

| Test | av-cam bytes (one TV system) | PAL-only extra | libmpr | dmm.ko | Static stock mismatches | Not checkable |
| ---: | ---: | ---: | ---: | ---: | :--- | :--- |
| 22 | 629 | 0 | 0 | 0 | none | - |
| 23 | 729 | 0 | 9 | 0 | none | - |
| 24 | 404 | 15 | 0 | 0 | none | 4 runtime blocks (`00` in file) |
| 25 | 504 | 15 | 9 | 0 | none | 4 runtime blocks |
| 26 | 905 | 0 | 4 | 18 | none | 2 dmm `.bss` blocks |
| 27 | 674 | 15 | 4 | 18 | none | 4 runtime + 2 dmm |

In every block, the number of triplets equals the number of bytes that differ from stock (no no-op writes). The same
script reproduces the derived numbers quoted in 2.3, 2.7 and 2.8 (65/61 words, +624/+312/+156, ports 3437 -> 4061,
dmm records, the 17 v16->v17 words). Spot reads of the key av-cam, libmpr, libBizFw and libObj sites (reglist,
encoder rows, immediates, `0x7BBF12 cmp.w r2,#0xf00`, `0x639357B0 str r7,[r7]`, hook prologues, literal `0x0059000E`)
and the `0x639F12BC` stores (`+0x14/+0x18/+0x1C` from ctx `+0x7A0/+0x7A2/+0x798`) also match the text.

---

## 3. The three kit unknowns, and the dmm.ko route question

### 3.1 Unknown 1: where the encoder start argument (input width, height, pitch) is written

Kit text (README.md line 28; predictions.json Q50): the writer of the encoder start argument "was not found" [3P].

Answer (A2, confirmed and independently re-emulated by VERIFY_A2):

1. [O]+[E] `create_imola_enc_start_param` `0x639F12BC` (`enc/imola_enc_param.cpp`; called from
   `action_start_command` `0x639F599C` at `0x639F5D92`) takes:
   - `+0x09` InputCropEnable (from ctx `+0x79C` != 0);
   - `+0x0C/+0x10` crop offsets from ctx `+0x79C/+0x79E`;
   - `+0x14` **InputHSize** from ctx `+0x7A0`;
   - `+0x18` **InputVSize** from ctx `+0x7A2`;
   - `+0x1C` **InputBufferWidth** (pitch) from ctx `+0x798`.

   Field names come from the firmware's own `[ENCHANDLER]` dump at `0x639E0DAC..0x639E0EAC` (strings at `0x63F518A0`,
   `0x63F518CF`, `0x63F518FE`). That dump reads an OPA-pool copy of `param+8`, so relative to the hardware block
   the sizes are at `+0x0C/+0x10` (VERIFY_A2 nuance).
2. [O]+[E] ctx `+0x76C..+0x7DF` is a `0x74`-byte copy of the `VIDEO_ENC_START` message (`0x63D5C088`: memcpy
   `0x63AD2A58`). From the message's `input_image_info` at `+0x2C`:
   - InputBufferWidth = `canvas_size_x`;
   - crop = `valid_offset_x/y`;
   - InputH/VSize = `valid_size_x/y`.

   `canvas_size_y`, `target_offset` and `target_size` do not reach the block.
3. [O]+[E] `sfmc_enc_codec_video` `0x636898D0` fills `input_image_info` one-to-one from a YC descriptor. For START,
   that descriptor comes from `get_yc_info` (`0x63C48E60` -> `0x63C48FAA`): a `0xD0`-byte copy of the YC input pin's
   cached info, used when flags `+0x70` and `+0xB0` are set. Chain:
   `sfmc_enc_timing` -> `0x636AF830` (callers `0x636B1908` and `0x636B1C50`) -> `0x63C47074` -> `0x6368BDA8` ->
   `0x636898D0` -> TSKVIDENC -> `0x63D5C088` -> `0x639F12BC`.
4. [E] Unicorn (both runs): descriptor canvas 3456, valid 3333x2222, offset (7,9) -> CropEnable 1, offsets 7/9,
   H/V/BW = 3333/2222/3456. A stock-like 3840x2160 descriptor gives 3840/2160/3840. Synthetic inputs only.
5. **Kit coverage:** no kit byte lies on the copier chain [O]. **Corrected by VERIFY_A2:** the *producer* of the YC
   pin cache was not traced, so "the kit patches none of the producers" is unverified.
   - A live candidate is the boot-time `fmt_4k_size` record, which carries two width/height pairs (`0x63D40200`
     stores them at `+0/+2` and `+0xA/+0xC`).
   - Expected test 25 encoder input = 3840/2160/3840 (H/V/pitch) against a 3456x2304 coded picture. This is
     conditional [I]: it holds if the YC geometry follows the camera core (kit test 24 = "squeezed into 3840x2160"),
     and fails if it follows the patched format record or one of about 20 unlisted `#0x870` sites.
6. Row selection keys on OPEN `picture_width/height` (`+0x08/+0x0A`, from sfmc codec parameter `+0x38/+0x3A`; the
   height is halved when `0x63C47420` returns non-zero). The AVC matcher (`0x639F1EC0/0x639F1ECC`) and the create_ch
   matcher (`0x639F46B0/0x639F46B8`) only find the patched rows if OPEN already carries the new size. QEMU confirmed
   that after a post-boot write they do not (4.2).
7. Side note withdrawn: the A2 claim that the a6400 QEMU IMOLA model reads crop offsets as sizes was refuted by
   VERIFY_A2. Relative to the OPA copy, the offsets match.

### 3.2 Unknown 2: five vs six recording frame buffers (dmm.ko / pool)

Kit text: it does not know "whether the 4K movie mode keeps all six recording frames at once" [3P].

Findings (A2b, VERIFY_A2b, A1c, VERIFY_A1c; all [O] for code and table bytes, [E] for parser runs):

- DmmConfig.bin, parsed by the original 4.04 `dmm_ext_tbl_Init`/`dmm_unit_tbl_Init` in Unicorn (returns 0,
  cursors 66,260 and 76,524), gives 1 root extent, 363 headers and 588 units.
- Parent leaf extent `0x33` = `0x3000000` (48 MiB). Group `0x3E` allows up to 10 instances (rule byte 5 x 2 entries).
- Recording-related groups (AllocRule 0 only, count 1):

| Group | Leaf | Unit | Children | Size each | Sum |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `0x74` | `0x3F1` | `0x2D9` | 6 | `0x7E9000` (= 3840 x 2160 x 1 B) | 47.46 MiB |
| `0x73` | `0x3F9` | `0x2DE` | 6 | `0x3F4800` (= 3840 x 1080 x 1 B) | 23.73 MiB |
| `0x61` | `0x3EF` | `0x2D7` | 2 (+ `0x51F` 8 MiB, `0x51E` 10 MiB, `0x513` 6 MiB) | `0x8DD800` | 41.73 MiB |

- [E] With the kit's 18 bytes in the emulated `.bss`:
  - `GetExtentMaxAlloc(0x3F1)` = **5** (stock 6), `GetExtentSize(0x3F1)` = `0x960000`;
  - `0x3EF` stays at max 2, size `0xA9E000`.
  - 5 x `0x960000` = 46.875 MiB fits in 48 MiB; 6 would be 56.25 MiB and does not.
  - Group `0x61` patched = `0x2D3C000` (45.23 MiB).
- [O] The real allocator `dmm_ext_ctrl_AllocExtent` `0xB358` -> `0xA484` carves a parent block from the **live**
  child records at allocation time: size check at `0xA8C4`, stop at id `-1`, remainder to a free node. In QEMU
  stills, no `0x33/0x3F1/0x3F9/0x3EF` extent is carved [O]. So the patch can only take effect before the first
  movie-mode allocation after boot, which matches the kit's "battery out, stills, run before movie mode" rule [I].
  `dmm_unit_ctrl_GetUnitMaxAlloc` `0x939C` reads the max live.
- **Answer:** statically, the configuration reserves **six** luma-sized (and six `0x3F9`) 3840x2160 buffers for the
  4K pool. Whether 4K 24p/25p holds all six at once at run time is **unresolved**. Movie mode with DMM tracing was
  not reached in the dmm QEMU run.
  - av-cam has DMM client wrappers (`AsyncGetUnitMaxMemNumber` family at av-cam file `0x960755`; correction:
    `0x94A885` is still-capture raw memory).
  - A2's reading of a "count operand" in the `0x636C71CC` request builder is unverified (VERIFY_A2b).
- **Downgraded (VERIFY_A2b):** "unit `0x2DE` is the 4:2:0 chroma plane of the same frames" is only one possible
  reading, because the sizes factor in several ways and the record types differ (7 vs `0x0B`). The derived risk is
  kept as conditional: *if* `0x2DE` is chroma, a 2560-line frame needs `0x4B0000` per chroma buffer, and the kit
  does not resize `0x3F9`, so each frame would overrun by 768,000 B.
- **Withdrawn consequence:** A2 cited E0796 to predict a fail/loop on DMM exhaustion. VERIFY_A2b showed that E0796's
  `ERR_DMM_RET_CODE` loop appears only after an emulator kernel fault. What av-cam does on a real out-of-pool
  failure is open.

### 3.3 Unknown 3: kernel page-table base (`0x104000`) and module placement

Kit text: the page-table address `0x104000` "is inferred from the kernel's layout" [3P].

Findings (A2b, confirmed by VERIFY_A2b and A1c/VERIFY_A1c):

- [O] Kernel head at VA `0x60108054`: `mov r4,#0x104000; add r4,r4,r8`, with a 16 KiB table clear
  (`add r6,r0,#0x4000`), i.e. non-LPAE two-level tables. `reserve_node_zero` `0x6049C5F4` reserves `0x60104000` /
  `0x4000`. `__cpu_up+0xF0` and init data `0x604E70D0` hold the same literal.
- [O] Compiled-in two-range `__virt_to_phys`: VA `0x60000000..0x9FFFFFFF` -> PA `0..`, VA >= `0xA0000000` -> PA
  `0x80000000..`. So `swapper_pg_dir` VA `0x60104000` -> **PA `0x104000`**. kemco.txt has `mem=1G@0` (among other
  `mem=` entries).
- [O] `module_alloc` `0x60111E10`: MODULES `0x5F000000..0x60000000` (= kit `MOD_LO/MOD_HI`).
- [O] No `kmem_fops`/`read_kmem`, so no `/dev/kmem`. No `devmem_is_allowed` (no `STRICT_DEVMEM`).
- [E] QEMU (same kernel; read host-side through HMP `xp`, never guest `/dev/mem`):
  - L1 at PA `0x105800` holds supersection entries `0x0005140E`, which pass the kit's check
    `(e & 0xFFF00003) == 2`;
  - the guest reports dmm `.bss = 0x5F0D57A0`;
  - the host-side walk of `.bss+0x13C480` -> PA `0x08B38C20` and `.bss+0x13C908` -> PA `0x08B390A8` lands on
    exactly the kit's stock records, followed by the terminator.
- **Verdict:**
  - The kit's `0x104000` is correct for this kernel.
  - Its `.bss` offsets are correct for 4.04 dmm.ko + the packaged DmmConfig.bin.
  - The module base varies with load order, and the kit reads it from sysfs at run time.
  - On a body, PA `0x108000` as the load address is [I] (forced by the compiled-in constants), not camera-read.
- The kit's single-word sanity check is weak (any section with PA[31:20] = 0 passes). The per-record stock
  comparison would still catch a wrong table [I].

### 3.4 Is there a safe loader-side route to dmm.ko `.bss`? No.

Our RAM loader (PR #1291: `tools/native_camera/mlv2/ram_kit_ilce7m3.c`, `mlv2_guard.c`) runs as uid 0 and patches
**user** memory of im.elf. It has no kernel-memory primitive. Candidates checked (A2b, confirmed by VERIFY_A2b):

| Route | Finding | Usable? |
| :--- | :--- | :--- |
| `/proc/udm` write | `proc_write` `0x1630` parses digits and calls only `dmm_log_lkm_SetErrDetectLimit` | no |
| `DmmConfigExtra` (param perm 0664) + command 23 `LoadExtraMap` | `dmm_ext_tbl_InitExtra` **appends** groups. Group ids must be `0x3B6..0x3E7` (child ids only `< 0x800`). `GetExtentSize` returns the first (base-table) match, and nothing can shorten group `0x74/0x73` | no (cannot resize the pool) |
| Replace `/setting/DmmConfig.bin` | loaded at boot by init (`DmmConfig=/setting/DmmConfig.bin`, param 0444); persistent on vfat, no automatic rollback, a bad table can stop av-cam at boot | no (persistent, not RAM-only) |
| `SetAllocRule` (command 20) | selects existing rules only | no |
| ptrace / user allocator parameters | unit sizes live only in dmm.ko `.bss` | no |
| `/dev/kmem` | absent [I] | no |
| `dmm_senser_cmd_*` procfs | Senser interface | forbidden by project rules |

**Conclusion:** without kernel-memory writes (`/dev/mem` DRAM: forbidden by E0647, page-table walk: E0314 class)
or a kernel module (forbidden), tests 26/27 cannot be reproduced in our project. Tests 22-25 do not depend on this
question.

One unverified non-kernel lead is recorded in `round2/ROUND2_PLAN.md` 4.4 (its "Mode C"): the boot descriptor
filled by `fmt_4k_size` carries DMM unit types `0x2D7`/`0x2D9` (2.7, `0x6392A91C` row). If av-cam allocates the 4K
frames by these unit types, repointing them in av-cam RAM to an existing larger unit might avoid a kernel write. It is
[I] only: the descriptor field offsets, the consumer of those fields and a collision-free candidate unit are all
unchecked, and it would still be an av-cam DRAM write (E0647).

---

## 4. QEMU and Unicorn validation

### 4.1 What ran

| Run set | Where | What | Receipts |
| :--- | :--- | :--- | :--- |
| A2c `og17-qemu-1..8` | QEMU `sony-a7m3`, data `data-e0791`, `MOVIE_CODEC_HLE=1`, `LIVEVIEW_SOURCE=bars`, `-icount shift=0,sleep=on`, `TIMEOUT=600`; runs 6-8 `SD_UHS_U3=1` | 1: control cold boot; 2: test 24 static bytes (399) written pre-boot at `-S`; 3: stock snapshot `shoot`; 4/5: menus only (card refused); **6: test 24 live (404 B + flags), 4K 24p REC; 7: flags-only control, 4K REC; 8: test 25 av-cam live (504 B + flags), 4K REC** | `artifacts/opengate-v17/qemu/run1..run8/`, `summ_678.txt`, `cmds_report.json` |
| A2c libmpr harness | Unicorn, libmpr at VA 0 | the 9 test-25 bytes on GetPictureSize, track getter, AddVideoSampleDes, SetRecAttribute | `qemu/mpr_harness_out.json` |
| r2-mpr-gates | Unicorn | `SetRecAttribute -> CNMR -> AVSD` chain, 2 brands x 5 images x 3 sizes x 4 modes x 3 rates = 360 runs | `round2/r2-mpr-gates/t_chain.out`, `t_simple.out` |
| r2-boot-descriptors | QEMU `og17r2-bootdesc-1..3`, verifier `og17r2-bdv-1` | boot-time writers of T14, the derived byte and the 4K format descriptor; post-boot write of test-27 runtime sites, then 4K 24p REC | `round2/r2-boot-descriptors*/` |
| r2-sele-refresh-qemu | QEMU runs 3-5 | S-Ele refresh counter probes | `round2/r2-sele-refresh-qemu/evidence/` |
| A2b `og17-dmm-1` | QEMU stills only | module addresses, `/proc/udm/*`, host-side page walk | `scratch/a2b/` |
| A2 / VERIFY_A2 | Unicorn | encoder-start copier chain | `scratch/a2/emu_chain.out`, `scratch/v-a2/emu.py` |
| A1c / A2b / verifiers | Unicorn | original dmm.ko parser, `GetExtentSize`, `GetExtentMaxAlloc` | `scratch/a1c/dmm_tables_404.json`, `scratch/a2b/maxalloc_7m3.json`, `scratch/v-a2b/maxalloc_rerun.json` |
| Build tests | Unicorn | desqueeze trampolines and Open Gate libmpr writer on real library bytes | `tests/test_*opengate*`, `tests/test_liveview_desqueeze_7m3_mod.py` |

Every gdbstub write was compare-and-write: written only if the current bytes equalled stock, then read back. In
runs 6 and 8 there were 0 mismatches and 0 failures. Other sessions' QEMU processes were not touched.

### 4.2 Results [E]

1. **Test 24 boot chain.** With the 399 static bytes written pre-boot, the machine booted, ran the wizard and
   reached stills live view. Its console message set equals the control's except for 4 known nondeterministic
   lines.
2. **Test 24 live (run 6 vs control run 7):**
   - the 4K path read the patched values: FE record `0x0a` header 0xFD2/0xFB0/0xFA0 (stock 0xD62/0xD40/0xD30), reglist
     `0x646F04E2` = `0x1B` read by `0x637B2824`, runtime timing 0x2C3/0x7EE read by `0x63AD2AA4`;
   - no fault, no exception monitor;
   - identical normalised console message sets;
   - pairwise identical screenshots through 4K live view, REC and the first after-STOP shots.
3. **Runtime timing bytes are av-cam's own derivation:**
   - at boot `0x63CED8BA/0x63CED8BE` copy the ROM pair to `0x64200D88/8C`;
   - `0x63CED812` stores `round(24 x row[+0xC]/row[+0x0])` (row 28 = `[525, 2860, 0, 836, 1718]`) to `0x64201B6C`;
   - with the ROM pair patched pre-boot, the firmware itself writes 707/2030 and `0x20`.

   The kit's runtime targets are therefore consistent with its ROM targets.
4. **Test 25 live (run 8): new failure mode.**
   - All 504 av-cam bytes were written and read back.
   - The AVC start-parameter search (3 passes at `0x639F1EC0`, `0x639F1FE6`, `0x639F2038`) and the create_ch search
     (`0x639F46B0`, width-only `0x639F4794`, height-only `0x639F47FC`) missed every row.
   - The create_ch builder `0x639F44EC` was never called (it was called once in runs 6/7).
   - The request still carries 3840x2160 [I], because StaticSetInfo had already run at boot.
   - REC and STOP showed no fault. After STOP the remaining-shots count was missing from the stills screen (cause
     open).
5. **Boot descriptor (r2):**
   - StaticSetInfo writes the 4K format descriptor at `0x6433A378..0x6433A385` once at boot (`0x63D4022E/0x63D4023A`).
     `ImageParam_Sync` passes it to `0x63D41680`.
   - In `og17r2-bdv-1`, a post-boot write of `0x6433A37A/0x6433A384` = `0xA00` plus the test-27 timing sites was
     consumed after entering 4K: `0x63D416D8` read `0x0A000F00`; T14 row 28 read 74 times as 0x2C3/0x7EE.
   - The builders did not run again.
   - So the request side can only be changed by a RAM write to this descriptor, which is itself an av-cam RAM
     write, not by the kit's code immediates.
6. **S-Ele refresh.**
   - Counter `0x643548DC` was written 93 (control) / 91 (t24) / 106 (t25) times from 4K live view on.
   - Bit `0x40` skipped the forced exception every time (0 hits on `0x639357A2/0x639357B0`).
   - The rate does not depend on the patch. It is the known emulator front-end/CamCore model gap (E0817/E9317
     analogues), which earlier stock 4K runs hit as a fault at `0x639357B0`.
   - Correction (VERIFY_A1): this is not "the firmware killing itself on purpose" in the sense of a non-emulator
     cause. The trigger is most likely an unmodelled peripheral, and bit `0x40` hides it.
7. **libmpr test-25 bytes in isolation:**
   - GetPictureSize case 3 and the track getter case 3 return 3456x2304;
   - AddVideoSampleDes and the SetRecAttribute allow-list accept 3456x2304 and **reject 3840x2160**;
   - AddVideoSampleDes also rejects 3840x2560.

   Chain (r2): kit-25 alone fails at CNMR `0x7BBF12`; FULL25 passes for 3456x2304 and fails stock 4K.

### 4.3 What this does not prove

- **No picture, no squeeze, no geometry.** The live-view source is synthetic bars. The DFE/FE/sensor models do not
  size anything from window heights, link widths or strides. A 4050-line FE output was read as table values, not
  executed as DMA geometry.
- **No file.** No 4K run (control included) wrote a new clip. Card clones were byte-identical to the base afterwards.
  libmpr was never exercised in QEMU (it was patched only in Unicorn).
- **No hardware overflow answer.** Whether the real front end writes 4050-line frames into buffers sized for
  3426/3440-line input is open.
- **No real S-Ele answer.** Real hardware may never refresh in stock 4K. With bit `0x40`, a real refresh failure
  caused by the patch would be hidden.
- **No proof that the test-24 timing pair reaches the sensor timing generator.** (Round 3, 6.3: the pair does reach
  SGC0 block `+0x98/+0x9C` in QEMU, `+0x12` = 1714 is a formula of the H period, and the SGC0 register is programmed
  only from `+0x38/+0x3C` x `+0x18`; the transfer list is where the new period lands.) In the r2-sele-refresh-qemu runs
  (stock run 3 vs test-24 run 4), the REC-mode SGC0 parameter block `0x64326DC4` stayed byte-identical to stock
  except `+0x24`, which received the derived byte (`0x1820`): `+0x12` stayed 1714 and `+0x38/+0x3C` stayed 525/2860.
  707/2030 is read from T14 by the memcpy at `0x63AD2AA4` (its caller and consumer are not identified), but it never
  showed in SGC0 [O r2-sele VERIFY 3.2]. Only 3 of the 5 r2-sele runs (3, 4, 5) are valid, and there is no
  "stock + bit 0x40" control.
- **Line period qualifier.** 707 is 15.4 % shorter than the stock 4K 24p period 836, and 11.6 % shorter than the
  fastest "split" stock record (record 26, period 800). Over all 94 timing records shorter periods exist (637 ... 256)
  in other modes, so "shorter than any stock mode" (kit) holds only for the split records [O r2-sele VERIFY 3.4/3.5].
- **No coherency answer.** gdbstub writes go straight to guest RAM. They do not model a user-space `/dev/mem`
  alias, CPU caches, or I-cache staleness after code-byte patches.
- Not run: a pre-boot boot with test-25 static bytes (receipt image `qemu/av-cam.t25-static-ntsc.bin`); PAL row 27.
- n = 1 per mode.

---

## 5. LiveView desqueeze

### 5.1 What was located [O]

- **Message:** im.elf sends one 0x28-byte `VDF_PRM_INPUT_SET_YUV_LAYOUT` (cat `0x2001`, msg `0x305`, len `0x28`,
  ver 1) to endpoint `0x59000E`. Fields:
  - `+0x08` sel (1 = panel/LCD, 2 = EVF, 4 = Line/HDMI);
  - `+0x09` layout (1 = AUTO, 0 = MAN);
  - `+0x0C..+0x12` InYuvArea;
  - `+0x14..+0x1A` OutYuvArea (x, y, w, h in a 640x480 logical frame);
  - `+0x1C` aspect byte;
  - `+0x1D` type.
- **Senders:**
  - libBizFw `OBJAVBBCBASECLASS::VdfCh::setYUVLayout` at `0x39464` (prologue `b0b5 92b0 04af 0546 0c46`;
    `sndRcvAsyncDataflowMsg` at `0x39506`); callers in libObj `0x23E0B8`, `0x23E160`, `0x252E2C`, `0x252E64`;
  - libObj `OBJRENDERER::ExecCommandSetYuvLayout` send at `0x254104` (`blx OsalSndMsg`; literal `0x0059000E` at
    `0x254298`). In this path the header words come from `ConvertCid`/`ConvertCmdMid(.., 0x1B)` (equality with
    `0x2001/0x305` is [I]).
  - No other nflasha15 ELF builds message `0x305`.
- **Tables:**
  - area table Backup `0x010708BA` (`0x16C` B; 30 types x {flag, x, y, w, h}), live copy libObj `.bss 0x12F0ACC`;
  - selection table `0x01070CD7` (`0x478` B; 30 rows x {panel 12 | EVF 12 | Line 12} cells), live `.bss 0x12F0650`,
    with a byte-identical default twin `0x01070CD6`.
  - Panel/EVF col 1, 5 and 11 are type 1 (AUTO) in every row except row 8. Line col 1 is type 6 (80,60,480,360) in
    rows 1-4/13/14 (correction to A3's "col 1 AUTO everywhere").
  - Panel col 0 (3:2) is MAN type 2 (0,0,640,428) only in rows 1-4/13/14 and AUTO in rows 0/5/6. EVF col 0 is AUTO
    in every row.
- **av-cam side:**
  - `YuvLayoutManProcess` `0x63730014` -> `0x6372F528`;
  - `YuvLayoutAutoProcess` `0x6373028C` -> `0x6372F3F4`, which ignores message In/Out/aspect;
  - dispatch on msg+9 at `0x63730762/0x6373077E`;
  - MAN converts the logical Out box to device units per axis (`r*W/640`, `r*H/480`, helpers `0x63CAC7E4/0x63CAC7F4`).
    Whether VPH stretches the image to fill a non-stock box is [I].
- **Not located / unresolved:**
  - the live (contMode row, column) in Movie mode, and the AUTO box for 16:9 (`0,60,640,360` stays [A]);
  - the In-frame semantics (pin-normalised vs letterboxed 4:3: `0x2A3278` stores In = (0,60,640,360) with
    Out = (0,0,640,480));
  - the meaning of the aspect byte `+0x1C`.
- **Hazards found:**
  - viewUnified2 `0x294D00`/`0x2D1444` edit the selection table and persist it with
    `BackupManager::Bkup_Write(0x01070CD7)` + ParamList `0x12006043`. A Backup_read-filter design (Option C) could
    therefore leak mod data into a persistent Backup write. It was rejected.
  - The av-cam MAN path has per-output state gates (`0x636B7BA4` panel, `0x636B7BD0` EVF). A MAN message that
    reaches an inactive output clears its auto flag but leaves a stale stored box, which av-cam re-applies on a
    device switch (`0x6372FC8C`).

### 5.2 Design

Round 3 note: the box for `1.185x` changed to the centred (0,27,640,426), and the gaps of 5.4 items 2 and 3 were
closed in the rebuilt mod (6.5, 7.1). The text below is the round-1/2 design.

- **Direction (VERIFY_A3 correction).** Kit tests 22/24 squeeze a 3:2 picture into 3840x2160, so subjects look about
  1.185x too wide. The display must stretch the picture **vertically** (a taller Out box), not shrink it. A3's first
  "1.185x -> 0,88,640,304" was the anamorphic-lens direction and was withdrawn.
- **Boxes in the built mod:**
  - `1.185x OG 3:2` = (0,0,640,428), Sony's own top-anchored panel 3:2 box (type 2). The centred alternative would be
    (0,27,640,426);
  - `1.33x` = (0,105,640,270) and `1.5x` = (0,120,640,240) for anamorphic lenses on 16:9. These are not stock boxes,
    and their centring is [A].
- **Mechanism (Option A):**
  - two 14-byte SMOD v2 hooks in im.elf: libBizFw `+0x39464` (reference `0x055CF464`) and libObj `+0x2540FA`
    (reference `0x065140FA`);
  - when ON, a **copy** of a panel/EVF message is sent with layout = MAN and the option's Out box;
  - HDMI (and unselected) bits go first, in an unmodified copy;
  - the caller's struct is never modified. No av-cam write, no Backup write, no `/dev/mem`.
- **Encoder unaffected [I]:** VDF is the display path. The encoder start block does not read this message (3.1).

### 5.3 Guides

**Not implemented.**
- Stock Grid Line (`VdfSrvcCmdSetGridLine`) only takes split counts.
- The Marker Display `PAS_GridMarker::LINE_TYPE` enum (viewUnified2 `cast` `0x575F8D`) was not decoded.
- Direct OSD drawing would need `/dev/mem`, and the E0867 banner precedent shows nothing visible in movie mode.

Corrected guide boxes, for when a drawing path exists:
- 16:9 (0,60,640,360);
- 2.39 (0,106,640,268);
- 1.85 **(0,67,640,346)** (r2 correction from y = 54);
- 3:2 inside 16:9 (50,60,540,360).

### 5.4 Known gaps in the built mod relative to the round-2 review [I]

Round 3 status: items 1, 2 and 3 are addressed in the rebuilt mod (16:9-column gate, aspect byte 0, panel + EVF
always rewritten together so av-cam's own re-apply uses our box); items 4 and 5 remain (6.5).

The r2-desqueeze-auto verifier recommended these points. The current source (`mods/liveview_desqueeze_7m3/
liveview_desqueeze.c`) does not implement them yet. They are design risks, untested:

1. **No movie-mode gate.** The mod rewrites every panel/EVF message while ON, stills included.
2. **The aspect byte `+0x1C` is copied from the source message, not set explicitly.** Converting AUTO to MAN makes
   this byte take effect.
3. **No re-send on an LCD/EVF switch.** The per-output gates can leave a stale box on the inactive output.
4. **No forced relayout.** A new option applies at the next stock layout message.
5. **Magnifier/touch AF.** The UI keeps its own copy of the layout (viewUnified2
   `CmnViewFocusMagnificationCoordinateMgr::setYuvLayout` `0x2BBCDD`), so a rewritten box may misplace the magnifier
   frame or touch AF.
6. **Panel mirror.** The panel setter can mirror Out.x (`0x255D14`). The built boxes are full-width and centred, so
   they are unaffected.

### 5.5 Coexistence [O]

No address overlap with any 7M3 mod. Checked against the `.mod` headers in the TAR and
`tools/research/opengate_v17_footprints.py`:

| Mod | Footprint (reference layout for im.elf, PA for av-cam) |
| :--- | :--- |
| LiveView Desqueeze | libBizFw `0x055CF464`+14, libObj `0x065140FA`+14; round 3 adds libObj `0x06562DA4`+14 (column hook) |
| ModsTabLook | libObj `0x06AD59FE`+12 |
| MenuTouchFull | libObj `0x068A6DD8`, `0x068A6EE4` (+12) |
| RecipeLab | libObj `0x06B23F88`+12 |
| FilmSims3D | libObj `0x06B23F9C`+12; av-cam PA `0x04860000`+0x8000, `0x04725618`/`0x04725638` |
| Arrivederci | av-cam PA `0x03E7D90C` |
| Cine422 | av-cam PA AVC rows `0x03E34054`+0x64*r, create_ch `0x03E389F4`/`0x03E38B84`, HD sites |
| RearLcd60fps (not in pack) | libbackup `0x040B5204` (conflicts only with the rejected Option C) |
| Mod Loader v2 | viewUnified2 `0x148EE8CA`, `0x148EEA20`, `0x148EEFD0` |

The libBizFw hook is the first MLv2 hook in that library on the 7M3 (SHA pinned above). An av-cam-enabled Open Gate
Mode B would overlap Cine422's AVC rows/create_ch records and must be made mutually exclusive.

---

## 6. Round 3 results

Round 3a = static investigations (`round3/r3-*_REPORT.md`), 3b = their adversarial verifiers (`*_VERIFY.md`),
3c = two QEMU campaigns (`round3/qemu/q1_REPORT.md`, `q2_REPORT.md`) with a verifier (`round3/qemu/VERIFY.json`).
Where a verifier corrected a report, the corrected statement is used below. Nothing in round 3 ran on a camera.

### 6.1 Summary

| Topic | Result | Evidence |
| :--- | :--- | :--- |
| Write route | `/dev/mem` **without** `O_SYNC` gives a mapping with the same attributes as av-cam's own kernel linear map (Normal WBWA, shareable); `O_SYNC` (Cine422) gives a Normal non-cacheable alias | [O] kernel disassembly; coherency [A] for CPU readers only |
| Test 24 line period 707 | below every stock transfer-list period (minimum 800) | [O] tables; "outside every stock envelope" is [I] |
| A3 variant | period 823 (stock PAL 4K25), +148 rows, output 6000x3524 | [O] rule, [E] reaches the list and SGC0 block in QEMU |
| SGC0 `+0x12` = 1714 | a formula of the H period (525/72 x 235), not a missed patch byte | [O] |
| `0xFC0A1520/1524` | in emulated REC the DFE transfer list is the last writer; `TrsSgcStart` belongs to the stills exposure-read stage and never ran | [E] last-writer, [O] call chain |
| Mode B encoder input | the YC pin cache follows the 4K descriptor in emulation (3456x2304) | [E], link to Sync stage [I] |
| Mode B new sites | B-A6 APL rows mandatory; B-A9 strip width immediate; B-A10 T180 strip heights | [E] in QEMU only |
| Mode B OPEN size | stayed 3840x2160 in QEMU: the libmpr patch did not take there | [E] negative, cause open |
| Desqueeze | In is normalised to the pin's valid area; av-cam re-applies the stored panel and EVF boxes itself | [O]/[E] Unicorn |

### 6.2 Write route: non-`O_SYNC` cacheable mapping (r3-coherent-write + VERIFY)

**Kernel path [O]** (`vmlinux.bin`, Linux 3.0.27 RT, kallsyms names):

- `/dev/mem` fops `0x603E7CB0`: `open_port` `0x60299C9C` always succeeds (no capability check); `mmap_mem`
  `0x6029A270` calls `valid_mmap_phys_addr_range` (pfn + pages <= `0x100000`), the Sony gate
  `phys_mem_access_prot_allowed` `0x6011F6F0`, `phys_mem_access_prot` `0x60118470`, then `remap_pfn_range`. There is
  no `range_is_allowed`/`devmem_is_allowed`/STRICT_DEVMEM.
- `phys_mem_access_prot`: a `pfn_valid` page keeps the normal user protection unless the file has `O_SYNC`
  (`0x101000`), which turns it into Normal non-cacheable (TEX-remap index 1). A non-`pfn_valid` page would be
  Strongly-ordered (not our case).
- Cache policy is WRITEALLOC (`cachepolicy` forced to 4 when the SMP flag `[0x604D4958]` = 1), with `L_PTE_SHARED`
  on user and kernel protections. PRRR/NMRR (`0xFF0A81A8`/`0x40E040E0`) decode index 7 = Normal inner/outer WBWA,
  index 1 = Normal NC, index 0 = Strongly-ordered.
- The av-cam region (cmdline `memrsv=0x1A5E000@0x02E68000`, default attribute 9) is in `memblock.memory`, so it is
  `pfn_valid` and mapped by the kernel as MT_MEMORY (cacheable) [O code, I index name].

| Mapping | Memory type | Shareable |
| :--- | :--- | :--- |
| av-cam's kernel linear map | Normal, inner/outer WBWA | yes |
| `/dev/mem` `O_RDWR`, no `O_SYNC`, `MAP_SHARED` (new route) | Normal, inner/outer WBWA | yes |
| `/dev/mem` `O_RDWR` + `O_SYNC` (Cine422, FilmSims3D, Arrivederci) | Normal, **non-cacheable** | yes |

- **Sony gate `mmap.debug`** (`[0x604FFEC8]`, zero at boot, no `mmap.debug=` on the real-body cmdline [O]): with
  `O_SYNC` on a cached PA, value 2 makes `mmap` fail with `-EINVAL` and any value other than 0/1/2 reaches
  `__bug_noarg` (kernel BUG). Without `O_SYNC` the gate always allows for PAs below the `:uc` boundary. The value
  `0x14000000` for that boundary is [I] (file value `0x40000000`, VERIFY C4); av-cam PAs are below either value.
- **Kit 2's `pwrite` route has the same memory semantics** [O]: `write_mem` `0x6029A034` does `__copy_from_user`
  into PA + `0x60000000` (cacheable kernel linear map) with no cache maintenance. The kit's reported camera effects
  [3P] were therefore made through cacheable stores.
- **No useful user-space cache maintenance** [O]: `cacheflush` (`0xF0002`) reaches `v7_coherent_user_range`, which
  only cleans D to PoU and invalidates I by MVA on the caller's own VAs (no PoC, no PL310). Sony's `l2x0` sysfs node
  exposes only `cache_lock_length`.

**Coherency argument** [A]: the body is a 4x Cortex-A5 MPCore with SCU and a PL310 L2 ([O] cpuinfo part `0xc05`,
`scu_enable`, `l2x0_*`). Two Normal-WBWA-shareable aliases of one PA are coherent for CPU accesses without software
maintenance. A non-cacheable alias of cached memory is a mismatched-attribute alias (ARMv7 A3.5.7, paraphrased): its
readback reads DRAM, av-cam can keep reading a stale cached line, and an av-cam dirty-line eviction can silently undo
a write. These failure modes are architectural [A] and were never observed.

**Verifier caveats (must be kept with the recommendation):**

- **C1, CPU-only coherency [I].** The SCU keeps CPU L1 caches coherent; the PL310 and L1 are not coherent with
  non-CPU bus masters (DMA, ISP engines). A cacheable store can stay dirty in L1/L2, and user space cannot clean to
  PoC. The identified consumers of the Mode A blocks are CPU code (reglist applier, DFE register-list applier, T14
  reader), but a hardware DMA reader of the same tables has not been excluded.
- **C2, empirical counterweight [3P].** Every camera-proven av-cam writer (Cine422, FilmSims3D, Arrivederci) uses
  the `O_SYNC` alias and works. The non-`O_SYNC` user mapping has never run on a 7M3. This is a trade-off, not an
  observed failure of `O_SYNC`.
- **C3, reglist second loop [O].** The reglist applier `0x637B280C` has a second loop (`0x637B282E..0x637B2846`,
  gated by `ldrb [r0,#0x244]`) over a run-time list at `0x641FECD0`. If that list targets the same sensor shadow
  registers, it can override Mode A values.
- **C5.** `arch_phys_to_noncache` mode 2 is a deliberate NULL write and hang, not `__bug_noarg`.
- **C6.** `dfe_lnkw30` (PA `0x03E18FFC`, 32 bytes) and `fe_rec_19` cross page boundaries, so block checks must be
  split per page (the build does this: 45 check segments).
- **C7.** The T14 pair is two separate word stores (not atomic as a pair); acceptable only because consumers are
  idle in stills. The I-cache alias rule for code patches depends on the Cortex-A5 I-cache way size [A].

**What can make the new route fail on a body** [O table, r3-coherent-write 3]: `open` failing (no root or no node),
pfn range, `remap_pfn_range` failure (`-EAGAIN`). `mmap.debug` does not affect the non-`O_SYNC` route. The mod must
never write `/sys/module/mmap/parameters/debug` (it only reads it and logs `mmdbg=`) and must not fall back to
`O_SYNC`.

### 6.3 DFE timing (r3-dfe-timing + VERIFY, QEMU q-dfe-1524)

**Test 24's period is unprecedented [O tables, I conclusion].**

- Stock transfer-list periods: 836 (NTSC 4K24), 823 (PAL 4K25, same sensor column 14), 800 (4K30 crop list and the
  two stills templates on channel 2), 880, 910. Test 24's 707 is below all of them. The stills A-row pair 637 exists,
  but whether it drives the transfer generator is not shown.
- Test 24 at 707 moves 77.40 Mwords/s during readout, 16.4 % above the stock maximum (PAL 4K25, 66.49 Mw/s)
  [O arithmetic, 760-word lines].
- Full-width 3:2 at 23.976 fits the stock maximum occupancy only at a period of 727 or less [arithmetic]. The report
  called this "outside every stock envelope" [O]; VERIFY R5 retags it [I]: it is a bandwidth heuristic, not a bound
  proven from code. The `setVc1PacketInterval` "ratio too small" guard (`0x637a9efc`) only governs the link packet
  interval rescale, not the TrsSgc period (VERIFY R1).
- Mode 28 frame: SGC0 V = 2860 x 2 (multiplier `rt_t10+0x18` = 2), so 525 x 5720 = 3,003,000 clocks = 1/23.976 s at
  72 MHz [O code, I clock].

**SGC0 block `0x64326DC4` [O, VERIFY R2 reproduced].**

- `+0x12` = `round(HMAX / C[1] x f[n])` with C[1] = 72 and f[28] = 235.0: 525/72 x 235 = 1713.5 -> 1714. It depends
  only on pair 1 (525), so test 24 is not expected to change it. **No byte was missed.**
- `+0x24` = `roundf(24 x H2 / H)`: 836 -> 38, 707 -> 32, 823 -> 38. The kit's `0x26 -> 0x20` is correct.
- The SGC0 register is programmed by `0x637a4738` only from `+0x38` (H), `+0x3C` (V) and `+0x18` (multiplier), plus
  bytes `+0x40..+0x42`. Pair 2 (T14 `+0x68/+0x6C`) is copied to block `+0x98/+0x9C` and is not an SGC0 input.
- `0x1524` "lead" (period - 201 in 7 of 8 stock lists, 188 in PAL 4K25) is a property of list contents.

**`TrsSgcStart` and the transfer registers.**

- VERIFY R1 [O]: the wrapper `0x63ce86da` writes `0x1520` and then tail-calls `0x637ab0b0`, which stores
  `0x1524` = H-1. `TrsSgcStart` (`0x637a3f68`) calls the wrapper for each enabled channel, from a block's
  `+0x38/+0x3C` x `+0x18`. If it ran after the list, the list's period would be overwritten.
- QEMU q-dfe-1524 [E] answered where it runs. Five sequential runs (stock, test 24, stock + emulation bypass, A3,
  stock still capture), 4K 24p REC started from **P-mode live view** (VERIFY: the screenshots show P mode with the
  movie REC button, not a movie-dial mode):

  | Run | List applied (`0x637ae304`, `trs_ntsc`) | `1520` / `1524` after STOP | SGC0 block `+0x12/+0x18/+0x24/+0x38/+0x3C/+0x98/+0x9C` |
  | :--- | :--- | :--- | :--- |
  | stock | 12 times | `0x03430D6C` (835/3436) / `0x27B` (635) | 1714 / 2 / `0x26` / 525 / 2860 / 836 / 1718 |
  | test 24 (+ guard `0x40`) | 45 times | `0x02C20FDC` (706/4060) / `0x27B` | 1714 / 2 / `0x20` / 525 / 2860 / 707 / 2030 |
  | A3 CSV (+ guard) | 44 times | `0x03360E00` (822/3584) / `0x26E` (622) | 1714 / 2 / `0x26` / 525 / 2860 / 823 / 1792 |

  - The wrapper, the bitfield setters, the `0x1524` store, `TrsSgcStart`, VC1 and their callers never fired. In the
    emulated REC path the **transfer list is the last writer** of `0xFC0A1520/1524`.
  - [O] `TrsSgcStart`'s only caller chain (`0x6390856e -> 0x63d262be -> 0x63d25ee6 -> 0x637a3f68`) sits in
    `0x639076b8`, whose strings ("Stage_ExpRead.cpp", "LongExpDefectCorr", "[DFE] Start Error") mark it as the
    **stills exposure-read stage**.
  - T14 pair 2 does reach block `+0x98/+0x9C` [E]; this closes the round-2 open item (4.3, old 8.1 item 10).
  - The A3 run used the report's CSV with `0x1524` = 622. The built mod keeps the stock 635 (VERIFY R4), so the
    built A3 was not itself run in QEMU.
- **Verifier caveats** (`VERIFY.json` [0]):
  - "Only writer" is a **last-writer** result (probed accessors plus final register readback equal to the list), not
    proof of a single writer: no MMIO write watch was used, and the decoder printed only lists starting at
    `0xFC0A1508`.
  - The QEMU DFE block is a store-and-return model; `MOVIE_CODEC_HLE=1` and `LIVEVIEW_SOURCE=bars` were in use; the
    REC timer stayed at 0:00 in every run, so real recording never ran. Nothing here says the hardware latches or
    uses these values.
  - Run c ("stock + bypass") does not show a completed movie pipeline: the `0x8208` error recurred in 137 of 138
    hits; it only shows `TrsSgcStart` is not reached with the error path suppressed.
  - Probe sets differ between runs a/b and c/d/e; the dispatcher-gate claim holds for c, d, e only.
  - "The movie SGC0 caller gets the block as `r4+0x580`" is [I], not [E].
  - The stills run stalled (trace frozen, black screen); this is unconfirmed and may be an emulator artifact
    (no observer-free control). So the `TrsSgcStart` override is untested where it matters (stills), and whether
    real hardware uses that path in any movie mode (for example SSG sync) is unknown.
  - The second channel bank `0xFC0A2500` stayed 0 in all runs.

**Variants (exact bytes in `round3/r3-fe-timing/*.csv`; build in 7.1):**

| Variant | Period / rows | Output | Status |
| :--- | :--- | :--- | :--- |
| A1 = kit test 24 | 707 / +624 | 6000x4000 (3:2) squeezed into 3840x2160 | 419/419 bytes rebuilt by rule [O]; unprecedented period |
| A2 = A1 + `0x1524` lead | 707 | as A1 | not built: does not fix the period |
| **A3** | 823 / +148, `0x1524` = 635 in the build | 6000x3524 (about 1.70:1) | NTSC only; occupancy 98.25 % (V = 3585) vs stock maximum 98.32 % (V = 3437) (VERIFY R3: one convention); FE step 6072 interpolated [I] (floor gives 6071) |
| A3b | 800 / +252 | about 1.654:1 | not built: 800 never used with column 14 |
| A3c | 787 / +312 | 1.627:1 | infeasible under "period >= stock minimum" |

There is no full-width 3:2 below +624 rows. The stock-timed 3:2 is the 1.185x crop (kit test 22): it keeps the 4K
24p timing pair and vertical window and changes horizontal quantities (2.4); the kit itself flags a line-time
difference for its sensor-register pairing [3P].

### 6.4 Mode B, 3456x2304 (r3-modeB-yc + VERIFY, QEMU q-modeB-yc)

**Static (round 3a/3b):**

- **OPEN key [O].** `OPEN.picture_width/height` (`0x6368B924/36`, block `+0x38/+0x3A`) come from libmpr
  `MprLibCore::EncOpen` -> `GetPictureSize` (B-L1/B-L2), not from the av-cam descriptor. The AVC rows (B-A2) and
  CREATE_CH rows (B-A3) match only when the libmpr patch is active; with B-A2 active, stock 4K no longer matches
  (Unicorn [E]), so Mode B must stay exclusive.
- **Descriptor -> ImageParam_Sync -> Sync stages [O/E].** `0x63D41680` copies the 4K descriptor `0x6433A378` into
  ImageParam_Sync objects; stage builders take source/canvas/valid/target from them (Unicorn: a 3456x2304 descriptor
  gives 3456x2304 everywhere). VERIFY corrections: the canvas alignment helper for the real 4K case is `0x63D3C530`
  (3456 still maps to 3456); two builders (`0x6394046E`, `0x639441AA`) use a different global `0x64348BC4`; the
  descriptor has more live consumers (124 more memcpy reads in the round-2 trace).
- **B-A5 must be written as u16 halves** (VERIFY 4): `0x6433A382` is only 2-byte aligned; the firmware itself
  writes it with two `strh`. The build does this (4 u16 stores).
- **B-A4 width byte**: not proven optional; patch both `enc_ch_size` bytes as the kit does (VERIFY 6).
- **Site census**: 32 occurrences of `00 0f 70 08`; 27 accounted for; type-0x0E AVC rows `0x63E33E78/0x63E33ED8`
  and CREATE_CH rows `0x63E39878/0x63E398A0` are not patched (needed only if type 0x0E is on the Mode B path);
  `0x63E6726A` is a misaligned false hit.
- **FE (Q3) [I].** Option B1 keeps test 24's FE (4016 lines -> 2376 intermediate) and lets the camera-core post-scaler
  downscale on both axes (H x0.857, V x0.970); B2 (raise the FE height, test-27 pattern) only if B1 fails.
- **DMM**: 3456x2304 = 7,962,624 px < 3840x2160; existing extents fit [O arithmetic]; H.264 216 x 144 = 31,104 MBs,
  within level 5.1/5.2 MaxFS.

**QEMU campaign q-modeB-yc [E]** (runs s1/s2 stock, m1 Mode B, l1/l2 Mode B + new sites + libmpr page writes; patch
writes via gdbstub at "ready", every value stock-checked, 0 mismatches):

| Question | Result |
| :--- | :--- |
| Encoder input (YC pin cache, `get_yc_info` pin+0x70) | written by `0x63C491C8` from the DataflowInfra YC entry (`0x63C22F82 -> 0x63D8CDB8`); under Mode B it holds `0x09000D80` (3456x2304) at pin+0x18/+0x1C/+0x24/+0x2C. The link from that entry to the Sync stage output is [I] (VERIFY). |
| ImageParam_Sync / Sync stages | 3840x2160 stock, 3456x2304 Mode B, in every object copied by `0x63D41680` |
| Global `0x64348BC4` | written once at boot with HD constants, never rewritten; its builders never ran in 4K; no site needed |
| APL `apl_mov_get_table` `0x637791B8` | stock 3840x2160 hits rows idx 0/19; Mode B without B-A6 **misses 120 times** (idx -1) and `0x63776EB0` then reads tables at index -1 (strip stage became 2048x2160 / valid 512x2160). **B-A6 is mandatory.** |
| 4K strip stage (lr `0x639485AB`) | stock 3840x540; it does not follow the descriptor: width forced at `0x63777782 mov.w r3,#0xf00`, height from table T180 `0x63E4C224 + idx*8` `+4` = 540. With B-A9/B-A10: 3456x576. |
| OPEN | 3840x2160 in all five runs; the AVC matcher missed all 37 rows and CREATE_CH mismatched in m1/l1/l2 |
| Encoder START | never issued in any run, stock included: `[ENCHANDLER]InputHSize/VSize/BufferWidth` (`0x639F1354/135A/1368`) were **not observed** |

New av-cam sites (stock-checked against `av-cam.bin`; campaign file `q-modeB-yc/tools/modeb_extra.cmd`):

| Id | VA | Stock -> new | Kind |
| :--- | :--- | :--- | :--- |
| B-A6 | `0x63E08B3C`, `0x63E08B4C` (APL rows idx 0 / 19) | u32 `000f7008` -> `800d0009` | static table, **mandatory** in emulation |
| B-A9 | `0x63777784` (in `mov.w r3,#0xf00` at `0x63777782`, `4ff47063` -> `4ff45863`) | imm8 `0x70` -> `0x58` (0xF00 -> 0xD80) | **code**: I-cache risk as for `enc_ch_size` |
| B-A10 | `0x63E4C228`, `0x63E4C2C0` (T180 strip height) | u16 `0x021C` -> `0x0240` (540 -> 576 = 2304/4) | static table |

Candidate not used: sibling table T19C (`0x63E4C17C + idx*8`, 1920x2160 for idx 0/19); its consumer `0x6377919C` was
not traced [I].

**Why OPEN stayed 3840x2160 in QEMU.** libmpr is mapped into `im.elf`; QEMU can only reach it by finding resident
page-cache pages in a RAM dump and writing them physically (`tools/mprpatch.py`). B-L1/B-L2/B-L7/B-L8 were written
into resident pages well before REC (VERIFY: 4 of 11 B-L pages in l2, not 2), yet OPEN still carried 3840x2160. Two
explanations are not separated [I]: the OPEN value was built before the write, or `im.elf` uses a private copy that
the page-cache write does not reach. The l2 second REC issued no new OPEN, but its UI was degraded, so that result
is inconclusive. **The camera mod patches libmpr in-process** (inside `im.elf`, `mprotect` + store + readback), which
is a different mechanism; whether the recorder process sees those pages is still open (`im.elf` forks).

**Campaign caveats** (`VERIFY.json` [1]): every 4K-path event (Sync stages, APL, strip, pin fill) is logged after
the STOP marker in every run, so "during REC / per frame" is not shown; pin-cache filling tracks how long the 4K
pipeline ran (l1, a Mode B run, never filled it), so there is no stock pin-cache baseline; the 0x63CCC6F8 camera-core
bypass is emulation-only; the REC timer stayed at 0:00; the MEM watch is de-duplicated. The new sites are shown to be
**read by the APL/strip stages in emulation**, not that real recording uses them.

### 6.5 Desqueeze design (r3-desqueeze-fix + VERIFY)

- **In semantics [O, E Unicorn].** av-cam `0x63CB8078` builds the source rectangle as In scaled to the **pin's valid
  area** (`pin+0x18..+0x22`): (0,0,640,480) means the whole pin whatever its aspect. The "letterboxed 4:3 In"
  model is refuted.
- **Destination [O].** `0x6372F8FC` copies the device-scaled Out box to the VPH block (`+0x60`); the block is
  serialised into a `B0 6F` command. A MAN message with In full and a non-full Out gives "whole pin into the Out box,
  x and y scaled independently" [I, strong: stock Line type 6 and panel type 2 boxes only make sense under this
  model]. The AUTO fit for a zero destination box is done outside av-cam ARM code, so the stock AUTO 16:9 box stays
  [I].
- **Aspect byte `+0x1C`**: read only when the device box is all zero (`0x63727254`); our boxes are never zero, so it
  is set to 0 like stock MAN cells.
- **Re-apply [O, VERIFY correction].** The SetPanelOut handler calls `0x6372FC8C` for the EVF and `0x6372FDD4` for
  the **panel** (the report had called the latter a Line routine). Both re-apply the stored logical Out box when the
  output's AUTO flag is 0 (panel `D+0xAB4`, EVF `D+0xAB8`; a MAN message clears them). The re-apply runs only when
  `vt+0x79C` returns neither 1 nor 3. So the mod rewrites panel and EVF together, and av-cam keeps our box on an
  LCD/EVF switch.
- **Scope gate [O].** Stills and movie AUTO messages are identical in content. A third hook on libObj `0x2A2DA4`
  (live layout dispatcher; original 14 bytes `2de9f04784b004af054688463c6a`, unique) records the target column
  (r3); column 1 = 16:9 pin. The column is recomputed only when `[obj+0x36]` != 0 and starts at `0x0C` (outside the
  mapping), so an unknown column fails safe (no rewrite).
- **Boxes** (logical 640x480; x = 0 and w = 640, so av-cam's x-parity and w%4 helpers change nothing; square logical
  pixels on a 4:3 device [A]):

  | Option | Target | Out box | Built |
  | :--- | :--- | :--- | :--- |
  | 1.185x OG | 3:2 (1.502) | (0,27,640,426) | yes |
  | 1.33x anamorphic | 2.370 | (0,105,640,270) | yes |
  | 1.5x anamorphic | 2.667 | (0,120,640,240) | yes |
  | OG + 1.33x / OG + 1.5x | 2.0 / 2.254 | (0,80,640,320) / (0,98,640,284) | no |

  Guides (not implemented): 16:9 (0,60,640,360), 2.39 (0,106,640,268), 1.85 (0,67,640,346), 3:2 in 16:9
  (50,60,540,360).
- **Not built from the proposal**: the two combined options, the `Outputs` and `Scope` menu items and the
  `DS_RESEND_ON_CFG` re-send. A new option still applies at the next stock layout message (no forced relayout), and
  the magnifier/touch-AF copy of the layout (5.4 item 5) is not handled.
- **Unproven**: the pin valid area of the open-gate 16:9 pin (assumed whole image), the device sizes 640x480 /
  1024x768 [A], whether every movie layout send passes the column dispatcher, VDF acceptance of non-stock MAN boxes.
- **No desqueeze option fits A3** (6000x3524 into 3840x2160 needs about 1.044x); A1 and C need 1.185x.

---

## 7. Built package (round 3 build)

### 7.1 What was built

- `mods/opengate_7m3/` (`OpenGate7M3.mod`, 31,464 B): SMOD v2 + SMNU, **writes av-cam RAM** (1.1, 6.2).
- `mods/liveview_desqueeze_7m3/` (`LiveViewDesqueeze.mod`, 2,972 B): three hooks, 6.5.
- `tools/research/opengate_7m3_plan.py`: parses the kit's `m3og_design.h` as text, re-reads every stock byte from
  the local 4.04 `av-cam.bin` / `libmpr.so`, derives A3 and the `qemu-r3` sites by rule, and generates
  `og_avcam_sites.h` (812 store units, 45 per-page check segments, 3 code ranges, table sha `178fc9376eedad61`),
  `og_libmpr_sites.h` (18 sites, 12 relocation-aware identity windows: `libmpr.so` has `DT_TEXTREL`, so the 863
  load-time relocated words inside them are un-relocated (RELATIVE) or masked (ABS32); step 0 on the body showed the
  raw-hash version failing with `mpr=0744e000 id=bad`) and `build/opengate-v17/opengate_7m3_plan.json` (contains
  firmware bytes; local only). No byte is typed by hand.
- `tools/research/build_opengate_v17_pack.py`: builds the TAR and re-pinned libJit from the stock v4-alex pack.

**Open Gate menu** (`MENU -> Mods -> Open Gate 7M3`):

| Item | Options | Meaning |
| :--- | :--- | :--- |
| `Mode` | `Off`, `A1 FF squeeze`, `A3 823+148 NTSC`, `B 3456x2304`, `C 1.185x crop`, `Probe read-only` | what is written; `Probe` writes nothing (7.1.1). Six options is the SMNU maximum and the first 6-option item of any mod (untested on the core UI) |
| `Guard 0x40` | `On` (default), `Off` | byte OR `0x40` at PA `0x0433CD5E` (kit `GUARD_NOFORCE`; hides the S-Ele forced exception, does not fix its cause) |
| `DFE log` | `Off` (default), `Every start`, `Mode change` | `Off`: no DFE-log byte touched (passive). `Every start`: byte OR `0x01` at PA `0x0404D243` (printf only). `Mode change` (active, diagnostic): byte OR `0x0F` at PA `0x0404D242`; its first dump helper writes the DFE latch `regbase+0xA1114` at each drive-mode change (7.1.2). OFF clears only the bits this mod set |
| `PAL A1/B` | `Refuse` (default), `Allow exp.` | 50 Hz bodies refused for A1/B unless allowed; A3 is always NTSC-only |

**Modes:**

| Mode | Source | av-cam bytes (one TV system) | Notes |
| :--- | :--- | :--- | :--- |
| `A1` | kit test 24 exactly (incl. T14 rows and derived byte) | 404 | period 707 (6.3) |
| `A3` | rule: period 823, +148 rows, `0x1524` stock 635 | 253 | NTSC only; the rule with A1's parameters reproduces kit test 24 byte for byte (test) |
| `B` | A1 + kit test 25 without `fmt_4k_size` (boot-only code) + descriptor u16 halves + B-A6/B-A9/B-A10 + libmpr FULL25 | 521 + 18 libmpr sites | 3 code units (`enc_ch_size` x2, B-A9); **exclusive with Cine422** (operator) |
| `C` | kit test 22 | 629 | no TV-system bytes; keeps the 4K 24p timing pair |

**Safety design** (from the source and `mods/opengate_7m3/README.md`):

- **A menu press writes nothing.** `og_cfg` only logs the selection (`OG_CFG ... nothing_written`). A mode is applied
  by toggling the mod OFF and ON. Mode `Off` + ON reads only `/proc/self/maps` and libmpr pages; it does not open
  `/dev/mem`.
- **Route**: `/dev/mem` `O_RDWR|O_CLOEXEC` without `O_SYNC`; one `mmap2(4096, RW, MAP_SHARED)` at a time, only inside
  the av-cam memrsv `0x02E68000..0x048C6000`; no `read`/`pread`/`pwrite` on the fd, no scans, no page-table walk.
  `mmap.debug` is read and logged, never written. An `O_SYNC` variant (`-DOG_DEVMEM_OSYNC=1`) builds but is not packed.
- **All-or-nothing pre-checks** before any store: ORIL header page (PA `0x035C6000`, 16 bytes + `+0xB8/+0xBC`); TV
  system from the T14 hmax words; FNV-1a of every check segment of the mode (all stock, or all at target = adopt and
  write nothing); every segment of every other mode stock (`xsegs`/`xdirty`); for modes other than B, the libmpr
  sites stock.
- **Stores**: aligned u32/u16 where possible, else bytes; descriptor as u16 halves; guard and DFE log as byte ORs
  (OFF clears only bits this mod set; `+race` logged if other bits moved). Barrier and readback per page; any
  mismatch, mmap failure or (B) libmpr failure rolls back in reverse order; a final re-read through fresh mappings.
- **Restore**: OFF (or a mode change) restores a unit only if it still holds the target; anything else is logged
  (`restore skip`) and left; while anything is left the mode is **held** (`held=X+incomplete`) and nothing new is
  applied. A 10 s battery pull reloads av-cam from flash.
- **Code units** (B only): written through the data alias without I-cache maintenance; logged
  `code_units=3 icache=unverified`; `final_rb=ok` does not prove the encoder or strip sizes took effect.
- **Timing**: apply in stills, then enter movie 4K (`NEXT: toggle to stills, then to movie 4K`). The mod cannot see
  the REC state; the operator must never change the mode while recording.
- Log: `/tmp_bt/mods/opengate_7m3.log`.

#### 7.1.1 Probe mode (physical test step 0)

`Mode = Probe read-only`, then mod OFF and ON. The probe runs every pre-check `og_apply` runs, for every mode, and
stores nothing:

- `/dev/mem` is opened exactly as the writer opens it (`O_RDWR|O_CLOEXEC`, no `O_SYNC` in the packed build; the same
  `mmap.debug` gate). Every page is mapped `PROT_READ` only (`mmap2` prot 1), one page at a time, and unmapped
  before the next. No `read`/`pread`/`pwrite`, no scan, no page-table walk.
- Order: the ORIL header page (PA `0x035C6000`); if it does not map, nothing else is mapped. Then the check pages of
  modes C, A3, A1, B: each segment is classified `S` stock, `T` target, `M` mixed, `F` foreign or `E` map error.
- TV system from the T14 hmax words; whether the T14 rows are built (row words at PA `0x04200D88` NTSC /
  `0x04200D10` PAL); the guard and both DFE log bytes; the libmpr identity windows and sites in-process.
- A held mode is **not** restored (`probe: held mode left as is`); select `Off` to restore.
- Per-mode verdict with the writer's reasons in the writer's order: `would_apply`, `would_adopt`,
  `would_refuse(a3_disabled|mpr_ident|mpr_not_stock|oril|tv_system|a3_ntsc_only|pal_experimental_off|not_stock|mixed)`.

Expected log on a stock 59.94 Hz body (release build, Unicorn):

```
 probe tbl=178fc9376eedad61 route=wb open_flags=00080002 prot=read mmdbg=0 fd=ok
 probe oril=ok w=ea00000a,4c49524f,00000004,635c6044 b8=64696c80 bc=000bcc34
 probe tv=59.94 h28=0000020d h27=00000001 t14=built row5994=00000344,000006b6 row50=00000000,00000000 guard=00 d242=00 d243=00
 probe C segs=SSSSSSSSSSSSSSSSSSSSSSS stock=23 target=0 mixed=0 foreign=0 maperr=0
 probe A3 segs=SSSSSSSSSSSSSSSSSSSSSSSSS stock=25 target=0 mixed=0 foreign=0 maperr=0
 probe A1 segs=SSSSSSSSSSSSSSSSSSSSSSSSSS stock=26 target=0 mixed=0 foreign=0 maperr=0
 probe B segs=SSSSSSSSSSSSSSSSSSSSSSSSSSSSSSSSSSSSSSSS stock=40 target=0 mixed=0 foreign=0 maperr=0
 probe verdict C=would_apply A3=would_apply A1=would_apply B=would_apply
 probe maps=73 stores=0 st=probe_done nothing_written
```

Every non-stock segment adds a line `  seg <mode> pa=<PA> target|mixed|foreign|maperr`. Opening failures log
`st=probe_open_err nothing_written`; a non-zero `mmap.debug` logs `st=probe_refused_mmap_debug` (same gate as the
writer). Proof: the host simulator counts stores into `PROT_READ` mappings (`stores_ro = 0`); under Unicorn every
probe page is mapped `UC_PROT_READ`, so any store would stop the run; the probe verdicts equal the writer's own
outcome in 15 scenarios (stock, each mode applied, leftovers, one unit at target, foreign byte, no T14 rows, PAL,
libmpr missing or patched, `qemu-r3` leftover).

#### 7.1.2 DFE log gate (static, FUN_637A35BC)

[O] `FUN_637A35BC` loads its object from the GOT slot `[GOT+0x98A4]` (GOT `0x647538B4`, slot VA `0x6475D158`, file
value `0x6404D240`). `[obj+3]` (VA `0x6404D243`) is tested on every call: bit `0x01` calls the printf `0x6396ABC0`
(`[DrvSgc0Start]mode..syncMode..H..V..VdNum`), bits `0x02`/`0x04`/`0x08` call the dump helpers `0x637A2B50` /
`0x637A2D5C` / `0x637A2FD4`. `[obj+2]` (VA `0x6404D242`) gates the same four actions only when the mode differs
from the last mode (`0x646EE8C4`). The dump helpers **write** DFE latch registers before reading them (for example
`0x637AB694` stores 1 to `regbase+0xA1114`), so `Every start` sets bit `0x01` only. The same reasoning applies to the `Mode change` setting: it is the kit's `DFELOG_BITS = 0x0F`, so at every drive-mode change (the 4K entry this test is about) the three dump helpers run as well, including that latch write (review 2026-12-08: `0x637A2B50` -> `0x637AB694` at depth 2; the other two helpers do not reach `0x637AB694` within depth 2, not traced further). It is therefore **not** the default: the menu is `Off|Every start|Mode change`, index 0 = `Off` (`cfg[2] = 0`, no DFE byte mapped or stored), index 1 = `Every start`, index 2 = `Mode change` (active, diagnostic only). Re-check of the `Every start` path (2026-12-08, capstone on the 4.04 `av-cam.bin`): between `tst.w r3,#1` at `0x637A35CE` and the bit-`0x02` test at `0x637A35EA` the code only loads the printf arguments (`[r1+0x3C]`, `[r4]`, `[r4+4]`, `[r4+8]`, `[r7+0x38]`, stores only to its own stack frame) and calls `bl 0x6396ABC0`; no dump helper is called on that path. A call-graph walk from `0x6396ABC0` (5 levels, 23 functions: `vsnprintf`-style formatter `0x63AD9278`, the message sender `0x6396AAFC`, OSAL stubs `0x635E38xx`) reaches none of `0x637A2B50`/`0x637A2D5C`/`0x637A2FD4`/`0x637AB694` and nothing in `0x637A0000-0x637C0000` [O, static; heuristic walk to the first return]. The unconditional store of the last mode to `0x646EE8C4` at `0x637A366C` is stock behaviour, independent of both bytes. A scan of all 57 literals
`0x98A4` finds no other reader of `+2`/`+3` and no writer; both bytes are 0 in the file. Residual [I]: the object
`0x646EE954` (first word `0x6404D240`, reached through `GOT+0x9A54` at `0x637A42C4` and registered through
`0x63CE55AC` with `0x165`) was not traced to all its consumers. The plan tool re-derives the byte from these
instructions (`dfelog_every_site`) and refuses to build if they differ.

#### 7.1.3 Where av-cam console lines go (static; capture route proposal)

[O] The av-cam printf (`0x6396ABC0`) formats at most 128 bytes and sends them as an OSAL message
(`osal_valloc_msg_wait(0x8F013A, len + 0x20)`, header `{u16 2, u16 3 = av-cam subsystem, u32 area, u32 len}`, a
time stamp, text at `+0x18`, `osal_snd_msg`; fallback queue `0x8F0313`): once to area 1 and, while the counter at
`0x6435967C` is below `0x9FF0 - len`, also to area 3. The consumer is `osal_ulogio.ko`: message type 2 goes to
`ulogio_lbm_record` (the LOGB RAM ring), which does not print, so these lines do **not** reach the UART. 4.04
`/setting/ulogio.bin` (3,664 B, from `0800_appli/setting/ulogio.bin`): LOGB PA `0x03085000` size `0x478000`, PRTB PA
`0x034FD000` size `0x8000` (both inside the av-cam memrsv); subsystem 3 total `0xB68B8`, area sizes `0x40024`,
`0x2024`, `0x20024`, `0xA044`, ... [I]: area 1 (8 KiB) is a ring of recent lines, area 3 (`0xA044`, matching the
`0x9FF0` budget) a non-wrapping boot area. QEMU runs E0792/E0795/E0816 read av-cam text from LOGB.

Safest capture route (proposal, not implemented, needs a command-execution route and the owner's OK): Sony's own
`/usr/bin/ulogio.elf`: `logaddr 3` (prints the area addresses; `/proc/osal/ulogio` too), then `lsnap 3
/tmp_bt/mods/avcam_ulog.bin` right after the step; the kernel writes the file, so no mod touches `/dev/mem`. Do not
use its `dk` command (a `/dev/mem` dump), nor `db`/`dw`/`dl` (memory reads through its own `/dev/mem` mapping) or `mb`/`mw`/`ml`/`mf`/`mu` (memory **writes**); all are listed in its help strings. The binary is `nflasha15` `bin/ulogio.elf` in the 4.04 image ([I] mounted as `/usr`). Fallback: a bounded `PROT_READ` mapping of exactly the area pages once
`logaddr` has confirmed the PA (area 1: 3 pages). The current USB fetch script
(`leer_recibo_ram_a7m3.py`, outside this repo) does not list `opengate_7m3.log` or `liveview_desqueeze.log` yet.

**Desqueeze menu**: `Desqueeze: Off | 1.185x OG 3:2 | 1.33x anamorph | 1.5x anamorph`. While ON it rewrites only AUTO
panel/EVF layout messages after column 1 (16:9) was recorded; the HDMI (Line) bits go first in an unmodified copy;
the caller's struct is never modified; no av-cam, Backup or `/dev/mem` access. Log:
`/tmp_bt/mods/liveview_desqueeze.log` (`DSQ_ON/OFF` counters `seen/rw/split/skip/rerr/ncol/col`, plus the first 16
stock messages after each ON as `BIZ|OBJ col= sel/lay/asp= in= out=`).

### 7.2 Artifacts (`build/opengate-v17/`, git-ignored) [O, `shasum -a 256 -c SHA256SUMS`: all 8 OK, rebuilt with Probe + DFE 3-way]

| File | SHA-256 |
| :--- | :--- |
| `MLV2_OPENGATE.TAR` (972,800 B, 11 members) | `3f1a23c02f07dd730e98758aceb31300bd9757f0a14a09bf7d52f109a6dfaa1d` |
| `libJit_opengate.so` | `1a26a688461cf6ca7390497e49d97afb0726ca8666eef88e0c6006f9f4e4a8ec` |
| `manifest_opengate.json` | `853d3fb2cb891c2c9e5a5343a9396fc8c3dcabb2ddd74b13b4752fd7a52a3d1a` |
| `opengate_7m3_plan.json` (local only) | `85682acb52930aedf417aae32c956e8f45033f7d625449c10e2343229f086533` |
| `mods/opengate_7m3/OpenGate7M3.mod` | `009fd54cf8226f3fc363bf680b1c5e963e9494d2a5ee0cb8c153df78c41ea121` |
| `mods/opengate_7m3/opengate_7m3.elf` | `d2fccfb147826802daea4567c4aa64ea2767df60f2e93204260aa46ab23bc05a` |
| `mods/liveview_desqueeze_7m3/LiveViewDesqueeze.mod` | `a18d69f69e62d85e247d0141f68b070da5a7048c02ca1a3a75a0601f48a71e93` |
| `mods/liveview_desqueeze_7m3/lvdsq.elf` | `7a7ca3af1ef398e123511fb842e57d0ef2f5932d8e5e145bda014f58f7af9a61` |

- Superseded: round-1/2 (TAR `669258de...`, libJit `b126336b...`) and the first round-3 build without Probe (TAR
  `5d312238...`, libJit `9b20c1e9...`, mod `82f4525a...`).
- The TAR is the stock v4-alex TAR (`ef8bd30d...`, 9 members unchanged and in order) plus the two mods. 8 mods
  (core limit 16). `libJit_opengate.so` differs from stock only in the pin.
- Delivery as v4-alex: rename to `MLV2.TAR` and deliver over USB into `/tmp_bt/mlv2` (USB-to-RAM launcher; not read
  from an SD card). Pins for the phone app or the host runner: `PIN_LIBJIT = 1a26a688...`, `PIN_MLV2 = 3f1a23c0...`.
  The stock `run_a7m3_ram_test.py` refuses these files until its pins are changed.
- `hosttest/opengate_7m3/` is a stale build of the earlier probe design: never package it. Host-simulator builds
  carry the tag ` og_test_build`, which the pack builder refuses.

### 7.3 Tests

- 140 tests pass, 4 skipped, 58 subtests (`tests/test_opengate_7m3_plan.py`, `test_opengate_7m3_mod.py`,
  `test_liveview_desqueeze_7m3_mod.py`, `test_opengate_v17_footprints.py`, `test_build_opengate_v17_pack.py`,
  `test_opengate_a6400_kit.py`, `test_qemu_opengate_runner.py`; run 2026-12-08 after the Probe/DFE change and the
  DFE-log menu reorder). The release ARM build's Probe runs under Unicorn with every page `UC_PROT_READ`; DFE
  `Every start` apply/restore and the passive default (`cfg[2] = 0` = `Off`, no DFE byte stored) run both natively
  and on ARM. The writer is tested natively against a simulated `/dev/mem` (apply + OFF byte-identical to stock);
  the desqueeze hooks under Unicorn with a stand-in for the firmware body.
- Neither mod was run in QEMU or on a camera. The QEMU round-3 results (6.3, 6.4) come from gdbstub writes, not
  from the mod.

### 7.4 What is untested

- Everything on a camera, including any `mmap` of `/dev/mem` without `O_SYNC` from `im.elf`, and the Probe.
- A 6-option SMNU item (`Mode`) in the core menu UI.
- Whether `[DrvSgc0Start]` lines with `Every start` are readable through ULOGIO on a body (7.1.3).
- Whether non-CPU readers (DMA) see the cacheable writes (C1).
- Whether boot-built rows are re-read at the stills-to-movie-4K transition on hardware.
- The reglist second loop (C3); a hardware `TrsSgcStart` path in movie mode.
- Mode B: libmpr patch visibility to the recorder, the encoder input on hardware, the I-cache of three code units,
  type-0x0E rows.
- Desqueeze: VDF behaviour with the MAN boxes, the movie-mode AUTO box, the `vt+0x79C` gate.

---

## 8. Risk map and proposed physical test order

**No step below was run on a camera. Each command on the camera needs the owner's explicit, per-command OK.** The
order is a proposal; nothing here authorises a step. Each step ends with a 10 s battery pull.

### 8.1 Risk map

| Item | Risk on a body | Basis |
| :--- | :--- | :--- |
| Desqueeze (any option) | Low to medium: im.elf hooks only, RAM only. Possible wrong box, magnifier/touch-AF offset. Battery pull restores. | 6.5 [I] |
| Probe (step 0) | Low: `PROT_READ` mappings one at a time (73 on a stock body), loads only. First use of a non-`O_SYNC` `/dev/mem` mapping on a 7M3. | 6.2, 7.1.1 |
| Mode C (test 22) | High but the lowest of the writing modes: keeps the stock 4K 24p timing pair and vertical window; changes horizontal quantities and two sensor registers; possible missed slot `+92` list | 2.4 |
| Mode A3 | High: +148 rows at stock PAL period 823 with the NTSC column; never run on any body; FE step interpolated | 6.3 |
| Mode A1 (test 24) | **High**: period 707 below every stock transfer period, +16.4 % data rate; a6400 analogy (E0721/E0722) of continuous S-Ele refresh with taller windows; guard `0x40` hides rather than fixes | 6.3, 2.3 |
| Mode B | **Highest**: A1 risks plus libmpr in-process patch, three code patches (I-cache), APL/strip sites shown only in emulation, encoder input never observed even in QEMU | 6.4 |
| Tests 26/27 | Not supported (kernel `.bss` via page-table walk) | 3.3, 3.4 |

### 8.2 Order

**Before step 0** (each with its own OK): a stock reference (no pack): XAVC S 4K 24p, 10 s, full frame, APS-C/S35
Off, Distortion Comp. Off; photos of LCD and EVF framing; clip metadata. Then load the pack with every new mod Off
and repeat the reference clip; stop if anything differs.

0. **Probe (`Mode = Probe read-only`), log only.**
   - Goal: prove on the body that `open("/dev/mem", O_RDWR)` without `O_SYNC` and `PROT_READ` 4 KiB `mmap2` pages
     work from `im.elf`, and read what every writing mode would decide, before any store (7.1.1).
   - In stills: Open Gate `Mode = Probe read-only`, toggle the mod OFF and ON. Expected: `probe ... route=wb
     open_flags=00080002 prot=read mmdbg=0 fd=ok`, `probe oril=ok`, `probe tv=59.94 ... t14=built`, all segments
     `S`, `probe verdict C=would_apply A3=would_apply A1=would_apply B=would_apply` (B needs Cine422 Off and libmpr
     `id=ok`), `probe maps=73 stores=0 st=probe_done nothing_written`.
   - Stop if `fd` is not `ok`, any mapping fails (`maperr`), `oril` is not `ok`, `mmdbg` is not 0, any segment is not
     `S`, or a verdict is not `would_apply` for the mode planned next. Copy the whole log.
   - Result of the first run (2026-12-08, first build): all as expected except `mpr=0744e000 id=bad` and
     `B=would_refuse(mpr_ident)`. Cause: `DT_TEXTREL` relocations in libmpr's text (raw identity hashes cannot match
     at a non-zero base); fixed in the rebuilt pack (see `build/opengate-v17/COMPATIBILITY.md`). Repeat step 0 with
     the rebuilt pack before Mode B; an `id=bad` now comes with a ` mpr_id win=...` line to copy.
1. **Mode C (test 22) + Desqueeze `1.185x OG 3:2`.**
   - In stills: Open Gate `Mode = C 1.185x crop`, toggle the mod OFF and ON. Expected log: `apply mode=C ... route=wb
     mmdbg=0 oril=ok tv=...`, `chk ... xdirty=0`, `wr pg=... rb=ok` lines, `final_rb=ok bytes=629 ... st=ok`, then
     `NEXT: toggle to stills, then to movie 4K`.
   - Then movie, XAVC S 4K 24p, 10 s clip. Desqueeze `1.185x`: expect `BIZ|OBJ col=00000001` lines and `rw` > 0 in
     `DSQ` counters; the live picture shown in a 3:2 box.
   - Look for: picture present and stable, no black or frozen screen, REC accepted, clip 3840x2160 with the wider
     (1.185x squeezed) field of view; HDMI unchanged.
   - In stills: mod OFF. Expected `restore ... rb=ok`, no `restore skip`, `st=off`. Battery pull.
2. **Mode A3** (59.94 Hz body only; the mod refuses on 50 Hz). Same procedure; expected `final_rb=ok bytes=253`. Desqueeze Off (no option
   fits A3). Look for the same symptoms, and whether the picture shows the taller (about 1.70:1) field squeezed
   into 16:9.
3. **Mode A1 with `DFE log = Every start`** (menu index 1; the default index 0 is `Off`). Same procedure; expected `bytes=404` and `dfelog@243=00+set`.
   Purpose: capture the av-cam `[DrvSgc0Start]mode..syncMode..H..V..VdNum` line at every sensor start (and any
   "S-Ele Refresh!" lines), with the guard both On and (separate attempt, separate OK) Off. `Mode change` (index 2)
   prints only when the mode changes and is active (its dump helper writes the DFE latch `regbase+0xA1114`): do not
   use it in this test. The lines go to the ULOGIO RAM log, not the UART (7.1.3); the proposed capture is
   `ulogio.elf logaddr 3` + `lsnap 3 <file>`, which needs a command-execution route and its own OK. Agree on it
   before this step.
4. **Mode B only after the encoder log is read.** First obtain `[ENCHANDLER]InputHSize/InputVSize/InputBufferWidth`
   from an earlier REC (expected 3840/2160/3840 in stock or A1), to prove the log route. Then Mode B with Cine422
   Off: expected `final_rb=ok units=241 bytes=521 ... code_units=3 icache=unverified` and no libmpr failure
   (`st=ok`). Look
   for 3456/2304/3456 in the encoder log, `[IMLENCPRM ]cannot create enc_config param`, `apl_mov_get_table ...
   table not found`, "Recovering data", and the clip's track and SPS width/height (`ffprobe`).

Not proposed: kit tests 26/27; Mode B before step 4's prerequisite; changing the mode while recording.

### 8.3 Stop criteria (any one stops the session; battery pull, then report)

- Any warm reboot, freeze, exception-monitor screen, "Recovering data", card error or black screen.
- REC refused, or the camera returning to stills unexpectedly.
- Open Gate log: any `st=refused_*`, `rollback`, `restore skip`, `+incomplete`, `+race`, or `final_rb` not `ok`.
- Desqueeze: a garbled panel/EVF, a box that persists after Off plus a mode change, HDMI geometry changed.
- Battery below about 50 %, or the body becoming unusually hot.

### 8.4 What to log at each step

- `/tmp_bt/mods/opengate_7m3.log` and `/tmp_bt/mods/liveview_desqueeze.log`, verbatim.
- Loader core log, launcher status, pack digests.
- Photos of the LCD and EVF framing (same scene each step), HDMI output if used.
- Clip file name, size, duration, container and SPS width/height.
- Uptime before and after, temperature warnings, any dialog text verbatim.

---

## 9. Open questions and next boundaries

### 9.1 Open questions

1. **Coherency on hardware:** do the cacheable writes reach every consumer, including any DMA reader of the FE/DFE
   tables (C1)?
2. **Reglist second loop** (C3): what list `0x641FECD0` holds and whether `[r0+0x244]` is set in 4K.
3. **`TrsSgcStart` on hardware:** whether any movie mode (SSG sync) uses it; the stills stall in QEMU is unconfirmed.
4. **Test 24 on hardware:** whether 707 and 4061 lines are accepted by the front end, and whether real hardware
   refreshes S-Ele.
5. **Mode B OPEN:** why the page-cache libmpr writes did not change OPEN in QEMU, and whether the in-process patch
   reaches the recorder.
6. **Mode B encoder input on hardware:** InputH/V/BufferWidth (never reached in QEMU); post-scaler acceptance of
   H x0.857 / V x0.970; T19C; type-0x0E rows.
7. **Miss handling** when AVC/CREATE_CH lookups miss on the real camera core.
8. **4K pool use and port buffers:** six `0x2D9` units at once? which unit backs ports 5/6/9 (kit "25.17 MB" [3P])?
9. **Test 22:** descriptor slot `+92` lists and crop transfer `+0x24`.
10. **Desqueeze:** VDF behaviour with MAN boxes, the AUTO fit, the pin valid area, the `vt+0x79C` gate, magnifier/
    touch AF.
11. **PAL** path in emulation (row 27); QEMU clip writing; boot RAM noise bytes `0x6433B34C`, `0x64397785`.
12. **A3 FE step**: 6072 (interpolated) vs 6071 (floor).

### 9.2 Next boundaries

- **Offline next steps (allowed):** QEMU of the built mod itself (both mods, Probe first); a ULOGIO capture helper;
  a QEMU run of A3 with `0x1524` = 635; trace the reglist second list; QEMU libmpr writes before `im.elf` first uses
  them (overlay rootfs) to separate the two OPEN explanations; probe T19C and type-0x0E rows.
- **Hard boundaries (not crossed, require the owner):** any camera command; any page-table walk, kernel or `dmm.ko`
  write (E0314); any persistent change (`/setting/DmmConfig.bin`, Backup); `read()`/`pread` on `/dev/mem`.
- **Not pursued:** reproducing the kit's helper; Senser/service mode routes; publishing firmware bytes (the plan
  JSON stays local).

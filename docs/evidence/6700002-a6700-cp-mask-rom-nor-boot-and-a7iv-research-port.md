# E6700002 - CP mask-ROM NOR boot reaches the a6700 `loader_nor` ("NOR Loader Ver.00.68"); the NOR cold path stops in table B's "PCIe 1st" (translation fault before the 36-bit TCR switch), so the CP likely boots over the AP SPI link; port of DavidBuchanan314/ILCE-7M4-RE tools

**Date:** 2026-12-13 · **Round:** E6700002 · **Type:** static ROM/loader decode, new opt-in boot-mode alternative (`cp-bootrom`, `cp-ospi-nor`), two new Rust tools, eight bounded CP-only runs (`e6700002-rom1..rom8`); no camera access, no co-sim rung change, default path unchanged.

Labels: [O] observed, [I] inferred, [A] chosen, [U] unknown, [W] upstream lead (A7IV, not a6700 evidence).

> **Correction 2026-12-13 ([E6700006](6700006-a6700-ap-cp-spi0-boot-path-darwin-and-sio-static-decode.md), claim C6700006 supersedes C6700002):**
> (1) The **reason** given in section 3 for the boot path is superseded; the conclusion is qualified, not withdrawn. `loader_nor` selects table B when `LdrBkup 0x51005C == 2` **or** CP BOOTMODE bit 2 (the ROM's SPI-monitor strap) is set [O]: table B is the "pushed over SPI" path, not a NOR cold-boot path, and these runs entered it from an EXBL NOR boot (bit 2 = 0, `0x51005C` = 2), a combination the camera does not use [I]; so the fault does not show that real hardware faults the same way. Table A (NOR cold boot) runs `SPI 1st`, the slave side of the AP loader's own GPIO REQ/ACK handshake (0xC0-byte init-com block), not the ROM monitor [O on the A7IV AP loader, W]. The conclusion that the a6700 CP boots from the AP over SPI through the ROM monitor stays [I] and gains a6700 support: stock Backup `0x4B0003 = 2` (`MP_EMMC_CP_NONE`), `nor_ldr.img` in the live `nflasha8`, and the updater's AP SCU `+0xF1C`/`+0xF20` writer (E6700007). Open [U]: whether `PCIe 1st` also faults on the real pushed path.
> (2) "default path unchanged" (header) and "Defaults unchanged" (section 5, C6700002) are **wrong**: the same change added the default-on models `scu-decode`, `tca`, `xreset-req` (AP) and `cp-uart` (CP), as section 5 itself states; the owner kept them default-on (exception recorded in `docs/RELATED_REPOSITORIES.md`).

Id note: `knowledge_map next-ids` printed E6700003 because the working-notes folder `artifacts/a6700-boot/analysis/notes/e6700002/` (git-ignored) bumps the counter; the record takes its notes-folder id (E9883/E6700001 precedent). Claim: **C6700002**.

## Inputs and tools

- Upstream source (owner decision 2026-12-13: standing research source): DavidBuchanan314/ILCE-7M4-RE at `38edb6da`, local copy `artifacts/upstream/ilce-7m4-re-38edb6da/` (git-ignored, never committed). Used files:
  - Cetus CP mask ROM `CXD90058_Cetus_0xFFFF0000.bin` sha256 `27a06e28a2ae8a7107589b441d0c9aad06889be42e674cb63037dda8e1392b89` (A7IV dump [W]; no a6700 CP ROM dump exists).
  - Mira AP mask ROM `CXD90057_Mira_0xFFFF0000.bin` sha256 `f93eaef410a47ec65f3487cd1edf63e1982df77163f3461206118ba5d6ee3fc3` [W].
  - `emmc_boot/emmc_boot0.bin` sha256 `1a7a5c3c…2846`, `esram_0xfe040000.bin` sha256 `2e37d90b…5d74` [W].
- a6700 update 2.00 `firmware.tar` member `0750_nor_loader/loader_nor.tar` sha256 `1edaab7c63196e84a941f5f2ad9595705e20d3e934735d9bcb20279b57f86d8a`: `pformat_config.txt` sha256 `21cd5b29…`, `loader_nor.bin` sha256 `5887ce4e6ca5fe1acdf6b675457f70e9798c61686f1d62c95190158855c96b22`, `LdrBkupList.txt` (66 ids).
- a6700 `crypt-emmc.ko` (update 2.00, `artifacts/firmware/a6700-2.00/kmod/kmod/`) sha256 `521589c8eac8b851f1cab29f95f449c7bbaf31639a01331d3bf0ca8866b488b8`.
- Tools (this round): `tools/native/a6700-cp-exbl` 0.2.0 (`nor`, `stage`, `show`), `tools/native/a6700-emmc` 0.1.0 (`key`, `boot0`, `sdm2`, `parts`, `xts`), `a6700_cp_backup_overlay make-ldrbkup`, `a6700_cp_run --cp-bootrom/--cp-ospi-nor`.
- Generated (git-ignored, `artifacts/a6700-boot/analysis/cp-exbl/`): `cp-nor.bin` sha256 `eb53bfa13136585313cefa266720bebc06729db5931559e7695ce8f9336092db` (64 MiB, with LdrBkup), `LdrBkup.bin` sha256 `c5e78e173f09541b1f9270b3020f57047ea53dfc340c0b8e8867a5a7fdae99a6` (from the stock Backup `63a1f044…`, map B), `stage-0xFE040000-skipddr.bin` sha256 `4b5997d3…8a82`.
- Binary: `bins/e6700002-cp-bootrom-a787d757` (sha256 `a787d75723762b3659a4258959e00a01af90d744191e33c8fbab498c93aa9718`; first build `e6700002-cp-bootrom-652e8d5c` without the PL022). Run script `notes/e6700002/scripts/run_rom.sh`.
- Audits (git-ignored notes): `audit-cp-bootrom.md`, `audit-ap-soc.md`, `audit-crypto-emmc-darwin.md`.

## 1 Cetus ROM boot contracts [O, disassembly of the A7IV Cetus ROM]

- BOOTMODE `0xF1388F10`: bit 2 selects the SPI monitor (`0xFFFF15B8`, opcodes 0x11/0x12/0x13/0x21/0x22); bit 1 selects the EXBL NOR boot `0xFFFF3F64` versus the raw 512 KiB read `0xFFFF44E8`.
- `0xFFFF3F64`: reads the 0x800-byte header through `0xFFFF35B0` (mode 0, dst `0xFE040000`, src 0), refuses an all-0 or all-FF header, selects the read mode from header bytes `0x240..0x245` (all zero = plain), reads `[0x74]` bytes from NOR offset `[0x68]` to `[0x6C]`. `[0x68]` goes unchanged into Cadence QSPI INDRDSTADDR (`+0x68`), so it is a **byte** offset.
- Header words `0x280..0x28C` = `{0x8CB102DC, 0x0CF29719, 0x2CF25621, 0x79317729}` skip decryption.
- Indirect read `0xFFFF05A4..0x08C0`: writes `+0x68/+0x6C`, sets `+0x60` bit 0, waits for SRAM fill `+0x2C * 4 >= chunk`, copies with the PL330 (DBGINST `+0xD08`, DBGSTATUS `+0xD00`) from the AHB trigger window, then waits for `+0x60` bit 2 to clear.
- `0xFFFF4620` copies header `+0x6C/+0x70/+0x74` to `0xFE005000/0C/04`; the jump is `blr` at `0xFFFF6170` via `0xFFFF1728`.

## 2 a6700 NOR layout and LdrBkup [O pformat_config.txt; W layout]

`load_param`: awake_start 4, awake_memaddr `0xFE040800`, awake_entry `0xFE049000`, awake_loadsize `0x21800`, bp_entry `0xFE049000`, bp_loadsize `0x21800`. `file_param`: loader_nor.bin (load `0xFE049000`, sector 72, 200 sectors, enc 1), LdrBkup.bin (`0xFE048800`, 68, 4, ldrinfo 2), DGU.bin (`0xFE040800`, 4, 64, ldrinfo 0), MIS.bin (`0xFE080000`, 512, 256, ldrinfo 1, ddr), cpapp-b.bin (`0x108000`, 4096, 0, ldrinfo 3, ddr), pcie_phy_fw.bin (`0xFE0A0000`, 768, 0, ldrinfo 4, ddr). Record `i = ldrinfo + 2` at `0x40 * i` [I, from the A7IV boot0 records 2/3/4/6 = DGU/MIS/LdrBkup/PCIe PHY]; `loader_nor.bin` reads `0xFE040040 + (i-1)*0x40` +0/+4/+0x10 and `0xFE040110` [O].

LdrBkup (`BKSB`) layout [W A7IV eSRAM `0x8800`]: `"BKSB"`, u32 count, count x {u32 id, u32 data offset, u32 size}, data from `8 + 12*count`, slots rounded to 4, zero to 0x800, no checksum. The a6700 list has 66 ids; the last id `0x51005C` lands at bank offset `0x44C`, as on the A7IV. Values come from the stock Backup, map B preferred [A].

## 3 Runs `e6700002-rom1..rom8` (CP machine only, `run_rom.sh`) [O]

| run | change | result |
|---|---|---|
| rom1 | first | path error (relative `--cp-ospi-flash`); fixed with `.resolve()` in `a6700_cp_run` |
| rom2 | | `UNMAPPED 0xF101700C` (SPI0) -> PL022 at `0xF1017000` added under `cp-loader-exec` |
| rom3 | PL022 | ROM reads header (0x0, 0x800) and awake region (0x800, 0x21800) through the OSPI model + PL330 and jumps; `NOR Loader Ver.00.68 (Feb 10 2022 22:54:10)` printed; LdrBkup "no entry" errors (empty bank); table A; fatal LED blink |
| rom5 | stack dump | fatal from `0xfe058768`, err -310: table A step "SPI 1st" waits for the AP |
| rom6/7 | real LdrBkup (`0x51005C` = 2 -> table B) | fatal from the synchronous-abort handler `0xfe053eb4` |
| rom8 | `-d int` | `Taking exception 4 [Data Abort]`, ELR `0xfe04bfa4`, ESR `0x96000004` (translation fault level 0), FAR `0xbfe0b0400` |

`loader_nor` sequence tables [O]: table A `0xFE05FA20` (Init InfSec, Init SPI, SPI 1st, Init OSPI-NOR, Setup PCIe, Wake DDR, PCIe Clear Sig, Ld Config MEM, PCIE sns state, check_sus_e, Copy BM/BF, DDR Log Init); table B `0xFE05FBC0` (Init InfSec, PCIe 1st `0xfe052b70`, Wake DDR `0xfe052e94`, PCIe Clear Sig, Notify 2ndReady, …). Table B is chosen when backup id `0x51005C` == 2.

Fault analysis: ELR `0xfe04bfa4` is `memcpy`, called from PCIe 1st (`0xfe052b70` -> `0xfe058360`) with source VA `0xB_FE0B0400`. At reset TCR_EL3 = `0x122520` (T0SZ 32, 4 GiB VA, TTBR0 `0xFE202000`); the switch to `0x12251C` (T0SZ 28, 36-bit, TTBR0 `0xFE200000`) is in `0xfe05aec8`, called only from Wake DDR (`0xfe052ea0`), which table B runs after PCIe 1st [O]. [I] Real hardware faults the same way, so table B is not a NOR cold-boot path; [I] table A needs the AP on SPI ("SPI 1st"); [I/U] the a6700 CP boots from the AP over SPI (ROM SPI monitor plus `loader_spi`/mini loader from nflasha8). **Next boundary:** AP SPI master <-> CP PL022 slave link and the ROM monitor protocol. *[Reasoning superseded 2026-12-13 by E6700006: table B is the SPI-pushed path, selected by `0x51005C == 2` or BOOTMODE bit 2, so the first [I] ("real hardware faults the same way") does not follow; table A is the NOR cold boot and its "SPI 1st" is the loader-to-loader GPIO handshake. The boot-source [I/U] stands, now with a6700 support (E6700007), and the next boundary is unchanged.]*

Assumption [A]: the A7IV Cetus ROM stands in for the unknown a6700 CP ROM; the a6700 NOR image is plaintext with the marker (the camera NOR holds `enc = 1` members encrypted).

## 4 eMMC key derivation (a6700) [O]

`crypt-emmc.ko` `cryptEmmc_setKeyCovertly` calls the helper at `.text+0` twice (w0 = 0/1); the helper reads a two-entry pointer table at `.rodata+0` (relocated to `.rodata+0x90` and `.rodata+0x10`), each table 32 entries `{u16 0, u16 index <= 0x3FF}`, and gathers bytes from `0xFFFFFFFFFFFFB800 + index` (the AP mask-ROM scramble pad, not fuses). `a6700-emmc key` shows the a6700 2.00 index tables equal the A7IV loader table (`0x239B0`, u32 >> 16): with the A7IV Mira ROM both give key fingerprint sha256[:16] `1d1b8d30f4bc2224`; the boot0 key (ROM table `0x6984`) differs (`f8c20b768a70d016`). No key bytes are printed or stored. [A] the a6700 Mira pad equals the A7IV pad (no a6700 AP ROM dump).

Port check [O]: `a6700-emmc boot0` on the upstream `emmc_boot0.bin` reproduces the upstream `esram_0xfe040000.bin` byte for byte (sha256 `2e37d90b…5d74`). The in-crate AES-256 passes the FIPS-197 vector; AES-XTS matches an OpenSSL-3 ECB-composed reference (unit tests).

## 5 Emulator and tool changes

- emulators `sony-a6700-cp.c`: `cp-ospi-nor` ([stand-in], boot-mode alternative): STIG commands (RDSR, RDID `0x003A80C2`, WEL, reads), indirect-read registers `+0x2C/+0x40/+0x60/+0x68/+0x6C`, AHB trigger window `0xDFFE0000` (128 KiB); unknown commands are refused with a log line. `cp-bootrom=FILE` ([param], requires `cp-loader-exec`): 48 KiB ROM at `0xFFFF0000`, cores reset there. PL022 at `0xF1017000` under `cp-loader-exec`. Defaults unchanged; options manifest regenerated.
- CP corrections from the audit (CP implementer; code comments carry the sources): `cp-uart` ([model], default on, `=off` restores the old plain-storage stand-in at `0xF1001000`): PL011 channels 1..3 at `0xF1000000 + ch*0x1000` [W A7IV `uart.h`]; SCU words `0xF1388F10..0xF2F` are plain words instead of SET/CLR aliases, `+0xF10` BOOTMODE is read-only and returns `cp-bootmode` ([param], default 0 = EXBL NOR boot) [O Cetus ROM reads; O-neg `cpapp-b.bin` touches none of them]. Built in `bins/e6700002-cpuart-d38293e0` (sha256 `d38293e0…`); no run (the implementer was stopped in a self-matching wait loop after the build).
- AP corrections from the audit (AP implementer, `impl-ap.md` in the notes): `scu-decode` ([model], default on): SET/CLR aliasing only for the clock-enable banks and `0x200..0x7FF` (`0x400..0x7FF` [A]), PLL words and `0x800..0xFFF` plain, `+0xF10` BOOTMODE write-ignored (reads 0 [A]), `+0xF1C`/`+0xF20` plain latches [W A7IV `scu.h`]; `tca` ([model], default on): TCA block at `0xF10D0000` (INTR_STS W1C, TCPC write with VALID latches the ACK bit); `xreset-req` ([model], default on): GPIO port 0 pin 9 driven low as output requests a guest reset [O GPL `cxd90057_reset`]; timer `+0x04` bit 4 clears the counter; `0xF1080020` resets with bit 16 (SRAM_BYPASS); DWC3 `VER_NUMBER` `+0x1A0` reads 0 [A]; `ap-bootrom=FILE` ([param]): 48 KiB ROM at `0xFFFF0000`, any other size refused; default stays the zero window, relabelled from "Fuse/OTP" to the ROM upper page. Not changed: SDHCI Host Version (forcing `0x1004` would move `emmc.ko`/`mmc_drv.ko` off the spec-3 path the eMMC boots on). Combined binary `bins/e6700002-ap-7fdb690c` (sha256 `7fdb690cc16028ef3788ce80c65067021eaa58eddaf140cf5c3d2f1a02352391`, built from all E6700002 sources); one cold AP boot `e6700002-ap1` ran 14 guest seconds with no panic, oops or reset; UART equal to `def-c1` for the first 247 lines (the later `pcie_set_link` errors come from `pcie-link-gen3` being off in that run).
- Layout: the new default-on models (`scu-decode`, `tca`, `xreset-req`, `cp-uart`) add device state, so the pinned rungs need a rebind plus re-pin or a new cold pair rung (owner decision 2026-12-13: keep them default-on).
- `a6700_cp_run`: `--cp-bootrom`, `--cp-ospi-nor`. `a6700_link_harness`: `A6700_CP_STAGE=exbl` selects the EXBL stage preload (opt-in).
- Correction to E9244: the fixture's record 2 is the DGU DDR-training entry, not what E9244 describes; the E9244 fixture records 1 and 6 were wrong. The real DGU stage hangs in DDR training; the `--skip-ddr-training` stage behaves like the fixture [O].

## Repeatability and failures

rom3/rom5/rom7/rom8 are deterministic in the loader banner and the stop point; rom1 is a preserved failed receipt (path). Not done: no co-sim pair with the ROM path (the AP SPI link is missing); no XTS model in the AP crypt window (the image stays plaintext, pass-through).

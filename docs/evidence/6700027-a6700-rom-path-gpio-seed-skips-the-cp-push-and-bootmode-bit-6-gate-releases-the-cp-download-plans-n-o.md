# E6700027 - ILCE-6700 ROM path: a seeded P18.8 level makes the loader skip the CP push (plan N); with AP BOOTMODE bit 6 clear the DOWNLOAD gate passes and the loader pushes the CP firmware (plan O)

**Date:** 2026-12-15 (session) · **Round:** E6700027 · **Type:** model and decoding record (host-side emulator runs and static decodes; no write to the camera, no camera access of any kind). Follows E6700026. Frontier F32.

Labels: [O] observed in a run log, register dump, run summary or static decode of the loader code (run name and file given), [I] inferred, [A] chosen or assumed, [U] unknown, [O-neg] searched and absent.

## 1 Why the loader skipped the CP push (plan N) [O] unless marked

Runs `o-strap` and `n-pred` (build `6ed46cfb03b2-78eb5963`, emulators `6ed46cf`, before the change below). Gate trace with the ROM-only power-on and nothing preloaded.

1. Loader step 1 (`0xFE0500D8`) sets strap bit 2 `SPI_BOOT_MODE` = 1 from Backup `0x51005C` = 2 (CP-push boot).
2. Strap bit 1 `UPDATE_MIRA` is read at `0xFE05228C`. Backup `0xF909D7/D8` map it to AP GPIO P18.8 (map A). The loader runs DIR_CLR (`+0x08`) and INEN_SET (`+0x24`) on bit 8, then reads RDATA (`+0x10`) = `0x97B`: bit 8 = 1, so `UPDATE_MIRA` = 1 and the value is stored at `0xFE170028`.
3. Predicate `0xFE0519FC` returns 1 at steps 15 and 16 (`p15_after_pred` `x0` = 1) because `[0xFE170028]` != 0. Its inputs were the mode word `[0xFE06B118]` = 0 and `0xFE05D804(1)` = the `ldr_test_flag_dev` DEV/SYOKAKU check = 0 (production unit). Steps 15 `ld mini-ldr.bin` and 16 `snd bin BootRom` (the SPI0 ROM-monitor push of the CP firmware, E6700006 section 1) are skipped.
4. [I] With `UPDATE_MIRA` = 0 the predicate returns 2 and the push runs; this is the decode of the predicate's return values, not a run in the old state.

The source of the level [O]: AP-13 `gpio-seed-live` seeds port 18 at reset with the 2026-12-13 running-camera `udm_gpio` snapshot (dir `0xB41`, out `0x941`, ext `0x93B`, with `ext_reset` bit 6). In every port-18 snapshot P18.8 is an AP **output** (DIR bit 8 = 1) whose level toggles between captures (1 in the `udm`/`st_*` captures, 0 in `hw3`/`gpio_before`/`gpio_after`). That makes the seeded ext bit 8 the runtime output read-back, a software-driven line (the pcie-if doorbell channel 1 [I]), not a pad input level. So the seed, which exists for the preload path (no loader), stood in for a value the real board does not present to the loader.

- [I] The real camera boots the CP through this push (the Backup selects the CP-push boot), so at loader time P18.8 reads 0 on the real board. The pad level of an undriven AP output is board wiring [U]; 0 is the value consistent with the observed camera behaviour [A].

Verdict on the skip: the loader's skip of steps 15 and 16 is caused by a model value (the seeded level), not by the loader's own choice. This refutes F32-H6 as stated (E6700025 section 5 and the frontier row); the ring-header suppression `[+8]` = 1 is not covered by this record and stays [U].

## 2 The model change (plan N) [O] in code, [A] in values

- Option `gpio-rom-reset`, default on, `=off` restores today's behaviour (emulators `aa13dd8`; prism-research `6498e6b` classifies it in `tests/test_a6700_default_on.py`). Prerequisite `gpio-seed-live` (inert without it).
- (a) Pad input level, on both boot paths (board wiring): `ext = (seed_ext & ~seed_dir) | ext_reset`. Only pins that were inputs in the live snapshot keep their observed level [O runtime, I power-on]. The seven pins that change, each labelled in the code: P18.8 to 0 [I, from the CP-push argument]; P5.4, P5.7, P7.7, P11.1, P18.0, P18.11 to 0 [A, undriven output pads, board level unknown]. Port 18 ext becomes `0x07A` with reset bit 6. Port 17 ext stays unseeded.
- (b) Register state the loader programs (DIR, INEN, PORTSEL, WDATA): only where the loader runs (`ap_rom_boot`), dir, ien, func and out are 0 (hardware reset). The preload path keeps the seeded dir, ien and out. This also drops the port-17 WDATA output seed (pins 0, 6, 13, edge-marked GIC lines) on the ROM path; the loader and kernel drive them.
- Observability: once per pin, a guest RDATA read of a changed pin while its DIR is 0 is logged as `gpio-rom-reset [A] pad level read`.

Result [O]: run `p-gates` (emulators `aa13dd8`, launcher with `ap-bootmode` `0x171`, budget 3.031 s, AP stop `budget`). The loader now runs steps 15 and 16 and stalls in the step-16 DOWNLOAD gate: `step16` gate hit at `0xFE0505A8`, register dump `PC=0xFE06208C` with `X01=0xFE0A3FF0` (the CP download address). The CP SPI0 count stays at its boot value (`cp` tx 1, rx 4). The kernel log is empty (`all-zero`). The next blocker is therefore the bootmode gate in section 3.

## 3 The bootmode gate (plan O) [O] static, [I] for the bit meaning

- The DOWNLOAD gate `0xFE062068` (wait loop `0xFE0627BC`, no timeout) needs AP SCU `0xF1388F10` bit 5 = 1 and bit 6 = 0 before the loader sends the DOWNLOAD (`0xFE061940`).
- Readers of `+0xF10` in the whole eSRAM loader, the A7IV Mira BootROM, the Cetus ROM, the kernel image and the GPL tree (updater ELFs): bit 6 has exactly one reader, this gate, which needs 0. Bit 5 = 0 is the `SEQ_E:Detect Cetus error request` / Mira ROM error path (so 1 is OK). Bits 0-4 and 7 are read by the ROM and unchanged by this record.
- The launcher passed `ap-bootmode = 0x171`, which is the live post-boot SCU read (E6700012, `mmio_scu_f1388000.bin`, camera running Linux with the CP released). The model holds `+0xF10` constant.
- [I] Bit 6 is a CP status line that is 1 while the CP runs its firmware and 0 while it sits in its ROM monitor. Its name and wiring are [U].
- Change (prism-research commit `4c72b756d`, `tools/research/a6700.py` `rom_props`): `ap-bootmode` `0x171` becomes `0x131` (bit 6 clear) with a code comment. [A] The CP is in its ROM monitor at loader time and the only reader needs 0. Not modelled: bit 6 rising when the CP leaves the monitor; no reader after the gate exists in any image checked.

Result [O]: run `q-gates` (emulators `aa13dd8`, `ap-bootmode=0x131`; `ap.log` reads `BOOTMODE +0xF10 reads 0x00000131`; budget 3.070 s, AP stop `budget`). Its pair `p-gates` (same build, `ap-bootmode=0x171`, `ap.log` reads `0x00000171`) stalls at the gate (section 2). The SPI0 counts grow from the boot values: AP tx 25,625 / rx 25,622, CP tx 25,622 / rx 25,625. The DOWNLOAD crosses the link and the CP leaves its ROM monitor. The kernel log is still empty (`all-zero`) at 3.07 s: the kernel does not start in this state (E6700029).

## 4 What the loader pushes [O] (from the N+O runs)

- DOWNLOAD size `0x9F40` to CP `0xFE0A3FF0`, entry `0xFE0A4000`. The CP leaves the Cetus ROM (`Cetus BootROM Ver.01.01 Nov 7 2018`) and runs `MINI Loader Ver.00.02 (Feb 10 2022 22:54:31)`. The CP entry gate `cp_ml_entry` hits at `0xFE0A4000` (run `t-cpexc`, file `cp-gates.log`; see E6700029).

## 5 Claims and frontier

- Map claim C6700027 (section 1 and 2): the loader's CP-push skip comes from a seeded P18.8 level; the fix is default-on `gpio-rom-reset`, with the six [A] pads labelled.
- Map claim C6700028 (section 3): the DOWNLOAD gate reads SCU bit 6 with one reader; the launcher's bootmode value `0x131` is [A] for that bit.
- Frontier F32: F32-H6 refuted (the skip is a model fault, section 1); F32-H10 supported (old-state stall = CP never booted, cited with E6700026).

## 6 Limits

- [A] pad levels of the six non-P18.8 pins and the `0x131` bit 6 value.
- [U] whether bit 6 rises on the camera when the CP leaves its monitor.
- [U] the ring-header suppression `[+8]` = 1.

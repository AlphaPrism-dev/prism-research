# E6700045 - ILCE-6700 CP STP block (7 units) and CamCore channel 2 / LUT pages (plan AJ)

**Date:** 2026-12-16 (session) · **Round:** E6700045 · **Type:** static decode (no run in this record), device models (default on, `cp-stp` and `cp-camcore`) and the plan for the next stop. Follows E6700044. Emulators commit `fc4aca5c53d0050b3506579e1bd5c61ce1efeb6d` (`hw/arm/sony-a6700-cp.c`, `a6700_options.json`). Build `BUILD_ID=fc4aca5c53d0-dfcc4ae6` (section 6). No power-on run was made for this record; acceptance is pending.

Labels: [O] observed (disassembly, table value in the CP image, run log line), [I] inferred, [A] assumed, [U] unknown, [W] upstream lead. The static decode was done on `cpapp-b.bin` (VA = file offset + 0x108000, Thumb-2) and the run log `ai2-look/cp.log` lines 978-1048; tool use: `a6700_refs`, `a6700_disasm`, `cpmap_query`, and byte scans of the image. `knowledge_map query` had no entry for any of the addresses below, and `cpmap_query` reported no static site for F4430000, F4431000 and F3617000.

Runs that led to this plan: `ai2-acc` (default, stop `UNMAPPED write 0xf4431028 val=0xffff00ef pc=0x00b8d966`) and `ai2-look` (mmio-stop=off, 5 s): F4430/F4431, F3610108, F3615CA8 and the F3617000 table writes 0xFC01.. appear in the log.

Note on the unmapped log [I]: the stop log prints each address once, so a missing line means "already logged at this address", not "no access".

## 1 Goal [O]

The CP passes `boot_init_stp` (ctor 0xB8EEDC) and the Init_PQD default-look writes (0xAB3D9C) on the real path, with both blocks modelled as whole devices.

## 2 New family `cp-stp` (STP engine, 7 units) [O] [I]

- [O] Base table at VA 0x119E5A0: units at `0xF4030000 + n*0x100000`, n = 0..6 (`F4030000, F4130000, F4230000, F4330000, F4430000, F4530000, F4630000`).
- [O] Every driver accessor loads `base = table[unit]`. The driver is the PBL "STP" engine (`[STP_ERROR]`, `[STP_BOOT]: boot_init_stp` at 0x53C6EC, `pbl_stp_*`, `acl_stp_*` HAL at 0xB8D6xx..0xB8F0xx); exact function [U].
- [O] The ctor 0xB8EEDC drives **unit 4 only** (hard-coded `movs r0,#4` at 0xB8EEA6, 0xB8ECE2, 0xB8EF14), so F4430000 is the boot-path unit. Units 0..3 and 5..6 are reached only through runtime paths (`pbl_stp_start` masks, 0x53D0D6..0x53D0F0 [I]).
- [O] Each unit: one 0x2000 storage window (highest offset used by the driver: +0x141C; offsets from the accessors 0xB8D6xx..0xB8DB30).
- [O] Boot-path register accesses (all in ctor 0xB8EEDC, all word, in log order): +0x1028 write 0xFFFF00EF (PC 0xB8D966, the first stop); RMW reads at +0x10, +0x14, +0x18, +0x20 (pcs 0xB8D74E, 0xB8D782, 0xB8D7A0, 0xB8D7D4, the read halves of bit setters that only mask the value); plain stores at +0x0C (0x0003000B), +0x04 (0x0B), +0x08 (0x0003000B) and read-back of +0x08; then the IRQ enable 0x86..0x89. No read of +0x1000, +0x1400 or +0x1404 happens on the boot path.
- [I] Plain 32-bit storage, reset 0, except +0x1000 (ACL_STP_REG_READY, polled == 1 by 0x53B888 before any job, runtime only) which resets to 1.
- [I] +0x1028 (interrupt factor) and +0x102C (ack/enable): plain storage. No IRQ source is modelled. INTIDs 0x86..0x89 (GIC inputs 102..105 [I]) are enabled at boot only; no boot-path wait on them is known.
- [U] +0x1400/+0x1404 bit 0 polls are runtime only; plain storage (sense unknown), refused as a model.
- Only unit 4 is touched on the boot path [O]. The other six units are mapped because they are the same device (whole-device rule), not because of a predicted stop.

## 3 `cp_camcore_pages` additions (existing family `cp-camcore`) [O] [I]

- CAM2 (channel 2) from the base derivation at 0x788DEC and 0x78967C [O bases, I naming]:
  - L0 F3610000, F3612000, F3613000, F3614000, F3615000, F3616000 (the sub-page set of CAM0/CAM1 L0). F3610000 (+0x108) and F3615000 (+0x5C04/+0x5CA8) are touched by Init_PQD at boot [O]; the rest [I].
  - L1 F3A20000, F3A23000, F3A2C000; L2 F3A30000, F3A33000, F3A37000, F3A39000, F3A3A000, F3A3B000 (parity with CAM1: L1 = L0 + 0x410000, L2 = L0 + 0x420000) [I].
  - `cp_camcore_written`: F3A30810 is added to the +0x810 start/busy clear (bits 0 and 16), parity with the other L2 groups [I].
- LUT page +0x7000 (512-word table, copy loop 0xAB4A16, `ldrh` source, `str` destination, 512 words) for all four L0 units: F3417000, F3517000, F3617000, F3C17000. Written at boot for ch2 and ch3 [O] (dst fp+0x7000 from 0xAB5B72, sl+0x7000 from 0xAB5B82); ch0/ch1 have the same layout (address calculation 0x77B09A) [I]. The +0x8000 pages are address-only and not mapped.
- The table data [O: bytes at VA 0x00ED7604, 1 KiB]: 512 signed 16-bit samples, v[k] = -1023*cos(2*pi*k/512) rounded (v[0] = 0xFC01, v[128] = 0, v[256] = +1023). Interpretation as a rotation lookup [I].
- `CP_CAMCORE_PAGES` grows from 45 to 64 (45 + 6 + 3 + 6 + 4).

## 4 Overlap check (before adding) [O]

Done on `hw/arm/sony-a6700-cp.c` (every `cp_create_regs` base and size, the base defines and arrays, and every F3/F4 literal) and on `hw/arm/sony-a6700.c` (the AP machine, F3/F4 literals only).

- The seven STP windows F4030000..F4031FFF, F4130000, F4230000, F4330000, F4430000, F4530000, F4630000 (0x2000 each): no existing region overlaps. The nearest CP regions are F40A0000 (G3 TDL page, outside every window), F42A0000 (VPH) and F4800000 (cp-hs).
- The new CAM2 and LUT pages (F3610000..F3617000, F3A20000..F3A3B000, F3417000, F3517000, F3C17000): no existing region. F3A2E000, F3A2F000 and F3A58000 are the AIF pages of cp-tdlaif-ports and are not touched; no page was widened.
- The AP machine has F3090000 (GPE), F3190000 (GPE 1) and F3402000 (SYSV clock, opt-in). None of these is in the new ranges.
- Result: no overlap found, so nothing was resolved by hand.

## 5 Tests and constraints

- Emulator unit suite `python3 -m unittest discover -s emulators/qemu-a6700/tests` (run from the emulators checkout root, before the commit): Ran 140 tests, OK (skipped=10). `options_manifest.py --check` passes after the regeneration of `a6700_options.json` (one entry: `cp-stp`, group model, type bool).
- `cp-stp` and `cp-camcore` are file-scope state with a QOM bool property each (layout-neutral, E9771 rule); the seven `cp-stp` windows are new snapshot blobs, as the cp-camcore pages were.
- No new tests (plain storage, no logic).

## 6 Build [O]

`sh emulators/qemu-a6700/a6700-build` from the emulators checkout root, built from commit `fc4aca5c53d0` (the build refuses a dirty tree and compiles from `git archive HEAD`). Exit 0, `BUILD_ID=fc4aca5c53d0-dfcc4ae6`. The only warning is the pre-existing `%u` format in the standin-wake code (`sony-a6700-cp.c` line 10511, noted in E6700044). `a6700-layout-src check-source --tree emulators/qemu-a6700 --base fc4aca5c53d0^`: "layout-neutral by these checks (no struct, qdev property or VMSTATE entry changed)". The four older pinned rungs without `layout-rebind.json` are not checkable here (build log, unchanged state).

## 7 Acceptance and the next stop

- Acceptance (one default power-on, budget 5 s, about 30 s wall): run `aj-acc` (section 9). Pass criterion met: no stop at F443xxxx, F361xxxx or F3C17xxx. The next stop is `UNMAPPED write 0xf48a3c14 val=0x1 pc=0x00b46c5c` (the F48A block, E6700046).
- Expected [I]: the STP ctor 0xB8EEDC returns, the PQD default-look copy at 0xAB4A16 completes for ch2 and ch3, and the CP proceeds to the next boot-init stage (0x66DF42).

## 8 Refused

- IRQ generation for STP, any +0x1400/+0x1404 behaviour, the +0x102C W1C semantics: no evidence that the boot path depends on them.
- Mapping the +0x8000 pages.

## 9 Acceptance (2026-12-16)

- [O] Default run `aj-acc` (build `fc4aca5c53d0-dfcc4ae6`, 27 s wall): the CP passes STP (F443xxxx) and the PQD and CAM2 pages (no stop at F443, F361 or F3C17), reaches BOOT_RDY, and stops at `UNMAPPED write 0xf48a3c14 val=0x1 pc=0x00b46c5c`. The F48A block is the next blocker; section 2 of E6700046 models it. Whether the STP ctor's next boot-init stage (0x66DF42) runs is not checked here [U].
- [O] Diagnostic run `aj-look` (mmio-stop=off, 5 s, not an observer-free stop claim): the Adam loader is written, the four security words pass, boot 1, and two PHY training runs complete (E6700046 labels them 1D and 2D [I]). The run then hangs in the DDRC poll at 0x0FEC1404 (`0x03207800`, r4 = 1). That poll is handled by E6700046 (the DFI init handshake rule).

## Deviations from the plan [O]

- The record id is E6700045 (`knowledge_map next-ids`).
- The `cp-stp` seed of `+0x1000` is set on each created window in the machine init (the same reset-seed pattern as the DDRC word +0x2CC in `cp_create_regs`). The seed holds after a system reset because no reset path clears CpRegs storage (`cp_reset` only sets the PC).
- The existing `cp-camcore` descriptions (`=45` in the source comment and in the property text) were updated to 64 pages with the CAM2 and LUT pages; the C35 model file and the index row follow.
- The Adam and the other planned runs are not part of this record.

## Records

- E6700044 (the Adam loader devices, whose acceptance note is in that record's section 8).
- E6700040 (the CamCore family, where `cp-camcore` was introduced).

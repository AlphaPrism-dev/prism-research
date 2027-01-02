# E6700014 - CP live MMU map of the ILCE-6700 (short-descriptor, TTBCR 0, L1 at 0x01AD4000, one executable run, Device table pages, MMIO windows), the second bare-metal image at 0x01097000 with its own L1 at 0x010A3000, the third table at 0x13C58000, and the CP DRAM extent (first GiB observed, 2 GiB inferred)

**Date:** 2026-12-13 · **Round:** E6700014 · **Type:** live CP RAM dump analysis (offline, 1 GiB CP RAM image and the CP firmware image); no write to the camera, no new run.

Labels: [O] observed in a raw dump or firmware file (path given), [I] inferred, [A] chosen or assumed, [U] unknown, [O-neg] searched and absent.

Source notes: `artifacts/a6700-boot/analysis/notes/wifi-shell-20261213/CP_FINDINGS.md` (sections 1 to 3, 10), `cp_mmu_live.md` and `.json`, `cp_mmu_contexts.md` and `.json`, `CP_DOC_CONTRADICTIONS.md` (A1, A2, A3, B3, B5, C2, C4, D2).

## 1 Inputs

| Input | Path (relative to prism-research) | Identity |
|---|---|---|
| CP RAM by CP VA, 1 GiB | `artifacts/dumps/a6700-ram-20261213/cp_ram_va0_1GiB.bin` | sha256 4ac3e3d37b66b2a993a46c2fc903ad479b099421c7446c9dac5de1e57e888a37; file offset equals CP address |
| CP RAM by CP VA, 512 MiB | `artifacts/dumps/a6700-ram-20261213/cp_ram_va0_512MiB.bin` | sha256 90f8947f18bc82c9dcf4784c7103e8fb1381a6191f936bd8c2f30fc7bf234405 |
| CP firmware | `artifacts/a6700-boot/cp-fw/cpapp-b.bin` (live copy `artifacts/dumps/a6700-ram-20261213/live_files/cp/cpapp-b.bin`) | 17,892,024 B, sha256 61b7fe5c0ce227ea865d799b81fe77ae359b7c5dcd39d13c9c2241d9cad23559; link base 0x00108000, file offset = CP address - 0x108000 |
| CP snapshots | `artifacts/dumps/a6700-hwinv-20261213/st_base_S/cp_01090000.bin`, `st_s1_menu/cp_01090000.bin`, `st_s2_play/cp_01090000.bin`, `hung/st_s9_hung/cp_01090000.bin` (and the 0x011D0000 set) | sha256 listed in `DATA_INDEX.md` section 7 |

## 2 Translation regime

[O] Short-descriptor tables only. `cpapp-b.bin` writes TTBCR = 0 once (0x108328), so N = 0 and TTBR0 only. No LPAE, no TTBR1, no 64-bit TTBR, no MPU. [O] The firmware never reads MIDR or ID_MMFR0..3; the core type is [U] (the emulator's Cortex-A15 choice is not checked against hardware).

[O] DACR = 0x55 (domains 0 to 3 Client, 4 to 15 no access), set from a literal at 0x108324..0x108338. Live domain use in the main table is domain 0 only.

## 3 Main L1 table at 0x01AD4000

[O] `*(0x00108F1C)` = 0x01AD4000; the firmware loads that word into TTBR0. The table is 16 KiB (4096 entries). Census: 4077 sections, 8 coarse-table pointers, 11 faults.

[O] Entry 0 = 0x01AD9C01 (coarse table at 0x01AD9C00). Entry 1 = 0x01AD8011, a coarse-table pointer to 0x01AD8000. The notes give entry 2 as a section for 0x00200000, but the recorded value (0x0218C0E) is not a valid section word, so entry 2 is not cited here [U].

[O] Correction of an earlier claim: the older `cp_mmu_live.md` section 1 reads entry 1 as "a section for 0x00100000 plus an F1xxxxxx run" and calls the hit at 0x01AD4000 a found exactly-one scan. Entry 1 is a coarse pointer, so the 0x00100000 region is page-mapped. The 0x00100000 + 0x8000 mapping is small pages through the coarse table at 0x01AD8000. The scan that found 0x01AD4000 required a run of at least 32 consecutive 1 MiB section entries; that requirement does not hold for the main table's entry 1. (`CP_DOC_CONTRADICTIONS` A3.)

[O] Table pages are Device-mapped (0x01AD4000 +0xC000, Device, RW, XN). The firmware does not fetch or write them as ordinary RAM.

## 4 Permissions and executable range

[O] Only one run is executable: 0x00128000 + 0xAEB000 (code, RO, XN = 0). Every other mapping is XN = 1.

[O] The only user-writable run is the Strongly-ordered shared/DMA buffer 0x01B28000 + 0xD8000 (RW/RW).

[O] Code identity: the live image equals `cpapp-b.bin` except for data. Of 4369 page slots (4368 full pages plus a 1,496-byte tail), 103 differ, with 33,149 differing bytes. No page in the executable range 0x00128000..0x00C12FFF differs. Changed data examples: the table at 0x108D94 (file 0, live 1, filled at boot) and the TTBR variable at 0x108F1C.

[O] Stacks: 0x01AE1000..0x01B28000 with guard pages. Unmapped: 0x00000000..0x000BFFFF, the page-table area and the stack guard gaps (0x01AE0000..0x01AE1000 and the 4 KiB after each stack page).

## 5 DRAM-backed and MMIO windows

[O] The main table maps every address from 0x00100000 up to about 0x40000000 with runs of WB, NC and Device attributes. The DRAM-backed runs include 0x10000000..0x1B7FFFFF (WB, live). Higher windows: WB at 0x40000000 + 0x40000000, NC at 0x80000000 + 0x40000000, plus 0xC0000000, 0xC8000000, 0xD0000000 (RO Device), 0xD4000000 and 0xF6000000..0xFFFFFFFF. Full list: `cp_mmu_live.md` section 2 and `cp_mmu_live.json`.

[O] Peripheral bases used by the second image: F4830000 (FRC0), F5A02000 and F5A03000, F5800000, F13A1000, F13A8000, F13AA000, F8100000..F8400000, FFFF0000 (bootrom). [O] MTG/VPH window F5410000 region, per `cp_live_dynamics.md`.

## 6 Second bare-metal image at 0x01097000

[O] Image at 0x01097000..0x010B2000 (108 KiB, 110,592 bytes), file offset 0xF8F000 (= 0x01097000 - 0x108000). It starts with an ARM exception vector table (`b reset`, then seven `ldr pc,[pc,#0x68]`), followed by reset code at 0x01097090 that masks IRQ/FIQ, sets six banked stacks, clears bss, fills the stack with 0xCACACACA, calls the MMU setter, and enters a run loop. The vector table in RAM equals the file (0 differing bytes in the first 0x100).

[O] Residency: live RAM and the file agree on 108,532 of 110,592 bytes (98.1%). The 2,060 differing bytes sit in 0x010A95A0..0x010B1ED9, the live variable area of the main firmware (for example the 30 Hz counter at 0x010A95A0).

Corrections of earlier notes (`CP_DOC_CONTRADICTIONS` A1 and A2): the older notes said the blob had 0 differing bytes and was not resident, and gave its file offset as 0xF9C000. Both are wrong. 0xF9C000 is the 0x010A4000 structure, not the blob.

[O] Second context: L1 at 0x010A3000 (link 0xC000), four L2 pools at 0x010A7000..0x010A7FFF (link 0x10000..0x10FFF). Entry 0 is a coarse pointer to the L2 at 0x010A7000. Entries 1 onward are sections (for example 0x00100000..0xF12FFFFF Normal NC, AP 0; F3000000..F5BFFFFF Shareable Device; the rest deny-all, domain 7, AP 0). [O-neg] No supersections and no PA[39:32] bits in any of the four tables examined. The "40-bit supersection" reading is wrong. The "4 KiB-shifted view" reading is also wrong.

[O] Context switch: the main image's setter at 0x010A8000 (TTBR0 = r0, DACR = r1, sets SCTLR.M) is called from 0x01097240 with r0 = 0xC000 and r1 = 0x55. The blob therefore runs under its own table. Its code page is writable under the main table and is XN there, so it cannot run under 0x01AD4000.

[O] Other TTBR0 writers: 0x010A8000 (blob), a setter at 0x0060F358 that indexes a per-core TTBR array by MPIDR & 0xF (no caller and no array found), and 0x108334 (main). [I] 0x0060F358 is dead code or reached through a stub the scan cannot see.

[I, medium] Role of the second image: a stand-alone secondary image for a core that starts at vector 0 with the MMU off (secondary bring-up or warm resume). The main firmware parks non-zero cores in `wfe` (0x626270). [U] The consumer is not proven. No CPU-release code referring to 0x01097000 was found, apart from the layout descriptor at 0x12812C and the copy at 0x108EE0.

## 7 Third table at 0x13C58000

[I, low] A section-array context (and a second at 0x13C5C000) with VA = PA + 0x40800000. It maps VA 0x58000000..0x5A7FFFFF to PA 0x17800000..0x19FFFFFF (NC/WBWA), which matches the emulator constant CP_ADAM_NB = 0x17800000.

[O] Against this: its L2 pointer at 0x0FE18000 holds data, so the table is stale or unfinished. No firmware literal points to it. [U] Not confirmed as an ADAM context.

## 8 CP DRAM extent

[O] The first GiB is visible in the dump (0x00000000..0x3FFFFFFF). Live tables map plain WB RAM past 0x10000000, to 0x1B7FFFFF, and wider windows above it.

[O] The emulator default `cp.dram` = 256 MiB (`sony-a6700-cp.c`) does not cover 0x10000000..0x1B7FFFFF or the 0x40000000+ windows; the live map is larger than the default model.

[I, low-medium] The tomco memcfg windows sum to 2 GiB. [U] Whether 0x40000000..0x7FFFFFFF is DRAM; nothing here reads it. The 1 GiB PCIe alias (E6700013) neither confirms nor rules out a 2 GiB device.

Corrections (`CP_DOC_CONTRADICTIONS` B3, C2, C4): the model's 256 MiB and the inventory's "2 GiB" wording both need updating; the first GiB is confirmed readable and the extent above it is open.

## 9 Emulator implications

[O] `cp.memcfg4` (0xD4000000, 192 MiB) is modelled as RAM; live it is Device, XN, privileged RW. Cached accesses there are a deviation.

[O] Live-unmapped low DRAM (0x00000000..0x000BFFFF) exists as RAM in the emulator; the firmware never touches it after MMU enable, so no fault is expected.

## 10 Open items

- [U] Where CP DRAM really ends (0x3FFFFFFF, 0x7FFFFFFF or 0xBFFFFFFF).
- [U] Whether the blob at 0x01097000 is a secondary-core or warm-resume image, and which master runs it.
- [U] The consumer of the third table at 0x13C58000.
- [U] MIDR and the core type.

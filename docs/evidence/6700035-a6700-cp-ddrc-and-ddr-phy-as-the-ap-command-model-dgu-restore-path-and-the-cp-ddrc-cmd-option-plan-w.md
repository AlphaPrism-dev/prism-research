# E6700035 - ILCE-6700 CP DDRC and DDR PHY: the DGU restore path drives the same controller as the AP; the CP instance of the command model (cp-ddrc-cmd) and PHY +0x9F0 status (plan W)

**Date:** 2026-12-15 (session) · **Round:** E6700035 · **Type:** decode and contract change (emulator model, default on with `=off`). Follows E6700034. Frontier F32. No run in this record: the power-on gate runs are the coordinator's.

Labels: [O] observed in firmware bytes, decoded code or a run log (source given), [O-neg] searched and absent, [I] inferred, [A] assumed, [U] unknown.

## 1 Decode inputs [O]

- CP loader image `artifacts/firmware/a6700-2.00-decrypted/cp-data-live/nor_ldr.img` (sha256 `7113dc4e…fc09`, 0x66000 bytes). The AP pushes the same bytes to CP 0xFE040000 (E6700034 push, `push_blk` 0xFE05DA28). Layout: EXBL header; DGU.bin at 0xFE040800 (IPS-X register-script interpreter, V81.00.17); second loader entry 0xFE049000; LdrBkup 0xFE048800; MIS.bin at 0xFE080000, with the script files at +0xA00, +0xC200 and +0x13200.
- MIS script blob `artifacts/a6700-boot/cp-fw/MIS.bin` (sha256 `4cd3e9bc…550daf98`; file 0 at VA 0xFE080A00).
- Decode outputs, persisted under `artifacts/a6700-boot/analysis/notes/ddr-20261215/`: `trace_live.txt` (DGU interpreter trace of the live run, build `83388c4da7d2-ca28aa27`), `ddrc_recs.txt` (per-record decode: sub, pc, op, address, width, value, status, region), `all.s` (disassembly of the image), `scripts/` (`cpdis.py`, `scan.py`, `scan_ap.py`). Earlier contract: `artifacts/a6700-boot/analysis/notes/ddr-20261214/cp_dgu_ddr_contract.md`.

## 2 The CP sequence [O]

- Wake DDR (0xFE052E94) calls Wake DGU (0xFE05437C -> 0xFE05406C), which runs DGU(mode 0x10, each MIS file). An error gives `LDR_E:Wake DGU`, -401.
- IPS-X poll op 0x29 (0xFE042414): read, `(v & AND) | OR`, compare; timeout by counter 0xF104200C (4 ticks per us); on timeout status 0x80010600 "poll time-out", and the script continues (fail-stop off).
- With the live MIS the eFuse signature matches (MIS 0x7F8), so the restore path (sub 0x5B) runs; no retraining.
- Per channel: sub 0x20 (about 200 constant writes, +0x000 = 0xB00 .. +0x698, including +0x2C4 and +0x2C8 = 0 and +0x314..+0x348); sub 0x43 (+0x0E0..+0x14C, +0x408..+0x42C); sub 0xD (+0x318..+0x348); sub 0x5B: PHY +0x050 bit 24, bits 20:16 = 0x12; PHY +0x054 bits 13:8 = 0x24; DDRC +0x058[25:24] = 2, +0x05C[1:0] = 2; DDRC +0x000 bit 0 = 1 (START); poll DDRC +0x44C bit 4; INTACK +0x454 = 0x10.
- Four MRW per channel: WRMODE to +0x31E -> +0x314 (WRMODE 0x0280000C), +0x340 -> +0x336 (0x0280010C), saved MIS bytes -> +0x314 (0x0280000E), -> +0x336 (0x0280010E). Each: poll DDRC +0x44C bit 26 (1 s); INTACK 0x4000000; PHY +0x058[19:0] = 0xFF; PHY +0x054 bit 31; PHY +0x050[29:28] = 2; PHY +0x054[5:4] = 0; PHY +0x054 bit 0 = 1; poll PHY +0x9F0 bit 4.
- Sub 0x73 and 0x2B: SCU 0xF1388240/260 bits 1:0 clear, SCU 0xF1388244/264 = 0x10. Sub 0x58: PHY +0x054 bit 1; PHY +0x050 bit 20 clear; PHY +0x050[29:28] = 3; poll PHY +0x9F0 bit 5; then PHY +0x050[29:28] = 2.
- Poll counts in the run: PHY +0x400 bit 1 (4 times, group A); DDRC +0x44C bit 4 (4); DDRC bit 26 (16); PHY +0x9F0 bit 4 (4) and bit 5 (4).
- The AP takes the same training path (AP MIS carries sub 0x5B too). The INTACK writes of 0x10 follow each bit-4 poll in both images (`ddrc_recs.txt`, AP records 1081/1085, 1101/1102, 1121/1122; CP records 1122..1128 of the same file).

## 3 What the CP model did before this record [O]

- DDRC 0xF105A000..0xF105DFFF was plain storage with the latches (E6700034 section 2 gate: CP stop inside channel 1's polls at 0xFE04250C). Every bit-26 and every +0x9F0 poll timed out (1 s each), so the script took its poll time-out path.

## 4 Model change (emulators 2040e17, plan W.1) [I] where marked

- One DDRC command model (`hw/misc/a6700-ddr.[ch]`), instantiated per side with state per instance. The AP keeps the vmstate `a6700-ddrc-cmd` (version 2, instance A6700_DDRC_BASE >> 12, unchanged). The CP option `cp-ddrc-cmd` (default on, `=off` keeps plain storage and the latches) saves its state as the E9413 blob `a6700-cp-ddrc-cmd` (registered only when on).
- INTACK bit 4 is write-1-to-clear of DDRC+0x44C bit 4 on both sides [O: the script acknowledges with 0x10 after each bit-4 poll]. The group-D write 0x800000 stays storage.
- PHY +0x9F0 (both sides, gated by the side's ddrc-cmd) [I]: bit 4 is latched by a write of 1 to PHY +0x054 bit 0 and stays set until PHY reset [A]; bit 5 is 1 while PHY +0x050[29:28] == 3. The write order is [O] (the script writes the value, then polls); the real event is [U].
- The SREF tail rule (plan R2.2) is a per-PHY flag, from each side's ddrc-cmd option.

## 5 Open [U] and gaps

- The PHY has no vmstate in this tree (`hw/misc/a6700-ddr.c` says so), so the +0x9F0 latch and the PHY storage are not saved by a snapshot. The plan W text that said "saved by the existing PHY vmstate" does not hold; a PHY snapshot is a layout change and is not part of plan W.
- The power-on gate run of plan W (Wake DDR passes, PCIe Clear Sig, Notify 2ndReady 0xFE05269C, next CP stop), the `cp-ddrc-cmd=off` control and the AP icount comparison are not in this record; the coordinator runs them.
- Whether the real device raises PHY +0x9F0 bit 5 from +0x050[29:28] or from another event is [U].

# E6700020 - ILCE-6700 ROM path, eMMC and crypt chain: HS200 CMD21 tuning, crypt-emmc output-FIFO status and the DMA330 request that drains the decrypted window (plans D, F, H)

**Date:** 2026-12-14 (session) · **Round:** E6700020 · **Type:** emulator model work with host-side power-on runs (no write to the camera, no camera access of any kind).

Labels: [O] observed in a run log or dump (run name given), [I] inferred, [A] chosen or assumed, [U] unknown, [O-neg] searched and absent, [W] upstream lead only.

Source notes: run directories under `artifacts/a6700-runs/` (`p-261214170937`, `p-261214173849`, `p-261214191054`, `p-261214200946`, `i-gates` for the ROM-path baseline, `m2-dram` for the end state). The planning notes for plans D, F and H were kept in the session scratchpad and are not durable; the commits and run directories below are the receipts.

## 1 Scope and commits

| Plan | Change | emulators | prism-research |
| --- | --- | --- | --- |
| D | eMMC SDHCI answers CMD21 (SEND_TUNING_BLOCK) under the live-part gate; Execute Tuning reads the block; launcher ring header (D.3) | `5bf7bcc` (HS200 tuning), `dc21f15` (UHS-I declared on the eMMC SDHCI) | `72a37df50` (D.3: ring read from the eSRAM dump at `0xFE20C000`) |
| F | crypt-emmc STATUS bit 18 (output FIFO empty) computed per read with the XTS model on; key words redacted from the register-write logs | `ffe4dd2` | none |
| (support) | crypt-emmc STATUS bit 1 (idle/ready) with bit 0 clear | `f4062e2` | none |
| H | crypt-emmc decrypt output drives DMA330 #1 peripheral 0 (the DMAWFP request) | `6ab7288` | none |

No new machine option was added: plan D extends the existing `emmc-live-regs` gate (the SDHCI property `a6700-tuning-read` is set with it), and plans F and H extend `crypt-emmc-xts`. Both are default-on in the sense of the 2026-12-13 rule and inert without their prerequisites.

## 2 Evidence (the failure before each change) [O]

- **Step 3 "Init eMMC", run `p-261214173849`.** The loader issued CMD0/1/2/3/9/7/8, CMD6 to EXT_CSD 179 and 183 (BUS_WIDTH = 2, 8-bit) and 185 (HS_TIMING = 0x0F, then 2 = HS200), CMD13 after each, then set HOSTCTL2 (0x3E) to 0x40 (Execute Tuning), BLKSIZE to 0x7080 (128-byte blocks), TRNMOD to 0x10 (read) and sent CMD21 (0x153A). The model had no CMD21 entry: "UNKNOWN_CMD", ILLEGAL, "timeout waiting for command response". The loader then polled NORINTSTS (0x30) for Buffer Read Ready until its timeout. The model advertised HS200 (DEVICE_TYPE 0x57 from the live `emmc-live-regs` values) but did not implement its tuning command.
- **Step 3 poll, run `p-261214170937`.** Poll `0xFE059B5C` returned -781 after about 25 M instructions; the mdma bind `0xFE056780` was never reached; step 12 "Switch Bkup" then called the device accessor `0xFE056604` with index 1, found a NULL table base and aborted.
- **Step 12 decrypt, run `p-261214191054`.** `setKey` (`0xFE05355C`) loaded the pad key (fingerprint prefix `1d1b8d30f4bc2224`, the value the notes record) and ran its self-test: CONFIG `0x30`, LENGTH `0x30`, CTRL `0x10000031` (encrypt, 48 zero bytes). The write/read loop `0xFE0536CC..0xFE0537A8` reads STATUS bit 18 after every four written words. The model forced bit 18 set, so the loader never read the output and spun (about 2e9 reads of STATUS +0x04 at PC `0xFE05B524`).
- **Step 12 DMA, run `p-261214200946`.** The step-12 read of nflasha2 LBA 0 (absolute `0xC000`) ran decrypt op #2 (unit `0x200`, tweak `0xC000`) and a DMA330 program at `0xFE06C728`: `DMAMOV SAR=0xF8000000` (the crypt window), 16 bursts of 16 bytes, `DAR=0xFE06BA00`, a two-iteration loop of `DMAWFP p0 / DMALDP / DMAST`. The check at `0xFE05A504` expects `55 AA` at +0x1FE and failed with -408 "FAT_E:PBR end mark does not match". At the time of the DMA, `0xFE06BA00` still held the self-test output (48 bytes equal to AES-XTS of the zero block under the loader key) and then zeros: the copy ran before the SDHCI had written the sector into the window. Recomputed locally from the same key and tweak, the sector decrypts to the expected FAT boot sector (`mkdosfs`, `55 AA`). The key, tweak and XTS are therefore correct [I, from the recomputation]; the ordering was the defect.
- [O] QEMU `hw/dma/pl330.c`: DMAWFP stalls while `periph_busy[periph]` is set, and that line is driven by the device's GPIO input; the reset value 0 means "requesting", so an unwired peripheral never stalls a DMAWFP.
- [O] crypt-emmc (E6700004): `cryptEmmc_pio_read` stops when STATUS bit 18 is set; `pio_write` requires bit 20. Both drivers therefore read bit 18 as "output empty" [O usage, I name].
- [O] Hygiene defect before plan F: the generic register-write log printed the values of `+0x40..+0x7C`, the key words, in clear into `ap-unimp.log`.

## 3 Model contract and changes [O] contract, [A] stand-in

- **CMD21 (plan D).** JEDEC JESD84-B51 SEND_TUNING_BLOCK: legal in transfer state while HS200 is selected (HS_TIMING[185] & 0xF == 2) and the bus width is 8-bit (BUS_WIDTH[183] == 2: a 128-byte block) or 4-bit (BUS_WIDTH == 1: 64 bytes, the SD CMD19 pattern already in `sd.c`); any other combination is illegal. The 128-byte pattern is the upstream JEDEC table (Linux `tuning_blk_pattern_8bit`), cited in the code comment. The gate is `a6700-real-geometry` (set only with `emmc-live-regs`). Ungated, the table entry stays NULL and the trace is byte-identical.
- **SDHCI tuning read (plan D, SD Host Controller 3.00).** With Execute Tuning (HOSTCTL2 bit 6) set, the controller now consumes the tuning block from the card (the data is not exposed through the buffer port), clears Execute Tuning, sets Sampling Clock Select (bit 7) and raises Buffer Read Ready if enabled. Upstream QEMU cleared and set the bits but did not read the block and raised no Buffer Read Ready [O, source read].
- **STATUS bit 18 (plan F) [A].** Output empty, computed per read when the XTS model is on: pending output is the decrypted bytes of complete units that the consumer has not yet read, counted per byte (re-reads do not count twice). Bit 18 is set when nothing is pending or no operation is active. Bypass operations keep bit 18 set [A], as before. The operation now stays alive after its last unit until its output is drained or the next CTRL write ends it.
- **Redaction (plan F).** Both crypt-emmc logs print `<key word>` for offsets `0x40..0x7C`.
- **DMA request (plan H) [I wiring].** With the XTS model on, the line of DMA330 #1 peripheral 0 (the instance and peripheral the step-12 program uses [O decode]) is asserted only while a DECRYPT operation is armed or active and its output is not yet fully ready; otherwise it rests at 0, the reset value. The loader microcode waits on p0 before it reads the window [O]; that p0 is wired to the crypt output is [I]. A window read before its unit is transformed is refused (`a6700_xts_refuse`), not logged.

## 4 Acceptance results

- Loader steps: the ROM path now passes step 3 (plan D) and step 12 (plan F and H). In the milestone run `m2-dram` (build `6ed46cfb03b2-78eb5963`, which includes these commits) the loader completes all 27 steps: `loader-log.txt` shows `eMMC Loader Ver.00.76 (Sep 20 2022 23:56:21)`, and the step table in `summary.json` lists 27 steps, with no failure record. See E6700025.
- Regression: the E3 preload heads are unchanged after each plan: `g-e3-*`, `i-e3-*`, `j-e3-*`, `k-e3-*`, `l-e3-*`, `m-e3-*` each show icount 145,053,219 (default) and 145,058,138 (`scu-seed=off`), verdict `reached`.
- The launcher ring header (plan D.3) reads `0xFE20C000..0xFE20C027`. In `m2-dram` it is `[0x00000000, 0x00000006, 0x00000001, 0x00000000, 0xFE20C068, ...]`: `[+8] = 1` is the value plan D names for a suppressed ring. The loader wrote 2 log lines (`log_lines` = 2). Why the ring is suppressed is [U]; see section 5.

## 5 Open items

- [U] The loader suppresses its own log ring (`[+8] = 1`, 2 log lines). The cause is not decoded; cheapest unlock: a trace of writes to `0xFE20C008` in `m2-dram` (no new run needed for the decode).
- [O] The kernel's eMMC driver logs "HS200 mode is not enabled in device controller" (2 lines in the `m2-dram` kernel log). The loader's CMD21 path now answers; the host-side mode switch after tuning is [U] and is the first kernel-side item of F32.
- [O] Plan H's wiring of peripheral 0 to the crypt output is [I]; it is confirmed only by the step-12 result, not by a probe on the p0 line.
- [U] The E6700020 decodes give no key bytes; the fingerprint prefix is the only key material recorded. Plan F's redaction is the rule for every future log.

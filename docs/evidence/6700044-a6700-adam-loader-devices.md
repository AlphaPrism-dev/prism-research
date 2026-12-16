# E6700044 - ILCE-6700 Adam loader devices: census of the loader, the fatal(-2) finding and the device contracts (plan AI2)

**Date:** 2026-12-16 (session) · **Round:** E6700044 · **Type:** static census, device models (default on under `adam`), and an evidence record for the next stop. Follows E6700042 and E6700043. Emulators commit `1d18512c5e3aaef078420781a99b5a075442af81` (`hw/arm/sony-a6700-cp.c`, file-scope state, no new struct field, no new qdev property, no new option). Build `BUILD_ID=1d18512c5e3a-53770225`. No power-on run was made for this record; acceptance is pending.

Labels: [O] observed in bytes, disassembly or a log (source given), [O-neg] searched and absent, [I] inferred, [A] assumed, [U] unknown, [W] upstream lead.

## 1 Method [O]

- The loader body is the file `adam_loader.bin` from file offset 0x20 (109,416 bytes, 0x1AB68), loaded at 0x0FEC0000. The header is not loaded: the body's vector literals point at 0x0FEC0040 (reset) only with the body at 0x0FEC0000, and the reset vector `ldr pc` pairs would otherwise hit the literals.
- The code is mixed ARM and Thumb-2. A recursive-descent disassembly (capstone) covers about 7.3 K instructions; the rest is data (DDR PHY training images and message tables). The listing is annotated with resolved helper calls (`calls.txt`: 988 resolved device-register accesses: 647 PHY writes, 129 PHY read-modify-writes, 67 MEMC writes, 42 RMW32, 60 W32 and 23 POLL32 among them).
- Caution [O]: the `; =0x...` comments after `movt` are wrong where the low half came from `mov`, not `movw` (for example the DMA routine at +0x1680 shows `=0x01018820` for `0x01010020`). Every address in this record was re-read from the bytes or the code, not from those comments.
- Helper calls with register arguments were resolved by reading the helper bodies: the table-driven write helper at +0x187C (`base + table[index]` with the table at 0x0FEDAE24, index 0 = 0x03200000), the poll helper at +0x1404 (loop until `(read & ~r2) == r1`, no timeout), the byte and word store helpers at +0x13A8 and +0x13DC (read-modify-write with mask).

## 2 The fatal(-2) finding and the handoff flag [O] [I]

- `main` (loader +0x5DA8) calls the GIC init, the stage log, the CRG write (+0x04D4), the SP804 timebase (+0x06CC, +0x071C), then checks `*(u32 *)0x0FE00100 == 1` at +0x5DC4..+0x5DD4. Otherwise it calls `mvn r0,#1` (= -2) and `fatal` at +0x5DD8 [O].
- `fatal` (+0x0454) writes the code to 0x0101B004 and then blinks the GPIO at 0x01013000 (+0x50 toggled) with a 1 s delay. The delay is the SP804 at 0x01000000: LOAD 0x016E3600 (24,000,000 ticks) and a poll of RIS (+0x631C). The endless poll that the earlier run stopped at (0x0FEC631C) is this blink delay, not a hardware wait [O].
- No code in the loader, in `adam_app.bin` or in the CP image writes 0x0FE00100 (no literal or table entry; [O-neg]). The word is therefore the INTROM-to-loader handoff flag, set by the boot ROM before it starts the loader [I].
- Second gate [O]: +0x09D8 requires the ADAM magic 0x4D414441 at 0x0FE0A4FC (fatal -3). The CP writes that block at G7, so the loader is started at boot request 1, after G7.

## 3 Contract of each device [O] [I] [A]

Addresses are Adam addresses. Write->poll pairs are the loader's own, cited by loader offset.

- **INTROM handoff [I, stand-in]:** boot request 1 stores 1 at SRAM 0x0FE00100 before CPU0 starts (`cp_adam_real_reg_write`). No other INTROM effect.
- **GIC (GICv2, QEMU arm_gic, revision 2, 2 CPUs, 192 INTIDs) [O] [I]:** distributor 0x01021000 and CPU interface 0x01022000 (the loader's GICD and GICC accesses). The distributor's ICFGR words at +0xC08..+0xC2C cover INTIDs 32..191 (word k covers INTIDs 16k..16k+15), so num-irq 192 is the minimum that the loader's stores cover [O]. The IPRIORITYR and ITARGETSR tables are 40 words each (+0x420.. and +0x820..). Correction to the plan: the plan cited the loop ends at +0x4BC and +0x8BC; those addresses are not GICD loop ends (+0x4BC is GPIO code). The coverage argument is the ICFGR evidence above. Each core's IRQ and FIQ and its generic-timer PPIs are wired as the CP's (`cp_adam_devices_create`).
- **SP804 timers [O] [I]:** 0x01000000 (error delay, output not connected), 0x01001000 (1 ms tick), 0x01002000 (timebase). Both clocks 48 MHz [I]. The tick loads 0xBB80 (48000) at loader +0x0548 and enables INTID 0x35 (53) through the GIC helpers at +0x05E4 (`mov r0,#0x35`, +0x1008/+0x1044). INTID 53 is ISENABLER1 bit 21 (+0x104 |= 0x200000) and ITARGETSR byte 53 (+0x834 byte 1) [census]. Only the 0x01001000 timer's output is wired (to SPI 21); the others are polled. Re-verified in this pass: the LOAD value, INTID 53 and the RIS poll stride 0x20. The timer base addresses come from a runtime table and were checked against the census only.
- **PL011 0x0100D000 [O] [I]:** IBRD 0x34, FBRD 5, LCR_H 0x60, CR 0x301 (census 4). Output goes to the CP log as `adam-uart: <line>` (new chardev type in the machine file; no launcher option).
- **Copy engine 0x0100B000 [I identity, O registers]:** +0x00 control 0x10000000; +0x10 length - 1; +0x14 source; +0x18 destination (= 0x02000000 + 2 x regaddr [O: the caller at +0x20E0 uses `lsl r0,r0,#1`]); +0x1C 0x30F00 and +0x20 0x10F00; +0x28 = 0x11100000 starts the copy (+0x1764); the busy poll is +0x30 bit 16 == 0 (+0x1778). The length is in bytes: the single caller at +0x20E0 passes `lsl r2,ip,#1`, so the count is doubled before the call [O]. The copy completes at once [A timing].
- **Storage pages (plain registers, reset 0) [O accesses, U meaning]:** 0x01005000 (CP patch list 0x01005120..0x01005660), 0x01010000 (CRG; the CP's bank register 0x01010800 and drive register 0x01010C50 are stored in the same page), 0x01013000 (GPIO +0x50, +0x60), 0x01032000 (+0x0C reads 0; the serial-config block is only used when `[r6+2]` is non-zero, which the real config is not), 0x01033000 (+0x80 request/ack), 0x03180000 (written 0xFF at +0x25EC and +0x2600 [O]), 0x031C0000 (+0x120 written at +0x1990 [O]).
  - 0x01033080 self-clears: a write stores and a read returns 0 at once. Pairs: writes at +0x1464, +0x1B14, +0x1B50, +0x1B9C, +0x1BD8, +0x1C24, +0x1C60 and polls at +0x1478, +0x1B24, +0x1B60, +0x1BAC, +0x1BE8, +0x1C34, +0x1C70 (whole word == 0) [O].
- **PHY APB 0x02000000..0x021FFFFF [I DWC]:** 16-bit registers at 2 x regaddr; the training images are stored as written (the copy engine writes them). Mailbox [O]: MicroReset D0099 (0x021A0132) written 0 at +0x3760 (sequence 9, 1, 0, 1 at +0x3748..+0x3770, and 9 again at +0x3800). The message appears when the 0 is written: D0004 (0x021A0008) bit 0 reads 0 and D0032 holds message 0x07. The loader polls bit 0 == 0 (+0x1604), reads D0032 (+0x1614) and D0034 (+0x1630), writes 0 to D0031 (+0x1648, ack), and polls bit 0 == 1 (+0x1660). Message 0x07 is a labelled stand-in for the PHY uC result [A]. D0034 is zero [U]. The 1D and 2D phases each post one message.
- **DDR RAM 0x10000000..0x1FFFFFFF [I]:** 256 MiB, the four 64 MiB banks (bank values 0..3 [O]). A QEMU RAM block, saved with the machine.
- **DDR controller 0x03200000..0x03207FFF [I uMCTL2-class]:** plain storage with three derived bits. Each rule cites its loader write->poll pairs:
  - **0x03207800 bit 0 (revision 2, fitted [I], meaning U):** bit 0 = bit 16 of the last write to 0x03207548 XOR bit 31 of 0x03207504. Pairs: 0x1AC4 writes 0x80010000 (0x7504 set at 0x1A3C) and 0x1AD8 polls 0; 0x1C8C writes 0x80000000 and 0x1CC4 polls 1; 0x2638 writes 0x80010000 (0x7504 cleared at 0x1D0C) and 0x2654 polls 1. Writes to 0x7504: 0x1A3C = 0x80000000, 0x1D0C = 0, 0x26AC = 0, 0x27A4 = 0x80000000 (after the poll) [O].
  - **0x03207760 bits 11:8 read 0 and bits 7:4 = 1 when the last write to 0x03207710 has bit 8 set and bit 9 clear, else 0 [O pairs]:** 0x1AA0 writes 0x100 and 0x1AB0 polls `&0xF0 == 0x10`; 0x1CD8 is an RMW that sets bit 9 (the value becomes 0x300) and 0x1CEC polls `&0xF0 == 0`. The poll at 0x1A14 (`&0xF00 == 0`) is satisfied by the same rule.
  - **0x03207780 bit 0 = 1 after a write to 0x03207680 [O pairs]:** 0x1A48 -> 0x1A58 and 0x1A64 -> 0x1A74 (poll `&1 == 1`).
  - **0x03207860:** plain storage, never written, so it reads its reset value 0. The poll at 0x19D4 uses `&0x3FFF3FFF == 0` (the helper inverts the mask register 0xC000C000); 0 satisfies it without a special rule (revision 2, owner decision).
  - **0x03207504 and 0x03207548 are storage** (the values above).
- **The unresolved poll at +0x1918:** it is the table-driven MEMC poll of +0x18C8, reached only from +0x2654. It adds no new address: it polls 0x03207800, as the 0x2654 row above.
- **CP side: CP RAM 0xF8000000..0xF8FFFFFF [I]:** a 16 MiB RAM region in the CP memory map (the buffer objects of the CP log: `base + 0x17FD0` zeroed at pc 0x00B4118E, memset at 0x00612988, census 6). memcfg does not list it; no other mapping covers it [O: grep of the CP machine file].

## 4 Revision history of this record's contracts [O]

- Revision 1 proposed `0x03207800 bit 0 = NOT bit 16 of the last 0x03207548 write`. The third pair (0x2638 writes 0x80010000; 0x2654 polls 1) contradicts it: the poll at 0x2654 runs only when the flag at 0x0FEDAE30 is 1, and that flag is set to 1 unconditionally at +0x1180 (called from the DDR init at +0x1310 with r0 != 0). The same written value (0x80010000) is polled as 0 at 0x1AD8. The contradiction stopped the implementation before any code was written.
- Revision 2 (XOR with bit 31 of 0x03207504) satisfies all three pairs, using the write history above. It is fitted, not derived: the meaning of the bit is [U].
- Revision 3 (E6700046, section 4): **Revision 2 is superseded.** Its premise is wrong: 0x03207504 is set at 0x27A4 before the 0x2638 write, not cleared before the poll. Pairs (a) and (c) have identical state at their polls, so no stateless rule exists. The rule is now the DFI init handshake (bit 0 reads 0 for 1 us of virtual time after a 0x03207548 write takes bit 16 from 0 to 1, reset 1).

## 5 Acceptance and the next stop

- Acceptance (one default power-on run, 5 s budget): pending. The run was not made in this session.
- Expected path [I]: the CP passes the 0xF801 fill; the loader passes the 0x0FE00100 check, the GIC, timer and UART init, PHY training 1D and 2D and DDR init, and then waits in `wfi` for boot request 2 on the 1 ms tick.
- Stops that the next run must record: an Adam access that the devices do not model (any access outside the list above stops at the catch-all with `adam: UNMAPPED`); the DDRC poll at 0x2654 if the XOR rule is wrong (it then stalls at PC 0x0FEC1398 inside the poll helper, with no timeout); G8 (adam_app.bin through the AP file service).

## 6 Deviations from the plan [O]

- The record id is E6700044, not E6700043: E6700043 is the power-on run speed record (`knowledge_map next-ids`).
- The GIC evidence is the ICFGR range (+0xC08..+0xC2C), not the loop ends the plan cited.
- The CRG page receives the CP's bank and drive writes, and the copy engine's address space is the Adam space itself.
- The DDR is a QEMU RAM block (memory_region_init_ram), saved by QEMU; the storage pages, DDRC and PHY are saved through the `cp-adam` blob instance 3.
- The 0x03207860 poll is satisfied by plain storage (reset 0), as the revision-2 text states; the launch rule "polls without a write pair stay refused" is read as applying to special rules only.

## 7 Layout and tests [O]

- `a6700-layout-src check-source --tree emulators/qemu-a6700 --base HEAD`: "layout-neutral by these checks (no struct, qdev property or VMSTATE entry changed)".
- Emulator unit suite `python3 -m unittest discover -s emulators/qemu-a6700/tests -q`: Ran 140 tests, OK (skipped=10).
- Build `a6700-build` at 1d18512: the only warning is in the standin-wake code (pre-existing, sony-a6700-cp.c `%u` with `unsigned long long`); no warning in the Adam device code.

## 8 Acceptance note (2026-12-16, after E6700045)

- Default run `ai2-acc` (build `1d18512c5e3a`): the CP passed the F801 ring buffer, then stopped at `UNMAPPED write 0xf4431028 val=0xffff00ef pc=0x00b8d966` about 0.7 ms after P8.4 and before BOOT_RDY. The stop is the STP block (unit 4 at F4430000), not the Adam devices; the next record (E6700045) models that block and the CAM2 and LUT pages of the PQD default look.
- Diagnostic run `ai2-look` (mmio-stop=off, 5 s): BOOT_RDY, RDSR, and the RDID sweep passed (ID `0x003A80C2` from delay `0x20`), but the run never reached G6 or G7.
- Adam phase-2 devices (the loader's GIC, timers, UART, copy engine, DDR and PHY) are not yet exercised in a default run: the default run stops in the CP before the loader starts. Acceptance of this record remains pending until a default run reaches the loader.

## 9 Note (2026-12-16, after E6700046)

- The revision-2 0x03207800 rule of section 3 and section 4 is superseded by E6700046 (the DFI init handshake). The XOR code is removed.
- Census corrections: (1) the PHY window is 8 MiB (0x02000000..0x027FFFFF), four 2 MiB instances selected by id bits 21:20 [O]; the mailbox and PMU are at instance 0 only. (2) The 0x14000-byte DDR memcpy from 0x0FF00000 runs when `[r6+1] != 0` (code 0x5FE8 beq 0x60C8), not when it is zero.
- Acceptance: `aj-acc` (E6700045 section 9) reached BOOT_RDY and stopped at F48A3C14; `aj-look` got as far as the 0x03207800 poll (E6700046). The default run has not yet reached G11; acceptance of this record stays pending until the Adam path of E6700046 is run.

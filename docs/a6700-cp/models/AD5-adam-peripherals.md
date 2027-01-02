# AD5 Adam GIC, timers, UART, copy engine and clock/GPIO pages

Status: model
Audit: not audited

Index: [INVENTORY.md](../INVENTORY.md), section 3. Row added on 2026-12-16 (plan AI2); the row text is in the index.

## Identity

- Side: Adam (AI unit, behind the CP).
- Block: Adam GICv2 (distributor 0x01021000, CPU interface 0x01022000), four SP804 timers (0x01000000, 0x01001000, 0x01002000, 0x01003000; E6700049), PL011 (0x0100D000), the memory-to-memory copy engine (0x0100B000), and the plain storage pages 0x01005000, 0x01010000 (CRG), 0x01013000 (GPIO), 0x01032000, 0x01033000 (request/ack word at +0x80).
- Interface (as recorded): Adam address space only. The CP reaches the CRG bank register 0x01010800 and drive register 0x01010C50 through the window, and they land in the CRG page.
- Clocks, resets and nets: the SP804 clock is 48 MHz [I]; the GIC and copy-engine timing is [A]; the pad and GPIO nets are [U].

## Status and options

- Status (as recorded): **model** from E6700044 (plan AI2). The loader's own write->poll pairs are the contract: the 1 ms tick on 0x01001000 raises INTID 53 (GIC SPI 21) and nothing else is wired to the GIC; the error-blink and timebase timers are polled only. The copy engine completes at once when +0x28 is written (length = +0x10 + 1 bytes, the caller passes count << 1). The 0x01033080 request word reads 0 after its write. The storage pages are plain storage with reset 0. E6700049 (plan AO part 2 and plan AP; emulators 71e9d93, 688998f): the SP804 timers have per-timer outputs (`timer-irq`, patch 0023); timer t of module m goes to INTID 51 + 2m + t [O census table 0xFE7AD04], so the loader's tick (module 1 timer 0) is INTID 53 and module 0 timer 1 is INTID 52; the clock is 48 MHz [A]. The generic timer runs at 12 MHz (CNTFRQ) [I]. GPIO ports 0x01005100..0x01005600 have set and clear latches. PL330 x2 at 0x01007000 (INTIDs 91/92/93) and 0x03004000 (INTIDs 142/143/144); PL022 x2 at 0x01009000 and 0x0100A000 (INTIDs 65..76), no slave attached. E6700050 (plan AQ, emulators 751acce): the GIC's EOIR write of an idle Active ID deactivates it (patch 0024; GIC property `a6700-eoir-idle-deactivates`, default false, set only by the Adam GIC). The app's tick handler 0xFE65C48 has not run in any run read [O-neg, `ar0-diag.md`].
- Options (`=off` controls; opt-in; names checked against a6700_options.json): `adam` (default on; no separate option)

## Sources audited

- None (not audited).

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |

## Code

- hw/arm/sony-a6700-cp.c: cp_adam_devices_create (GIC, SP804 x3, PL011 with cp_adam_uart_chardev, copy engine address space, storage pages), cp_adam_dma_start, cp_adam_dma_read and cp_adam_dma_write, cp_adam_page_read and cp_adam_page_write (self-clearing 0x01033080), cp_adam_sp804, CP_ADAM_GICD, CP_ADAM_TICK_INTID, CP_ADAM_DMA_BASE, CP_ADAM_UART_BASE and the storage table cp_adam_pages.

## Open

- The app's use of the four SP804 timers (all four interrupt lines are wired since E6700049) and the Adam tick after the EOIR rule (E6700050) are [U] until a run shows the tick handler running.
- `cp-aspi` (C41) replaces the PL022 at 0x01009000 with a slave and adds its DMA unit at 0x100B000 (E6700067).
- The PL011 output is a log line per completed line ("adam-uart: "); the app's use of the UART is [U].
- Adam peripherals of the app (HIF, DMA330, SPI, NPU) are not modelled; any access to them stops at the Adam catch-all.

## Records

- E9423, E6700042, E6700044, E6700049, E6700050, E6700067

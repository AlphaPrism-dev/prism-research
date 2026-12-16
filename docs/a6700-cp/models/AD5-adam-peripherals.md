# AD5 Adam GIC, timers, UART, copy engine and clock/GPIO pages

Status: model
Audit: not audited

Index: [INVENTORY.md](../INVENTORY.md), section 3. Row added on 2026-12-16 (plan AI2); the row text is in the index.

## Identity

- Side: Adam (AI unit, behind the CP).
- Block: Adam GICv2 (distributor 0x01021000, CPU interface 0x01022000), three SP804 timers (0x01000000, 0x01001000, 0x01002000), PL011 (0x0100D000), the memory-to-memory copy engine (0x0100B000), and the plain storage pages 0x01005000, 0x01010000 (CRG), 0x01013000 (GPIO), 0x01032000, 0x01033000 (request/ack word at +0x80).
- Interface (as recorded): Adam address space only. The CP reaches the CRG bank register 0x01010800 and drive register 0x01010C50 through the window, and they land in the CRG page.
- Clocks, resets and nets: the SP804 clock is 48 MHz [I]; the GIC and copy-engine timing is [A]; the pad and GPIO nets are [U].

## Status and options

- Status (as recorded): **model** from E6700044 (plan AI2). The loader's own write->poll pairs are the contract: the 1 ms tick on 0x01001000 raises INTID 53 (GIC SPI 21) and nothing else is wired to the GIC; the error-blink and timebase timers are polled only. The copy engine completes at once when +0x28 is written (length = +0x10 + 1 bytes, the caller passes count << 1). The 0x01033080 request word reads 0 after its write. The storage pages are plain storage with reset 0.
- Options (`=off` controls; opt-in; names checked against a6700_options.json): `adam` (default on; no separate option)

## Sources audited

- None (not audited).

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |

## Code

- hw/arm/sony-a6700-cp.c: cp_adam_devices_create (GIC, SP804 x3, PL011 with cp_adam_uart_chardev, copy engine address space, storage pages), cp_adam_dma_start, cp_adam_dma_read and cp_adam_dma_write, cp_adam_page_read and cp_adam_page_write (self-clearing 0x01033080), cp_adam_sp804, CP_ADAM_GICD, CP_ADAM_TICK_INTID, CP_ADAM_DMA_BASE, CP_ADAM_UART_BASE and the storage table cp_adam_pages.

## Open

- The Adam GIC and timer use by the app (phase 3) and the other two SP804 interrupt lines [U]: not connected, polled only, as the loader does.
- The PL011 output is a log line per completed line ("adam-uart: "); the app's use of the UART is [U].
- Adam peripherals of the app (HIF, DMA330, SPI, NPU) are not modelled; any access to them stops at the Adam catch-all.

## Records

- E9423, E6700042, E6700044

# A6 I2C0/1 (DesignWare)

Status: model
Audit: not audited

Index: [INVENTORY.md](../INVENTORY.md), section 1. Row text moved here unchanged on 2026-12-15 (plan S); the index keeps one compact row.

## Identity

- Side: AP (CXD90057).
- Block: I2C0/1 (DesignWare).
- Base / IRQ (as recorded): `0xF1012000` SPI 216, `0xF1013000` SPI 217.
- Clocks, resets and nets: not recorded in the old row; [U] until a stop names them.

## Status and options

- Status (as recorded): **model** (two DW_apb_i2c masters, AP-09; master completed in plan AE); users `ioexp.ko`, `indctr.ko` not decoded. The boot-path client is `usb_beets.ko` (one transfer to 0x08 on i2c0, see [X11](X11-pd-ccg.md)).
- Options (`=off` controls; default on; names checked against a6700_options.json): `i2c-designware`; `ap-ccg-hpi` (the CCG HPI target at 0x08 on i2c0, needs `i2c-designware`).

## Sources audited

- GPL driver `artifacts/sony-gpl/ilce-6700-v200/src/linux-kernel/drivers/i2c/busses/i2c-designware-core.c` (`i2c_dw_xfer_init`, `i2c_dw_xfer_msg`, `i2c_dw_isr`) and `i2c-designware-platdrv.c` [O, the contract below].
- `usb_beets.ko` (rootfs build) client decode [O, E6700038].

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |
| IC_ENABLE 0x6C: read back as written; disable flushes the RX FIFO, ends the transfer, clears TX_ABRT and the latched bits | GPL `i2c_dw_isr` returns IRQ_NONE while `readl(IC_ENABLE)` is 0 [O]; `i2c_dw_xfer_init` / `__i2c_dw_enable_and_wait` poll ENABLE_STATUS [O] | xfer_init, xfer teardown | yes | [O] driver read; [I] flush |
| DATA_CMD 0x10 write: bit 8 read, bit 9 STOP, bit 10 RESTART (on msg index > 0 with RESTART_EN); the command runs at once | `i2c_dw_xfer_msg` [O] (`cmd \| 0x100`, BIT(9) on the last byte) | xfer_msg | yes | [O] encoding; [A] no bus timing |
| DATA_CMD 0x10 read: pop RX FIFO (depth 16); empty latches RX_UNDER | `i2c_dw_read` reads RXFLR then DATA_CMD [O] | isr | yes | [I] |
| TX_ABRT 0x40 with IC_TX_ABRT_SOURCE: ABRT_7B_ADDR_NOACK (bit 0), ABRT_TXDATA_NOACK (bit 3); STOP_DET follows | `handle_tx_abort` NOACK bits [O]; DW databook [I] | isr, completion | yes | [I] source bits; [A] no other abort source |
| IC_CLR_* reads (CLR_INTR 0x40 clears every latched bit and TX_ABRT with its source; CLR_TX_ABRT reads source first) | `i2c_dw_isr` reads TX_ABRT_SOURCE before CLR_TX_ABRT [O] | isr | yes | [O] use; [I] CLR_INTR scope |
| RAW_INTR_STAT: latched bits | TX_EMPTY level (enabled), RX_FULL level (RXFLR > IC_RX_TL) | isr | yes | [O] driver masks; [I] level |
| COMP_PARAM_1 0xF4: TX/RX depth-1 in bits 23:16 and 15:8, so 0x000F0F00 gives 16/16 | `i2c-designware-platdrv.c` 278-279 (field + 1) [O] | probe | yes | [A] the live value is unknown |
| IC_STATUS 0x70: TFNF, TFE, RFNE, RFF; ACTIVITY 0 | `wait_bus_not_busy` polls ACTIVITY [O] | xfer | yes | [I] |
| Not modelled: SCL/SDA stuck-at-low recovery, slave mode, 10-bit addressing, IC_ENABLE.ABORT, bus timing and SCL counts | none | none | no | [A] |

GPL driver contract the model meets [O, GPL file above]: xfer_init disables (polls ENABLE_STATUS), writes IC_CON and IC_TAR, enables, reads CLR_INTR, writes IC_INTR_MASK = RX_FULL|TX_EMPTY|TX_ABRT|STOP_DET|SCL_STUCK. xfer_msg runs on TX_EMPTY and masks it after the last msg. The ISR completes on TX_ABRT or STOP_DET. After completion the adapter is disabled.

IC_ENABLE fix (the cause of the ad-long "irq 248: nobody cared" and the i2c0 timeouts [O, klog]): the old model stored only `enabled`, so a guest read of IC_ENABLE returned 0. The ISR then returned IRQ_NONE on every interrupt while TX_EMPTY kept the level high; the kernel disabled IRQ 248 and every later transfer timed out. IC_ENABLE now reads back as written.

Master path (plan AE): the controller owns an I2CBus. A transfer opens with `i2c_start_transfer(TAR & 0x7F, direction)`; a NACK aborts it. Writes use `i2c_send`, reads `i2c_recv` into the RX FIFO. The transfer state is kept outside `A6700I2cState` (file-scope, indexed by `base`), because the layout check treats that struct as rung identity (F-206).

## Code

- hw/arm/sony-a6700.c (AP machine): `a6700-i2c` block (about 22458-22760): master, FIFO and abort helpers `a6700_i2c_data_cmd`, `a6700_i2c_abort`, `a6700_i2c_rx_pop`; transfer state `a6700_i2c_xfer`; `a6700_create_i2c` returns the bus; the CCG HPI target is `a6700-ccg-hpi` in the same file.

## Open

- decode the users `ioexp.ko`, `indctr.ko` only if a wait shows up
- the acceptance run (plan AE) is not yet recorded: the klog must show no "nobody cared" and no "controller timed out" for f1012000 [U until run]

## Records

- E6700019
- E6700038 (plan AE: the usb_beets client decode and the master contract)

# E6700038 - ILCE-6700 AP i2c0 client usb_beets: the transfer to 0x08 (CCG HPI DEVICE_MODE read) and the DW_apb_i2c master contract (plan AE)

**Date:** 2026-12-16 (session) · **Round:** E6700038 · **Type:** decode and contract changes (emulator models, default on with `=off` controls). Follows E6700037. Build `2725f65fac75-978fa8e9` (emulators 2748355). The acceptance power-on run of plan AE is not part of this record yet.

Labels: [O] observed in a log, a run summary, bytes or decoded code (source given), [O-neg] searched and absent, [I] inferred, [A] assumed, [U] unknown.

## 1 Stop that started it [O]

- ad-long klog: `irq 248: nobody cared` (i2c_dw_isr) at 1.79 s, IRQ 248 then disabled, and `i2c0 f1012000 controller timed out` at 2.62 s and 3.66 s.
- Cause in the model [O, code read]: the a6700-i2c model stored only `enabled` for IC_ENABLE (0x6C), so a guest read returned 0. The GPL `i2c_dw_isr` (`artifacts/sony-gpl/ilce-6700-v200/src/linux-kernel/drivers/i2c/busses/i2c-designware-core.c`) returns IRQ_NONE when `readl(IC_ENABLE)` is 0. TX_EMPTY is a level and stayed high, so the line was never handled and the kernel disabled it. Every later transfer timed out.
- The model had no master: no target ACK for 0x08, no RX FIFO, no STOP_DET. Every DATA_CMD write NACKed.

## 2 Who issues the transfer [O]

- Module `usb_beets.ko` (rootfs build; call it BEETS, 114944 bytes, in `artifacts/firmware/a6700-2.00-decrypted/`). Base 0xFFFFFF8000BC2000, size 0x15000 [O, `a6700-ap-tasks --modules`]. The rootfs build has `bl i2c_transfer` at `.text+0x612c` with the next instruction at `+0x6130`. The initrd/updater copy has the call at a different offset, so the caller address 0xFFFFFF8000BC8130 selects the rootfs build [O, objdump relocations].
- Wrapper at `.text+0x60f8`: `i2c_get_adapter(0)`, `i2c_transfer`, check `n == num`, `i2c_put_adapter`. Adapter 0 is i2c0 (0xF1012000, GIC SPI 216, IRQ 248) [O].
- Two callers: the write helper (num = 1) and the read helper `read16(reg, len, mask, buf)` at `.text+0x69c8` (num = 2). The read helper builds `msgs[0] = {addr 0x08, flags 0, len 2, buf = {reg_lo, reg_hi}}` and `msgs[1] = {addr 0x08, flags I2C_M_RD, len, buf}` [O].
- The observed transfer is the DEVICE_MODE read: `read16(0x0000, 1, 1)` from `.text+0x6c58`, called from `usb_buspwric_ResumeBeetsCtrl` at `.text+0x9bc0` [I: register 0x0000 and the call site]. So msgs[1] = {0x08, read, len 1}.
- Call chain [O]: OSAL message handler -> ResumeBeetsCtrl (`.text+0x9a38`, first `msleep(200)`, requires state 2 set by InitBeetsCtrl). The message 0x858 connect-event path also reaches `.text+0x6c58` [O].
- The boot does not wait on the result [I]: on NACK or timeout the wrapper returns 0, the read returns error, the mode is 0, and resume still sets state 1 and queues its work item.

## 3 Protocol [O]

- No `i2c_driver`, no DT compatible, no client node: a raw `i2c_transfer` to a hard-coded address 0x08 on adapter 0. Strings: "USB Beets IF Driver", "BEETS_FIRMWARE_MODE = 0x%02X" [O]. The driver is a USB-PD bus-power IC driver [I].
- Addressing: 16-bit register, little-endian, then data. Reads are a 2-byte address write, then a read of n bytes [O].
- Register values are HPI-shaped [I, the Cypress HPI header names]: 0x0000 DEVICE_MODE, 0x0006 INTR (read, then W1C write-back), 0x002C, 0x0030, 0x1006, 0x1024 EVENT_MASK (len 4), 0x1043/0x1044/0x104A, 0x1404, 0x1800, 0x0200 (len 4).
- DEVICE_MODE read result [O]: `v = byte & 3`. v <= 2 is logged and returned. v == 3 logs an error and is treated as 0. A read failure logs an error and gives mode 0. No branch needs a particular mode; FW1 and FW2 are the normal cases [I].

## 4 Shared chip with Darwin's CCG? [O, I, U]

- Darwin's CCG (`docs/evidence/6700036-*.md`, X11) is at 0x08 with the same HPI semantics: INTR 0x0006 W1C, DEVICE_MODE 0x0000 with `& 3`, EVENT_MASK 0x1024.
- 0x08 is the HPI address when the CCG I2C_CFG strap floats [O, `cy_hpi_defines_default.h`].
- Whether the AP and Darwin talk to the same chip is [U]. The AP has its own INT line (Backup-defined GPIO, not Darwin's P06). The AP i2c0 and Darwin's MFS3 bus are separate controllers. The AP model is therefore a separate instance (`ap-ccg-hpi`), labelled as such.
- The only other i2c0 client in the rootfs set is `usb_portMonitor.ko` (addr 0x30, one msg, DP/DM switch). It is not on the boot path [O].

## 5 Contract the model meets (GPL driver) [O]

- `i2c_dw_xfer_init`: disable (poll ENABLE_STATUS), write IC_CON and IC_TAR, enable, read CLR_INTR, write IC_INTR_MASK = RX_FULL | TX_EMPTY | TX_ABRT | STOP_DET | SCL_STUCK (0x4000).
- `i2c_dw_xfer_msg` (on TX_EMPTY): DATA_CMD write with bit 8 = read, bit 9 = STOP on the last byte of the last message, bit 10 = RESTART when RESTART_EN and msg index > 0. Limits from TXFLR and RXFLR. Masks TX_EMPTY after the last message.
- `i2c_dw_isr`: needs IC_ENABLE != 0. Clears by CLR_* reads, reads TX_ABRT_SOURCE before CLR_TX_ABRT. On RX_FULL reads RXFLR then DATA_CMD per byte. TX_ABRT or STOP_DET completes the transfer.
- `i2c_dw_platdrv`: FIFO depth = COMP_PARAM_1 field + 1 (TX bits 23:16, RX bits 15:8) [O, `i2c-designware-platdrv.c` 278-279].
- After completion the adapter is disabled (polled). `wait_bus_not_busy` polls IC_STATUS bit 0.

## 6 Model changes (plan AE, emulators 2748355) [A where marked]

- a6700-i2c master: IC_ENABLE reads back as written; disable ends the transfer, flushes RX and clears the latched bits and TX_ABRT. DATA_CMD runs read, write, STOP and RESTART at once (bus timing and SCL counts not modelled [A]). RX FIFO of 16. Address NACK gives TX_ABRT with ABRT_7B_ADDR_NOACK; data NACK gives ABRT_TXDATA_NOACK; both latch STOP_DET. RAW_INTR_STAT = latched | TX_EMPTY (enabled) | RX_FULL (RXFLR > IC_RX_TL). IC_STATUS from the RX count. COMP_PARAM_1 = 0x000F0F00 (16/16) [A].
- `ap-ccg-hpi` (`a6700-ccg-hpi`, I2C slave at i2c0 0x08): HPI semantics of the Darwin model. DEVICE_MODE 0x0000 = 0x01 (FW1) [A]; everything else 0; INTR stays 0 (the AP INT pin is not decoded [U]). Default on; `=off` leaves 0x08 unpopulated.
- Darwin's CCG DEVICE_MODE reset changes from 0 to 0x01 [A] (one line).

## 7 Acceptance run ae-accept (2026-12-16) [O]

- Run `artifacts/a6700-runs/ae-accept`: build 1ba448246499-7e25b641 (emulators 2748355 + manifest d645b0a), ROM-only power-on, budget 5 s (AP guest 5.08 s), stop=budget, wall 426 s. AP-only log-only pc_gate_trace gates on `i2c_transfer`, `i2c_dw_xfer` and usb_beets +0x6130.
- Three i2c0 transfers, all from usb_beets (x30 = 0xFFFFFF8000BC8130), all to 0x08, all complete:
  1. num 2, msgs[0] {0x08, write, len 2} = DEVICE_MODE read: returns 2 (x0 == x20 == 2).
  2. num 2, msgs[0] {0x08, write, len 2}: returns 2.
  3. num 1, msgs[0] {0x08, write, len 6} (16-bit register + 4 data bytes): returns 1.
- klog (156 lines, last `Restarting tasks ... done.` at 1.583 s): no `irq 248: nobody cared`, no `controller timed out`. Against ad-long the only difference is these 10 lines gone.
- So the second ad-long timeout (3.66 s) was a later usb_beets transfer that failed only because IRQ 248 had been disabled; no other i2c0 client ran.
- At the stop all four AP CPUs are at cpu_do_idle+8 (0xFFFFFF8008097988, after `wfi`).

## 8 Open

- DEVICE_MODE value 0x01 and the same-chip question are [A] and [U].

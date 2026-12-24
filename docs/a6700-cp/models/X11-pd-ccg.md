# X11 USB-PD controller at 0x08 (Cypress/Infineon CCGx over HPI)

Status: model
Audit: partial

Index: [INVENTORY.md](../INVENTORY.md), section 4. Added 2026-12-16 (plan Z.2 item 4, R2 and the Z.0 CCG result; emulators commit 097a57f). Before plan Z the 0x08 device had no model: a NACK was retried 10 times and then logged by the firmware (decode in the E6700036 notes, `artifacts/a6700-boot/analysis/notes/e6700036/`).

## Identity

- Side: Aux MCU or module (one device on the Darwin I2C bus, [X7](X7-darwin-i2c-bus.md)).
- Block: USB-PD controller at 7-bit address 0x08, a Cypress/Infineon EZ-PD CCGx with the host processor interface (HPI) [I]. Firmware strings "Be RX/TX Error", "Be EventMask", "PD 0x%02x", "BCS 0x%02x" [O].
- Vendor documents: the Infineon hpi headers at commit d6da831 (`artifacts/upstream/infineon-cypress/hpi-lib-src/`, `cy_hpi_defines.h`, `cy_hpi_defines_default.h`) and the CCGx Host SDK API guide and user guide (`artifacts/upstream/infineon-cypress/`, SOURCES.txt). The register map is from `cy_hpi_defines.h` [I].
- Interrupt: the HPI INT pin goes to Darwin P06 (port 0 pin 6), active low, polled and not an EXTI line [O: task 0x19348 reads the PDIR bit for P06; the boot loop 0x19AC8 exits when P06 is high; P06 is not in the EXTI table 0x39240].
- Board: no USB partner attached [A].

## Status and options

- Status: **model**.
- Options: `darwin-pd-ccg` [model], default on. `=off` makes 0x08 absent (NACK and one log line). It needs `darwin-mfs-fm3` and `darwin-mfs3-i2c` on (plan R4).
- AP instance (plan AE, emulators commit 2725f65): `ap-ccg-hpi` [model], default on. A separate HPI target at 0x08 on the AP's i2c0 (`i2c-designware`), `=off` leaves 0x08 unpopulated (NACK). It needs `i2c-designware` on.

## AP instance (plan AE)

- Client [O, E6700038]: `usb_beets.ko` (rootfs) on resume does one `i2c_transfer` on adapter 0: write `00 00` to 0x08, then read 1 byte (DEVICE_MODE 0x0000). The value is `byte & 3`; 0..2 are accepted, 3 is coerced to 0, NACK logs and continues with mode 0. Boot does not wait on it [I].
- Same HPI semantics as the Darwin model: 16-bit address, low byte first; the address count resets on START_SEND; reads use the current address; both auto-increment. Read-only set identical to `dw_ccg_ro`; INTR 0x0006 write-1-to-clear.
- Reset: DEVICE_MODE 0x0000 = 0x01 (FW1) [A]: the driver accepts 0..2 and the value is not in any capture; FW1 vs FW2 [U]. Everything else 0. INTR stays 0: the AP's INT pin (Backup 0xF908AF/B0) is not decoded [U] and not wired.
- Darwin's DEVICE_MODE reset changes from 0 to the same 0x01 [A] (one line; the Darwin boot path does not read it [O, Z3]).
- Same chip as Darwin's CCG or a second one: [U]. The AP runs in its own QEMU process, so this is a separate instance with its own register file.
- Not on i2c1; nothing at 0x30 (usb_portMonitor is not on the boot path).
- Code: `hw/arm/sony-a6700.c` `a6700-ccg-hpi` (`TYPE_A6700_CCG_HPI`, after the `a6700-i2c` block).

## Sources audited

Checked items (the audit as a whole is not complete):

- Firmware [O, facts section 4 and Z3]: read 0x1936E (register address, repeated START, up to 10 attempts); write 0x19410 (10 attempts); interrupt service 0x19B0C and 0x19B96 (read INTR 0x0006, read RESPONSE 0x007E or event data 0x1400, write the handled bits back to 0x0006); response decode 0x19C10 (code 0x80 = RESET_COMPLETE: write EVENT_MASK 0x1024 with the bytes at [0x197B4]); the poll task 0x19348 on P06; the boot loop 0x19AC8 (called at 0xA740; it leaves when P06 is high); event decode 0x194F6; reads of 0x1042 (0x193CE), 0x1040 and 0x1041; writes 0x1800 = 0x00 and 0x1006 = 0xA2 (0x1996C).
- HPI register map: `cy_hpi_defines.h` (d6da831) [I]; the section and part layout (section << 12 | part << 8 | offset; parts 0 registers, 4 read data, 8 write data) [I, code comment, the enum CY_HPI_REG_SECTION].
- Acceptance run z-accept2 [O]: the `dw.log` summary lists 0x60, 0x68, 0x6B and 0x77 only. No transaction to 0x08 was logged, so the service loop 0x19AC8 had not run before the stop (see Open).

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |
| HPI addressing: 16-bit address, low byte first; write is address then data; read is address, repeated START, data; auto-increment | cy_hpi headers [I]; 2-byte addresses at the firmware read and write [O] | all | yes | [I] layout |
| INTR register 0x0006: read the cause, then write the handled bits back (write-1-to-clear) | firmware 0x19B0C [O]; CY_HPI_DEV_REG_INTR_ADDR [I] | service path | yes | [O] use; [I] W1C |
| RESPONSE 0x007E (length 0x7F); RESET_COMPLETE 0x80 after reset; INTR bit 0 set after reset | firmware 0x19C10 [O]; header [I]; plan R2 | start-up | yes | [I] identity; [O] code |
| P06 (HPI INT, active low): low while any INTR bit is set, high when all are clear | firmware PDIR read and boot loop [O]; active low [I] | poll task and boot loop | yes | [O] pin; [I] level |
| EVENT_MASK 0x1024 (4 bytes) written at reset-complete | write 0x1946A [O]; bytes from [0x197B4] [O] | start-up | yes | [O] write; value [I] |
| PDO and RDO 0x1010 and 0x1014, event data 0x1400, status 0x1040, 0x1041, 0x1042 | firmware reads [O] | event decode | partial | [A] no USB partner, so no events and no PDO or RDO |
| DEVICE_MODE 0x0000 and SILICON_ID 0x0002 | DEVICE_MODE 0x01 [A] (plan AE; the AP instance is read by usb_beets [O, E6700038]); SILICON_ID zero [A] | AP boot path, AP debug | partial | [A] 0x01 / zero |
| Writes 0x1800 = 0x00 and 0x1006 = 0xA2 | firmware 0x1996C [O] | caller 0x13838 | yes | [O] write; storage |
| Other registers: stored bytes, zero at reset | model rule | any | yes | [A] |
| USB-PD protocol, partner attach and port state | none | none | no | [A] no partner |

## Code

- `hw/arm/sony-a6700-darwin.c` (emulators checkout): the CCG comment and register constants (about line 1183), `dw_ccg_mem` (sections, parts and 256 bytes each), `dw_ccg_reset` (about line 1255: RESPONSE 0x80 and INTR bit 0, DEVICE_MODE 0x01 [A], SILICON_ID zero), the option `darwin-pd-ccg` (about line 1200), the bus ops `dw_ccg_ops`.
- Tests (`tests/test_a6700_darwin_i2c_devices.py`): `test_ccg_reset_complete_drives_p06_low_until_intr_is_cleared` (P06 low after reset, high after the W1C write).
- Not tested yet (plan R5): the PDO and RDO path, EVENT_MASK, DEVICE_MODE zero, and the `darwin-pd-ccg=off` path.

## Open

- The boot service loop 0x19AC8 did not run before the stop of z-accept2 (no 0x08 transaction in the log) [I]. The model drives P06 low after reset, so the loop should run at its next call. This is not verified; the next stop decides it [U].
- The part marking of the controller is [I]; the identity of the HPI register map is inferred from the header set, not from a device read.
- DEVICE_MODE is 0x01 [A] (plan AE, both instances; was zero). SILICON_ID is [A] zero. The AP boot path reads DEVICE_MODE (the usb_beets client, AP instance); the Darwin path reads it only on the AP debug path [O].
- Event decode and USB partner behaviour are not modelled [A].
- The real P06 level at power-on is [U].

## Records

- E6700036 (plan Z.2 item 4, R2, Z3).
- E6700038 (plan AE: the AP instance, usb_beets client decode).

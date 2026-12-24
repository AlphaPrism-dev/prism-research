# X7 Darwin I2C bus (MFS3 master) and device table

Status: model
Audit: partial

Index: [INVENTORY.md](../INVENTORY.md), section 4. Added 2026-12-16 (plan Z.1 and Z.2; emulators commits 304a34b, 097a57f, 23e5300). The devices on the bus are: 0x60 and 0x68 ([X8](X8-pmbus-rails.md)), 0x77 ([X9](X9-pmic.md); 0x74 absent), 0x6B ([X10](X10-charger-bq25703a.md)), 0x08 ([X11](X11-pd-ccg.md)) and 0x40 ([X12](X12-pwrmon.md)).

## Identity

- Side: Aux MCU or module.
- Block: Darwin MFS3 (0x40038300) as an I2C master, one channel [O, facts section 0: the channel table 0x37DE8 has exactly one I2C entry, 400000 Hz, IRQ byte 18].
- Bus: the Darwin I2C net. Pins of MFS3 are not decoded [U].
- Driver entry points [O]: init 0xC0C2, start 0xBE92, address-phase handler 0xBFDE, data-phase handler 0xBF32, write API 0xC48E and 0xC394, read API 0xC542 and 0xC410.
- Device table: an address maps to one device's ops {start(addr, read), write(byte) returns ACK, read() returns a byte, stop}. An address with no device NACKs and logs one line [A, a real absent device].

## Status and options

- Status: **model**.
- Options: `darwin-mfs3-i2c` [model], default on. `=off` leaves MFS3 store-only (writes stored, nothing completes); the device options are then inert, one line each (plan R4). The option is inert with `darwin-mfs-fm3=off` too.
- Each device has its own option ([X8](X8-pmbus-rails.md) to [X12](X12-pwrmon.md)). A device option `=off` makes that address absent (NACK and one log line).
- `darwin-i2c-0x6b=off` with `darwin-mfs3-i2c=off` no longer refuses (097a57f).

## Sources audited

Checked items (the audit as a whole is not complete):

- CM [W], I2C chapter (printed p.191-280; text in `artifacts/upstream/fm3/cm-text/`, git-ignored): FIFO and direction p.197-201; ACK and RACK p.202-205; reserved addresses p.206-208; master TX p.209-217; master RX p.218-225 (RX-FIFO setup p.219); slave p.227-235; ISBA and ISMK p.227 and p.248; registers p.246-280 (IBCR p.247). Interrupt rule: INT only when the send FIFO is empty after a byte, on a NACK, or on RSA in the first byte (p.251-253, figs p.212-213, p.223) [W, commit 23e5300]. SCC sets RSC (p.259) [W].
- Driver sequence [O, facts section 0]: init (SMR 0x80, ISMK 0xFF, ISBA 0, BGR from 400 kHz, IBCR ACKE 0x20); start (FIFO flush 0x0C, bytes into TDR, then MSS and INTE, 0x84); the address handler (RACK gives result -4 and STOP); the data handler (RDRF reads, rx count mismatch gives -5, SSR bit 3 gives -3). Error codes returned to callers: -1, -3, -4, -5.
- Acceptance run z-accept2 (build a48b2cd7b880-71aabb12), `dw.log` summary lines: 0x60 44 transactions, 0x68 44, 0x6B 19, 0x77 21; all ACK, 0 NACK; no line for 0x08 or 0x40 [O].

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |
| START, repeated START (SCC, RSC), STOP, MSS, INTE | CM p.193-238 and p.259 [W]; start 0xBE92 [O] | all bus users | yes | [W] bits; [O] sequence |
| Address phase: the wire address byte, ACK or RACK from the device; NACK gives result -4 and STOP | CM p.202-205 [W]; handler 0xBFDE [O] | all | yes | [W] ACK rule; [O] result code |
| Write data phase: bytes in the FIFO, ACK per byte, no INT between queued bytes | CM p.209-217 and p.251-253 [W]; commit 23e5300 | all writes | yes | [W] |
| Master receive: FBYTE2 = rx length, dummy 0xFF bytes written to TDR, RDRF and RDR reads, rx count check (-5) | CM p.218-225 [W]; handler 0xBF32 [O] | all reads | yes | [W] RX-FIFO setup; [O] dummy scheme |
| Error bit (SSR bit 3) gives result -3 | [O] firmware use (handler 0xBFBA); bit meaning [W, page not located in this model] | error path | yes | [O] use |
| Bus device table: address to device ops; no device at an address gives NACK and one line | plan Z.2 [A] | any 7-bit address the firmware sends | yes | [A] |
| Write transaction (address, command, data bytes in one transaction, then STOP) | write API 0xC48E and 0xC394 [O] | all writes | yes | [O] |
| Read transaction (write the command, repeated START, read) | read API 0xC542 and 0xC410 [O] | all reads | yes | [O] |
| Slave mode: ISBA and ISMK stored; enabling slave refused with one line | CM p.227-235 and p.248-270 [W]; driver writes ISBA 0 [O] | none seen | partial | [W] rule; [O] SAEN 0 |
| EIBCR | CM [W], depends on the TYPE | none seen | no | [U] |
| Bus timing: one byte is 9 bit times at the BGR rate | CM [W]; [A] | all | partial | [A] |
| Clock stretching, arbitration loss, bus error recovery | none | none | no | [U] |

## Code

- `hw/arm/sony-a6700-darwin.c` (emulators checkout): the bus interface comment (about line 592), the device interface comment (about line 657), the MFS3 I2C model with `darwin-mfs3-i2c`, the transaction log (about line 1558) and its exit summary notifier (about line 3763), the device initialisation `dw_i2c_devices_init` (about line 3909).
- Tests (`tests/test_a6700_darwin_mfs.py`): `test_i2c_write_runs_the_queued_bytes_without_an_interrupt_per_byte`, `test_i2c_write_then_repeated_start_then_read_with_dummy_bytes`, `test_i2c_address_nack_is_logged_and_the_interrupt_stops_the_bus`.
- Not tested yet: an absent device address (NACK and one line) on its own, the slave refusal, and the `darwin-mfs3-i2c=off` path (plan R5: every `=off` control needs a unit test).

## Open

- Pins of MFS3 and the board's bus wiring are [U].
- Clock stretching, arbitration, EIBCR and slave mode are not modelled [U].
- The I2C transaction log is diagnostic only: the first 8 lines per address and a summary at exit (commit 23e5300). It is not evidence of a device behaviour.

## Records

- E6700036 (plan Z.1 and Z.2; commits 304a34b, 097a57f, 23e5300).
- E6700023 (the 0x6B stand-in and the power-on order, before plan Z).

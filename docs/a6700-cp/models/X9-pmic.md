# X9 Darwin PMIC at the variant address (0x77 on this board)

Status: model
Audit: partial

Index: [INVENTORY.md](../INVENTORY.md), section 4. Added 2026-12-16 (plan Z.2 item 2, R4, R6; emulators commit 097a57f). The address follows the variant that the AP writes into the Darwin backup byte 0x95 (variant 3, plan Z.0.4).

## Identity

- Side: Aux MCU or module (one device on the Darwin I2C bus, [X7](X7-darwin-i2c-bus.md)).
- Block: PMIC with a variant table at 0x37F04 (variants 1..7) [O]. The variant address is {-, 0x74, 0x74, 0x77, 0x77, 0x74, 0x74, 0x74} for variants 1..7 [O]. Variant 3 gives 0x77 [O].
- Part and vendor: [U]. The register lists use the groups 0x10, 0x20, 0x30, 0x40 and 0x50 [O, the firmware's writes].
- Variant source: the AP writes backup byte 0x95 through SIO command 0x12. On this board the value is 3 [O: run z0-variant, build 61368839e75e-f645cfa0, word 0xC3D00300 written to 0x20000094 at PC 0x36198; run z-accept2 `dw-sram.bin` byte 0x95 = 3].

## Status and options

- Status: **model**.
- Options: `darwin-pmic` [model], default on. `=off` makes the PMIC address absent (NACK and one log line). It needs `darwin-mfs-fm3` and `darwin-mfs3-i2c` on (plan R4).
- `darwin-pmic-addr` [param], default 0x77 [O, variant 3]. It accepts 0x74 or 0x77 only; any other value refuses at startup (plan R4). Only the selected address is present; the other one NACKs.

## Sources audited

Checked items (the audit as a whole is not complete):

- Darwin firmware [O, facts section 2]: variant table 0x37F04, pointer table 0x37F0C, register lists 0x37F3A, 0x37F6E, 0x37FA2, 0x37FD6, 0x3800A, 0x3803E, 0x38072 (variants 1..7); variant byte store at 0xDC0C and read at 0xDC1C; the task message 0x33 at 0xDC24; the list writer 0xDCC8 (one 2-byte transaction per pair, no PEC, stop at register 0x19, first failure logs 0x1E); the default probe 0xDDBA (six pairs at 0x37F2C to 0x74 and to 0x77); the status poll 0xDC84 (reads register 0x01, logs 0x46 on NACK and 0x47 when bit 5 is set).
- Acceptance run z-accept2 [O]: 0x77 21 transactions, all ACK, 0 NACK (`dw.log` summary). The first 8 logged lines are writes.

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |
| Address selection by the variant (0x77 for variant 3); the other address is absent | variant table 0x37F04 [O]; plan Z.0.4 [O] | every PMIC transaction | yes | [O] table; [A] the board parameter `darwin-pmic-addr` |
| List writes: (register, value) pairs, one 2-byte transaction each, no PEC, stop at 0x19 | 0xDCC8 [O] | PMIC init after the variant byte | yes | [O] |
| Register file 0x00..0xFF with a register pointer set by the first byte of a write; later bytes are stored | none beyond the transaction shape | writes and reads | yes | [I] pointer and auto-increment; [A] contents |
| Register 0x01 read: bit 5 (fault) reads 0 | poll 0xDC84 [O]; no fault [A] | periodic power sequencer (state 5) | yes | [A] no fault |
| Default probe (variant 0 path): six pairs to 0x74 and to 0x77 | 0xDDBA [O] | not reached with variant 3 | yes | [O] |
| Register contents with fault or status meaning, rail enables | none | none | no | [U] |

## Code

- `hw/arm/sony-a6700-darwin.c` (emulators checkout): the PMIC comment and state (about line 969), `dw_pmic_start` and `dw_pmic_write`, the option value and refusal for `darwin-pmic-addr` (about lines 4050 to 4060).
- Tests: none yet in `test_a6700_darwin_i2c_devices.py`. Plan R5 requires tests for the present and absent address, the refusal of an invalid address, and register 0x01 bit 5. These are missing.

## Open

- Part, vendor and register map are [U].
- Plan R6: whether the status poll 0xDC84 is reached before the stop of run z-accept2 is [U]. The 21 transactions to 0x77 and the eight logged lines are all writes, so the log does not separate the poll. The next run must show it.
- The variant byte is written by the AP at run time. `darwin-pmic-addr` is a board parameter that must match it (0x77 for variant 3). A different variant needs a different value [A].
- Reading register 0x01 bit 5 as 0 is an assumption [A].

## Records

- E6700036 (plan Z.2 item 2, Z.0.4, R4, R6).

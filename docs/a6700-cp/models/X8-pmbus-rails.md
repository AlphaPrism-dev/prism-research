# X8 PMBus 4-page rail controllers 0x60 and 0x68

Status: model
Audit: partial

Index: [INVENTORY.md](../INVENTORY.md), section 4. Added 2026-12-16 (plan Z.2 item 1 and plan Z C1, R3.1; emulators commits eef7b13 and 1f7846b). The 0x60 rail check is the first NACK of the Darwin stop that plan Z fixes ([X1](X1-darwin.md), Stop being fixed).

## Identity

- Side: Aux MCU or module (two devices on the Darwin I2C bus, [X7](X7-darwin-i2c-bus.md)).
- Block: two PMBus rail controllers with four pages each, 7-bit addresses 0x60 and 0x68 [O, address table 0x38594; page value written is the page index + 1, 1..4].
- Vendor and part: [U]. The standard PMBus command codes are [I, PMBus Part II]; the manufacturer commands 0xC4, 0xC5, 0xCB, 0xCC, 0xCD and 0xD2 are [I] (the meaning is [U]).
- Rails: [U]; no rail name is decoded.

## Status and options

- Status: **model**.
- Options: `darwin-pmbus-rails` [model], default on. `=off` makes both addresses absent (NACK and one log line). It needs `darwin-mfs-fm3` and `darwin-mfs3-i2c` on (plan R4).
- `darwin-pmbus-nvm=programmed` [model], default. The NVM is the board's programmed image (plan C1). `darwin-pmbus-nvm=blank` makes the NVM zero, so the firmware's own programming path runs [A].
- The NVM lives in the run only; there is no host file [A].

## Sources audited

Checked items (the audit as a whole is not complete):

- PMBus Part II, Rev 1.3.1 (`artifacts/upstream/pmbus/`, SOURCES.txt; the file is not re-read for this model): command codes and the PEC rule are [I] from the standard.
- Darwin firmware [O, facts section 1 and Z6, Z7.1, Z8]: transfer primitives 0xDEE8 (write with PEC), 0xDF9C (direct write), 0xDF3E (read with repeated START and PEC); rail check 0xEBAA (STATUS_WORD, PEC, fault only when arg 1); config write 0xE3C4 (list of 10 commands); read-back 0xDFEC; store and restore 0xEA68 and 0xEAE2; command tables 0x38658 and 0x3866C; record C 0x38598; verify constants 0x38678; value synthesis 0xE0CA.
- Board backup of run z0-gates [O]: bytes 0xEC..0xEF = 03 01 01 01 (the PMBus gates) and bytes 0x94..0xC1 (the values). The same bytes are in the acceptance run z-accept2 (`dw-sram.bin`).
- Acceptance run z-accept2 (build a48b2cd7b880-71aabb12) [O]: 0x60 44 transactions, 0x68 44, all ACK, 0 NACK; the fault counter [0x20000779] = 0.

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |
| PAGE 0x00: 1..4, and 0xFF for all pages (store and restore) | facts section 1 [O]; PAGE 0xFF [O, store and restore 0xEA68] | rail check, config, read-back, store and restore | yes | [O] page values; [I] meaning |
| Write with PEC: a bad PEC NACKs the PEC byte and nothing is applied | PEC CRC-8 polynomial 0x07 (0xC7B0) [O]; NACK behaviour [A] | all writes | yes | [A] NACK rule (plan R3) |
| Read: command, repeated START, data, PEC appended (CRC-8 over addr<<1, command, addr<<1 or 1, data) | 0xDF3E [O]; PEC scope [I] | rail check, read-back | yes | [I] scope |
| STATUS_WORD 0x79: 0x0000 on every page (POWER_GOOD# clear, no fault) | rail check 0xEBAA tests the bits [O] | rail check (state 5 of the power sequencer) | yes | [A] healthy board |
| Command table: 18 entries with data length and read-only flag: 0x01, 0x02, 0x21, 0x34, 0x37, 0x47, 0x60, 0x61, 0x64, 0x65, 0x79, 0xC4, 0xC5, 0xC9, 0xCB, 0xCC, 0xCD, 0xD2 | command lists 0x38658, 0x3866C, record C 0x38598 [O] | config and read-back | yes | [O] lengths and codes; [I] manufacturer meanings |
| Operating values per page; a read returns the written value | read-back 0xDFEC [O] | verify, read-back | yes | [O] path |
| Programmed NVM image, verify constants: PAGE 1..4; OPERATION 0x80; ON_OFF_CONFIG 0x1E; 0x37 = 0x40 + page - 1; 0xC4 = 0; 0xC5 = 6 | constants 0x38678 [O] | verify 0xE4EC and the power sequencer 0x1B9BE | yes | [O] constants; [I] that a programmed board holds them |
| Programmed NVM image, 10 configuration commands: 0x21, 0x34, 0x47, 0x60, 0x61, 0x65, 0xCB, 0xCC, 0xCD, 0xD2 | value synthesis 0xE0CA from the board backup of run z0-gates [O bytes, I values]; 0xCD for dev 0 = [0xBE] & 3 [O] | config write 0xE3C4 and the programmed image | yes | [I] values (facts Z8.3 table); [A] that this camera's NVM holds them |
| Command 0x64 and 0xC9 in the table: record C value table 0x38340 | record C lists and value table [O] | the unverified list 0xE748 path | yes | [O] table values; [A] programmed |
| Blank NVM (`darwin-pmbus-nvm=blank`): NVM zero; the firmware's programming path writes the values | list steps of the power sequencer (facts Z7.1) [O] | config and STORE | yes | [A] |
| STORE_DEFAULT_ALL 0x11 (page 0xFF: all pages) copies operating values to NVM; RESTORE_DEFAULT_ALL 0x12 copies NVM to operating | 0xEA68 and 0xEAE2 [O] | store and restore | yes | [O] firmware use; [A] copy semantics, in the run only |
| Power-on operating values equal the NVM image | code comment in the model | all | yes | [A] |
| Write of an unknown or read-only command: NACK, nothing applied | model rule | any | yes | [A] |
| Fault injection (STATUS_WORD bits set by the board) | none | none | no | [A] healthy board; a board option may inject a fault later (plan R3) |
| Manufacturer and vendor commands not in the table | none | none | no | [U] |

## Code

- `hw/arm/sony-a6700-darwin.c` (emulators checkout): the PMBus comment and command table `dw_pm_cmds` (about line 686), the device state `dw_pm[2]`, the options `dw_pmbus_rails` and `dw_pmbus_blank` (about line 751), the NACK path (about line 774) and the PEC rule (about line 841).
- Tests (`tests/test_a6700_darwin_i2c_devices.py`): `test_pmbus_status_word_read_carries_the_correct_pec_through_the_master`, `test_pmbus_store_and_restore_default_all_copy_the_nvm_image`.
- Not tested yet (plan R3.1, R5): a bad PEC on a write (NACK), the blank NVM setting, the PAGE 0xFF semantics on a read, an unknown command NACK, the `darwin-pmbus-rails=off` path.

## Open

- The vendor and part number are [U]. No datasheet for these controllers is in `artifacts/upstream/`; the PMBus Part II is generic.
- The camera's real NVM content is not read [U]. The programmed image is an inference from the firmware's own verify constants and synthesis (facts Z7.1, Z8) [I]. A live read needs an owner go-ahead.
- Whether the firmware's "verified" branch (log 0x4A) is taken in the acceptance run is not confirmed [U].
- The manufacturer commands 0xCB, 0xCC, 0xCD and 0xD2 have no decoded meaning [U].
- With backup byte 0xEC nonzero (0x03 in runs z0-gates and z-accept2), a fault logged by 0x1B854 halts the firmware (facts Z7.1). The model reports STATUS_WORD 0x0000 (healthy) [A], so this path is not exercised. A future fault option must be read against this halt.

## Records

- E6700036 (plan Z.2 item 1; plan Z C1, R3.1, R3.2 and the approved conditions).

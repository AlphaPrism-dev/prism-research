# X10 Charger at 0x6B ("Borscht", TI BQ25703A by register layout)

Status: model
Audit: partial

Index: [INVENTORY.md](../INVENTORY.md), section 4. Added 2026-12-16 (plan Z.2 item 3; emulators commit eef7b13). It replaces the ACK-only stand-in of [X1](X1-darwin.md) (owner decision 2026-12-14: the 0x6B stand-in ACKs writes, default on).

## Identity

- Side: Aux MCU or module (one device on the Darwin I2C bus, [X7](X7-darwin-i2c-bus.md)).
- Block: battery charger at 7-bit address 0x6B. Firmware strings "Bo TX a:0x%02X d:0x%02X%02X", "Bo RX", "Bo Init", "Borscht Source/Sink ON/OFF" [O].
- Identity: TI BQ25703A [I]. The register layout matches the datasheet: 16-bit registers at even addresses, low byte first; ChargeOption0 at 0x00, ChargeCurrent 0x02, MaxChargeVoltage 0x04 (0x20D0 = 8400 mV), MinSystemVoltage 0x0C (0x1800 = 6144 mV), IIN_HOST 0x0E (50 mA steps), ChargeOption1 0x30, ChargeOption2 0x32, ChargeOption3 0x34, ProchotOption0 0x36, ProchotOption1 0x38, ADCOption 0x3A [O, facts section 3; I, datasheet].
- Board inputs: no adapter [A]; the battery value is the [X1](X1-darwin.md) battery ADC value 0xB00 [A].

## Status and options

- Status: **model**.
- Options: `darwin-i2c-0x6b` [model], default on. `=off` makes 0x6B absent (NACK and one log line). It needs `darwin-mfs3-i2c` on (`darwin-i2c-0x6b=on` refuses with `darwin-mfs3-i2c=off`).

## Sources audited

Checked items (the audit as a whole is not complete):

- TI BQ25703A (`artifacts/upstream/ti/bq25703a.pdf`, SOURCES.txt, sha256 106fc021...; text in `bq25703a-text/`): register map 0x00..0x3B, field tables with the R/W bits, reset values, the ADC conversion time (10 ms, Table 17), ADC_START and ADC_CONV bits, EN_LWPWR. The code cites the document as SLUSCU1A, section 8.6 [I, code comment].
- Firmware [O, facts section 3 and Z5]: writer 0x18650 (three attempts, then -1); reader 0x189DA (write register, repeated START, read two bytes); ADC fetch 0x18B76 (writes 0x09, reads 0x3B, then the ADC register chosen from 0x26..0x2D, then writes 0x89); status and ADC readers 0x190B8 (0x3A), 0x190E0 (0x28), 0x1910A (0x20 and 0x0E), 0x192F4 (0x26 and 0x2C); mode lists 0x18774 with table 0x393C4; single-register writers 0x1873A, 0x1886C, 0x188A2, 0x188DC, 0x18910, 0x1894A.
- Acceptance run z-accept2 [O]: 0x6B 19 transactions, all ACK, 0 NACK (`dw.log` summary).

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |
| Register map 0x00..0x3B, 16-bit, low byte first, byte-wise auto-increment | datasheet 8.6 [I]; writer 0x18650 [O] | all | yes | [I] layout; [O] use |
| R/W masks per field table; a word not listed is read-only (status, ADC, ID) | datasheet field tables [I] | writes | yes | [I] |
| Reset values: 0x00 0xE20E; 0x04 0x20D0; 0x0C 0x1800; 0x0E 0x4100; 0x30 0x0211; 0x32 0x02B7; 0x36 0x4A54; 0x38 0x8120; 0x3A 0x2000 | datasheet figures [I]; 2S battery [A] | all | yes | [I]; [A] 2S battery (CELL_BATPRESZ) |
| Identity: ManufacturerID 0x40 at 0x2E, DeviceID 0x78 at 0x2F | datasheet [I] | none decoded | yes | [I]; firmware read not decoded [U] |
| ChargerStatus 0x20 and ProchotStatus 0x22: read-only, from board state | datasheet [I]; firmware read of 0x20 byte 1 bit 0 [O, 0x1910A] | power sequencer | yes | [I] bits; [A] no adapter |
| ADC registers 0x26..0x2D from board state: VBUS 0 and AC_STAT 0 (no adapter); IBAT 0; VBAT from the 12-bit battery value (value x 12000 / 4096 mV) | datasheet ADC ranges [I]; firmware reads 0x26, 0x28, 0x2C [O] | 0x18B76, 0x190E0, 0x192F4 | yes | [A] values and the 12 V full scale |
| ADCOption 0x3A (byte 0x3B bit 6 = ADC_START): one-shot conversion, ADC_START self-clears after 10 ms; ADC_CONV (bit 7) keeps updating | Table 17 [O] for 10 ms; self-clear [I] | ADC fetch 0x18B76 and poll 0x190B8 | yes | [O] time; [I] behaviour |
| EN_LWPWR (byte 0x01 bit 7): low-power mode, no ADC | datasheet [I]; firmware writes 0x09 then 0x89 [O] | ADC fetch | yes | [I] |
| A byte is written at once; the LSB-then-MSB rule of 8.5.1.8 is not modelled | code comment [A] | writes | yes | [A] |
| Mode lists (17 modes) and single-register writes | facts Z5 [O] | power sequencer and debug | yes | [O] values written |
| Read or write failure: no power-off | firmware (facts Z5) [O] | all | yes | [O] |
| SMBus alert, charge state machine, OTG, Prochot pin, adapter detection | none | none | no | [U] |

## Code

- `hw/arm/sony-a6700-darwin.c` (emulators checkout): the BQ25703A comment and the constants (about line 1026), reset and mask tables `dw_bq_reset` and `dw_bq_wmask`, the ADC conversion timing (about line 1110), the option `darwin-i2c-0x6b` (about line 3946).
- Tests (`tests/test_a6700_darwin_i2c_devices.py`): `test_bq25703a_16bit_write_is_masked_and_read_back_low_byte_first`, `test_bq25703a_adc_start_self_clears_after_the_conversion_time`.
- Not tested yet (plan R5 and Z.4): the reset values, the identity reads, the status bits from board state, the mode-list writes, and the `darwin-i2c-0x6b=off` path.

## Open

- The identity (BQ25703A) is [I], from the register layout. No identity read was decoded from the firmware.
- The board has no adapter and IBAT 0 [A]. The battery value 0xB00 is an owner assumption (see [X1](X1-darwin.md), Open).
- The VBAT scaling (12-bit value to mV over 12 V full scale) is [A].
- The charge state machine and the OTG and Prochot paths are not modelled [U].

## Records

- E6700036 (plan Z.2 item 3).
- E6700023 (the 0x6B stand-in and its default-on rule, replaced by this model).

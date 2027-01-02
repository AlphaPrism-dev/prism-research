# X12 Power monitor at 0x40 (INA226 register map [I])

Status: model
Audit: partial

Index: [INVENTORY.md](../INVENTORY.md), section 4. Added 2026-12-16 (plan Z.2 item 5 and the Z.0 result on the 0x40 device; emulators commit eef7b13). Before plan Z the 0x40 device had no model.

## Identity

- Side: Aux MCU or module (one device on the Darwin I2C bus, [X7](X7-darwin-i2c-bus.md)).
- Block: power monitor at 7-bit address 0x40 [I: the INA226 default address].
- Register map: TI INA226 [I]. The firmware's configuration word 0x4F0D decodes to INA226 fields (averaging 1024, shunt continuous) [I, facts Z4]. The INA226 is chosen over the INA219 for that reason; the INA219 has a different register layout and reset value (0x399F) [I].
- Board inputs: the shunt voltage is the labelled board value `darwin-pwrmon-shunt-uv` [A]; the bus voltage is the battery value [A].

## Status and options

- Status: **model**.
- Options: `darwin-pwrmon` [model], default on. `=off` makes 0x40 absent (NACK and one log line). It needs `darwin-mfs-fm3` and `darwin-mfs3-i2c` on (plan R4).
- `darwin-pwrmon-shunt-uv` [param], default 0 (no measured current; the firmware has no branch on the value [O]). The accepted range is 0 to 81917 uV; any other value refuses at startup.

## Sources audited

Checked items (the audit as a whole is not complete):

- TI INA226 (`artifacts/upstream/ti/ina226.pdf`, SOURCES.txt, sha256 d47ac326...; text in `ina226-text/`): register map, reset values and the manufacturer and die IDs (Table 7-1), the shunt voltage LSB of 2.5 uV and the bus voltage LSB of 1.25 mV, the pointer that does not auto-increment. The code cites SBOS547C section 7.1 [I, code comment]. The INA219 and INA230 PDFs in the same folder were compared, not used.
- Firmware [O, facts section 5 and Z4]: the write primitive 0x25D22 and the read primitive 0x25CF4; the configuration write 0x25D5E (gated by bit 0 of [0x200001BA]); the periodic read 0x25DB2 (at least 230000 ticks apart, reads register 0x01 MSB first); the sample conversion 0x25D92 (bit 15 set gives 0, else the value >> 2) into the sample ring 0x1C588.
- Acceptance run z-accept2 [O]: no transaction to 0x40 in the `dw.log` summary. The configuration write is gated by [0x200001BA] bit 0, which was 0 in run z0-gates (plan Z, R3.2), so the write was skipped there.

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |
| Configuration register 0x00: write 0x4F0D (high byte first), then read back | configuration writer 0x25D5E..0x25D8C [O]; field decode [I] | 0x9A08 caller, gated by [0x200001BA] bit 0 | yes | [O] bytes; [I] fields; gate 0 in z0-gates [O] |
| Shunt voltage register 0x01 (signed, 2.5 uV LSB) from `darwin-pwrmon-shunt-uv` | datasheet [I]; periodic read 0x25DB2 [O] | sample ring 0x1C588 | yes | [A] the value; [O] the firmware's use |
| Bus voltage register 0x02 (1.25 mV LSB) from the battery value | datasheet [I]; battery value [A] | not read by the firmware [O] | yes | [A] |
| Power, current and calibration registers 0x03, 0x04, 0x05; calculated from the calibration, 0 until it is written | datasheet Table 7-1 and note [O] | not read by the firmware [O] | yes | [O] datasheet rule |
| Mask and enable 0x06, alert 0x07 | datasheet [I] | none | yes | [A] stored only |
| Manufacturer ID 0x5449 and die ID 0x2260 | datasheet Table 7-1 [O] | not read by the firmware [O] | yes | [O] |
| Reset value of the configuration register 0x4127 | datasheet Table 7-1 [O] | all | yes | [O] |
| Pointer that does not auto-increment | datasheet [I] | all | yes | [I] |
| Threshold or alert on a sample | none; the firmware has no threshold branch on the sample [O] | none | no | [O] |

## Code

- `hw/arm/sony-a6700-darwin.c` (emulators checkout): the INA226 comment (about line 1306), the state with the pointer and the registers (about line 1310), the shunt-voltage option (about line 1315), the option refusal for a value outside 0..81917 uV (about line 4097).
- Tests (`tests/test_a6700_darwin_i2c_devices.py`): none. The file has no power-monitor case.
- Missing (plan R5): the register map and the reset values, the configuration write and read-back, the shunt voltage value, and the `darwin-pwrmon=off` path.

## Open

- The shunt voltage is 0 [A] until a measured value exists; the firmware has no branch on it [O].
- The firmware writes only the configuration register and reads only register 0x01 [O]. Whether the configuration write happens on the real camera is [U] (gate [0x200001BA] bit 0 was 0 in the runs so far).
- The INA226 identity is [I]; no device read confirms it.
- The bus voltage register is modelled but not read by the firmware [O].

## Records

- E6700036 (plan Z.2 item 5; decode notes section 5 and Z4).

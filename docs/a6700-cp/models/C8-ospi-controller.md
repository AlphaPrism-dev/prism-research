# C8 OctalSPI controller (to Adam)

Status: model
Audit: not audited

Index: [INVENTORY.md](../INVENTORY.md), section 2. Row text moved here unchanged on 2026-12-15 (plan S); the index keeps one compact row.

## Identity

- Side: CP (Cetus, AArch32).
- Block: OctalSPI controller (Cadence QSPI/OSPI layout, to Adam).
- Base / IRQ (as recorded): `0xF1054000`.
- Clocks, resets and nets: not recorded in the old row; [U] until a stop names them.

## Status and options

- Status (as recorded): **model** (E6700042, plan AI phase 1). Registers 0x00..0xFC are plain storage except the producers 0x2C, 0x40 and the indirect engine 0x60/0x68/0x6C (refused without cp-ospi-nor). The STIG engine at +0x90 (start bit 0, in-progress bit 1 reads 0, results at +0xA0/+0xA4) is dispatched by chip select (CONFIG bits 13:10, decode bit 9): CS1 decode 1 is the Adam slave; CS0 is the NOR model with cp-ospi-nor; any other chip select refuses. PHY ready (+0xBC bit 15) follows +0xB4 bit 30 [A].
- Options (`=off` controls; opt-in; names checked against a6700_options.json): `cp-ospi-model` (default on; the STIG engine needs no image); `adam` (default on, the CS1 slave); opt-in `adam-stub`, `cp-ospi-flash` [input-bound], `cp-ospi-nor`

## Sources audited

- None (not audited).

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |

## Code

- hw/arm/sony-a6700-cp.c: cp_ospi_stored, cp_ospi_read, cp_ospi_write, cp_ospi_flash_start (chip-select dispatch), cp_adam_real_stig.

## Open

- The real RDSR bits and the RDID capture window are [U] (values [A]); the IRQ status 0x2C/0x40 and the indirect engine stay refused.

## Records

- E9351, E9353, E9428, E6700002, E6700042

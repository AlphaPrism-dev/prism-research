# X1 Darwin power IC, Cortex-M3

Status: model
Audit: not audited

Index: [INVENTORY.md](../INVENTORY.md), section 4. Row text moved here unchanged on 2026-12-15 (plan S); the index keeps one compact row.

## Identity

- Side: Aux MCU or module.
- Block: Darwin power IC, Cortex-M3.
- Identity (as recorded): `MB9AF004BGL` [W, high].
- Bus and side (as recorded): AP SIO ch0.
- Clocks, resets and nets: not recorded in the old row; [U] until a stop names them.
- Links: Darwin SIO link rows: [L3](L3-ap-darwin-sio-link.md).

## Status and options

- Status (as recorded): **model**: separate machine `sony-a6700-darwin` running the unmodified `darwin_core.bin`, linked by `darwin-link` (opt-in); MFS3 I2C master `darwin-mfs3-i2c` (model) with the 0x6B stand-in `darwin-i2c-0x6b` [A] (default on, ACKs writes); the MFS5 slave answers by its enable state; the power word `0x200026D4` gates AP and CP power-up (Seton, [A]) (E6700023)
- Options: none recorded (the Aux rows have no options column).

## Sources audited

- None (not audited).

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |

## Code

- hw/arm/sony-a6700-darwin.c (Darwin machine).

## Open

- the supply-enable signal the Seton gate stands for [U] (F32-H8); the 0x6B device identity [U]; TX underruns on XFER #2..#15 on the ROM path [U] (F32-H9, F32-H15); the SIO exchange is on arrival, not deterministic (F32-H14)

## Records

- R3, E6700011, E6700022, E6700023, E6700028

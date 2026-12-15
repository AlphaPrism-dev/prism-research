# L3 AP to Darwin SIO link

Status: opt-in
Audit: not audited

Index: [INVENTORY.md](../INVENTORY.md), section 5. Row text moved here unchanged on 2026-12-15 (plan S); the index keeps one compact row.

## Identity

- Side: Shared cross-side contract.
- Sides: AP SIO ch0 (A12, opt-in `darwin-link=<chardev>`); Darwin power IC (X1, separate machine sony-a6700-darwin).
- Clocks, resets and nets: not recorded in the old row; [U] until a stop names them.

## Status and options

- Status (the contract as a whole): A12 opt-in and X1 model, so **opt-in** for the contract.
- Options: `darwin-link=<chardev>` [harness] (A12 side); `darwin-mfs3-i2c`, `darwin-i2c-0x6b` (X1 side, default on).

## Sources audited

- None (not audited).

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |

## Code

- hw/misc/a6700-sio.c (AP-Darwin wire); hw/arm/sony-a6700-darwin.c (Darwin end).

## Open

- Function rows of the AP-Darwin SIO link are not audited yet; A12 and X1 link here.
- Delivery on arrival, not deterministic while SIO traffic runs (F32-H14); Darwin underruns on XFER #2..#15 [U] (F32-H9, F32-H15).

## Records

- None recorded in the old row.

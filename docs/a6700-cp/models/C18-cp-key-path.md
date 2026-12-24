# C18 CP to AP key path

Status: model
Audit: not audited

Index: [INVENTORY.md](../INVENTORY.md), section 2. Row text moved here unchanged on 2026-12-15 (plan S); the index keeps one compact row.

## Identity

- Side: CP (Cetus, AArch32).
- Block: CP -> AP key path.
- Base / IRQ (as recorded): none found; EV dial pair from queue `0x00410025`.
- Clocks, resets and nets: not recorded in the old row; [U] until a stop names them.

## Status and options

- Status: **model**: no own hardware block. The CP firmware sends keys over the CP link ([C10](C10-cp-link-endpoint.md),
  [A34](A34-ap-cp-link.md)) and the AP acts on them (menu, dials).

## Sources audited

- None (not audited).

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |

## Code

- hw/arm/sony-a6700-cp.c (CP machine); function names not recorded in the old row (file level).

## Open

- AP-side server decode (not needed to operate)

## Records

- E9447
- E6700055

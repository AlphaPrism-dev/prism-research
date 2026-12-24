# C4 SCU, clock, pipeline, WDT, HS/Bonobo, misc pages

Status: stub
Audit: not audited

Index: [INVENTORY.md](../INVENTORY.md), section 2. Row text moved here unchanged on 2026-12-15 (plan S); the index keeps one compact row.

## Identity

- Side: CP (Cetus, AArch32).
- Block: SCU, clock `0xF5400000`, pipeline `0xF5410000`, WDT, HS/Bonobo `0xF4800000`, misc pages.
- Base / IRQ (as recorded): listed.
- Clocks, resets and nets: not recorded in the old row; [U] until a stop names them.

## Status and options

- Status (as recorded): **stub** (plain storage) with gap models (SCU command block, HS latch, PRC ports) and SCU straps; WDT expiry not modelled
- Options (`=off` controls; opt-in; names checked against a6700_options.json): `cp-scu-cmd`, `cp-hs-latch`, `cp-prc-ports`, `cp-scu-straps`; `cp-bootmode` [param]

## Sources audited

- None (not audited).

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |

## Code

- hw/arm/sony-a6700-cp.c (CP machine); function names not recorded in the old row (file level).

## Open

- none until a CP wait names one

## Records

- E9432, E6700002, E6700005

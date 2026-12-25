# C10 CP link endpoint

Status: model
Audit: not audited

Index: [INVENTORY.md](../INVENTORY.md), section 2. Row text moved here unchanged on 2026-12-15 (plan S); the index keeps one compact row.

## Identity

- Side: CP (Cetus, AArch32).
- Block: CP link endpoint (ring `0x03F80000`, AP page `0x403F80000`, bell INTID 290/289).
- Base / IRQ (as recorded): -.
- Clocks, resets and nets: not recorded in the old row; [U] until a stop names them.
- CP firmware services reached natively by the AP requests (no device rows): archive section 2 note (E9425). Moved here from the index on 2026-12-15 (plan S.1.5).

## Status and options

- Status (as recorded): **model** (WRITE/READ_REQ/READ_RESP/BELL frames; `CP_POOL` and `AP_DRAM` reads)
- Options (`=off` controls; opt-in; names checked against a6700_options.json): `cp-link` [harness]; `cp-link-snap` [harness]

## Sources audited

- None (not audited).

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |

## Code

- hw/arm/sony-a6700-cp.c (CP machine); function names not recorded in the old row (file level).

## Open

- -

## Records

- E9395, E9413, E9424

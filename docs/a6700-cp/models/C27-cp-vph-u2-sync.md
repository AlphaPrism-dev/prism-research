# C27 CP VPH and unit-2 sync/timer chain

Status: model
Audit: not audited

Index: [INVENTORY.md](../INVENTORY.md), section 2. Row text moved here unchanged on 2026-12-15 (plan S); the index keeps one compact row.

## Identity

- Side: CP (Cetus, AArch32).
- Block: CP VPH and unit-2 sync/timer chain.
- Base / IRQ (as recorded): `0xF42A0000`; unit 2 `0xF4850000`.
- Clocks, resets and nets: not recorded in the old row; [U] until a stop names them.

## Status and options

- Status (as recorded): **model** (sync ISR, panel/line frame ticks, compare timers, ext window, camera V sync)
- Options (`=off` controls; opt-in; names checked against a6700_options.json): `cp-vph-sync`, `cp-vph-pnl-frame`, `cp-vph-line-frame`, `cp-vph-u2-compare`, `cp-vph-sync-frame`, `cp-vph-ext-window`, `cp-camv-sync`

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

- E9644, E9767, E9797, E9863, E9866

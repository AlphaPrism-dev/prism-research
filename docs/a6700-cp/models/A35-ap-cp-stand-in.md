# A35 AP-side CP stand-in (cp-peer)

Status: stand-in
Audit: not audited

Index: [INVENTORY.md](../INVENTORY.md), section 1. Row text moved here unchanged on 2026-12-15 (plan S); the index keeps one compact row.

## Identity

- Side: AP (CXD90057).
- Block: AP-side CP stand-in (`cp-peer` reply rows; not hardware).
- Base / IRQ (as recorded): CP ring rows.
- Clocks, resets and nets: not recorded in the old row; [U] until a stop names them.

## Status and options

- Status (as recorded): **stand-in**: the frontier reply rows default-on (inert without their prerequisite); PROBE and lookahead rows opt-in
- Options (`=off` controls; opt-in; names checked against a6700_options.json): `cp-peer`, `cp-*-reply`, `cp-adf-*` rows; opt-in `cp-seq-probe-*`, `cp-front-key`, `cp-adf-so10` and others (classification test)

## Sources audited

- None (not audited).

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |

## Code

- hw/arm/sony-a6700.c (AP machine); function names not recorded in the old row (file level).

## Open

- M6: the real CP reply behind every stand-in

## Records

- E9362, E9419, E9429, E9440

# C25 CP IDT SA (seven interrupt banks)

Status: opt-in
Audit: not audited

Index: [INVENTORY.md](../INVENTORY.md), section 2. Row text moved here unchanged on 2026-12-15 (plan S); the index keeps one compact row.

## Identity

- Side: CP (Cetus, AArch32).
- Block: CP IDT SA (seven interrupt banks).
- Base / IRQ (as recorded): `0xF3590000`, INTID `0x6C..0x72`.
- Clocks, resets and nets: not recorded in the old row; [U] until a stop names them.

## Status and options

- Status (as recorded): **opt-in** stand-in (null-SA job completion, fabricated). With `cp-idt-sa` off (the default, E6700041) `0xF3590000` and `0xF3591000` are plain storage from `cp-reg-store`: no job is started or completed, no interrupt is raised.
- Options (`=off` controls; opt-in; names checked against a6700_options.json): opt-in `cp-idt-sa`

## Sources audited

- None (not audited).

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |

## Code

- hw/arm/sony-a6700-cp.c (CP machine); function names not recorded in the old row (file level).

## Open

- a firmware-derived completion contract

## Records

- E9870, E6700041

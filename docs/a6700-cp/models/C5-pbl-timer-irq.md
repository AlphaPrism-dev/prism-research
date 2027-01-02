# C5 PBL timer compare IRQ

Status: model
Audit: not audited

Index: [INVENTORY.md](../INVENTORY.md), section 2. Row text moved here unchanged on 2026-12-15 (plan S); the index keeps one compact row.

## Identity

- Side: CP (Cetus, AArch32).
- Block: PBL timer compare IRQ.
- Base / IRQ: channel n at `0xF1042000 + n*0x1000`, INTID 413 + n, all 16 wired (emulators `1b7bbf9`, 2026-12-24). [O] the OSAL timer service uses channel 0xB with INTID 424 (`0x9708B2`, `0xBDE7AE`): it ends the SLVS-EC training wait (`0x391098`). Run dw-3: the callback ran and the wait passed [O].
- Clocks, resets and nets: not recorded in the old row; [U] until a stop names them.

## Status and options

- Status (as recorded): **model**
- Options (`=off` controls; opt-in; names checked against a6700_options.json): `cp-timer-irq`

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

- E9359

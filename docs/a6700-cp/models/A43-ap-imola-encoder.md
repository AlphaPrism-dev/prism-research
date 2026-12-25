# A43 AP video encoder core (Imola)

Status: model
Audit: not audited

Index: [INVENTORY.md](../INVENTORY.md), section 1. Added 2026-12-25 (E6700070).

## Identity

- Side: AP (CXD90057).
- Block: video encoder core, command-level model.
- Base / IRQ: `0xF3800000`, mailbox `0xF3804000`, INTID 41 [O].
- Clocks, resets and nets: [U].

## Status and options

- **model**, default on. The firmware is not executed.
- Options (`=off` controls): `imola`

## Sources audited

- None (not audited).

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |

## Code

- hw/misc/a6700-imola.c.

## Contract

- Driver commands are answered "done" [I]; events "firmware runs" and "init done" only [O driver code].
- No picture, stream or log comes back [U].

## Open

- A second open after exit (core held) is on an unlanded branch [I].
- Recording not modelled.

## Records

- E6700070

# A37 AP key input path

Status: stand-in
Audit: not audited

Index: [INVENTORY.md](../INVENTORY.md), section 1. Row text moved here unchanged on 2026-12-15 (plan S); the index keeps one compact row.

## Identity

- Side: AP (CXD90057).
- Block: AP key input path (A9 + A11 -> `input.ko` -> InfraInput `0x807A0020`).
- Base / IRQ (as recorded): Backup `0x01120000` key unit.
- Clocks, resets and nets: not recorded in the old row; [U] until a stop names them.

## Status and options

- Status (as recorded): **stand-in** input: host levels via `ap-keys` / `ap-keys-live`; front keys via the opt-in `cp-front-key` stand-in; VGRIP **missing**
- Options (`=off` controls; opt-in; names checked against a6700_options.json): `ap-keys`, `ap-keys-live` [param]; opt-in `cp-front-key`

## Sources audited

- None (not audited).

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |

## Code

- hw/arm/sony-a6700.c (AP machine); function names not recorded in the old row (file level).

## Open

- the real CP key-state producer behind `0x90280132`

## Records

- E9448, E9451, E9452, E6700008, E6700017

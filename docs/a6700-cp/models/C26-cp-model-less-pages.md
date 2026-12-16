# C26 CP model-less register pages

Status: stub
Audit: not audited

Index: [INVENTORY.md](../INVENTORY.md), section 2. Row text moved here unchanged on 2026-12-15 (plan S); the index keeps one compact row.

## Identity

- Side: CP (Cetus, AArch32).
- Block: CP model-less register pages.
- Base / IRQ (as recorded): `0xF4810000`, `0xF48A0000..`, `0xF5412000`, `0xF1250000`, ...; plain-storage pages `0xF138E000`, `0xF1393000`, `0xF1394000` added by E6700037 ([U] semantics).
- Clocks, resets and nets: not recorded in the old row; [U] until a stop names them.

## Status and options

- Status (as recorded): **stub** (`cp-reg-store` plain storage); `0xF1250000` display output block status `+0x0B0` is a **model**
- Options (`=off` controls; opt-in; names checked against a6700_options.json): `cp-reg-store`, `cp-disp-latch`

## Sources audited

- None (not audited).

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |

## Code

- hw/arm/sony-a6700-cp.c (CP machine); function names not recorded in the old row (file level).

## Open

- name each block when a path depends on it
- `0xF138E000`, `0xF1393000`, `0xF1394000` (E6700037): plain-storage stand-ins [U]. Each receives two records of the CP 2nd loader "Ld Config REG" (+0x000 = 0x10, +0x100 = 0x05040100); nothing else is documented. A polled bit in them would be a missing model.

## Records

- E9870, E9882, E6700037

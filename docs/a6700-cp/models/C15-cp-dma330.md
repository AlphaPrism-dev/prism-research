# C15 CP DMA330 x2 (PL330)

Status: opt-in
Audit: not audited

Index: [INVENTORY.md](../INVENTORY.md), section 2. Row text moved here unchanged on 2026-12-15 (plan S); the index keeps one compact row.

## Identity

- Side: CP (Cetus, AArch32).
- Block: CP DMA330 x2 (PL330).
- Base / IRQ (as recorded): `0xF1056000`/`0xF1057000`; INTID `0x138+n`/`0x159+n`.
- Clocks, resets and nets: not recorded in the old row; [U] until a stop names them.

## Status and options

- Status (as recorded): **opt-in** (alternative to the storage-only `cp-dma-window`, default-on)
- Options (`=off` controls; opt-in; names checked against a6700_options.json): opt-in `cp-dma330`; `cp-dma-window`

## Sources audited

- None (not audited).

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |

## Code

- hw/arm/sony-a6700-cp.c (CP machine); function names not recorded in the old row (file level).

## Open

- other CP users of the pl330 unchecked

## Records

- E9428

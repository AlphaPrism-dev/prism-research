# C15 CP DMA330 x2 (PL330)

Status: model
Audit: not audited

Index: [INVENTORY.md](../INVENTORY.md), section 2. Row text moved here unchanged on 2026-12-15 (plan S); the index keeps one compact row.

## Identity

- Side: CP (Cetus, AArch32).
- Block: CP DMA330 x2 (PL330).
- Base / IRQ (as recorded): `0xF1056000`/`0xF1057000`; INTID `0x138+n`/`0x159+n`.
- Clocks, resets and nets: not recorded in the old row; [U] until a stop names them.

## Status and options

- Status (as recorded): **model**, default on since E6700042 (plan AI): the QEMU pl330 pair is the CP's DMA master in the CP address space, so loader DMA reaches Adam through the window 0xD4000000. Storage-only `cp-dma-window` is the =off fallback.
- Options (`=off` controls; names checked against a6700_options.json): `cp-dma330` (default on); `cp-dma-window` (default on, used when cp-dma330 is off)

## Sources audited

- None (not audited).

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |

## Code

- hw/arm/sony-a6700-cp.c: cp_create_dma330, the cp-dma330 branch of the CP machine init.

## Open

- Other CP users of the pl330 unchecked. The G5 loader transfer is unverified until the plan AI acceptance run.

## Records

- E9428, E6700042

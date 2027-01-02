# M2 CP DRAM, Micron D9XFN

Status: model
Audit: partial

Index: [INVENTORY.md](../INVENTORY.md), section 5. Row text moved here unchanged on 2026-12-15 (plan S); the index keeps one compact row.

## Identity

- Side: Memory and storage.
- Item (as recorded): Micron `D9XFN`.
- Identity (as recorded): LPDDR4X 2 GiB [W, high].
- Clocks, resets and nets: not recorded in the old row; [U] until a stop names them.

## Status and options

- Assignment (as recorded): CP DRAM [I, low-medium]; first GiB readable [O]; 2 GiB [U]
- Emulator (as recorded): C3
- Options: as in the Emulator line above.

## Sources audited

- hw/arm/sony-a6700-cp.c (2026-12-15 check): cp_ram table :722-734 (cp.dram 0..0x10000000, memcfg2..4); CP_DRAM_ALIAS 0x8_0000_0000 (:78) and the alias of cp.dram (:8276-8282).
- E6700014 sections 5 and 8 (first GiB readable [O]; 2 GiB [I, low-medium]; extent above 1 GiB [U]).
- E9871 (bonobo placement 0x8_09108000 in the CP 0x8_ alias).

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |
| cp.dram `[0, 0x10000000)` 256 MiB block (one contiguous RAM block; 0x10000000..0x1B800000 unmapped, fail-closed) | E6700014; code cp_ram table | CP loader and CP firmware | partial | [I] 256 MiB block; [O] first GiB readable |
| Memory-config windows: cp.memcfg2 0x1B800000 (uc), cp.memcfg3 0x80000000 (uc), cp.memcfg4 0xD4000000 (du, RAM by default [A]; option cp-memcfg4-device per CP-03) | E6700014; code cp_ram table | CP firmware | partial | [O] windows; [A] memcfg4 attribute |
| CP_DRAM_ALIAS 0x8_0000_0000, size 0x10000000, alias of cp.dram | code: sony-a6700-cp.c :78, :8276-8282; E9871 | CP firmware 0x8_ addresses | yes | [O] code |
| Extent above 1 GiB (0x40000000..0x7FFFFFFF): whether it is DRAM | E6700014 section 8 | CP firmware (not read by the evidence) | no | [I, low-medium] 2 GiB; [U] extent |
| Live windows 0xC0000000..0xD3FFFFFF (CP-02) | E6700014 | CP firmware | partial | [O] live tables |

## Code

- hw/arm/sony-a6700-cp.c (cp_ram table, CP_DRAM_ALIAS, cp-dram-window, cp-live-windows, cp-memcfg4-device option names under Status and options).

## Open

- 256 MiB modelled versus [I, low-medium] 2 GiB (E6700014): the model keeps the block at 256 MiB until a stop reads above 1 GiB [U].
- E6700012 MemTotal contradiction (AP side, open): listed in M1 Open; the CP DRAM is not the AP DRAM.
- No shared AP/CP memory exists in the model or in the evidence; the AP-to-CP path is the 0xB_ window in L1.

## Records

- E6700013 (BAR2 [I]) is cited in L1 and C7, not here.

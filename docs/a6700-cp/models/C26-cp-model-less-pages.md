# C26 CP model-less register pages

Status: stub
Audit: not audited

Index: [INVENTORY.md](../INVENTORY.md), section 2. Row text moved here unchanged on 2026-12-15 (plan S); the index keeps one compact row.

## Identity

- Side: CP (Cetus, AArch32).
- Block: CP model-less register pages.
- Base / IRQ (as recorded): `0xF4810000`, `0xF48A0000..`, `0xF5412000`, `0xF1250000`, ...; plain-storage pages `0xF138E000`, `0xF1393000`, `0xF1394000` added by E6700037 ([U] semantics).
- E6700046 adds the F48A census pages `0xF48A3000`, `0xF48A4000` and `0xF48AC000` as plain storage (contracts/f48a-block.md: no poll, no IRQ in the block; block identity [U]). The F48A pages `0xF48A0000`, `0xF48A1000`, `0xF48A2000`, `0xF48A8000`, `0xF48AA000` and `0xF48AB000` were already storage. `0xF48A8000` is outside the contract's census.
- E6700041 adds the PBL AIC port arbiter `0xF3000000`, `0xF3001000`, `0xF3002000` ([O] identity, [U] meaning of the bits), the PBL port pages `0xF3010000`, `0xF3015000` ([I]) and `0xF500E000` (owner unknown, [A]) as plain storage. `0xF3003000` was already there. With `cp-idt-sa` off (its default), `0xF3590000` and `0xF3591000` are plain storage from this list too (E6700041).
- E6700047 moves `0xF128C000` out of this list while `cp-hdmitx` is on (default). The page is then part of the cp-hdmitx window `0xF1280000..0xF129FFFF` (C37). With `cp-hdmitx=off` it stays plain storage here.
- `0xF4810000` left this list on 2026-12-24: it is the HDMI CEC controller with its own model (`cp-cec`, C30). Only with `cp-cec=off` it is plain storage here.
- Clocks, resets and nets: not recorded in the old row; [U] until a stop names them.

## Status and options

- Status (as recorded): **stub** (`cp-reg-store` plain storage); `0xF1250000` display output block status `+0x0B0` is a **model**
- Options (`=off` controls; opt-in; names checked against a6700_options.json): `cp-reg-store`, `cp-disp-latch`, `cp-hdmitx` (for `0xF128C000` only, E6700047)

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
- `0xF3000000..0xF3002FFF` (E6700041): the PBL arbiter of the AIC ports, three 253-entry word tables. The setters read, modify and write, then read back into a debug word; no bit is branched on. Reset 0 is enough for the boot path. Hardware meaning of the bits [U].
- `0xF3010000`, `0xF3015000`, `0xF500E000` (E6700041): stores of constants from task 0x54F828 via 0xBA9332 [I]; F500E000 has no known owner [U].
- F48A block (E6700046): the census pages are storage. The first unmapped access of the boot path was `F48A3C14` (the stop of run `aj-acc`); the block's semantics beyond storage (doorbell `F48A2404` bit 8, `F48A1C14` status) are [U].

## Records

- E9870, E9882, E6700037, E6700041, E6700046, E6700047

# A7 SCU (clock, reset, OCTRL, WDT_MISC)

Status: model
Audit: partial

Index: [INVENTORY.md](../INVENTORY.md), section 1. Row text moved here unchanged on 2026-12-15 (plan S); the index keeps one compact row.

## Identity

- Side: AP (CXD90057).
- Block: SCU (clock/reset/OCTRL/WDT_MISC).
- Base / IRQ (as recorded): `0xF1388000` (2 KiB live window).
- Clocks, resets and nets: not recorded in the old row; [U] until a stop names them.

## Status and options

- Status (as recorded): **model**: per-offset decode, PLL ready, BOOTMODE read-only (the launcher's ROM-path value `0x131`, bit 6 clear [A]: the loader's DOWNLOAD gate needs bit 6 = 0, E6700027), `+0xF1C`/`+0xF20` latches, TCA ACK block `0xF10D0000`, XRESET_REQ (P0.9), live SCU seed words (AP-02)
- Options (`=off` controls; opt-in; names checked against a6700_options.json): `scu-decode`, `tca`, `xreset-req`, `scu-seed`, `scu-size-2k`

## Sources audited

- Readers of `+0xF10` (plan O, 2026-12-15): whole eSRAM loader, A7IV Mira BootROM, Cetus ROM, kernel Image and the GPL updater ELFs. The search command and its result counts are not recorded in plan O.
- Loader gate (plan O, run p-gates): DOWNLOAD wait 0xFE062068 (loop 0xFE0627BC, no timeout), `snd bin BootRom` 0xFE0505A8.
- Launcher value: `ap-bootmode` 0x131 in tools/research/a6700.py (rom_props); the live post-boot read 0x171 is E6700012 (line 88, as cited by plan O).

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |
| `+0xF10` BOOTMODE at power-on: 0x131 (bit 6 clear), held constant by the model | E6700027; plan O | AP loader, step 16 (reached) | partial | [A] CP in its ROM monitor at loader time |
| DOWNLOAD gate: wait for bit 5 = 1 and bit 6 = 0 (0xFE062068, loop 0xFE0627BC) | E6700027; plan O | AP loader, step 16 (reached; passes at 0x131) | partial | [O] |
| Bit 6 rising when the CP leaves its ROM monitor | none (no reader after the gate in any image checked) | none | no | [U] |
| Bit 5 = 1 (SEQ_E: Detect Cetus error request; 0 = error path) | plan O | AP loader; Mira and Cetus ROM error path | yes | [O] |
| Bits 0..4 and 7 (ROM reads: cached 3, 2, 1, 7; bit 0 serial; bit 4 timing table) | plan O | Mira and Cetus ROM | partial | [O] reads; the values are the post-boot read [A] |
| Per-offset decode, PLL ready, TCA ACK block 0xF10D0000, XRESET_REQ (P0.9), `+0xF1C`/`+0xF20` latches, live seed words | E9208, E6700002, E6700012 | AP kernel and loader | yes | [O] |

## Code

- hw/arm/sony-a6700.c (SCU per-offset decode); the power-on value is set by the launcher (tools/research/a6700.py).

## Open

- bit 6 rising when the CP leaves its ROM monitor, not modelled [U] (E6700027)
- Bit 6 rising when the CP leaves its ROM monitor is not modelled [U] (E6700027); the plan O change (0x171 to 0x131) is the power-on value only.

## Records

- E9208, E6700002, E6700012, E6700019, E6700027

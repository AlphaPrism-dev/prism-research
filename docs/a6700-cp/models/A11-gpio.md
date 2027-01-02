# A11 GPIO ports 0..18

Status: model
Audit: partial

Index: [INVENTORY.md](../INVENTORY.md), section 1. Row text moved here unchanged on 2026-12-15 (plan S); the index keeps one compact row.

## Identity

- Side: AP (CXD90057).
- Block: GPIO ports 0..18.
- Base / IRQ (as recorded): `0xF101D000 + 0x1000*n`, INTID 88..111.
- Clocks, resets and nets: not recorded in the old row; [U] until a stop names them.
- Links: Shared GPIO facts (base 0xF101D000) are owned here; [C11](C11-cp-gpio.md) states only the CP-side pins.

## Status and options

- Status (as recorded): **model**: port latches, port 17 drives 26 IRQ lines, key 17.18 released at reset, SIGBUS on absent ports (AP-03), live seed and ICFGR edge marking (AP-13); on the ROM path the pad levels are input levels only where the live snapshot had inputs, and the loader-programmed registers start at reset (`gpio-rom-reset`, E6700027: P18.8 at 0 [I], six other pads at 0 [A])
- Options (`=off` controls; opt-in; names checked against a6700_options.json): `gpio-model`, `gpio-key-idle-high`, `gpio-absent-fault`, `gpio-seed-live`, `gpio-rom-reset`; `gpio-reset-high`, `ap-keys` [param]

## Sources audited

- GPL gpio-sn.h register set (plan N); reset values are [I] from that set.
- Loader decodes (plan N, run o-strap / n-pred): step 1 0xFE0500D8 (strap), UPDATE_MIRA read 0xFE05228C (Backup 0xF909D7/D8), predicate 0xFE0519FC.
- AP PCIe state 7 (plan Q): 0xFE05FED0 (PRSNT read), fallbacks 0xFE05FBC8 and 0xFE05FC0C (Backup 0xF909AD/AE).

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |
| Port latches, DIR, INEN, PORTSEL, WDATA/RDATA (`gpio-model`) | E9212, E9448 | AP kernel and loader | yes | [O] |
| Live seed and ICFGR edge marking (`gpio-seed-live`, AP-13) | E9448 | AP preload path | partial | [O] seed from the running camera |
| ROM path pad level: ext = (seed_ext AND NOT seed_dir) OR ext_reset (`gpio-rom-reset`, pad part) | E6700027; plan N | AP loader UPDATE_MIRA read 0xFE05228C | partial | [I] P18.8 = 0; [A] six other pads = 0 |
| ROM path DIR, INEN, PORTSEL, WDATA = 0 at reset when the loader runs (`gpio-rom-reset`, register part) | plan N | AP loader, from step 1 (0xFE0500D8) | yes | [I] GPL hardware reset values |
| UPDATE_MIRA read of P18.8: 0 selects the CP push (predicate 0xFE0519FC returns 2) | E6700027; plan N | AP loader, steps 15 and 16 | yes | [O] |
| PRSNT pad P17.7 read by PCIe state 7 (0xFE05FED0; waits for 1) | E6700029; plan Q; plan R; E6700030 | AP loader, PCIe open state | partial | [O] read; [A] net = CP P0.21 drive, pull-down 0 (committed in emulators bd28cf8, E6700030) |
| Once-per-pin log of RDATA reads of the seven changed pins while DIR = 0 | plan N | diagnostic | yes | [A] |
| AP P17.7 raw level is also GIC INTID 95 in this model (shared pin) | plan Q.1 | AP kernel IRQ | partial | [I] |

## Code

- hw/arm/sony-a6700.c (AP GPIO model, ports 0..18, a6700_gpio_reset and the seed); option names under Status and options.

## Open

- map-B GPIO keys (ports 6/7/11/17); the six [A] pad levels (E6700027)
- PRSNT pad non-inverted with a board pull-down: committed in emulators bd28cf8 (plan R.1; E6700030); the board value is [A] until measured; rows above stay partial.

## Records

- E9212, E9448, E9619, E6700012, E6700019, E6700027, E6700030 (PRSNT pad), E6700033 (FIQ_STATE GPIO read, port 17 bit 17, section 4)

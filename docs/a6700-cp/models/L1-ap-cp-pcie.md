# L1 AP to CP PCIe (iATU, 0xB_ window, MEM link, PRSNT)

Status: opt-in
Audit: partial

Index: [INVENTORY.md](../INVENTORY.md), section 5. Row text moved here unchanged on 2026-12-15 (plan S); the index keeps one compact row.

## Identity

- Side: Shared cross-side contract.
- Sides: AP PCIe root complex (A23, model; outbound iATU, aperture) and CP PCIe endpoint (C7, opt-in answer); CP 0xB_ alias and AP-to-CP MEM link are plan Q contracts.
- Nets: AP P17.7 (PRSNT) and CP P0.21 (C11); bus window 0xB_0000_0000..0xB_FFFF_FFFF (CP local = bus & 0xFFFFFFFF [I]).
- Clocks, resets and nets: not recorded in the old row; [U] until a stop names them.

## Status and options

- Status (the contract as a whole; model only if every side is model): AP side A23 model, CP side C7 opt-in, so **opt-in** for the contract.
- Options: `pcie-prsnt-net`, `pcie-mem-link` (default on, plan Q; prerequisites `pcie-ob-aperture`, `cp-pcie-b-alias`).

## Sources audited

- Plan Q decodes (2026-12-15): AP copy helper 0xFE05E24C, window check 0xFE0612C4, CPU VA 0xD8000000 + (bus - window base) at 0xFE05B1C8, iATU MEM region idx1 (0xFE05F700..0xFE05F71C; slide 0xFE0612FC..0xFE06133C), "2ND!" and block writes (0xFE05D9F8, 0xFE05DA28), "DDR!" poll (0xFE05DC7C via 0xFE05F220), PCIe state 7 (0xFE05FED0).
- CP MINI Loader (plan Q): clear 0xFE0A7560, "2ND!" poll 0xFE0A757C (loop 0xFE0A7768..0xFE0A7780), jump 0xFE0A6E68 to 0xFE049000; abort at 0xFE0A7584 (E6700029).
- E6700013 (AP PCIe root complex and CP endpoint iATU, link caps, BAR2); E6700028 and E6700029 (plan P and Q stops).

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |
| AP outbound iATU region 1: CPU 0xD8000000, 128 MiB, MEM type, target a 64 KiB-aligned bus address (`pcie-ob-aperture`, `pcie-iatu-unrolled`) | E6700029; plan Q | AP loader after step 27 | partial | [O] loader writes; MEM matches unsupported unless the MEM link is on |
| AP copy helper 0xFE05E24C (len < 21,504 B: CPU memcpy 0xFE05F834) and window check 0xFE0612C4; CPU VA = 0xD8000000 + (bus - window base) (0xFE05B1C8) | E6700029; plan Q | AP loader (every call site <= 0x4000) | partial | [O] |
| AP writes "2ND!" (0x21444E32) to bus 0xB_FE0B0000 (0xFE05D9F8) and six 16 KiB blocks plus 4 KiB from 0xFE309000 to bus 0xB_FE049000 (0xFE05DA28) | E6700029; plan Q | AP loader (gated on strap bit 2) | partial | [O] writes; [I] 0xB_ reading |
| AP polls "DDR!" (0x21524444) at bus 0xB_FE0B0000 (0xFE05DC7C via 0xFE05F220) | E6700029; plan Q | AP loader | partial | [O] poll; wait outcome [U] (plan Q acceptance 3) |
| AP-to-CP MEM link (`pcie-mem-link`): outbound MEM match, bus 0xB_0000_0000..0xB_FFFF_FFFF to CP local bus & 0xFFFFFFFF; stores posted at the AP stop; loads synchronous while the CP is paused (staggered epochs) | plan Q.3, Q.4 | AP loader; launcher | partial | [I] address reading; [A] staggered epochs |
| CP 0xB_ alias of RAM-backed CP regions (`cp-pcie-b-alias`): RAM part only; MMIO part of 0xB_ unmapped | plan Q.2 | CP MINI Loader poll | partial | [I] RAM part; [U] MMIO part |
| CP MINI Loader "2ND!" poll at 0xB_FE0B0000 (loop 0xFE0A7768..0xFE0A7780), then 0xFE0A6E68 to 0xFE049000 | E6700029 | CP MINI Loader | partial | [O] poll; depends on the 0xB_ alias |
| PRSNT net AP P17.7 with CP P0.21 (`pcie-prsnt-net`); AP state 7 waits for 1 | plan Q.1; plan R.1 | AP loader PCIe open state | partial | plan R in progress; see A11 and C11 |
| CP EP BAR2 (64-bit) base and size, and the inbound translation for the AP writes | E6700013 | AP and CP firmware | no | [U] (E6700013) |

## Code

- hw/arm/sony-a6700.c (AP aperture and outbound regions, PRSNT net); hw/arm/sony-a6700-cp.c (CP 0xB_ alias, CP side of the MEM link); launcher tools/research/a6700.py (staggered epochs, PRSNT switch).

## Open

- Plan Q acceptance pending: power-on run past the CP push, the "DDR!" wait outcome, the CP next stop and determinism under load (plan Q acceptance 3 and 4).
- CP EP inbound path (BAR2 size and translation) [U] (E6700013; C7 open).
- MMIO part of the 0xB_ range [U]; the plan Q MEM link is fail-closed when the launcher has not staggered the epochs.
- plan R in progress for the PRSNT net (plan R.1).

## Records

- E6700013, E6700028, E6700029 (cited in the rows above).

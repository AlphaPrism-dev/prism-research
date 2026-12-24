# L1 AP to CP PCIe (iATU, 0xB_ window, MEM link, PRSNT)

Status: opt-in
Audit: partial

Index: [INVENTORY.md](../INVENTORY.md), section 5. Row text moved here unchanged on 2026-12-15 (plan S); the index keeps one compact row.

## Identity

- Side: Shared cross-side contract.
- Sides: AP PCIe root complex (A23, model; outbound iATU, aperture) and CP PCIe endpoint (C7, opt-in answer); CP 0xB_ alias and AP-to-CP MEM link are plan Q contracts.
- Nets: AP P17.7 (PRSNT) and CP P0.21 (C11); bus window 0xB_0000_0000..0xB_FFFF_FFFF, and 0x8_ with `pcie-mem-cp-map` (CP local = bus & 0xFFFFFFFF, E6700037).
- Clocks, resets and nets: not recorded in the old row; [U] until a stop names them.

## Status and options

- Status (the contract as a whole; model only if every side is model): AP side A23 model, CP side C7 opt-in, so **opt-in** for the contract.
- Options: `pcie-prsnt-net`, `pcie-mem-link` (default on, plan Q; prerequisites `pcie-ob-aperture`, `cp-pcie-b-alias`), `pcie-mem-cp-map` (default on, plan AA.3; needs `pcie-mem-link`; `=off` gives the 0xB-only route).

## Sources audited

- Plan Q decodes (2026-12-15): AP copy helper 0xFE05E24C, window check 0xFE0612C4, CPU VA 0xD8000000 + (bus - window base) at 0xFE05B1C8, iATU MEM region idx1 (0xFE05F700..0xFE05F71C; slide 0xFE0612FC..0xFE06133C), "2ND!" and block writes (0xFE05D9F8, 0xFE05DA28), "DDR!" poll (0xFE05DC7C via 0xFE05F220), PCIe state 7 (0xFE05FED0).
- CP MINI Loader (plan Q): clear 0xFE0A7560, "2ND!" poll 0xFE0A757C (loop 0xFE0A7768..0xFE0A7780), jump 0xFE0A6E68 to 0xFE049000; abort at 0xFE0A7584 (E6700029).
- E6700013 (AP PCIe root complex and CP endpoint iATU, link caps, BAR2); E6700028 and E6700029 (plan P and Q stops).
- E6700037 (plans AA and AC): the MEM route at sony-a6700.c 14718 and 18486-18501; the copy helper split at 21,504 B (0xFE05E29C..2A4); the quantum rule in the launcher (`tools/research/a6700.py`, commit b5157fd71).

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |
| AP outbound iATU region 1: CPU 0xD8000000, 128 MiB, MEM type, target a 64 KiB-aligned bus address (`pcie-ob-aperture`, `pcie-iatu-unrolled`) | E6700029; plan Q | AP loader after step 27 | partial | [O] loader writes; MEM matches unsupported unless the MEM link is on |
| AP copy helper 0xFE05E24C: len < 21,504 B takes the CPU memcpy 0xFE05F834; len >= 21,504 B takes the DW eDMA (A25); window check 0xFE0612C4; CPU VA = 0xD8000000 + (bus - window base) (0xFE05B1C8) | E6700029; E6700037 | AP loader: "Trans Backup CP" 0xFE052FF0 sends 1,417,177 B by eDMA; 8 B and 4 B mailbox stores by CPU | partial | [O] |
| AP writes "2ND!" (0x21444E32) to bus 0xB_FE0B0000 (0xFE05D9F8) and six 16 KiB blocks plus 4 KiB from 0xFE309000 to bus 0xB_FE049000 (0xFE05DA28) | E6700029; plan Q | AP loader (gated on strap bit 2) | partial | [O] writes; [I] 0xB_ reading |
| AP polls "DDR!" (0x21524444) at bus 0xB_FE0B0000 (0xFE05DC7C via 0xFE05F220) | E6700029; plan Q; E6700034 | AP loader | partial | [O] poll; not reached in run x-gates (AP in a udelay at the stop, E6700034); wait outcome [U] |
| AP-to-CP MEM link (`pcie-mem-link`): outbound MEM match, bus 0xB_0000_0000..0xB_FFFF_FFFF (and 0x8_ with `pcie-mem-cp-map`) to CP local bus & 0xFFFFFFFF; MEM_WR stores are posted at the AP stop; loads synchronous while the CP is paused (staggered epochs) | plan Q.3, Q.4; E6700030; E6700034; E6700037 | AP loader; launcher | partial | [I] address reading; [A] staggered epochs; run x-gates: 1053 posted writes applied, 0 reads (E6700034); aa-accept4: 1.4 MB applied byte-exact (E6700037) |
| Offset rule of the MEM route: CP PA = bus & 0xFFFFFFFF for bus 0xB_ and, with `pcie-mem-cp-map`, 0x8_; link frames carry the low 32 bits | E6700037 (reviewer F1; sony-a6700.c 14718, 18486-18501); aa-accept4 CRC proof | AP loader DMA and mailbox stores (0x8_0400_0000, 0x8_0010_7F10..7F30) | yes | [O model convention] / [I hardware] (CP EP inbound translation not modelled, E6700013) |
| PCIe MEM quantum rule: MEM_WR and MEM_RD counter movement counts as link activity in the quantum doubling, with SPI0 and SIO (without it the quantum reached 100 ms and the posted-store queue overflowed) | E6700037 (ab-accept stop at epoch 28367); commit b5157fd71 | launcher timebase (`tools/research/a6700.py`) | yes | [O code and run]; [I] the effect on the CP's latency |
| CP 0xB_ alias of RAM-backed CP regions (`cp-pcie-b-alias`): RAM part only; MMIO part of 0xB_ unmapped | plan Q.2; E6700030 | CP MINI Loader poll | partial | [I] RAM part; [U] MMIO part; run x-gates: the poll reads the alias (E6700034) |
| CP MINI Loader "2ND!" poll at 0xB_FE0B0000 (loop 0xFE0A7768..0xFE0A7780), then 0xFE0A6E68 to 0xFE049000 | E6700029; E6700034 | CP MINI Loader | partial | [O] poll; passes in run x-gates after the alias and the link write (E6700034) |
| PRSNT net AP P17.7 with CP P0.21 (`pcie-prsnt-net`); AP state 7 waits for 1 | plan Q.1; plan R.1; E6700030 | AP loader PCIe open state | partial | [A] pull-down, committed in emulators 69ab470 (E6700030); see A11 and C11 |
| CP EP BAR2 (64-bit) base and size, and the inbound translation for the AP writes | E6700013; E6700037 | AP and CP firmware | no | [U] (E6700013); the inbound rule is [I] (C7) |

## Code

- hw/arm/sony-a6700.c (AP aperture and outbound regions, PRSNT net, MEM route and DW routing); hw/arm/sony-a6700-cp.c (CP 0xB_ alias, CP side of the MEM link); hw/misc/a6700-spi0.c (MEM_WR apply, `spi0_mem_rx_write`); launcher tools/research/a6700.py (staggered epochs, PRSNT switch, quantum rule).

## Open

- Plan Q acceptance 3 is met in part by run x-gates (E6700034): the CP passes its 2ND! poll and jumps to 0xFE049000. Open: the "DDR!" wait outcome (the AP stops in a udelay before the read), the CP's later stop, and determinism under load (plan Q acceptance 3 and 4; F32-H16, F32-H17).
- CP EP inbound path (BAR2 size and translation) [U] (E6700013; C7 open). The offset rule above is a model convention [O]; the hardware behaviour is [I].
- MMIO part of the 0xB_ range [U]; the plan Q MEM link is fail-closed when the launcher has not staggered the epochs.
- PRSNT net committed in emulators 69ab470 (plan R.1; E6700030); the board wiring of P0.21 and P17.7 is [U].
- The CP's MEM_WR apply does not use the `cp-link-dram-write` window (E6700037); the window still applies to WRITE CP_DRAM frames only.

## Records

- E6700013, E6700028, E6700029, E6700030, E6700034, E6700037 (cited in the rows above).

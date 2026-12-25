# X13 Darwin MFS2 wire and absent peer (stand-in)

Status: stand-in
Audit: partial

Index: [INVENTORY.md](../INVENTORY.md), section 4. Added 2026-12-16 (plan Z.3 as revised by R1, R3.3 and C2; emulators commits d3931af, 1f7846b, 48aef90, 10e869e). It removes the REFUSE of MFS2 at the close routine (PC 0x1B618) that stopped the default run of build 61a5d80 (plan Z, Stop being fixed). The line is a labelled stand-in: the peer is absent [U] and the wiring is an assumption [A].

## Identity

- Side: Darwin. MFS2 is channel 2 at 0x40038200, a CSIO master ([X6](X6-darwin-mfs.md)).
- Peer: absent [U]. No reply is generated. The request frame and the reply format are decoded (facts section 6, Z7.2); the peer's identity is not.
- Pins: P48 = SIN2 and P49 = SOT2 [I, by analogy with the public MB9A100A pin pair; the register settings EPFR07 SIN2S = 01 and SOT2B = 01 are [O]]. SCK2B = 00: no clock pin [O].
- Wire: one shared wire or two wires [U]. The default is one shared wire with an inverting open-drain SOT driver [I for the echo, A for the inversion].
- Pull level of an undriven line: high [A].

## Status and options

- A battery stand-in answers on this wire: `darwin-battery-sim` (stand-in, default on, `=off`). Use: A6700_SESSION_SETUP.md
  section 3.11.
- Status: **stand-in**.
- Options:
  - `darwin-mfs2-wire` [stand-in], default on. `=off` gives today's REFUSE on MFS2 (plan R4). It needs `darwin-mfs-fm3` on.
  - `darwin-mfs2-wiring=single-wire` or `two-wire` [param], default `single-wire` [I decode; A inversion] (plan R3.3).
  - `darwin-mfs2-pull=high` or `low` [param], default `high` [A] (plan C2: an undriven SIN reads 1s).

## Sources audited

Checked items (the audit as a whole is not complete):

- Firmware [O, facts sections 6, Z1, Z2, Z7]: open 0x1B578 (mode 2 selects pin set 0; mode 1 selects set 0xFF); the pin routine 0x55AC; set 0 at 0x55D8 (PFR4 bits 8 and 9 = 1; EPFR07 bits 16..19 = {1, 0, 1, 0}; SCK2B not written); set 0xFF at 0x5608 (P48 input, P49 output low, EPFR07 bit 31 = 1); the close routine 0x1B5E2 and its SCR read at 0x1B618 (address 0x40038201); the pin release 0x5638; EPFR07 bit 30 written once per open (0x1B58C..0x1B590); the transmit 0x1B660 (each byte written inverted, through mvn); the receive 0x1B6C4 (raw read, FBYTE2 count); the frame build 0x10830 (key table 0x388F0); the parser 0x10DB0 (marker bit 6 test, count nibble, checksum 0x12D3E); the link layer 0x10E36; the record table 0x38C64 with the record 4 selected by byte 0x20000008 = 4 (0x104, 8192 bit/s, callback 0x10E36).
- Pins [W]: MP Table 2-2 p.492 (PDF 494): a GPIO output feeds back its own level, shown "(FB)" for the SIN function (commit 48aef90); MP p.503 and p.506: the PFR and DDR rules for peripheral pins.
- Acceptance run z-accept2 (build a48b2cd7b880-71aabb12) [O]: no REFUSE line in `dw.log`. The close path ran past 0x1B618 (the run reports MFS2 opened).

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |
| Pin setup of MFS2 (set 0): PFR4 bits 8 and 9 peripheral; EPFR07 SIN2S and SOT2B = 01; no clock pin | facts Z1 [O] register writes; pin roles [I] | open 0x1B578 | yes | [O] register values; [I] pin roles |
| Released pins (set 0xFF and close 0x5638): P48 input, P49 GPIO output low, driving the wire through the inverting driver | facts Z1 [O]; MP Table 2-2 "(FB)" [W] | close, mode 1 | yes | [O] writes; [A] the driver |
| SOT drive: the wire is the inverse of the SOT bit while SOE is set and a character shifts (open-drain) | echo case A (facts Z7.2) [I]; inversion [A] | transmit | yes | [A] inversion |
| SIN sampling per character. Single wire: the wire is the inverse of SOT while driven, else the pull level. Two wires: the pull level | model rule, commit 1f7846b [A] | receive | yes | [A] |
| Pull level of an undriven SIN (`darwin-mfs2-pull`) | plan C2 [A] | no peer | yes | [A] |
| Absent peer: no device, so no reply is generated | [U] peer identity; [A] absent | reply window | yes | [U] identity; [A] absent |
| Frame build and parser (0x10830, 0x10DB0, checksum 0x12D3E): on a single wire the parser sees its own echo; on a pull-high line it sees 0xFF and rejects it | facts Z7.2 decode [O]; outcome [I] | request path | partial | [O] decode; [I] outcome (not observed past the stop) |
| EPFR07 bit 30 (stored, logged once) and bit 31 (stored) | write at 0x1B58C and 0x5608 [O] | open and released pins | partial | [U] meaning |
| Config record 4 (0x104, 8192 bit/s, callback 0x10E36) from backup byte 0x20000008 = 4 | facts section 6 and Z7.3 [O] | open | yes | [O] |
| Close routine SCR read (0x40038201 at PC 0x1B618) | facts Z1 [O]; no REFUSE in z-accept2 [O] | close | yes | [O] |
| Two-wire pull level with and without a peer | [A] | two-wire option | partial | no unit test (plan R5) |

## Code

- `hw/arm/sony-a6700-darwin.c` (emulators checkout): the MFS2 line comment (about line 1417), `dw_wire_sin` (about line 1427), the SIN byte for one character (about line 1439), the access class `mfs_access` (about line 1465), the options (about line 2457 to 2460), the SIN byte function (about line 2884), `darwin-mfs2-wire` and its parameters (about lines 3953 and 4193 to 4209).
- Tests (`tests/test_a6700_darwin_mfs.py`): `test_csio_close_path_at_0x1b618_releases_the_channel`, `test_mfs2_single_wire_echo_is_the_inverse_of_the_sot_bits`, `test_mfs2_released_pins_drive_the_wire_from_p49_through_the_inverting_driver`.
- Not tested yet (plan R5): the two-wire pull level, `darwin-mfs2-pull=low`, the `darwin-mfs2-wire=off` REFUSE, and the EPFR07 bit 30 log line.

## Open

- The peer is absent [U]. The default models an empty wire. Its effect on the firmware (retries, the port reset to the other port, then reopen; facts Z7.2) is decoded but not observed: the acceptance run stopped first [U].
- Single wire or two wires on the real board [U]. The inversion of the SOT driver is [A]. Plan R1: this is an assumption about the board, not a known peer behaviour.
- The pull level of an undriven line is [A].
- The meaning of EPFR07 bits 30 and 31 is [U].
- The peer identity and its reply protocol are [U]. The reply slot of the checksum is filled by the peer [I] (facts Z7.2).

## Records

- E6700036 (plan Z.3 as revised by R1, R3.3, C2; Z.0 MFS2 decode).
- E6700011 (the Darwin peer role of the AP link; MFS5, not MFS2).
- E6700055

# X6 Darwin generic FM3 MFS core (channels 0..7: UART, CSIO master and slave, I2C mode)

Status: model
Audit: partial

Index: [INVENTORY.md](../INVENTORY.md), section 4. Added 2026-12-16 (plan Z.1, emulators commit d3931af). The CSIO slave rules of [X1](X1-darwin.md) (MFS5, the AP link) are unchanged and are now one instance of this core. The I2C master mode is the bus of [X7](X7-darwin-i2c-bus.md); the MFS2 line is [X13](X13-mfs2-peer.md).

## Identity

- Side: Aux MCU or module.
- Block: Darwin FM3 MFS (multi-function serial) core, channels ch0..ch7 at 0x40038000 + 0x100 x ch [W, MP ch.8 p.711].
- Identity (as recorded in [X1](X1-darwin.md)): `MB9AF004BGL` [W, high].
- Channel use seen by the firmware [O, facts Z2]: channel tables exist for MFS1, MFS2, MFS3 (I2C), MFS4 and MFS5; MFS0 has no table reference. No MFS channel is decoded as a console [O/U]. ch2 is MFS2 ([X13](X13-mfs2-peer.md)), ch3 the I2C master ([X7](X7-darwin-i2c-bus.md)), ch5 the AP link ([X1](X1-darwin.md)).
- Clock: the BGR divisor is (40e6 + rate / 2) / rate - 1 [O, the I2C init and the MFS2 open]; the 40 MHz MFS clock is [A].
- Links: Darwin SIO link rows [L3](L3-ap-darwin-sio-link.md).

## Status and options

- Status: **model**. One generic core per channel. The mode is SMR.MD: UART normal, UART multiprocessor, CSIO (master or slave by SCR.MS), I2C master. LIN (011) is refused on enable [A].
- Options: `darwin-mfs-fm3` [model], default on. `=off` gives the pre-Z.1 behaviour for every channel (plan R4): the pre-X slave of MFS5, the MFS3 model as it was, the MFS0 guards and the MFS2 REFUSE.
- The core is layout-neutral: the channel state is file-scope (`dw_mfs[]`) and no existing struct or property changed [O, commit d3931af].

## Sources audited

Checked items (the audit as a whole is not complete):

- CM [W] (Communication Macro Part, Doc. 002-04843 Rev. *C; PDF page = printed + 2): SMR.MD mode field p.254 [W]. CSIO and UART registers and their rules as in [X1](X1-darwin.md). I2C chapter printed p.191-280: overview p.192, operation p.193-238 (interrupts p.195), flowcharts p.239-245, registers p.246-280 (IBCR p.247), noise filter p.281-284. The extracted text is in `artifacts/upstream/fm3/cm-text/` (git-ignored).
- MP [W] (Main Part, Doc. 002-05586 Rev. *C): channel base map MFS ch.8 p.711; interrupt vector layout Table 1-2 p.271-273 [W].
- Darwin channel tables and the driver use: facts Z2 and section 0 of the static decode [O] (scratch copy in the E6700036 notes).
- Interrupt lines as committed in d3931af: ch0..3 on IRQ 15..18 (RX and TX combined per channel), ch4 on IRQ 19/20, ch5 on IRQ 21/22 (the AP link, [X1](X1-darwin.md)), ch6 on IRQ 42/43, ch7 on IRQ 44/45 [A, the glue `dw_mfs_irq` is the source].

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |
| Register set per channel: SMR, SCR, ESCR, SSR, BGR, FCR0, FCR1, FBYTE1, FBYTE2, TDR, RDR, IBCR, IBSR, ISBA, ISMK | CM p.113-133 and p.246-280 [W]; channel base [W] | all channel users | yes | [W] bits and reset values; [O] the offsets the firmware uses |
| Mode select SMR.MD 000, 001, 010, 100 | CM p.254 [W] | `mfs_access` in the model | yes | [W] field values; [A] the mode table |
| LIN mode (SMR.MD 011) | CM [W] | none seen | no | [A] refused on enable with one line |
| UART TX: one character per TDR write, logged to the channel's line (flushed at LF or when full) | CM UART chapter [W, page not located in this model] | none decoded | partial | [A] log only; no firmware channel is decoded as UART [O/U] |
| UART RX from an optional input source, idle line when there is none | CM [W] | none decoded | partial | [A] idle level; no unit test yet (see Code) |
| CSIO master (SMR.MD 010, SCR.MS 0): internal shift clock, TX from the FIFO, RX per character, SCKE 0 gives no clock pin | CM p.113-133 [W]; MFS2 sequence facts Z1 and section 6 [O] | MFS2 open, TX, RX and close ([X13](X13-mfs2-peer.md)) | yes | [W] rules; [O] register sequence |
| CSIO slave (SMR.MD 010, SCR.MS 1): the MFS5 AP link, unchanged | CM [W]; [X1](X1-darwin.md) rows | AP SIO XFER (L3) | yes | as [X1](X1-darwin.md) |
| I2C master (SMR.MD 100): START, repeated START, ACK and NACK, the dummy-byte receive scheme, STOP | CM p.191-280 [W]; driver facts section 0 [O] | I2C devices ([X7](X7-darwin-i2c-bus.md)) | yes | [W] for the bits; [O] the sequence |
| FIFO (FCR0, FCR1, FBYTE1, FBYTE2), FDRQ, FTIE, FSEL | CM p.127-132 [W] | CSIO and I2C | yes | [W] rules as in [X1](X1-darwin.md) |
| Character time: a bit is (BGR + 1) MFS clocks; one I2C byte is 9 bit times | CM [W]; BGR formula [O] | all modes | yes | [O] formula; [A] 40 MHz clock and 9 bit times |
| Interrupt factors per mode; IRQ lines per channel as in d3931af | CM p.84-87 [W]; MP Table 1-2 [W] | NVIC | partial | [W] layout; [A] the per-channel IRQ numbers |
| ORE, REC and UPCL on the CSIO slave | CM p.113-119 [W] | [X1](X1-darwin.md) | yes | as [X1](X1-darwin.md) |
| FRE and PE flags | CM [W] | none decoded | no | [U] not modelled, not tested |
| ESCR data length other than 8 bits; FSET and FLD re-transmit pointer | CM p.122 and p.128 [W] | none seen | no | [W] rule; logged once, 8 bits assumed [A] |

## Code

- `hw/arm/sony-a6700-darwin.c` (emulators checkout): core comment at about line 532 (`DW_MFS_*` defines, the mode numbers), `mfs_access` (about line 1465), the character time function (about line 1500), `mfs_irq_lines` (about line 1514), the channel state `dw_mfs[]` (about line 2452), the glue `dw_mfs_irq` (about line 2834), the option parsing (about line 3897, one generic core per channel at initialisation).
- Tests (`tests/test_a6700_darwin_mfs.py`, 7 test methods): `test_csio_master_tx_and_rx_fifo_counts`, `test_csio_close_path_at_0x1b618_releases_the_channel`; the I2C and MFS2 cases are listed in [X7](X7-darwin-i2c-bus.md) and [X13](X13-mfs2-peer.md).
- Tests (`tests/test_a6700_darwin_fm3.py`, 17 test methods): the MFS5 rules, unchanged by Z.1. Commit eef7b13 added four lines to this file for the glue hooks.
- Not tested yet (plan R5): the UART TX log, the UART RX input and the idle line, the LIN refusal, and the `darwin-mfs-fm3=off` path for the generic core.

## Open

- No UART channel is decoded from the firmware: the TX log is for a channel the firmware never puts in UART mode [O/U]. The debug console of plan Z (MFS0) is not established (facts Z2).
- UART RX input source: no unit test (plan R5).
- FRE and PE: not modelled, not tested [U].
- The IRQ numbers per channel (d3931af) are [A]; the board's IRQCMODE is [U] (see [X1](X1-darwin.md), Open).
- Channels 1, 4, 6 and 7: the firmware's use beyond the tables is [U]; only their reset register values per CM are modelled.

## Records

- E6700036 (plan Z.1, emulators commit d3931af; Z.3 fixes 1f7846b, 48aef90, 10e869e).
- E6700011 (Darwin as the AP link peer, MFS5), E6700036.

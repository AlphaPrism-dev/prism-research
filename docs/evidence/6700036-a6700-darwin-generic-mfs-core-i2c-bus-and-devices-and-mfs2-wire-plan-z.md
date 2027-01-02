# E6700036 - ILCE-6700 Darwin generic MFS core (ch0..7), the MFS3 I2C bus with its devices, and the MFS2 wire: decode, models and the acceptance run z-accept2 (plan Z)

**Date:** 2026-12-16 (session) · **Round:** E6700036 · **Type:** decode, contract change (emulator models, default on with `=off` controls) and one default-run acceptance check. Follows E6700035. Frontier F32; the next stop is handled by plan AA. Persister record: the models are in [X6](../a6700-cp/models/X6-darwin-mfs.md) to [X13](../a6700-cp/models/X13-mfs2-peer.md).

Labels: [O] observed in firmware bytes, decoded code, a run log or a run summary (source given), [O-neg] searched and absent, [I] inferred, [A] assumed, [U] unknown, [W] upstream document.

## 1 Stop being fixed [O]

- Default run of build 61a5d80 at about 136 ms AP time (plan Z, "Stop being fixed"): `mfs3 address 0x60 (wire 0xc0): no device: NACK` from the periodic rail check 0xEBAA (the power-fault path 0x1B854 with argument 1), then `REFUSE read of unmodelled 0x40038201`, the MFS2 SCR read in the close routine 0x1B5E2 at PC 0x1B618.

## 2 Decode inputs [O]

"Facts" below means the static decode of the Darwin image (`darwin_core.bin`, load 0x4200), kept in `artifacts/a6700-boot/analysis/notes/e6700036/dw-i2c-mfs2-facts.md` (git-ignored, with the plan copy `plan-Z-darwin-mfs-i2c.md` in the same folder). Its sections are 0 (I2C driver), 1 to 6 (devices and MFS2), 7 (CM pages) and Z1 to Z8 (the plan Z follow-ups).

- PMIC variant: the AP writes backup byte 0x95 through SIO command 0x12; the variant table 0x37F04 gives 0x77 for variants 3 and 4 and 0x74 for variants 1, 2, 5, 6 and 7 [O facts 2].
- The Darwin backup bytes 0xEC..0xEF gate the PMBus programming, the verify and the power-fault halt: 0xEC nonzero makes a fault logged by 0x1B854 halt the firmware [O facts Z7.1].
- PMBus verify constants (0x38678) and the programmed image of the ten configuration commands (plan C1; table in facts Z8.3) [O constants, I values].
- MFS2: P48 = SIN2 and P49 = SOT2 [I, by analogy with the public pin pair]; EPFR07 SIN2S = 01, SOT2B = 01, SCK2B = 00 (no clock pin) [O register writes]. TX bytes are written inverted (mvn); RX reads raw; the RX count equals the TX count [O facts Z1, 6]. The reply parser rejects a frame whose marker byte has bit 6 set, and checks a checksum with 0x12D3E [O facts Z7.2].
- CCG (0x08): the HPI interrupt is Darwin P06 (port 0 pin 6), active low, polled by PDIR; it is not an EXTI line (the EXTI table 0x39240 has no P06) [O facts Z3].
- Power monitor (0x40): an INA226-class register layout (configuration 0x4F0D); the configuration write is gated by [0x200001BA] bit 0 [O facts Z4].
- Console: no MFS channel is decoded as a console; output is RAM rings and a gated printf with an undecoded sink [O/U facts Z2]. Plan acceptance 5 is therefore dropped.
- Datasheets used: TI BQ25703A (`artifacts/upstream/ti/`), TI INA226 (same), the Infineon CCGx HPI headers at commit d6da831 and the CCGx host SDK guides (`artifacts/upstream/infineon-cypress/`), PMBus Part II 1.3.1 (`artifacts/upstream/pmbus/`), FM3 communication macro and main part text (`artifacts/upstream/fm3/`). See each `SOURCES.txt`.

## 3 Models built (emulators checkout, `emulators/qemu-a6700`)

- d3931af (Z.1): one generic MFS core per channel ch0..ch7 at 0x40038000 + 0x100 x ch. Modes from SMR.MD: UART (TX to a per-channel log line, RX from an optional input, idle line), CSIO master (internal clock), CSIO slave (the MFS5 AP link, unchanged), I2C master. LIN refused on enable. The I2C bus: an address maps to one device's ops. Option `darwin-mfs2-wire` with `darwin-mfs2-wiring` and `darwin-mfs2-pull` for the MFS2 line.
- eef7b13 (Z.2): devices on the bus, each with an option: `darwin-pmbus-rails` (0x60, 0x68; PEC; STORE and RESTORE_DEFAULT_ALL against a run-only NVM; `darwin-pmbus-nvm=programmed|blank`), `darwin-pmic` and `darwin-pmic-addr` (0x74 or 0x77, default 0x77), `darwin-i2c-0x6b` (BQ25703A register map, ADC_START self-clear), `darwin-pd-ccg` (HPI, INTR write-1-to-clear, P06), `darwin-pwrmon` and `darwin-pwrmon-shunt-uv` (INA226 map). Default on. The options manifest was regenerated.
- 1f7846b (Z.3 fix): I2C INT only as the CM says (on an empty send FIFO after a byte, on NACK, or on RSA in the first byte); repeated START sets RSC; PMBus 0x64 and 0xC9 accepted; the MFS2 SIN is open-drain (pull level when undriven); an I2C transaction log (first 8 lines per address, summary at exit).
- 48aef90 and 10e869e (Z.3 fixes): SIN2 with P48 as a GPIO output reads its own output level (MP Table 2-2 "(FB)"); the released-pin test follows it.
- Defaults as built: `darwin-mfs2-wire` on (stand-in), `darwin-mfs2-wiring=single-wire`, `darwin-mfs2-pull=high`, `darwin-pmbus-nvm=programmed`, `darwin-pmic-addr=0x77`, `darwin-pwrmon-shunt-uv` 0. Every device option is on. `darwin-mfs-fm3=off` gives the pre-Z.1 behaviour for every channel (plan R4).
- Layout-neutral: file-scope state (`dw_mfs[]`, the PMBus, PMIC, charger, CCG and power-monitor state); no existing struct or property changed [O commit messages].
- Unit tests in the emulators checkout: `tests/test_a6700_darwin_mfs.py` (7 test methods), `tests/test_a6700_darwin_i2c_devices.py` (5 test methods), `tests/test_a6700_darwin_fm3.py` (17 test methods; eef7b13 added four lines to it for the glue hooks). The tests were not re-run for this record.

## 4 Evidence runs [O]

- `artifacts/a6700-runs/z0-variant`, build 61368839e75e-f645cfa0: PMIC variant byte 0x95 = 3, written by the AP's SIO command 0x12 as word 0xC3D00300 at 0x20000094 (PC 0x36198, icount 115868); byte 0x20000008 = 0x04 (MFS2 config record 4). Plan Z.0.4.
- `artifacts/a6700-runs/z0-gates`, same build: backup bytes 0xED, 0xEE and 0xEF = 01 and byte 0xEC = 03 (PC 0x36198, icount 115945); bytes 0x20000010..13 = 0 (the printf debug mask is off); byte 0x200001BA = 0 (the INA config write is skipped); byte 0x20000008 = 4. The 0x200-byte backup image is in its `watch.bin`. Plan R3.2.
- `artifacts/a6700-runs/z-accept2`, build a48b2cd7b880-71aabb12 (commit 10e869e), inputs mira, cetus, boot0, boot1, user and darwin; order darwin then AP and CP; budget 0.5 s; stop reason `budget` [O `summary.json`]:
  - I2C, from the `dw.log` exit summary: 0x60 44 transactions, all ACK, 0 NACK; 0x68 44, all ACK, 0 NACK; 0x6B 19, all ACK, 0 NACK; 0x77 21, all ACK, 0 NACK. No transaction to 0x08 or 0x40 in the summary.
  - No `REFUSE` line in `dw.log`, so the close routine's SCR read at 0x40038201 (PC 0x1B618) is served. The run reports MFS2 opened.
  - Darwin SRAM at the stop (`dw-sram.bin`, 16 KiB from 0x20000000): fault counter [0x20000779] = 0; state word [0x20000706] = 0; power word [0x200026D4] = 2 (state 1 at AP power-on, 54 ms Darwin time, gate Seton [A]); PMBus flag [0x20002840] = 1; backup byte 0x95 = 3; bytes 0xEC..0xEF = 03 01 01 01; byte 0x08 = 4; byte 0xBE = 0x57, so 0xCD (dev 0, page 1) = 0x57 & 3 = 3, the value of the programmed image.
  - Stop: the AP PC is 0xFE05F124 (`ap-regs.txt`) and the CP PC is 0xFE059C00 (`cp-regs.txt`). These are the next stop (plan AA: the AP eDMA "Trans Backup CP" and the CP "Wait for BKUP").

## 5 Acceptance against plan Z [O] and gaps

1. Build and unit tests: the build of commit 10e869e is the acceptance binary. The unit tests and the options manifest check and the `a6700-layout-src` check were not re-run for this record [U]; the test counts are in section 3.
2. Regression heads of the AP path (the E3 heads named in plan Z): not checked in this record [U].
3. One default run past the old stop (z-accept2): the rail check has no NACK on 0x60 or 0x68 and no fault counter increment (0x20000779 = 0). The MFS2 close routine passes without a REFUSE. A second identical run for determinism was not made [U].
4. `=off` controls: none was run as a hanging run (plan rule). Unit tests cover some of them; gaps are listed per model file under "Code" (X6 to X13).
5. Dropped: the Darwin debug console (no channel decoded, section 2).
6. Plan R6 (the PMIC status poll 0xDC84): the log does not show whether the poll was reached. The 21 transactions to 0x77 and the first eight logged lines are writes [U].

## 6 Deviations from plan Z

- C1 (programmed image): the image holds the ten configuration commands and the six verify constants, and also 0x64 and 0xC9 from the record C value table 0x38340 (commit 1f7846b). These two are not in C1's list. Their values are from the firmware table, not from the backup synthesis [O table, I programmed].
- `darwin-pmic-addr` is a board parameter (plan R4). The model does not read the variant byte; the parameter must match it [A].
- R2 (CCG): DEVICE_MODE and SILICON_ID are zero [A]; the header does not define them.
- R5 tests missing: a bad PEC on a PMBus write, the blank NVM setting, the PMIC address rules and register 0x01, the INA226 register map, the UART TX log and RX input and idle line, the two-wire pull level, `darwin-pwrmon=off` and the other `=off` controls. Listed per file in X6 to X13.
- Plan Z.5 (model file names): the eight model files are X6 to X13 as the plan names them.

## 7 Open [U] and next stop

- Next stop: AP eDMA "Trans Backup CP" at 0xFE05F124 and CP "Wait for BKUP" at 0xFE059C00 (plan AA).
- The CCG service loop 0x19AC8 did not run before the stop: no 0x08 transaction in the run [I]. The next run shows whether P06 is serviced.
- The MFS2 peer is absent [U]. The firmware's retry and port-reset path (facts Z7.2) is decoded but not observed past the stop. Single wire or two wires on the board [U]; the inversion and the pull level are [A] (X13).
- The camera's real PMBus NVM, PMIC register map and INA226 configuration are not read [U]; reading them needs an owner go-ahead.
- Friction seen while building the record: [DEV_FRICTION](../a6700-cp/DEV_FRICTION.md) F-318 to F-321.

## Claims

Map claims C6700037 to C6700039 (`docs/map/sources/qemu-a6700.toml`): the I2C result of z-accept2 and the PMIC address (verified-offline); the MFS2 close path and the stand-in status (verified-offline); the peer reaction and the next stop (open).

# E6700023 - ILCE-6700 power-on order like the camera: Darwin starts alone, AP and CP are powered when Darwin reaches its Seton state (gate [A]), with the Darwin MFS3 I2C master and a labelled 0x6B stand-in (plan K)

**Date:** 2026-12-14 (session) · **Round:** E6700023 · **Type:** hardware model and launcher change with host-side power-on runs (no write to the camera, no camera access of any kind).

Labels: [O] observed in a decode or run log (run name given), [I] inferred, [A] chosen or assumed, [U] unknown, [O-neg] searched and absent.

Source notes: decodes of Darwin's firmware (power-state machine at SRAM `0x200026D4`, table flash `0x36688`, MFS3 driver at `0xC0C2`/`0xBE92`, IRQ 18 path `0xC626`); runs `j-gates`, `k-gates` (lockstep before the gate), `l-gates` and `m2-dram` (gate in place). The plan text was kept in the session scratchpad and is not durable.

## 1 Owner decision (2026-12-14)

Darwin starts alone; AP and CP stay in reset until Darwin reaches its "Seton" phase, the point where it normally switches the supply on. The gate condition is an assumption [A]: the real rail-enable is not known [U]. The 0x6B I2C device ACKs writes as a labelled stand-in (default-on, `=off`). The gate observable is the firmware's own power-state word `0x200026D4` changing to 1, not a proxy register.

## 2 Evidence [O]

- **Power states.** Darwin's word `0x200026D4` (SRAM `0x20000000`) has three values: 0 "Init" (main `0x94C8`, a long driver init), 1 "Seton" (main `0x96EA` mails the InitCom task; InitCom `0x4D0E` arms the MFS5 CSIO slave for the AP link), 2 "On".
- **Why the order mattered.** In free-running `j-gates` Darwin armed MFS5 at icount 64,807. In lockstep `k-gates`, where all three machines started at t = 0, Darwin was still in state 0 at 81 ms, and all 69 AP InitCom XFERs found the slave off.
- **Darwin I2C.** In state 0 Darwin drives MFS3 as an I2C master (base `0x40038300`, 400 kHz, IRQ 18): init `0xC0C2`, start `0xBE92` (`+0x05 <- 0`, `+0x01` update, FIFO setup at `+0x14/+0x15/+0x18/+0x19`, TX bytes as 16-bit writes to `+0x08`, then `+0x01 |= 0x84`); completion by interrupt (IRQ 18 to `0xC626` to the callback at `[0x200027AC]`); a 10,000-tick timeout (about 10 ms [I]) through `0xACAC/0xBE21`; three retries. Slave address 0x6B (wire `0xD6`). Before plan K the model stored the writes but never completed a transfer, so every transfer ended by timeout after three retries. The device identity and register map are [U].
- **Gate observable.** No Darwin output pin that gates the AP/CP reset is known [U]; the analog switch is ADC unit 1 channel 4, which the Darwin model already sets.

## 3 Model and launcher

- **`darwin-mfs3-i2c` (default-on, `=off` = writes stored, nothing completes).** Register bits follow the public FM3 MFS I2C layout and were cross-checked against the driver code: IBCR `+0x01` (MSS 0x80, ACT 0x40, ACKE 0x20, WSEL 0x10, INTE 0x04, INT 0x01); IBSR `+0x04` (RACK 0x40, 1 = NACK; SPC 0x02; BB 0x01); TDR/RDR `+0x08`; BGR `+0x0C` (rate 40 MHz / (BGR + 1) [I]). Each byte takes nine bit times in QEMU_CLOCK_VIRTUAL, then INT = 1 (IRQ 18 if INTE), with RACK per the slave's answer. A read transfer or a repeated start fails closed (logged, NACK; no guessed data). If the driver contradicts a bit, the driver wins and the contradiction is recorded.
- **`darwin-i2c-0x6b` (default-on stand-in [A], `=off` = the address NACKs like an absent device).** The stand-in ACKs its address and each written byte, stores written registers (first data byte = register, auto-increment), serves no reads, and NACKs every other address. Every addressed device is logged once and the first N transactions per device are logged (rate-limited).
- **Power gate (Darwin model).** At each boundary the Darwin machine samples `0x200026D4` through `timebase-boundary` as `power_gate` {state, seton} (Darwin-specific; not in the shared builder). Label [A]: the firmware's own state stands in for the unknown supply enable.
- **Launcher (`tools/research/a6700.py`, power-on).** Phase 1: only Darwin runs, one boundary per 1 ms, until `power_gate.seton`; Darwin's guest-time limit `PRE_MAX_NS` = 10 s stops the run with `darwin-power-gate-timeout`. If the boundary JSON has no `power_gate` (an older binary), the run stops at once with `darwin-power-gate-unavailable`. Phase 2: AP and CP start at Darwin's nominal gate boundary T_d = E_d x Q_PRE (E_d is Darwin's phase-1 epoch count, the nominal boundary, not the observed vclock, because Darwin overshoots by up to 31 ns at shift 5). From then the three run in the adaptive drift guard with fixed offsets (E6700022). The start line records the order token `order=darwin->ap+cp`. AP and CP stay paused during phase 1, so their clocks are at 0 and their vCPUs never run (the model of "held in reset / unpowered" [A]).
- **Gate window.** The exact change time is not observable with boundary sampling, so the summary records `gate_window_ns` = [T_d - Q_PRE, T_d] instead of a lag.

## 4 Results

- **Milestone run `m2-dram`** (budget 3.0 s AP time, build `6ed46cfb03b2-78eb5963`, `start.txt` with `order=darwin->ap+cp`): the summary `power_on` block reads `order` = `darwin->ap+cp`, `gate` = "darwin power state 0x200026D4 >= 1 (Seton) [A]", `darwin_ns_at_ap_power_on` = 112000000, `darwin_epochs_phase1` = 112, `gate_window_ns` = [111000000, 112000000], `quantum_ns` = 1000000, `power_gate` = {state 1, seton true}, `darwin_vclock_ns` = 112000000.
- **Darwin at the gate** (`m2-dram` `dw.log`): "mfs5 CSIO slave armed #1 (SMR 0x41 SCR 0x5b), power state 0x00000001 = 1 (icount 65546)". The summary records this line as `power_on.mfs5_first_enable`.
- **0x6B** (`m2-dram` `dw.log`, one line): "mfs3 address 0x6b (wire 0xd6): 0x6B stand-in ACKs the address [A] (icount 21940)". The summary records the `i2c_lines` (lines naming the 0x6B stand-in or the addressed device).
- **AP InitCom XFER #1 after the gate** (`l-gates` `dw.log`): "XFER #1 seq 1, 128 bytes, received: AP byte0 0x11, Darwin byte0 0x10 crc field 0x8d36 (icount 66706)". The AP got byte 0 = 0x10 from the slave that Seton armed.
- **Later XFERs.** The next XFERs in the same run are "TX underrun" (Darwin byte 0xFF): see E6700022 section 5.
- **E3 heads**: unchanged (`k-e3-*`, `l-e3-*`, `m-e3-*`: 145,053,219 default and 145,058,138 `scu-seed=off`).

## 5 Open items

- [U] The supply-enable signal the gate stands in for [A]. Cheapest unlock: a camera observation of the real rail-enable with an owner go-ahead, tied to F32-H8.
- [U] The identity and register map of the device at 0x6B (the stand-in only ACKs writes). Cheapest unlock: the Darwin-side firmware table entry for the device, decoded offline.
- [U] Darwin's TX underruns after XFER #1 (re-arm timing), see E6700022.
- [O-neg] The `darwin-power-gate-timeout` and `darwin-power-gate-unavailable` stops were not triggered in the receipts above; they are coded and unit-tested in the launcher.

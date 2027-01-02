# a6700-poll-oracle

Explains a hardware wait from a recorded loop. Given a `window_trace` run directory, it finds the
loop that the CPU is repeating at the end of the trace, slices the condition of each exit branch
back to the reads that feed it, solves that condition for the values that leave the loop, and
attaches the context of the loop (device writes before it, the IRQ handler that writes a RAM flag,
and a timeout bound).

The output is an analysis aid. Each exit is a labelled candidate condition ("`derived_by`:
`poll-oracle`"). The hardware value is still decided from evidence; nothing is generated or imported.

## Build and test

```sh
cargo build --release
cargo test
```

The binary is `target/release/a6700-poll-oracle` (the `target/` folder is git-ignored). Rust
stable only, no dependencies, no Python.

## Usage

```sh
target/release/a6700-poll-oracle explain RUN_DIR [--pc STALL_PC] [--json OUT]
```

- `RUN_DIR`: a window_trace output directory (see below).
- `--pc STALL_PC`: explain the loop that contains this PC (the last record at that PC is the cut).
- `--json OUT`: also write the JSON report to `OUT`. The text report always goes to stdout.

Exit status 0 when a loop was found (exits may still be none), 1 on a missing input or when no
repeating PC cycle exists at the end of the trace.

## Inputs and setup

The tool reads the window_trace tables of format version 2 (`A6700TR1`, record size checked, other
versions refused). Record a window with the `--window-trace` launcher option and an `insn=LO-HI`
window around the stall (`docs/A6700_SESSION_SETUP.md`, section 3.11; the plugin is built in the
`emulators` checkout). The window must cover at least two iterations of the loop.

Required in `RUN_DIR`: `meta.json`, `mmio.bin`, `irq.bin`, and at least one of `insn.bin` (AArch32
and Thumb-2 records), `insn64.bin` (AArch64) or `insnm.bin` (M-profile). A missing input stops the
tool with one message that names it, for example:

```
missing input: RUN_DIR/mmio.bin (a window_trace run directory needs it; see README.md, Inputs and setup)
```

The three instruction streams are merged by icount (stable: each stream keeps its file order).
Registers are the values before each instruction. The flags follow window_trace.c: `insn.bin`
bit 1 = every register read succeeded, bit 0 = Thumb; `insn64.bin` and `insnm.bin` bit 0 =
every register read succeeded. A record whose state is unknown makes a condition that uses it
partial.

A load's value is taken from the next record's destination register only when that record is the
load's successor in the same stream and no `irq.bin` entry lies between the two icounts. Otherwise
the value is unobserved and the condition is partial, never exact. `insn.bin` memory effects are
used directly.

Interrupt entries are written with INTID `UINT32_MAX`. A-profile: the INTID of a handler window
comes from the next GIC acknowledge after the entry, and the window closes at the end of interrupt
of that INTID. A store is credited to an IRQ only when its INTID is known; otherwise it is reported
as inside an interrupt handler with the INTID unknown.

M-profile never writes GICC_EOIR, so its windows would never close. The storing record's own xPSR
decides instead (IPSR bits 8:0): 0 is thread mode, 1 to 15 is a named system exception, and 16 or
more is IRQ (exception - 16).

## Output

Per exit: `pc`, `isa`, `kind` (`mmio-poll`, `ram-flag`, `timeout`, `wfi`, or `concrete` / `unknown`
when the condition has no hardware source or the slice is not decoded), `confidence` (`exact` or
`partial`), `addresses`, `device`, `expression`, `sources`, `satisfying` (closed form, bit field, or
the scanned witnesses), `mask`, `value`, `observed`, `preceding_device_writes` (stores to the same
4 KiB page before the loop), `bound` (timeout estimate), `ram_writers` (stores to a RAM flag,
attributed to an IRQ handler through `irq.bin` when they fall in one), `multi_symbol`, `notes`.
A WFI or WFE loop reports only what `irq.bin` recorded (enables, acknowledges, end-of-interrupts).

The report ends with the limits. Values are what the firmware accepts under the loop, not what the
hardware does. Several device or RAM reads that decide one exit are a multi-symbol condition and
are not collapsed.

## How the condition is solved

- The backward slice runs over the last iteration only. Registers and flags that are read before
  they are written come from the trace (concrete). Unsupported ops in the slice make the condition
  partial; the report names the instruction.
- MMIO, RAM and timer reads are symbols; everything else folds to the trace's constants.
- One symbol: closed form for `E == k` and `E != k` when `E` is built from the symbol with AND, OR,
  XOR and logical right shift by constants (bit tests, field compares, masked equality, DGU-style
  `(v & AND) | OR`). Anything else: an exhaustive scan of the symbol's domain from 0, stopped after
  four witnesses. A 64-bit symbol has no scan.
- Several symbols: reported as a multi-symbol condition, partial.
- No z3 and no SMT solver.

## Decoder subset

Own decoders in `src/a64.rs`, `src/a32.rs` and `src/t32.rs`. Loads and stores (immediate offset,
literal), logical and add/sub (immediate; shifted register with a constant shift), moves (movz,
movn, movk, movw, movt), bitfields (ubfm, sbfm, bfm and the ubfx, sbfx, ubfiz, bfi aliases), csel and
cset, ccmp and ccmn, conditional and unconditional branches, cbz and cbnz, tbz and tbnz, bl, br, blr,
ret, bx, blx, adr and adrp, wfi and wfe, barriers, the generic timer reads, and the T32 IT block
(the condition of an IT-block instruction comes from the record's ITSTATE).

Gaps (each gives `unsupported op at PC; condition partial` when it is in a slice): register-offset
loads, pre- and post-indexed forms, register-shifted register operands, rotate and RRX operands,
bic and orn with registers, adc and sbc, multiply and divide, ldm, stm, push, pop, the A64 invert
forms, A64 shifts by a register, and any system register other than the two timers.

## Tests

`cargo test` runs 17 tests: 12 on synthetic traces (the fixtures and the report), and 5 on the
decoders, the solver and the missing-input and no-loop error paths. The synthetic traces are binary
tables built in `src/fixtures.rs` from hand-written encodings (no firmware bytes,
no copied firmware sequences; only MMIO and RAM addresses are real-looking values). They cover a
bit-field compare poll after a start-bit write (A64), a bit-test poll with a timer timeout (A64),
a masked-equal poll with an AND/OR transform (T32), a single-bit poll (A32), a RAM-flag wait with
an IRQ handler writer (M-profile), a two-read multi-symbol condition, an unsupported op (partial),
a counter loop bound, and a mixed-state run (A64 records then an A32 loop, merged by icount).

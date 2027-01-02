# E6700026 - ILCE-6700 power-on launcher reads the camera kernel's klog ring at every stop (plan M); the old-state run n-long shows the kernel idle from 1.96 s with the CP still in its ROM monitor

**Date:** 2026-12-15 (session) · **Round:** E6700026 · **Type:** tooling record (launcher readout) and observation of old-state runs (host-side emulator runs; no write to the camera, no camera access of any kind). Follows E6700025 (frontier F32).

Labels: [O] observed in a run log, register dump or run summary (run name and file given), [I] inferred, [A] chosen or assumed, [U] unknown, [O-neg] searched and absent.

## 1 The readout (plan M, prism-research commit c7da4a132) [O] and [I]

- The power-on launcher (`venv/bin/python -m tools.research.a6700 power-on`) reads the camera kernel's own log ring at every stop: `collect_stop` dumps the AP DRAM range at `0x4_0004_0000`, size `0x20000` (128 KiB), to `run/ap-klog.bin`; the decoded text goes to `run/ap-klog.txt`. A failed dump is an `errors` entry and never fatal.
- Ring layout as read from the m2-dram capture (E6700025 section 1, item 8): ASCII `klog` at `+0`, a u32 little-endian length at `+4` equal to the exact text length (`0x30A2` = 12450), a zero u32 at `+8` (meaning [U]), and plain printk text from `+0xC`. The kernel writes its own header on first init ("magic wrong nbit: 20").
- Summary field `kernel_log`: `status` (`ok` or `empty`), `reason` when empty (`no-dump`, `bad-dump`, `all-zero`, `no-klog-magic`, `no-text`; plan M reviewer note 2 keeps a wrong ring address from hiding as "empty"), `header`, `lines`, `last_timestamp_s`, `tail` (last 20 lines), `wrapped`, `length_field`, `text_to_first_nul`. The end-of-run line is `kernel log: N lines, last <line>`.
- Run `m3-klog` (build `6ed46cfb03b2-78eb5963`, budget 3 s, AP guest time 3.007 s, stop `budget`): `kernel_log` status `ok`, 156 lines, last timestamp 1.962042 s. The file `ap-klog.txt` holds `Brought up 4 CPUs` and ends with `[    1.962042] backup.ko: ** NO SAVE MODE **`. This is the first readout of the full kernel text from a power-on run.

## 2 The old-state stall: n-long, the kernel idle after 1.96 s [O]

Run `n-long` (build `6ed46cfb03b2-78eb5963`, budget 15 s, AP guest time 15.012 s, stop `budget`). It ran before the readout existed, so its kernel text comes from the same state in `m3-klog`.

- [O] Kernel text: the last timestamped line is at 1.96 s, the same state as `m3-klog`.
- [O] `ap-regs.txt`: all four AP cores at `PC=0xFFFFFF8008093028`, `PSTATE=0x600001C5` (EL1h), with the same idle-loop register pattern on every core. [I] This is the kernel's idle path (`cpu_do_idle`; the kernel image decode names the `wfi` at `0xFFFFFF8008093024`). All four cores are idle for the rest of the 15 s.
- [O] `cp-regs.txt`: the CP core 0 is at `PC=0x00000000FFFF187C`, the Cetus ROM monitor range (E6700006). The CP never left its ROM monitor in 15 s.
- [O-neg] No userspace output: `ap-uart0.log` is 0 bytes, and no timestamped userspace line appears in the kernel text.
- [I] The old-state stall is therefore a state where the AP kernel has nothing to run and the CP has not booted. The CP never booted because the loader skipped the CP push (E6700027, F32-H6 refuted; F32-H10 supported). Whether PID 1 starts on the new path is still F32-H2 (open).

## 3 Other runs read with the readout [O]

- `o-strap` (build `6ed46cfb03b2-78eb5963`, 0.384 s AP time): `kernel_log` status `empty`, reason `all-zero` (the kernel had not started at the stop).
- `n-pred` (build `6ed46cfb03b2-78eb5963`, 1.084 s AP time): `kernel_log` status `ok`, 138 lines, last timestamp 1.042595 s. That line is the kernel's `Freeing unused kernel memory` line (E6700025 section 1, item 6), so the budget stopped the run just after the root mount.

## 4 Claims and frontier

- Map claim C6700026 (E6700026): the launcher reads the klog ring and the old-state AP cores sit idle from 1.96 s; the kernel text is [O], the causal reading is [I].
- Frontier F32: F32-H10 (new, supported) records the old-state cause; F32-H2 keeps the userspace start open with the discriminator moved to a run that reaches the kernel's init on the new path.

## 5 Not decided here

- [U] The layout of a wrapped ring (`wrapped: true`) is not observed in any run cited here; no receipt in this record shows a wrapped ring.
- [U] The meaning of `+8` in the ring header.

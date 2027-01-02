# a6700-ap-tasks

Offline process / thread / VMA walker for the AP half (Linux 4.9, arm64, 39-bit VA) of a co-sim
pair rung (F-171). Read-only; no machine runs. Fails closed: any failed check prints
`a6700-ap-tasks: <check>` and exits 2, with no partial listing — unless `--offsets` supplies the
field or `--lenient N` is given for a live, non-atomic RAM image (below).

## Inputs and setup

- Build (once per host, on the side that runs it): `cargo build --release --manifest-path tools/native/a6700-ap-tasks/Cargo.toml`
- Kernel symbols: `artifacts/a6700-boot/analysis/vmlinux-kallsyms.txt` (nm format, from
  `vmlinux-kallsyms.elf`, `docs/A6700_SESSION_SETUP.md` section 2.6) or `--kallsyms FILE`.
  Needs `init_task`, `_end`; uses `swapper_pg_dir` and `kimage_voffset` when present.
- Memory, either: `--rung NAME [--store DIR]` (run from the repository root, in WSL; spawns
  `python3 -m tools.research.a6700_ram --ap --serve`, the existing qcow2/vmstate reader, so no
  second snapshot reader exists), or `--raw FILE [--raw-base PA]` (flat RAM image, default base 0x400000000).

```
a6700-ap-tasks --rung f085-e81501 --store ~/a6700-store [--pid N] [--threads] [--show-offsets] [--json]
```

Real (non-atomic) RAM image: a capture taken live over minutes can show stale list back links and
comms caught mid-rename. `--offsets` supplies the located fields (each supplied field is used
as-is, its detection check skipped) and `--lenient N` tolerates up to N anomalies as `[warn]`
lines; example on the 2026-12-13 ILCE-6700 capture (see
`artifacts/a6700-boot/analysis/notes/wifi-shell-20261213/real_ram_tasks.txt`):

```
a6700-ap-tasks --raw artifacts/dumps/a6700-ram-20261213/ram_0x400000000_4GiB.bin \
  --offsets artifacts/dumps/a6700-ram-20261213/offsets.txt --pid 534 --threads --uipc-queues --lenient 32
```

Note: the 2026-12-13 RAM image was read with `busybox dd` of 1 MiB per call through `/dev/mem`; the
capture is an input for offline parsing.

`--lenient N`: with it, up to N hard anomalies — a broken or unreadable back link in any walked
list, and (in detection of an unsupplied field) a cycle whose comm is not printable — become
`[warn]` lines on stderr instead of exit 2; past the budget the run still fails closed. An
unprintable comm found while walking warns but never fails the run on its own. A visited set plus
the node cap mean no walk can loop forever. Without `--lenient`, every check keeps failing closed.

`--read-user PID:VA:LEN` (LEN 1..4096) prints a hex dump of that process's user memory and exits. `--threads --uipc-queues`
adds one line per thread whose last syscall is `ioctl` (nr 29) with cmd `0xffffffff80000007` or `0xffffffff80000001`:
`tid comm|-|29 fd cmd arg2|q=0x........|16 bytes hex at arg2` (`q` = first little-endian u32). Both use the thread-group
leader's `mm`; an unmapped page is an error (`--uipc-queues` prints `unreadable: ...` on that line).

Output: per task pid (tgid), tid, comm, state, a wait hint and the saved kernel PC with the first
kernel frames. `--pid N` lists that process's threads and its VMA table (start, end, perm, flags, file).

## How each offset was derived (GPL tree `artifacts/sony-gpl/ilce-6700-v200/src/linux-kernel`)

Config facts from its `.config`: `ARM64_4K_PAGES`, `ARM64_VA_BITS=39`, `THREAD_INFO_IN_TASK=y`,
`VMAP_STACK=y` (kernel stacks are vmalloc addresses, so reads walk `swapper_pg_dir`; THREAD_SIZE
is 0x4000 per `asm/memory.h`), `NR_CPUS=4`, `SCHED_INFO` off, `KASAN` off, no KASLR.

- `task_struct` fields (`state stack tasks pid tgid thread_group comm mm cpu_ctx_pc`) depend on
  config, so they are **located in the snapshot** from anchors, each an [O] check with its candidate
  count (`--show-offsets`): `comm` = the one `swapper` string in `init_task` (checked `swapper/0`);
  `tasks` = lowest `list_head` whose cycle has printable comm everywhere (back links checked);
  `stack` = slot holding an image VA in `init_task` and a page-aligned kernel VA in every other task,
  `state` the member before it (4.9 `sched.h`); `mm` = 0 in `init_task`, equal to `active_mm`
  in user tasks; `pid`/`tgid` = unique pair, 0 for `init_task`, 1 for the next task, `tgid` next word;
  `thread_group` = first list whose members share tgid; `cpu_context.pc` = the slot where most tasks save a pc in
  `__switch_to` (order x19..x28, fp, sp, pc; fp is `pc-16`).
- `mm_struct.mmap`=0, `vm_area_struct` start 0, end 8, next 16, `vm_mm` 64, `vm_flags` 80, `vm_file` 160,
  `file.f_path.dentry` 24, dentry `d_parent` 24, `d_name.name` 40, `d_iname` 56: computed from the 4.9
  struct definitions; confirmed on walked data (page-aligned ascending VMAs, `vm_mm` equals the mm,
  readable dentry names). `--offsets FILE` (lines `name = number`) overrides when a check fails;
  a field supplied there is used as-is and its detection check is skipped, which is what a live,
  non-atomic image needs (its stale links can fail a detection check the supplied offset already
  answers).
- `pt_regs` (syscall hint): `task_pt_regs(p) = stack + THREAD_SIZE - sizeof(pt_regs)` (`processor.h`),
  `sizeof = 0x140` (regs, sp, pc, pstate, orig_x0, syscallno, orig_addr_limit, unused, stackframe[2]),
  `syscallno` at +0x118, x8 at +0x40. [O] on a rung: pstate 0x60000000 at regs+0x108, syscallno equals x8.
- Address translation: `_text`..`_end` by `kimage_voffset` (checked against `--text-pa`, default RAM base + 0x80000);
  other kernel VAs by a 3-level 4 KiB walk; linear map = `VA - PAGE_OFFSET + 0x400000000` (checked
  against `memstart_addr` when the symbol is present). Absent pages are errors.
- Wait hint: syscall name and first args from the saved `pt_regs` (futex: uaddr, op, val), plus a
  frame-pointer unwind from the saved fp. [I] only: it describes the last syscall entry, not a guarantee the
  task still sleeps there.

## User memory (`--read-user`, `--uipc-queues`)

`mm_struct.pgd` is at +0x40 (4.9: mmap, mm_rb, vmacache_seqnum, get_unmapped_area, mmap_base, mmap_legacy_base,
`task_size` at +0x30, highest_vm_end, pgd); override `mm_pgd` with `--offsets`. [O] check: pgd is a page-aligned linear VA
and `task_size` is page-aligned and <= 1<<48. VA width is 39 (3 levels) unless `task_size` > 1<<39 (then 48, 4 levels).
4 KiB granule; block descriptors at L1/L2 are honoured; invalid entries are errors. PA goes through the same RAM read path
(`--rung`/`--raw`, base 0x400000000). Tested on constructed tables (`src/usermem.rs`).

## Kernel modules (F-203)

`--modules` lists the loaded modules from the kernel `modules` list (symbol `modules` in the kallsyms file):
name, core base and size. `struct module` fields used: `list` at +8 and `name` at +24 (4.9 layout); the
`core_layout` {base, size} offset is located as the first 8-aligned offset where every module has a
page-aligned base and a size that contains the `struct module` itself, and the tool stops when none or
several offsets fit. `--gate FILE.ko SYMBOL[+OFF]` recomputes the module's core section layout
(`layout_sections`), requires it to round to the loaded size, and prints `LABEL abs 0xADDR`.
`--write-maps FILE [--avcam av-cam.bin]` writes `/proc/<pid>/maps` style lines (modules and `av-cam.bin` at
`0xffffffc001000000`) for `a6700_gate_hits --maps`. Tested on constructed memory and a constructed `.ko`; a
real-rung run is still open.

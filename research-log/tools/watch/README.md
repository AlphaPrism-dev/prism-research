# watch: one reusable read-only TCG plugin

`loop/tools/watch/` replaces the throw-away plugins from L0155-L0165
(`pchit.c`, `rep.c`, `e1.c`, `rt_watch.c`, `e1b.c`, `rt_caller.c`) with a
single configurable plugin. It is read-only: it never writes guest memory and
uses `QEMU_PLUGIN_CB_NO_REGS` only (the `R_REGS` path of this QEMU segfaults).

## Build

```sh
loop/tools/watch/build.sh loop/builds/L0147
```

`build.sh [qemu build dir]` compiles `watch.c` into `loop/tools/watch/watch.so`
against `<build>/include/plugins/qemu-plugin.h`. Same link model as
`loop/scratch/L0155/task.md`: glib symbols resolve from the QEMU executable at
load time, so no `-lglib` is linked.

## Run

```sh
loop/tools/watch/run.sh <name> <pal|ntsc> "<plugin args>" [qemu build dir]
```

One boot exactly like `loop/scratch/L0164/run_one.sh`, into
`loop/scratch/watch-tool/<name>/` (`run.log`, `serial.log`, `qemu/`). It prints
the `Backup.bin` SHA-256 and PASS/MISMATCH against the known badge
(PAL `8f22e5e7...b30a22f`, NTSC `13345a90...081232d`), deletes the disposable
qcow2, and exits with QEMU's status (`124` = `TIMEOUT` reached).
`TIMEOUT` overrides the 300 s wall timeout. `WATCH_QEMU_SRC` overrides the
source tree holding `run.sh`; by default it uses `$R/qemu-a6400`, except that
PAL falls back to the L0165/L0164 worktree because the main checkout predates
the `TV_SYSTEM` rewrite (L0143). A PAL run refuses a source tree that cannot
apply `TV_SYSTEM`, so a mislabelled PAL/NTSC boot cannot happen silently
(L0152). The plugin must be built first. Run only one QEMU at a time.

## Syntax

Arguments are comma separated (`-plugin file,args`); `run.sh` also accepts
spaces and converts them to commas. `0x` and decimal are accepted; lengths
default to 1.

| argument | meaning |
|---|---|
| `pc=0xADDR` | log every execution of this PC (`WATCH exec pc=... cpu=...`) |
| `at=0xADDR` | log every memory access made by this instruction PC (`src=at`) |
| `w=0xADDR:len` | log stores overlapping `[ADDR, ADDR+len)` (`src=w`) |
| `r=0xADDR:len` | log loads overlapping `[ADDR, ADDR+len)` (`src=r`) |
| `peek=0xPC:0xADDR:len` | on execution of `PC`, dump `len` bytes at `ADDR` with `qemu_plugin_read_memory_vaddr` |

Output is one line per event on stderr, flushed, so it interleaves with the
model's `CAMPIG t=...ms` lines in true event order. `pc=`/`at=` add callbacks
only on the named instructions; `w=`/`r=` ranges are watched globally and are
the only case where the translator instruments every instruction for memory
(QEMU plugins have no address-watchpoint API). An `at=` PC is instrumented
once, never twice.

## Examples

### 1. Reproduce L0165 `rt_pal` (publisher + record writes)

```sh
loop/tools/watch/build.sh loop/builds/L0147
loop/tools/watch/run.sh l0165_rt pal \
  "pc=0x63bfdf48 w=0x64428154:0x290"
```

`pc=0x63bfdf48` is the publisher entry the L0165 stub calls; the `w=` range
covers the L0165 record (`REC_LO..REC_HI`) and its global callback reports the
writer PC, so the publisher copy store appears as
`WATCH mem pc=63dd9bfe ... src=w`. Expected (see `check.txt`): the publisher
executes on the CamPig u1 IRQ acks and the copy store writes the record at
`0x64428296` / `0x644283de`; in `rt_pal` that is two dispatches near CAMPIG
`t=2657` and `t=2697 ms`, matching
`loop/scratch/L0165/rt_caller_trace.txt` (PAL occasionally publishes three
times, as `pal2` did).

### 2. Reproduce the L0164 E1 pass table

```sh
loop/tools/watch/run.sh l0164_e1 pal \
  "pc=0x63bd5ad8 at=0x63b9c666 at=0x63bd5b26 at=0x63bd577a at=0x63bd577e at=0x63bd57e4 at=0x63bd5806 w=0x6440b0ba:2 w=0x6434cdde:2"
```

`pc=0x63bd5ad8` is the pass entry; the `at=` PCs are E1's `sl`, `ce`, `m2c6`,
`ctr_rd`, `force` and `bc8` loads/stores; the two `w=` ranges are the
flag-rule counter (`0x6440b0ba`) and the report halfword (`0x6434cdde`). The
resulting events are the rows of `loop/scratch/L0164/check.txt` (pass number,
load values, `bc8`, counter/report writes), tagged `src=at` / `src=w`.

### 3. Dump memory at a PC (peek)

```sh
loop/tools/watch/run.sh l0165_peek pal \
  "pc=0x63bfdf48 peek=0x63bfdf48:0x64428154:16"
```

Each time the publisher is entered, dumps the first 16 bytes of the event
record (`WATCH peek ... bytes=<hex>`), e.g. to see the record header/fields
without a debugger. `peek=` never writes memory and does not use registers.

## Perturbation warnings (from `loop/LESSONS.md`)

- **L0152** - gdb breakpoints change the behaviour being measured: 15
  breakpoints suppressed the PAL CamPig teardown entirely; a reduced set still
  altered it (PAL yes, NTSC once in 5). This plugin exists so ordering and
  write questions do not need gdb. Compare any instrumented run against an
  unprobed trace, and always check `Backup.bin` (PAL `8f22e5e7` / NTSC
  `13345a90`) first: L0152's pal/pal2 runs had the NTSC backup by mistake.
- **L0155** - a TCG plugin with exec+mem callbacks, `NO_REGS`, writing to
  stderr gives unperturbed event order (the same stream as the `CAMPIG`
  lines). Do not add register reads: `handover_guard` segfaults with `R_REGS`
  on this QEMU. Use plugins, not gdb, for ordering questions.
- **L0158** - plugin overhead shifts end values and timing: PAL's end value
  moved between `0x326` and `0x323` with plugin overhead, so log producer and
  consumer in ONE boot rather than comparing across boots. Expect dispatch
  times to move a few ms versus another plugin's trace; the pair/count and
  order are the stable facts.

Also (L0153/L0144): a watch that sees nothing proves nothing unless the run
reaches the same boot state (`run.log` milestones: entry-force applied, camera
up) as the reference run. And one QEMU at a time; leave none running.

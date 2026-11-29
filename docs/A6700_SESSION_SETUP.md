# ILCE-6700 (`sony-a6700`) session setup

Start-of-session checklist for work on the ILCE-6700 QEMU machine and its Ghidra project.
It covers environment checks, the shared Ghidra MCP server, probe conventions, where the
current state lives, and how parallel agents divide the work. Research results belong in
evidence records and the [qemu-a6700 map page](map/qemu-a6700.md), not here.

## 1. Checklist

1. Run the read-only preflight from the repository root:

   ```sh
   python3 -m tools.research.a6700_preflight
   ```

   It prints a PASS/WARN/FAIL table and exits 1 on any FAIL. It checks the QEMU binary
   (`QBIN`), the eMMC base and `Backup.bin` selected by `A6700_EMMC` / `A6700_BACKUP`, the
   other boot inputs, running `qemu-system-aarch64` processes (pid, elapsed time, run
   directory, gdb port, HMP/serial sockets), gdb ports 1234-1240, the Ghidra MCP unix
   socket(s) and TCP 8089, free disk and memory, the Python interpreter and modules, and
   the newest analysis reports. It starts, stops and modifies nothing. Ports are tested
   by a local bind, never a connect: opening a QEMU gdbstub connection pauses that guest.
2. A running QEMU in the table belongs to someone until shown otherwise. Kill a QEMU only
   if your own session started it. If an orphan blocks you, report its pid and run
   directory to the session owner instead.
3. Read the map first: `python3 -m tools.research.knowledge_map query <term>` and
   [map/qemu-a6700.md](map/qemu-a6700.md), then the newest handoff and reports (section 4).
4. Check the Ghidra MCP server state (section 2) before planning static work.

This host has no repository `.venv`/`venv`; the preflight reports the interpreter it ran
under. `capstone` is needed by several disassembly helpers; a WARN for it is expected
until it is installed into the interpreter you use. Homebrew `python3` lacks `unicorn`,
`capstone` and `pyelftools`, so about 150 test modules fail to import under it; run the full
suite with the QEMU build venv instead (3,030 tests OK, 366 skipped on 2026-11-29):
`~/qemu-a6700-build/venv/bin/python -m unittest discover -s tests -q`.

## 2. Ghidra MCP

One shared headless GhidraMCP 7.1.0 server serves the project
`~/ghidra-projects/a6700-headless.gpr`. It is started by
`artifacts/tools/ghidra-mcp/run-headless.sh` (Homebrew Ghidra, `-Xmx4g`, TCP
`127.0.0.1:8089`) and also listens on a unix socket
`$TMPDIR/ghidra-mcp-$USER/ghidra-<pid>.sock`. Do not start a second server against the same
project; it is locked by the running one.

### 2.1 Calling it

The `ghidra` tools are Code Mode tools: call them only inside `execute`, and discover them
with `search`:

```js
const r = await search({ query: "decompile function", namespace: "ghidra" });
const p = await tools.ghidra.list_open_programs();
```

When more than one program is open, pass `program=` on every call; omitting it is an error.
Useful entry points: `list_instances`, `list_open_programs`, `list_project_files({folder:"/"})`,
`open_program`, `analysis_status`, `search_tools`, `check_tools`.

### 2.2 Tool groups

Only `function`, `listing` and `program` load by default. Load the others you need before
calling their tools:

```js
await tools.ghidra.list_tool_groups();
for (const g of ["xref", "symbol", "analysis", "datatype", "comment"])
  await tools.ghidra.load_tool_group({ group: g });
```

Available groups: `analysis`, `comment`, `datatype`, `decompile-tree`, `documentation`,
`emulation`, `function`, `getter`, `headless`, `listing`, `malware`, `program`, `project`,
`server`, `symbol`, `utility`, `xref`. Loading is server-wide, so another agent may already
have loaded them; `check_tools` tells you whether a tool is callable now.

### 2.3 Address conventions

| Program | Ghidra image base | Ghidra address |
| --- | --- | --- |
| `.so` / `.ko` (from `artifacts/a6700-boot/analysis/usr_full/`) | `0x100000` | ELF VA + `0x100000` |
| `im.elf` | `0x400000` | ELF VA (linked at `0x400000`) |
| `vmlinux.bin` | `0x0` | raw image offset; only ksymtab symbols are named |
| `vmlinux-kallsyms.elf` | `0xffffff8008080000` | kernel virtual address (matches `/proc/kallsyms`) |

Convert before comparing with `objdump`, gdb, guest `/proc/<pid>/maps` or report addresses,
and state which convention an address uses in every record.

### 2.4 Programs and analysis state (2026-11-29)

The project holds 135 programs: `im.elf`, `bootin.elf`, `sen.elf`, `ulogio.elf`,
`vmlinux.bin`, `vmlinux-kallsyms.elf`, both `av-cam-a6700*.elf`, the libraries `appFw.so`,
`AdjChkConfig.so`, `libObj.so`, `libgpe.so`, `libIMDB.so`, `libmpr.so`, `libosal_uipc.so`,
and all 120 kernel modules from `usr_full/kmod`. Most other `/usr/lib` libraries are
**not** imported; check `list_project_files` before assuming one is missing from the
firmware.

Known analysis gaps (details and workarounds in section 2.6):

- `/appFw.so` (89 MB) is not auto-analysed in the shared project: about 1,948 functions.
  Use the fully analysed copy in `a6700-appfw-full.gpr`, or create the function at the
  address and cross-check callers with `llvm-objdump`.
- `vmlinux.bin` is a raw image with only ksymtab symbols; use `/vmlinux-kallsyms.elf`.

Do not run full auto-analysis of large programs (`appFw.so`, `vmlinux.bin`,
`av-cam*.elf`) in the shared instance: it blocks every other agent for a long time and
competes for the 4 GiB heap. Analyse a bounded address range, or use a separate project
(for example `~/ghidra-projects/a6700-appfw-full.gpr`) agreed with the session owner.

### 2.5 Importing a binary

Import from the extracted tree, not from `/tmp` copies, so the source path stays
stable:

```js
await tools.ghidra.import_file({
  file_path: "<repo>/artifacts/a6700-boot/analysis/usr_full/lib/<name>.so",  // absolute path
});
```

Keep the `0x100000` base for `.so`/`.ko` so addresses match the other programs. Check the
file was not already imported, and import only what your task needs.

### 2.6 Ghidra tooling status

Audited 2026-11-29 (GhidraMCP 7.1.0, Ghidra via Homebrew).

| Item | State | Use |
| --- | --- | --- |
| Shared server | `run-headless.sh`, `-Xmx4g`, TCP 8089 + unix socket, project `a6700-headless` (135 programs) | All agents; never restart it while others work |
| Tool groups | only `function`, `listing`, `program` load at server start | Load `xref`, `analysis`, `datatype`, `symbol`, `comment` first (section 2.2) |
| `/appFw.so` (shared) | not analysed, ~1,948 functions | Bounded work only; never `reanalyze` here (~29 min in the shared heap) |
| `~/ghidra-projects/a6700-appfw-full.gpr` | `/appFw.so` fully analysed: 93,477 functions, 469,560 symbols | Open it in a **second** server (below) for appFw xrefs/decompiles |
| `/vmlinux-kallsyms.elf` | ELF rebuilt by `vmlinux-to-elf` from `vmlinux.bin` (kernel `4.9.337-scel+`, base `0xffffff8008080000`): 41,265 kallsyms symbols, not auto-analysed | Use instead of `/vmlinux.bin` for kernel names; source and listing in `artifacts/a6700-boot/analysis/vmlinux-kallsyms.{elf,txt}` |
| Kernel modules | all 120 `usr_full/kmod/*.ko` imported and analysed (`compass.ko` is a 2 KiB stub with 0 functions) | Base `0x100000`; `.text` usually starts a little above the base (e.g. `dmm.ko` `.text` = `0x100028`) |
| Userland | `bootin.elf`, `sen.elf`, `ulogio.elf`, `AdjChkConfig.so` analysed; `libmpr.so` imported without analysis | Import other `/usr/lib` files on demand (section 2.5) |
| `/im.elf` | imported from a `/private/tmp` copy | Hash-check it against `usr_full/bin/im.elf` before citing; re-import from `usr_full` if they differ |

**Second server for the fully analysed appFw.** The bridge keeps one global connection,
so `connect_instance` on the shared bridge switches **every** agent to the other instance:
never call it there. Instead start a second server on its own port and register it as a
separate MCP server (its own bridge process), when memory allows (`a6700_preflight` memory
row; the project database is ~885 MB):

```sh
# copy run-headless.sh and lower -Xmx to 3g first if QEMU is running
PORT=8090 sh artifacts/tools/ghidra-mcp/run-headless.sh \
  --project ~/ghidra-projects/a6700-appfw-full.gpr --program appFw.so
GHIDRA_MCP_URL=http://127.0.0.1:8090 GHIDRA_MCP_PROJECT=a6700-appfw-full bridge-mcp-ghidra
```

**Other host tools.** There is no repository `venv/`; `python3` (Homebrew) runs
`knowledge_map` and `symbol_index` but lacks capstone, unicorn and pyelftools.
The QEMU build venv (`~/qemu-a6700-build/venv` on the reference host) has capstone 5.0.7, unicorn 2.1.4 and pyelftools (the
repository pins capstone 5.0.9). `vmlinux-to-elf` lives in its own venv under
`artifacts/tools/vmlinux-to-elf-venv`. `llvm-objdump`/`llvm-nm`/`llvm-readelf` are in
`/opt/homebrew/opt/llvm/bin` (not on `PATH`); `dtc` and `lldb` are available; there is no
`aarch64-linux-gnu-objdump` and no gdb, so use `tools/research/gdb_rsp.py` for the gdbstub.

## 3. Probe conventions

- **Observer-free first (E9211).** A claim that execution stops or blocks at a point
  needs one run without gdbstub or single-stepping, made with
  `python3 -m tools.research.a6700_run <new-rundir> --machine-opts ...`, before it is
  recorded. gdb probes perturb the guest. `artifacts/a6700-boot/analysis/hwtimer_probe.py`
  is untrusted for stop claims; use `tools/research/gdb_rsp.py`.
- **gdb only on a free port.** Do not hardcode `-s` or port 1234; an orphaned QEMU keeps the
  port busy and the next probe fails with "Address already in use". Use:

  ```python
  from tools.research.a6700_preflight import free_gdb_port, gdb_args
  from tools.research.gdb_rsp import Rsp
  port = free_gdb_port()
  cmd += gdb_args(port) + ["-S"]          # -gdb tcp:127.0.0.1:<port>
  rsp = Rsp.connect("127.0.0.1", port)
  ```

  If QEMU still reports the port in use (race with another agent), treat the start as
  failed and pick again; do not connect to a port you did not open.
- **New run directory per probe**, with a fresh qcow2 overlay on the raw eMMC base. Never
  boot the base image or reuse an overlay. `a6700_run` enforces both; ad-hoc scripts must
  do the same (`a6700_run.make_overlay_cmd`, `a6700_run.build_qemu_cmd`).
- **Always kill your own QEMU in `finally`.** Start it with `start_new_session=True` and
  end it with `os.killpg(proc.pid, signal.SIGKILL)` followed by `proc.wait()`; never kill by
  name or by pattern.
- Keep a hard wall timeout, record the exact command, QEMU SHA-256 and machine options
  (`a6700_run` writes `summary.json`), and preserve failed runs.
- Delete logs above 50 MB unless needed (`a6700_run` does this unless `--keep-big-logs`).
- **Event-driven, not sleep-driven.** The idle guest uses only a few percent of host CPU,
  so fixed waits waste time. Trigger on a UART marker, a breakpoint hit, or host-side
  quiescence of the QEMU process, never on a guessed duration.
- **Guest reads that are not safe** (observed 2026-11-29, `run-dmm-state-*`):
  - `cat /proc/osal/minfo` oopses the guest kernel in `vpool_dump` [osal_uipc]; never read it.
  - `/proc/udm/dmm_global_que` dequeues and frees a pending message when read; never
    read it. Do not write `/proc/udm/dmm_log`. `dmm_local_que`, `dmm_timer`, `dmm_units`,
    `dmm_info` and `dmm_log` (read) are safe.
  - Guest `/tmp` writes (vfat on `nflasha10`) did not reach the overlay; return data
    over the console, not through guest files.
- **Drain every console socket you open.** A driver that connects to the `-chardev socket`
  console and only `sendall()`s (reading `uart0.log` instead) freezes the whole machine
  after 8,192 bytes of guest output: the macOS AF_UNIX receive buffer
  (`net.local.stream.recvspace`) fills, and QEMU's `qemu_chr_fe_write_all` retries
  `EAGAIN` with `g_usleep(100)` on the vCPU thread while holding the main lock
  (`uart-wedge.md`, 3/3 reproduced; a draining client ran 600 commands / 4.9 MB without a
  wedge). This is a probe bug, not a PL011 model bug. Start a drain thread right after
  `connect()`:

  ```python
  threading.Thread(target=lambda s: [None for _ in iter(lambda: s.recv(65536), b"")],
                   args=(sock,), daemon=True).start()
  ```

  `a6700_run` uses `-serial file:` and cannot hit this buffer limit; note that one ad-hoc
  `-serial file:` boot (`run-appfw-stopdump-2`) stalled at ~5.4 s guest time with an
  idle vCPU polling in `emmc.ko`, which is not yet explained. Earlier conclusions that blamed the
  guest console, the uipc table lock or "output after ~50 s" for a stall
  (`run-dmm-state-1/-3`, `uipc-dump-stall.md`) are superseded by this cause.
- **gdb single-stepping** over frequently hit breakpoints starved eMMC interrupts until
  `va_emmc_reset` panicked (`run-dmm-bp-3`). Prefer one stop with memory reads over many
  step-over breakpoints. `run-dmm-bp-2` (gdbstub, stop at 2,972 bytes, ~100 % CPU) is a
  separate, unreproduced event.

## 4. Where the current state lives

Tracked:

- Evidence records `E9200`-`E9212` in [evidence/](evidence/) and the
  [qemu-a6700 map page](map/qemu-a6700.md).
- [emulators/qemu-a6700/README.md](../emulators/qemu-a6700/README.md): machine build and
  device-model options.

Git-ignored (local only, under `artifacts/a6700-boot/analysis/`; the preflight lists the
newest five):

| Report | Subject |
| --- | --- |
| `HANDOFF-2026-11-29.md` | latest session handoff: current GUI gate and next boundary |
| `HANDOFF-2026-11-28-final.md` | previous session handoff |
| `../notes/a6700-live-partition-recapture-handoff.md` | live partition recapture procedure (firmware capture only) |
| `appfw-gui-gate.md` | why no frame commit reaches GPE queue `0x80820884` |
| `appfw-personality-gate.md` | `cho` selects `AdjChkConfig`, not `AppConfig` |
| `appfw-uxengine-init.md` | UxEngine initialization and the origin of the first draw |
| `waitgraph-6190.md` | which task waits on which UIPC queue |
| `stock-boot-unmodelled-survey.md` | unmodelled accesses, kernel messages and waits in the stock boot |
| `display-output-path.md` | where GPE pixels land and how to see them |
| `gpe-draw-contract-verify.md` | GPE/CMF draw contract against `libObj`/`libgpe` |
| `uipc-dump-stall.md` | a full `/proc/osal/uipc` dump can stall the guest |
| `mttcg.md` | MTTCG speed experiment and its guest crash |
| `a6700-power-micro.md` | power/sub-micro link and WBI2 frames |
| `hwtimer-irq-model.md` | `a6700_run` command shape (section 4) and the hwtimer model |
| `dmm-61003c-server.md` | DMM manager `memmgr` on `0x61003C`: dispatch, defer and reply rules |
| `appfw-post-dmm-gates.md` | ordered AppConfig gates from the DMM allocator to `drawFramebuffer` |
| `cp-producer-survey.md` | CP ("CETUS") link: pcie-if rings, doorbells, missing handshake |

These reports are working notes. When one becomes a conclusion that later work depends on,
summarise it into a tracked evidence record or the map in the same change, with the input
identities and the exact command, and cite the report path as provenance. A conclusion
that exists only in a git-ignored file does not survive a fresh checkout.

## 5. Parallel agents

- **One QEMU-owning agent per gdb port**, and one per run directory. Agents that only
  read logs or run Ghidra do not start QEMU.
- **File ownership per agent.** The session owner assigns files; an agent edits only
  its own. Shared runners (`tools/research/a6700_run.py`, `tools/research/gdb_rsp.py`),
  `emulators/` and the a6700 model sources change only through their owner; other
  agents propose diffs.
- The Ghidra server is shared: no project-wide re-analysis, no closing programs another
  agent opened, and no renames or retypes without the owner's agreement. Prefer
  read-only queries.
- Each agent reports its run directories, pids it started and stopped, and new reports, so
  the owner can update the tracked docs.

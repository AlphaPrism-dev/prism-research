# Red team L0144 (read-only on /home/alex/Bionz-x-research-QEMU/.claude/worktrees/L0144; no QEMU run)

Claim: under TV_SYSTEM=pal the CPU never accesses 0xF30B0004..1C or 0xF30A0000/0C; those accesses in the -d unimp
log are non-CPU (device/DMA) accesses. Basis: the TCG plugin trace (rebuilt NO_REGS variant of
qemu-a6400/tools/handover_guard.c, sources and builds in /home/alex/Bionz-x-research-QEMU/loop/scratch/L0144/)
recorded zero accesses there. Evidence: loop/scratch/L0144/check.txt, trace_table_pal2.txt, palB/trace.log,
unimp/qemu-d.log (lines 1580-1599, 1649-1651, 21166-21168).

Alternative (orchestrator's): they ARE CPU accesses (a write followed by a read-back of the same value is a driver
pattern, the same as block A under NTSC), and the trace missed them, e.g. because the plugin's range filter, its
trace_limit (it flooded on the 0xF30A1284 poll), an early-boot window before the trace armed, or a VA/PA mix-up.

## Your ONE check
1. Read the plugin source(s) the lead used (loop/scratch/L0144/hg_*.c and the handover_guard.c trace code):
   how is the range compared (PA via qemu_plugin_hwaddr_phys_addr? VA?), when does tracing start, and does
   trace_limit stop all tracing once hit? Quote file:line.
2. In the lead's trace logs, find the order of the first traced access and compare with where the 0xF30B lines sit
   in unimp/qemu-d.log (line 1580 of a 1.24 MB log, i.e. very early). Did tracing cover that window?
3. grep the QEMU overlay (qemu-a6400/qemu-overlay/hw/**) for device models that write arbitrary guest PAs from
   descriptor lists (address_space_write / dma_memory_write / ldl_le_phys with a guest-supplied address); could any
   of them produce writes 0x303/0x715 to 0xF30B0004/08 followed by reads?
Save to /home/alex/Bionz-x-research-QEMU/loop/scratch/L0144/rt_check.txt. Verdict: upheld / refuted /
unsupported, at most 10 lines.

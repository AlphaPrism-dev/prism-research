Red team lead L0179. R=/home/alex/Bionz-x-research-QEMU. All loop/ paths are under R. Read-only on the repository and
the lead's worktree R/.claude/worktrees/L0179. Write only under R/loop/scratch/L0179/redteam/ (HOME and TMPDIR inside
it). Nothing outside R. Disassembly stays there: report only register addresses and PCs. Only one qemu-system-arm at a
time; do NOT run R/loop/oracle/oracle.py.

CLAIM (R/.claude/worktrees/L0179/LEAD-RESULT.json, R/loop/scratch/L0179/report.md): with the declared assumption "a
4-byte write of 0 to 0xF3040100 clears 0xF3040110", CPU2 leaves the wait loop 0x637881D2-0x637881DE after sequencer
index 42 (0/67 post-42 samples vs 45/67 in L0178), index stays 42, no new unmodelled offsets or serial faults.

TRY TO FALSIFY, each with your own command and a saved output:
1. Did CPU2 really pass the loop, or never reach it? One full boot of R/loop/builds/L0179 with a gdbstub breakpoint or
   watchpoint showing the +0x100 = 0 write (store near 0x63788398) and CPU2 reaching the code AFTER the loop
   (0x637881E0 or 0x637881EE). (R/loop/scratch/L0178/boot_probe.py takes --gdb-port; rsp_hitcount.py is in
   R/qemu-a6400/tools.) Also say whether the same code waits or sticks again later.
2. The rule fires on EVERY 4-byte 0 write to +0x100, also during boot. Count in the logs when +0x100 is written 0
   before the final state, and whether clearing +0x110 then could change firmware behaviour (is +0x110 read there?).
3. "0xF3040118 read, 91 accesses": is that the firmware or the sampler's own QMP reads (91 samples)? Compare the
   unmodelled/unimp lines of R/loop/scratch/L0179 boot logs with a baseline log from a boot WITHOUT the sampler or
   say that no such comparison exists. List any firmware access that appears only with L0179.
4. Diff R/.claude/worktrees/L0179 against main: only the two owned files? Any test weakened? Does the code change any
   other window (check s->base and s->regs bounds)?

OUTPUT: R/loop/scratch/L0179/redteam/report.md, at most 15 lines, first line VERDICT: upheld / upheld with correction /
refuted, then one line per check with numbers.

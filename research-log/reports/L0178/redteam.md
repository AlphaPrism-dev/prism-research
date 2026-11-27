Red team lead L0178 (diagnosis, no emulator change). R=/home/alex/Bionz-x-research-QEMU. All loop/ paths are under R.
Read-only on the repository and the lead's files. Write only under R/loop/scratch/L0178/redteam/ (HOME and TMPDIR
inside it). Nothing outside R. Disassembly stays there: report only register addresses and PCs.

CLAIM: R/.claude/worktrees/L0178/LEAD-RESULT.json and R/loop/scratch/L0178/report.md: after sequencer index 42 CPU2
waits in a Thumb loop 0x637881D2-0x637881DE (av-cam.bin, load VA 0x635C6000) until MMIO 0xF3040110 reads 0; the
emulator returns 1 forever, so the wait never exits.

TRY TO FALSIFY, each with your own command and a saved output:
1. Disassemble R/artifacts/qemu-a6400/inputs-a/av-cam.bin yourself (objdump in R/loop/tools/arm-root) around
   0x63788180-0x63788200, 0x637883A0-0x63788400 and the veneers 0x63CE78C0-0x63CE78F0. Is the exit condition really
   "[0xF3040110] == 0" (no mask, no timeout, no sleep, no other exit)? What does the call at 0x637881CE write
   (register and value) before the loop?
2. Check R/loop/scratch/L0178/boot2/samples.json: in the 32 post-index-42 samples NOT counted in the loop, where is
   CPU2? Is that consistent with "never exits", or does CPU2 leave the loop (then the claim is wrong)?
3. Check R/loop/scratch/L0178/wp_aif110.log against samples: were the 4 writes before the first in-loop sample? Could
   a write of 0 have been missed?
4. In R/qemu-a6400/qemu-overlay/hw/arm/sony_a6400.c find cxd90045_f304_rules: is 0x0110 a read-back (RF) rule added
   by L0108 (R/loop/findings/F-0108.md)? What did a read of 0xF3040110 return before that rule (catch-all)? State
   whether L0108's model therefore creates this stall.
Optional, only if no qemu-system-arm is running: one full boot with a gdbstub write watchpoint on 0xF3040100 and a
read of 0xF3040110 (see R/loop/scratch/L0178/boot_probe.py), to see the +0x100 write order.

OUTPUT: R/loop/scratch/L0178/redteam/report.md, at most 15 lines, first line VERDICT: upheld / upheld with correction /
refuted, then one line per check with numbers.

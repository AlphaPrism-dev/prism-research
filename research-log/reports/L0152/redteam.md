# Red team L0152 (read-only on /home/alex/Bionz-x-research-QEMU/.claude/worktrees/L0152; no QEMU run)

Claim: no fixed PAL/NTSC branch selects the CamPig teardown. With the same reduced breakpoint set, PAL reaches D's
command-0 case 0x639022c2 (twice, 40.49/45.77 s) and writes CamPig +0x50 04/00 while NTSC does not; the gate before
it (0x6390224a `ldrb [entry+5]; beq bail`, entry 0x6435A37D) reads 0 at 13/13 command-0 D calls in both, and the
same writer 0x639039E8 (`strb r2=1,[r3,#5]`) arms it in both. In ONE light NTSC run (ntscGate2) NTSC also reached
Dcase and CamPig +0x50 went to 0 (not reproduced in ntscGate2b, ntscGate2Meter, ntscChain, ntscMeter). Conclusion:
the teardown is a timing race between the command-0 queue event (writer 0x639039E8) and the periodic E->D call; the
gdb probe load perturbs it. Evidence: /home/alex/Bionz-x-research-QEMU/loop/scratch/L0152/check.txt and run dirs
pal, ntsc, palChain, ntscChain, palGate1, ntscGate1, palGate2, ntscGate2, ntscGate2b, ntscGate2Meter, ntscMeter,
palG1, ntscG1b (result.json, hits.log, run.log each).

Alternatives: (1) the ntscGate2 "NTSC teardown" is not a teardown: en50=0 there comes from another writer or an
earlier/reset state, or the run was not NTSC (check its env/Backup TV_SYSTEM in run.log/result.json); (2) the gate
byte [entry+5] is not the deciding value because the entry address is wrong (0x6435A37D is odd: ldrb of +5 from an
entry base?) ; (3) PAL vs NTSC differ in WHEN writer 0x639039E8 fires (or how often), which is a deterministic
difference, not a race; (4) the observer effect claim is untested: the unprobed CAMPIG_TRACE runs (F-0147/F-0150)
show PAL teardown in every PAL boot and never in NTSC.

## Your ONE check
1. ntscGate2: quote run.log/result.json lines proving TV_SYSTEM (ntsc or unset) and the CamPig log lines that show
   en50 -> 0 (time, writer PC/LR if logged). Compare with ntscGate2b at the same time.
2. Across ALL run dirs, tabulate per run: TV system, Dcase hits, first Dcase time, any +0x50 = 0 write, and hits of
   the writer 0x639039E8 if sampled (count, times). Does writer timing differ systematically PAL vs NTSC?
3. Disassemble 0x63902240..0x63902260 and 0x639039d0..0x639039f0 (/home/alex/Bionz-x-research-QEMU/loop/tools/venv/bin/python
   -I, capstone Thumb; av-cam /home/alex/Bionz-x-research-QEMU/artifacts/qemu-a6400/inputs-a/av-cam.bin, VA base
   0x635C6000) and check the entry address arithmetic ([0x645C95D0] + 0x38*cmd, +5).
4. In /home/alex/Bionz-x-research-QEMU/loop/scratch/L0147/{pal,pal2,pal3,ntsc,ntsc2,ntsc3}/campig.log and
   loop/scratch/L0150/{pal,pal2,ntsc}/campig.log (unprobed by gdb): count boots with a u1 +0x50 = 0 write per TV
   system. This tests alternative 4.
Save to /home/alex/Bionz-x-research-QEMU/loop/scratch/L0152/rt_check.txt. Verdict upheld / refuted / upheld with
correction, at most 10 lines.

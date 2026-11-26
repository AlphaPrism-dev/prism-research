# Red team L0157 — "suppressing PAL's CamPig stop does not move the stall (the stop is not the cause)"

Claim (read loop/scratch/L0157/check.txt): plugin loop/scratch/L0157/nostop.c clears byte 0x6435A37D before the gate
load. Runs log1 (log only), sup1, sup2 (PAL). In sup runs: 0 hits of case 0x639022c2, no u=1 +0x50=0, still index 32
/ 0x8A3C, bit 2 0x032E vs 0x0326; counter 0x6440B0BA never above 0.

Do NOT boot QEMU. Use saved logs, the plugin source and static disassembly. Save to loop/scratch/L0157/rt_check.txt:
1. Re-extract the claimed numbers from the three run.log and seq.log files with your own parsing.
2. Did the intervention really restore a live camera path? In sup1/sup2 after the suppression, count CamPig u=1 IRQ /
   latch events and guest +0x10 re-arm writes (parser loop/scratch/L0147/parse_trace.py), and compare with log1 before
   its teardown and with an NTSC trace (loop/scratch/L0155/ntsc1/run.log). If the IRQ stops anyway, "stop is not the
   cause" is NOT established: say what else clearing the flag could have broken (who waits on that flag).
3. Could the counter writer simply never be reached for another reason (state at S11)? State what the data shows.
Verdict first line: UPHELD, UPHELD WITH CORRECTION, or REFUTED. At most 15 lines.

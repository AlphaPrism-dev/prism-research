# Red team L0175 — try to REFUTE the claim in .claude/worktrees/L0175/LEAD-RESULT.json

Claim: default-off machine property sram-standin backs 0xFE100000..0xFE3FFFFF and lets the AIF accept Y8 spans in
0xFE000000..0xFE3FFFFF; with it on, a normal NTSC boot (no guest write by any probe) shows the 8-column bars after the
130 s press (2/2), off stays black (1/1), same end state 42/0x897F/0. Declared stand-in, not proven hardware (F-0176).
Worktree .claude/worktrees/L0175 (commit f039591), build loop/builds/L0175. Files: loop/scratch/L0175/,
loop/runs/L0175/. All paths under /home/alex/Bionz-x-research-QEMU.

1. Read the diff (git diff main...HEAD in the worktree): with the option OFF, is any region, check, log line or
   behaviour different from before? With it ON, can the AIF or display access anything outside the stated ranges
   (wrap-around, span arithmetic, the 1 MiB boundary)? Any forced value, guest-PC branch or new constant data?
2. Re-run analyze.py (to loop/scratch/L0175/rt_*), open the screendumps.
3. Boots: one with the option on and a run to 300 s (do the bars persist, new errors, exceptions, unimp lines in the
   stand-in range, does the firmware write to 0xFE100000+ for other uses?), one with the option on and NO key press.
4. Evidence record docs/evidence/0731-*: is every sentence supported, and is the assumption stated plainly?
At most 3 boots, one at a time, no source edits. Delete qcow2 and files over 100 MB. Write only
loop/scratch/L0175/rt_*; report in rt_report.txt. Final answer at most 10 lines: UPHELD / UPHELD WITH CORRECTION /
REFUTED and the most serious problem.

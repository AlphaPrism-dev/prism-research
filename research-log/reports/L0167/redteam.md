# Red team L0167 — try to REFUTE: "loaded NTSC runs do not reach the exact index-32 ending (0 of 8)"

Claim files: .claude/worktrees/L0167/LEAD-RESULT.json, loop/scratch/L0167/{check.txt,analyze.py,REPORT.md,driver.log,
runs/}. Read-only; run NO QEMU. Re-parse meta.json/states.json with your own script. Check: (1) every run's final
state and how it was read compared with loop/oracle/oracle.py's method (read only); stall rule (45 s) equal to the
oracle's; (2) whether the load applied really matches F-0120's condition (what perturbed that run: load right after a
unit suite, memory or disk pressure, not only CPU), so 0/8 may not test it; (3) the statistical power: with F-0120 at
1 of 44 and F-0128b at 1 of 8, what rate can 0 of 8 exclude (95% bound); (4) the validation run that passed through
index 32 and settled at 42: what does it mean for "terminal" endings; (5) leftover processes. Write only
loop/scratch/L0167/rt_*; rt_report.txt. Final answer at most 8 lines: UPHELD / UPHELD WITH CORRECTION / REFUTED.

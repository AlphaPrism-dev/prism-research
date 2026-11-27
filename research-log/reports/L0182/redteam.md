# Red team L0182 (read-only; write only /home/alex/Bionz-x-research-QEMU/loop/scratch/L0182/redteam-report.md)

Folder: /home/alex/Bionz-x-research-QEMU/loop/scratch/L0182/ . Claims (report.md, LEAD-RESULT.json in
/home/alex/Bionz-x-research-QEMU/.claude/worktrees/L0182/):
C1. With gic_set_irq+gic_acknowledge_irq tracing, 0/40 taps were zero-read (blocks A on.csv, A2 on-notimestamp.csv);
    without tracing 3/20 (B on-notrace.csv); set-only tracing 1/20 (C on-settrace.csv). Tracing perturbs the race.
C2. In block A, ack133 == delta_i2c_bursts for 20/20 trials.
C3 (orchestrator's reading, check it): in block A irq133.csv, every changed=1 trial has set133_level1 == 3 and every
    changed=0 trial has set133_level1 == 2 (20/20 split). Does the same split hold in block A2 and C, if their
    set counts exist? Is the window [t_tap, t_tap+2 s] the same for all trials, and could the third pulse fall
    outside it only for missed taps (e.g. a later release edge)? Check gic.log timestamps for 2 trials of each kind:
    list every irq 133 line from t_tap-0.5 s to t_tap+6 s.
C4. C-t2 (zero-read) shows set133_level1 = 2 in its window.
Also: were any trials dropped? (rows per CSV; the abandoned ports 8657/8658 starts). HOME/TMPDIR inside the folder?
Commands only; no QEMU. Verdict line first: UPHELD / UPHELD WITH CORRECTION / REFUTED per claim, then at most 14
lines with file:line or command evidence.

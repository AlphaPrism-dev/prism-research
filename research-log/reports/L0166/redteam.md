# Red team L0166 — try to REFUTE: "PAL and NTSC program identical SYSV +0x3C and evsel timing up to the PAL stall"

Claim files: .claude/worktrees/L0166/LEAD-RESULT.json, loop/scratch/L0166/{check.txt,pal1,ntsc1,pal1_diag.txt,
ntsc1_diag.txt,run_one.sh}. Read-only; run NO QEMU. Re-parse the diagnostic lines with your own script. Check:
(1) the full per-register sequences (not only first occurrences) are equal up to the divergence time, including
counts; (2) the diagnostic covered every write width and alias of those registers in the model source
(qemu-a6400/qemu-overlay/hw/misc/cxd90014_vph.c and the evsel model): any path that writes them without logging;
(3) other timing registers the audit (loop/scratch/pal-research/model/report.md) names that were not logged: list
them and say which could differ; (4) that both boots reached the expected state (PAL stall, NTSC past it) and used
the claimed Backup hashes. Write only loop/scratch/L0166/rt_*; rt_report.txt. Final answer at most 8 lines:
UPHELD / UPHELD WITH CORRECTION / REFUTED.

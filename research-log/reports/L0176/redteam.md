# Red team L0176 — attack: "carrying the eMMC OCR across restore makes snapshot restore work on build loop/builds/L0176"

Repository root R = /home/alex/Bionz-x-research-QEMU. Read the lead worktree .claude/worktrees/L0176 (diff against
main, LEAD-RESULT.json) and R/loop/scratch/L0176/{audit.txt,check.py,resume_probe.py}, R/loop/findings/X-0004.md.
Read-only on the worktree and all source. Write only under R/loop/scratch/L0176/rt/. At most 6 boots, one at a time;
`pgrep -x qemu-system-arm` empty before each; never kill a QEMU you did not start; leave none running. Environment:
R/loop/oracle/BASELINE.json "request".env plus bundle_env() in resume_probe.py.

Checks, in this order:
1. Is the binary built from the claimed source? cmp .claude/worktrees/L0176/qemu-a6400/qemu-overlay/hw/sd/sd.c
   R/loop/builds/L0176/hw/sd/sd.c ; sha256 of R/loop/builds/L0176/build/qemu-system-arm against LEAD-RESULT. List any
   other source difference between R/loop/builds/L0176 and R/loop/builds/sync-merged under hw/ (diff -rq).
2. Restore at the LATE marker "BSA_trace 1@" (X-0004 faulted there): create + resume with build L0176. Report exception
   monitor, block error counts, final sequencer index.
3. Restore at the final state: boot with QMP, wait until the sequencer object at PA 0x0434CDA8 shows index 42, savevm,
   resume, and report whether index stays 42, whether serial output continues without fault strings for 60 s, and the
   wall seconds from process start to index 42 after restore versus a cold boot.
4. Does the claim hold for the stated reason? Compare with the X-0004 failure on loop/builds/sync-merged (do not rebuild
   it). Name any state in audit.txt marked unsaved that still diverges.
5. Cold boot: confirm from the code that sd_ocr_vmstate_needed runs only during save.
6. Is the new test a real guard? Say what it would miss.

Output R/loop/scratch/L0176/rt/rt_report.txt, at most 40 lines, first line "VERDICT: UPHELD | UPHELD WITH CORRECTION |
REFUTED - reason". Delete qcow2 files and files over 100 MB. Final answer at most 15 lines.

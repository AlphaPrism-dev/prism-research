# Red team X-0004 — attack the claim "restore from a snapshot on the baseline build leaves a guest that faults"

Read loop/scratch/X-0004/report.md and resume_probe.py. Repository root: /home/alex/Bionz-x-research-QEMU. Write only
under loop/scratch/X-0004/rt/ (new bundles under loop/scratch/X-0004/rt/, delete them at the end). Edit no repo file.
Environment for every boot: loop/oracle/BASELINE.json "request".env plus the variables in bundle_env() of
resume_probe.py. At most 4 boots, one at a time; `pgrep -x qemu-system-arm` must be empty before each; never kill a
QEMU you did not start; leave none running.

Discriminating checks, in this order:
1. Read-only: does any cold-boot serial log of this build (loop/runs/sync-merged-r4*/**/serial.log) contain
   "bsa_server" file-not-found, "Illeagle Instruction" or "Entering exception monitor"? Quote counts.
2. Save versus restore: boot with QMP, wait for serial marker "BSA_trace 1@", savevm, then continue the SAME VM for
   30 s wall. Does the original VM fault the same way?
3. Restore at a different point: save at an earlier marker (the BusyBox banner "built-in shell (ash)"), resume, and
   report whether the guest runs past guest time 3 s without the exception monitor.
4. Check whether the restore run's QEMU command line differs from the save run's (machine options, -device loader,
   -icount, -global). Quote both.

Output loop/scratch/X-0004/rt/rt_report.txt, at most 40 lines, first line "VERDICT: UPHELD | UPHELD WITH CORRECTION |
REFUTED - reason". Final answer at most 15 lines.

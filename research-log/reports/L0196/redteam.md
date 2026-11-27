# Red team L0196 (read-only; write only /home/alex/Bionz-x-research-QEMU/loop/scratch/L0196/redteam-report.md)

R = /home/alex/Bionz-x-research-QEMU, W = R/.claude/worktrees/L0196, S = R/loop/scratch/L0196. Claim:
W/LEAD-RESULT.json (blocked: before2 dump failed with ENOSPC; no ON/OFF). No QEMU boot, no panel session. Host
tests may run with HOME and TMPDIR inside S (copy outputs to S/redteam-tmp). Check:
1. Quote the lines ending both sessions; verify before1 SUM/size and the helper's guest SUM vs host FNV from
   guest.log. Is "guest /tmp has less than 2.68 MB free" measured (a df or mount line) or inferred from one failure?
   What else was in /tmp (helper, gz file)? Did either session toggle the mod?
2. S/memdiff.c: any way a short read, short write or compare error exits 0 or reports TOTAL 0 falsely? Run the host
   tests (S/host_test.py, S/test_check_inh.py) and quote results.
3. Next-session readiness, file/line evidence only, in S/drive_mod.py and S/run_arm_L0196.sh:
   a. Can the panel stage the helper at boot with `--guest-file /tmp_bt/bin/memdiff=<S/memdiff>` instead of the
      353 s serial push (R/qemu-a6400/tools/rear_panel.py:380-410; does S/rear_panel_qom.py have the option; how are
      guest files delivered and how long did the loader stage files take in the S2 timeline)?
   b. Which writable guest location has more than 6 MB free for four 1343360-byte dumps? Quote mount/partition
      lines from S2 panel.serial.log or guest.log (/setting vfat, /tmp_bt, hostwin). Say "unknown" if no line shows it.
   c. Name every remaining step after before1 that never ran live and how it can fail.
4. S/check_inh.py still requires all 425 target bits set in the before peek; target set equals the source's.
5. S/pgrep-end.txt empty; `pgrep -ax qemu-system-arm` now; no change in W besides LEAD-RESULT.json.
Verdict line first (UPHELD / UPHELD WITH CORRECTION / REFUTED), then at most 16 lines with file:line evidence.

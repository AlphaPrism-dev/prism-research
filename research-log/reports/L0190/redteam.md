# Red team L0190 (read-only; write only /home/alex/Bionz-x-research-QEMU/loop/scratch/L0190/redteam-report.md)

R = /home/alex/Bionz-x-research-QEMU, W = R/.claude/worktrees/L0190 (HEAD is the two previous leads' changes; this
lead's change is the uncommitted diff), S = R/loop/scratch/L0190. Claim: W/LEAD-RESULT.json and
W/docs/evidence/0747-qemu-bcm4339-wlan-up.md. No QEMU boot (qtest runs of saved builds only if pgrep -x
qemu-system-arm shows none). Check:
1. A/B: A = R/loop/builds/L0189, B build sha256 and its .c equals W's (no trace lines); same mod/loader/inputs/start
   frame; `-nic none` in saved argv. Count EVERY session (5 panel, 2 qtest, 1 aborted) from the directories in S.
2. Each changed reply value in the diff: stated source or assumption? Does the record claim more than the logs show
   (wlan0 present at which moment; ap_rc 4; "5g_unavailable"; the chanspecs conclusion — is "empty chanspecs removes
   wlan0" shown or inferred)? Trace build 5ab98e57 retained?
3. Run the new qtest on both builds with A6400_QEMU_DIR; does each check assert a value the test did not construct,
   and does every docstring check exist?
4. Every number/quote in E0747 against saved logs; `test -e` on every cited path; strings that must not go to a public
   repository (loop/ paths, workstation paths, disassembly).
Verdict line first (UPHELD / UPHELD WITH CORRECTION / REFUTED), then at most 16 lines with file:line evidence.

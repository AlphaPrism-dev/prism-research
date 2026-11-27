# Red team L0191 (read-only; write only /home/alex/Bionz-x-research-QEMU/loop/scratch/L0191/redteam-report.md)

R = /home/alex/Bionz-x-research-QEMU, W = R/.claude/worktrees/L0191 (HEAD is the three previous leads' changes; this
lead's change is the uncommitted diff), S = R/loop/scratch/L0191. Claim: W/LEAD-RESULT.json and
W/docs/evidence/0748-qemu-bcm4339-chanspecs.md. No QEMU boot (qtest runs of saved builds only if pgrep -x
qemu-system-arm shows none). Check:
1. A/B: A = R/loop/builds/L0190, B = R/loop/builds/L0191: sha256 match the claim, B's .c equals W's (no trace lines);
   same mod/loader/inputs/start frame; `-nic none` in both saved argv. Count EVERY session (claimed 12 panel, 2 qtest)
   from the directories in S, one line on any attempt without a result.
2. The Fn2 "keep the reply queued across 32-byte reads" change: is it a stated driver contract or an assumption? Can it
   leak a stale or truncated frame to the next read, loop forever, or overrun a buffer (read the C diff)?
3. "bcmdhd accepts the chanspecs list": which log line shows the driver parsed it (absence of `Invalid channel` alone
   is not acceptance)? "the next failing check is the guest wl -i wlan0 bands command": shown or inferred? Which
   request does the `wl bands` command send, and does any saved trace contain it and the reply bytes?
4. Run the new qtest on both builds with A6400_QEMU_DIR; does each check assert a value the test did not construct,
   and does every docstring check exist?
5. For every trace arm's build sha256 run `bash R/loop/tools/check_trace_build.sh <sha>...` and quote the output.
6. Every number/quote in E0748 and the new map entry against saved logs; `test -e` on every cited path; strings that
   must not go to a public repository (loop/ paths, workstation paths, disassembly).
Verdict line first (UPHELD / UPHELD WITH CORRECTION / REFUTED), then at most 16 lines with file:line evidence.

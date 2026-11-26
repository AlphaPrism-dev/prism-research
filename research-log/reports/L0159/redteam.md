# Red team L0159 — "watchdog default on" (coverage)

Worktree /home/alex/Bionz-x-research-QEMU/.claude/worktrees/L0159 (commit 19c3c1d, base main 8f239ea). Claim: with
the E0636 watchdog model default on, exactly the three write pairs at 0xF2402000 (+0, +4, +8) leave the unmodelled
list (47 -> 44), no new pair, zero "cxd4115-wdt" expiry under the scoring profile, same final state.
Worker logs: loop/scratch/L0159/{off,new}/ and {nosleep,icount-auto,mttcg}-{new,off}/ (run.log, qemu-d.log,
serial.log; off = WATCHDOG=0). Oracle score: loop/scores/L0159/score.json; its run directories are named in that
file (under loop/runs/).

Do NOT boot QEMU (the orchestrator measures on this machine). Use saved logs and source only.
Check with commands you run, save them to loop/scratch/L0159/rt_check.txt:
1. Recompute per log (off, new) the distinct (read|write, offset) set with
   ^\S+\.unmodelled: unimplemented device (read|write)\s+\(size \d+, offset (0x[0-9a-fA-F]+)
   List pairs only in off and only in new. Count lines starting "cxd4115: ".
2. Silencing: in hw/timer/cxd4115_timer.c and the mapping in sony_a6400.c (grep sony_a6400_watchdog): how large is
   the mapped region (num-channels = 1)? Does EVERY offset in it that has no case reach a LOG_UNIMP line, for read
   AND write? Name any offset that returns 0 or drops a write silently, including channel offsets above 0x0F and
   channel index >= num-channels. Did the old unmodelled list have any other offset inside that region?
3. Expiry: grep "cxd4115-wdt" in every oracle run directory for L0159 (all files). Count kernel boot banners per
   oracle run (a second one = reset). Compare both runs' final state.
4. Speed profiles: for each of the six runs, count the writes to offsets 0x240200x in the *-off qemu-d.log (shows
   whether and how often the guest armed/kicked the watchdog there) and give the last write position relative to the
   end of the log. If a profile's guest stopped before arming it, or a run died early (compare serial.log last
   timestamp and line count with "new"), say that the "0 expiries" result is vacuous or truncated for that profile.
   Also grep serial.log for "Oops", "Unable to handle", "Exception", "Kernel panic". If the guest stopped kicking
   anywhere, would the watchdog have reset the machine within the 100 s run?
5. Hazard history: grep loop/findings/ and loop/NOTICES.md around "0xF2402000"/"watchdog": was it held out only
   because it was opt-in, or because of a recorded problem?
6. Does default-on break a test or tool that assumes off (grep tests/, qemu-a6400/tests/, tools/, qemu-a6400/*.py
   for watchdog, WATCHDOG, 0xF2402)? Check no assert was removed or weakened in tests/test_qemu_watchdog.py.
7. Diff scope: only sony_a6400.c, run.sh, tests/test_qemu_watchdog.py, the new test.
Verdict first line: UPHELD, UPHELD WITH CORRECTION, or REFUTED. At most 18 lines.

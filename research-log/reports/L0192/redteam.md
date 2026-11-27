# Red team L0192 (read-only; write only /home/alex/Bionz-x-research-QEMU/loop/scratch/L0192/redteam-report.md)

R = /home/alex/Bionz-x-research-QEMU, W = R/.claude/worktrees/L0192 (HEAD is the four previous leads' changes; this
lead's change is the uncommitted diff), S = R/loop/scratch/L0192. Claim: W/LEAD-RESULT.json and
W/docs/evidence/0749-qemu-bcm4339-wl-magic.md. No QEMU boot (qtest runs of saved builds only if pgrep -x
qemu-system-arm shows none). Check:
1. A/B: A = R/loop/builds/L0191, B = R/loop/builds/L0192: sha256 match the claim; B's .c equals W's (no trace lines);
   same mod/loader/inputs; start frame f60f46a3 identical in both result.json files (it differs from the previous
   leads' 68c4060f: say why if the files show it); `-nic none` in both saved argv; no other source difference between
   the two builds. Count every session from the directories in S.
2. Quote the saved lines for `bands a b`, `chanspec 36/80`, `up ok`, the wlan0 entry at 60 s and the probe reply in B,
   and the matching lines in A. Is the time of each line after the ON?
3. Alternative explanation and masking: what does `up ok` actually verify in R/mods/wifisync/wifisync_ap.sh? The model
   answers every other command with success and zeros: which commands after the magic reply change nothing in the
   model (no radio, no beacon, no client, no traffic), and does the record claim more than that (access point,
   DHCP, mod working)? Which real fault would the model hide?
4. Magic value: stated source checked? "the on-flash wl carries driver_magic/get_magic strings; exact compare
   inferred": is that wording kept in the record? Do the trace's 11 cmd=0 replies show bytes 776ce414?
5. Run the new qtest on both builds with A6400_QEMU_DIR; does each check assert a value the test did not construct,
   and does every docstring check exist? Run `bash R/loop/tools/check_trace_build.sh <sha>...` on every trace arm.
6. Every number/quote in E0749, the README row and the map claim against saved logs; `test -e` on every cited path;
   strings that must not go to a public repository (loop/ paths, workstation paths, disassembly, extracted bytes).
Verdict line first (UPHELD / UPHELD WITH CORRECTION / REFUTED), then at most 16 lines with file:line evidence.

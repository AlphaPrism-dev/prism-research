# Red team L0194 (read-only; write only /home/alex/Bionz-x-research-QEMU/loop/scratch/L0194/redteam-report.md)

R = /home/alex/Bionz-x-research-QEMU, W = R/.claude/worktrees/L0194 (HEAD is the five previous leads' changes; this
lead's change is the uncommitted diff), S = R/loop/scratch/L0194. Claim: W/LEAD-RESULT.json and
W/docs/evidence/0750-qemu-bcm4339-chanspec-state.md. No QEMU boot (qtest runs of saved builds only if pgrep -x
qemu-system-arm shows none). Check:
1. A/B: A = R/loop/builds/L0192, B = R/loop/builds/L0194 (sha 193d0693): shas match, B's .c equals W's, no other source
   difference; counted arms A-base2 and B-final3: same mod/loader/inputs/start frame f60f46a3, `-nic none` in saved
   argv. Count EVERY session directory in S (B-final2 appears twice in the lead's list). The orchestrator found three
   QEMU processes of this lead still running after it ended (trace build, L0192, L0194): which arms were left running,
   did they overlap the counted arms, and can the overlap change any quoted result?
2. Quote `wl chanspec` for both counted arms and the AP log's chanspec lines. Did the script's retry branch run in
   base and not in B (show the lines or trace requests)? `36 (0xd024)` for a requested 36/80 with SET value e02a:
   explain from the files what width is read back and whether "the script's check matches" overclaims the width.
3. The claim wpa_state=COMPLETED in BOTH arms and "no missing event": quote the saved status lines; is COMPLETED in AP
   mode evidence of anything on air given the model sends no events? Is "every reply status 0 so no request keeps it"
   observed or inferred?
4. Model code: bounds (pay_in_len vs payload length), GET before SET, reset, a name that merely starts with
   "chanspec" (chanspecs ordering), a SET with shorter value. What would the model hide?
5. Run the new qtest on both builds with A6400_QEMU_DIR; does each check assert a value the test did not construct
   (a set-then-get echoes the test's own value: say which checks discriminate)? Run
   `bash R/loop/tools/check_trace_build.sh <sha>` on every trace arm.
6. Every number/quote in E0750, the README row and map C32 against saved logs; `test -e` cited paths; no loop/ paths,
   workstation paths, disassembly or extracted bytes in public files.
Verdict line first (UPHELD / UPHELD WITH CORRECTION / REFUTED), then at most 16 lines with file:line evidence.

# Red team L0189 (read-only; write only /home/alex/Bionz-x-research-QEMU/loop/scratch/L0189/redteam-report.md)

R = /home/alex/Bionz-x-research-QEMU, W = R/.claude/worktrees/L0189 (HEAD 9b8a61f is the previous lead's change; this
lead's change is the uncommitted diff), S = R/loop/scratch/L0189. Claim: W/LEAD-RESULT.json and
W/docs/evidence/0746-qemu-bcm4339-sdpcm-control.md. No QEMU boot needed (qtest runs of the saved builds are allowed
only if the machine is idle: pgrep -x qemu-system-arm shows none). Check:
1. A/B: build sha256s, that A is R/loop/builds/L0188 and B's final build source equals W's .c file with NO trace lines
   (diff), same mod/loader/inputs/start_frame_sha, `-nic none` in saved argv. Count EVERY session including traces.
2. The model diff: is the new SDPCM credit behaviour sourced (driver contract / public header) or assumed? Could it
   mask an error (credit always open), skip flow control, or write guest RAM? Any forced return?
3. Numbers and quotes in E0746 against the saved logs (9 frames, 24 frames, "Register interface [wlan0]",
   "Got 12, expected 2 or 1", qtest 25/25 and 11/25). Run `test -e` on every cited path. Say what wlan0 state is shown
   and what is not (no association, no traffic).
4. The new qtest: does it exercise the model (not just re-implement it)? Run the root test
   `python3 -m unittest tests.test_qemu_peripherals_and_models -q` in W. List strings in E0746 and the test that must
   not go to a public repository (loop/ paths, workstation paths, disassembly).
Verdict line first (UPHELD / UPHELD WITH CORRECTION / REFUTED), then at most 18 lines with file:line evidence.

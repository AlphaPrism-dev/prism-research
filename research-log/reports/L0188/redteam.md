# Red team L0188 (read-only; write only /home/alex/Bionz-x-research-QEMU/loop/scratch/L0188/redteam-report.md)

R = /home/alex/Bionz-x-research-QEMU, W = R/.claude/worktrees/L0188, S = R/loop/scratch/L0188. Claim:
W/LEAD-RESULT.json and W/docs/evidence/0745-qemu-bcm4339-bcmdhd-attach.md. No QEMU run needed. Check:
1. A/B: S/A-base and S/B-fix: si_attach lines quoted, same start_frame_sha (recompute), same mod/loader/inputs, build
   sha256s, saved QEMU argv with `-nic none` in each. Per-attempt totals incl. every other session dir in S.
2. The model diff (git -C W diff): is every new constant covered by a stated source? Any forced value, guest-RAM write
   or PC branch? Is the trace hook (A6400_BCM4339_TRACE) in the diff or only in the scratch build, and does the record
   say so? The dongle line "ram size ... 65536 ... at 0x180000": compare with the model's TCM mapping (0..0xBFFFF) and
   say whether that is a likely cause of the next failure (label it inference).
3. Run `python3 -m unittest qemu-a6400/tests/test_qemu_l0188_bcm4339_attach.py -q` from W, then the old-table negative
   control as in the record; then `python3 -m unittest tests.test_qemu_peripherals_and_models -q` in W and in
   R/.claude/worktrees/integration, compare failing ids. Does the new test read the real table (change one word in a
   COPY under S and show it fails)?
4. Every number and quoted line in E0745 against the files it cites; list each mismatch. List strings in the record
   that must not go to a public repository (loop/ paths, workstation paths, disassembly).
Verdict line first (UPHELD / UPHELD WITH CORRECTION / REFUTED), then at most 20 lines with file:line evidence.

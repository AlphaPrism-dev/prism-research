# Red team L0170 — try to REFUTE the coverage claim (worktree .claude/worktrees/L0170, HEAD ae8d390)

Claim: 20 exact-word rules from an ILCE-6100 register capture retire 35 of the 41 distinct unmodelled pairs
(41 -> 6) at the same final state (index 42 / 0x897F / 0 mismatches); captured-regs=off restores the 41.
NOTE: LEAD-RESULT.json says 37 / 4: it is older than commit ae8d390, which removed the eMMC +0x124 rule.
Build loop/builds/L0170 (rebuilt from ae8d390; sha256 16c64dc5...). Capture (private, read only, never copy into the
repository): loop/scratch/captures/a6100-20261126/data/20261126-mmio/reads.jsonl. Brief: loop/scratch/L0170/task.md.
Lead tools: loop/scratch/L0170/measure.py. All paths under /home/alex/Bionz-x-research-QEMU.

Check, in this order:
1. Every constant / initial value in the new tables equals the captured value for that exact address and width (list
   any invented or altered value). Byte reads of the lens window must return the captured bytes.
2. Fabrication: does any window answer an offset that has no capture, or silence a log line without a rule? Does a
   write to a CONST row get silently dropped where the driver expects it to stick? Did any rule replace an existing
   model's answer (TPU, f292, I2C, SIRCS)? Are the TPU counter words plausible as constants (HANDOVER-capture.md)?
3. Guest effect: compare one boot with the property on against one with captured-regs=off: new errors, new unimp
   lines, different driver messages in the serial log (lens, eMMC tuning, PCIe, SIRCS, audio).
4. The change to qemu-a6400/tests/test_qemu_l0160_write_only.py: does it weaken a check?
5. docs/evidence/0716-*.md: every sentence supported? (The Result section is intentionally RESULT-PENDING.)
At most 3 boots, one at a time, no source edits, delete qcow2 and files over 100 MB. Write only
loop/scratch/L0170/rt_*; report in rt_report.txt. Final answer at most 10 lines: UPHELD / UPHELD WITH CORRECTION /
REFUTED, and the single most serious problem.

# Red team L0183 (read-only; write only /home/alex/Bionz-x-research-QEMU/loop/scratch/L0183/redteam-report.md)

Worktree /home/alex/Bionz-x-research-QEMU/.claude/worktrees/L0183 (uncommitted diff = the change; `git diff`).
Out dir /home/alex/Bionz-x-research-QEMU/loop/scratch/L0183/. Claim (report.md, LEAD-RESULT.json): repeating the touch
INT edge every 10 ms while a report is unread gives A (default) 30/30 changed, 0/30 zero-read; B (int-repeat-ms=0)
17/30 changed, 5/30 zero-read, 8/30 read misses; same start hash both arms.
Check with commands (no QEMU):
1. Recount on-A.csv and on-B.csv (changed, delta_i2c_bursts==0, delivered misses, start_hash). Every row has a line
   in on-A.payloads.jsonl / on-B.payloads.jsonl and both PNGs in frames/ (names <csv stem>-tNN-...).
2. Did arm B really run with int-repeat-ms=0 and arm A with the default? Find the exact qemu argv in panel-A.log /
   panel-B.log / commands.md (-global cxd90045-touch.int-repeat-ms=0 only in B). Same qemu binary sha256 both arms?
3. Code review of `git diff -- qemu-a6400/qemu-overlay/hw/misc/cxd90045_touch.c`: can the timer fire forever (e.g.
   active_contact held, or the guest never reads)? Does it write guest RAM, branch on guest PC, or change behaviour
   when no touch happens (boot path)? Is the timer deleted on reset? Is anything needed for snapshot (vmstate)?
4. Do docs/evidence/0739-qemu-touch-int-repeat.md and README/map rows state only numbers that are in the CSVs, label
   the 10 ms period an assumption, and contain no firmware bytes, dumps or logs? Is docs/images/research-status.svg
   change the same kind of update as commit 2ad5d18 made (git show 2ad5d18 --stat)?
5. The new test in tests/test_qemu_peripherals_and_models.py: does it test something real, and does it pass
   (`cd /home/alex/Bionz-x-research-QEMU/.claude/worktrees/L0183 && python3 -m unittest tests.test_qemu_peripherals_and_models -q`)?
6. qtest.txt: failing ids only l0127/l0160 write_only, as on main?
Verdict line first (UPHELD / UPHELD WITH CORRECTION / REFUTED), then at most 14 lines with file:line evidence.

# Evidence backfill: record E0715 for merged upstream PR #64 (loop lead L0031)

You write ONE evidence record in the project's docs style for a pull request the loop already sent upstream, on a
separate docs-only branch. Repository root: /home/alex/Bionz-x-research-QEMU. Use absolute paths only (a hook blocks
parent-relative and home-relative paths). Do not run QEMU, do not push, do not run loop/pr.sh, do not run gh, do not
spawn subagents, never edit loop/oracle/**.

## Sources (read all; numbers come ONLY from these files, never invent one)
- PR #64 as GitHub shows it: /home/alex/Bionz-x-research-QEMU/loop/scratch/L0031/evidence/pr64-show.txt
- The accepted commit: `git -C /home/alex/Bionz-x-research-QEMU show --stat 4f80351` and `git -C /home/alex/Bionz-x-research-QEMU show 4f80351`
- Merge on upstream: commit `038806a`; date with `git -C /home/alex/Bionz-x-research-QEMU log -1 --format=%cI 038806a`
- Loop finding: /home/alex/Bionz-x-research-QEMU/loop/findings/F-0031.md
- Ledger rows: /home/alex/Bionz-x-research-QEMU/loop/scratch/L0031/evidence/ledger-rows.jsonl
- Oracle scores: /home/alex/Bionz-x-research-QEMU/loop/scores/L0031/score.json and
  /home/alex/Bionz-x-research-QEMU/loop/scores/L0031-promote/score.json; keys `measure.seq_index`,
  `measure.step_value`, `measure.mismatches`, `measure.unhandled.unmodelled_distinct`, `unmodelled_reads`,
  `unmodelled_accesses`, `runs[].run.wall_s`, `identity.qemu_sha256`. If a score file disagrees with the PR body,
  report the score file's number and say the PR body differs.
If a number is not in a file you can read, write "not recorded" rather than a guess.

## Template and style
A finished record of exactly this kind (a coverage model with a before/after score table):
/home/alex/Bionz-x-research-QEMU/.claude/worktrees/port-L0028-evidence/docs/evidence/0690-qemu-camcore-f300-f312-register-models-boot-score.md
— follow its structure closely. Also read /home/alex/Bionz-x-research-QEMU/docs/evidence/README.md. Follow
CONTRIBUTING.MD: keep observations, emulator results and inferences distinct; record build/inputs, boot options,
commands, results, failures and remaining limits. English only.
Hard rules (an upstream gate refuses otherwise): no `loop/` paths, no `F-NNNN` ids, no `/home/` or other workstation
paths, no mention of any private repository, no disassembly listings, no firmware or dump content. Firmware addresses
are allowed. Say the score came from this project's boot scorer (oracle version 3) run by the contributor.

## Steps
1. `git -C /home/alex/Bionz-x-research-QEMU fetch -q origin` then
   `git -C /home/alex/Bionz-x-research-QEMU worktree add -q -b port/L0031-evidence /home/alex/Bionz-x-research-QEMU/.claude/worktrees/port-L0031-evidence origin/main`
   and work ONLY in that worktree.
2. E0707-E0714 are reserved by other loop drafts and PRs. Confirm 0715 is free there (`ls docs/evidence | grep ^0715`); if
   taken, use the next free number above 0715.
3. Write `docs/evidence/0715-qemu-camcore-f3c04-f2912-register-models-boot-score.md`, first line
   `# E0715 — Boot score for the register models at 0xF3C04000 and 0xF2912000-0xF2915FFF`, then `Date: <merge date>.` and a sentence naming
   PR #64 with its merge commit 038806a.
4. Add `"E0715",` to the `records = [` list in `docs/map/sources/qemu-a6400.toml` (after the last entry, same format).
5. Add one row at the top of the "Latest records" table in `docs/evidence/README.md` (same column format).
6. From the worktree: `python3 -m tools.research.knowledge_map build` then
   `python3 -m tools.research.render_research_status --write` then
   `python3 -m unittest tests.test_knowledge_map tests.test_research_status_sync -q` — it must print OK.
7. `git add -A` and commit ONCE with subject `accept L0031 (evidence): record E0715 for PR #64` and a short body.
   Only docs/evidence/, docs/map/, docs/images/ and README.md may change: check `git diff --stat origin/main..`
   before committing.
8. Reply with at most 10 lines: record path, commit sha, test result, and every number you used with its source file.

Extra rules for this record:
- The ledger and finding describe a first version (with a 0xF2400000 window) that was NOT accepted. Report only the
  accepted change as the result; mention the removed window under limits, using only what F-0031.md and the ledger say.
- Write /home/alex/Bionz-x-research-QEMU/loop/scratch/L0031/evidence/claims.txt: every factual sentence of the record
  followed by the source file and line it comes from. Never write that a red team showed something unless that exact
  statement is in F-0031.md or the ledger rows.
- Add one section 'Not checked' listing what was not verified.

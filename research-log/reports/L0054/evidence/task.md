# Evidence backfill: record E0693 for merged upstream PR #51 (loop lead L0054)

You write ONE evidence record in the project's docs style for a pull request the loop already sent upstream, on a
separate docs-only branch. Repository root: /home/alex/Bionz-x-research-QEMU. Use absolute paths only (a hook blocks
parent-relative and home-relative paths). Do not run QEMU, do not push, do not run loop/pr.sh, do not spawn subagents,
never edit loop/oracle/**.

## Sources (read all; numbers come ONLY from these files, never invent one)
- PR #51 as GitHub shows it (body, state, merge): /home/alex/Bionz-x-research-QEMU/loop/scratch/L0054/evidence/pr51-show.txt
- The accepted commit: `git -C /home/alex/Bionz-x-research-QEMU show --stat a1f09eb` and `git show a1f09eb` (code)
- Merge on upstream: commit `2db9d59` ("Merge pull request #51 ...") — get its date with `git log -1 --format=%cI 2db9d59`
- Loop finding: /home/alex/Bionz-x-research-QEMU/loop/findings/F-0028.md
- Oracle scores: /home/alex/Bionz-x-research-QEMU/loop/scores/L0054b/score.json (lead) and
  /home/alex/Bionz-x-research-QEMU/loop/scores/L0054b-promote/score.json (promotion); keys `measure.seq_index`,
  `measure.step_value`, `measure.mismatches`, `measure.unhandled.unmodelled_distinct`, `unmodelled_reads`,
  `unmodelled_accesses`, `run.env`, `runs[].run.wall_s`, `identity.qemu_sha256`.
- The before-baseline is the scores file named by the finding/PR body (1,310 distinct unmodelled). If a before-number
  is not in a file you can read, write "not recorded" rather than a guess.

## Template and style
Read /home/alex/Bionz-x-research-QEMU/docs/evidence/0637-camcore-f301-contributor-boot-score.md (a record of exactly
this kind) and /home/alex/Bionz-x-research-QEMU/docs/evidence/README.md. Follow CONTRIBUTING.MD: keep observations,
emulator results and inferences distinct; record build/inputs, boot options, commands, results, failures and remaining
limits. English only.
Hard rules (an upstream gate refuses otherwise): no `loop/` paths, no `F-NNNN` ids, no `/home/` or other workstation
paths, no mention of any private repository, no disassembly listings, no firmware or dump content. Firmware addresses
are allowed. Say the score came from this project's boot scorer (oracle version 3) run by the contributor.

## Steps
1. `git -C /home/alex/Bionz-x-research-QEMU fetch -q origin` then
   `git -C /home/alex/Bionz-x-research-QEMU worktree add -q -b port/L0054-evidence /home/alex/Bionz-x-research-QEMU/.claude/worktrees/port-L0054-evidence origin/main`
   and work ONLY in that worktree.
2. Confirm E0693 is free there (`ls docs/evidence | grep ^0693`). If it is taken, use the next free number below 9000.
3. Write `docs/evidence/0693-qemu-camcore-f300-f312-register-models-boot-score.md`, first line
   `# E0693 — Boot score for the CamCore 0xF3000000 and 0xF3120000 register models`, then `Date: <merge date>.`
   and a sentence naming PR #51 with its merge commit, like E0637.
4. Add `"E0693",` to the `records = [` list in `docs/map/sources/qemu-a6400.toml` (after the last entry, same format).
5. Add one row at the top of the "Latest records" table in `docs/evidence/README.md` (same column format).
6. Run, from the worktree: `python3 -m tools.research.knowledge_map build` then
   `python3 -m tools.research.render_research_status --write` then
   `python3 -m unittest tests.test_knowledge_map tests.test_research_status_sync -q` — it must print OK.
7. `git add -A` and commit ONCE with subject `accept L0054 (evidence): record E0693 for PR #51` and a short body
   (what the record covers). Only docs/evidence/, docs/map/, docs/images/ and README.md may change: check
   `git diff --stat origin/main..` before committing.
8. Reply with at most 10 lines: record path, commit sha, test result, and every number you used with its source file.

## Corrections specific to this record (override anything above)
- PR #51 is the opt-in `gate-force-probe` for the step-26 gate: a DECLARED STIMULUS (an emulator-side patch of one
  guest instruction, cbz -> nop, byte-verified, one-shot), off by default. It was NOT scored by the boot scorer as
  progress: the ledger says "oracle: not scorable (declared stimulus ...)". Do not write a before/after coverage table
  from score files; there are no score files for it. Report only what the PR body, the finding and the ledger rows say
  (ON 2/2 reach index 32, request 0x032E / report 0x0326; OFF index 26, 0x0323 / 0x0320), and say clearly that a run
  with this probe is a stimulus run, not firmware behaviour.
- Sources: loop/scratch/L0054/evidence/pr51-show.txt, loop/findings/F-0054.md, loop/scratch/L0054/evidence/ledger-rows.jsonl
  (red-team verdict: "upheld with correction: value-equivalent to the earlier force, not timing-equivalent"), commit
  a1f09eb, upstream merge 2db9d59 (all paths under /home/alex/Bionz-x-research-QEMU).
- Record file: docs/evidence/0693-qemu-gate-force-probe-step-26-stimulus.md, heading
  `# E0693 — Opt-in gate-force-probe for the step-26 gate (declared stimulus)`. Worktree branch: port/L0054-evidence at
  /home/alex/Bionz-x-research-QEMU/.claude/worktrees/port-L0054-evidence. E0690-E0692 are reserved by other open PRs:
  if 0693 is taken on origin/main, use the next free number above 0692.
- Commit subject exactly: `accept L0054 (evidence): record E0693 for PR #51`.
- A finished example of this kind of record: /home/alex/Bionz-x-research-QEMU/.claude/worktrees/port-L0028-evidence/docs/evidence/0690-qemu-camcore-f300-f312-register-models-boot-score.md

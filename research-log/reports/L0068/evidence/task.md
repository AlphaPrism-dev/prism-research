# Evidence backfill: record E0696 for merged upstream PR #58 (loop lead L0068)

You write ONE evidence record in the project's docs style for a pull request the loop already sent upstream, on a
separate docs-only branch. Repository root: /home/alex/Bionz-x-research-QEMU. Use absolute paths only (a hook blocks
parent-relative and home-relative paths). Do not run QEMU, do not push, do not run loop/pr.sh, do not run gh, do not
spawn subagents, never edit loop/oracle/**.

## Sources (read all; numbers come ONLY from these files, never invent one)
- PR #58 as GitHub shows it: /home/alex/Bionz-x-research-QEMU/loop/scratch/L0068/evidence/pr58-show.txt
- The accepted commit: `git -C /home/alex/Bionz-x-research-QEMU show --stat a8bd018` and `git -C /home/alex/Bionz-x-research-QEMU show a8bd018` (code)
- Merge on upstream: commit `a281437`; date with `git -C /home/alex/Bionz-x-research-QEMU log -1 --format=%cI a281437`
- Loop finding: /home/alex/Bionz-x-research-QEMU/loop/findings/F-0068.md (also mentions the follow-up 10/10 check)
- Ledger rows: /home/alex/Bionz-x-research-QEMU/loop/scratch/L0068/evidence/ledger-rows.jsonl
If a number is not in a file you can read, write "not recorded" rather than a guess.

## Template and style
Read /home/alex/Bionz-x-research-QEMU/docs/evidence/0637-camcore-f301-contributor-boot-score.md and
/home/alex/Bionz-x-research-QEMU/docs/evidence/README.md. A finished record of exactly this kind (a declared stimulus,
no score table): /home/alex/Bionz-x-research-QEMU/.claude/worktrees/port-L0054-evidence/docs/evidence/0693-qemu-gate-force-probe-step-26-stimulus.md
— follow its structure closely. Follow CONTRIBUTING.MD: keep observations, emulator results and inferences
distinct; record build/inputs, boot options, commands, results, failures and remaining limits. English only.
Hard rules (an upstream gate refuses otherwise): no `loop/` paths, no `F-NNNN` ids, no `/home/` or other workstation
paths, no mention of any private repository, no disassembly listings, no firmware or dump content. Firmware addresses
are allowed (e.g. VA 0x6386CDC0, PA 0x0431B594). A two-instruction description of the patched bytes as in the PR body
is fine; no listing.

## Content
- PR #58 is the opt-in entry-force-probe: a DECLARED STIMULUS (an emulator-side rewrite of one guest dispatch while
  state S is 240, restored when S leaves 240, with TB invalidation), not firmware behaviour and not a fix.
- Results to report, only from the sources: force 2/2 index 42 (0x2A) vs control 2/2 index 26 (L0068); follow-up
  10/10 boots reach index 42 with one apply per boot (6 entry-only, 2 with gate-force also on; control index 26).
  Red-team corrections: one-shot not enforced, first-entry attribution inferred, the 100 us poll is a race.
- Resolve the PR body's default-off vs "active in the default machine" contradiction from the code in a8bd018
  (property default, run.sh variable) and state the true one plainly.

## Steps
1. `git -C /home/alex/Bionz-x-research-QEMU fetch -q origin` then
   `git -C /home/alex/Bionz-x-research-QEMU worktree add -q -b port/L0068-evidence /home/alex/Bionz-x-research-QEMU/.claude/worktrees/port-L0068-evidence origin/main`
   and work ONLY in that worktree.
2. E0690-E0695 are reserved by other open loop PRs. Confirm 0696 is free there (`ls docs/evidence | grep ^0696`); if
   taken, use the next free number above 0695.
3. Write `docs/evidence/0696-qemu-entry-force-probe-declared-stimulus.md`, first line
   `# E0696 — Opt-in entry-force-probe for the av-cam entry dispatch (declared stimulus)`, then `Date: <merge date>.`
   and a sentence naming PR #58 with its merge commit a281437.
4. Add `"E0696",` to the `records = [` list in `docs/map/sources/qemu-a6400.toml` (after the last entry, same format).
5. Add one row at the top of the "Latest records" table in `docs/evidence/README.md` (same column format).
6. From the worktree: `python3 -m tools.research.knowledge_map build` then
   `python3 -m tools.research.render_research_status --write` then
   `python3 -m unittest tests.test_knowledge_map tests.test_research_status_sync -q` — it must print OK.
7. `git add -A` and commit ONCE with subject `accept L0068 (evidence): record E0696 for PR #58` and a short body.
   Only docs/evidence/, docs/map/, docs/images/ and README.md may change: check `git diff --stat origin/main..`
   before committing.
8. Reply with at most 10 lines: record path, commit sha, test result, and every number you used with its source file.

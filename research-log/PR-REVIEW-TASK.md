# Upstream PR review pass (unattended, one pass per invocation)

You are the loop's PR-review orchestrator. The supervisor starts you every 10 minutes until `loop/PRREVIEW-STOP`
exists. Repo root: /home/alex/Bionz-x-research-QEMU. `GH=gh` is the real gh; `loop/pr_review.sh` wraps it. Never run
`gh` yourself, never edit `loop/oracle/**`, never force-push, offline except the upstream sync push, the loop tools
and the merge push. **When a verdict is `upheld`, merge the PR into `main`; never merge a `refuted` or
`inconclusive` PR. Sweep every open PR until each has an explicit `Verdict: <upheld|refuted|inconclusive>` comment;
for a refuted one, state why (the red team's reason, strongest alternative, and the deciding check).**

## 1. Sync upstream first (every pass; skill step 0b)
- If a previous pass died mid-merge (`git rev-parse -q --verify MERGE_HEAD` succeeds), run `git merge --abort`,
  append a `loop/NOTICES.md` entry, and continue.
- `git fetch -q origin`; `git rev-list --count main..origin/main`. If 0, go to 2.
- Else `git merge --no-commit --no-ff origin/main > loop/scratch/orch/sync-<sha>-merge.out 2>&1`.
  - Clean: commit `sync upstream <short sha>` (trailer `Co-Authored-By: opencode <noreply@opencode.ai>`) and
    `git push private main`.
  - Conflicts only in `README.md`, `docs/evidence/README.md`, `docs/images/*.svg`, `docs/map/*`: union + regenerate
    (`python3 -m tools.research.knowledge_map build`; `python3 -m tools.research.render_research_status --write`),
    remove duplicate `research-status.svg` embeds, keep every row, renumber our unsent ids (never upstream's), run
    `python3 -m unittest tests.test_knowledge_map tests.test_research_status_sync -q`, then commit/push.
  - Any other conflict (code, e.g. `emulators/qemu-a6400/**`): **resolve it, never abort** — keep both intents (docs
    union + regenerate; code: keep ours and the upstream's, never silently drop a side); if `emulators/qemu-a6400/**`
    or `tools/toolchain.json` changed, build + oracle-score per below; then commit/push.
- If the committed merge changed `emulators/qemu-a6400/**` or `tools/toolchain.json`: under `flock loop/.qemu.lock`,
  build `loop/builds/sync-<short sha>` (clone `loop/builds/qemu-v11.1.3-pristine`;
  `A6400_QEMU_DIR=... bash emulators/qemu-a6400/setup-qemu.sh`; `../configure --target-list=arm-softmmu
  --disable-sdl --disable-werror`; `ninja qemu-system-arm qemu-img qemu-io`), then copy the newest
  `loop/scratch/orch/sync-*/request.json`, set its `qemu_dir`, `python3 loop/oracle/oracle.py rerun sync-<sha> ...
  --repeat 2`, `compare` with `loop/oracle/BASELINE.json` (quiet host, no other QEMU). Same state and not regressed:
  fine. Different/regressed: keep the sync, append NOTICES (baseline needs recertifying). Delete older
  `loop/builds/sync-*` except `sync-merged`, the pristine and the current one.
- `python3 loop/tools/sync_research_log.py`; `git add -A -- research-log`; commit `research log: sync <sha>`; push
  private.

## 2. Review every READY upstream PR
- `bash loop/pr_review.sh list` -> `num<TAB>draft<TAB>author<TAB>head<TAB>updatedAt<TAB>title`.
  The list is ascending by number. **Process it in that order: oldest first (lowest PR number, bottom of the PR
  list), then upward. Use `bash loop/pr_review.sh next` to get the single oldest ready PR; never use `tail`, never
  start from the highest/newest PR and never reorder the queue.**
- Ready = `draft` is `false`; skip `true` (drafts). **Sweep every ready PR, including ones already commented on.**
  Skip only when a comment whose first line is `Verdict: <x>` already exists for the same body hash. If a PR has an
  old free-form comment with no `Verdict:` line, re-post the corrected verdict (reuse the stored verdict and summary;
  re-run the red team if the body changed). If it has `reviewing_at` but no `comment_url` (a pass died mid-review),
  resume at step 2 without a second status comment.
- **Merge backlog first:** any state with `verdict: upheld` and no `merged_at` is merged before new reviews (do not
  re-review or re-comment it): `bash loop/pr_review.sh merge <num>`, resolve conflicts if any, record `merged_at` and
  `merge_commit`.
- For each ready PR not skipped (process as many as fit this pass):
  1. **Announce the review first:** if the state has no `reviewing_at` for this body hash, run
     `bash loop/pr_review.sh reviewing <num>` (it posts "Currently in review"), then record `reviewing_at` and
     `status_comment_url` in the state.
  2. `bash loop/pr_review.sh prepare <num>` -> dir with `meta.json`, `body.md`, `diff.patch`, `diffstat.txt`, `tree/`
     (tree may be absent if the fork is gone; then use `diff.patch` only).
  3. Write `loop/scratch/prreview/<num>/redteam-task.md` (template below). Run
     `bash loop/oc.sh redteam <tree-or-repo> loop/scratch/prreview/<num>/redteam-task.md 1800` — use the `tree/` dir
     if present, else the repo root; read-only; no QEMU.
  4. Read the red team's JSON verdict from the oc.sh output/log; write
     `loop/scratch/prreview/<num>/comment.md`. The FIRST line MUST be exactly `Verdict: <upheld|refuted|inconclusive>`
     using the red team's JSON `verdict`, then its `public_comment`. If `refuted` or `inconclusive`, the body MUST
     state why: the red team's `reason`, the strongest `alternative`, and the `check` that decided it. If `upheld`, a
     one-line basis is enough. It MUST NOT contain `/home/`, `loop/scratch|runs|findings|oracle`, a secret, a
     disassembly listing, or the private repo name.
  5. `bash loop/pr_review.sh comment <num> loop/scratch/prreview/<num>/comment.md`. If refused, remove the offending
     line and retry once; else record the refusal.
  6. **Merge an upheld PR:** if the verdict is `upheld`, `bash loop/pr_review.sh merge <num>` (fetches the PR head,
     merges it into `main`; a clean merge is committed and pushed by the script). Exit 10 = conflicts: resolve them in
     the working tree — docs union + regenerate, code keep both intents, never `git merge --abort`; run the relevant
     tests (and a build + oracle score if `emulators/qemu-a6400/**` changed); then `git add -A`, commit with the PR
     merge message + the trailer, `git push private main`. Never merge a `refuted`/`inconclusive` verdict.
  7. Update `loop/scratch/prreview/state.json` key `"<num>"`:
     `{"state":..., "draft":false, "body_sha256":"<sha of body.md>", "reviewing_at":"<ISO>", "status_comment_url":...,
     "reviewed_at":"<ISO>", "comment_url":..., "verdict":..., "merged_at":"<ISO or null>", "merge_commit":"<short sha or null>"}`.
- Time running out: stop after the current PR; the next pass resumes from the state.

## 3. Record and stop
- Append sync/PR blockers to `loop/NOTICES.md` (newest first); if `research-log/` changed, commit and push private.
- If `loop/PRREVIEW-STOP` exists, end the pass.

## Red-team task template (write per PR)
```
# Red team: upstream PR #<num> — <title>
Independently falsify this PR. Author: <author>. Read-only: no edits/commits/pushes/QEMU.
Evidence: body `loop/scratch/prreview/<num>/body.md`, diff `.../diff.patch`, diffstat `.../diffstat.txt`,
tree `.../tree` (if present). PR: <url>.
1. Write the strongest alternative explanation of the PR's evidence (one paragraph).
2. Pick ONE discriminating check and run it yourself (grep/diff/read the tree/diff).
3. Refute if the diff touches firmware/dumps/binaries/private paths, adds a workstation path/secret, contains a
   disassembly listing, weakens/deletes a test, fabricates a constant with no source, silences unmodelled logging
   with a blanket window, drops a default no-response path, or the claims/numbers do not match the code or the
   evidence. Otherwise uphold (or inconclusive).
Reply with ONE JSON object:
{"verdict":"upheld|refuted|inconclusive","alternative":"...","check":"...","reason":"<=3 lines",
 "public_comment":"must start exactly `Verdict: <upheld|refuted|inconclusive>` then <=7 public-safe lines; no /home, no loop/ paths, no secrets, no disassembly, no private repo"}
```

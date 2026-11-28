#!/bin/bash
# Open a DRAFT pull request upstream (ivica00/bionz-x-research) for one accepted lead.
#   bash loop/pr.sh <lead>            build, gate, test, push the branch, open the draft PR (prints its URL)
#   bash loop/pr.sh <lead> --check    same build, gates and tests, but no push and no PR (dry run)
#   bash loop/pr.sh <lead> --ready    mark the draft ready for review when: accepted on main, red team upheld,
#                                     upstream CI green, PR mergeable (exit 4 = stays draft, reason printed)
#   bash loop/pr.sh <lead> --show     print the lead's upstream PR: state, body, comments and reviews (read only)
#   bash loop/pr.sh <lead> --comment <file.md>   post <file.md> as a comment on the lead's upstream PR, after
#                                     text gates (no workstation paths, secrets, private repo, binaries, disassembly)
# Run by the orchestrator after loop-orchestrate step 8b put "accept <lead> ..." on main and pushed main to private.
#
# Upstream rules (CONTRIBUTING.MD "Work in the main repository", "Make a focused change", "Pull requests"):
# focused branch from upstream main, draft PR once the result is verified, English only, no proprietary firmware,
# extracted binaries, backups, raw dumps or generated payloads; report validation honestly.
# So the PR branch is built from a FRESH upstream main plus ONLY the lead's own accept commit (never from private
# main, which tracks the captured dump), and every gate below must pass or nothing leaves this machine.
set -euo pipefail
cd "$(dirname "$0")/.."
R=$PWD
lead=${1:?usage: loop/pr.sh <lead> [--check|--ready] [--from <commit>] [--docs]}
# --docs (user's decision 2026-11-24): a separate docs-only PR that backfills the evidence record for an earlier loop
# PR. Needs --from <commit> (subject 'accept <lead> (evidence): ...'), uses branch emu-loop/<lead>-evidence, and every
# changed path must be an evidence record, the knowledge map, the status dashboard or README.md.
# --records (user's request 2026-11-26): a docs-only PR for evidence records of work that was NOT accepted
# (diagnostic findings). Needs --from <commit> with subject 'records <lead> (evidence): ...'; implies --docs, so only
# record/map/status files may change, and every content gate and test below still applies. Never marked ready here.
DOCS=0
RECORDS=0
args=()
for a in "${@:2}"; do
  case $a in --docs) DOCS=1 ;; --records) RECORDS=1; DOCS=1 ;; *) args+=("$a") ;; esac
done
set -- "$lead" "${args[@]}"
mode=${2:-}
FROM=
# --from <commit>: send this single non-merge commit instead of the lead's accept commit on main. Only for a port of an
# accepted lead whose change lives elsewhere now (e.g. L0008's hunk moved into the v11 patch); the lead must still be
# accepted on main, and every gate below still applies.
if [ "$mode" = --from ]; then FROM=${3:?--from needs a commit}; mode=${4:-}
elif [ "${3:-}" = --from ]; then FROM=${4:?--from needs a commit}; fi
[[ $lead =~ ^L[0-9]{4}$ ]] || { echo "pr.sh: bad lead id: $lead" >&2; exit 2; }
[[ -z $mode || $mode == --check || $mode == --ready || $mode == --show || $mode == --comment || $mode == --update ]] || { echo "pr.sh: unknown option $mode" >&2; exit 2; }

UPSTREAM=ivica00/bionz-x-research
GH="${GH:-/mnt/c/Program Files/GitHub CLI/gh.exe}"   # default: the Windows gh, already signed in (WSL has none); the container sets GH=gh
BR=emu-loop/$lead
W=.claude/worktrees/upstream-$lead
OUT=loop/scratch/$lead/upstream-pr
if [ "$DOCS" = 1 ]; then
  [ -n "$FROM" ] || [ "$mode" = --ready ] || [ "$mode" = --show ] || { echo "pr.sh: --docs needs --from <commit>" >&2; exit 2; }
  BR=emu-loop/$lead-evidence; W=.claude/worktrees/upstream-$lead-evidence; OUT=loop/scratch/$lead/upstream-pr-evidence
fi
# Firmware addresses in code comments are allowed upstream (user's decision 2026-11-18; upstream already cites them).
# Disassembly listings stay refused. Set ALLOW_FW_ADDRESSES=0 to refuse addresses again.
ALLOW_FW_ADDRESSES=${ALLOW_FW_ADDRESSES:-1}
# alexscemo/bionz-x-research-loop is private and must NEVER become public: it is never a PR head, never forked from,
# never pushed to from here, and no visibility is ever changed.
PRIVATE_REPO=bionz-x-research-loop
mkdir -p "$OUT"
fail() { echo "pr.sh: REFUSED: $*" >&2; exit 3; }
# gh runs under WSL git-bash on the Windows host (needs a -w path) or natively in the container (no wslpath).
winpath() { if command -v wslpath >/dev/null 2>&1; then wslpath -w "$1"; else printf '%s\n' "$1"; fi; }

# --show / --comment: read the lead's upstream PR thread, or answer it with an evidence comment.
if [ "$mode" = --show ] || [ "$mode" = --comment ]; then
  num=$("$GH" pr list -R "$UPSTREAM" --state all --author @me --json number,headRefName \
       -q ".[] | select(.headRefName == \"$BR\") | .number" | tr -d '\r' | head -1)
  [ -n "$num" ] || fail "no upstream PR from $BR"
  if [ "$mode" = --show ]; then
    "$GH" pr view "$num" -R "$UPSTREAM" --json number,title,state,isDraft,body,comments,reviews \
      -q '"#\(.number) \(.state) draft=\(.isDraft) \(.title)\n--- body\n\(.body)\n--- comments",
          (.comments[] | "[\(.author.login) \(.createdAt)]\n\(.body)\n"),
          "--- reviews", (.reviews[] | "[\(.author.login) \(.state) \(.submittedAt)]\n\(.body)\n")' | tr -d '\r'
    "$GH" api "repos/$UPSTREAM/pulls/$num/comments" \
      --jq '.[] | "[inline \(.user.login) \(.path):\(.line // .original_line)]\n\(.body)\n"' | tr -d '\r'
    exit 0
  fi
  f=${3:?--comment needs a markdown file}; [ -f "$f" ] || fail "no such file: $f"
  [ "$(wc -c < "$f")" -le 65000 ] || fail "comment over 65000 bytes"
  LC_ALL=C grep -q -P '[\x00-\x08\x0E-\x1F]' "$f" && fail "binary bytes in comment"
  grep -n -E -i "/home/|/mnt/[a-z]/|C:\\\\Users|C:/Users|BEGIN [A-Z ]*PRIVATE KEY|gh[pousr]_[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16}|$PRIVATE_REPO|claude\.ai/code|loop/(scratch|runs|findings|oracle)" "$f" \
    && fail "workstation path, secret, private repo, session link or private loop path in comment"
  grep -n -E '^\s*(0x)?[0-9a-fA-F]{8}:\s+([0-9a-fA-F]{2,8}\s+)+[a-z]' "$f" && fail "disassembly listing in comment"
  "$GH" pr comment "$num" -R "$UPSTREAM" --body-file "$(winpath "$R/$f")" | tr -d '\r'
  exit 0
fi

# --ready: take the lead's upstream draft PR out of draft, only when every gate holds; otherwise it stays a draft.
#   exit 0 = ready (or already ready), 4 = stays draft for now (reason printed: CI pending, red team, ...), 3 = refused.
if [ "$mode" = --ready ]; then
  wait_() { echo "pr.sh: $lead stays draft: $*" >&2; exit 4; }
  # No '| grep -q .' here: under pipefail, grep's early exit SIGPIPEs git log when a lead has 2+ accept commits.
  [ -n "$(git log --format=%H --grep="^accept $lead " main)" ] || fail "no 'accept $lead' commit on main"
  python3 - "$lead" <<'PY' || wait_ "leads.jsonl has no accepted row with an upheld red team"
import json, sys
lead = sys.argv[1]
ok = any(r.get("id") == lead and r.get("status") == "accepted" and str(r.get("redteam", "")).startswith("upheld")
         for r in map(json.loads, filter(str.strip, open("loop/leads.jsonl"))))
sys.exit(0 if ok else 1)
PY
  pr=$("$GH" pr list -R "$UPSTREAM" --state all --author @me --json number,isDraft,headRefName,state \
       -q ".[] | select(.headRefName == \"$BR\") | \"\(.number) \(.isDraft) \(.state)\"" | tr -d '\r' | head -1)
  [ -n "$pr" ] || fail "no upstream PR from $BR (open it first: bash loop/pr.sh $lead)"
  read -r num draft state <<< "$pr"
  url="https://github.com/$UPSTREAM/pull/$num"
  [ "$state" = OPEN ] || { echo "$url ($state; nothing to do)"; exit 0; }
  [ "$draft" = true ] || { echo "$url (already ready for review)"; exit 0; }
  mergeable=$("$GH" pr view "$num" -R "$UPSTREAM" --json mergeable -q .mergeable | tr -d '\r')
  [ "$mergeable" = MERGEABLE ] || wait_ "GitHub mergeable state is '$mergeable' (conflict with upstream main or not computed yet)"
  # Every check must have finished and passed; none at all (e.g. fork CI awaiting maintainer approval) is not green.
  checks=$("$GH" pr checks "$num" -R "$UPSTREAM" --json name,bucket -q '.[] | "\(.bucket) \(.name)"' 2>/dev/null | tr -d '\r' || true)
  # Older gh (the container's) has no --json on `pr checks`: parse its plain "name<TAB>state<TAB>..." lines instead.
  [ -n "$checks" ] || checks=$("$GH" pr checks "$num" -R "$UPSTREAM" 2>/dev/null | tr -d '\r' \
      | awk -F'\t' 'NF >= 2 {print $2 " " $1}' || true)
  [ -n "$checks" ] || wait_ "no CI checks reported on PR #$num yet (fork workflows may need maintainer approval)"
  notok=$(printf '%s\n' "$checks" | grep -v -E '^(pass|skipping) ' || true)
  [ -z "$notok" ] || wait_ "CI not green on PR #$num: $(printf '%s' "$notok" | tr '\n' ';')"
  "$GH" pr ready "$num" -R "$UPSTREAM" | tr -d '\r'
  echo "https://github.com/$UPSTREAM/pull/$num (ready for review)"
  exit 0
fi

# --update: merge current upstream main into an existing PR branch; resolve the shared/generated docs by taking
# upstream's copy and re-deriving this lead's record rows, run the docs checks, then fast-forward push (never force).
if [ "$mode" = --update ]; then
  num=$("$GH" pr list -R "$UPSTREAM" --state open --author @me --json number,headRefName \
       -q ".[] | select(.headRefName == \"$BR\") | .number" | tr -d '\r' | head -1)
  [ -n "$num" ] || fail "no open upstream PR from $BR"
  [ -n "$FROM" ] || fail "--update needs --from <commit> (the port commit that adds the record)"
  C=$(git rev-parse --verify -q "$FROM^{commit}") || fail "--from $FROM is not a commit"
  git fetch -q origin main
  canpush=$("$GH" api "repos/$UPSTREAM" --jq .permissions.push | tr -d '\r')
  if [ "$canpush" = true ]; then
    SRC="https://github.com/$UPSTREAM.git"
  else
    login=$("$GH" api user --jq .login | tr -d '\r')
    SRC="https://github.com/$login/bionz-x-research.git"
  fi
  git fetch -q "$SRC" "refs/heads/$BR" || fail "cannot fetch $BR from $SRC"
  FETCH=$(git rev-parse FETCH_HEAD)
  UW=.claude/worktrees/update-$lead
  git worktree remove --force "$UW" 2>/dev/null || true
  git branch -D "update-$lead" 2>/dev/null || true
  git worktree add -q -b "update-$lead" "$UW" "$FETCH" || fail "worktree add failed"
  cleanup_update() { git worktree remove --force "$UW" 2>/dev/null || true; git branch -D "update-$lead" 2>/dev/null || true; }
  if ! git -C "$UW" merge --no-commit --no-ff origin/main > "$OUT/update-merge.log" 2>&1; then
    bad=$(git -C "$UW" diff --name-only --diff-filter=U \
          | grep -v -E '^(README\.md|docs/evidence/README\.md|docs/images/research-status\.svg|docs/map/index\.json|docs/map/qemu-a6400\.md|docs/map/sources/qemu-a6400\.toml)$' || true)
    if [ -n "$bad" ]; then
      git -C "$UW" merge --abort 2>/dev/null || true; cleanup_update
      fail "code conflict on upstream merge: $bad"
    fi
    for f in $(git -C "$UW" diff --name-only --diff-filter=U); do
      git -C "$UW" checkout --theirs -- "$f"
      git -C "$UW" add -- "$f"
    done
  fi
  if ! git -C "$UW" rev-parse -q --verify MERGE_HEAD >/dev/null; then
    cleanup_update
    echo "https://github.com/$UPSTREAM/pull/$num (already up to date with upstream main)"; exit 0
  fi
  python3 loop/pr_docs.py "$UW" "$C" > "$OUT/update-pr-docs.log" 2>&1 \
      || { git -C "$UW" merge --abort 2>/dev/null || true; cleanup_update; fail "pr_docs.py failed ($OUT/update-pr-docs.log)"; }
  ( cd "$UW" && python3 -m tools.research.knowledge_map build && python3 -m tools.research.render_research_status --write ) \
      > "$OUT/update-map.log" 2>&1 \
      || { git -C "$UW" merge --abort 2>/dev/null || true; cleanup_update; fail "map/status regeneration failed ($OUT/update-map.log)"; }
  ( cd "$UW" && python3 -m unittest tests.test_knowledge_map tests.test_research_status_sync -q ) \
      > "$OUT/update-tests.log" 2>&1 || { cleanup_update; fail "docs tests failed ($OUT/update-tests.log)"; }
  git -C "$UW" add -A
  git -C "$UW" commit -m "merge upstream main into $BR" \
      -m "Resolve the shared/generated docs against upstream: keep upstream's copy and re-derive this PR's evidence row." \
      -m "Co-Authored-By: opencode <noreply@opencode.ai>" > "$OUT/update-commit.log" 2>&1 \
      || { cleanup_update; fail "merge commit failed ($OUT/update-commit.log)"; }
  git -C "$UW" push -q "$SRC" "HEAD:refs/heads/$BR" \
      || { echo "pr.sh: push failed (not a fast-forward?)" >&2; cleanup_update; exit 3; }
  cleanup_update
  echo "https://github.com/$UPSTREAM/pull/$num (branch $BR updated with current upstream main)"
  exit 0
fi

# 1. The lead's accept commit on main (exactly one).
if [ "$RECORDS" = 1 ]; then
  [ -n "$FROM" ] || fail "--records needs --from <commit>"
  C=$(git rev-parse --verify -q "$FROM^{commit}") || fail "--from $FROM is not a commit"
  git log -1 --format=%s "$C" | grep -q "^records $lead (evidence): " || fail "--records commit subject must start with 'records $lead (evidence): '"
else
  commits=$(git log --format='%H %s' --grep="^accept $lead " main | grep -v " accept $lead (evidence): " | cut -d' ' -f1)
  [ "$(printf '%s\n' "$commits" | grep -c .)" = 1 ] || fail "need exactly one 'accept $lead' commit on main, found: ${commits:-none}"
  C=$commits
  if [ -n "$FROM" ]; then
    C=$(git rev-parse --verify -q "$FROM^{commit}") || fail "--from $FROM is not a commit"
    git log -1 --format=%s "$C" | grep -q "^accept $lead " || fail "--from commit subject must start with 'accept $lead '"
  fi
fi
[ "$(git rev-list --parents -n1 "$C" | wc -w)" = 2 ] || fail "$C is a merge commit"
if [ "$DOCS" = 1 ]; then
  [ "$RECORDS" = 1 ] || git log -1 --format=%s "$C" | grep -q "^accept $lead (evidence): " || fail "--docs commit subject must start with 'accept $lead (evidence): '"
  nondoc=$(git diff --name-only "$C^" "$C" | grep -v -E '^(docs/evidence/[0-9]{4}-[a-z0-9-]+\.md|docs/evidence/README\.md|docs/map/.*|docs/images/(research-status|test-growth)\.svg|README\.md)$' || true)
  [ -z "$nondoc" ] || fail "--docs PR may only touch evidence/map/status files, found: $nondoc"
fi

# 2. Path, size, type and content gates on that commit alone.
git diff --numstat "$C^" "$C" > "$OUT/numstat.txt"
git diff --raw "$C^" "$C" > "$OUT/raw.txt"
bad=$(awk '{print $NF}' "$OUT/raw.txt" | grep -E -i \
  '(^|/)(firmware|artifacts|backups|dumps?|loop|\.claude|scratch|sandbox|research-log)/|a6400-nflasha|nflasha|\.(bin|elf|ko|so|img|raw|tar|tgz|gz|xz|zip|7z|qcow2|ppm|dump|dmp|fw|pkg|dat|iso|bak)$|\.local\.json$|(^|/)\.env' || true)
[ -z "$bad" ] || fail "forbidden paths: $bad"
grep -q ' 120000 ' "$OUT/raw.txt" && fail "symlink in diff"
awk '$1=="-"{print $3}' "$OUT/numstat.txt" | grep . && fail "binary file in diff (above)"
# Size gate (user's choice A, 2026-11-28): limit only files the commit ADDS, so a
# commit may modify an upstream file larger than 256 KiB (sony_a6400.c is 273,652 B). A new file
# over the limit is still refused. docs/map/index.json (the generated knowledge-map index, ~315 KB)
# stays the one exemption (user's decision 2026-11-24: every PR carries an evidence record, which
# regenerates it); step 3 requires it to be byte-identical to a fresh `knowledge_map build` on the
# PR tree, so it can only ever carry generated content.
MAP_INDEX=docs/map/index.json
git diff --name-only --diff-filter=A "$C^" "$C" | while read -r f; do
  [ "$f" = "$MAP_INDEX" ] && continue
  s=$(git cat-file -s "$C:$f"); [ "$s" -le 262144 ] || { echo "pr.sh: REFUSED: $f is $s bytes (> 256 KiB)" >&2; exit 3; }
done
git diff "$C^" "$C" | grep '^+' | grep -v '^+++' > "$OUT/added.txt" || true
grep -n -E '^\+\s*(0x)?[0-9a-fA-F]{8}:\s+([0-9a-fA-F]{2,8}\s+)+[a-z]' "$OUT/added.txt" && fail "disassembly listing in added lines"
grep -n -E -i '/home/|/mnt/[a-z]/|C:\\\\Users|C:/Users|BEGIN [A-Z ]*PRIVATE KEY|gh[pousr]_[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16}' "$OUT/added.txt" \
  && fail "workstation path or secret in added lines"
addrs=$({ grep -o -E '0x(5[0-9A-Fa-f]|6[0-4])[0-9A-Fa-f]{6}' "$OUT/added.txt" || true; } | sort -u | wc -l)
if [ "$addrs" -gt 0 ] && [ "$ALLOW_FW_ADDRESSES" != 1 ]; then
  fail "$addrs distinct firmware code/data addresses (0x5xxxxxxx-0x64xxxxxx) in added lines; the loop forbids firmware addresses in public places unless the human sets ALLOW_FW_ADDRESSES=1"
fi
LC_ALL=C grep -n -P '[^\x00-\x7F]' "$OUT/added.txt" > "$OUT/non-ascii.txt" && echo "pr.sh: note: non-ASCII characters in added lines, check English-only ($OUT/non-ascii.txt)" >&2

# 3. Fresh upstream main + the lead's change only, in its own worktree.
git fetch -q origin main
git worktree remove --force "$W" 2>/dev/null || true
git branch -D "$BR" 2>/dev/null || true
git worktree add -q -b "$BR" "$W" origin/main
# Evidence records (user's decision 2026-11-24): the commit's shared/generated index files (map sources and outputs,
# evidence README table, status card, README cache buster) sit on top of earlier loop records that may not be
# upstream yet, so they are not patched across. The record files apply as written; loop/pr_docs.py re-adds the new
# record IDs and README rows on the fresh tree, and the map and status card are regenerated there.
DOCGEN='^(README\.md|docs/evidence/README\.md|docs/images/(research-status|test-growth)\.svg|docs/map/.*)$'
newrec=$(git diff --name-only --diff-filter=A "$C^" "$C" | grep -E '^docs/evidence/[0-9]{4}-[a-z0-9-]+\.md$' || true)
if [ -n "$newrec" ]; then
  excl=$(git diff --name-only "$C^" "$C" | grep -E "$DOCGEN" | sed 's/^/:(exclude)/' || true)
  git diff --binary "$C^" "$C" -- . $excl > "$OUT/lead.diff"
else
  git diff --binary "$C^" "$C" > "$OUT/lead.diff"
fi
git -C "$W" apply --index "$R/$OUT/lead.diff" 2>"$OUT/apply.err" || {
  fail "the change does not apply to upstream main (it builds on loop work not upstream yet; send that first): $(head -3 "$OUT/apply.err")"; }
if [ -n "$newrec" ]; then
  python3 loop/pr_docs.py "$W" "$C" > "$OUT/pr-docs.txt" 2>&1 || fail "pr_docs.py failed ($OUT/pr-docs.txt)"
  ( cd "$W" && python3 -m tools.research.knowledge_map build && python3 -m tools.research.render_research_status --write ) \
    > "$OUT/map-build.txt" 2>&1 || fail "map/status regeneration failed on the PR tree ($OUT/map-build.txt)"
  git -C "$W" add -A -- README.md docs/evidence/README.md docs/images docs/map
  ( cd "$W" && python3 -m unittest tests.test_knowledge_map tests.test_research_status_sync -q ) > "$OUT/docs-tests.txt" 2>&1 \
    || fail "evidence record breaks the map/status tests on the PR tree ($OUT/docs-tests.txt)"
elif git diff --name-only "$C^" "$C" | grep -qx "$MAP_INDEX"; then
  ( cd "$W" && python3 -m tools.research.knowledge_map build ) > "$OUT/map-build.txt" 2>&1 || fail "knowledge_map build failed on the PR tree ($OUT/map-build.txt)"
  git -C "$W" diff --quiet -- docs/map || fail "$MAP_INDEX (or another docs/map output) is not the fresh knowledge_map build output on the PR tree"
fi
subject=$(git log -1 --format=%s "$C" | sed -E 's/^accept L[0-9]{4} \([^)]*\): //')
# Keep every sentence: drop only trailer lines, and replace private loop paths / finding ids in place (dropping whole
# lines cut sentences in half, e.g. PR #39's description).
body=$(git log -1 --format=%b "$C" | grep -v -E 'Co-Authored-By|Claude-Session|claude\.ai/' \
       | sed -E 's#[[:space:]]*\([^)]*(F-[0-9]{4}|loop/)[^)]*\)##g; s#loop/[^ ,;)]*#a local log#g; s#F-[0-9]{4}##g; s#[[:space:]]*[Ff]inding[[:space:]]*\.##g' || true)
git -C "$W" commit -q -F - <<EOF
a6400: $subject

$body

${PR_TRAILER:-Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>}
EOF

# 4. Validation on the PR tree, reported as run (CONTRIBUTING "Validate").
ids() { grep -E '^(FAIL|ERROR): ' "$1" | sort -u || true; }
( cd "$W" && timeout 1800 python3 -m unittest discover -s tests -q ) > "$OUT/unittest.txt" 2>&1 && ut=passed || ut=failed
if [ "$ut" = failed ]; then
  # Same suite on plain upstream main in this environment (cached per upstream commit): only NEW failures count.
  up=$(git rev-parse origin/main); BL=loop/scratch/upstream-baseline/$up.txt
  if [ ! -s "$BL" ]; then
    mkdir -p loop/scratch/upstream-baseline; UW=.claude/worktrees/upstream-main
    git worktree remove --force "$UW" 2>/dev/null || true
    git worktree add -q --detach "$UW" "$up"
    ( cd "$UW" && timeout 1800 python3 -m unittest discover -s tests -q ) > "$BL" 2>&1 || true
    git worktree remove --force "$UW"
  fi
  ids "$OUT/unittest.txt" > "$OUT/fail-ids.txt"; ids "$BL" > "$OUT/fail-ids-upstream.txt"
  comm -23 "$OUT/fail-ids.txt" "$OUT/fail-ids-upstream.txt" > "$OUT/fail-ids-new.txt"
  n_new=$(grep -c . "$OUT/fail-ids-new.txt" || true); n_old=$(grep -c . "$OUT/fail-ids-upstream.txt" || true)
  if [ "$n_new" = 0 ]; then
    ut="no new failures ($n_old failing ids also fail on upstream main ${up:0:7} in this environment, mostly optional deps)"
  else
    ut="FAILED: $n_new new failing ids vs upstream main ($OUT/fail-ids-new.txt)"
  fi
fi
( cd "$W" && python3 -m tools.research.render_research_status --check ) > "$OUT/status-check.txt" 2>&1 && st=passed || st="FAILED (rc $?)"
ut_tail=$(grep -E '^(Ran [0-9]+ tests|OK|FAILED)' "$OUT/unittest.txt" | tail -2 | tr -d '\r' || true)
git -C "$W" diff --stat origin/main..HEAD > "$OUT/diffstat.txt"

# PR description: summary, what changes, oracle evidence table, red-team verdict, verification, limitations
# (loop/pr_body.py; refuses on private paths, repo name, finding ids or session links).
python3 loop/pr_body.py "$lead" "$C" $([ "$DOCS" = 1 ] && echo --docs) $([ "$RECORDS" = 1 ] && echo --records) --ut "$ut" --ut-tail "$ut_tail" --st "$st" --diffstat "$OUT/diffstat.txt" \
  > "$OUT/body.md" || fail "PR body: pr_body.py refused or failed"

if [ "$mode" = --check ]; then
  echo "pr.sh: --check OK for $lead: branch $BR ready in $W (not pushed). Tests: $ut. Status check: $st."
  echo "pr.sh: diffstat $OUT/diffstat.txt, PR body $OUT/body.md"
  exit 0
fi
case $ut in passed|"no new failures"*) ;; *) fail "unit tests: $ut; not opening a PR";; esac

# 5. Push the branch where upstream allows it (own branch if we have write access, else the user's fork), open a draft PR.
existing=$("$GH" pr list -R "$UPSTREAM" --state all --author @me --json url,headRefName -q ".[] | select(.headRefName == \"$BR\") | .url" | tr -d '\r')
[ -n "$existing" ] && { echo "$existing"; exit 0; }
canpush=$("$GH" api "repos/$UPSTREAM" --jq .permissions.push | tr -d '\r')
if [ "$canpush" = true ]; then
  git -C "$W" push -q "https://github.com/$UPSTREAM.git" "HEAD:refs/heads/$BR"
  head=$BR
else
  login=$("$GH" api user --jq .login | tr -d '\r')
  fork=$login/bionz-x-research
  [ "${fork#*/}" != "$PRIVATE_REPO" ] || fail "refusing to use the private repo as a fork"
  "$GH" repo view "$fork" --json name >/dev/null 2>&1 || "$GH" repo fork "$UPSTREAM" --clone=false --default-branch-only --fork-name bionz-x-research >/dev/null
  # The head must be a genuine fork of upstream named bionz-x-research, never the private repo.
  parent=$("$GH" repo view "$fork" --json parent --jq '.parent.owner.login + "/" + .parent.name' | tr -d '\r')
  [ "$parent" = "$UPSTREAM" ] || fail "$fork is not a fork of $UPSTREAM (parent: ${parent:-none})"
  git -C "$W" push -q "https://github.com/$fork.git" "HEAD:refs/heads/$BR"
  head="$login:$BR"
fi
"$GH" pr create -R "$UPSTREAM" --base main --head "$head" --draft \
  --title "a6400: $subject" --body-file "$(winpath "$R/$OUT/body.md")" | tr -d '\r'

#!/bin/bash
# Run one opencode worker (deepseek via opencode-go) for the loop.
#   loop/oc.sh <lead|redteam|runner> <workdir inside the repo> <task file inside the repo> [timeout_s]
# Prompt = role instructions (lead-experiment / redteam-and-registry skill, or roles/runner.md) + safety block + task.
# Prints the worker's last text (<= 40 lines) and the log dir. Exit: worker's rc, 124 on timeout, 2 on bad args.
# opencode's own permission rules are not trusted alone: gh is shimmed, every push URL is rewritten to a dead scheme,
# a pre-push hook fails, and the orchestrator checks the oracle checksum and the worktree diff after every worker.
set -uo pipefail
R="$(cd "$(dirname "$0")/.." && pwd)"
[ $# -ge 3 ] || { sed -n 2,4p "$0"; exit 2; }
role=$1; dir=$(realpath -m "$2"); task=$(realpath -m "$3"); to=${4:-5400}
for p in "$dir" "$task"; do
    case "$p/" in "$R"/*) ;; *) echo "refused: $p is outside $R" >&2; exit 2;; esac
done
[ -d "$dir" ] && [ -f "$task" ] || { echo "workdir or task file missing" >&2; exit 2; }
case $role in
    lead) instr="$R/.claude/skills/lead-experiment/SKILL.md" ;;
    redteam) instr="$R/.claude/skills/redteam-and-registry/SKILL.md" ;;
    runner) instr="$R/loop/roles/runner.md" ;;
    *) echo "role must be lead, redteam or runner" >&2; exit 2 ;;
esac
MODEL=${OC_MODEL:-opencode-go/deepseek-v4.1-flash}
log="$R/loop/runs/oc/$role-$(date -u +%Y%m%dT%H%M%SZ)-$$"
mkdir -p "$log"
{ cat "$instr"; echo; cat "$R/loop/roles/safety.md"; echo
  # knowledge-graph usage (2026-11-25, human): only when a graph exists
  [ -f "$R/graphify-out/graph.json" ] && { cat "$R/loop/roles/graph.md"; echo; }
  echo "## Task"; echo
  echo "Your git worktree (make every edit and commit here, cd into it first): $dir"
  echo "Repository root (read-only for you, except your out dir): $R"
  echo "Out dir: $log"; echo; cat "$task"; } > "$log/prompt.md"

export PATH="$R/loop/shims:$PATH" OPENCODE_CONFIG="$R/opencode.json"
# Worker commits stay on local lead branches (never pushed) under a fixed, honest identity.
export GIT_AUTHOR_NAME="emu-loop worker ($role)" GIT_COMMITTER_NAME="emu-loop worker ($role)"
export GIT_AUTHOR_EMAIL="$(git -C "$R" config user.email)" GIT_COMMITTER_EMAIL="$(git -C "$R" config user.email)"
export GIT_CONFIG_COUNT=6 GIT_CONFIG_KEY_0=core.hooksPath GIT_CONFIG_VALUE_0="$R/loop/githooks"
i=1
for prefix in https:// http:// ssh:// git@ git://; do
    export "GIT_CONFIG_KEY_$i=url.loop-push-blocked://.pushInsteadOf" "GIT_CONFIG_VALUE_$i=$prefix"
    i=$((i + 1))
done

timeout -k 30 "$to" "$HOME/.opencode/bin/opencode" run "Follow the attached instructions exactly." \
    --auto --format json -m "$MODEL" --dir "$R" --title "loop $role" -f "$log/prompt.md" \
    > "$log/events.jsonl" 2> "$log/stderr.log" < /dev/null
rc=$?
echo "$rc" > "$log/rc"
python3 - "$log/events.jsonl" <<'EOF' | tail -n 40
import json, sys
texts, tokens = [], 0
for line in open(sys.argv[1], errors="replace"):
    try:
        ev = json.loads(line)
    except ValueError:
        continue
    part = ev.get("part") or {}
    if part.get("type") == "text" and part.get("text"):
        texts.append(part["text"])
    if part.get("type") == "step-finish":
        t = part.get("tokens") or {}
        tokens += t.get("input", 0) + t.get("output", 0) + t.get("reasoning", 0)
print("\n".join(texts[-2:]) if texts else "(no text from worker)")
print(f"[tokens {tokens}]")
EOF
[ $rc -eq 0 ] || tail -n 5 "$log/stderr.log"
echo "[rc $rc] log: ${log#$R/}"
exit $rc

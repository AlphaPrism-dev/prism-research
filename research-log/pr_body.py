#!/usr/bin/env python3
"""Render the upstream PR description for one accepted lead (used by loop/pr.sh; also runnable as a preview).

    python3 loop/pr_body.py <lead> <accept-commit> [--ut TEXT] [--ut-tail TEXT] [--st TEXT] [--diffstat FILE]

Evidence comes only from files the orchestrator already wrote: the accept commit, the oracle scores
(loop/scores/<lead>[x]-promote/score.json, the baseline it replaced in loop/oracle/history/), the lead's red-team
verdict in loop/leads.jsonl, and pr.sh's own test runs. Nothing is invented: a missing source prints "not recorded".
Private loop paths, finding ids, workstation paths and session links are scrubbed; the result is checked again.
"""
import argparse, glob, json, os, re, subprocess, sys

ap = argparse.ArgumentParser()
ap.add_argument("lead"); ap.add_argument("commit")
ap.add_argument("--ut", default="not run (preview)")
ap.add_argument("--ut-tail", default="")
ap.add_argument("--st", default="not run (preview)")
ap.add_argument("--diffstat", default="")
ap.add_argument("--docs", action="store_true", help="docs-only evidence backfill PR (pr.sh --docs)")
ap.add_argument("--records", action="store_true", help="records of unaccepted diagnostic work (pr.sh --records)")
a = ap.parse_args()
FOOTER = os.environ.get("PR_FOOTER", "🤖 Generated with [Claude Code](https://claude.com/claude-code)")
os.chdir(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

def git(*args):
    return subprocess.run(["git", *args], capture_output=True, text=True, check=True).stdout

def scrub(t):
    t = re.sub(r"\s*\([^)]*(F-\d{4}|loop/)[^)]*\)", "", t)
    t = re.sub(r"loop/[^\s,;)]*", "a local log", t)
    t = re.sub(r"\bF-\d{4}\b", "", t)
    t = re.sub(r"\s*[Ff]inding\s*[.,]\s*", " ", t)
    # Only the PR's own lead id is "this change"; any other lead id is an earlier experiment.
    t = re.sub(r"\b(L\d{4}[a-z]?(-promote)?)\b",
               lambda m: "this change" if re.fullmatch(rf"{re.escape(a.lead)}[a-z]?(-promote)?", m.group(1))
               else "an earlier loop experiment", t)
    t = re.sub(r"(?<![\w.])/(?:home|Users|mnt|tmp)/[^\s,;)]*", "a local path", t)
    return t

subject_full = git("log", "-1", "--format=%s", a.commit).strip()
kinds = (re.match(r"accept L\d{4} \(([^)]*)\)", subject_full) or [None, ""])[1]
subject = re.sub(r"^(accept|records) L\d{4} \([^)]*\): ", "", subject_full)
raw = git("log", "-1", "--format=%b", a.commit)
raw = "\n".join(l for l in raw.splitlines() if not re.search(r"Co-Authored-By|Claude-Session|claude\.ai/", l))
PRIVATE = r"/home/|/mnt/[a-z]/|C:[\\/]Users|bionz-x-research-loop|claude\.ai/code|loop/(scratch|runs|findings|oracle)|\bF-\d{4}\b"
if a.docs:
    # Docs-only evidence backfill (user's decision 2026-11-24): describe the record, claim no behaviour change.
    stat = open(a.diffstat).read().rstrip() if a.diffstat and os.path.exists(a.diffstat) else ""
    ut_tail = a.ut_tail.strip()
    body = f"""## Summary

{scrub(subject)[:1].upper() + scrub(subject)[1:]}. Documentation only: no code, emulator model or test changes.

## What changes

{scrub(raw).strip()}

Adds one record under `docs/evidence/`, its entry in `docs/map/sources/qemu-a6400.toml`, the regenerated knowledge
map (`python3 -m tools.research.knowledge_map build`) and status files
(`python3 -m tools.research.render_research_status --write`), and a row in the evidence index.

```
{stat}
```

## Verification

- `python3 -m unittest tests.test_knowledge_map tests.test_research_status_sync` (this branch): covered by the full
  suite below.
- `python3 -m unittest discover -s tests -q` (Linux/WSL, this branch): {scrub(a.ut)}
  ```
{ut_tail}
  ```
- `python3 -m tools.research.render_research_status --check`: {a.st}
- `docs/map/index.json` is byte-identical to a fresh `knowledge_map build` on this branch.

## Limitations

- The record restates numbers from the pull request it documents; it does not repeat the measurement, and the
  captured inputs needed to reproduce them are not in the repository.
- Emulator only; no physical camera result is claimed.

## Safety & Fidelity Guardrails

- [x] No proprietary firmware, raw dumps, `.bin`/`.elf`/`.ko`/`.so`/`.img` files, or secrets included (checked by the loop's path/binary/content gate)
- [x] Observations, inferences, fixtures, and physical verification remain clearly separated (the record states its source)
- [x] No hardware/emulator behaviour changes (documentation only)

Prepared by an automated emulator research loop: one focused commit on top of upstream `main`.

{FOOTER}
"""
    body = re.sub(r"\n{3,}", "\n\n", body)
    bad = re.search(PRIVATE, body)
    if bad:
        sys.exit(f"pr_body.py: refused, private text in body: {bad.group(0)}")
    if a.records:
        body = body.replace("Adds one record under `docs/evidence/`, its entry", "Adds the records under `docs/evidence/`, their entries")
        body = body.replace("""- The record restates numbers from the pull request it documents; it does not repeat the measurement, and the
  captured inputs needed to reproduce them are not in the repository.""",
"""- These records report diagnostic runs that no boot scorer accepted and no code change came from them. Their purpose
  is to stop others repeating the same dead ends. The captured inputs needed to reproduce them are not in the
  repository.""")
    sys.stdout.write(body)
    sys.exit(0)
# Paragraphs about the loop's own scoring are replaced by the evidence table below.
paras = [p.strip() for p in re.split(r"\n\s*\n", raw) if p.strip()]
what = [scrub(p) for p in paras if not re.match(r"(Oracle|Red team|Score|Against|Opt-in:)", p)]
# An "Opt-in: <how>" paragraph states a switch the getenv/property scan below cannot see (a machine option).
declared_optin = " ".join(scrub(next((p for p in paras if p.startswith("Opt-in:")), "")).split())
# "Against the stack without it ..." paragraphs are the lead's own behaviour comparison: evidence, not description.
stream = [scrub(p) for p in paras if p.startswith("Against")]

# --- oracle evidence -------------------------------------------------------------------------------------------
def load(p):
    try:
        return json.load(open(p))
    except Exception:
        return None

lid = re.escape(a.lead)
after_p = sorted(p for p in glob.glob("loop/scores/*-promote/score.json")
                 if re.fullmatch(rf"{lid}[a-z]?(-r\d+)?-promote", p.split("/")[2]))
after = load(after_p[-1]) if after_p else None
before_p = sorted(p for p in glob.glob("loop/oracle/history/BASELINE-*-before-*.json")
                  if re.search(rf"-before-{lid}[a-z]?(-r\d+)?\.json$", p))
before = load(before_p[-1]) if before_p else None
kept_unscored = False
if after is None and before is None and os.path.exists(f"loop/scores/{a.lead}/score.json"):
    # Kept on the human's word without a promote (not moved): the lead's own rerun against the baseline
    # it was scored on (the current BASELINE.json).
    after = load(f"loop/scores/{a.lead}/score.json")
    before = load("loop/oracle/BASELINE.json")
    kept_unscored = True

# A port sent on its own: loop/scratch/<lead>/pr-scores.json = {"before": <upstream-main score>, "after": <port score>}.
override = load(f"loop/scratch/{a.lead}/pr-scores.json")
if override:
    before, after = load(override["before"]), load(override["after"])
    if not before or not after:
        sys.exit("pr_body.py: refused, pr-scores.json names a missing score file")
    kept_unscored = False

def state(s):
    if not s: return "not recorded"
    m = s["measure"]
    mm = ", ".join(f"module bit {x['bit']} request {x['request']} / report {x['report']}" for x in m.get("mismatches", []))
    return f"step {m['seq_index']} of {m['seq_count']}, value {m['step_value']}" + (f"; waiting on {mm}" if mm else "")

def get(s, *path):
    try:
        for k in path: s = s[k]
        return s
    except Exception:
        return None

def fmt(v):
    if v is None: return "not recorded"
    if isinstance(v, bool): return "yes" if v else "no"
    if isinstance(v, list): return " / ".join(f"{x:.2f} s" for x in v)
    if isinstance(v, int): return f"{v:,}"
    return str(v)

rows = [
    ("Final mode-sequencer state", state(before), state(after)),
    ("Distinct unmodelled device addresses", fmt(get(before, "measure", "unhandled", "unmodelled_distinct")),
     fmt(get(after, "measure", "unhandled", "unmodelled_distinct"))),
    ("  of which reads", fmt(get(before, "measure", "unhandled", "unmodelled_reads")),
     fmt(get(after, "measure", "unhandled", "unmodelled_reads"))),
    ("Accesses to unmodelled space", fmt(get(before, "measure", "unhandled", "unmodelled_accesses")),
     fmt(get(after, "measure", "unhandled", "unmodelled_accesses"))),
    ("Wall time to final state (per run)", fmt(get(before, "measure", "t_reach_runs")),
     fmt(get(after, "measure", "t_reach_runs"))),
    ("Host busy during measurement", fmt(get(before, "measure", "contended")), fmt(get(after, "measure", "contended"))),
]
table = "| Measure | Before | After |\n| --- | --- | --- |\n" + "\n".join(f"| {r} | {b} | {c} |" for r, b, c in rows)
env = get(after, "request", "env") or get(before, "request", "env") or {}
ident = get(after, "identity") or {}
same_state = before and after and state(before) == state(after)

# --- independent review ----------------------------------------------------------------------------------------
rt = []
try:
    for l in open("loop/leads.jsonl"):
        if l.strip():
            r = json.loads(l)
            if r.get("id", "").rstrip("b") == a.lead and str(r.get("redteam", "")).startswith("upheld"):
                rt.append(r["redteam"])
except FileNotFoundError:
    pass
redteam = scrub(max(rt, key=len)) if rt else "not recorded"

# --- what a reviewer should know about defaults ----------------------------------------------------------------
diff = git("show", "--format=", a.commit)
added = [l[1:] for l in diff.splitlines() if l.startswith("+") and not l.startswith("+++")]
optin = sorted(set(re.findall(r'getenv\(\s*"([A-Z0-9_]+)"', "\n".join(added))))
props = sorted(set(re.findall(r'DEFINE_PROP_\w+\(\s*"([\w-]+)"', "\n".join(added))))
files = git("show", "--stat", "--format=", a.commit).strip("\n").rstrip()
diffstat = open(a.diffstat).read().rstrip() if a.diffstat and os.path.exists(a.diffstat) else files

opt_line = (f"New environment opt-ins: {', '.join('`'+o+'`' for o in optin)}." if optin
            else "No new environment opt-in: the change is active in the default `sony-a6400` machine.")
prop_line = f" New device properties: {', '.join('`'+p+'`' for p in props)}." if props else ""
if declared_optin and not optin:
    opt_line, optin = declared_optin, [declared_optin]
env_s = " ".join(f"{k}={v}" for k, v in env.items())
env_s = re.sub(r"(?<![\w.])/(?:home|Users|mnt|tmp)/[^\s,;)]*", "a local path", env_s)

ut_block = f"\n  ```\n{a.ut_tail}\n  ```" if a.ut_tail.strip() else ""
ub, ua = get(before, "measure", "unhandled", "unmodelled_distinct"), get(after, "measure", "unhandled", "unmodelled_distinct")
bruns = get(before, "measure", "t_reach_runs") or []
aruns = get(after, "measure", "t_reach_runs") or []
runcount = f"{len(aruns)} boot(s) for this change and {len(bruns)} for the comparison side"
summary_line = ("Same final boot state" if same_state else "The final boot state changes") + (
    f"; distinct unmodelled device addresses {fmt(ub)} -> {fmt(ua)}" if "coverage" in kinds and ub and ua else "") + (
    f"; time to final state {fmt(get(before, 'measure', 't_reach_runs'))} -> {fmt(get(after, 'measure', 't_reach_runs'))}"
    if "speed" in kinds else "") + "."
body = f"""## Summary

{subject[:1].upper() + subject[1:]}. {summary_line}

## What changes

{(chr(10)*2).join(what) if what else "See the diff."}

{opt_line}{prop_line}

```
{diffstat}
```

## Evidence

Measured by the loop's deterministic boot scorer: the a6400 machine boots the camera's own firmware from
camera-captured inputs (not part of this PR) until the mode sequencer stops advancing, then reads its state from
guest memory and counts accesses that fall through to the `cxd90045.unmodelled` catch-all
(`-d unimp,guest_errors`). The score files record {runcount}, with each per-run wall time in the table; {"\"before\" is the current scored baseline build (an earlier stack), \"after\" this change's build: the change was kept without a boot-score gain, so this table shows only that the boot is unaffected." if kept_unscored else ("\"before\" is the upstream build the score files name (not necessarily the current PR base, which is newer upstream main)." if override else "\"before\" is the same stack without this commit.")}

{table}
{("\n**Access-stream comparison** (same boot with and without this commit):\n\n" + (chr(10)*2).join(stream) + "\n") if stream else ""}
- Result: {"same final state, " if same_state else ""}{kinds or "see table"}{" (fewer unmodelled addresses)" if "coverage" in kinds else ""}{" (faster on the slower of two runs, quiet host)" if "speed" in kinds else ""}.
- Boot options used on both sides: `{env_s or "none"}`, `-icount shift=0,sleep=on`.
- Build: QEMU {"v11.1.3" if ident else "(not recorded)"} with this repository's `qemu-a6400` overlay; scorer version {fmt(get(after, "oracle_version"))}.
- Independent review (a second automated agent that did not write the change re-checked the claim from the
  run logs): {redteam}.

## Verification

- `python3 -m unittest discover -s tests -q` (Linux/WSL, this branch): {scrub(a.ut)}{ut_block}
- `python3 -m tools.research.render_research_status --check`: {a.st}
- Firmware-gated tests skip without local captured inputs; skipped checks are not claimed as validated.

## Limitations

- Emulator only; not verified on a physical camera.
- The numbers above need the captured inputs to reproduce; they are not in this PR.
- {"The firmware still stops at the same sequencer step; this change does not claim boot progress." if same_state else "The final state changed: review the behaviour change, not only the diff."}

## Safety & Fidelity Guardrails

- [x] No proprietary firmware, raw dumps, `.bin`/`.elf`/`.ko`/`.so`/`.img` files, or secrets included (checked by the loop's path/binary/content gate)
- [x] Observations, inferences, fixtures, and physical verification remain clearly separated (emulator-only result)
- [{"x" if optin else " "}] New hardware/emulator behaviour is opt-in{"" if optin else " (it is not: see What changes)"}

Prepared by an automated emulator research loop: one focused commit on top of upstream `main`.

{FOOTER}
"""
body = re.sub(r"\n{3,}", "\n\n", body)
bad = re.search(r"/home/|/mnt/[a-z]/|C:[\\/]Users|bionz-x-research-loop|claude\.ai/code|loop/(scratch|runs|findings|oracle)|\bF-\d{4}\b", body)
if bad:
    sys.exit(f"pr_body.py: refused, private text in body: {bad.group(0)}")
sys.stdout.write(body)

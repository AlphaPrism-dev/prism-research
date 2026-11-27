#!/usr/bin/env python3
"""Loop retrospective metrics (skill loop-orchestrate step 7b).

Folds loop/leads.jsonl (event-log rows, several per id) into one state per lead, computes a fixed metric set over
the leads closed since the previous retrospective, writes loop/retro/metrics.json (history kept in
loop/retro/metrics-history.jsonl) and prints the delta against the previous run.

Usage: python3 loop/tools/retro_metrics.py [--since-ids L0170,L0171,...] [--dry-run]
  --since-ids  explicit window (used for a backfill retrospective); default = closed leads not in the last window.
  --all        every lead that was ever closed (all-time retrospective).
"""
import argparse, glob, json, os, re, statistics, sys, time
from datetime import datetime

R = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
LOOP = os.path.join(R, "loop")
RETRO = os.path.join(LOOP, "retro")
CLOSED = {"closed", "done", "accepted", "kept", "scored", "refuted"}
WASTED_WORDS = re.compile(r"\b(failed|invalid|aborted|wrong[- ]cwd|database is locked|timed? ?out|crash(ed)?)\b", re.I)


def load_leads():
    state = {}
    for line in open(os.path.join(LOOP, "leads.jsonl")):
        line = line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
        except ValueError:
            continue
        lid = row.get("id")
        if not lid:
            continue
        s = state.setdefault(lid, {"rows": 0, "wasted": 0})
        s["rows"] += 1
        if WASTED_WORDS.search(" ".join(str(row.get(k, "")) for k in ("status", "note", "result"))):
            s["wasted"] += 1
        if row.get("status") in CLOSED:
            s["ever_closed"] = True
        if row.get("moved") is True or row.get("status") == "accepted":
            s["ever_moved"] = True
        rt = str(row.get("redteam", "")).lower()
        if rt and rt not in ("pending", "redteam-pending"):
            s["redteam_last"] = rt
        s.update({k: v for k, v in row.items() if v is not None})
    return state


def mtime(path):
    try:
        return os.path.getmtime(path)
    except OSError:
        return None


def wall_hours(lid, s):
    """Exact from t_dispatch/t_close (ISO), else approx from task.md -> finding/LEAD-RESULT mtimes."""
    if s.get("t_dispatch") and s.get("t_close"):
        try:
            a = datetime.fromisoformat(s["t_dispatch"]); b = datetime.fromisoformat(s["t_close"])
            return (b - a).total_seconds() / 3600, "exact"
        except ValueError:
            pass
    start = mtime(os.path.join(LOOP, "scratch", lid, "task.md"))
    ends = [mtime(os.path.join(LOOP, "findings", f)) for f in [str(s.get("finding", "")) + ".md"] if f != ".md"]
    ends += [mtime(p) for p in glob.glob(os.path.join(LOOP, "scratch", lid, "*report*"))]
    ends = [e for e in ends if e]
    if start and ends and max(ends) > start:
        return (max(ends) - start) / 3600, "approx"
    return None, "unknown"


CORRECTION = re.compile(r"\b(wrong|correct(ion|ed)?|not what|misread|mistake|undo|revert|stop doing|don't|do not|no,)\b", re.I)


def human_corrections(since_date):
    """(decisions, corrections): NOTICES headings attributed to the human on/after since_date; corrections are
    the ones whose heading uses correction words (a heuristic: the retrospective checks them)."""
    n, items = 0, []
    path = os.path.join(LOOP, "NOTICES.md")
    for line in open(path, encoding="utf-8", errors="replace"):
        m = re.match(r"## (\d{4}-\d{2}-\d{2})\b(.*)", line)
        if m and m.group(1) >= since_date and re.search(r"human( said)?:", m.group(2)):
            n += 1
            if CORRECTION.search(m.group(2)):
                items.append(line[3:].strip()[:100])
    return n, items


def pending_on_human():
    path = os.path.join(RETRO, "pending.json")
    if not os.path.exists(path):
        return []
    today = datetime.now().date()
    out = []
    for item in json.load(open(path)):
        if item.get("answered"):
            continue
        age = (today - datetime.fromisoformat(item["since"]).date()).days
        out.append({"key": item["key"], "since": item["since"], "age_days": age})
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--since-ids")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--all", action="store_true")
    a = ap.parse_args()
    os.makedirs(RETRO, exist_ok=True)
    prev_path = os.path.join(RETRO, "metrics.json")
    prev = json.load(open(prev_path)) if os.path.exists(prev_path) else None
    seen = set()
    hist = os.path.join(RETRO, "metrics-history.jsonl")
    if os.path.exists(hist):
        for line in open(hist):
            seen.update(json.loads(line).get("window_ids", []))

    leads = load_leads()
    if a.all:
        window = [lid for lid, s in leads.items() if s.get("ever_closed")]
    elif a.since_ids:
        window = [i.strip() for i in a.since_ids.split(",") if i.strip() in leads]
    else:
        window = [lid for lid, s in leads.items() if s.get("ever_closed") and lid not in seen]

    hours, exact = [], 0
    moved = rt_corr = rt_total = wasted = 0
    for lid in window:
        s = leads[lid]
        h, kind = wall_hours(lid, s)
        if h is not None:
            hours.append(h); exact += kind == "exact"
        moved += bool(s.get("ever_moved"))
        rt = s.get("redteam_last", "")
        if rt:
            rt_total += 1
            rt_corr += ("correction" in rt) or ("refuted" in rt)
        wasted += s.get("wasted", 0)
    dates = sorted(str(leads[l].get("ts", "")) for l in window if leads[l].get("ts"))
    since = dates[0] if dates else datetime.now().strftime("%Y-%m-%d")
    hd, hc_items = human_corrections(since)
    m = {
        "at": datetime.now().isoformat(timespec="seconds"),
        "window_ids": window,
        "closed_leads": len(window),
        "moved_leads": moved,
        "moved_per_hour": round(moved / sum(hours), 3) if hours and sum(hours) > 0 else None,
        "median_wall_h": round(statistics.median(hours), 2) if hours else None,
        "wall_time_basis": f"{exact} exact / {len(hours)} measured / {len(window)} leads",
        "redteam_correction_rate": round(rt_corr / rt_total, 2) if rt_total else None,
        "human_decisions": hd,
        "human_corrections": len(hc_items),
        "human_correction_items": hc_items,
        "wasted_runs": wasted,
        "pending_on_human": pending_on_human(),
    }
    print(json.dumps({k: v for k, v in m.items() if k != "window_ids"}, indent=1))
    if prev:
        print("delta vs", prev["at"])
        for k in ("closed_leads", "moved_leads", "moved_per_hour", "median_wall_h", "redteam_correction_rate",
                  "human_decisions", "human_corrections", "wasted_runs"):
            print(f"  {k}: {prev.get(k)} -> {m[k]}")
        print(f"  pending_on_human: {len(prev.get('pending_on_human', []))} -> {len(m['pending_on_human'])}")
    if not a.dry_run:
        json.dump(m, open(prev_path, "w"), indent=1)
        with open(hist, "a") as f:
            f.write(json.dumps(m) + "\n")


if __name__ == "__main__":
    sys.exit(main())

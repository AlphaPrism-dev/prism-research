#!/usr/bin/env python3
"""Merge ``dmm.ko`` domain shards into a fail-closed progress dashboard."""
from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path

try:
    from tools.research import dmmko_domains as domains
    from tools.research.dmmko_shards import METRIC_FIELDS
except ImportError:  # pragma: no cover
    import dmmko_domains as domains  # type: ignore
    from dmmko_shards import METRIC_FIELDS  # type: ignore

MATURITY = {"UNMAPPED": 0.0, "LOCATED": 0.25, "DECOMPILED": 0.6, "SPEC_READY": 1.0}
WEIGHTS = (
    ("contracts", 0.25),
    ("functions", 0.35),
    ("objects", 0.10),
    ("imports", 0.15),
    ("strings", 0.15),
)
LABELS = {
    "contracts": "Research contracts",
    "functions": "Named .symtab functions",
    "objects": "Globals & __ksymtab exports",
    "imports": "Kernel / OSAL UND imports",
    "strings": ".rodata diagnostic strings",
}


class DashboardError(RuntimeError):
    """The shard set does not match ``denominators.json``."""


def load_denominators(out_dir: Path) -> dict:
    p = out_dir / "denominators.json"
    if not p.exists():
        raise DashboardError(f"missing {p}")
    return json.loads(p.read_text(encoding="utf-8"))


def load_shards(out_dir: Path) -> list[dict]:
    shard_dir = out_dir / "shards"
    if not shard_dir.is_dir():
        raise DashboardError(f"missing shard directory at {shard_dir}")
    loaded = []
    for d in domains.DOMAINS:
        p = shard_dir / d.filename
        if not p.exists():
            raise DashboardError(f"missing shard {p}")
        data = json.loads(p.read_text(encoding="utf-8"))
        if data.get("domain") != d.id:
            raise DashboardError(f"{p}: domain mismatch ({data.get('domain')} != {d.id})")
        loaded.append(data)
    return loaded


def compute_summary(out_dir: Path) -> dict:
    denom = load_denominators(out_dir)
    shards = load_shards(out_dir)
    seen = {m: set() for m, _, _ in METRIC_FIELDS}
    scores = Counter({m: 0.0 for m, _, _ in METRIC_FIELDS})
    states = {m: Counter() for m, _, _ in METRIC_FIELDS}
    domain_rows = []

    for s in shards:
        dom = s["domain"]
        if s.get("image_sha256") != denom["image_sha256"]:
            raise DashboardError(f"{dom}: image_sha256 differs from denominators.json")
        exp = denom["domains"].get(dom)
        if exp is None:
            raise DashboardError(f"unexpected domain {dom}")
        dom_items = 0
        dom_score = 0.0
        row = {"id": dom, "phase": s["phase"], "milestone": s["milestone"], "title": s["title"]}
        for metric, field, key in METRIC_FIELDS:
            items = s.get(field, [])
            if len(items) != int(exp[metric]):
                raise DashboardError(f"{dom}: {metric} count mismatch ({len(items)} != {exp[metric]})")
            for it in items:
                k = it.get(key)
                if k is None or k in seen[metric]:
                    raise DashboardError(f"duplicate or missing {metric} key: {k!r}")
                seen[metric].add(k)
                st = it.get("state")
                if st not in MATURITY:
                    raise DashboardError(f"invalid state {st!r} on {metric} {k!r}")
                if st != "UNMAPPED" and not it.get("evidence"):
                    raise DashboardError(f"{metric} {k!r} is {st} without evidence")
                scores[metric] += MATURITY[st]
                dom_score += MATURITY[st]
                states[metric][st] += 1
            dom_items += len(items)
            row[metric] = len(items)
        row["maturity_pct"] = (100.0 * dom_score / dom_items) if dom_items else 0.0
        domain_rows.append(row)

    metrics = {}
    overall = 0.0
    for metric, w in WEIGHTS:
        n = int(denom[f"{metric}_count"])
        if len(seen[metric]) != n:
            raise DashboardError(f"{metric} count mismatch ({len(seen[metric])} != {n})")
        pct = (100.0 * scores[metric] / n) if n else 0.0
        overall += w * pct
        metrics[metric] = {"weight": w, "denominator": n, "maturity_pct": pct, "states": dict(states[metric])}

    return {
        "image_sha256": denom["image_sha256"],
        "image_bytes": denom["image_bytes"],
        "overall_pct": overall,
        "metrics": metrics,
        "domains": domain_rows,
    }


def write(out_dir: Path) -> dict:
    summary = compute_summary(out_dir)
    (out_dir / "dmmko_progress.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    lines = [
        "# `dmm.ko` Kernel Module Research Progress",
        "",
        f"Image: `kmod/dmm.ko` (`{summary['image_bytes']:,}` B, `sha256:{summary['image_sha256'][:12]}...`)",
        f"Overall weighted maturity: **{summary['overall_pct']:.2f}%**",
        "",
        "## Weighted metrics",
        "",
        "| Metric | Weight | Denominator | Maturity |",
        "| --- | ---: | ---: | ---: |",
    ]
    for k, w in WEIGHTS:
        m = summary["metrics"][k]
        lines.append(f"| {LABELS[k]} | {int(w * 100)}% | {m['denominator']:,} | {m['maturity_pct']:.2f}% |")
    lines.extend([
        "",
        "## Domain shards",
        "",
        "| Domain | Title | Contracts | Functions | Objects | Imports | Strings | Maturity |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ])
    for d in summary["domains"]:
        lines.append(
            f"| `{d['id']}` | {d['title']} | {d['contracts']} | {d['functions']} | "
            f"{d['objects']} | {d['imports']} | {d['strings']} | {d['maturity_pct']:.2f}% |"
        )
    (out_dir / "dmmko_progress.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return summary


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Validate or write the dmm.ko progress dashboard.")
    ap.add_argument("--out", default="docs/dmmko-map")
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args(argv)
    out = Path(args.out)
    if args.check:
        summary = compute_summary(out)
        print(f"OK: overall={summary['overall_pct']:.2f}%")
        return 0
    summary = write(out)
    print(f"wrote {out / 'dmmko_progress.json'} (overall={summary['overall_pct']:.2f}%)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Emit ``dmm.ko`` domain shards and ``denominators.json`` from the Phase 0 index."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sqlite3

try:
    from tools.research import dmmko_domains as domains
except ImportError:  # pragma: no cover
    import dmmko_domains as domains  # type: ignore

SCHEMA = "dmmko-shard-v1"
DENOM_SCHEMA = "dmmko-denominators-v1"

METRIC_FIELDS: tuple[tuple[str, str, str], ...] = (
    ("contracts", "contracts", "id"),
    ("functions", "functions", "name"),
    ("objects", "objects", "name"),
    ("imports", "imports", "symbol"),
    ("strings", "strings", "id"),
)


def _carry(existing: dict | None, field: str, key: str) -> dict[str, dict]:
    if not existing:
        return {}
    return {it[key]: it for it in existing.get(field, []) if key in it}


def build_shards(db: Path, out_dir: Path) -> dict[str, int]:
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        meta = dict(conn.execute("SELECT key, value FROM meta").fetchall())
        contracts = conn.execute("SELECT id, domain, description FROM contracts ORDER BY id").fetchall()
        funcs = conn.execute(
            "SELECT name, section, offset, size, is_global, domain FROM functions ORDER BY section, offset, name"
        ).fetchall()
        objs = conn.execute(
            "SELECT name, kind, section, offset, size, domain FROM objects ORDER BY kind, name"
        ).fetchall()
        imps = conn.execute("SELECT symbol, domain FROM imports ORDER BY symbol").fetchall()
        strs = conn.execute("SELECT id, section, offset, keyword, domain FROM strings ORDER BY id").fetchall()
    finally:
        conn.close()

    sha = meta["image_sha256"]
    shard_dir = out_dir / "shards"
    shard_dir.mkdir(parents=True, exist_ok=True)
    existing: dict[str, dict | None] = {}
    for d in domains.DOMAINS:
        p = shard_dir / d.filename
        prev = json.loads(p.read_text(encoding="utf-8")) if p.exists() else None
        existing[d.id] = prev if prev and prev.get("image_sha256") == sha else None

    by_domain: dict[str, dict] = {
        d.id: {
            "schema": SCHEMA,
            "domain": d.id,
            "phase": d.phase,
            "milestone": d.milestone,
            "title": d.title,
            "description": d.description,
            "image_sha256": sha,
            "contracts": [],
            "functions": [],
            "objects": [],
            "imports": [],
            "strings": [],
        }
        for d in domains.DOMAINS
    }

    def add(dom: str, field: str, key: str, item: dict) -> None:
        prev = _carry(existing[dom], field, key).get(item[key])
        item["state"] = prev.get("state", "UNMAPPED") if prev else "UNMAPPED"
        item["evidence"] = list(prev.get("evidence", [])) if prev else []
        by_domain[dom][field].append(item)

    for cid, dom, desc in contracts:
        add(dom, "contracts", "id", {"id": cid, "description": desc})
    for name, sec, off, sz, is_glob, dom in funcs:
        add(dom, "functions", "name", {
            "name": name, "section": sec, "offset": f"0x{off:05x}", "size": sz, "global": bool(is_glob),
        })
    for name, kind, sec, off, sz, dom in objs:
        add(dom, "objects", "name", {
            "name": name, "kind": kind, "section": sec, "offset": f"0x{off:05x}", "size": sz,
        })
    for sym, dom in imps:
        add(dom, "imports", "symbol", {"symbol": sym})
    for sid, sec, off, kw, dom in strs:
        add(dom, "strings", "id", {"id": sid, "section": sec, "offset": f"0x{off:04x}", "keyword": kw})

    for d in domains.DOMAINS:
        (shard_dir / d.filename).write_text(json.dumps(by_domain[d.id], indent=2) + "\n", encoding="utf-8")

    counts = {
        metric: sum(len(by_domain[d.id][field]) for d in domains.DOMAINS)
        for metric, field, _ in METRIC_FIELDS
    }
    denominators = {
        "schema": DENOM_SCHEMA,
        "image_sha256": sha,
        "image_bytes": int(meta["image_bytes"]),
        **{f"{metric}_count": n for metric, n in counts.items()},
        "domains": {
            d.id: {
                "filename": d.filename,
                **{metric: len(by_domain[d.id][field]) for metric, field, _ in METRIC_FIELDS},
            }
            for d in domains.DOMAINS
        },
    }
    (out_dir / "denominators.json").write_text(json.dumps(denominators, indent=2) + "\n", encoding="utf-8")
    return counts


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Build dmm.ko domain shards from the Phase 0 index.")
    ap.add_argument("--db", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args(argv)
    print(f"wrote shards: {build_shards(Path(args.db), Path(args.out))}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

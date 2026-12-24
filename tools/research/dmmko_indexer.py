#!/usr/bin/env python3
"""Build the ``dmm.ko`` kernel module Phase 0 index, shards and dashboard.

Usage::

    python -m tools.research.dmmko_indexer build \
        firmware/extracted_a6400/firmware.tar_unpacked/0700_part_image/dev/nflasha15_unpacked/kmod/dmm.ko \
        --out artifacts/analysis/dmmko-map --map-out docs/dmmko-map
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sqlite3

try:
    from tools.research import dmmko_dashboard as dashboard
    from tools.research import dmmko_domains as domains
    from tools.research import dmmko_image as img
    from tools.research import dmmko_shards as shards
except ImportError:  # pragma: no cover
    import dmmko_dashboard as dashboard  # type: ignore
    import dmmko_domains as domains  # type: ignore
    import dmmko_image as img  # type: ignore
    import dmmko_shards as shards  # type: ignore

SCHEMA = """
CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE contracts (id TEXT PRIMARY KEY, domain TEXT NOT NULL, description TEXT NOT NULL);
CREATE TABLE functions (name TEXT PRIMARY KEY, section TEXT NOT NULL, offset INTEGER NOT NULL,
                        size INTEGER NOT NULL, is_global INTEGER NOT NULL, domain TEXT NOT NULL);
CREATE TABLE objects (name TEXT PRIMARY KEY, kind TEXT NOT NULL, section TEXT NOT NULL,
                      offset INTEGER NOT NULL, size INTEGER NOT NULL, domain TEXT NOT NULL);
CREATE TABLE imports (symbol TEXT PRIMARY KEY, domain TEXT NOT NULL);
CREATE TABLE strings (id TEXT PRIMARY KEY, section TEXT NOT NULL, offset INTEGER NOT NULL,
                      text TEXT NOT NULL, keyword TEXT NOT NULL, domain TEXT NOT NULL);
"""


def build_index(ko_path: Path, out_dir: Path) -> Path:
    sha, size, funcs, objs, imps, strs = img.inspect_ko(ko_path)

    out_dir.mkdir(parents=True, exist_ok=True)
    db_path = out_dir / "dmmko_map.sqlite"
    if db_path.exists():
        db_path.unlink()
    conn = sqlite3.connect(db_path)
    try:
        conn.executescript(SCHEMA)
        conn.executemany("INSERT INTO meta VALUES (?, ?)", [
            ("image_sha256", sha),
            ("image_bytes", str(size)),
        ])
        conn.executemany("INSERT INTO contracts VALUES (?, ?, ?)", domains.CONTRACTS)
        conn.executemany("INSERT INTO functions VALUES (?, ?, ?, ?, ?, ?)", [
            (f.name, f.section, f.offset, f.size, int(f.is_global), domains.classify_function(f.name))
            for f in funcs
        ])
        conn.executemany("INSERT INTO objects VALUES (?, ?, ?, ?, ?, ?)", [
            (o.name, o.kind, o.section, o.offset, o.size, domains.classify_object(o.name))
            for o in objs
        ])
        conn.executemany("INSERT INTO imports VALUES (?, ?)", [
            (sym, domains.classify_import(sym)) for sym in imps
        ])
        str_rows = []
        for s in strs:
            dom, kw = domains.classify_string(s.text)
            str_rows.append((s.id, s.section, s.offset, s.text, kw, dom))
        conn.executemany("INSERT INTO strings VALUES (?, ?, ?, ?, ?, ?)", str_rows)
        conn.commit()
    finally:
        conn.close()

    report = {
        "image_sha256": sha,
        "image_bytes": size,
        "counts": {
            "contracts": len(domains.CONTRACTS),
            "functions": len(funcs),
            "objects": len(objs),
            "imports": len(imps),
            "strings": len(strs),
        },
    }
    (out_dir / "dmmko_index_report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return db_path


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Build dmm.ko Phase 0 index.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build")
    b.add_argument("image", help="Path to kmod/dmm.ko")
    b.add_argument("--out", default="artifacts/analysis/dmmko-map")
    b.add_argument("--map-out", default="docs/dmmko-map")
    args = ap.parse_args(argv)

    db_path = build_index(Path(args.image), Path(args.out))
    map_out = Path(args.map_out)
    counts = shards.build_shards(db_path, map_out)
    summary = dashboard.write(map_out)
    print(f"built {db_path} -> {map_out} ({counts}, overall={summary['overall_pct']:.2f}%)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

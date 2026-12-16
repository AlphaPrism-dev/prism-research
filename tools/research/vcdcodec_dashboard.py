#!/usr/bin/env python3
"""Merge the ``vcd_firmware.bin`` shards into the Phase-0 progress view.

The dashboard is the only place where a percentage exists. It reads the shard
files and the denominators (from a SQLite index when one is present, otherwise
from ``denominators.json``), checks that they agree exactly, and computes five
weighted metrics:

================  ======  ======================================================
Metric            Weight  Denominator
================  ======  ======================================================
anchors           15 %    E0815/address-pinned anchors in the image
containers        20 %    every magic-bearing ZIMA SABIN container
questions         15 %    the Phase-0 research questions
functions         30 %    every candidate MIPS32 function
strings           20 %    every NUL-terminated printable string
================  ======  ======================================================

Maturity of one item: ``UNMAPPED`` 0, ``LOCATED`` 0.25, ``DECOMPILED`` 0.6,
``SPEC_READY`` 1.0. An item may be ``LOCATED`` only when a record pins its exact
address; a container or a question therefore stays ``UNMAPPED`` in Phase 0.

Validation is fail-closed. A shard that adds, drops, duplicates or renames an
item, whose item counts disagree with its ``scope``, whose function/string
counts do not conserve state, or that cites no evidence makes the command exit
non-zero with every problem listed instead of printing a percentage over a
wrong base.

Usage::

    python -m tools.research.vcdcodec_dashboard --check --out docs/vcdcodec-map
    python -m tools.research.vcdcodec_dashboard --out docs/vcdcodec-map
"""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import sys

try:  # imported as tools.research.vcdcodec_dashboard
    from tools.research import vcdcodec_indexer as indexer
except ImportError:  # imported with tools/research on sys.path
    import vcdcodec_indexer as indexer  # type: ignore

SCHEMA_VERSION = 1
MATURITY = {"UNMAPPED": 0.0, "LOCATED": 0.25, "DECOMPILED": 0.6, "SPEC_READY": 1.0}
WEIGHTS = (("anchors", 0.15), ("containers", 0.20), ("questions", 0.15),
           ("functions", 0.30), ("strings", 0.20))
ENUM_KINDS = ("anchors", "containers", "questions")
COVERAGE_KINDS = ("functions", "strings")
STATE_FIELDS = ("unmapped", "located", "decompiled", "spec_ready")
ADDRESS_RE = re.compile(r"0x[0-9a-fA-F]{8}")
SHA256_RE = re.compile(r"[0-9a-f]{64}")
EVIDENCE_TAGS = set(indexer.EVIDENCE_TAGS)
CURATION_FILENAME = "curation_e9668.json"
STRING_CURATION_FILENAME = "curation_e9895.json"
STRING_ARTIFACT_CATEGORIES = (
    "unreferenced_duplicate_header_literal",
    "in_text_instruction_coincidence",
)
ARTIFACT_CATEGORIES = (
    "pos_sp_jr_ra_delay_slot",
    "pos_sp_inline_epilogue",
    "pos_sp_other_branch_delay_slot",
    "non_code_data_region",
    "embedded_rtos_table",
)


class DashboardError(RuntimeError):
    """The shard set does not describe the denominators."""


def _connect(db: Path) -> sqlite3.Connection:
    return sqlite3.connect(f"file:{db}?mode=ro", uri=True)


def _denominators_from_db(db: Path) -> dict:
    connection = _connect(db)
    try:
        meta = dict(connection.execute("SELECT key, value FROM meta"))
        anchors = [row[0] for row in connection.execute("SELECT id FROM anchor")]
        containers = [row[0] for row in connection.execute("SELECT filename FROM sabin")]
        questions = [row[0] for row in connection.execute("SELECT id FROM question")]
    finally:
        connection.close()
    return {
        "schema_version": SCHEMA_VERSION,
        "image": {
            "path": meta.get("image_path", ""),
            "sha256": meta.get("image_sha256", ""),
            "size": int(meta.get("image_size", 0)),
            "base": meta.get("image_base", ""),
            "format": meta.get("image_format", ""),
            "version": meta.get("image_version", ""),
        },
        "sabin": {
            "total_files": int(meta.get("sabin_total_files", 0)),
            "magic": int(meta.get("sabin_magic", 0)),
            "header_valid": int(meta.get("sabin_header_valid", 0)),
            "parse_fail": int(meta.get("sabin_parse_fail", 0)),
            "zma": int(meta.get("sabin_zma", 0)),
            "sa_avc": int(meta.get("sabin_sa_avc", 0)),
        },
        "denominators": {
            "anchors": len(anchors),
            "containers": len(containers),
            "questions": len(questions),
            "functions": int(meta.get("function_count", 0)),
            "strings": int(meta.get("string_count", 0)),
        },
        "items": {"anchors": anchors, "containers": containers, "questions": questions},
        "shards": {shard.id: {"title": shard.title, "phase": shard.phase,
                              "milestone": shard.milestone}
                   for shard in indexer.SHARDS},
    }


def load_denominators(map_dir: Path) -> dict:
    map_dir = Path(map_dir)
    db = map_dir / "vcdcodec_map.sqlite"
    if db.is_file():
        return _denominators_from_db(db)
    path = map_dir / "denominators.json"
    if not path.is_file():
        raise DashboardError(f"neither {db} nor {path} exists")
    payload = json.loads(path.read_text(encoding="utf-8"))
    if payload.get("schema_version") != SCHEMA_VERSION:
        raise DashboardError(f"{path}: unsupported denominators schema_version")
    return payload


def load_shards(map_dir: Path) -> dict[str, dict]:
    shard_dir = Path(map_dir) / "shards"
    if not shard_dir.is_dir():
        raise DashboardError(f"no shard directory at {shard_dir}; seed the docs shards first")
    shards: dict[str, dict] = {}
    for path in sorted(shard_dir.glob("*.json")):
        payload = json.loads(path.read_text(encoding="utf-8"))
        if payload.get("schema_version") != SCHEMA_VERSION:
            raise DashboardError(f"{path.name}: unsupported schema_version")
        shard_id = payload.get("shard")
        if shard_id not in indexer.SHARD_BY_ID:
            raise DashboardError(f"{path.name}: unknown shard {shard_id!r}")
        if shard_id in shards:
            raise DashboardError(f"shard {shard_id} has more than one file")
        shards[shard_id] = payload
    missing = set(indexer.SHARD_IDS) - set(shards)
    if missing:
        raise DashboardError(f"missing shards: {', '.join(sorted(missing))}")
    return shards




def load_curation(map_dir: Path) -> dict | None:
    """Load optional fail-closed active-denominator curation manifest if present."""
    path = Path(map_dir) / CURATION_FILENAME
    if not path.is_file():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise DashboardError(f"{path.name}: failed to parse JSON: {exc}") from exc
    if not isinstance(payload, dict):
        raise DashboardError(f"{path.name}: manifest root must be a JSON object")
    return payload


def curation_problems(
    curation: dict,
    base: dict,
    shards: dict[str, dict],
    map_dir: Path | None = None,
) -> list[str]:
    """Fail-closed validation of ``curation_e9668.json`` and its artifact ledger."""
    found: list[str] = []
    if curation.get("schema_version") != SCHEMA_VERSION:
        found.append("curation: unsupported schema_version")
    if not _is_evidence(curation.get("evidence")):
        found.append(f"curation: invalid evidence tag {curation.get('evidence')!r}")
    img_sha = base.get("image", {}).get("sha256")
    if curation.get("image_sha256") != img_sha:
        found.append(
            f"curation: image_sha256 {curation.get('image_sha256')!r} != {img_sha!r}"
        )

    raw_fn_denom = base.get("denominators", {}).get("functions")
    raw_fn = curation.get("raw_functions")
    act_fn = curation.get("active_functions")
    excl_total = curation.get("excluded_functions_total")
    if raw_fn != raw_fn_denom:
        found.append(f"curation: raw_functions {raw_fn!r} != denominator {raw_fn_denom!r}")
    if not isinstance(excl_total, int) or excl_total < 0:
        found.append(f"curation: excluded_functions_total {excl_total!r} invalid")
        excl_total = -1
    if not isinstance(act_fn, int) or act_fn <= 0:
        found.append(f"curation: active_functions {act_fn!r} must be positive")
    elif isinstance(raw_fn, int) and excl_total >= 0 and act_fn != raw_fn - excl_total:
        found.append(
            f"curation: active_functions {act_fn} != raw_functions ({raw_fn}) - excluded ({excl_total})"
        )

    by_cat = curation.get("excluded_functions_by_category")
    if not isinstance(by_cat, dict):
        found.append("curation: missing excluded_functions_by_category object")
    else:
        cat_sum = 0
        for cat, cnt in by_cat.items():
            if cat not in ARTIFACT_CATEGORIES:
                found.append(f"curation: unknown artifact category {cat!r}")
            elif not isinstance(cnt, int) or cnt < 0:
                found.append(f"curation: invalid count for category {cat!r}: {cnt!r}")
            else:
                cat_sum += cnt
        if excl_total >= 0 and cat_sum != excl_total:
            found.append(
                f"curation: category counts sum to {cat_sum}, excluded_functions_total is {excl_total}"
            )

    by_state = curation.get("excluded_functions_by_state")
    if not isinstance(by_state, dict):
        found.append("curation: missing excluded_functions_by_state object")
    else:
        for fld in STATE_FIELDS:
            val = by_state.get(fld)
            if not isinstance(val, int) or val < 0:
                found.append(f"curation: invalid excluded_functions_by_state.{fld}: {val!r}")
        if by_state.get("decompiled", 0) != 0 or by_state.get("spec_ready", 0) != 0:
            found.append(
                "curation: fail-closed violation — promoted DECOMPILED/SPEC_READY functions cannot be excluded"
            )
        st_sum = sum(by_state.get(fld, 0) for fld in STATE_FIELDS if isinstance(by_state.get(fld), int))
        if excl_total >= 0 and st_sum != excl_total:
            found.append(
                f"curation: state exclusions sum to {st_sum}, excluded_functions_total is {excl_total}"
            )
        raw_fn_agg: Counter = Counter()
        for shard_id in indexer.SHARD_IDS:
            if shard_id in shards:
                raw_fn_agg.update(_counter_for(shards[shard_id], "functions"))
        if isinstance(by_state.get("unmapped"), int) and by_state["unmapped"] > raw_fn_agg["UNMAPPED"]:
            found.append(
                f"curation: excluded unmapped ({by_state['unmapped']}) exceeds raw UNMAPPED ({raw_fn_agg['UNMAPPED']})"
            )
        if isinstance(by_state.get("located"), int) and by_state["located"] > raw_fn_agg["LOCATED"]:
            found.append(
                f"curation: excluded located ({by_state['located']}) exceeds raw LOCATED ({raw_fn_agg['LOCATED']})"
            )

    ledger = curation.get("excluded_ledger")
    if ledger is not None:
        if not isinstance(ledger, dict):
            found.append("curation: excluded_ledger must be an object")
        elif map_dir is not None:
            rel_file = ledger.get("file")
            if not isinstance(rel_file, str) or not rel_file:
                found.append("curation: excluded_ledger.file missing")
            else:
                lpath = Path(map_dir) / rel_file
                if not lpath.is_file():
                    found.append(f"curation: missing excluded ledger {lpath.name}")
                else:
                    blob = lpath.read_bytes().replace(b"\r\n", b"\n")
                    sha = hashlib.sha256(blob).hexdigest()
                    if sha != ledger.get("sha256"):
                        found.append(
                            f"curation: ledger sha256 {sha} != {ledger.get('sha256')}"
                        )
                    if len(blob) != ledger.get("bytes"):
                        found.append(
                            f"curation: ledger bytes {len(blob)} != {ledger.get('bytes')}"
                        )
                    lines = [ln for ln in blob.decode("utf-8").splitlines() if ln.strip()]
                    if len(lines) != ledger.get("rows") or (excl_total >= 0 and len(lines) != excl_total):
                        found.append(
                            f"curation: ledger row count {len(lines)} != {ledger.get('rows')}"
                        )
                    else:
                        seen_vas: set[str] = set()
                        ledger_cats: Counter = Counter()
                        for idx, ln in enumerate(lines):
                            try:
                                row = json.loads(ln)
                            except json.JSONDecodeError:
                                found.append(f"curation: invalid JSON on ledger row {idx}")
                                break
                            if not isinstance(row, list) or len(row) < 2:
                                found.append(f"curation: malformed ledger row {idx}")
                                break
                            va_s, cat = row[0], row[1]
                            if not isinstance(va_s, str) or not ADDRESS_RE.fullmatch(va_s):
                                found.append(f"curation: invalid VA {va_s!r} on ledger row {idx}")
                                break
                            if va_s in seen_vas:
                                found.append(f"curation: duplicate excluded VA {va_s}")
                                break
                            seen_vas.add(va_s)
                            ledger_cats[cat] += 1
                        if isinstance(by_cat, dict) and not found:
                            for cat in ARTIFACT_CATEGORIES:
                                if ledger_cats.get(cat, 0) != by_cat.get(cat, 0):
                                    found.append(
                                        f"curation: ledger category {cat} count {ledger_cats.get(cat, 0)} "
                                        f"!= manifest {by_cat.get(cat, 0)}"
                                    )
    return found


def validate_curation(
    curation: dict,
    base: dict,
    shards: dict[str, dict],
    map_dir: Path | None = None,
) -> None:
    found = curation_problems(curation, base, shards, map_dir)
    if found:
        raise DashboardError("; ".join(found))


def load_string_curation(map_dir: Path) -> dict | None:
    """Load optional fail-closed active-string curation manifest if present."""
    path = Path(map_dir) / STRING_CURATION_FILENAME
    if not path.is_file():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise DashboardError(f"{path.name}: failed to parse JSON: {exc}") from exc
    if not isinstance(payload, dict):
        raise DashboardError(f"{path.name}: manifest root must be a JSON object")
    return payload


def string_curation_problems(
    str_curation: dict,
    base: dict,
    shards: dict[str, dict],
    map_dir: Path | None = None,
) -> list[str]:
    """Fail-closed validation of ``curation_e9895.json`` and its string artifact ledger."""
    found: list[str] = []
    if str_curation.get("schema_version") != SCHEMA_VERSION:
        found.append("string_curation: unsupported schema_version")
    if not _is_evidence(str_curation.get("evidence")):
        found.append(f"string_curation: invalid evidence tag {str_curation.get('evidence')!r}")
    img_sha = base.get("image", {}).get("sha256")
    if str_curation.get("image_sha256") != img_sha:
        found.append(
            f"string_curation: image_sha256 {str_curation.get('image_sha256')!r} != {img_sha!r}"
        )

    raw_str_denom = base.get("denominators", {}).get("strings")
    raw_str = str_curation.get("raw_strings")
    act_str = str_curation.get("active_strings")
    excl_total = str_curation.get("excluded_strings_total")
    if raw_str != raw_str_denom:
        found.append(f"string_curation: raw_strings {raw_str!r} != denominator {raw_str_denom!r}")
    if not isinstance(excl_total, int) or excl_total < 0:
        found.append(f"string_curation: excluded_strings_total {excl_total!r} invalid")
        excl_total = -1
    if not isinstance(act_str, int) or act_str <= 0:
        found.append(f"string_curation: active_strings {act_str!r} must be positive")
    elif isinstance(raw_str, int) and excl_total >= 0 and act_str != raw_str - excl_total:
        found.append(
            f"string_curation: active_strings {act_str} != raw_strings ({raw_str}) - excluded ({excl_total})"
        )

    by_cat = str_curation.get("excluded_strings_by_category")
    if not isinstance(by_cat, dict):
        found.append("string_curation: missing excluded_strings_by_category object")
    else:
        cat_sum = 0
        for cat, cnt in by_cat.items():
            if cat not in STRING_ARTIFACT_CATEGORIES:
                found.append(f"string_curation: unknown string artifact category {cat!r}")
            elif not isinstance(cnt, int) or cnt < 0:
                found.append(f"string_curation: invalid count for category {cat!r}: {cnt!r}")
            else:
                cat_sum += cnt
        if excl_total >= 0 and cat_sum != excl_total:
            found.append(
                f"string_curation: category counts sum to {cat_sum}, excluded_strings_total is {excl_total}"
            )

    by_state = str_curation.get("excluded_strings_by_state")
    if not isinstance(by_state, dict):
        found.append("string_curation: missing excluded_strings_by_state object")
    else:
        for fld in STATE_FIELDS:
            val = by_state.get(fld)
            if not isinstance(val, int) or val < 0:
                found.append(f"string_curation: invalid excluded_strings_by_state.{fld}: {val!r}")
        if by_state.get("decompiled", 0) != 0 or by_state.get("spec_ready", 0) != 0:
            found.append(
                "string_curation: fail-closed violation -- promoted DECOMPILED/SPEC_READY strings cannot be excluded"
            )
        st_sum = sum(by_state.get(fld, 0) for fld in STATE_FIELDS if isinstance(by_state.get(fld), int))
        if excl_total >= 0 and st_sum != excl_total:
            found.append(
                f"string_curation: state exclusions sum to {st_sum}, excluded_strings_total is {excl_total}"
            )
        raw_str_agg: Counter = Counter()
        for shard_id in indexer.SHARD_IDS:
            if shard_id in shards:
                raw_str_agg.update(_counter_for(shards[shard_id], "strings"))
        if isinstance(by_state.get("unmapped"), int) and by_state["unmapped"] > raw_str_agg["UNMAPPED"]:
            found.append(
                f"string_curation: excluded unmapped ({by_state['unmapped']}) exceeds raw UNMAPPED ({raw_str_agg['UNMAPPED']})"
            )
        if isinstance(by_state.get("located"), int) and by_state["located"] > raw_str_agg["LOCATED"]:
            found.append(
                f"string_curation: excluded located ({by_state['located']}) exceeds raw LOCATED ({raw_str_agg['LOCATED']})"
            )

    ledger = str_curation.get("excluded_ledger")
    if ledger is not None:
        if not isinstance(ledger, dict):
            found.append("string_curation: excluded_ledger must be an object")
        elif map_dir is not None:
            rel_file = ledger.get("file")
            if not isinstance(rel_file, str) or not rel_file:
                found.append("string_curation: excluded_ledger.file missing")
            else:
                lpath = Path(map_dir) / rel_file
                if not lpath.is_file():
                    found.append(f"string_curation: missing excluded ledger {lpath.name}")
                else:
                    blob = lpath.read_bytes().replace(b"\r\n", b"\n")
                    sha = hashlib.sha256(blob).hexdigest()
                    if sha != ledger.get("sha256"):
                        found.append(
                            f"string_curation: ledger sha256 {sha} != {ledger.get('sha256')}"
                        )
                    if len(blob) != ledger.get("bytes"):
                        found.append(
                            f"string_curation: ledger bytes {len(blob)} != {ledger.get('bytes')}"
                        )
                    lines = [ln for ln in blob.decode("utf-8").splitlines() if ln.strip()]
                    if len(lines) != ledger.get("rows") or (excl_total >= 0 and len(lines) != excl_total):
                        found.append(
                            f"string_curation: ledger row count {len(lines)} != {ledger.get('rows')}"
                        )
                    else:
                        seen_vas: set[str] = set()
                        ledger_cats: Counter = Counter()
                        for idx, ln in enumerate(lines):
                            try:
                                row = json.loads(ln)
                            except json.JSONDecodeError:
                                found.append(f"string_curation: invalid JSON on ledger row {idx}")
                                break
                            if not isinstance(row, list) or len(row) < 2:
                                found.append(f"string_curation: malformed ledger row {idx}")
                                break
                            va_s, cat = row[0], row[1]
                            if not isinstance(va_s, str) or not ADDRESS_RE.fullmatch(va_s):
                                found.append(f"string_curation: invalid VA {va_s!r} on ledger row {idx}")
                                break
                            if va_s in seen_vas:
                                found.append(f"string_curation: duplicate excluded VA {va_s}")
                                break
                            seen_vas.add(va_s)
                            ledger_cats[cat] += 1
                        if isinstance(by_cat, dict) and not found:
                            for cat in STRING_ARTIFACT_CATEGORIES:
                                if ledger_cats.get(cat, 0) != by_cat.get(cat, 0):
                                    found.append(
                                        f"string_curation: ledger category {cat} count {ledger_cats.get(cat, 0)} "
                                        f"!= manifest {by_cat.get(cat, 0)}"
                                    )
    return found


def validate_string_curation(
    str_curation: dict,
    base: dict,
    shards: dict[str, dict],
    map_dir: Path | None = None,
) -> None:
    found = string_curation_problems(str_curation, base, shards, map_dir)
    if found:
        raise DashboardError("; ".join(found))


def _is_evidence(value: object) -> bool:
    return isinstance(value, str) and (value in EVIDENCE_TAGS or re.fullmatch(r"E(?:[1-9]\d{6}|\d{4})", value)
                                       is not None)


def _check_item(kind: str, item: object, where: str, problems: list[str]) -> None:
    if not isinstance(item, dict):
        problems.append(f"{where}: item is not an object")
        return
    item_id = item.get("id")
    if not isinstance(item_id, str) or not item_id:
        problems.append(f"{where}: missing item id")
        return
    if item.get("kind") != ("question" if kind == "questions" else
                            "container" if kind == "containers" else item.get("kind")):
        if kind != "anchors":
            problems.append(f"{where}: kind {item.get('kind')!r} does not match collection {kind}")
    state = item.get("state")
    if state not in MATURITY:
        problems.append(f"{where}: invalid state {state!r}")
    sources = item.get("source")
    if not isinstance(sources, list) or not sources or not all(_is_evidence(s) for s in sources):
        problems.append(f"{where}: source must be a non-empty list of known evidence tags")
    address = item.get("address")
    if address is not None:
        if not isinstance(address, str) or not ADDRESS_RE.fullmatch(address):
            problems.append(f"{where}: malformed address {address!r}")
    if state != "UNMAPPED" and address is None:
        problems.append(f"{where}: state {state} requires an exact pinned address (got none)")


def _check_coverage(kind: str, block: object, where: str, problems: list[str]) -> None:
    if not isinstance(block, dict):
        problems.append(f"{where}: coverage.{kind} is not an object")
        return
    total = block.get("total")
    if not isinstance(total, int) or total < 0:
        problems.append(f"{where}: coverage.{kind}.total is not a non-negative integer")
        return
    values = [block.get(field) for field in STATE_FIELDS]
    if any(not isinstance(value, int) or value < 0 for value in values):
        problems.append(f"{where}: coverage.{kind} state counts are not non-negative integers")
        return
    if sum(values) != total:
        problems.append(f"{where}: coverage.{kind} states sum to {sum(values)}, total is {total}")


def problems(shards: dict[str, dict], base: dict) -> list[str]:
    """Return every schema/cover/conservation problem instead of raising."""
    found: list[str] = []
    if base.get("schema_version") != SCHEMA_VERSION:
        found.append("denominators: unsupported schema_version")
    image = base.get("image", {})
    if not isinstance(image.get("sha256"), str) or not SHA256_RE.fullmatch(image["sha256"]):
        found.append("denominators: image.sha256 is not a 64-hex digest")
    if any(shard_id not in shards for shard_id in indexer.SHARD_IDS):
        found.append("shards: not every declared shard is present")

    seen: dict[str, dict[str, str]] = {kind: {} for kind in ENUM_KINDS}
    for shard_id in indexer.SHARD_IDS:
        shard = shards.get(shard_id)
        if shard is None:
            continue
        where = shard_id
        if shard.get("shard") != shard_id:
            found.append(f"{where}: shard field {shard.get('shard')!r} disagrees with its id")
        if not isinstance(shard.get("title"), str) or not shard["title"]:
            found.append(f"{where}: missing title")
        items = shard.get("items")
        if not isinstance(items, dict):
            found.append(f"{where}: missing items object")
            items = {}
        scope = shard.get("scope")
        if not isinstance(scope, dict):
            found.append(f"{where}: missing scope object")
            scope = {}
        for kind in ENUM_KINDS:
            collection = items.get(kind)
            if not isinstance(collection, list):
                found.append(f"{where}: items.{kind} is not a list")
                continue
            counted = scope.get(kind) if isinstance(scope.get(kind), int) else None
            if counted is None or counted < 0:
                found.append(f"{where}: scope.{kind} is not a non-negative integer")
            elif counted != len(collection):
                found.append(f"{where}: scope.{kind} is {counted}, list has {len(collection)}")
            for index, item in enumerate(collection):
                item_where = f"{where}/{kind}[{index}]"
                _check_item(kind, item, item_where, found)
                if isinstance(item, dict) and isinstance(item.get("id"), str):
                    item_id = item["id"]
                    if item_id in seen[kind]:
                        found.append(f"{kind} {item_id!r} appears in both "
                                     f"{seen[kind][item_id]} and {where}")
                    else:
                        seen[kind][item_id] = where
        coverage = shard.get("coverage")
        if not isinstance(coverage, dict):
            found.append(f"{where}: missing coverage object")
            coverage = {}
        for kind in COVERAGE_KINDS:
            _check_coverage(kind, coverage.get(kind), where, found)

    declared = base.get("items", {})
    for kind in ENUM_KINDS:
        expected = set(declared.get(kind, []))
        present = set(seen[kind])
        missing = expected - present
        extra = present - expected
        if missing:
            found.append(f"{kind}: {len(missing)} denominator items are in no shard, "
                         f"e.g. {sorted(missing)[:3]}")
        if extra:
            found.append(f"{kind}: {len(extra)} shard items are not in the denominators, "
                         f"e.g. {sorted(extra)[:3]}")
        wanted = base.get("denominators", {}).get(kind)
        if isinstance(wanted, int) and wanted != len(expected):
            found.append(f"{kind}: denominators count {wanted}, id list has {len(expected)}")

    for kind in COVERAGE_KINDS:
        total = 0
        for shard_id in indexer.SHARD_IDS:
            shard = shards.get(shard_id, {})
            block = shard.get("coverage", {}).get(kind, {})
            if isinstance(block.get("total"), int):
                total += block["total"]
        wanted = base.get("denominators", {}).get(kind)
        if not isinstance(wanted, int):
            found.append(f"denominators: {kind} count is not an integer")
        elif total != wanted:
            found.append(f"{kind}: shard totals sum to {total}, denominators say {wanted}")
    return found


def validate(shards: dict[str, dict], base: dict) -> None:
    found = problems(shards, base)
    if found:
        raise DashboardError("; ".join(found))


def _counter_for(shard: dict, kind: str) -> Counter:
    if kind in ENUM_KINDS:
        return Counter(item.get("state") for item in shard.get("items", {}).get(kind, []))
    block = shard.get("coverage", {}).get(kind, {})
    return Counter({"UNMAPPED": block.get("unmapped", 0),
                    "LOCATED": block.get("located", 0),
                    "DECOMPILED": block.get("decompiled", 0),
                    "SPEC_READY": block.get("spec_ready", 0)})


def _score(counter: Counter) -> tuple[float, int]:
    total = sum(counter.values())
    if not total:
        return 0.0, 0
    numerator = sum(MATURITY[state] * count for state, count in counter.items())
    return numerator / total, total


def compute(
    shards: dict[str, dict],
    curation: dict | None = None,
    string_curation: dict | None = None,
) -> dict:
    metrics: dict[str, dict] = {}
    for kind, weight in WEIGHTS:
        aggregate: Counter = Counter()
        for shard_id in indexer.SHARD_IDS:
            aggregate.update(_counter_for(shards[shard_id], kind))
        score, total = _score(aggregate)
        metrics[kind] = {"weight": weight, "score": score, "total": total,
                         "states": dict(aggregate)}
    overall = sum(metrics[kind]["weight"] * metrics[kind]["score"] for kind, _ in WEIGHTS)
    per_shard = []
    for shard_id in indexer.SHARD_IDS:
        shard = shards[shard_id]
        counts: Counter = Counter()
        total = 0
        for kind, _weight in WEIGHTS:
            counter = _counter_for(shard, kind)
            counts.update(counter)
            total += sum(counter.values())
        maturity = _score(counts)[0] if total else 0.0
        per_shard.append({
            "shard": shard_id,
            "title": shard.get("title", ""),
            "phase": shard.get("phase", ""),
            "milestone": shard.get("milestone", ""),
            "owner": shard.get("owner", "unassigned"),
            "status": shard.get("status", "UNMAPPED"),
            "maturity": maturity,
            "items": {kind: dict(_counter_for(shard, kind)) for kind in ENUM_KINDS},
            "coverage": {kind: dict(_counter_for(shard, kind)) for kind in COVERAGE_KINDS},
        })
    out: dict = {"metrics": metrics, "overall": overall, "shards": per_shard}
    if curation is not None:
        by_state = curation["excluded_functions_by_state"]
        str_by_state = (
            string_curation["excluded_strings_by_state"]
            if string_curation is not None
            else None
        )
        curated_metrics: dict[str, dict] = {}
        for kind, weight in WEIGHTS:
            raw_m = metrics[kind]
            cur_states = Counter(raw_m["states"])
            excl = 0
            if kind == "functions":
                excl_u = int(by_state.get("unmapped", 0))
                excl_l = int(by_state.get("located", 0))
                excl = excl_u + excl_l
                cur_states["UNMAPPED"] = cur_states.get("UNMAPPED", 0) - excl_u
                cur_states["LOCATED"] = cur_states.get("LOCATED", 0) - excl_l
                if cur_states["UNMAPPED"] <= 0:
                    cur_states.pop("UNMAPPED", None)
                if cur_states["LOCATED"] <= 0:
                    cur_states.pop("LOCATED", None)
            elif kind == "strings" and str_by_state is not None:
                excl_u = int(str_by_state.get("unmapped", 0))
                excl_l = int(str_by_state.get("located", 0))
                excl = excl_u + excl_l
                cur_states["UNMAPPED"] = cur_states.get("UNMAPPED", 0) - excl_u
                cur_states["LOCATED"] = cur_states.get("LOCATED", 0) - excl_l
                if cur_states["UNMAPPED"] <= 0:
                    cur_states.pop("UNMAPPED", None)
                if cur_states["LOCATED"] <= 0:
                    cur_states.pop("LOCATED", None)
            cur_score, active_total = _score(cur_states)
            curated_metrics[kind] = {
                "weight": weight,
                "raw_total": raw_m["total"],
                "excluded": excl,
                "active_total": active_total,
                "raw_score": raw_m["score"],
                "score": cur_score,
                "states": dict(cur_states),
            }
        curated_overall = sum(
            curated_metrics[kind]["weight"] * curated_metrics[kind]["score"]
            for kind, _ in WEIGHTS
        )
        out["curated_overall"] = curated_overall
        out["curated_metrics"] = curated_metrics
        ev_label = curation.get("evidence", "E3600008")
        cur_info: dict = {
            "evidence": ev_label,
            "manifest": CURATION_FILENAME,
            "raw_functions": curation["raw_functions"],
            "active_functions": curation["active_functions"],
            "excluded_functions_total": curation["excluded_functions_total"],
            "excluded_functions_by_category": dict(curation["excluded_functions_by_category"]),
            "excluded_functions_by_state": dict(by_state),
        }
        if string_curation is not None:
            str_ev = string_curation.get("evidence", "E3600013")
            cur_info["evidence"] = f"{ev_label} + {str_ev}"
            cur_info["string_evidence"] = str_ev
            cur_info["string_manifest"] = STRING_CURATION_FILENAME
            cur_info["raw_strings"] = string_curation["raw_strings"]
            cur_info["active_strings"] = string_curation["active_strings"]
            cur_info["excluded_strings_total"] = string_curation["excluded_strings_total"]
            cur_info["excluded_strings_by_category"] = dict(
                string_curation["excluded_strings_by_category"]
            )
            cur_info["excluded_strings_by_state"] = dict(str_by_state)
        out["curation"] = cur_info
    return out


def render(result: dict, base: dict) -> str:
    image = base.get("image", {})
    sabin = base.get("sabin", {})
    lines = [
        "# vcd_firmware.bin research progress (Phase 0)",
        "",
        f"- image `{Path(image.get('path', '?')).name}`",
        f"- sha256 `{image.get('sha256')}`",
        f"- {image.get('format')} base `{image.get('base')}`, version `{image.get('version')}`",
        f"- SABIN: {sabin.get('magic')} magic of {sabin.get('total_files')} files, "
        f"{sabin.get('zma')} zma-named, {sabin.get('sa_avc')} sa_avc*, "
        f"{sabin.get('header_valid')} header-valid, {sabin.get('parse_fail')} parse failures",
        "",
        (
            f"**Overall maturity: {result['overall'] * 100:.2f} % raw / "
            f"{result['curated_overall'] * 100:.2f} % curated active** "
            f"(raw {result['curation']['raw_functions']:,} functions; active "
            f"{result['curation']['active_functions']:,} true functions excluding "
            f"{result['curation']['excluded_functions_total']:,} [O]-proven Phase-0 "
            f"scanner artifacts per {result['curation']['evidence']})"
            if "curation" in result
            else f"**Overall maturity: {result['overall'] * 100:.2f} %** "
                 f"(infrastructure complete, evidence pending)"
        ),
        "",
        "| Metric | Weight | Maturity | Denominator | States |",
        "| --- | ---: | ---: | ---: | --- |",
    ]
    labels = {
        "anchors": "address-pinned anchors",
        "containers": "ZIMA SABIN containers",
        "questions": "Phase-0 research questions",
        "functions": "candidate MIPS32 functions",
        "strings": "NUL-terminated strings",
    }
    for kind, weight in WEIGHTS:
        metric = result["metrics"][kind]
        states = ", ".join(f"{state}: {count:,}"
                           for state, count in sorted(metric["states"].items()))
        lines.append(f"| {labels[kind]} | {weight:.0%} | {metric['score'] * 100:.2f} % "
                     f"| {metric['total']:,} | {states} |")
    if "curation" in result:
        lines += [
            "",
            f"## Curated Active Denominator ({result['curation']['evidence']})",
            "",
            "| Metric | Weight | Raw Maturity | Curated Maturity | Raw N | Excluded | Active N | Active States |",
            "| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |",
        ]
        for kind, weight in WEIGHTS:
            cm = result["curated_metrics"][kind]
            cstates = ", ".join(
                f"{state}: {count:,}" for state, count in sorted(cm["states"].items())
            )
            lines.append(
                f"| {labels[kind]} | {weight:.0%} | {cm['raw_score'] * 100:.2f} % | "
                f"{cm['score'] * 100:.2f} % | {cm['raw_total']:,} | "
                f"{cm['excluded']:,} | {cm['active_total']:,} | {cstates} |"
            )
    lines += [
        "",
        "Formula: `0.15*A + 0.20*C + 0.15*Q + 0.30*F + 0.20*S`; an item is "
        "`UNMAPPED` 0, `LOCATED` 0.25, `DECOMPILED` 0.6, `SPEC_READY` 1.0. Only an "
        "address a record pins exactly may be `LOCATED`; containers and questions stay "
        "`UNMAPPED` in Phase 0.",
        "",
        "## Shards",
        "",
        "| Shard | Phase | Milestone | Anchors | Containers | Questions | Functions | Strings | Maturity |",
        "| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for shard in result["shards"]:
        items = shard["items"]
        coverage = shard["coverage"]
        lines.append(
            f"| {shard['shard']} {shard['title']} | {shard['phase']} | "
            f"{shard['milestone']} | {sum(items['anchors'].values()):,} | "
            f"{sum(items['containers'].values()):,} | {sum(items['questions'].values()):,} | "
            f"{sum(coverage['functions'].values()):,} | "
            f"{sum(coverage['strings'].values()):,} | {shard['maturity'] * 100:.2f} % |")
    lines += [
        "",
        "A shard's maturity counts its own item states and its function/string coverage; it "
        "is a reading aid, not part of the five weighted metrics.",
        "",
        "## What a zero means",
        "",
        "The skeleton fills every denominator and leaves containers, questions and the "
        "unattributed function/string corpus `UNMAPPED`. Only anchors with an address pinned "
        "by E0815 are `LOCATED`, so the number is small by design: the denominators are "
        "measured, the numerators are not.",
        "",
    ]
    return "\n".join(lines)


def write(map_dir: Path, progress_out: Path) -> dict:
    base = load_denominators(map_dir)
    shards = load_shards(map_dir)
    validate(shards, base)
    curation = load_curation(map_dir)
    str_curation = load_string_curation(map_dir)
    if curation is not None:
        validate_curation(curation, base, shards, map_dir)
    if str_curation is not None:
        validate_string_curation(str_curation, base, shards, map_dir)
    result = compute(shards, curation=curation, string_curation=str_curation)
    progress_out = Path(progress_out)
    progress_out.mkdir(parents=True, exist_ok=True)
    (progress_out / "vcdcodec_progress.md").write_text(
        render(result, base), encoding="utf-8", newline="\n"
    )
    payload = {
        "schema_version": SCHEMA_VERSION,
        "image": base.get("image"),
        "sabin": base.get("sabin"),
        "weights": dict(WEIGHTS),
        "overall": round(result["overall"], 6),
        "metrics": result["metrics"],
        "shards": result["shards"],
    }
    if "curation" in result:
        payload["curated_overall"] = round(result["curated_overall"], 6)
        payload["curated_metrics"] = result["curated_metrics"]
        payload["curation"] = result["curation"]
    (progress_out / "vcdcodec_progress.json").write_text(
        json.dumps(payload, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    if "curation" in result:
        print(
            f"overall maturity {result['overall'] * 100:.2f} % raw / "
            f"{result['curated_overall'] * 100:.2f} % curated active -> "
            f"{progress_out / 'vcdcodec_progress.md'}"
        )
    else:
        print(f"overall maturity {result['overall'] * 100:.2f} % -> "
              f"{progress_out / 'vcdcodec_progress.md'}")
    return payload


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=Path("docs/vcdcodec-map"))
    parser.add_argument("--progress-out", type=Path,
                        default=Path("artifacts/analysis/vcdcodec-map"))
    parser.add_argument("--check", action="store_true",
                        help="validate the shard set (and curation manifest if present) without writing")
    parser.add_argument("--curated", action="store_true",
                        help="print opt-in curated active-denominator report (requires curation_e9668.json)")
    args = parser.parse_args(argv)
    map_dir = Path(args.out)
    try:
        base = load_denominators(map_dir)
        shards = load_shards(map_dir)
        curation = load_curation(map_dir)
        str_curation = load_string_curation(map_dir)
    except DashboardError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    if args.check:
        found = problems(shards, base)
        if curation is not None:
            found.extend(curation_problems(curation, base, shards, map_dir))
        elif args.curated:
            found.append(f"curation: {CURATION_FILENAME} not found in {map_dir}")
        if str_curation is not None:
            found.extend(string_curation_problems(str_curation, base, shards, map_dir))
        if found:
            print(f"{len(found)} shard problem(s):", file=sys.stderr)
            for problem in found:
                print(f"- {problem}", file=sys.stderr)
            return 1
        extra = ""
        if curation is not None:
            if str_curation is not None:
                extra = (
                    f" (curated active: {curation['active_functions']} functions "
                    f"[-{curation['excluded_functions_total']} per {curation['evidence']}], "
                    f"{str_curation['active_strings']} strings "
                    f"[-{str_curation['excluded_strings_total']} per {str_curation['evidence']}])"
                )
            else:
                extra = (
                    f" (curated active: {curation['active_functions']} functions, "
                    f"-{curation['excluded_functions_total']} artifacts per {curation['evidence']})"
                )
        print(f"shards cover {len(base['items']['anchors'])} anchors, "
              f"{len(base['items']['containers'])} SABIN containers, "
              f"{len(base['items']['questions'])} questions, "
              f"{base['denominators']['functions']} functions and "
              f"{base['denominators']['strings']} strings{extra}")
        return 0
    try:
        validate(shards, base)
        if curation is not None:
            validate_curation(curation, base, shards, map_dir)
        elif args.curated:
            raise DashboardError(f"{CURATION_FILENAME} not found in {map_dir}")
        if str_curation is not None:
            validate_string_curation(str_curation, base, shards, map_dir)
    except DashboardError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    if args.curated:
        result = compute(shards, curation=curation, string_curation=str_curation)
        print(
            f"raw overall: {result['overall'] * 100:.2f} % | "
            f"curated active overall: {result['curated_overall'] * 100:.2f} % "
            f"({result['curation']['active_functions']}/{result['curation']['raw_functions']} "
            f"active functions, -{result['curation']['excluded_functions_total']} artifacts)"
        )
        for kind, _weight in WEIGHTS:
            cm = result["curated_metrics"][kind]
            print(
                f"  {kind:10s}: raw={cm['raw_score'] * 100:6.2f}% (n={cm['raw_total']:,}) | "
                f"curated={cm['score'] * 100:6.2f}% (n={cm['active_total']:,}, excl={cm['excluded']:,})"
            )
        return 0
    write(map_dir, Path(args.progress_out))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

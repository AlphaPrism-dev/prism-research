#!/usr/bin/env python3
"""E2300035: replay four original libmpr.so hash-table queries against an independent oracle.

Python, not Rust: this is a small extension of the existing Python ``elf_linked_specs.Machine``
replay, whose fail-closed hooks it reuses.

A generic chained hash table lives at 0x2519c6..0x252026 (M9R). Its constructor 0x251ac8
allocates a 0x24-byte header {+0 key size, +4 value size, +8 bucket count, +0xc bucket array,
+0x10 node pool, +0x14..+0x1c zero} and installs the default hash 0x2519c6 at +0x20 from the
literal 0x251b44. The setter 0x251b48 installs that same literal when given a null function.
Nodes are {+0 next, +4 key bytes, +4+key size value bytes} (put 0x251bb2).

Four DECOMPILED queries never allocate or free nodes, so they are replayed here:

* 0x251a2c ``find_slot(table, key, &slot)``: the link that holds the matching node or the chain's
  terminating null link.
* 0x251b88 ``contains(table, key, &flag)``.
* 0x251cd2 ``update_if_present(table, key, value)``: copies the value into an existing node only.
* 0x251d00 ``lookup(table, key, &found, &node)``.

The header and node chains are declared input fixtures in the layout above. Building them
through the constructor would need the per-thread memory-context registry (0x24ff68,
``pthread_self``) and its allocators, which this replay does not model. The hash pointer is
written by running the original setter 0x251b48 with a null function. Everything else that
executes is original code: the queries, the hash 0x2519c6, the copy helpers and libc's
``memcpy`` and ``__aeabi_uidivmod``. The only relaxation of the base machine is that an indirect
``BLX`` is admitted when its target is the original hash 0x2519c6.

The oracle computes the bucket as h mod bucket count, with h = 17 and h = 37*h + byte over the key
bytes in 32-bit arithmetic. It also computes the expected link address, flags, node pointer, copied
value and status 6 for a null key. Each case also checks that the table, buckets and every other
node are unchanged.

Commands::

    python -m tools.research.libmpr_hash_table_ops build  [--tree DEV] [--db SQLITE]
    python -m tools.research.libmpr_hash_table_ops verify [--tree DEV] [--db SQLITE] [--reverse]

Inputs and setup: as for ``libmpr_sort_helpers`` (updater ``dev`` tree and the local index
``artifacts/analysis/libmpr-map/libmpr_map.sqlite``).
"""
from __future__ import annotations

import argparse
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import random
import sqlite3
import struct

from tools.research import elf_linked_specs as linked
from tools.research import libmpr_process_scope as scope

EVIDENCE = "E2300035"
SCHEMA = "libmpr-hash-table-query-contracts-v1"
IMAGE_SHA256 = "40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12"
LEDGER = scope.MAP / "hash-table-query-contracts.jsonl"
LEDGER_SHA256 = "796df7155ce43ccc1f3ffbbcf0fc95db4b9521af98db302df143998feda7a2b6"
DATABASE = scope.ROOT / "artifacts/analysis/libmpr-map/libmpr_map.sqlite"
BASES = (0x02000000, 0x06000000)
HASH = 0x2519C6
HASH_LITERAL = 0x251B44
SET_HASH = 0x251B48
# Original routines whose internal computed jumps are admitted, each confined to its own extent.
JUMP_PROVIDERS = (("libc.so.6", "memcpy"), ("libgcc_s.so.1", "__udivsi3"))
FUNCTIONS = {
    0x251A2C: ("find_slot", "r0=table, r1=key, r2=&slot"),
    0x251B88: ("contains", "r0=table, r1=key, r2=&flag"),
    0x251CD2: ("update_if_present", "r0=table, r1=key, r2=value"),
    0x251D00: ("lookup", "r0=table, r1=key, r2=&found, r3=&node"),
}
# The error exits after a callee that always returns 0 (the hash 0x2519c6 and the link
# step 0x251a22 both end with ``movs r0, #0``) cannot run with original callees.
UNREACHABLE = {0x251A2C: {0x251A84}}
TABLE = linked.ARENA_LOW + 0x100
BUCKETS = linked.ARENA_LOW + 0x200
NODES = linked.ARENA_LOW + 0x1000
KEY = linked.ARENA_LOW + 0x9000
VALUE = linked.ARENA_LOW + 0x9100
OUT = linked.ARENA_LOW + 0x9200
NODE_STRIDE = 0x80
POISON = 0xA5A5A5A5


def bucket_of(key: bytes, buckets: int) -> int:
    h = 17
    for byte in key:
        h = (h * 37 + byte) & 0xFFFFFFFF
    return h % buckets


def tables() -> list[dict]:
    rng = random.Random(2300035)
    out = []
    for key_size, value_size, buckets, count in (
            (4, 4, 1, 5), (4, 8, 7, 20), (8, 4, 16, 30), (13, 12, 31, 40), (1, 2, 2, 6), (16, 16, 3, 25)):
        keys = []
        while len(keys) < count:
            key = bytes(rng.randrange(256) for _ in range(key_size))
            if key not in keys:
                keys.append(key)
        values = [bytes(rng.randrange(256) for _ in range(value_size)) for _ in keys]
        absent = []
        while len(absent) < 8:
            key = bytes(rng.randrange(256) for _ in range(key_size))
            if key not in keys and key not in absent:
                absent.append(key)
        # Keys that share a stored key's first bytes but differ in the last byte, where
        # possible in the same bucket, test the full-length compare.
        for key in keys[:6]:
            for last in range(256):
                near = key[:-1] + bytes([last])
                if near not in keys and near not in absent and \
                        bucket_of(near, buckets) == bucket_of(key, buckets):
                    absent.append(near)
                    break
        out.append({"key_size": key_size, "value_size": value_size, "buckets": buckets,
                    "keys": keys, "values": values, "absent": absent})
    return out


def layout(spec: dict) -> tuple[dict[int, int], list[int], dict[int, list[int]]]:
    """Node addresses per key index, bucket heads and chains, inserted at chain heads."""
    nodes = {i: NODES + NODE_STRIDE * i for i in range(len(spec["keys"]))}
    chains: dict[int, list[int]] = {b: [] for b in range(spec["buckets"])}
    for i, key in enumerate(spec["keys"]):
        chains[bucket_of(key, spec["buckets"])].insert(0, i)
    heads = [nodes[chain[0]] if chain else 0 for b, chain in sorted(chains.items())]
    return nodes, heads, chains


def node_bytes(spec: dict, i: int, nxt: int, value: bytes | None = None) -> bytes:
    return struct.pack("<I", nxt) + spec["keys"][i] + (spec["values"][i] if value is None else value)


def write_table(uc, spec: dict) -> dict:
    nodes, heads, chains = layout(spec)
    uc.mem_write(TABLE, struct.pack("<9I", spec["key_size"], spec["value_size"], spec["buckets"],
                                    BUCKETS, 0, 0, 0, 0, POISON))
    uc.mem_write(BUCKETS, struct.pack(f"<{len(heads)}I", *heads))
    for chain in chains.values():
        for pos, i in enumerate(chain):
            nxt = nodes[chain[pos + 1]] if pos + 1 < len(chain) else 0
            uc.mem_write(nodes[i], node_bytes(spec, i, nxt))
    return {"nodes": nodes, "chains": chains, "heads": heads}


def expected_slot(spec: dict, built: dict, key: bytes) -> tuple[int, int | None]:
    """(link address, matching key index or None)."""
    bucket = bucket_of(key, spec["buckets"])
    link = BUCKETS + 4 * bucket
    for i in built["chains"][bucket]:
        if spec["keys"][i] == key:
            return link, i
        link = built["nodes"][i]          # ``next`` is the node's first word
    return link, None


class HashMachine(linked.Machine):
    """``linked.Machine`` that admits an indirect call only into the original hash 0x2519c6."""

    def __init__(self, image: linked.LinkedImage) -> None:
        super().__init__(image)
        self.arguments: list[int] = []
        self.target = image.target.base + HASH
        self.comparator_calls = 0
        self.jump_ranges = []
        for soname, name in JUMP_PROVIDERS:
            module = next(m for m in image.modules if m.soname == soname)
            symbol = module.defined[name]
            low = module.base + (symbol.value & ~1)
            self.jump_ranges.append((low, low + symbol.size))
        self.pending_jump = None
        self.uc.hook_add(self.unicorn.UC_HOOK_CODE, self._count_target,
                         begin=self.target, end=self.target)

    def _prepare(self, _profile: str) -> list[int]:
        return self.arguments + [0] * 16

    def _classify(self, address: int, thumb: bool) -> str:
        kind = super()._classify(address, thumb)
        if kind == "indirect-call":
            self.classes[(address, thumb)] = "checked-indirect"
            return "checked-indirect"
        if kind == "indirect-branch" and self._jump_range(address) is not None:
            # A computed jump inside a declared libc/libgcc routine; the next instruction is checked.
            self.classes[(address, thumb)] = "provider-jump"
            return "provider-jump"
        return kind

    def _jump_range(self, address: int):
        return next((r for r in self.jump_ranges if r[0] <= address < r[1]), None)

    def _count_plain(self, address: int, thumb: bool) -> None:
        state = self.state
        state["count"] += 1
        if state["low"] <= address < state["high"]:
            state["own"].add(address)
        state["digest"].update(struct.pack("<IB", address, thumb))
        state["last"] = address

    def _on_code(self, uc, address, size, user):
        thumb = bool(uc.reg_read(self.arm.UC_ARM_REG_CPSR) >> 5 & 1)
        if self.pending_jump is not None:
            low, high = self.pending_jump
            self.pending_jump = None
            if not low <= address < high:
                self._stop("indirect-branch", self.state.get("last", 0), f"provider jump left to {address:#x}")
                return
        if address != linked.SENTINEL and self._classify(address, thumb) == "provider-jump":
            self.pending_jump = self._jump_range(address)
            self._count_plain(address, thumb)
            return
        if thumb and address != linked.SENTINEL and self._classify(address, True) == "checked-indirect":
            ins = next(self.md[True].disasm(self.image.read(address, size), address, count=1))
            reg = ins.op_str.strip()
            number = {"sb": 9, "sl": 10, "fp": 11, "ip": 12}.get(reg)
            if number is None and reg[:1] == "r" and reg[1:].isdigit():
                number = int(reg[1:])
            target = uc.reg_read(getattr(self.arm, f"UC_ARM_REG_R{number}")) if number is not None else 0
            if target != self.target | 1:
                self._stop("indirect-call", address, f"target {target:#x}")
                return
            state = self.state
            state["count"] += 1
            if state["low"] <= address < state["high"]:
                state["own"].add(address)
            state["digest"].update(struct.pack("<IB", address, 1))
            state["last"] = address
            return
        super()._on_code(uc, address, size, user)

    def _count_target(self, _uc, _address, _size, _user) -> None:
        self.comparator_calls += 1


def snapshot(uc, spec: dict, built: dict) -> bytes:
    data = bytes(uc.mem_read(TABLE, 0x24)) + bytes(uc.mem_read(BUCKETS, 4 * spec["buckets"]))
    for address in sorted(built["nodes"].values()):
        data += bytes(uc.mem_read(address, 4 + spec["key_size"] + spec["value_size"]))
    return data


def replay_base(tree: Path, extents: dict[int, int], base: int, reverse: bool) -> dict:
    image = linked.LinkedImage(tree, linked.TARGETS["libmpr"], target_base=base)
    if image.target.sha256 != IMAGE_SHA256:
        raise SystemExit("libmpr.so differs from the pinned updater image")
    if image.word(base + HASH_LITERAL) != base + HASH + 1:
        raise SystemExit("The default-hash literal no longer names 0x2519c6")
    machine = HashMachine(image)
    uc = machine.uc
    decoded = {va: linked.decode_row(image, base + va, base + va + size) for va, size in extents.items()}
    own = {va: {pc - base for pc in cfg["insns"]} for va, cfg in decoded.items()}
    covered = {va: set() for va in FUNCTIONS}
    stats = {va: {"cases": 0, "hash_calls": 0, "trace": []} for va in FUNCTIONS}
    specs_ = tables()
    for spec in (reversed(specs_) if reverse else specs_):
        built = write_table(uc, spec)
        machine.arguments = [TABLE, 0]
        run = machine.run(base + SET_HASH, base + SET_HASH + 0x18, "set-default-hash")
        if run["outcome"] != "return" or run["r0_r1"][0] != "0x0":
            raise SystemExit("The original hash setter did not return 0")
        if struct.unpack("<I", uc.mem_read(TABLE + 0x20, 4))[0] != base + HASH + 1:
            raise SystemExit("The original setter did not install the default hash")
        baseline = snapshot(uc, spec, built)
        queries = [(k, True) for k in spec["keys"]] + [(k, False) for k in spec["absent"]] + [(None, False)]
        cases = [(fn, key, present) for fn in sorted(FUNCTIONS) for key, present in queries
                 if not (fn == 0x251A2C and key is None)]
        for fn, key, present in (reversed(cases) if reverse else cases):
            if key is not None:
                uc.mem_write(KEY, key)
            new_value = bytes((b ^ 0x5A) for b in range(spec["value_size"]))
            uc.mem_write(VALUE, new_value)
            uc.mem_write(OUT, struct.pack("<4I", POISON, POISON, POISON, POISON))
            key_arg = KEY if key is not None else 0
            args = {0x251A2C: [TABLE, key_arg, OUT], 0x251B88: [TABLE, key_arg, OUT],
                    0x251CD2: [TABLE, key_arg, VALUE], 0x251D00: [TABLE, key_arg, OUT, OUT + 4]}[fn]
            machine.arguments = args
            machine.comparator_calls = 0
            run = machine.run(base + fn, base + fn + extents[fn], FUNCTIONS[fn][0])
            if run["outcome"] != "return":
                raise SystemExit(f"{fn:#x} stopped: {run['outcome']} at {run['at']} {run.get('detail', '')}")
            if run["startup_data_reads"] or run["startup_zero_reads"] or machine.state["own_written"]:
                raise SystemExit(f"{fn:#x} touched the library's writable segments")
            status = int(run["r0_r1"][0], 16)
            out = struct.unpack("<4I", uc.mem_read(OUT, 16))
            changed_node = None
            if key is None:
                want_status, want_out, hashes = 6, (POISON,) * 4, 0
                if fn == 0x251A2C:
                    raise SystemExit("find_slot has no null-key guard and is not called with one")
            else:
                link, index = expected_slot(spec, built, key)
                node = built["nodes"][index] if index is not None else 0
                want_status, hashes = 0, 1
                want_out = {0x251A2C: (link, POISON, POISON, POISON),
                            0x251B88: (int(index is not None), POISON, POISON, POISON),
                            0x251CD2: (POISON,) * 4,
                            0x251D00: ((1, node) if index is not None else (0, POISON)) + (POISON, POISON)}[fn]
                if fn == 0x251CD2 and index is not None:
                    changed_node = index
            if status != want_status or out != want_out:
                raise SystemExit(f"{fn:#x} result {status}, {[hex(x) for x in out]} differs for key {key!r}")
            if machine.comparator_calls != hashes:
                raise SystemExit(f"{fn:#x} made {machine.comparator_calls} hash calls, oracle {hashes}")
            if changed_node is not None:
                address = built["nodes"][changed_node]
                got = bytes(uc.mem_read(address + 4 + spec["key_size"], spec["value_size"]))
                if got != new_value:
                    raise SystemExit(f"{fn:#x} did not copy the value into the matching node")
                uc.mem_write(address, node_bytes(spec, changed_node,
                                                 struct.unpack("<I", uc.mem_read(address, 4))[0]))
            if snapshot(uc, spec, built) != baseline:
                raise SystemExit(f"{fn:#x} changed table state the oracle does not expect")
            covered[fn].update(pc - base for pc in run["own"])
            entry = stats[fn]
            entry["cases"] += 1
            entry["hash_calls"] += hashes
            entry["trace"].append(run["trace_sha256"])
    for va in FUNCTIONS:
        missing = own[va] - covered[va]
        if missing != UNREACHABLE.get(va, set()):
            raise SystemExit(f"{va:#x} unexpected unexecuted instructions: {[hex(x) for x in sorted(missing)]}")
    out = {}
    for va, cfg in decoded.items():
        body = b"".join(image.read(pc, width) for pc, width in sorted(cfg["insns"].items()))
        entry = stats[va]
        out[va] = {"cases": entry["cases"], "hash_calls": entry["hash_calls"], "instructions": len(cfg["insns"]),
                   "unexecuted": sorted(UNREACHABLE.get(va, set())), "code_sha256": sha256(body).hexdigest(),
                   "indirect_call_sites": sorted(pc - base for pc in cfg["indirect_calls"]),
                   "direct_callees": sorted({t - base for t in cfg["calls"].values()}
                                            | {t - base for t in cfg["tails"].values()}),
                   "trace_sha256": sha256("".join(sorted(entry["trace"])).encode()).hexdigest()}
    return out


def row_extents(database: Path) -> dict[int, int]:
    with closing(sqlite3.connect(f"{database.resolve().as_uri()}?mode=ro", uri=True)) as db:
        meta = dict(db.execute("SELECT key, value FROM meta"))
        if meta.get("image_sha256") != IMAGE_SHA256:
            raise SystemExit("The libmpr index has a different image identity")
        extents = {}
        for va in FUNCTIONS:
            if db.execute("SELECT domain FROM functions WHERE vaddr = ?", (va,)).fetchone() != ("M9R",):
                raise SystemExit(f"{va:#x} is not an indexed M9R function row")
            extents[va] = db.execute("SELECT min(vaddr) FROM functions WHERE vaddr > ?", (va,)).fetchone()[0] - va
    return extents


def build(tree: Path, database: Path, reverse: bool = False) -> bytes:
    extents = row_extents(database)
    layouts = {base: replay_base(tree, extents, base, reverse) for base in BASES}
    total = sum(v["cases"] for v in layouts[BASES[0]].values())
    header = {"evidence": EVIDENCE, "schema": SCHEMA, "image_sha256": IMAGE_SHA256,
              "bases": [f"{b:#x}" for b in BASES], "hash": f"{HASH:#010x}",
              "hash_literal": f"{HASH_LITERAL:#010x}", "hash_setter": f"{SET_HASH:#010x}",
              "rows": len(FUNCTIONS), "cases_per_layout": total, "stubbed_calls": 0,
              "fixtures": "declared table header and node chains; hash pointer from the original setter"}
    lines = [header]
    for va, (name, signature) in sorted(FUNCTIONS.items()):
        first = layouts[BASES[0]][va]
        for base in BASES[1:]:
            for field in ("cases", "hash_calls", "instructions", "unexecuted", "code_sha256",
                          "indirect_call_sites", "direct_callees"):
                if first[field] != layouts[base][va][field]:
                    raise SystemExit(f"{va:#x} {field} differs between load bases")
        lines.append({"va": f"{va:#010x}", "operation": name, "arguments": signature, "shard": "M9R",
                      "prior": "DECOMPILED", "state": "SPEC_READY", "index_size": extents[va],
                      **{k: first[k] for k in ("cases", "hash_calls", "instructions", "unexecuted",
                                               "code_sha256", "indirect_call_sites", "direct_callees")},
                      "trace_sha256": {f"{b:#x}": layouts[b][va]["trace_sha256"] for b in BASES}})
    return "".join(json.dumps(row, sort_keys=True, separators=(",", ":")) + "\n" for row in lines).encode()


def read_ledger(path: Path = LEDGER) -> tuple[dict, list[dict]]:
    raw = path.read_bytes().replace(b"\r\n", b"\n")
    if sha256(raw).hexdigest() != LEDGER_SHA256:
        raise ValueError(f"{path.name}: SHA-256 differs from the {EVIDENCE} pin")
    header, *rows = map(json.loads, raw.splitlines())
    if (header["evidence"], header["schema"], header["image_sha256"], header["rows"]) != (
            EVIDENCE, SCHEMA, IMAGE_SHA256, len(rows)):
        raise ValueError("invalid hash-table ledger header")
    if [int(row["va"], 16) for row in rows] != sorted(FUNCTIONS):
        raise ValueError("hash-table ledger rows differ from the declared functions")
    return header, rows


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("action", choices=("build", "verify"))
    parser.add_argument("--tree", type=Path, default=scope.DEV)
    parser.add_argument("--db", type=Path, default=DATABASE)
    parser.add_argument("--reverse", action="store_true")
    args = parser.parse_args(argv)
    if not args.db.is_file():
        raise SystemExit(f"Missing {args.db}: run python -m tools.research.libmpr_indexer build "
                         "<libmpr.so> --out artifacts/analysis/libmpr-map")
    data = build(args.tree, args.db, reverse=args.reverse)
    if args.action == "build":
        LEDGER.write_bytes(data)
        print(f"{EVIDENCE}: wrote {LEDGER.name} sha256={sha256(data).hexdigest()}")
        return 0
    header, _rows = read_ledger()
    if data != LEDGER.read_bytes().replace(b"\r\n", b"\n"):
        raise SystemExit(f"Original {EVIDENCE} replay differs from the committed ledger")
    print(f"{EVIDENCE}: {header['rows']} functions and {header['cases_per_layout']} cases per layout verified")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""E2300034: replay six original libmpr.so record-pointer sort helpers against independent oracles.

Python, not Rust: this is a small extension of the existing Python ``elf_linked_specs.Machine``
replay (Unicorn over the relocated ``LinkedImage``), whose fail-closed hooks it reuses unchanged.

The six M9R functions are the libstdc++ ``std::sort`` helpers instantiated for an array of
four-byte record pointers with a function-pointer comparator. Their only caller chain starts at
0x92d7f8, which loads the Thumb comparator 0x0092cb09 from the literal 0x92d80c (E2300030 traced
that driver). Each helper is entered directly with the comparator that literal holds:

* 0x92d3cc ``__unguarded_linear_insert(last, comp)``
* 0x92d3fe ``__unguarded_insertion_sort(first, last, comp)``
* 0x92d53c ``__pop_heap(first, last, result, comp)``
* 0x92d560 ``__heap_select(first, middle, last, comp)``
* 0x92d5ba ``__partial_sort(first, middle, last, comp)``
* 0x92d5fe ``__move_median_first(a, b, c, comp)``

Everything executed is original code at two load bases: the helpers, their original callees
(0x92d466, 0x92d4f8, 0x92d598, 0x92d5f2 and the heap push code) and the original comparator
with its callees. The only relaxation of ``elf_linked_specs.Machine`` is that an indirect
``BLX`` is admitted when, and only when, its target register holds the original comparator
entry; any other indirect target stops the run. SVCs, unbound imports, faults, kuser helpers,
writes to the library's writable segments and reads of its startup data all stay fatal.

The oracle is a Python port of the same libstdc++ algorithms over a strict-weak "less" on the
records' signed halfword at +10. Before any helper runs, the original comparator is called on
every ordered pair of fixture records and must agree with that "less" (the other key fields
are equal in every fixture). Each case then checks the whole pointer array with guard words,
unchanged records, the exact number of comparator calls the oracle makes, return to the
sentinel with SP and r4-r11 preserved, and that every decoded instruction of each helper ran.

Commands::

    python -m tools.research.libmpr_sort_helpers build  [--tree DEV] [--db SQLITE]
    python -m tools.research.libmpr_sort_helpers verify [--tree DEV] [--db SQLITE] [--reverse]

Inputs and setup: the ILCE-6400 2.00 updater ``dev`` tree (``libmpr_process_scope.DEV``) and the
local index ``artifacts/analysis/libmpr-map/libmpr_map.sqlite`` built by
``python -m tools.research.libmpr_indexer build <libmpr.so> --out artifacts/analysis/libmpr-map``.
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

EVIDENCE = "E2300034"
SCHEMA = "libmpr-sort-helper-contracts-v1"
IMAGE_SHA256 = "40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12"
LEDGER = scope.MAP / "sort-helper-contracts.jsonl"
LEDGER_SHA256 = "e206557e173a87992188ee4d4b1ec4497404b8212ab6c99fe96cdafd22fbc3ce"
DATABASE = scope.ROOT / "artifacts/analysis/libmpr-map/libmpr_map.sqlite"
BASES = (0x02000000, 0x06000000)
COMPARATOR = 0x92CB08
COMPARATOR_LITERAL = 0x92D80C
FUNCTIONS = {
    0x92D3CC: ("unguarded_linear_insert", "r0=last, r1=comp"),
    0x92D3FE: ("unguarded_insertion_sort", "r0=first, r1=last, r2=comp"),
    0x92D53C: ("pop_heap", "r0=first, r1=last, r2=result, r3=comp"),
    0x92D560: ("heap_select", "r0=first, r1=middle, r2=last, r3=comp"),
    0x92D5BA: ("partial_sort", "r0=first, r1=middle, r2=last, r3=comp"),
    0x92D5FE: ("move_median_first", "r0=a, r1=b, r2=c, r3=comp"),
}
RECORD_SIZE = 32
RECORDS = linked.ARENA_LOW + 0x1000
SLOTS = linked.ARENA_LOW + 0x8000
GUARD_LOW = b"LEFT"
GUARD_HIGH = b"RGHT"
MAX_RECORDS = 48


# ---------------------------------------------------------------------------
# Independent oracle: libstdc++ (GCC 4.x) algorithms over a "less" callable.
# Each returns nothing and mutates ``a``; ``less`` counts its own calls.
# ---------------------------------------------------------------------------

class Less:
    def __init__(self, key):
        self.key = key
        self.calls = 0

    def __call__(self, left, right) -> bool:
        self.calls += 1
        return self.key[left] < self.key[right]


def unguarded_linear_insert(a: list, last: int, less: Less) -> None:
    value = a[last]
    nxt = last - 1
    while less(value, a[nxt]):
        a[last] = a[nxt]
        last = nxt
        nxt -= 1
    a[last] = value


def unguarded_insertion_sort(a: list, first: int, last: int, less: Less) -> None:
    for i in range(first, last):
        unguarded_linear_insert(a, i, less)


def push_heap(a: list, first: int, hole: int, top: int, value, less: Less) -> None:
    parent = (hole - 1) // 2
    while hole > top and less(a[first + parent], value):
        a[first + hole] = a[first + parent]
        hole = parent
        parent = (hole - 1) // 2
    a[first + hole] = value


def adjust_heap(a: list, first: int, hole: int, length: int, value, less: Less) -> None:
    top = hole
    child = hole
    while child < (length - 1) // 2:
        child = 2 * (child + 1)
        if less(a[first + child], a[first + child - 1]):
            child -= 1
        a[first + hole] = a[first + child]
        hole = child
    if length & 1 == 0 and child == (length - 2) // 2:
        child = 2 * (child + 1)
        a[first + hole] = a[first + child - 1]
        hole = child - 1
    push_heap(a, first, hole, top, value, less)


def make_heap(a: list, first: int, last: int, less: Less) -> None:
    length = last - first
    if length < 2:
        return
    parent = (length - 2) // 2
    while True:
        adjust_heap(a, first, parent, length, a[first + parent], less)
        if parent == 0:
            return
        parent -= 1


def pop_heap(a: list, first: int, last: int, result: int, less: Less) -> None:
    value = a[result]
    a[result] = a[first]
    adjust_heap(a, first, 0, last - first, value, less)


def sort_heap(a: list, first: int, last: int, less: Less) -> None:
    while last - first > 1:
        last -= 1
        pop_heap(a, first, last, last, less)


def heap_select(a: list, first: int, middle: int, last: int, less: Less) -> None:
    make_heap(a, first, middle, less)
    for i in range(middle, last):
        if less(a[i], a[first]):
            pop_heap(a, first, middle, i, less)


def partial_sort(a: list, first: int, middle: int, last: int, less: Less) -> None:
    heap_select(a, first, middle, last, less)
    sort_heap(a, first, middle, less)


def move_median_first(a: list, x: int, y: int, z: int, less: Less) -> None:
    def swap(i, j):
        a[i], a[j] = a[j], a[i]
    if less(a[x], a[y]):
        if less(a[y], a[z]):
            swap(x, y)
        elif less(a[x], a[z]):
            swap(x, z)
    elif less(a[x], a[z]):
        pass
    elif less(a[y], a[z]):
        swap(x, z)
    else:
        swap(x, y)


# ---------------------------------------------------------------------------
# Cases: (keys, slots, call) where call names slot indices for each argument.
# ---------------------------------------------------------------------------

def cases() -> list[dict]:
    rng = random.Random(2300034)
    out = []

    def keys_for(n, spread):
        return [rng.randrange(-spread, spread + 1) for _ in range(n)]

    # unguarded_linear_insert: sorted prefix (with a minimal sentinel), last element anywhere.
    for n in range(1, 13):
        for spread in (2, 40, 30000):
            for _ in range(3):
                keys = sorted(keys_for(n, spread))
                keys = [-32768] + keys + [rng.randrange(-spread, spread + 1)]
                out.append({"fn": 0x92D3CC, "keys": keys, "args": ("slot", len(keys) - 1)})
    # unguarded_insertion_sort: minimal prefix, then any keys.
    for n in (0, 1, 2, 3, 5, 8, 16, 17, 24, 33, 40):
        for spread in (1, 9, 30000):
            for prefix in (1, 3):
                body = keys_for(n, spread)
                low = min(body, default=0)
                keys = sorted(low - rng.randrange(0, 4) for _ in range(prefix)) + body
                out.append({"fn": 0x92D3FE, "keys": keys,
                            "args": ("slot", prefix, "slot", len(keys))})
    # pop_heap: an original-layout heap from the oracle's make_heap, result at last-1 or beyond.
    for n in range(1, 21):
        for spread in (2, 50):
            extra = rng.randrange(0, 4)
            keys = keys_for(n + extra, spread)
            result = n - 1 if extra == 0 else n + rng.randrange(0, extra)
            out.append({"fn": 0x92D53C, "keys": keys, "heap": n,
                        "args": ("slot", 0, "slot", n, "slot", result)})
    # heap_select and partial_sort over every middle of short arrays and samples of long ones.
    for fn in (0x92D560, 0x92D5BA):
        for n in (0, 1, 2, 3, 4, 7, 12, 20, 33, 47):
            middles = range(0, n + 1) if n <= 12 else sorted({0, 1, n // 3, n // 2, n - 1, n})
            for middle in middles:
                for spread in (3, 1000):
                    keys = keys_for(n, spread)
                    out.append({"fn": fn, "keys": keys,
                                "args": ("slot", 0, "slot", middle, "slot", n)})
    # move_median_first: every key ordering of three records (ties included), two slot layouts.
    for ka in range(3):
        for kb in range(3):
            for kc in range(3):
                for layout in ((0, 1, 2), (4, 0, 2)):
                    keys = [7] * 5
                    for slot, key in zip(layout, (ka, kb, kc)):
                        keys[slot] = key
                    out.append({"fn": 0x92D5FE, "keys": keys,
                                "args": ("slot", layout[0], "slot", layout[1], "slot", layout[2])})
    return out


def oracle(case: dict) -> tuple[list[int], int]:
    """Return the expected final record order (record indices per slot) and comparator calls."""
    keys = case["keys"]
    a = list(range(len(keys)))
    if "heap" in case:
        make_heap(a, 0, case["heap"], Less(keys))
    less = Less(keys)
    idx = [value for kind, value in zip(case["args"][::2], case["args"][1::2])]
    fn = case["fn"]
    if fn == 0x92D3CC:
        unguarded_linear_insert(a, idx[0], less)
    elif fn == 0x92D3FE:
        unguarded_insertion_sort(a, idx[0], idx[1], less)
    elif fn == 0x92D53C:
        pop_heap(a, idx[0], idx[1], idx[2], less)
    elif fn == 0x92D560:
        heap_select(a, idx[0], idx[1], idx[2], less)
    elif fn == 0x92D5BA:
        partial_sort(a, idx[0], idx[1], idx[2], less)
    else:
        move_median_first(a, idx[0], idx[1], idx[2], less)
    return a, less.calls


def initial_order(case: dict) -> list[int]:
    a = list(range(len(case["keys"])))
    if "heap" in case:
        make_heap(a, 0, case["heap"], Less(case["keys"]))
    return a


def record(key: int) -> bytes:
    """Record layout read by the original comparator (E2300030): only +10 varies."""
    return b"A0000" + bytes(5) + struct.pack("<h5b", key, 0, 0, 0, 0, 0) + bytes(15)


# ---------------------------------------------------------------------------
# Original-code replay.
# ---------------------------------------------------------------------------

class SortMachine(linked.Machine):
    """``linked.Machine`` that admits an indirect call only into the original comparator."""

    def __init__(self, image: linked.LinkedImage) -> None:
        super().__init__(image)
        self.arguments: list[int] = []
        self.comparator = image.target.base + COMPARATOR
        self.indirect_sites: set[int] = set()
        self.comparator_calls = 0
        self.uc.hook_add(self.unicorn.UC_HOOK_CODE, self._count_comparator,
                         begin=self.comparator, end=self.comparator)

    def _prepare(self, _profile: str) -> list[int]:
        return self.arguments + [0] * 16

    def _classify(self, address: int, thumb: bool) -> str:
        kind = super()._classify(address, thumb)
        if kind == "indirect-call":
            self.indirect_sites.add(address)
            self.classes[(address, thumb)] = "checked-indirect"
            return "checked-indirect"
        return kind

    def _on_code(self, uc, address, size, user):
        if self._classify(address, True) == "checked-indirect" and \
                uc.reg_read(self.arm.UC_ARM_REG_CPSR) >> 5 & 1:
            ins = next(self.md[True].disasm(self.image.read(address, size), address, count=1))
            reg = ins.op_str.strip()
            number = {"sb": 9, "sl": 10, "fp": 11, "ip": 12}.get(reg)
            if number is None and reg[:1] == "r" and reg[1:].isdigit():
                number = int(reg[1:])
            target = uc.reg_read(getattr(self.arm, f"UC_ARM_REG_R{number}")) if number is not None else 0
            if target != self.comparator | 1:
                self._stop("indirect-call", address, f"target {target:#x}")
                return
            # Count and digest exactly as for an ordinary instruction.
            state = self.state
            state["count"] += 1
            if state["low"] <= address < state["high"]:
                state["own"].add(address)
            state["digest"].update(struct.pack("<IB", address, 1))
            state["last"] = address
            return
        super()._on_code(uc, address, size, user)

    def _count_comparator(self, _uc, _address, _size, _user) -> None:
        self.comparator_calls += 1


def row_extents(database: Path) -> dict[int, int]:
    with closing(sqlite3.connect(f"{database.resolve().as_uri()}?mode=ro", uri=True)) as db:
        meta = dict(db.execute("SELECT key, value FROM meta"))
        if meta.get("image_sha256") != IMAGE_SHA256:
            raise SystemExit("The libmpr index has a different image identity")
        extents = {}
        for va in FUNCTIONS:
            nxt = db.execute("SELECT min(vaddr) FROM functions WHERE vaddr > ?", (va,)).fetchone()[0]
            if db.execute("SELECT domain FROM functions WHERE vaddr = ?", (va,)).fetchone() != ("M9R",):
                raise SystemExit(f"{va:#x} is not an indexed M9R function row")
            extents[va] = nxt - va
    return extents


def check_comparator(machine: SortMachine, keys: list[int]) -> int:
    """Call the original comparator on every ordered pair; it must agree with ``<`` on +10."""
    pairs = 0
    base = machine.image.target.base
    for i, left in enumerate(keys):
        for j, right in enumerate(keys):
            machine.arguments = [RECORDS + RECORD_SIZE * i, RECORDS + RECORD_SIZE * j]
            run = machine.run(base + COMPARATOR, base + COMPARATOR + 0x94, "comparator")
            if run["outcome"] != "return":
                raise SystemExit(f"Comparator stopped: {run['outcome']} {run.get('detail', '')}")
            if (int(run["r0_r1"][0], 16) != 0) != (left < right):
                raise SystemExit(f"Comparator disagrees on keys {left} and {right}")
            pairs += 1
    return pairs


def replay_base(tree: Path, extents: dict[int, int], base: int, reverse: bool) -> dict:
    image = linked.LinkedImage(tree, linked.TARGETS["libmpr"], target_base=base)
    if image.target.sha256 != IMAGE_SHA256:
        raise SystemExit("libmpr.so differs from the pinned updater image")
    if image.word(base + COMPARATOR_LITERAL) != base + COMPARATOR + 1:
        raise SystemExit("The 0x92d7f8 comparator literal no longer names 0x92cb08")
    machine = SortMachine(image)
    decoded = {va: linked.decode_row(image, base + va, base + va + size)
               for va, size in extents.items()}
    own = {va: {pc - base for pc in cfg["insns"]} for va, cfg in decoded.items()}
    covered = {va: set() for va in FUNCTIONS}
    per_fn = {va: {"cases": 0, "comparator_calls": 0, "trace": []} for va in FUNCTIONS}
    population = cases()
    used = sorted({key for case in population for key in case["keys"]})
    probe = sorted(set(used[:12] + used[-12:] + used[::max(1, len(used) // 16)]))[:MAX_RECORDS - 1]
    probe.append(probe[len(probe) // 2])          # one tie
    for i, key in enumerate(probe):
        machine.uc.mem_write(RECORDS + RECORD_SIZE * i, record(key))
    pairs = check_comparator(machine, probe)
    for case in (reversed(population) if reverse else population):
        keys = case["keys"]
        if len(keys) > MAX_RECORDS:
            raise SystemExit("Fixture exceeds the record arena")
        uc = machine.uc
        for i, key in enumerate(keys):
            uc.mem_write(RECORDS + RECORD_SIZE * i, record(key))
        start = initial_order(case)
        slots = [RECORDS + RECORD_SIZE * r for r in start]
        uc.mem_write(SLOTS - 4, GUARD_LOW + struct.pack(f"<{len(slots)}I", *slots) + GUARD_HIGH)
        fn = case["fn"]
        stats = per_fn[fn]
        args = [SLOTS + 4 * value for value in case["args"][1::2]]
        machine.arguments = args + [base + COMPARATOR + 1]
        machine.comparator_calls = 0
        run = machine.run(base + fn, base + fn + extents[fn], FUNCTIONS[fn][0])
        if run["outcome"] != "return":
            raise SystemExit(f"{fn:#x} stopped: {run['outcome']} at {run['at']} {run.get('detail', '')}")
        if run["startup_data_reads"] or run["startup_zero_reads"] or machine.state["own_written"]:
            raise SystemExit(f"{fn:#x} touched the library's writable segments")
        expected, calls = oracle(case)
        after = struct.unpack(f"<{len(slots)}I", uc.mem_read(SLOTS, 4 * len(slots)))
        if list(after) != [RECORDS + RECORD_SIZE * r for r in expected]:
            raise SystemExit(f"{fn:#x} final order differs from the oracle for keys {keys}")
        if bytes(uc.mem_read(SLOTS - 4, 4)) != GUARD_LOW or \
                bytes(uc.mem_read(SLOTS + 4 * len(slots), 4)) != GUARD_HIGH:
            raise SystemExit(f"{fn:#x} wrote outside the pointer range")
        if any(bytes(uc.mem_read(RECORDS + RECORD_SIZE * i, RECORD_SIZE)) != record(key)
               for i, key in enumerate(keys)):
            raise SystemExit(f"{fn:#x} modified a record")
        if machine.comparator_calls != calls:
            raise SystemExit(f"{fn:#x} made {machine.comparator_calls} comparator calls, oracle {calls}")
        covered[fn].update(pc - base for pc in run["own"])
        stats["cases"] += 1
        stats["comparator_calls"] += calls
        stats["trace"].append(run["trace_sha256"])
    for va in FUNCTIONS:
        if covered[va] != own[va]:
            missing = sorted(own[va] - covered[va])
            raise SystemExit(f"{va:#x} instructions never executed: {[hex(x) for x in missing]}")
    out = {}
    for va, cfg in decoded.items():
        body = b"".join(image.read(pc, width) for pc, width in sorted(cfg["insns"].items()))
        stats = per_fn[va]
        out[va] = {"cases": stats["cases"], "comparator_calls": stats["comparator_calls"],
                   "comparator_pairs_checked": pairs,
                   "instructions": len(cfg["insns"]), "code_sha256": sha256(body).hexdigest(),
                   "indirect_call_sites": sorted(pc - base for pc in cfg["indirect_calls"]),
                   "direct_callees": sorted({t - base for t in cfg["calls"].values()}
                                            | {t - base for t in cfg["tails"].values()}),
                   "trace_sha256": sha256("".join(sorted(stats["trace"])).encode()).hexdigest()}
    return out


def build(tree: Path, database: Path, reverse: bool = False) -> bytes:
    extents = row_extents(database)
    layouts = {base: replay_base(tree, extents, base, reverse) for base in BASES}
    header = {"evidence": EVIDENCE, "schema": SCHEMA, "image_sha256": IMAGE_SHA256,
              "bases": [f"{b:#x}" for b in BASES], "comparator": f"{COMPARATOR:#010x}",
              "comparator_literal": f"{COMPARATOR_LITERAL:#010x}", "rows": len(FUNCTIONS),
              "cases_per_layout": len(cases()), "stubbed_calls": 0}
    lines = [header]
    for va, (name, signature) in sorted(FUNCTIONS.items()):
        first = layouts[BASES[0]][va]
        for base in BASES[1:]:
            other = layouts[base][va]
            for field in ("cases", "comparator_calls", "instructions", "code_sha256",
                          "indirect_call_sites", "direct_callees"):
                if first[field] != other[field]:
                    raise SystemExit(f"{va:#x} {field} differs between load bases")
        lines.append({"va": f"{va:#010x}", "algorithm": name, "arguments": signature,
                      "shard": "M9R", "prior": "DECOMPILED", "state": "SPEC_READY",
                      "index_size": extents[va],
                      **{k: first[k] for k in ("cases", "comparator_calls", "comparator_pairs_checked",
                                               "instructions", "code_sha256",
                                               "indirect_call_sites", "direct_callees")},
                      "trace_sha256": {f"{b:#x}": layouts[b][va]["trace_sha256"] for b in BASES}})
    return "".join(json.dumps(row, sort_keys=True, separators=(",", ":")) + "\n"
                   for row in lines).encode()


def read_ledger(path: Path = LEDGER) -> tuple[dict, list[dict]]:
    raw = path.read_bytes().replace(b"\r\n", b"\n")
    if sha256(raw).hexdigest() != LEDGER_SHA256:
        raise ValueError(f"{path.name}: SHA-256 differs from the {EVIDENCE} pin")
    header, *rows = map(json.loads, raw.splitlines())
    if (header["evidence"], header["schema"], header["image_sha256"], header["rows"]) != (
            EVIDENCE, SCHEMA, IMAGE_SHA256, len(rows)):
        raise ValueError("invalid sort-helper ledger header")
    if [int(row["va"], 16) for row in rows] != sorted(FUNCTIONS):
        raise ValueError("sort-helper ledger rows differ from the declared functions")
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

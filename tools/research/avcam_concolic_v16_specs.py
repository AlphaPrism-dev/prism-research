"""Concolic scale engine v16 for `av-cam.bin`: replay inputs derived from the branches themselves.

Python, not Rust: this extends the Python-only Unicorn harness chain
(`avcam_linked_v2..v15_specs`).

The earlier engines pick replay inputs from fixed value tables. This engine
traces which supplied input (argument register, stack argument, or a word of
supplied object, `.bss`, `.data` or MMIO memory) every compared value came from
(`avcam_concolic_tracer`), works backwards to inputs that should take the other
side of a branch (`avcam_concolic_solver`) and runs the original bytes again.

Tracer and solver only *propose* inputs. They are never evidence:

* a function is promoted only when clean concrete runs of the original bytes
  execute every local instruction and take every edge of every conditional
  branch and switch, with no service stub and no unhandled external call, and
  with the stack pointer and the callee-saved registers restored;
* the inputs of those runs (registers and memory words) are written in the
  ledger. `verify` replays only them, in reverse order in fresh processes and
  without the solver, and then checks with the tracer that the emulator left no
  `av-cam.bin` instruction out.

A supplied word is an assumption about the caller's or the hardware's state.
Code, constants, link-time pointers (GOT slots, vtables, pointer tables) and
kernel or module state are never supplied.
"""

from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
import multiprocessing
from pathlib import Path
import re
import sys
import time

from capstone import Cs
from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE, UcError

from tools.research import avcam_leaf_specs as leaf_specs
from tools.research import avcam_linked_v3_specs as lv3
from tools.research import avcam_linked_v4_specs as lv4
from tools.research import avcam_linked_v6_specs as lv6
from tools.research import avcam_linked_v11_specs as lv11
from tools.research import avcam_linked_v12_specs as lv12
from tools.research import avcam_linked_v15_specs as lv15
from tools.research import avcam_s9r_tag_v3_specs as tv3
from tools.research.avcam_concolic_solver import M32, Pred, invert, solve
from tools.research.avcam_concolic_tracer import BASE, CODE_END, MEGA, Tracer, in_supply_range, link_time_pointers

TRUE_TEXT_END = lv12.TRUE_TEXT_END
ROLE_UPGRADE_SR = "concolic_v16_upgrade"
IMAGE_SHA256 = "90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e"
IMAGE_PATH = "0700_part_image/dev/nflasha3_unpacked/av-cam.bin"
STEP_CAP = 35_000
OBJ_PTR = MEGA + 0x90000
MAX_PATCHES = 24
#: Stack pointer at entry; the first 64 bytes above it are the caller's stack arguments.
STACK_ARGS = 0x0021FE00
#: Original `av-cam.bin` leaf `ldr r0, [r0, #0x2c]; bx lr`.
AVCAM_GETTER_2C = 0x63CBB16E | 1
#: Original leaves offered as callbacks: `r0` unchanged, `0`, `1`, and a field of the object in
#: `r0`. The getter turns the callback's result into a supplied word the solver can choose.
CALLBACKS = (tv3.AVCAM_BX_LR, lv12.AVCAM_RET0_CB, lv12.AVCAM_RET1_CB, AVCAM_GETTER_2C)

#: One replay input: (booted snapshot, live UIPC pool, (r0..r3), ((address, 4, value), ...)).
Cfg = tuple[bool, bool, tuple[int, int, int, int], tuple[tuple[int, int, int], ...]]


class ConcolicHarness(lv15.LinkedHarnessV15):
    """`LinkedHarnessV15` plus isolated recorded-input replay and the input tracer.

    The inherited run helpers leave the firmware's own `.data`/`.bss` writes in
    place between runs of the same snapshot mode, so a later run can depend on an
    earlier one. Here every page a run writes, by guest code or by the VM's own
    services, is saved before the first write and put back after the run. Each
    recorded input therefore replays on its own.
    """

    def __init__(self, tar_root: Path) -> None:
        super().__init__(tar_root)
        self.cow: dict[int, bytes] = {}
        self.cow_on = False
        self.trace_run = False
        self.tr = None
        self.mu.hook_add(UC_HOOK_MEM_WRITE, self._on_write)
        # Unicorn 2.1.4 can carry the IT state past a skipped predicated store and then leave out
        # the next instruction. With a memory-read hook attached it does not.
        self.mu.hook_add(UC_HOOK_MEM_READ, lambda *_args: None)
        self.real_start = self.mu.emu_start
        self.real_write = self.mu.mem_write
        # Drain the page lists left by the boot sequence in every mode.
        for booted in (True, False):
            for live in (True, False):
                self.run_cfg(lv12.AVCAM_RET0_CB & ~1, (booted, live, (0, 0, 0, 0), ()))
        if self.sp_init != STACK_ARGS:
            raise ValueError(f"unexpected stack base {self.sp_init:#x}")
        self.tr = Tracer(self)

    def _save(self, address: int, size: int) -> None:
        pg = address & ~0xFFF
        while pg < address + max(size, 1):
            if pg not in self.cow:
                try:
                    self.cow[pg] = bytes(self.mu.mem_read(pg, 0x1000))
                except UcError:
                    pass
            pg += 0x1000

    def _on_write(self, _u, _acc, address: int, size: int, _value, _d) -> None:
        if self.cow_on and (address & ~0xFFF not in self.cow or (address & 0xFFF) + size > 0x1000):
            self._save(address, size)

    def _guest_start(self, *args, **kwargs):
        """`emu_start` with copy-on-write page saving for guest and service writes."""

        def service_write(address: int, data: bytes) -> None:
            self._save(address, len(data))
            self.real_write(address, data)

        self.cow_on = True
        self.mu.mem_write = service_write  # type: ignore[method-assign]
        if self.tr is not None:
            self.tr.on = self.trace_run
        try:
            return self.real_start(*args, **kwargs)
        finally:
            if self.tr is not None:
                self.tr.on = False
            del self.mu.mem_write
            self.cow_on = False
            for pg, data in self.cow.items():
                self.real_write(pg, data)
            self.cow.clear()
            # Every page is back, so the inherited partial restore has nothing left to do.
            for name in ("dirty_pages", "vpool_dirty_pages", "mega_dirty_pages", "text_dirty_pages", "v12_dirty_k", "v12_dirty_dmac", "v12_dirty_aux"):
                getattr(self, name).clear()
            self.v12_dirty_hwtimer = False

    def run_cfg(self, entry_va: int, cfg: Cfg) -> int | None:
        """One concrete run. Returns `r0` when the run is clean, else `None`."""
        booted, live, regs, patches = cfg
        if booted != self.boot_mode:
            self.set_boot_mode(booted)
        if live != self.uipc_vpool_live:
            self.set_uipc_vpool_live(live)
        self.cow.clear()
        self.mu.emu_start = self._guest_start  # type: ignore[method-assign]
        try:
            return self._run_v11(
                entry_va, None, regs, b"\x00" * 64, False, True, [], list(patches), [],
                pool_on=True, stack_mode=1, step_cap=STEP_CAP,
            )
        finally:
            del self.mu.emu_start

    def traced(self, entry_va: int, cfg: Cfg, local_pcs: set[int]) -> int | None:
        tr = self.tr
        tr.begin_run(local_pcs)
        for i in range(4):
            tr.seed_reg(i, cfg[2][i])
        self.trace_run = True
        try:
            rc = self.run_cfg(entry_va, cfg)
            return None if tr.skipped else rc
        finally:
            self.trace_run = False

    def search(
        self, entry_va: int, local_pcs: set[int], req: set[tuple[int, int]], max_runs: int, max_seconds: float,
        extra: tuple[Cfg, ...] = (),
    ) -> tuple[bool, list[tuple[Cfg, int]], dict]:
        """Look for clean runs that cover `local_pcs` and `req`. Returns (complete, minimal runs, info).

        `extra` inputs run first. They are proposals like the solver's and count only through their runs.
        """
        p = (self.p0, self.p1, self.p2, self.p3)
        mega = tuple(MEGA + 0x10000 + 0x20000 * i for i in range(4))
        seeds: list[Cfg] = [
            *extra,
            (True, True, p, ()), (False, False, p, ()), (True, True, mega, ()), (True, True, (p[0], 0, 0, 0), ()),
            (False, True, p, ()), (True, True, (0, 0, 0, 0), ()), (True, True, (p[0], 1, 1, 1), ()),
            (False, False, (p[0], 0, 0, 0), ()),
        ]
        sides: dict[int, set[int]] = {}
        for s, d in req:
            sides.setdefault(s, set()).add(d)
        vis: set[int] = set()
        edges: set[tuple[int, int]] = set()
        dirty: set[tuple[int, int]] = set()
        clean: list[tuple[Cfg, int, set[int], set[tuple[int, int]]]] = []
        tried: set[Cfg] = set()
        attempts: Counter = Counter()
        queue: list[tuple[tuple, int, Cfg]] = [((0, i), i, s) for i, s in enumerate(seeds)]
        serial = len(seeds)
        runs = 0
        t0 = time.monotonic()

        def done() -> bool:
            return len(vis) == len(local_pcs) and req <= edges and len(clean) >= 2

        while queue and runs < max_runs and not done() and time.monotonic() - t0 < max_seconds:
            queue.sort(key=lambda t: t[:2])
            cfg = queue.pop(0)[2]
            if cfg in tried:
                continue
            tried.add(cfg)
            runs += 1
            rc = self.traced(entry_va, cfg, local_pcs)
            tr = self.tr
            path = tr.path
            e = {x for x in zip(path, path[1:]) if x in req}
            gain = bool(e - dirty)
            dirty |= e
            if rc is not None:
                v = set(path)
                if v - vis or e - edges or len(clean) < 2:
                    gain = gain or bool(v - vis or e - edges)
                    clean.append((cfg, rc, v, e))
                    vis |= v
                    edges |= e
                    if done():
                        break
            asg = dict(tr.vals)

            def push(pri: tuple, new: dict) -> None:
                nonlocal serial
                pat = {a: v for a, _s, v in cfg[3]}
                pat.update({k[1]: v for k, v in new.items() if k[0] == "m" and asg.get(k) != v})
                if len(pat) > MAX_PATCHES:
                    return
                regs = tuple(new[("r", i)] for i in range(4))
                nxt: Cfg = (cfg[0], cfg[1], regs, tuple((a, 4, v) for a, v in sorted(pat.items())))
                if nxt not in tried:
                    serial += 1
                    queue.append((pri, serial, nxt))

            # A run that stopped on a bad pointer: supply an object or a returning callback.
            if rc is None:
                if tr.last_ind is not None and tr.last_ind[0] == tr.avcam_steps:
                    for cb in CALLBACKS:
                        for key, val in invert(tr.last_ind[1], cb, asg)[:2]:
                            push((1, runs), {**asg, key: val & M32})
                elif tr.fault is not None and tr.last_base is not None and tr.last_base[0] == tr.steps:
                    for key, val in invert(tr.last_base[1], OBJ_PTR + 0x2000 * (runs % 64), asg)[:2]:
                        push((1, runs), {**asg, key: val & M32})

            # Reverse branches: own uncovered sides first, then own, then callee decisions.
            preds = [x[1] for x in tr.events]
            succ: dict[int, int] = {}
            for x, y in zip(path, path[1:]):
                succ.setdefault(x, y)
            plan: list[tuple[tuple, int, Pred]] = []
            counted: Counter = Counter()
            for i, (pc, pred, taken, sw) in enumerate(tr.events):
                counted[pc] += 1
                if counted[pc] > 3:
                    continue
                own = pc in sides or pc in local_pcs
                arms = tr.it_arms.get(pc)
                if arms is not None and own and any(x in local_pcs and x not in vis for x in arms[1 if taken else 0]):
                    if attempts[(pc, not taken, "own")] < 10:
                        attempts[(pc, not taken, "own")] += 1
                        plan.append(((2, attempts[(pc, not taken, "own")], -i), i, pred.negated()))
                    continue
                open_sides = [d for d in sides.get(pc, ()) if (pc, d) not in edges]
                if sw is not None:
                    for k in range(min(64, 2 * len(sides.get(pc, ())) + 2)) if open_sides else ():
                        if k != sw and attempts[(pc, k, "sw")] < 2:
                            attempts[(pc, k, "sw")] += 1
                            plan.append(((2, 0, i), i, Pred("eq", "sub", pred.a, k)))
                    continue
                if own and any(d != succ.get(pc) for d in open_sides) and attempts[(pc, not taken, "own")] < 10:
                    attempts[(pc, not taken, "own")] += 1
                    plan.append(((2, attempts[(pc, not taken, "own")], -i), i, pred.negated()))
                elif attempts[(pc, not taken)] < (8 if own else 6):
                    attempts[(pc, not taken)] += 1
                    plan.append(((3 if own else 4, attempts[(pc, not taken)], -i), i, pred.negated()))
            plan.sort(key=lambda t: t[0])
            for pri, i, goal in plan[:40]:
                for n, sol in enumerate(solve(preds[:i], goal, asg, OBJ_PTR)):
                    push((pri[0] + (0 if gain else 1), pri[1] + n, -runs), sol)

        keep: list[tuple[Cfg, int]] = []
        cv: set[int] = set()
        ce: set[tuple[int, int]] = set()
        left = list(clean)
        while left:
            best = max(left, key=lambda c: len(c[2] - cv) + len(c[3] - ce))
            if len(keep) >= 2 and not (best[2] - cv or best[3] - ce):
                break
            left.remove(best)
            keep.append((best[0], best[1]))
            cv |= best[2]
            ce |= best[3]
        info = {"runs": runs, "clean": len(clean), "insns": sorted(local_pcs - vis), "edges": sorted(req - edges), "dirty": sorted(req - dirty)}
        return done(), keep, info

    def replay_witnesses(
        self, entry_va: int, cfgs: list[Cfg], local_pcs: set[int], req: set[tuple[int, int]]
    ) -> tuple[list[int | None], set[int], set[tuple[int, int]]]:
        """Concrete replay of recorded inputs with a coverage hook only."""
        path: list[int] = []
        hook = self.mu.hook_add(
            UC_HOOK_CODE, lambda _u, a, _s, _d: path.append(a) if a in local_pcs else None,
            begin=min(local_pcs), end=max(local_pcs) + 4,
        )
        self.mu.ctl_flush_tb()
        rets: list[int | None] = []
        vis: set[int] = set()
        edges: set[tuple[int, int]] = set()
        try:
            for cfg in cfgs:
                path.clear()
                rc = self.run_cfg(entry_va, cfg)
                rets.append(rc)
                if rc is not None:
                    vis.update(path)
                    edges.update(x for x in zip(path, path[1:]) if x in req)
        finally:
            self.mu.hook_del(hook)
            self.set_boot_mode(False)
        return rets, vis, edges


def resolve_row(harness, index: leaf_specs.Index, book: lv3.WitnessBookV3, indexed_vas: set[int], va: int) -> tuple[int, dict, tuple] | str:
    """Entry witness and local CFG of an index row, with the v15 rules; a string is a reject reason."""
    size, region, origins = index.rows[va]
    if region != "code" or va >= TRUE_TEXT_END:
        return "out-of-scope"
    resolved = lv6.resolve_and_decode_v6(book, va, size, origins)
    if resolved is None and "prologue" in origins and va >= lv3.HEADER_CODE_MIN and va not in harness.lit_pool_vas:
        res_base = book.base_book.resolve(va)
        wit = res_base[1] if (res_base is not None and res_base[0] == va) else book.extra_witness.get(va)
        if wit is None and va in harness.data_vptr_map:
            wit = {"kind": "data-vtable-slot", "vptr": f"{harness.data_vptr_map[va]:#010x}"}
        if wit is not None:
            cfg = lv11.decode_local_cfg_v11(book.img, book.md_strict, va, va + size, indexed_vas, max_insns=2048)
            if cfg is not None and va in cfg[0]:
                resolved = (va, dict(wit), cfg)
    if resolved is not None and resolved[2] is None and va not in harness.lit_pool_vas:
        wide = lv11.decode_local_cfg_v11(book.img, book.md_strict, resolved[0], va + size, indexed_vas, max_insns=2048)
        if wide is not None and resolved[0] in wide[0]:
            resolved = (resolved[0], resolved[1], wide)
    if resolved is None or resolved[2] is None:
        return "no-cfg"
    if resolved[1].get("kind") == "prologue-cfg":
        return "unwitnessed-prologue"
    if len(resolved[2][0]) > 2048:
        return "too-large"
    return resolved


def required_edges(img: bytes, md: Cs, local_pcs: set[int], raw: list[tuple[int, int]]) -> tuple[set, set]:
    """Edges that must be taken, and edges an exhaustive bit-mask switch makes impossible."""
    dead = tv3.find_unsatisfiable_partition_edges(img, md, local_pcs, raw)
    dead |= lv12.find_bitmask_dead_edges(img, md, local_pcs, raw)
    return {e for e in raw if e not in dead}, dead


def cfg_to_json(cfg: Cfg, ret: int) -> dict:
    return {
        "boot": int(cfg[0]), "vpool": int(cfg[1]), "r": [f"{x:#x}" for x in cfg[2]],
        "mem": {f"{a:#010x}": f"{v:#x}" for a, _s, v in cfg[3]}, "ret": f"{ret:#x}",
    }


def cfg_from_json(o: dict) -> tuple[Cfg, int]:
    mem = tuple(sorted((int(a, 16), 4, int(v, 16)) for a, v in o["mem"].items()))
    return (bool(o["boot"]), bool(o["vpool"]), tuple(int(x, 16) for x in o["r"]), mem), int(o["ret"], 16)


def read_seeds(path: Path) -> dict[int, tuple[Cfg, ...]]:
    """Hand-derived start inputs per function: `{va: {"why": ..., "inputs": [{boot, vpool, r, mem}, ...]}}`."""
    out: dict[int, tuple[Cfg, ...]] = {}
    for va, row in json.loads(path.read_text(encoding="utf-8")).items():
        cfgs = tuple(cfg_from_json({**o, "ret": "0x0"})[0] for o in row["inputs"])
        for cfg in cfgs:
            for a, _s, _v in cfg[3]:
                if a & 3 or not in_supply_range(a, STACK_ARGS):
                    raise ValueError(f"{va}: {a:#010x} must not be supplied")
        out[int(va, 16)] = cfgs
    return out


def runs_receipt(runs: list[dict]) -> str:
    return hashlib.sha256(json.dumps(runs, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def build_record(harness, index, book, owners: dict[int, str], va: int, resolved: tuple, keep: list, dead: set) -> dict:
    size = index.rows[va][0]
    entry_va, witness, (local_pcs, _raw, callees, _cmp, branch_sites) = resolved
    frame_bytes, fields = lv4.decode_frame_and_fields(harness.img, book.md_strict, local_pcs)
    body = b"".join(
        bytes(next(book.md_strict.disasm(harness.img[pc - BASE : pc - BASE + 4], pc)).bytes) for pc in sorted(local_pcs)
    )
    runs = [cfg_to_json(c, r) for c, r in keep]
    rec = {
        "va": f"{va:#010x}", "shard": owners.get(va, "9R"), "index_size": size, "from_state": "DECOMPILED",
        "state": "SPEC_READY", "roles": [ROLE_UPGRADE_SR], "body_insns": len(local_pcs), "visited_insns": len(local_pcs),
        "cond_branches": branch_sites, "dead_edges": [f"{s:#010x}->{d:#010x}" for s, d in sorted(dead)],
        "frame_bytes": frame_bytes, "field_accesses": fields, "body_sha256": hashlib.sha256(body).hexdigest(),
        "entry_witness": witness, "direct_callees": [f"{c:#010x}" for c in callees[:16]], "runs": runs,
        "receipt_sha256": runs_receipt(runs),
    }
    if entry_va != va:
        rec["entry_va"] = f"{entry_va:#010x}"
    return rec


def check_ledger(records: list[dict], prior: set[int] | None = None) -> Counter:
    """Structural rules that need no firmware."""
    out: Counter = Counter()
    last = -1
    for r in records:
        va = int(r["va"], 16)
        if va <= last:
            raise ValueError(f"{r['va']}: unsorted or duplicate")
        last = va
        if r["from_state"] != "DECOMPILED" or r["state"] != "SPEC_READY" or r["roles"] != [ROLE_UPGRADE_SR]:
            raise ValueError(f"{r['va']}: wrong transition")
        if r["visited_insns"] != r["body_insns"] or len(r["runs"]) < 2 or not BASE <= va < TRUE_TEXT_END:
            raise ValueError(f"{r['va']}: incomplete contract")
        if runs_receipt(r["runs"]) != r["receipt_sha256"]:
            raise ValueError(f"{r['va']}: receipt does not match the recorded runs")
        for a in (int(a, 16) for run in r["runs"] for a in run["mem"]):
            if a & 3 or not in_supply_range(a, STACK_ARGS):
                raise ValueError(f"{r['va']}: {a:#010x} must not be supplied")
        if prior is not None and va not in prior:
            raise ValueError(f"{r['va']}: not an open DECOMPILED row")
        out[r["shard"]] += 1
    return out


_W: dict = {}


def _init(tar: str, db: str, root: str) -> None:
    if hashlib.sha256((Path(tar) / IMAGE_PATH).read_bytes()).hexdigest() != IMAGE_SHA256:
        raise SystemExit("av-cam.bin does not match the map build")
    h = ConcolicHarness(Path(tar))
    index = leaf_specs.Index(Path(db))
    _W.update(
        h=h, index=index, vas=set(index.rows), book=lv3.WitnessBookV3(h.img, index, Path(db), Path(root)),
        link_ptrs=link_time_pointers(h.img), owners=read_owners(Path(root) / "docs/avcam-map/function-owners.tsv"),
    )


def _build_one(item: tuple[int, int, float, tuple[Cfg, ...]]) -> dict:
    va, max_runs, max_seconds, extra = item
    h, index, book = _W["h"], _W["index"], _W["book"]
    res = resolve_row(h, index, book, _W["vas"], va)
    if isinstance(res, str):
        return {"va": va, "reason": res}
    entry_va, _wit, (local_pcs, raw, _c, _i, _b) = res
    req, dead = required_edges(h.img, book.md_strict, local_pcs, raw)
    try:
        ok, keep, info = h.search(entry_va, local_pcs, req, max_runs, max_seconds, extra)
    except UcError as exc:
        return {"va": va, "reason": f"uc:{exc}"}
    finally:
        h.set_boot_mode(False)
    if ok:
        return {"va": va, "record": build_record(h, index, book, _W["owners"], va, res, keep, dead), "runs": info["runs"]}
    return {
        "va": va, "reason": "open", "size": len(local_pcs), "runs": info["runs"], "clean": info["clean"],
        "insns": len(info["insns"]), "edges": [f"{s:#x}->{d:#x}" for s, d in info["edges"][:40]],
        "dirty": [f"{s:#x}->{d:#x}" for s, d in info["dirty"][:40]],
    }


def _verify_one(rec: dict) -> tuple[str, str]:
    h, index, book = _W["h"], _W["index"], _W["book"]
    va = int(rec["va"], 16)
    res = resolve_row(h, index, book, _W["vas"], va)
    if isinstance(res, str):
        return rec["va"], res
    entry_va, _wit, (local_pcs, raw, _c, _i, _b) = res
    req, dead = required_edges(h.img, book.md_strict, local_pcs, raw)
    runs = [cfg_from_json(o) for o in rec["runs"]]
    try:
        rets, vis, edges = h.replay_witnesses(entry_va, [c for c, _r in runs], local_pcs, req)
        for cfg, _ret in runs:
            h.traced(entry_va, cfg, local_pcs)
            if h.tr.skipped:
                return rec["va"], f"instruction left out at {h.tr.skipped[0]:#x}"
        h.set_boot_mode(False)
    except UcError as exc:
        return rec["va"], f"uc:{exc}"
    if any(a in _W["link_ptrs"] for c, _r in runs for a, _s, _v in c[3]):
        return rec["va"], "link-time-pointer"
    if rets != [r for _c2, r in runs]:
        return rec["va"], "return-diff"
    if vis != local_pcs or not req <= edges:
        return rec["va"], "coverage-diff"
    if build_record(h, index, book, _W["owners"], va, res, runs, dead) != rec:
        return rec["va"], "record-diff"
    return rec["va"], ""


def read_owners(path: Path) -> dict[int, str]:
    """Shard of every indexed function that the denominators do not count in `9R`."""
    rows = path.read_text(encoding="utf-8").splitlines()[1:]
    return {int(va, 16): shard for va, shard in (row.split("\t") for row in rows)}


def open_rows(map_dir: Path, shard: str) -> set[int]:
    """Open DECOMPILED ledger rows of a shard that no other record already credits.

    Two groups are left out. `function-owners.tsv` holds the shard assignment
    behind the shard totals; later index builds moved functions, so some rows
    written as `9R` are counted in another shard. More than a hundred other
    functions were promoted one at a time in shard notes without a ledger row.
    """
    owners = read_owners(map_dir / "function-owners.tsv")
    cited: set[int] = set()
    for path in sorted((map_dir / "shards").glob("*.json")):
        for note in json.loads(path.read_text(encoding="utf-8"))["notes"]:
            cited.update(int(x, 16) for x in re.findall(r"0x6[34][0-9a-fA-F]{6}", note))
    rows = lv12.collect_prior_decompiled_v12(map_dir, shard=shard) - cited
    return {va for va in rows if owners.get(va, "9R") == shard}


def write_jsonl(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = "".join(json.dumps(r, sort_keys=True, separators=(",", ":")) + "\n" for r in rows)
    path.write_text(text, encoding="utf-8", newline="\n")


def _pool(args: argparse.Namespace):
    # Decode caches grow with every function, so workers are recycled.
    return multiprocessing.get_context("spawn").Pool(
        args.jobs, initializer=_init, maxtasksperchild=40,
        initargs=(str(args.tar_root), str(args.database), str(Path.cwd())),
    )


def cmd_build(args: argparse.Namespace) -> int:
    if args.va_file:
        vas = sorted(int(x, 0) for x in args.va_file.read_text(encoding="utf-8").split())
    else:
        vas = sorted(open_rows(Path("docs/avcam-map"), args.shard))
    vas = [v for v in vas if args.va_min <= v < args.va_max][:: args.stride]
    if args.limit:
        vas = vas[: args.limit]
    done: dict[int, dict] = {}
    if args.progress and args.progress.is_file():
        for line in args.progress.read_text(encoding="utf-8").splitlines():
            o = json.loads(line)
            done[o["va"]] = o
    todo = [v for v in vas if v not in done]
    print(f"v16: {len(vas)} candidates, {len(todo)} to run, {args.jobs} workers", flush=True)
    seeds = read_seeds(args.seed_file) if args.seed_file else {}
    log = args.progress.open("a", encoding="utf-8") if args.progress else None
    with _pool(args) as pool:
        for n, r in enumerate(pool.imap(_build_one, [(v, args.max_runs, args.max_seconds, seeds.get(v, ())) for v in todo], chunksize=4), 1):
            done[r["va"]] = r
            if log:
                log.write(json.dumps(r, separators=(",", ":")) + "\n")
                log.flush()
            if n % 200 == 0:
                print(f"  {n}/{len(todo)} promoted={sum('record' in x for x in done.values())}", flush=True)
    recs = [done[v]["record"] for v in vas if "record" in done[v]]
    check_ledger(recs)
    if args.out:
        write_jsonl(args.out, recs)
    print(f"promoted {len(recs)} of {len(vas)}; rest: {Counter(done[v]['reason'] for v in vas if 'reason' in done[v])}", flush=True)
    return 0


def cmd_verify(args: argparse.Namespace) -> int:
    recs: list[dict] = []
    for p in args.ledgers:
        rows = leaf_specs.read_ledger(p)
        check_ledger(rows)
        recs.extend(rows)
    bad: dict[str, str] = {}
    with _pool(args) as pool:
        for va, why in pool.imap(_verify_one, list(reversed(recs)), chunksize=8):
            if why:
                bad[va] = why
                print(f"DIFF {va}: {why}", file=sys.stderr)
    if bad and args.prune:
        for p in args.ledgers:
            write_jsonl(p, [r for r in leaf_specs.read_ledger(p) if r["va"] not in bad])
    print(f"verified {len(recs)} v16 contracts ({len(bad)} diffs)", flush=True)
    return 1 if bad else 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build", help="search for inputs and write a ledger")
    v = sub.add_parser("verify", help="replay the recorded inputs of a ledger")
    for x in (b, v):
        x.add_argument("--tar-root", type=Path, required=True, help="firmware.tar_unpacked of ILCE-6400 2.00")
        x.add_argument("--database", type=Path, required=True, help="avcam_map.sqlite after `avcam_indirect apply`")
        x.add_argument("--jobs", type=int, default=4)
    b.add_argument("--shard", default="9R")
    b.add_argument("--va-file", type=Path)
    b.add_argument("--va-min", type=lambda s: int(s, 0), default=BASE)
    b.add_argument("--va-max", type=lambda s: int(s, 0), default=CODE_END)
    b.add_argument("--stride", type=int, default=1)
    b.add_argument("--limit", type=int, default=0)
    b.add_argument("--max-runs", type=int, default=260)
    b.add_argument("--max-seconds", type=float, default=8.0)
    b.add_argument("--progress", type=Path, help="resumable per-function log")
    b.add_argument("--seed-file", type=Path, help="JSON of hand-derived start inputs per function")
    b.add_argument("--out", type=Path)
    b.set_defaults(func=cmd_build)
    v.add_argument("--prune", action="store_true", help="drop rows that do not replay")
    v.add_argument("ledgers", type=Path, nargs="+")
    v.set_defaults(func=cmd_verify)
    args = ap.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())

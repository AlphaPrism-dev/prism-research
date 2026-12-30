"""E1300012. Python Unicorn controls for the path selector and E8146 state comparisons."""
from __future__ import annotations

from collections import Counter
import gc
from hashlib import sha256
import json
from pathlib import Path
from struct import unpack

from unicorn import UC_HOOK_MEM_WRITE
from unicorn.arm_const import UC_ARM_REG_PC

from tools.research._avcam_mode_kernel import (
    CODE_END, FRAME, GOT, Inputs, Machine, ORIL_BASE, PATH_COUNT, PATHS, SELECTOR, SEQUENCE, STATE,
    TABLE, TABLE_COUNT, VECTOR, check,
)

CAPTURES = {
    "preview60": "5b3c6a95a666b90777d38906b4fc075f76c168cc2be6ace9bf13474cfc948ae6",
    "rec60a": "98bf264b6a48e8031f6b972f5128dfe5c0592ab75acec42a149d664beeb4aad1",
    "rec60b": "ce177351b45b61325c622578900af45454139788ffa0aba36d85fb84cf079c3d",
}
PREVIEW_PATHS = "08e5cc1d0e6315c59b87553344684f123a899778ad34875ffacdff97ff722106"
RECORD_PATHS = "f01c5da6bcbdd91070ef4e9a02a576bc929cb8c2951835e07f3959876a72acc9"
# Only these non-executable pages provide callback context. Two have
# subranges that must keep the original cold guest's native output.
PAGES = (0x641E4000, 0x641F3000, 0x641F4000, 0x642F4000, 0x64326000, 0x64330000,
         0x64331000, 0x6434C000, 0x64351000, 0x64353000, 0x64354000, 0x643E7000,
         0x64409000, 0x64487000)
FACTORS = ((0x64353597, 1), (0x64330680, 4), (0x64351044, 4), (0x6434CA8C, 4))
DEPENDENCY = {97: 0, 98: 0, 106: 0, 107: 0, 239: 0, 43: 1, 44: 1, 49: 1, 240: 1, 244: 1}
# Stored as indices, source and destination, not as assertions of a failed
# capture. The path callback and the direct script directory have different roles.
UNMATCHED = ((17, 32, 27), (18, 32, 32), (19, 32, 1), (21, 32, 32), (125, 108, 95), (127, 97, 2))


def capture(root: Path, name: str, inputs: Inputs) -> bytes:
    digest = CAPTURES[name]
    path = root / "run60" / f"{name}.bin"
    if not path.is_file():
        raise ValueError(f"Missing E8146 QEMU data at {path}. Supply the dfeout-qemu-8143 "
                         "directory with --history or omit --history for the updater-only checks")
    check(path.stat().st_size, 24 << 20, name + " size")
    data = path.read_bytes()
    check(sha256(data).hexdigest(), digest, name + " SHA-256")
    check(data[4096:CODE_END - ORIL_BASE], inputs.image[4096:CODE_END - ORIL_BASE], "code after vectors")
    return data


def part(data: bytes, address: int, size: int) -> bytes:
    pos = address - ORIL_BASE
    if pos < 0 or size <= 0 or pos + size > len(data):
        raise ValueError("Historical data outside the declared interval")
    return data[pos:pos + size]


def context_spans():
    for page in PAGES:
        end = page + 4096
        if page <= STATE < end:
            yield page, STATE
            yield STATE + 124, end
        elif page <= TABLE + 16 * TABLE_COUNT < end:
            yield TABLE + 16 * TABLE_COUNT, end
        else:
            yield page, end


def correlate(data: bytes, name: str, g: Machine):
    """Compare before importing any history. No state or response is sourced from data."""
    check(g.read(STATE, 124), part(data, STATE, 124), f"{name} selector, cursor and slots")
    check(g.read(0x6448F9F6, 3), part(data, 0x6448F9F6, 3), "released flags")
    check(g.read(FRAME + 0x1018, 12), part(data, FRAME + 0x1018, 12), "selected CS controls")
    check(g.read(FRAME, 2), part(data, FRAME, 2), "image ID")
    for start, count in ((TABLE, TABLE_COUNT), (PATHS, PATH_COUNT)):
        check(g.read(start, count * 16), part(data, start, count * 16), f"{name} directory {start:#x}")


class Selector:
    def __init__(self, g: Machine, data: bytes):
        self.g = g
        self.directory = [tuple(g.kernel.words(PATHS + 16 * j, 4)) for j in range(PATH_COUNT)]
        self.initial = g.read(STATE, 124)
        self.writes = []
        for lo, hi in context_spans():
            g.vm.mem_write(lo, part(data, lo, hi - lo))
        self.imager = g.read(0x641E43DC, 8)
        check(g.read(STATE, 124), self.initial, "cold selector after overlay")
        check(g.read(TABLE, TABLE_COUNT * 16), part(data, TABLE, TABLE_COUNT * 16), "native directory")

    def observe(self, cpu, _op, address, width, _value, _data):
        self.writes.append((cpu.reg_read(UC_ARM_REG_PC), address, width))

    def select(self, index: int):
        g = self.g
        src, command, func, response = self.directory[index]
        # Isolated table-entry test. Source is a key from the packaged
        # directory, never inferred from the name of a saved capture.
        g.vm.mem_write(STATE, self.initial)
        g.vm.mem_write(0x641E43DC, self.imager)
        g.kernel.put(STATE, src, 0, 0, src, src)
        g.kernel.put(STATE + 0x28, src)
        check(g.run(0x63D38194, SELECTOR, src, command), 1, "path membership")
        check(g.run(0x63D38194, SELECTOR, src, 0xFFFF), 0, "missing request")
        self.writes.clear()
        check(g.run(0x63D381C0, SELECTOR, src, command, VECTOR, budget=15000), 1, "path dispatch")
        check(g.kernel.hits[func & ~1], 1, "native callback")
        pointer, position, result = g.kernel.words(SELECTOR + 8, 3)
        check((position, result), (1, response), "path cursor and result ID")
        stores = [(0x63D381E0, SELECTOR + 16, 4), (0x63D381E2, SELECTOR + 8, 4),
                  (0x63D381E6, SELECTOR + 12, 4)]
        if index in (254, 258):
            stores = [(0x6378DA2A, 0x641E43DC, 4), (0x6378DA36, 0x641E43E0, 4)] + stores
        check(self.writes, stores, "ORIL data writes in path callback")
        if not (0x63E81FAC <= pointer < 0x63E827FC and pointer % 2 == 0):
            raise ValueError(f"Unexpected path list at {pointer:#x}")
        length = g.word(pointer, 2)
        if not 1 <= length <= 9 or pointer + 2 * length > 0x63E827FC:
            raise ValueError(f"Invalid path length {length} at {pointer:#x}")
        path = unpack(f"<{length}H", g.read(pointer + 2, length * 2))
        check(g.run(0x63D3821C, SELECTOR), path[-1], "final state")
        for j, state in enumerate(path, 1):
            check(g.run(0x63D38206, SELECTOR), state, "current path state")
            check(g.run(0x63D381F6, SELECTOR), int(j == length), "last path state")
            if j < length:
                g.run(0x63D38210, SELECTOR)
        return index, src, command, func, response, pointer, path


def classify(g: Machine, rows: list, preview: bool) -> dict:
    digest = sha256(json.dumps(rows, separators=(",", ":")).encode()).hexdigest()
    check(digest, PREVIEW_PATHS if preview else RECORD_PATHS, "all selected paths")
    entries = {tuple(g.kernel.words(TABLE + 16 * i, 2)) for i in range(TABLE_COUNT)}
    edges, missing = set(), []
    for index, src, _, _, _, _, path in rows:
        for a, b in zip((src, *path), path):
            if (a, b) in entries:
                edges.add((a, b))
            else:
                missing.append((index, a, b))
    check(tuple(missing), UNMATCHED, "unmatched adjacency")
    check(len(edges), 273 if preview else 269, "distinct script links")
    return dict(rows=len(rows), callbacks=len({r[3] for r in rows}), lengths=dict(Counter(len(r[-1]) for r in rows)),
                adjacency=sum(len(r[-1]) for r in rows), distinct_transitions=len(edges),
                unmatched=len(missing), sha256=digest)


def switches(sel: Selector, here: bytes, opposite: bytes, left: list, right: list):
    """Swap exactly the four differing fields seen on the ten changing paths."""
    check({n for n, (a, b) in enumerate(zip(left, right, strict=True)) if a != b},
          set(DEPENDENCY), "differential rows")
    for index, bit in DEPENDENCY.items():
        for mask in range(16):
            for i, (address, width) in enumerate(FACTORS):
                sample = opposite if mask & (1 << i) else here
                sel.g.vm.mem_write(address, part(sample, address, width))
            check(sel.select(index), right[index] if mask & (1 << bit) else left[index],
                  f"path contrast {index} mask {mask:#x}")


def audit(inputs: Inputs, captures: dict[str, bytes], reverse: bool):
    results, lists = {}, {}
    names = sorted(captures, reverse=reverse)
    for name in names:
        guest = Machine(inputs)
        guest.initialize()
        selector = Selector(guest, captures[name])
        watch = guest.vm.hook_add(UC_HOOK_MEM_WRITE, selector.observe, begin=0x64046000, end=GOT - 1)
        try:
            indices = range(PATH_COUNT)
            rows = sorted(selector.select(i) for i in (reversed(indices) if reverse else indices))
            results[name] = classify(guest, rows, name == "preview60")
            lists[name] = rows
        finally:
            guest.vm.hook_del(watch)
        guest.check_preset()
        gc.collect()
    check(lists["rec60a"], lists["rec60b"], "two recording samples")
    for name in names:
        other = "rec60a" if name == "preview60" else "preview60"
        guest = Machine(inputs)
        guest.initialize()
        selector = Selector(guest, captures[name])
        watch = guest.vm.hook_add(UC_HOOK_MEM_WRITE, selector.observe, begin=0x64046000, end=GOT - 1)
        try:
            switches(selector, captures[name], captures[other], lists[name], lists[other])
        finally:
            guest.vm.hook_del(watch)
        guest.check_preset()
        gc.collect()
    return dict(captures=CAPTURES, paths=results, contrast_cases=len(names) * len(DEPENDENCY) * 16,
                changed_rows=sorted(DEPENDENCY))

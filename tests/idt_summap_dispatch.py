"""E1600015. Conditional scalar paths in the ILCE-6400 IDT image.

Extends the E1600003 test decoder for bounded control flow. PCs and stop
points are file offsets. Only the first segment of a group-2 slot is in
scope. No scheduler, transfer, status reply or vector semantics.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass

from tests.idt_summap_fragments import Slice, _signed


class Control(Slice):
    """Test a local call/return hypothesis. Register 16 denotes the link."""

    def walk(self, pc, *stops, budget=6144):
        r = self.reg
        predicate = None
        for _ in range(budget):
            if pc & 1 or not self.lo <= pc < self.hi:
                raise ValueError(f"outside scalar segment at {pc:#x}")
            if pc in stops:
                return pc
            ins = self.literal(pc, 2)
            op, sub, s, d = ins >> 12, ins >> 8, (ins >> 4) & 15, ins & 15
            nxt = pc + 2
            if ins in (4, 9, 10):
                raise ValueError(f"unmodelled wait or operation at {pc:#x}")
            if ins == 0:
                pass  # padding
            elif ins == 3:
                nxt = self.lo + r[16] - 0x2000
                predicate = None
            elif ins >> 4 == 0xB:
                r[16] = 0x2000 + nxt - self.lo
                nxt = self.lo + r[d] - 0x2000
                predicate = None
            elif ins == 0xCF:
                r[16] = self.get(r[15])
                r[15] += 4
            elif sub == 0x0C and s != d:
                r[d] = self.get(r[s])
                r[s] += 4
            elif sub in (0x14, 0x18) or ins == 0xDF:
                width = 2 if sub == 0x14 else 4
                r[d] -= width
                self.put(r[d], r[16 if ins == 0xDF else s] & ((1 << (8 * width)) - 1), width)
            elif sub == 0x1A:
                r[d] = _signed(r[s] & 65535, 16) & 0xFFFFFFFF
            elif sub == 0x25:
                r[d] = ~r[s] & 0xFFFFFFFF
            elif op == 8:
                predicate = r[d] == (_signed((ins >> 4) & 255, 8) & 0xFFFFFFFF)
            elif sub == 0x2E:
                predicate = r[d] == r[s]
            elif sub in (0x2F, 0x30):
                # Signedness is unresolved. The tested loop indices agree either way.
                if (r[d] | r[s]) >> 31:
                    raise ValueError(f"ambiguous comparison at {pc:#x}")
                predicate = r[d] >= r[s]
            elif sub == 0x31:
                predicate = r[d] > r[s]
            elif sub == 0x33:
                predicate = (r[d] & r[s]) == 0
            elif op in (11, 12, 13):
                if op != 11 and predicate is None:
                    raise ValueError(f"missing comparison at {pc:#x}")
                if op == 11 or predicate == (op == 12):
                    nxt = pc + 4 + 2 * _signed(ins & 4095, 12)
            else:
                self.run(pc, nxt)
            pc = nxt
        raise ValueError("IDT control path exceeded instruction budget")


@dataclass(frozen=True)
class Commands:
    slot: int
    words: tuple[int, ...]
    entries: tuple[int, ...]
    references: tuple[int, ...]
    keys: int


def command_tables(image, blocks):
    """Find delimiters and local r4 literal targets independently in each section."""
    for slot, block in blocks.items():
        first, *rest = block["segments"]
        if not rest or rest[-1]["kind"] != 2:
            continue
        lo = block["offset"] + block["header_region"]
        hi = lo + first["size"]
        code = Slice(image, lo, hi)
        # Identify the scalar wrapper by its two distinct entry points,
        # transfer r4 -> r0 before the opaque operation, and return.
        wrappers = [
            p
            for p in range(lo + 0x34, hi - 0x28, 4)
            if code.literal(p, 2) == 10
            and code.literal(p + 0x14, 2) == 0x1B40
            and code.literal(p + 0x16, 2) == 9
            and code.literal(p + 0x28, 2) == 3
        ]
        if len(wrappers) != 1 or rest[-1]["size"] % 24:
            raise ValueError(f"ambiguous command layout in slot {slot}")
        (end,) = wrappers
        words = struct.unpack_from(f"<{(end - lo - 0x34) // 4}I", image, lo + 0x34)
        base = first["attr"]
        entries = [base + 0x34]
        for i, word in enumerate(words):
            if word == 0 and words[i + 1 : i + 4] == (1 << 24,) * 3:
                entries.append(base + 0x34 + 4 * (i + 4))
        if entries.pop() != base + end - lo or not entries:
            raise ValueError(f"incomplete command list in slot {slot}")
        refs = []
        for pc in range(end + 0x2A, hi, 2):
            ins = code.literal(pc, 2)
            if ins & 0xF00F == 0x5004:
                pos = (pc & ~3) + 4 + 4 * ((ins >> 4) & 255)
                if pos + 4 <= hi:
                    value = code.literal(pos, 4)
                    if base + 0x34 <= value < base + end - lo:
                        refs.append(value)
        yield Commands(slot, words, tuple(entries), tuple(refs), rest[-1]["size"] // 24)

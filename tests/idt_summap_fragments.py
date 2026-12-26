"""E1600003 test aid. Evaluate a proposed reading of short IDT controller slices.

File offsets, little-endian halfwords. No device, DMA, scheduler, vector
program, stack or call semantics. Each run has explicit live-ins. Unknown
memory, registers, conditions and opcodes fail instead of returning zero.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import tomllib

from project_paths import PROJECT_ROOT
from tools.research import idt_cam_container

MANIFEST = PROJECT_ROOT / "docs/evidence/1600003-idtdmm/summap.toml"
PINS = tomllib.loads(MANIFEST.read_text(encoding="ascii"))


def read_controller(root):
    image = (root / "0700_part_image/dev/nflasha3_unpacked/sabin/idt_cam.bin").read_bytes()
    if hashlib.sha256(image).hexdigest() != idt_cam_container.IDT_SHA256:
        raise ValueError("unexpected ILCE-6400 IDT image")
    return image, {x["slot"]: x for x in idt_cam_container.parse(image)["blocks"]}


def _signed(x, bits):
    sign = 1 << (bits - 1)
    return (x ^ sign) - sign


@dataclass
class Slice:
    image: bytes
    lo: int
    hi: int
    reg: dict[int, int] = field(default_factory=dict)
    data: dict[int, int] = field(default_factory=dict)
    stores: list[tuple[int, int, int, int]] = field(default_factory=list)

    def literal(self, pos, size):
        if not (self.lo <= pos and pos + size <= self.hi <= len(self.image)):
            raise ValueError(f"outside IDT segment at {pos:#x}")
        return int.from_bytes(self.image[pos:pos + size], "little")

    def get(self, addr, n=4):
        return sum(self.data[addr + i] << (8 * i) for i in range(n))

    def put(self, addr, value, n=4):
        self.data.update(enumerate(value.to_bytes(n, "little"), addr))

    def run(self, start, end):
        """One forward-only slice with an exclusive stop and a 256-step bound."""
        if (start | end) & 1 or not 0 <= self.lo <= start < end <= self.hi <= len(self.image):
            raise ValueError(f"invalid IDT slice {start:#x}..{end:#x}")
        r = self.reg
        pc = start
        condition = None
        for _ in range(256):
            if pc == end:
                return
            if pc & 1 or not start <= pc < end:
                raise ValueError(f"branch outside slice at {pc:#x}")
            ins = self.literal(pc, 2)
            op, sub = ins >> 12, ins >> 8
            s, d, imm = (ins >> 4) & 15, ins & 15, (ins >> 4) & 255
            disp = 4 * (sub & 15)
            nxt = pc + 2
            if op in (11, 12, 13):
                if op != 11 and condition is None:
                    raise ValueError(f"missing comparison at {pc:#x}")
                if op == 11 or condition == (op == 12):
                    nxt = pc + 4 + 2 * _signed(ins & 4095, 12)
                    if nxt <= pc:
                        raise ValueError(f"back edge at {pc:#x}")
            elif op == 8:
                condition = r[d] == (_signed(imm, 8) & 0xFFFFFFFF)
            elif sub == 0x2E:
                condition = r[d] == r[s]
            elif sub == 0x31:
                condition = r[d] > r[s]
            elif op == 7 or sub in (0x0D, 0x11, 0x15, 0x16):
                addr = r[d] + (disp if op == 7 else 0)
                if sub == 0x16:
                    addr += r[0]
                n = {0x0D: 1, 0x11: 2}.get(sub, 4)
                value = r[s] & ((1 << (8 * n)) - 1)
                self.stores.append((pc, addr, n, value))
                self.put(addr, value, n)
            else:
                if op == 4:
                    v = self.literal(pc + 4 + 2 * imm, 2)
                elif op == 5:
                    v = self.literal((pc & ~3) + 4 + 4 * imm, 4)
                elif op == 6:
                    v = self.get(r[s] + disp)
                elif op == 9:
                    v = _signed(imm, 8)
                elif op == 10:
                    v = r[d] + _signed(imm, 8)
                elif op == 15 and imm < 64:
                    v = r[d] << imm if imm < 32 else r[d] >> (imm - 32)
                elif sub in (0x01, 0x02):
                    v = _signed(self.get(r[s] + (r[0] if sub == 2 else 0), 1), 8)
                elif sub == 0x04:
                    v = self.get(r[s], 1)
                elif sub in (0x07, 0x08):
                    v = _signed(self.get(r[s] + (r[0] if sub == 8 else 0), 2), 16)
                elif sub in (0x0A, 0x0B):
                    v = self.get(r[s] + (r[0] if sub == 11 else 0))
                elif sub == 0x1B:
                    v = r[s]
                elif sub == 0x1C:
                    v = r[s] & 255
                elif sub == 0x1D:
                    v = r[s] & 65535
                elif sub == 0x1E:
                    v = r[d] + r[s]
                elif sub == 0x22:
                    v = r[d] * r[s]
                elif sub == 0x23:
                    v = r[d] & r[s]
                elif sub == 0x24:
                    v = r[d] | r[s]
                elif sub == 0x26:
                    v = r[d] ^ r[s]
                else:
                    raise ValueError(f"unsupported instruction at {pc:#x}")
                r[d] = v & 0xFFFFFFFF
            pc = nxt
        raise ValueError("IDT slice exceeded instruction budget")


def check_fields(program: Slice, record: bytes) -> int:
    """Only slot 11's common address and geometry checks, before +0x168."""
    program.reg[4] = 0x102A0
    program.data.update(enumerate(record, 0x102A0))
    program.run(0x9DD8, 0x9DDA)
    program.run(0x9DDC, 0x9FA2)
    return program.reg[0]


def import_job(p: Slice, bank: int):
    """Describe the job transfer without performing it."""
    p.put(0x5008C, bank)
    p.run(0x9760, 0x9766)
    p.run(0x9C7A, 0x9C80)
    p.run(0x9C82, 0x9CCA)


def bind(p: Slice, record: bytes):
    """Use a separate CPU upload for the alias and first input calculations."""
    p.data.update(enumerate(record, p.get(0xEFC4)))
    p.run(0x9CDA, 0x9CDC)
    p.run(0x9FDA, 0x9FDC)
    p.run(0x9FE0, 0x9FE2)
    p.run(0x9FE4, 0x9FEC)
    p.run(0xA114, 0xA292)
    p.run(0xA612, 0xA614)
    p.run(0xA624, 0xA626)
    p.run(0xA638, 0xA63A)
    p.run(0xA63E, 0xA64A)
    p.run(0xA658, 0xA65A)
    p.run(0xA66E, 0xA670)
    p.run(0xA7A2, 0xA7CC)
    p.run(0xA7D8, 0xA7DA)
    p.run(0xA7E0, 0xA82C)


def input_pair(p: Slice):
    """One look-ahead record and the first call's operands. No call or wait."""
    p.run(0xA8A6, 0xA8A8)
    p.run(0xA8B0, 0xA9C4)


def row(program: Slice, number: int, phase: int):
    """Evaluate the row arithmetic given the row number and local buffer phase.

    The caller supplies both. No readiness test or wait is answered here.
    """
    p = program
    p.put(0xFFF0, number, 2)
    p.reg[14] = phase
    p.run(0xAA0C, 0xAA2C)
    p.run(0xAA30, 0xAA38)
    p.run(0xAA42, 0xAA44)
    p.run(0xAA52, 0xAA58)
    p.run(0xAA5C, 0xABFE)


def map_extent(p: Slice, bank: int, record: bytes):
    """Slot 12. Cross-check the extent from the other 0x68-byte input."""
    p.put(0x50098, bank)
    p.run(0xBED6, 0xBED8)
    p.run(0xBEDA, 0xBEDC)
    p.run(0xBEE2, 0xBF06)
    p.data.update(enumerate(record, p.reg[4]))
    p.run(0xBF5C, 0xBF60)
    p.run(0xBF6C, 0xBF6E)
    # Slot 12's first segment starts at local 0x2000 under this reading.
    offset = p.lo + 0x2DE4 - 0x2000
    p.data.update(enumerate(p.image[offset:offset + 0x20], 0x2DE4))
    p.run(0xC0B8, 0xC0EA)
    p.run(0xC100, 0xC112)
    p.run(0xC480, 0xC494)


def map_rc(p: Slice, bank: int, record: bytes):
    """Slot 14's third view of the same plane, from the +0x10B0 record."""
    p.put(0x500B0, bank)
    p.run(0x10050, 0x10056)
    p.run(0x100FA, 0x10100)
    p.run(0x10102, 0x1014E)
    p.data.update(enumerate(record, p.reg[0]))
    p.run(0x10154, 0x1017C)

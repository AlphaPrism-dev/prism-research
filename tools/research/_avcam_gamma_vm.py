"""Private ARM/Thumb windows for the ILCE-6400 gamma replay.

Python provides the Unicorn memory and block hooks shared by the two experiments.
"""

from __future__ import annotations

from collections import Counter
import struct

import unicorn as uc
from unicorn import arm_const as arm

from tools.research.avcam_image import ORIL_BASE


# Page permissions are separate from the exact entry/exit and block checks.
# Only the image's code pages containing the following functions are executable.
TEXT = (
    (0x639400EC, 0x63940198), (0x63B4D584, 0x63B4D5D8), (0x63B4D624, 0x63B4D636),
    (0x63B8CF08, 0x63B8CF0E), (0x63B8CF38, 0x63B8CF7C),
    (0x63B91308, 0x63B91346), (0x63BA376C, 0x63BA37F2),
    (0x63BB1AE8, 0x63BB1AEE), (0x63BB2C30, 0x63BB2C96), (0x63BB2CAC, 0x63BB2CFC),
    (0x63BB3B80, 0x63BB3BF8), (0x63BB3E48, 0x63BB3E6E),
    (0x63BC270C, 0x63BC27DE), (0x63BC3808, 0x63BC3EC2),
    (0x63BC4148, 0x63BC41FA), (0x63BC46F2, 0x63BC46FC), (0x63BC47C4, 0x63BC4BEC),
    (0x63DBDCEE, 0x63DBDD66), (0x63DBED42, 0x63DBED86), (0x63DBF090, 0x63DBF1CA),
    (0x635D9B28, 0x635DA034),  # native division
    (0x638B7800, 0x638B781C), (0x639295B8, 0x639295E6), (0x639295EE, 0x63929604),
    (0x638A5AFC, 0x638A5B04), (0x638E12C4, 0x638E12F0),
    (0x638E14F4, 0x638E157A), (0x63D36EAC, 0x63D36EB8),
    (0x639219B4, 0x639219FA), (0x63921B90, 0x63921BA4),
    (0x639220B4, 0x639220C8), (0x63AB8098, 0x63AB82D8),  # ARM copy
    (0x63AB877C, 0x63AB8894), (0x63ACDB0C, 0x63ACDB52),
    (0x63B4D2C8, 0x63B4D2D2),
    (0x63B4D154, 0x63B4D1B6), (0x63B4DBFC, 0x63B4DC36),
    (0x63B7AAD0, 0x63B7AB64), (0x63B7CF70, 0x63B7CF7A),
    (0x63B7CFCC, 0x63B7D030), (0x63B7D0FC, 0x63B7D206),
    (0x63B7EA74, 0x63B7EAAC), (0x63B7EB84, 0x63B7EBB4),
    (0x63B7EC50, 0x63B7ED20), (0x63B82FAC, 0x63B8301A),
    (0x63B84152, 0x63B841C0), (0x63B854B8, 0x63B854CE),
    (0x63B87EA8, 0x63B88320), (0x63B8C5E4, 0x63B8C5F8),
    (0x63B8C694, 0x63B8C6B8), (0x63B8C6C8, 0x63B8C6D0),
    (0x63B8C7E4, 0x63B8C816), (0x63B8C85C, 0x63B8C8A2),
    (0x63B8CE5C, 0x63B8CE6C), (0x63B8CE74, 0x63B8CEF8), (0x63B8CF8C, 0x63B8CFD0),
    (0x63B8D106, 0x63B8D16E), (0x63B96E44, 0x63B96EF8),
    (0x63B914E4, 0x63B91506), (0x63B92D88, 0x63B92DF2),
    (0x63BA1AFC, 0x63BA1B20), (0x63BA1FE2, 0x63BA1FEA), (0x63DBA8C4, 0x63DBA980),
    (0x63B8CCA0, 0x63B8CCE2), (0x63B9BC6C, 0x63B9BD26),
    (0x63B9C040, 0x63B9C1EE), (0x63B9C724, 0x63B9C776),
    (0x63B9C7A8, 0x63B9C7C2), (0x63B9F80E, 0x63B9F846),
    (0x63BA80D8, 0x63BA811E), (0x63BA8158, 0x63BA81FA),
    (0x63BA8214, 0x63BA8292), (0x63BA82B0, 0x63BA82F4),
    (0x63BA82FC, 0x63BA8866), (0x63BA88B8, 0x63BA8B98),
    (0x63BA8BA8, 0x63BA8CBC), (0x63BA8D24, 0x63BA8E78),
    (0x63BA8E88, 0x63BA92C4), (0x63BA9334, 0x63BA9552),
    (0x63BA9564, 0x63BA95AC), (0x63BA95B4, 0x63BA98D6),
    (0x63BA9A16, 0x63BA9A78), (0x63BA9A90, 0x63BA9B00),
    (0x63BA9B08, 0x63BA9BBA), (0x63BB45B0, 0x63BB4604),
    (0x63BC8DD4, 0x63BC8ED0), (0x63BDD580, 0x63BDD832),
    (0x63BDEC24, 0x63BDEC72), (0x63CB9088, 0x63CB9096),
    (0x63CE7BC8, 0x63CE7BF8), (0x63CE7D4C, 0x63CE88D6),
    (0x63D23D22, 0x63D253EE), (0x63D26E90, 0x63D26E9C),
    (0x63D3D2BE, 0x63D3D932), (0x63DBA0D8, 0x63DBA0DC),
    (0x63BE0710, 0x63BE0716), (0x63BEAF30, 0x63BEAF40),
    (0x63BEAFB8, 0x63BEAFBE), (0x63D36F3C, 0x63D36F50), (0x63D36FEA, 0x63D36FF8),
    (0x63CBE090, 0x63CBE094), (0x63D3CF84, 0x63D3D164),
    (0x63D3DD12, 0x63D3DD22), (0x63D40FB4, 0x63D40FBA),
    (0x63DB52DA, 0x63DB5302), (0x63DB5760, 0x63DB5776),
    (0x63DB833E, 0x63DB8372), (0x63DB87F6, 0x63DB87F8),
    (0x63DB91F6, 0x63DB9276), (0x63DB92D0, 0x63DB92E2),
    (0x63DB97E8, 0x63DB982C), (0x63DB9CA2, 0x63DB9CE4),
    (0x63DBA076, 0x63DBA08E), (0x63DBA69E, 0x63DBA6F0),
    (0x63DBBA32, 0x63DBBB3A), (0x63DBBB3E, 0x63DBBB52),
    (0x63DBBB5C, 0x63DBBC16), (0x63DC6D74, 0x63DC6DA6),
    (0x63DC6DAA, 0x63DC6DBE), (0x63DC77C4, 0x63DC77E2),
    (0x63DC78D0, 0x63DC7914),
)
# Original read-only literal pools, numeric tables and GOT slots.
READ_ONLY = (
    (0x63E7EA58, 0x63E7EC3A), (0x64590384, 0x64590386),
    (0x63E3C990, 0x63E40728), (0x63E6ADEC, 0x63E6AE1C),
    (0x63E74600, 0x63E7CDC4), (0x63F7B33C, 0x63F7B494),
    (0x63F7AC00, 0x63F7B000), (0x64564888, 0x64564FE8),
    (0x64563B2C, 0x64563B30),
    (0x64577518, 0x64577978), (0x645A21E4, 0x645ACE98), (0x63BEA3F4, 0x63BEA460),
    (0x63B8D0A0, 0x63B8D0F4), (0x63B93718, 0x63B93728), (0x63B978F0, 0x63B97908), (0x63BA267C, 0x63BA2684),
    (0x63B88B90, 0x63B88BB0),
)
# Guest BSS only. Each run also confines writes to the declared outputs for that window.
BSS = (
    (0x6416E348, 0x64171112), (0x643334E8, 0x6433435A),
    (0x6434CA54, 0x6434CCF8), (0x64350F04, 0x643590B8),
    (0x643B6360, 0x643B63DA), (0x643D7418, 0x643D81FC),
    (0x643E050C, 0x643E0CC4), (0x643E3968, 0x643E5B34),
    (0x643E163C, 0x643E1B00), (0x643E5B34, 0x643E6224),
    (0x643E7204, 0x643E97FC), (0x643ED99C, 0x643EE954), (0x643ECA18, 0x643ECA68),
    (0x643F05C0, 0x643F1EF0), (0x643F1EF0, 0x643F24C4),
    (0x64407C40, 0x64408588), (0x6440AF64, 0x6440B108),
    (0x6441CA68, 0x6441CA70), (0x64425CA8, 0x64425CFA),
    (0x64429848, 0x64429EC3), (0x6442EC68, 0x6442FEB4),
    (0x6443E48A, 0x6443FBC4), (0x6448F9A8, 0x6448F9A9),
    (0x64490B59, 0x64490B5B), (0x6449AA46, 0x6449ABF6),
    (0x6449C7AA, 0x6449DF79), (0x6449E1B0, 0x6449E1B1), (0x6449E7E8, 0x6449E85D),
)
# One initialized data page contains a native, writable callback selection.
# It is never a host fixture. Only the original dispatch routine can change it.
CALLBACK = 0x64565134
SP, RETURN, REQUEST, FRAME = 0x10008000, 0x20000000, 0x11000000, 0x12000000
PRIVATE = ((SP - 4096, SP + 4096), (REQUEST, REQUEST + 0x5000), (FRAME, FRAME + 0x8000))
REGS = tuple(getattr(arm, f"UC_ARM_REG_R{i}") for i in range(13))
Regions = tuple[tuple[int, int], ...]


def check(label: str, actual, expected) -> None:
    if actual == expected:
        return
    if isinstance(actual, (tuple, list, bytes)) and isinstance(expected, (tuple, list, bytes)):
        for i, (a, b) in enumerate(zip(actual, expected)):
            if a != b:
                raise ValueError(f"{label} at {i}: got {a!r}, expected {b!r}")
        raise ValueError(f"{label} lengths {len(actual)} and {len(expected)}")
    raise ValueError(f"{label}: got {actual!r}, expected {expected!r}")


def pages(regions: Regions) -> set[int]:
    return {p for start, end in regions for p in range(start & ~4095, end, 4096)}


class Machine:
    """An isolated guest with no provision for handling services, faults or MMIO."""

    # A separate replay can declare additional windows without changing these defaults.
    text = TEXT
    bss = BSS

    def __init__(self, image: bytes, observe: bool):
        self.observe = observe
        self.cpu = cpu = uc.Uc(uc.UC_ARCH_ARM, uc.UC_MODE_THUMB)
        self.windows = Counter()
        self.blocks = Counter()
        self.reads = []
        self.writes = []
        self.outputs = ()
        self.name = ""
        self.code = {}
        for page in pages(self.text):
            self.code[page] = [(a, b) for a, b in self.text if a < page + 4096 and b > page]
        for page in pages(self.text + READ_ONLY):
            perm = uc.UC_PROT_READ | (uc.UC_PROT_EXEC if page in self.code else 0)
            cpu.mem_map(page, 4096, perm)
            cpu.mem_write(page, image[page - ORIL_BASE:page - ORIL_BASE + 4096])
        slot_page = CALLBACK & ~4095
        self.slot_page = image[slot_page - ORIL_BASE:slot_page - ORIL_BASE + 4096]
        cpu.mem_map(slot_page, 4096, uc.UC_PROT_READ)
        cpu.mem_write(slot_page, self.slot_page)
        self.ram = pages(self.bss + PRIVATE)
        self.readable = {}
        for page in self.ram:
            self.readable[page] = [(a, b) for a, b in self.bss + PRIVATE if a < page + 4096 and b > page]
        for page in self.ram:
            cpu.mem_map(page, 4096, uc.UC_PROT_READ | uc.UC_PROT_WRITE)
            if page >= ORIL_BASE and any(image[page - ORIL_BASE:page - ORIL_BASE + 4096]):
                raise ValueError(f"Expected a zero-filled BSS page at {page:#x}")
        if observe:
            cpu.hook_add(uc.UC_HOOK_BLOCK, self._block)
            cpu.hook_add(uc.UC_HOOK_MEM_READ | uc.UC_HOOK_MEM_WRITE, self._memory)

    def reset(self):
        self.cpu.mem_write(CALLBACK & ~4095, self.slot_page)
        for page in self.ram:
            self.cpu.mem_write(page, bytes(4096))

    def _block(self, cpu, pc, size, _):
        for start, end in self.code.get(pc & ~4095, ()):
            if start <= pc < pc + size <= end:
                self.blocks[pc] += 1
                return
        raise ValueError(f"{self.name} unexpected block {pc:#x}+{size:#x}")

    def _memory(self, cpu, kind, addr, size, value, _):
        if SP - 0x800 <= addr < addr + size <= SP + 0x3C8:
            return
        if SP - 4096 <= addr < SP + 4096:
            raise ValueError(f"{self.name} outside the private stack frame at {addr:#x}")
        if kind == uc.UC_MEM_READ:
            ranges = self.readable.get(addr & ~4095)
            if ranges is not None and not any(a <= addr < addr + size <= b for a, b in ranges):
                raise ValueError(f"{self.name} unexpected data read {addr:#x}+{size:#x}")
            self.reads.append((addr, size))
            return
        if not any(start <= addr < addr + size <= end for start, end in self.outputs):
            raise ValueError(f"{self.name} unexpected write {addr:#x}+{size:#x}")
        self.writes.append((addr, size, value & ((1 << (size * 8)) - 1)))

    def put(self, address: int, value: int, size: int = 4):
        self.seed(address, value.to_bytes(size, "little"))

    def seed(self, address: int, data: bytes):
        if not any(a <= address < address + len(data) <= b for a, b in PRIVATE + self.bss):
            raise ValueError(f"Invalid fixture address {address:#x}")
        self.cpu.mem_write(address, data)

    def read(self, address: int, size: int) -> bytes:
        return bytes(self.cpu.mem_read(address, size))

    def get(self, address: int, size: int = 4) -> int:
        return int.from_bytes(self.read(address, size), "little")

    def words(self, address: int, n: int) -> tuple[int, ...]:
        return struct.unpack(f"<{n}I", self.read(address, 4 * n))

    def stores(self, start: int, size: int) -> list:
        return [(a - start, n, v) for a, n, v in self.writes if start <= a < start + size]

    def run(self, name: str, entry: int, end: int, regs: dict[int, int],
            outputs: Regions = (), *, stack: dict[int, int] | None = None,
            depth: int = 0, limit: int = 40000, retain_frame: bool = False) -> tuple[int, ...]:
        """Run an independent window. Only the PQD argument tail reuses a saved frame."""
        if not 1 <= limit <= 40000:
            raise ValueError("Invalid instruction budget")
        self.name = name
        self.outputs = outputs
        self.reads.clear()
        self.writes.clear()
        self.blocks.clear()
        cpu = self.cpu
        if retain_frame:
            check("argument tail", (entry, regs, stack), (0x63DC6DAA, {}, None))
            check("saved frame", cpu.reg_read(arm.UC_ARM_REG_SP), SP - 24)
            initial = tuple(cpu.reg_read(reg) for reg in REGS)
        else:
            cpu.reg_write(arm.UC_ARM_REG_CPSR, 0x1F3)
            cpu.mem_write(SP - 0x800, b"\xA3" * 0xC00)
            for off, value in (stack or {}).items():
                self.put(SP + off, value)
            initial = tuple(regs.get(i, 0x51000000 + i) for i in range(len(REGS)))
            for reg, value in zip(REGS, initial):
                cpu.reg_write(reg, value)
            cpu.reg_write(arm.UC_ARM_REG_SP, SP)
            cpu.reg_write(arm.UC_ARM_REG_LR, RETURN | 1)
        router = (entry, end) == (0x63B8CF08, 0x63B8CF0E)
        if router:
            cpu.mem_protect(CALLBACK & ~4095, 4096, uc.UC_PROT_READ | uc.UC_PROT_WRITE)
        try:
            cpu.emu_start(entry | 1, end, count=limit)
        except uc.UcError as error:
            raise ValueError(f"{name} fault at {cpu.reg_read(arm.UC_ARM_REG_PC):#x}: {error}") from error
        finally:
            if router:
                cpu.mem_protect(CALLBACK & ~4095, 4096, uc.UC_PROT_READ)
        if router:
            page = self.read(CALLBACK & ~4095, 4096)
            off = CALLBACK & 4095
            check("callback directory neighbors", page[:off] + page[off + 4:],
                  self.slot_page[:off] + self.slot_page[off + 4:])
        check(name + " PC", cpu.reg_read(arm.UC_ARM_REG_PC), end)
        check(name + " stack", cpu.reg_read(arm.UC_ARM_REG_SP), SP - depth)
        result = tuple(cpu.reg_read(reg) for reg in REGS)
        if end == RETURN:
            check(name + " callee-saved", result[4:12], initial[4:12])
        self.windows[name] += 1
        return result

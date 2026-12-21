# /// script
# dependencies = ["unicorn==2.1.4"]
# ///
"""Compare the IIF0 model with the production Thumb routines in memory only."""
import argparse
from hashlib import sha256
from itertools import product
import json
import re
from pathlib import Path
from struct import pack, unpack
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_MEM_WRITE, UC_HOOK_CODE
from unicorn.arm_const import (UC_ARM_REG_FPEXC, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2,
                               UC_ARM_REG_R3, UC_ARM_REG_SP, UC_ARM_REG_PC, UC_ARM_REG_LR)
import stage2_iif0 as m
from stage1_windows import LOAD_ORDER
from verify_stage1_camhead import BASE, DIGEST, OBJ, SP, STOP


def verify(blob, captures=()):
    if sha256(blob).hexdigest() != DIGEST:
        raise ValueError("Expected ZV-E10 2.03 av-cam.bin")
    cpu = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
    cpu.reg_write(UC_ARM_REG_FPEXC, 1 << 30)
    cpu.mem_map(BASE, (len(blob)+4095) & ~4095)
    cpu.mem_write(BASE, blob)
    cpu.mem_map(OBJ, 0x4000)
    cpu.mem_map(m.BASE, 0x4000)
    writes, waits = [], []

    def record(uc, op, addr, size, value, data):
        writes.append((addr-m.BASE, size, value))

    def skip_wait(uc, addr, size, data):
        waits.append(uc.reg_read(UC_ARM_REG_R0))
        uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))

    cpu.hook_add(UC_HOOK_MEM_WRITE, record, begin=m.BASE, end=m.BASE+0x3fff)
    cpu.hook_add(UC_HOOK_CODE, skip_wait, begin=0x635df0b4, end=0x635df0b4)
    registers = (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3)

    def run(pc, args, expected=(), end=STOP):
        writes.clear()
        waits.clear()
        cpu.reg_write(UC_ARM_REG_LR, STOP | 1)
        cpu.reg_write(UC_ARM_REG_SP, SP)
        for reg, value in zip(registers, args):
            cpu.reg_write(reg, value)
        if len(args) > 4:
            cpu.mem_write(SP, pack("<" + "I"*(len(args)-4), *args[4:]))
        cpu.emu_start(pc | 1, end, count=1024)
        if cpu.reg_read(UC_ARM_REG_PC) != end or (end == STOP and cpu.reg_read(UC_ARM_REG_SP) != SP):
            raise RuntimeError(f"{pc:#x} failed to reach {end:#x}")
        if writes != [(off, 4, val) for off, val in expected]:
            raise ValueError(f"{pc:#x} wrote {writes}, expected {expected}")
        return cpu.reg_read(UC_ARM_REG_R0)

    # Exercise the upstream source used to test IIF0, including the native
    # order of the two half-field assignments and the separate stop method.
    pg = 0xfc0a3300
    cpu.mem_map(pg & ~4095, 4096)
    cpu.mem_write(OBJ+4, pack("<I", 0xfc000000))
    cpu.hook_add(UC_HOOK_MEM_WRITE, record, begin=pg, end=pg+31)
    for mode in range(6):
        cpu.mem_write(pg, bytes(32))
        control = mode << 20
        sequence = [(0, control | v) for v in (0, 128, 192, 224, 240, 241)]
        sequence.extend([(12, 4 << 16), (12, 4 << 16), (16, 28 << 16),
                         (8, 1 << 16), (8, 1 << 16), (16, 0x1c001c)])
        sequence.extend((off, 4095 << 16) for off in (20, 24, 28) for _ in range(2))
        run(0x63d2422a, [OBJ, mode], [(pg-m.BASE+off, v) for off, v in sequence])
        run(0x63d2436a, [OBJ], [(pg-m.BASE, control | v) for v in (113, 49, 17, 1, 0)])
    cpu.mem_write(OBJ, bytes(0x14))
    print("IFMT pattern source: 6 native starts and stops")

    prefix = 0x63d00000
    patterns = [0, 0xffffffff, 0xa55ac33c] + [1 << bit for bit in range(32)]
    for pc, (off, shifts) in m.STORE.items():
        for i, value in product(range(len(shifts)), patterns):
            args = [0]*len(shifts)
            args[i] = value
            run(prefix+pc, [m.BASE, *args], [(off, (value << shifts[i]) & 0xffffffff)])
        run(prefix+pc, [m.BASE]+[0xffffffff]*len(shifts),
            [(off, -sum(1 << bit for bit in shifts) & 0xffffffff)])
    for value in patterns:
        for pc, (off, bit, width) in m.UPDATE.items():
            old = value ^ 0xffffffff
            mask = ((1 << width)-1) << bit
            cpu.mem_write(m.BASE+off, pack("<I", old))
            run(prefix+pc, [m.BASE, value], [(off, (old & ~mask) | ((value << bit) & mask))])
        for pc, (off, bit, width) in m.READ.items():
            cpu.mem_write(m.BASE+off, pack("<I", value))
            if run(prefix+pc, [m.BASE]) != (value >> bit) & ((1 << width)-1):
                raise ValueError(f"{pc:#x} scalar read")
        for pc, off in m.PAIR.items():
            cpu.mem_write(m.BASE+off, pack("<I", value))
            cpu.mem_write(OBJ, b"\xff"*8)
            run(prefix+pc, [m.BASE, OBJ, OBJ+4])
            if unpack("<II", cpu.mem_read(OBJ, 8)) != m.pair(value):
                raise ValueError(f"{pc:#x} pair read")
    print("IIF0 stores, updates, scalar and pair reads passed",
          len(m.STORE), len(m.UPDATE), len(m.READ), len(m.PAIR))

    def setup(mode, active=0, a4=0, a6=0):
        cpu.mem_write(OBJ, bytes(512))
        cpu.mem_write(OBJ+4, pack("<I", m.BASE))
        cpu.mem_write(OBJ+0x90, pack("<I", mode))
        cpu.mem_write(OBJ+0x98, bytes([active]))
        cpu.mem_write(OBJ+0xa4, bytes([a4, 0, a6]))

    for mode in (0, 1):
        setup(mode)
        run(0x637767c0, [OBJ], m.start(mode))
        if cpu.mem_read(OBJ+0x98, 1) != b"\x01":
            raise ValueError("start failed to set active")
    count = 0
    for active, mode, a4, status, old, a6 in product(
            (0,1), (0,1), (0,1), (0,2), (0xaaaa5555,0x5555aaaa), range(256)):
        setup(mode, active, a4, a6)
        cpu.mem_write(m.BASE+0x74, pack("<I", status))
        cpu.mem_write(m.BASE+0x208, pack("<I", old))
        run(0x6377684c, [OBJ], m.stop_request(active, mode, a4, a6, old))
        if waits != ([1] if active and mode and a4 and status else []):
            raise ValueError("unexpected wait call")
        count += 1
    for mode, a6 in product((0,1), range(256)):
        setup(mode, a6=a6)
        run(0x637768fc, [OBJ], m.disable_prefix(mode, a6), end=0x6377694a)
    print(f"2 starts, {count} stop requests and 512 disable prefixes passed")

    for value, enabled in product([0, 1, 63, 64, 127, 128, 255, 256, 0xffffffff], (0, 1)):
        setup(0)
        expected, offset, cached = m.parameter_mode(value, enabled)
        run(0x63d0f5b2, [OBJ, value, enabled], expected)
        if unpack("<I", cpu.mem_read(OBJ+offset, 4))[0] != cached:
            raise ValueError("incorrect IIF0 cached parameter")
    for selector in (0, 1):
        block = (2 + selector) << 12
        for value in patterns:
            byte_c, byte_d, byte_e = (value & 255, (value >> 8) & 255, (value >> 16) & 255)
            h10, h12 = value & 65535, (value >> 16) & 65535
            old160 = value ^ 0xffffffff
            cpu.mem_write(OBJ, pack("<I8xBBBxHH", selector, byte_c, byte_d, byte_e, h10, h12))
            cpu.mem_write(m.BASE+block+0x160, pack("<I", old160))
            expected = m.mif_mode(selector, byte_c, byte_d, byte_e, h10, h12, old160)
            run(0x637a86c8, [0, OBJ], [(block+off, val) for off, val in expected])
            for address in (0x637a8678, 0x637a86a0):
                off = 0 if address == 0x637a8678 else 0x130
                run(address, [0, value, selector], [(block+off, value)])
    print("18 IIF0 parameter cases and 210 MIF2/MIF3 selector and mode cases passed")

    def replay_stream(words):
        writes = m.stream_writes(words)
        setup(0)
        descriptor, options = OBJ + 0x200, OBJ + 0x800
        cpu.mem_write(descriptor, pack("<34I", *words))
        cpu.mem_write(options, bytes(12))
        run(0x6377ec90, [m.BASE, descriptor], writes[:15])
        run(0x6377f1e4, [m.BASE, descriptor], writes[15:])
        run(0x63776b24, [OBJ, descriptor, options, 0], writes, end=0x63776b96)
        return dict(writes)

    replay_stream(tuple(0xcafe0000 + i for i in range(34)))
    profiles = {route: replay_stream(unpack("<34I", blob[pc-BASE:pc-BASE+136]))
                for route, pc in m.PREVIEW_PROFILES.items()}
    print("Both stream writers passed with tagged words and both preview profiles")

    for key, subkey in product(range(256), (0, 1, 2, 10, 26, 0xffffffff)):
        cpu.mem_write(OBJ, pack("<III", key, 0, subkey))
        if run(0x6377f690, [OBJ]) != m.MODE_RECORD.get((key, subkey), 0):
            raise ValueError(f"incorrect mode record for {key:#x}/{subkey:#x}")
    for (key, subkey), address in m.MODE_RECORD.items():
        cpu.mem_write(OBJ, pack("<III", key, 0, subkey))
        descriptor = OBJ + 0xc00
        cpu.mem_write(descriptor, b"\xff"*0x600)
        if run(0x63d0a214, [OBJ, descriptor]) != 1:
            raise ValueError("descriptor builder rejected a known mode")
        start = address - BASE + m.STREAM_OFFSET
        if cpu.mem_read(descriptor, 0x438) != blob[start:start+0x438]:
            raise ValueError(f"descriptor copy mismatch for {key:#x}/{subkey:#x}")
        replay_stream(unpack("<34I", blob[start:start+136]))
    print("1536 mode selections and all 30 accepted stream descriptors passed")

    records = sorted(set(m.MODE_RECORD.values()))
    pad_records = 0
    for address in records:
        start = address - BASE + m.STREAM_OFFSET
        iif = dict(m.stream_writes(unpack("<34I", blob[start:start+136])))
        head = dict(zip(LOAD_ORDER, unpack("<21I", blob[start+136:start+220]), strict=True))
        if head[0x420] != iif[0x420] + 3:
            raise ValueError(f"{address:#x}: CamHead raster span differs")
        if iif[0x468] & 1:
            pad_records += 1
            if (iif[0x46c] & 0x3fff) != (head[0x45c] >> 16) & 0x3fff:
                raise ValueError(f"{address:#x}: IIF0 padding and CamHead correction endpoints differ")
    print(f"{len(records)} mode records share the three-row span delta, "
          f"{pad_records} share the enabled padding and correction endpoint")

    for capture in captures:
        report = json.loads((capture / "report.json").read_text(encoding="utf-8"))
        log = report["runs"]["iif0-monitor"]
        if report.get("error") or not re.search(r"^IIF0_TRACE frames=[1-9]", log, re.M):
            raise ValueError(f"{capture}: incomplete preview trace")
        snapshot = re.findall(r"^IIF0_SNAPSHOT (.+)$", log, re.M)
        observed = {int(addr, 16)-m.BASE: int(value, 16)
                    for addr, value in re.findall(r"([0-9a-f]{8})=([0-9a-f]{8})", " ".join(snapshot))}
        expected = profiles[report["iif0_preview"]]
        different = {hex(off): (hex(value), hex(observed.get(off, 0)))
                     for off, value in expected.items() if observed.get(off, 0) != value}
        if different:
            raise ValueError(f"{capture}: profile differs at {different}")
        print(f"{capture.name}: 34 programmed words match camera readback")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("firmware", type=Path)
    parser.add_argument("--captures", nargs="+", type=Path, default=())
    args = parser.parse_args()
    verify(args.firmware.read_bytes(), args.captures)

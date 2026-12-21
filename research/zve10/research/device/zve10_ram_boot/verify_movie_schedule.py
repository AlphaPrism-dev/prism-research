"""Offline Thumb replay of av-cam 2.03 EE submission and resource retirement."""
import hashlib
from pathlib import Path
import struct

from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_CODE, UC_HOOK_MEM_WRITE
from unicorn.arm_const import UC_ARM_REG_PC, UC_ARM_REG_LR, UC_ARM_REG_SP, UC_ARM_REG_R0

BASE = 0x635C6000
CORE, SUB, RAM_END = 0x100000, 0x101000, 0x110000
IIF, SECOND, AIF = 0xF3120000, 0xF3220000, 0xF3102380
RETURN = RAM_END - 4
SLOT, IRQ, CALLBACK = 0x102000, 0x103000, 0x104000


def verify():
    data = (Path(__file__).resolve().parents[3] / ".local/dumps/av-cam.bin").read_bytes()
    if hashlib.sha256(data).hexdigest() != "bc6cba98c1ce5ef9c7692b9701ed855c25958d285a646ef90dc3fdf398f5c4fa":
        raise ValueError("Expected ZV-E10 av-cam 2.03")
    u = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
    u.mem_map(BASE, (len(data) + 4095) & ~4095)
    u.mem_write(BASE, data)
    u.mem_map(CORE, RAM_END - CORE)
    for addr in (IIF, SECOND, AIF & ~4095):
        u.mem_map(addr, 4096)

    def put(addr, value):
        u.mem_write(addr, struct.pack("<I", value))

    def get(addr):
        return int.from_bytes(u.mem_read(addr, 4), "little")

    def byte(addr, value):
        u.mem_write(addr, bytes([value]))

    events = []
    # Stand-ins for OS region, EE preamble, notification sinks and misuse logger.
    hooks = {0x635DF208: None, 0x635DF224: None, 0x63778304: None,
             0x6396F8C4: "unclaimed", CALLBACK: "client",
             CALLBACK+4: "detach"}

    def code(cpu, pc, size, context):
        if pc in hooks:
            if hooks[pc]:
                events.append(hooks[pc])
            cpu.reg_write(UC_ARM_REG_R0, 0)
            cpu.reg_write(UC_ARM_REG_PC, cpu.reg_read(UC_ARM_REG_LR))

    def write(cpu, access, addr, size, value, context):
        events.append((addr, value))

    u.hook_add(UC_HOOK_CODE, code)
    u.hook_add(UC_HOOK_MEM_WRITE, write, begin=0xF0000000, end=0xFFFFFFFF)

    def run(entry, *args):
        events.clear()
        u.reg_write(UC_ARM_REG_SP, RAM_END - 0x100)
        u.reg_write(UC_ARM_REG_LR, RETURN | 1)
        for i in range(4):
            u.reg_write(UC_ARM_REG_R0+i, args[i] if i < len(args) else 0)
        u.emu_start(entry | 1, RETURN, count=3000)
        assert u.reg_read(UC_ARM_REG_PC) == RETURN
        return u.reg_read(UC_ARM_REG_R0)

    for obj, vt, bank in [(CORE, 0x64587098, IIF), (SUB, 0x64587100, SECOND)]:
        put(obj, vt)
        put(obj+4, obj+0x200)
        put(obj+0x200, 0x645875C0)
        put(obj+0x204, bank)
        byte(obj+0x298, 1)
    put(CORE+0x1B8, SUB)
    start = get(get(CORE)+12)
    for pending in (0, 1, 0x10000, 0x10001):
        for bof in (0, 1):
            put(SECOND+0x410, pending)
            put(SECOND+0x47C, bof)
            put(IIF+0x410, 0)
            status = run(start, CORE)
            expected = [(SECOND+0x47C, 0)] if bof else []
            expected += [(SECOND+0x410, 1), (SECOND+0x310, 1)]
            error = 0x208 if pending & 1 else 0x20A if bof else 0
            if not error:
                expected += [(IIF+0x410, 1), (IIF+0x310, 1)]
            assert status == (error | 0x8000 if error else 0) and events == expected, (status, events)
    print("PASS split controller order and 8 BOF/pending/active combinations")

    put(CORE, 0x64586F18)
    put(CORE+0x48, IRQ)
    put(IRQ, IRQ+0x100)
    put(IRQ+0x10C, CALLBACK+5)
    put(CORE+0x4C, SLOT)
    # Synthetic control bank, real CamAif channel 9 initialization and table lookup.
    bank = 0xF3121000
    u.mem_map(bank, 4096)
    put(SLOT, 0x64587278)
    run(0x63D0A8E0, SLOT, bank, 9, 0)
    assert (get(SLOT+0x1C), get(SLOT+0x24), get(SLOT+0x2C)) == (0x8000, 8, 0x2400)
    first, second = get(0x6463E628), get(0x6463C0B4)
    enable = [(bank+8, 8), (bank, 8)]
    disable = [(bank+4, 8), (bank+12, 8)]
    byte(CORE+0x2A6, 1)

    def claim():
        return run(0x63D081D4, CORE, 1)

    def check_owned(owned):
        assert get(CORE+0x28) == (SLOT if owned else 0)
        assert get(CORE+0x7C) == (0x8000 if owned else 0)
        assert u.mem_read(SLOT+8, 1)[0] == int(owned)

    def start_frame(busy):
        put(AIF, busy)
        put(IIF+0x410, 0)
        assert run(get(get(CORE)+12), CORE) == 0
        expected = ([] if busy else [(AIF, 1)]) + [(IIF+0x410, 257), (IIF+0x310, 257)]
        assert events == expected, events

    for policy in ("reuse", "forced gap", "deferred gap"):
        assert claim() == 0 and events == enable
        for _ in range(32):
            check_owned(True)
            start_frame(0)
            # Inject completed hardware status before teardown. No timing simulation.
            put(AIF, 0)
            run(0x63D08A6C, CORE, CALLBACK+1, CALLBACK+1)
            run(first, CORE)
            assert events == ["detach", "client"] and get(CORE+0x90) == 1
            assert get(CORE+0x80) == get(CORE+0x84) == 0 and get(CORE+0x88) == CALLBACK+1
            if policy == "forced gap":
                run(0x63D08610, CORE, 1)
                assert events == disable
                check_owned(False)
            if policy != "deferred gap":
                assert claim() == 0 and events == (enable if policy == "forced gap" else [])
                assert get(CORE+0x90) == 0
            run(second, CORE)
            assert events == (disable if policy == "deferred gap" else []) + ["client"], events
            check_owned(policy != "deferred gap")
            run(second, CORE)
            assert events == [] and get(CORE+0x88) == 0
            if policy == "deferred gap":
                assert claim() == 0 and events == enable
        start_frame(1)
        put(AIF, 0)
        run(0x63D08610, CORE, 1)
        check_owned(False)
        print(f"PASS {policy}: 32 transitions and busy AIF control")

    assert claim() == 0
    run(first, CORE)
    assert run(0x63D0FE88, SLOT) == 0  # competing claim before release
    run(second, CORE)
    check_owned(False)
    assert run(0x63D0FE88, SLOT) == 1  # competing claim during gap
    # Trace the actual Sequence_Common callback pair. The sink is a queued message.
    hooks[0x63957490] = "publish"
    for literal in (0x63945D78, 0x6394986C):
        assert get(0x64638120+get(literal)) == 0x63931F91
    early = (get(0x63930848)+0x639305EA) & 0xFFFFFFFF
    late = (get(0x63930844)+0x639305DE) & 0xFFFFFFFF
    assert (early, late) == (0x6392F809, 0x6392F955)
    byte(0x6451F97C, 0)
    byte(0x6451F97A, 0)
    packet = bytes(range(1, 13))
    u.mem_write(0x643D7A3C, packet)
    byte(0x646274BC, 42)
    run(0x63D08A6C, CORE, late, early)
    run(first, CORE)
    assert u.mem_read(0x643D79D0, 12) == packet and u.mem_read(0x646274BD, 1)[0] == 42
    u.mem_write(0x643D7A3C, bytes(12))
    byte(0x646274BC, 0)
    run(second, CORE)
    assert events == ["publish"] and u.mem_read(0x644B8FE8, 2) == packet[:2]
    assert u.mem_read(0x646274DE, 1)[0] == 42
    print("PASS common sequence callback snapshot survives changed input")
    assert claim() == 0x2401 and get(CORE+0x28) == 0 and get(CORE+0x7C) == 0
    print("PASS competing claim blocks reacquisition with 0x2401")


if __name__ == "__main__":
    verify()

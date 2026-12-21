"""Offline av-cam 2.03 CamV timer and HS-drive dispatch replay."""
from hashlib import sha256
from pathlib import Path

from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_CODE, UC_HOOK_MEM_WRITE
from unicorn.arm_const import UC_ARM_REG_PC, UC_ARM_REG_LR, UC_ARM_REG_SP, UC_ARM_REG_R0

BASE, RAM, END = 0x635C6000, 0x100000, 0x11FF00
CTX, CLOCK, HS, CFG = 0x643D8528, RAM, RAM+0x100, RAM+0x200
SEQ, CORE, IIF, NODE = RAM+0x1000, RAM+0x3000, RAM+0x4000, RAM+0x5000
TIMER, BANK = 0xF3C30000, 0xF3120000


def verify():
    blob = (Path(__file__).resolve().parents[3] / ".local/dumps/av-cam.bin").read_bytes()
    if sha256(blob).hexdigest() != "bc6cba98c1ce5ef9c7692b9701ed855c25958d285a646ef90dc3fdf398f5c4fa":
        raise ValueError("Expected ZV-E10 av-cam 2.03")
    u = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
    u.mem_map(BASE, (len(blob)+4095) & ~4095)
    u.mem_write(BASE, blob)
    u.mem_map(RAM, 0x20000)
    for region in (TIMER, BANK):
        u.mem_map(region, 4096)

    def put(p, v):
        u.mem_write(p, v.to_bytes(4, "little"))

    def get(p):
        return int.from_bytes(u.mem_read(p, 4), "little")

    def byte(p, v):
        u.mem_write(p, bytes([v]))

    def reg(i):
        return u.reg_read(UC_ARM_REG_R0+i)

    writes, messages, waits = [], [], []
    # External services, unrelated notifications and synthetic controller lookup.
    stubs = {0x6396E830: 0, 0x6392293C: 0, 0x635DF1B0: 0, 0x635DF194: 0,
             0x635DF1CC: 0, 0x6396F8C4: 0, 0x6394ED48: 0, 0x639203B4: 1,
             0x63931548: 0, 0x63771778: CORE, 0x63778304: 0,
             0x635DF208: 0, 0x635DF224: 0, 0x63D8FB9A: 0, 0x63D7421A: 0,
             0x63D90C46: 1}

    def code(cpu, pc, size, context):
        if pc == 0x6396E830:
            messages.append((get(reg(1)+8), reg(2)))
        if pc == 0x635DF1CC:
            waits.append((reg(0), reg(1)))
        if pc in stubs:
            cpu.reg_write(UC_ARM_REG_R0, stubs[pc])
            cpu.reg_write(UC_ARM_REG_PC, cpu.reg_read(UC_ARM_REG_LR))

    def write(cpu, access, addr, size, value, context):
        writes.append((addr, value))

    u.hook_add(UC_HOOK_CODE, code)
    u.hook_add(UC_HOOK_MEM_WRITE, write, begin=0xF0000000, end=0xFFFFFFFF)

    def execute(start, stop=END, **args):
        u.reg_write(UC_ARM_REG_SP, END-0x800)
        u.reg_write(UC_ARM_REG_LR, END | 1)
        for k, value in args.items():
            u.reg_write(UC_ARM_REG_R0+int(k[1:]), value)
        try:
            u.emu_start(start | 1, stop, count=10000)
        except Exception:
            print(hex(u.reg_read(UC_ARM_REG_PC)),hex(start))
            raise
        assert u.reg_read(UC_ARM_REG_PC) == stop

    for ctx in (CTX, 0x643D85EC):
        put(ctx+4, CLOCK)
        put(ctx+0x28, HS)
        put(ctx+0xC, CFG)
    put(CLOCK, 17)
    put(0x643D88C8, RAM+0x6000)
    put(0x64263C08+28, 1)  # channel 1 maps to compare 1
    put(CFG+0x9C, 0)
    assert get(0x645D1874) == 8
    for rate, period in enumerate((33367, 40000, 41708)):
        execute(0x63922120, r0=rate, r1=CLOCK+28, r2=CLOCK+36, r3=CLOCK+40)
        assert get(CLOCK+40) == period
        put(END-0x800+4, 2)
        execute(0x63922656, 0x6392267C, r4=CLOCK)
        assert get(CLOCK+48) == period//8
        for n in (4, 8):
            messages.clear()
            writes.clear()
            put(0x645D1874, n)
            put(0x645D1880, 0)
            put(0x643D84FC, 1)
            byte(RAM+0x9F61, 0)
            origin = 0xFFFFF000
            execute(0x63951B54, 0x63951B8C, r5=origin, r6=get(0x63951EC0))
            for i in range(1, n):
                target = (origin+i*(8//n)*(period//8)) & 0xFFFFFFFF
                assert writes[-2:] == [(TIMER+0x11C, target), (TIMER+0x118, 1)], writes
                execute(0x639525B4, r0=target)
            roots = [arg for fn, arg in messages if fn == 0x63950FD1]
            assert roots == [17*256+2, 17*256+3], messages
            print(f"PASS period {period}, N={n}, HS3 at +{6*(period//8)} ticks")

    # Seed one queue node with Sony's actual movie delegate constructor.
    put(CORE, 0x64586F18)
    put(CORE+4, IIF)
    put(IIF, 0x645875C0)
    put(IIF+4, BANK)
    byte(IIF+0x98, 1)
    byte(SEQ+0xE9C, 1)
    put(SEQ+0x5AC, SEQ+0x100)
    put(SEQ+0x104, 1)
    for phase in range(4):
        execute(0x63926A00, r0=0x643D6BD4+16*phase)
    q = 0x643D6C04
    for literal in (0x63942124, 0x63945D78, 0x6394986C):
        assert get(0x64638120+get(literal)) == 0x63931F91
    for timeout, active in ((0, 0), (1, 0), (0, 0x10000)):
        stubs[0x635DF1CC] = timeout
        put(q, NODE)
        put(q+4, NODE)
        put(q+8, 1)
        put(NODE, q)
        put(NODE+4, q)
        execute(0x63D90050, r0=NODE+8, r1=get(0x6463FFDC))
        put(NODE+8+0x14, SEQ)
        put(BANK+0x410, active)
        writes.clear()
        waits.clear()
        for phase in (1, 3, 3):
            byte(HS+1, phase)
            execute(0x63950FD0, 0x635CE2A4, r0=17*256+phase)
            if phase == 1:
                assert not writes and get(q) == NODE
            else:
                assert writes == [(BANK+0x410, 1), (BANK+0x310, 1)] and get(q) == q
        assert waits == [(0x1A, 0x1000)]*2
        assert writes == [(BANK+0x410, 1), (BANK+0x310, 1)], writes
        assert get(q) == q
        print(f"PASS one HS3 callback, wait result {timeout}, active={bool(active)}, no duplicate request")


if __name__ == "__main__":
    verify()

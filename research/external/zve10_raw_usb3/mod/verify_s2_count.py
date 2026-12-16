"""Offline CaptureManager S2 / EndRawSequence ordering, ZV-E10 2.03."""
import struct
from pathlib import Path
from hashlib import sha256
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_CODE
from unicorn.arm_const import *

fw = Path('.local/dumps/av-cam.bin').read_bytes()
assert sha256(fw).hexdigest() == 'bc6cba98c1ce5ef9c7692b9701ed855c25958d285a646ef90dc3fdf398f5c4fa'
ctx, manager, gate, stack = 0x63010000, 0x643b2d9c, 0x643b4734, 0x63030000
r = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
r.mem_map(0x63000000, 0x2000000)
r.mem_write(0x635c6000, fw)

def word(p):
    return int.from_bytes(r.mem_read(p, 4), 'little')

def put(p, n):
    r.mem_write(p, struct.pack('<I', n))

def service(cpu, pc, size, _):
    if pc == 0x63d8c09e:
        assert cpu.reg_read(UC_ARM_REG_R1) == 16
        packet = struct.unpack('<4I', cpu.mem_read(cpu.reg_read(UC_ARM_REG_R0), 16))
        records.append((phase, word(gate), packet))
    elif pc == 0x638dae40:
        callbacks.append(cpu.reg_read(UC_ARM_REG_R0))
        return
    elif pc == 0x638dae74:
        # Omit device housekeeping between gate calculation and its use.
        cpu.reg_write(UC_ARM_REG_PC, 0x638daec9)
        return
    elif pc not in (0x638dcb10, 0x63d94468, 0x638cc5bc):
        return
    cpu.reg_write(UC_ARM_REG_R0, ctx if pc == 0x638dcb10 else 0)
    cpu.reg_write(UC_ARM_REG_PC, cpu.reg_read(UC_ARM_REG_LR))

r.hook_add(UC_HOOK_CODE, service)

def run(start, stop):
    r.reg_write(UC_ARM_REG_SP, stack)
    r.ctl_flush_tb()
    r.emu_start(start | 1, stop, count=4000)
    assert r.reg_read(UC_ARM_REG_PC) == stop, hex(r.reg_read(UC_ARM_REG_PC))

def trial(n, pending, limit=0):
    global phase, records, callbacks
    records, callbacks = [], []
    r.mem_write(gate, bytes(124))
    r.mem_write(manager, bytes(64))
    put(manager, 77)
    put(ctx+0x38+0x80, limit)
    put(ctx+0x38+0x90, 1)  # synthetic capture type
    put(ctx+0x38+0x94, 0)
    put(ctx+0x683c, limit)
    phase = 'start'
    r.reg_write(UC_ARM_REG_R6, ctx)
    run(0x638dba72, 0x638dba98)
    assert word(gate) == 0x10001
    assert word(manager+0x14) == (3 if not limit else 0)
    def finish(i):
        global phase
        phase = 'endRaw'
        r.reg_write(UC_ARM_REG_R4, i)
        r.reg_write(UC_ARM_REG_R5, ctx)
        r.reg_write(UC_ARM_REG_R6, 0)
        run(0x638dbefc, 0x638dc032)
    for i in range(n):
        run(0x638db8f8, 0x638db902)
        r.reg_write(UC_ARM_REG_R4, ctx)
        r.reg_write(UC_ARM_REG_R3, manager)
        r.reg_write(UC_ARM_REG_R0, word(manager+0x24))
        run(0x638dc170, 0x638dc22a)
        assert word(manager+0x1c) == i+1
        if i < n-pending:
            finish(i)
            if not limit:
                assert not callbacks and word(gate+4) == i
                assert word(gate+16) == 0x63d79927
    assert word(gate) == ((pending+1)<<16)+1
    phase = 'captureEnd'
    run(0x638db0ee, 0x638db0f6)
    assert word(gate) == pending<<16
    for i in range(n-pending, n):
        assert not records
        finish(i)
    assert word(gate) == 0
    assert callbacks == [n-1]
    event = 'endRaw' if pending or limit else 'captureEnd'
    assert records == [(event, 0x20001 if limit else 0, (0x10070004,77,0xf000,n))], records
    print(f'type=1 limit={limit} frames={n} pending={pending} callback={callbacks} notify={records}')

def check_end_message():
    # Skip allocator, queue transport and unrelated message fields.
    msg = ctx+0x8000
    r.reg_write(UC_ARM_REG_R0, msg)
    run(0x638cda9a, 0x638cdab0)
    assert word(msg) == 0x30120002
    r.reg_write(UC_ARM_REG_R4, msg)
    run(0x639196ca, 0x6391996e)
    assert word(stack+0x74) == 0x101
    r.reg_write(UC_ARM_REG_R1, stack+0x74)
    r.reg_write(UC_ARM_REG_R0, ctx)
    run(0x63918388, 0x6391a9b4)
    run(0x6391a9be, 0x6391a9ca)
    assert r.reg_read(UC_ARM_REG_R1) == 0x638db0ad
    print('0x3012 -> 0x101 -> CaptureEnd callback selection passed')

if __name__ == '__main__':
    check_end_message()
    for count in (1,11,110):
        for remaining in range(min(count, 2)+1):
            trial(count, remaining)
    trial(1,0,1)

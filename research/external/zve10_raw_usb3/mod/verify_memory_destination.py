"""Offline ZV-E10 2.03 memory destination checks. Run from pmca-re."""
import struct
from pathlib import Path
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_CODE
from unicorn.arm_const import (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2,
                               UC_ARM_REG_R4, UC_ARM_REG_R5, UC_ARM_REG_R7,
                               UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_SP)
import verify_distinct_ids as h


def memory():
    b = Path('.local/dumps/camera_2025/usr/usr/lib/libmpr.so').read_bytes()
    u = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
    u.mem_map(0x400000, 0x200000)
    u.mem_write(0x400000, b[0x400000:0x600000])
    base = 0x30000000
    u.mem_map(base, 0x10000)
    u.mem_write(base+8, struct.pack('<I', base+256))
    def log(cpu, pc, size, unused):
        assert cpu.reg_read(UC_ARM_REG_R1) == 0xa2a8c2
        cpu.reg_write(UC_ARM_REG_PC, cpu.reg_read(UC_ARM_REG_LR))
    u.hook_add(UC_HOOK_CODE, log, begin=0x44fe34, end=0x44fe34)
    for slot in (0xa3b208, 0xa3b6e8, 0xa3fb10):
        entry, builder = struct.unpack_from('<II', b, slot)
        assert (entry, builder) == (0x4957e3, 0x4957d5)
        for tag in (0, 0x20000000):
            u.mem_write(base+256+0x24, struct.pack('<I', tag))
            for reg, val in [(UC_ARM_REG_R0, base), (UC_ARM_REG_R1, 0xdead0000),
                             (UC_ARM_REG_R2, 0xbeef0000), (UC_ARM_REG_SP, base+0xf000),
                             (UC_ARM_REG_LR, base+0x1001)]:
                u.reg_write(reg, val)
            u.emu_start(entry, base+0x1000, count=300)
            assert u.reg_read(UC_ARM_REG_PC) == base+0x1000
            rc = u.reg_read(UC_ARM_REG_R0)
            print('WriteDcfMemory', hex(slot), hex(tag), hex(rc))
            assert rc != 0


def pseudo(offset):
    h.u.mem_write(h.m, bytes(0x40000))
    h.msgs, h.data, h.trace, h.err = {}, {}, [], 0
    for p, x in [(h.rec+0x18,h.q),(h.q,h.q+0x100),(h.q+0x10c,h.post+1),
                 (h.frame+4+offset,0x4000),(h.frame+4+0x2c,123)]:
        h.put(p,x)
    h.msgs[h.desc] = (0,0,{0x10000003:b'info'})
    h.msgs[h.buf] = (0,0,{0x1000:struct.pack('<I',42)})
    for reg, x in [(UC_ARM_REG_R0,0),(UC_ARM_REG_R4,h.desc),(UC_ARM_REG_R5,h.rec),
                   (UC_ARM_REG_R7,h.frame),(UC_ARM_REG_SP,h.frame-0x100)]:
        h.u.reg_write(reg,x)
    # After successful PreWriteStill, stop before manager cleanup.
    h.execute(0xa1ddf0,0xa1dede)
    [(target, cmd, kv)] = h.trace
    assert (target,cmd) == (0x3500,0x10000004)
    assert kv.pop(0x100f) == bytes(h.u.mem_read(h.frame+4,52))
    fields = {k:int.from_bytes(v,'little') for k,v in kv.items()}
    print('Pseudo media',hex(offset),{hex(k):hex(v) for k,v in fields.items()})
    assert fields == {0x1001:0,0x1002:42,0x10000012:0x100}


if __name__ == '__main__':
    def scalar(cpu, pc, size, unused):
        cpu.reg_write(UC_ARM_REG_R0, h.word(cpu.reg_read(UC_ARM_REG_R0)))
        cpu.reg_write(UC_ARM_REG_PC, cpu.reg_read(UC_ARM_REG_LR))
    h.u.hook_add(UC_HOOK_CODE, scalar, begin=0x1096e8, end=0x1096e8)
    memory()
    pseudo(4)
    pseudo(0x10)

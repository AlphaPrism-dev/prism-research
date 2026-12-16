"""Local WriteStill retirement, fw 2.03. Synthetic port, allocator and pool RPC."""
import verify_distinct_ids as h
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import (UC_ARM_REG_R0, UC_ARM_REG_R4, UC_ARM_REG_R5,
                               UC_ARM_REG_R7, UC_ARM_REG_R9, UC_ARM_REG_SP,
                               UC_ARM_REG_PC, UC_ARM_REG_LR)

u, put, word = h.u, h.put, h.word
rec, port, frame = h.rec, h.port, h.frame
saved = h.m + 0x11000
live = set()


def allocation(cpu, pc, size, unused):
    arg = cpu.reg_read(UC_ARM_REG_R0)
    if pc == 0x10dff0:
        assert arg == 52 and not live
        live.add(saved)
        cpu.reg_write(UC_ARM_REG_R0, saved)
    else:
        assert arg == saved
        live.remove(arg)
    cpu.reg_write(UC_ARM_REG_PC, cpu.reg_read(UC_ARM_REG_LR))


for entry in (0x10dff0, 0x10c0d8):
    u.hook_add(UC_HOOK_CODE, allocation, begin=entry, end=entry)


def run(start, stop):
    u.reg_write(UC_ARM_REG_SP, frame - 0x100)
    u.reg_write(UC_ARM_REG_R7, frame)
    u.reg_write(UC_ARM_REG_R5, rec)
    u.reg_write(UC_ARM_REG_R4, rec)
    u.reg_write(UC_ARM_REG_R9, 1)
    h.execute(start, stop)


def reset(count, error=0):
    assert not live
    u.mem_write(h.m, bytes(0x40000))
    h.msgs, h.trace, h.data, h.err = {}, [], {}, error
    for p, x in [(rec+0xf0, h.mgr), (h.mgr+4, h.media), (h.media+12, port),
                 (port+16, 0x55), (port+4, count), (port+12, count)]:
        put(p, x)


def messages():
    return [(cmd, int.from_bytes(kv[0x1003], 'little')) for dest, cmd, kv in h.trace
            if dest == 0x6108 and int.from_bytes(kv[0x1002], 'little') == 0x55]


def tail(uid, remaining):
    put(frame+0x2b04, uid)
    put(frame+0x2a34+0x2c, uid+9000)
    run(0xa19e94, 0xa19ee2)
    assert word(port+4) == word(port+12) == remaining
    assert word(rec+0x218) == int(remaining > 0)
    if remaining:
        assert live == {saved} and word(rec+0x228) == saved
        assert word(rec+0x21c) == uid and word(saved+0x2c) == uid+9000
    else:
        assert not live and word(rec+0x228) == 0


def pair(uid):
    return [(0x100b, uid), (0x1007, uid)]


def trial(n, error=0):
    reset(n, error)
    expected = []
    for uid in range(1, n+1):
        tail(uid, n-uid)
        if uid == n:
            expected.extend(pair(uid))
        assert messages() == expected and len(h.trace) == len(expected)
        if uid < n:
            # Successful preparation of next frame, before its write.
            run(0xa19c94, 0xa19c9a)
            expected.extend(pair(uid))
            assert messages() == expected and not live
            assert word(port+4) == word(port+12) == n-uid
    print(n, 'frames, RPC status', error, 'requests', len(expected), 'pending', word(rec+0x218))


if __name__ == '__main__':
    for n in (1, 2, 11, 110):
        trial(n)
    trial(2, 5)
    reset(3)
    tail(101, 2)
    assert not messages()
    # Skip next preparation. The next tail independently drains the saved UID.
    tail(102, 1)
    assert messages() == pair(101)
    tail(103, 0)
    assert messages() == pair(101)+pair(102)+pair(103)
    print('Tail-only drain preserved UID order')
    h.stub_count = False
    reset(2)
    tail(104, 1)
    for i in (1, 2):
        put(h.mgr+4+4*i, h.media+0x100*i)
        put(h.media+0x100*i+12, port+0x100*i)
    run(0xa1e82e, 0xa1e980)
    assert not messages() and live
    put(port+4, 0)
    put(port+0x204, 1)
    run(0xa1e82e, 0xa1e980)
    assert not messages() and live
    put(port+0x204, 0)
    run(0xa1e82e, 0xa1e854)
    assert messages() == pair(104) and not live and word(port+12) == 1
    run(0xa1e82e, 0xa1e854)
    assert messages() == pair(104)
    print('Group completion waited for all three +4 counters, independent of +12')

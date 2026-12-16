"""Offline ZV-E10 2.03. Replay group end after a pseudo-media shot."""
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R4, UC_ARM_REG_SP
import verify_pseudo_media as pseudo
from verify_pseudo_media import h, pool as p


def stubs(cpu, pc, size, _):
    if pc == 0x10db34:
        dst, src, n = [cpu.reg_read(r) for r in p.regs[:3]]
        cpu.mem_write(dst, bytes(cpu.mem_read(src, n)))
        cpu.reg_write(UC_ARM_REG_R0, dst)
    elif pc in (0x10b79c, 0x10fb1c, 0xa01ef2, 0x93b418, 0xd7c420, 0xd8c788):
        cpu.reg_write(UC_ARM_REG_R0, 0)
    else:
        return
    cpu.reg_write(UC_ARM_REG_PC, cpu.reg_read(UC_ARM_REG_LR))


def group_end():
    h.u.reg_write(UC_ARM_REG_R4, h.rec)
    h.u.reg_write(UC_ARM_REG_SP, h.frame-0x100)
    h.u.ctl_flush_tb()
    h.execute(0xa1e82e, 0xa1e980 if h.word(h.port+4) else 0xa1e862)


def recorder():
    pseudo.trial(0, 'ok')
    h.stub_count = False
    for i in (1, 2):
        h.put(h.mgr+4+4*i, h.media+0x100*i)
        h.put(h.media+0x100*i+12, h.port+0x100*i)
    h.put(h.port+4, 1)
    group_end()
    assert len(h.trace) == 2 and h.word(h.port+12) == 1
    h.put(h.port+4, 0)
    group_end()
    assert len(h.trace) == 3
    target, cmd, fields = h.trace[-1]
    assert (target, cmd) == (0x6108, 0x1003)
    assert int.from_bytes(fields[0x1002], 'little') == 0x4000
    assert h.word(h.port+12) == h.word(h.port+16) == 0
    group_end()
    assert len(h.trace) == 3
    print('Group end reset active port and emitted one EndRegister after +4 reached zero')
    return cmd


def finish(cmd):
    p.command = cmd
    assert p.run(0xd7d170, p.pool, p.msg, 0, budget=150000) == 0
    assert p.u.mem_read(p.pool+4, 1) == b'\0'


def report(policy, case):
    print(policy, case, 'linked', p.present, 'refs', p.w(p.cell+0x170),
          'flags 168..16c', bytes(p.u.mem_read(p.cell+0x168, 5)).hex(),
          'close_free', p.events.count(('close_free', 153)))


def burst(cmd, policy, groups, per_group):
    """Model completed cells appended in order. No fabricated ClearImage."""
    linked = []
    p.events = []
    def delete(a,b):
        assert a not in linked
        p.events.append('delete')
        return 0
    p.list_services.update({
        0x10a440: delete,
        0x10a064: lambda a,b: len(linked),
        0x10b02c: lambda a,b: linked[0] if linked else 0,
        0x109528: lambda a,b: (linked+[0])[linked.index(a)+1],
        0x1092f0: lambda a,b: linked.remove(b) or 0,
    })
    count = 0
    closed = lambda: [x[1] for x in p.events if isinstance(x,tuple) and x[0]=='close_free']
    limit = 1 if policy in (1,3) else 12
    try:
        for group in range(groups):
            p.byte(p.pool+4, 1)
            assert p.run(0xd8e20c, p.mgr, policy)==0
            assert p.w(p.mgr+0x30)==limit
            for i in range(per_group):
                slot = p.m+0x18000+count*0x200
                count += 1
                p.u.mem_write(slot, bytes(0x200))
                p.put(slot+12, count)
                p.put(slot+0x198, count)
                p.byte(slot+0x168,1)
                p.byte(slot+0x16a,1)
                linked.append(slot)
                # PreRegisterImage trim at 0xd8eea4. The real path first
                # inserts a pending cell. Model it already complete here.
                p.run(0xd8e178, p.mgr, limit)
            before = count-len(closed())
            finish(cmd)
        assert len(set(closed()))==len(closed())
        assert len(linked)==limit
        assert before == per_group + int(groups>1 and policy in (1,3))
        assert count-len(closed()) == int(policy in (1,3))
        assert p.events.count('delete')==count-len(linked)
        print('policy',policy,'groups',groups,'frames/group',per_group,
              'handles before final end',before,'after',count-len(closed()),
              'linked',len(linked),'deleted',p.events.count('delete'))
    finally:
        p.list_services.clear()


if __name__ == '__main__':
    for cpu in (h.u, p.u):
        cpu.hook_add(UC_HOOK_CODE, stubs)
    cmd = recorder()
    finish(cmd)
    report(0, 'after USB')
    for policy in range(4):
        for case in ('released', 'held', 'cleared', 'grouped'):
            p.byte(p.pool+4, 1)
            assert p.acquire(policy, group=int(case == 'grouped'))
            if case == 'cleared':
                assert p.run(0xd8e274, p.mgr, p.uid) == 0
            if case != 'held':
                p.pool_command(0x100b)
            finish(cmd)
            report(policy, case)
            assert p.present == (case!='cleared')
            expect_close = case=='cleared' or (case=='released' and policy in (0,2))
            assert p.events.count(('close_free',153)) == int(expect_close)
            if case == 'held':
                p.pool_command(0x100b)
                report(policy, 'late release')
                assert p.events.count(('close_free',153))==int(policy in (0,2))

    for policy in range(4):
        burst(cmd,policy,1,110)
        burst(cmd,policy,110,1)

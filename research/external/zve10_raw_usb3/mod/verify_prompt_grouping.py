"""Offline ZV-E10 2.03 SeqStillCap, recorder and PromptReport slices."""
import struct
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import *
import verify_distinct_ids as h

u, put, word = h.u, h.put, h.word
seq, packet, state = h.m+0x10000, h.m+0x11000, h.m+0x12000
group = 77

def service(cpu, pc, size, _):
    a,b,n,d = map(cpu.reg_read,h.c.regs)
    result = 0
    if pc == 0x10bb34:
        assert b == 0x1003
        sends.append(h.msgs[n])
    elif pc == 0x1096e8:
        result = word(a)
    elif pc in (0x10a134,0x10c490):
        h.data[a] = struct.pack('<I',b)
    elif pc == 0x10e5cc:
        h.msgs[a][2][b] = b'nested'
    elif pc == 0x10d4b8:
        h.data[a] = bytes(u.mem_read(b,n*4))
    elif pc == 0xa014ca:
        requests.append(h.msgs[b])
        result = error
    elif pc == 0xa17930:
        ends.append(h.msgs[b])
    elif pc not in (0x10b8d8,0xb42b6a,0xae6678,0xa00c58,0x10f844,
                     0x10eecc,0xa01eb0,0xa1ad9c,0xa232d4,0x10f25c):
        return
    cpu.reg_write(UC_ARM_REG_R0,result)
    cpu.reg_write(UC_ARM_REG_PC,cpu.reg_read(UC_ARM_REG_LR))

u.hook_add(UC_HOOK_CODE,service)

def reset():
    global sends, requests, ends, error
    sends, requests, ends, error = [], [], [], 0
    h.msgs,h.data,h.trace,h.err = {},{},[],0
    u.mem_write(h.m,bytes(0x40000))
    put(seq+0x48,1)
    put(packet+4,group)
    for addr,val in [(h.rec+0xf0,h.mgr),(h.mgr+4,h.media),(h.media+12,h.port),
                     (h.port+16,0x4000),(h.rec+4,h.q),(h.q,h.q+256),
                     (h.q+268,h.post+1),(h.mgr+0x88,1),(h.mgr+0x98,1),
                     (h.mgr+0xa4,1),(h.desc+4,0x4000),(h.desc+8,1),
                     (h.desc+0x14,1),(h.desc+0x24,0xffffffff)]:
        put(addr,val)

def run(start,end,*args):
    u.ctl_flush_tb()
    for i,v in enumerate(args):
        u.reg_write(UC_ARM_REG_R0+i,v)
    u.reg_write(UC_ARM_REG_R7,h.frame)
    u.reg_write(UC_ARM_REG_SP,h.frame-0x100)
    h.execute(start,end)

def notify(code,total=0):
    put(packet,(code<<16)|4)
    put(packet+12,total)
    # Original state updates. Omit unrelated notifications between blocks.
    regs = (0,0,0,0,seq,packet,state)
    if code == 0x1007:
        run(0xacdc2a,0xacdf20,*regs)
    if code == 0x101f:
        run(0xacd23a,0xacd240,*regs)
    run(0xacdf56,0xace058,*regs)

def sequence(n,early):
    reset()
    if early:
        notify(0x1007,n)
    for i in range(n):
        assert not sends
        notify(0x101f)
    if not early:
        assert not sends
        notify(0x1007,n)
    assert len(sends)==1
    dest,cmd,kv=sends[0]
    assert (dest,cmd)==(0x2008,0x1004)
    assert {k:int.from_bytes(v,'little') for k,v in kv.items()}=={0x101a:group,0x1009:0}
    print('frames',n,'total first',early,'one grouping end')

def exposure(mask):
    h.msgs[packet]=(0x2008,0x1000,{0x101b:struct.pack('<I',mask)})
    u.reg_write(UC_ARM_REG_R11,group)
    run(0xa04a78,0xa04cd8,0,0,0,0,packet,h.rec)
    # Original instruction after PromptReport that sets the active flag.
    u.reg_write(UC_ARM_REG_R9,1)
    run(0xa04d0c,0xa04d10,0,0,0,0,packet,h.rec)

def prompt(n):
    global error
    reset()
    h.msgs[packet]=(0x2008,0x1000,{0x1012:bytes(40),0x101a:struct.pack('<I',group),0x1009:bytes(4)})
    for i in range(n+1):
        error=int(i==n)
        put(h.frame-0x100,1)
        put(h.frame-0xfc,0)
        run(0xa163a0,0xa1645c,h.rec,packet,i+1,h.desc)
        assert word(h.desc+0x2c)==i+1
        assert word(h.port+4)==min(i+1,n)
        assert word(h.port+12)==0
    assert len(requests)==n+1 and all(x[:2]==(0x6108,0x1011) for x in requests)
    print('PromptReport',n,'successful preregistrations and one failed, port +4',word(h.port+4))

def rtos_count():
    """Exercise the index-gated path. Mode selection and upstream timing are inputs."""
    from pathlib import Path
    from hashlib import sha256
    from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB
    fw=Path('.local/dumps/av-cam.bin').read_bytes()
    assert sha256(fw).hexdigest()=='bc6cba98c1ce5ef9c7692b9701ed855c25958d285a646ef90dc3fdf398f5c4fa'
    r=Uc(UC_ARCH_ARM,UC_MODE_THUMB)
    r.mem_map(0x63000000,0x2000000)
    r.mem_write(0x635c6000,fw)
    ctx, manager, stack=0x63010000,0x643b2d9c,0x63030000
    records=[]
    def stub(cpu,pc,size,_):
        if pc==0x63d8c09e:
            assert cpu.reg_read(UC_ARM_REG_R1)==16
            records.append(bytes(cpu.mem_read(cpu.reg_read(UC_ARM_REG_R0),16)))
        elif pc not in (0x638dcb10,0x63d94468):
            return
        cpu.reg_write(UC_ARM_REG_R0,ctx if pc==0x638dcb10 else 0)
        cpu.reg_write(UC_ARM_REG_PC,cpu.reg_read(UC_ARM_REG_LR))
    r.hook_add(UC_HOOK_CODE,stub)
    def execute(start,stop):
        r.ctl_flush_tb()
        r.emu_start(start|1,stop,count=300)
        assert r.reg_read(UC_ARM_REG_PC)==stop
    for n in (1,11,110):
        records.clear()
        reset()
        r.mem_write(ctx+0x683c,struct.pack('<I',n))
        r.mem_write(manager,struct.pack('<II',group,1))
        r.mem_write(manager+0x1c,struct.pack('<I',n))
        for i in range(n):
            notify(0x101f)
            r.reg_write(UC_ARM_REG_SP,stack)
            r.reg_write(UC_ARM_REG_R5,ctx)
            r.reg_write(UC_ARM_REG_R4,i)
            execute(0x638dbf98,0x63d79922 if i==n-1 else 0x638dbfc2)
        execute(0x63d79922,0x638dae74)
        # Skip unrelated device housekeeping while retaining the gate registers.
        execute(0x638daec8,0x638daeea)
        raw,=records
        assert struct.unpack('<4I',raw)==(0x10070004,group,0xf000,n)
        assert not sends
        u.mem_write(packet,raw)
        args=(0,0,0,0,seq,packet,state)
        run(0xacdc2a,0xacdf20,*args)
        run(0xacdf56,0xace058,*args)
        assert len(sends)==1 and sends[0][:2]==(0x2008,0x1004)
        assert sends[0][2][0x101a]==struct.pack('<I',group)
        print('RTOS last-index gate -> NotifyContCount -> Linux grouping end',n,'passed')


if __name__=='__main__':
    rtos_count()
    for n in (1,11,110):
        for early in (False,True):
            sequence(n,early)
    reset()
    for mask in [1]*11:
        exposure(mask)
    assert not ends
    exposure(3)
    assert len(ends)==1 and ends[0][:2]==(0x2008,0x1004)
    print('11 stable masks, no split. Changed mask, one split.')
    prompt(11)
    assert word(0xb05a20)==0x10070004 and word(0xb1feb4)==0x101f0004
    reset()
    for i in range(1,12):
        notify(0x101f)
        notify(0x1007,i)
    assert len(sends)==11
    print('Running count updated after every entry produced 11 group ends')
    reset()
    put(state+0xe2c,1)
    notify(0x1007,1)
    notify(0x101f)
    assert not sends
    print('Alternate mode suppressed the ordinary group-end sender')
    reset()
    notify(0x1007,11)
    for i in range(10):
        notify(0x101f)
    assert not sends
    print('Ten entries against a count of eleven produced no group end')

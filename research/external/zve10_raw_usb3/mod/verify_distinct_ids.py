"""Offline identity trace. Run from pmca-re with Unicorn."""
import verify_write_cmp as c
from unicorn import Uc,UC_ARCH_ARM,UC_MODE_THUMB,UC_HOOK_CODE
from unicorn.arm_const import *
import struct
u=Uc(UC_ARCH_ARM,UC_MODE_THUMB)
u.mem_map(0x100000,0x1400000)
u.mem_write(0x100000,c.lib[0x100000:0x135dd8c])
m=0x31000000
u.mem_map(m,0x40000)
rec,mgr,media,port,desc,q,post,frame,buf=[m+n for n in (0,0x1000,0x9000,0xa000,0xb000,0xc000,0xd000,0x25000,0x30000)]
def put(p,x):u.mem_write(p,struct.pack("<I",x))
def word(p):return int.from_bytes(u.mem_read(p,4),"little")
stub_count=True
native_services=set()
def svc(cpu,pc,size,_):
    if pc in native_services:return
    a,b,k,d=map(cpu.reg_read,c.regs)
    ret=0
    if pc==0x10b4cc:msgs[a]=(b,k,{})
    elif pc==0x10d980:data[a]=bytes(u.mem_read(b,k))
    elif pc in (0x10e910,0x10c04c):data[a]=struct.pack("<I",b)
    elif pc==0x10d2d0:msgs[a][2][b]=data[k]
    elif pc==0x10b630:
        v=msgs[a][2].get(b)
        if v is not None:
            ret=buf
            u.mem_write(ret,v)
    elif pc==0x10b2c4:ret=word(a)
    elif pc==0x108604:ret=a
    elif pc==0x337ee8:
        u.mem_write(a,bytes(u.mem_read(b,k)))
        ret=a
    elif pc in (0xa0121c,post):
        trace.append(msgs[b])
        if pc!=post:ret=err
    elif pc==0xa20fa4 and stub_count:ret=1
    elif pc==0x10dc2c:ret=trace[-1][1]
    elif pc not in (0x10f274,0x10b464,0x108e98,0x10acac,0x1aec48,0x1aec56,0x10a5ec,
                    0x10bca0,0x10f838,0x10ec70,0xa00cf2,0xa01f68,0xa21b98,0xa20d84,
                    0xa20e94,0x10a064):return
    cpu.reg_write(UC_ARM_REG_R0,ret)
    cpu.reg_write(UC_ARM_REG_PC,cpu.reg_read(UC_ARM_REG_LR))
u.hook_add(UC_HOOK_CODE,svc)
def execute(start,end):
    try:u.emu_start(start|1,end,count=30000)
    except Exception:
        print('halt',hex(u.reg_read(UC_ARM_REG_PC)),hex(u.reg_read(UC_ARM_REG_LR)),trace)
        raise
    assert u.reg_read(UC_ARM_REG_PC)==end,hex(u.reg_read(UC_ARM_REG_PC))
def check(shot,uid,flags,error,mode=2):
    global data,msgs,trace,err
    data,msgs,trace,err={}, {}, [],error
    u.mem_write(m,bytes(0x40000))
    for p,x in [(rec+0xf0,mgr),(rec+0x18,q),(q,q+0x100),(q+0x10c,post+1),
                (mgr+4,media),(media+12,port),(port+16,0x55),(port+4,2),(port+12,2),
                (desc+0x2c,shot),(desc+0x30,mode),(frame+4,0),(frame+12,uid)]:put(p,x)
    u.mem_write(frame+0x29ad,bytes([flags&1,flags>>1]))
    for r,x in [(UC_ARM_REG_R4,rec),(UC_ARM_REG_R5,desc),(UC_ARM_REG_R6,0),
                (UC_ARM_REG_R7,frame),(UC_ARM_REG_SP,frame-0x88)]:u.reg_write(r,x)
    execute(0xa1d94e,0xa1da6c)
    target,cmd,kv=trace[-1]
    assert cmd==0x10000004 and kv[0x100f]==bytes(u.mem_read(desc,52)),trace
    assert int.from_bytes(kv[0x1002],'little')==shot
    for t,k,v in trace[:-1]:
        assert t==0x6108 and int.from_bytes(v[0x1003],'little')==uid
        assert int.from_bytes(v[0x1002],'little')==0x55
    full=mode in (2,3)
    assert [x[1] for x in trace[:-1]]==([0x100b] if flags==3 else [])+([0x100b,0x1007] if full else []),trace
    assert word(port+4)==word(port+12)==2-int(full)
    # Simulated queue delivery without a predecessor, original command switch.
    u.reg_write(UC_ARM_REG_R4,rec)
    u.reg_write(UC_ARM_REG_R6,buf)
    execute(0xa1e3d0,0xa1e560)
    c.u.mem_write(c.mem,bytes(0x31000))
    c.put(c.rec+0xf0,c.manager);c.put(c.manager,c.rec)
    c.values={};c.events={};c.messages={};c.delivery_error=0
    for i,(key,val) in enumerate(kv.items()):
        p=c.msg+128*(i+1)
        c.values[key]=p
        c.u.mem_write(p,val)
    for r,v in zip([*c.regs[:2],UC_ARM_REG_SP,UC_ARM_REG_LR],[c.rec,c.msg,c.stack,c.end+1]):
        c.u.reg_write(r,v)
    c.u.emu_start(0xa18a19,c.end,count=10000)
    assert c.u.reg_read(UC_ARM_REG_PC)==c.end
    assert c.consume(c.events["camera"],[uid,shot])==[uid] and c.deleted==[shot]
    return [hex(x[1]) for x in trace]
def manager_snapshot():
    # No inherited MediaComInfo. The stock snapshot overwrites a nonzero sentinel.
    put(mgr,rec)
    for primary,secondary,expected in [(0,0,0),(0x4100,0,2),(0,0x4400,3)]:
        put(mgr+0x40,primary);put(mgr+0x50,secondary)
        put(desc+0x2c,0x5555)
        u.reg_write(UC_ARM_REG_R0,mgr)
        u.reg_write(UC_ARM_REG_R1,desc)
        u.reg_write(UC_ARM_REG_SP,frame)
        u.reg_write(UC_ARM_REG_LR,buf+1)
        execute(0xa236e8,buf)
        assert word(desc+0x2c)==0 and word(desc+0x30)==expected
    print('Manager snapshots reset capture field to zero for all three fixtures')

if __name__ == "__main__":
    manager_snapshot()
    for mode in range(4):
        for flags in range(4):
            print('synthetic mode',mode,'flags',flags,check(42,9001,flags,0,mode))
    print('pool error fixture',check(42,9001,0,5))
    for n in range(1,111):check(n,9000+n,0,0)
    print('110 distinct identity trials passed, only the capture ID left the wait list')

"""ZV-E10 fw 2.03. Recorder route with simulated pool registration and queue."""
import struct
import verify_pool_usb as pool
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_PC, UC_ARM_REG_LR, UC_ARM_REG_SP, UC_ARM_REG_R4, UC_ARM_REG_R5, UC_ARM_REG_R7, UC_ARM_REG_R0
import verify_distinct_ids as h

u,put,word=h.u,h.put,h.word
message=h.desc
pin=h.m+0x13000
uid=9001
shot=42
h.native_services.update([0xa21b98,0xa20d84,0xa20e94])
def service(cpu,pc,size,_):
    a,b,n,d=map(cpu.reg_read,h.c.regs)
    v=0
    if pc==0x10db34:
        u.mem_write(a,bytes(u.mem_read(b,n)))
        v=a
    elif pc==0x32e9e8:
        u.mem_write(a,bytes([b])*n)
        v=a
    elif pc==0x10b4fc:v=h.m+0x14000
    elif pc==0x1096e8:v=word(a)
    elif pc==0x10de58:
        assert b in (0x1003,0x100c)
        v=h.buf+128
        put(v,uid if b==0x1003 else 0)
    elif pc==0x10ac78:v=word(a)
    elif pc in (0x10a134,0x10c490):h.data[a]=struct.pack('<I',b)
    elif pc==0x10b84c:h.data[a]=bytes(u.mem_read(b,n))
    elif pc==0x10e5cc:h.msgs[a][2][b]=h.data[n] if n in h.data else b"nested"
    elif pc==0xa28150:
        events.append(('database',b))
    elif pc in (0xa010d6,0xa01102,0xa0121c,h.post,0xa1ddf0):
        events.append((hex(pc),word(h.port+12)))
        return
    elif pc not in (0xa25a80,0x10f25c,0x10f844,0x10c42c):return
    cpu.reg_write(UC_ARM_REG_R0,v)
    cpu.reg_write(UC_ARM_REG_PC,cpu.reg_read(UC_ARM_REG_LR))

u.hook_add(UC_HOOK_CODE,service)
def consume(kv):
    c=h.c
    c.u.mem_write(c.mem,bytes(0x31000))
    c.put(c.rec+0xf0,c.manager)
    c.put(c.manager,c.rec)
    c.values,c.events,c.messages,c.delivery_error={},{},{},0
    for i,(key,value) in enumerate(kv.items(),1):
        ptr=c.msg+128*i
        c.values[key]=ptr
        c.u.mem_write(ptr,value)
    for reg,v in zip([*c.regs[:2],UC_ARM_REG_SP,UC_ARM_REG_LR],[c.rec,c.msg,c.stack,c.end+1]):
        c.u.reg_write(reg,v)
    c.u.emu_start(0xa18a19,c.end,count=10000)
    assert c.u.reg_read(UC_ARM_REG_PC)==c.end
    assert c.consume(c.events['camera'],[uid,shot])==[uid]
    assert c.deleted==[shot]


def trial(kind, transport=None, registered=None):
    global events
    h.trace,h.msgs,h.data,h.err,events=[],{}, {},0,[]
    u.mem_write(h.m,bytes(0x40000))
    for addr,x in [(h.rec+0xf0,h.mgr),(h.mgr,h.rec),(h.mgr+4,h.media),
                   (h.media+12,h.port),(h.port+16,0x4000),(h.media+0x2c,pin),
                   (pin+8,1),(pin+12,1),(pin+20,1),(h.rec+0x18,h.q),
                   (h.q,h.q+0x100),(h.q+0x10c,h.post+1),
                   (h.frame+4+0x24,0xffffffff),(h.frame+4,kind),(h.frame+8,0x4000)]:
        put(addr,x)
    h.msgs[message]=(0,0,{0x10000003:b'info'})
    h.msgs[h.buf]=(0,0,{0x1000:struct.pack('<I',shot),0x1012:bytes(40)})
    for r,v in [(UC_ARM_REG_R4,message),(UC_ARM_REG_R5,h.rec),
                (UC_ARM_REG_R7,h.frame),(UC_ARM_REG_SP,h.frame-24)]:
        u.reg_write(r,v)
    # Execute the real PreWriteStill call with a simulated successful RPC.
    u.ctl_flush_tb()
    h.execute(0xa1dde6,0xa1ddf0)
    assert u.reg_read(UC_ARM_REG_R0)==0
    expected=kind in (0,6,7)
    assert [x[:2] for x in h.trace]==([(0x6108,0x1005)] if expected else [])
    raw_id=h.msgs[message][2].get(0x10000018)
    assert raw_id==(struct.pack('<I',uid) if expected else None)
    if expected:
        assert h.trace[0][2][0x1002]==struct.pack('<I',0x4000)
    if registered is not None and expected:
        assert transport is None
        registered(h.msgs[h.buf][2][0x1000], raw_id)
    if transport:
        # Deliberate test boundary. Registration RPC did not create a real
        # cell. Place a synthetic one under the ID carried by the message.
        pool.uid=int.from_bytes(raw_id,'little')-1
        assert pool.acquire(0)
        assert pool.uid==uid and pool.w(pool.cell+0x170)==1
        rc=pool.send(transport)
        assert pool.present and pool.w(pool.cell+0x170)==1
        pool.pool_command(0x100b)
        assert pool.w(pool.cell+0x170)==0 and pool.present
        if rc:
            print(transport,'failed, stopped before success notification')
            return
    h.execute(0xa1ddf0,0xa1e29a)
    assert h.trace[-1][:2]==(0x3500,0x10000004)
    kv=h.trace[-1][2]
    assert int.from_bytes(kv[0x1002],'little')==shot
    assert set(kv)=={0x1001,0x1002,0x100f,0x10000012}
    consume(kv)
    assert len(h.trace)==1+int(expected)
    assert word(h.port+12)==int(expected)
    if expected:
        assert events[-3:]==[('database',0x4000),('0xa010d6',1),('0xa01102',1)]
        assert word(pin+8)==word(pin+12)==0
    print('type',kind,'transport',transport,'registration',expected,
          'port +0xc',word(h.port+12),'pin +8',word(pin+8))
    if transport:
        assert pool.present and 'delete' not in pool.events
        print('ARW byte match',len(pool.usb.data),'synthetic cell still linked after dropping acquired ref')


if __name__=='__main__':
    for kind in (0,4,6,7):
        trial(kind)
    for case in ('ok','timeout','wrong','offline'):
        trial(0,case)

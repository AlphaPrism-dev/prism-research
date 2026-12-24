"""Offline WriteStillCmp consumer test. No camera or file system service attached."""
from pathlib import Path
import hashlib, struct
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_CODE
from unicorn.arm_const import (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3,
                               UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_PC)

lib=Path(".local/dumps/camera_2025/usr/usr/lib/libObj.so").read_bytes()
assert hashlib.sha256(lib).hexdigest()=="bc0deb2f0e94218752e42ce6f5a3576d7456971eb63fbde705ffbd9b3a7fdeea"
u=Uc(UC_ARCH_ARM,UC_MODE_THUMB)
u.mem_map(0x100000,0x1400000)
u.mem_write(0x100000,lib[0x100000:0x135dd8c])
mem=0x31000000
u.mem_map(mem,0x40000)
rec,manager,msg,stack,end=mem,mem+0x1000,mem+0x10000,mem+0x30000,mem+0x31000
regs=[UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3]
def put(a,n):u.mem_write(a,struct.pack("<I",n))
def word(a):return int.from_bytes(u.mem_read(a,4),"little")
def service(u,pc,size,_):
    a,b,c,d=[u.reg_read(r) for r in regs]
    ret=0
    if pc==0x32e9e8:u.mem_write(a,bytes([b])*c)
    elif pc in (0x337ee8,0x109b18):
        u.mem_write(a,bytes(u.mem_read(b,c)));ret=a
    elif pc==0x10de58:ret=values.get(b,0)
    elif pc==0xb6e57a:ret=waiter
    elif pc==0xb74078:
        assert d in (8,4)
        sent.append(bytes(u.mem_read(c,d)))
    elif pc==0x10a440:deleted.append(word(a))
    elif pc in (0xaef0ac,0xaef0cc,0xb5d7dc):pass
    elif pc==0x10b630:
        assert a==msg
        ret=values.get(b,0)
    elif pc in (0x10b2c4,0x1096e8,0x10ac78):ret=word(a)
    elif pc==0x108604:ret=a
    elif pc==0x10b4cc:messages[a]={}
    elif pc in (0x10c04c,0x10f450,0x10e910):put(a,b)
    elif pc in (0x10d2d0,0x10e5cc):messages[a][b]=word(c)
    elif pc==0xa0afd0:ret=b
    elif pc==0xa1fc84:events["manager"]=messages[c]
    elif pc==0x9ff434:events["app"]=messages[b]
    elif pc==0xa042e8:
        events["camera"]=messages[d]
        ret=delivery_error
    elif pc==0xa224e4:events["content"]=True
    elif pc==0xa1f374:ret=1
    elif pc not in (0x10ec70,0x10acac,0x108e98,0x10a5ec,0x10f274,0x109ad4,
                    0x1aec48,0x1aec56,0xa01f68,0xa01f26,0xa1f80c,0x1088a0):return
    u.reg_write(UC_ARM_REG_R0,ret)
    u.reg_write(UC_ARM_REG_PC,u.reg_read(UC_ARM_REG_LR))
u.hook_add(UC_HOOK_CODE,service)

def trial(status=0,flag=0,content=False,missing=None,error=0,shot=42):
    global messages,events,values,delivery_error
    messages={};events={};values={};delivery_error=error
    u.mem_write(mem,bytes(0x31000))
    put(rec+0xf0,manager);put(manager,rec)
    for i,(key,val) in enumerate([(0x1001,status),(0x1002,shot),(0x10000012,123),
                                  (0x1000000e,flag),(0x100f,0),(0x10000015,1)]):
        if key==missing or (key==0x10000015 and not content):continue
        p=msg+128*(i+1)
        values[key]=p;put(p,val)
    for r,v in [(regs[0],rec),(regs[1],msg),(UC_ARM_REG_SP,stack),(UC_ARM_REG_LR,end+1)]:
        u.reg_write(r,v)
    try:u.emu_start(0xa18a19,end,count=10000)
    except Exception:
        print("halt",hex(u.reg_read(UC_ARM_REG_PC)),hex(u.reg_read(UC_ARM_REG_LR)),events);raise
    assert u.reg_read(UC_ARM_REG_PC)==end and u.reg_read(UC_ARM_REG_SP)==stack
    return u.reg_read(regs[0]),events

waiter=mem+0x18000
items=waiter+0x400
packet=waiter+0x1800
def consume(out,ids,hold=0,drop=False):
    global values,sent,deleted
    sent=[];deleted=[];values={}
    for i,(key,val) in enumerate(out.items()):
        values[key]=packet+32+4*i
        put(values[key],val)
    for i,val in enumerate(ids):
        item=items+1024+i*8
        put(items+4*i,item);put(item,val);put(item+4,0)
    put(waiter,items);put(waiter+4,items+4*len(ids));put(waiter+8,items+4*len(ids))
    put(waiter+0x78,hold)
    for i,offset in enumerate((12,24)):
        ptr=waiter+0x200+i*16
        put(ptr,100+i)
        for j,delta in enumerate((0,4,4)):put(waiter+offset+j*4,ptr+delta)
    if drop:return [word(word(p)) for p in range(items,word(waiter+4),4)]
    # StillDataOut0 after nested message kind validation. Simulate queue delivery.
    from unicorn.arm_const import UC_ARM_REG_R4, UC_ARM_REG_R6
    u.reg_write(UC_ARM_REG_R4,packet);u.reg_write(UC_ARM_REG_R6,waiter)
    u.reg_write(UC_ARM_REG_SP,stack)
    u.emu_start(0xb449b9,0xb44a6c,count=1000)
    assert len(sent)==1
    u.mem_write(packet,sent[0])
    for r,v in zip(regs,[waiter,packet,0,0]):u.reg_write(r,v)
    u.reg_write(UC_ARM_REG_LR,end+1)
    u.emu_start(0xaf0e59,end,count=10000)
    assert u.reg_read(UC_ARM_REG_PC)==end
    return [word(word(p)) for p in range(items,word(waiter+4),4)]

if __name__=="__main__":
    for kwargs in ({},{"status":1},{"flag":1},{"content":True},{"error":1},
                   *({"missing":n} for n in (0x1001,0x1002,0x10000012,0x100f))):
        result,out=trial(**kwargs)
        print(kwargs,result,out)
        if kwargs.get("missing") in (0x1001,0x1002,0x10000012):
            assert result and not out
            continue
        assert result==0 and ("content" in out)==kwargs.get("content",False)
        assert out["camera"][0x1011]==(1 if "status" in kwargs else 2 if "flag" in kwargs else 0)
    for n in range(1,111):
        rc,out=trial(shot=n)
        assert not rc and consume(out["camera"],[n+1,n,n+2])==[n+1,n+2] and deleted==[n]
        assert consume(out["camera"],[n+1,n+2])==[n+1,n+2] and not deleted
    print("110 matching and 110 stale completions verified")
    rc,out=trial(error=1)
    assert rc==0 and consume(out["camera"],[42],drop=True)==[42] and not sent
    print("Delivery failure with zero return retained outstanding shot")
    for ids,hold in [([42],0),([42],1),([42,43],0)]:
        rc,out=trial()
        left=consume(out["camera"],ids,hold)
        wakes=[int.from_bytes(p,"little") for p in sent[1:]]
        print("pending",ids,"hold",hold,"remaining",left,"wake events",wakes)
        assert wakes==([8] if left or hold else [6,8])

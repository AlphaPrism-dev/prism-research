"""Exercise native InfraStillPool and makeRawFileImageInfo, using synthetic MWF/DMM objects."""
from unicorn import *
from unicorn.arm_const import *
from pathlib import Path
import sys,struct,hashlib
import test_still_sink as usb
import verify_write_cmp as cmp_test
b=(Path.cwd()/'.local/dumps/camera_2025/usr/usr/lib/libObj.so').read_bytes()
assert hashlib.sha256(b).hexdigest()=='bc0deb2f0e94218752e42ce6f5a3576d7456971eb63fbde705ffbd9b3a7fdeea'
u=Uc(UC_ARCH_ARM,UC_MODE_THUMB)
ctrl=(Path.cwd()/'.local/dumps/camera_2025/usr/usr/lib/libmprctrl.so').read_bytes()
assert hashlib.sha256(ctrl).hexdigest()=='6966ae5dcdae67982bc70f633f4c7acbaa2b95d656265abac49680d160b7c461'
u.mem_map(0x10000,0x40000);u.mem_write(0x10000,ctrl[0x10000:0x50000])
u.mem_map(0x100000,0x1400000);u.mem_write(0x100000,b[0x100000:0x135dd8c])
m=0x30000000;u.mem_map(m,0x40000)
pool=m;mgr=pool+0x70b4;cell=m+0x10000;meta=cell+4096;head=meta+4096;data=head+4096
msg=data+4096;lst=msg+4096;temp=lst+4096;sp=m+0x38000;stop=sp+4096
def put(a,x):u.mem_write(a,struct.pack('<I',x))
def w(a):return struct.unpack('<I',u.mem_read(a,4))[0]
def byte(a,x):u.mem_write(a,bytes([x]))
put(0x13d7be0+0x5eb4,temp)
regs=[UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3]
uid=0x12345
list_services = {}
def hook(u,pc,size,_):
    global present
    a,b,c,d=[u.reg_read(r) for r in regs];v=0
    if pc in list_services:v=list_services[pc](a,b)
    elif pc==0x10b02c:assert a==mgr+16;v=cell if present else 0
    elif pc==0x109528:v=0
    elif pc==0x1092f0:
        assert present and b==cell
        present=False;events.append('unlink')
    elif pc in (0xd88e5c,0xd88d60,0x10ec70,0x10acac,0xd895a8,0xd895ec,0xd7dc1c):pass
    elif pc==0xd8dba0:v=b
    elif pc==0xd8c200:assert b==0x1003;v=uid
    elif pc==0x10dc2c:v=command
    elif pc==0x10a440:assert a==cell;events.append('delete')
    elif pc==0x10b5ec:events.append(('close_free',a))
    elif pc==0xd86874:events.append('metadata_cleanup')
    elif pc==0xd83fdc:v=0
    elif pc==0x10b2dc:u.mem_write(a,bytes(c))
    elif pc==0xd87160:v=0
    elif pc in (0x10e910,0x108e98,0x10b464):pass
    elif pc in (0xd84a4c,0xd84f28):v=1
    elif pc==0x10801c:events.append(('free',a))
    elif pc==0x10b4cc:events.append(('construct',b,c))
    elif pc==0x1094d8:u.reg_write(UC_ARM_REG_PC,0x17f7d);return
    elif pc==0x10b630:assert b==0x5008;v=b
    elif pc in (0x10c04c,0x10a5ec,0x10d980,0x10f838,0x10c42c):pass
    elif pc==0x10b84c:assert c==13
    elif pc==0xd8c618:
        assert (c,d) in [(0x100e,8),(0x100d,0x120)]
        put(b,meta if c==0x100d else temp+128);v=1
    elif pc==0x10e2a0:v=a;events.append(('open',a))
    elif pc==0x10de90:v=len(ext[a])
    elif pc in [0x10e834,0x10f988]:v=ext[a][b][int(pc==0x10f988)]
    elif pc==0x10ce2c:events.append(('buf_free',a))
    elif pc==0x109154:events.append(('close',a))
    elif pc==0x10dff0:v=lst
    elif pc==0xd8012c:u.mem_write(a,bytes(b))
    elif pc==0x10c484:assert (b,c)==(0x6108,0xa001)
    elif pc==0x10caa0:blocks[a]=(temp+512+len(blocks)*512,b)
    elif pc==0x108604:v=blocks[a][0] if a in blocks else temp+4096+(a-0x5007)*512
    elif pc==0x10d4b8:blocks[a]=(b,c*4)
    elif pc==0x10d2d0:
        if b in [0x1008,0x3010,0x3003,0x3005,0x100e,0x1001,0x100f]:events.append(hex(b));u.reg_write(UC_ARM_REG_PC,u.reg_read(UC_ARM_REG_LR));return
        ptr,n=blocks[c];outputs[b]=[w(ptr+i) for i in range(0,n,4)]
        if b==0x5008:u.mem_write(temp+4608,bytes(u.mem_read(ptr,n)))
    elif pc==0xd80984:v=temp+256
    elif pc in [0x10eecc,0x10bca0,0x10c0d8]:pass
    else:return
    u.reg_write(regs[0],v);u.reg_write(UC_ARM_REG_PC,u.reg_read(UC_ARM_REG_LR))
u.hook_add(UC_HOOK_CODE,hook)
def run(fn,*args,budget=30000):
    for r,v in zip(regs,args):u.reg_write(r,v)
    u.reg_write(UC_ARM_REG_SP,sp);u.reg_write(UC_ARM_REG_LR,stop+1)
    try:u.emu_start(fn+1,stop,count=budget)
    except Exception:print('pc',hex(u.reg_read(UC_ARM_REG_PC)),hex(u.reg_read(UC_ARM_REG_LR)),events);raise
    assert u.reg_read(UC_ARM_REG_PC)==stop and u.reg_read(UC_ARM_REG_SP)==sp
    return u.reg_read(regs[0])
byte(pool+4,1)
put(0x13d7be0+0x98cc,temp+2560);put(temp+2560,0x26)

# Each trial starts with a synthetic registered cell and simulated DMM units.
# These are independent tests of ownership, not live firmware commands.
assert len(usb.data)==24890112
border=552960
body=len(usb.data)-border
ext={11:[(0x90000000,border)],22:[(0x90000000+border,(body+4095)&~4095)]}

def acquire(policy,other=0,group=0,choice=1):
    global uid,present,events,blocks,outputs
    uid+=1
    events=[]; blocks={}; outputs={}; present=True
    u.mem_write(cell,bytes(512)); put(cell+12,uid); put(cell+0x198,0x99)
    put(mgr+0x34,policy)
    put(cell+0x28,data); put(data+0x3c,head); put(data+0x14,temp+256)
    u.mem_write(head,usb.data[:16])
    put(cell+0x144,0xabc); put(cell+0x148,11); byte(cell+0x168,1); byte(cell+0x154,1)
    put(temp+132,choice); put(temp+256,6048); put(temp+260,4024)
    for i,x in enumerate([22,0,body,0xdef]):put(meta+0x100+4*i,x)
    put(cell+0x170,other); byte(cell+0x16c,group); byte(cell+0x16a,1)
    put(sp,1); put(sp+4,msg); put(sp+8,0)
    rc=run(0xd8e30c,mgr,uid,2,0)
    assert rc==0 and w(cell+0x170)==other+1
    return '0x3010' in events

def pool_command(n):
    global command
    command=n
    assert run({0x100b:0xd788f0,0x1007:0xd787f4}[n],pool,msg,0)==0

def send(kind):
    if kind!="missing":
        assert outputs[0x5008][:4]==[len(usb.data),4,6048,4024]
        assert sum(outputs[0x5007][4::2])==len(usb.data)
    usb.records=[]; usb.done=[]; usb.cursor=0; usb.case=kind
    usb.call("arw_life",1)
    param,info=[struct.pack("<%dI"%len(outputs.get(k,[])),*outputs.get(k,[])) for k in (0x5007,0x5008)]
    usb.u.mem_write(usb.table,param)
    usb.u.mem_write(usb.table+256,info)
    usb.u.mem_write(usb.stack,struct.pack("<II",usb.table+256,len(info)))
    dims=outputs[0x5008][2:4] if info else (0,0)
    usb.u.mem_write(usb.file,struct.pack("<Q9I",uid,0,0,0,*dims,1,1,uid,usb.notify+1))
    usb.u.reg_write(UC_ARM_REG_R2,usb.table)
    usb.u.reg_write(UC_ARM_REG_R3,len(param))
    rc=usb.call("still_consume_acquired",usb.sink,usb.file)
    if kind=="missing":assert not usb.records
    if kind in ("timeout","wrong"):
        assert rc==0xfffffffe and not usb.done and present and w(cell+0x170)==1
        assert usb.call("still_poll",usb.sink)==0xfffffffe and not usb.done
        usb.case="late"
        rc=usb.call("still_poll",usb.sink)
    assert usb.done==[(uid,rc)]
    assert rc==(0 if kind=="ok" else 0xffffffff)
    if not rc:
        it=iter(usb.records)
        assert usb.rx.receive_frame(lambda:next(it,None))==(uid,usb.data)
    return rc

if __name__ == "__main__":
    for choice in (0,1,2,3):
        ready=acquire(0,choice=choice)
        assert ready==(choice in (1,2))
        print("choice",choice,"nested RAW",ready,"refs",w(cell+0x170))
        if not ready:send("missing")
        pool_command(0x100b)
        assert w(cell+0x170)==0 and present
    for policy in (0,1,2):
        for clear,other,group,written in [(0,0,0,1),(1,0,0,1),(1,1,0,1),(1,0,1,1),(1,0,0,0)]:
            assert acquire(policy,other,group)
            if clear: assert run(0xd8e274,mgr,uid)==0
            pool_command(0x100b)
            retired_early=not present
            if written and present:pool_command(0x1007)
            assert w(cell+0x170)==other
            if other or group: assert present and 'delete' not in events
            assert retired_early==bool(policy==1 and clear and not (other or group))
            assert present==bool(other or group or not clear or (not written and policy!=1))
            print("policy",policy,"clear",clear,"other",other,"group",group,"written",written,
                  "early",retired_early,"linked",present,"deleted",events.count("delete"))

    for policy in (0,1,2):
        assert acquire(policy)
        assert send("ok")==0
        assert run(0xd8e274,mgr,uid)==0
        pool_command(0x1007)
        assert present and w(cell+0x170)==1
        pool_command(0x100b)
        assert not present and events.count("delete")==events.count("unlink")==1
        assert events.count(("close_free",153))==1
        print("held through written",policy,"linked",present,events[-6:])

    for kind in ("timeout","wrong","offline","short","ok"):
        for trial in range(110 if kind=="ok" else 1):
            assert acquire(trial%3,choice=1+trial%2)
            rc=send(kind)
            assert present and w(cell+0x170)==1
            if not rc:
                assert run(0xd8e274,mgr,uid)==0
                pool_command(0x1007)
                assert present and w(cell+0x170)==1 and "delete" not in events
            pool_command(0x100b)
            assert w(cell+0x170)==0
            if not rc:
                assert not present and events.count("delete")==events.count("unlink")==1
                assert events.count(("close_free",153))==1
                for handle in ext:
                    assert events.count(("open",handle))==events.count(("close",handle))==1
                # Explicitly modeled notification boundary. The live producer
                # of the recorder's completion input is not part of this test.
                result, notices=cmp_test.trial(shot=uid)
                assert result==0 and notices["app"][0x1002]==uid
                assert cmp_test.consume(notices["camera"],[uid])==[]
                assert cmp_test.deleted==[uid]
                assert [int.from_bytes(p,"little") for p in cmp_test.sent[1:]]==[6,8]
            else:
                assert present and u.mem_read(cell+0x16a,1)==b"\x01"
        print(kind,trial+1,"trials, retained after test:",present)
    print("110 modeled recorder completions retired the matching wait entry and woke both synthetic waiters")

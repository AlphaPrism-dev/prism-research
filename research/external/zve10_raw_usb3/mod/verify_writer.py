"""Cross the source-level writer interface in ARM. All providers here are offline fixtures."""
import struct
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2
import verify_pool_usb as pool

usb=pool.usb
cmp=pool.cmp_test
writer=usb.file+0x100
ops=writer+256
callbacks=usb.notify+0x100
names=["acquire","commit","release","complete"]
assert 0<usb.call("raw_writer_bytes",0)<256
usb.u.mem_write(ops,struct.pack("<5I",writer,*(callbacks+1+4*i for i in range(4))))

def provider(cpu,pc,size,_):
    ctx,shot,arg=[cpu.reg_read(r) for r in (UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2)]
    action=names[(pc-callbacks)//4]
    assert ctx==writer and shot==(requested if action=="complete" else image_uid)
    trace.append(action)
    result=0
    if action=="acquire":
        if kind=="unavailable":
            result=1
        else:
            ready=pool.acquire(index%3,other=other,group=group,choice=0 if kind=="missing" else 1+index%2)
            assert pool.uid==shot
            if ready:
                p,m=[struct.pack("<%dI"%len(pool.outputs[k]),*pool.outputs[k]) for k in (0x5007,0x5008)]
                cpu.mem_write(usb.table,p)
                cpu.mem_write(usb.table+256,m)
                cpu.mem_write(arg,struct.pack("<4I",usb.table,len(p),usb.table+256,len(m)))
    elif action=="commit":
        assert pool.present and pool.w(pool.cell+0x170)==1
        if kind=="commit_error":
            result=1
        else:
            assert pool.run(0xd8e274,pool.mgr,shot)==0
            pool.pool_command(0x1007)
    elif action=="release":
        assert pool.present and pool.w(pool.cell+0x170)==other+1
        pool.pool_command(0x100b)
        assert pool.w(pool.cell+0x170)==other
    else:
        if observer:
            if kind=="last":
                assert arg==0xffffffff and not pool.present
                assert pool.events.count("delete")==pool.events.count("unlink")==1
                assert pool.events.count(("close_free",153))==1
            else:
                assert arg==0 and pool.present and "delete" not in pool.events
                assert pool.u.mem_read(pool.cell+0x16a,1)==b"\x01"
            cpu.reg_write(UC_ARM_REG_R0,0)
            return
        assert arg==(0 if kind in ("ok","lost") else 0xffffffff)
        if not arg:
            rc,notices=cmp.trial(shot=shot,error=int(kind=="lost"))
            assert rc==0 and notices["app"][0x1002]==shot
            left=cmp.consume(notices["camera"],[shot],drop=kind=="lost")
            result=int(bool(left))
            if kind=="ok":
                assert cmp.deleted==[shot] and not pool.present
                assert [int.from_bytes(p,"little") for p in cmp.sent[1:]]==[6,8]
    cpu.reg_write(UC_ARM_REG_R0,result)

for i in range(4):
    addr=callbacks+4*i
    usb.u.mem_write(addr,b"\x70\x47")
    usb.u.hook_add(UC_HOOK_CODE,provider,begin=addr,end=addr)

def signed(code):
    return code if code<2**31 else code-2**32

def submit(shot,uid):
    usb.u.reg_write(UC_ARM_REG_R2,uid)
    return signed(usb.call("raw_writer_submit",writer,shot))

if __name__=="__main__":
    for kind in ("unavailable","missing","offline","timeout","wrong","short","commit_error","lost","ok","observer","peer","group","last"):
        observer=kind in ("observer","peer","group","last")
        other=int(kind in ("peer","last"))
        group=int(kind=="group")
        usb.u.mem_write(ops+8,struct.pack("<I",0 if observer else callbacks+5))
        assert usb.call("raw_writer_start",writer,ops)==0
        for index in range(110 if kind=="ok" else 1):
            image_uid=pool.uid+1
            requested=image_uid+9000
            trace=[]
            usb.case="timeout" if kind=="last" else ("ok" if observer else kind)
            usb.records=[];usb.cursor=0
            rc=submit(requested,image_uid)
            if kind in ("timeout","wrong","last"):
                assert rc==-2 and trace==["acquire"]
                assert signed(usb.call("raw_writer_stop",writer))==-3
                assert submit(requested+1,image_uid+1)==-3
                assert signed(usb.call("raw_writer_poll",writer))==-2 and trace==["acquire"]
                if kind=="last":
                    # The stock owner clears registration, reports written and drops
                    # its own reference while the USB wait is still outstanding.
                    assert pool.w(pool.cell+0x170)==2
                    assert pool.run(0xd8e274,pool.mgr,image_uid)==0
                    pool.pool_command(0x1007)
                    pool.pool_command(0x100b)
                    other=0
                    assert "delete" not in pool.events and ("close_free",153) not in pool.events
                assert pool.present and pool.w(pool.cell+0x170)==1
                usb.case="late"
                rc=signed(usb.call("raw_writer_poll",writer))
            expected=["acquire"]
            if kind in ("ok","lost","commit_error"):expected.append("commit")
            if kind!="unavailable":expected.append("release")
            assert trace==expected+["complete"],trace
            if kind=="ok" or (observer and kind!="last"):
                assert rc==0
                assert signed(usb.call("raw_writer_poll",writer))==-3
                assert trace.count("release")==1
                stream=iter(usb.records)
                assert usb.rx.receive_frame(lambda:next(stream,None))==(requested,usb.data)
            else:
                assert rc==(-4 if kind=="lost" else -1)
                assert submit(requested+1,image_uid+1)==-4
                if kind in ("missing","unavailable","offline"):assert not usb.records
        assert usb.call("raw_writer_stop",writer)==0
        print("ARM writer",kind,index+1,"passed",trace)

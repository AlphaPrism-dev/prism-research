"""Build just the local destination callback and transport. Mock driver and owner."""
import struct
import sys
import tempfile
from pathlib import Path
from elftools.elf.elffile import ELFFile
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_INTR, UC_HOOK_CODE
from unicorn.arm_const import (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2,
    UC_ARM_REG_R3, UC_ARM_REG_R7, UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_PC)
from build_zve10 import root, build_writer
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"dwc3"))
import capture_arw_usb3 as rx

here=Path(__file__).resolve().parent
with tempfile.TemporaryDirectory() as tmp:
    out=build_writer(tmp)
    with out.open("rb") as stream:
        elf=ELFFile(stream)
        code=elf.get_section_by_name(".text").data()
        symbols={s.name:s.entry.st_value for s in elf.get_section_by_name(".symtab").iter_symbols()}
        assert "arw_delivery" not in symbols

data=Path(sys.argv[1]).read_bytes() if len(sys.argv)>1 else b"II*\0"+bytes(8192)
base,stop,notify,stack,sink,file,table=0x100000,0x110000,0x110100,0x120000,0x121000,0x121100,0x130000
u=Uc(UC_ARCH_ARM,UC_MODE_THUMB)
u.mem_map(base,0x50000)
u.mem_write(base,code)
u.mem_write(notify,b"\x70\x47")
def call(name,a,b=0):
    for r,v in [(UC_ARM_REG_R0,a),(UC_ARM_REG_R1,b),(UC_ARM_REG_SP,stack),(UC_ARM_REG_LR,stop+1)]:
        u.reg_write(r,v)
    u.emu_start(base+symbols[name],stop,count=3000000)
    assert u.reg_read(UC_ARM_REG_PC)==stop
    return u.reg_read(UC_ARM_REG_R0)

def finished(u,pc,size,ctx):
    done.append((u.reg_read(UC_ARM_REG_R0),u.reg_read(UC_ARM_REG_R1)))
trace_lines=[]
def driver(u,irq,ctx):
    global last,cursor,now_ms,wakes
    nr=u.reg_read(UC_ARM_REG_R7)
    cmd,p=u.reg_read(UC_ARM_REG_R1),u.reg_read(UC_ARM_REG_R2)
    ret=0
    if nr==5:
        path=bytes(u.mem_read(u.reg_read(UC_ARM_REG_R0),38)).split(b"\0",1)[0]
        ret=10 if path==b"/tmp_bt/mods/raw_usb_only.log" else 9
    elif nr==4 and u.reg_read(UC_ARM_REG_R0)==10:
        trace_lines.append(bytes(u.mem_read(cmd,p)).decode("ascii").strip())
        ret=p
    elif nr==263:
        assert u.reg_read(UC_ARM_REG_R0)==1
        u.mem_write(cmd,struct.pack("<II",now_ms//1000,(now_ms%1000)*1000000))
    elif nr==6: pass
    elif nr==54 and cmd==0x40045201: pass
    elif nr==54 and cmd==0x80205204:
        u.mem_write(p,struct.pack("<8I",1,1,int(case!="offline"),0,0,0,0,0))
    elif nr==54 and cmd==0x40f05202:
        d=u.mem_read(p,240)
        uid,i,n,w,h,fmt,k,flags,total=struct.unpack_from("<QIIHHHHII",d)
        assert 1<=k<=26 and i==len(records) and total==len(data)
        start=cursor
        payload=bytearray()
        for j in range(k):
            addr,length=struct.unpack_from("<II",d,32+8*j)
            if case=="dcf":
                payload.extend(resolve_dcf(addr,length))
            elif case=="serialized":
                assert dispatch.resolve(addr,length)==data[cursor:cursor+length]
            else:
                assert addr==0x90000000+cursor
            assert length<=8388608
            cursor+=length
        assert cursor-start==n
        if case=="dcf": assert len(payload)==n
        records.append(rx.HEADER.pack(rx.MAGIC,64,uid,0,i,n,w,h,fmt,0,k,0,flags>>16,total,0,0)+(payload if case=="dcf" else data[start:cursor]))
        last=uid,i,n+64
    elif nr==54 and cmd==0xc0205203:
        uid,i,n=last
        timeout=struct.unpack("<I",u.mem_read(p,4))[0]
        ready=case!="timeout"
        if case=="stale" and wakes<35:
            wakes+=1
            ready=False
        elif not ready:
            now_ms+=timeout
        u.mem_write(p,struct.pack("<IIQIIiI",timeout,int(ready),uid+(case=="wrong"),i,n-(case=="short"),0,1))
    else: raise AssertionError((nr,cmd))
    u.reg_write(UC_ARM_REG_R0,ret)

u.hook_add(UC_HOOK_INTR,driver)
u.hook_add(UC_HOOK_CODE,finished,begin=notify,end=notify)
for case,expected in [("disabled",1),("jpeg",1),("incomplete",-3),("offline",-1),
                      ("short",-1),("timeout",-2),("wrong",-2),("stale",0),("fragmented",0),("burst",0)]:
    now_ms,wakes=0xffffff00,0
    u.mem_write(base+len(code),bytes(64))
    u.mem_write(sink,struct.pack("<4I",case!="disabled",0,0,0))
    call("arw_life",1)
    unit=4096 if case=="fragmented" else len(data)
    ext=b"".join(struct.pack("<II",0x90000000+i,min(unit,len(data)-i)) for i in range(0,len(data),unit))
    u.mem_write(table,ext)
    done=[]
    for uid in range(1,111 if case=="burst" else 2):
        records=[]
        cursor=0
        u.mem_write(file,struct.pack("<Q9I",uid,table,len(ext)//8,len(data),6048,4024,
            case!="jpeg",case!="incomplete",uid,notify+1))
        assert call("still_route",sink,file)==expected & 0xffffffff
        if case=="stale": assert wakes==35
        if case=="timeout": assert now_ms==0xffffff00+2000
        if expected in (0,-1):
            assert done==[(uid,expected & 0xffffffff)]
            done.clear()
        else: assert not done
        if expected==-2:
            assert call("still_route",sink,file)==0xfffffffd and not done
            assert struct.unpack("<4I",u.mem_read(sink,16))==(1,1,uid,notify+1)
            assert call("still_poll",sink)==0xfffffffe and not done
            original=case
            case="late"
            assert call("still_poll",sink)==0xffffffff and done==[(uid,0xffffffff)]
            assert call("still_poll",sink)==0xfffffffd and len(done)==1
            case=original
        elif expected==0:
            it=iter(records)
            assert rx.receive_frame(lambda:next(it,None))==(uid,data)
        elif case!="short": assert not records
    print(case,uid,len(records),"passed")

if len(sys.argv)>1 and Path(sys.argv[1]).name=="stock-1e8a52235a7f.arw":
    import verify_still_dispatch as dispatch
    case="serialized"
    for prefix in (0,4096,6144):
        chain=[(0x90000000,4096),(0x92000000,8192),(0x94000000,len(data)+prefix-12288)]
        _,param,meta=dispatch.serialize(data,prefix,chain)
        dispatch.blocks={}
        source=bytes(prefix)+data
        for addr,n in chain:
            dispatch.blocks[addr]=source[:n]
            source=source[n:]
        records,done,cursor=[],[],0
        uid=200+prefix
        u.mem_write(table,param)
        u.mem_write(table+256,meta)
        u.mem_write(stack,struct.pack("<II",table+256,len(meta)))
        u.mem_write(file,struct.pack("<Q9I",uid,0,0,0,6048,4024,1,1,uid,notify+1))
        for delta in (-1,0):
            u.reg_write(UC_ARM_REG_R2,table)
            u.reg_write(UC_ARM_REG_R3,len(param)+delta)
            rc=call("still_serialized",sink,file)
            if delta:
                assert rc==0xfffffffd and not records and not done
            else:
                assert rc==0 and done==[(uid,0)]
        it=iter(records)
        assert rx.receive_frame(lambda:next(it,None))==(uid,data)
        print("Sony parameters -> ARM sink -> mock USB -> receiver",prefix,"passed")

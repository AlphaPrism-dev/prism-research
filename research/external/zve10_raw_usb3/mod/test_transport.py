"""Exercise the packed transport with a mock frame provider and driver."""
import struct
import sys
from pathlib import Path
from elftools.elf.elffile import ELFFile
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_INTR
from unicorn.arm_const import (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2,
    UC_ARM_REG_R3, UC_ARM_REG_R7, UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_PC)
from build_zve10 import build, libobj
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"dwc3"))
import capture_arw_usb3 as rx

recorder_timing = "--pc-remote-recorder-timing" in sys.argv
if recorder_timing:
    sys.argv.remove("--pc-remote-recorder-timing")
timing = recorder_timing or "--pc-remote-timing" in sys.argv
pc_remote = timing or "--pc-remote-only" in sys.argv
if pc_remote and not recorder_timing:
    sys.argv.remove("--pc-remote-timing" if timing else "--pc-remote-only")
mod=build(pc_remote_only=pc_remote,timing=timing,recorder_timing=recorder_timing)
raw=mod.read_bytes()
size,checksum,bss,on,off,hooks=struct.unpack_from("<6I",raw,44)
code_start=68+40*hooks
assert hooks==(5 if recorder_timing else 1) and bss==65552
assert raw[code_start+size:code_start+size+4]==b"RLC1"
code=raw[code_start:code_start+size]
with mod.with_suffix(".elf").open("rb") as stream:
    elf=ELFFile(stream)
    submit=elf.get_section_by_name(".symtab").get_symbol_by_name("arw_submit")[0].entry.st_value
    assert elf.get_section_by_name(".text").data()==code
data=Path(sys.argv[1]).read_bytes() if len(sys.argv)>1 else b"II*\0"+bytes(24337148)
base,stop,stack,table=0x100000,0x118000,0x120000,0x130000
u=Uc(UC_ARCH_ARM,UC_MODE_THUMB)
u.mem_map(base,0x50000)
u.mem_write(base,code)
regs=[UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3]
def call(pc,*args):
    for r,v in zip(regs,args):u.reg_write(r,v)
    u.reg_write(UC_ARM_REG_SP,stack)
    u.reg_write(UC_ARM_REG_LR,stop+1)
    u.emu_start(base+pc,stop,count=3000000)
    assert u.reg_read(UC_ARM_REG_PC)==stop
    return u.reg_read(regs[0])

trace = bytearray()
def syscall(u,irq,_):
    global last,cursor,waits,completed
    nr=u.reg_read(UC_ARM_REG_R7)
    fd,cmd,p=[u.reg_read(r) for r in regs[:3]]
    ret=0
    if nr==5:
        path=bytes(u.mem_read(fd,40)).split(b"\0")[0]
        if pc_remote and path == b"/tmp_bt/mods/mod_loader.log":
            ret=10
        else:
            assert path in (b"/dev/raw_usb3",b"/tmp_bt/raw_usb3")
            ret=0xfffffffe if path==b"/dev/raw_usb3" and case!="single" else 9
    elif nr==54:
        assert fd==9
        if cmd==0x40045201:
            assert u.mem_read(p,4)==bytes([1,0,0,0])
        elif cmd==0x80205204:
            u.mem_write(p,struct.pack("<8I",1,1,1,0,0,0,0,0))
        elif cmd==0x40f05202:
            desc=u.mem_read(p,240)
            uid,index,n,w,h,fmt,k,flags,total=struct.unpack_from("<QIIHHHHII",desc)
            assert 1<=k<=26 and total==len(data) and index==len(records)
            start=cursor
            for j in range(k):
                addr,length=struct.unpack_from("<II",desc,32+8*j)
                assert addr==0x90000000+cursor and 0<length<=8388608
                cursor+=length
            assert cursor-start==n
            records.append(rx.HEADER.pack(rx.MAGIC,64,uid,0,index,n,w,h,fmt,
                           0,k,0,flags>>16,total,0,0)+data[start:cursor])
            last=(uid,index,n+64)
        elif cmd==0xc0205203:
            uid,index,n=last
            waits+=1
            late=pc_remote and waits>20
            ready=case!="timeout" or late
            index+=case=="mismatch" and (not pc_remote or waits==1)
            completed=ready and index==last[1]
            u.mem_write(p,struct.pack("<IIQIIiI",100,int(ready),uid,
                         index,n-(case=="short"),0,1))
        else:raise AssertionError(hex(cmd))
    elif pc_remote and nr==263:
        assert fd==1
        u.mem_write(cmd,struct.pack("<II",100,waits*1000000))
    elif pc_remote and nr==19 and fd==10:
        ret=len(trace)
    elif pc_remote and nr==4 and fd==10:
        trace.extend(u.mem_read(cmd,p))
        ret=p
    else:assert (nr==6 and fd in (9,10)) or (pc_remote and nr==162)
    u.reg_write(regs[0],ret)
u.hook_add(UC_HOOK_INTR,syscall)
for case,unit,expected in [("single",len(data),0),("pages",4096,0),
                           ("short",4096,1),("mismatch",4096,2),("timeout",4096,2)]:
    records=[]
    cursor,waits,completed=0,0,False
    u.mem_write(base+size,bytes(bss))
    ext=b"".join(struct.pack("<II",0x90000000+i,min(unit,len(data)-i))
                 for i in range(0,len(data),unit))
    u.mem_write(table,ext)
    u.mem_write(stack,struct.pack("<III",len(data),6000,4000))
    args=(42,0,table,len(ext)//8)
    assert call(submit,*args)==0xffffffff
    call(on,1)
    outcome=1 if pc_remote and expected==2 else expected
    assert call(submit,*args)==(-outcome & 0xffffffff)
    if not expected:
        it=iter(records)
        assert rx.receive_frame(lambda:next(it,None))==(42,data)
    else:assert len(records)==1
    call(off,0)
    assert call(submit,*args)==0xffffffff
    print(case,len(records),"records passed")
# Run the packed hook from the actual PreWriteStill BL at a relocated base.
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_R4, UC_ARM_REG_R5, UC_ARM_REG_R6
lib=0x9000000
image=libobj.read_bytes()
u.mem_map(lib,0x1400000)
u.mem_write(lib,image[:0x135dd8c])
target,length,fix=struct.unpack_from("<IBB",raw,68)
site=lib+target-0x06592000
assert bytes(u.mem_read(site,length))==raw[76:76+length]
patch=bytearray(raw[92:92+length])
struct.pack_into("<I",patch,fix,base+struct.unpack_from("<I",patch,fix)[0])
u.mem_write(site,bytes(patch))
frame=0x140000
msg=frame+0x2980
sync=frame+0x4000
route=frame+0x7000
def put(addr,value):
    u.mem_write(addr,struct.pack("<I",value))
def word(addr):
    return struct.unpack("<I",u.mem_read(addr,4))[0]
put(frame+16,frame+300)
put(frame+12,42)
put(frame+0x9c,sync)
put(route+48,2)
put(route+28,0x4200)
put(table,0x90000000)
put(table+4,len(data))
u.mem_write(table+16,b"DSC00001.ARW\0")
u.mem_write(table+32,struct.pack("<4I",len(data),4,6048,4024))
def api(u,pc,sz,_):
    a,b,c=[u.reg_read(r) for r in regs[:3]]
    offlib=pc-lib
    ret=0
    if offlib==0x10b630:
        if b==0x1019 or c==43:return_value=0
        else:
            assert c=={0x3000:38,0x3001:38,0x3002:38,0x3003:8,0x3005:35,0x5008:40}[b]
            assert a==(frame+300 if b==0x5008 else msg)
            return_value=b
        ret=return_value
    elif offlib==0x10ecfc: ret=1
    elif offlib==0x10c148: ret={0x3001:table,0x3002:table+4,0x3000:table+8}[a]
    elif offlib==0x1096e8: ret=len(data)
    elif offlib==0x108f98: ret=table+16
    elif offlib==0x108604: ret=table+32
    elif offlib==0x10801c:
        if pc_remote and records:
            assert completed
        frees.append(a)
    elif offlib==0x10ec70: pass
    elif offlib==0xa18668:
        assert u.reg_read(UC_ARM_REG_R6)==0x9bf56c
        assert u.reg_read(UC_ARM_REG_SP)==stack-48
        assert u.reg_read(UC_ARM_REG_R4)==frame and u.reg_read(UC_ARM_REG_R5)==msg
        u.emu_stop()
        return
    elif offlib==0xa1d902 or offlib==0xa1d94e:
        u.emu_stop()
        return
    elif offlib==0x10bcb0:signals.append(1)
    elif offlib in (0x1aec48,0x1aec56,0xa01f68):pass
    elif offlib==0x10e2e0:raise AssertionError("unexpected wait")
    else:return
    u.reg_write(regs[0],ret)
    u.reg_write(UC_ARM_REG_PC,u.reg_read(UC_ARM_REG_LR))
u.hook_add(UC_HOOK_CODE,api,begin=lib,end=lib+0x13fffff)
put(table+8,123)
for case in ["jpeg","mixed","raw","short","timeout","mismatch"] + (["padded","sd"] if pc_remote else []):
    records,frees,signals=[],[],[]
    cursor,waits,completed=0,0,False
    u.mem_write(base+size,bytes(bss))
    call(on,1)
    put(route+28,0x4100 if case=="sd" else 0x4200)
    put(table+4,len(data)+(1280 if case=="padded" else 0))
    put(sync+0x2044,0)
    put(sync+0x204c,99)
    u.mem_write(msg+0x2d,bytes([case in ("mixed","jpeg"),case!="jpeg"]))
    u.reg_write(UC_ARM_REG_SP,stack)
    u.reg_write(UC_ARM_REG_R4,frame)
    u.reg_write(UC_ARM_REG_R5,route)
    u.reg_write(regs[0],frame)
    u.reg_write(regs[1],msg)
    u.emu_start(lib+0xa1d8eb,stop,count=100000)
    pc=u.reg_read(UC_ARM_REG_PC)-lib
    print("delivery",case,hex(pc),frees,signals)
    if case in ("jpeg","mixed","sd"):
        assert pc==0xa18668 and not records and not frees
    elif case in ("raw","padded"):
        assert pc==0xa1d902 and signals==[1] and frees==[123]
        assert word(sync+0x2044)==word(sync+0x204c)==0
        assert rx.receive_frame(iter(records).__next__)[1]==data
    else:
        assert pc==0xa1d94e and not signals and frees==([123] if case=="short" or pc_remote else [])

if pc_remote:
    assert b"remote_trace_version 00000002\n" in trace
    assert b"remote_enter 00004200\n" in trace
    if timing:
        assert b"remote_enter_ms " in trace
        assert b"remote_usb_ms 00000001\n" in trace
    assert b"remote_usb_result 00000000\n" in trace

if recorder_timing:
    from unicorn.arm_const import UC_ARM_REG_APSR, UC_ARM_REG_R8, UC_ARM_REG_R9
    from unicorn.arm_const import UC_ARM_REG_R10, UC_ARM_REG_R11, UC_ARM_REG_R12

    reloc = raw[code_start+size:]
    lib_count, word_count = struct.unpack_from("<HH",reloc,4)
    assert (lib_count, word_count) == (1,4)
    ref_base, _, name = struct.unpack_from("<II24s",reloc,8)
    assert name.rstrip(b"\0") == b"libObj.so"
    for offset in struct.unpack_from("<4I",reloc,40):
        put(base+offset,word(base+offset)-ref_base+lib)

    compared = regs + [UC_ARM_REG_R4, UC_ARM_REG_R5, UC_ARM_REG_R6, UC_ARM_REG_R7,
                       UC_ARM_REG_R8, UC_ARM_REG_R9, UC_ARM_REG_R10, UC_ARM_REG_R11,
                       UC_ARM_REG_R12, UC_ARM_REG_LR, UC_ARM_REG_SP, UC_ARM_REG_APSR]

    def replay(site, instructions, phase):
        u.mem_write(site,instructions)
        u.ctl_remove_cache(site,site+len(instructions))
        u.mem_write(stack-0x100,bytes(0x100))
        for n, reg in enumerate(compared):
            u.reg_write(reg,n+10)
        u.reg_write(UC_ARM_REG_R7,stack-0x2a00)
        u.reg_write(UC_ARM_REG_SP,stack)
        u.reg_write(UC_ARM_REG_APSR,0x90000000)
        u.emu_start(site|1,site+12,count=10000)
        assert u.reg_read(UC_ARM_REG_PC)==site+12
        snapshot = [u.reg_read(reg) for reg in compared]
        # Compare the bytes the stock prologue pushed, excluding probe scratch.
        saved = bytes(u.mem_read(stack-36,36)) if phase != b"pc_prewrite_leave_ms" else b""
        return snapshot,saved

    assert b"pc_recorder_timing 00000001\n" in trace
    assert b"pc_shot_id 0000002a\n" in trace
    assert trace.count(b"pc_usb_complete_ms ")==trace.count(b"pc_dmm_released_ms ")==2
    for index, phase in enumerate((b"pc_dispatch_ms",b"pc_prewrite_ms",
                                  b"pc_transfer_cmp_ms",b"pc_prewrite_leave_ms"),1):
        record=68+40*index
        target,length,fix=struct.unpack_from("<IBB",raw,record)
        address=lib+target-ref_base
        original=raw[record+8:record+8+length]
        patch=bytearray(raw[record+24:record+24+length])
        struct.pack_into("<I",patch,fix,base+struct.unpack_from("<I",patch,fix)[0])
        assert bytes(u.mem_read(address,length))==original
        expected,saved=replay(address,original,phase)
        n=len(trace)
        actual,patched_saved=replay(address,bytes(patch),phase)
        saved_bytes={b"pc_dispatch_ms":24,b"pc_prewrite_ms":36,
                     b"pc_transfer_cmp_ms":20,b"pc_prewrite_leave_ms":0}[phase]
        assert actual==expected and (not saved_bytes or patched_saved[-saved_bytes:]==saved[-saved_bytes:])
        assert trace[n:].startswith(phase+b" ")
        print(phase.decode(),"stock registers, flags, stack and resume verified")

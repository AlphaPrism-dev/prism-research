"""Unicorn client + real libMWF SendAndRecv. Mock OSAL, message storage, USB and DMM."""
import struct
import subprocess
from tempfile import TemporaryDirectory
from pathlib import Path
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import *
import verify_pool_usb as pool
from build_mwf import build, mwf, ELFFile, LD

usb = pool.usb
u = usb.u
B, M = 0x300000, 0x400000
u.mem_map(B,0x10000)
u.mem_map(M,0x100000)
u.mem_write(M,mwf.read_bytes())
with TemporaryDirectory() as tmp:
    obj, imports = build(Path(tmp))
    with mwf.open("rb") as f:
        addr = {s.name: M+s.entry.st_value for s in ELFFile(f).get_section_by_name(".dynsym").iter_symbols()
                if s.name in imports}
    elf = Path(tmp)/"client.elf"
    stubs = Path(tmp)/"stubs.o"
    asm = ".syntax unified\n.thumb\n" + "".join(
        f".global {n}\n.thumb_func\n{n}: bx lr\n" for n in imports)
    subprocess.run(["arm-none-eabi-as","-mcpu=cortex-a5","-o",stubs,"-"],input=asm,text=True,check=True)
    subprocess.run([LD, "-Ttext=0x300000", "-Tbss=0x308000","-e","mwf_pool_attach",
                    obj,stubs,"-o",elf],check=True)
    with elf.open("rb") as f:
        image = ELFFile(f)
        u.mem_write(B,image.get_section_by_name(".text").data())
        for sym in image.get_section_by_name(".symtab").iter_symbols():
            if sym.name in addr:
                target = addr[sym.name]|1
                pc = sym.entry.st_value & ~1
                u.hook_add(UC_HOOK_CODE,lambda cpu,p,s,t: cpu.reg_write(UC_ARM_REG_PC,t),
                           target,begin=pc,end=pc)
            if sym.name.startswith(("mwf_pool_","mlv2_frame_","raw_writer_")):
                usb.symbols[sym.name] = sym.entry.st_value-usb.base
session, writer, slot, packet, buf = [B+i for i in (0x9000,0x9100,0x9200,0xa008,0xb000)]
def put(p,*args):
    u.mem_write(p,struct.pack("<%dI"%len(args),*args))
def words(p,n):
    return struct.unpack("<%dI"%n,u.mem_read(p,4*n))

messages, params = {}, {}
base_references = 0
group_hold = 0
def exchange():
    tag,req,reply=words(packet,3)
    assert tag==0x504c5453 and words(packet-4,1)==(0,)
    cat,cmd,fields=messages[req]
    assert cat==0x6108 and cmd in (0x1009,0x100b)
    trace.append(cmd)
    expected={0x1002:(8,0x4000),0x1003:(8,uid)}
    if cmd==0x1009:
        expected.update({0x3001:(7,2),0x5002:(1,0),0x1007:(1,1)})
    assert fields==expected
    status=5 if case=="rejected" or (case=="release_error" and cmd==0x100b) else 0
    result=messages[reply][2]
    if case=="no_status": return
    result[0x1001]=(7,status)
    if status: return
    if cmd==0x100b:
        assert pool.w(pool.cell+0x170)==base_references+1
        pool.pool_command(0x100b)
        return
    assert pool.acquire(0,other=base_references,group=group_hold,choice=0 if case=="missing" else 1)==(case!="missing")
    assert pool.uid==uid and pool.w(pool.cell+0x170)==base_references+1
    if case=="missing": return
    result[0x3010]=(41,buf)
    raw={}
    messages[buf]=(0,0,raw)
    for i,k in enumerate((0x5007,0x5008)):
        p=buf+128+i*512
        put(p+16,*pool.outputs[k])
        put(p,p+16,0,4*len(pool.outputs[k]))
        raw[k]=(40,p)

def hook(cpu,pc,size,name):
    a,b,c,d=[cpu.reg_read(r) for r in (UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3)]
    rc=0
    if name=="alloc":
        assert (a,c,d)==(0x13583cf,12,1)
        put(b,packet)
    elif name=="copy":
        cpu.mem_write(a,bytes(cpu.mem_read(b,c)))
        rc=a
    elif name=="recv_id": rc=words(a+8,1)[0]
    elif name=="sync":
        assert (a,b)==(0x13583cf,packet)
        exchange()
    elif name=="free": assert b==packet
    elif name=="convert": rc=b
    elif "EventWrapperD1" in name: pass
    elif "ObjMsgC1" in name: messages[a]=(b,c,{}) if name.endswith("jj") else (0,0,{})
    elif "ObjMsgD1" in name:
        if 0x3010 in messages[a][2]: messages.pop(buf)
        del messages[a]
    elif "ParamStd" in name:
        if "C1E" in name:
            params[a]=({"j":8,"i":7,"b":1}[name[-1]],b)
        else: del params[a]
    elif "AddParam" in name: messages[a][2][b]=params[c]
    elif "GetParam" in name:
        entry=messages[a][2].get(b)
        if entry and entry[0]==c:
            if c in (40,41): rc=entry[1]
            else:
                rc=buf+2048
                put(rc,entry[1])
    else: raise AssertionError(name)
    cpu.reg_write(UC_ARM_REG_R0,rc)
    cpu.reg_write(UC_ARM_REG_PC,cpu.reg_read(UC_ARM_REG_LR))

for name,p in addr.items():
    if any(key in name for key in ("SendAndRecv","WrapperC1","SetSendId","GetValue","GetSize")):
        continue
    u.hook_add(UC_HOOK_CODE,hook,name,begin=p&~1,end=p&~1)
for off,name in {0x1cb78:"alloc",0x1cb94:"copy",0x1c2b4:"recv_id",0x1e12c:"sync",
                 0x1e18c:"free",0x1c12c:"convert"}.items():
    u.hook_add(UC_HOOK_CODE,hook,name,begin=M+off,end=M+off)

def call(name,a,b=0,c=0,d=0):
    u.reg_write(UC_ARM_REG_R2,c)
    u.reg_write(UC_ARM_REG_R3,d)
    try: rc=usb.call(name,a,b)
    except Exception:
        print(hex(u.reg_read(UC_ARM_REG_PC)),hex(u.reg_read(UC_ARM_REG_LR)))
        raise
    return rc if rc<2**31 else rc-2**32

def deliver(shot_field, uid_field):
    outer, inner = buf+3000, buf+3100
    fields={0x10000003:(41,inner),0x10000018:(8,int.from_bytes(uid_field,'little'))}
    messages[outer]=(0,0,fields)
    messages[inner]=(0,0,{0x1000:(8,int.from_bytes(shot_field,'little'))})
    def emit(port=0x4000,status=0):
        return call("mwf_pool_registered",session,port,status,outer)
    try:
        if i==0:
            assert emit(status=1)==emit(port=1)==1
            for key in (0x10000019,0x1000001a):
                fields[key]=(8,uid+1)
                assert emit()==1
                del fields[key]
            for key in list(fields):
                saved=fields.pop(key)
                assert emit()==1
                fields[key]=saved
            assert not trace and not usb.records
        result.append(emit())
        if result[-1]==-2: assert emit()==-3
    finally:
        del messages[outer], messages[inner]

import verify_pseudo_media as recorder
for i,case in enumerate(["ok"]*11+["missing","rejected","timeout","release_error","no_status"]):
    if case=="no_status":
        # Independent fresh process fixture after an indeterminate release.
        u.mem_write(session,bytes(0x400))
        u.mem_write(B+0x8000,bytes(20))
    if i==0 or case!="ok":
        assert call("mwf_pool_attach",session,0x4000,writer,slot)==0
    trace=[]
    uid=pool.uid+1
    usb.records,usb.cursor,usb.case=[],0,case
    result=[]
    if case=="ok":
        recorder.uid,recorder.shot=uid,42+i
        recorder.trial((0,6,7)[i%3],registered=deliver)
    else:
        deliver(struct.pack("<I",42+i),struct.pack("<I",uid))
    rc,=result
    if case not in ("rejected","no_status"):
        # The borrowed registration objects are gone before IO starts.
        assert rc==-2 and trace==[0x1009] and not usb.records
        assert pool.w(pool.cell+0x170)==1
        assert call("mwf_pool_detach",session,writer,slot)<0
        assert call("raw_writer_stop",writer)==-3
        rc=call("mlv2_frame_poll",slot)
    if case=="timeout":
        assert rc==-2 and trace==[0x1009] and pool.w(pool.cell+0x170)==1
        assert call("mwf_pool_detach",session,writer,slot)<0
        usb.case="late"
        rc=call("mlv2_frame_poll",slot)
    assert rc=={"ok":0,"no_status":-4,"release_error":-4}.get(case,-1),(case,rc)
    assert call("mlv2_frame_poll",slot)==1
    assert not messages and not params
    if case=="ok":
        it=iter(usb.records)
        assert usb.rx.receive_frame(lambda:next(it,None))==(42+i,usb.data)
    if case in ("no_status","rejected"):
        assert trace==[0x1009] and not usb.records
    elif case=="release_error":
        assert trace==[0x1009,0x100b] and pool.w(pool.cell+0x170)==1
    else:
        assert trace==[0x1009,0x100b] and pool.w(pool.cell+0x170)==0 and pool.present
    if case in ("release_error","no_status"):
        prev=trace.copy()
        assert call("mlv2_frame_registered",slot,100,uid)==-4
        assert call("mwf_pool_detach",session,writer,slot)<0 and trace==prev
    elif i>=10:
        assert call("mwf_pool_detach",session,writer,slot)==0
    print(case,"passed",list(map(hex,trace)))

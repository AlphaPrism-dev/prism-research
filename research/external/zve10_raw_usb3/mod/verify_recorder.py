"""Execute the packaged recorder trampoline and USB observer with mock hardware."""
import struct
import sys
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import *
import verify_mwf_pool as fixture
from build_recorder import ORIGINAL, SITE, mwf, package
from mods.tools.pack_mod_v2 import fnv1a_32

u, usb, pool = fixture.u, fixture.usb, fixture.pool
usb_only="--usb-only" in sys.argv
mod=package(usb_only).read_bytes()
length,checksum,bss,on,off,count=struct.unpack_from("<6I",mod,44)
assert count==(2 if usb_only else 1) and off==on and length+bss<=0x4000
start=68+40*count
image=bytearray(mod[start:start+length])
assert fnv1a_32(image)==checksum
reloc=mod[start+length:]
magic,nlib,nrel=struct.unpack_from("<IHH",reloc)
assert nlib==2 and nrel==(25 if usb_only else 23)
base, obj_base=0x510000,0x9000000
bases={b"libMWF.so":fixture.M,b"libObj.so":obj_base}
bias=[]
for i in range(nlib):
    low,high,name=struct.unpack_from("<II24s",reloc,8+32*i)
    bias.append(bases[name.rstrip(b"\0")]-low)
    if name.startswith(b"libObj.so"): obj_delta=bias[-1]
for i in range(nrel):
    word,=struct.unpack_from("<I",reloc,8+32*nlib+4*i)
    index,offset=word>>24,word&0xffffff
    value,=struct.unpack_from("<I",image,offset)
    struct.pack_into("<I",image,offset,value+bias[index])
u.mem_map(base,0x4000)
u.mem_write(base,bytes(image))
u.mem_map(obj_base+0x100000,0xA00000)
original=mwf.with_name("libObj.so").read_bytes()
u.mem_write(obj_base+0x100000,original[0x100000:0xb00000])
for i in range(count):
    target,size,fix,orig,jump=struct.unpack_from("<IBB2x16s16s",mod,68+40*i)
    site=target+obj_delta
    assert u.mem_read(site,size)==orig[:size]
    patch=bytearray(jump[:size])
    entry,=struct.unpack_from("<I",patch,fix)
    struct.pack_into("<I",patch,fix,base+entry)
    u.mem_write(site,bytes(patch))

worker=[]
def pthread(cpu,pc,size,_):
    a,b,c,d=[cpu.reg_read(r) for r in (UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3)]
    if pc==obj_base+0x10C7C8:
        assert b==0
        fixture.put(a,33)
        worker.append((c,d))
    else: assert a==33
    cpu.reg_write(UC_ARM_REG_R0,0)
    cpu.reg_write(UC_ARM_REG_PC,cpu.reg_read(UC_ARM_REG_LR))
for offset in (0x10C7C8,0x10A1B4):
    addr=obj_base+offset
    u.hook_add(UC_HOOK_CODE,pthread,begin=addr,end=addr)

def run(entry,stop=usb.stop,**regs):
    u.reg_write(UC_ARM_REG_SP,usb.stack)
    u.reg_write(UC_ARM_REG_LR,usb.stop+1)
    for reg,v in regs.items():
        u.reg_write(globals()["UC_ARM_REG_"+reg],v)
    u.emu_start(entry,stop,count=400000)
    assert u.reg_read(UC_ARM_REG_PC)==stop and u.reg_read(UC_ARM_REG_SP)==usb.stack

if usb_only:
    import verify_local_release as native
    frame,rec,manager,media,port = range(0x520000,0x548000,0x8000)
    u.mem_map(frame,0x30000)
    fixture.put(rec+0xf0,manager)
    fixture.put(manager+4,media)
    fixture.put(media+0xc,port)
    fixture.put(port+0x10,0x4000)
    def write_path(target,status=0,format_id=1):
        fixture.put(frame+0xd60,format_id)
        run(obj_base+0xA19C6D,obj_base+target,R5=rec,R7=frame,R6=0)
        assert u.reg_read(UC_ARM_REG_R6)==status
    write_path(0xA19C7A) # disabled
    run(base+on,R0=1)
    assert len(worker)==1
    assert usb.trace_lines[-1]=="enabled 00000001"
    write_path(0xA19C7A,format_id=0) # JPEG
    run(obj_base+0xA19EA9,obj_base+0xA19EB4,R7=frame,R0=9)
    fixture.put(frame+0x2b60,1)
    fixture.put(frame+0x2a34,0)
    fixture.base_references=1
    fixture.trace=[]
    usb.records,usb.cursor,usb.case=[],0,"offline"
    fixture.put(frame+0x2b04,pool.uid+1)
    write_path(0xA19E18,status=0x12810001)
    assert not fixture.trace and not usb.records
    assert usb.trace_lines[-1]==f"usb_unavailable {pool.uid+1:08x}"
    run(obj_base+0xA19EA9,obj_base+0xA19EC2,R7=frame,R0=9)
    def retire_stock_frame(uid):
        run(obj_base+0xA19EA9,obj_base+0xA19EC2,R7=frame,R0=9)
        # Execute Sony's direct branch, with native pool handlers invoked
        # from the captured RPCs in the pool emulator.
        native.reset(9)
        native.put(native.port+16,0x4000)
        native.put(native.frame+0x2b04,uid)
        native.run(0xa19ec2,0xa19ee2)
        retirement=[(cmd,int.from_bytes(kv[0x1003],"little")) for _,cmd,kv in native.h.trace]
        assert retirement==[(0x100b,uid),(0x1007,uid)]
        assert native.word(native.port+4)==native.word(native.port+12)==8
        for cmd,_ in retirement:
            pool.pool_command(cmd)

    # A successful GetImage can omit 0x3010, as in the live local RAW shot.
    fixture.case,usb.case="missing","ok"
    fixture.trace=[]
    fixture.uid=pool.uid+1
    fixture.put(frame+0x2b04,fixture.uid)
    write_path(0xA19E18,status=0x12810001)
    assert fixture.trace==[0x1009,0x100b] and not usb.records
    assert f"missing_raw {fixture.uid:08x}" in usb.trace_lines
    assert pool.w(pool.cell+0x170)==1
    retire_stock_frame(fixture.uid)
    assert pool.w(pool.cell+0x170)==pool.w(pool.cell+0x198)==0
    assert pool.events.count(("close_free",153))==1

    for n in range(13):
        fixture.case="ok"
        usb.case="timeout" if n==12 else "ok"
        fixture.group_hold=int(n==11)
        fixture.trace=[]
        fixture.uid=pool.uid+1
        shot=n+99
        fixture.put(frame+8,shot)
        fixture.put(frame+0x2b04,fixture.uid)
        usb.records,usb.cursor=[],0
        write_path(0xA19E18,status=0x12810001 if n==12 else 0)
        assert fixture.trace==([0x1009] if n==12 else [0x1009,0x100b])
        assert pool.w(pool.cell+0x170)==(2 if n==12 else 1)
        if n!=12:
            chunks=iter(usb.records)
            assert usb.rx.receive_frame(lambda:next(chunks,None))==(shot,usb.data)
        retire_stock_frame(fixture.uid)
        assert pool.w(pool.cell+0x170)==int(n==12)
        assert pool.events.count(("close_free",153))==int(n<11)
        assert pool.w(pool.cell+0x198)==(0 if n<11 else 153)
    run(base+off,R0=0)
    usb.case="late"
    fixture.base_references=0
    entry,arg=worker[0]
    run(entry,R0=arg)
    assert fixture.trace==[0x1009,0x100b]
    assert pool.w(pool.cell+0x170)==pool.w(pool.cell+0x198)==0
    assert pool.events.count(("close_free",153))==1
    assert not fixture.messages and not fixture.params
    assert "writer_result 00000000" in usb.trace_lines
    assert len(usb.trace_lines)==17 # One disabled-hook fixture event, then the capped activation.
    print("Missing RAW reply retired cleanly, 11 USB-only frames streamed, group and late DMA behavior verified")
    sys.exit(0)

site=obj_base+SITE
outer,inner,frame=fixture.buf+3000,fixture.buf+3100,fixture.buf+3240
def recorder(status,port):
    fixture.put(frame+8,port)
    run(site+1,obj_base+(0xA1E098 if status else SITE+len(ORIGINAL)),
        R0=status,R1=12,R2=13,R3=14,R4=outer,R6=15,R7=frame,R12=16)
    for reg,v in {"R0":status,"R1":12,"R2":13 if status else port,"R3":14,"R4":outer,
                  "R6":status,"R7":frame,"R12":16,"LR":usb.stop+1}.items():
        assert u.reg_read(globals()["UC_ARM_REG_"+reg])==v
    assert bool(u.reg_read(UC_ARM_REG_CPSR)&(1<<30))==(not status and port==0x4000)

fixture.trace=[]
fixture.uid=pool.uid+1
fixture.case=usb.case="ok"
usb.records,usb.cursor=[],0
fixture.messages[outer]=(0,0,{0x10000003:(41,inner),0x10000018:(8,fixture.uid)})
fixture.messages[inner]=(0,0,{0x1000:(8,72)})
recorder(0,0x4000)
assert not fixture.trace and not worker
run(base+on,R0=1)
assert len(worker)==1
recorder(7,0x4000)
assert not fixture.trace
recorder(0,0x4000)
recorder(0,0x4000)  # drop while one reference is held
assert fixture.trace==[0x1009] and not usb.records
assert pool.present and pool.w(pool.cell+0x170)==1
del fixture.messages[inner],fixture.messages[outer]
run(base+off,R0=0)
entry,arg=worker[0]
run(entry,R0=arg)
assert fixture.trace==[0x1009,0x100b] and pool.w(pool.cell+0x170)==0 and pool.present
chunks=iter(usb.records)
assert usb.rx.receive_frame(lambda:next(chunks,None))==(72,usb.data)
assert not fixture.messages and not fixture.params
recorder(0,0x4000)
assert fixture.trace==[0x1009,0x100b]
print("Packed hook, displaced instructions, worker drain and byte-exact ARW passed")

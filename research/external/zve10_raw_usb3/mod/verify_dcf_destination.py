"""Run from pmca-re. Offline only. Synthetic component boundaries and addresses."""
from pathlib import Path
import struct,hashlib
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB
from unicorn.arm_const import *
lib=Path(".local/dumps/camera_2025/usr/usr/lib/libmpr.so").read_bytes()
stock=Path(".local/captures/stock-1e8a52235a7f.arw").read_bytes()
assert hashlib.sha256(stock).hexdigest()=="1e8a52235a7f4e6eaf0b54509142b228934a74f6ee2c78f8aefca3655948b57e"
print("libmpr SHA256",hashlib.sha256(lib).hexdigest())
u=Uc(UC_ARCH_ARM,UC_MODE_THUMB)
u.mem_map(0x440000,0x50000)
u.mem_write(0x440000,lib[0x440000:0x490000])
u.mem_write(0x44fe34,b"\x70\x47") # diagnostic logger only
u.mem_map(0x100000,0x20000)
def put(a,*words): u.mem_write(a,struct.pack("<%dI"%len(words),*words))
def get(a): return int.from_bytes(u.mem_read(a,4),"little")
def run(start,end):
    try: u.emu_start(start|1,end,count=30000)
    except Exception:
        print(hex(u.reg_read(UC_ARM_REG_PC)),hex(u.reg_read(UC_ARM_REG_LR)),get(frame+0x230))
        raise
    assert u.reg_read(UC_ARM_REG_PC)==end
reg=u.reg_write
frame,info,ctx,sp=0x110000,0x102000,0x101000,0x10ffe0
reg(UC_ARM_REG_R7,frame)
reg(UC_ARM_REG_SP,sp)
reg(UC_ARM_REG_R5,0x104000)
put(frame+0x110,0x105000)
put(0x105000,0x104000+6144)
run(0x4818fa,0x481920)
assert bytes(u.mem_read(0x104000,8))==b"MWDI"+struct.pack("<I",6144)
print("MWDI +6144 verified with synthetic output pointer")
import test_still_sink as usb
usb.data=stock
usb.u.mem_write(usb.sink,bytes(16))
assert usb.call("mlv2_raw_start",usb.sink)==0
def resolve(addr,length):
    for base,buf in blocks.items():
        if base<=addr and addr+length<=base+len(buf):
            return buf[addr-base:addr-base+length]
    raise AssertionError((addr,length))
usb.resolve_dcf=resolve
def send(spans,uid,case="dcf"):
    usb.case=case
    usb.records,usb.done,usb.cursor=[],[],0
    raw=b"".join(struct.pack("<II",*p) for p in spans)
    usb.u.mem_write(usb.table,raw)
    usb.u.mem_write(usb.file,struct.pack("<Q9I",uid,usb.table,len(spans),
        len(stock),6048,4024,1,1,uid,usb.notify+1))
    rc=usb.call("mlv2_raw_submit",usb.sink,usb.file)
    assert usb.u.mem_read(usb.table,len(raw))==raw
    return rc
for count in (1,25,62,63):
    reg(UC_ARM_REG_R4,ctx)
    reg(UC_ARM_REG_R5,info)
    reg(UC_ARM_REG_R7,frame)
    reg(UC_ARM_REG_SP,sp)
    reg(UC_ARM_REG_R10,0)
    reg(UC_ARM_REG_R9,0)
    reg(UC_ARM_REG_R2,40960)
    put(frame+0x244,0)
    put(frame+0xc,info+0xd10,info+0xd20)
    put(frame+0x18,0x106000)
    put(frame+0x270,0x106100)
    put(frame+0x2c,len(stock))
    blocks={}
    def area(i,start,size,parts,data):
        ptr=0x107000+i*0x1000
        put(info+0xd00+16*i,0,size,ptr,parts)
        for j in range(parts):
            n=4096 if j+1<parts else size-4096*j
            addr=start+j*0x10000
            put(ptr+8*j,addr,n)
            blocks[addr]=data[4096*j:4096*j+n]
    area(0,0x90000000,45056,1,bytes(4096)+stock[:40960])
    area(1,0x91000000,512000,1,stock[40960:552960])
    strip=stock[552960:]
    padded=(len(strip)//4096+1)*4096
    area(2,0x92000000,padded,count,strip+bytes(padded-len(strip)))
    put(info+0xd24,len(strip)) # logical length differs from allocated capacity
    run(0x480c1c,0x480dee if count==63 else 0x480d68)
    if count==63:
        assert get(frame+0x230)==64 and u.reg_read(UC_ARM_REG_R6)!=0
        print("65th physical extent refused")
        continue
    total,table,n=get(sp+12),get(sp+16),get(sp+20)
    assert n==count+2 and total==len(stock)
    pairs=list(struct.iter_unpack("<II",u.mem_read(table,n*8)))
    assert pairs[0]==(0x90001000,40960)
    blocks[0x90001000]=blocks[0x90000000][4096:]
    result=b"".join(blocks[a][:length] for a,length in pairs)
    assert result[:total]==stock and len(result)==sum(x[1] for x in pairs)
    print("extents",n,"supplied file size",total,"physical bytes",len(result),"excess",len(result)-total,"trimmed bytes match")
    assert send(pairs,n)==0 and usb.done==[(n,0)]
    it=iter(usb.records)
    assert usb.rx.receive_frame(lambda:next(it,None))==(n,stock)
    assert next(it,None) is None
    print("DCF -> ARM destination -> modeled USB -> receiver",len(usb.records),"records, exact match")
for bad in [[],pairs[:-1],pairs+[(0x98000000,1)],[(0x90000000,total+4097)],
            [(0x90000000,total),(0x90000000,0)],[(0xbffffff0,total)]]:
    assert send(bad,71)==1 and not usb.records and not usb.done
blocks={0x90000000:stock}
assert send([(0x90000000,total),(0x98000000,4096)],72)==0
assert usb.done==[(72,0)] and usb.cursor==total
assert send([(0x90000000,total)],73,"timeout")==0xfffffffe and not usb.done
assert usb.call("mlv2_raw_stop",usb.sink)==0xfffffffd
assert usb.call("mlv2_raw_submit",usb.sink,usb.file)==0xfffffffd
usb.case="late"
assert usb.call("mlv2_raw_poll",usb.sink)==0xffffffff and usb.done==[(73,0xffffffff)]
assert usb.call("mlv2_raw_stop",usb.sink)==0
print("Invalid lists, full trailing padding page, pending stop, resubmission and late completion passed")

# A producer supplies an operation over its untouched stock request.
from unicorn import UC_HOOK_CODE
callback=usb.notify+0x40
op=usb.file+0x100
stock_calls=[]
def stock_write(cpu,pc,size,user):
    stock_calls.append(cpu.reg_read(UC_ARM_REG_R0))
    cpu.reg_write(UC_ARM_REG_R0,0xffffffe1)
usb.u.mem_write(callback,b"\x70\x47")
usb.u.hook_add(UC_HOOK_CODE,stock_write,begin=callback,end=callback)
def route(case,expected,arw=1,complete=1,bad=False):
    usb.case=case
    usb.records,usb.done,usb.cursor=[],[],0
    stock_calls.clear()
    usb.u.mem_write(op,struct.pack("<III",callback+1,0xabc,123))
    usb.u.mem_write(usb.table,struct.pack("<II",0x90000000,total-int(bad)))
    usb.u.mem_write(usb.file,struct.pack("<Q9I",75,usb.table,1,total,
        6048,4024,arw,complete,75,usb.notify+1))
    usb.u.reg_write(UC_ARM_REG_R2,op)
    rc=usb.call("mlv2_raw_dispatch",usb.sink,usb.file)
    assert rc==(expected&0xffffffff),(case,rc)
    result=struct.unpack("<i",usb.u.mem_read(op+8,4))[0]
    if expected==1:
        assert result==-31 and stock_calls==[0xabc] and not usb.done and not usb.records
    else:
        assert result==123 and not stock_calls
        assert usb.done==([(75,rc)] if expected in (0,-1) else [])
    return rc
usb.u.mem_write(usb.sink,bytes(16))
route("dcf",1)
assert usb.call("mlv2_raw_start",usb.sink)==0
route("offline",1)
route("dcf",1,arw=0)
route("dcf",1,complete=0)
route("dcf",1,bad=True)
route("dcf",0)
assert usb.rx.receive_frame(iter(usb.records).__next__)==(75,stock)
route("short",-1)
route("timeout",-2)
route("dcf",-3)
usb.case="late"
assert usb.call("mlv2_raw_poll",usb.sink)==0xffffffff and usb.done==[(75,0xffffffff)]
assert usb.call("mlv2_raw_stop",usb.sink)==0
route("dcf",1)
print("Dispatch passed: default off, offline, JPEG, incomplete, malformed, USB, short, timeout, busy, disabled")

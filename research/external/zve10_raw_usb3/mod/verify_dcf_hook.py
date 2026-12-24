"""Run the relocated SMOD at the stock WriteRawFileDirect submission."""
import argparse, struct
from unicorn import UC_HOOK_INTR, UC_HOOK_CODE
from unicorn.arm_const import (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3,
    UC_ARM_REG_R4, UC_ARM_REG_R5, UC_ARM_REG_R6,
    UC_ARM_REG_R7, UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_PC)
parser=argparse.ArgumentParser()
group=parser.add_mutually_exclusive_group()
group.add_argument("--stock-probe",action="store_true")
group.add_argument("--replay")
options=parser.parse_args()
probe=options.stock_probe
import sys
del sys.argv[1:]  # test_still_sink treats argv[1] as its own fixture
import verify_dcf_destination as d
from build_dcf import package, site, original, routes
from mods.tools.pack_mod_v2 import fnv1a_32

u, usb = d.u, d.usb
u.mem_write(0x44fcd8,b"\x70\x47")  # End-of-operation instrumentation
mod = package(probe=probe).read_bytes()
length, checksum, bss, on, off, count = struct.unpack_from("<6I",mod,44)
assert count==(1 if probe else 3) and length+bss<0x4000
u.mem_map(0x4a5000,4096)
u.mem_write(0x4a5000,d.lib[0x4a5000:0x4a6000])
base = 0x500000
u.mem_map(base,0x4000)
offset0=68+40*count
image = bytearray(mod[offset0:offset0+length])
assert fnv1a_32(image)==checksum
reloc = mod[offset0+length:]
nrel=2 if probe else 5
assert struct.unpack_from("<HH",reloc,4)==(1,nrel)
low,high,name = struct.unpack_from("<II24s",reloc,8)
assert name.rstrip(b"\0")==b"libmpr.so"
for offset in struct.unpack_from(f"<{nrel}I",reloc,40):
    value, = struct.unpack_from("<I",image,offset)
    assert low<=value<high
    struct.pack_into("<I",image,offset,value-low)
u.mem_write(base,bytes(image))
for i,addr in enumerate([site]+([] if probe else [r[0] for r in routes])):
    target,size,fix,saved,jump=struct.unpack_from("<IBB2x16s16s",mod,68+i*40)
    assert target-low==addr and saved[:size]==u.mem_read(addr,size)
    patch=bytearray(jump[:size])
    entry,=struct.unpack_from("<I",patch,fix)
    struct.pack_into("<I",patch,fix,base+entry)
    u.mem_write(addr,bytes(patch))
    u.ctl_remove_cache(addr,addr+size)
assert u.mem_read(0x480d6c,8)==d.lib[0x480d6c:0x480d74]

trace = bytearray()
synced = []
requests = []

def driver(cpu,irq,ctx):
    global polls
    nr = cpu.reg_read(UC_ARM_REG_R7)
    if probe:
        assert nr in (5,4,6,19,118)
    fd = cpu.reg_read(UC_ARM_REG_R0)
    if nr == 5 and bytes(cpu.mem_read(fd, 32)).split(b"\0")[0] == b"/log/RawUSBOnly.trace":
        cpu.reg_write(UC_ARM_REG_R0,11)
        return
    if fd == 11 and nr in (4,6,19,118):
        result = 0
        if nr == 19:
            assert cpu.reg_read(UC_ARM_REG_R2)==2
            result = len(trace)
        elif nr == 4:
            result = cpu.reg_read(UC_ARM_REG_R2)
            trace.extend(cpu.mem_read(cpu.reg_read(UC_ARM_REG_R1),result))
        elif nr == 118:
            synced.append(len(trace))
        cpu.reg_write(UC_ARM_REG_R0,result)
        return
    assert not probe
    if nr==54 and cpu.reg_read(UC_ARM_REG_R1)==0x40f05202:
        requests.append(bytes(cpu.mem_read(cpu.reg_read(UC_ARM_REG_R2),240)))
    if cpu.reg_read(UC_ARM_REG_R7)==162:
        polls+=1
        if polls==2:
            usb.case="late"
        cpu.reg_write(UC_ARM_REG_R0,0)
        return
    usb.driver(cpu,irq,ctx)
    if usb.case=="disconnect" and cpu.reg_read(UC_ARM_REG_R7)==54 and cpu.reg_read(UC_ARM_REG_R1)==0xc0205203:
        # Model a cancelled request with a matching terminal completion.
        d.put(cpu.reg_read(UC_ARM_REG_R2)+24,(-108)&0xffffffff)

u.hook_add(UC_HOOK_INTR,driver)
def forbidden(cpu,pc,size,unused):
    raise AssertionError(f"Unexpected stock media operation at {pc:#x}")

# Include call sites so a branch into an unmapped dependency cannot
# appear to be a valid completion. Stock passthrough stops before entry.
for pc in (0x48e84a,0x48ee94,0x48eed2,0x481534,0x480e1c,0x441ef4,
           0x4801ee,0x48036c,0x480fa8,0x480fe0,0x48103a,0x48106a):
    u.hook_add(UC_HOOK_CODE,forbidden,begin=pc,end=pc)
def life(enable):
    d.reg(UC_ARM_REG_SP,d.sp)
    d.reg(UC_ARM_REG_LR,0x118001)
    d.reg(UC_ARM_REG_R0,enable)
    d.run(base+(on if enable else off),0x118000)

def skip_write():
    # Native r6 == 0 bypass loads the output pointer at 0x480d72.
    # The old jump literal displaced that load, leaving r1 as a length.
    before = bytes(trace), list(usb.records)
    d.reg(UC_ARM_REG_SP,d.sp)
    d.reg(UC_ARM_REG_R7,d.frame)
    d.put(d.frame,0,0x1000)
    d.put(d.frame+20,d.info)
    d.put(d.frame+36,0x1234)
    d.put(d.frame+0x270,0x106100)
    d.put(d.info+12,0x106200,0x106204)
    d.put(0x106100,0)
    d.put(0x106200,0,0)
    d.run(0x480c00,0x480d8e)
    assert d.get(0x106100)==2 and d.get(0x106200)==0x1234
    assert d.get(0x106204)==d.get(d.frame+44)
    assert before==(bytes(trace),usb.records)

def outer(addr, mode, end):
    d.put(0x103000,0,0,d.ctx)
    d.put(0x103040,0,0x104000,0,0,0)
    d.put(0x104000+3396,mode)
    d.put(d.info,0,0,0x106100,0x106200,0x106204,0x106208)
    d.reg(UC_ARM_REG_R0,0x103000)
    d.reg(UC_ARM_REG_R1,0x103040)
    d.reg(UC_ARM_REG_R2,d.info)
    d.reg(UC_ARM_REG_SP,0x114000)
    d.reg(UC_ARM_REG_LR,0x118001)
    d.run(addr,end)

def submit(case,expected,addr=0x48e7cc):
    global polls
    polls=0
    usb.records,usb.cursor,usb.case=[],0,case
    if expected!="stock":
        # Execute the real prologue. Supply the already formatted spans
        # at the end of the EXIF/ARW construction stage.
        outer(addr,1,0x4804d8)
        frame=u.reg_read(UC_ARM_REG_R7)
        assert d.get(frame)==1 and d.get(frame+20)==d.info
        assert bytes(u.mem_read(d.get(d.get(frame+24)),9))==b"OnMemory\0"
        d.put(frame+44,len(d.stock))
        d.put(frame+36,0x105000)
        d.put(frame+560,len(d.pairs))
        u.mem_write(frame+48,bytes(u.mem_read(d.table,len(d.pairs)*8)))
        d.reg(UC_ARM_REG_R5,frame+48)
        d.run(0x480d3a,0x118000)
        assert u.reg_read(UC_ARM_REG_SP)==0x114000
        assert u.reg_read(UC_ARM_REG_R0)==expected
        assert d.get(0x106204)==(0 if expected else len(d.stock))
        if not expected:
            assert usb.rx.receive_frame(iter(usb.records).__next__)[1]==d.stock
        if case=="timeout": assert polls==2
        return
    d.reg(UC_ARM_REG_R4,d.ctx)
    d.reg(UC_ARM_REG_R6,0x106300)
    d.put(0x106300,0x12345678)
    d.reg(UC_ARM_REG_R2,d.ctx+210)
    d.reg(UC_ARM_REG_R3,0x45)
    d.put(d.sp+24,0)
    d.reg(UC_ARM_REG_SP,d.sp)
    d.reg(UC_ARM_REG_R7,d.frame)
    d.put(d.sp+12,len(d.stock),d.table,len(d.pairs))
    d.put(d.frame+44,len(d.stock))
    d.put(0x106200,0,0)
    d.put(d.frame+20,0x102000)
    d.put(d.frame+0x270,0x106100)
    d.put(0x10200c,0x106200,0x106204)
    d.put(0x106100,0)
    d.run(site,0x480170)
    assert u.reg_read(UC_ARM_REG_SP)==d.sp
    assert [u.reg_read(r) for r in (UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3)]==[d.ctx,0x12345678,d.ctx+210,d.ctx+210]
    assert d.get(d.sp+24)==0x45 and u.reg_read(UC_ARM_REG_LR)==0x480d6d
    assert not usb.records

d.pairs=[(0x90000000,len(d.stock))]
d.put(d.table,*d.pairs[0])
submit("dcf","stock")
skip_write()
if not probe:
    for addr,_,_ in routes:
        outer(addr,1,addr+12)
        assert u.reg_read(UC_ARM_REG_SP)==0x114000-(544 if addr==0x48e7cc else 184)
life(1)
skip_write()
if probe:
    for address,marker in [(0x90000000,b"stock_probe_used 00000004"),(0x10000,b"reject_address 00010000")]:
        d.pairs=[(address,4096),(0x91000000,4096),(0x92000000,4096),(0x93000000,len(d.stock)-12288)]
        for i,pair in enumerate(d.pairs):
            d.put(d.table+i*8,*pair)
        life(1)
        start=len(trace)
        submit("dcf","stock")
        assert marker in trace[start:] and trace[start:].count(b"span_addr")==4
    print("Stock probe returned original call on valid and rejected lists without USB")
    sys.exit(0)
for addr,_,_ in routes:
    outer(addr,0,addr+12)
    outer(addr,2,0x118000)
    assert u.reg_read(UC_ARM_REG_R0)==0x12810001
    installed=bytes(u.mem_read(site,12))
    for bad in (original,installed[:8]+bytes(4)):
        u.mem_write(site,bad)
        outer(addr,1,0x118000)
        assert u.reg_read(UC_ARM_REG_R0)==0x12810001
    u.mem_write(site,installed)
    u.ctl_remove_cache(site,site+12)
submit("dcf","stock") # unrelated inner call cannot own the USB sink
submit("offline",0x12810001)
assert not usb.records
assert b"usb_ready 00000000\n" in trace
previous = bytes(trace)
life(0)
life(1)
submit("timeout",0x12810001)
assert trace.startswith(previous) and b"submit_return fffffffe\n" in trace
previous = bytes(trace)
submit("disconnect",0x12810001)
submit("short",0x12810001)
assert trace==previous
d.blocks={}
d.pairs=[]
for i in range(64):
    start=i*4096
    block=d.stock[start:start+4096] if i<63 else d.stock[start:]+bytes(1280)
    address=0x90000000+i*65536
    d.blocks[address]=block
    d.pairs.append((address,len(block)))
    d.put(d.table+i*8,address,len(block))
life(0)
life(1)
submit("dcf",0)
assert len(usb.records)==3
assert trace.count(b"dma_status 00000000\n")==3
assert trace.endswith(b"dcf_result 00000000\nmemory_return 00000000\n")
assert synced==[i+1 for i,b in enumerate(trace) if b==10]
life(0)
submit("dcf","stock")
# Recorded DCF layout from the SD probe. Payload bytes are a fixture.
d.stock=usb.data=d.stock[:0x17aab00]
d.pairs=[(0x3e024000,0x1c000),(0x17a69000,0x1000),
         (0x1885b000,0x58000),(0x96000000,0x1736000)]
d.blocks={}
offset=0
for i,(addr,n) in enumerate(d.pairs):
    d.put(d.table+i*8,addr,n)
    d.blocks[addr]=d.stock[offset:offset+n]
    offset+=n
assert offset-len(d.stock)==1280
requests.clear()
life(1)
submit("dcf",0,0x4a540c)
assert len(requests)==1 and len(usb.records)==1
req=requests[0]
assert struct.unpack_from("<H",req,22)==(6,)
assert list(struct.iter_unpack("<II",req[32:80]))==d.pairs[:3]+[
    (0x96000000,0x800000),(0x96800000,0x800000),(0x97000000,0x735b00)]
life(0)
d.put(d.table,0x3ffff000)
life(1)
submit("dcf",0x12810001)
assert len(requests)==1 and b"reject_address 3ffff000" in trace
life(0)
print("Mixed DMM replay passed, 1280 bytes trimmed, crossing rejected before queue")

if options.replay:
    from pathlib import Path
    import hashlib
    d.stock=usb.data=Path(options.replay).read_bytes()
    assert len(d.stock)==0x17aeb00
    # Only the byte count and four entries were logged on this shot.
    # Model the split using the SD probe prefix and a longer final strip.
    d.pairs[-1]=(0x96000000,0x173a000)
    offset=0
    for i,(a,n) in enumerate(d.pairs):
        d.put(d.table+i*8,a,n)
        d.blocks[a]=d.stock[offset:offset+n]
        offset+=n
    assert offset-len(d.stock)==1280
    for i,(addr,_,_) in enumerate(routes,1):
        life(1)
        start=len(trace)
        submit("dcf",0,addr)
        assert f"memory_route {i:08x}".encode() in trace[start:]
        assert trace.endswith(b"memory_return 00000000\n")
        life(0)
    print("Both sequence paths matched capture",hashlib.sha256(d.stock).hexdigest())

from unicorn import Uc, UC_ARCH_ARM, UC_MODE_ARM
from elftools.elf.elffile import ELFFile
from build_zve10 import root
for name in ("raw_usb3_composite.ko","raw_usb3.ko"):
    with (root/"research/firmware/dwc3_raw_usb3"/name).open("rb") as stream:
        elf=ELFFile(stream)
        symbol,=elf.get_section_by_name(".symtab").get_symbol_by_name("sg_validate_desc")
        code=elf.get_section(symbol["st_shndx"]).data()
        pc=0x100000+symbol["st_value"]
    k=Uc(UC_ARCH_ARM,UC_MODE_ARM)
    k.mem_map(0x100000,0x40000)
    k.mem_write(0x100000,code)
    def validate(data):
        k.mem_write(0x120000,bytes(data))
        k.reg_write(UC_ARM_REG_R0,0x120000)
        k.reg_write(UC_ARM_REG_SP,0x130000)
        k.reg_write(UC_ARM_REG_LR,0x110000)
        k.emu_start(pc,0x110000,count=5000)
        assert k.reg_read(UC_ARM_REG_PC)==0x110000
        return k.reg_read(UC_ARM_REG_R0)
    assert validate(req)==0
    for pos,value in [(32,0x3ffff000),(40,0x157ff000),(48,0x1885b001),
                      (56,0x1885b000),(56,0xffffff00),(24,0),(20,6<<16|1)]:
        bad=bytearray(req)
        struct.pack_into("<I",bad,pos,value)
        assert validate(bad)==0xffffffea,(pos,value)
    print(name,"compiled ARM validator accepted mixed ARW and rejected invalid requests")
trace.extend(b"x"*(8192-len(trace)))
life(1)
assert len(trace)==8192
print("Packed DCF hook passed native bypass ON/OFF, stock, offline, late completion, short transfer and 64-extent ARW")

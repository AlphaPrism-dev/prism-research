"""Offline ZV-E10 image request tests. Run from the pmca-re root."""
from hashlib import sha256
from pathlib import Path
import struct
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_CODE
from unicorn.arm_const import (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2,
    UC_ARM_REG_R4, UC_ARM_REG_R5, UC_ARM_REG_R6, UC_ARM_REG_R7, UC_ARM_REG_R9,
    UC_ARM_REG_R10, UC_ARM_REG_R11, UC_ARM_REG_SP, UC_ARM_REG_PC, UC_ARM_REG_LR)

image=Path(".local/dumps/camera_2025/usr/usr/lib/libObj.so").read_bytes()
assert sha256(image).hexdigest()=="bc0deb2f0e94218752e42ce6f5a3576d7456971eb63fbde705ffbd9b3a7fdeea"
u=Uc(UC_ARCH_ARM,UC_MODE_THUMB)
base=0x9000000
u.mem_map(base,(len(image)+4095)&~4095)
u.mem_write(base,image)
cell,stack,buf=0x210000,0x220000,0x230000
u.mem_map(0x200000,0x40000)
read,write=u.reg_read,u.reg_write

def run(start,end):
    u.emu_start(base+start+1,base+end,count=3000)
    assert read(UC_ARM_REG_PC)==base+end, hex(read(UC_ARM_REG_PC)-base)

def external(uc,pc,size,ctx):
    target=pc-base
    if target==0x10d2d0:
        fields.append(read(UC_ARM_REG_R1))
    elif target==0xd86174:
        builders.append("raw")
    # The message library and auxiliary image builders are external to the
    # selection test. Simulate missing JPEG previews and a failed RAW build.
    write(UC_ARM_REG_R0,buf if target==0x108f98 else
          int(target in (0xd84a4c,0xd84f28,0xd86174)))
    write(UC_ARM_REG_PC,read(UC_ARM_REG_LR))

for target in (0x10d2d0,0x10d980,0x10bca0,0x10a134,0x10f25c,0x10dab0,
               0x108f98,0x10c42c,0x10e910,0x108e98,0x10b464,0x10acac,
               0xd84a4c,0xd84f28,0xd86174):
    u.hook_add(UC_HOOK_CODE,external,begin=base+target,end=base+target)
write(UC_ARM_REG_R7,stack)
run(0xa01728,0xa0172e)
request=read(UC_ARM_REG_R1)
run(0xa01732,0xa0173e)
assert request==1 and read(UC_ARM_REG_R1)==0x3001
print("Writer GetImage request 0x3001 =",request)
for kind in (request,2):
    for retain in (0,1):
        fields,builders=[],[]
        u.mem_write(cell,bytes(0x1b8))
        for reg,val in [(UC_ARM_REG_R4,cell),(UC_ARM_REG_R5,cell+0x400),
                        (UC_ARM_REG_R6,0),(UC_ARM_REG_R7,stack),(UC_ARM_REG_R9,kind),
                        (UC_ARM_REG_R10,0),(UC_ARM_REG_R11,retain),(UC_ARM_REG_SP,stack-32)]:
            write(reg,val)
        run(0xd8e394,0xd8ea14)
        refs=int.from_bytes(u.mem_read(cell+0x170,4),"little")
        assert refs==retain
        assert (0x3005 in fields)==(kind==1)
        assert builders==(["raw"] if kind==2 else [])
        print(kind, "retain",retain,"refs",refs,"fields",list(map(hex,fields)),"builders",builders)

# Verify RAW component mapping on the non-chain branch with invented addresses.
for start,end,desc,reg,origin,size_reg,size in [
        (0xd86f3c,0xd86f4c,0xf0,UC_ARM_REG_R0,UC_ARM_REG_R10,None,552960),
        (0xd8703e,0xd87052,0x110,UC_ARM_REG_R10,UC_ARM_REG_R11,UC_ARM_REG_R9,24337152)]:
    write(UC_ARM_REG_R4,cell)
    write(reg,buf)
    write(origin,0x30000000)
    if size_reg: write(size_reg,size)
    u.mem_write(buf+12,struct.pack("<II",0x12340,size))
    run(start,end)
    pair=struct.unpack("<II",u.mem_read(cell+desc,8))
    assert pair==(0x30012340,size)
    print("StillInfo",hex(0xc10+desc),"synthetic mapped pair verified")

# Exercise the file format boundary with supplied, synthetic chain data.
# No physical addresses from a live device are used here.
def serialize(raw, prefix, chain):
    def put(addr,*values):
        u.mem_write(addr,struct.pack("<"+"I"*len(values),*values))
    mapped=buf+0x400
    table=buf+0x600
    result=buf+0x900
    meta=buf+0xb00
    put(cell+0x28,buf)
    put(buf+0x3c,mapped)
    u.mem_write(mapped,(b"MWDI"+struct.pack("<I",prefix)) if prefix else raw[:8])
    put(table,*[v for pair in chain for v in pair])
    put(stack+0x24,len(chain))
    put(stack+0x14,len(raw)+prefix)
    for r,v in [(UC_ARM_REG_R5,cell),(UC_ARM_REG_R6,0),(UC_ARM_REG_R7,stack),
                (UC_ARM_REG_R9,table)]:
        write(r,v)
    run(0xd864ce,0xd86546)
    # Stand in for ParamArray allocation and the mapping configuration query.
    for r,v in [(UC_ARM_REG_R0,0),(UC_ARM_REG_R4,result),(UC_ARM_REG_R11,meta)]:
        write(r,v)
    run(0xd8656e,0xd865ba)
    top,size,n=struct.unpack("<III",u.mem_read(result,12))
    assert (top,size)==(mapped+prefix,len(raw))
    assert struct.unpack("<II",u.mem_read(meta,8))==(size,4)
    pairs=list(struct.iter_unpack("<II",u.mem_read(result+12,8*n)))
    assert sum(length for _,length in pairs)==size
    return pairs,bytes(u.mem_read(result,12+8*n)),bytes(u.mem_read(meta,32))

stock=Path(".local/captures/stock-1e8a52235a7f.arw").read_bytes()
assert stock[:4]==b"II*\0"
for prefix in (0,4096,6144):
    chain=[(0x90000000,4096),(0x92000000,8192),(0x94000000,len(stock)+prefix-12288)]
    pairs,file_param,meta_param=serialize(stock,prefix,chain)
    source=bytes(prefix)+stock
    blocks={}
    for addr,n in chain:
        blocks[addr]=source[:n]
        source=source[n:]
    def resolve(addr,n):
        for start,block in blocks.items():
            if start<=addr and addr+n<=start+len(block):
                return block[addr-start:addr-start+n]
        raise AssertionError("extent outside synthetic chain")
    assert b"".join(resolve(a,n) for a,n in pairs)==stock
    print("Sony serializer prefix",prefix,"extents",len(pairs),"byte-exact",len(stock))

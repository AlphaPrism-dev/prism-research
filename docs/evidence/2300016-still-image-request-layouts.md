# E2300016 - Verify still-image request layouts and shared helper construction

2026-12-12. ILCE-6400 2.00 updater libmpr.so, M2D.

MakeWriteStillImage, IsSpfFile and SucceedSoundDataToStillImage request 20 bytes and pass the returned pointer to the common constructor at 0x46b634. Their initial operation tags are 10, 16 and 18. With the optional setup gate clear, MakeWriteStillImage projects input bytes +0 to +8 into r1 through r3 and bytes +10 to +18 into the outgoing stack for 0x46478c.

IsSpfFile passes both original pointers after the helper receiver to 0x467660. SucceedSoundDataToStillImage passes its first three original pointers in r1 through r3 and the fourth at outgoing SP to 0x4676e0.

| ELF export | Virtual address | Bytes |
| --- | --- | ---: |
| `_ZN10MprLibCore19MakeWriteStillImageEPN5MprIf20WriteStillImageParamEPN3MPR9StillInfoE` | 0x0087bfec | 656 |
| `_ZN10MprLibCore9IsSpfFileERN3MPR16StillDataAreaDivEPm` | 0x0087c400 | 92 |
| `_ZN10MprLibCore28SucceedSoundDataToStillImageERN3MPR16StillDataAreaDivERNS0_16SoundDataAreaAllEPS1_PS3_` | 0x0087c494 | 128 |

## Reproduction

Run `python -m tools.research.knowledge_map query <address>` for each address above. From the repository root, save the reader below to `artifacts/analysis/shard_read.py` and run `python artifacts/analysis/shard_read.py 87bfec 87c400 87c494`. It verifies the image digest, looks up export bounds in the local SQLite index, and disassembles the corresponding ELF bytes in Thumb mode. Embedded literal pools may appear as instructions in linear output. The findings follow reachable instructions only.

```python
from pathlib import Path
import sys, sqlite3
from elftools.elf.elffile import ELFFile
from capstone import Cs,CS_ARCH_ARM,CS_MODE_THUMB
from hashlib import sha256
db=sqlite3.connect('file:artifacts/analysis/libmpr-map/libmpr_map.sqlite?mode=ro',uri=True)
path=next(Path('firmware').rglob('0700_part_image/dev/nflasha15_unpacked/lib/libmpr.so'))
assert sha256(path.read_bytes()).hexdigest()=='40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12'
with path.open('rb') as f:
 e=ELFFile(f)
 for arg in sys.argv[1:]:
  a=int(arg,16)
  sym,n=db.execute('select symbol,size from exports where vaddr=?',(a,)).fetchone()
  print(hex(a),n,sym)
  f.seek(next(e.address_offsets(a)))
  for i in Cs(CS_ARCH_ARM,CS_MODE_THUMB).disasm(f.read(n),a): print(hex(i.address),i.mnemonic,i.op_str)
```

Each pass tests four distinct input records per wrapper. The allocation result is supplied, the fixture skips tracing and construction, and stops at the processing call. It verifies the defined input bytes only. No claim is made about padding, metadata serialization or MP4 geometry.

## Original-code replay

Save the script below as `artifacts/analysis/e2960.py` and run `python artifacts/analysis/e2960.py`. Two runs gave the same outputs, using Unicorn 2.1.4 and pyelftools 0.33.

```python
from hashlib import sha256
from pathlib import Path
from struct import pack, unpack
from elftools.elf.elffile import ELFFile
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_PC

u = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
def image(suffix, digest, base):
    path = next(Path("firmware").rglob(suffix))
    assert sha256(path.read_bytes()).hexdigest() == digest
    with path.open("rb") as stream:
        for seg in ELFFile(stream).iter_segments():
            if seg["p_type"] == "PT_LOAD":
                addr = base + seg["p_vaddr"]
                start = addr & ~4095
                end = (addr + seg["p_memsz"] + 4095) & ~4095
                u.mem_map(start, end - start)
                u.mem_write(addr, seg.data())

image("nflasha15_unpacked/lib/libmpr.so", "40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12", 0)
image("nflasha7_unpacked/lib/libc-2.11.2.so", "bceb5cfb7769b54bf9c9d178b8a5f4579531c0f60e673cbcae872a8c7a3508fb", 0x2000000)
def put(addr, value):
    u.mem_write(addr, pack("<I", value))
from unicorn.arm_const import (
    UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_R4, UC_ARM_REG_R7,
    UC_ARM_REG_R8, UC_ARM_REG_R9,
)
put(0xc08aac, 0x20601c0)  # updater libmpr memcpy GOT and relocated libc export
put(0xc08de8,0x205fa10)
base = 0x3000000
u.mem_map(base,0x8000)
logger, output, stack, done = [base+i for i in (0,0x400,0x6000,0x7000)]
def word(address):
    return unpack("<I",u.mem_read(address,4))[0]

from unicorn.arm_const import UC_ARM_REG_R3, UC_ARM_REG_R4, UC_ARM_REG_R5



from unicorn import UC_HOOK_CODE
def step(a,b):
    hook=u.hook_add(UC_HOOK_CODE,lambda engine,*args:engine.emu_stop(),begin=b,end=b)
    u.emu_start(a|1,b,count=4000)
    u.hook_del(hook)
    assert u.reg_read(UC_ARM_REG_PC)==b
def regs():
    return [u.reg_read(r) for r in (UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3)]
obj,params,vt=base,base+0x400,base+0x1000
for seed in (0,1,40,200):
    raw=bytes(range(seed,seed+32))
    u.mem_write(params,raw)
    for entry,first,trace,alloc,ctor,tag in [
            (0x87bfec,0x87bffe,0x87c006,0x87c00c,0x87c012,10),
            (0x87c400,0x87c40c,0x87c416,0x87c41c,0x87c422,16),
            (0x87c494,0x87c4a8,0x87c4b2,0x87c4b8,0x87c4be,18)]:
        args=[params,params+32,params+64,params+96]
        for reg,v in zip((UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3,UC_ARM_REG_SP,UC_ARM_REG_LR),(*args,stack,done|1)):
            u.reg_write(reg,v)
        step(entry,first)
        assert regs()[:2]==[tag,0]
        step(first+4,trace)
        step(trace+4,alloc)
        assert regs()[0]==20
        u.reg_write(UC_ARM_REG_R0,obj)
        step(alloc+4,0x46b634)
        assert regs()[0]==obj and u.reg_read(UC_ARM_REG_LR)==ctor+5
        if tag==10:
            u.mem_write(word(0x87c24c),bytes(1))
            step(ctor+4,0x46478c)
            assert regs()[0]==obj and pack("<III",*regs()[1:])[:9]==raw[:9]
            assert u.mem_read(u.reg_read(UC_ARM_REG_SP),9)==raw[10:19]
        elif tag==16:
            step(ctor+4,0x467660)
            assert regs()[:3]==[obj,*args[:2]]
        else:
            step(ctor+4,0x4676e0)
            assert regs()==[obj,*args[:3]] and word(u.reg_read(UC_ARM_REG_SP))==args[3]
print("12 still-image request layout cases passed")
```

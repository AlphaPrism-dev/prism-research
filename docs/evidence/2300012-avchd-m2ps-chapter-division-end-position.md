# E2300012 - Trace AVCHD and M2PS chapter division and end positions

2026-12-14. ILCE-6400 2.00 updater libmpr.so, M2C.

AVCHD calls 0x685d74 with the receiver at +0x3c, point+4 and both entry IDs. The first 24-byte ID is intact at dispatch. M2PS sets the first ID words at +4 to zero and +16/+20 to all ones before its capability check. It calls 0x6eb904 with the receiver at +0x44, the original point and the second ID. Both wrappers pass the backend status to 0x7b7c36 with tag 0x19b.

Both end-position wrappers dereference the slot at +0xcc. A valid slot containing zero returns zero. A populated slot dispatches its chapter pointer, predicates for status zero and eleven, and the original position to 0x6855c4 (AVCHD) or 0x6ec214 (M2PS).

| ELF export | Virtual address | Bytes |
| --- | --- | ---: |
| `_ZN16MMgrAvcHdIfoAcsr13DivideChapterEPN3MPR8RSMPointEPN11pub_EntryId7EntryIdES5_` | 0x007b00e4 | 152 |
| `_ZN15MMgrM2psIfoAcsr13DivideChapterEPN3MPR8RSMPointEPN11pub_EntryId7EntryIdES5_` | 0x007ba478 | 160 |
| `_ZN12AvchdChpList24UpdateDubbingEndPositionEN3MPR5ErrCdEm` | 0x004c83e4 | 120 |
| `_ZN11M2psChpList24UpdateDubbingEndPositionEN3MPR5ErrCdEm` | 0x004d6654 | 120 |

## Reproduction

Run `python -m tools.research.knowledge_map query <address>` for each address above. From the repository root, save the reader below to `artifacts/analysis/shard_read.py` and run `python artifacts/analysis/shard_read.py 7b00e4 7ba478 4c83e4 4d6654`. It verifies the image digest, looks up export bounds in the local SQLite index, and disassembles the corresponding ELF bytes in Thumb mode. Embedded literal pools may appear as instructions in linear output. The findings follow reachable instructions only.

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

The replay supplies capability and backend return values and skips the end-position temporary constructor. It verifies wrapper arguments and the empty-slot return. Chapter persistence, frame dimensions and MP4 box writes remain open. Related division replay and fixture: [E2300018](https://github.com/AlphaPrism-dev/prism-research/pull/1485).

## Original-code replay

Save the script below as `artifacts/analysis/e2300012.py` and run `python artifacts/analysis/e2300012.py`. Two runs gave the same outputs, using Unicorn 2.1.4 and pyelftools 0.33.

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
from unicorn.arm_const import UC_ARM_REG_R2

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
obj,point,first,second,iface,vt=[base+i for i in (0,0x400,0x800,0xc00,0x1000,0x1400)]
u.mem_write(obj+12,pack("<I",iface))
u.mem_write(iface,pack("<I",vt))
for entry,gate,resume,target,after in [(0x7b00e4,0x7b0112,0x7b0114,0x685d74,0x7b0148),
                                      (0x7ba478,0x7ba4ae,0x7ba4b0,0x6eb904,0x7ba4e0)]:
    avchd = entry == 0x7b00e4
    u.mem_write(obj+(0x3c if avchd else 0x44),pack("<I",0x12345678))
    for seed in (0,1,23,197):
        raw=bytes(range(seed,seed+24))
        expected=raw if avchd else raw[:4]+bytes(4)+raw[8:16]+b"\xff"*8
        for status in (0,1,5,0x31000006,0xffffffff):
            u.mem_write(first-1,b"X"+raw+b"Y")
            u.mem_write(second,raw)
            for reg,value in zip((UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3,UC_ARM_REG_SP,UC_ARM_REG_LR),
                                 (obj,point,first,second,stack,done|1)):
                u.reg_write(reg,value)
            step(entry,gate)
            assert u.mem_read(first-1,26)==b"X"+expected+b"Y"
            u.reg_write(UC_ARM_REG_R0,1)
            step(resume,target)
            if avchd:
                assert regs()==[0x12345678,point+4,first,second]
            else:
                assert regs()[:3]==[0x12345678,point,second]
            u.reg_write(UC_ARM_REG_R0,status)
            step(after,0x7b7c36)
            assert regs()[:3]==[obj,0x19b,status] and u.mem_read(second,24)==raw
slot,chapter=base+0x2000,base+0x3000
u.mem_write(obj+0xcc,pack("<I",slot))
for entry,target in [(0x4c83e4,0x6855c4),(0x4d6654,0x6ec214)]:
    for inner in (0,chapter):
        u.mem_write(slot,pack("<I",inner))
        for status in (0,1,10,11,12,0xffffffff):
            for position in (0,0x12345678,0xffffffff):
                for reg,value in zip((UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_SP,UC_ARM_REG_LR),
                                     (obj,status,position,stack,done|1)):
                    u.reg_write(reg,value)
                if inner:
                    step(entry,entry+22)
                    step(entry+26,target)
                    assert regs()==[chapter,int(status==0),int(status==11),position]
                else:
                    step(entry,done)
                    assert regs()[0]==0 and u.reg_read(UC_ARM_REG_SP)==stack
print("40 division cases and 72 end-position cases passed")
```

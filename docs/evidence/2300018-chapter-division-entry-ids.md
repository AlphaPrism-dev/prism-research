# E2300018 - Verify chapter division entry IDs across MP4 XAVC and DVD

2026-12-12. ILCE-6400 2.00 updater libmpr.so, M2E.

All three DivideChapter wrappers initialize three words in the first EntryId before checking capability: +4 becomes zero and +16 and +20 become 0xffffffff. The other twelve bytes retain their original values. The second EntryId and RSMPoint pointers are forwarded to the division backend.

MP4 and XAVC take the backend receiver from object +0x48, followed by the RSMPoint and second EntryId in r1 and r2. DVD passes the two pointers in r0 and r1. Backend targets are 0x84bf44, 0x6ca338 and 0x4dc5fc respectively. Each wrapper routes the backend result to 0x7b7c36 with operation tag 0x19b.

| ELF export | Virtual address | Bytes |
| --- | --- | ---: |
| `_ZN14MMgrMp4IfoAcsr13DivideChapterEPN3MPR8RSMPointEPN11pub_EntryId7EntryIdES5_` | 0x007bc354 | 160 |
| `_ZN15MMgrXavcIfoAcsr13DivideChapterEPN3MPR8RSMPointEPN11pub_EntryId7EntryIdES5_` | 0x007c2238 | 152 |
| `_ZN14MMgrDvdIfoAcsr13DivideChapterEPN3MPR8RSMPointEPN11pub_EntryId7EntryIdES5_` | 0x007b77a4 | 136 |

## Reproduction

Run `python -m tools.research.knowledge_map query <address>` for each address above. From the repository root, save the reader below to `artifacts/analysis/shard_read.py` and run `python artifacts/analysis/shard_read.py 7bc354 7c2238 7b77a4`. It verifies the image digest, looks up export bounds in the local SQLite index, and disassembles the corresponding ELF bytes in Thumb mode. Embedded literal pools may appear as instructions in linear output. The findings follow reachable instructions only.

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

The fixture supplies affirmative capability and backend status, checks the entire first EntryId and its guards, and stops at the status converter. Four ID patterns and five statuses per format give 60 cases per pass. The on-disk chapter edit and MP4 track dimensions remain open.

## Original-code replay

Save the script below as `artifacts/analysis/e2962.py` and run `python artifacts/analysis/e2962.py`. Two runs gave the same outputs, using Unicorn 2.1.4 and pyelftools 0.33.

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
u.mem_write(obj+0x48,pack("<I",0x12345678))
for entry,gate,resume,target,after in [(0x7bc354,0x7bc38a,0x7bc38c,0x84bf44,0x7bc3bc),
                                      (0x7c2238,0x7c2266,0x7c226a,0x6ca338,0x7c229a),
                                      (0x7b77a4,0x7b77c8,0x7b77ca,0x4dc5fc,0x7b77f8)]:
    for seed in (0,1,23,197):
        raw=bytes(range(seed,seed+24))
        expected=raw[:4]+bytes(4)+raw[8:16]+b"\xff"*8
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
            if entry==0x7b77a4:
                assert regs()[:2]==[point,second]
            else:
                assert regs()[:3]==[0x12345678,point,second]
            u.reg_write(UC_ARM_REG_R0,status)
            step(after,0x7b7c36)
            assert regs()[:3]==[obj,0x19b,status] and u.mem_read(second,24)==raw
print("60 chapter division cases passed")
```

# E2300020 - Trace next clip name notification and setter return handling

2026-12-12. ILCE-6400 2.00 updater libmpr.so, M2A.

The next-name setter and notification call separate functions on the subobject at manager +0x20. The setter calls 0x7c6ce4 with the clip name and two more pointers. On the replayed successful setup path it discards that operation's return and calls 0x799854 with (manager, 0). The notification calls 0x7c71c0 with the name and selects its success or error branch from the operation result.

The one-name AviMMgr overload supplies a private Boolean initialized to zero at entry SP minus 17 and a default ClipName at entry SP minus 160. The original constructor sets its type to 5, clears 129 name bytes and sets the length at +136 to zero. The two AviMMgrIf wrappers get their manager from interface +0x2c.

| ELF export | Virtual address | Bytes |
| --- | --- | ---: |
| `_ZN9AviMMgrIf28NoticeNextUseClipNameOnMediaEPN3MPR8ClipNameE` | 0x007a752c | 56 |
| `_ZN9AviMMgrIf25SetNextUseClipNameOnMediaEPN3MPR8ClipNameEPbS2_` | 0x007a7564 | 56 |
| `_ZN7AviMMgr25SetNextUseClipNameOnMediaEPN3MPR8ClipNameE` | 0x007a872c | 64 |
| `_ZN7AviMMgr25SetNextUseClipNameOnMediaEPN3MPR8ClipNameEPbS2_` | 0x007683c4 | 240 |
| `_ZN7AviMMgr28NoticeNextUseClipNameOnMediaEPN3MPR8ClipNameE` | 0x007684b4 | 152 |

## Reproduction

Run `python -m tools.research.knowledge_map query <address>` for each address above. From the repository root, save the reader below to `artifacts/analysis/shard_read.py` and run `python artifacts/analysis/shard_read.py 7a752c 7a7564 7a872c 7683c4 7684b4`. It verifies the image digest, looks up export bounds in the local SQLite index, and disassembles the corresponding ELF bytes in Thumb mode. Embedded literal pools may appear as instructions in linear output. The findings follow reachable instructions only.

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

The replay starts at all three external wrappers and reaches both manager methods. Four supplied operation results per entry distinguish setter and notification behavior. Setup, completion and logging calls have bounded fixture behavior; no physical file or recording is created. The result does not establish a naming convention on disk or an MP4 aspect ratio.

## Original-code replay

Save the script below as `artifacts/analysis/e2964.py` and run `python artifacts/analysis/e2964.py`. Two runs gave the same outputs, using Unicorn 2.1.4 and pyelftools 0.33.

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
obj,manager,name,flag,other=[base+i for i in (0,0x400,0x1000,0x1200,0x1400)]
put(obj+0x2c,manager)
for entry in (0x7a752c,0x7a7564,0x7a872c):
    for supplied in (0,5,0x31000006,0xffffffff):
        for reg,value in zip((UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3,UC_ARM_REG_SP,UC_ARM_REG_LR),
                             (manager if entry==0x7a872c else obj,name,flag,other,stack,done|1)):
            u.reg_write(reg,value)
        if entry==0x7a752c:
            step(entry,0x7684b4)
            assert regs()[:2]==[manager,name]
            step(0x7684b4,0x7684c8)
            step(0x7684d6,0x7c71c0)
            assert regs()[:2]==[manager+32,name]
            u.reg_write(UC_ARM_REG_R0,supplied)
            step(0x7684e0,0x7684ee if supplied else 0x76851c)
        else:
            step(entry,0x7683c4)
            actualflag,actualother=regs()[2:]
            assert regs()[:2]==[manager,name]
            if entry==0x7a872c:
                assert (actualflag,actualother)==(stack-17,stack-160)
                assert u.mem_read(actualflag,1)==bytes(1) and word(actualother)==5
                assert u.mem_read(actualother+4,129)==bytes(129) and word(actualother+136)==0
            else:
                assert (actualflag,actualother)==(flag,other)
            step(0x7683c4,0x7683de)
            step(0x7683ec,0x79980c)
            assert regs()[:2]==[manager,0]
            u.reg_write(UC_ARM_REG_R0,0)
            step(0x7683f4,0x7c6ce4)
            assert regs()==[manager+32,name,actualflag,actualother]
            u.reg_write(UC_ARM_REG_R0,supplied)
            step(0x768438,0x799854)
            assert regs()[:2]==[manager,0]
            u.reg_write(UC_ARM_REG_R0,0)
            step(0x768440,0x76847c)
            step(0x76848a,done if entry==0x7a872c else 0x785664)
            if entry==0x7a872c:
                assert regs()[0]==0 and u.reg_read(UC_ARM_REG_SP)==stack
            else:
                assert regs()[:3]==[2,0x1d,0]
print("12 clip name dispatch paths passed")
```

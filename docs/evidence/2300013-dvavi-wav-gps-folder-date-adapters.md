# E2300013 - Verify DV AVI and WAV GPS and folder-date adapters

2026-12-14. ILCE-6400 2.00 updater libmpr.so, M2E.

DV AVI and WAV GPS queries copy the full 24-byte entry ID to a private stack buffer. Both call 0x6c85b4 with the +0x40 receiver and original flag and output pointers, then forward the status with tag 0x7b.

Both folder-date wrappers zero ten output bytes, then call 0x6c81a8 with ID words +4 and +16. Only zero status and a nonzero result flag copy result bytes +2 through +10 to output bytes 0 through 8. Output byte 9 stays zero. Both pass the status to 0x7b7c36 with tag 0x89.

| ELF export | Virtual address | Bytes |
| --- | --- | ---: |
| `_ZN16MMgrDvAviIfoAcsr15GetGpsBasicInfoERKN11pub_EntryId7EntryIdEPbPN3MPR12GpsBasicInfoE` | 0x007b55d0 | 80 |
| `_ZN16MMgrDvAviIfoAcsr13GetFolderDateERKN11pub_EntryId7EntryIdEPN3MPR5T_LTME` | 0x007b588c | 108 |
| `_ZN14MMgrWavIfoAcsr15GetGpsBasicInfoERKN11pub_EntryId7EntryIdEPbPN3MPR12GpsBasicInfoE` | 0x007bfb84 | 80 |
| `_ZN14MMgrWavIfoAcsr13GetFolderDateERKN11pub_EntryId7EntryIdEPN3MPR5T_LTME` | 0x007bfe34 | 108 |

## Reproduction

Run `python -m tools.research.knowledge_map query <address>` for each address above. From the repository root, save the reader below to `artifacts/analysis/shard_read.py` and run `python artifacts/analysis/shard_read.py 7b55d0 7b588c 7bfb84 7bfe34`. It verifies the image digest, looks up export bounds in the local SQLite index, and disassembles the corresponding ELF bytes in Thumb mode. Embedded literal pools may appear as instructions in linear output. The findings follow reachable instructions only.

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

Synthetic result records exercise the wrapper after backend calls. The replay uses the updater libc for the output clear. GPS payload interpretation, filesystem access and MP4 dimensions remain open. The replay adapts the GPS/date fixture from [E2946](https://github.com/AlphaPrism-dev/prism-research/pull/1444).

## Original-code replay

Save the script below as `artifacts/analysis/e2300013.py` and run `python artifacts/analysis/e2300013.py`. Two runs gave the same outputs, using Unicorn 2.1.4 and pyelftools 0.33.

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
obj,entry_id,flag,output=base,base+0x400,base+0x800,base+0x1000
put(obj+0x40,0x1234)
def start(r2,r3):
    for reg,v in zip((UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3,UC_ARM_REG_SP,UC_ARM_REG_LR),
                     (obj,entry_id,r2,r3,stack,done|1)):
        u.reg_write(reg,v)
for gps,date in [(0x7b55d0,0x7b588c),(0x7bfb84,0x7bfe34)]:
    for seed in range(4):
        identity=bytes(range(seed,seed+24))
        u.mem_write(entry_id,identity)
        u.mem_write(flag,b"XYZ")
        u.mem_write(output,b"Y"*12)
        start(flag,output)
        step(gps,0x6c85b4)
        assert regs()==[0x1234,stack-48,flag,output]
        assert u.mem_read(stack-48,24)==identity
        u.mem_write(stack-48,b"X"*24)
        assert u.mem_read(entry_id,24)==identity
        u.reg_write(UC_ARM_REG_R0,seed)
        step(gps+40,0x7b7c36)
        assert regs()[:3]==[obj,0x7b,seed]
        assert u.mem_read(flag,3)==b"XYZ" and u.mem_read(output,12)==b"Y"*12
        for status in (0,5,0x31000006):
            for valid in (0,1,255):
                u.mem_write(output-1,b"X"*12)
                start(output,0)
                step(date,0x6c81a8)
                assert regs()==[0x1234,word(entry_id+4),word(entry_id+16),stack-36]
                assert u.mem_read(output-1,12)==b"X"+bytes(10)+b"X"
                payload=bytes(range(seed+1,seed+10))
                u.mem_write(stack-36,bytes([valid,0xfe])+payload)
                u.reg_write(UC_ARM_REG_R0,status)
                step(date+34,0x7b7c36)
                assert regs()[:3]==[obj,0x89,status]
                expected=payload+bytes(1) if valid and not status else bytes(10)
                assert u.mem_read(output-1,12)==b"X"+expected+b"X"
print("8 GPS requests and 72 date cases passed")
```

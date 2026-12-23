# E2300015 - Verify DPOF media dispatch and entry ID forwarding

2026-12-12. ILCE-6400 2.00 updater libmpr.so, M1C.

CheckDpofContents forwards a 24-byte EntryId by value. Its first two words reach r2 and r3; the remaining four words precede the buffer pointer and length on the outgoing stack. WriteDpofFile moves the first entry pointer into r2, its count into r3 and the five remaining arguments to outgoing SP. ClearDpofFile forwards its buffer and length in r2 and r3.

The three wrappers select receiver vtable slots +0x26c, +0x270 and +0x274. Null and all-ones handles, and a lookup returning no receiver, return 0x31000006. A supplied backend result is returned unchanged.

| ELF export | Virtual address | Bytes |
| --- | --- | ---: |
| `_ZN12FeaMediaAcsr17CheckDpofContentsEmN3MPR8DpofTypeEN11pub_EntryId7EntryIdEPvm` | 0x00542122 | 72 |
| `_ZN12FeaMediaAcsr13WriteDpofFileEmN3MPR8DpofTypeEPN7pubDpof13DpofEntryInfoEmS4_mNS0_20DpofDatePrintSettingEPvm` | 0x0054216a | 62 |
| `_ZN12FeaMediaAcsr13ClearDpofFileEmN3MPR8DpofTypeEPvm` | 0x005421a8 | 42 |

## Reproduction

Run `python -m tools.research.knowledge_map query <address>` for each address above. From the repository root, save the reader below to `artifacts/analysis/shard_read.py` and run `python artifacts/analysis/shard_read.py 542122 54216a 5421a8`. It verifies the image digest, looks up export bounds in the local SQLite index, and disassembles the corresponding ELF bytes in Thumb mode. Embedded literal pools may appear as instructions in linear output. The findings follow reachable instructions only.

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

The original handle resolver runs up to its virtual receiver lookup. The fixture supplies the lookup and backend results. It checks argument order, return status and stack restoration without issuing any storage operation. DPOF file bytes and MP4 geometry remain open.

## Original-code replay

Save the script below as `artifacts/analysis/e2959.py` and run `python artifacts/analysis/e2959.py`. Two runs gave the same outputs, using Unicorn 2.1.4 and pyelftools 0.33.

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

media, parent, vtable, receiver, methods = [base+i for i in (0,256,512,1024,2048)]
def put(address,value):
    u.mem_write(address,pack("<I",value))

put(media+0x24,parent)
put(parent,vtable)
put(vtable+0x18,0x4000001)
put(receiver,methods)
error = word(0x541048)
print(hex(error))
def start(entry,handle,kind):
    u.mem_write(stack,pack("<II",0x1234,0x5678))
    for reg,value in [(UC_ARM_REG_R0,base),(UC_ARM_REG_R1,handle),(UC_ARM_REG_R2,kind),
                      (UC_ARM_REG_R3,1),(UC_ARM_REG_SP,stack),(UC_ARM_REG_LR,done|1)]:
        u.reg_write(reg,value)

def window(entry,stop):
    u.emu_start(entry|1,stop,count=150)
    assert u.reg_read(UC_ARM_REG_PC)==stop


assert error==0x31000006
for entry,site,slot in [(0x542122,0x54215a,0x26c),(0x54216a,0x54219e,0x270),(0x5421a8,0x5421c8,0x274)]:
    for handle in (0,0xffffffff):
        start(entry,handle,1)
        window(entry,done)
        assert u.reg_read(UC_ARM_REG_R0)==error and u.reg_read(UC_ARM_REG_SP)==stack
    for seed in (0,17,100):
        words=[0x13570000+seed+i for i in range(7)]
        for result in (None,0,5,0xffffffff):
            start(entry,media,seed)
            first=0x1000+seed
            u.reg_write(UC_ARM_REG_R3,first)
            u.mem_write(stack,pack("<7I",*words))
            window(entry,0x7af0aa)
            u.reg_write(UC_ARM_REG_R0,0 if result is None else receiver)
            if result is None:
                window(0x7af0ac,done)
                assert u.reg_read(UC_ARM_REG_R0)==error
            else:
                put(methods+slot,0x4001001+slot)
                window(0x7af0ac,site)
                assert u.reg_read(UC_ARM_REG_R4)==0x4001001+slot
                for reg,value in [(UC_ARM_REG_R0,receiver),(UC_ARM_REG_R1,seed),(UC_ARM_REG_R2,first),(UC_ARM_REG_R3,words[0])]:
                    assert u.reg_read(reg)==value
                n={0x26c:6,0x270:5,0x274:0}[slot]
                for i in range(n):
                    assert word(u.reg_read(UC_ARM_REG_SP)+4*i)==words[i+1]
                u.reg_write(UC_ARM_REG_R0,result)
                window(site+2,done)
                assert u.reg_read(UC_ARM_REG_R0)==result
            assert u.reg_read(UC_ARM_REG_SP)==stack
print("42 DPOF routing cases passed")
```

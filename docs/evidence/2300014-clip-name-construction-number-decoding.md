# E2300014 - Verify clip name construction and numeric suffix decoding

2026-12-12. ILCE-6400 2.00 updater libmpr.so, M9R.

Both constructor exports share one body. Types 0 through 3 accept up to 129 name bytes at object +4 and store the length at +136. Oversize names and unsupported tested types yield type 4 and length zero. GetClipNumber processes four trailing digits for type 0 and five for type 2. A parenthesized suffix can follow those digits.

The conversion weights positions by powers of ten but accepts A as digit value 10. Thus a trailing 123A yields 1240. The replay also checks exact-fit GetClipName copies, padding guards and the 128, 129 and 130 byte length boundary.

| ELF export | Virtual address | Bytes |
| --- | --- | ---: |
| `_ZN3MPR8ClipNameC1ENS0_4TypeEPcm` | 0x008a6492 | 80 |
| `_ZN3MPR8ClipNameC2ENS0_4TypeEPcm` | 0x008a6492 | 80 |
| `_ZN3MPR8ClipName13GetClipNumberEv` | 0x008a64f0 | 144 |

## Reproduction

Run `python -m tools.research.knowledge_map query <address>` for each address above. From the repository root, save the reader below to `artifacts/analysis/shard_read.py` and run `python artifacts/analysis/shard_read.py 8a6492 8a6492 8a64f0`. It verifies the image digest, looks up export bounds in the local SQLite index, and disassembles the corresponding ELF bytes in Thumb mode. Embedded literal pools may appear as instructions in linear output. The findings follow reachable instructions only.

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

All three exports execute through return with zero stubbed calls, using the updater libc for memory operations. The constructor aliases count as two exports and one implementation. Synthetic names establish in-memory behavior. Physical clip naming and track geometry remain open.

## Original-code replay

Save the script below as `artifacts/analysis/e2958.py` and run `python artifacts/analysis/e2958.py`. Two runs gave the same outputs, using Unicorn 2.1.4 and pyelftools 0.33.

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
def call(entry,*args):
    for reg,value in zip((UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3),args):
        u.reg_write(reg,value)
    u.reg_write(UC_ARM_REG_SP,stack)
    u.reg_write(UC_ARM_REG_LR,done|1)
    step(entry,done)
    assert u.reg_read(UC_ARM_REG_SP)==stack
    return regs()[0]

obj,src,out,actual=base,base+0x1000,base+0x2000,base+0x3000
table=word(0x8a657c)
print("digit widths",word(table),word(table+8))
for kind in (0,1,2,3,4,0xffffffff):
    for length in (0,1,4,8,128,129,130):
        value=(b"0123456789"*14)[:length]
        u.mem_write(src,value or b"X")
        u.mem_write(obj-0,b"Z"*142)
        assert call(0x8a6492,obj,kind,src,length)==obj
        valid=kind<=3 and length<=129
        saved=length if valid else 0
        assert word(obj)==(kind if valid else 4) and word(obj+136)==saved
        assert u.mem_read(obj+4,129)==(value if valid else b"")+bytes(129-saved)
        assert u.mem_read(obj+133,3)==b"ZZZ" and u.mem_read(obj+140,2)==b"ZZ"
        u.mem_write(out,b"X"*132)
        put(actual,999)
        call(0x8a6580,obj,out,saved,actual)
        assert word(actual)==saved and u.mem_read(out,132)==value[:saved]+b"X"*(132-saved)
        digits=word(table+4*kind) if kind in (0,2) else 0
        expected=int(value[-digits:]) if digits and saved>=digits else 0xffffffff
        assert call(0x8a64f0,obj)==expected
print("42 construction, numeric read and exact-fit copy cases passed")
for kind,width in [(0,4),(2,5)]:
    digits=b"01234"[-width:]
    for value,expected in [(b"C"+digits,int(digits)),(b"C"+digits+b"(7)",int(digits)),
                           (b"C"+digits[:-1]+b"A",1240),(b"C"+digits[:-1]+b"G",0xffffffff),(b"12",0xffffffff)]:
        u.mem_write(src,value)
        call(0x8a6492,obj,kind,src,len(value))
        assert call(0x8a64f0,obj)==expected
print("10 numeric suffix cases passed")
```

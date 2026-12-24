# E2300017 - Verify three internal output and predicate entry points

2026-12-12. ILCE-6400 2.00 updater libmpr.so, M9R.

At 0x00837bc4 a call through receiver vtable +0xc receives a pointer to an initially zero eight-byte temporary. The wrapper copies that value to the caller only when the call succeeds and the unsigned value is below 0xffffffff. Otherwise it clears both output words and returns 0xffffffff.

The adapter at 0x00839068 rearranges (a, b, c) to (c, a, b) and restores the stack before transferring to 0x00838fd8. In the latter function a zero result from 0x4179f2 produces 1. A nonzero result leads to 0x41787a with object +0x41 as the third argument. Its zero result produces 1 and its tested nonzero results produce 0.

| ELF entry | Virtual address | Bytes |
| --- | --- | ---: |
| unnamed internal entry | 0x00837bc4 | 142 |
| unnamed internal entry | 0x00838fd8 | 144 |
| unnamed internal entry | 0x00839068 | 24 |

## Reproduction

Run `python -m tools.research.knowledge_map query <address>` for each address above. From the repository root, save the reader below to `artifacts/analysis/m9r_reader.py` and run `python artifacts/analysis/m9r_reader.py 837bc4 838fd8 839068`. It verifies the image digest, looks up indexed entry boundaries in the local SQLite index, and disassembles the corresponding ELF bytes in Thumb mode. Embedded literal pools may appear as instructions in linear output. The findings follow reachable instructions only.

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
  sym,n='function',db.execute('select min(vaddr)-? from functions where vaddr>?',(a,a)).fetchone()[0]
  print(hex(a),n,sym)
  f.seek(next(e.address_offsets(a)))
  for i in Cs(CS_ARCH_ARM,CS_MODE_THUMB).disasm(f.read(n),a): print(hex(i.address),i.mnemonic,i.op_str)
```

The three prior LOCATED rows are in the E0885 linked-internal-object-03 ledger. Their indexed extents are 142, 144 and 24 bytes. The first entry returns at 0x837c0e; the next code body inside that indexed extent is excluded. E2300017 exercises 18 output cases and 12 adapter/predicate cases, using supplied callback and lookup results and skipping diagnostics. The functions have no exported symbols. Their role in composing MP4 boxes and 3:2 recording is unverified.

## Original-code replay

Save the script below as `artifacts/analysis/e2961.py` and run `python artifacts/analysis/e2961.py`. Two runs gave the same outputs, using Unicorn 2.1.4 and pyelftools 0.33.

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
obj, vt, dst = base, base+0x800, base+0x1000
def start(arguments):
    for reg,value in zip((UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3,UC_ARM_REG_SP,UC_ARM_REG_LR),(*arguments,stack,done|1)):
        u.reg_write(reg,value)
u.mem_write(obj,pack("<I",vt))
u.mem_write(vt+12,pack("<I",(base+0x1800)|1))
for number in (0,1,0xfffffffe,0xffffffff,0x100000000,0xffffffffffffffff):
    for status in (0,1,0xffffffff):
        start([obj,21,32,43])
        u.mem_write(stack,pack("<I",dst))
        u.mem_write(dst-1,b"X"*10)
        step(0x837bc4,base+0x1800)
        sp=u.reg_read(UC_ARM_REG_SP)
        assert regs()==[obj,21,32,43] and sp==stack-48 and word(sp)==sp+8
        assert u.mem_read(sp+8,8)==bytes(8)
        u.mem_write(sp+8,pack("<Q",number))
        u.reg_write(UC_ARM_REG_R0,status)
        step(0x837be6,done)
        valid=status==0 and number<0xffffffff
        assert regs()[0]==(0 if valid else 0xffffffff)
        assert u.mem_read(dst-1,10)==b"X"+pack("<Q",number if valid else 0)+b"X"
        assert u.reg_read(UC_ARM_REG_SP)==stack
for first in (0,1,0xffffffff):
    for second in (0,1,2,0xffffffff):
        start([dst,17,obj,0])
        step(0x839068,0x838fd8)
        assert regs()[:3]==[obj,dst,17] and u.reg_read(UC_ARM_REG_SP)==stack
        step(0x838fd8,0x838fe2)
        step(0x839006,0x837fd8)
        assert regs()[0]==vt
        u.reg_write(UC_ARM_REG_R0,123)
        step(0x83900c,0x4179f2)
        assert regs()[:2]==[123,dst]
        u.reg_write(UC_ARM_REG_R0,first)
        if first:
            step(0x839012,0x837fd8)
            u.reg_write(UC_ARM_REG_R0,234)
            step(0x83901c,0x41787a)
            assert regs()[:3]==[234,dst,obj+0x41]
            u.reg_write(UC_ARM_REG_R0,second)
            step(0x839024,0x839030)
        else:
            step(0x839012,0x839030)
        step(0x83904c,done)
        assert regs()[0]==int(not first or not second) and u.reg_read(UC_ARM_REG_SP)==stack
print("18 output-range cases and 12 adapter/predicate cases passed")
```

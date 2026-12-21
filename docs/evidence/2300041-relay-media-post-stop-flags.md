# E2300041 - Compare relay media state checks and post-stop flag clearing

2026-12-16. ILCE-6400 2.00 updater libmpr.so, M1B.

FeaCore reads state at +0x2bc. PrepareRelayMedia accepts states 3 and 4 for initial request validation. ClearRelayMedia reaches its loop in states 2, 3, 4 and 14. PostRecStop treats 14 specially, clearing byte +0x1a8a but preserving +0x1a8b on a non-null request.

Preparation sets local status 10 outside its allowed states, or 5 for a null array or count outside 1 through 4 in an allowed state. The clear loop bypasses its first element for count zero. Both read eight-byte entries (index, value) and compare the second word against core +0x1650 + index times 0x108. A zero value leads to status 5. An equal nonzero value gives 10 on clear, while preparation branches to status 5 only with the byte at +0x173c + index times 0x108 set. A mismatched clear value still encounters a separate byte check at +0x173d plus the same stride.

PostRecStop takes the null-request path to status 5 before testing state. In other states with a request it calls 0x880468. A zero result clears both bytes. A nonzero result leaves both intact at the status block.

| ELF export | Virtual address | Bytes |
| --- | --- | ---: |
| `_ZN7FeaCore17PrepareRelayMediaEPN5MprIf16RelayTargetParamEm` | 0x00531208 | 990 |
| `_ZN7FeaCore15ClearRelayMediaEPN5MprIf16RelayTargetParamEm` | 0x005315e8 | 680 |
| `_ZN7FeaCore11PostRecStopEPN5MprIf16PostRecStopParamE` | 0x00532aac | 100 |

## Reproduction

Run `python -m tools.research.knowledge_map query <address>` for each address above. From the repository root, save the reader below to `artifacts/analysis/shard_read.py` and run `python artifacts/analysis/shard_read.py 531208 5315e8 532aac`. It verifies the image digest, looks up export bounds in the local SQLite index, and disassembles the corresponding ELF bytes in Thumb mode. Embedded literal pools may appear as instructions in linear output. The findings follow reachable instructions only.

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

The 256 cases cover 16 states with four counts and two pointer choices for preparation, both post-stop results and null requests, plus indexed relay comparisons. Status values here are local, before completion dispatch. The replay skips the initial preparation helper, stops at branch boundaries and injects post-stop results. It constrains recording lifecycle tests without establishing a change to encoder geometry or MP4 headers.

## Original-code replay

Save the script below as `artifacts/analysis/e2300041.py` and run `python artifacts/analysis/e2300041.py`. Two runs gave the same outputs, using Unicorn 2.1.4 and pyelftools 0.33.

```python
from hashlib import sha256
from pathlib import Path
from struct import pack, unpack
from elftools.elf.elffile import ELFFile
from unicorn import UC_HOOK_CODE, Uc, UC_ARCH_ARM, UC_MODE_THUMB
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

from unicorn.arm_const import UC_ARM_REG_R2, UC_ARM_REG_R3

base = 0x3000000
u.mem_map(base, 0x8000)
obj, slot, chapter, stack, done = [base + n for n in (0, 0x1000, 0x2000, 0x6000, 0x7000)]
args = (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3)

def start(first, second, third):
    for reg, value in zip(args, (obj, first, second, third)):
        u.reg_write(reg, value)
    u.reg_write(UC_ARM_REG_SP, stack)
    u.reg_write(UC_ARM_REG_LR, done | 1)

def regs():
    return [u.reg_read(reg) for reg in args]

def step(begin, end):
    hook = u.hook_add(UC_HOOK_CODE, lambda engine, *args: engine.emu_stop(), begin=end, end=end)
    u.emu_start(begin | 1, end, count=500)
    u.hook_del(hook)
    assert u.reg_read(UC_ARM_REG_PC) == end, (cases, hex(begin), hex(end), hex(u.reg_read(UC_ARM_REG_PC)))

def put(addr, value):
    u.mem_write(addr, pack("<I", value))



def word(addr):
    return unpack("<I", u.mem_read(addr, 4))[0]

def sp():
    return u.reg_read(UC_ARM_REG_SP)


cases = 0
flags = obj + 0x1a8a
def prepare(ptr, n):
    start(ptr, n, 0)
    step(0x531208, 0x53121e)
    step(0x531222, 0x5312fc if ptr and 1 <= n <= 4 and state in (3,4) else 0x531482)

for state in range(16):
    put(obj + 0x2bc, state)
    for ptr in (0, chapter):
        for n in (0, 1, 4, 5):
            prepare(ptr, n)
            assert word(sp()) == (10 if state not in (3,4) else 0 if ptr and 1 <= n <= 4 else 5)
            cases += 1
    for n in (0, 1):
        start(chapter, n, 0)
        allowed = state in (2,3,4,14)
        step(0x5315e8, (0x531610 if n else 0x531714) if allowed else 0x531756)
        assert word(sp()+4) == (0 if allowed else 10)
        cases += 1
    for ptr, result in [(0,5), (chapter,0), (chapter,19)]:
        put(flags, 0xabcdefff)
        start(ptr, 0, 0)
        if not ptr or state == 14:
            step(0x532aac, 0x532ae4)
            assert word(sp()+4) == (0 if ptr else 5)
            assert word(flags) == (0xabcdef00 if ptr else 0xabcdefff)
        else:
            step(0x532aac, 0x880468)
            assert regs()[0] == ptr
            u.reg_write(UC_ARM_REG_R0, result)
            step(0x532ad6, 0x532ae4 if result else 0x532afe)
            assert word(sp()+4) == result
            assert word(flags) == (0xabcdefff if result else 0xabcd0000)
        cases += 1

state = 3
put(obj + 0x2bc, state)
for index in range(4):
    target = obj + index * 0x108
    put(chapter, index)
    put(target + 0x1650, 23)
    for value in (0, 23, 24):
        put(chapter + 4, value)
        for mask in range(4):
            put(target + 0x173c, (mask & 1) | ((mask >> 1) << 8))
            prepare(chapter, 1)
            reject = not value or (value == 23 and mask & 1)
            step(0x5312fc, 0x5312d6 if reject else 0x531278)
            if reject:
                assert regs()[3] == 5
            start(chapter, 1, 0)
            reject = not value or value == 23 or mask & 2
            step(0x5315e8, 0x53170c if reject else 0x53164a)
            assert word(sp()+4) == (5 if not value else 10 if reject else 0)
            cases += 1
assert cases == 256
print(cases)
```

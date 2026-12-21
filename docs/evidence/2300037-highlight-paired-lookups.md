# E2300037 - Trace paired lookups for highlight movie and scenario requests

2026-12-16. ILCE-6400 2.00 updater libmpr.so, M2F.

MakeHighlightMovie, SetScenarioInfo and LoadHighlightMovie call 0x54101c twice through the receiver at +0x9c when the first lookup succeeds. Make and Load use incoming R1 first. SetScenarioInfo uses incoming R3.

The second keys come from entry SP, SP+8 and SP respectively. The output pointers are four bytes apart, descending from post-prologue SP+0x54, +0x34 and +0x1c respectively. A nonzero first result bypasses the second call. A nonzero second result reaches 0x8749d4 as R2 with receiver +0x94, then returns to R0 before the common exit block.

| ELF export | Virtual address | Bytes |
| --- | --- | ---: |
| `_ZN12FeaHighlight18MakeHighlightMovieEmmN3MPR8PlayModeEmN11pub_EntryId7EntryIdES3_NS0_14HighlightThemeEmbNS0_17HighlightDurationEmmbmbPS3_m` | 0x00526988 | 392 |
| `_ZN12FeaHighlight15SetScenarioInfoEPvmmmN3MPR8PlayModeEmmm` | 0x00526b2c | 368 |
| `_ZN12FeaHighlight18LoadHighlightMovieEmmN3MPR8PlayModeEmN11pub_EntryId7EntryIdEm` | 0x0052735c | 316 |

## Reproduction

Run `python -m tools.research.knowledge_map query <address>` for each address above. From the repository root, save the reader below to `artifacts/analysis/shard_read.py` and run `python artifacts/analysis/shard_read.py 526988 526b2c 52735c`. It verifies the image digest, looks up export bounds in the local SQLite index, and disassembles the corresponding ELF bytes in Thumb mode. Embedded literal pools may appear as instructions in linear output. The findings follow reachable instructions only.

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

The 96 cases inject both lookup outcomes and skip logging calls. They distinguish selection inputs from downstream movie parameters. Key semantics, final exit handling and any link to MP4 frame geometry remain open.

## Original-code replay

Save the script below as `artifacts/analysis/e2300037.py` and run `python artifacts/analysis/e2300037.py`. Two runs gave the same outputs, using Unicorn 2.1.4 and pyelftools 0.33.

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
put(obj + 0x9c, slot)
put(obj + 0x94, chapter)
paths = [
    (0x526988, 0x5269b0, 0x5269be, 0x5269d2, 0x5269e2, 0x5269e6, 0x526ace, 0, 0x54),
    (0x526b2c, 0x526b4c, 0x526b5a, 0x526b6c, 0x526b7c, 0x526b80, 0x526c56, 8, 0x34),
    (0x52735c, 0x527378, 0x527384, 0x527394, 0x5273a4, 0x5273a8, 0x527454, 0, 0x1c),
]
for entry, first, after, second, restore, ok, exit_pc, off, dest in paths:
    for key in (0, 1, 0x80000001, 0xffffffff):
        for a in (0, 0x80000000):
            for b in (0, 1, 0x10000, 0xffffffff):
                start(key, 12, key ^ 7)
                for i in (0, 4, 8):
                    put(stack + i, key ^ (32 + i))
                step(entry, first - 4)
                step(first, 0x54101c)
                assert regs()[:3] == [slot, key ^ (7 if off == 8 else 0), sp() + dest]
                u.reg_write(UC_ARM_REG_R0, a)
                step(after, exit_pc if a else 0x54101c)
                if a:
                    assert regs()[0] == a
                else:
                    assert regs()[:3] == [slot, key ^ (32 + off), sp() + dest - 4]
                    u.reg_write(UC_ARM_REG_R0, b)
                    step(second, 0x8749d4 if b else ok)
                    if b:
                        assert regs()[0] == chapter and regs()[2] == b
                        u.reg_write(UC_ARM_REG_R0, 99)
                        step(restore, exit_pc)
                        assert regs()[0] == b
                cases += 1
assert cases == 96
print(cases)
```

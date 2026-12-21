# E2300022 - Trace XAVC, MCF and DCF chapter position handling

2026-12-15. ILCE-6400 2.00 updater libmpr.so, M2E.

XAVC, MCF and DCF pass the low 16 bits of status and position to 0x4cd814 with selector 4. Their chapter calls preserve all 32 position bits. XAVC distinguishes status 11 from 0x1000b even though both yield the same trace value.

The receiver at +0x10 gets selector 2 first. MCF and XAVC return 10 if the +0xcc slot pointer or its first word is zero. DCF dereferences the slot directly and forwards a zero inner value to 0x466068. DCF and MCF (0x705e68) pass the inner value, status == 0 and position in r0-r2. XAVC (0x93fb54) inserts status == 11 in r2 and uses r3 for position. The comparison includes status 0x10000, which traces as zero and fails the zero test. The fixture omits a null outer DCF slot.

| ELF export | Virtual address | Bytes |
| --- | --- | ---: |
| `_ZN11XavcChpList18DubbingPostProcessEN3MPR5ErrCdEmb` | 0x004d9de0 | 380 |
| `_ZN10McfChpList18DubbingPostProcessEN3MPR5ErrCdEmb` | 0x004d73f8 | 364 |
| `_ZN10DcfChpList18DubbingPostProcessEN3MPR5ErrCdEmb` | 0x004cc200 | 348 |

## Reproduction

Run `python -m tools.research.knowledge_map query <address>` for each address above. From the repository root, save the reader below to `artifacts/analysis/shard_read.py` and run `python artifacts/analysis/shard_read.py 4d9de0 4d73f8 4cc200`. It verifies the image digest, looks up export bounds in the local SQLite index, and disassembles the corresponding ELF bytes in Thumb mode. Embedded literal pools may appear as instructions in linear output. The findings follow reachable instructions only.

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

The 192 synthetic cases stop at the chapter backend or the empty-slot return. The trace calls and temporary constructor are skipped. Clip persistence and MP4 geometry remain open.

## Original-code replay

Save the script below as `artifacts/analysis/e2300022.py` and run `python artifacts/analysis/e2300022.py`. Two runs gave the same outputs, using Unicorn 2.1.4 and pyelftools 0.33.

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
    u.emu_start(begin | 1, end, count=500)
    assert u.reg_read(UC_ARM_REG_PC) == end

def put(addr, value):
    u.mem_write(addr, pack("<I", value))


put(obj + 0x10, 0x1234)
cases = 0
for entry, ctor, trace, target in [
    (0x4cc200, 0x4cc224, 0x4cc234, 0x466068),
    (0x4d73f8, 0x4d742e, 0x4d743e, 0x705e68),
    (0x4d9de0, 0x4d9e16, 0x4d9e26, 0x93fb54),
]:
    for outer, inner in [(slot, chapter), (slot, 0), (0, 0)]:
        if entry == 0x4cc200 and not outer:
            continue
        put(obj + 0xcc, outer)
        put(slot, inner)
        for status in (0, 1, 10, 11, 12, 0x10000, 0x1000b, 0xffffffff):
            for position in (0, 0x12345678, 0xffffffff):
                start(status, position, 1)
                step(entry, 0x4cd814)
                assert regs() == [0x1234, 2, 0, 0]
                cases += 1
                if not inner and entry != 0x4cc200:
                    step(entry + 32, done)
                    assert regs()[0] == 10 and u.reg_read(UC_ARM_REG_SP) == stack
                    continue
                step(entry + 32, ctor)
                step(ctor + 4, trace)
                assert regs() == [0x1234, 4, status & 65535, position & 65535]
                step(trace + 4, target)
                expected = [inner, int(status == 0)]
                if entry == 0x4d9de0:
                    expected.append(int(status == 11))
                expected.append(position)
                assert regs()[:len(expected)] == expected
print(cases, "dubbing paths passed")
```

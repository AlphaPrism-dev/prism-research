# E2300029 - Verify decoder stop and close status conversion and PostProc return

2026-12-15. ILCE-6400 2.00 updater libmpr.so, M2D.

MprLibCore::AudioDecClose and AudioDecStop both run 0x87f264 after dispatch. It preserves zero and maps any nonzero word to 8. PostProc instead sets r0 to zero at 0x87f406 after its call to 0x35f574, including when the supplied result has its high bit set.

The stop and close wrappers clear a single byte at entry SP minus 12 via updater libc and pass its address with r1 = 0x44 to 0x35c734 and 0x35c658 respectively. PostProc passes entry SP minus 20 in r0. Null and non-null request pointers gave the same results. Each simulated return restored SP. This extends the request observations in [E2906](https://github.com/AlphaPrism-dev/prism-research/blob/e1c8b5fe31317ba2b2a8bf584a2fd57f847646c0/docs/evidence/2906-audio-decoder-request-layouts.md) through the wrapper epilogues.

| ELF export | Virtual address | Bytes |
| --- | --- | ---: |
| `_ZN10MprLibCore13AudioDecCloseEPN5MprIf18AudioDecCloseParamE` | 0x0087f272 | 34 |
| `_ZN10MprLibCore12AudioDecStopEPN5MprIf17AudioDecStopParamE` | 0x0087f294 | 34 |
| `_ZN10MprLibCore8PostProcEPN5MprIf16PostRecStopParamE` | 0x0087f3e8 | 52 |

## Reproduction

Run `python -m tools.research.knowledge_map query <address>` for each address above. From the repository root, save the reader below to `artifacts/analysis/shard_read.py` and run `python artifacts/analysis/shard_read.py 87f272 87f294 87f3e8`. It verifies the image digest, looks up export bounds in the local SQLite index, and disassembles the corresponding ELF bytes in Thumb mode. Embedded literal pools may appear as instructions in linear output. The findings follow reachable instructions only.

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

The 42 cases inject seven result words at each dispatch boundary for two request pointers. PostProc logging calls are skipped. The callee result register is a fixture, with no inferred return type for 0x35f574. Device completion, file finalization and video geometry remain open.

## Original-code replay

Save the script below as `artifacts/analysis/e2300029.py` and run `python artifacts/analysis/e2300029.py`. Two runs gave the same outputs, using Unicorn 2.1.4 and pyelftools 0.33.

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



image("nflasha7_unpacked/lib/libc-2.11.2.so", "bceb5cfb7769b54bf9c9d178b8a5f4579531c0f60e673cbcae872a8c7a3508fb", 0x2000000)
put(0xc08de8, 0x205fa10)
cases = 0
for entry, target in [(0x87f272, 0x35c658), (0x87f294, 0x35c734), (0x87f3e8, 0x35f574)]:
    for request in (0, slot):
        for status in (0, 1, 5, 8, 0x31000002, 0x80000000, 0xffffffff):
            start(0, 0, 0)
            u.reg_write(UC_ARM_REG_R0, request)
            if entry == 0x87f3e8:
                step(entry, 0x87f3f4)
                step(0x87f3f8, 0x87f3fc)
                step(0x87f400, target)
                assert regs()[0] == stack - 20
                resume = 0x87f406
                expected = 0
            else:
                u.mem_write(stack - 13, b"XYZ")
                step(entry, target)
                assert regs()[:2] == [stack - 12, 0x44]
                assert u.mem_read(stack - 13, 3) == b"X" + bytes(1) + b"Z"
                resume = entry + 22
                expected = 8 if status else 0
            u.reg_write(UC_ARM_REG_R0, status)
            step(resume, done)
            assert regs()[0] == expected and sp() == stack
            cases += 1
print(cases, "completion cases passed")
```

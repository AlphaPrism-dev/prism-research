# E2300036 - Verify last clip flags and planning metadata output initialization

2026-12-16. ILCE-6400 2.00 updater libmpr.so, M2E.

MXF GetLastClipInfo forwards both flag pointers and ClipName to the sequence at receiver +4. The sequence clears both bytes on entry and sets both before the +0x9c callback only when the result at 0x8c5980 is zero and the word at frame +0x140 is nonzero.

At 0x8c593c the initial helper receives ClipName and 0x8c. The copy call at 0x8c59da also takes length 0x8c. The interface forwards the sequence result to virtual slot +0x18 at 0x8c02a4. GetPlanningMetaFileInfoList clears the byte and word addressed by incoming SP and SP+4 respectively before calling 0x7c77ec with a local buffer and 0x40, independent of the caller capacity.

| ELF export | Virtual address | Bytes |
| --- | --- | ---: |
| `_ZN9mxfIfo_If15GetLastClipInfoEPbS0_PN3MPR8ClipNameE` | 0x008c0260 | 120 |
| `_ZN15mxfIfo_Sequence15GetLastClipInfoEPbS0_PN3MPR8ClipNameE` | 0x008c591c | 340 |
| `_ZN11MMgrMbpAcsr27GetPlanningMetaFileInfoListEPcmPN3MPR20PlanningMetaFileInfoEPbPm` | 0x007c7e44 | 488 |

## Reproduction

Run `python -m tools.research.knowledge_map query <address>` for each address above. From the repository root, save the reader below to `artifacts/analysis/shard_read.py` and run `python artifacts/analysis/shard_read.py 8c0260 8c591c 7c7e44`. It verifies the image digest, looks up export bounds in the local SQLite index, and disassembles the corresponding ELF bytes in Thumb mode. Embedded literal pools may appear as instructions in linear output. The findings follow reachable instructions only.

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

The 48 cases skip intervening calls and inject sequence results. The byte and word guards check store widths. This isolates initial metadata outputs for clip validation. It leaves final flag meanings, file contents and any connection to MP4 aspect fields open.

## Original-code replay

Save the script below as `artifacts/analysis/e2300036.py` and run `python artifacts/analysis/e2300036.py`. Two runs gave the same outputs, using Unicorn 2.1.4 and pyelftools 0.33.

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
flag, count = base + 0x3000, base + 0x3100
for a in (0, 1, 0x80000000, 0xffffffff):
    for b in (0, 1, 0xffffffff):
        for capacity in (0, 1, 64, 0xffffffff):
            put(obj + 4, slot)
            start(flag, count, chapter)
            step(0x8c0260, 0x8c0274)
            step(0x8c028a, 0x8c591c)
            assert regs() == [slot, flag, count, chapter]
            for addr in (flag, count):
                put(addr, 0xabcdefab)
            step(0x8c591c, 0x8c593c)
            assert regs()[:2] == [chapter, 0x8c]
            assert word(flag) == word(count) == 0xabcdef00
            put(sp() + 0x140, b)
            put(slot + 0x2ec, chapter)
            put(chapter + 0x9c, done | 1)
            u.reg_write(UC_ARM_REG_R0, a)
            for addr in (flag, count):
                put(addr, 0xabcdefab)
            hit = a == 0 and b != 0
            step(0x8c5980, 0x8c5a08 if a else done if hit else 0x8c5a10)
            assert word(flag) == word(count) == 0xabcdef00 + hit
            start(slot, capacity, chapter)
            put(stack, flag)
            put(stack + 4, count)
            put(count + 4, 0x12345678)
            step(0x7c7e44, 0x7c7e6c)
            step(0x7c7e70, 0x7c7e7a)
            assert regs()[3] == capacity
            step(0x7c7e7e, 0x7c77ec)
            assert regs() == [obj, slot, sp() + 0x1c8, 64]
            assert word(flag) == 0xabcdef00 and word(count) == 0
            assert word(count + 4) == 0x12345678
            cases += 1
assert cases == 48
print(cases)
```

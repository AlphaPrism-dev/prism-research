# E2300038 - Verify three indirect call layouts with original firmware callbacks

2026-12-16. ILCE-6400 2.00 updater libmpr.so, M9R.

Three unnamed M9R entries propagate the indirect call result in R0. At 0x57dfd0 the receiver is loaded from object +0x54 and the target from receiver +0x44. Incoming R1 and R2 survive. At 0x594444 the corresponding offsets are +0x64 and +0x5c, with R1 pointing to a 16-byte stack record and R2 set to 16. At 0x8c81f4 the target comes from object +0x10 and the argument registers become incoming R1, the word at object +0x0c and the original object.

The record at entry SP-24 contains four little-endian words at offsets 0, 4, 8 and 12. Only the second is nonzero (0x01020006, loaded from 0x594468). The indexed spans include other code or literal data. The three returns are at 0x57dfda, 0x594466 and 0x8c8202 respectively. No separate claim is made for adjacent entry points.

| ELF symbol | Virtual address | Indexed span (bytes) |
| --- | --- | ---: |
| Unnamed | 0x0057dfd0 | 24 |
| Unnamed | 0x00594444 | 40 |
| Unnamed | 0x008c81f4 | 32 |

## Reproduction

Run `python -m tools.research.knowledge_map query <address>` for each address above. From the repository root, save the reader below to `artifacts/analysis/shard_read.py` and run `python artifacts/analysis/shard_read.py 57dfd0 594444 8c81f4`. It verifies the image digest, looks up indexed spans in the local SQLite index, and disassembles the corresponding ELF bytes in Thumb mode. Embedded literal pools may appear as instructions in linear output. The findings follow reachable instructions only.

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
  sym,n=db.execute('select name,(select min(vaddr) from functions where vaddr>f.vaddr)-f.vaddr from functions f where vaddr=?',(a,)).fetchone()
  print(hex(a),n,sym)
  f.seek(next(e.address_offsets(a)))
  for i in Cs(CS_ARCH_ARM,CS_MODE_THUMB).disasm(f.read(n),a): print(hex(i.address),i.mnemonic,i.op_str)
```

The 528 original-code replays use synthetic callback tables populated with real updater libc functions. There are 256 comparisons or copies at each of 0x57dfd0 and 0x8c81f4 and 16 guarded record copies at 0x594444. The observer records callback arguments without altering execution. Each entry runs through its own return with zero stubbed calls. The initial record check failed because I transcribed its second word incorrectly. The literal and the copied record both give 0x01020006.

The SPEC_READY scope is the dispatch ABI, including the stack record. These tests do not identify the callback addresses installed by a camera, the record's purpose, or an MP4 FourCC or dimension field. A next step for Open Gate research is to trace the slot assignments before interpreting any of these words as geometry.

## Original-code replay

Save the script below as `artifacts/analysis/e2300038.py` and run `python artifacts/analysis/e2300038.py`. Two runs gave the same outputs, using Unicorn 2.1.4 and pyelftools 0.33.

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

def put(addr, value):
    u.mem_write(addr, pack("<I", value))



def sp():
    return u.reg_read(UC_ARM_REG_SP)

from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_R7

libc = 0x2000000
suffix = "nflasha7_unpacked/lib/libc-2.11.2.so"
image(suffix, "bceb5cfb7769b54bf9c9d178b8a5f4579531c0f60e673cbcae872a8c7a3508fb", libc)
with next(Path("firmware").rglob(suffix)).open("rb") as f:
    symbols = {s.name: libc + s["st_value"] for s in ELFFile(f).get_section_by_name(".dynsym").iter_symbols()}
targets = {symbols[name] & ~1 for name in ("memcpy", "memcmp", "strcmp", "strcpy")}
seen = []
def observe(engine, pc, size, data):
    if pc in targets:
        seen.append((pc, *(engine.reg_read(reg) for reg in args[:3])))

u.hook_add(UC_HOOK_CODE, observe)
cases = 0
def run(entry, name, expected):
    global cases
    seen.clear()
    u.reg_write(UC_ARM_REG_R7, 0x71350000)
    u.emu_start(entry | 1, done, count=5000)
    assert u.reg_read(UC_ARM_REG_PC) == done and sp() == stack
    assert u.reg_read(UC_ARM_REG_R7) == 0x71350000
    assert seen == [(symbols[name] & ~1, *expected)], seen
    cases += 1
    return u.reg_read(UC_ARM_REG_R0)

def sign(v):
    return -1 if v >> 31 else int(v != 0)

for i in range(16):
    dst, src = slot + 0x100 * i, chapter + 0x100 * i
    for n in (0, 1, 3, 4, 7, 16, 31, 64):
        a = bytes([1 + i]) * n
        b = bytes([16 - i]) * n
        u.mem_write(src, b + bytes(8))
        for name in ("memcmp", "memcpy"):
            u.mem_write(dst, a + bytes(68 - n))
            put(obj + 0x54, dst)
            put(dst + 0x44, symbols[name])
            before = bytes(u.mem_read(dst - 4, 0x60))
            start(src, n, 0)
            value = run(0x57dfd0, name, (dst, src, n))
            if name == "memcmp":
                assert sign(value) == (a > b) - (a < b)
                expected = before
            else:
                assert value == dst
                expected = before[:4] + b + before[4+n:]
            assert u.mem_read(dst - 4, 0x60) == expected
        for name in ("strcmp", "strcpy"):
            put(obj + 0xc, src)
            put(obj + 0x10, symbols[name])
            u.mem_write(dst, a + bytes(1) + bytes([99]) * 8)
            start(dst, 0, 0)
            value = run(0x8c81f4, name, (dst, src, obj))
            if name == "strcmp":
                assert sign(value) == (a > b) - (a < b)
                expected = a
            else:
                assert value == dst
                expected = b
            assert u.mem_read(dst, n + 9) == expected + bytes(1) + bytes([99]) * 8
        assert u.mem_read(src, n + 8) == b + bytes(8)
    put(obj + 0x64, dst)
    put(dst + 0x5c, symbols["memcpy"])
    u.mem_write(dst - 4, bytes([i + 1]) * 24)
    u.mem_write(stack - 24, bytes([i + 1]) * 16)
    start(src, i, 0)
    assert run(0x594444, "memcpy", (dst, stack - 24, 16)) == dst
    guard = bytes([i + 1]) * 4
    assert u.mem_read(dst - 4, 24) == guard + pack("<4I", 0, 0x1020006, 0, 0) + guard
assert cases == 528
print(cases)
```

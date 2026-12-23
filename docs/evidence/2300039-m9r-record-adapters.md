# E2300039 - Verify three receiver adjustments and two cleanup entry points

2026-12-16. ILCE-6400 2.00 updater libmpr.so, M9R.

Three M9R Thumb entries subtract four from R0 and tail-branch. The pairs are 0x670e64 to 0x670e44, 0x690c7c to 0x690c5c and 0x67ca08 to 0x67c9b4. Each returns the adjusted pointer on the tested cleanup paths. The first two destinations write a pair of words to the adjusted object at offsets 0 and 4 before calling 0x67c9b4.

The first word is the literal at 0x670e60 or 0x690c78 plus 8. The second is 0x3a0 higher. The common path replaces these with the literal at 0x67ca04 and that value plus 0x3a0. With +8 initially zero it writes zero there, processes +0x84, then calls 0x67b672 for +0xfc, +0x100 and +0x104 in that order. Each non-null child receives a call through its table at +4 and its parent slot is cleared after the call. Finally 0x6804e4 writes another pair separated by 0x38c before 0x6c6af4 and 0x6cc218 replace the second and first words respectively.

| ELF symbol | Virtual address | Indexed span (bytes) |
| --- | --- | ---: |
| Unnamed | 0x00670e64 | 8 |
| Unnamed | 0x00670e44 | 32 |
| Unnamed | 0x00690c7c | 8 |
| Unnamed | 0x00690c5c | 32 |
| Unnamed | 0x0067ca08 | 8 |

## Reproduction

Run `python -m tools.research.knowledge_map query <address>` for each address above. From the repository root, save the reader below to `artifacts/analysis/shard_read.py` and run `python artifacts/analysis/shard_read.py 670e64 670e44 690c7c 690c5c 67ca08`. It verifies the image digest, looks up indexed spans in the local SQLite index, and disassembles the corresponding ELF bytes in Thumb mode. Embedded literal pools may appear as instructions in linear output. The findings follow reachable instructions only.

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

The 320 original-code cases cover five entries, four parent addresses and all 16 child masks. The synthetic child tables point to the actual 0x6804e4 routine. The observers record calls and writes without altering execution. All cases return to the caller with zero stubbed calls. The checks compare the ordered parent writes, complete guarded parent and child buffers, receiver arguments, return pointer, stack and R7.

SPEC_READY covers the three adjustment thunks and two direct entry points. The common helper itself is outside this promotion. Its non-null +8 path, exception paths, production child targets and object class remain open. These layouts distinguish adjusted object addresses from field offsets during recording analysis. No MP4 dimension field or Open Gate behavior was identified.

## Original-code replay

Save the script below as `artifacts/analysis/e2300039.py` and run `python artifacts/analysis/e2300039.py`. Two runs gave the same outputs, using Unicorn 2.1.4 and pyelftools 0.33.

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

from unicorn import UC_HOOK_MEM_WRITE, UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_R7

def word(a):
    return unpack("<I", u.mem_read(a, 4))[0]

def pair(literal, offset, delta):
    first = word(literal) + offset
    return [(0, first), (4, first + delta)]

paths = [
    (0x670e64, 0x670e44, 4, pair(0x670e60, 8, 0x3a0)),
    (0x670e44, 0x670e44, 0, pair(0x670e60, 8, 0x3a0)),
    (0x690c7c, 0x690c5c, 4, pair(0x690c78, 8, 0x3a0)),
    (0x690c5c, 0x690c5c, 0, pair(0x690c78, 8, 0x3a0)),
    (0x67ca08, 0x67c9b4, 4, []),
]
tail = pair(0x680510, 0, 0x38c) + [(4, word(0x6c6b00)), (0, word(0x6cc224))]
fields = (0x84, 0xfc, 0x100, 0x104)
writes, calls = [], []
def observe_write(engine, access, address, size, value, data):
    if parent - 4 <= address < parent + 0x10c:
        writes.append((address - parent, size, value))

def observe_call(engine, address, size, data):
    if address in (0x670e44, 0x690c5c, 0x67c9b4, 0x67b672, 0x6804e4):
        calls.append((address, engine.reg_read(UC_ARM_REG_R0)))

u.hook_add(UC_HOOK_MEM_WRITE, observe_write)
u.hook_add(UC_HOOK_CODE, observe_call)
put(chapter + 4, 0x6804e5)
cases = 0
for entry, target, adjustment, prefix in paths:
    for i in range(4):
        parent = obj + 0x100 + i * 0x200
        for mask in range(16):
            fill = bytes([0x31 + i]) * 0x110
            u.mem_write(parent - 4, fill)
            put(parent + 8, 0)
            expected = prefix + pair(0x67ca04, 0, 0x3a0) + [(8, 0)]
            edges = [(target, parent)] if prefix else []
            edges.append((0x67c9b4, parent))
            for j, field in enumerate(fields):
                if j == 1:
                    edges.append((0x67b672, parent))
                child = slot + j * 32
                u.mem_write(child, bytes([0x77]) * 32)
                put(child, chapter)
                live = mask & (1 << j)
                put(parent + field, child if live else 0)
                if live:
                    edges.append((0x6804e4, child))
                    expected.append((field, 0))
            edges.append((0x6804e4, parent))
            expected += tail
            before = bytearray(u.mem_read(parent - 4, len(fill)))
            for offset, value in expected:
                before[offset + 4:offset + 8] = pack("<I", value)
            start(0, 0, 0)
            u.reg_write(UC_ARM_REG_R0, parent + adjustment)
            u.reg_write(UC_ARM_REG_R7, 0x98765432)
            writes.clear()
            calls.clear()
            u.emu_start(entry | 1, done, count=1000)
            assert u.reg_read(UC_ARM_REG_PC) == done and sp() == stack
            assert u.reg_read(UC_ARM_REG_R7) == 0x98765432
            assert u.reg_read(UC_ARM_REG_R0) == parent
            assert calls == edges, calls
            assert writes == [(o, 4, v) for o, v in expected], writes
            assert u.mem_read(parent - 4, len(fill)) == before
            for j in range(4):
                head = (word(0x6cc224), word(0x6c6b00)) if mask & (1 << j) else (chapter, 0x77777777)
                assert u.mem_read(slot + j * 32, 32) == pack("<II", *head) + bytes([0x77]) * 24
            cases += 1
assert cases == 320
print(cases)
```

# E2300042 - Verify ten indexed dispatch slots and nonzero status routing

2026-12-16. ILCE-6400 2.00 updater libmpr.so, M9R.

Ten adjacent M9R functions select the receiver at object +0x34 + 4 times the word at +0x30. They preserve incoming R1 and R2 for the call and load consecutive slots +0x08 through +0x2c from the table at receiver +0. The callback result returns unchanged in R0, including after the nonzero status path with mask bit 1 clear.

The zero path bypasses 0x905a08. For nonzero results the four arguments at that helper are 1, the literal from entry +40, an entry-specific number, and the full result. In increasing entry order the numbers are 186, 196, 206, 216, 226, 236, 246, 256, 266 and 277. The last step is 11. The helper calls 0x9058c8 with 1 and reaches 0x905a54 when bit 1 of the word addressed by the literal at 0x9058e4 is clear.

| ELF symbol | Virtual address | Indexed span (bytes) |
| --- | --- | ---: |
| Unnamed | 0x00906a78 | 44 |
| Unnamed | 0x00906aa4 | 44 |
| Unnamed | 0x00906ad0 | 44 |
| Unnamed | 0x00906afc | 44 |
| Unnamed | 0x00906b28 | 44 |
| Unnamed | 0x00906b54 | 44 |
| Unnamed | 0x00906b80 | 44 |
| Unnamed | 0x00906bac | 44 |
| Unnamed | 0x00906bd8 | 44 |
| Unnamed | 0x00906c04 | 44 |

## Reproduction

Run `python -m tools.research.knowledge_map query <address>` for each address above. From the repository root, save the reader below to `artifacts/analysis/shard_read.py` and run `python artifacts/analysis/shard_read.py 906a78 906aa4 906ad0 906afc 906b28 906b54 906b80 906bac 906bd8 906c04`. It verifies the image digest, looks up indexed spans in the local SQLite index, and disassembles the corresponding ELF bytes in Thumb mode. Embedded literal pools may appear as instructions in linear output. The findings follow reachable instructions only.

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

The 960 original-code cases cover ten slots, four receiver indices, two masks with bit 1 clear, four comparison lengths and three result signs. Only the tested table slot and receiver pointer are populated. The synthetic tables use the updater libc memcmp as a real callback. A read-only instruction observer records arguments and path selection. All ten entries run through return with zero stubbed calls.

SPEC_READY applies to dispatch and status routing under these fixtures. The synthetic comparison inputs do not establish production callback identity, legal index limits, behavior with diagnostic output enabled or a role in Open Gate recording. The next step for recording analysis is to identify the table owners before attributing any slot to an encoder or MP4 writer.

## Original-code replay

Save the script below as `artifacts/analysis/e2300042.py` and run `python artifacts/analysis/e2300042.py`. Two runs gave the same outputs, using Unicorn 2.1.4 and pyelftools 0.33.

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
def word(a):
    return unpack("<I", u.mem_read(a, 4))[0]

mask_word = word(0x9058e4)
compare = symbols["memcmp"]
events = []
def observe(engine, pc, size, data):
    if pc == (compare & ~1):
        events.append(("compare", *(engine.reg_read(r) for r in args[:3])))
    elif pc == 0x905a08:
        events.append(("status", *(engine.reg_read(r) for r in args)))
    elif pc == 0x9058c8:
        events.append(("mask", engine.reg_read(UC_ARM_REG_R0)))
    elif pc == 0x905a54:
        events.append(("exit", engine.reg_read(UC_ARM_REG_R0)))

u.hook_add(UC_HOOK_CODE, observe)
cases = 0
for i, tag in enumerate((186,196,206,216,226,236,246,256,266,277)):
    entry = 0x906a78 + 44*i
    u.mem_write(chapter, bytes(64))
    put(chapter + 8 + 4*i, compare)
    for index in range(4):
        receiver = slot + index * 128
        put(obj + 0x30, index)
        u.mem_write(obj + 0x34, bytes(16))
        put(obj + 0x34 + 4*index, receiver)
        data = pack("<I", chapter) + bytes([128]) * 60
        u.mem_write(receiver, data)
        other = chapter + 0x200
        for mask in (0, 0xfffffffd):
            put(mask_word, mask)
            for n in (5, 8, 31, 64):
                for delta in (-1, 0, 1):
                    fixture = bytearray(data)
                    fixture[n-1] += delta
                    u.mem_write(other, bytes(fixture))
                    start(other, n, 0)
                    u.reg_write(UC_ARM_REG_R7, 0x12345678)
                    events.clear()
                    u.emu_start(entry | 1, done, count=3000)
                    assert u.reg_read(UC_ARM_REG_PC) == done and sp() == stack
                    assert u.reg_read(UC_ARM_REG_R7) == 0x12345678
                    value = u.reg_read(UC_ARM_REG_R0)
                    assert (-1 if value >> 31 else int(value != 0)) == -delta
                    expected = [("compare", receiver, other, n)]
                    if delta:
                        expected += [("status", 1, word(entry+40), tag, value),
                                     ("mask", 1), ("exit", 0)]
                    assert events == expected, (i, events, expected)
                    assert u.mem_read(receiver, 64) == data
                    assert u.mem_read(other, 64) == fixture
                    cases += 1
assert cases == 960
print(cases)
```

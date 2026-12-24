# E2300030 - Verify five internal record sorting functions with the original comparator

2026-12-15. ILCE-6400 2.00 updater libmpr.so, M9R.

Five previously LOCATED M9R functions sort four-byte record pointers. Original execution from 0x92d7f8 reaches insertion sorting through 16 records and adds pivoting and partitioning at 17. The firmware comparator orders signed fields at +10 through +16, then a four-digit key at +1 through +4. All 532 cases returned with zero stubbed calls.

The input descriptor contains a pointer at +0 and a word count at +4. Its caller loads the Thumb comparator pointer 0x0092cb09 at 0x92d80c. The driver at 0x92d7c0 invokes 0x92d6c4 before 0x92d790. For a nonempty range longer than 16 words, 0x92d692 passes first, middle and last element addresses to 0x92d5fe. It tail-calls 0x92d64c with the scan starting one word past the pivot. The two scans use the original comparator in opposite operand orders and swap through 0x92d5f2 until they meet. The final pass at 0x92d790 uses 0x92d74c on at most 16 leading words, then 0x92d3fe on the tail for longer inputs. The SQL index bounds are distances to the next indexed address. The interval at 0x92d790 also contains the driver at 0x92d7c0.

Comparator 0x92cb08 uses 0x92cb00 to advance ten bytes, then compares a signed halfword and five signed bytes in order. Ties use 0x92c9e8, which yields -1 on a nondecimal digit. Each fixture varies one key component, including negative fields and an invalid digit. The oracle checks key order, pointer permutation, unchanged records, adjacent guards, SP restoration and actual block visits. It permits any order among equal keys. The only Python hook observes basic blocks. The original updater libc provides memmove and memcpy at base 0x02000000 via libmpr relocation slots 0xc08ab4 and 0xc08aac.

For 168 additional cases with 17 to 64 records, the replay enters 0x92d6c4 with a zero depth budget and the original comparator pointer loaded from 0x92d80c. The fallback through 0x92d5ba reaches 0x92d466. This helper compares child pointers using the fifth argument as a comparator and moves the selected child into the parent slot. The full fallback returns a sorted permutation before any final insertion pass. Forcing the depth input establishes the fallback behavior only. Its frequency in camera workloads is unknown.

| ELF symbol | Virtual address | Indexed span (bytes) |
| --- | --- | ---: |
| Unnamed | 0x0092d466 | 146 |
| Unnamed | 0x0092d64c | 70 |
| Unnamed | 0x0092d692 | 50 |
| Unnamed | 0x0092d74c | 68 |
| Unnamed | 0x0092d790 | 104 |

## Reproduction

Run `python -m tools.research.knowledge_map query <address>` for each address above. From the repository root, save the reader below to `artifacts/analysis/shard_read.py` and run `python artifacts/analysis/shard_read.py 92d466 92d64c 92d692 92d74c 92d790`. It verifies the image digest, looks up indexed spans in the local SQLite index, and disassembles the corresponding ELF bytes in Thumb mode. Embedded literal pools may appear as instructions in linear output. The findings follow reachable instructions only.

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

The records are synthetic. The test covers 13 lengths from 0 to 64, seven key components and four input orders. It does not establish the business meaning of the fields, sort stability, or MP4 dimensions. The M9R count moves from 271 to 266 LOCATED and from 32,553 to 32,558 SPEC_READY. DECOMPILED stays at 2,024.

## Original-code replay

Save the script below as `artifacts/analysis/e2300030.py` and run `python artifacts/analysis/e2300030.py`. Two runs gave the same outputs, using Unicorn 2.1.4 and pyelftools 0.33.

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

from random import Random
from unicorn import UC_HOOK_BLOCK

image("nflasha7_unpacked/lib/libc-2.11.2.so", "bceb5cfb7769b54bf9c9d178b8a5f4579531c0f60e673cbcae872a8c7a3508fb", 0x2000000)
put(0xc08ab4, 0x205f6d0)
put(0xc08aac, 0x20601c0)
visited = set()
def observe(engine, address, size, user_data):
    visited.add(address)

u.hook_add(UC_HOOK_BLOCK, observe)
rng = Random(6400)
cases = 0
for count in (0, 1, 2, 3, 7, 15, 16, 17, 18, 31, 32, 33, 64):
    for field in range(7):
        for order in ("ascending", "descending", "shuffled", "equal"):
            keys = {}
            records = {}
            for i in range(count):
                address = chapter + 32 * i
                key = [0] * 7
                key[field] = 0 if order == "equal" else i - count // 2
                digits = b"X000" if key[6] < 0 else f"{key[6]:04d}".encode()
                keys[address] = tuple(key[:6] + [max(-1, key[6])])
                record = b"A" + digits + bytes(5) + pack("<h5b", *key[:6]) + bytes(15)
                records[address] = record
                u.mem_write(address, record)
            pointers = list(records)
            if order == "descending":
                pointers.reverse()
            elif order == "shuffled":
                rng.shuffle(pointers)
            u.mem_write(slot - 4, b"LEFT" + pack(f"<{count}I", *pointers) + b"RGHT")
            put(obj, slot)
            put(obj + 4, count)
            start(0, 0, 0)
            visited.clear()
            u.emu_start(0x92d7f9, done, count=2000000)
            assert u.reg_read(UC_ARM_REG_PC) == done and sp() == stack
            actual = unpack(f"<{count}I", u.mem_read(slot, 4 * count))
            assert sorted(actual) == sorted(pointers)
            assert [keys[x] for x in actual] == sorted(keys.values())
            assert u.mem_read(slot - 4, 4) == b"LEFT"
            assert u.mem_read(slot + 4 * count, 4) == b"RGHT"
            assert all(u.mem_read(a, 32) == data for a, data in records.items())
            assert (0x92d790 in visited) == (count > 0)
            assert (0x92d74c in visited) == (count > 0)
            assert (0x92d692 in visited) == (count > 16)
            assert (0x92d64c in visited) == (count > 16)
            if count > 1:
                assert 0x92cb08 in visited
            if count == 16 and order == "descending":
                assert 0x205f6d0 in visited
            if count > 16:
                u.mem_write(slot, pack(f"<{count}I", *pointers))
                start(slot + 4 * count, 0, unpack("<I", u.mem_read(0x92d80c, 4))[0])
                u.reg_write(UC_ARM_REG_R0, slot)
                visited.clear()
                u.emu_start(0x92d6c5, done, count=2000000)
                assert u.reg_read(UC_ARM_REG_PC) == done and sp() == stack
                assert 0x92d466 in visited and 0x92cb08 in visited
                actual = unpack(f"<{count}I", u.mem_read(slot, 4 * count))
                assert sorted(actual) == sorted(pointers)
                assert [keys[x] for x in actual] == sorted(keys.values())
                assert u.mem_read(slot - 4, 4) == b"LEFT"
                assert u.mem_read(slot + 4 * count, 4) == b"RGHT"
                assert all(u.mem_read(a, 32) == data for a, data in records.items())
                cases += 1
            cases += 1
print(cases, "original sort cases passed")
```

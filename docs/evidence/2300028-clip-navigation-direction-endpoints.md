# E2300028 - Trace direction and endpoint selection in clip navigation

2026-12-15. ILCE-6400 2.00 updater libmpr.so, M2E.

PlaybackManager uses speed IDs 6, 7, 8, 9, 12, 13, 15, 17 and 18 to select the reverse branch in three clip operations. With range checking enabled and the final flag clear, checkLastClip tests range +0x14 >= clip +0x18 in reverse and range +0x2c <= clip +0x18 otherwise. Both unsigned comparisons include equality.

getNextClip copies 24 bytes from clip +4 and the word at +0x3c into separate stack locations. It passes the copy and a pointer to the word to 0x8c139c in reverse or 0x8c1494 otherwise. The subsequent call sites 0x5be64a and 0x5be666 receive clip +0x30 and a pointer to a copy of +0x34.

isMxfClip passes entry ID +0x14 to 0x8c0344 and uses its output as the input to 0x704d14. At 0x5be34c the query uses metadata +0x20 in reverse or +0x14 otherwise. Of the four injected result words 0, 1, 2 and 0xffffffff, only 1 sets the output byte. Both adjacent guards survive.

| ELF export | Virtual address | Bytes |
| --- | --- | ---: |
| `_ZN15PlaybackManager9isMxfClipEPKN11pub_EntryId7EntryIdEPbN3MPR9PlaySpeedEPP9mxfIfo_If` | 0x005be2f0 | 160 |
| `_ZN15PlaybackManager11getNextClipERKNS_8ClipInfoEN3MPR9PlaySpeedEPP9mxfIfo_IfPmS8_PNS_12SpanningModeE` | 0x005be5d8 | 332 |
| `_ZN15PlaybackManager13checkLastClipERKNS_8ClipInfoEN3MPR9PlaySpeedEbRKN7pub_Ifo7PBRangeEPP9mxfIfo_Ifb` | 0x005be724 | 316 |

## Reproduction

Run `python -m tools.research.knowledge_map query <address>` for each address above. From the repository root, save the reader below to `artifacts/analysis/shard_read.py` and run `python artifacts/analysis/shard_read.py 5be2f0 5be5d8 5be724`. It verifies the image digest, looks up export bounds in the local SQLite index, and disassembles the corresponding ELF bytes in Thumb mode. Embedded literal pools may appear as instructions in linear output. The findings follow reachable instructions only.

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

These 250 cases use IDs 0 through 23 and 0xffffffff. They run the original speed predicate, skip setup and diagnostics, and supply lookup data. The range observation stops at 0x5be794 before later checks. Media traversal and MP4 geometry remain open.

## Original-code replay

Save the script below as `artifacts/analysis/e2300028.py` and run `python artifacts/analysis/e2300028.py`. Two runs gave the same outputs, using Unicorn 2.1.4 and pyelftools 0.33.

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



put(obj + 0x14, 0x12345678)
put(obj + 0x18, 50)
put(obj + 0x30, 0x1111)
put(obj + 0x34, 0x2222)
put(obj + 0x3c, 0x3333)
put(slot, 0x4444)
output = base + 0x3000
cases = 0
for speed in (*range(24), 0xffffffff):
    reverse = speed in (6, 7, 8, 9, 12, 13, 15, 17, 18)
    start(speed, slot, output)
    put(stack, output + 4)
    put(stack + 4, output + 8)
    target = 0x8c139c if reverse else 0x8c1494
    step(0x5be5d8, target)
    receiver, record, handle, _ = regs()
    assert receiver == 0x4444 and word(handle) == 0x3333
    assert record != obj + 4 and u.mem_read(record, 24) == u.mem_read(obj + 4, 24)
    step(0x5be644 if reverse else 0x5be660, 0x5be64a if reverse else 0x5be666)
    assert regs()[0] == 0x1111 and word(regs()[1]) == 0x2222
    cases += 1
    for kind in (0, 1, 2, 0xffffffff):
        start(output, speed, slot)
        u.mem_write(output - 1, b"XYZ")
        step(0x5be2f0, 0x5be304)
        step(0x5be308, 0x5be30c)
        step(0x5be310, 0x8c0344)
        assert regs()[:2] == [0x4444, 0x12345678]
        put(regs()[2], 0x5566)
        step(0x5be324, 0x704d14)
        assert regs()[0] == 0x5566
        for offset in (0x10, 0x14, 0x1c, 0x20):
            put(regs()[1] + offset, 0x7000 + offset)
        step(0x5be32c, 0x5be34c)
        assert regs()[0] == (0x7020 if reverse else 0x7014)
        put(regs()[1], kind)
        step(0x5be350, 0x5be360)
        assert u.mem_read(output - 1, 3) == b"X" + bytes([kind == 1]) + b"Z"
        cases += 1
    for low, high in [(49, 51), (50, 50), (51, 52), (48, 49), (0, 0xffffffff)]:
        put(chapter + 0x14, low)
        put(chapter + 0x2c, high)
        start(speed, 1, chapter)
        put(stack, slot)
        put(stack + 4, 0)
        step(0x5be724, 0x5be742)
        step(0x5be746, 0x5be794)
        assert regs()[2] == int(low >= 50 if reverse else high <= 50)
        cases += 1
print(cases, "clip navigation cases passed")
```

# E2300031 - Trace recording target masks and encoder stop dispatch

2026-12-15. ILCE-6400 2.00 updater libmpr.so, M1B.

FeaCore::RecStart tests each selected target at core + 0x1640 + target * 0x108 against 0x4ffc00. A one-bit match reaches 0x5319a0. With only nonmatching words the scan reaches 0x531ad6. EncStart and EncStop store the requested target words at +0x1a90 and the count at +0x1aa0 at different points in validation.

States 3 and 4 accept a non-null array of one to four targets. With no receiver at +0x15d8, RecStart and EncStart set local status 8 before caching targets. EncStop copies the targets to both core and frame +0x40 before checking the receiver. A missing receiver or clear byte at +0x1a8c reaches 0x532fb4 with local status zero. State 14 reaches that boundary without a target copy, even for a null request. Status slots are frame +0x160, +0x144 and +8 respectively.

With a receiver and byte +0x1a8c set, EncStop sets byte +0x1a88 to one. A zero byte at +0x1a89 leads to 0x41298c with the receiver, frame +0x40 and count. Values 1 and 255 lead to 0x532f84. EncStart reaches 0x537bd0 with the first target after copying. The stride matches the aspect and resolution observations in [E2923](https://github.com/AlphaPrism-dev/prism-research/blob/e1c8b5fe31317ba2b2a8bf584a2fd57f847646c0/docs/evidence/2923-encstart-media-aspect-override.md).

| ELF export | Virtual address | Bytes |
| --- | --- | ---: |
| `_ZN7FeaCore8RecStartEPN5MprIf14RecTargetParamEm` | 0x00531934 | 2016 |
| `_ZN7FeaCore8EncStartEPN5MprIf14RecTargetParamEm` | 0x00532b10 | 1004 |
| `_ZN7FeaCore7EncStopEPN5MprIf14RecTargetParamEmb` | 0x00532efc | 472 |

## Reproduction

Run `python -m tools.research.knowledge_map query <address>` for each address above. From the repository root, save the reader below to `artifacts/analysis/shard_read.py` and run `python artifacts/analysis/shard_read.py 531934 532b10 532efc`. It verifies the image digest, looks up export bounds in the local SQLite index, and disassembles the corresponding ELF bytes in Thumb mode. Embedded literal pools may appear as instructions in linear output. The findings follow reachable instructions only.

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

The 500 original-code prefix cases include every bit in each of four target positions, with target order 2, 0, 3, 1. Execution stops at the indicated branches or calls. Completion status, the meaning of each mask bit and the path from target geometry to MP4 output remain open.

## Original-code replay

Save the script below as `artifacts/analysis/e2300031.py` and run `python artifacts/analysis/e2300031.py`. Two runs gave the same outputs, using Unicorn 2.1.4 and pyelftools 0.33.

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


from unicorn.arm_const import UC_ARM_REG_R6
targets = (2, 0, 3, 1)
u.mem_write(slot, pack("<4I", *targets))
cases = 0
for entry, reject, offset in [(0x531934, 0x531f5c, 0x160),
                              (0x532b10, 0x532d8a, 0x144),
                              (0x532efc, 0x532fb4, 8)]:
    stop = entry == 0x532efc
    for state in (2, 3, 4, 5, 14):
        put(obj + 0x2bc, state)
        for count in range(6):
            for request in (0, slot):
                for receiver in (0, chapter):
                    put(obj + 0x15d8, receiver)
                    u.mem_write(obj + 0x1a90, b"Z" * 20)
                    put(obj + 0x1a8c, 0)
                    start(request, count, 0)
                    valid = state in (3, 4) and request and 1 <= count <= 4
                    if not valid or not receiver or stop:
                        step(entry, reject)
                        if stop and state == 14:
                            expected = 0
                        elif state not in (3, 4):
                            expected = 10
                        elif not valid:
                            expected = 5
                        else:
                            expected = 0 if stop else 8
                        assert word(sp() + offset) == expected
                    elif entry == 0x532b10:
                        step(entry, 0x537bd0)
                        assert regs()[:2] == [obj, targets[0]]
                    else:
                        step(entry, 0x531ad6)
                    if valid and (stop or (receiver and entry == 0x532b10)):
                        assert word(obj + 0x1aa0) == count
                        assert u.mem_read(obj + 0x1a90, 16) == u.mem_read(slot, count * 4) + b"Z" * (16 - count * 4)
                        if stop:
                            assert u.mem_read(sp() + 64, count * 4) == u.mem_read(slot, count * 4)
                    else:
                        assert u.mem_read(obj + 0x1a90, 20) == b"Z" * 20
                    cases += 1

put(obj + 0x2bc, 3)
put(obj + 0x15d8, chapter)
for i, target in enumerate(targets):
    address = obj + 0x1640 + target * 0x108
    for bit in range(32):
        put(address, 1 << bit)
        start(slot, 4, 0)
        if (1 << bit) & 0x4ffc00:
            step(0x531934, 0x5319a0)
            assert u.reg_read(UC_ARM_REG_R6) == address
        else:
            step(0x531934, 0x531ad6)
        put(address, 0)
        cases += 1

for count in range(1, 5):
    for flag in (0, 1, 255):
        u.mem_write(obj + 0x1a88, bytes([0, flag]))
        put(obj + 0x1a8c, 1)
        start(slot, count, 0)
        step(0x532efc, 0x532f84 if flag else 0x41298c)
        assert u.mem_read(obj + 0x1a88, 2) == bytes([1, flag])
        if not flag:
            assert regs()[:3] == [chapter, sp() + 64, count]
        cases += 1
print(cases, "recording target cases passed")
```

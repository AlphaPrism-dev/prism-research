# E2300025 - Compare recording stop, clip close and live edit request checks

2026-12-15. ILCE-6400 2.00 updater libmpr.so, M1B.

FeaCore RecStop and CloseClip accept target counts 1 through 4 in states 3 and 4 at receiver +0x2bc. State 14 sends RecStop directly to 0x53222e with a zero local status, including for null requests. CloseClip records 10 at frame +0 and branches to 0x5323f0 in state 14.

For other tested states outside 3 and 4, the status slot is 10 before parameter checks. In states 3 and 4, a null target list or count 0 or 5 gives 5. CloseClip copies four bytes per target to frame +56 and calls 0x4122c8 using +0x15d8. RecStop copies to frame +64. When 0x537bd0 reports 7 for each target, it requests 8 via 0x537b70 and reaches 0x53234c with a populated receiver.

EditClipInRecording uses a count at request +0 and target words beginning at +4. Option 1 at +0x1c in state 3 selects status 10. In state 4 that option proceeds to the receiver check. A missing +0x15d8 receiver there selects 8. Per-target status words begin at frame +8 with stride 12. Accepted requests copy the count and targets to frame +56 before 0x8738f0.

| ELF export | Virtual address | Bytes |
| --- | --- | ---: |
| `_ZN7FeaCore7RecStopEPN5MprIf14RecTargetParamEmb` | 0x00532134 | 588 |
| `_ZN7FeaCore9CloseClipEPN5MprIf14CloseClipParamEm` | 0x00532380 | 248 |
| `_ZN7FeaCore19EditClipInRecordingEPN5MprIf24EditClipInRecordingParamE` | 0x00532478 | 296 |

## Reproduction

Run `python -m tools.research.knowledge_map query <address>` for each address above. From the repository root, save the reader below to `artifacts/analysis/shard_read.py` and run `python artifacts/analysis/shard_read.py 532134 532380 532478`. It verifies the image digest, looks up export bounds in the local SQLite index, and disassembles the corresponding ELF bytes in Thumb mode. Embedded literal pools may appear as instructions in linear output. The findings follow reachable instructions only.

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

The 240 cases use states 2, 3, 4, 5 and 14. RecStop uses injected lookup results and skips the state setter. The replay checks local status and dispatch boundaries. Final notifications, file closure and MP4 box writes remain open.

## Original-code replay

Save the script below as `artifacts/analysis/e2300025.py` and run `python artifacts/analysis/e2300025.py`. Two runs gave the same outputs, using Unicorn 2.1.4 and pyelftools 0.33.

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



def word(addr):
    return unpack("<I", u.mem_read(addr, 4))[0]

def sp():
    return u.reg_read(UC_ARM_REG_SP)


targets = (0x21, 0x32, 0x43, 0x54)
u.mem_write(slot, pack("<4I", *targets))
cases = 0
for state in (2, 3, 4, 5, 14):
    put(obj + 0x2bc, state)
    for count in range(6):
        for param in (0, slot):
            put(obj + 0x15d8, chapter)
            for entry, reject, offset in [(0x532380, 0x5323f0, 0), (0x532134, 0x53222e, 8)]:
                start(param, count, 1)
                if entry == 0x532134 and state == 14:
                    step(entry, reject)
                    assert word(sp() + offset) == 0
                elif state not in (3, 4) or not param or not 1 <= count <= 4:
                    step(entry, reject)
                    assert word(sp() + offset) == (10 if state not in (3, 4) else 5)
                elif entry == 0x532380:
                    step(entry, 0x4122c8)
                    assert regs()[:3] == [chapter, sp() + 56, count]
                    assert u.mem_read(sp() + 56, 4 * count) == u.mem_read(slot, 4 * count)
                else:
                    resume = entry
                    for target in targets[:count]:
                        step(resume, 0x537bd0)
                        assert regs()[:2] == [obj, target]
                        u.reg_write(UC_ARM_REG_R0, 7)
                        step(0x53217a, 0x537b70)
                        assert regs()[:3] == [obj, target, 8]
                        resume = 0x53218c
                    step(resume, 0x53234c)
                    assert u.mem_read(sp() + 64, 4 * count) == u.mem_read(slot, 4 * count)
                cases += 1
    for count in (1, 2, 3, 4):
        put(slot, count)
        u.mem_write(slot + 4, pack("<4I", *targets))
        for option in (0, 1, 2):
            put(slot + 0x1c, option)
            for receiver in (0, chapter):
                put(obj + 0x15d8, receiver)
                start(slot, 0, 0)
                rejected = state not in (3, 4) or (state == 3 and option == 1)
                if rejected or not receiver:
                    step(0x532478, 0x53256a)
                    statuses = [word(sp() + 8 + 12 * i) for i in range(4)]
                    assert statuses == [10 if rejected else 8] * count + [0] * (4 - count)
                else:
                    step(0x532478, 0x8738f0)
                    assert u.mem_read(sp() + 56, 4 + 4 * count) == u.mem_read(slot, 4 + 4 * count)
                cases += 1
    u.mem_write(slot, pack("<4I", *targets))
print(cases, "recording request cases passed")
```

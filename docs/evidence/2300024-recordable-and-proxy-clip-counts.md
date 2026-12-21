# E2300024 - Trace recordable and proxy clip counts at the 600 boundary

2026-12-15. ILCE-6400 2.00 updater libmpr.so, M2A.

AviMMgr subtracts the backend count from 600 with 32-bit wraparound for recordable clips. Synthetic counts 599, 600 and 601 give 1, 0 and 0xffffffff. Proxy queries retain the backend count and exclude content bit 0x400000.

Recordable queries first test content & 0x4ffc00. A hit calls 0x7c9748 with the +0xbd8 receiver, object+0x20 and the cleared output pointer. The exact value 0x200000 takes a separate path through +0xbcc to 0x7c2624 with six request words (1, 0, content, 1, 0xffffffff, 0xffffffff). Both subtract even on the injected nonzero status. The first maps 9 to 0x31000002 and the second preserves 9. Other unmatched inputs produce 0xffffffff and status zero. Proxy dispatch to 0x7c96c0 requires a mask hit and a clear 0x400000 bit. Other proxy inputs produce zero count and status. Null outputs yield 0x31000002 for both methods.

The AviMMgrIf wrappers use +0x2c for the manager. At 0x785664 they pass (2, 0x1cb, manager status) in r0-r2 with +0x28 context at stack +8 and tags 0x29a (recordable) or 0x2a9 (proxy) at stack +4.

| ELF export | Virtual address | Bytes |
| --- | --- | ---: |
| `_ZN7AviMMgr22GetRecordableClipCountEN3MPR11ContentTypeEPm` | 0x00776144 | 132 |
| `_ZN7AviMMgr21GetWithProxyClipCountEN3MPR11ContentTypeEPm` | 0x007761c8 | 104 |
| `_ZN9AviMMgrIf22GetRecordableClipCountEN3MPR11ContentTypeEPm` | 0x007a8644 | 60 |
| `_ZN9AviMMgrIf21GetWithProxyClipCountEN3MPR11ContentTypeEPm` | 0x007a8608 | 60 |

## Reproduction

Run `python -m tools.research.knowledge_map query <address>` for each address above. From the repository root, save the reader below to `artifacts/analysis/shard_read.py` and run `python artifacts/analysis/shard_read.py 776144 7761c8 7a8644 7a8608`. It verifies the image digest, looks up export bounds in the local SQLite index, and disassembles the corresponding ELF bytes in Thumb mode. Embedded literal pools may appear as instructions in linear output. The findings follow reachable instructions only.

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

The 720 cases include every one-bit content value and three mixed masks. Logging and temporary initialization are skipped and backend counts and statuses are supplied. The 601 input probes arithmetic only. The actual range on media, final translated return and MP4 geometry remain open.

## Original-code replay

Save the script below as `artifacts/analysis/e2300024.py` and run `python artifacts/analysis/e2300024.py`. Two runs gave the same outputs, using Unicorn 2.1.4 and pyelftools 0.33.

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


interface, output = slot, chapter
put(interface + 0x2c, obj)
put(interface + 0x28, 0x8765)
put(obj + 0xbd8, 0x8100)
put(obj + 0xbcc, 0x8200)
error = 0x31000002
mask = 0x4ffc00
cases = 0
for wrapper, manager, tag in [(0x7a8644, 0x776144, 0x29a), (0x7a8608, 0x7761c8, 0x2a9)]:
    proxy = manager == 0x7761c8
    for kind in [0, *(1 << bit for bit in range(32)), 0x400400, 0x200400, 0xffffffff]:
        for count, status in [(0, 0), (599, 0), (600, 0), (601, 0), (17, 9)]:
            for out in [0, output]:
                put(output, 0x12345678)
                start(kind, out, 0)
                u.reg_write(UC_ARM_REG_R0, interface)
                step(wrapper, manager)
                assert regs()[:3] == [obj, kind, out]
                expected, code = 0x12345678, error
                finish = wrapper + 38
                if not out:
                    step(manager, finish)
                elif proxy:
                    step(manager, 0x7870dc)
                    assert word(out) == 0
                    expected, code = 0, 0
                    if kind & mask and not kind & 0x400000:
                        step(0x7761ea, 0x7c96c0)
                        assert regs()[:3] == [0x8100, obj + 0x20, out]
                        put(out, count)
                        u.reg_write(UC_ARM_REG_R0, status)
                        expected, code = count, error if status else 0
                        step(0x776208, finish)
                    else:
                        step(0x7761ea, finish)
                elif kind & mask or kind == 0x200000:
                    if kind & mask:
                        step(manager, 0x7c9748)
                        assert regs()[:3] == [0x8100, obj + 0x20, out]
                        resume, code = 0x77616e, error if status else 0
                    else:
                        step(manager, 0x71cdc6)
                        step(0x776186, 0x7c2624)
                        assert regs()[:3] == [0x8200, sp(), out]
                        assert unpack("<6I", u.mem_read(sp(), 24)) == (1, 0, kind, 1, 0xffffffff, 0xffffffff)
                        resume, code = 0x7761a0, status
                    assert word(out) == 0
                    put(out, count)
                    u.reg_write(UC_ARM_REG_R0, status)
                    expected = (600 - count) & 0xffffffff
                    step(resume, finish)
                else:
                    step(manager, finish)
                    expected, code = 0xffffffff, 0
                assert regs()[:3] == [2, 0x1cb, code]
                assert word(sp() + 4) == tag and word(sp() + 8) == 0x8765
                assert word(output) == expected
                cases += 1
print(cases, "clip count cases passed")
```

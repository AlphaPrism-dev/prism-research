# E2300026 - Trace playback speed selection and seamless clip thresholds

2026-12-15. ILCE-6400 2.00 updater libmpr.so, M2F.

PlaybackManager::setPbSpeed stores the speed at +0x1e12bc, writes byte 1 at +0x1e15f4 and copies +0x5fe98 to +0x5fea4 for IDs 6, 7, 8, 9, 12, 13, 15, 17 and 18. Other tested IDs select +0x5fe9c. The selected group matches the negative entries returned by 0x5be390.

With a zero clip selector, isSeamlessClip passes +0x5fe9c, +0x5fea0 and +0x88 to 0x5be3a8. With byte +0xa061c clear, isSeamlessDurationInTake uses the first two fields as inputs to two conversions at 0x5bf6b6 and 0x5bf6d0. Their results replace those fields in the call to 0x5be3a8. Both paths pass the absolute speed value and 100 to the first arithmetic call. A supplied zero quotient becomes 1 in the second call. Threshold 0xffffffff bypasses the second call and produces false. A supplied second result of 21 passes the unsigned comparison for 20 and 21 and fails for 22.

| ELF export | Virtual address | Bytes |
| --- | --- | ---: |
| `_ZN15PlaybackManager10setPbSpeedEN3MPR9PlaySpeedE` | 0x005c1ac8 | 248 |
| `_ZN15PlaybackManager14isSeamlessClipERKNS_8ClipInfoEN3MPR9PlaySpeedEm` | 0x005bf7a8 | 212 |
| `_ZN15PlaybackManager24isSeamlessDurationInTakeERKNS_8ClipInfoEN3MPR9PlaySpeedE` | 0x005bf698 | 272 |

## Reproduction

Run `python -m tools.research.knowledge_map query <address>` for each address above. From the repository root, save the reader below to `artifacts/analysis/shard_read.py` and run `python artifacts/analysis/shard_read.py 5c1ac8 5bf7a8 5bf698`. It verifies the image digest, looks up export bounds in the local SQLite index, and disassembles the corresponding ELF bytes in Thumb mode. Embedded literal pools may appear as instructions in linear output. The findings follow reachable instructions only.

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

The 264 cases cover IDs 0 through 23. The original speed helpers run. The fixture supplies conversion, duration, arithmetic and threshold results. It stops before the metadata copy or final diagnostic. Actual playback timing and MP4 dimensions remain open. Related speed groups were observed in [E2934](https://github.com/AlphaPrism-dev/prism-research/blob/e1c8b5fe31317ba2b2a8bf584a2fd57f847646c0/docs/evidence/2934-playback-speed-clip-pairs.md).

## Original-code replay

Save the script below as `artifacts/analysis/e2300026.py` and run `python artifacts/analysis/e2300026.py`. Two runs gave the same outputs, using Unicorn 2.1.4 and pyelftools 0.33.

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



u.mem_map(base + 0x8000, 0x200000)
put(obj + 0x5fe98, 31)
put(obj + 0x5fe9c, 41)
put(obj + 0x5fea0, 61)
put(obj + 0x88, 7)
cases = 0
rates = [100, 0, 500, 1500, 2400, 6000, -500, -1500, -2400, -6000,
         100, 100, -100, -100, 100, -100, 100, -100, -500, 0, 0, 0, 100, 100]
for speed, rate in enumerate(rates):
    start(speed, 0, 0)
    put(obj + 0x1e15f4, 0xaabbcc00)
    step(0x5c1ac8, 0x5c1b30)
    assert word(obj + 0x1e12bc) == speed
    assert word(obj + 0x1e15f4) == 0xaabbcc01
    reverse = speed in (6, 7, 8, 9, 12, 13, 15, 17, 18)
    assert word(obj + 0x5fea4) == (31 if reverse else 41)
    assert word(sp() + 0x48) == speed
    cases += 1
    for take in (False, True):
        for threshold in (0, 20, 21, 22, 0xffffffff):
            start(speed, 0, 0)
            if take:
                step(0x5bf698, 0x5bf6b6)
                assert regs()[2] == 41
                put(regs()[3], 411)
                step(0x5bf6ba, 0x5bf6d0)
                assert regs()[2] == 61
                put(regs()[3], 611)
                step(0x5bf6d4, 0x5be3a8)
                assert regs()[:3] == [411, 611, 7]
                after, divide, limit, scale, compare, log, out = (
                    0x5bf704, 0x5bf714, 0x5bf71c, 0x5bf732, 0x5bf736, 0x5bf788, 2)
            else:
                step(0x5bf7a8, 0x5be3a8)
                assert regs()[:3] == [41, 61, 7]
                after, divide, limit, scale, compare, log, out = (
                    0x5bf7fa, 0x5bf80a, 0x5bf812, 0x5bf82c, 0x5bf830, 0x5bf85e, 3)
            u.reg_write(UC_ARM_REG_R0, 210)
            step(after, divide)
            assert regs()[:2] == [abs(rate), 100]
            quotient = abs(rate) // 100
            u.reg_write(UC_ARM_REG_R0, quotient)
            step(divide + 4, limit)
            u.reg_write(UC_ARM_REG_R0, threshold)
            if threshold == 0xffffffff:
                step(limit + 4, log)
                assert regs()[out] == 0
            else:
                step(limit + 4, scale)
                assert regs()[:2] == [210, max(1, quotient)]
                u.reg_write(UC_ARM_REG_R0, 21)
                step(compare, log)
                assert regs()[out] == int(21 >= threshold)
            cases += 1
print(cases, "speed and seamless comparison cases passed")
```

# E2300023 - Trace thumbnail arguments at recording start, auto-divide and relay

2026-12-15. ILCE-6400 2.00 updater libmpr.so, M9R.

Recording start, mux auto-divide and relay pass selectors 0, 1 and 2 to 0x3e4912. At MovieEncoderMgr::Thm (0x3e343c), only recording start places 255 in both stack words +0 and +20. Auto-divide and relay repeat the lookup result at +16 and +20.

Let A and B denote incoming r1 and r2. At Thm, r0 is the pointer at +0x80, r1 the word at +4, r2 the proxy argument, and r3 is B at start or A on the other paths. Stack words +0/+4/+8 are (255, A, caller flag) at start, (A, B, 1) at divide and (result of 0x3d7c38, B, 1) at relay. Words +12/+16/+24/+28 come from 0x3e48e8, 0x3d79c8, 0x3e4912 and virtual slot +0x48 respectively. Auto-divide probes indices 0 through 3 via 0x3d7068 on the +0x28 receiver and calls 0x3e307c with the +0x80 receiver and 1 on the first hit. The replay covers each hit and all misses. Helper return words are distinct fixture markers.

| ELF export | Virtual address | Bytes |
| --- | --- | ---: |
| `_ZN14MRecFltMgr_bni21SetThmParamByRecStartEhmN3MPR12ProxyRecTypeEP18RecLib_RecLineInfob` | 0x003e4b08 | 164 |
| `_ZN14MRecFltMgr_bni29SetThmParamByEvtMuxAutoDivideEmmN3MPR12ProxyRecTypeEP18RecLib_RecLineInfo` | 0x003e4984 | 200 |
| `_ZN14MRecFltMgr_bni18SetThmParamByRelayEmmN3MPR12ProxyRecTypeEP18RecLib_RecLineInfo` | 0x003e4a4c | 188 |

## Reproduction

Run `python -m tools.research.knowledge_map query <address>` for each address above. From the repository root, save the reader below to `artifacts/analysis/shard_read.py` and run `python artifacts/analysis/shard_read.py 3e4b08 3e4984 3e4a4c`. It verifies the image digest, looks up export bounds in the local SQLite index, and disassembles the corresponding ELF bytes in Thumb mode. Embedded literal pools may appear as instructions in linear output. The findings follow reachable instructions only.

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

The 28 replay cases use synthetic helper results and stop at Thm entry. These are thumbnail arguments. The video dimensions, emitted MP4 boxes and full-sensor readout remain open.

## Original-code replay

Save the script below as `artifacts/analysis/e2300023.py` and run `python artifacts/analysis/e2300023.py`. Two runs gave the same outputs, using Unicorn 2.1.4 and pyelftools 0.33.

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


put(obj, slot)
put(slot + 0x48, 0x1235)
put(obj + 4, 0x2001)
put(obj + 0x28, 0x2002)
put(obj + 0x80, 0x2003)

def result(value):
    u.reg_write(UC_ARM_REG_R0, value)

cases = 0
for entry, lookup, common, mode_call, final_log, virtual, mode in [
    (0x3e4b08, 0x3e4b3c, 0x3e4b48, 0x3e4b56, 0x3e4b60, 0x3e4b72, 0),
    (0x3e4984, 0x3e49b4, 0x3e49c0, 0x3e49d2, 0x3e49fe, 0x3e4a10, 1),
    (0x3e4a4c, 0x3e4a7c, 0x3e4aa2, 0x3e4ab0, 0x3e4aba, 0x3e4acc, 2),
]:
    for first, second, proxy in [(3, 0x12345678, 0), (17, 0xabcdef01, 2)]:
        for flag in (0, 1):
            for hit in (range(5) if mode == 1 else [4]):
                start(first, second, proxy)
                put(stack, chapter)
                put(stack + 4, flag)
                step(entry, 0x7cb218)
                first_log = 0x3e4b24 if mode == 0 else entry + 24
                step(first_log + 4, 0x3e4810)
                assert regs()[1:3] == [0x2001, proxy]
                step(lookup - 8, 0x3d79c8)
                assert regs()[0] == chapter and regs()[2] == (second if mode else first)
                result(0x31)
                if mode == 2:
                    step(lookup + 4, 0x3e4810)
                    step(0x3e4a8e, 0x3d7c38)
                    assert regs()[0] == chapter and regs()[2] == first
                    result(0x32)
                    step(0x3e4a9a, 0x3e48e8)
                else:
                    step(lookup + 4, 0x3e48e8)
                assert regs()[:3] == [obj, chapter, 0x31]
                result(0x33)
                step(common + 4, 0x3e4912)
                assert regs() == [obj, chapter, 0x31, mode]
                result(0x34)
                resume = mode_call + 4
                if mode == 1:
                    for index in range(min(hit + 1, 4)):
                        step(resume, 0x3d7068)
                        assert regs()[:2] == [0x2002, index]
                        result(int(index == hit))
                        resume = 0x3e49e2
                    if hit < 4:
                        step(resume, 0x3e307c)
                        assert regs()[:2] == [0x2003, 1]
                        resume = 0x3e49ee
                step(resume, final_log)
                step(final_log + 4, virtual)
                assert regs()[2] == 0x1235
                result(0x35)
                step(virtual + 2, 0x3e343c)
                assert regs() == [0x2003, 0x2001, proxy, first if mode else second]
                words = unpack("<8I", u.mem_read(u.reg_read(UC_ARM_REG_SP), 32))
                prefix = [(255, first, flag), (first, second, 1), (0x32, second, 1)][mode]
                assert words == prefix + (0x33, 0x31, 0x31 if mode else 255, 0x34, 0x35)
                cases += 1
print(cases, "thumbnail dispatch cases passed")
```

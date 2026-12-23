# E2300032 - Verify MP4 numbering and MXF property initialization

2026-12-15. ILCE-6400 2.00 updater libmpr.so, M2E.

MMgrMp4IfoAcsr::GetInhInfo clears 60 output bytes, then passes a Boolean numbering value and a cleared 76-byte record to 0x8499fc. With a zero backend result and empty record, it sets bit 2 of the first output word for the pairs (0, 1) and (1, 0) from 0x2715ec and virtual slot +0x144.

The MP4 path checks virtual slot +0x180 before the query, using the backend at +0x48. The original 0x2715ec reads a word at offset +0x28 from the base referenced by 0x2715f8. Input numbering values 1, 2, 0x80000000 and 0xffffffff all reach the query as 1. Mode values 2 and 0xffffffff bypass the second virtual call. The observation ends at 0x7bbd94 before later property conversions.

Both MMgrMxfIfoAcsr::GetContentProperty overloads clear 728 output bytes before testing the +0x48 receiver and virtual slot +0x198. The output pointer arrives at entry SP +8 in the EntryId overload and +12 in the ContentCondition overload. At 0x7b7c36, a null output supplies 0x31000001 with tag 0x1dc. A missing receiver or zero capability supplies 0x31000006. The output guards survive.

| ELF export | Virtual address | Bytes |
| --- | --- | ---: |
| `_ZN14MMgrMp4IfoAcsr10GetInhInfoEN3MPR9NumberingEPNS_10Mp4InhInfoE` | 0x007bbcd8 | 488 |
| `_ZN14MMgrMxfIfoAcsr18GetContentPropertyEPN11pub_EntryId7EntryIdEN3MPR20ContentExtentGetTypeEmmP6dcf_IfPNS3_15ContentPropertyE` | 0x007bebc0 | 1680 |
| `_ZN14MMgrMxfIfoAcsr18GetContentPropertyEPN11pub_EntryId16ContentConditionEPNS0_7EntryIdEN3MPR20ContentExtentGetTypeEmmP6dcf_IfPNS5_15ContentPropertyE` | 0x007bf250 | 1952 |

## Reproduction

Run `python -m tools.research.knowledge_map query <address>` for each address above. From the repository root, save the reader below to `artifacts/analysis/shard_read.py` and run `python artifacts/analysis/shard_read.py 7bbcd8 7bebc0 7bf250`. It verifies the image digest, looks up export bounds in the local SQLite index, and disassembles the corresponding ELF bytes in Thumb mode. Embedded literal pools may appear as instructions in linear output. The findings follow reachable instructions only.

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

The 84 cases use original updater libc for the clears, synthetic global state, supplied capability values and an empty MP4 backend result. The fixture checks entry conditions and intermediate fields. The meaning of bit 2, later property conversion, file output and 3:2 geometry remain open.

## Original-code replay

Save the script below as `artifacts/analysis/e2300032.py` and run `python artifacts/analysis/e2300032.py`. Two runs gave the same outputs, using Unicorn 2.1.4 and pyelftools 0.33.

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


image("nflasha7_unpacked/lib/libc-2.11.2.so", "bceb5cfb7769b54bf9c9d178b8a5f4579531c0f60e673cbcae872a8c7a3508fb", 0x2000000)
put(0xc08de8, 0x205fa10)
put(obj + 12, slot)
put(slot, chapter)
put(chapter + 0x198, 0x1111)
put(chapter + 0x180, 0x2223)
put(chapter + 0x144, 0x3333)
output = base + 0x3000
cases = 0
for entry, arg, gate, accept in [(0x7bebc0, 8, 0x7bec18, 0x7bec32),
                                 (0x7bf250, 12, 0x7bf2b2, 0x7bf2cc)]:
    for present in (0, output):
        for backend in (0, 0x1234):
            for capability in (0, 1, 2):
                start(0, 0, 0)
                put(stack + arg, present)
                put(obj + 0x48, backend)
                u.mem_write(output - 1, b"X" * 730)
                if not present or not backend:
                    step(entry, 0x7b7c36)
                else:
                    step(entry, gate)
                    assert regs()[3] == 0x1111
                    u.reg_write(UC_ARM_REG_R0, capability)
                    step(gate + 2, accept if capability else 0x7b7c36)
                if not present or not backend or not capability:
                    assert regs()[:3] == [obj, 0x1dc, 0x31000006 if present else 0x31000001], regs()
                body = bytes(728) if present else b"X" * 728
                assert u.mem_read(output - 1, 730) == b"X" + body + b"X"
                cases += 1
put(obj + 0x48, 0x5678)
for numbering in (0, 1, 2, 0x80000000, 0xffffffff):
    for mode in (0, 1, 2, 0xffffffff):
        for flag in (0, 1, 2):
            start(numbering, output, 0)
            u.mem_write(output - 1, b"Y" * 62)
            put(word(0x2715f8) + 0x28, mode)
            step(0x7bbcd8, 0x7bbd0c)
            assert regs()[3] == 0x2223
            assert u.mem_read(output - 1, 62) == b"Y" + bytes(60) + b"Y"
            u.reg_write(UC_ARM_REG_R0, 1)
            step(0x7bbd0e, 0x8499fc)
            assert regs()[:2] == [0x5678, int(numbering != 0)]
            assert u.mem_read(regs()[2], 76) == bytes(76)
            u.reg_write(UC_ARM_REG_R0, 0)
            if mode in (0, 1):
                call = 0x7bbd74 if mode == 0 else 0x7bbd84
                step(0x7bbd4c, call)
                assert regs()[3] == 0x3333
                u.reg_write(UC_ARM_REG_R0, flag)
                step(call + 2, 0x7bbd94)
            else:
                step(0x7bbd4c, 0x7bbd94)
            expected = 4 if (mode, flag) in ((0, 1), (1, 0)) else 0
            assert word(output) == expected
            assert u.mem_read(output + 4, 57) == bytes(56) + b"Y"
            cases += 1
print(cases, "IFO property and numbering cases passed")
```

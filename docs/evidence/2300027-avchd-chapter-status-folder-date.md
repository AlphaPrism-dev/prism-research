# E2300027 - Trace AVCHD chapter status and folder date handling

2026-12-15. ILCE-6400 2.00 updater libmpr.so, M2C.

AVCHD DubbingPostProcess tests the word at +0xdc. Zero skips the chapter call. After a synthetic zero converted result, mode 1 sets the working status to 11, mode 3 sets it to 26 and modes 2 and 4 preserve the input. Each nonzero path clears +0xdc before 0x4c8306.

AVCHD and M2PS use the chapter pointer from the slot at +0xcc. Calls to 0x6854c8 and 0x6ec668 respectively receive that pointer, status == 0, status == 11 and the complete 32-bit position. The AVCHD selector-4 diagnostic receives only the low 16 bits of status and position.

GetFolderCreateDate clears ten bytes before virtual slot +0x170. On a positive capability result, 0x682108 gets the +0x3c receiver and ID words +4 and +16. Zero backend status with a nonzero result flag copies bytes +2 through +10 to output +0 through +8. The last output byte stays zero. Status reaches 0x7b7c36 with tag 0x1a7.

| ELF export | Virtual address | Bytes |
| --- | --- | ---: |
| `_ZN12AvchdChpList18DubbingPostProcessEN3MPR5ErrCdEmb` | 0x004c8264 | 384 |
| `_ZN11M2psChpList18DubbingPostProcessEN3MPR5ErrCdEmb` | 0x004d6540 | 276 |
| `_ZN16MMgrAvcHdIfoAcsr19GetFolderCreateDateEPN11pub_EntryId7EntryIdEPN3MPR5T_LTME` | 0x007b001c | 200 |

## Reproduction

Run `python -m tools.research.knowledge_map query <address>` for each address above. From the repository root, save the reader below to `artifacts/analysis/shard_read.py` and run `python artifacts/analysis/shard_read.py 4c8264 4d6540 7b001c`. It verifies the image digest, looks up export bounds in the local SQLite index, and disassembles the corresponding ELF bytes in Thumb mode. Embedded literal pools may appear as instructions in linear output. The findings follow reachable instructions only.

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

The 99 cases use synthetic inputs and updater libc for the date clear. Diagnostics and temporary construction are skipped. The AVCHD replay resumes after status conversion with a supplied zero, and date capability and backend results are supplied. Final chapter persistence, on-media dates and MP4 geometry remain open.

## Original-code replay

Save the script below as `artifacts/analysis/e2300027.py` and run `python artifacts/analysis/e2300027.py`. Two runs gave the same outputs, using Unicorn 2.1.4 and pyelftools 0.33.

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



from unicorn.arm_const import UC_ARM_REG_R5
image("nflasha7_unpacked/lib/libc-2.11.2.so", "bceb5cfb7769b54bf9c9d178b8a5f4579531c0f60e673cbcae872a8c7a3508fb", 0x2000000)
put(0xc08de8, 0x205fa10)
put(obj + 0xcc, slot)
put(slot, chapter)
cases = 0
for status in (0, 1, 11, 0x1000b, 0xffffffff):
    for position in (0, 0x12345678, 0xffffffff):
        expected = [chapter, int(status == 0), int(status == 11), position]
        start(status, position, 1)
        step(0x4d6540, 0x4d6554)
        step(0x4d6558, 0x6ec668)
        assert regs() == expected
        cases += 1
        for mode in (0, 1, 2, 3, 4):
            put(obj + 0xdc, mode)
            start(status, position, 1)
            step(0x4c8264, 0x4c8280)
            step(0x4c8284, 0x4c8288)
            if mode:
                step(0x4c828c, 0x4c82a0)
                assert regs()[2:] == [status & 65535, position & 65535]
                step(0x4c82a4, 0x6854c8)
                assert regs() == expected
                u.reg_write(UC_ARM_REG_R0, 0)
                step(0x4c82da, 0x4c8306)
            else:
                step(0x4c828c, 0x4c8306)
            assert word(obj + 0xdc) == 0
            assert u.reg_read(UC_ARM_REG_R5) == {1: 11, 3: 26}.get(mode, status)
            cases += 1

put(obj + 0x3c, 0x1001)
put(obj + 0xc, slot)
put(slot, chapter)
put(slot + 4, 0x1122)
put(slot + 16, 0x3344)
output = base + 0x3000
for status in (0, 1, 0xffffffff):
    for flag in (0, 1, 255):
        u.mem_write(output - 1, b"X" * 12)
        start(slot, output, 0)
        step(0x7b001c, 0x7b0052)
        assert u.mem_read(output - 1, 12) == b"X" + bytes(10) + b"X"
        u.reg_write(UC_ARM_REG_R0, 1)
        step(0x7b0054, 0x682108)
        assert regs()[:3] == [0x1001, 0x1122, 0x3344]
        payload = bytes(range(1, 10))
        u.mem_write(regs()[3], bytes([flag, 0xfe]) + payload)
        u.reg_write(UC_ARM_REG_R0, status)
        step(0x7b008a, 0x7b7c36)
        assert regs()[:3] == [obj, 0x1a7, status]
        expected = payload + bytes(1) if flag and not status else bytes(10)
        assert u.mem_read(output - 1, 12) == b"X" + expected + b"X"
        cases += 1
print(cases, "chapter and folder date cases passed")
```

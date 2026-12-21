# E2300033 - Verify first-mount result layout and suspend content flags

2026-12-15. ILCE-6400 2.00 updater libmpr.so, M2A.

Both AviMMgr::FirstMountExec overloads initialize eight 12-byte slots starting at FirstMountInfo +8. Within each slot they clear words at +0 and +8 and one byte at +4. The first eight output bytes and three bytes at +5 through +7 of each slot retain their original values at the tested boundary.

The path overload receives FirstMountInfo at entry SP, the other in r3. Both pass manager +0xdbc to 0x7c9de6. After initialization, manager byte +0xdba selects the next branch. Zero reaches 0x7347a0 with the original path or 0x7345d8 without it. Nonzero values reach 0x73ad90 or 0x73be6c respectively. The footprint is the same at counts 0, 1, 4 and 8.

At 0x73dd2c, SuspendExec has six word flags at r7 +8 through +28 for content values 1, 512, 0x200000, 256, 6 and 16 in order. Register r9 tracks value 8. Both tested orders and repeated 8 produce presence flags. Inputs 0, 32 and 0xffffffff alone leave all seven flags clear.

| ELF export | Virtual address | Bytes |
| --- | --- | ---: |
| `_ZN7AviMMgr14FirstMountExecEPKcPN3MPR11ContentTypeEmPNS2_14FirstMountInfoE` | 0x0073ac10 | 3532 |
| `_ZN7AviMMgr14FirstMountExecEPN3MPR11ContentTypeEmPNS0_14FirstMountInfoE` | 0x0073bd28 | 2336 |
| `_ZN7AviMMgr11SuspendExecEPN3MPR11ContentTypeEmb` | 0x0073dc34 | 1374 |

## Reproduction

Run `python -m tools.research.knowledge_map query <address>` for each address above. From the repository root, save the reader below to `artifacts/analysis/shard_read.py` and run `python artifacts/analysis/shard_read.py 73ac10 73bd28 73dc34`. It verifies the image digest, looks up export bounds in the local SQLite index, and disassembles the corresponding ELF bytes in Thumb mode. Embedded literal pools may appear as instructions in linear output. The findings follow reachable instructions only.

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

The 63 synthetic cases skip diagnostics and the mount helper at 0x7c9de6. The first-mount fixtures clear global bytes 0xc2b9f7 and 0xc2b9fa. The checks stop before media operations. File persistence, recording readiness and MP4 dimensions remain open.

## Original-code replay

Save the script below as `artifacts/analysis/e2300033.py` and run `python artifacts/analysis/e2300033.py`. Two runs gave the same outputs, using Unicorn 2.1.4 and pyelftools 0.33.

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


from unicorn.arm_const import UC_ARM_REG_R7, UC_ARM_REG_R9
u.mem_write(0xc2b9f7, bytes(1))
u.mem_write(0xc2b9fa, bytes(1))
cases = 0
for path in (False, True):
    for count in (0, 1, 4, 8):
        for gate in (0, 1, 255):
            for fill in (0x55, 0xaa):
                u.mem_write(obj + 0xdba, bytes([gate]))
                u.mem_write(chapter - 1, bytes([fill]) * 106)
                if path:
                    start(slot + 64, slot, count)
                    put(stack, chapter)
                    step(0x73ac10, 0x73acd2)
                    assert regs()[0] == obj + 0xdbc
                    step(0x73acd6, 0x73acde)
                    step(0x73ace2, 0x73ad90 if gate else 0x7347a0)
                    if not gate:
                        assert regs()[:2] == [obj, slot + 64]
                else:
                    start(slot, count, chapter)
                    step(0x73bd28, 0x73bdc4)
                    assert regs()[0] == obj + 0xdbc
                    step(0x73bdc8, 0x73bdd0)
                    step(0x73bdd4, 0x73be6c if gate else 0x7345d8)
                    if not gate:
                        assert regs()[0] == obj
                expected = bytes([fill]) * 9 + (bytes(5) + bytes([fill]) * 3 + bytes(4)) * 8
                assert u.mem_read(chapter - 1, 106) == expected + bytes([fill])
                cases += 1

calls = {8: 0x73dcb6, 16: 0x73dcc2, 6: 0x73dcd2, 1: 0x73dce2,
         256: 0x73dcf0, 0x200000: 0x73dd00, 512: 0x73dd10}
kinds = [1, 512, 0x200000, 256, 6, 16, 8]
for values in [[], kinds, kinds[::-1], [8, 8, 16], [1, 6, 8, 0x200000],
               *[[v] for v in [0, 1, 6, 8, 16, 32, 256, 512, 0x200000, 0xffffffff]]]:
    u.mem_write(slot, pack(f"<{len(values)}I", *values))
    start(slot, len(values), 0)
    step(0x73dc34, 0x73dc56)
    step(0x73dc5a, 0x73dc62)
    resume = 0x73dc66
    for value in values:
        call = calls.get(value, 0x73dd20)
        step(resume, call)
        resume = call + 4
    step(resume, 0x73dd2c)
    frame = u.reg_read(UC_ARM_REG_R7)
    assert unpack("<6I", u.mem_read(frame + 8, 24)) == tuple(int(k in values) for k in kinds[:6])
    assert u.reg_read(UC_ARM_REG_R9) == int(8 in values)
    cases += 1
print(cases, "mount and suspend cases passed")
```

# E2300019 - Verify movie capacity overload codec defaults and picture-size forwarding

2026-12-12. ILCE-6400 2.00 updater libmpr.so, M1B.

The two-content GetMovieRemain overload resolves each content type independently through 0x89d49c. The common call at 0x8a3ac4 receives the first picture-size selector in r3 and five stack words: first codec, second content type, second picture size, quality and second codec. The replay checks asymmetric content types so swapping their codecs is observable.

The single-content overload resolves the codec and tail-calls the explicit-codec overload. The latter passes zero for the first picture size and sends five stack words to 0x543748: chosen codec, zero, zero, 255, 255. The downstream call receives the full 32-bit content and codec values even though the preliminary calls use their low 16 bits.

| ELF export | Virtual address | Bytes |
| --- | --- | ---: |
| `_ZN5MprIf14GetMovieRemainEmN3MPR11ContentTypeENS0_9VPictSizeES1_S2_NS0_8VQualityE` | 0x008a3b44 | 72 |
| `_ZN5MprIf14GetMovieRemainEmN3MPR11ContentTypeENS0_6VCodecE` | 0x008a3b8c | 80 |
| `_ZN5MprIf14GetMovieRemainEmN3MPR11ContentTypeE` | 0x008a3bdc | 36 |

## Reproduction

Run `python -m tools.research.knowledge_map query <address>` for each address above. From the repository root, save the reader below to `artifacts/analysis/shard_read.py` and run `python artifacts/analysis/shard_read.py 8a3b44 8a3b8c 8a3bdc`. It verifies the image digest, looks up export bounds in the local SQLite index, and disassembles the corresponding ELF bytes in Thumb mode. Embedded literal pools may appear as instructions in linear output. The findings follow reachable instructions only.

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

Each pass tests 60 combinations of three overloads, five content patterns and four supplied mode bytes. The codec selector runs as original code after mode lookup. The fixture skips preliminary callbacks and supplies the downstream result. The firmware restores the stack and returns that result unchanged. Physical recording and supported 3:2 modes remain open.

## Original-code replay

Save the script below as `artifacts/analysis/e2963.py` and run `python artifacts/analysis/e2963.py`. Two runs gave the same outputs, using Unicorn 2.1.4 and pyelftools 0.33.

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
from unicorn.arm_const import UC_ARM_REG_R2

base = 0x3000000
u.mem_map(base,0x8000)
logger, output, stack, done = [base+i for i in (0,0x400,0x6000,0x7000)]
def word(address):
    return unpack("<I",u.mem_read(address,4))[0]

from unicorn.arm_const import UC_ARM_REG_R3, UC_ARM_REG_R4, UC_ARM_REG_R5



from unicorn import UC_HOOK_CODE
def step(a,b):
    hook=u.hook_add(UC_HOOK_CODE,lambda engine,*args:engine.emu_stop(),begin=b,end=b)
    u.emu_start(a|1,b,count=4000)
    u.hook_del(hook)
    assert u.reg_read(UC_ARM_REG_PC)==b
def regs():
    return [u.reg_read(r) for r in (UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3)]
def resolve(start,stop,mode):
    step(start,0x34e5a0)
    u.mem_write(regs()[2],bytes([mode]))
    step(0x89d4b8,stop)
def codec(content,mode):
    return (2,9)[mode] if mode<2 and content&0x200100 else 255
obj,handle=base,base+0x400
u.mem_write(obj,pack("<I",base+0x800))
for first in (0,0x100,0x200000,0x200100,0x80000000):
    for mode in (0,1,2,255):
        for entry in (0x8a3b44,0x8a3b8c,0x8a3bdc):
            second=first^0x200100
            u.mem_write(stack,pack("<III",second,0x11223344,0x11223355))
            for reg,value in zip((UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3,UC_ARM_REG_SP,UC_ARM_REG_LR),
                                 (obj,handle,first,0x12345678,stack,done|1)):
                u.reg_write(reg,value)
            if entry==0x8a3b44:
                resolve(entry,0x8a3b66,mode)
                resolve(0x8a3b66,0x8a3ac4,mode)
                assert regs()==[obj,handle,first,0x12345678]
                assert u.mem_read(u.reg_read(UC_ARM_REG_SP),20)==pack("<5I",codec(first,mode),second,0x11223344,0x11223355,codec(second,mode))
                resume=0x8a3b86
            else:
                if entry==0x8a3bdc:
                    resolve(entry,0x8a3b8c,mode)
                    chosen=codec(first,mode)
                else:
                    chosen=0x12345678
                step(0x8a3b8c,0x88281a)
                step(0x8a3ba2,0x882b2a)
                assert regs()[3]==(first&0xffff)
                step(0x8a3bae,0x882a48)
                assert regs()[2]==(chosen&0xffff)
                step(0x8a3bb8,0x543748)
                assert regs()==[base+0x800,handle,first,0]
                assert u.mem_read(u.reg_read(UC_ARM_REG_SP),20)==pack("<5I",chosen,0,0,255,255)
                resume=0x8a3bd2
            u.reg_write(UC_ARM_REG_R0,0xf000+mode)
            step(resume,done)
            assert regs()[0]==0xf000+mode and u.reg_read(UC_ARM_REG_SP)==stack
print("60 movie capacity overload cases passed")
```

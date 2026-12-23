# E2300040 - Cross-check playback dimensions and inclusive range arithmetic

2026-12-16. ILCE-6400 2.00 updater libmpr.so, M2E.

Two playback blocks read the same 32-bit selector at R5+0x5fe88. All 16 recognized codes produce matching dimensions. updateBasicVpiSyncInfo stores two halfwords at R4+0x10 and +0x12. updateBasicVideoPI stores two words at R4+0x0c and +0x10.

The table in the replay uses keys shifted left 20 bits. Three codes yield 1920 by 1080. Only 0x01200000 yields a 3:2 sample grid (720 by 480). The two 2160-line pairs are 3840 and 4096 pixels wide. Setting bit zero on a recognized code leaves both destinations unchanged in these blocks. No high-resolution 3:2 pair occurs here.

At 0x5bec32 updateMetaInfo writes 20 times the difference of words +0x5fea4 and +0x5fe9c to +0x5feac. It writes the inclusive span (+0x5fe98 plus one minus +0x5fe94) to +0x5feb0. The sync path at 0x5c086c independently computes that span for output +4. Arithmetic wraps at 32 bits.

| ELF export | Virtual address | Bytes |
| --- | --- | ---: |
| `_ZN15PlaybackManager14updateMetaInfoEN11pub_EntryId16ContentConditionEPNS_8ClipInfoEN3MPR9PlaySpeedEbRKN7pub_Ifo7PBRangeEPP9mxfIfo_Ifb` | 0x005bea88 | 1604 |
| `_ZN15PlaybackManager22updateBasicVpiSyncInfoEPN20MoviePlayEtcFilterIf11VpiSyncInfoEPN9PubResume10ResumeInfoERKNS_8ClipInfoEN3MPR9PlaySpeedEbRKN7pub_Ifo7PBRangeEmPP9mxfIfo_If` | 0x005c0838 | 2444 |
| `_ZN15PlaybackManager18updateBasicVideoPIEPN10MindBridge23PresentationInformation25PresentationInformation_tERKNS_8ClipInfoEN3MPR9PlaySpeedEbRKN7pub_Ifo7PBRangeEPP9mxfIfo_Ifb` | 0x005c12b4 | 2068 |

## Reproduction

Run `python -m tools.research.knowledge_map query <address>` for each address above. From the repository root, save the reader below to `artifacts/analysis/shard_read.py` and run `python artifacts/analysis/shard_read.py 5bea88 5c0838 5c12b4`. It verifies the image digest, looks up export bounds in the local SQLite index, and disassembles the corresponding ELF bytes in Thumb mode. Embedded literal pools may appear as instructions in linear output. The findings follow reachable instructions only.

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

The 288 cases cover 256 shifted values, 16 low-bit variants and 16 range pairs, each checked in two original instruction blocks. They start with synthetic register state after the prologues. The tests do not cover whole exports. Playback dimensions alone establish neither pixel aspect ratio nor sensor readout, encoder acceptance or MP4 box serialization. The next recording-side question is where the selector originates.

## Original-code replay

Save the script below as `artifacts/analysis/e2300040.py` and run `python artifacts/analysis/e2300040.py`. Two runs gave the same outputs, using Unicorn 2.1.4 and pyelftools 0.33.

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


from unicorn.arm_const import UC_ARM_REG_R4, UC_ARM_REG_R5
u.mem_map(base + 0x8000, 0x70000)
sizes = {
    0: (1920,1080), 0x11: (640,480), 0x12: (720,480), 0x22: (720,512),
    0x32: (720,576), 0x42: (720,608), 0x54: (1280,720), 0x63: (1920,1080),
    0x64: (1280,768), 0x74: (1280,1024), 0x85: (1440,1080), 0x87: (1920,1080),
    0x88: (2048,1080), 0x96: (1600,1200), 0xa9: (3840,2160), 0xaa: (4096,2160)
}
cases = 0
def prepare(dst):
    u.reg_write(UC_ARM_REG_R4, dst)
    u.reg_write(UC_ARM_REG_R5, obj)

for key, low in [(k, 0) for k in range(256)] + [(k, 1) for k in sizes]:
    put(obj + 0x5fe88, (key << 20) | low)
    for begin, end, off, fmt in [(0x5c0942,0x5c0a5c,16,"<HH"), (0x5c1394,0x5c1492,12,"<II")]:
        prepare(slot)
        expected = bytearray([0xa5] * 32)
        u.mem_write(slot, bytes(expected))
        step(begin, end)
        if key in sizes and not low:
            data = pack(fmt, *sizes[key])
            expected[off:off+len(data)] = data
        assert u.mem_read(slot, 32) == expected
    cases += 1
for a in (0, 1, 200, 0xffffffff):
    for b in (0, 1, 201, 0xffffffff):
        for off, val in [(0x94,a),(0x98,b),(0x9c,b),(0xa4,a)]:
            put(obj + 0x5fe00 + off, val)
        prepare(obj)
        step(0x5bec32, 0x5bec5e)
        span = (b + 1 - a) & 0xffffffff
        assert word(obj + 0x5feac) == (20 * (a - b)) & 0xffffffff
        assert word(obj + 0x5feb0) == span
        prepare(slot)
        step(0x5c086c, 0x5c087e)
        assert word(slot) == 1 and word(slot + 4) == span
        cases += 1
assert cases == 288
print(cases)
```

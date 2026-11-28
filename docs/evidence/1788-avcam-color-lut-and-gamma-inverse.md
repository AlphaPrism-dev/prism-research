# E1788 — Color LUT node packing and gamma interpolation

The color-control lookup and gamma pipeline described in [E0505](0505-av-cam-cc-3dlut-and-ec-gamma-pipeline.md) provided the leads for these two functions. The input is the ILCE-6400 v2.00 packaged ORIL `av-cam.bin` at base `0x635c6000`, length 16,674,456 bytes and SHA-256 `90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e`.

| Thumb entry | SQLite denominator row | State and scope |
| --- | --- | --- |
| `0x63ad04dc` | 68 bytes, code, prologue, shard 9R | SPEC_READY for valid-grid CC LUT node packing |
| `0x63ba8d24` | 356 bytes, code, prologue, shard 9R | DECOMPILED for EC gamma inverse and local report writes |

The original Thumb BL calls to the packer are at `0x63ad0d8e`, `0x63ad0e8e` and `0x63ad0f58`. The gamma helper is called at `0x63ba9542`, `0x63ba9a60` and `0x63ba9af6`. The latter pass a pointer to the knot array, a pointer to nine exponent bytes at offset `0x1a4` from that array and a halfword query read at offset `0x6c6`. Each stores the result at offset `0x6c8`. The original LUT builder enters at `0x63ad0930` and the original interpolation helper enters at `0x63db833e`. Both exact entries are absent from the denominator. The adjacent indexed push instructions at `0x63ad0932` and `0x63db8340` carry no credit from this probe.

## CC LUT node packing

Register arguments `r0`, `r1`, `r2` take Y, Cb and Cr grid indices on the 5 by 9 by 9 grid. Register `r3` addresses three consecutive component bytes in that order. The fifth argument at entry SP addresses a four-byte-aligned 1,620-byte destination. The read-only u16 permutation at `0x63e69238` maps `81*Y + 9*Cb + Cr` to the destination word index. Each byte contributes its low seven bits. The routine writes the Cr field, then the Cb and Cr fields, then all fields in the same word, at bit shifts 16, 8 and 0 for Y, Cb and Cr respectively. Each store is 32 bits. The routine returns through LR with the destination word as its observable output.

The replay checks all 405 indices with three byte vectors each, including values above and below the signed seven-bit range. It checks the full sequence of writes, the exact little-endian word and all untouched words. This leaf implements modulo-field packing. Clipping or converting component values belongs to the calling route.

The original unscaled copy loops begin at `0x63ad0eb4` (three planar arrays of 405 bytes) and `0x63ad0f74` (two planar chroma arrays of 81 bytes, with the incoming local Y byte fixed to zero). They stop at `0x63ad0f8a` before the shared builder unwind. Each visits all 405 grid nodes, calls the original packer once per node, and commits 1,215 stores. Four entire-grid fixtures with Y zero and identical chroma slices agree byte-for-byte between routes and with the scalar packing model. A control with nonzero Y at some nodes differs exactly in the Y field, as the model predicts. The equivalence scope requires every packed Y field to be zero and each pair of packed chroma slices to match the supplied 2D planes after reduction modulo 128. Mode dispatch, scaling, color conversion, MMIO and physical output are outside the replay.

## EC gamma inverse

The replay supplies 96 nondecreasing u32 knots whose values fit u16, nine exponent bytes whose dyadic lengths total 96, and a u16 input. Within the tested scope the original code clamps to the open knot range and picks the rightmost knot at or below the query. If the endpoint span is at most one, it returns the input with no report stores. The scalar model partitions the output into bands starting at `0, 8, 16, 32, 64, 128, 256, 512, 1024` and widths `8, 8, 16, 32, 64, 128, 256, 512, 1024`. Within a band with exponent `e`, its interpolation anchor is four times the start plus the in-band ordinal times the integer step. The first band uses one-based ordinals and step `floor(4*width/(2**e+1))`. The others use zero-based ordinals and step `floor(4*width/2**e)`. For a knot interval `[x0,x1]` and consecutive ordinate values `[y0,y1]`, the return is `floor((y0 + floor(((q-x0)*(y1-y0)+floor((x1-x0)/2))/(x1-x0)))/4)`.

The original calls `0x63db833e` at `0x63ba8e34`, executes native software division, then stores six consecutive u16 fields `(q,x0,x1,y0,y1,result)` at `0x64171106`. The probe maps the original GOT reference at `0x645ac434` and supplies writable memory only for that report, stack and explicitly staged data. At 2,154 inputs spanning three dyadic schedules, the scalar oracle matches the return, interpolator call count and exact report stores. Linear, nonlinear, repeated and constant knot arrays are exercised. The inputs include endpoints, adjacent positions, interior midpoints and `0xffff`. The result is scoped to the local helper. The source of calibration knots, the native schedule domain, unsupplied calling state and physical image response remain open.

## Replay

Use Python with Unicorn 2.1.4 and Capstone 5.0.7 from the repository root. Save the first Python block below as `replay.py` and the second as `membership.py`. The behavior replay needs only the supplied firmware image and Unicorn. The second script repeats the direct call decoding and shard attribution against a fresh repository index. Optional trailing arguments to the membership script are function ledgers to check for address overlap.

```sh
image=firmware/extracted_ILCE6400V200/firmware.tar_unpacked/0700_part_image/dev/nflasha3_unpacked/av-cam.bin
python replay.py "$image" > receipt.json
python -m tools.research.avcam_indexer build "$image" --out artifacts/analysis/color-math-index
PYTHONPATH=. python membership.py "$image" artifacts/analysis/color-math-index/avcam_map.sqlite docs/avcam-map/setting-functions.jsonl
```

The replay starts in Thumb state. The leaf and gamma helper end at a dedicated LR sentinel with limits of 128 and 2,200 instructions per invocation. Each interior route stops at `0x63ad0f8a` within 25,000 instructions. Execution, reads and non-stack writes must stay within explicit ranges. No external calls are stubbed. The missing stop or an unexpected fault fails the run. Two runs produced the same JSON receipt SHA-256 `1a49128bfb90da147afd57ac5a90b5357dca7b14bd7f9e7e1eee3dd096dadcdc`. A preliminary attempt stopped on a fixture whose exponent counts totaled 104. The replay now asserts the corrected 96-point schedule before executing it.


### replay.py

```python
"""Bounded original color-math replay against independently evaluated scalar formulas."""
from bisect import bisect_right
from hashlib import sha256
import json
from pathlib import Path
from random import Random
from struct import pack, unpack_from
import sys

import unicorn as u
from unicorn import arm_const as arm

BASE=0x635c6000
SHA="90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e"
DATA=Path(sys.argv[1]).read_bytes()
assert len(DATA)==16_674_456 and sha256(DATA).hexdigest()==SHA
RET,STACK,A,B,DEST=(0x10000000+i*4096 for i in range(5))
SP=STACK+0x800
PACK=0x63ad04dc
PERM=0x63e69238
PACK_CODE=(PACK,0x63ad0520)
GAMMA=0x63ba8d24
CONST=0x63e3c990
GOT=0x645ac434
GSTATE=0x6416e348
REPORT=GSTATE+0x2dbe
CODE_G=((GAMMA,0x63ba8e88),(0x63db833e,0x63db8372),(0x635d9b28,0x635da034))
REGS=[getattr(arm,f"UC_ARM_REG_R{i}") for i in range(13)]
RAND=Random(0xc0d045)


def orig(address,size):
    return DATA[address-BASE:address-BASE+size]


def replay(entry,regs,code,readonly=(),scratch=(),original=(),staged=(),limit=128,
           stop=RET,calls=()):
    vm=u.Uc(u.UC_ARCH_ARM,u.UC_MODE_THUMB)
    pages={}
    writes=[]
    observed=[]
    pcs=[]
    ended=[]
    faults=[]

    def map_range(lo,hi,perm,native=False):
        for page in range(lo&~4095,(hi+4095)&~4095,4096):
            if page in pages:
                assert pages[page]==perm
                continue
            vm.mem_map(page,4096,perm)
            pages[page]=perm
            if native:
                vm.mem_write(page,orig(page,4096))

    for lo,hi in code:
        map_range(lo,hi,u.UC_PROT_READ|u.UC_PROT_EXEC,True)
    for lo,hi in original:
        map_range(lo,hi,u.UC_PROT_READ,True)
    for lo,hi in readonly:
        map_range(lo,hi,u.UC_PROT_READ)
    for lo,hi in (*scratch,(STACK,STACK+4096)):
        map_range(lo,hi,u.UC_PROT_READ|u.UC_PROT_WRITE)
    for address,data in staged:
        vm.mem_write(address,data)
    for index,value in regs.items():
        vm.reg_write(REGS[index],value&0xffffffff)
    vm.reg_write(arm.UC_ARM_REG_SP,SP)
    vm.reg_write(arm.UC_ARM_REG_LR,RET|1)

    def instruction(machine,pc,n,_):
        if pc==stop:
            ended.append(pc)
            vm.emu_stop()
            return
        assert any(lo<=pc<pc+n<=hi for lo,hi in code),(hex(entry),hex(pc))
        pcs.append(pc)
        if pc in calls:
            observed.append((pc,tuple(vm.reg_read(reg) for reg in REGS[:4])))

    def memory(machine,kind,addr,n,value,_):
        if STACK<=addr<addr+n<=STACK+4096:
            return
        if kind==u.UC_MEM_READ:
            assert any(lo<=addr<addr+n<=hi for lo,hi in (*scratch,*readonly,*original,*code)),(
                hex(entry),hex(addr),n,hex(vm.reg_read(arm.UC_ARM_REG_PC)))
        else:
            assert any(lo<=addr<addr+n<=hi for lo,hi in scratch)
            writes.append((addr,n,value&((1<<(n*8))-1)))

    def invalid(machine,kind,addr,n,value,_):
        if kind==u.UC_MEM_FETCH_UNMAPPED and addr==stop:
            ended.append(addr)
        else:
            faults.append((kind,hex(addr),hex(vm.reg_read(arm.UC_ARM_REG_PC))))
        return False

    vm.hook_add(u.UC_HOOK_CODE,instruction)
    vm.hook_add(u.UC_HOOK_MEM_WRITE|u.UC_HOOK_MEM_READ,memory)
    vm.hook_add(u.UC_HOOK_MEM_INVALID,invalid)
    try:
        vm.emu_start(entry|1,0,count=limit)
    except u.UcError as error:
        assert error.errno==u.UC_ERR_FETCH_UNMAPPED and not faults, (error,faults)
    assert ended==[stop]
    return vm.reg_read(REGS[0]),writes,observed,pcs,[bytes(vm.mem_read(lo,hi-lo)) for lo,hi in scratch]


def pack_formula(y,cb,cr):
    return ((y%128)<<16)|((cb%128)<<8)|(cr%128)


def pack_leaf():
    permutation=unpack_from("<405H",DATA,PERM-BASE)
    assert sorted(permutation)==list(range(405))
    cases=0
    for natural,slot in enumerate(permutation):
        y,n=divmod(natural,81)
        cb,cr=divmod(n,9)
        for vector in ((-64,63,-1),(64,-65,127),tuple(RAND.randrange(-128,128) for _ in range(3))):
            yv,cbv,crv=vector
            goal=pack_formula(*vector)
            _,w,_,_,(data,)=replay(PACK,{0:y,1:cb,2:cr,3:A},(PACK_CODE,),
                readonly=((A,A+3),),scratch=((DEST,DEST+1620),),original=((PERM,PERM+810),),
                staged=((A,bytes(v&255 for v in vector)),(SP,pack("<I",DEST)),(DEST,b"\xcc"*1620)))
            where=DEST+4*slot
            assert w==[(where,4,crv%128),(where,4,((cbv%128)<<8)|(crv%128)),(where,4,goal)]
            assert data==b"\xcc"*(4*slot)+pack("<I",goal)+b"\xcc"*(4*(404-slot))
            cases+=1
    return cases


def copy_routes():
    permutation=unpack_from("<405H",DATA,PERM-BASE)
    results=[]
    for variant in range(5):
        cb=bytes(RAND.randrange(256) for _ in range(81))
        cr=bytes(RAND.randrange(256) for _ in range(81))
        yp=bytes(405) if variant<4 else bytes(i%63 for i in range(405))
        full=yp+cb*5+cr*5
        flat=cb+cr
        expected=[0]*405
        for natural,slot in enumerate(permutation):
            expected[slot]=pack_formula(full[natural],full[405+natural],full[810+natural])
        results_by_route=[]
        for entry,regs,stream,call in ((0x63ad0eb4,{6:DEST,9:A},full,0x63ad0e8e),
                                       (0x63ad0f74,{6:DEST,7:A},flat,0x63ad0f58)):
            _,w,events,pcs,(data,)=replay(entry,regs,(PACK_CODE,(0x63ad0e66,0x63ad0ec0),
                (0x63ad0f34,0x63ad0f8e)),readonly=((A,A+len(stream)),),scratch=((DEST,DEST+1620),),
                original=((PERM,PERM+810),),staged=((A,stream),(SP+0x50,b"\0"),
                    (DEST,b"\xff"*1620)),limit=25000,stop=0x63ad0f8a,calls=(PACK,))
            assert len(events)==405 and pcs.count(call)==405 and len(w)==1215
            assert len({a for a,n,v in w})==405
            assert {81*a+9*b+c for _,(a,b,c,ptr) in events}==set(range(405))
            target=expected if entry==0x63ad0eb4 else [word&0xffff for word in expected]
            expected_writes = []
            for _, (y, cb_index, cr_index, _) in events:
                slot = permutation[81*y+9*cb_index+cr_index]
                address = DEST+4*slot
                word = target[slot]
                expected_writes.extend((address, 4, word&mask) for mask in (0xff,0xffff,0xffffff))
            assert w==expected_writes
            assert data==pack("<405I",*target)
            results_by_route.append(data)
        assert (results_by_route[0]==results_by_route[1])==(variant<4)
        results.append({"case":variant,"equal":variant<4,"nodes":405,"stores_each":1215})
    return results


def ordinate_table(exponents):
    """Build output-axis knots from the format's nine dyadic bands."""
    starts=(0,8,16,32,64,128,256,512,1024)
    spans=(8,8,16,32,64,128,256,512,1024)
    lows,steps=[],[]
    for band,(start,width,exponent) in enumerate(zip(starts,spans,exponents)):
        n=2**exponent
        step=(4*width)//(n+(band==0))
        lows.extend(4*start+i*step for i in range(1 if band==0 else 0,n+(band==0)))
        steps.extend([step]*n)
    assert len(lows)==len(steps)==96
    return lows,steps


def inverse_curve(knots,exponents,query):
    if not (knots[0]<query<knots[-1]):
        if knots[-1]-knots[0]<=1:
            return query,None
        query=min(knots[-1]-1,max(knots[0]+1,query))
    segment=bisect_right(knots,query)-1
    left,right=knots[segment:segment+2]
    lows,steps=ordinate_table(exponents)
    a,b=lows[segment],lows[segment]+steps[segment]
    interp=a+((query-left)*(b-a)+(right-left)//2)//(right-left)
    out=interp//4
    return out,(query,left,right,a,b,out)


def gamma_inverse():
    assert unpack_from("<18I",DATA,CONST-BASE)==(0,8,16,32,64,128,256,512,1024,
                                              8,8,16,32,64,128,256,512,1024)
    assert unpack_from("<I",DATA,GOT-BASE)==(GSTATE,)
    cases=0
    for schedule in ((3,3,3,3,3,3,4,4,4),(4,3,3,3,3,3,3,4,4),(2,2,3,3,3,3,3,4,5)):
        assert sum(2**exponent for exponent in schedule)==96
        for knots in ([20+3*i for i in range(96)],
                      [7+3*i+(i*i)//5 for i in range(96)],[10+i//3 for i in range(96)], [300]*96):
            values={0,1,0xffff}
            values.update(x+j for x in knots for j in (-1,0,1))
            values.update((lo+hi)//2 for lo,hi in zip(knots,knots[1:]))
            for x in sorted(values):
                y,diag=inverse_curve(knots,schedule,x)
                output,w,calls,_,(trace,)=replay(GAMMA,{0:A,1:B,2:x},CODE_G,
                    readonly=((A,A+384),(B,B+9)),scratch=((REPORT,REPORT+12),),
                    original=((CONST,CONST+72),(GOT,GOT+4)),
                    staged=((A,pack("<96I",*knots)),(B,bytes(schedule)),(REPORT,b"\xa5"*12)),
                    limit=2200,calls=(0x63db833e,))
                assert output==y,(schedule,x,y,output,diag,trace.hex())
                if diag:
                    assert trace==pack("<6H",*diag),(diag,trace.hex())
                    assert w==[(REPORT+2*i,2,v) for i,v in enumerate(diag)] and len(calls)==1
                else:
                    assert trace==b"\xa5"*12 and not w and not calls
                cases+=1
    return cases


if __name__=="__main__":
    print(json.dumps({"image_sha256":SHA,"pack_leaf":pack_leaf(),"copy_routes":copy_routes(),
                      "gamma_inverse":gamma_inverse()},indent=2))
```


### membership.py

```python
"""Verify true entries, direct calls, and deterministic function shard."""
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import sys

from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB
from tools.research import avcam_shards

IMAGE_SHA = "90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e"
BASE = 0x635c6000
image = Path(sys.argv[1]).read_bytes()
assert len(image) == 16_674_456 and sha256(image).hexdigest() == IMAGE_SHA
db = sqlite3.connect(Path(sys.argv[2]).resolve().as_uri() + "?mode=ro", uri=True)
data = avcam_shards._signals(db)
assert data["meta"]["image_sha256"] == IMAGE_SHA and len(data["functions"]) == 58_144
owners = avcam_shards._propagate(avcam_shards._own_domains(data), data)

entries = {0x63ad04dc: 68, 0x63ba8d24: 356}
calls = {
    0x63ad0d8e: 0x63ad04dc, 0x63ad0e8e: 0x63ad04dc, 0x63ad0f58: 0x63ad04dc,
    0x63ba9542: 0x63ba8d24, 0x63ba9a60: 0x63ba8d24, 0x63ba9af6: 0x63ba8d24,
    0x63ba8e34: 0x63db833e,
}
disasm = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
for site, target in calls.items():
    (insn,) = disasm.disasm(image[site - BASE:site - BASE + 4], site)
    assert (insn.mnemonic, insn.op_str) == ("bl", f"#{target:#x}")
    assert db.execute("SELECT callee_va, kind FROM call_edge WHERE site_va=?",
                      (site,)).fetchone() == (target, "bl")
for va, size in entries.items():
    assert db.execute("SELECT size,region,origins FROM function WHERE va=?",
                      (va,)).fetchone() == (size, "code", "prologue")
    assert owners.get(va, "9R") == "9R"
assert all(va not in data["functions"] for va in
           (0x63ad0460, 0x63ad049c, 0x63ad0930, 0x63db833e))
assert all(va in data["functions"] for va in (0x63ad0932, 0x63db8340))
for ledger in sys.argv[3:]:
    content = Path(ledger).read_text().lower()
    assert all(f"{va:08x}" not in content and str(va) not in content for va in entries), ledger
print(json.dumps({"denominator": 58_144, "functions": {
    hex(va): {"size": size, "domain": owners.get(va, "9R")} for va, size in entries.items()},
    "verified_direct_calls": {hex(site): hex(target) for site, target in calls.items()},
    "overlap_ledgers_checked": len(sys.argv[3:])}, indent=2))
```

# E2295 — High-resolution exposure ratios and reference-relative codes

Three original numerical callees of `job_SB_HiResMapDvCalc` in `0x63bb94a4` calculate a gain, a unit-interval weight and a bounded reference-relative code. The original `EC_CaptureRaw_DSLRGP.cpp` owner at `0x63b82fac` calls a fourth local routine that applies the code to three halfword fields. The corrected index and original BL instructions bind these operations to the named owners. Replay only executes the local numerical callees and their original math dependencies.

| Exact S9R entry | Indexed bytes | Example original call | Verified result |
| --- | ---: | --- | --- |
| `0x63dbdff4` | 44 | `0x63bba5d4` | For an unsigned halfword numerator n and positive halfword denominator d, compute the low halfword of `floor(256*n/d)`. Values below 264 select zero, 264–512 pass through, and larger values cap at 512. Zero denominator selects 512 without dividing. With unsigned halfword scale s, return the low halfword of `floor(s*gain/256)`. |
| `0x63dbe020` | 30 | `0x63bbafa0` | For unsigned halfword inputs with positive d and n ≤ d, return `floor(255*n/d)`. Zero denominator or n > d returns 255 without dividing. |
| `0x63dbe0ea` | 64 | `0x63bbb1d0` | Read two halfwords at +0x18 and +0x27e. Convert the latter with E1934's `0x63db524a`. Calculate `0x4000 − offset − selection − converted`, interpret its low halfword as signed, and clamp to 512–8192. Selection `0x27e0` returns 512 after running the original conversion. |
| `0x63dbe2d2` | 112 | `0x63b83748` | Apply the same reference-relative code to three selections at +2, +4 and +6. Add the same signed adjustment to each output, clamp independently to 512–8192, and write three halfwords at +8, +0xa and +0xc in that order. The third output remains in r0. |

The original high-resolution caller stores the gain result as a halfword, multiplies the unit-interval weight by an existing byte and shifts the product right by eight, and retains the reference-relative code in r8. Those caller uses are checked statically. The three-field adapter calls the original code operator continuously, reading each selection and writing its corresponding output before the next call. Exact division operands, input reads, writes, return registers and untouched private bytes are checked. The shared E1934 getter reads the low byte of the original word at `0x64563b2c`. The replay varies that byte in a private mapping while preserving nonzero high bytes.

Each original extraction reproduces 1,404 full native returns (470 gain, 94 fraction, 640 code and 200 adapter). Fixtures exercise the gain thresholds at 263/264 and 511/512/513, positive divisors and the original zero-default routes, halfword narrowing before comparing the code, both output clamps, exact sentinel and neighboring selectors, reference byte 255 and independent positive/negative adapter adjustments. The ratio inputs and selections are bounded to unsigned halfwords, and adapter adjustments range from −256 to +256 in separate aligned records. Caller setup, physical exposure units and downstream activity remain outside the proof.

All four exact S9R rows advance from UNMAPPED to SPEC_READY for these local numerical contracts. E1934's previous conversion credit remains unchanged. Membership checks 11 original calls and verifies that the four new starts are absent from the address-bearing evidence and setting/leaf ledgers at `b0716cbf`, `baf529da`, `f378be83` and `a61915c5`.

## Reproduction

Save both Python blocks under `PACKET` and run from the repository root with Python assertions, Unicorn 2.1.4, Capstone 5.0.7 and the corrected 58,144-function SQLite index. Both original ILCE-6400 v2.00 ORIL extractions are 16,674,456 bytes at base `0x635c6000`, SHA-256 `90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e`.

```sh
python -B "$PACKET/verify.py" "$IMAGE_A" > receipt.json
python -B "$PACKET/verify.py" "$IMAGE_B" > receipt-repeat.json
cmp receipt.json receipt-repeat.json
PYTHONPATH=. python -B "$PACKET/membership.py" "$IMAGE_A" "$AVCAM_INDEX" b0716cbf baf529da
PYTHONPATH=. python -B "$PACKET/membership.py" "$IMAGE_B" "$AVCAM_INDEX" b0716cbf baf529da
```

Both identical receipts hash to `9467876ad95300b611377365039b2282285e03314d418df95efdaaee8c3feed4`. Optional trailing revisions select other pre-credit views for membership.

### verify.py

```python
"""Verify original EC scale and reference-relative exposure calculations."""
from hashlib import sha256
from pathlib import Path
from struct import pack,pack_into
import json
import sys

import unicorn as u
from unicorn import arm_const as arm

BASE=0x635c6000
SHA="90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e"
GAIN,FRACTION,CODE,TRIPLE=0x63dbdff4,0x63dbe020,0x63dbe0ea,0x63dbe2d2
REF,GET,CONV=0x64563b2c,0x63b4d2c8,0x63db524a
UDIV,SDIV=0x635d9b28,0x635d9da0
RANGES=((GAIN,FRACTION),(FRACTION,0x63dbe03c),(CODE,0x63dbe12a),(TRIPLE,0x63dbe340),
        (GET,0x63b4d2d2),(0x63db520c,0x63db5234),(CONV,0x63db526c),(UDIV,0x635da022))
DATA,STACK,RET=0x22800000,0x22801000,0x22802000
SP=STACK+0x800
MASK=0xffffffff
R=[getattr(arm,f"UC_ARM_REG_R{i}") for i in range(13)]


def stock(path):
    image=Path(path).read_bytes()
    assert __debug__ and len(image)==16_674_456 and sha256(image).hexdigest()==SHA
    return image


def trunc(n,d):
    return n//d if n>=0 else -((-n)//d)


def signed_half(value):
    return ((value+32768)&65535)-32768


def bound(value):
    return min(0x2000,max(0x200,value))


def converted(value,ref):
    selected=ref if ref==255 else min(50,max(1,ref))
    numerator=256*(59-selected)
    z=(value-4096+trunc(numerator,3))&65535
    return (z+int((z&255)==255))&65535,numerator


def exposure(offset,code,target,ref):
    delta,numerator=converted(code,ref)
    value=0x200 if target==0x27e0 else bound(signed_half(0x4000-offset-target-delta))
    return value,numerator


class Replay:
    def __init__(self,image):
        vm=self.vm=u.Uc(u.UC_ARCH_ARM,u.UC_MODE_THUMB)
        pages={p for lo,hi in RANGES for p in range(lo&~4095,(hi+4095)&~4095,4096)}
        for page in pages|{REF&~4095}:
            vm.mem_map(page,4096,u.UC_PROT_READ|(u.UC_PROT_EXEC if page in pages else 0))
            vm.mem_write(page,image[page-BASE:page-BASE+4096])
        for page in (DATA,STACK):
            vm.mem_map(page,4096)
        vm.mem_map(RET,4096,u.UC_PROT_EXEC)
        vm.hook_add(u.UC_HOOK_CODE,self.step)
        vm.hook_add(u.UC_HOOK_MEM_READ|u.UC_HOOK_MEM_WRITE,self.access)

    def step(self,vm,pc,size,_):
        assert any(lo<=pc<pc+size<=hi for lo,hi in RANGES),hex(pc)
        if pc in (UDIV,SDIV):
            self.divides.append((pc,vm.reg_read(R[0]),vm.reg_read(R[1])))

    def access(self,_,kind,addr,size,value,__):
        if SP-0x180<=addr<addr+size<=SP:
            return
        if kind==u.UC_MEM_READ:
            self.reads.append((addr,size))
            assert (addr,size) in self.allow_read,(hex(addr),size)
        else:
            self.writes.append((addr,size,value&((1<<(size*8))-1)))
            assert (addr,size) in self.allow_write,(hex(addr),size)

    def run(self,entry,regs,record,ref,wants,reads,writes,divides):
        self.divides,self.reads,self.writes=[],[],[]
        self.allow_read,self.allow_write=set(reads),{w[:2] for w in writes}
        vm=self.vm
        vm.mem_write(DATA,bytes(record))
        vm.mem_write(REF,pack("<I",0xa9c08000|ref))
        vm.mem_write(STACK,b"\xa5"*4096)
        seeds=[0xa1085000+i for i in range(13)]
        seeds[:len(regs)]=[x&MASK for x in regs]
        for r,v in zip(R,seeds,strict=True):
            vm.reg_write(r,v)
        vm.reg_write(arm.UC_ARM_REG_SP,SP)
        vm.reg_write(arm.UC_ARM_REG_LR,RET|1)
        vm.emu_start(entry|1,RET,count=5000)
        assert vm.reg_read(arm.UC_ARM_REG_PC)==RET and vm.reg_read(arm.UC_ARM_REG_SP)==SP
        assert [vm.reg_read(r) for r in R[4:12]]==seeds[4:12]
        assert vm.reg_read(R[0])==wants,(hex(entry),regs,wants,vm.reg_read(R[0]))
        assert self.reads==reads,(hex(entry),self.reads,reads)
        assert self.writes==writes and self.divides==divides,(hex(entry),self.writes,self.divides,writes,divides)
        expected=bytearray(record)
        for address,width,value in writes:
            expected[address-DATA:address-DATA+width]=value.to_bytes(width,"little")
        assert bytes(vm.mem_read(DATA,4096))==expected
        assert vm.mem_read(STACK,0x680)==b"\xa5"*0x680 and vm.mem_read(SP,0x800)==b"\xa5"*0x800


def verify(image):
    vm=Replay(image)
    digest=sha256()
    counts={hex(entry):0 for entry in (GAIN,FRACTION,CODE,TRIPLE)}
    blank=bytearray(b"\xa5"*4096)

    def check(entry,regs,record,ref,value,reads,writes,divides):
        vm.run(entry,regs,record,ref,value,reads,writes,divides)
        counts[hex(entry)]+=1
        digest.update(repr((entry,regs,value,reads,writes,divides)).encode())

    for b in (0,1,7,255,256,257,4096,65535):
        controls={0,1,65535,max(0,b-1),b,min(65535,b+1)}
        controls|={max(0,min(65535,(b*x)//256+s)) for x in (263,264,265,511,512,513) for s in (-1,0,1)}
        for a in sorted(controls):
            frac=255 if not b or a>b else (255*a)//b
            fdiv=[(UDIV,255*a,b)] if b and a<=b else []
            check(FRACTION,(a,b),blank,0,frac,[],[],fdiv)
            raw=(((a<<8)//b)&65535) if b else 512
            gain=0 if raw<264 else min(raw,512)
            gdiv=[(UDIV,a<<8,b)] if b else []
            for c in (0,1,255,1024,65535):
                check(GAIN,(a,b,c),blank,0,((c*gain)>>8)&65535,[],[],gdiv)
    for ref in (0,1,17,49,50,51,254,255):
        for offset,source in ((0,0),(100,4096),(0x8000,0xffff),(8192,4095),(980,0x2500)):
            record=bytearray(blank)
            pack_into("<H",record,0x18,offset)
            pack_into("<H",record,0x27e,source)
            delta,num=converted(source,ref)
            midpoint=0x4000-offset-delta
            targets={0,1,0x27df,0x27e0,0x27e1,0x7fff,0x8000,0xffff}
            targets|={(midpoint-s)&65535 for s in (511,512,513,8191,8192,8193,32767,32768)}
            ref_reads=[(0x63b4d2d4,4),(REF,4)]*(2 if ref==255 else 1)
            base_reads=[(DATA+0x18,2),(DATA+0x27e,2)]+ref_reads
            assert len(targets)>=12
            for target in sorted(targets):
                value,nd=exposure(offset,source,target,ref)
                check(CODE,(DATA,target),record,ref,value,base_reads,[],[(SDIV,nd&MASK,3)])
            ptr=DATA+0x400
            selections=(0x27e0,(midpoint-513)&65535,(midpoint-8191)&65535)
            pack_into("<3H",record,0x402,*selections)
            for bias in (-256,-1,0,1,256):
                results=[bound(exposure(offset,source,t,ref)[0]+bias) for t in selections]
                reads=[event for i in range(3) for event in ([(ptr+2+2*i,2)]+base_reads)]
                writes=[(ptr+8+2*i,2,x) for i,x in enumerate(results)]
                check(TRIPLE,(DATA,ptr,bias),record,ref,results[-1],reads,writes,[(SDIV,num&MASK,3)]*3)
    return dict(image=SHA,counts=counts,trace_sha256=digest.hexdigest())


if __name__=="__main__":
    print(json.dumps(verify(stock(sys.argv[1])),sort_keys=True))
```

### membership.py

```python
"""Check four exposure arithmetic starts and their named original callers."""
import json
from pathlib import Path
import sqlite3
import subprocess
import sys

from capstone import Cs,CS_ARCH_ARM,CS_MODE_THUMB
from tools.research import avcam_shards
from verify import BASE,SHA,GAIN,FRACTION,CODE,TRIPLE,stock

REFS=("b0716cbf","baf529da","f378be83","a61915c5")
ROWS={GAIN:44,FRACTION:30,CODE:64,TRIPLE:112}
MAP,RAW,STD=0x63bb94a4,0x63b82fac,0x63bb8dc4
EDGES=((0x63bba5d4,MAP,GAIN),(0x63bba664,MAP,GAIN),(0x63bba6f2,MAP,GAIN),
       (0x63bbafa0,MAP,FRACTION),(0x63bbb268,MAP,FRACTION),
       (0x63bbb1d0,MAP,CODE),(0x63bb8ea4,STD,CODE),(0x63b83748,RAW,TRIPLE),
       (0x63dbe2dc,TRIPLE,CODE),(0x63dbe2fe,TRIPLE,CODE),(0x63dbe320,TRIPLE,CODE))
MARKERS=((MAP,0x63bba938,0x63f7a5bd,b"EC: job_SB_HiResMapDvCalc IsoCont error!!!  IsoCont:%h, ss_AgcStdgOfs:%h"),
         (RAW,0x63b83ccc,0x63f79c03,b"EC_CaptureRaw_DSLRGP.cpp"))


def git(*args):
    return subprocess.check_output(["git",*args],text=True)


def check(image,index,refs):
    dec=Cs(CS_ARCH_ARM,CS_MODE_THUMB)

    def op(pc):
        ins,=dec.disasm(image[pc-BASE:pc-BASE+4],pc,1)
        return ins.mnemonic,ins.op_str

    for site,_,target in EDGES:
        assert op(site)==("bl",f"#{target:#x}")
    for owner,site,address,label in MARKERS:
        off=address-BASE
        assert image[off:off+len(label)+1]==label+b"\0"
    assert op(0x63bba5de)==("strh","r0, [r2]")
    assert op(0x63bbafaa)==("muls","r1, r0, r1")
    assert op(0x63bbb1d6)==("mov","r8, r0")
    assert op(0x63dbe338)==("mov.w","r0, #0x200")
    assert op(0x63dbe33c)==("strh","r0, [r4, #0xc]")
    with sqlite3.connect(Path(index).resolve().as_uri()+"?mode=ro&immutable=1",uri=True) as db:
        signals=avcam_shards._signals(db)
        assert signals["meta"]["image_sha256"]==SHA and len(signals["functions"])==58144
        owners=avcam_shards._propagate(avcam_shards._own_domains(signals),signals)
        for va,size in ROWS.items():
            assert owners.get(va,"9R")=="9R"
            assert db.execute("select size,region,origins from function where va=?",(va,)).fetchall()==[
                (size,"code","prologue")]
        for site,caller,target in EDGES:
            assert db.execute("select caller_va,callee_va,kind from call_edge where site_va=?",
                              (site,)).fetchall()==[(caller,target,"bl")]
        for owner,site,address,_ in MARKERS:
            assert db.execute("select site_va from string_ref where function_va=? and string_va=?",
                              (owner,address)).fetchall()==[(site,)]
    audited=[]
    for ref in refs:
        commit=git("rev-parse",ref).strip()
        for name in ("leaf-functions","setting-functions"):
            raw=git("show",f"{commit}:docs/avcam-map/{name}.jsonl")
            assert all(int(str(json.loads(line)["va"]),0) not in ROWS for line in raw.splitlines())
        pattern="|".join(f"{va:x}" for va in ROWS)
        search=subprocess.run(["git","grep","-inE",pattern,commit,"--","docs/evidence",
                               "docs/map/sources","docs/avcam-map"],capture_output=True,text=True)
        assert search.returncode==1 and not search.stderr and not search.stdout,(ref,search.stdout)
        audited.append(commit)
    return dict(image=SHA,indexed={hex(k):v for k,v in ROWS.items()},edges=len(EDGES),refs=audited)


if __name__=="__main__":
    print(json.dumps(check(stock(sys.argv[1]),sys.argv[2],sys.argv[3:] or REFS),sort_keys=True))
```

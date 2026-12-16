"""Run the packed MWF check with the dumped library and no simulated MWF calls."""
import struct
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_SP, UC_ARM_REG_LR
from build_mwf_check import package, mwf
from mods.tools.pack_mod_v2 import SMOD_MAGIC, FLAG_ACTION, FLAG_RELOC, RELOC_MAGIC, fnv1a_32

def verify(blob,base,wrong=False):
    magic,ver,flags,name,n,checksum,extra,on,off,hooks=struct.unpack_from("<III32s6I",blob)
    assert (magic,ver,flags,extra,off,hooks)==(SMOD_MAGIC,2,FLAG_ACTION|FLAG_RELOC,20,0,0)
    code=bytearray(blob[68:68+n])
    assert fnv1a_32(code)==checksum
    trailer=blob[68+n:]
    assert fnv1a_32(trailer[:-4])==struct.unpack_from("<I",trailer,len(trailer)-4)[0]
    magic,libs,count,lo,hi,lib=struct.unpack_from("<IHHII24s",trailer)
    assert (magic,libs,count,lib.rstrip(b"\0"))==(RELOC_MAGIC,1,19,b"libMWF.so")
    pointers=[]
    for offset in struct.unpack_from("<19I",trailer,40):
        assert offset%4==0 and offset+4<=n
        val,=struct.unpack_from("<I",code,offset)
        assert lo<=val<hi and val&1
        pointers.append(val-lo)
        struct.pack_into("<I",code,offset,base+val-lo)
    u=Uc(UC_ARCH_ARM,UC_MODE_THUMB)
    start,stop=0x120000,0x121000
    u.mem_map(start,0x4000)
    u.mem_write(start,bytes(code))
    data=mwf.read_bytes()
    u.mem_map(base,(len(data)+4095)&~4095)
    u.mem_write(base,data)
    if wrong:
        addr=base+pointers[0]-1
        u.mem_write(addr,bytes([u.mem_read(addr,1)[0]^1]))
    calls=set()
    def step(cpu,pc,size,_):
        if pc>=base and pc-base+1 in pointers:
            calls.add(pc)
    u.hook_add(UC_HOOK_CODE,step)
    for reg,v in [(UC_ARM_REG_R0,1),(UC_ARM_REG_SP,start+0x3ff0),(UC_ARM_REG_LR,stop+1)]:
        u.reg_write(reg,v)
    u.emu_start(start+on,stop,count=10000)
    assert u.reg_read(UC_ARM_REG_PC)==stop and u.reg_read(UC_ARM_REG_SP)==start+0x3ff0
    tag,text=struct.unpack("<I16s",u.mem_read(start+n,20))
    assert tag==0x46534c31
    text=text.rstrip(b"\0")
    print(hex(base),text,len(calls),"accessors")
    assert (text,len(calls))==((b"MWF mismatch",0) if wrong else (b"MWF 19/19",4))

if __name__=="__main__":
    blob=package().read_bytes()
    verify(blob,0x0478e000)
    verify(blob,0x09100000)
    verify(blob,0x09100000,True)

"""Offline PreWriteStill -> ARM writer -> USB receiver -> recorder completion.
Registration and DMM backing are synthetic. No live camera callback is installed.
"""
import struct
import verify_pseudo_media as media
import verify_writer as w

usb, pool = w.usb, w.pool
from tempfile import TemporaryDirectory
from pathlib import Path
from elftools.elf.elffile import ELFFile
from unicorn.arm_const import UC_ARM_REG_R2
from mods.mlv2.build_zve10 import build_core

delivered = []
slot, listener = w.ops+128, w.ops+192

def load_core():
    # Load independently linked core and writer in separate emulator regions.
    base = 0x200000
    with TemporaryDirectory() as tmp, build_core(Path(tmp)).open("rb") as stream:
        elf = ELFFile(stream)
        code = elf.get_section_by_name(".text").data()
        usb.u.mem_map(base,(len(code)+4095)&~4095)
        usb.u.mem_write(base,code)
        for sym in elf.get_section_by_name(".symtab").iter_symbols():
            if sym.name.startswith("mlv2_frame_"):
                usb.symbols[sym.name] = base-usb.base+sym.entry.st_value

def event(name, arg=0, uid=0):
    usb.u.reg_write(UC_ARM_REG_R2,uid)
    return w.signed(usb.call("mlv2_frame_"+name,slot,arg))


def registered(shot_field, uid_field):
    w.requested, = struct.unpack("<I", shot_field)
    w.image_uid, = struct.unpack("<I", uid_field)
    assert w.requested != w.image_uid
    # The registration RPC is simulated. Seed the fixture's next cell.
    pool.uid = w.image_uid - 1
    w.trace = []
    usb.case = "ok"
    usb.cursor = 0
    usb.records = []
    assert event("registered", w.requested, w.image_uid) == 0
    assert w.trace == ["acquire", "release", "complete"]
    assert pool.w(pool.cell+0x170) == w.other and pool.present
    records = iter(usb.records)
    assert usb.rx.receive_frame(lambda: next(records, None)) == (w.requested, usb.data)
    assert next(records, None) is None
    delivered.append((w.requested, w.image_uid))

if __name__ == "__main__":
    w.observer = True
    w.kind = "observer"
    w.group = 0
    # Leave commit absent. Only the original recorder path posts completion.
    usb.u.mem_write(w.ops+8, bytes(4))
    assert usb.call("raw_writer_start", w.writer, w.ops) == 0
    load_core()
    assert event("registered",42,9001)==1
    assert usb.call("raw_writer_listener",w.writer,listener)==0
    assert event("attach",listener)==0
    assert event("attach",listener)==-3
    assert event("detach",w.writer+4)==-1
    media.trial(4, registered=registered)
    assert not delivered
    for w.index in range(11):
        media.uid = 9001 + w.index
        media.shot = 42 + w.index
        w.other = w.index % 2
        media.trial((0,6,7)[w.index % 3], registered=registered)
        assert delivered[-1] == (media.shot, media.uid)
        assert pool.present and pool.w(pool.cell+0x170) == w.other
        assert "delete" not in pool.events
    assert len(delivered) == 11
    assert event("poll")==1
    assert event("detach",w.writer)==0
    assert event("registered",42,9001)==1
    # Force a late completion. The slot must refuse a second submission and
    # retain its listener until the outstanding reference has been returned.
    w.kind, w.observer, w.other = "timeout", False, 0
    w.requested, w.image_uid = 55, pool.uid+1
    w.trace, usb.records, usb.cursor, usb.case = [], [], 0, "timeout"
    assert usb.call("raw_writer_start",w.writer,w.ops)==0
    assert usb.call("raw_writer_listener",w.writer,listener)==0
    assert event("attach",listener)==0
    assert event("registered",w.requested,w.image_uid)==-2
    assert event("registered",56,w.image_uid+1)==-3
    assert event("poll")==-2 and event("detach",w.writer)==-3
    assert w.trace==["acquire"] and pool.w(pool.cell+0x170)==1
    usb.case="late"
    assert event("poll")==-1 and event("poll")==1
    assert w.trace==["acquire","release","complete"] and pool.w(pool.cell+0x170)==0
    assert event("detach",w.writer)==0
    print("Core callback attach, busy, late completion and detach passed")
    print("11 independent registration handoffs passed, one unregistered input skipped")

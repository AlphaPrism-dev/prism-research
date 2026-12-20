"""Cortex-A5 Thumb Unicorn tests for LiveViewDesqueeze.mod (ILCE-7M3 4.04, mods/liveview_desqueeze_7m3).

The mod is run unrelocated: its literal words keep their reference-layout values (libObj 0x062C0000, libBizFw
0x05596000), so the OsalSndMsg PLT stub, the getPrintLevel PLT stub and both resume addresses are emulated at those
reference addresses. Build the mod first (bash mods/liveview_desqueeze_7m3/build_macos.sh
build/opengate-v17/mods/liveview_desqueeze_7m3) or point LVDSQ_7M3_MOD at a build. Optional firmware checks use
A7M3_FW_DEV (the extracted 4.04 0700_part_image/dev directory) and skip when it is absent.
"""
from __future__ import annotations

import os
import struct
import unittest
from pathlib import Path

from project_paths import PROJECT_ROOT

try:
    import unicorn as uc
    from unicorn import arm_const as A
except ImportError:  # pragma: no cover
    uc = None

MOD_PATH = Path(os.environ.get(
    "LVDSQ_7M3_MOD", PROJECT_ROOT / "build/opengate-v17/mods/liveview_desqueeze_7m3/LiveViewDesqueeze.mod"))
FW_DEV = Path(os.environ.get(
    "A7M3_FW_DEV",
    PROJECT_ROOT.parent / "bionz-x-research/firmware/extracted_a7iii_v4.04/firmware.tar_unpacked/0700_part_image/dev"))

MOD_BASE = 0x40AB3000
STACK = 0x20000000
STOP = 0x3F000000
OSAL = 0x063C1F3C            # libObj PLT ObjAvbbcCmn::OsalSndMsg (reference)
GETPRINT = 0x055C2A50        # libBizFw PLT getPrintLevel (reference)
OBJ_RESUME = 0x06514108      # libObj +0x254108
COL_RESUME = 0x06562DB2      # libObj +0x2A2DB2 (after the column hook's 14 displaced bytes)
BIZ_RESUME = 0x055CF472      # libBizFw +0x39472
FRAME = 0x21000000           # fake r7 frame for the libObj path (message at r7+0x14)
PRM = 0x21100000             # caller-owned prm for the libBizFw path
OBJ_THIS = 0x21200000
BIZ_THIS = 0x21300000


def parse_mod(blob: bytes) -> dict:
    magic, ver, flags, _name, code_sz, _fnv, bss, on_off, off_off, nhooks = struct.unpack_from("<III32s6I", blob, 0)
    assert magic == 0x444F4D53 and ver == 2
    hooks = []
    p = 68
    for _ in range(nhooks):
        target, size, fix, orig, tmpl = struct.unpack_from("<IBB2x16s16s", blob, p)
        entry = struct.unpack_from("<I", tmpl, fix)[0]
        hooks.append({"target": target, "orig": orig[:size], "entry": entry})
        p += 40
    code = blob[p:p + code_sz]
    sm = blob.find(b"SMNU", p + code_sz)   # the RLC1 relocation trailer may come first
    assert sm > 0, "no SMNU trailer"
    sm_magic, n_items, bss_off, cfg_off = struct.unpack_from("<IBB2xI", blob, sm)
    labels = []
    q = sm + 12
    for _ in range(n_items):
        nopts, _dflt, lbl = struct.unpack_from("<BB2x24s", blob, q)
        labels.append(lbl.split(b"\0", 1)[0].decode())
        q += 4 + 24 + 6 * 18
    return {"flags": flags, "code": code, "bss": bss, "on": on_off, "off": off_off, "hooks": hooks,
            "smnu_magic": sm_magic, "labels": labels, "bss_off": bss_off, "cfg": cfg_off}


def msg(sel: int, layout: int, inn=(0, 0, 640, 480), out=(0, 60, 640, 360)) -> bytes:
    m = bytearray(0x28)
    struct.pack_into("<HHHH", m, 0, 0x2001, 0x0305, 0x28, 1)
    m[8], m[9], m[0xA] = sel, layout, 0x5A
    struct.pack_into("<4H", m, 0x0C, *inn)
    struct.pack_into("<4H", m, 0x14, *out)
    m[0x1C], m[0x1D] = 3, 7
    struct.pack_into("<I", m, 0x24, 0x11223344)
    return bytes(m)


class Machine:
    def __init__(self, blob: bytes):
        self.m = parse_mod(blob)
        self.sent: list[tuple[str, int, int, bytes]] = []
        self.files: dict[str, bytes] = {}
        mu = self.mu = uc.Uc(uc.UC_ARCH_ARM, uc.UC_MODE_THUMB)
        size = (len(self.m["code"]) + self.m["bss"] + 0x1FFF) & ~0xFFF
        mu.mem_map(MOD_BASE, size)
        mu.mem_write(MOD_BASE, self.m["code"])
        mu.mem_map(STOP, 0x1000)
        mu.mem_map(STACK - 0x8000, 0x10000)
        for page in (OSAL & ~0xFFF, GETPRINT & ~0xFFF, OBJ_RESUME & ~0xFFF, BIZ_RESUME & ~0xFFF,
                     COL_RESUME & ~0xFFF):
            mu.mem_map(page, 0x1000)
        for page in (FRAME, PRM, OBJ_THIS, BIZ_THIS):
            mu.mem_map(page, 0x1000)
        mu.hook_add(uc.UC_HOOK_CODE, self._stub, begin=OSAL, end=OSAL)
        mu.hook_add(uc.UC_HOOK_CODE, self._stub, begin=GETPRINT, end=GETPRINT)
        mu.hook_add(uc.UC_HOOK_CODE, self._biz_body, begin=BIZ_RESUME, end=BIZ_RESUME)
        mu.hook_add(uc.UC_HOOK_INTR, self._svc)

    @property
    def bss(self) -> int:
        return MOD_BASE + len(self.m["code"])

    def set_cfg(self, opt: int) -> None:
        self.mu.mem_write(self.bss + 4, bytes([opt]))

    def state(self) -> dict:
        raw = bytes(self.mu.mem_read(self.bss, 0x28))
        magic, cfg, active, seen, rw, split, skip, rerr, ncol = struct.unpack_from("<I4s7I", raw, 0)
        return {"magic": magic, "cfg": cfg, "active": active, "seen": seen, "rw": rw, "split": split,
                "skip": skip, "rerr": rerr, "ncol": ncol, "last_col": raw[0x24], "n_logged": raw[0x25]}

    def _ret(self, r0: int) -> None:
        self.mu.reg_write(A.UC_ARM_REG_R0, r0)
        self.mu.reg_write(A.UC_ARM_REG_PC, self.mu.reg_read(A.UC_ARM_REG_LR))

    def _stub(self, mu, addr, _size, _ud):
        rc = 0
        if addr == OSAL:
            r = [mu.reg_read(getattr(A, f"UC_ARM_REG_R{i}")) for i in range(4)]
            m = bytes(mu.mem_read(r[2], r[3]))
            self.sent.append(("obj", r[0], r[1], m))
            self.sent_ptrs = getattr(self, "sent_ptrs", []) + [r[2]]
            rc = self.rc_for(m)
        self._ret(rc)

    @staticmethod
    def rc_for(_m: bytes) -> int:
        """Return code of the stand-in senders; tests replace it per message."""
        return 0

    def _biz_body(self, mu, _addr, _size, _ud):
        """Stands in for setYUVLayout after its prologue: record (this=r5, prm=r4), then run the epilogue."""
        r4, r5, r7 = (mu.reg_read(x) for x in (A.UC_ARM_REG_R4, A.UC_ARM_REG_R5, A.UC_ARM_REG_R7))
        self.sent.append(("biz", r5, 0, bytes(mu.mem_read(r4, 0x28))))
        self.sent_ptrs = getattr(self, "sent_ptrs", []) + [r4]
        sp = r7 - 0x10 + 0x48
        regs = struct.unpack("<4I", mu.mem_read(sp, 16))
        mu.reg_write(A.UC_ARM_REG_R4, regs[0])
        mu.reg_write(A.UC_ARM_REG_R5, regs[1])
        mu.reg_write(A.UC_ARM_REG_R7, regs[2])
        mu.reg_write(A.UC_ARM_REG_SP, sp + 16)
        mu.reg_write(A.UC_ARM_REG_R0, self.rc_for(self.sent[-1][3]))
        mu.reg_write(A.UC_ARM_REG_PC, regs[3])

    def _svc(self, mu, _intno, _ud):
        nr = mu.reg_read(A.UC_ARM_REG_R7)
        r0, r1, r2 = (mu.reg_read(x) for x in (A.UC_ARM_REG_R0, A.UC_ARM_REG_R1, A.UC_ARM_REG_R2))
        if nr == 5:
            path = bytes(mu.mem_read(r0, 64)).split(b"\0", 1)[0].decode()
            assert path == "/tmp_bt/mods/liveview_desqueeze.log", path
            self.fd_path = path
            mu.reg_write(A.UC_ARM_REG_R0, 3)
        elif nr == 4:
            self.files[self.fd_path] = self.files.get(self.fd_path, b"") + bytes(mu.mem_read(r1, r2))
            mu.reg_write(A.UC_ARM_REG_R0, r2)
        elif nr == 6:
            mu.reg_write(A.UC_ARM_REG_R0, 0)
        else:
            raise AssertionError(f"unexpected syscall {nr}")

    def call(self, entry: int, *args: int, stop: int = STOP, regs: dict | None = None) -> int:
        mu = self.mu
        mu.reg_write(A.UC_ARM_REG_SP, STACK)
        mu.reg_write(A.UC_ARM_REG_LR, STOP | 1)
        for i, v in enumerate(args):
            mu.reg_write(getattr(A, f"UC_ARM_REG_R{i}"), v)
        for k, v in (regs or {}).items():
            mu.reg_write(k, v)
        mu.emu_start((MOD_BASE + (entry & ~1)) | 1, stop, count=200_000)
        return mu.reg_read(A.UC_ARM_REG_R0)

    def obj_send(self, m: bytes) -> int:
        self.mu.mem_write(FRAME + 0x14, m)
        entry = self.m["hooks"][1]["entry"]
        callee = (0x55, 0x66, 0x77, 0x88)
        regs = {A.UC_ARM_REG_R6: OBJ_THIS, A.UC_ARM_REG_R7: FRAME, A.UC_ARM_REG_R4: callee[0],
                A.UC_ARM_REG_R5: callee[1], A.UC_ARM_REG_R8: callee[2], A.UC_ARM_REG_R10: callee[3]}
        rc = self.call(entry, stop=OBJ_RESUME, regs=regs)
        got = tuple(self.mu.reg_read(r) for r in (A.UC_ARM_REG_R4, A.UC_ARM_REG_R5, A.UC_ARM_REG_R8,
                                                     A.UC_ARM_REG_R10, A.UC_ARM_REG_R6, A.UC_ARM_REG_R7))
        assert got == callee + (OBJ_THIS, FRAME), f"callee-saved registers changed: {got}"
        assert self.mu.reg_read(A.UC_ARM_REG_SP) == STACK, "stack not balanced at the resume address"
        return rc

    def col(self, target: int, cont_mode: int = 0, r0: int = 0x21400000, r1: int = 0x1234) -> dict:
        """Enter the column hook as the dispatcher's callers do (r0..r3 + a 5th stack argument) and run to the
        resume address; return the registers there."""
        mu = self.mu
        fifth, entry_sp = 0xCAFE5A5A, STACK - 8
        mu.mem_write(entry_sp, struct.pack("<II", fifth, 0))
        callee = {A.UC_ARM_REG_R4: 0x44, A.UC_ARM_REG_R5: 0x55, A.UC_ARM_REG_R6: 0x66, A.UC_ARM_REG_R7: 0x77,
                  A.UC_ARM_REG_R8: 0x88, A.UC_ARM_REG_R9: 0x99, A.UC_ARM_REG_R10: 0xAA}
        for k, v in callee.items():
            mu.reg_write(k, v)
        for i, v in enumerate((r0, r1, cont_mode, target)):
            mu.reg_write(getattr(A, f"UC_ARM_REG_R{i}"), v)
        lr = 0x0656_3361                       # return address in the caller (0x2A335E + 4, Thumb)
        mu.reg_write(A.UC_ARM_REG_LR, lr)
        mu.reg_write(A.UC_ARM_REG_SP, entry_sp)
        entry = self.m["hooks"][2]["entry"]
        mu.emu_start((MOD_BASE + (entry & ~1)) | 1, COL_RESUME, count=100_000)
        names = ("R0", "R1", "R2", "R3", "R4", "R5", "R7", "R8", "SP")
        out = {n: mu.reg_read(getattr(A, f"UC_ARM_REG_{n}")) for n in names}
        out["pushed"] = struct.unpack("<8I", mu.mem_read(out["SP"] + 0x10, 32))
        out["expect"] = {"fifth": fifth, "entry_sp": entry_sp, "lr": lr, "callee": callee}
        return out

    def biz_send(self, m: bytes) -> int:
        self.mu.mem_write(PRM, m)
        entry = self.m["hooks"][0]["entry"]
        rc = self.call(entry, BIZ_THIS, PRM)
        assert self.mu.reg_read(A.UC_ARM_REG_SP) == STACK
        return rc


def out_box(m: bytes) -> tuple[int, ...]:
    return struct.unpack_from("<4H", m, 0x14)


def in_box(m: bytes) -> tuple[int, ...]:
    return struct.unpack_from("<4H", m, 0x0C)


# Expected Out boxes per option (round-3 design r3-desqueeze-fix_REPORT.md section 2, recomputed below).
BOXES = {1: (0, 27, 640, 426), 2: (0, 105, 640, 270), 3: (0, 120, 640, 240)}


def thumb_bl_target(data: bytes, at: int) -> int:
    """Decode a Thumb-2 BL (T1) at file offset/VA `at` (PT_LOAD 0: vaddr = file offset)."""
    hw1, hw2 = struct.unpack_from("<HH", data, at)
    assert hw1 >> 11 == 0b11110 and hw2 >> 14 == 0b11 and (hw2 >> 12) & 1 == 1, f"no BL at {at:#x}"
    s = (hw1 >> 10) & 1
    j1, j2 = (hw2 >> 13) & 1, (hw2 >> 11) & 1
    i1, i2 = 1 - (j1 ^ s), 1 - (j2 ^ s)
    imm = (s << 24) | (i1 << 23) | (i2 << 22) | ((hw1 & 0x3FF) << 12) | ((hw2 & 0x7FF) << 1)
    if s:
        imm -= 1 << 25
    return at + 4 + imm


@unittest.skipIf(uc is None, "unicorn not installed")
@unittest.skipUnless(MOD_PATH.is_file(), f"missing {MOD_PATH} (build it first)")
class TestLiveViewDesqueeze7m3(unittest.TestCase):
    def setUp(self):
        self.blob = MOD_PATH.read_bytes()
        self.vm = Machine(self.blob)

    def on(self, opt: int, col: int | None = 1) -> None:
        self.vm.set_cfg(opt)
        self.vm.call(self.vm.m["on"], 1)
        if col is not None:
            self.vm.col(col)

    # ------------------------------------------------------------------ packaging and firmware
    def test_packaging(self):
        m = self.vm.m
        self.assertEqual(m["smnu_magic"], 0x554E4D53)
        self.assertEqual(m["labels"], ["Desqueeze"])
        self.assertEqual(m["bss_off"], 4)
        self.assertGreaterEqual(m["bss"], 0x28)
        hooks = {h["target"]: h["orig"].hex() for h in m["hooks"]}
        self.assertEqual(hooks, {0x055CF464: "b0b592b004af05460c46f3f7f0ea",
                                 0x065140FA: "3046664907f114022823adf61aef",
                                 0x06562DA4: "2de9f04784b004af054688463c6a"})

    @unittest.skipUnless((FW_DEV / "nflasha15_unpacked/lib/libObj.so").is_file(), "4.04 firmware not present")
    def test_hook_originals_match_firmware(self):
        lib = FW_DEV / "nflasha15_unpacked/lib"
        obj = (lib / "libObj.so").read_bytes()
        biz = (lib / "libBizFw.so").read_bytes()
        # All sites are in the first PT_LOAD (file offset = VA) of each library; compare with the packed bytes.
        packed = {h["target"]: h["orig"] for h in self.vm.m["hooks"]}
        for target, data, base in ((0x055CF464, biz, 0x05596000), (0x065140FA, obj, 0x062C0000),
                                   (0x06562DA4, obj, 0x062C0000)):
            orig = packed[target]
            self.assertEqual(data[target - base:target - base + len(orig)], orig, hex(target))
            self.assertEqual(data.count(orig), 1, hex(target))
        self.assertEqual(struct.unpack_from("<I", obj, 0x254298)[0], 0x0059000E)
        # Column hook: the first 12 bytes alone are not unique, so the loader must compare all 14.
        self.assertEqual(obj.count(packed[0x06562DA4][:12]), 5)

    @unittest.skipUnless((FW_DEV / "nflasha15_unpacked/lib/libObj.so").is_file(), "4.04 firmware not present")
    def test_column_dispatcher_callers_in_firmware(self):
        obj = (FW_DEV / "nflasha15_unpacked/lib/libObj.so").read_bytes()
        self.assertEqual(thumb_bl_target(obj, 0x2A2F06), 0x2A2DA4)
        self.assertEqual(thumb_bl_target(obj, 0x2A335E), 0x2A2DA4)
        self.assertEqual(obj[0x2A2EFE:0x2A2F00].hex(), "0d23")        # movs r3, #0xd (override caller)
        self.assertEqual(obj[0x2A3354:0x2A3358].hex(), "95f83830")    # ldrb.w r3, [r5, #0x38] (column)
        self.assertEqual(obj[0x2A2DB2:0x2A2DB4].hex(), "9246")        # resume: mov sl, r2

    def test_box_arithmetic(self):
        for opt, (x, y, w, h) in BOXES.items():
            self.assertEqual((x, w), (0, 640))
            self.assertEqual(2 * y + h, 480)                          # centred
        self.assertAlmostEqual(640 / 426, 1.5, delta=0.003)           # 3:2
        self.assertAlmostEqual(640 / 270, 16 / 9 * 4 / 3, delta=0.001)
        self.assertAlmostEqual(640 / 240, 16 / 9 * 1.5, delta=0.001)

    # ------------------------------------------------------------------ column hook
    def test_column_hook_replays_prologue(self):
        self.on(1, col=None)
        r = self.vm.col(1, cont_mode=0x37, r0=0x21400000, r1=0x1234)
        e = r["expect"]
        self.assertEqual(r["SP"], e["entry_sp"] - 0x30)               # push 32 + sub 16
        self.assertEqual(r["R7"], r["SP"] + 0x10)
        self.assertEqual((r["R5"], r["R8"]), (0x21400000, 0x1234))
        self.assertEqual(r["R4"], e["fifth"])                         # ldr r4, [r7, #0x20]
        self.assertEqual((r["R0"], r["R1"], r["R2"], r["R3"]), (0x21400000, 0x1234, 0x37, 1))
        c = e["callee"]
        self.assertEqual(r["pushed"], (c[A.UC_ARM_REG_R4], c[A.UC_ARM_REG_R5], c[A.UC_ARM_REG_R6],
                                       c[A.UC_ARM_REG_R7], c[A.UC_ARM_REG_R8], c[A.UC_ARM_REG_R9],
                                       c[A.UC_ARM_REG_R10], e["lr"]))
        st = self.vm.state()
        self.assertEqual((st["ncol"], st["last_col"]), (1, 1))

    def test_column_override_is_ignored(self):
        self.on(1, col=2)
        self.vm.col(0xD)
        st = self.vm.state()
        self.assertEqual((st["ncol"], st["last_col"]), (2, 2))

    def test_on_resets_column(self):
        self.on(1, col=1)
        self.vm.call(self.vm.m["off"], 0)
        self.vm.call(self.vm.m["on"], 1)
        st = self.vm.state()
        self.assertEqual(st["magic"], 0x44535134)
        self.assertEqual(st["last_col"], 0xFF)
        self.assertEqual(st["ncol"], 1)                               # counters survive OFF/ON
        m = msg(sel=1, layout=1)
        self.vm.obj_send(m)
        self.assertEqual([s[3] for s in self.vm.sent], [m])           # unknown column: no rewrite

    # ------------------------------------------------------------------ gate and rewrite
    def test_off_is_passthrough(self):
        self.on(0)
        m = msg(sel=7, layout=1)
        self.vm.obj_send(m)
        self.vm.biz_send(m)
        self.assertEqual([s[3] for s in self.vm.sent], [m, m])
        self.assertEqual(self.vm.sent[0][1:3], (OBJ_THIS, 0x0059000E))
        self.assertEqual(self.vm.sent[1][1], BIZ_THIS)
        self.assertEqual(self.vm.sent_ptrs, [FRAME + 0x14, PRM])   # the caller's own pointers

    def test_not_active_is_passthrough(self):
        self.vm.set_cfg(1)             # option set but never switched ON
        m = msg(sel=1, layout=1)
        self.vm.obj_send(m)
        self.assertEqual(self.vm.sent[0][3], m)
        self.assertEqual(self.vm.sent_ptrs, [FRAME + 0x14])

    def test_man_message_untouched(self):
        self.on(1)
        m = msg(sel=1, layout=0, out=(0, 0, 640, 428))                # stock panel 3:2 type 2
        self.vm.obj_send(m)
        self.vm.biz_send(m)
        self.assertEqual([s[3] for s in self.vm.sent], [m, m])
        self.assertEqual(self.vm.sent_ptrs, [FRAME + 0x14, PRM])

    def test_line_only_untouched(self):
        self.on(1)
        m = msg(sel=4, layout=1)
        self.vm.obj_send(m)
        self.assertEqual([s[3] for s in self.vm.sent], [m])

    def test_other_columns_untouched(self):
        for col in (0, 2, 3, 5, 0x0C):                                # 3:2, 4:3, col3, col5, constructor value
            with self.subTest(col=col):
                vm = self.vm = Machine(self.blob)
                self.on(1, col=col)
                m = msg(sel=3, layout=1)
                vm.obj_send(m)
                self.assertEqual([s[3] for s in vm.sent], [m])
                self.assertEqual(vm.state()["skip"], 1)

    def test_rewrite_fields_every_option(self):
        for opt, box in BOXES.items():
            for kind in ("obj", "biz"):
                with self.subTest(opt=opt, kind=kind):
                    vm = self.vm = Machine(self.blob)
                    self.on(opt)
                    src = msg(sel=1, layout=1, inn=(0, 0, 0, 0), out=(0, 0, 0, 0))
                    rc = vm.obj_send(src) if kind == "obj" else vm.biz_send(src)
                    self.assertEqual(rc, 0)
                    self.assertEqual(len(vm.sent), 1)
                    got = vm.sent[0][3]
                    self.assertEqual(got[8], 3)                       # panel + EVF, always together
                    self.assertEqual(got[9], 0)                       # MAN
                    self.assertEqual(in_box(got), (0, 0, 640, 480))
                    self.assertEqual(out_box(got), box)
                    self.assertEqual(got[0x1C], 0)                    # aspect
                    keep = list(range(0, 8)) + [0x0A, 0x0B] + list(range(0x1D, 0x28))
                    self.assertEqual(bytes(got[i] for i in keep), bytes(src[i] for i in keep))
                    caller = FRAME + 0x14 if kind == "obj" else PRM
                    self.assertEqual(bytes(vm.mu.mem_read(caller, 0x28)), src)   # caller buffer untouched

    def test_auto_with_nonzero_out_and_in_is_rewritten(self):
        self.on(1)
        src = msg(sel=2, layout=1, inn=(0, 60, 640, 360), out=(0, 60, 640, 360))   # override-type AUTO
        self.vm.obj_send(src)
        got = self.vm.sent[0][3]
        self.assertEqual((got[8], got[9]), (3, 0))
        self.assertEqual(in_box(got), (0, 0, 640, 480))
        self.assertEqual(out_box(got), BOXES[1])

    def test_hdmi_split_keeps_line_stock(self):
        self.on(2)
        src = msg(sel=7, layout=1)
        self.vm.biz_send(src)
        self.assertEqual(len(self.vm.sent), 2)
        line, lcd = self.vm.sent[0][3], self.vm.sent[1][3]
        expect_line = bytearray(src)
        expect_line[8] = 4
        self.assertEqual(line, bytes(expect_line))
        self.assertEqual((lcd[8], lcd[9]), (3, 0))
        self.assertEqual(out_box(lcd), BOXES[2])
        self.assertEqual(bytes(self.vm.mu.mem_read(PRM, 0x28)), src)
        st = self.vm.state()
        self.assertEqual((st["rw"], st["split"], st["rerr"]), (1, 1, 0))

    def test_return_value_is_panel_evf_status(self):
        self.on(3)
        self.vm.rc_for = lambda m: 0x55 if m[8] == 4 else 0           # the Line part fails
        self.assertEqual(self.vm.obj_send(msg(sel=5, layout=1)), 0)
        self.assertEqual(self.vm.state()["rerr"], 1)
        self.vm.rc_for = lambda m: 0x66 if m[8] == 3 else 0           # the panel/EVF part fails
        self.assertEqual(self.vm.biz_send(msg(sel=7, layout=1)), 0x66)
        self.assertEqual(self.vm.state()["rerr"], 1)
        self.vm.rc_for = lambda m: 0x77                               # passthrough keeps the stock rc
        self.assertEqual(self.vm.obj_send(msg(sel=1, layout=0)), 0x77)

    def test_log_lines(self):
        self.on(1)
        self.vm.obj_send(msg(sel=1, layout=1))
        self.vm.call(self.vm.m["off"], 0)
        log = self.vm.files["/tmp_bt/mods/liveview_desqueeze.log"].decode().splitlines()
        self.assertTrue(log[0].startswith("DSQ_ON opt=1 seen="), log[0])
        self.assertTrue(log[0].endswith("col=000000ff"), log[0])
        # The stock message before the rewrite: sel 1, AUTO, aspect 3, In 0,0,640,480, Out 0,60,640,360.
        self.assertEqual(log[1], "OBJ col=00000001 sel/lay/asp=00010103 in=00000000028001e0 out=0000003c02800168")
        self.assertTrue(log[2].startswith("DSQ_OFF"))
        self.assertIn("rw=00000001", log[2])
        self.assertIn("ncol=00000001", log[2])
        self.vm.sent.clear()
        m = msg(sel=1, layout=1)
        self.vm.obj_send(m)                                           # after OFF: passthrough
        self.assertEqual(self.vm.sent[0][3], m)

    def test_stock_log_is_bounded(self):
        self.on(0)
        for _ in range(20):
            self.vm.obj_send(msg(sel=1, layout=1))
        lines = self.vm.files["/tmp_bt/mods/liveview_desqueeze.log"].decode().splitlines()
        self.assertEqual(sum(1 for x in lines if x.startswith("OBJ ")), 16)
        self.assertEqual(self.vm.state()["skip"], 20)


class TestDesqueezeFootprint(unittest.TestCase):
    def test_column_hook_does_not_collide(self):
        from tools.research import opengate_v17_footprints as fp
        col = fp.Range("LiveViewDesqueeze", "imelf", 0x06562DA4, 14, "libObj +0x2A2DA4 column dispatcher",
                       "mods/liveview_desqueeze_7m3/build_macos.sh")
        self.assertEqual(fp.collisions([col]), [])
        self.assertFalse(any(col.overlaps(r) for r in fp.DESQUEEZE))


if __name__ == "__main__":
    unittest.main()

"""E1600029. Original registration, IDT consumption and EC meter decisions.

PRISM_SUMMAP_UPDATER is the unpacked updater, PRISM_SUMMAP_G3 is the
archived A6ECF005 G3 directory. PRISM_SUMMAP_STARTUP contains the three
A6ECU001 captures. No guest launch or physical device.
"""

from __future__ import annotations

import hashlib
import json
import os
import struct
import unittest
from dataclasses import dataclass
from pathlib import Path
from unittest.mock import patch

from src.a6400.execution.backup_service import DEFAULT_PRESET_SHA256, BK4PresetState
from tests import idt_summap_meter as model
from tests import test_idtdmm_d1b_seven_binary_register as linked
from tests import test_idtdmm_summap as arm
from tests import test_idtdmm_summap_traces as traces
from tests.idt_summap_fragments import PINS

G3 = os.environ.get("PRISM_SUMMAP_G3")
STARTUP = os.environ.get("PRISM_SUMMAP_STARTUP")
BOOTS = {
    "boot01": (98, 71, "45590bcdc16eb4ab5bb00a0704e0d3e068fa555dad4ed054b7a8f3ae0475363d"),
    "boot02": (98, 74, "a1b7745f831f6ff0b179e44dac42715e9e5675ec385a16606f952f6727a2b3b4"),
    "boot03": (94, 70, "911119ad5c0f9d23a6171961a0f4f65b9bc078246ab27616faf9d1105f76bd09"),
}
RECEIPT = "b4b879414f237000e65bbf7f90a4f2c9cf6996c3340b9fbf2420122ef8ff213e"
STATE, CONTEXT, FRAME = 0x643F0F38, 0x6449D481, 0x64350F04
BASE, DATA, GOT = 0x635C6000, 0x64046000, 0x645A21E4
STATS, PLANE = 0x7679A000, 0x7679A390
GRID, METER, OUTPUT = 0x643EA174, 0x643E89F4, 0x643F095C
RING, MASK = 0x640D2310, 0x6449C6BC
SP, STOP = 0x01F1BF00, 0x63B8CF7C
ROLES = {"preview": (325, 300), "previewB": (344, 319), "recA": (429, 404)}
CELLS = struct.Struct("<1320H")
UNITS = {0x30064: (25, 0x6442FD48, 360), 0x30079: (35, 0x64425CA8, 512), 0x30145: (51, 0x64333EF8, 1280)}


def caller_fields(early):
    """Scalar live-ins at 0x63b63934, checked separately on B1 and G3."""
    tag = 68 if early else 215
    slot = METER + 0x158 + 40 * (2 if early else 4)
    history = (0x150F, 0xA3B) if early else (0x13E8, 0x900)
    current = (0x14E8, 0x955) if early else history
    return {
        0x642FDB9C: struct.pack("<I", 0x63E18438),
        0x640C4258: struct.pack("<d", 9.2),
        STATE: struct.pack("<H", 0 if early else 0x302),
        STATE + 8: bytes([3]),
        STATE + 0xD2: struct.pack("<4H", 0x1000, 0x1000, *current),
        STATE + 0x250: struct.pack("<I", 1),
        STATE + 0x28C: struct.pack("<6I", 6000, 4000, 6, 5 if early else 0, 5959, 3990 if early else 4000),
        STATE + 0x430: struct.pack("<I", 2),
        STATE + 0x6E8: struct.pack("<I", 2),
        STATE + 0x7F8: bytes([tag]),
        STATE + 0xD28: struct.pack("<I", 2 if early else 4),
        METER + 0x52: struct.pack("<h", -0x800),
        METER + 0x58: struct.pack("<h", -0xD57),
        METER + 0x136: struct.pack("<H", 0x3E3D if early else 0x3CE8),
        METER + 0x150: struct.pack("<I", 0x3E3D7B if early else 0x3AE800),
        slot: struct.pack("<4H", 0x1000, 0x1000, *history),
        slot + 0x14: bytes([tag]),
        METER + 0x278: struct.pack("<H", 0x1000),
        0x6443FB22: struct.pack("<H", 0x2880),
    }


def pinned(path, digest):
    if not path.is_file() or path.is_symlink() or path.stat().st_size > 64 << 20:
        raise ValueError(f"expected a bounded regular file for {path.name}")
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError(f"wrong identity for {path.name}")
    return data


@dataclass(frozen=True)
class Pause:
    data: bytes
    stats: bytes
    work: tuple[int, ...]
    tags: tuple[int, int]
    endpoints: tuple[bytes, ...] = ()


def registers(event):
    return tuple(int(event["regs"][f"r{i}"], 16) for i in range(4))


class Predictions(unittest.TestCase):
    def test_positions_and_closing(self):
        self.assertEqual(model.mask(model.active(0, 212, 424)), {91, 638, 1228})
        self.assertEqual(len(model.mask(model.active(*range(25)))), 38)
        for count, points in model.area_cases():
            self.assertEqual(len(model.mask(points)), count)
        with self.assertRaises(ValueError):
            model.mask(model.active(703))
        self.assertFalse(model.mask(model.active(425, 702)))
        self.assertEqual(
            model.bitmap({0, 2, 7, 8, 1319}), bytes([161, 128]) + bytes(162) + bytes([1]) + bytes(15)
        )

    def test_weight_changes_and_signed_truncation(self):
        sizes = (0, 1, 32, 33, 34, 400, 401, 499, 500, 501)
        self.assertEqual([model.weight(n) for n in sizes], [0, 7, 248, 256, 256, 256, 253, 2, 0, 0])
        table = bytes(256)
        self.assertEqual(model.log_code(0x2880, table), 13 * 256)
        self.assertEqual(model.correction(2001, 7, table), (-19, -9, 0, 0))
        self.assertEqual(model.correction(2001, 256, table), (-721, -128, -5, -72))

    def test_matched_histograms(self):
        for i, t in enumerate(model.stripes("test")):
            selected = model.mask(t.records[0])
            self.assertEqual(selected, set(range(91, 100)))
            self.assertEqual(sum(bool(x) for x in t.samples), 9)
            self.assertEqual(sum(bool(t.samples[j]) for j in selected), i % 10)

    def test_all_inputs(self):
        cases = list(model.trials())
        self.assertEqual(len({case.label for case in cases}), len(cases))
        self.assertEqual((len(cases), sum(len(t.records) for t in cases)), (471, 469))
        single = [t for t in cases if t.label.startswith("point-")]
        self.assertEqual(len({next(iter(model.mask(t.records[0]))) for t in single}), 425)
        self.assertEqual({value for t in single for value in t.samples}, set(range(65536)))


@unittest.skipUnless(arm.UPDATER, "set PRISM_SUMMAP_UPDATER for original ARM execution")
class MeterReplay(unittest.TestCase):
    def read_pause(self, path, sample):
        role = sample["role"]
        state = pinned(path / (role + ".bin"), sample["sha256"][0])
        self.assertEqual(len(state), 24 << 20)
        self.assertEqual(
            hashlib.sha256(state[4096:0x810000]).hexdigest(), PINS["inputs"]["avcam_code_1000_810000"]
        )
        stats = pinned(path / (role + "-stats.bin"), sample["sha256"][2])
        self.assertEqual(len(stats), 4096)
        self.assertEqual(stats[0x390 : 0x390 + CELLS.size], bytes(CELLS.size))
        return state[DATA - BASE : GOT - BASE], stats

    def load_inputs(self):
        path = Path(G3)
        capture = json.loads(pinned(path / "capture.json", RECEIPT))
        self.assertEqual(capture["schema"], "A6ECF005")
        log = pinned(path / "tcg.jsonl", capture["trace"])
        self.frames = {}
        for role, (frame, hit) in ROLES.items():
            sample = next(s for s in capture["samples"] if s["role"] == role)
            self.assertEqual(sample["frame"], frame)
            data, stats = self.read_pause(path, sample)
            cut = sample["trace_bytes"]
            self.assertEqual(log[cut - 1 : cut], b"\n")
            events = {}
            for line in reversed(log[:cut].splitlines()):
                event = json.loads(line)
                events[event["id"]] = event
                if event["id"] == "work":
                    break
            work = events["work"]
            self.assertEqual((work["hit"], int(work["va"], 16)), (hit, 0x63B8CE5C))
            args = registers(work)
            self.assertEqual(
                (int(events["dispatch"]["va"], 16), events["dispatch"]["hit"]), (0x63B8CF78, hit)
            )
            self.assertEqual("plane" in events, role == "preview")
            if role == "preview":
                for key, addr in (("doneA", 0x643F09BC), ("doneB", 0x643F0A3C)):
                    (readback,) = events[key]["deref"]
                    self.assertEqual(int(readback["addr"], 16), addr)
                    self.assertEqual(bytes.fromhex(readback["hex"]), data[addr - DATA : addr - DATA + 32])
            # A restart from paused data need not select the same tag as the
            # preceding job. Keep this distinction visible for previewB.
            observed = registers(events["tag"])[2:]
            expected = {"preview": (214, 215), "previewB": (219, 219), "recA": (247, 248)}[role]
            self.assertEqual(observed, expected)
            self.frames[role] = Pause(data, stats, args, (219, 220) if role == "previewB" else observed)

    def startup(self, role):
        frame, hit, digest = BOOTS[role]
        path = Path(STARTUP) / role
        capture = json.loads(pinned(path / "capture.json", digest))
        self.assertEqual(capture["schema"], "A6ECU001")
        samples = {s["role"]: s for s in capture["samples"]}
        before, after = samples[f"l{frame:03}"], samples[f"b{frame + 1:03}"]
        data, stats = self.read_pause(path, before)
        following, _ = self.read_pause(path, after)
        log = pinned(path / "tcg.jsonl", capture["trace"])
        chunk = log[before["trace_bytes"] : after["trace_bytes"]]
        wanted = (
            "work",
            "tag",
            "dispatch",
            "before",
            "accepted",
            "plane",
            "grid",
            "query",
            "doneA",
            "doneB",
            "recordEnd",
        )
        rows = [json.loads(line) for line in chunk.splitlines()]
        keep = [r for r in rows if r["id"] in wanted]
        self.assertEqual(tuple(r["id"] for r in keep), wanted)
        events = dict(zip(wanted, keep, strict=True))
        for key in ("work", "tag", "dispatch", "recordEnd"):
            self.assertEqual(events[key]["hit"], hit)
        targets = []
        for i, addr in enumerate((0x643F09BC, 0x643F0A3C)):
            target = following[addr - DATA : addr - DATA + 32]
            for read in (events[("doneA", "doneB")[i]]["deref"][0], events["recordEnd"]["deref"][i]):
                self.assertEqual((int(read["addr"], 16), bytes.fromhex(read["hex"])), (addr, target))
            targets.append(target)
        return Pause(data, stats, registers(events["work"]), registers(events["tag"])[2:], tuple(targets))

    @unittest.skipUnless(traces.RUNS and G3, "also set PRISM_SUMMAP_RUNS and PRISM_SUMMAP_G3")
    def test_published_descriptors(self):
        self.load_inputs()
        offset = arm.PUBLISHED - DATA
        states = {"preview": self.frames["preview"].data, "movie": self.frames["recA"].data}
        if STARTUP:
            # The shorter input window has the same grid and a different descriptor.
            states["booted"] = self.startup("boot01").data
            self.assertNotEqual(
                states["booted"][offset : offset + 32], states["preview"][offset : offset + 32]
            )
        for run in PINS["runs"]:
            path = Path(traces.RUNS) / run
            receipt = json.loads(pinned(path / "receipt.json", PINS["runs"][run]["capture"]))
            for sample in receipt["samples"]:
                role = sample["tag"]
                if role == "booted" and not STARTUP:
                    continue
                ctx = pinned(path / (role + "-ctx.bin"), sample["pins"]["ctx"])
                state = states[role.removesuffix("B")]
                self.assertEqual(ctx[0x1B58:0x1B78], state[offset : offset + 32])

    def build(self, observed):
        import unicorn as uc
        from unicorn import arm_const as a

        self.assertTrue(__debug__, "shared VM verifies all seven original binaries with assertions")
        with patch.object(linked.s2d, "_find_extracted_tar_root", return_value=Path(arm.UPDATER)):
            helper, vm, names = linked._build_vm()
        self.assertEqual(hashlib.sha256(helper.img).hexdigest(), PINS["boot"]["av-cam.bin"])
        preset = BK4PresetState(helper.preset_raw, DEFAULT_PRESET_SHA256)
        for frame in self.frames.values():
            for unit, (_, addr, size) in UNITS.items():
                self.assertEqual(frame.data[addr - DATA : addr - DATA + size], preset.read_unit(unit))
        self.table = helper.img[0x63F7AB7B - BASE : 0x63F7AB7B - BASE + 256]
        self.cpu, self.call, _, self.stubs, _, _ = vm
        self.observed = observed
        cpu = self.cpu
        cpu.mem_protect(BASE + 4096, 0x80F000, uc.UC_PROT_READ | uc.UC_PROT_EXEC)
        cpu.mem_protect(STATS, 4096, uc.UC_PROT_READ)
        self.initial = cpu.context_save()
        self.imports, self.io, self.loads, self.sites = [], [], [], []

        def external(_cpu, pc, *_):
            self.imports.append(names.get(pc & ~3, pc))

        def device(mu, access, addr, n, value, _):
            if access == uc.UC_MEM_READ:
                value = int.from_bytes(mu.mem_read(addr, n), "little")
            self.io.append((mu.reg_read(a.UC_ARM_REG_PC), access, addr, n, value))

        def load(mu, _access, addr, n, _value, _):
            self.loads.append((mu.reg_read(a.UC_ARM_REG_PC), addr, n))

        def site(mu, pc, *_):
            self.sites.append((pc, tuple(mu.reg_read(a.UC_ARM_REG_R0 + i) for i in range(4))))
            if pc == 0x63B63934 and self.profile is not None:
                self.profile = {
                    addr: bytes(mu.mem_read(addr, len(field))) for addr, field in self.profile.items()
                }

        cpu.hook_add(uc.UC_HOOK_CODE, external, begin=0x01F80000, end=0x01F81FFF)
        for pc in linked.FORCED_KERNEL_RETURNS:
            cpu.hook_add(uc.UC_HOOK_CODE, external, begin=pc, end=pc)
        cpu.hook_add(uc.UC_HOOK_MEM_READ | uc.UC_HOOK_MEM_WRITE, device, begin=0xF0000000, end=0xFFFFFFFF)
        if observed:
            for start, n in ((STATS, 4096), (GRID + 0xB40, 0xB40)):
                cpu.hook_add(uc.UC_HOOK_MEM_READ, load, begin=start, end=start + n - 1)
            for pc in (
                0x63B8CE5C,
                0x63B8BE42,
                0x63BB3B80,
                0x63B63934,
                0x63B65574,
                0x63B64B4C,
                0x63B63B7C,
                0x63B63C2A,
                0x63B5B5CE,
                0x63B5B5DA,
                0x63B59220,
                0x63B5922A,
            ):
                cpu.hook_add(uc.UC_HOOK_CODE, site, begin=pc, end=pc)

    def number(self, addr, n=4):
        return int.from_bytes(self.cpu.mem_read(addr, n), "little")

    def register(self, slot, record, stamp):
        # Caller records only. The original code chooses the ring slot,
        # computes the qualification byte, stores the pointer and advances.
        source = 0x62C10000 + 0x8000 * slot
        raw = bytearray(0x5A00)
        for index, status, delta in record.rows:
            struct.pack_into("<Ii", raw, 0xA0 + 32 * index, status, delta)
        struct.pack_into("<I", raw, 0xA0 + 0x57F8, stamp + record.tag_offset)
        params = bytearray(32)
        params[2:4] = bytes(record.gates)
        self.cpu.mem_write(source, bytes(raw))
        self.cpu.mem_write(source + 0x6000, bytes(params))
        self.call(0x63826125, source, source + 0x6000, max_insns=100_000)
        if self.number(RING) == slot + 1:
            entry = RING + 8 + slot * 0x68
            self.assertEqual(self.number(entry + 0x10), source + 0xA0)
            self.assertEqual(self.number(entry), stamp + record.tag_offset)
            self.assertEqual(self.number(entry + 0x21, 1), int(not all(record.gates)))

    def test_updater_only(self):
        for early in (True, False):
            with self.subTest(early=early):
                self.updater_only(early)
                del self.cpu, self.call

    def updater_only(self, early):
        """Repeat the spatial experiment from the updater and typed inputs alone."""
        from unicorn import arm_const as a

        vm = arm.SummapReplay()
        vm.setUp()
        self.observed = False
        self.cpu, self.call = vm.mu, vm.run_thumb
        cpu = self.cpu
        self.table = bytes(cpu.mem_read(0x63F7AB7B, 256))
        request = vm.prepare(1, 570 if early else 800, 2)
        for index in range(3):
            vm.call(0x63B37978)
            vm.call(0x63B392B0, request + 5)
            self.assertEqual(vm.checks, [(0x63B33DB8, 0), (0x63B37ADA, 0)] if index else [])
            vm.checks.clear()
        self.assertEqual(vm.words(arm.PUBLISHED, 3), (arm.SUM, 0x1E002C, 0x1E002C))

        def segment(start, stop, regs):
            cpu.reg_write(a.UC_ARM_REG_SP, SP)
            for i, value in regs.items():
                cpu.reg_write(a.UC_ARM_REG_R0 + i, value)
            cpu.emu_start(start | 1, stop, count=1_000_000)
            self.assertEqual(cpu.reg_read(a.UC_ARM_REG_PC), stop)
            self.assertEqual(vm.stubs, [])
            return cpu.reg_read(a.UC_ARM_REG_R0)

        # Size discovery precedes the original bulk read. Reversing this
        # dependency returns zero, leaving the coefficient block unpopulated.
        vm.pages.clear()
        self.assertEqual(segment(0x638F0EA4, 0x638F0ECC, {}), 0)
        self.assertEqual(cpu.mem_read(0x6442FD48, 360), bytes(360))
        self.assertEqual(vm.imports, {"rt_down_read": 1, "rt_up_read": 1})
        vm.imports.clear()
        self.assertEqual(segment(0x638F1422, 0x638F1444, {}), 0x23B74)
        self.assertEqual(sum(vm.words(0x6433C950, 169)), 0x23B74)
        self.assertEqual(vm.imports, {"rt_down_read": 256, "rt_up_read": 256})
        vm.imports.clear()
        self.assertEqual(segment(0x638F0EA4, 0x638F0ECC, {}), 169)
        self.assertEqual(vm.imports, {"rt_down_read": 1, "rt_up_read": 1, "memcpy": 169})
        vm.imports.clear()
        preset = BK4PresetState(
            linked.s2d.TestAvcamS2dSevenBinaryTagsAndContracts.preset_raw, DEFAULT_PRESET_SHA256
        )
        for unit, (i, addr, size) in UNITS.items():
            self.assertEqual(
                tuple(self.number(t + 4 * i) for t in (0x64541DF4, 0x64542360, 0x6433C950)),
                (unit, addr, size),
            )
            self.assertEqual(cpu.mem_read(addr, size), preset.read_unit(unit))
        for addr, field in caller_fields(early).items():
            cpu.mem_write(addr, field)
        vm.call(0x63D0C304, RING, expected=RING)
        segment(0x63BAE620, 0x63BAE750, {4: CONTEXT, 5: STATE, 8: GOT})
        self.assertEqual(self.number(CONTEXT + 0xAF7, 1), 113)
        self.assertFalse(vm.imports)
        self.assertFalse(vm.pages)
        tag = self.number(STATE + 0x7F8, 1)
        state = bytes(cpu.mem_read(DATA, GOT - DATA))
        wrong_means, wrong_fields = [], []
        for trial in model.stripes("updater"):
            cpu.mem_write(DATA, state)
            self.register(0, trial.records[0], tag << 8)
            self.assertEqual(self.number(RING), 1)
            cpu.mem_write(PLANE, CELLS.pack(*trial.samples))
            cpu.mem_write(SP + 0x44, struct.pack("<I", GRID))
            segment(0x63BC77DA, 0x63BC77E8, {0: STATE, 4: CONTEXT})
            # Complete meter owner, with the original caller's pointer layout.
            cpu.mem_write(
                SP,
                struct.pack(
                    "<8I", 0x643F05C0, 0x64177A10, METER, 0x643F07BC, CONTEXT, GRID, 0x643EFD94, 0x643F1EF0
                ),
            )
            result = self.call(0x63B63935, STATE, 0x643ECA18, 0x6443FB22, 0x643F0C6C, max_insns=1_000_000)
            self.assertEqual(result, 0x64446C3C)
            self.assertEqual(vm.stubs, [])
            self.assertEqual(vm.imports, {linked.CLOCK: 1})
            self.assertEqual(vm.pages, {0xF3C30000})
            vm.imports.clear()
            vm.pages.clear()
            delta = self.check_grid(trial, tag, early)
            # Competing order, using the same nine cells and the same stock table.
            raw_mean = sum(max(5, x) for x in trial.samples[91:100]) // 9
            alternative = model.log_code((raw_mean >> 1) * 113, self.table)
            wrong_means.append(alternative != self.number(METER + 0x3C4, 2))
            wrong_fields.append(model.correction(alternative, model.weight(9), self.table)[2] != delta)
        for start in (0, 10):
            self.assertEqual(sum(wrong_means[start : start + 10]), 8)
            self.assertEqual(sum(wrong_fields[start : start + 10]), 7)

    def replay(self, trial):
        import unicorn as uc
        from unicorn import arm_const as a

        cpu = self.cpu
        frame = self.frames[trial.role]
        data, stats = frame.data, frame.stats
        startup = bool(frame.endpoints)
        cpu.context_restore(self.initial)
        cpu.mem_write(DATA, data)
        cpu.mem_write(STATS, stats)
        # Keep the linked kernel's thread_info below this stack intact.
        cpu.mem_write(SP - 0x1C00, bytes([0xA7 if self.observed else 0x57]) * 0x1C80)
        for log in (self.imports, self.io, self.loads, self.sites):
            log.clear()
        self.profile = None
        if (
            self.observed
            and trial.label in ("captured", "original")
            and trial.role in ("preview", "boot01")
        ):
            self.profile = caller_fields(startup)
        self.assertEqual(self.number(RING), 0)
        self.assertEqual([self.number(RING + 8 + 0x68 * i) for i in range(8)], [0xFFFFFFFF] * 8)
        stamp = (self.number(STATE + 0x7F8, 1) + int(startup)) << 8
        if startup:
            # Three original calls project the current AF setting into
            # the frame copy. Keep the missing middle call as a control.
            self.assertEqual(self.number(FRAME + 0x484), 4)
            self.call(0x63BE071D, FRAME, max_insns=100_000)
            self.assertEqual(self.number(FRAME + 0x484), 0)
            if trial.label != "stale-flag":
                self.call(0x637B2FB5, 0x6434CA54, FRAME + 0x2D24, max_insns=100_000)
            self.call(0x63D3D7BF, 0x64354FE4, FRAME, max_insns=100_000)
            self.assertEqual(self.number(0x64357D13, 1), int(trial.label == "stale-flag"))
        for slot, rec in enumerate(trial.records):
            self.register(slot, rec, stamp)
        fresh = len({rec.tag_offset for rec in trial.records})
        self.assertEqual(self.number(RING), fresh)
        self.assertEqual(self.imports, [linked.CLOCK] * fresh)
        self.assertEqual(self.io, [(0x6376319E, uc.UC_MEM_READ, 0xF3C300E0, 4, 0)] * fresh)
        if any(trial.samples):
            cpu.mem_write(PLANE, CELLS.pack(*trial.samples))
        if not startup:
            for i, value in enumerate(frame.work):
                cpu.reg_write(a.UC_ARM_REG_R0 + i, value)
        cpu.reg_write(a.UC_ARM_REG_SP, SP)
        cpu.emu_start(0x63B8C7E5 if startup else 0x63B8CE5D, STOP, count=1_000_000)
        self.assertEqual(
            (cpu.reg_read(a.UC_ARM_REG_PC), cpu.reg_read(a.UC_ARM_REG_SP)),
            (STOP, SP - (0xA8 if startup else 0x88)),
        )
        self.assertEqual(self.stubs, [])
        self.assertEqual(self.imports, [linked.CLOCK] * fresh)
        self.assertEqual(len(self.io), fresh)
        self.check_result(trial, frame)
        return hashlib.sha256(cpu.mem_read(DATA, GOT - DATA)).digest()

    def check_result(self, trial, frame):
        data = frame.data
        startup = bool(frame.endpoints)
        recording = trial.role == "recA"
        reduced = bool(trial.records) and not recording
        read = self.cpu.mem_read
        if self.observed:
            reg = dict(self.sites)
            self.assertEqual(len(reg), len(self.sites))
            if self.profile is not None:
                self.assertIn(0x63B63934, reg)
                self.assertEqual(self.profile, caller_fields(startup))
            self.assertEqual(reg[0x63BB3B80][0:2], (0x64565138, 0x643F0F38))
            self.assertEqual(reg[0x63B8CE5C], frame.work)
            self.assertEqual(reg[0x63B8BE42][2:], frame.tags)
            expected = [] if recording else [(0x63BABE12, PLANE + 2 * i, 2) for i in range(model.N)]
            if reduced:
                expected.extend((0x63B6550A, GRID + 0xB40 + 2 * i, 2) for i in range(model.N))
            self.assertEqual(self.loads, expected)
            for first, last, address in (
                (0x63B5B5CE, 0x63B5B5DA, 0x643F09BC),
                (0x63B59220, 0x63B5922A, 0x643F0A3C),
            ):
                self.assertEqual(struct.pack("<8I", *reg[first], *reg[last]), read(address, 32))
        if not startup:
            self.assertEqual(read(OUTPUT, 256), data[OUTPUT - DATA : OUTPUT - DATA + 256])
        if recording:
            self.assertEqual(read(GRID, 0x1680), data[GRID - DATA : GRID - DATA + 0x1680])
            return
        delta = self.check_grid(trial, frame.tags[1], startup)
        if startup:
            for i, row in enumerate(frame.endpoints):
                expected = bytearray(row)
                for off in (4, 28):
                    self.assertEqual(struct.unpack_from("<H", row, off)[0], 0x14DB)
                    struct.pack_into("<H", expected, off, 0x14DB - delta)
                if i == 0 and trial.label == "stale-flag":
                    self.assertEqual(expected[13], 0x13)
                    expected[13] = 0x14
                self.assertEqual(read(OUTPUT + 0x60 + i * 0x80, 32), expected)
        elif not reduced:
            self.assertEqual(read(METER + 0x130, 40), data[METER + 0x130 - DATA : METER + 0x158 - DATA])

    def check_grid(self, trial, tag, startup=False):
        read = self.cpu.mem_read
        raw = tuple(max(5, x) for x in trial.samples)
        logs = tuple(model.log_code((x >> 1) * 113, self.table) for x in raw)
        self.assertEqual(read(GRID, CELLS.size), CELLS.pack(*raw))
        self.assertEqual(read(GRID + 0xB40, CELLS.size), CELLS.pack(*logs))
        self.assertEqual(read(0x64446C3C, CELLS.size), CELLS.pack(*raw))
        if not trial.records:
            return 0
        first = trial.records[0]
        selected = model.mask(first)
        self.assertEqual(read(MASK, 180), model.bitmap(selected))
        n = len(selected)
        total = sum(logs[i] for i in selected)
        mean = total // n if n else 0
        other = (sum(logs) - total) // (model.N - n)
        gain = model.weight(n) if all(first.gates) else 0
        self.assertEqual(
            tuple(self.number(METER + i, 2) for i in (0x3BE, 0x3C0, 0x3C4, 0x3C6, 0x3D8)),
            (n, model.N - n, mean, other, gain),
        )
        self.assertEqual(self.number(0x643D3C14), tag << 8)
        self.assertEqual(self.number(METER + 0x3BC, 2), 18)
        self.assertEqual(self.number(METER + 0x132, 2), self.number(METER + 0x38, 2) - 0x800)
        adjustments = (0x232, 0x234, 0x236, 0x23E, 0x242, 0x244, 0x248, 0x24A)
        self.assertEqual([self.number(METER + i, 2) for i in adjustments], [0] * 8)
        decision = model.correction(mean, gain, self.table)
        self.assertEqual(
            tuple(struct.unpack("<h", read(METER + i, 2))[0] for i in (0x3D4, 0x3A2, 0x3A4, 0x3A8)),
            decision,
        )
        _, a, b, c = decision
        primary, second, third = (0x3DDB, 0x32F3, 0x374A) if startup else (0x3AE8, 0x3091, 0x34E8)
        queries = (primary - b, second, third - c, third - a)
        self.assertEqual(tuple(self.number(METER + i, 2) for i in (0x13E, 0x142, 0x144, 0x14A)), queries)
        if self.observed:
            reg = dict(self.sites)
            self.assertEqual(reg[0x63B65574][0], total)
            self.assertEqual(0x63B64B4C in reg, bool(n))
            self.assertEqual(
                (reg[0x63B63B7C][3] & 65535, reg[0x63B63C2A][3] & 65535), (queries[0], queries[2])
            )

        return b

    @unittest.skipUnless(G3, "also set PRISM_SUMMAP_G3")
    def test_registered_points_and_negative_controls(self):
        self.load_inputs()
        receipt = self.paired([*model.trials(), *model.stripes("preview")])
        self.assertEqual(receipt, "e3febf4eaaed20a7cb12f407c09c3f51b773e55905e238b98adc91620655338d")

    @unittest.skipUnless(STARTUP, "also set PRISM_SUMMAP_STARTUP")
    def test_startup_spatial_controls(self):
        self.frames = {role: self.startup(role) for role in BOOTS}
        receipt = self.paired([t for role in BOOTS for t in model.startup_trials(role)])
        self.assertEqual(receipt, "26689a631130de0a50b247bdf435d54968c67b6de0cbb3b154676eea62904b4f")

    def paired(self, cases):
        """One VM per observer profile. Reverse order and change the stack fill on the second."""
        receipts = {}
        for observed in (True, False):
            self.build(observed)
            for t in cases if observed else reversed(cases):
                with self.subTest(role=t.role, case=t.label, observed=observed):
                    digest = self.replay(t)
                    if observed:
                        receipts[t.role, t.label] = digest
                    else:
                        self.assertEqual(digest, receipts[t.role, t.label])
            del self.cpu, self.call, self.initial
        self.assertEqual(len(receipts), len(cases))
        return hashlib.sha256(b"".join(receipts.values())).hexdigest()

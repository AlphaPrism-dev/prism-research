"""E1600017. IDT exposure timing on stock ILCE-6400 code in the Python Unicorn harness.

Default checks use constructed numbers. The updater and paired saved-state
tests are opt-in. See the evidence for the pinned E1300021 Python dependency.
"""

from __future__ import annotations

import hashlib
import importlib.util
import os
import struct
import unittest
from collections import Counter
from dataclasses import replace
from pathlib import Path

from tests import idt_summap_meter as grid
from tests import idt_summap_timing as model
from tests import test_idtdmm_sum_meter as meter


class TimingModel(unittest.TestCase):
    def test_histogram_and_single_step(self):
        for v in (42, 334, 420, 484, 528):
            low, high = (model.swap(v, side) for side in (False, True))
            self.assertEqual(low.records, high.records)
            self.assertEqual(grid.mask(low.records[0]), set(range(91, 100)))
            self.assertEqual(Counter(low.samples), Counter(high.samples))
            self.assertEqual(
                [
                    (i, b - a)
                    for i, (a, b) in enumerate(zip(low.samples, high.samples, strict=True))
                    if a != b
                ],
                [(99, 1), (143, -1)],
            )
        with self.assertRaises(ValueError):
            model.swap(0, False)

    def test_signed_step_and_rounding(self):
        self.assertEqual(model.adjustment(3719, 3415), (-81, -40, 0, -12))
        self.assertEqual(model.adjustment(3720, 3415), (-82, -41, 0, -13))
        self.assertEqual(model.adjustment(2863, 3300), (117, 58, 1, 21))
        self.assertEqual(model.adjustment(3415, 3415), (0, 0, 0, 0))
        self.assertEqual(
            [model.rounded(model.count(x)) for x in (0x1452, 0x1453, 0x14E7, 0x14E8)], [4, 4, 4, 2]
        )

    def test_timing_boundaries(self):
        self.assertEqual(model.timing(8_819_091, 4), model.Timing(2, 908, 1, 32303, 0x7E2F))
        self.assertEqual(model.timing(8_653_442, 4), model.Timing(2, 946, 1, 32957, 0x80BD))
        self.assertEqual([model.avoid(x) for x in (0, 235, 236, 237)], [236, 236, 236, 237])
        for end in (0x2179, 0x8342, 0xA3CF):
            self.assertEqual([model.avoid(end - i) for i in (407, 406, 1, 0)], [end - 407, end, end, end])
        with self.assertRaises(ValueError):
            model.timing(2 * model.PERIOD, 2)
        with self.assertRaises(ValueError):
            model.count(0x13E7)


@unittest.skipUnless(meter.arm.UPDATER, "set PRISM_SUMMAP_UPDATER for stock Thumb arithmetic")
class StockTiming(unittest.TestCase):
    def test_code_to_packed_field(self):
        """Independent calls with descriptor fields checked again in the two-frame experiment."""
        x = meter.MeterReplay()
        x.frames = {}
        x.build(False)
        cpu, call = x.cpu, x.call
        desc, out = 0x62C10000, 0x62C11000
        # The addresses are caller scratch in the existing seven-binary harness.
        for off, width, value in (
            (0, 4, 0x1C94),
            (4, 4, model.PITCH),
            (8, 4, 0x144),
            (0x10, 2, model.LAST),
            (0x14, 2, model.FLOOR),
            (0x16, 1, 1),
            (0x24, 4, model.PERIOD),
        ):
            cpu.mem_write(desc + off, value.to_bytes(width, "little"))
        self.assertEqual((x.number(0x6441CA69, 1), x.number(0x6441CA94, 1)), (0, 0))
        self.assertEqual(tuple(x.number(0x63E6AC30 + 6 * i, 2) for i in range(4)), model.THRESHOLDS)
        table = bytes(cpu.mem_read(0x64590384, 1024))
        for code in range(0x13E8, 0x14E9):
            value = model.elapsed(code, table)
            self.assertEqual(call(0x63B4CFE9, code, 0x15E8, model.PERIOD, max_insns=256), value)
            expected = model.timing(value, 4)
            cpu.mem_write(out, b"\x91" * 8)
            call(0x63B77295, value, desc, out, out + 4, max_insns=512)
            self.assertEqual((x.number(out), x.number(out + 4)), (expected.whole, expected.line))
            phase = call(0x63B75E29, 3, x.number(out), 1, max_insns=128)
            self.assertEqual(phase, expected.phase)
            cpu.mem_write(out + 0x2C, struct.pack("<I2H", x.number(out + 4), 0, phase))
            call(0x63DB8A49, desc, out, max_insns=256)
            self.assertEqual(x.number(0x642FD83C, 2), expected.packed, hex(code))
        self.assertEqual((x.stubs, x.imports, x.io), ([], [], []))


def verify_harness():
    """Only import the companion EC test harness when its complete module set matches."""
    names = (
        "events kernel next_frame next_machine ports selection startup startup_log startup_machine witness"
    )
    files = [f"_avcam_ec_{stem}" for stem in names.split()] + ["avcam_ec_counts"]
    digest = hashlib.sha256()
    for module in files:
        spec = importlib.util.find_spec(f"tools.research.{module}")
        if spec is None or not spec.origin:
            raise RuntimeError(f"Missing E1300021 {module}. Set PYTHONPATH as described in E1600017.")
        path = Path(spec.origin)
        digest.update(path.name.encode() + b"\0" + hashlib.sha256(path.read_bytes()).digest())
    if digest.hexdigest() != "468fd0ede9db435b91c8b553404f40d65670759f06762d44fb62b735a758e4eb":
        raise ValueError("Unexpected E1300021 harness. Supply the revision in E1600017.")


@unittest.skipUnless(
    os.environ.get("PRISM_SUMMAP_POST") == "1", "set PRISM_SUMMAP_POST=1 for the E1600017 inputs"
)
class LinkedTiming(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not (meter.arm.UPDATER and meter.STARTUP and meter.G3 and meter.traces.RUNS):
            raise RuntimeError("Set the four E1600015 input paths as described in E1600017.")
        verify_harness()
        from tests import idt_summap_post

        cls.post = idt_summap_post

    def execute(self, run, role, trial, commands=(), **options):
        case = self.post.source(run, role)
        result = self.post.run(case, trial, commands, **options)
        # Compare full ORIL data, register transfers and instruction counts
        # without the extra register probes. No path is resumed after a fault.
        observed = self.post.run(case, trial, commands, observed=True, **options)
        self.assertEqual(observed, result)
        return result

    def test_archived_intervals(self):
        empty = grid.Trial("captured", (0,) * grid.N, ())
        for run in (1, 2, 3):
            for frame in (98, 110, 114):
                role = f"l{frame - (4 if run == 3 else 0):03}"
                with self.subTest(run=run, role=role):
                    self.execute(run, role, empty, baseline=True)
        for run, role in (("g3", "previewB"), ("g2", "preview"), ("g2", "previewB")):
            with self.subTest(run=run, role=role):
                self.execute(run, role, empty, baseline=True)

    def compare_pair(self, run, role, value, commands, offsets, **options):
        if value:
            trials = [model.swap(value, high) for high in (False, True)]
        else:
            trials = list(grid.stripes("startup"))[10::9]
        left, right = [self.execute(run, role, trial, commands, **options) for trial in trials]
        self.assertEqual(left.ports, right.ports)
        for x, y in zip(left.frames, right.frames, strict=True):
            self.assertEqual((x.pair, x.slot, x.gate), (y.pair, y.slot, y.gate))
            # Offsets in the concatenation of the two independently written records.
            diff = tuple(
                i
                for i, (a, b) in enumerate(zip(b"".join(x.records), b"".join(y.records), strict=True))
                if a != b
            )
            self.assertEqual(diff, offsets)
        return left, right

    def test_startup_spatial_effect_and_scene(self):
        for run, role in ((1, "l098"), (2, "l098"), (3, "l094")):
            with self.subTest(run=run):
                pair = self.compare_pair(run, role, 0, (), (4, 28, 36, 60), third=True)
                self.assertEqual([x.frames[0].codes[0] for x in pair], [0x14DC, 0x14E3])
                self.assertEqual([x.frames[0].selected for x in pair], [0x14E8] * 2)
                self.assertEqual([x.frames[1].packed for x in pair], [0x7E2F, 0x80BD])
                self.assertEqual([x.successor for x in pair], [(4, 4, 4)] * 2)
        # A documented scene request between jobs separates the alternate
        # record from the held main entry without changing either tag.
        for run, role in ((1, "l098"), (3, "l094")):
            with self.subTest(scene=2, run=run):
                left, right = [
                    self.execute(run, role, t, late_commands=((0x401D, (2, 0, 0)),), third=True)
                    for t in list(grid.stripes("startup"))[10::9]
                ]
                for result in (left, right):
                    a, b = result.frames
                    self.assertEqual((a.pair[1], b.pair[0], b.pair[1]), (a.pair[1],) * 3)
                    self.assertEqual((b.codes[0], b.codes[2], b.outputs[2]), (a.codes[0], 0x15E8, 1))
                    self.assertEqual((b.counts, result.successor), ((4, 4, 4), (4, 4, 2)))
                self.assertEqual([x.frames[1].packed for x in (left, right)], [0x7E2F, 0x80BD])

    def test_one_unit_pending_boundary(self):
        for run in (1, 2, 3):
            role = "l106" if run == 3 else "l110"
            for value, step in ((420, 0), (334, -1), (528, 1)):
                with self.subTest(run=run, step=step):
                    commands = model.MANUAL + (model.bias(step) if step else ())
                    a, b = self.compare_pair(run, role, value, commands, (12, 20, 52))
                    self.assertEqual([x.frames[0].queries[2] for x in (a, b)], [0x3DE7, 0x3DE8])
                    self.assertEqual([x.frames[0].codes[1] for x in (a, b)], [0x14E7, 0x14E8])
                    self.assertEqual([x.frames[0].outputs[3] for x in (a, b)], [3, 2])
                    self.assertEqual([x.frames[0].counts for x in (a, b)], [(4, 4, 4)] * 2)
                    self.assertEqual([x.frames[1].counts for x in (a, b)], [(4, 4, 4), (4, 2, 4)])
                    self.assertEqual([x.frames[1].packed for x in (a, b)], [0x7DD9] * 2)

    def test_pending_boundary_controls(self):
        for commands, expected in (
            ((), 4),
            (model.MANUAL + model.METER, 4),
            (model.MANUAL + model.bias(1), 4),
            (model.MANUAL + model.bias(-1), 2),
        ):
            with self.subTest(commands=commands):
                pair = self.compare_pair(1, "l110", 420, commands, ())
                self.assertEqual([x.frames[1].counts[1] for x in pair], [expected] * 2)
        for side in (False, True):
            no_points = replace(model.swap(420, side), records=())
            inactive = self.execute(1, "l110", no_points, model.MANUAL)
            self.assertEqual(inactive.frames[1].counts, (4, 4, 4))
        late = self.compare_pair(1, "l110", 420, model.MANUAL, (12, 20, 52), late_commands=model.METER)
        self.assertEqual([x.frames[1].counts[1] for x in late], [4, 2])
        for run, role in ((1, "l114"), (2, "l114"), (3, "l110")):
            with self.subTest(run=run):
                pair = self.compare_pair(run, role, 42, model.MANUAL, (12, 20, 52))
                self.assertEqual([x.frames[0].codes[1] for x in pair], [0x1452, 0x1453])
                self.assertEqual([x.frames[0].outputs[3] for x in pair], [4, 3])
                self.assertEqual([x.frames[1].counts for x in pair], [(4, 4, 4)] * 2)

    def test_manual_preview(self):
        for run, role in (("g3", "previewB"), ("g2", "preview"), ("g2", "previewB")):
            for commands in ((), model.MANUAL):
                with self.subTest(run=run, role=role, commands=commands):
                    pair = self.compare_pair(run, role, 484, commands, (4, 28, 36, 60) if commands else ())
                    self.assertEqual(
                        [x.frames[0].queries[0] for x in pair],
                        [0x3CE8, 0x3CE9] if commands else [0x3AED] * 2,
                    )
                    self.assertEqual(
                        [x.frames[1].packed for x in pair], [0xEC, 0xF0] if commands else [0xEC] * 2
                    )
                    self.assertEqual([x.frames[1].counts for x in pair], [(4, 4, 4)] * 2)

    def test_unmeasured_inputs_and_omissions(self):
        c = self.post.source(1, "l110")
        t = model.swap(420, True)
        with self.assertRaises(self.post.stock.ReplayBoundary) as fault:
            self.post.run(c, t, model.MANUAL, fresh_flags=True)
        self.assertEqual(
            tuple(fault.exception.receipt[k] for k in ("pc", "address", "size")), (0x606A3320, 24, 4)
        )
        with self.assertRaisesRegex(ValueError, "uninitialized DMM read 0x767a1e10/4"):
            self.post.run(c, t, model.MANUAL, marker=0)
        for run, role, v in ((1, "l110", 420), ("g2", "preview", 484)):
            sample = self.post.source(run, role)
            for high in (False, True):
                trial = model.swap(v, high)
                normal = self.post.run(sample, trial, model.MANUAL)
                for fill in (0x51, 0xAE):
                    other = self.post.run(sample, trial, model.MANUAL, marker=0, side_fill=fill)
                    self.assertEqual(normal.frames, other.frames)
                    self.assertNotEqual(normal.ports, other.ports)
        for role in ("preview", "previewB"):
            with self.assertRaisesRegex(ValueError, "update then equal-tag hold"):
                self.post.run(
                    self.post.source("g2", role), model.swap(484, True), model.MANUAL, omit_prior=True
                )

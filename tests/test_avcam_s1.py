"""Hermetic controls for E1300020. No firmware, camera, QEMU or retained data."""

from __future__ import annotations

import csv
import json
import os
import unittest
from collections import Counter
from hashlib import sha256
from pathlib import Path
from struct import pack
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from project_paths import PROJECT_ROOT
from tools.research import _avcam_mode_kernel as kernel
from tools.research import _avcam_mode_s1 as replay
from tools.research import _avcam_mode_s1_frame as frame
from tools.research import avcam_mode_sequencer as modes
from tools.research import qemu_s1_capture as capture


class PublicReceipts(unittest.TestCase):
    def check_receipts(self, name, size):
        path = PROJECT_ROOT / "docs/evidence/avcam" / name
        with path.open(encoding="ascii", newline="") as stream:
            rows = list(csv.DictReader(stream))
        self.assertEqual(len({r["capture_sha256"] for r in rows}), size)
        self.assertEqual(len(rows), size)
        runs = Counter()
        pulses = Counter()
        total = idle = low = compares = distinguishing = 0
        for row in rows:
            profile, role = row["profile"], row["role"]
            runs[profile, role] += 1
            if profile == "plain":
                self.assertFalse(any(row[k] for k in ("trace_sha256", "complete", "triple_442")))
                continue
            self.assertEqual(row["profile_sha256"], capture.PROFILES[profile])

            def numbers(key, record=row):
                return list(map(int, record[key].split()))

            preview, half, held = numbers("cs_counts")
            finder = numbers("finder_cs_counts")
            self.assertEqual(len(numbers("trace_cuts")), 17)
            count = int(row["complete"])
            self.assertEqual(count, preview + half + held)
            self.assertEqual(int(row["rate_reads"]), preview + held - finder[0] - finder[2])
            widths = numbers("widths_111")
            self.assertEqual(len(widths), 4 if role == "press" else 0)
            self.assertEqual(half, sum(widths))
            self.assertEqual(half - len(widths), int(row["extra_before_read"]))
            self.assertEqual(int(row["triple_442"]), half + len(widths))
            self.assertEqual(numbers("lag_errors"), [2 * len(widths), 0, 2 * len(widths)])
            # A pulse lasts width + 1 intervals. Its first zero occurs at
            # offset phase, and a copied 2 permits another zero two ticks later.
            opens = [
                len(range(phase, width + 1, 2))
                for phase, width in zip(numbers("start_phases"), widths, strict=True)
            ]
            self.assertEqual(numbers("open_per_pulse"), opens)
            self.assertEqual(int(row["now_two"]), 2 * sum(opens))
            self.assertEqual(int(row["now_changes"]), 2 * sum(n != 0 for n in opens))
            if profile == "compare":
                self.assertEqual(row["svd_compares"], row["latch_open"])
                self.assertEqual(int(row["svd_1"]), sum(opens))
                self.assertEqual(row["predict_now_errors"], row["now_changes"])
                compares += int(row["svd_compares"])
                distinguishing += int(row["predict_now_errors"])
            else:
                self.assertFalse(row["svd_compares"])
            pulses.update(opens)
            total += count
            idle += count if role == "idle" else 0
            low += int(row["triple_442"])
        return runs, pulses, (total, idle, low, compares, distinguishing)

    def test_phase_and_width_predict_the_observed_gate_counts(self):
        runs, pulses, totals = self.check_receipts("1300020-s1-runs.csv", 14)
        for profile in capture.PROFILES:
            self.assertEqual((runs[profile, "press"], runs[profile, "idle"]), (1 if profile == "plain" else 2, 1))
        self.assertEqual(totals, (10149, 3551, 73, 637, 8))
        self.assertEqual(pulses, Counter({0: 12, 1: 18, 2: 2}))

    def test_same_predictions_on_the_later_press_and_idle_pair(self):
        runs, pulses, totals = self.check_receipts("1300020-s1-holdout.csv", 2)
        self.assertEqual(runs, Counter({("compare", "press"): 1, ("compare", "idle"): 1}))
        self.assertEqual(totals, (1723, 886, 8, 432, 6))
        self.assertEqual(pulses, Counter({0: 1, 1: 3}))


class Decisions(unittest.TestCase):
    def test_record_controls_change_one_scalar_in_one_bank(self):
        for index in (3, 4, 5):
            values = frame.record_codes(index, None)
            baseline = frame.records(values)
            self.assertEqual(len(baseline), 64)
            self.assertEqual(values.count(frame.HIGH), 1 + int(index == 4))
            self.assertEqual(values[5], frame.HIGH)
            for i in range(8):
                edited = frame.records(frame.record_codes(index, i))
                self.assertEqual([j for j, (a, b) in enumerate(zip(baseline, edited)) if a != b], [8 * i + 5])

    def test_history_includes_independent_quiet_preview_operands(self):
        fields = frame.history_fields()
        self.assertEqual(fields[frame.BANK + 0x200], frame.records([frame.LOW] * 4))
        self.assertEqual(fields[frame.BANK + 0x280], frame.records([frame.LOW, frame.HIGH, frame.LOW, frame.LOW]))
        self.assertEqual(fields[frame.FLAG + 8], b"\0")
        self.assertEqual(fields[frame.A], pack("<H", 0x302))
        self.assertNotIn(frame.A + 0x14, fields)
        self.assertNotIn(frame.A + 0x20, fields)

    def test_strict_age_and_timeout(self):
        for age in range(1, 33):
            self.assertEqual(frame.age_result(age, 4, 1, 0), int(age > 12))
            self.assertEqual(frame.age_result(age, 4, 1, 1), int(age > 30))
            self.assertEqual(frame.age_result(age, 4, 0, 0), int(age > 30))
            self.assertEqual(frame.age_result(age, 0, 1, 0), int(age > 3))

    def test_response_slot_two_is_selected_for_all_three_scripts(self):
        for mask in (0x26, 0x27, 0xF):
            step = modes.Step(1, mask, modes.INITIAL)
            wrong = list(step.targets)
            wrong[2] ^= 1
            self.assertEqual(modes.pending(step, tuple(wrong)), (2,))
            wrong[0] ^= 1
            self.assertEqual(modes.pending(step, tuple(wrong)), (0, 2) if mask != 0x26 else (2,))

    def test_unassigned_slot_survives_switch(self):
        g = Mock()
        script = 0x63E80000
        route = modes.Route(2, 0x3012, 1, 0x11, 0x63E8200C, 25, 0x26)
        g.kernel.words.return_value = [2, 0x11, script, 3]
        g.word.side_effect = [route.path, 0x111, 0x303]
        g.read.side_effect = [pack("<3H", 0x111, 0x303, 0x8026)] * 2 + [bytes(12)] * 2
        previous = list(modes.INITIAL)
        previous[11] = 0xC02
        with patch.object(modes, "check_step") as verify:
            step = replay.selected_step(g, tuple(previous), route, script)
        verify.assert_called_once_with(g, script, 3, step)
        self.assertEqual((step.targets[0], step.targets[2], step.targets[11]), (0x111, 0x303, 0xC02))

    def test_key_notice_and_internal_message_have_distinct_fields(self):
        guest = Mock()
        block = kernel.stock.POOL + 8
        guest.word.return_value = 0x3015
        for queue, off in ((replay.KEY, 2), (replay.OUTER, 2), (replay.INNER, 4), (replay.NOTICE, 0)):
            replay.message(guest, queue, block)
            self.assertEqual(guest.word.call_args.args[0], block + off)
        for queue, pointer in (
            (replay.KEY, block - 9),
            (replay.OUTER, kernel.stock.POOL + kernel.stock.POOL_SIZE),
            (0, block),
        ):
            with self.assertRaises(ValueError):
                replay.message(guest, queue, pointer)

    def test_fixture_table_cannot_seed_new_frame_words_or_replies(self):
        spans = [(address, width) for fields, width in ((frame.WORDS, 4), (frame.BYTES, 1)) for address in fields]
        for address, width in spans:
            self.assertTrue(0x64046000 <= address < address + width <= kernel.GOT)
            for target, n in [
                (kernel.STATE, 124),
                (kernel.FLAGS, 3),
                (kernel.FRAME, 24),
                (frame.A, 36),
                (kernel.FRAME + 0x1018, 12),
                (kernel.FRAME + 0xA44, 16),
                (kernel.FRAME + 0xED0, 4),
                (kernel.TABLE, 16 * kernel.TABLE_COUNT),
            ]:
                self.assertTrue(address + width <= target or target + n <= address)

    def test_extra_imports_cannot_rebind_existing_providers(self):
        with self.assertRaisesRegex(ValueError, "replace"):
            kernel.check_imports(b"", additional={0x1B0: "unrelated"})
        self.assertEqual(replay.IMPORTS[0x1BC], "liro_osal_rcv_msg_tmo")
        self.assertFalse(set(replay.IMPORTS) & set(kernel.SERVICES))


class CaptureInputs(unittest.TestCase):
    def setUp(self):
        root = kernel.PROJECT_ROOT / "artifacts/tests"
        root.mkdir(exist_ok=True, parents=True)
        self.tmp = TemporaryDirectory(dir=root)
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def test_probe_limits_and_shared_sites(self):
        tags = []
        for role, expected in (("contact", 45), ("response", 52), ("records", 58), ("compare", 51)):
            parts = capture.observer(self.root, role).split(",")
            probes = [p.split(":")[0][6:] for p in parts if p.startswith("probe=")]
            reads = [p for p in parts if p.startswith("deref=")]
            self.assertEqual((len(probes), len(set(probes)), len(reads)), (64, 64, expected))
            self.assertTrue(all(s.split(":")[0][6:] in probes for s in reads))
            self.assertTrue(all(0 < int(s.split(":")[-1]) <= 256 for s in reads))
            self.assertIn("ring=0", parts)
            self.assertIn("max_events=190000", parts)
            tags.append(set(probes))
        self.assertEqual(len(tags[0] & tags[1]), 47)
        self.assertTrue({"irq", "irq2", "request", "matched", "F", "converted"} <= tags[0] & tags[1])
        self.assertIn("send", tags[0] - tags[1])
        self.assertIn("hsRead", tags[1] - tags[0])
        self.assertIn("selectEight", tags[2] - tags[0])
        self.assertIn("compare", tags[3] - tags[0])
        self.assertEqual(len(set.intersection(*tags)), 47)

    def test_changed_profile_stops_before_plugin(self):
        file = self.root / "probes.tsv"
        file.write_text("test\t0x0\n")
        with patch.object(capture, "PROFILE", file), self.assertRaisesRegex(ValueError, "probe profile"):
            capture.observer(self.root)

    def test_stimulus_and_omission_have_equal_waits(self):
        def collect(press):
            cmd = Mock()
            with patch.object(capture.time, "sleep") as pause:
                result = [capture.stimulate(cmd, token, press) for token in capture.ROUTE]
            keys = [c.kwargs["events"][0]["data"]["key"]["data"] for c in cmd.call_args_list]
            self.assertTrue(all(c.args == ("input-send-event",) for c in cmd.call_args_list))
            return result, keys, pause.call_args_list

        trial, keys, waits = collect(True)
        idle, other, control_waits = collect(False)
        self.assertEqual(waits, control_waits)
        self.assertEqual(keys.count("s"), 8)
        self.assertEqual(other, ["e"] * 4)
        self.assertEqual([i for i, e in enumerate(trial) if e == ["s+"]], [2, 6, 10, 14])
        self.assertEqual([i for i, e in enumerate(trial) if e == ["s-"]], [4, 8, 12, 15])
        self.assertEqual([i for i, e in enumerate(idle) if e], [9, 13])

    def test_no_inherited_guest_or_storage_overrides(self):
        hostile = {
            name: "bad"
            for name in (
                "KERNEL",
                "INITRD",
                "LOADVM",
                "PERSIST_EMMC_OVERLAY",
                "AVCAM",
                "GATE_FORCE_PROBE",
                "ENTRY_FORCE_PROBE",
                "SETTING_FILES",
                "PP_UNLOCK",
            )
        }
        with patch.dict(os.environ, hostile | {"QEMU_EXTRA": "-net user", "LIVEVIEW_SOURCE": "bad"}):
            env = capture.environment(self.root, self.root, self.root, Path("/tmp/p"), "plain")
        self.assertFalse(set(env) & set(hostile))
        self.assertEqual(env["LIVEVIEW_SOURCE"], "bars")
        self.assertEqual(env["EMOUNT_LENS"], "none")
        self.assertEqual(env["SHUTTER_EDGE_IRQ"], "1")
        self.assertEqual(
            env["QEMU_EXTRA"],
            "-icount shift=0,sleep=on -qmp unix:/tmp/p,server=on,wait=off "
            "-net none -global cxd90045-campig.iif1-model=on",
        )
        self.assertEqual(env["RUN_DIR"], str(self.root / "qemu-run"))

    def test_fresh_overlay_and_argument_validation_precede_launch(self):
        with patch.object(capture.tcg, "build_plugin") as build:
            with self.assertRaisesRegex(ValueError, "Already exists"):
                capture.ensure_ready(Path("tree"), Path("input"), Path("image"), Path("."), True)
            with self.assertRaisesRegex(ValueError, "Unsafe"):
                capture.ensure_ready(Path("tree"), Path("data"), Path("image"), Path("dir,extra"), True)
            with self.assertRaisesRegex(ValueError, "socket"):
                capture.environment(self.root, self.root, self.root, Path("bad path"), "plain")
            build.assert_not_called()

    def test_manifest_digest_does_not_replace_payload_check(self):
        path = self.root / "manifest.json"
        path.write_text(json.dumps({"outputs": [{"path": "sample", "sha256": sha256(b"good").hexdigest()}]}))
        (self.root / "sample").write_bytes(b"bad")
        with patch.object(capture, "MANIFEST", sha256(path.read_bytes()).hexdigest()):
            with self.assertRaisesRegex(ValueError, "sample"):
                capture.boot_inputs(self.root)
            (self.root / "sample").write_bytes(b"good")
            capture.boot_inputs(self.root)
            (self.root / "boot-manifest.json").touch()
            with self.assertRaisesRegex(ValueError, "packaged"):
                capture.boot_inputs(self.root)

    def test_failed_pause_or_short_read_never_yields_a_cut(self):
        def command(name, **kwargs):
            if name == "query-status":
                return {"running": False}
            if name == "pmemsave":
                Path(kwargs["filename"]).write_bytes(b"x")

        cmd = Mock(side_effect=command)
        with self.assertRaisesRegex(ValueError, "Short QMP"):
            capture.sample(cmd, self.root, 1, False, b"")
        self.assertEqual(cmd.call_args.args, ("cont",))
        cmd = Mock(return_value={"running": True})
        with self.assertRaisesRegex(ValueError, "pause"):
            capture.sample(cmd, self.root, 1, False, b"")
        self.assertEqual(cmd.call_args.args, ("cont",))

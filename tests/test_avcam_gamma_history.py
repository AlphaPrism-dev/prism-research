"""Hermetic EC history and publication checks with synthetic data and short Thumb fixtures."""

from __future__ import annotations

import contextlib
from hashlib import sha256
import io
import json
from pathlib import Path
import struct
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from project_paths import PROJECT_ROOT
from tools.research import _avcam_gamma_qemu as saved
from tools.research import avcam_gamma_history as history
from tools.research import avcam_gamma_replay as ec
from tools.research._avcam_gamma_vm import (
    BSS, CALLBACK, FRAME, PRIVATE, RETURN, TEXT, Machine, pages,
)


class SavedInputs(unittest.TestCase):
    def test_pins_match_the_archived_record(self):
        record = PROJECT_ROOT / "docs/evidence/8146-dfeout-resource-mask-lifetime.md"
        text = record.read_text(encoding="utf-8")
        self.assertEqual(list(saved.PINS), ["preview60", "rec60a", "rec60b"])
        self.assertEqual(len(set(saved.PINS.values())), 3)
        for pin in saved.PINS.values():
            self.assertIn(pin, text)

    def test_snapshot_identity_is_role_specific_and_immutable(self):
        data = bytes(range(16))
        pins = {"a": sha256(data).hexdigest(), "b": sha256(data[::-1]).hexdigest()}
        with patch.object(saved, "PINS", pins), patch.object(saved, "SIZE", len(data)):
            for name, value, reason in (
                ("unknown", data, "Unknown"), ("a", bytearray(data), "immutable"),
                ("a", data[:-1], "length"), ("b", data, "SHA-256"),
                ("a", data[:-1] + b"\x00", "SHA-256"),
            ):
                with self.subTest(name=name, reason=reason), self.assertRaisesRegex(ValueError, reason):
                    saved.Capture(name, value)
            sample = saved.Capture("a", data)
            self.assertEqual(sample.get(ec.ORIL_BASE + 14, 2), 0x0F0E)
            for off, size in ((-1, 1), (12, 0), (15, 2), (16, 1)):
                with self.assertRaisesRegex(ValueError, "Outside"):
                    sample.read(ec.ORIL_BASE + off, size)

    def test_missing_and_short_capture_stop_before_replay(self):
        root = PROJECT_ROOT / "artifacts/tests"
        root.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=root) as tmp, patch.object(ec, "ensure_ready", return_value=b""):
            folder = Path(tmp)
            for reason in ("Missing E8146", "file size"):
                stdout, stderr = io.StringIO(), io.StringIO()
                with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                    self.assertEqual(history.main(["constructed", tmp]), 1)
                self.assertEqual(stdout.getvalue(), "")
                self.assertIn(reason, stderr.getvalue())
                (folder / "preview60.bin").write_bytes(b"fixture")

    def test_target_is_comparison_only_and_interval_uses_two_fields(self):
        class Observation:
            name = "rec60b"

            @staticmethod
            def get(address, size=1):
                return {(saved.TAG, 1): 156, (saved.JOBS, 2): 855}[address, size]

        last = Observation()
        with self.assertRaisesRegex(ValueError, "comparison-only"):
            history.load_inputs(None, last)
        with self.assertRaisesRegex(ValueError, "comparison-only"):
            history.load_inputs(None, SimpleNamespace(name="rec60a"), prior=last)
        first = SimpleNamespace(get=lambda a, n=1: {(saved.TAG, 1): 87, (saved.JOBS, 2): 717}[a, n])
        self.assertEqual(history.interval(first, last), (138, 69))
        with self.assertRaisesRegex(ValueError, "interval"):
            history.interval(last, first)

    def test_cross_mode_seed_uses_only_the_earlier_filter_state(self):
        requests = []

        def read(role, address, size=1):
            requests.append((role, address, size))
            return bytes(size)

        def get(role, address, size=1):
            read(role, address, size)
            if address == ec.SECOND + 2:
                return 0x308
            if address in (0x643AE684 + 0x1E4, 0x643AF874 + 0x1E4):
                return 1024
            return int(address in (ec.SAVED + 0x140, ec.SNAPSHOT + 0x140, ec.SECOND + 0x140))

        def source(role):
            return SimpleNamespace(name=role, read=lambda *args: read(role, *args),
                                   get=lambda *args: get(role, *args))

        def record_only(*args):
            pass

        vm = SimpleNamespace(seed=record_only, put=record_only, run=record_only)
        history.load_inputs(vm, source("rec60a"), prior=source("preview60"))
        prior = [(a, n) for name, a, n in requests if name == "preview60"]
        self.assertCountEqual(prior, [(saved.RETAINED + 4, 32), (saved.RETAINED + 44, 32),
                                      (saved.ANCHORS, 40), (saved.TAG, 1), (saved.LAST, 1)])
        for name, a, n in requests:
            if name == "rec60a":
                self.assertFalse(a < saved.RETAINED + 80 and saved.ANCHORS < a + n)

    def test_field_list_excludes_packets_positions_code_and_pointers(self):
        forbidden = (
            (ec.OBJECT, 0xD4), (ec.WORK, ec.WORK_SIZE), (ec.SHADOW, ec.WORK_SIZE),
            (ec.BANKS, 0x1700), (ec.BUFFER, ec.PACKET), (ec.REPORT, 0x2DCA),
            (saved.ANCHORS, 0xC0), (ec.SNAPSHOT + 0x3F00, 4), (saved.SLOT + 0x310, 4),
            (history.CURRENT, 13), (CALLBACK, 4),
        )
        fields = saved.EC_FIELDS + saved.GATE_FIELDS + saved.FILTER_FIELDS + tuple(
            (ec.SNAPSHOT + offset, size) for offset, size in saved.SETTINGS)
        for addr, size in fields:
            with self.subTest(address=hex(addr)):
                self.assertTrue(any(lo <= addr < addr + size <= hi for lo, hi in saved.HistoryMachine.bss))
                self.assertFalse(any(addr < other + n and other < addr + size for other, n in forbidden))


class Transition(unittest.TestCase):
    def test_preview_only_inputs_and_division_wrapper(self):
        for role in ("rec60a", "rec60b"):
            with self.assertRaisesRegex(ValueError, "transition source"):
                history.from_preview(None, None, SimpleNamespace(name=role))
        spans = {off + i for off, n in saved.PREVIEW_CONFIG for i in range(n)}
        self.assertEqual(len(spans), 24)
        self.assertTrue(all(0x35D <= off <= 0x401 for off in spans))
        self.assertEqual(set(saved.TransitionMachine.text) - set(saved.HistoryMachine.text),
                         {(0x63DB832E, 0x63DB833E), (0x63DBD948, 0x63DBD960), (0x63DBD988, 0x63DBD98C)})

    def test_single_switch_count_search_preserves_all_fits(self):
        before, after = (3200,) * 16, (3278,) * 16
        p, r = (64,) * 16, (148,) * 16
        self.assertEqual(history.matching_counts(before, after, p, r, 8), [(2, 3)])
        self.assertEqual(history.matching_counts(before, after, p, r, 4), [])
        self.assertEqual(history.matching_counts(before, after[:-1] + (3277,), p, r, 8), [])
        fixed, target = (3216,) * 16, (100,) * 16
        self.assertEqual(history.matching_counts(fixed, fixed, target, target, 2),
                         [(0, 0), (0, 1), (0, 2), (1, 0), (1, 1), (2, 0)])
        for jobs, v in ((435, p), (-1, p), (8, p[:-1])):
            with self.assertRaisesRegex(ValueError, "16 interiors"):
                history.matching_counts(before, after, v, r, jobs)

    def test_tag_wrap_leading_hold_and_independent_update_observation(self):
        tags = [250, 250] + [(250 + k) & 255 for k in range(1, 70) for _ in range(2)]
        updates = [1, 0] + [1, 0] * 69
        result = history.check_cadence(tags, updates, 0)
        self.assertEqual(result, {"first_change": 2, "leading_holds": 1, "updates": 69,
                                  "late_tag_mismatches": 133, "late_filter_mismatches": 68})
        self.assertEqual(history.check_cadence(tags, updates, 1)["leading_holds"], 0)
        for values, flags in ((tags[:-1], updates[:-1]), (tags, updates[1:]),
                              (tags, [1, 1] + updates[2:]), (tags, updates[:2] + [0, 1] * 69),
                              (tags[:3] + [252] + tags[4:], updates)):
            with self.assertRaises(ValueError):
                history.check_cadence(values, flags, 0)

    def test_trace_pins_sequence_and_repeated_writes(self):
        record = PROJECT_ROOT / "docs/evidence/2000007-ilce6400-ec-gamma-publication.md"
        text = record.read_text(encoding="utf-8")
        for run in saved.TRACE_RUNS:
            self.assertIn(run.sha256, text)
        events = [{"type": "probe_hit", "va": "0x10", "hit": 1},
                  {"type": "mem", "rw": "W", "va": "0x80", "size": 1, "val": "0x4", "repeat": 2},
                  {"type": "probe_hit", "va": "0x10", "hit": 2}]
        root = PROJECT_ROOT / "artifacts/tests"
        root.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=root) as tmp:
            path = Path(tmp) / "tcg.jsonl"
            for hit in (2, 3):
                events[-1]["hit"] = hit
                raw = b"".join(json.dumps(e).encode() + b"\n" for e in events)
                run = saved.TraceRun(len(raw), sha256(raw).hexdigest(), 0, 0, 0)
                with patch.object(saved, "TRACE_RUNS", (run,)):
                    path.write_bytes(raw)
                    if hit == 3:
                        with self.assertRaisesRegex(ValueError, "sequence"):
                            saved.read_trace(path)
                        continue
                    _, probes, writes = saved.read_trace(path)
                    self.assertEqual([e["index"] for e in probes[16]], [0, 2])
                    self.assertEqual(writes[128], [(1, 4)] * 2)
                    for bad in (raw[:-1], raw[:-1] + b"!"):
                        path.write_bytes(bad)
                        with self.assertRaisesRegex(ValueError, "complete|SHA-256"):
                            saved.read_trace(path)

    def test_trace_requires_contiguous_packet_bytes(self):
        a = {"addr": "0x40", "hex": "aabb"}
        b = {"addr": "0x42", "hex": "ccdd"}
        self.assertEqual(saved.observed_bytes({"deref": [a, b]}, 64, 4), bytes.fromhex("aabbccdd"))
        for parts in ([b, a], [a, a], [a, a, b], [a], [a, dict(b, addr="0x43")]):
            with self.assertRaisesRegex(ValueError, "observed bytes"):
                saved.observed_bytes({"deref": parts}, 64, 4)

    def test_trace_filter_does_not_reseed_the_second_job(self):
        def event(index, word):
            axis = (0,) + (word,) * 8 + (13312,)
            return {"index": index, "deref": [
                {"addr": hex(saved.ANCHORS), "hex": struct.pack("<20H", *([100] * 20)).hex()},
                {"addr": hex(saved.RETAINED), "hex": ec.packed(axis * 2).hex()},
            ]}

        calls = {0x63BC3FE0: [event(1, 3217), event(3, 3216)],
                 0x63BC3FE4: [event(2, 3216), event(4, 3216)]}
        args = (calls, [0, 3], [0, 0, 1], {0: (100,) * 16, 1: (100,) * 16}, 1)
        self.assertEqual(history.trace_filters(*args), [0, 1, 1])
        with self.assertRaisesRegex(ValueError, "return job"):
            history.trace_filters(calls, [0, 2], *args[2:])
        calls[0x63BC3FE0][1]["deref"] = calls[0x63BC3FE0][0]["deref"]
        with self.assertRaisesRegex(ValueError, "prior filter words"):
            history.trace_filters(*args)


class FilterAndHandoff(unittest.TestCase):
    def test_equal_lookups_share_data_but_not_necessarily_an_address(self):
        values = (0, 1, 2)
        tables = SimpleNamespace(curves={
            ("a", 0): (1234, values), ("b", 1): (5678, values), ("b", 2): (1234, values),
        })
        self.assertEqual(history.lookup_routes(tables),
                         {None: None, 1234: ("a", 0), 5678: ("b", 1)})

    def test_orders_agree_on_counts_but_split_at_the_retained_gate(self):
        schedules = {name: history.tag_order(name, 69) for name in ("paired", "late", "front")}
        self.assertEqual(len(set(schedules.values())), 3)
        for name, sequence in schedules.items():
            gates = tuple(a != b for a, b in zip((0,) + sequence, sequence))
            self.assertEqual((len(sequence), sequence[-1], sum(gates)), (138, 69, 69))
            self.assertEqual(gates[-2:], (name != "front", False))
        with self.assertRaisesRegex(ValueError, "Unknown order"):
            history.tag_order("unmeasured", 69)

    def test_out_of_range_tone_reduction_requires_coincident_endpoints(self):
        codes = tuple(8 * i for i in range(1, 97))
        positions = tuple(64 * i for i in range(1, 96)) + (8191,)
        middle = tuple(480 * i for i in range(28))
        tables = SimpleNamespace(records={1: SimpleNamespace(positions=positions)},
                                 log=(0,) * 129, exp=(0,) * 65)
        expected = ec.tone_result(codes, positions, codes[-1], tables.log, tables.exp, (middle, middle))
        fields = {ec.WORK + 0x6BE: 1024, ec.WORK + 0x6C0: expected[-1],
                  saved.DIAG + 0x3A: 96, saved.DIAG + 0x3B: 95}
        for offset, value in zip((0x40, 0x42, 0x46, 0x50), expected):
            fields[saved.DIAG + offset] = value
        arrays = {saved.MIDDLE + off: struct.pack("<28H", *middle) for off in (0, 56)}
        arrays[saved.DIAG + 0x60] = struct.pack("<4H", 8191, 8191, *codes[-2:])
        vm = SimpleNamespace(get=lambda addr, n: fields[addr], read=lambda addr, n: arrays[addr])
        history.verify_tone(vm, tables, 0, codes)
        arrays[saved.DIAG + 0x60] = struct.pack("<4H", 8190, 8191, *codes[-2:])
        with self.assertRaisesRegex(ValueError, "coincident endpoints"):
            history.verify_tone(vm, tables, 0, codes)

    def test_five_bit_filter_has_an_asymmetric_tie(self):
        # The equality belongs to the subtract-bias branch.
        self.assertEqual(history.update_word(3216, 100), 3216)
        self.assertEqual(history.update_word(3217, 100), 3216)
        self.assertEqual(history.update_word(3184, 100), 3185)
        for state, target in ((15, 10), (13312 * 32 + 1, 10), (100, -1), (100, 13313)):
            with self.assertRaisesRegex(ValueError, "domain"):
                history.update_word(state, target)

    def test_filter_checks_targets_before_replacement_and_word_order(self):
        state = (3216,) * 20
        writes = [(saved.ANCHORS + 2 * i, 2, 100) for i in range(20)]
        retained = [(0, 4, 0), (40, 4, 0), (36, 4, 13312), (76, 4, 13312)]
        retained += [(4 * j, 4, 3216) for i in range(1, 9) for j in (i, i + 10)]
        writes.extend((saved.RETAINED + off, n, v) for off, n, v in retained)
        vm = SimpleNamespace(blocks={0x63DBEEAC: 16, 0x63DBF090: 1}, writes=writes,
                             get=lambda a, n: 100, stores=lambda a, n: retained)
        history.check_filter(vm, state)
        retained[4], retained[5] = retained[5], retained[4]
        with self.assertRaisesRegex(ValueError, "retained state"):
            history.check_filter(vm, state)
        del writes[1]
        with self.assertRaisesRegex(ValueError, "original target"):
            history.check_filter(vm, state)
        vm.writes = []
        with self.assertRaisesRegex(ValueError, "Missing filter"):
            history.check_filter(vm, state)

    def test_counts_are_by_word_or_halfword(self):
        blank = history.FilterState(bytes(80), bytes(40), bytes(112))
        altered = history.FilterState(b"\xFF" * 4 + bytes(76), b"\xAA" * 4 + bytes(36),
                                      bytes(106) + b"\xBB" * 6)
        self.assertEqual(blank.differences(altered), (1, 2, 3))
        self.assertNotEqual(blank.digest(), altered.digest())
        written = {a for lo, hi in saved.FILTER_OUTPUTS for a in range(lo, hi)}
        self.assertEqual(len(written), 1379)

    def test_pqd_order_preserves_gap_and_repeats_flag(self):
        words = tuple(range(105))
        stores = history.pqd_stores(words)
        self.assertEqual(len(stores), 111)
        self.assertEqual(stores[4], (saved.SLOT + 0x314, 1, 1))
        self.assertEqual(stores[-1], stores[4])
        self.assertEqual(stores[5], (FRAME + 0x300, 4, 0))
        self.assertEqual(stores[100], (FRAME + 0x47C, 4, 95))
        self.assertEqual(stores[101], (FRAME + 0x494, 4, 96))
        self.assertEqual(stores[109], (FRAME + 0x4B4, 4, 104))
        self.assertFalse(any(FRAME + 0x48C <= addr < FRAME + 0x494 for addr, _, _ in stores))
        with self.assertRaisesRegex(ValueError, "96 codes"):
            history.pqd_stores(words[:-1])

    def test_history_permissions_do_not_expand_default_replay(self):
        self.assertIs(Machine.text, TEXT)
        self.assertIs(Machine.bss, BSS)
        self.assertFalse(pages(saved.HistoryMachine.text) & pages(saved.HistoryMachine.bss + PRIVATE))
        image = bytearray(0x1000000)
        entry = 0x63CC5478
        # A constructed Thumb load from the caller stack followed by a return.
        struct.pack_into("<HH", image, entry - ec.ORIL_BASE, 0x9800, 0x4770)
        default = Machine(bytes(image), True)
        with self.assertRaisesRegex(ValueError, "fault|unexpected block"):
            default.run("forbidden", entry, RETURN, {})
        with self.assertRaisesRegex(ValueError, "Invalid fixture"):
            default.put(0x64425DAA, 0, 1)
        vm = saved.HistoryMachine(bytes(image), True)
        with self.assertRaisesRegex(ValueError, "caller stack"):
            vm.run("active tone filter", entry, RETURN, {})
        for address in (CALLBACK, entry, 0xF3000000):
            with self.assertRaisesRegex(ValueError, "Invalid fixture"):
                vm.put(address, 0)


if __name__ == "__main__":
    unittest.main()

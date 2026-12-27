"""Synthetic tests for the XAVC 24p audio carry verifier."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import unittest
from struct import pack

from tools.research import libmpr_xavc_audio_carry as carry
from tools.research import libmpr_xavc_audio_window as window
from tools.research.libmpr_mp4_writers import box
from tools.research.libmpr_stock_media_files import Box


class BoundaryTests(unittest.TestCase):
    def test_public_table_does_not_import_disassembly_providers(self):
        env = os.environ.copy()
        env.pop("PYTHONPATH", None)
        proc = subprocess.run(
            [sys.executable, "-B", "-S", "-m", "tools.research.libmpr_xavc_audio_carry", "--boundaries"],
            cwd=carry.PROJECT_ROOT, env=env, capture_output=True, check=True, timeout=30,
        )
        self.assertEqual(json.loads(proc.stdout), carry.boundaries())

    def test_only_the_last_group_closes_at_the_full_duration(self):
        for hz, count, chunks, output in (
            (60000, 30, [30], [24024]),
            (24000, 72, [24, 24, 24], [46045, 46046, 52053]),
            (30000, 105, [30, 30, 30, 15], [46446, 46446, 46447, 28829]),
            (60000, 210, [60, 60, 60, 30], [47246, 47247, 47247, 26428]),
        ):
            self.assertEqual(carry.chunk_projection(hz, count), (chunks, output))
        for hz, count in ((25000, 25), (30000, 0), (60000, 31), (24000, 65544)):
            with self.assertRaises(ValueError):
                carry.chunk_projection(hz, count)

    def test_same_total_can_have_the_wrong_interior_boundaries(self):
        with self.assertRaisesRegex(ValueError, "projection"):
            carry.compare_boundaries(24000, 72, [24]*3, [46046, 46046, 52052])
        errors = carry.compare_boundaries(30000, 105, [30, 30, 30, 15], [46446, 46446, 46447, 28829])
        self.assertEqual(errors, [1, 0, 0, 3])

    def test_packet_groups_use_physical_gaps_and_contiguous_audio_time(self):
        rows = [{"pos": 80, "size": 8, "pts": 0}, {"pos": 88, "size": 4, "pts": 2}, {"pos": 128, "size": 4, "pts": 3}]
        self.assertEqual(carry.packet_chunks(rows), [3, 1])
        for bad in ({"pos": 91}, {"pts": 4}, {"size": 0}, {"size": 5}):
            with self.assertRaises(ValueError):
                carry.packet_chunks(rows[:2] + [{**rows[2], **bad}])

    def test_declared_cohort_and_comparison_rules(self):
        summary = carry.boundaries()
        self.assertEqual(summary, carry.boundaries(reverse=True))
        self.assertFalse(summary["checked_private_files"])
        groups = list(summary["modes"].values())
        self.assertEqual(sum(m["movies"] for m in groups), 477)
        self.assertEqual(sum(m["pictures"] for m in groups), 47316)
        self.assertEqual(sum(m["interior"] for m in groups), 863)
        self.assertEqual(sum(m["stereo"] for m in groups), 57489432)
        self.assertEqual([sum(m["different"][i] for m in groups) for i in range(4)], [326, 692, 147, 863])


class AudioCarryTests(unittest.TestCase):
    def test_partial_frames_and_ticks_have_distinct_units(self):
        self.assertEqual(carry.quota(86336, 0, 0), (31, 2636, 1405))
        self.assertEqual(carry.quota(172672, 86334, 2634), (32, 2572, 1371))
        self.assertEqual(carry.quota(259008, 172670, 2570), (32, 2508, 1337))
        self.assertNotEqual(carry.quota(172672, 86334, 1405), (32, 2572, 1371))
        with self.assertRaisesRegex(ValueError, "elapsed time"):
            carry.quota(100, 101, 0)

    def test_release_count_does_not_equal_consumed_samples(self):
        units = [1440] * 100 + [144]
        rows = [(31, 46045), (32, 46046), (38, 52053)]
        self.assertEqual(carry.transfer(rows, units, 72), [1405, 1371, 0])
        for bad in ([(32, 46045), (31, 46046), (38, 52053)],
                    [(30, 46045), (33, 46046), (38, 52053)],
                    [*rows[:2], (38, 52052)], [*rows[:2], (39, 52053)]):
            with self.assertRaises(ValueError):
                carry.transfer(bad, units, 72)

    def test_an_extra_unit_cannot_conceal_a_wrong_frame_total(self):
        with self.assertRaisesRegex(ValueError, "endpoint"):
            carry.transfer([(2, 2002)], [1440, 1440], 1)
        with self.assertRaisesRegex(ValueError, "lengths"):
            carry.transfer([(2, 2002)], [1439, 563], 1)

    def test_earlier_replay_cannot_read_the_future_marker(self):
        unit = pack("<6I", 5, 0, 90000, 0, 0, 5760)
        end = pack("<B23x", 7)
        ring = carry.prefix([unit, end], 1)
        self.assertEqual(len(ring), window.SLOTS * window.STRIDE)
        self.assertEqual(ring[:72], bytes(24) + unit + bytes(24))
        self.assertEqual(carry.prefix([unit, end], 2)[48:72], end)
        for writer in (0, 3):
            with self.assertRaises(ValueError):
                carry.prefix([unit, end], writer)
        with self.assertRaisesRegex(ValueError, "length"):
            carry.prefix([unit[:-1], end + b"x"], 2)

    @staticmethod
    def table(runs, count=120120, step=4):
        sizes = box(b"stsz", pack(">3I", 0, step, count))
        starts = box(b"stco", pack(">5I", 0, 3, 10, 20, 30))
        mapping = box(b"stsc", pack(">II", 0, len(runs)) + b"".join(pack(">3I", *r) for r in runs))
        data = sizes + starts + mapping
        return carry.chunk_sizes(data, Box(b"stbl", 0, 0, len(data)), 120120, 4)

    def test_table_rejects_repeated_boundaries_and_description_changes(self):
        first, second, last = (1, 46045, 1), (2, 46046, 1), (3, 28029, 1)
        self.assertEqual(self.table([first, second, last]), ((10, 20, 30), [46045, 46046, 28029]))
        for runs in ([second, last], [first, first, last], [first, second, (3, 28029, 2)],
                     [first, second, (4, 28029, 1)], [first, second, (3, 28030, 1)]):
            with self.assertRaises(ValueError):
                self.table(runs)
        with self.assertRaises(ValueError):
            self.table([first, second, last], step=2)

    def test_repeated_store_without_a_reader_advance_is_rejected(self):
        hits = {"a_store": [carry.Hit(1, {"r0": 1}, pack("<I", 0))],
                "a_record": [carry.Hit(2, {}, pack("<IB", 1, 7))]}
        carry.validate_reader(hits, "a", 1)
        hits["a_record"][0] = carry.Hit(2, {}, pack("<IB", 0, 7))
        with self.assertRaisesRegex(ValueError, "reader advance"):
            carry.validate_reader(hits, "a", 1)

    def test_hit_uses_the_mapped_instruction_and_declared_address(self):
        event = {"type": "probe_hit", "id": "test", "va": "0x2002", "hit": 1,
                 "regs": {"r1": "0x7000"}, "deref": [{"addr": "0x7004", "hex": "01"}]}

        def parse():
            return carry.parse(json.dumps(event).encode(), [("mpr", "2", "test", "r1+0x4:1")], {"mpr": 0x2000})

        self.assertEqual(parse()["test"][0].data, b"\x01")
        event["deref"][0]["addr"] = "0x7000"
        with self.assertRaisesRegex(ValueError, "dereference"):
            parse()
        event["hit"] = 2
        with self.assertRaisesRegex(ValueError, "event"):
            parse()

    def test_profile_budget_and_unique_site_names(self):
        for name in ("p85", "p86", "p87"):
            lines = carry.profile(name)
            self.assertEqual(len(lines), 64)
            self.assertLessEqual(sum(len(x)-3 for x in lines), 64)
            self.assertEqual(len({x[2] for x in lines}), 64)
            self.assertEqual(len({tuple(x[:2]) for x in lines}), 64)

    def test_ledger_totals_and_final_chunk_residue(self):
        rows = carry.rows(carry.LEDGER, carry.LEDGER_SHA)
        self.assertEqual(sum(r["profile"] == "none" for r in rows), 2)
        self.assertEqual(sum(int(r["pictures"]) for r in rows), 912)
        for row in rows:
            video, audio = (list(map(int, row[k].split())) for k in ("video", "stereo"))
            self.assertEqual(video[:-1], [24] * (len(video)-1))
            self.assertEqual(audio[:-1], [46045] + [46046] * (len(video)-2))
            self.assertEqual((len(audio), sum(audio)), (len(video), 2002 * sum(video)))

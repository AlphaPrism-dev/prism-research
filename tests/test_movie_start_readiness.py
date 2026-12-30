"""E2400027. Hermetic trace checks, plus opt-in paired stock image and recording witnesses."""

import contextlib
import hashlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path

from tools.research import _movie_readiness_trace as trace
from tools.research import movie_start_readiness as ready


def manifest() -> str:
    return "\n".join(
        f"{i:02x}000000-{i:02x}ffffff r-xp 00000000 00:01 1 /usr/lib/{name}"
        for i, name in enumerate(trace.LIBS.values(), 1)
    )


def packet(tag: str, pc: int) -> dict:
    regs = dict.fromkeys(trace.REGISTERS, "0x00000000")
    regs.update(pc=f"0x{pc:08x}", cpsr="0x00000030")
    return {
        "type": "probe_hit",
        "cpu": 1,
        "id": tag,
        "hit": 1,
        "va": regs["pc"],
        "regs": regs,
    }


class TraceReader(unittest.TestCase):
    def setUp(self):
        self.bases = trace.routes(manifest())
        self.first = packet("vdpre", 0x63927134)
        self.ask = packet("query_id", self.bases["view"] + 0x62D5F0)
        self.ask["regs"].update(
            r0="0x10101010", pc=f"0x{self.bases['view'] + 0x62D5E8:08x}"
        )
        self.ask["deref"] = [{"addr": "0x10101010", "hex": b"@M0D4\0\0\0".hex()}]

    def read(self, *events):
        raw = "".join(json.dumps(item) + "\n" for item in events).encode()
        return trace.decode(raw, self.bases)

    def test_instruction_and_saved_block_pc(self):
        hits = self.read(self.first, self.ask)
        self.assertEqual(hits[1].data, (b"@M0D4\0\0\0",))
        self.ask["regs"]["pc"] = self.ask["va"]
        self.assertEqual(self.read(self.first, self.ask)[1].frame, 0)
        self.ask["regs"]["pc"] = "0x00000000"
        with self.assertRaisesRegex(ValueError, "PC"):
            self.read(self.first, self.ask)

    def test_wrong_va_and_mode(self):
        with self.assertRaisesRegex(ValueError, "PC"):
            self.read(self.first, {**self.ask, "va": self.ask["regs"]["pc"]})
        self.ask["regs"]["cpsr"] = "0x00000010"
        with self.assertRaisesRegex(ValueError, "Thumb"):
            self.read(self.first, self.ask)

    def test_no_silent_lost_records(self):
        with self.assertRaisesRegex(ValueError, "initial VD"):
            self.read(self.ask)
        with self.assertRaisesRegex(ValueError, "TCG line 2"):
            self.read(self.first, self.first)
        with self.assertRaisesRegex(ValueError, "VD sequence"):
            self.read(self.first, {**self.first, "hit": 2})
        with self.assertRaisesRegex(ValueError, "complete JSONL"):
            trace.decode(json.dumps(self.first).encode(), self.bases)

    def test_invalid_dereference(self):
        for slots in (
            [],
            [{"addr": "0x10101011", "hex": "00" * 8}],
            [{"addr": "0x10101010", "hex": "00" * 7}],
        ):
            with (
                self.subTest(slots=slots),
                self.assertRaisesRegex(ValueError, "TCG line 2"),
            ):
                self.read(self.first, {**self.ask, "deref": slots})

    def test_reject_ambiguous_or_unusable_maps(self):
        for text in (
            manifest() + "\n" + manifest(),
            manifest().replace("r-xp", "rw-p"),
            manifest().replace("00000000 00:", "00001000 00:"),
        ):
            with self.subTest(text=text), self.assertRaises(ValueError):
                trace.routes(text)

    def test_no_movements_in_empty_trace(self):
        with tempfile.TemporaryDirectory() as root:
            data, maps = Path(root) / "trace", Path(root) / "maps"
            data.write_text(json.dumps(self.first) + "\n")
            maps.write_text(manifest())
            digest = hashlib.sha256(data.read_bytes()).hexdigest()
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                trace.validate(data, "1" * 64, maps, 1, {})
            with self.assertRaisesRegex(ValueError, "attempt count"):
                trace.validate(data, digest, maps, 1, {})

    def test_setup_errors(self):
        with tempfile.TemporaryDirectory() as dev:
            with self.assertRaisesRegex(ValueError, "tools.research.unpack_firmware"):
                ready.ensure_ready(Path(dev))
            for name in (ready.VU2[0], "nflasha15_unpacked/lib/libObj.so"):
                p = Path(dev) / name
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(b"not an image")
            with self.assertRaisesRegex(ValueError, "rejected"):
                ready.ensure_ready(Path(dev))

    def test_coupled_options(self):
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            ready.main(["--tcg-log", "unused"])


@unittest.skipUnless(
    os.environ.get("PRISM_MOVIE_DEV"), "needs the original ILCE-6400 v2.00 dev tree"
)
class OriginalWindows(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        dev = Path(os.environ["PRISM_MOVIE_DEV"])
        cls.result = ready.replay(dev)
        cls.relocated = ready.replay(dev, reverse=True)

    def test_repeat_and_relocate(self):
        self.assertEqual(self.result, self.relocated)
        self.assertEqual(self.result["windows"], 209)
        report = json.dumps(self.result, sort_keys=True, indent=2) + "\n"
        self.assertEqual(
            hashlib.sha256(report.encode()).hexdigest(),
            "f5a3eb561a43c6d1a7db21bae476eb74f261acdb4bd7c5ec84dae97cfcd7f31b",
        )

    def test_typed_audio_result(self):
        values = self.result["completion"]
        self.assertEqual(
            {k for k, v in values.items() if v == "audio-ready"}, {"0", "4"}
        )
        self.assertEqual(
            {k for k, v in values.items() if v == "missing"},
            {"wrong-key", "wrong-type"},
        )

    def test_video_audio_independence(self):
        for initial in range(4):
            states = {
                op: bytes.fromhex(self.result["writers"][f"{initial}/{op}"])[-2:]
                for op in (2, 4, 6, 7, 8, 26, 28)
            }
            c, d = divmod(initial, 2)
            self.assertEqual(states[2], b"\0\0")
            self.assertEqual(states[28], bytes((c, d)))
            self.assertEqual(states[4], states[6])
            self.assertEqual(states[4], bytes((1, d)))
            self.assertEqual(states[7], bytes((c, 1)))
            self.assertEqual(states[8], states[26])
            self.assertEqual(states[26], bytes((c, 0)))

    def test_queries_and_actions(self):
        flags = self.result["flags"]
        self.assertEqual(flags["00010101/0"], "inactive")
        self.assertEqual(flags["01000101/0"], "missing-31b")
        self.assertEqual(flags["01010001/0"], "missing-31c")
        self.assertEqual(flags["01010100/0"], "missing-31d")
        self.assertEqual(flags["01010101/0"], "check-4eb")
        self.assertEqual(flags["01010101/1"], "raw-log")
        self.assertEqual(self.result["constructed_4eb"], {"0": 1, "1": 0})
        self.assertEqual(
            {k: v for k, v in self.result["actions"].items() if v is not None}, {"1": 9}
        )

    @unittest.skipUnless(
        os.environ.get("PRISM_MOVIE_P43"), "needs the two archived P43 captures"
    )
    def test_paired_recordings(self):
        root = Path(os.environ["PRISM_MOVIE_P43"])
        maps = root / "apmap1" / "execmaps.txt"
        for name, pin, attempts, queries in (
            (
                "m43-hd",
                "1cff8f6be00d1c145f1b95939982592b8862622b61337386182273a579c1ac26",
                4,
                22,
            ),
            (
                "m43b-hd",
                "05c8ba570eaca125fbebe27ba271f5634f7abe0d75046a3f8f02bb1985de604b",
                2,
                11,
            ),
        ):
            with self.subTest(name=name):
                path = root / name / "tcg.jsonl"
                result = trace.validate(path, pin, maps, attempts, self.result)
                cases = result["attempts"]
                self.assertEqual(
                    [x["started"] for x in cases], [True] * (attempts - 1) + [False]
                )
                self.assertEqual(sum(len(x["queries"]) for x in cases), queries)
                for q in cases[-1]["queries"][-3:]:
                    self.assertEqual(
                        (q["flags"], q["branch"], q["diagnostic"], q["value"]),
                        ("01010100", "missing-31d", 0, 0),
                    )
                with self.assertRaisesRegex(ValueError, "attempt count"):
                    trace.validate(path, pin, maps, attempts - 1, self.result)

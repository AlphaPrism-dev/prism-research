"""E6400002 / E6400003. Synthetic QMP and profile controls. No emulator launch."""
from contextlib import redirect_stdout
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch, Mock

from project_paths import PROJECT_ROOT
from tools.research import qemu_ec_capture as ec


class CaptureTests(unittest.TestCase):
    def setUp(self):
        fixtures = PROJECT_ROOT / "artifacts/tests"
        fixtures.mkdir(exist_ok=True, parents=True)
        tmp = tempfile.TemporaryDirectory(dir=fixtures)
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_fixed_profile_and_bad_option_paths(self):
        opts = ec.observer_args(Path("example"))
        self.assertIn("probe=countIn:0x63924c90", opts)
        self.assertIn("deref=shutter:r3+0x266c:36", opts)
        self.assertIn("ring=0,max_events=220000", opts)
        self.assertNotIn("exit_on_hit", opts)
        for arg in ("a b", "a,b", "a*", "a\tb", "a[1]"):
            with self.subTest(arg=arg), self.assertRaises(ValueError):
                ec.safe_argument(Path(arg))
        bad = self.root / "probes.tsv"
        bad.write_bytes(ec.PROBES.read_bytes() + b"\n")
        with patch.object(ec, "PROBES", bad), self.assertRaisesRegex(ValueError, "SHA-256"):
            ec.probe_options()

    def test_output_is_new_and_disjoint(self):
        with patch.object(ec, "ensure_ready") as prepare:
            with self.assertRaisesRegex(ValueError, "Overlapping"):
                ec.capture(self.root, self.root / "bad", self.root / "qemu", None, True)
            old = self.root / "old"
            old.mkdir()
            with self.assertRaises(FileExistsError):
                ec.capture(self.root / "a", old, self.root / "qemu", None, False)
            prepare.assert_not_called()

    def test_grid_is_a_separately_pinned_observer(self):
        baseline = ec.observer_args(Path("example"))
        supplement = ec.observer_args(Path("example"), grid=True)
        self.assertEqual((baseline.count("probe="), baseline.count("deref=")), (64, 43))
        self.assertEqual((supplement.count("probe="), supplement.count("deref=")), (11, 26))
        self.assertNotIn("probe=cell:", baseline)
        for item in ("grid.so", "grid.jsonl", "probe=cell:0x63babe2c", "probe=override:0x63bae654",
                     "deref=plane:r8+0xaf7:1", "deref=select:r2+0x156:1", "ring=0,max_events=220000"):
            self.assertIn(item, supplement)
        bad = self.root / "grid.tsv"
        bad.write_bytes(ec.GRID_PROBES.read_bytes().replace(b"0x63babe2c", b"0x63babe2e"))
        with patch.object(ec, "GRID_PROBES", bad), self.assertRaisesRegex(ValueError, "SHA-256"):
            ec.probe_options(grid=True)
        with self.assertRaisesRegex(ValueError, "requires the full EC trace"):
            ec.ensure_ready(self.root, self.root, None, self.root, False, grid=True)

    def test_startup_has_its_own_pinned_profile(self):
        opts = ec.observer_args(Path("example"), startup=True)
        self.assertIn("probe=reply3:0x63926b68", opts)
        self.assertIn("deref=recordEnd:r7+0x200:32", opts)
        self.assertEqual((opts.count(",probe="), opts.count(",deref=")), (64, 46))
        with self.assertRaises(ValueError):
            ec.observer_args(self.root, startup=True, grid=True)
        with self.assertRaises(ValueError):
            ec.ensure_ready(self.root, self.root, None, self.root, False, startup=True)
        bad = self.root / "startup.tsv"
        bad.write_bytes(ec.STARTUP_PROBES.read_bytes().replace(b"0x63926b68", b"0x63926b6a"))
        with patch.object(ec, "STARTUP_PROBES", bad), self.assertRaisesRegex(ValueError, "SHA-256"):
            ec.probe_options(startup=True)

    def test_two_startup_pauses_per_frame_without_media_actions(self):
        session = Mock(out_dir=self.root)
        events = []
        for frame in range(89, 118):
            for name, argument in (("vdpre", frame), ("main", 0), ("callback", 4), ("main", 2), ("main", 3)):
                events.append(json.dumps(dict(type="probe_hit", id=name, regs={"r0": hex(argument)})))
        path = self.root / "tcg.jsonl"
        path.write_text("\n".join(events) + "\n")
        with patch.object(ec, "sample", side_effect=lambda _, role, __: dict(role=role, frame=int(role[1:]))):
            result = ec.observe_startup(session, b"")
            self.assertEqual([r["role"] for r in result["samples"]],
                             [f"{letter}{frame:03}" for frame in range(90, 116) for letter in "bl"])
            path.write_text("\n".join(events[:9] + events[10:]) + "\n")
            with self.assertRaisesRegex(ValueError, "Missing startup cut"):
                ec.observe_startup(session, b"")
        session.wait_liveview.assert_not_called()
        session.insert_sd.assert_not_called()
        session.press.assert_not_called()

    def test_late_stop_and_incomplete_startup_stream_fail(self):
        session = Mock(out_dir=self.root)
        path = self.root / "tcg.jsonl"
        path.write_text('{"type":"probe_hit","id":"vdpre","regs":{"r0":"0x5a"}}\n'
                        '{"type":"probe_hit","id":"callback"}\n')
        with patch.object(ec, "sample", return_value={"frame": 91}), self.assertRaisesRegex(ValueError, "Late QMP"):
            ec.observe_startup(session, b"")
        session.proc.poll.return_value = 1
        path.write_bytes(b'{"type":')
        with self.assertRaisesRegex(ValueError, "exited"):
            ec.observe_startup(session, b"")
        path.write_bytes(b"x" * 8193)
        with self.assertRaisesRegex(ValueError, "Oversized"):
            ec.observe_startup(session, b"")

    def test_pinned_launcher_needs_its_two_research_helpers(self):
        script = self.root / "emulators/qemu-a6400/run.sh"
        for item in ("tools/toolchain.json", "tools/research/qemu_media.py"):
            with self.assertRaisesRegex(FileNotFoundError, "ALPHAPRISM_EMULATORS"):
                ec.check_layout(script)
            (self.root / item).parent.mkdir(parents=True, exist_ok=True)
            (self.root / item).touch()
        ec.check_layout(script)

    def test_session_discards_inherited_storage_and_qemu_switches(self):
        with patch.object(ec.flow, "find_sequencer_table_va", return_value=(1, 0)):
            s = ec.Session(self.root, self.root / "sd.img", "unverified", data_dir=self.root)
        # Generate the option list without depending on the checkout's
        # platform-specific path separators or the host's socket directory.
        s.out_dir = Path("test")
        s.ser_sock = Path("serial")
        s.qmp_sock = Path("qmp")
        overrides = dict(KERNEL="/wrong", LOADVM="stale", PERSIST_EMMC_OVERLAY="/other",
                         AVCAM="/wrong", ENTRY_FORCE_PROBE="1", QEMU_EXTRA="-gdb wrong")
        with patch.dict(os.environ, overrides):
            for traced in (True, False):
                s.traced = traced
                env = s.launch_environment()
                for key in overrides.keys() - {"QEMU_EXTRA"}:
                    self.assertNotIn(key, env)
                self.assertIn(" -net none ", env["QEMU_EXTRA"])
                self.assertIn(" -qmp unix:", env["QEMU_EXTRA"])
                self.assertNotIn("-gdb", env["QEMU_EXTRA"])
                self.assertEqual(" -plugin " in env["QEMU_EXTRA"], traced)
            s.traced = s.grid = True
            opts = s.launch_environment()["QEMU_EXTRA"]
            self.assertEqual(opts.count(" -plugin "), 2)
            self.assertTrue(opts.endswith(" -plugin " + ec.observer_args(s.out_dir)
                                         + " -plugin " + ec.observer_args(s.out_dir, grid=True)))
            self.assertIn(" -net none ", opts)
            self.assertNotIn("-gdb", opts)

    def test_logging_source_requires_matching_descriptor(self):
        data = b"q" * 3772
        with patch.object(ec, "verify"), patch.object(ec.wbi, "PackageMemory") as memory:
            (self.root / "0700_part_image/dev").mkdir(parents=True)
            (self.root / "0700_part_image/dev/nflasha5").write_bytes(b"fixture")
            descriptor = struct.pack("<III", 0x60001000, len(data), 0x6000B000)
            memory.return_value.read.side_effect = [descriptor, b"/setting/ulogio.bin\0", data]
            with patch.dict(ec.PINS, ulogio=sha256(data).hexdigest()):
                self.assertEqual(ec.logging_input(self.root), data)
            memory.return_value.read.side_effect = [descriptor, b"/setting/other.bin\0"]
            with self.assertRaisesRegex(ValueError, "descriptor"):
                ec.logging_input(self.root)

    def test_short_dump_resumes_guest_and_never_uses_partial_fields(self):
        s = Mock(out_dir=self.root, traced=False, grid=False)
        calls = []

        def command(verb, **kw):
            calls.append(verb)
            if verb == "query-status":
                return {"running": False}
            if verb == "pmemsave":
                Path(kw["filename"]).write_bytes(b"short")

        s.qmp.command.side_effect = command
        with self.assertRaisesRegex(ValueError, "Short QMP"):
            ec.sample(s, "dry", b"")
        self.assertEqual(calls, ["stop", "query-status", "pmemsave", "cont"])
        s.screendump.assert_not_called()

    def test_same_pause_trace_cut_and_decoded_addresses(self):
        s = Mock(out_dir=self.root, traced=True, grid=False)
        s.screendump.return_value = (None, 42)
        log = self.root / "tcg.jsonl"
        log.write_bytes(b"test\n")
        entered = []

        def command(verb, **kw):
            if verb == "query-status":
                return {"running": False}
            if verb == "pmemsave":
                entered.append((kw["val"], kw["size"]))
                with Path(kw["filename"]).open("xb") as f:
                    f.truncate(kw["size"])
                    if kw["val"] == 0x035C6000:
                        f.seek(0x64351948 - ec.ORIL)
                        f.write(struct.pack("<I", 7))
                        f.seek(0x64353570 + 32 - ec.ORIL)
                        f.write(struct.pack("<I", 9))
                    elif kw["val"] == 0x02E70000:
                        f.seek(0x610)
                        f.write(b"\x80")
                    else:
                        f.seek(0x390)
                        f.write(b"\x01\x02")

        s.qmp.command.side_effect = command
        with redirect_stdout(io.StringIO()):
            shot = ec.sample(s, "dry", bytes(0x810000))
        self.assertEqual(entered, [(a, n) for _, a, n in ec.SAMPLES])
        self.assertEqual(shot["counts"], [7, 0, 0])
        self.assertEqual(shot["auxiliary"], [0, 0, 0, 0, 0, 9])
        self.assertEqual(shot["shared_byte"], 128)
        self.assertEqual(shot["nonzero_grid_bytes"], 2)
        self.assertEqual(shot["trace_bytes"], 5)
        self.assertEqual(shot["nonblack"], 42)
        self.assertNotIn("grid_bytes", shot)
        s.grid = True
        extra = self.root / "grid.jsonl"
        extra.write_bytes(b"second\n")
        with redirect_stdout(io.StringIO()):
            shot = ec.sample(s, "both", bytes(0x810000))
        self.assertEqual((shot["trace_bytes"], shot["grid_bytes"]), (5, 7))

        def cross_cut(verb, **kw):
            if verb == "pmemsave":
                extra.write_bytes(b"changed\n")
            return command(verb, **kw)

        s.qmp.command.side_effect = cross_cut
        with self.assertRaisesRegex(ValueError, "Grid trace changed"):
            ec.sample(s, "bad", bytes(0x810000))
        s.qmp.command.assert_called_with("cont")

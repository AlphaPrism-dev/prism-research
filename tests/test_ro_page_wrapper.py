"""Policy-gate tests for tools/ro_page.py (no camera: fake debugger transport)."""
import contextlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tools import ro_page as rp
from tools.devmem_policy import VERIFIED_ORIL_PAGES, classify


class _FakeDebugger:
    def __init__(self, payload_hex: str):
        self.payload_hex = payload_hex
        self.commands: list[str] = []
        self.pushed: list[tuple[str, bytes]] = []
        self._uptime = iter([100, 101])

    def read(self, path):
        assert path == "/proc/uptime"
        return f"{next(self._uptime)}.00 0.00\n".encode()

    def push(self, path, data):
        self.pushed.append((path, data))
        return {"bytes": len(data)}

    def request(self, op, payload=b"", arg0=0, arg1=0):
        cmd = payload.decode()
        self.commands.append(cmd)
        if "ro_page" in cmd and "chmod" in cmd:
            return {"status": 0, "flags": 0, "payload": (self.payload_hex + "\n").encode(),
                    "arg0": 0, "arg1": 0}
        return {"status": 0, "flags": 0, "payload": b"", "arg0": 0, "arg1": 0}

    def ping(self):
        return "PONG"


class TestGate(unittest.TestCase):
    def test_verified_oril_page_is_allowed(self):
        pa = next(iter(VERIFIED_ORIL_PAGES))
        self.assertEqual(rp.gate(pa).level, "ALLOWED")

    def test_proven_fatal_page_needs_go_ahead(self):
        # 0x000F8000: AXI DECERR (E0647) — GO only for a SIGBUS-catching reader with a go-ahead.
        with self.assertRaises(PermissionError):
            rp.gate(0x000F8000)
        self.assertEqual(rp.gate(0x000F8000, go_ahead=True).level, "GO")

    def test_forbidden_page_refused_even_with_go_ahead(self):
        forbidden = None
        for pa in (0x10000000, 0x20000000, 0x50000000, 0x80000000, 0x60000000):
            if classify(pa, 4096, method="mmap", catching=True).level == "FORBIDDEN":
                forbidden = pa
                break
        if forbidden is None:
            self.skipTest("no FORBIDDEN candidate page in this policy table")
        with self.assertRaises(PermissionError):
            rp.gate(forbidden, go_ahead=True)


class TestReadPageFlow(unittest.TestCase):
    def test_read_page_pushes_reads_and_cleans_up(self):
        fake = _FakeDebugger("00104f64" + "00" * 4)
        entered = []

        @contextlib.contextmanager
        def fake_connect(*args, **kwargs):
            entered.append(True)
            yield fake

        with tempfile.TemporaryDirectory() as td:
            binary = Path(td) / "ro_page"
            binary.write_bytes(b"fake-binary")
            with patch.object(rp.cd, "connect", fake_connect), \
                    patch.object(rp, "RO_PAGE_BIN", binary):
                data = rp.read_page(0x035C6000, 0xB8, 8)
        self.assertTrue(entered)
        self.assertEqual(data.hex(), "00104f64" + "00" * 4)
        self.assertEqual(fake.pushed[0][0], "/tmp_bt/ro_page")
        self.assertTrue(any("rm -f /tmp_bt/ro_page" in c for c in fake.commands))

    def test_refused_page_never_connects(self):
        entered = []

        @contextlib.contextmanager
        def fake_connect(*args, **kwargs):
            entered.append(True)
            yield _FakeDebugger("")

        with patch.object(rp.cd, "connect", fake_connect):
            with self.assertRaises(PermissionError):
                rp.read_page(0x000F8000, 0, 8)
        self.assertEqual(entered, [])


if __name__ == "__main__":
    unittest.main()

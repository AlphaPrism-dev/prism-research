"""Host runtime helpers: socket placement and upfront QEMU environment validation."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tools.research import qemu_runtime as qr


class SocketDirTests(unittest.TestCase):
    def test_env_override_wins(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.dict(os.environ, {qr.SOCKET_DIR_ENV: tmp}):
                self.assertEqual(qr.socket_root(), Path(tmp))

    def test_posix_ignores_drvfs_tempdir_in_favour_of_tmp(self):
        # The WSL bug: TMPDIR/TEMP pointing at /mnt/c must not win over /tmp.
        env = {"TMPDIR": "/mnt/c/Users/x/tmp", "TEMP": "/mnt/c/Users/x/tmp"}
        with mock.patch.dict(os.environ, env, clear=True), \
                mock.patch.object(qr.os, "name", "posix"), \
                mock.patch.object(qr.sys, "platform", "linux"), \
                mock.patch.object(qr.Path, "is_dir", return_value=True):
            self.assertEqual(qr.socket_root(), Path("/tmp"))

    def test_macos_uses_tmpdir(self):
        with mock.patch.dict(os.environ, {"TMPDIR": "/var/folders/x/agent/"}, clear=True), \
                mock.patch.object(qr.os, "name", "posix"), \
                mock.patch.object(qr.sys, "platform", "darwin"):
            self.assertEqual(qr.socket_root(), Path("/var/folders/x/agent/"))

    def test_windows_uses_temp(self):
        with mock.patch.dict(os.environ, {"TEMP": r"C:\Temp"}, clear=True), \
                mock.patch.object(qr.os, "name", "nt"):
            self.assertEqual(qr.socket_root(), Path(r"C:\Temp"))

    def test_socket_tempdir_is_short_unique_and_cleaned_up(self):
        with qr.socket_tempdir("unit") as d:
            self.assertTrue(d.is_dir())
            self.assertLess(len(str(d)), 100)  # sun_path limit is 108
            other = qr.socket_dir("unit")
            try:
                self.assertNotEqual(d, other)
            finally:
                import shutil
                shutil.rmtree(other, ignore_errors=True)
        self.assertFalse(d.exists())


class QemuEnvironmentTests(unittest.TestCase):
    def test_require_qemu_run_script_names_the_checkout(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(FileNotFoundError, "emulators"):
                qr.require_qemu_run_script(Path(tmp))

    def test_require_qemu_run_script_returns_existing_script(self):
        with tempfile.TemporaryDirectory() as tmp:
            script = Path(tmp) / "emulators" / "qemu-a6400" / "run.sh"
            script.parent.mkdir(parents=True)
            script.write_text("#!/bin/sh\n", encoding="utf-8")
            self.assertEqual(qr.require_qemu_run_script(Path(tmp)), script)

    def test_check_qemu_abi_reports_missing_binary(self):
        with tempfile.TemporaryDirectory() as tmp:
            report = qr.check_qemu_abi(Path(tmp), "11.1.3")
        self.assertFalse(report["present"])
        self.assertFalse(report["ok"])
        self.assertEqual(report["pinned"], "11.1.3")

    def test_check_qemu_abi_matches_the_pin_without_partial_versions(self):
        with tempfile.TemporaryDirectory() as tmp:
            binary = Path(tmp) / "build" / "qemu-system-arm"
            binary.parent.mkdir(parents=True)
            binary.write_bytes(b"")
            with mock.patch.object(qr, "qemu_version",
                                   return_value="QEMU emulator version 11.1.3 (v11.1.3-dirty)"):
                self.assertTrue(qr.check_qemu_abi(Path(tmp), "11.1.3")["ok"])
                self.assertFalse(qr.check_qemu_abi(Path(tmp), "11.1.4")["ok"])
                # a short pin must not match a longer version
                self.assertFalse(qr.check_qemu_abi(Path(tmp), "11.1")["ok"])

    def test_qemu_version_returns_none_for_missing_binary(self):
        self.assertIsNone(qr.qemu_version(Path("no-such-qemu-binary")))


if __name__ == "__main__":
    unittest.main()

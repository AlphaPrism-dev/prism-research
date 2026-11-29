"""Offline checks of the RX100M7 target through the common MLV2 build command."""
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from project_paths import PROJECT_ROOT


@unittest.skipUnless(os.name == "posix" and shutil.which("bash"), "requires a POSIX Bash build host")
class Rx100m7BuildTests(unittest.TestCase):
    def setUp(self):
        fixtures = PROJECT_ROOT / "artifacts/tests"
        fixtures.mkdir(parents=True, exist_ok=True)
        tmp = tempfile.TemporaryDirectory(dir=fixtures)
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.output = self.root / "build"

    def build(self, *options):
        return subprocess.run(
            ["bash", "tools/native_camera/mlv2/build_wsl.sh", str(self.output), *options],
            cwd=PROJECT_ROOT, text=True, capture_output=True,
        )

    def test_rejects_wrong_archive_even_at_release_size(self):
        archive = self.root / "card.ustar"
        archive.write_bytes(bytes(204800))
        result = self.build("--target", "rx100m7", "--phase-b-archive", str(archive))
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("29110_03.2021050601", result.stderr)
        self.assertFalse(self.output.exists())

    def test_requires_target_and_its_dependency(self):
        for options in (("--target=rx100m7",), ("--target=a7c", "--phase-b-archive", "unused")):
            with self.subTest(options=options):
                result = self.build(*options)
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertIn("--phase-b-archive", result.stderr)
                self.assertFalse(self.output.exists())

    @unittest.skipUnless(os.environ.get("RX100M7_PHASE_B_TEST_ARCHIVE"), "optional public release fixture")
    def test_released_core_and_existing_output(self):
        options = ("--target", "rx100m7", "--phase-b-archive", os.environ["RX100M7_PHASE_B_TEST_ARCHIVE"])
        result = self.build(*options)
        self.assertEqual(result.returncode, 0, result.stderr)
        core = self.output / "core.bin"
        self.assertEqual(list(self.output.iterdir()), [core])
        self.assertEqual(hashlib.sha256(core.read_bytes()).hexdigest(),
                         "4cd97a78720c356cfeaf0051d4e906c2f52384e147b0ea254b5735aed3db8ef3")
        core.write_bytes(b"existing output")
        self.assertNotEqual(self.build(*options).returncode, 0)
        self.assertEqual(core.read_bytes(), b"existing output")

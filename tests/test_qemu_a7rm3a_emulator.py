"""Structural and syntax checks for the standalone qemu-a7rm3a emulator."""

import py_compile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EMU = ROOT / "emulators" / "qemu-a7rm3a"


class TestQemuA7rm3aEmulator(unittest.TestCase):
    def test_required_standalone_files_exist(self):
        required = (
            ".gitignore",
            "README.md",
            "VERSION",
            "run.sh",
            "setup-qemu.sh",
            "patches/qemu-v10.1.0-sony-a7rm3a.patch",
            "qemu-overlay/hw/arm/sony_a7rm3a.c",
            "qemu-overlay/hw/gpio/cxd90014_gpio.c",
            "tools/a7rm3a_extract.py",
            "tools/a7rm3a_panel.html",
            "tools/a7rm3a_panel.py",
            "tools/a7rm3ashell.py",
            "tools/rebuild_wsl.sh",
            "tools/wbi.py",
            "tools/mon.py",
            "tools/moddev.py",
        )
        for rel in required:
            self.assertTrue((EMU / rel).is_file(), f"missing {rel}")

    def test_run_sh_is_standalone_and_lf(self):
        raw = (EMU / "run.sh").read_bytes()
        self.assertNotIn(b"\r\n", raw, "run.sh must use LF line endings")
        text = raw.decode("utf-8")
        self.assertIn('MACHINE="sony-a7rm3a"', text)
        self.assertIn("a7rm3a_emmc.img", text)
        self.assertNotIn("qemu-a7c", text)

    def test_shell_scripts_use_lf_line_endings(self):
        for sh in list(EMU.glob("*.sh")) + list((EMU / "tools").glob("*.sh")):
            self.assertNotIn(b"\r\n", sh.read_bytes(), f"{sh.name} must use LF line endings")

    def test_extract_is_standalone(self):
        text = (EMU / "tools" / "a7rm3a_extract.py").read_text(encoding="utf-8")
        self.assertNotIn("qemu-a7c", text)
        self.assertIn("a7rm3a_emmc.img", text)

    def test_machine_c_defines_sony_a7rm3a(self):
        text = (EMU / "qemu-overlay" / "hw" / "arm" / "sony_a7rm3a.c").read_text(encoding="utf-8")
        self.assertIn('DEFINE_MACHINE("sony-a7rm3a", sony_a7rm3a_machine_init)', text)
        self.assertIn("Sony ILCE-7RM3A", text)
        self.assertIn("a7rm3a_getenv", text)

    def test_patch_defines_config_sony_a7rm3a(self):
        text = (EMU / "patches" / "qemu-v10.1.0-sony-a7rm3a.patch").read_text(encoding="utf-8")
        self.assertIn("CONFIG_SONY_A7RM3A", text)
        self.assertIn("sony_a7rm3a.c", text)
        self.assertNotIn("CONFIG_SONY_A7C", text)

    def test_panel_html_and_py_are_a7rm3a_branded(self):
        html = (EMU / "tools" / "a7rm3a_panel.html").read_text(encoding="utf-8")
        self.assertIn("<title>ILCE-7RM3A Panel</title>", html)
        self.assertNotIn("A7C", html)
        self.assertNotIn("a7c", html)

        py = (EMU / "tools" / "a7rm3a_panel.py").read_text(encoding="utf-8")
        self.assertIn("a7rm3a_panel.html", py)
        self.assertIn("X-A7RM3A-Panel", py)
        self.assertNotIn("A7C", py)
        self.assertNotIn("a7c_panel", py)

    def test_python_tools_compile_cleanly(self):
        for py in sorted((EMU / "tools").glob("*.py")):
            py_compile.compile(str(py), doraise=True)


if __name__ == "__main__":
    unittest.main()

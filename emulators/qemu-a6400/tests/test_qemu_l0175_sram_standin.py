#!/usr/bin/env python3
"""L0175 static check: opt-in stand-in memory for the NTSC preview buffers.

The machine gets one startup property, sram-standin, default off.  When on it
backs 0xFE100000..0xFE3FFFFF with RAM and the AIF accepts a Y8 buffer whose
whole span lies in 0xFE000000..0xFE3FFFFF.  With it off, neither a region nor
a range check differs from the baseline.

Static checks only (no QEMU boot):
  S.defines               the stand-in base/size and the 1 MiB SRAM are right
  S.default_off           the machine flag is off by default
  S.startup_option        the setter refuses after machine init
  S.region_guarded        the extra RAM is created only under the flag
  S.warning_when_on       the startup warning is inside the guarded block
  S.property_registered   the machine property and description exist
  S.run_sh_wired          run.sh passes sram-standin=on from SRAM_STANDIN=1
  S.aif_property          the AIF property defaults off
  S.aif_range             stand-in acceptance is guarded and bounded
  S.aif_ram0_unchanged    the RAM0 acceptance bounds are unchanged
  S.pipeline_wiring       the machine forwards the flag to the AIF

Run from the repository root:
  python3 -m unittest emulators/qemu-a6400/tests/test_qemu_l0175_sram_standin.py -q
"""
import unittest
from pathlib import Path

MACHINE = Path("emulators/qemu-a6400/qemu-overlay/hw/arm/sony_a6400.c")
CAM = Path("emulators/qemu-a6400/qemu-overlay/hw/misc/cxd90045_cam.c")
RUN_SH = Path("emulators/qemu-a6400/run.sh")


def text(path):
    return path.read_text(errors="replace")


def block(text, marker, end="\n    }"):
    start = text.index(marker)
    return text[start:text.index(end, start)]


class L0175SramStandinTest(unittest.TestCase):
    def test_defines(self):
        t = text(MACHINE)
        self.assertIn("#define CXD90045_SRAM_BASE       0xFE000000ULL", t)
        self.assertIn("#define CXD90045_SRAM_SIZE       (1 * MiB)", t)
        self.assertIn(
            "#define CXD90045_SRAM_STANDIN_BASE 0xFE100000ULL", t)
        self.assertIn(
            "#define CXD90045_SRAM_STANDIN_SIZE (3 * MiB)", t)

    def test_default_off(self):
        t = text(MACHINE)
        self.assertRegex(
            t, r"static bool sony_a6400_sram_standin\s*;")
        self.assertRegex(
            t,
            r"static bool sony_get_sram_standin\(.*?\)\s*\{\s*"
            r"return sony_a6400_sram_standin;\s*\}")

    def test_startup_option(self):
        t = text(MACHINE)
        self.assertIn("sram-standin is a startup option", t)
        body = block(t, "static void sony_set_sram_standin(")
        self.assertIn("phase_check(PHASE_MACHINE_INITIALIZED)", body)

    def test_region_guarded(self):
        t = text(MACHINE)
        marker = "if (sony_a6400_sram_standin) {"
        body = t[t.index(marker):t.index("\n    }", t.index(marker))]
        self.assertIn('memory_region_init_ram(sram_hi, NULL, '
                      '"sony_a6400.sram-standin"', body)
        self.assertIn("CXD90045_SRAM_STANDIN_SIZE", body)
        self.assertIn("CXD90045_SRAM_STANDIN_BASE", body)
        self.assertIn("memory_region_add_subregion(sysmem", body)
        # the only guarded region uses the stand-in base, not the 1 MiB one
        self.assertNotIn("CXD90045_SRAM_BASE", body)

    def test_warning_when_on(self):
        t = text(MACHINE)
        marker = "if (sony_a6400_sram_standin) {"
        body = t[t.index(marker):t.index("\n    }", t.index(marker))]
        self.assertIn("[SRAM-STANDIN] backing", body)
        self.assertIn("stand-in memory, not proven hardware", body)

    def test_property_registered(self):
        t = text(MACHINE)
        self.assertIn('object_class_property_add_bool(OBJECT_CLASS(mc), '
                      '"sram-standin"', t)
        self.assertIn('"sram-standin",\n'
                      '        "Declared stand-in memory, default off (L0175)',
                      t)
        self.assertIn("backing beyond 1 MiB is unverified", t)

    def test_run_sh_wired(self):
        t = text(RUN_SH)
        self.assertIn('if [ "${SRAM_STANDIN:-0}" = 1 ]', t)
        self.assertIn('MACHINE="$MACHINE,sram-standin=on"', t)
        self.assertIn("not proven hardware", t)

    def test_aif_property(self):
        t = text(CAM)
        self.assertIn("bool sram_standin;", t)
        self.assertIn('DEFINE_PROP_BOOL("sram-standin", '
                      'Cxd90045AifState, sram_standin, false),', t)

    def test_aif_range(self):
        t = text(CAM)
        start = t.index("static bool aif_write_liveview_plane(")
        body = t[start:t.index("\n}", start)]
        self.assertIn("bool in_sram_standin = s->sram_standin &&", body)
        self.assertIn("base >= 0xFE000000u", body)
        self.assertIn("(uint64_t)base + span <= 0xFE400000ULL", body)
        self.assertIn("if (!in_ram0 && !in_sram_standin) {", body)

    def test_aif_ram0_unchanged(self):
        t = text(CAM)
        start = t.index("static bool aif_write_liveview_plane(")
        body = t[start:t.index("\n}", start)]
        self.assertIn("base >= 0x04800000u", body)
        self.assertIn("(uint64_t)base + span <= 0x40000000ULL", body)

    def test_pipeline_wiring(self):
        t = text(MACHINE)
        self.assertIn('qdev_prop_set_bit(aif, "sram-standin", '
                      'sony_a6400_sram_standin);', t)


if __name__ == "__main__":
    unittest.main()

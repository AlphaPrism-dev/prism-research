"""E6700011 Darwin machine (``sony-a6700-darwin``) option policy (AGENTS.md section 10).

No QEMU. Every boolean property the Darwin machine registers is classified here and in the option
manifest (``model`` = hardware model, default on with an ``=off`` control; ``stand-in`` = labelled
stand-in). A new bool property fails here until it is classified, and the manifest group must
agree with the classification.
"""

import json
import re
import unittest

from project_paths import emulator_dir, emulators_location

if emulators_location()[1] == "in-tree":
    raise unittest.SkipTest("needs a checkout of AlphaPrism-dev/emulators (docs/A6700_SESSION_SETUP.md section 0)")

QEMU = emulator_dir("qemu-a6700")
DARWIN_SRC = QEMU / "hw/arm/sony-a6700-darwin.c"

#: Darwin bool properties and their manifest group.
DARWIN_BOOLS: dict = {
    "base-timer": "model",
    "board-power-on": "model",
    "darwin-battery-sim": "stand-in",
    "darwin-exti-fm3": "model",
    "darwin-i2c-0x6b": "model",
    "darwin-mfs-fm3": "model",
    "darwin-mfs2-wire": "stand-in",
    "darwin-mfs3-i2c": "model",
    "darwin-ocu": "model",
    "darwin-pd-ccg": "model",
    "darwin-pmbus-rails": "model",
    "darwin-pmic": "model",
    "darwin-pwrmon": "model",
    "darwin-mcu-rev": "model",
    "darwin-shutter": "model",
    "nvic-level-yield": "model",
    "sio-boundary-apply": "model",
}


class DarwinOptionTests(unittest.TestCase):
    def setUp(self):
        if not DARWIN_SRC.is_file():
            self.skipTest("emulators checkout without hw/arm/sony-a6700-darwin.c")
        self.src = DARWIN_SRC.read_text(encoding="utf-8")

    def test_every_darwin_bool_property_is_classified(self):
        bools = set(re.findall(r'object_class_property_add_bool\(oc,\s*"([^"]+)"', self.src))
        self.assertEqual(bools, set(DARWIN_BOOLS))

    def test_manifest_groups_match_the_classification(self):
        machines = json.loads((QEMU / "a6700_options.json").read_text(encoding="utf-8"))["machines"]
        self.assertIn("sony-a6700-darwin", machines)
        opts = machines["sony-a6700-darwin"]
        self.assertEqual({n: opts[n]["group"] for n in DARWIN_BOOLS if n in opts}, DARWIN_BOOLS)


if __name__ == "__main__":
    unittest.main()

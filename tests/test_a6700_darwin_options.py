"""E6700011 Darwin machine (``sony-a6700-darwin``) option policy (AGENTS.md section 10).

No QEMU. The Darwin research machine registers no boolean property, so it has no hardware-model
toggle to default on and ``test_a6700_default_on`` needs no Darwin entry; a new bool property
fails here until it is classified. Its options are listed in the option manifest without a
``model`` group.
"""

import json
import re
import unittest

from project_paths import emulator_dir, emulators_location

if emulators_location()[1] == "in-tree":
    raise unittest.SkipTest("needs a checkout of AlphaPrism-dev/emulators (docs/A6700_SESSION_SETUP.md section 0)")

QEMU = emulator_dir("qemu-a6700")
DARWIN_SRC = QEMU / "hw/arm/sony-a6700-darwin.c"

#: Darwin bool properties and why they are opt-in (none yet).
DARWIN_OPT_IN: dict = {}


class DarwinOptionTests(unittest.TestCase):
    def setUp(self):
        if not DARWIN_SRC.is_file():
            self.skipTest("emulators checkout without hw/arm/sony-a6700-darwin.c")
        self.src = DARWIN_SRC.read_text(encoding="utf-8")

    def test_every_darwin_bool_property_is_classified(self):
        bools = set(re.findall(r'object_class_property_add_bool\(oc,\s*"([^"]+)"', self.src))
        self.assertEqual(bools - set(DARWIN_OPT_IN), set())

    def test_manifest_lists_the_darwin_machine_without_model_options(self):
        machines = json.loads((QEMU / "a6700_options.json").read_text(encoding="utf-8"))["machines"]
        self.assertIn("sony-a6700-darwin", machines)
        self.assertEqual([n for n, o in machines["sony-a6700-darwin"].items() if o["group"] == "model"], [])


if __name__ == "__main__":
    unittest.main()

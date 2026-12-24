"""Unit & live Unicorn 2.1.4 tests for tools/uxc_patcher.py and filmsim_hud_patch.json."""
from __future__ import annotations

import json
import unittest
from pathlib import Path

from src.a6400 import uxc_codec as uc
from tests.test_uxc_codec import _synthetic_scene_container
from tools import uxc_patcher as patcher

ROOT = Path(__file__).resolve().parents[1]
HUD_SPEC_PATH = ROOT / "mods" / "film_sims" / "uxc" / "filmsim_hud_patch.json"


class TestUxcPatcher(unittest.TestCase):
    def test_synthetic_crud_and_fail_closed_guards(self) -> None:
        raw = _synthetic_scene_container()

        # Inject + Update + Sec2 override + Remove round-trip
        spec = {
            "operations": [
                {
                    "op": "inject_widget",
                    "slot": 0,
                    "class_hash": "0x1a5a41f5",
                    "instance_hash": "0x53460001",
                    "props": [
                        {"prop_id": "0x0422571b", "args": [{"kind": "vec2", "val": [{"kind": "q16", "val": 16.0}, {"kind": "q16", "val": 428.0}]}]},
                        {"prop_id": "0x5580021f", "args": [{"kind": "q16", "val": 140.0}, {"kind": "q16", "val": 28.0}]},
                    ],
                },
                {
                    "op": "update_widget",
                    "slot": 0,
                    "instance_hash": "0x53460001",
                    "set_props": [{"prop_id": "0xa7394cc3", "args": [{"kind": "u8", "val": 1}]}],
                },
                {
                    "op": "inject_sec2_override",
                    "slot": 0,
                    "state_hash": "0xdeadbeef",
                    "instance_hash": "0x53460001",
                    "props": [{"prop_id": "0xa7394cc3", "args": [{"kind": "u8", "val": 0}]}],
                },
            ]
        }
        patched, applied = patcher.apply_patch_spec(raw, spec)
        self.assertEqual(len(applied), 3)
        c = uc.decode_container(patched)
        s0 = uc.decode_scene_record(c.records[0], expected_slot=0)
        self.assertEqual(s0["node_count"], 2)
        self.assertEqual(s0["nodes"][1]["instance_hash"], 0x53460001)
        self.assertEqual(s0["nodes"][1]["prop_count"], 3)
        self.assertEqual(s0["sec2_group_count"], 2)

        # Fail-closed duplicate instance_hash guard
        with self.assertRaises(patcher.UxcPatchError):
            patcher.apply_patch_spec(patched, {"operations": [spec["operations"][0]]})

        # Fail-closed missing instance_hash on update/remove
        with self.assertRaises(patcher.UxcPatchError):
            patcher.apply_patch_spec(patched, {"operations": [{"op": "remove_widget", "slot": 0, "instance_hash": "0x99999999"}]})

        # Remove injected widget cleanly
        removed, _ = patcher.apply_patch_spec(
            patched, {"operations": [{"op": "remove_widget", "slot": 0, "instance_hash": "0x53460001"}]}
        )
        s0_rm = uc.decode_scene_record(uc.decode_container(removed).records[0], expected_slot=0)
        self.assertEqual(s0_rm["node_count"], 1)

    def test_patch_string_color_style(self) -> None:
        c_str = uc.UxcContainer(
            magic=uc.MAGIC_UXC, outer_flags=0, o_direct=False, is_external=0,
            table_mode=0, sub_flags=0, container_id=1,
            records=[uc.encode_string_record(0x1E000000, "Old")],
        )
        p_str, _ = patcher.apply_patch_spec(
            uc.encode_container(c_str),
            {"operations": [{"op": "patch_string", "slot": 0, "text": "ClassicChrome"}]},
        )
        dec_s = uc.decode_string_record(uc.decode_container(p_str).records[0])
        self.assertEqual(dec_s["byte_len"], len("ClassicChrome"))

        c_col = uc.UxcContainer(
            magic=uc.MAGIC_UXC, outer_flags=0, o_direct=False, is_external=0,
            table_mode=0, sub_flags=0, container_id=2,
            records=[uc.encode_color_record(0x3A000000, [0, 0, 0, 255])],
        )
        p_col, _ = patcher.apply_patch_spec(
            uc.encode_container(c_col),
            {"operations": [{"op": "patch_color", "slot": 0, "rgba": [255, 180, 0, 220]}]},
        )
        self.assertEqual(uc.decode_color_record(uc.decode_container(p_col).records[0])["rgba"], [255, 180, 0, 220])

        c_st = uc.UxcContainer(
            magic=uc.MAGIC_UXC, outer_flags=0, o_direct=False, is_external=0,
            table_mode=0, sub_flags=0, container_id=3,
            records=[uc.encode_style_record({"res_id": 0x26000000, "presence_mask": 0x0006, "font_size": 16, "font_width": 8})],
        )
        p_st, _ = patcher.apply_patch_spec(
            uc.encode_container(c_st),
            {"operations": [{"op": "patch_style", "slot": 0, "font_size": 22}]},
        )
        self.assertEqual(uc.decode_style_record(uc.decode_container(p_st).records[0])["font_size"], 22)

    def test_filmsim_hud_patch_live_unicorn_viewstlrec_and_viewmovierecpatch(self) -> None:
        self.assertTrue(HUD_SPEC_PATH.is_file())
        spec = json.loads(HUD_SPEC_PATH.read_text(encoding="utf-8"))
        try:
            from tools.research import uxcscn_phase1_verify as p1
            from tools.research import uxcscn_phase2_verify as p2
            n15 = p1.resolve_nflasha15_root(ROOT)
            app_dir = n15 / "share" / "app"
            libobj_path = n15 / "lib" / "libObj.so"
        except Exception as exc:
            self.skipTest(f"local firmware unavailable in CI: {exc}")
        if not libobj_path.is_file() or not (app_dir / "viewStlrec.uxc").is_file():
            self.skipTest("local libObj.so or viewStlrec.uxc unavailable in CI")

        runner = p2.LibObjPhase2Runner(libobj_path)
        for fname, slot in (("viewStlrec.uxc", 0), ("viewmovierecpatch.uxc", 6)):
            raw = (app_dir / fname).read_bytes()
            patched, applied = patcher.apply_patch_spec(raw, spec, target_name=fname)
            self.assertEqual(len(applied), 2)
            # Verify both injected widgets exist in the target slot
            scene = uc.decode_scene_record(uc.decode_container(patched).records[slot], expected_slot=slot)
            insts = {n["instance_hash"] for n in scene["nodes"]}
            self.assertIn(0x53460001, insts)
            self.assertIn(0x53460002, insts)
            # Verify patched container live against unmodified libObj.so in Unicorn 2.1.4!
            ver = patcher.verify_patched_container_unicorn(patched, runner=runner)
            self.assertTrue(ver["container_check_ok"])
            self.assertEqual(ver["unexpected_external_imports"], 0)
            self.assertGreater(ver["props_checked_0x005c31a8"], 100)
            self.assertGreater(ver["q16_checked_0x005c21f0"], 100)


if __name__ == "__main__":
    unittest.main()

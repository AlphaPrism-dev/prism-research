"""Unit tests for tools.research.pack_mod_v2.pack_targets_table."""
from __future__ import annotations

import struct
import unittest

from src.a6400.mod_manager.smod import parse_smod
from tools.research.pack_mod_v2 import FLAG_TARGETS, pack_smod_v2, pack_targets_table


class TestPackTargetsTable(unittest.TestCase):
    def _base_spec(self, *, bss_idx_off: int | str = 0, orig_hex: str = "2de9f04788b04ff014080122") -> dict:
        return {
            "bss_idx_off": bss_idx_off,
            "targets": [
                {
                    "oril_b8": "0x644f1000",
                    "oril_bc": "0x000d0798",
                    "hooks": [
                        {
                            "lib": "libObj.so",
                            "offset": "0x200",
                            "orig_hex": orig_hex,
                            "handler_sym": "handler",
                        }
                    ],
                    "word_patches": [],
                }
            ],
        }

    def test_accepts_hex_string_bss_idx_off(self) -> None:
        blob = pack_targets_table(self._base_spec(bss_idx_off="0x10"), {"handler": 1}, code_len=64, bss_size=32)
        magic, target_count, _flags, bss_off, _res = struct.unpack_from("<IHHII", blob, 0)
        self.assertEqual(magic, 0x31544754)
        self.assertEqual(target_count, 1)
        self.assertEqual(bss_off, 0x10)

    def test_rejects_orig_hex_longer_than_16_bytes(self) -> None:
        spec = self._base_spec(orig_hex="00" * 18)
        with self.assertRaisesRegex(ValueError, "1..16 bytes"):
            pack_targets_table(spec, {"handler": 1}, code_len=64, bss_size=32)

    def test_rejects_duplicate_oril_signatures(self) -> None:
        spec = self._base_spec()
        spec["targets"].append(dict(spec["targets"][0]))
        with self.assertRaisesRegex(ValueError, "duplicates ORIL"):
            pack_targets_table(spec, {"handler": 1}, code_len=64, bss_size=32)

    def _aux_spec(self, auxes: list[int]) -> dict:
        spec = self._base_spec(bss_idx_off=0)
        spec["targets"] = []
        for aux in auxes:
            entry = dict(spec["targets"][0]) if spec["targets"] else {
                "oril_b8": "0x644f1000", "oril_bc": "0x000d0798",
                "hooks": [{"lib": "libObj.so", "offset": "0x200",
                           "orig_hex": "2de9f04788b04ff014080122", "handler_sym": "handler"}],
                "word_patches": [],
            }
            entry = dict(entry, hooks=[dict(entry["hooks"][0])])
            entry["oril_aux"] = aux
            spec["targets"].append(entry)
        return spec

    def test_aux_appendix_roundtrips_through_parse_smod(self) -> None:
        # Two entries share (oril_b8, oril_bc) with distinct +0x48 aux words (E9106):
        # the packer must emit the aux appendix and parse_smod must recover both.
        spec = self._aux_spec([0xFA005A12, 0xFA005A0E])
        code = b"\x70\x47\x00\xbf" * 16
        blob = pack_targets_table(spec, {"handler": 1}, code_len=len(code), bss_size=32)
        _magic, _cnt, _flags, _bss, aux_off = struct.unpack_from("<IHHII", blob, 0)
        self.assertEqual(aux_off, len(blob) - (4 + 2 * 4 + 4))
        mod = pack_smod_v2("Aux Test", code, 1, 1, 32, (), flags=FLAG_TARGETS) + blob
        info = parse_smod(mod, filename="AuxTest.mod")
        self.assertEqual(info.target_orils,
                         ((0x644F1000, 0x000D0798, 0xFA005A12), (0x644F1000, 0x000D0798, 0xFA005A0E)))

    def test_rejects_transitive_duplicate_aux(self) -> None:
        # Entries 0 and 2 would be indistinguishable to the loader even though
        # neighbouring pairs differ: aux 5, 6, 5 must be rejected.
        spec = self._aux_spec([5, 6, 5])
        with self.assertRaisesRegex(ValueError, "duplicates ORIL"):
            pack_targets_table(spec, {"handler": 1}, code_len=64, bss_size=32)

    def test_rejects_zero_aux_beside_duplicate_oril(self) -> None:
        spec = self._aux_spec([0, 5])
        with self.assertRaisesRegex(ValueError, "duplicates ORIL"):
            pack_targets_table(spec, {"handler": 1}, code_len=64, bss_size=32)


if __name__ == "__main__":  # pragma: no cover
    unittest.main()

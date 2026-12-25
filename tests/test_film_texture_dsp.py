#!/usr/bin/env python3
"""Unit tests for tools.research.film_texture_dsp (Pillar 3C DSP-verified film texture)."""
from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest
import zipfile

from project_paths import PROJECT_ROOT
from tools.research import film_texture_dsp as ftd

PRESETS_DIR = PROJECT_ROOT / "mods" / "film_sims" / "presets"


class TestFilmTextureDsp(unittest.TestCase):
    def test_verified_dsp_kernel_links(self) -> None:
        self.assertEqual(ftd.VERIFIED_DSP_KERNELS["sa_dcv.bin"]["sabin_magic"], "0x91130aaa")
        self.assertTrue(ftd.VERIFIED_DSP_KERNELS["sa_spica.bin"]["in_e9901"])
        self.assertTrue(ftd.VERIFIED_DSP_KERNELS["sa_kknr.bin"]["in_e9901"])
        self.assertTrue(ftd.VERIFIED_DSP_KERNELS["sa_star.bin"]["in_e9901"])
        self.assertEqual(len(ftd.FILM_TEXTURE_SABIN_TARGETS), 11)

    def test_dcv_q9_fir_validator_pass_and_fail_closed(self) -> None:
        ok = ftd.DcvQ9FirSpec(taps_q9=(-16, 128, 288, 128, -16))
        self.assertEqual(ftd.validate_dcv_q9_fir(ok), [])

        # Even tap count -> fail
        self.assertTrue(ftd.validate_dcv_q9_fir(ftd.DcvQ9FirSpec(taps_q9=(128, 128, 128, 128))))
        # DC drift > tolerance -> fail
        self.assertTrue(ftd.validate_dcv_q9_fir(ftd.DcvQ9FirSpec(taps_q9=(0, 128, 200, 128, 0))))
        # L1 overflow > 1024 -> fail
        self.assertTrue(ftd.validate_dcv_q9_fir(ftd.DcvQ9FirSpec(taps_q9=(-300, 300, 512, 300, -300))))

    def test_spica_census_validator_pass_and_fail_closed(self) -> None:
        self.assertEqual(ftd.validate_spica_census_nr(ftd.SpicaCensusNrSpec(24, 512)), [])
        self.assertTrue(ftd.validate_spica_census_nr(ftd.SpicaCensusNrSpec(300, 512)))
        self.assertTrue(ftd.validate_spica_census_nr(ftd.SpicaCensusNrSpec(24, 2000)))
        self.assertTrue(ftd.validate_spica_census_nr(ftd.SpicaCensusNrSpec(24, 512, c_tap_zero_bytes=1024)))

    def test_kknr_bilateral_validator_and_range_acc_model(self) -> None:
        spec = ftd.KknrBilateralSpec(range_lo=(0, 0, 0), range_hi=(160, 192, 192), channel_weights_q8=(160, 128, 128))
        self.assertEqual(ftd.validate_kknr_bilateral(spec), [])
        # Inverted lo > hi -> fail
        bad = ftd.KknrBilateralSpec(range_lo=(200, 0, 0), range_hi=(100, 192, 192), channel_weights_q8=(160, 128, 128))
        self.assertTrue(ftd.validate_kknr_bilateral(bad))
        # Weight > 256 -> fail
        bad_w = ftd.KknrBilateralSpec(range_lo=(0, 0, 0), range_hi=(100, 100, 100), channel_weights_q8=(300, 0, 0))
        self.assertTrue(ftd.validate_kknr_bilateral(bad_w))

        # Exact E9901 range_acc check: both halves in range [10, 50]
        va = (20 << 16) | 40
        self.assertEqual(ftd.eval_kknr_range_acc(va, 10, 50), ((20 << 8) + 1) + ((40 << 8) + 1))
        # Only upper half in range
        self.assertEqual(ftd.eval_kknr_range_acc((20 << 16) | 99, 10, 50), (20 << 8) + 1)

    def test_lfnr_simd16_and_star_rotcr64(self) -> None:
        ok_lfnr = ftd.LfnrSimd16Spec(simd16_mask=0x0F, clamp_min16=0, clamp_max16=1023, asr_shift=8, blend_q8=64)
        self.assertEqual(ftd.validate_lfnr_simd16(ok_lfnr), [])
        self.assertTrue(ftd.validate_lfnr_simd16(ftd.LfnrSimd16Spec(0x40, 0, 1023, 8, 64)))
        self.assertTrue(ftd.validate_lfnr_simd16(ftd.LfnrSimd16Spec(0x0F, 500, 100, 8, 64)))
        self.assertTrue(ftd.validate_lfnr_simd16(ftd.LfnrSimd16Spec(0x0F, 0, 1023, 20, 64)))

        # Exact E9901 sa_star.bin 0x006n rotcr 64-bit proof: (0x00000003:0x00000005) -> (0x00000001:0x80000002), T=1
        hi, lo, t_out = ftd.eval_star_rotcr64(0x00000003, 0x00000005, t_in=0)
        self.assertEqual((hi, lo, t_out), (0x00000001, 0x80000002, 1))
        self.assertEqual(ftd.validate_star_preserve(ftd.StarPreserveSpec(920, 2)), [])
        self.assertTrue(ftd.validate_star_preserve(ftd.StarPreserveSpec(920, 64)))

    def test_calibrate_all_repo_bzlook_presets_and_cli_lf_only(self) -> None:
        self.assertTrue(PRESETS_DIR.is_dir())
        rep = ftd.calibrate_preset_dir(PRESETS_DIR)
        self.assertTrue(rep["all_ok"])
        self.assertGreaterEqual(rep["preset_count"], 10)
        by_name = {p["preset_name"]: p for p in rep["presets"]}
        self.assertIn("Acros", by_name)
        # Monochrome Acros zeroes chroma KKNR weights
        self.assertEqual(tuple(by_name["Acros"]["profile"]["kknr"]["channel_weights_q8"][1:]), (0, 0))
        # All presets conserve Q9 DC gain exactly (512)
        for p in rep["presets"]:
            self.assertEqual(p["dcv_dc_sum"], ftd.DCV_Q9_SCALE)

        with tempfile.TemporaryDirectory() as tmp:
            out_p = Path(tmp) / "cal.json"
            rc = ftd.main(["--preset-dir", str(PRESETS_DIR), "--out", str(out_p)])
            self.assertEqual(rc, 0)
            raw = out_p.read_bytes()
            self.assertNotIn(b"\r", raw)
            parsed = json.loads(raw.decode("utf-8"))
            self.assertTrue(parsed["all_ok"])

            # Fail-closed on .bzlook missing intent/recipe.toml
            bad_zip = Path(tmp) / "broken.bzlook"
            with zipfile.ZipFile(bad_zip, "w") as zf:
                zf.writestr("look.toml", 'name = "Broken"\n')
            with self.assertRaises(ValueError):
                ftd.calibrate_bzlook_file(bad_zip)


if __name__ == "__main__":
    unittest.main()

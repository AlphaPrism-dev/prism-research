#!/usr/bin/env python3
"""DSP-verified film texture validator and .bzlook calibrator (Pillar 3C).

Ties Wave 3-5 SPEC_READY ZIMA SA5 DSP kernel contracts (tools/research/zima_dsp_isa.py:
E9890 sa_dcv.bin, E9894 sa_lfnr_*, E9901 sa_spica.bin / sa_kknr.bin / sa_star.bin)
to mods/film_sims/film_texture/ and .bzlook spatial-texture presets.

Every validator is strictly fail-closed: out-of-range Q9 FIR taps, inverted
bilateral range_acc bounds, invalid SIMD16 clamp_asr/mask fields, or malformed
.bzlook recipes raise ValueError (or report ok=False with explicit errors).

Usage::

    python -m tools.research.film_texture_dsp \
        --preset-dir mods/film_sims/presets \
        --out artifacts/analysis/film_texture_dsp_calibration.json
"""
from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import json
from pathlib import Path
import tomllib
from typing import Any
import zipfile

from tools.research.zima_dsp_isa import E9901_TARGET_CONTAINERS, SABIN_MAGIC

# Verified ZIMA DSP kernel constants [O] (E9890, E9894, E9901)
DCV_Q9_SCALE = 512              # Q9 unity DC gain (sa_dcv.bin)
DCV_Q9_DC_TOLERANCE = 4         # Max allowed DC gain drift in Q9 units (<= 0.78%)
DCV_Q9_MAX_L1_SUM = 1024        # Max L1 tap sum (<= 2.0x) to prevent s16 overflow
DCV_TAP_MIN = -512
DCV_TAP_MAX = 1024

SPICA_C_ZERO_BYTES = 40000      # mods/film_sims/film_texture/film_texture.c spica_c_zero.bin
SPICA_CENSUS_BITS = 8           # 3x3 Census/LBP 8-neighbor descriptor (L3:op4 shift_t0t1)
SPICA_THRESHOLD_MAX = 255

KKNR_U16_MAX = 0xFFFF           # L4/L5:op4 range_acc u16 [hi, lo] window bounds
KKNR_CHANNELS = 3               # Y, Cb, Cr bilateral channels

LFNR_SIMD16_MASK_MAX = 0x3F     # L0:op0 ra=8 set_simd16: vb & 0x3F
LFNR_SHIFT_MAX = 15             # L2/L3:op8 clamp_asr right shift range
LFNR_BLEND_MAX = 256            # Q8 blend weight [0..256]

STAR_ROTCR_BITS = 64            # sa_star.bin 0x006n rotcr 64-bit sticky shift

VERIFIED_DSP_KERNELS: dict[str, dict[str, Any]] = {
    "sa_dcv.bin": {
        "evidence": "E9890",
        "state": "SPEC_READY",
        "role": "Q9 vertical polyphase FIR filter (dcv_psf_table_*.bin)",
        "sabin_magic": f"0x{SABIN_MAGIC:08x}",
    },
    "sa_spica.bin": {
        "evidence": "E9901",
        "state": "SPEC_READY",
        "in_e9901": "sa_spica.bin" in E9901_TARGET_CONTAINERS,
        "role": "3x3 Census/LBP NR (L3:op4 shift_t0t1) + UYVY/YUV422P Musashi Y/C taps",
    },
    "sa_kknr.bin": {
        "evidence": "E9901",
        "state": "SPEC_READY",
        "in_e9901": "sa_kknr.bin" in E9901_TARGET_CONTAINERS,
        "role": "3-channel bilateral range NR (L4/L5:op4 range_acc, pe_cfg[4]=0)",
    },
    "sa_lfnr_minna0.bin": {
        "evidence": "E9894",
        "state": "SPEC_READY",
        "role": "SIMD16 2x16-bit LFNR blend (set_simd16 0x3F, clamp_asr pe_cfg[0])",
    },
    "sa_star.bin": {
        "evidence": "E9901",
        "state": "SPEC_READY",
        "in_e9901": "sa_star.bin" in E9901_TARGET_CONTAINERS,
        "role": "Point-source preservation (0x006n rotcr 64-bit sticky shift)",
    },
}

FILM_TEXTURE_SABIN_TARGETS: tuple[str, ...] = (
    "/usr/sabin/dcv_psf_table_still.bin",
    "/usr/sabin/dcv_psf_table_movie_bayer.bin",
    "/usr/sabin/dcv_psf_table_movie_4k.bin",
    "/usr/sabin/spica_musashi_still_c_tap_step1.bin",
    "/usr/sabin/spica_musashi_still_c_tap_step2.bin",
    "/usr/sabin/spica_musashi_mov_4k_c_tap_step1.bin",
    "/usr/sabin/spica_musashi_mov_4k_c_tap_step2.bin",
    "/usr/sabin/spica_musashi_still_y_tap_step1.bin",
    "/usr/sabin/spica_musashi_still_y_tap_step2.bin",
    "/usr/sabin/spica_musashi_mov_4k_y_tap_step1.bin",
    "/usr/sabin/spica_musashi_mov_4k_y_tap_step2.bin",
)


@dataclass(frozen=True)
class DcvQ9FirSpec:
    """Q9 polyphase FIR tap vector for sa_dcv.bin."""

    taps_q9: tuple[int, ...]
    dc_tolerance: int = DCV_Q9_DC_TOLERANCE


@dataclass(frozen=True)
class SpicaCensusNrSpec:
    """3x3 Census/LBP NR and Musashi Y/C tap parameters for sa_spica.bin."""

    census_threshold: int
    y_tap_gain_q9: int
    c_tap_zero_bytes: int = SPICA_C_ZERO_BYTES
    interlaced: bool = False


@dataclass(frozen=True)
class KknrBilateralSpec:
    """3-channel bilateral range_acc windows and weights for sa_kknr.bin."""

    range_lo: tuple[int, int, int]
    range_hi: tuple[int, int, int]
    channel_weights_q8: tuple[int, int, int]
    pe_cfg4_polarity: int = 0


@dataclass(frozen=True)
class LfnrSimd16Spec:
    """SIMD16 LFNR blend & clamp_asr parameters for sa_lfnr_*."""

    simd16_mask: int
    clamp_min16: int
    clamp_max16: int
    asr_shift: int
    blend_q8: int


@dataclass(frozen=True)
class StarPreserveSpec:
    """Point-source protection parameters for sa_star.bin."""

    luma_peak_threshold: int
    sticky_shift_steps: int


@dataclass(frozen=True)
class FilmTextureProfile:
    """Complete DSP-verified spatial texture profile for a film simulation preset."""

    preset_name: str
    dcv: DcvQ9FirSpec
    spica: SpicaCensusNrSpec
    kknr: KknrBilateralSpec
    lfnr: LfnrSimd16Spec
    star: StarPreserveSpec


def validate_dcv_q9_fir(spec: DcvQ9FirSpec) -> list[str]:
    """Validate Q9 FIR tap bounds, DC gain conservation, and L1 overflow ceiling."""
    errs: list[str] = []
    if len(spec.taps_q9) < 3 or len(spec.taps_q9) > 15 or len(spec.taps_q9) % 2 == 0:
        errs.append(f"DCV FIR tap count must be odd in [3, 15], got {len(spec.taps_q9)}")
    for idx, t in enumerate(spec.taps_q9):
        if not isinstance(t, int) or t < DCV_TAP_MIN or t > DCV_TAP_MAX:
            errs.append(f"DCV tap[{idx}]={t} out of Q9 range [{DCV_TAP_MIN}, {DCV_TAP_MAX}]")
    dc_sum = sum(spec.taps_q9)
    if abs(dc_sum - DCV_Q9_SCALE) > spec.dc_tolerance:
        errs.append(
            f"DCV Q9 DC sum={dc_sum} deviates from {DCV_Q9_SCALE} by > {spec.dc_tolerance}"
        )
    l1_sum = sum(abs(t) for t in spec.taps_q9)
    if l1_sum > DCV_Q9_MAX_L1_SUM:
        errs.append(f"DCV Q9 L1 tap sum={l1_sum} exceeds overflow ceiling {DCV_Q9_MAX_L1_SUM}")
    return errs


def validate_spica_census_nr(spec: SpicaCensusNrSpec) -> list[str]:
    """Validate sa_spica.bin 3x3 Census/LBP NR threshold and Musashi tap invariants."""
    errs: list[str] = []
    if not (0 <= spec.census_threshold <= SPICA_THRESHOLD_MAX):
        errs.append(
            f"SPICA census_threshold={spec.census_threshold} outside [0, {SPICA_THRESHOLD_MAX}]"
        )
    if not (0 <= spec.y_tap_gain_q9 <= DCV_Q9_MAX_L1_SUM):
        errs.append(
            f"SPICA y_tap_gain_q9={spec.y_tap_gain_q9} outside [0, {DCV_Q9_MAX_L1_SUM}]"
        )
    if spec.c_tap_zero_bytes != SPICA_C_ZERO_BYTES:
        errs.append(
            f"SPICA c_tap_zero_bytes={spec.c_tap_zero_bytes} != expected {SPICA_C_ZERO_BYTES}"
        )
    return errs


def validate_kknr_bilateral(spec: KknrBilateralSpec) -> list[str]:
    """Validate sa_kknr.bin 3-channel bilateral range_acc bounds and weights."""
    errs: list[str] = []
    if len(spec.range_lo) != KKNR_CHANNELS or len(spec.range_hi) != KKNR_CHANNELS:
        errs.append("KKNR range_lo/range_hi must have exactly 3 channels (Y, Cb, Cr)")
        return errs
    if len(spec.channel_weights_q8) != KKNR_CHANNELS:
        errs.append("KKNR channel_weights_q8 must have exactly 3 channels")
        return errs
    for ch in range(KKNR_CHANNELS):
        lo, hi, w = spec.range_lo[ch], spec.range_hi[ch], spec.channel_weights_q8[ch]
        if not (0 <= lo <= hi <= KKNR_U16_MAX):
            errs.append(f"KKNR ch[{ch}] invalid range [{lo}, {hi}] (must satisfy 0 <= lo <= hi <= 0xFFFF)")
        if not (0 <= w <= 256):
            errs.append(f"KKNR ch[{ch}] weight_q8={w} outside [0, 256]")
    if spec.pe_cfg4_polarity not in (0, 1, 2, 3):
        errs.append(f"KKNR pe_cfg4_polarity={spec.pe_cfg4_polarity} outside 2-bit [0..3]")
    return errs


def validate_lfnr_simd16(spec: LfnrSimd16Spec) -> list[str]:
    """Validate sa_lfnr_* SIMD16 mask, clamp_asr pe_cfg[0] bounds, and Q8 blend."""
    errs: list[str] = []
    if not (0 <= spec.simd16_mask <= LFNR_SIMD16_MASK_MAX):
        errs.append(f"LFNR simd16_mask=0x{spec.simd16_mask:x} exceeds 0x{LFNR_SIMD16_MASK_MAX:x}")
    if not (-32768 <= spec.clamp_min16 <= spec.clamp_max16 <= 32767):
        errs.append(
            f"LFNR clamp_asr range [{spec.clamp_min16}, {spec.clamp_max16}] invalid s16 bounds"
        )
    if not (0 <= spec.asr_shift <= LFNR_SHIFT_MAX):
        errs.append(f"LFNR asr_shift={spec.asr_shift} outside [0, {LFNR_SHIFT_MAX}]")
    if not (0 <= spec.blend_q8 <= LFNR_BLEND_MAX):
        errs.append(f"LFNR blend_q8={spec.blend_q8} outside [0, {LFNR_BLEND_MAX}]")
    return errs


def validate_star_preserve(spec: StarPreserveSpec) -> list[str]:
    """Validate sa_star.bin pinpoint threshold and 64-bit rotcr sticky shift count."""
    errs: list[str] = []
    if not (0 <= spec.luma_peak_threshold <= KKNR_U16_MAX):
        errs.append(
            f"STAR luma_peak_threshold={spec.luma_peak_threshold} outside [0, {KKNR_U16_MAX}]"
        )
    if not (0 <= spec.sticky_shift_steps <= 32):
        errs.append(f"STAR sticky_shift_steps={spec.sticky_shift_steps} outside [0, 32]")
    return errs


def validate_profile(profile: FilmTextureProfile) -> dict[str, Any]:
    """Run all 5 DSP kernel contract validators fail-closed on a FilmTextureProfile."""
    errors: list[str] = []
    errors.extend(validate_dcv_q9_fir(profile.dcv))
    errors.extend(validate_spica_census_nr(profile.spica))
    errors.extend(validate_kknr_bilateral(profile.kknr))
    errors.extend(validate_lfnr_simd16(profile.lfnr))
    errors.extend(validate_star_preserve(profile.star))
    return {
        "preset_name": profile.preset_name,
        "ok": len(errors) == 0,
        "errors": errors,
        "dcv_dc_sum": sum(profile.dcv.taps_q9),
        "dcv_l1_sum": sum(abs(t) for t in profile.dcv.taps_q9),
        "lfnr_pe_cfg0": f"0x{((profile.lfnr.clamp_min16 & 0xFFFF) << 16) | (profile.lfnr.clamp_max16 & 0xFFFF):08x}",
        "profile": asdict(profile),
    }


def eval_kknr_range_acc(va_u32: int, lo_u16: int, hi_u16: int) -> int:
    """Exact E9901 L4/L5:op4 range_acc reference model for two packed u16 halves."""
    acc = 0
    for half in ((va_u32 >> 16) & 0xFFFF, va_u32 & 0xFFFF):
        if lo_u16 <= half <= hi_u16:
            acc = (acc + (half << 8) + 1) & 0xFFFFFFFF
    return acc


def eval_star_rotcr64(hi: int, lo: int, t_in: int = 0) -> tuple[int, int, int]:
    """Exact E9901 sa_star.bin 0x006n rotcr 64-bit sticky shift right step."""
    t_mid = hi & 1
    new_hi = ((hi >> 1) | ((t_in & 1) << 31)) & 0xFFFFFFFF
    t_out = lo & 1
    new_lo = ((lo >> 1) | (t_mid << 31)) & 0xFFFFFFFF
    return new_hi, new_lo, t_out


def calibrate_recipe_texture(recipe: dict[str, Any]) -> FilmTextureProfile:
    """Derive a DSP-verified FilmTextureProfile from a .bzlook intent/recipe.toml dict."""
    name = str(recipe.get("name", "")).strip()
    if not name:
        raise ValueError("Recipe missing non-empty 'name'")
    mid_contrast = float(recipe.get("mid_contrast", 1.0))
    saturation = float(recipe.get("saturation", 1.0))
    monochrome = bool(recipe.get("monochrome", False))
    shadow_toe = float(recipe.get("shadow_toe", 0.0))

    # Derive symmetric 5-tap Q9 FIR kernel (DC sum == 512 exactly)
    # Higher mid_contrast -> gentler sharpening to avoid ringing; monochrome -> crisp micro-contrast
    edge_boost = int(round(max(-48.0, min(64.0, (mid_contrast - 1.0) * 60.0 + (20.0 if monochrome else 8.0)))))
    wing = max(-24, min(32, -edge_boost // 2))
    shoulder_tap = max(32, min(160, 128 - edge_boost))
    center_tap = DCV_Q9_SCALE - 2 * wing - 2 * shoulder_tap
    dcv = DcvQ9FirSpec(taps_q9=(wing, shoulder_tap, center_tap, shoulder_tap, wing))

    # SPICA 3x3 Census/LBP NR: tighter threshold for monochrome / deep shadows to preserve grain
    census_th = max(4, min(64, int(round(20 - (6 if monochrome else 0) + max(0.0, -shadow_toe) * 20.0))))
    y_gain_q9 = max(384, min(640, int(round(512 + (mid_contrast - 1.0) * 80.0))))
    spica = SpicaCensusNrSpec(census_threshold=census_th, y_tap_gain_q9=y_gain_q9)

    # KKNR 3-ch bilateral range_acc: zero chroma NR weight when monochrome (chroma zeroed)
    y_span = max(32, min(512, int(round(160 - (mid_contrast - 1.0) * 40.0))))
    c_span = 0 if monochrome else max(48, min(512, int(round(192 * max(0.25, min(1.5, saturation))))))
    kknr = KknrBilateralSpec(
        range_lo=(0, 0, 0),
        range_hi=(y_span, c_span, c_span),
        channel_weights_q8=(192 if monochrome else 160, 0 if monochrome else 128, 0 if monochrome else 128),
        pe_cfg4_polarity=0,
    )

    # LFNR SIMD16 blend: light grain-preserving blend
    blend_q8 = max(16, min(192, int(round(64 + max(0.0, -shadow_toe) * 64.0))))
    lfnr = LfnrSimd16Spec(
        simd16_mask=0x0F,
        clamp_min16=0,
        clamp_max16=1023,
        asr_shift=8,
        blend_q8=blend_q8,
    )

    star = StarPreserveSpec(
        luma_peak_threshold=920 if monochrome else 960,
        sticky_shift_steps=2,
    )
    return FilmTextureProfile(
        preset_name=name,
        dcv=dcv,
        spica=spica,
        kknr=kknr,
        lfnr=lfnr,
        star=star,
    )


def calibrate_bzlook_file(bzlook_path: Path) -> dict[str, Any]:
    """Load intent/recipe.toml from a .bzlook ZIP, calibrate, and validate fail-closed."""
    if not bzlook_path.is_file():
        raise FileNotFoundError(f"Missing .bzlook preset: {bzlook_path}")
    with zipfile.ZipFile(bzlook_path, "r") as zf:
        if "intent/recipe.toml" not in zf.namelist():
            raise ValueError(f"{bzlook_path.name} missing intent/recipe.toml")
        recipe = tomllib.loads(zf.read("intent/recipe.toml").decode("utf-8"))
    profile = calibrate_recipe_texture(recipe)
    result = validate_profile(profile)
    result["bzlook_file"] = bzlook_path.name
    if not result["ok"]:
        raise ValueError(f"Calibration failed DSP validation for {bzlook_path.name}: {result['errors']}")
    return result


def calibrate_preset_dir(preset_dir: Path) -> dict[str, Any]:
    """Calibrate and validate all .bzlook presets in a directory deterministically."""
    files = sorted(preset_dir.glob("*.bzlook"))
    if not files:
        raise ValueError(f"No .bzlook files found in {preset_dir}")
    results = [calibrate_bzlook_file(p) for p in files]
    return {
        "schema_version": 1,
        "dsp_kernels": VERIFIED_DSP_KERNELS,
        "sabin_targets": list(FILM_TEXTURE_SABIN_TARGETS),
        "preset_count": len(results),
        "all_ok": all(r["ok"] for r in results),
        "presets": results,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Pillar 3C DSP-verified film texture calibrator")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--bzlook", type=Path, help="Single .bzlook preset file to calibrate")
    group.add_argument("--preset-dir", type=Path, help="Directory of .bzlook presets to calibrate")
    parser.add_argument("--out", type=Path, help="Optional JSON output path (LF-only)")
    args = parser.parse_args(argv)

    if args.bzlook:
        payload = calibrate_bzlook_file(args.bzlook)
        ok = payload["ok"]
    else:
        payload = calibrate_preset_dir(args.preset_dir)
        ok = payload["all_ok"]

    text = json.dumps(payload, indent=2) + "\n"
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text, encoding="utf-8", newline="\n")
    else:
        print(text, end="")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())

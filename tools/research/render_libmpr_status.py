#!/usr/bin/env python3
"""Render the ``libmpr.so`` deep-analysis progress dashboard to SVG."""
from __future__ import annotations

import argparse
from html import escape
from pathlib import Path

try:
    from tools.research import libmpr_dashboard as dashboard
except ImportError:
    import libmpr_dashboard as dashboard  # type: ignore

DEFAULT_MAP_DIR = Path("docs/libmpr-map")
DEFAULT_OUT = Path("docs/images/libmpr-status.svg")

_METRIC_LABELS = (
    ("abi", "ELF ABI & Init", "w=15%"),
    ("exports", "Exported C++ API", "w=20%"),
    ("tags", "[TAG] Subsystems", "w=15%"),
    ("functions", ".ARM.exidx Functions", "w=30%"),
    ("imports", "External UND Imports", "w=20%"),
)


def _bar_svg(x: int, y: int, w: int, h: int, pct: float, color: str) -> str:
    fill_w = max(0.0, min(float(w), w * (pct / 100.0)))
    return (
        f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="4" fill="#21262d"/>'
        f'<rect x="{x}" y="{y}" width="{fill_w:.1f}" height="{h}" rx="4" fill="{color}"/>'
    )


def _dual_bar_svg(x: int, y: int, w: int, h: int, raw_pct: float, cur_pct: float) -> str:
    raw_w = max(0.0, min(float(w), w * (raw_pct / 100.0)))
    cur_w = max(0.0, min(float(w), w * (cur_pct / 100.0)))
    half = h // 2
    return (
        f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="4" fill="#21262d"/>'
        f'<rect x="{x}" y="{y}" width="{raw_w:.1f}" height="{half}" rx="2" fill="#39c5cf"/>'
        f'<rect x="{x}" y="{y + half}" width="{cur_w:.1f}" height="{h - half}" rx="2" fill="#3fb950"/>'
    )


def render_svg(map_dir: Path = DEFAULT_MAP_DIR) -> str:
    s = dashboard.compute_summary(map_dir)
    overall = s["overall_pct"]
    cur_overall = s.get("curated_overall_pct", overall)
    curation = s.get("curation")
    metrics = s["metrics"]
    cur_metrics = s.get("curated_metrics", metrics)
    domains = s["domains"]

    aria = f"libmpr.so deep-analysis progress: {overall:.2f}% raw"
    if curation:
        aria += f", {cur_overall:.2f}% curated"

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="920" height="824" viewBox="0 0 920 824" '
        f'role="img" aria-label="{aria}">',
        '<style>.mono{font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace}'
        '.sans{font-family:-apple-system,BlinkMacSystemFont,Segoe UI,Helvetica,Arial,sans-serif}</style>',
        '<rect width="920" height="824" rx="10" fill="#0d1117" stroke="#30363d"/>',
        '<text x="24" y="42" fill="#f0f6fc" font-size="18" font-weight="700" class="sans">'
        'ILCE-6400 libmpr.so Deep-Analysis Progress</text>',
        f'<text x="24" y="64" fill="#8b949e" font-size="12" class="mono">'
        f'ELF32 ARM | {s["image_bytes"]:,} B | sha256:{s["image_sha256"][:12]}...</text>',
    ]

    if curation:
        parts.append(
            f'<text x="896" y="44" text-anchor="end" fill="#3fb950" font-size="22" font-weight="700" '
            f'class="mono">{cur_overall:.2f}% active</text>'
        )
        parts.append(
            f'<text x="896" y="64" text-anchor="end" fill="#39c5cf" font-size="12" font-weight="600" '
            f'class="mono">{overall:.2f}% raw | -289 dead imp, -88 CLI tags, +{curation["verified_spec_ready_tags"]} tag SPEC</text>'
        )
    else:
        parts.append(
            f'<text x="876" y="66" text-anchor="end" fill="#39c5cf" font-size="28" font-weight="700" '
            f'class="mono">{overall:.2f}%</text>'
        )

    parts.extend([
        '<rect x="24" y="88" width="872" height="224" rx="8" fill="#161b22" stroke="#30363d"/>',
        '<text x="44" y="114" fill="#f0f6fc" font-size="14" font-weight="600" class="sans">'
        'Weighted Maturity Metrics (Raw vs Curated Active Denominator)</text>',
    ])

    for idx, (key, label, weight_lbl) in enumerate(_METRIC_LABELS):
        y = 148 + idx * 32
        m = metrics[key]
        cm = cur_metrics.get(key, {})
        raw_pct = m["maturity_pct"]
        cur_pct = cm.get("curated_maturity_pct", raw_pct)
        act_n = cm.get("active_denominator", m["denominator"])
        has_diff = curation and (act_n != m["denominator"] or abs(cur_pct - raw_pct) > 1e-6)

        parts.append(
            f'<text x="44" y="{y}" fill="#c9d1d9" font-size="12" font-weight="600" class="sans">'
            f'{escape(label)}</text>'
        )
        parts.append(
            f'<text x="208" y="{y}" fill="#8b949e" font-size="11" class="mono">{weight_lbl}</text>'
        )
        if has_diff:
            parts.append(_dual_bar_svg(256, y - 11, 340, 12, raw_pct, cur_pct))
            parts.append(
                f'<text x="880" y="{y}" text-anchor="end" fill="#f0f6fc" font-size="11" class="mono">'
                f'{cur_pct:5.2f}% act (n={act_n:,}) | {raw_pct:5.2f}% raw (n={m["denominator"]:,})</text>'
            )
        else:
            parts.append(_bar_svg(256, y - 11, 340, 12, raw_pct, "#39c5cf"))
            parts.append(
                f'<text x="880" y="{y}" text-anchor="end" fill="#f0f6fc" font-size="11" class="mono">'
                f'{raw_pct:6.2f}%  (n={m["denominator"]:,})</text>'
            )

    parts.append('<rect x="24" y="330" width="872" height="426" rx="8" fill="#161b22" stroke="#30363d"/>')
    parts.append(
        '<text x="44" y="358" fill="#f0f6fc" font-size="14" font-weight="600" class="sans">'
        'Domain Shards (10)</text>'
    )
    for idx, d in enumerate(domains):
        y = 394 + idx * 35
        title = f"{d['id']}  {d['title']}"
        if len(title) > 42:
            title = title[:39] + "..."
        pct = d["maturity_pct"]
        parts.append(
            f'<text x="44" y="{y}" fill="#c9d1d9" font-size="12" class="sans">{escape(title)}</text>'
        )
        parts.append(
            f'<text x="360" y="{y}" fill="#8b949e" font-size="11" class="mono">'
            f'fn={d["functions"]:,} exp={d["exports"]}</text>'
        )
        parts.append(_bar_svg(520, y - 10, 260, 10, pct, "#58a6ff"))
        parts.append(
            f'<text x="876" y="{y}" text-anchor="end" fill="#f0f6fc" font-size="12" class="mono">'
            f'{pct:6.2f}%</text>'
        )

    parts.append(
        '<text x="24" y="790" fill="#8b949e" font-size="11" class="sans">'
        'Generated by tools/research/render_libmpr_status.py from docs/libmpr-map/shards/ '
        '(formula: 0.15*ABI + 0.20*EXP + 0.15*TAG + 0.30*FUNC + 0.20*IMP)</text>'
    )
    parts.append("</svg>\n")
    return "\n".join(parts)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Render libmpr.so progress dashboard SVG.")
    ap.add_argument("--map-dir", default=str(DEFAULT_MAP_DIR))
    ap.add_argument("--out", default=str(DEFAULT_OUT))
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--write", action="store_true")
    mode.add_argument("--stdout", action="store_true")
    args = ap.parse_args(argv)

    svg = render_svg(Path(args.map_dir))
    out_path = Path(args.out)
    if args.stdout:
        print(svg, end="")
        return 0
    if args.check:
        if not out_path.exists() or out_path.read_text(encoding="utf-8") != svg:
            return 1
        return 0
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(svg, encoding="utf-8")
    print(f"wrote {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

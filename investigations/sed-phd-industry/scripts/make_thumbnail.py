#!/usr/bin/env python3
"""Draw the small preview image shown on the site's listing pages.

It is built from data/processed/sector_mix.csv (the same table as the
article's first chart), so the thumbnail can never show different numbers
from the article. Pure standard library: it writes SVG text directly.
"""

from __future__ import annotations

import csv
from pathlib import Path

ARTICLE_DIR = Path(__file__).resolve().parents[1]
SOURCE = ARTICLE_DIR / "data" / "processed" / "sector_mix.csv"
OUTPUT = ARTICLE_DIR / "sed-phd-industry.svg"

WIDTH, HEIGHT = 800, 440                       # overall image size in pixels
LEFT, RIGHT, TOP, BOTTOM = 60, 170, 30, 50     # margins around the plot area
TOP_VALUE = 60                                 # the top of the vertical axis, in percent
SERIES = [                                     # (sector, label, colour, label shift in pixels)
    ("industry", "Industry", "#eb6834", -10),
    ("academe", "Academe", "#2a78d6", 14),
]


def main() -> None:
    with SOURCE.open(encoding="utf-8", newline="") as source:
        rows = list(csv.DictReader(source))
    years = sorted({int(r["year"]) for r in rows})

    def x(year: int) -> float:
        return LEFT + (year - years[0]) / (years[-1] - years[0]) * (WIDTH - LEFT - RIGHT)

    def y(value: float) -> float:
        return HEIGHT - BOTTOM - value / TOP_VALUE * (HEIGHT - TOP - BOTTOM)

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {HEIGHT}" '
        'font-family="Inter, Arial, sans-serif" font-size="17">',
        f'<rect width="{WIDTH}" height="{HEIGHT}" fill="#F4F0E7"/>',
        f'<line x1="{LEFT}" x2="{WIDTH - RIGHT}" y1="{y(0):.1f}" y2="{y(0):.1f}" stroke="#18223C"/>',
        f'<text x="{LEFT - 8}" y="{y(50) + 6:.1f}" text-anchor="end" fill="#18223C">50%</text>',
        f'<line x1="{LEFT}" x2="{WIDTH - RIGHT}" y1="{y(50):.1f}" y2="{y(50):.1f}" stroke="#18223C" '
        'stroke-opacity="0.35" stroke-dasharray="3,4"/>',
        f'<text x="{LEFT - 8}" y="{y(0) + 6:.1f}" text-anchor="end" fill="#18223C">0</text>',
        f'<text x="{x(years[0]):.1f}" y="{HEIGHT - 18}" fill="#18223C">{years[0]}</text>',
        f'<text x="{x(years[-1]):.1f}" y="{HEIGHT - 18}" text-anchor="end" fill="#18223C">{years[-1]}</text>',
    ]
    for sector, label, colour, shift in SERIES:
        points = sorted((int(r["year"]), float(r["pct"])) for r in rows if r["sector"] == sector)
        path = " ".join(f"{x(year):.1f},{y(value):.1f}" for year, value in points)
        last_year, last_value = points[-1]
        parts += [
            f'<polyline points="{path}" fill="none" stroke="{colour}" stroke-width="5" '
            'stroke-linejoin="round" stroke-linecap="round"/>',
            f'<text x="{x(last_year) + 12:.1f}" y="{y(last_value) + 6 + shift:.1f}" fill="{colour}" '
            f'font-weight="600">{label}</text>',
        ]
    parts.append("</svg>")
    OUTPUT.write_text("\n".join(parts) + "\n", encoding="utf-8")
    print(f"Wrote {OUTPUT.relative_to(ARTICLE_DIR)}")


if __name__ == "__main__":
    main()

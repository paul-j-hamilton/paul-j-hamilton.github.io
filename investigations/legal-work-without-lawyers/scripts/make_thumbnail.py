#!/usr/bin/env python3
"""Draw the small preview image shown on the site's listing pages.

It is built from data/processed/annual_index.csv (the same table as the
article's first chart), so the thumbnail can never show different numbers
from the article. Pure standard library: it writes SVG text directly.
"""

from __future__ import annotations

import csv
from pathlib import Path

ARTICLE_DIR = Path(__file__).resolve().parents[1]
SOURCE = ARTICLE_DIR / "data" / "processed" / "annual_index.csv"
OUTPUT = ARTICLE_DIR / "legal-work-without-lawyers.svg"

WIDTH, HEIGHT = 800, 440                       # overall image size in pixels
LEFT, RIGHT, TOP, BOTTOM = 60, 250, 30, 50     # margins around the plot area
SERIES = [                                     # (series, label, colour, line width, label shift in pixels)
    ("cfpb_other", "Complaints", "#18223C", 4, 0),
    ("court_pro_se", "Lawsuits", "#2a78d6", 4, 0),
    ("appeals_pro_se", "Appeals", "#71858B", 4, -8),
    ("tm_unrepresented", "Trademarks", "#eb6834", 4, 12),
]


def main() -> None:
    with SOURCE.open(encoding="utf-8", newline="") as source:
        wanted = {series for series, *_ in SERIES}
        rows = [r for r in csv.DictReader(source) if r["series"] in wanted]
    years = sorted({int(r["fiscal_year"]) for r in rows})
    top = max(float(r["index"]) for r in rows) * 1.05

    def x(year: int) -> float:
        return LEFT + (year - years[0]) / (years[-1] - years[0]) * (WIDTH - LEFT - RIGHT)

    def y(index: float) -> float:
        return HEIGHT - BOTTOM - index / top * (HEIGHT - TOP - BOTTOM)

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {HEIGHT}" '
        'font-family="Inter, Arial, sans-serif" font-size="17">',
        f'<rect width="{WIDTH}" height="{HEIGHT}" fill="#F4F0E7"/>',
        # The baseline (index 100) and the zero line.
        f'<line x1="{LEFT}" x2="{WIDTH - RIGHT}" y1="{y(100):.1f}" y2="{y(100):.1f}" stroke="#18223C" '
        'stroke-opacity="0.35" stroke-dasharray="3,4"/>',
        f'<line x1="{LEFT}" x2="{WIDTH - RIGHT}" y1="{y(0):.1f}" y2="{y(0):.1f}" stroke="#18223C"/>',
        f'<text x="{LEFT - 8}" y="{y(100) + 6:.1f}" text-anchor="end" fill="#18223C">100</text>',
        f'<text x="{LEFT - 8}" y="{y(0) + 6:.1f}" text-anchor="end" fill="#18223C">0</text>',
        f'<text x="{x(years[0]):.1f}" y="{HEIGHT - 18}" fill="#18223C">{years[0]}</text>',
        f'<text x="{x(years[-1]):.1f}" y="{HEIGHT - 18}" text-anchor="end" fill="#18223C">{years[-1]}</text>',
    ]
    for series, label, colour, width, shift in SERIES:
        points = sorted((int(r["fiscal_year"]), float(r["index"])) for r in rows if r["series"] == series)
        path = " ".join(f"{x(year):.1f},{y(index):.1f}" for year, index in points)
        last_year, last_index = points[-1]
        parts += [
            f'<polyline points="{path}" fill="none" stroke="{colour}" stroke-width="{width}" '
            'stroke-linejoin="round" stroke-linecap="round"/>',
            f'<text x="{x(last_year) + 12:.1f}" y="{y(last_index) + 6 + shift:.1f}" fill="{colour}" '
            f'font-weight="600">{label}</text>',
        ]
    parts.append("</svg>")
    OUTPUT.write_text("\n".join(parts) + "\n", encoding="utf-8")
    print(f"Wrote {OUTPUT.relative_to(ARTICLE_DIR)}")


if __name__ == "__main__":
    main()

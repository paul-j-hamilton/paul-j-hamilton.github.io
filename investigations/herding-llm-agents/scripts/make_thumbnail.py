#!/usr/bin/env python3
"""Draw the listing-page preview: how often each kind of player follows the crowd.

Built from the same tables as the article. Pure standard library.
"""

from __future__ import annotations

import csv
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WIDTH, HEIGHT, LEFT, RIGHT = 800, 440, 270, 40
INK = "#18223C"


def main() -> None:
    with (ROOT / "data" / "processed" / "summary.csv").open(newline="") as f:
        agents = {r["model"]: float(r["herd_pct"]) for r in csv.DictReader(f)
                  if (r["game"], r["wording"], r["effort"]) == ("asymmetric", "urn", "medium")}
    with (ROOT / "data" / "human-benchmarks.csv").open(newline="") as f:
        people = next(float(r["pct"]) for r in csv.DictReader(f)
                      if r["game"] == "asymmetric" and r["measure"].startswith("followed the crowd"))
    bars = [("People", people, "#71858B"), ("Claude Haiku", agents["claude-haiku-5-5"], "#2a78d6"),
            ("Claude Opus", agents["claude-opus-5-6"], "#eb6834"),
            ("Gemini Flash-Lite", agents["gemini-3.5-flash-lite"], "#d55181"), ("Gemini Carbon", agents["gemini-4-carbon"], "#1baf7a")]
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {HEIGHT}" '
             'font-family="Inter, Arial, sans-serif" font-size="26">',
             f'<rect width="{WIDTH}" height="{HEIGHT}" fill="#F4F0E7"/>',
             f'<text x="40" y="60" fill="{INK}" font-weight="600">Followed the crowd when they should have</text>']
    for i, (label, value, colour) in enumerate(bars):
        y, width = 88 + i * 67, value / 100 * (WIDTH - LEFT - RIGHT)
        parts += [f'<text x="{LEFT - 20}" y="{y + 36}" text-anchor="end" fill="{INK}">{label}</text>',
                  f'<rect x="{LEFT}" y="{y}" width="{width:.1f}" height="54" fill="{colour}"/>',
                  f'<text x="{LEFT + width - 14:.1f}" y="{y + 36}" text-anchor="end" fill="#fff" '
                  f'font-weight="600">{value:.0f}%</text>']
    (ROOT / "herding-llm-agents.svg").write_text("\n".join(parts + ["</svg>"]) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()

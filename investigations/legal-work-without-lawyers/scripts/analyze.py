#!/usr/bin/env python3
"""Put the four headline series on one scale.

This article has no raw data of its own. Its four parts are the analyses in
investigations/pro-se-filings, pro-se-appeals, trademark-self-filing and
cfpb-complaints, and the article shows their code and reads their processed
tables directly. Those four must be built first. This script adds what the
joint section needs:

    data/processed/annual_index.csv    one row per series and fiscal year
    data/processed/monthly_index.csv   one row per headline series and month
    data/processed/facts.yml           every number quoted in the article's text,
                                       including a copy of each part's own facts

Pure standard library, no network.
"""

from __future__ import annotations

import csv
from pathlib import Path

ARTICLE_DIR = Path(__file__).resolve().parents[1]
INVESTIGATIONS = ARTICLE_DIR.parent
COURT_DIR = INVESTIGATIONS / "pro-se-filings" / "data" / "processed"
APPEALS_DIR = INVESTIGATIONS / "pro-se-appeals" / "data" / "processed"
TRADEMARK_DIR = INVESTIGATIONS / "trademark-self-filing" / "data" / "processed"
COMPLAINTS_DIR = INVESTIGATIONS / "cfpb-complaints" / "data" / "processed"
OUT_DIR = ARTICLE_DIR / "data" / "processed"

# --- snippet: decisions ---
# DECISION 1: Which years are the baseline?
# The same five fiscal years (October to September) as every part of the article.
# Every series is set to 100 at its own average over these years.
BASELINE_YEARS = range(2018, 2023)

# DECISION 2: Which years are compared?
# The appeals and trademark series start in fiscal year 2010 and the court files
# end in fiscal year 2026. The complaint series starts in fiscal year 2015, and
# is shown from there.
FIRST_YEAR, LATEST_YEAR = 2010, 2026

# DECISION 3: Which series are compared?
# (name here, venue, source folder, name in the source files, label, role, monthly file)
# "headline" is filings without a lawyer; the others are comparison groups.
SERIES = [
    ("court_pro_se", "Federal civil cases", COURT_DIR, "pro_se_other",
     "Pro se plaintiffs, non-prisoner cases", "headline", "monthly_filings.csv"),
    ("court_represented", "Federal civil cases", COURT_DIR, "represented_other",
     "Plaintiffs with a lawyer, non-prisoner cases", "comparison", None),
    ("court_prisoner", "Federal civil cases", COURT_DIR, "pro_se_prisoner",
     "Pro se prisoners", "comparison", None),
    ("appeals_pro_se", "Federal civil appeals", APPEALS_DIR, "pro_se_other",
     "Pro se appellants, non-prisoner civil appeals", "headline", "monthly_appeals.csv"),
    ("appeals_represented", "Federal civil appeals", APPEALS_DIR, "represented_other",
     "Appellants with a lawyer, non-prisoner civil appeals", "comparison", None),
    ("tm_unrepresented", "Trademark applications", TRADEMARK_DIR, "unrepresented",
     "Applications with no attorney", "headline", "monthly_filings.csv"),
    ("tm_represented", "Trademark applications", TRADEMARK_DIR, "represented",
     "Applications filed through an attorney", "comparison", None),
    ("cfpb_other", "Consumer complaints", COMPLAINTS_DIR, "other",
     "Complaints except credit reporting", "headline", "monthly_complaints.csv"),
    ("cfpb_not_web", "Consumer complaints", COMPLAINTS_DIR, "other_not_web",
     "Complaints by phone, post, fax or referral", "comparison", None),
]
# --- end snippet: decisions ---


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as source:
        return list(csv.DictReader(source))


# --- snippet: annual ---
def build_annual() -> list[dict[str, object]]:
    """Each series by fiscal year, as a count and as an index (baseline average = 100)."""
    table = []
    for name, venue, folder, source_name, label, role, monthly_file in SERIES:
        rows = [r for r in read_csv(folder / "annual_groups.csv") if r["series"] == source_name]
        # The court table calls the count "cases"; the trademark table calls it "count".
        counts = {int(r["fiscal_year"]): int(r.get("cases") or r["count"]) for r in rows}
        baseline = sum(counts[y] for y in BASELINE_YEARS) / len(BASELINE_YEARS)
        for year in range(FIRST_YEAR, LATEST_YEAR + 1):
            if year not in counts:      # the complaint series starts later
                continue
            index = round(100 * counts[year] / baseline, 1)
            # Check: the part's own index must agree with this one.
            earlier = float(next(r["index"] for r in rows if int(r["fiscal_year"]) == year))
            if abs(index - earlier) > 0.11:
                raise SystemExit(f"{name} {year}: index {index} here, {earlier} in its own analysis")
            table.append({"fiscal_year": year, "series": name, "venue": venue, "label": label,
                          "role": role, "count": counts[year], "index": index})
    return table
# --- end snippet: annual ---


# --- snippet: monthly ---
def build_monthly() -> list[dict[str, object]]:
    """The headline series by month, each divided by its own baseline monthly average.

    The smoothed trend is the HP trend already fitted in each part's own analysis;
    it is rescaled here, not fitted again.
    """
    table = []
    for name, venue, folder, source_name, label, role, monthly_file in SERIES:
        if role != "headline":
            continue
        rows = [r for r in read_csv(folder / monthly_file)
                if FIRST_YEAR <= int(r["fiscal_year"]) <= LATEST_YEAR]
        base_rows = [r for r in rows if int(r["fiscal_year"]) in BASELINE_YEARS]
        baseline = sum(int(r[source_name]) for r in base_rows) / len(base_rows)
        for r in rows:
            table.append({
                "month": r["month"], "fiscal_year": int(r["fiscal_year"]), "series": name,
                "venue": venue, "label": label, "count": int(r[source_name]),
                "index": round(100 * int(r[source_name]) / baseline, 1),
                "trend_index": round(100 * float(r[f"{source_name}_trend"]) / baseline, 1),
            })
    return table
# --- end snippet: monthly ---


# --- snippet: facts ---
def write_facts(annual: list[dict[str, object]]) -> None:
    """Every number quoted in the article's text, formatted as it appears."""
    n = lambda value: f"{round(value):,}"
    signed = lambda value: f"{value:+.0f}".replace("-", "−")
    facts: dict[str, str] = {
        "first_year": str(FIRST_YEAR), "latest_year": str(LATEST_YEAR),
        "baseline_first": str(BASELINE_YEARS[0]), "baseline_last": str(BASELINE_YEARS[-1]),
    }
    for name, *_ in SERIES:
        rows = {r["fiscal_year"]: r for r in annual if r["series"] == name}
        baseline = sum(rows[y]["count"] for y in BASELINE_YEARS) / len(BASELINE_YEARS)
        facts[f"{name}_baseline"] = n(baseline)
        facts[f"{name}_latest"] = n(rows[LATEST_YEAR]["count"])
        facts[f"{name}_ratio"] = f"{rows[LATEST_YEAR]['count'] / baseline:.1f}"
        facts[f"{name}_change_pct"] = signed(100 * (rows[LATEST_YEAR]["count"] / baseline - 1))
        for year in range(BASELINE_YEARS[-1], LATEST_YEAR + 1):
            facts[f"{name}_vs_baseline_{year}"] = signed(100 * (rows[year]["count"] / baseline - 1))
        # The first fiscal year after the baseline period with more filings than the baseline average.
        after = [y for y in range(BASELINE_YEARS[-1] + 1, LATEST_YEAR + 1) if rows[y]["count"] > baseline]
        facts[f"{name}_first_year_above"] = str(after[0]) if after else "none"
        # The highest year up to the end of the baseline period.
        before = {y: rows[y]["count"] for y in rows if y <= BASELINE_YEARS[-1]}
        peak = max(before, key=before.get)
        facts[f"{name}_pre_peak_year"] = str(peak)
        facts[f"{name}_pre_peak_vs_baseline"] = signed(100 * (before[peak] / baseline - 1))

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    lines = ["# Generated by scripts/analyze.py. Do not edit by hand.", "facts:"]
    lines += [f'  {key}: "{value}"' for key, value in facts.items()]
    # Each part's analysis calls its numbers "facts", and some names are used by
    # more than one (head_ratio, for one). Each set is copied here under its own name,
    # so the text can refer to court.head_ratio and tm.head_ratio.
    for name, folder in (("court", COURT_DIR), ("appeals", APPEALS_DIR), ("tm", TRADEMARK_DIR), ("cfpb", COMPLAINTS_DIR)):
        copied = (folder / "facts.yml").read_text(encoding="utf-8").split("\n")
        lines += [f"{name}:"] + [line for line in copied if line.startswith("  ")]
    (OUT_DIR / "facts.yml").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Wrote {len(facts):>5} facts to data/processed/facts.yml")
# --- end snippet: facts ---


def write_csv(name: str, rows: list[dict[str, object]]) -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    path = OUT_DIR / name
    with path.open("w", encoding="utf-8", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    print(f"Wrote {len(rows):>5} rows to {path.relative_to(ARTICLE_DIR)}")


def main() -> None:
    annual = build_annual()
    write_csv("annual_index.csv", annual)
    write_csv("monthly_index.csv", build_monthly())
    write_facts(annual)


if __name__ == "__main__":
    main()

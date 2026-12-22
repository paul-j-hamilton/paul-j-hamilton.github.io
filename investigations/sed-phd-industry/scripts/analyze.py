#!/usr/bin/env python3
"""Build an annual series of where new PhDs take jobs, by field.

Reads data/raw/sed-tables.csv (written by fetch_data.py) and writes the
tables and numbers the article uses:

    data/processed/annual_fields.csv   one row per year and broad field (8
                                       fields and the total), 1990-2024
    data/processed/sector_mix.csv      all fields: one row per year and sector
    data/processed/detailed_fields.csv the 14 finer fields, for the years the
                                       two latest editions print
    data/processed/overlap_check.csv   the same years taken from two editions
    data/processed/facts.yml           every number quoted in the article's text

Pure standard library, no network.
"""

from __future__ import annotations

import csv
from pathlib import Path

ARTICLE_DIR = Path(__file__).resolve().parents[1]
RAW_DIR = ARTICLE_DIR / "data" / "raw"
OUT_DIR = ARTICLE_DIR / "data" / "processed"

# --- snippet: decisions ---
# DECISION 1: Which edition supplies which year?
# Each edition prints every fifth year, ending with its own survey year. The
# five latest editions between them cover every year, so each year is taken
# from the one edition among them that prints it. The 2018 and 2019 editions
# are used only to check the result (DECISION 3).
SERIES_EDITIONS = [2020, 2021, 2022, 2023, 2024]
CHECK_EDITIONS = {2018: 2023, 2019: 2024}     # older edition -> newer edition printing the same years
FIRST_YEAR, LATEST_YEAR = 1990, 2024

# DECISION 2: Which fields?
# Editions up to 2022 group doctorates into 8 broad fields. The 2023 and 2024
# editions use 14. To get one series for every year, the 14 are added up into
# the 8. This is each of the 8, and the newer fields that make it up.
BROAD_FIELDS = {
    "life_sciences": ("Life sciences", ["agricultural_sciences", "biological_sciences", "health_sciences"]),
    "physical_earth_sciences": ("Physical and earth sciences", ["physical_sciences", "geosciences"]),
    "math_computer_sciences": ("Mathematics and computer sciences", ["mathematics_statistics", "computer_sciences"]),
    "psychology_social_sciences": ("Psychology and social sciences", ["psychology", "social_sciences"]),
    "engineering": ("Engineering", ["engineering"]),
    "education": ("Education", ["education"]),
    "humanities_arts": ("Humanities and arts", ["humanities_arts"]),
    "other": ("Other fields", ["business", "other_non_se"]),
}
DETAILED_FIELDS = {
    "agricultural_sciences": "Agricultural sciences and natural resources",
    "biological_sciences": "Biological and biomedical sciences",
    "computer_sciences": "Computer and information sciences",
    "engineering": "Engineering",
    "geosciences": "Geosciences, atmospheric and ocean sciences",
    "health_sciences": "Health sciences",
    "mathematics_statistics": "Mathematics and statistics",
    "physical_sciences": "Physical sciences",
    "psychology": "Psychology",
    "social_sciences": "Social sciences",
    "business": "Business",
    "education": "Education",
    "humanities_arts": "Humanities and arts",
    "other_non_se": "Other non-science and engineering",
}

# DECISION 3: How close must two editions be?
# Where an older edition (8 fields, as printed) and a newer one (14 fields,
# added up) both print a year, the industry share may differ by at most this
# many percentage points in any field. The script stops if it is exceeded.
MAX_OVERLAP_GAP = 0.5

# DECISION 4: Which years are compared in the text?
# 2004 is the lowest point of the industry share; 2022 and 2023 are the
# highest; 2019 is the last year before the pandemic.
LOW_YEAR, PRE_PANDEMIC_YEAR, PEAK_YEARS = 2004, 2019, (2022, 2023)

SECTORS = {"academe": "Academe", "industry": "Industry or business", "government": "Government",
           "nonprofit": "Nonprofit", "other": "Other or unknown"}
# --- end snippet: decisions ---


# --- snippet: load ---
def load() -> dict[tuple, float | None]:
    """Every value in the extract, keyed by (edition, table, measure, year, field)."""
    values = {}
    with (RAW_DIR / "sed-tables.csv").open(encoding="utf-8", newline="") as source:
        for row in csv.DictReader(source):
            key = (int(row["survey_year"]), row["table"], row["measure"], int(row["year"]), row["field"])
            values[key] = float(row["value"]) if row["value"] else None
    return values


def edition_for(year: int) -> int:
    """The edition, among the five used, that prints this year."""
    return next(e for e in SERIES_EDITIONS if (e - year) % 5 == 0)
# --- end snippet: load ---


# --- snippet: combine ---
def combine(values, edition: int, year: int, parts: list[str]) -> dict[str, object]:
    """One year's numbers for a field made of one or more printed fields.

    The tables give a count and percentages of it. Percentages cannot be
    added, so each is turned back into a count, the counts are added, and the
    percentage is taken again.
    """
    get = lambda table, measure, part: values[(edition, table, measure, year, part)]
    jobs = sum(get("sector", "us_jobs", p) for p in parts)
    row: dict[str, object] = {"us_jobs": round(jobs)}
    for sector in SECTORS:
        shares = [get("sector", f"{sector}_pct", p) for p in parts]
        if any(s is None for s in shares):          # withheld by NCSES in one of the parts
            row[f"{sector}_pct"] = ""
            continue
        count = sum(get("sector", "us_jobs", p) * s / 100 for p, s in zip(parts, shares))
        row[f"{sector}_pct"] = round(100 * count / jobs, 1)
        row[f"{sector}_jobs"] = round(count)
    # Everyone with a definite commitment who said what kind it was: a job or a postdoc.
    reported = sum(get("plans", "reported_plan", p) for p in parts)
    postdocs = sum(get("plans", "reported_plan", p) * get("plans", "postdoc_pct", p) / 100 for p in parts)
    recipients = sum(get("commitment", "recipients", p) for p in parts)
    responses = sum(get("commitment", "responses", p) for p in parts)
    definite = sum(get("commitment", "responses", p) * get("commitment", "definite_pct", p) / 100 for p in parts)
    row.update({
        "recipients": round(recipients),
        "definite_pct": round(100 * definite / responses, 1),
        "definite_plans": round(reported),
        "postdoc_pct": round(100 * postdocs / reported, 1),
        # U.S. industry jobs as a share of everyone with a definite plan, postdocs included.
        "industry_pct_of_plans": round(100 * row["industry_jobs"] / reported, 1),
        "academe_pct_of_plans": round(100 * row["academe_jobs"] / reported, 1),
    })
    return row


def build_annual(values) -> list[dict[str, object]]:
    """The 8 broad fields and the total, for every year."""
    table = []
    for year in range(FIRST_YEAR, LATEST_YEAR + 1):
        edition = edition_for(year)
        added_up = edition >= 2023
        fields = [("all", "All fields", ["all"])]
        fields += [(key, label, parts if added_up else [key]) for key, (label, parts) in BROAD_FIELDS.items()]
        for key, label, parts in fields:
            table.append({"year": year, "field": key, "label": label, "edition": edition,
                          "added_up": int(added_up and key != "all"), **combine(values, edition, year, parts)})
    return table


def build_detailed(values) -> list[dict[str, object]]:
    """The 14 finer fields, for the years the 2023 and 2024 editions print."""
    table = []
    for year in range(FIRST_YEAR, LATEST_YEAR + 1):
        edition = edition_for(year)
        if edition < 2023:
            continue
        for key, label in DETAILED_FIELDS.items():
            table.append({"year": year, "field": key, "label": label, "edition": edition,
                          **combine(values, edition, year, [key])})
    return table
# --- end snippet: combine ---


# --- snippet: check ---
def build_overlap(values) -> list[dict[str, object]]:
    """Years printed by both an older (8-field) and a newer (14-field) edition."""
    table = []
    for old, new in CHECK_EDITIONS.items():
        for year in range(old - 20, old + 1, 5):
            for key, (label, parts) in BROAD_FIELDS.items():
                printed = combine(values, old, year, [key])
                added = combine(values, new, year, parts)
                gap = round(added["industry_pct"] - printed["industry_pct"], 1)
                if abs(gap) > MAX_OVERLAP_GAP:
                    raise SystemExit(f"{label} {year}: industry share {printed['industry_pct']} in the {old} "
                                     f"edition, {added['industry_pct']} added up from the {new} edition")
                table.append({"year": year, "field": key, "label": label,
                              "older_edition": old, "newer_edition": new,
                              "us_jobs_printed": printed["us_jobs"], "us_jobs_added_up": added["us_jobs"],
                              "industry_pct_printed": printed["industry_pct"],
                              "industry_pct_added_up": added["industry_pct"], "gap": gap})
    return table
# --- end snippet: check ---


def build_sector_mix(annual) -> list[dict[str, object]]:
    table = []
    for row in annual:
        if row["field"] != "all":
            continue
        for sector, label in SECTORS.items():
            table.append({"year": row["year"], "sector": sector, "label": label,
                          "pct": row[f"{sector}_pct"], "jobs": row[f"{sector}_jobs"]})
    return table


# --- snippet: facts ---
def write_facts(annual, detailed, overlap) -> None:
    """Every number quoted in the article's text, formatted as it appears."""
    n = lambda value: f"{round(value):,}"
    pct = lambda value: f"{value:.0f}"
    signed = lambda value: f"{value:+,.0f}".replace("-", "\u2212")
    by = {(r["field"], r["year"]): r for r in annual}
    total = lambda year: by[("all", year)]
    latest, first = total(LATEST_YEAR), total(FIRST_YEAR)
    facts: dict[str, str] = {
        "first_year": str(FIRST_YEAR), "latest_year": str(LATEST_YEAR), "low_year": str(LOW_YEAR),
        "pre_pandemic_year": str(PRE_PANDEMIC_YEAR),
        "editions": str(len(SERIES_EDITIONS) + len(CHECK_EDITIONS)),
        "recipients_latest": n(latest["recipients"]), "recipients_first": n(first["recipients"]),
        "definite_pct_latest": pct(latest["definite_pct"]),
        "definite_plans_latest": n(latest["definite_plans"]),
        "us_jobs_latest": n(latest["us_jobs"]),
        "postdoc_pct_latest": pct(latest["postdoc_pct"]), "postdoc_pct_first": pct(first["postdoc_pct"]),
    }
    for year in (FIRST_YEAR, LOW_YEAR, 2014, PRE_PANDEMIC_YEAR, 2020, 2021, 2022, 2023, LATEST_YEAR):
        row = total(year)
        for sector in ("industry", "academe"):
            facts[f"{sector}_pct_{year}"] = f"{row[f'{sector}_pct']:.1f}"
            facts[f"{sector}_jobs_{year}"] = n(row[f"{sector}_jobs"])
        facts[f"us_jobs_{year}"] = n(row["us_jobs"])
        facts[f"industry_pct_of_plans_{year}"] = pct(row["industry_pct_of_plans"])
        facts[f"academe_pct_of_plans_{year}"] = pct(row["academe_pct_of_plans"])

    # The peak, and the fall since.
    years = range(FIRST_YEAR, LATEST_YEAR + 1)
    peak_share = max(years, key=lambda y: total(y)["industry_pct"])
    peak_jobs = max(years, key=lambda y: total(y)["industry_jobs"])
    facts["peak_share_year"], facts["peak_share"] = str(peak_share), f"{total(peak_share)['industry_pct']:.1f}"
    facts["peak_jobs_year"], facts["peak_jobs"] = str(peak_jobs), n(total(peak_jobs)["industry_jobs"])
    facts["industry_jobs_fall"] = n(total(peak_jobs)["industry_jobs"] - latest["industry_jobs"])
    facts["industry_jobs_fall_pct"] = pct(100 * (1 - latest["industry_jobs"] / total(peak_jobs)["industry_jobs"]))
    facts["academe_jobs_change_since_peak"] = signed(latest["academe_jobs"] - total(peak_jobs)["academe_jobs"])
    facts["us_jobs_change_since_peak"] = signed(latest["us_jobs"] - total(peak_jobs)["us_jobs"])
    facts["industry_jobs_ratio"] = f"{latest['industry_jobs'] / first['industry_jobs']:.1f}"
    facts["industry_jobs_peak_ratio"] = f"{total(peak_jobs)['industry_jobs'] / first['industry_jobs']:.1f}"
    # The first year industry took more new PhDs than academe.
    crossed = next(y for y in years if total(y)["industry_jobs"] > total(y)["academe_jobs"])
    facts["crossover_year"] = str(crossed)
    # How steady academic hiring has been.
    academe = [total(y)["academe_jobs"] for y in years]
    facts["academe_jobs_min"], facts["academe_jobs_max"] = n(min(academe)), n(max(academe))
    facts["academe_jobs_min_year"] = str(min(years, key=lambda y: total(y)["academe_jobs"]))
    facts["academe_jobs_mean"] = n(round(sum(academe) / len(academe), -2))

    for key, (label, _) in BROAD_FIELDS.items():
        for year in (FIRST_YEAR, LOW_YEAR, PRE_PANDEMIC_YEAR, 2022, 2023, LATEST_YEAR):
            row = by[(key, year)]
            facts[f"{key}_industry_pct_{year}"] = pct(row["industry_pct"])
            facts[f"{key}_industry_jobs_{year}"] = n(row["industry_jobs"])
            facts[f"{key}_postdoc_pct_{year}"] = pct(row["postdoc_pct"])
            facts[f"{key}_industry_pct_of_plans_{year}"] = pct(row["industry_pct_of_plans"])
        peak = max(by[(key, y)]["industry_pct"] for y in PEAK_YEARS)
        facts[f"{key}_fall_from_peak"] = f"{peak - by[(key, LATEST_YEAR)]['industry_pct']:.0f}"
    fell = sum(by[(k, LATEST_YEAR)]["industry_pct"] < by[(k, 2023)]["industry_pct"] for k in BROAD_FIELDS)
    facts["fields_fell_latest"], facts["fields_total"] = str(fell), str(len(BROAD_FIELDS))
    rose = sum(by[(k, LATEST_YEAR)]["industry_pct"] > by[(k, LOW_YEAR)]["industry_pct"] for k in BROAD_FIELDS)
    facts["fields_rose_since_low"] = str(rose)

    fine = {(r["field"], r["year"]): r for r in detailed}
    fine_first = min(r["year"] for r in detailed if r["edition"] == 2024)
    facts["detailed_first_year"], facts["detailed_fields"] = str(fine_first), str(len(DETAILED_FIELDS))
    for key in DETAILED_FIELDS:
        for year in (fine_first, LOW_YEAR, PRE_PANDEMIC_YEAR, 2023, LATEST_YEAR):
            facts[f"fine_{key}_industry_pct_{year}"] = pct(fine[(key, year)]["industry_pct"])
        facts[f"fine_{key}_postdoc_pct_{LATEST_YEAR}"] = pct(fine[(key, LATEST_YEAR)]["postdoc_pct"])
        facts[f"fine_{key}_industry_jobs_{LATEST_YEAR}"] = n(fine[(key, LATEST_YEAR)]["industry_jobs"])

    facts["overlap_rows"] = str(len(overlap))
    facts["overlap_max_gap"] = f"{max(abs(r['gap']) for r in overlap):.1f}"
    facts["overlap_max_jobs_gap"] = n(max(abs(r["us_jobs_added_up"] - r["us_jobs_printed"]) for r in overlap))

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    lines = ["# Generated by scripts/analyze.py. Do not edit by hand.", "facts:"]
    lines += [f'  {key}: "{value}"' for key, value in facts.items()]
    (OUT_DIR / "facts.yml").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Wrote {len(facts):>5} facts to data/processed/facts.yml")
# --- end snippet: facts ---


def write_csv(name: str, rows: list[dict[str, object]]) -> None:
    """Write rows to data/processed/<name>, with every column any row has."""
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    columns: list[str] = []
    for row in rows:
        columns += [c for c in row if c not in columns]
    with (OUT_DIR / name).open("w", encoding="utf-8", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=columns, restval="", lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    print(f"Wrote {len(rows):>5} rows to data/processed/{name}")


def main() -> None:
    values = load()
    annual = build_annual(values)
    detailed = build_detailed(values)
    overlap = build_overlap(values)
    write_csv("annual_fields.csv", annual)
    write_csv("sector_mix.csv", build_sector_mix(annual))
    write_csv("detailed_fields.csv", detailed)
    write_csv("overlap_check.csv", overlap)
    write_facts(annual, detailed, overlap)


if __name__ == "__main__":
    main()

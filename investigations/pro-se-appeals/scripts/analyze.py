#!/usr/bin/env python3
"""Turn the preserved FJC appeals extract into the tables used in the article.

This script never uses the network. It reads the count table in data/raw/
(saved by fetch_data.py) and writes to data/processed/:

- monthly_appeals.csv   new appeals each month, by who filed them, with a
                        smooth trend through the headline series
- annual_groups.csv     the same groups by fiscal year, with an index
                        (average of the baseline years = 100), and the
                        district-court series from the pro se filings analysis
- appeal_kinds.csv      every kind of appeal, pro se and represented
- circuits.csv          the headline comparison for each circuit
- case_types.csv        the headline comparison by nature of suit
- facts.yml             every number quoted in the article's text

Run:

    python3 investigations/pro-se-appeals/scripts/analyze.py

It uses only the Python standard library, so there is nothing to install.
"""

from __future__ import annotations

import csv
import json
from collections import Counter, defaultdict
from pathlib import Path

ARTICLE_DIR = Path(__file__).resolve().parents[1]
RAW_DIR = ARTICLE_DIR / "data" / "raw"
OUT_DIR = ARTICLE_DIR / "data" / "processed"
# The district-court series and the case-type labels come from the pro se
# filings analysis, which must be built first.
DISTRICT_DIR = ARTICLE_DIR.parent / "pro-se-filings" / "data" / "processed"

# --- snippet: decisions ---
# DECISION 1: What counts as a pro se appeal?
# PROSEFLE records who had no lawyer when the appeal was docketed: 0 (nobody),
# 1 (the appellant), 2 (the appellee) or 3 (both). An appeal counts as pro se
# if the appellant, the party who brought it, has no lawyer: codes 1 and 3.
PRO_SE_APPELLANT = {"1", "3"}

# DECISION 2: What counts as a new appeal?
# REOPEN is -8 for an appeal docketed for the first time. Any other value is
# an appeal that was reopened, reinstated or sent back by the Supreme Court,
# which was already counted once.
NEW_APPEAL = "-8"

# DECISION 3: What kinds of appeal are there?
# APPTYPE gives the kind. Civil appeals (3 = the United States is a party,
# 4 = private parties) come from the district-court cases counted in the pro
# se filings analysis, so they are the headline. The rest are reported apart.
APPEAL_KINDS = {
    "civil": {"3", "4"},
    "agency": {"1", "2"},                       # mostly immigration (Board of Immigration Appeals)
    "original": {"6"},                          # writs and requests to file a second habeas petition
    "bankruptcy": {"10", "11", "12"},
    "criminal": {str(code) for code in range(13, 23)},
}
KIND_LABELS = {
    "civil_other": "Civil appeals, non-prisoner",
    "civil_prisoner": "Civil appeals, prisoner petitions",
    "civil_immigration_detention": "Civil appeals, immigration detention",
    "agency": "Appeals from federal agencies",
    "original": "Original proceedings",
    "bankruptcy": "Bankruptcy appeals",
    "criminal": "Criminal appeals",
}

# DECISION 4: Prisoner and immigration-detention cases are separate groups,
# by the same nature-of-suit codes as in the district-court analysis.
PRISONER_NOS = {"510", "530", "535", "540", "550", "555", "560"}
IMMIGRATION_DETENTION_NOS = {"463"}

# DECISION 5: What is "before"?
# The same baseline as the district-court analysis: the average of fiscal
# years 2018-2022, the five years that ended before ChatGPT was released.
BASELINE_YEARS = range(2018, 2023)

# DECISION 6: How smooth is the trend line on the monthly chart?
# A Hodrick-Prescott filter with the standard value for monthly data.
HP_SMOOTHING = 129_600

# DECISION 7: How many case types are named in the chart?
TOP_CASE_TYPES = 10
# --- end snippet: decisions ---

CIRCUIT_LABELS = {"0": "D.C. Circuit", "1": "First", "2": "Second", "3": "Third", "4": "Fourth", "5": "Fifth",
                  "6": "Sixth", "7": "Seventh", "8": "Eighth", "9": "Ninth", "10": "Tenth", "11": "Eleventh"}
SERIES_LABELS = {
    "pro_se_other": "Pro se appellants, non-prisoner civil appeals",
    "represented_other": "Appellants with a lawyer, non-prisoner civil appeals",
    "pro_se_prisoner": "Pro se appellants, prisoner civil appeals",
}


# --- snippet: classify ---
def appeal_kind(appeal_type: str, nos: str) -> str | None:
    """The kind of appeal, with civil appeals split by nature of suit."""
    for kind, codes in APPEAL_KINDS.items():
        if appeal_type in codes:
            if kind != "civil":
                return kind
            if nos in PRISONER_NOS:
                return "civil_prisoner"
            if nos in IMMIGRATION_DETENTION_NOS:
                return "civil_immigration_detention"
            return "civil_other"
    return None


def series_of(row) -> str | None:
    """Which of the article's three series a row of new appeals belongs to."""
    kind, pro_se = row["kind"], row["prose"] in PRO_SE_APPELLANT
    if kind == "civil_other":
        return "pro_se_other" if pro_se else "represented_other"
    if kind == "civil_prisoner" and pro_se:
        return "pro_se_prisoner"
    return None


def fiscal_year(month: str) -> int:
    """Federal fiscal year of a "YYYY-MM" month: FY2026 is Oct 2025 - Sep 2026."""
    year, number = int(month[:4]), int(month[5:7])
    return year + 1 if number >= 10 else year
# --- end snippet: classify ---


# --- snippet: load ---
def load_rows() -> list[dict[str, object]]:
    """Read the count table, keep new appeals, and refuse to continue if it looks wrong."""
    rows, total, unclassified = [], 0, 0
    with (RAW_DIR / "idb-appeals-by-month.csv").open(encoding="utf-8", newline="") as source:
        for row in csv.DictReader(source):
            row["appeals"] = int(row["appeals"])
            total += row["appeals"]
            if row["prose"] not in {"0", "1", "2", "3"}:
                raise ValueError(f"Unexpected PROSEFLE code {row['prose']!r}")
            if row["reopen"] != NEW_APPEAL:
                continue
            row["kind"] = appeal_kind(row["appeal_type"], row["nos"])
            if row["kind"] is None:
                unclassified += row["appeals"]
                continue
            row["fiscal_year"] = fiscal_year(row["docket_month"])
            rows.append(row)
    manifest = json.loads((RAW_DIR / "manifest.json").read_text(encoding="utf-8"))
    if total != manifest["source_records"]["records_kept"]:
        raise ValueError("The count table does not add up to the manifest's record count")
    if unclassified > 0.001 * total:
        raise ValueError(f"{unclassified} appeals have a type the script does not know")
    return rows
# --- end snippet: load ---


def baseline_average(by_year) -> float:
    return sum(by_year.get(year, 0) for year in BASELINE_YEARS) / len(BASELINE_YEARS)


# --- snippet: hp-filter ---
def hp_trend(series: list[float], smoothing: float) -> list[float]:
    """Hodrick-Prescott trend of a series.

    The trend t minimises
        sum (y - t)^2  +  smoothing x sum (second difference of t)^2,
    i.e. it stays close to the data but is penalised for changing direction.
    The minimum solves the linear system (I + smoothing x D'D) t = y, where D
    takes second differences. We build that small matrix and solve it by
    Gaussian elimination, so no numerical library is needed.
    """
    n = len(series)
    # D'D for second differences, written out directly.
    matrix = [[0.0] * n for _ in range(n)]
    for i in range(n - 2):
        weights = {i: 1.0, i + 1: -2.0, i + 2: 1.0}
        for r, wr in weights.items():
            for c, wc in weights.items():
                matrix[r][c] += smoothing * wr * wc
    for i in range(n):
        matrix[i][i] += 1.0

    # Gaussian elimination. The matrix is symmetric positive definite, so no
    # pivoting is needed.
    rhs = list(series)
    for col in range(n):
        for row in range(col + 1, n):
            factor = matrix[row][col] / matrix[col][col]
            if factor:
                for k in range(col, n):
                    matrix[row][k] -= factor * matrix[col][k]
                rhs[row] -= factor * rhs[col]
    trend = [0.0] * n
    for row in reversed(range(n)):
        known = sum(matrix[row][k] * trend[k] for k in range(row + 1, n))
        trend[row] = (rhs[row] - known) / matrix[row][row]
    return trend
# --- end snippet: hp-filter ---


# --- snippet: groups ---
def build_monthly(rows) -> list[dict[str, object]]:
    """New appeals per month in each series, one row per month."""
    counts: dict[str, Counter] = defaultdict(Counter)
    for row in rows:
        series = series_of(row)
        if series:
            counts[row["docket_month"]][series] += row["appeals"]
    table = []
    for month in sorted(counts):
        cell = counts[month]
        table.append({
            "month": f"{month}-01",
            "fiscal_year": fiscal_year(month),
            **{series: cell[series] for series in SERIES_LABELS},
            # Share of new non-prisoner civil appeals brought without a lawyer.
            "pro_se_share_pct": round(100 * cell["pro_se_other"] / (cell["pro_se_other"] + cell["represented_other"]), 2),
        })
    trend = hp_trend([float(row["pro_se_other"]) for row in table], HP_SMOOTHING)
    for row, value in zip(table, trend):
        row["pro_se_other_trend"] = round(value, 1)
    return table


def build_annual(monthly) -> list[dict[str, object]]:
    """The same series by fiscal year, with an index: baseline average = 100.

    The district-court headline series is added from the pro se filings
    analysis, so the two courts can be drawn on one chart.
    """
    totals: dict[str, Counter] = defaultdict(Counter)
    for row in monthly:
        for series in SERIES_LABELS:
            totals[series][row["fiscal_year"]] += row[series]
    labels = dict(SERIES_LABELS)
    with (DISTRICT_DIR / "annual_groups.csv").open(encoding="utf-8", newline="") as source:
        for row in csv.DictReader(source):
            if row["series"] == "pro_se_other" and int(row["fiscal_year"]) in totals["pro_se_other"]:
                totals["district_pro_se"][int(row["fiscal_year"])] = int(row["cases"])
    labels["district_pro_se"] = "District courts: new pro se cases, non-prisoner"
    table = []
    for series, label in labels.items():
        base = baseline_average(totals[series])
        for year in sorted(totals[series]):
            table.append({"fiscal_year": year, "series": series, "label": label,
                          "count": totals[series][year], "index": round(100 * totals[series][year] / base, 1)})
    return table
# --- end snippet: groups ---


# --- snippet: breakdowns ---
def compare(rows, key, latest_year: int) -> dict[str, dict[str, float]]:
    """Baseline average and latest year, pro se and represented, for each value of `key`."""
    counts: dict[str, Counter] = defaultdict(Counter)
    for row in rows:
        who = "pro_se" if row["prose"] in PRO_SE_APPELLANT else "represented"
        counts[key(row)][(who, row["fiscal_year"])] += row["appeals"]
    result = {}
    for value, cell in counts.items():
        entry = {}
        for who in ("pro_se", "represented"):
            by_year = {year: cell[(who, year)] for year in range(2000, latest_year + 1)}
            entry[f"{who}_baseline"] = round(baseline_average(by_year), 1)
            entry[f"{who}_latest"] = by_year[latest_year]
            base = entry[f"{who}_baseline"]
            entry[f"{who}_ratio"] = round(by_year[latest_year] / base, 2) if base else ""
        result[value] = entry
    return result


def build_kinds(rows, latest_year: int) -> list[dict[str, object]]:
    table = compare(rows, lambda r: r["kind"], latest_year)
    return [{"kind": kind, "label": label, **table[kind]} for kind, label in KIND_LABELS.items()]


def build_circuits(rows, latest_year: int) -> list[dict[str, object]]:
    headline = [r for r in rows if r["kind"] == "civil_other"]
    table = compare(headline, lambda r: r["circuit"], latest_year)
    return [{"circuit": CIRCUIT_LABELS[code], **table[code]} for code in CIRCUIT_LABELS]


def build_case_types(rows, latest_year: int) -> list[dict[str, object]]:
    with (DISTRICT_DIR / "case_types.csv").open(encoding="utf-8", newline="") as source:
        labels = {row["nos"]: row["case_type"] for row in csv.DictReader(source)}
    headline = [r for r in rows if r["kind"] == "civil_other"]
    table = compare(headline, lambda r: r["nos"], latest_year)
    increase = sum(e["pro_se_latest"] - e["pro_se_baseline"] for e in table.values())
    result = [
        {"nos": nos, "case_type": labels.get(nos, f"Code {nos}"), **entry,
         "change": round(entry["pro_se_latest"] - entry["pro_se_baseline"], 1),
         "share_of_increase_pct": round(100 * (entry["pro_se_latest"] - entry["pro_se_baseline"]) / increase, 1)}
        for nos, entry in table.items()
    ]
    result.sort(key=lambda r: (-r["change"], r["nos"]))
    for rank, row in enumerate(result, start=1):
        row["in_chart"] = rank <= TOP_CASE_TYPES
    return result
# --- end snippet: breakdowns ---


# --- snippet: facts ---
def write_facts(rows, monthly, annual, kinds, circuits, case_types, latest_year: int) -> None:
    """Every number quoted in the article's text, formatted as it appears."""
    n = lambda value: f"{round(value):,}"
    signed = lambda value: f"{value:+.0f}".replace("-", "\u2212")
    manifest = json.loads((RAW_DIR / "manifest.json").read_text(encoding="utf-8"))
    facts: dict[str, str] = {
        "window_records": n(manifest["source_records"]["records_kept"]),
        "new_appeals": n(sum(r["appeals"] for r in rows)),
        "first_year": str(min(r["fiscal_year"] for r in monthly)),
        "latest_year": str(latest_year),
        "baseline_first": str(BASELINE_YEARS[0]), "baseline_last": str(BASELINE_YEARS[-1]),
    }
    series = {s: {r["fiscal_year"]: r for r in annual if r["series"] == s} for s in {r["series"] for r in annual}}
    for key, name in (("head", "pro_se_other"), ("rep", "represented_other"),
                      ("prisoner", "pro_se_prisoner"), ("district", "district_pro_se")):
        by_year = {y: r["count"] for y, r in series[name].items()}
        base = baseline_average(by_year)
        facts[f"{key}_baseline"] = n(base)
        facts[f"{key}_latest"] = n(by_year[latest_year])
        facts[f"{key}_ratio"] = f"{by_year[latest_year] / base:.1f}"
        facts[f"{key}_change_pct"] = signed(100 * (by_year[latest_year] / base - 1))
        for year in range(BASELINE_YEARS[-1], latest_year + 1):
            facts[f"{key}_{year}"] = n(by_year[year])
            facts[f"{key}_vs_baseline_{year}"] = signed(100 * (by_year[year] / base - 1))
    head = {y: r["count"] for y, r in series["pro_se_other"].items()}
    rep = {y: r["count"] for y, r in series["represented_other"].items()}
    district = {y: r["count"] for y, r in series["district_pro_se"].items()}
    before = {y: v for y, v in head.items() if y <= BASELINE_YEARS[-1]}
    facts["pre_min"], facts["pre_peak"] = n(min(before.values())), n(max(before.values()))
    facts["first_year_above_peak"] = str(min(y for y in head if y > BASELINE_YEARS[-1] and head[y] > max(before.values())))
    share = lambda years: 100 * sum(head[y] for y in years) / sum(head[y] + rep[y] for y in years)
    facts["share_baseline"] = f"{share(BASELINE_YEARS):.0f}"
    facts["share_latest"] = f"{share([latest_year]):.0f}"
    # Appeals for every 100 new district-court cases in the same year.
    facts["per_100_district_baseline"] = f"{100 * baseline_average(head) / baseline_average(district):.0f}"
    facts["per_100_district_latest"] = f"{100 * head[latest_year] / district[latest_year]:.0f}"

    for row in kinds:
        facts[f"kind_{row['kind']}_baseline"] = n(row["pro_se_baseline"])
        facts[f"kind_{row['kind']}_latest"] = n(row["pro_se_latest"])
        facts[f"kind_{row['kind']}_change_pct"] = signed(100 * (row["pro_se_ratio"] - 1))
    rising = [r for r in circuits if r["pro_se_latest"] > r["pro_se_baseline"]]
    ratios = sorted(r["pro_se_ratio"] for r in circuits)
    facts["circuits_total"], facts["circuits_rising"] = str(len(circuits)), str(len(rising))
    facts["circuit_min_ratio"], facts["circuit_max_ratio"] = f"{ratios[0]:.1f}", f"{ratios[-1]:.1f}"
    facts["circuit_max"] = max(circuits, key=lambda r: r["pro_se_ratio"])["circuit"]
    facts["circuit_min"] = min(circuits, key=lambda r: r["pro_se_ratio"])["circuit"]
    facts["circuits_rep_rising"] = str(sum(r["represented_latest"] > r["represented_baseline"] for r in circuits))
    top = case_types[0]
    facts["top_type"] = top["case_type"].lower()
    facts["top_type_baseline"], facts["top_type_latest"] = n(top["pro_se_baseline"]), n(top["pro_se_latest"])
    facts["top_type_share"] = f"{top['share_of_increase_pct']:.0f}"
    facts["top_case_types"] = str(TOP_CASE_TYPES)
    facts["top_case_types_share"] = f"{sum(r['share_of_increase_pct'] for r in case_types[:TOP_CASE_TYPES]):.0f}"

    lines = ["# Generated by scripts/analyze.py. Do not edit by hand.", "facts:"]
    lines += [f'  {key}: "{value}"' for key, value in facts.items()]
    (OUT_DIR / "facts.yml").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Wrote {len(facts):>5} facts to data/processed/facts.yml")
# --- end snippet: facts ---


def write_csv(name: str, rows: list[dict[str, object]]) -> None:
    """Write rows to data/processed/<name> with a header taken from the first row."""
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    rows = [{k: (str(v).lower() if isinstance(v, bool) else v) for k, v in row.items()} for row in rows]
    with (OUT_DIR / name).open("w", encoding="utf-8", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    print(f"Wrote {len(rows):>5} rows to data/processed/{name}")


def main() -> None:
    rows = load_rows()
    latest_year = max(r["fiscal_year"] for r in rows)
    monthly = build_monthly(rows)
    annual = build_annual(monthly)
    kinds = build_kinds(rows, latest_year)
    circuits = build_circuits(rows, latest_year)
    case_types = build_case_types(rows, latest_year)
    write_csv("monthly_appeals.csv", monthly)
    write_csv("annual_groups.csv", annual)
    write_csv("appeal_kinds.csv", kinds)
    write_csv("circuits.csv", circuits)
    write_csv("case_types.csv", case_types)
    write_facts(rows, monthly, annual, kinds, circuits, case_types, latest_year)


if __name__ == "__main__":
    main()

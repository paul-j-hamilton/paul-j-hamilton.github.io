#!/usr/bin/env python3
"""Turn the preserved CFPB extract into the tables used in the article.

This script never uses the network. It reads the two count tables in
data/raw/ (saved by fetch_data.py) and writes to data/processed/:

- monthly_complaints.csv   complaints each month in the headline series and
                           in credit reporting, with a smooth trend
- annual_groups.csv        the headline series, credit reporting, and the
                           headline split by how it was submitted, by fiscal
                           year, with an index (baseline average = 100)
- products.csv             the headline comparison by product
- states.csv               the headline comparison by state
- responses.csv            how companies answered, year by year
- facts.yml                every number quoted in the article's text

Run:

    python3 investigations/cfpb-complaints/scripts/analyze.py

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

# --- snippet: decisions ---
# DECISION 1: Credit reporting is its own group.
# Complaints about credit reports, and any complaint against one of the three
# national credit bureaus, grew from about 100,000 a year to several million.
# That growth began in 2020, before ChatGPT, and is concentrated on three
# companies. It is reported separately and kept out of the headline series,
# which is every other complaint.
CREDIT_REPORTING_PRODUCTS = {
    "Credit reporting",
    "Credit reporting, credit repair services, or other personal consumer reports",
    "Credit reporting or other personal consumer reports",
}

# DECISION 2: Product names are grouped into families.
# The CFPB renamed and merged its product categories in 2017 and again in
# 2023. Each old and new name is assigned to one family so that a product can
# be followed across the changes.
PRODUCT_FAMILIES = {
    "Debt collection": "Debt collection",
    "Mortgage": "Mortgage",
    "Checking or savings account": "Bank accounts",
    "Bank account or service": "Bank accounts",
    "Credit card": "Credit and prepaid cards",
    "Credit card or prepaid card": "Credit and prepaid cards",
    "Prepaid card": "Credit and prepaid cards",
    "Money transfer, virtual currency, or money service": "Money transfers and virtual currency",
    "Money transfers": "Money transfers and virtual currency",
    "Virtual currency": "Money transfers and virtual currency",
    "Student loan": "Student loans",
    "Vehicle loan or lease": "Vehicle and other consumer loans",
    "Consumer Loan": "Vehicle and other consumer loans",
    "Payday loan, title loan, personal loan, or advance loan": "Payday, title and personal loans",
    "Payday loan, title loan, or personal loan": "Payday, title and personal loans",
    "Payday loan": "Payday, title and personal loans",
    "Debt or credit management": "Other",
    "Other financial service": "Other",
}

# DECISION 3: Which years are shown?
# The CFPB began taking complaints product by product between 2011 and 2014.
# Fiscal year 2015 (from October 2014) is the first in which every product
# was open for the whole year, so the series start there.
FIRST_FISCAL_YEAR = 2015

# DECISION 4: What is "before"?
# The same baseline as the court analysis: the average of fiscal years
# 2018-2022, the five years that ended before ChatGPT was released.
BASELINE_YEARS = range(2018, 2023)

# DECISION 5: How smooth is the trend line on the monthly chart?
# A Hodrick-Prescott filter with the standard value for monthly data.
HP_SMOOTHING = 129_600

# DECISION 6: Which complaints came through the website?
# "Web" is the CFPB's online form. Everything else arrived by phone, post,
# fax, or as a referral from another agency.
WEB = "Web"

# DECISION 7: Which responses count as relief?
RELIEF = {"Closed with monetary relief", "Closed with non-monetary relief", "Closed with relief"}
MONETARY_RELIEF = {"Closed with monetary relief"}
# --- end snippet: decisions ---

SERIES_LABELS = {
    "other": "All complaints except credit reporting",
    "credit_reporting": "Credit reporting, and complaints against the three credit bureaus",
    "other_web": "Except credit reporting: submitted on the website",
    "other_not_web": "Except credit reporting: phone, post, fax or referral",
}
STATES = {"AL", "AK", "AZ", "AR", "CA", "CO", "CT", "DE", "DC", "FL", "GA", "HI", "ID", "IL", "IN", "IA", "KS",
          "KY", "LA", "ME", "MD", "MA", "MI", "MN", "MS", "MO", "MT", "NE", "NV", "NH", "NJ", "NM", "NY", "NC",
          "ND", "OH", "OK", "OR", "PA", "RI", "SC", "SD", "TN", "TX", "UT", "VT", "VA", "WA", "WV", "WI", "WY"}


# --- snippet: classify ---
def is_credit_reporting(row) -> bool:
    return row["product"] in CREDIT_REPORTING_PRODUCTS or row["credit_bureau"] == "yes"


def fiscal_year(month: str) -> int:
    """Federal fiscal year of a "YYYY-MM" month: FY2026 is Oct 2025 - Sep 2026."""
    year, number = int(month[:4]), int(month[5:7])
    return year + 1 if number >= 10 else year
# --- end snippet: classify ---


# --- snippet: load ---
def read_raw(name: str) -> list[dict[str, object]]:
    with (RAW_DIR / name).open(encoding="utf-8", newline="") as source:
        rows = list(csv.DictReader(source))
    for row in rows:
        row["complaints"] = int(row["complaints"])
        row["fiscal_year"] = int(row["fiscal_year"]) if "fiscal_year" in row else fiscal_year(row["month"])
        if not is_credit_reporting(row) and row["product"] not in PRODUCT_FAMILIES:
            raise ValueError(f"Product without a family: {row['product']!r}")
    return rows


def load_month_rows() -> list[dict[str, object]]:
    """Read the month table and refuse to continue if it looks wrong."""
    rows = read_raw("cfpb-complaints-by-month.csv")
    manifest = json.loads((RAW_DIR / "manifest.json").read_text(encoding="utf-8"))
    if sum(r["complaints"] for r in rows) != manifest["source_records"]["records_kept"]:
        raise ValueError("The month table does not add up to the manifest's record count")
    return [r for r in rows if r["fiscal_year"] >= FIRST_FISCAL_YEAR]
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
def build_monthly(month_rows) -> list[dict[str, object]]:
    """Complaints per month in each series, one row per month."""
    counts: dict[str, Counter] = defaultdict(Counter)
    for row in month_rows:
        cell = counts[row["month"]]
        if is_credit_reporting(row):
            cell["credit_reporting"] += row["complaints"]
        else:
            cell["other"] += row["complaints"]
            cell["other_web" if row["submitted_via"] == WEB else "other_not_web"] += row["complaints"]
    table = [{"month": f"{month}-01", "fiscal_year": fiscal_year(month),
              **{series: counts[month][series] for series in SERIES_LABELS}} for month in sorted(counts)]
    trend = hp_trend([float(row["other"]) for row in table], HP_SMOOTHING)
    for row, value in zip(table, trend):
        row["other_trend"] = round(value, 1)
    return table


def build_annual(monthly, latest_year: int) -> list[dict[str, object]]:
    """The same series by fiscal year, with an index: baseline average = 100."""
    totals: dict[str, Counter] = defaultdict(Counter)
    for row in monthly:
        if row["fiscal_year"] <= latest_year:           # the months after it are a part-year
            for series in SERIES_LABELS:
                totals[series][row["fiscal_year"]] += row[series]
    table = []
    for series, label in SERIES_LABELS.items():
        base = baseline_average(totals[series])
        for year in sorted(totals[series]):
            table.append({"fiscal_year": year, "series": series, "label": label,
                          "count": totals[series][year], "index": round(100 * totals[series][year] / base, 1)})
    return table
# --- end snippet: groups ---


# --- snippet: breakdowns ---
def compare(rows, key, latest_year: int) -> list[dict[str, object]]:
    """Baseline average and latest year of the headline series, for each value of `key`."""
    counts: dict[str, Counter] = defaultdict(Counter)
    for row in rows:
        if not is_credit_reporting(row):
            counts[key(row)][row["fiscal_year"]] += row["complaints"]
    increase = sum(cell[latest_year] - baseline_average(cell) for cell in counts.values())
    table = []
    for value, cell in counts.items():
        base = baseline_average(cell)
        table.append({"baseline": round(base, 1), "latest": cell[latest_year],
                      "change": round(cell[latest_year] - base, 1),
                      "ratio": round(cell[latest_year] / base, 2) if base else "",
                      "share_of_increase_pct": round(100 * (cell[latest_year] - base) / increase, 1), "key": value})
    return sorted(table, key=lambda r: (-r["change"], r["key"]))


def build_products(month_rows, latest_year: int) -> list[dict[str, object]]:
    table = compare(month_rows, lambda r: PRODUCT_FAMILIES[r["product"]], latest_year)
    return [{"product": row.pop("key"), **row} for row in table]


def build_states(state_rows, latest_year: int) -> list[dict[str, object]]:
    rows = [r for r in state_rows if r["state"] in STATES]
    table = compare(rows, lambda r: r["state"], latest_year)
    return [{"state": row.pop("key"), **row} for row in table]


def build_responses(month_rows, latest_year: int) -> list[dict[str, object]]:
    """How companies answered the headline complaints, by the year the complaint was received."""
    counts: dict[int, Counter] = defaultdict(Counter)
    for row in month_rows:
        if is_credit_reporting(row) or row["fiscal_year"] > latest_year:
            continue
        cell = counts[row["fiscal_year"]]
        cell["all"] += row["complaints"]
        cell["relief"] += row["complaints"] * (row["company_response"] in RELIEF)
        cell["monetary"] += row["complaints"] * (row["company_response"] in MONETARY_RELIEF)
    return [{"fiscal_year": year, "complaints": cell["all"], "with_relief": cell["relief"],
             "with_monetary_relief": cell["monetary"],
             "relief_pct": round(100 * cell["relief"] / cell["all"], 1),
             "monetary_relief_pct": round(100 * cell["monetary"] / cell["all"], 1)}
            for year, cell in sorted(counts.items())]
# --- end snippet: breakdowns ---


# --- snippet: facts ---
def peak_month(month_rows, monthly) -> dict[str, str]:
    """The single largest month of the headline series, and the product behind it."""
    n = lambda value: f"{round(value):,}"
    peak = max(monthly, key=lambda r: r["other"])
    key = peak["month"][:7]
    by_product: Counter = Counter()
    year_before: Counter = Counter()
    for row in month_rows:
        if is_credit_reporting(row):
            continue
        family = PRODUCT_FAMILIES[row["product"]]
        if row["month"] == key:
            by_product[family] += row["complaints"]
        elif f"{int(key[:4]) - 1}{key[4:]}" <= row["month"] < key:
            year_before[family] += row["complaints"]
    product, count = by_product.most_common(1)[0]
    year, month = int(key[:4]), int(key[5:7])
    names = "January February March April May June July August September October November December".split()
    return {
        "peak_month": f"{names[month - 1]} {year}", "peak_month_count": n(peak["other"]),
        "peak_fiscal_year": str(fiscal_year(key)),
        "peak_product": product.lower(), "peak_product_count": n(count),
        "peak_product_usual": n(year_before[product] / 12),
        "peak_excess": n(count - year_before[product] / 12),
    }


def write_facts(monthly, annual, products, states, responses, latest_year: int, extra=None) -> None:
    """Every number quoted in the article's text, formatted as it appears."""
    n = lambda value: f"{round(value):,}"
    signed = lambda value: f"{value:+.0f}".replace("-", "\u2212")
    manifest = json.loads((RAW_DIR / "manifest.json").read_text(encoding="utf-8"))
    facts: dict[str, str] = {
        "source_records": n(manifest["source_records"]["records_read"]),
        "window_records": n(manifest["source_records"]["records_kept"]),
        "first_year": str(FIRST_FISCAL_YEAR), "latest_year": str(latest_year),
        "baseline_first": str(BASELINE_YEARS[0]), "baseline_last": str(BASELINE_YEARS[-1]),
    }
    counts = {s: {r["fiscal_year"]: r["count"] for r in annual if r["series"] == s} for s in SERIES_LABELS}
    for series in SERIES_LABELS:
        by_year, base = counts[series], baseline_average(counts[series])
        facts[f"{series}_baseline"], facts[f"{series}_latest"] = n(base), n(by_year[latest_year])
        ratio = by_year[latest_year] / base
        facts[f"{series}_ratio"] = f"{ratio:.1f}" if ratio < 10 else f"{ratio:.0f}"
        facts[f"{series}_change_pct"] = signed(100 * (ratio - 1))
        for year in sorted(by_year):
            facts[f"{series}_{year}"] = n(by_year[year])
            facts[f"{series}_vs_baseline_{year}"] = signed(100 * (by_year[year] / base - 1))
    other = counts["other"]
    before = {y: v for y, v in other.items() if y <= BASELINE_YEARS[-1]}
    facts["pre_min"], facts["pre_peak"] = n(min(before.values())), n(max(before.values()))
    facts["other_monthly_baseline"] = n(baseline_average(other) / 12)
    facts["other_monthly_latest"] = n(other[latest_year] / 12)
    facts.update(extra or {})
    credit = counts["credit_reporting"]
    facts["credit_2019"], facts["credit_share_latest"] = n(credit[2019]), f"{100 * credit[latest_year] / (credit[latest_year] + other[latest_year]):.0f}"
    facts["credit_share_baseline"] = f"{100 * baseline_average(credit) / (baseline_average(credit) + baseline_average(other)):.0f}"
    facts["web_share_baseline"] = f"{100 * baseline_average(counts['other_web']) / baseline_average(other):.0f}"
    facts["web_share_latest"] = f"{100 * counts['other_web'][latest_year] / other[latest_year]:.0f}"

    named = [row for row in products if row["product"] != "Other"]     # "Other" had no baseline
    for row in named:
        key = row["product"].split(",")[0].split(" and ")[0].lower().replace(" ", "_")
        facts[f"product_{key}_baseline"], facts[f"product_{key}_latest"] = n(row["baseline"]), n(row["latest"])
        facts[f"product_{key}_ratio"] = f"{row['ratio']:.1f}"
        facts[f"product_{key}_share"] = f"{row['share_of_increase_pct']:.0f}"
    facts["products_total"] = str(len(named))
    facts["products_rising"] = str(sum(r["latest"] > r["baseline"] for r in named))
    facts["products_tripled"] = str(sum(r["ratio"] >= 3 for r in named))
    facts["product_top"] = products[0]["product"].lower()
    # The same comparison with the largest product left out.
    rest = [r for r in named if r["product"] != products[0]["product"]]
    facts["rest_products_total"] = str(len(rest))
    facts["rest_products_tripled"] = str(sum(r["ratio"] >= 3 for r in rest))
    facts["rest_ratio"] = f"{sum(r['latest'] for r in rest) / sum(r['baseline'] for r in rest):.1f}"

    ratios = sorted(r["ratio"] for r in states)
    facts["states_total"], facts["states_rising"] = str(len(states)), str(sum(r["latest"] > r["baseline"] for r in states))
    facts["states_doubled"] = str(sum(r["ratio"] >= 2 for r in states))
    facts["state_median_ratio"] = f"{ratios[len(ratios) // 2]:.1f}"
    facts["state_min_ratio"], facts["state_max_ratio"] = f"{ratios[0]:.1f}", f"{ratios[-1]:.1f}"
    facts["state_max"] = max(states, key=lambda r: r["ratio"])["state"]

    by_year = {r["fiscal_year"]: r for r in responses}
    base = [by_year[y] for y in BASELINE_YEARS]
    facts["relief_baseline"] = f"{100 * sum(r['with_relief'] for r in base) / sum(r['complaints'] for r in base):.0f}"
    facts["monetary_baseline"] = f"{100 * sum(r['with_monetary_relief'] for r in base) / sum(r['complaints'] for r in base):.0f}"
    facts["monetary_count_baseline"] = n(sum(r["with_monetary_relief"] for r in base) / len(base))
    facts["monetary_count_latest"] = n(by_year[latest_year]["with_monetary_relief"])
    for year in range(BASELINE_YEARS[-1] + 1, latest_year + 1):
        facts[f"relief_{year}"] = f"{by_year[year]['relief_pct']:.0f}"
        facts[f"monetary_{year}"] = f"{by_year[year]['monetary_relief_pct']:.0f}"

    lines = ["# Generated by scripts/analyze.py. Do not edit by hand.", "facts:"]
    lines += [f'  {key}: "{value}"' for key, value in facts.items()]
    (OUT_DIR / "facts.yml").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Wrote {len(facts):>5} facts to data/processed/facts.yml")
# --- end snippet: facts ---


def write_csv(name: str, rows: list[dict[str, object]]) -> None:
    """Write rows to data/processed/<name> with a header taken from the first row."""
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    with (OUT_DIR / name).open("w", encoding="utf-8", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    print(f"Wrote {len(rows):>5} rows to data/processed/{name}")


def main() -> None:
    month_rows = load_month_rows()
    # The last fiscal year with all twelve months in the file.
    months_in = Counter(fiscal_year(m) for m in {r["month"] for r in month_rows})
    latest_year = max(year for year, months in months_in.items() if months == 12)
    monthly = build_monthly(month_rows)
    annual = build_annual(monthly, latest_year)
    products = build_products(month_rows, latest_year)
    states = build_states(read_raw("cfpb-complaints-by-state.csv"), latest_year)
    responses = build_responses(month_rows, latest_year)
    write_csv("monthly_complaints.csv", monthly)
    write_csv("annual_groups.csv", annual)
    write_csv("products.csv", products)
    write_csv("states.csv", states)
    write_csv("responses.csv", responses)
    write_facts(monthly, annual, products, states, responses, latest_year, peak_month(month_rows, monthly))


if __name__ == "__main__":
    main()

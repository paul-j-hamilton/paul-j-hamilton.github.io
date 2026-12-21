#!/usr/bin/env python3
"""Turn the committed extract into the tables and facts the article uses.

Reads the five tables of counts in data/raw/ (written by fetch_data.py) and
writes data/processed/: one CSV per chart, and facts.yml, which holds every
number quoted in the article's text. Nothing here touches the network.

    python3 investigations/trademark-self-filing/scripts/analyze.py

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
# The court series comes from the pro se investigation's own processed table.
PRO_SE_ANNUAL = ARTICLE_DIR.parent / "pro-se-filings" / "data" / "processed" / "annual_groups.csv"

# --- snippet: decisions ---
# The baseline: the five federal fiscal years that ended before ChatGPT was
# released on 30 November 2022 (October 2017 to September 2022). The same
# years are the baseline in the pro se filings article.
BASELINE_YEARS = range(2018, 2023)
CHATGPT_RELEASE = "2022-11-30"
# The last complete fiscal year in the data (October 2025 to September 2026).
LATEST_YEAR = 2026

# The data stop on 30 November 2026. An outcome measured "within 24 months of
# filing" is only known for applications filed by 30 November 2024, so the
# last complete quarter of filings is July to September 2024.
LAST_QUARTER_WITH_24_MONTHS = "2024-07"
# The examiner's first decision arrives four to ten months after filing. It
# is shown for quarters that ended at least eight months before the data
# stop, so the last one is January to March 2026.
LAST_QUARTER_WITH_FIRST_DECISION = "2026-01"

# Standard smoothing value for monthly data (Ravn and Uhlig, 2002).
HP_SMOOTHING = 129_600

# The 50 states and the District of Columbia.
STATES = {
    "AL", "AK", "AZ", "AR", "CA", "CO", "CT", "DE", "DC", "FL", "GA", "HI", "ID", "IL", "IN", "IA", "KS",
    "KY", "LA", "ME", "MD", "MA", "MI", "MN", "MS", "MO", "MT", "NE", "NV", "NH", "NJ", "NM", "NY", "NC",
    "ND", "OH", "OK", "OR", "PA", "RI", "SC", "SD", "TN", "TX", "UT", "VT", "VA", "WA", "WV", "WI", "WY",
}
# --- end snippet: decisions ---

KIND_LABELS = {
    "individual": "Individual",
    "llc": "Limited liability company",
    "corporation": "Corporation",
    "other": "Other (partnerships, trusts, associations, ...)",
}

# Short descriptions of the 45 international (Nice) classes.
CLASS_LABELS = {
    "001": "Chemicals", "002": "Paints", "003": "Cosmetics and cleaning products",
    "004": "Lubricants and fuels", "005": "Pharmaceuticals and supplements", "006": "Metal goods",
    "007": "Machinery", "008": "Hand tools", "009": "Electronics and software",
    "010": "Medical devices", "011": "Appliances and lighting", "012": "Vehicles",
    "013": "Firearms", "014": "Jewelry", "015": "Musical instruments",
    "016": "Paper goods and printed matter", "017": "Rubber and plastic goods", "018": "Leather goods and bags",
    "019": "Building materials", "020": "Furniture", "021": "Housewares",
    "022": "Ropes and fibers", "023": "Yarns", "024": "Fabrics and linens",
    "025": "Clothing", "026": "Sewing notions", "027": "Floor coverings",
    "028": "Toys and sporting goods", "029": "Meats and processed foods", "030": "Staple foods",
    "031": "Fresh produce and pet food", "032": "Beers and soft drinks", "033": "Wines and spirits",
    "034": "Smokers' articles", "035": "Advertising, retail and business services",
    "036": "Insurance and financial services", "037": "Construction and repair",
    "038": "Telecommunications", "039": "Transport and storage", "040": "Treatment of materials",
    "041": "Education and entertainment", "042": "Software and technology services",
    "043": "Restaurants and hotels", "044": "Medical and beauty services",
    "045": "Legal, security and personal services",
}


def read_raw(name: str) -> list[dict[str, str]]:
    with (RAW_DIR / name).open(encoding="utf-8", newline="") as source:
        return list(csv.DictReader(source))


def fiscal_year(month: str) -> int:
    """Federal fiscal year of a "YYYY-MM" month: FY2026 is October 2025 to September 2026."""
    year, mon = int(month[:4]), int(month[5:7])
    return year + 1 if mon >= 10 else year


def baseline_average(by_year: dict[int, int]) -> float:
    return sum(by_year[year] for year in BASELINE_YEARS) / len(BASELINE_YEARS)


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
    matrix = [[0.0] * n for _ in range(n)]
    for i in range(n - 2):
        weights = {i: 1.0, i + 1: -2.0, i + 2: 1.0}
        for r, wr in weights.items():
            for c, wc in weights.items():
                matrix[r][c] += smoothing * wr * wc
    for i in range(n):
        matrix[i][i] += 1.0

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
    """Applications from U.S. applicants per month, with and without an attorney."""
    counts: dict[str, Counter] = defaultdict(Counter)
    for row in month_rows:
        n = int(row["applications"])
        if row["us_applicant"] == "1":
            group = "unrepresented" if row["unrepresented"] == "1" else "represented"
            counts[row["filing_month"]][group] += n
            if group == "unrepresented":
                counts[row["filing_month"]][row["applicant_kind"]] += n
        else:
            counts[row["filing_month"]]["foreign"] += n
            counts[row["filing_month"]]["foreign_unrepresented"] += n * (row["unrepresented"] == "1")
    table = []
    for month in sorted(counts):
        cell = counts[month]
        table.append({
            "month": f"{month}-01",
            "fiscal_year": fiscal_year(month),
            "unrepresented": cell["unrepresented"],
            "represented": cell["represented"],
            "unrepresented_share_pct": round(100 * cell["unrepresented"] / (cell["unrepresented"] + cell["represented"]), 2),
            **{f"unrepresented_{kind}": cell[kind] for kind in KIND_LABELS},
            "foreign": cell["foreign"],
            "foreign_unrepresented_share_pct": round(100 * cell["foreign_unrepresented"] / cell["foreign"], 2),
        })
    for column in ("unrepresented", "unrepresented_share_pct"):
        trend = hp_trend([float(row[column]) for row in table], HP_SMOOTHING)
        for row, value in zip(table, trend):
            row[f"{column}_trend"] = round(value, 2)
    return table


def build_annual(monthly) -> list[dict[str, object]]:
    """The two groups by fiscal year, with an index (baseline average = 100),
    alongside the pro se court series from the earlier article."""
    totals: dict[str, Counter] = defaultdict(Counter)
    for row in monthly:
        if row["fiscal_year"] <= LATEST_YEAR:
            for series in ("unrepresented", "represented"):
                totals[series][row["fiscal_year"]] += row[series]
    labels = {
        "unrepresented": "Trademark applications, no attorney",
        "represented": "Trademark applications, with an attorney",
        "pro_se_civil": "Federal civil cases, pro se plaintiff (non-prisoner)",
    }
    with PRO_SE_ANNUAL.open(encoding="utf-8", newline="") as source:
        for row in csv.DictReader(source):
            if row["series"] == "pro_se_other" and int(row["fiscal_year"]) >= min(totals["unrepresented"]):
                totals["pro_se_civil"][int(row["fiscal_year"])] = int(row["cases"])
    table = []
    for series, label in labels.items():
        base = baseline_average(totals[series])
        for year in sorted(totals[series]):
            table.append({"fiscal_year": year, "series": series, "label": label,
                          "count": totals[series][year], "index": round(100 * totals[series][year] / base, 1)})
    return table
# --- end snippet: groups ---


# --- snippet: kinds ---
def build_kinds(monthly) -> list[dict[str, object]]:
    """Unrepresented applications by kind of applicant: baseline against the latest year."""
    table = []
    for kind, label in KIND_LABELS.items():
        by_year = Counter()
        for row in monthly:
            by_year[row["fiscal_year"]] += row[f"unrepresented_{kind}"]
        base = baseline_average(by_year)
        table.append({"kind": kind, "label": label, "baseline": round(base), "latest": by_year[LATEST_YEAR],
                      "change": round(by_year[LATEST_YEAR] - base), "ratio": round(by_year[LATEST_YEAR] / base, 2)})
    increase = sum(row["change"] for row in table)
    for row in table:
        row["share_of_increase_pct"] = round(100 * row["change"] / increase, 1)
    return table
# --- end snippet: kinds ---


# --- snippet: breakdowns ---
def build_breakdown(rows, key: str, keep, labels: dict[str, str] | None = None) -> list[dict[str, object]]:
    """Baseline against the latest year for each state or class, in both groups."""
    counts: dict[tuple[str, str], Counter] = defaultdict(Counter)
    for row in rows:
        if keep(row[key]):
            group = "unrepresented" if row["unrepresented"] == "1" else "represented"
            counts[(row[key], group)][int(row["fiscal_year"])] += int(row["applications"])
    table = []
    for value in sorted({k for k, _ in counts}):
        unrep, rep = counts[(value, "unrepresented")], counts[(value, "represented")]
        base, rep_base = baseline_average(unrep), baseline_average(rep)
        table.append({
            key: value,
            **({"label": labels[value]} if labels else {}),
            "unrepresented_baseline": round(base, 1),
            "unrepresented_latest": unrep[LATEST_YEAR],
            "change": round(unrep[LATEST_YEAR] - base, 1),
            "ratio": round(unrep[LATEST_YEAR] / base, 2),
            "represented_baseline": round(rep_base, 1),
            "represented_latest": rep[LATEST_YEAR],
            "represented_ratio": round(rep[LATEST_YEAR] / rep_base, 2),
        })
    increase = sum(row["change"] for row in table)
    for row in table:
        row["share_of_increase_pct"] = round(100 * row["change"] / increase, 1)
    return sorted(table, key=lambda row: -row["change"])
# --- end snippet: breakdowns ---


# --- snippet: outcomes ---
def build_outcomes(outcome_rows) -> list[dict[str, object]]:
    """Outcome rates by filing quarter and group, blank where they are not yet known."""
    by_quarter: dict[str, dict[str, dict[str, int]]] = defaultdict(dict)
    for row in outcome_rows:
        group = "unrepresented" if row["unrepresented"] == "1" else "represented"
        by_quarter[row["filing_quarter"]][group] = {k: int(v or 0) for k, v in row.items() if k != "filing_quarter"}
    table = []
    for quarter in sorted(by_quarter):
        groups = by_quarter[quarter]
        examined_enough = quarter <= LAST_QUARTER_WITH_FIRST_DECISION
        has_24_months = quarter <= LAST_QUARTER_WITH_24_MONTHS
        for group, g in groups.items():
            table.append({
                "filing_quarter": f"{quarter}-01",
                "group": group,
                "applications": g["applications"],
                "examined_pct": round(100 * g["examined"] / g["applications"], 1),
                # Of the applications examined so far: the examiner's first
                # decision was an office action, not an approval.
                "office_action_pct": round(100 * g["first_action_office_action"] / g["examined"], 1) if examined_enough else "",
                "registered_24m_pct": round(100 * g["registered_24m"] / g["applications"], 1) if has_24_months else "",
                "abandoned_24m_pct": round(100 * g["abandoned_24m"] / g["applications"], 1) if has_24_months else "",
                "median_days_to_first_action": g["median_days_to_first_action"] if examined_enough else "",
            })
    return table


def build_status_changes(change_rows) -> list[dict[str, object]]:
    """How often the attorney field changed between two builds two months apart."""
    table = []
    for row in change_rows:
        n, unrep = int(row["applications"]), int(row["unrepresented_earlier"])
        if n < 1000:        # the earlier build holds almost nothing filed after mid-July 2026
            continue
        table.append({
            "filing_quarter": f"{row['filing_quarter']}-01",
            "applications": n,
            "gained_attorney_pct": round(100 * int(row["gained_attorney"]) / unrep, 2),
            "lost_attorney_pct": round(100 * int(row["lost_attorney"]) / (n - unrep), 2),
            "share_earlier_pct": round(100 * unrep / n, 2),
            "share_later_pct": round(100 * int(row["unrepresented_later"]) / n, 2),
        })
    return table
# --- end snippet: outcomes ---


# --- snippet: facts ---
def write_facts(month_rows, monthly, annual, kinds, states, classes, outcomes, changes) -> None:
    """Every number quoted in the article's text, formatted as it appears."""
    n = lambda value: f"{round(value):,}"
    manifest = json.loads((RAW_DIR / "manifest.json").read_text(encoding="utf-8"))
    facts: dict[str, str] = {}

    records = manifest["source_records"]
    facts["window_records"] = n(records["applications_in_window"])
    facts["us_records"] = n(records["applications_us"])
    facts["without_applicant"] = n(records["applications_without_applicant"])
    facts["first_year"] = str(min(r["fiscal_year"] for r in monthly))
    facts["latest_year"] = str(LATEST_YEAR)
    facts["baseline_first"], facts["baseline_last"] = str(BASELINE_YEARS[0]), str(BASELINE_YEARS[-1])

    series = {s: {r["fiscal_year"]: r for r in annual if r["series"] == s} for s in {r["series"] for r in annual}}
    for key, name in (("head", "unrepresented"), ("rep", "represented"), ("court", "pro_se_civil")):
        rows = series[name]
        base = sum(rows[y]["count"] for y in BASELINE_YEARS) / len(BASELINE_YEARS)
        facts[f"{key}_baseline"] = n(base)
        facts[f"{key}_latest"] = n(rows[LATEST_YEAR]["count"])
        facts[f"{key}_ratio"] = f"{rows[LATEST_YEAR]['count'] / base:.1f}"
        facts[f"{key}_change_pct"] = f"{100 * (rows[LATEST_YEAR]['count'] / base - 1):+.0f}"
        for year in range(2019, LATEST_YEAR + 1):
            facts[f"{key}_{year}"] = n(rows[year]["count"])
            facts[f"{key}_vs_baseline_{year}"] = f"{100 * (rows[year]['count'] / base - 1):+.0f}"
    facts["head_monthly_baseline"] = n(baseline_average({y: series["unrepresented"][y]["count"] for y in BASELINE_YEARS}) / 12)
    facts["head_monthly_latest"] = n(series["unrepresented"][LATEST_YEAR]["count"] / 12)
    pre = {y: r["count"] for y, r in series["unrepresented"].items() if y <= BASELINE_YEARS[-1]}
    facts["pre_peak"], facts["pre_peak_year"] = n(max(pre.values())), str(max(pre, key=pre.get))

    def share(year: int) -> float:
        u, r = series["unrepresented"][year]["count"], series["represented"][year]["count"]
        return 100 * u / (u + r)
    facts["share_baseline"] = f"{sum(share(y) for y in BASELINE_YEARS) / len(BASELINE_YEARS):.0f}"
    for year in range(2019, LATEST_YEAR + 1):
        facts[f"share_{year}"] = f"{share(year):.0f}"
    facts["share_latest"] = facts[f"share_{LATEST_YEAR}"]
    lowest = min((r for r in monthly if r["fiscal_year"] >= 2018), key=lambda r: r["unrepresented_share_pct"])
    facts["share_low_month_pct"] = f"{lowest['unrepresented_share_pct']:.0f}"
    facts["last_month_share"] = f"{monthly[-1]['unrepresented_share_pct']:.0f}"

    # Foreign applicants, before and after the August 2019 attorney rule.
    foreign = defaultdict(lambda: [0, 0.0])
    for r in monthly:
        foreign[r["fiscal_year"]][0] += r["foreign"]
        foreign[r["fiscal_year"]][1] += r["foreign"] * r["foreign_unrepresented_share_pct"] / 100
    facts["foreign_share_2018"] = f"{100 * foreign[2018][1] / foreign[2018][0]:.0f}"
    facts["foreign_share_latest"] = f"{100 * foreign[LATEST_YEAR][1] / foreign[LATEST_YEAR][0]:.0f}"

    for row in kinds:
        facts[f"kind_{row['kind']}_baseline"] = n(row["baseline"])
        facts[f"kind_{row['kind']}_latest"] = n(row["latest"])
        facts[f"kind_{row['kind']}_ratio"] = f"{row['ratio']:.1f}"
        facts[f"kind_{row['kind']}_share_of_increase"] = f"{row['share_of_increase_pct']:.0f}"

    ratios = sorted(r["ratio"] for r in states)
    facts["states_total"] = str(len(states))
    facts["states_rising"] = str(sum(1 for r in states if r["change"] > 0))
    facts["state_median_ratio"] = f"{ratios[len(ratios) // 2]:.1f}"
    facts["state_min_ratio"], facts["state_max_ratio"] = f"{ratios[0]:.1f}", f"{ratios[-1]:.1f}"
    facts["state_max"] = max(states, key=lambda r: r["ratio"])["state"]
    facts["state_rep_rising"] = str(sum(1 for r in states if r["represented_ratio"] > 1.1))

    facts["classes_total"] = str(len(classes))
    facts["classes_rising"] = str(sum(1 for r in classes if r["change"] > 0))
    facts["class_top3"] = ", ".join(f"{r['label'].lower()} (class {int(r['first_class'])})" for r in classes[:3])
    facts["class_top3_share"] = f"{sum(r['share_of_increase_pct'] for r in classes[:3]):.0f}"

    # Outcomes: the last year of filings with a known rate against the baseline years.
    def rate(group: str, column: str, quarters) -> float:
        rows = [r for r in outcomes if r["group"] == group and r["filing_quarter"][:7] in quarters and r[column] != ""]
        return sum(r[column] * r["applications"] for r in rows) / sum(r["applications"] for r in rows)
    quarters_of = lambda years: {r["filing_quarter"][:7] for r in outcomes if fiscal_year(r["filing_quarter"][:7]) in years}
    known = sorted({r["filing_quarter"][:7] for r in outcomes if r["office_action_pct"] != ""})
    recent = set(known[-4:])
    facts["office_action_last_quarter"] = known[-1]
    for group, key in (("unrepresented", "u"), ("represented", "r")):
        facts[f"oa_{key}_baseline"] = f"{rate(group, 'office_action_pct', quarters_of(BASELINE_YEARS)):.0f}"
        facts[f"oa_{key}_2024"] = f"{rate(group, 'office_action_pct', quarters_of({2024})):.0f}"
        facts[f"oa_{key}_recent"] = f"{rate(group, 'office_action_pct', recent):.0f}"
        facts[f"reg_{key}_baseline"] = f"{rate(group, 'registered_24m_pct', quarters_of(BASELINE_YEARS)):.0f}"
        facts[f"reg_{key}_2024"] = f"{rate(group, 'registered_24m_pct', quarters_of({2024})):.0f}"
        facts[f"abn_{key}_baseline"] = f"{rate(group, 'abandoned_24m_pct', quarters_of(BASELINE_YEARS)):.0f}"
        facts[f"abn_{key}_2024"] = f"{rate(group, 'abandoned_24m_pct', quarters_of({2024})):.0f}"

    facts["change_gained_max"] = f"{max(r['gained_attorney_pct'] for r in changes):.1f}"
    facts["change_lost_max"] = f"{max(r['lost_attorney_pct'] for r in changes):.1f}"
    facts["change_share_move_max"] = f"{max(abs(r['share_later_pct'] - r['share_earlier_pct']) for r in changes):.1f}"
    old = [r for r in changes if r["filing_quarter"] < "2024"]
    facts["change_gained_old"] = f"{sum(r['gained_attorney_pct'] for r in old) / len(old):.1f}"

    lines = ["# Generated by scripts/analyze.py. Do not edit by hand.", "facts:"]
    lines += [f'  {key}: "{value}"' for key, value in facts.items()]
    path = OUT_DIR / "facts.yml"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Wrote {len(facts):>5} facts to {path.relative_to(ARTICLE_DIR)}")
# --- end snippet: facts ---


def write_csv(name: str, rows: list[dict[str, object]]) -> None:
    """Write rows to data/processed/<name> with a header taken from the first row."""
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    path = OUT_DIR / name
    with path.open("w", encoding="utf-8", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    print(f"Wrote {len(rows):>5} rows to {path.relative_to(ARTICLE_DIR)}")


def main() -> None:
    month_rows = read_raw("tm-applications-by-month.csv")
    monthly = build_monthly(month_rows)
    annual = build_annual(monthly)
    kinds = build_kinds(monthly)
    states = build_breakdown(read_raw("tm-applications-by-state.csv"), "state", lambda s: s in STATES)
    classes = build_breakdown(read_raw("tm-applications-by-class.csv"), "first_class",
                              lambda c: c in CLASS_LABELS, CLASS_LABELS)
    outcomes = build_outcomes(read_raw("tm-outcomes-by-quarter.csv"))
    changes = build_status_changes(read_raw("tm-attorney-status-changes.csv"))

    write_csv("monthly_filings.csv", monthly)
    write_csv("annual_groups.csv", annual)
    write_csv("applicant_kinds.csv", kinds)
    write_csv("states.csv", states)
    write_csv("classes.csv", classes)
    write_csv("outcomes.csv", outcomes)
    write_csv("status_changes.csv", changes)
    write_facts(month_rows, monthly, annual, kinds, states, classes, outcomes, changes)


if __name__ == "__main__":
    main()

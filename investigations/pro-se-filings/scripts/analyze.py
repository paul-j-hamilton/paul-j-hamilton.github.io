#!/usr/bin/env python3
"""Turn the preserved FJC extract into the analysis-ready tables used in the article.

This script never uses the network. It reads only the three count tables in
data/raw/ (saved by fetch_data.py) and writes six CSV files to data/processed/:

- monthly_filings.csv   new cases each month, by who filed them, with a
                        smooth trend through the headline series
- annual_groups.csv     the same groups by fiscal year, with an index
                        (average of the baseline years = 100)
- case_types.csv        non-prisoner pro se cases by nature of suit: baseline,
                        latest year and share of the increase
- districts.csv         the same comparison for each of the 94 districts
- sensitivity.csv       the headline comparison under other definitions

Every analytical decision is a named constant or a short, commented function
below, and the article shows each piece next to the result it produces. Run:

    python3 investigations/pro-se-filings/scripts/analyze.py

It uses only the Python standard library, so there is nothing to install.
"""

from __future__ import annotations

import csv
import json
from collections import Counter, defaultdict
from pathlib import Path

ARTICLE_DIR = Path(__file__).resolve().parents[1]
RAW_DIR = ARTICLE_DIR / "data" / "raw"
RAW_MONTH = RAW_DIR / "idb-civil-filings-by-month.csv"
RAW_DISTRICT = RAW_DIR / "idb-civil-filings-by-district.csv"
RAW_MANIFEST = RAW_DIR / "manifest.json"
OUT_DIR = ARTICLE_DIR / "data" / "processed"

# --- snippet: decisions ---
# DECISION 1: What counts as a pro se plaintiff?
# The PROSE field is 0 (nobody is self-represented), 1 (a plaintiff is),
# 2 (a defendant is) or 3 (both). A case counts as "pro se plaintiff" if at
# least one plaintiff has no lawyer: codes 1 and 3.
PRO_SE_PLAINTIFF = {"1", "3"}
PRO_SE_DEFENDANT_ONLY = {"2"}

# DECISION 2: What counts as a new case?
# ORIGIN 1 is an "original proceeding": a case that starts in this court.
# The other codes are cases that arrive from somewhere else or come back:
# removed from state court (2), remanded, reopened, transferred, or part of
# multidistrict litigation (6 and 13). Only ORIGIN 1 measures a person
# deciding to sue in federal court, so only it is counted.
NEW_CASE = {"1"}
MDL_ORIGINS = {"6", "13"}

# DECISION 3: Which cases are prisoner petitions?
# Nature-of-suit codes 510-560: motions to vacate a sentence, habeas corpus,
# mandamus, prisoner civil rights, prison conditions and civil detainees.
# Most are filed without a lawyer, by people held in prisons and jails.
PRISONER_NOS = {"510", "530", "535", "540", "550", "555", "560"}

# DECISION 4: Immigration detention is its own group.
# Code 463 is "Habeas Corpus - Alien Detainee". Its filings rose from a few
# dozen a month to several thousand a month during fiscal year 2026. That is
# a response to detention policy, so it is reported separately and kept out
# of the headline series.
IMMIGRATION_DETENTION_NOS = {"463"}

# DECISION 5: What is "before"?
# The baseline is the average of the five fiscal years that ended before
# ChatGPT was released on 30 November 2022: FY2018-FY2022 (October 2017 to
# September 2022). It includes the pandemic dip of FY2020-FY2021.
BASELINE_YEARS = range(2018, 2023)
CHATGPT_RELEASE = "2022-11-30"

# DECISION 6: Which case types and districts are named in the charts?
TOP_CASE_TYPES = 12

# DECISION 7: How smooth is the trend line on the monthly chart?
# The trend is a Hodrick-Prescott filter of the monthly counts. 129,600 is
# the standard smoothing value for monthly data (Ravn and Uhlig, 2002): the
# monthly equivalent of 1,600 for quarterly data and 6.25 for annual data.
HP_SMOOTHING = 129_600
# --- end snippet: decisions ---

# Labels from the FJC civil codebook (data/raw/idb-civil-codebook.pdf).
NOS_LABELS = {
    "110": "Insurance", "120": "Marine contract", "130": "Miller Act", "140": "Negotiable instruments",
    "150": "Overpayments and enforcement of judgments", "151": "Overpayments under the Medicare Act",
    "152": "Recovery of defaulted student loans", "153": "Recovery of overpayments of veterans' benefits",
    "160": "Stockholders' suits", "190": "Other contract", "195": "Contract product liability",
    "196": "Franchise", "210": "Land condemnation", "220": "Foreclosure", "230": "Rent, lease, ejectment",
    "240": "Torts to land", "245": "Real property product liability", "290": "Other real property",
    "310": "Airplane personal injury", "315": "Airplane product liability",
    "320": "Assault, libel and slander", "330": "Federal Employers' Liability",
    "340": "Marine personal injury", "345": "Marine product liability",
    "350": "Motor vehicle personal injury", "355": "Motor vehicle product liability",
    "360": "Other personal injury", "362": "Medical malpractice",
    "365": "Personal injury: product liability", "367": "Health care / pharmaceutical",
    "368": "Asbestos personal injury", "370": "Other fraud", "371": "Truth in Lending",
    "375": "False Claims Act", "376": "Qui tam False Claims Act",
    "380": "Other personal property damage", "385": "Property damage: product liability",
    "400": "State reapportionment", "410": "Antitrust", "422": "Bankruptcy appeals",
    "423": "Bankruptcy withdrawal", "430": "Banks and banking", "440": "Other civil rights",
    "441": "Civil rights: voting", "442": "Civil rights: employment",
    "443": "Civil rights: accommodations", "445": "Americans with Disabilities Act: employment",
    "446": "Americans with Disabilities Act: other", "448": "Education", "450": "Interstate commerce",
    "460": "Deportation", "462": "Naturalization", "463": "Habeas corpus: alien detainee",
    "465": "Other immigration actions", "470": "Civil RICO", "480": "Consumer credit",
    "485": "Telephone Consumer Protection Act", "490": "Cable / satellite TV",
    "510": "Prisoner: vacate sentence", "530": "Prisoner: habeas corpus",
    "535": "Habeas corpus: death penalty", "540": "Prisoner: mandamus and other",
    "550": "Prisoner: civil rights", "555": "Prisoner: prison condition", "560": "Civil detainee",
    "625": "Drug-related seizure of property", "690": "Other forfeiture and penalty",
    "710": "Fair Labor Standards Act", "720": "Labor Management Relations Act",
    "740": "Railway Labor Act", "751": "Family and Medical Leave Act", "790": "Other labor litigation",
    "791": "ERISA", "820": "Copyright", "830": "Patent", "835": "Patent: abbreviated new drug application",
    "840": "Trademark", "850": "Securities, commodities, exchange",
    "861": "Social Security: HIA", "862": "Social Security: black lung",
    "863": "Social Security: disability (DIWC/DIWW)", "864": "Social Security: SSI",
    "865": "Social Security: retirement (RSI)", "870": "Tax suits", "871": "IRS third-party suits",
    "880": "Defend Trade Secrets Act", "890": "Other statutory actions", "891": "Agricultural acts",
    "893": "Environmental matters", "895": "Freedom of Information Act", "896": "Arbitration",
    "899": "Administrative Procedure Act review", "950": "Constitutionality of state statutes",
}
DISTRICT_LABELS = {
    "00": "Maine", "01": "Massachusetts", "02": "New Hampshire", "03": "Rhode Island", "04": "Puerto Rico",
    "05": "Connecticut", "06": "New York Northern", "07": "New York Eastern", "08": "New York Southern",
    "09": "New York Western", "10": "Vermont", "11": "Delaware", "12": "New Jersey",
    "13": "Pennsylvania Eastern", "14": "Pennsylvania Middle", "15": "Pennsylvania Western",
    "16": "Maryland", "17": "North Carolina Eastern", "18": "North Carolina Middle",
    "19": "North Carolina Western", "20": "South Carolina", "22": "Virginia Eastern",
    "23": "Virginia Western", "24": "West Virginia Northern", "25": "West Virginia Southern",
    "26": "Alabama Northern", "27": "Alabama Middle", "28": "Alabama Southern", "29": "Florida Northern",
    "3A": "Florida Middle", "3C": "Florida Southern", "3E": "Georgia Northern", "3G": "Georgia Middle",
    "3J": "Georgia Southern", "3L": "Louisiana Eastern", "3N": "Louisiana Middle", "36": "Louisiana Western",
    "37": "Mississippi Northern", "38": "Mississippi Southern", "39": "Texas Northern", "40": "Texas Eastern",
    "41": "Texas Southern", "42": "Texas Western", "43": "Kentucky Eastern", "44": "Kentucky Western",
    "45": "Michigan Eastern", "46": "Michigan Western", "47": "Ohio Northern", "48": "Ohio Southern",
    "49": "Tennessee Eastern", "50": "Tennessee Middle", "51": "Tennessee Western", "52": "Illinois Northern",
    "53": "Illinois Central", "54": "Illinois Southern", "55": "Indiana Northern", "56": "Indiana Southern",
    "57": "Wisconsin Eastern", "58": "Wisconsin Western", "60": "Arkansas Eastern", "61": "Arkansas Western",
    "62": "Iowa Northern", "63": "Iowa Southern", "64": "Minnesota", "65": "Missouri Eastern",
    "66": "Missouri Western", "67": "Nebraska", "68": "North Dakota", "69": "South Dakota", "7-": "Alaska",
    "70": "Arizona", "71": "California Northern", "72": "California Eastern", "73": "California Central",
    "74": "California Southern", "75": "Hawaii", "76": "Idaho", "77": "Montana", "78": "Nevada",
    "79": "Oregon", "80": "Washington Eastern", "81": "Washington Western", "82": "Colorado", "83": "Kansas",
    "84": "New Mexico", "85": "Oklahoma Northern", "86": "Oklahoma Eastern", "87": "Oklahoma Western",
    "88": "Utah", "89": "Wyoming", "90": "District of Columbia", "91": "Virgin Islands", "93": "Guam",
    "94": "Northern Mariana Islands",
}

SERIES_LABELS = {
    "pro_se_other": "Pro se plaintiffs, non-prisoner cases",
    "pro_se_prisoner": "Pro se plaintiffs, prisoner petitions",
    "represented_other": "Plaintiffs with lawyers, non-prisoner cases",
    "pro_se_defendant_only": "Pro se defendants only, non-prisoner cases",
    "pro_se_immigration_detention": "Pro se plaintiffs, immigration detention",
}


# --- snippet: classify ---
def case_group(nos: str) -> str:
    """Sort a nature-of-suit code into the article's three groups."""
    if nos in PRISONER_NOS:
        return "prisoner"
    if nos in IMMIGRATION_DETENTION_NOS:
        return "immigration_detention"
    return "other"


def series_of(nos: str, origin: str, prose: str) -> str | None:
    """Which of the article's series a cell of the extract belongs to, if any."""
    if origin not in NEW_CASE:
        return None
    group = case_group(nos)
    if prose in PRO_SE_PLAINTIFF:
        return f"pro_se_{group}"
    if group == "other":
        return "pro_se_defendant_only" if prose in PRO_SE_DEFENDANT_ONLY else "represented_other"
    return None


def fiscal_year(month: str) -> int:
    """Federal fiscal year of a "YYYY-MM" month: FY2026 is Oct 2025 - Sep 2026."""
    year, number = int(month[:4]), int(month[5:7])
    return year + 1 if number >= 10 else year
# --- end snippet: classify ---


# --- snippet: load ---
def load_month_rows() -> list[dict[str, object]]:
    """Read the month table and refuse to continue if it looks wrong."""
    rows = []
    with RAW_MONTH.open(encoding="utf-8", newline="") as source:
        for row in csv.DictReader(source):
            if row["prose"] not in {"0", "1", "2", "3"}:
                raise ValueError(f"Unexpected PROSE code {row['prose']!r} in {row['filing_month']}")
            row["cases"] = int(row["cases"])
            row["fiscal_year"] = fiscal_year(row["filing_month"])
            rows.append(row)
    manifest = json.loads(RAW_MANIFEST.read_text(encoding="utf-8"))
    total = sum(r["cases"] for r in rows)
    if total != manifest["source_records"]["records_kept"]:
        raise ValueError("The month table does not add up to the manifest's record count")
    return rows


def load_district_rows() -> list[dict[str, object]]:
    with RAW_DISTRICT.open(encoding="utf-8", newline="") as source:
        rows = [{**row, "cases": int(row["cases"]), "fiscal_year": int(row["fiscal_year"])}
                for row in csv.DictReader(source)]
    unknown = {r["district"] for r in rows} - set(DISTRICT_LABELS)
    if unknown:
        raise ValueError(f"District codes without a label: {sorted(unknown)}")
    return rows
# --- end snippet: load ---


def baseline_average(by_year: dict[int, int]) -> float:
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
    """New cases per month in each series, one row per month."""
    counts: dict[str, Counter] = defaultdict(Counter)
    for row in month_rows:
        series = series_of(row["nos"], row["origin"], row["prose"])
        if series:
            counts[row["filing_month"]][series] += row["cases"]
    table = []
    for month in sorted(counts):
        cell = counts[month]
        all_other = cell["pro_se_other"] + cell["represented_other"] + cell["pro_se_defendant_only"]
        table.append({
            "month": f"{month}-01",
            "fiscal_year": fiscal_year(month),
            **{series: cell[series] for series in SERIES_LABELS},
            # Share of new non-prisoner cases in which a plaintiff has no lawyer.
            "pro_se_share_pct": round(100 * cell["pro_se_other"] / all_other, 2),
        })
    # Smooth trend through the headline series, for the monthly chart.
    trend = hp_trend([float(row["pro_se_other"]) for row in table], HP_SMOOTHING)
    for row, value in zip(table, trend):
        row["pro_se_other_trend"] = round(value, 1)
    return table


def build_annual(monthly) -> list[dict[str, object]]:
    """The same series by fiscal year, with an index: baseline average = 100."""
    totals: dict[str, Counter] = defaultdict(Counter)
    for row in monthly:
        for series in SERIES_LABELS:
            totals[series][row["fiscal_year"]] += row[series]
    table = []
    for series, label in SERIES_LABELS.items():
        base = baseline_average(totals[series])
        for year in sorted(totals[series]):
            # Immigration detention had almost no baseline, so an index
            # would be a meaninglessly large number; leave it blank.
            index = "" if series == "pro_se_immigration_detention" else round(100 * totals[series][year] / base, 1)
            table.append({"fiscal_year": year, "series": series, "label": label,
                          "cases": totals[series][year], "index": index})
    return table
# --- end snippet: groups ---


# --- snippet: case-types ---
def build_case_types(month_rows, latest_year: int) -> list[dict[str, object]]:
    """Where the increase is, by nature of suit (non-prisoner cases only)."""
    pro_se: dict[str, Counter] = defaultdict(Counter)
    everyone: dict[str, Counter] = defaultdict(Counter)
    for row in month_rows:
        if row["origin"] not in NEW_CASE or case_group(row["nos"]) != "other":
            continue
        everyone[row["nos"]][row["fiscal_year"]] += row["cases"]
        if row["prose"] in PRO_SE_PLAINTIFF:
            pro_se[row["nos"]][row["fiscal_year"]] += row["cases"]

    total_change = sum(c[latest_year] - baseline_average(c) for c in pro_se.values())
    table = []
    for nos in pro_se:
        base, latest = baseline_average(pro_se[nos]), pro_se[nos][latest_year]
        all_base, all_latest = baseline_average(everyone[nos]), everyone[nos][latest_year]
        table.append({
            "nos": nos,
            "case_type": NOS_LABELS.get(nos, f"Code {nos} (not in the current codebook)"),
            "pro_se_baseline": round(base, 1),
            "pro_se_latest": latest,
            "change": round(latest - base, 1),
            "ratio": round(latest / base, 2) if base >= 20 else "",
            "share_of_increase_pct": round(100 * (latest - base) / total_change, 1),
            "all_cases_baseline": round(all_base, 1),
            "all_cases_latest": all_latest,
            "pro_se_share_baseline_pct": round(100 * base / all_base, 1) if all_base else "",
            "pro_se_share_latest_pct": round(100 * latest / all_latest, 1) if all_latest else "",
        })
    table.sort(key=lambda r: (-r["change"], r["nos"]))
    for rank, row in enumerate(table, start=1):
        row["rank"] = rank
        row["in_chart"] = rank <= TOP_CASE_TYPES
    return table
# --- end snippet: case-types ---


# --- snippet: districts ---
def build_districts(district_rows, latest_year: int) -> list[dict[str, object]]:
    """Non-prisoner pro se plaintiff cases in each district: baseline vs latest."""
    by_district: dict[str, Counter] = defaultdict(Counter)
    for row in district_rows:
        if series_of(row["nos"], row["origin"], row["prose"]) == "pro_se_other":
            by_district[row["district"]][row["fiscal_year"]] += row["cases"]
    table = []
    for district in sorted(DISTRICT_LABELS):
        years = by_district[district]
        base, latest = baseline_average(years), years[latest_year]
        table.append({
            "district_code": district,
            "district": DISTRICT_LABELS[district],
            "pro_se_baseline": round(base, 1),
            "pro_se_latest": latest,
            "change": round(latest - base, 1),
            "ratio": round(latest / base, 2) if base else "",
        })
    table.sort(key=lambda r: (-r["change"], r["district_code"]))
    return table
# --- end snippet: districts ---




# --- snippet: sensitivity ---
def build_sensitivity(month_rows, latest_year: int) -> list[dict[str, object]]:
    """Does the headline depend on the definitions? Recount it other ways."""
    def non_prisoner(row):
        return case_group(row["nos"]) == "other"

    definitions = [
        ("Headline: new cases, a plaintiff is pro se, no prisoner or immigration-detention cases",
         lambda r: non_prisoner(r) and r["origin"] in NEW_CASE and r["prose"] in PRO_SE_PLAINTIFF),
        ("Also count removed, reopened and transferred cases (everything except multidistrict litigation)",
         lambda r: non_prisoner(r) and r["origin"] not in MDL_ORIGINS and r["prose"] in PRO_SE_PLAINTIFF),
        ("Also leave out 'other immigration actions' (code 465)",
         lambda r: non_prisoner(r) and r["nos"] != "465" and r["origin"] in NEW_CASE and r["prose"] in PRO_SE_PLAINTIFF),
        ("Leave out all civil rights cases (codes 440-448)",
         lambda r: non_prisoner(r) and not "440" <= r["nos"] <= "448" and r["origin"] in NEW_CASE
         and r["prose"] in PRO_SE_PLAINTIFF),
        ("Only cases against the U.S. government (jurisdiction code 2)",
         lambda r: non_prisoner(r) and r["jurisdiction"] == "2" and r["origin"] in NEW_CASE
         and r["prose"] in PRO_SE_PLAINTIFF),
        ("Only cases not against the U.S. government",
         lambda r: non_prisoner(r) and r["jurisdiction"] != "2" and r["origin"] in NEW_CASE
         and r["prose"] in PRO_SE_PLAINTIFF),
        ("Add back immigration detention (code 463)",
         lambda r: case_group(r["nos"]) != "prisoner" and r["origin"] in NEW_CASE and r["prose"] in PRO_SE_PLAINTIFF),
    ]
    table = []
    for label, keep in definitions:
        by_year: Counter = Counter()
        for row in month_rows:
            if keep(row):
                by_year[row["fiscal_year"]] += row["cases"]
        base = baseline_average(by_year)
        table.append({
            "definition": label,
            "baseline_average": round(base),
            "latest": by_year[latest_year],
            "ratio": round(by_year[latest_year] / base, 2),
        })
    return table
# --- end snippet: sensitivity ---


# --- snippet: facts ---
def write_facts(month_rows, district_rows, monthly, annual, case_types, districts, sensitivity, latest_year) -> None:
    """Save every number quoted in the article's prose, so the text cannot
    drift from the data. The article reads these with {{< meta facts.x >}}."""
    manifest = json.loads(RAW_MANIFEST.read_text(encoding="utf-8"))
    cases = {(r["series"], r["fiscal_year"]): r["cases"] for r in annual}
    index = {(r["series"], r["fiscal_year"]): r["index"] for r in annual}
    years = sorted({r["fiscal_year"] for r in annual})

    def n(value: float) -> str:
        return f"{round(value):,}"

    def base(series: str) -> float:
        return sum(cases[(series, y)] for y in BASELINE_YEARS) / len(BASELINE_YEARS)

    def pct_change(series: str, year: int) -> str:
        return f"{100 * (cases[(series, year)] / base(series) - 1):+.0f}".replace("-", "−")

    facts: dict[str, str] = {}
    facts["source_records"] = n(manifest["source_records"]["records_read"])
    facts["window_records"] = n(manifest["source_records"]["records_kept"])
    facts["malformed_records"] = n(manifest["source_records"]["records_malformed"])
    facts["first_year"] = str(years[0])
    facts["latest_year"] = str(latest_year)
    facts["baseline_first"] = str(BASELINE_YEARS[0])
    facts["baseline_last"] = str(BASELINE_YEARS[-1])

    # Headline series by year.
    head = "pro_se_other"
    facts["head_baseline"] = n(base(head))
    for year in range(2019, latest_year + 1):
        facts[f"head_{year}"] = n(cases[(head, year)])
    facts["head_latest"] = n(cases[(head, latest_year)])
    facts["head_ratio"] = f"{cases[(head, latest_year)] / base(head):.1f}"
    facts["head_increase"] = n(cases[(head, latest_year)] - base(head))
    for year in range(2022, latest_year + 1):
        facts[f"head_vs_baseline_{year}"] = pct_change(head, year)
    # The highest year before ChatGPT, for comparison with the Great Recession.
    before = {y: cases[(head, y)] for y in years if y <= BASELINE_YEARS[-1]}
    peak_year = max(before, key=before.get)
    facts["pre_peak_year"] = str(peak_year)
    facts["pre_peak"] = n(before[peak_year])
    facts["pre_min"] = n(min(before.values()))
    facts["recession_start"] = n(cases[(head, 2008)])
    facts["recession_rise_pct"] = f"{100 * (cases[(head, 2012)] / cases[(head, 2008)] - 1):.0f}"

    # Monthly level: the baseline's average month against the latest year's.
    facts["head_monthly_baseline"] = n(base(head) / 12)
    facts["head_monthly_latest"] = n(cases[(head, latest_year)] / 12)

    # Comparison groups.
    for series in ("pro_se_prisoner", "represented_other", "pro_se_defendant_only"):
        key = series.replace("pro_se_", "").replace("_other", "")
        facts[f"{key}_baseline"] = n(base(series))
        facts[f"{key}_latest"] = n(cases[(series, latest_year)])
        facts[f"{key}_change_pct"] = pct_change(series, latest_year)
        facts[f"{key}_index"] = f"{index[(series, latest_year)]:.0f}"
    facts["head_index"] = f"{index[(head, latest_year)]:.0f}"
    facts["head_change_pct"] = pct_change(head, latest_year)

    # Pro se share of new non-prisoner cases.
    def share(year_list) -> float:
        rows = [r for r in monthly if r["fiscal_year"] in year_list]
        pro_se = sum(r["pro_se_other"] for r in rows)
        total = pro_se + sum(r["represented_other"] + r["pro_se_defendant_only"] for r in rows)
        return 100 * pro_se / total
    facts["share_baseline"] = f"{share(BASELINE_YEARS):.1f}"
    facts["share_latest"] = f"{share([latest_year]):.1f}"

    # Immigration detention.
    detention = "pro_se_immigration_detention"
    facts["detention_pro_se_baseline"] = n(base(detention))
    facts["detention_pro_se_latest"] = n(cases[(detention, latest_year)])
    detention_all: Counter = Counter()
    for row in month_rows:
        if row["nos"] in IMMIGRATION_DETENTION_NOS and row["origin"] in NEW_CASE:
            detention_all[row["fiscal_year"]] += row["cases"]
    facts["detention_all_baseline"] = n(baseline_average(detention_all))
    facts["detention_all_latest"] = n(detention_all[latest_year])
    facts["detention_pro_se_share"] = f"{100 * cases[(detention, latest_year)] / detention_all[latest_year]:.0f}"
    facts["with_detention_latest"] = n(cases[(head, latest_year)] + cases[(detention, latest_year)])
    facts["with_detention_ratio"] = f"{sensitivity[-1]['ratio']:.1f}"

    # Case types.
    by_nos = {r["nos"]: r for r in case_types}
    for nos, key in [("440", "civil_rights"), ("442", "employment"), ("480", "consumer_credit"),
                     ("465", "immigration_other"), ("890", "other_statutory"), ("445", "ada_employment"),
                     ("830", "patent"), ("850", "securities")]:
        facts[f"{key}_baseline"] = n(by_nos[nos]["pro_se_baseline"])
        facts[f"{key}_latest"] = n(by_nos[nos]["pro_se_latest"])
        facts[f"{key}_share_of_increase"] = f"{by_nos[nos]['share_of_increase_pct']:.0f}"
    civil_rights_family = [r for r in case_types if "440" <= r["nos"] <= "448"]
    facts["civil_rights_family_share"] = f"{sum(r['share_of_increase_pct'] for r in civil_rights_family):.0f}"
    facts["top_case_types"] = str(TOP_CASE_TYPES)
    facts["top_case_types_share"] = f"{sum(r['share_of_increase_pct'] for r in case_types[:TOP_CASE_TYPES]):.0f}"
    facts["case_types_rising"] = str(sum(1 for r in case_types if r["change"] > 0))
    facts["case_types_total"] = str(len(case_types))

    # Districts.
    ratios = sorted(r["ratio"] for r in districts)
    facts["districts_total"] = str(len(districts))
    facts["districts_rising"] = str(sum(1 for r in districts if r["change"] > 0))
    facts["districts_doubled"] = str(sum(1 for r in districts if r["ratio"] >= 2))
    facts["district_median_ratio"] = f"{(ratios[len(ratios) // 2 - 1] + ratios[len(ratios) // 2]) / 2:.1f}"
    increase = sum(r["change"] for r in districts)
    facts["district_top10_share"] = f"{100 * sum(r['change'] for r in districts[:10]) / increase:.0f}"
    facts["district_top10_baseline_share"] = (
        f"{100 * sum(r['pro_se_baseline'] for r in districts[:10]) / sum(r['pro_se_baseline'] for r in districts):.0f}"
    )
    facts["district_top3"] = ", ".join(r["district"] for r in districts[:3])
    falling = [r["district"] for r in districts if r["change"] <= 0]
    facts["districts_not_rising"] = ", ".join(sorted(falling)) or "none"
    # One district's baseline contains a one-off batch: pro se insurance
    # cases (code 110) in Louisiana Western (district 36) in FY2022.
    batch: Counter = Counter()
    for row in district_rows:
        if (row["district"], row["nos"]) == ("36", "110") and row["origin"] in NEW_CASE \
                and row["prose"] in PRO_SE_PLAINTIFF:
            batch[row["fiscal_year"]] += row["cases"]
    facts["lawd_insurance_2022"] = n(batch[2022])
    facts["lawd_insurance_2021"] = n(batch[2021])

    # Sensitivity rows, by position.
    for key, row in zip(["all_origins", "no_465", "no_civil_rights", "us_defendant", "not_us_defendant"],
                        sensitivity[1:6]):
        facts[f"sens_{key}_baseline"] = n(row["baseline_average"])
        facts[f"sens_{key}_latest"] = n(row["latest"])
        facts[f"sens_{key}_ratio"] = f"{row['ratio']:.1f}"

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
    # Write booleans as lowercase "true"/"false" so the article's JavaScript
    # (d3.autoType) reads them as real booleans rather than as text.
    rows = [
        {k: (str(v).lower() if isinstance(v, bool) else v) for k, v in row.items()}
        for row in rows
    ]
    with path.open("w", encoding="utf-8", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    print(f"Wrote {len(rows):>5} rows to {path.relative_to(ARTICLE_DIR)}")


def main() -> None:
    month_rows = load_month_rows()
    district_rows = load_district_rows()
    latest_year = max(r["fiscal_year"] for r in month_rows)

    monthly = build_monthly(month_rows)
    annual = build_annual(monthly)
    case_types = build_case_types(month_rows, latest_year)
    districts = build_districts(district_rows, latest_year)
    sensitivity = build_sensitivity(month_rows, latest_year)

    # The two raw tables are cut from the same file, so they must agree.
    headline = sum(r["pro_se_other"] for r in monthly if r["fiscal_year"] == latest_year)
    if headline != sum(r["pro_se_latest"] for r in districts):
        raise ValueError("The month and district tables disagree on the headline count")

    write_csv("monthly_filings.csv", monthly)
    write_csv("annual_groups.csv", annual)
    write_csv("case_types.csv", case_types)
    write_csv("districts.csv", districts)
    write_csv("sensitivity.csv", sensitivity)
    write_facts(month_rows, district_rows, monthly, annual, case_types, districts, sensitivity, latest_year)


if __name__ == "__main__":
    main()

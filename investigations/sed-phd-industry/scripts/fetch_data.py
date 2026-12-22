#!/usr/bin/env python3
"""Download the NSF tables on where new PhDs go, and stack them into one file.

Each year the National Center for Science and Engineering Statistics (NCSES)
publishes the Survey of Earned Doctorates (SED) as a set of small Excel
tables. Three of them describe what new doctorate recipients do next, by
broad field. Each edition prints only every fifth year (the 2024 edition has
1994, 1999, ... 2024), so one edition is not an annual series. Five editions
in a row cover every year. This script downloads the three tables from the
seven editions for 2018 to 2024 (21 files, about 10 KB each) and writes:

- data/raw/tables/*.xlsx     the tables exactly as NCSES published them
- data/raw/sed-tables.csv    every number in them, one row per edition,
                             table, measure, year and field
- data/raw/manifest.json     where each file came from, and its checksum

Run (needs the network):

    python3 investigations/sed-phd-industry/scripts/fetch_data.py

To rebuild sed-tables.csv from the Excel files already in data/raw/tables:

    python3 investigations/sed-phd-industry/scripts/fetch_data.py --no-download

It uses only the Python standard library, so there is nothing to install. An
.xlsx file is a zip of XML files, which is how it is read here.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import xml.etree.ElementTree as ET
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import Request, urlopen

# --- snippet: request ---
BASE_URL = "https://ncses.nsf.gov/pubs/{report}/assets/data-tables/tables/{report}-tab{table}.xlsx"

# (survey year, NCSES report number, how fields are grouped, table numbers)
# The three tables are the same in every edition, but they were renumbered in
# the 2021 edition, and the 2023 edition switched to a finer grouping of fields.
EDITIONS = [
    (2018, "nsf20301", "historical", {"commitment": "042", "plans": "044", "sector": "046"}),
    (2019, "nsf21308", "historical", {"commitment": "042", "plans": "044", "sector": "046"}),
    (2020, "nsf22300", "historical", {"commitment": "042", "plans": "044", "sector": "046"}),
    (2021, "nsf23300", "historical", {"commitment": "002-001", "plans": "002-003", "sector": "002-006"}),
    (2022, "nsf24300", "historical", {"commitment": "002-001", "plans": "002-003", "sector": "002-006"}),
    (2023, "nsf24336", "trend", {"commitment": "002-001", "plans": "002-003", "sector": "002-006"}),
    (2024, "nsf25349", "trend", {"commitment": "002-001", "plans": "002-003", "sector": "002-006"}),
]

# What each table holds:
#   commitment  how many doctorate recipients there were, and the share with a
#               definite commitment (a job or a postdoc already arranged)
#   plans       of those with a definite commitment, the share going to a job
#               and the share going to a postdoc
#   sector      of those with a definite job in the United States, the share
#               going to academe, government, industry, nonprofits or other
# --- end snippet: request ---

ARTICLE_DIR = Path(__file__).resolve().parents[1]
RAW_DIR = ARTICLE_DIR / "data" / "raw"
TABLE_DIR = RAW_DIR / "tables"
USER_AGENT = "public-data-investigations/1.0 (Python urllib)"
SHEET_NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"

# --- snippet: labels ---
# Row labels in the tables carry footnote letters ("Industry or business (%)c,d")
# and change slightly between editions. Each is matched by how it starts.
MEASURES = {
    "commitment": [
        ("All doctorate recipients", "recipients"),
        ("All responses to postgraduation commitment", "responses"),
        ("All postgraduation commitments", "responses"),
        ("Definite commitment", "definite_pct"),
        ("No definite commitment", "no_definite_pct"),
    ],
    "plans": [
        ("All definite commitments", "definite"),
        ("Reported type of plan", "reported_plan"),
        ("Employment", "employment_pct"),
        ("Postdoctoral", "postdoc_pct"),
    ],
    "sector": [
        ("All U.S. employment commitments", "us_jobs"),
        ("Academe", "academe_pct"),
        ("Government", "government_pct"),
        ("Industry or business", "industry_pct"),
        ("Nonprofit", "nonprofit_pct"),
        ("Other or unknown", "other_pct"),
    ],
}

# Field names as printed, with any footnote letter removed, and the short name
# used in the extract. "Total" appears twice in the two-row headers: once under
# "Science and engineering" and once under "Non-science and engineering".
FIELDS = {
    "All fields": "all", "Total": "all",
    "Life sciences": "life_sciences",
    "Physical sciences and earth sciences": "physical_earth_sciences",
    "Mathematics and computer sciences": "math_computer_sciences",
    "Psychology and social sciences": "psychology_social_sciences",
    "Engineering": "engineering",
    "Education": "education",
    "Humanities and arts": "humanities_arts",
    "Other": "other",
    "Agricultural sciences and natural resources": "agricultural_sciences",
    "Biological and biomedical sciences": "biological_sciences",
    "Computer and information sciences": "computer_sciences",
    "Geosciences, atmospheric, and ocean sciences": "geosciences",
    "Health sciences": "health_sciences",
    "Mathematics and statistics": "mathematics_statistics",
    "Physical sciences": "physical_sciences",
    "Psychology": "psychology",
    "Social sciences": "social_sciences",
    "Business": "business",
    "Other non-science and engineering": "other_non_se",
}
# --- end snippet: labels ---


def download(url: str, destination: Path) -> None:
    request = Request(url, headers={"User-Agent": USER_AGENT})
    with urlopen(request, timeout=120) as response:
        destination.write_bytes(response.read())


def sha256_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


# --- snippet: read-xlsx ---
def read_sheet(path: Path) -> list[list[str]]:
    """The first worksheet of an .xlsx file, as rows of text cells."""
    with zipfile.ZipFile(path) as book:
        shared = []
        if "xl/sharedStrings.xml" in book.namelist():
            for item in ET.fromstring(book.read("xl/sharedStrings.xml")).findall(f"{SHEET_NS}si"):
                shared.append("".join(t.text or "" for t in item.iter(f"{SHEET_NS}t")))
        sheet = sorted(n for n in book.namelist() if n.startswith("xl/worksheets/sheet"))[0]
        root = ET.fromstring(book.read(sheet))
    rows = []
    for row in root.iter(f"{SHEET_NS}row"):
        cells: dict[int, str] = {}
        for cell in row.findall(f"{SHEET_NS}c"):
            # The column is the letters of the cell reference: "C7" is column 2.
            index = 0
            for letter in re.match(r"[A-Z]+", cell.get("r")).group():
                index = index * 26 + ord(letter) - 64
            value = cell.find(f"{SHEET_NS}v")
            if cell.get("t") == "inlineStr":
                text = "".join(t.text or "" for t in cell.iter(f"{SHEET_NS}t"))
            elif value is None:
                continue
            elif cell.get("t") == "s":
                text = shared[int(value.text)]
            else:
                text = value.text
            cells[index - 1] = text.strip()
        if cells:
            rows.append([cells.get(i, "") for i in range(max(cells) + 1)])
    return rows
# --- end snippet: read-xlsx ---


# --- snippet: parse ---
def field_columns(rows: list[list[str]], taxonomy: str) -> tuple[dict[int, str], int]:
    """Which column holds which field, and the index of the first row of data."""
    start = next(i for i, row in enumerate(rows) if row[0].endswith("and year"))
    header = rows[start]
    first_data = start + 1
    # From the 2021 edition the header has a second row, under the
    # "Science and engineering" and "Non-science and engineering" headings.
    if rows[start + 1][0] == "":
        second = rows[start + 1]
        header = [second[i] if i < len(second) and second[i] else (header[i] if i < len(header) else "")
                  for i in range(max(len(header), len(second)))]
        first_data = start + 2
    columns: dict[int, str] = {}
    totals_seen = 0
    for index, label in enumerate(header[1:], start=1):
        # Drop a footnote letter stuck to the end of the name ("Life sciencesa").
        name = label if label in FIELDS else label[:-1]
        if name not in FIELDS:
            raise SystemExit(f"Unexpected column heading: {label!r}")
        key = FIELDS[name]
        if name == "Total" and first_data == start + 2:
            totals_seen += 1
            key = "science_engineering" if totals_seen == 1 else "non_science_engineering"
        columns[index] = key
    expected = 9 if taxonomy == "historical" and first_data == start + 1 else 11 if taxonomy == "historical" else 17
    if len(columns) != expected:
        raise SystemExit(f"Expected {expected} field columns, found {len(columns)}")
    return columns, first_data


def parse_table(path: Path, kind: str, taxonomy: str) -> tuple[str, list[dict[str, object]]]:
    """Every number in one table. Returns the table's title and its rows."""
    rows = read_sheet(path)
    title = rows[1][0]
    columns, first_data = field_columns(rows, taxonomy)
    records, measure = [], None
    for row in rows[first_data:]:
        label = row[0]
        if re.fullmatch(r"\d{4}(\.0)?", label):
            if measure is None:
                raise SystemExit(f"{path.name}: a year row before any measure heading")
            for index, field in columns.items():
                cell = row[index] if index < len(row) else ""
                # "D" marks a number NCSES withheld to protect confidentiality.
                suppressed = cell == "D"
                records.append({"measure": measure, "year": int(float(label)), "field": field,
                                "value": "" if suppressed else f"{float(cell):g}",
                                "suppressed": int(suppressed)})
            continue
        match = [name for prefix, name in MEASURES[kind] if label.startswith(prefix)]
        if match:
            measure = match[0]
        elif records:
            break                           # the notes under the table
    found = {r["measure"] for r in records}
    wanted = {name for _, name in MEASURES[kind]}
    if found != wanted:
        raise SystemExit(f"{path.name}: measures {sorted(wanted - found)} not found")
    return title, records
# --- end snippet: parse ---


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--no-download", action="store_true",
                        help="rebuild sed-tables.csv from the Excel files already in data/raw/tables")
    args = parser.parse_args()
    TABLE_DIR.mkdir(parents=True, exist_ok=True)

    manifest_path = RAW_DIR / "manifest.json"
    retrieved = datetime.now(timezone.utc).isoformat(timespec="seconds")
    if args.no_download:
        retrieved = json.loads(manifest_path.read_text(encoding="utf-8"))["retrieved_at_utc"]

    all_rows, files = [], []
    for survey_year, report, taxonomy, tables in EDITIONS:
        for kind, number in tables.items():
            url = BASE_URL.format(report=report, table=number)
            path = TABLE_DIR / url.rsplit("/", 1)[1]
            if not args.no_download:
                download(url, path)
            title, records = parse_table(path, kind, taxonomy)
            for record in records:
                all_rows.append({"survey_year": survey_year, "report": report, "taxonomy": taxonomy,
                                 "table": kind, **record})
            files.append({"path": f"tables/{path.name}", "source_url": url, "survey_year": survey_year,
                          "table": kind, "title": title, "sha256": sha256_of(path),
                          "bytes": path.stat().st_size, "values": len(records)})
            print(f"{path.name}: {len(records):>4} values  {title[:70]}")

    extract_path = RAW_DIR / "sed-tables.csv"
    with extract_path.open("w", encoding="utf-8", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=list(all_rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(all_rows)
    manifest = {
        "retrieved_at_utc": retrieved,
        "source": "National Center for Science and Engineering Statistics, Survey of Earned Doctorates",
        "extract": {"path": extract_path.name, "sha256": sha256_of(extract_path),
                    "bytes": extract_path.stat().st_size, "rows": len(all_rows),
                    "suppressed_values": sum(r["suppressed"] for r in all_rows)},
        "files": files,
    }
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {len(all_rows)} values from {len(files)} tables to {extract_path.relative_to(ARTICLE_DIR)}")


if __name__ == "__main__":
    main()

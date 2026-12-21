#!/usr/bin/env python3
"""Read the trademark case files and save the compact extract the article uses.

The source is a set of large tables: one row per U.S. trademark application,
one per owner and one per prosecution event (about 2.5 GB of Parquet files).
That is too big to commit, so this script does the only step of the pipeline
that touches it. It writes five small tables of *counts* to data/raw/:

- tm-applications-by-month.csv   applications by filing month, U.S. or foreign
                                 applicant, attorney listed or not, and kind
                                 of applicant
- tm-applications-by-state.csv   U.S. applications by fiscal year and state
- tm-applications-by-class.csv   U.S. applications by fiscal year and class
- tm-outcomes-by-quarter.csv     what happened to U.S. applications, by the
                                 quarter they were filed in
- tm-attorney-status-changes.csv how often the attorney field changed between
                                 two builds of the dataset two months apart

No application-level record, applicant name or attorney name is saved.
manifest.json records the checksum of every source file. Run (downloads the
files on first use; needs the duckdb package):

    python3 investigations/trademark-self-filing/scripts/fetch_data.py

To reuse a folder that already holds the files:

    python3 investigations/trademark-self-filing/scripts/fetch_data.py --cache-dir /path/to/folder
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import Request, urlopen

import duckdb

# --- snippet: request ---
# The tables come from a public rebuild of the USPTO's bulk XML files (annual
# file to 31 December 2025, then every daily file to 30 November 2026). The
# USPTO's own portal has required a signed-in account since June 2026. The
# revision is pinned so that a later rebuild cannot change the numbers.
MIRROR = "https://huggingface.co/datasets/illeatmyhat/uspto-trademarks"
REVISION = "8ebca96fccb92622b2892676620a444ede336f57"
SOURCE_FILES = [
    # One row per application, in its latest state. The repository also holds
    # two files from an earlier build (data_1, data_2); data_0 is the complete
    # current table, so it is the only one read for the main analysis.
    "data/case_file/data_0.parquet",
    # Owners: data_0 and data_1 together are the current table.
    "data/owner/data_0.parquet",
    "data/owner/data_1.parquet",
    # Prosecution events, split across three files.
    "data/event/data_0.parquet",
    "data/event/data_1.parquet",
    "data/event/data_2.parquet",
    # Goods and services classes.
    "data/intl_class/data_0.parquet",
    # The earlier build of the case file, cut off on 30 September 2026. Used
    # only to measure how often the attorney field changes after filing.
    "data/case_file/data_2.parquet",
]

# Keep applications filed from fiscal year 2010 (1 October 2009) to the last
# day the daily files cover.
FIRST_FILING_DATE = "2009-10-01"
LAST_FILING_DATE = "2026-11-30"
# The state, class and outcome tables are only used for recent years.
DETAIL_FIRST_FILING_DATE = "2014-10-01"
# --- end snippet: request ---

ARTICLE_DIR = Path(__file__).resolve().parents[1]
RAW_DIR = ARTICLE_DIR / "data" / "raw"
MANIFEST_PATH = RAW_DIR / "manifest.json"
USER_AGENT = "public-data-investigation/1.0"


def download(path: str, cache_dir: Path) -> Path:
    """Fetch one file of the pinned revision into the cache, unless it is already there."""
    destination = cache_dir / path
    if destination.exists():
        return destination
    destination.parent.mkdir(parents=True, exist_ok=True)
    request = Request(f"{MIRROR}/resolve/{REVISION}/{path}", headers={"User-Agent": USER_AGENT})
    partial = destination.with_suffix(".part")
    with urlopen(request, timeout=120) as response, partial.open("wb") as output:
        while chunk := response.read(1 << 20):
            output.write(chunk)
    partial.rename(destination)
    return destination


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        while chunk := source.read(1 << 20):
            digest.update(chunk)
    return digest.hexdigest()


def write_table(con: duckdb.DuckDBPyConnection, name: str, query: str) -> dict[str, object]:
    """Run a query and save its result as data/raw/<name>."""
    result = con.sql(query)
    path = RAW_DIR / name
    with path.open("w", encoding="utf-8", newline="") as output:
        writer = csv.writer(output, lineterminator="\n")
        writer.writerow(result.columns)
        rows = result.fetchall()
        writer.writerows(rows)
    print(f"Wrote {len(rows):>6} rows to {path.relative_to(ARTICLE_DIR)}")
    return {"path": name, "sha256": sha256(path), "bytes": path.stat().st_size, "rows": len(rows)}


def build(con: duckdb.DuckDBPyConnection, cache: Path) -> dict[str, int]:
    """Build one working table with a row per application, then the event summaries."""
    # --- snippet: extract ---
    # One row per application filed in the window. An application is
    # "unrepresented" if no attorney of record is listed on it.
    con.sql(f"""
        create table case_file as
        select serial_no, filing_dt, registration_dt, abandon_dt,
               nullif(trim(attorney_name), '') is null as unrepresented
        from '{cache}/data/case_file/data_0.parquet'
        where filing_dt between '{FIRST_FILING_DATE}' and '{LAST_FILING_DATE}'
    """)
    # The applicant: the first-listed owner of party type 10, "original
    # applicant". Later owners (after an assignment, say) are ignored.
    con.sql(f"""
        create table applicant as
        select serial_no, own_addr_country_cd as country, own_addr_state_cd as state,
               own_entity_cd as entity
        from read_parquet(['{cache}/data/owner/data_0.parquet', '{cache}/data/owner/data_1.parquet'])
        where own_type_cd = '10' and serial_no in (select serial_no from case_file)
        qualify row_number() over (partition by serial_no order by own_seq) = 1
    """)
    con.sql("""
        create table application as
        select c.*, a.state,
               -- A U.S. applicant: the address is in the United States. A few
               -- older records have a state but no country code.
               (a.country = 'US' or (a.country is null and a.state is not null)) as us_applicant,
               case a.entity when '01' then 'individual' when '16' then 'llc'
                             when '03' then 'corporation' else 'other' end as applicant_kind,
               -- Federal fiscal year: FY2026 is October 2025 to September 2026.
               year(c.filing_dt) + (month(c.filing_dt) >= 10)::int as fiscal_year
        from case_file c join applicant a using (serial_no)
    """)
    # --- end snippet: extract ---

    # --- snippet: events ---
    # Dates of the examiner's first decisions, from the prosecution history.
    # An "office action" is a letter refusing registration or requiring a
    # change: a non-final action (CNRT written, GNRT e-mailed) or a priority
    # action (CPRA, GPRA). "Approved" means approved for publication on the
    # Principal Register (CNSA) or for the Supplemental Register (CNTA).
    con.sql(f"""
        create table examination as
        select serial_no,
               min(event_dt) filter (event_cd in ('CNRT', 'GNRT', 'CPRA', 'GPRA')) as first_office_action,
               min(event_dt) filter (event_cd in ('CNSA', 'CNTA')) as first_approval
        from read_parquet('{cache}/data/event/*.parquet')
        where serial_no in (select serial_no from application
                            where us_applicant and filing_dt >= '{DETAIL_FIRST_FILING_DATE}')
        group by serial_no
    """)
    # --- end snippet: events ---

    counts = con.sql("""
        select (select count(*) from case_file), (select count(*) from application),
               (select count(*) from application where us_applicant)
    """).fetchall()[0]
    return {"applications_in_window": counts[0], "applications_with_applicant": counts[1],
            "applications_us": counts[2], "applications_without_applicant": counts[0] - counts[1]}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--cache-dir", type=Path, default=Path(tempfile.gettempdir()) / "uspto-trademarks-mirror",
                        help="Folder for the downloaded Parquet files (reused if they are already there).")
    args = parser.parse_args()
    cache = args.cache_dir.resolve()
    RAW_DIR.mkdir(parents=True, exist_ok=True)

    sources = []
    for path in SOURCE_FILES:
        local = download(path, cache)
        sources.append({"path": path, "sha256": sha256(local), "bytes": local.stat().st_size})
        print(f"Have {path}")

    con = duckdb.connect()
    records = build(con, cache)
    files = []

    files.append(write_table(con, "tm-applications-by-month.csv", """
        select strftime(date_trunc('month', filing_dt), '%Y-%m') as filing_month,
               us_applicant::int as us_applicant, unrepresented::int as unrepresented,
               applicant_kind, count(*) as applications
        from application group by all order by all
    """))

    files.append(write_table(con, "tm-applications-by-state.csv", f"""
        select fiscal_year, coalesce(state, '') as state, unrepresented::int as unrepresented,
               count(*) as applications
        from application
        where us_applicant and filing_dt >= '{DETAIL_FIRST_FILING_DATE}' and fiscal_year <= 2026
        group by all order by all
    """))

    files.append(write_table(con, "tm-applications-by-class.csv", f"""
        with first_class as (
            select serial_no, intl_class_cd
            from '{cache}/data/intl_class/data_0.parquet'
            qualify row_number() over (partition by serial_no order by class_seq) = 1
        )
        select fiscal_year, coalesce(intl_class_cd, '') as first_class,
               unrepresented::int as unrepresented, count(*) as applications
        from application left join first_class using (serial_no)
        where us_applicant and filing_dt >= '{DETAIL_FIRST_FILING_DATE}' and fiscal_year <= 2026
        group by all order by all
    """))

    # --- snippet: outcomes ---
    # Outcomes by the quarter an application was filed in. "Examined" means the
    # examiner has either sent an office action or approved the application.
    # The 24-month outcomes are only meaningful for quarters that ended at
    # least 24 months before the data stop; analyze.py applies that cut-off.
    files.append(write_table(con, "tm-outcomes-by-quarter.csv", f"""
        select strftime(date_trunc('quarter', filing_dt), '%Y-%m') as filing_quarter,
               unrepresented::int as unrepresented,
               count(*) as applications,
               count(*) filter (first_office_action is not null or first_approval is not null) as examined,
               count(*) filter (first_office_action is not null and
                                (first_approval is null or first_office_action < first_approval))
                   as first_action_office_action,
               count(*) filter (registration_dt <= filing_dt + interval 24 month) as registered_24m,
               count(*) filter (abandon_dt <= filing_dt + interval 24 month) as abandoned_24m,
               cast(median(least(first_office_action, first_approval) - filing_dt) as integer)
                   as median_days_to_first_action
        from application left join examination using (serial_no)
        where us_applicant and filing_dt >= '{DETAIL_FIRST_FILING_DATE}'
        group by all order by all
    """))
    # --- end snippet: outcomes ---

    # --- snippet: status-changes ---
    # Each application appears once, in its latest state, so the attorney
    # field says who represents the applicant *now*. To see how often that
    # changes, compare the current table with an earlier build of it, cut off
    # two months before, for the applications that are in both.
    files.append(write_table(con, "tm-attorney-status-changes.csv", f"""
        with earlier as (
            select serial_no, nullif(trim(attorney_name), '') is null as unrepresented_earlier
            from '{cache}/data/case_file/data_2.parquet'
        )
        select strftime(date_trunc('quarter', filing_dt), '%Y-%m') as filing_quarter,
               count(*) as applications,
               count(*) filter (unrepresented_earlier) as unrepresented_earlier,
               count(*) filter (unrepresented) as unrepresented_later,
               count(*) filter (unrepresented_earlier and not unrepresented) as gained_attorney,
               count(*) filter (not unrepresented_earlier and unrepresented) as lost_attorney
        from application join earlier using (serial_no)
        where us_applicant and filing_dt >= '{DETAIL_FIRST_FILING_DATE}'
        group by all order by all
    """))
    # --- end snippet: status-changes ---

    manifest = {
        "retrieved_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "source": {"mirror": MIRROR, "revision": REVISION, "files": sources},
        "window": {"first_filing_date": FIRST_FILING_DATE, "last_filing_date": LAST_FILING_DATE},
        "source_records": records,
        "files": files,
    }
    MANIFEST_PATH.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {MANIFEST_PATH.relative_to(ARTICLE_DIR)}")


if __name__ == "__main__":
    main()

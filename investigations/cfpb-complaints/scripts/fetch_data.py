#!/usr/bin/env python3
"""Download the CFPB complaint database and save the compact extract the article uses.

The source is one file with every complaint the Consumer Financial Protection
Bureau has published since December 2011: about 20 million rows, 6 GB of text
inside a 380 MB zip. This script streams it once and writes two small tables
of *counts* to data/raw/:

- cfpb-complaints-by-month.csv   complaints by month received, product, how
                                 they were submitted, tags, the company's
                                 response, and whether the company is one of
                                 the three national credit bureaus
- cfpb-complaints-by-state.csv   complaints by fiscal year, state, product and
                                 the same credit-bureau flag

No complaint-level record is saved. manifest.json records the checksum of the
source zip. The CFPB adds to the file every day, so a later download will
differ. Run (needs the network and about 5 minutes):

    python3 investigations/cfpb-complaints/scripts/fetch_data.py

To rebuild the extract from a copy of the zip you already have:

    python3 investigations/cfpb-complaints/scripts/fetch_data.py --source-zip complaints.csv.zip

It uses only the Python standard library, plus the system's `curl` program
for the download itself.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import subprocess
import tempfile
import zipfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

# --- snippet: request ---
SOURCE_URL = "https://files.consumerfinance.gov/ccdb/complaints.csv.zip"

# Keep complaints received from December 2011, the first month in the file,
# to November 2026, the last full month when the file was downloaded.
FIRST_MONTH = "2011-12"
LAST_MONTH = "2026-11"
# The columns the extract needs. If the CFPB renames one, stop.
REQUIRED = ["Date received", "Product", "State", "Tags", "Submitted via", "Company",
            "Company response to consumer"]
# The three national credit bureaus, as the CFPB spells their names.
CREDIT_BUREAUS = {
    "EQUIFAX, INC.",
    "Experian Information Solutions Inc.",
    "TRANSUNION INTERMEDIATE HOLDINGS, INC.",
}
# --- end snippet: request ---

ARTICLE_DIR = Path(__file__).resolve().parents[1]
RAW_DIR = ARTICLE_DIR / "data" / "raw"
MONTH_PATH = RAW_DIR / "cfpb-complaints-by-month.csv"
STATE_PATH = RAW_DIR / "cfpb-complaints-by-state.csv"
MANIFEST_PATH = RAW_DIR / "manifest.json"


def response_headers(url: str) -> dict[str, str]:
    """The headers the server sends for a URL, without downloading it."""
    reply = subprocess.run(["curl", "-sSIL", "--fail", url], check=True, capture_output=True, text=True).stdout
    pairs = (line.split(":", 1) for line in reply.splitlines() if ":" in line)
    return {name.strip().lower(): value.strip() for name, value in pairs}


def download(url: str, destination: Path) -> dict[str, str]:
    """Save a URL to disk and return the response headers worth recording.

    The CFPB's file server turns away Python's own downloader (HTTP 403) but
    serves the system's `curl` program, so the script asks curl to fetch it.
    """
    subprocess.run(["curl", "-sSL", "--fail", "-o", str(destination), url], check=True)
    return {"last_modified": response_headers(url).get("last-modified", "")}


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        while chunk := source.read(1 << 20):
            digest.update(chunk)
    return digest.hexdigest()


# --- snippet: extract ---
def fiscal_year(month: str) -> int:
    """Federal fiscal year: FY2026 runs from October 2025 to September 2026."""
    year, number = int(month[:4]), int(month[5:7])
    return year + 1 if number >= 10 else year


def extract(zip_path: Path) -> dict[str, object]:
    """Read the complaint file once and count complaints in the cells the article needs."""
    by_month: Counter = Counter()
    by_state: Counter = Counter()
    stats = Counter()

    with zipfile.ZipFile(zip_path) as archive:
        members = archive.namelist()
        if len(members) != 1:
            raise ValueError(f"Expected one file in the zip, found {members}")
        with archive.open(members[0]) as raw:
            reader = csv.DictReader(io.TextIOWrapper(raw, encoding="utf-8", newline=""))
            missing = set(REQUIRED) - set(reader.fieldnames or [])
            if missing:
                raise ValueError(f"The complaint file is missing columns: {sorted(missing)}")
            for row in reader:
                stats["records_read"] += 1
                month = row["Date received"][:7]          # YYYY-MM-DD
                if month > LAST_MONTH:
                    stats["records_after_window"] += 1
                    continue
                if month < FIRST_MONTH or len(month) != 7:
                    stats["records_malformed"] += 1       # counted, never guessed at
                    continue
                stats["records_kept"] += 1
                bureau = "yes" if row["Company"] in CREDIT_BUREAUS else "no"
                by_month[(month, row["Product"], row["Submitted via"], row["Tags"],
                          row["Company response to consumer"], bureau)] += 1
                by_state[(fiscal_year(month), row["State"], row["Product"], bureau)] += 1

    if stats["records_kept"] < 15_000_000:
        raise ValueError(f"Only {stats['records_kept']} complaints in the window; expected over 15 million")
    return {"by_month": by_month, "by_state": by_state, "stats": stats}
# --- end snippet: extract ---


def write_counts(path: Path, columns: list[str], counts: Counter) -> int:
    with path.open("w", encoding="utf-8", newline="") as output:
        writer = csv.writer(output, lineterminator="\n")
        writer.writerow(columns)
        for key in sorted(counts, key=lambda k: tuple(str(part) for part in k)):
            writer.writerow([*key, counts[key]])
    return len(counts)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--source-zip", type=Path, help="use this copy of the CFPB zip instead of downloading it")
    args = parser.parse_args()
    retrieved_at = datetime.now(timezone.utc).isoformat(timespec="seconds")

    with tempfile.TemporaryDirectory() as scratch:
        if args.source_zip:
            # Record the server's date only if the local copy is the file
            # the CFPB is serving now (same size).
            zip_path = args.source_zip
            served = response_headers(SOURCE_URL)
            same = int(served.get("content-length", -1)) == zip_path.stat().st_size
            headers = {"last_modified": served.get("last-modified", "") if same else ""}
        else:
            zip_path = Path(scratch) / "complaints.csv.zip"
            print(f"Downloading {SOURCE_URL} (about 380 MB) ...")
            headers = download(SOURCE_URL, zip_path)
        result = extract(zip_path)
        source = {
            "source_url": SOURCE_URL,
            "sha256": sha256_of(zip_path),
            "bytes": zip_path.stat().st_size,
            "last_modified": headers["last_modified"],
        }
        RAW_DIR.mkdir(parents=True, exist_ok=True)

    files = []
    for path, columns, counts in [
        (MONTH_PATH, ["month", "product", "submitted_via", "tags", "company_response", "credit_bureau", "complaints"],
         result["by_month"]),
        (STATE_PATH, ["fiscal_year", "state", "product", "credit_bureau", "complaints"], result["by_state"]),
    ]:
        rows = write_counts(path, columns, counts)
        files.append({"path": path.name, "sha256": sha256_of(path), "bytes": path.stat().st_size, "rows": rows})
    manifest = {
        "retrieved_at_utc": retrieved_at,
        "source": source,
        "window": {"first_month": FIRST_MONTH, "last_month": LAST_MONTH},
        "source_records": dict(sorted(result["stats"].items())),
        "files": files,
    }
    MANIFEST_PATH.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    for entry in files:
        print(f"Wrote {entry['path']} ({entry['bytes']:,} bytes)")


if __name__ == "__main__":
    main()

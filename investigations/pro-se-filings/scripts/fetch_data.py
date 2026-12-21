#!/usr/bin/env python3
"""Download the FJC civil case file and save the compact extract the article uses.

The source is one very large file: every federal civil case since 1988, one
row per case (about 2 GB of text inside a 330 MB zip). That is too big to
commit, so this script does the only step of the pipeline that touches it. It
streams the file once and writes two small tables of *counts* to data/raw/:

- idb-civil-filings-by-month.csv      cases by filing month, nature of suit,
                                      origin, jurisdiction and pro se status
- idb-civil-filings-by-district.csv   cases by fiscal year, district, nature
                                      of suit, origin and pro se status

No case-level record is saved, and party names are not read at all. manifest.json records the
checksum of the source zip, so anyone can confirm they are starting from the
same file. Run (needs the network and about 3 minutes):

    python3 investigations/pro-se-filings/scripts/fetch_data.py

To rebuild the extract from a copy of the zip you already have:

    python3 investigations/pro-se-filings/scripts/fetch_data.py --source-zip cv88on_0.zip

It uses only the Python standard library, so there is nothing to install.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import tempfile
import zipfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import Request, urlopen

# --- snippet: request ---
# The cumulative civil file: cases terminated since 1988 plus cases still
# pending when the file was cut. The FJC replaces it every quarter.
SOURCE_URL = "https://www.fjc.gov/sites/default/files/idb/textfiles/cv88on_0.zip"
CODEBOOK_URL = (
    "https://www.fjc.gov/sites/default/files/idb/codebooks/"
    "Civil%20Codebook%201988%20Forward%2010252023.pdf"
)

# Keep cases filed in fiscal years 2005-2026 (1 October 2004 to 30 September
# 2026). The file is complete through 30 September 2026. The pro se field is
# filled in for every case filed since 1999, so the whole window is covered.
FIRST_MONTH = (2004, 10)
LAST_MONTH = (2026, 9)
# The district table is only used for recent years, so it starts later.
DISTRICT_FIRST_FISCAL_YEAR = 2015
# The columns the extract needs. If the FJC renames one, stop.
REQUIRED = ["DISTRICT", "ORIGIN", "FILEDATE", "JURIS", "NOS", "PROSE"]
# --- end snippet: request ---

def fiscal_year(year: int, month: int) -> int:
    """Federal fiscal year: FY2026 runs from October 2025 to September 2026."""
    return year + 1 if month >= 10 else year

ARTICLE_DIR = Path(__file__).resolve().parents[1]
RAW_DIR = ARTICLE_DIR / "data" / "raw"
MONTH_PATH = RAW_DIR / "idb-civil-filings-by-month.csv"
DISTRICT_PATH = RAW_DIR / "idb-civil-filings-by-district.csv"
CODEBOOK_PATH = RAW_DIR / "idb-civil-codebook.pdf"
MANIFEST_PATH = RAW_DIR / "manifest.json"
USER_AGENT = "public-data-investigation/1.0"


def download(url: str, destination: Path) -> dict[str, str]:
    """Stream a URL to disk and return the response headers worth recording."""
    request = Request(url, headers={"User-Agent": USER_AGENT})
    with urlopen(request, timeout=300) as response, destination.open("wb") as out:
        while chunk := response.read(1 << 20):
            out.write(chunk)
        return {"last_modified": response.headers.get("Last-Modified", "")}


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        while chunk := source.read(1 << 20):
            digest.update(chunk)
    return digest.hexdigest()


# --- snippet: extract ---
def extract(zip_path: Path) -> dict[str, object]:
    """Read the case file once and count cases in the cells the article needs."""
    by_month: Counter = Counter()
    by_district: Counter = Counter()
    stats = Counter()

    with zipfile.ZipFile(zip_path) as archive:
        members = archive.namelist()
        if len(members) != 1:
            raise ValueError(f"Expected one file in the zip, found {members}")
        with archive.open(members[0]) as raw:
            # The file is tab-delimited with no quoting; names contain
            # Latin-1 characters.
            text = io.TextIOWrapper(raw, encoding="latin-1", newline="")
            header = text.readline().rstrip("\r\n").split("\t")
            missing = set(REQUIRED) - set(header)
            if missing:
                raise ValueError(f"The case file is missing columns: {sorted(missing)}")
            col = {name: header.index(name) for name in REQUIRED}

            for line in text:
                fields = line.rstrip("\r\n").split("\t")
                stats["records_read"] += 1
                if len(fields) != len(header):
                    stats["records_malformed"] += 1      # counted, never guessed at
                    continue
                filed = fields[col["FILEDATE"]]          # MM/DD/YYYY
                try:
                    year, month = int(filed[6:10]), int(filed[0:2])
                except ValueError:
                    stats["records_malformed"] += 1
                    continue
                if (year, month) < FIRST_MONTH:
                    continue
                if (year, month) > LAST_MONTH:
                    stats["records_after_window"] += 1
                    continue
                stats["records_kept"] += 1

                district, nos = fields[col["DISTRICT"]], fields[col["NOS"]]
                origin, juris = fields[col["ORIGIN"]], fields[col["JURIS"]]
                prose = fields[col["PROSE"]]
                fy = fiscal_year(year, month)

                by_month[(f"{year}-{month:02d}", nos, origin, juris, prose)] += 1
                if fy >= DISTRICT_FIRST_FISCAL_YEAR:
                    by_district[(fy, district, nos, origin, prose)] += 1

    if stats["records_kept"] < 5_000_000:
        raise ValueError(f"Only {stats['records_kept']} cases in the window; expected over 5 million")

    return {"by_month": by_month, "by_district": by_district, "stats": stats}
# --- end snippet: extract ---


def write_counts(path: Path, columns: list[str], counts: Counter) -> int:
    with path.open("w", encoding="utf-8", newline="") as output:
        writer = csv.writer(output, lineterminator="\n")
        writer.writerow(columns)
        for key in sorted(counts):
            writer.writerow([*key, counts[key]])
    return len(counts)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--source-zip", type=Path, help="use this copy of the FJC zip instead of downloading it")
    args = parser.parse_args()
    retrieved_at = datetime.now(timezone.utc).isoformat(timespec="seconds")

    with tempfile.TemporaryDirectory() as scratch:
        if args.source_zip:
            # Record the server's date only if the local copy is the file
            # the FJC is serving now (same size).
            zip_path = args.source_zip
            with urlopen(Request(SOURCE_URL, method="HEAD", headers={"User-Agent": USER_AGENT}), timeout=60) as head:
                same = int(head.headers.get("Content-Length", -1)) == zip_path.stat().st_size
                headers = {"last_modified": head.headers.get("Last-Modified", "") if same else ""}
        else:
            zip_path = Path(scratch) / "cv88on_0.zip"
            print(f"Downloading {SOURCE_URL} (about 330 MB) ...")
            headers = download(SOURCE_URL, zip_path)
        codebook_tmp = Path(scratch) / "codebook.pdf"
        download(CODEBOOK_URL, codebook_tmp)
        if not codebook_tmp.read_bytes().startswith(b"%PDF"):
            raise ValueError("The codebook response is not a PDF")

        result = extract(zip_path)
        source = {
            "source_url": SOURCE_URL,
            "sha256": sha256_of(zip_path),
            "bytes": zip_path.stat().st_size,
            "last_modified": headers["last_modified"],
        }

        # Write only after everything above succeeded, so a failed refresh
        # never leaves a half-updated snapshot behind.
        RAW_DIR.mkdir(parents=True, exist_ok=True)
        CODEBOOK_PATH.write_bytes(codebook_tmp.read_bytes())

    files = []
    for path, columns, counts in [
        (MONTH_PATH, ["filing_month", "nos", "origin", "jurisdiction", "prose", "cases"], result["by_month"]),
        (DISTRICT_PATH, ["fiscal_year", "district", "nos", "origin", "prose", "cases"], result["by_district"]),
    ]:
        rows = write_counts(path, columns, counts)
        files.append({"path": path.name, "sha256": sha256_of(path), "bytes": path.stat().st_size, "rows": rows})
    files.append({
        "path": CODEBOOK_PATH.name, "source_url": CODEBOOK_URL,
        "sha256": sha256_of(CODEBOOK_PATH), "bytes": CODEBOOK_PATH.stat().st_size,
    })

    manifest = {
        "retrieved_at_utc": retrieved_at,
        "source": source,
        "window": {
            "first_filing_month": f"{FIRST_MONTH[0]}-{FIRST_MONTH[1]:02d}",
            "last_filing_month": f"{LAST_MONTH[0]}-{LAST_MONTH[1]:02d}",
        },
        "source_records": dict(sorted(result["stats"].items())),
        "files": files,
    }
    MANIFEST_PATH.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    for entry in files:
        print(f"Wrote {entry['path']} ({entry['bytes']:,} bytes)")


if __name__ == "__main__":
    main()

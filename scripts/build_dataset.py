#!/usr/bin/env python3
"""Build the Zenodo dataset snapshot of Crisis in Data from the public CSV downloads.

    python scripts/build_dataset.py [--base-url https://crisisindata.org] [--out dataset/build]

Reads /lage/<slug>/daten.csv for every crisis and the climate page, so it needs no database access
and publishes exactly what the site already publishes (ACLED is excluded there already). Then:

  - renames the columns to English and translates a few fixed labels (see VALUE_MAP)
  - drops datasets that must not be redistributed under CC BY 4.0 (EXCLUDE_DATASETS)
  - writes crisisindata_indicators.csv, sources.csv, datapackage.json, manifest.json
  - copies dataset/README.md next to them

Fails on any HTTP error, unexpected header or empty crisis, so a broken run never becomes a release.
Standard library only: runs on python:3.12-slim without pip install.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import shutil
import sys
import urllib.request
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
README = ROOT / "dataset" / "README.md"

# URL slug -> crisis code in the dataset (same codes as app/conflicts.py; KLIMA becomes CLIMATE)
CRISES = {
    "gaza": "GAZA",
    "sudan": "SUDAN",
    "kongo": "COD",
    "myanmar": "MMR",
    "jemen": "YEM",
    "ukraine": "UKR",
    "klima": "CLIMATE",
}

# Header of /lage/<slug>/daten.csv (app/main.py, crisis_csv) -> column in the dataset
COLUMNS = {
    "konflikt": "crisis",
    "datensatz": "dataset",
    "kennzahl": "indicator",
    "gebiet": "area",
    "wert": "value",
    "einheit": "unit",
    "von": "period_start",
    "bis": "period_end",
    "quelle": "source",
    "quelle_url": "source_url",
}
FIELDS = list(COLUMNS.values())

# ACLED (already excluded by the site) and IDMC (CC BY-NC) are never redistributed
EXCLUDE_DATASETS = {"conflict-events", "conflict-events-adm2", "disaster-displacement"}

# Fixed German labels from the pipeline -> English. Indicator names are not translated here.
VALUE_MAP = {
    "crisis": {"KLIMA": "CLIMATE"},
    "unit": {"Personen": "people"},
    "area": {"Westjordanland": "West Bank", "Gazastreifen": "Gaza Strip"},
    "source": {
        "Gesundheitsministerium Gaza via Tech for Palestine": "Ministry of Health Gaza via Tech for Palestine",
    },
}

USER_AGENT = "crisisindata-dataset-build/1.0 (+https://crisisindata.org)"


def fetch(url: str, timeout: int = 60) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "text/csv"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        if resp.status != 200:
            raise RuntimeError(f"{url}: HTTP {resp.status}")
        ctype = resp.headers.get("Content-Type", "")
        if "csv" not in ctype:
            # A Cloudflare challenge or an error page arrives as HTML with status 200
            raise RuntimeError(f"{url}: expected CSV, got {ctype!r}")
        return resp.read().decode("utf-8-sig")


def norm_value(v: str) -> str:
    """12345.0 -> 12345, keep real decimals, empty stays empty."""
    if v in ("", "None"):
        return ""
    try:
        f = float(v)
    except ValueError:
        return v
    return str(int(f)) if f.is_integer() else repr(f)


def read_crisis(base_url: str, slug: str) -> list[dict]:
    text = fetch(f"{base_url}/lage/{slug}/daten.csv")
    reader = csv.DictReader(io.StringIO(text))
    if reader.fieldnames != list(COLUMNS):
        raise RuntimeError(f"{slug}: unexpected header {reader.fieldnames}")
    rows = []
    for raw in reader:
        row = {COLUMNS[k]: (raw[k] or "").strip() for k in COLUMNS}
        if row["dataset"] in EXCLUDE_DATASETS:
            continue
        for col, mapping in VALUE_MAP.items():
            row[col] = mapping.get(row[col], row[col])
        row["value"] = norm_value(row["value"])
        rows.append(row)
    return rows


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def write_csv(path: Path, fields: list, rows: list) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def datapackage(version: str) -> dict:
    s = lambda name, typ, desc, **kw: {"name": name, "type": typ, "description": desc, **kw}
    return {
        "name": "crisisindata-indicators",
        "title": "Crisis in Data — Humanitarian and Climate Indicators",
        "version": version,
        "homepage": "https://crisisindata.org",
        "licenses": [{"name": "CC-BY-4.0", "path": "https://creativecommons.org/licenses/by/4.0/",
                      "title": "Creative Commons Attribution 4.0"}],
        "contributors": [{"title": "Torsten Albrecht", "role": "author"}],
        "resources": [
            {
                "name": "indicators",
                "path": "crisisindata_indicators.csv",
                "format": "csv", "mediatype": "text/csv", "encoding": "utf-8",
                "schema": {
                    "fields": [
                        s("crisis", "string", "Crisis code (GAZA, SUDAN, COD, MMR, YEM, UKR, CLIMATE)"),
                        s("dataset", "string", "Thematic group"),
                        s("indicator", "string", "Indicator name"),
                        s("area", "string", "admin1 area; empty = nationwide or global"),
                        s("value", "number", "The figure; empty if not reported"),
                        s("unit", "string", "Unit of value"),
                        s("period_start", "date", "Start of the reference period or reporting day"),
                        s("period_end", "date", "End of the reference period"),
                        s("source", "string", "Original source"),
                        s("source_url", "string", "URL of the source", format="uri"),
                    ],
                    "primaryKey": ["crisis", "dataset", "indicator", "area", "period_start"],
                    "missingValues": [""],
                },
            },
            {
                "name": "sources",
                "path": "sources.csv",
                "format": "csv", "mediatype": "text/csv", "encoding": "utf-8",
                "schema": {"fields": [s("source", "string", "Original source"),
                                      s("source_url", "string", "URL of the source", format="uri"),
                                      s("rows", "integer", "Rows in crisisindata_indicators.csv")]},
            },
        ],
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--base-url", default="https://crisisindata.org")
    ap.add_argument("--out", default=str(ROOT / "dataset" / "build"))
    ap.add_argument("--version", default="", help="dataset version for datapackage/manifest")
    args = ap.parse_args()
    base = args.base_url.rstrip("/")
    out = Path(args.out)
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)

    all_rows, per_crisis = [], {}
    for slug, code in CRISES.items():
        rows = read_crisis(base, slug)
        if not rows:
            raise RuntimeError(f"{slug}: no rows - refusing to build an incomplete snapshot")
        per_crisis[code] = len(rows)
        all_rows.extend(rows)
        print(f"{code:8} {len(rows):>7} rows")

    key = lambda r: (r["crisis"], r["dataset"], r["indicator"], r["area"], r["period_start"])
    all_rows.sort(key=key)
    dupes = [k for k, n in Counter(map(key, all_rows)).items() if n > 1]
    if dupes:
        raise RuntimeError(f"{len(dupes)} duplicate keys, first: {dupes[0]}")

    write_csv(out / "crisisindata_indicators.csv", FIELDS, all_rows)
    src = Counter((r["source"], r["source_url"]) for r in all_rows)
    write_csv(out / "sources.csv", ["source", "source_url", "rows"],
              [{"source": s, "source_url": u, "rows": n} for (s, u), n in sorted(src.items())])
    (out / "datapackage.json").write_text(json.dumps(datapackage(args.version), indent=2, ensure_ascii=False) + "\n",
                                          encoding="utf-8")
    shutil.copy(README, out / "README.md")

    manifest = {
        "title": "Crisis in Data — Humanitarian and Climate Indicators",
        "version": args.version,
        "retrieved_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "retrieved_from": base,
        "rows_total": len(all_rows),
        "rows_per_crisis": per_crisis,
        "excluded_datasets": sorted(EXCLUDE_DATASETS),
        "files": {p.name: {"bytes": p.stat().st_size, "sha256": sha256(p)}
                  for p in sorted(out.iterdir()) if p.is_file()},
    }
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"total    {len(all_rows):>7} rows -> {out}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:  # noqa: BLE001 - one clear line in the CI log
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(1)

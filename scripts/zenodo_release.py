#!/usr/bin/env python3
"""Upload a dataset snapshot to Zenodo as a new version (or as the first version).

    python scripts/zenodo_release.py dataset/build

Environment:
  ZENODO_TOKEN       personal access token (scopes deposit:write, deposit:actions). Required.
  ZENODO_URL         https://sandbox.zenodo.org (default) or https://zenodo.org
  ZENODO_CONCEPT_ID  concept record ID of the dataset (the number in the concept DOI). Empty = create the
                     first version. Set it after the first release, then every run adds a new version.
  ZENODO_PUBLISH     "1" = publish. Anything else leaves a draft that you check and publish on Zenodo.
                     Publishing mints a DOI and cannot be undone.
  DATASET_VERSION    version string shown on Zenodo (default: UTC date, e.g. 2027-01-01)
  ORCID_ID           your ORCID iD (0000-0000-0000-0000); linked to the creator so the DOI shows up in ORCID
  RELEASE_NOTES      optional text for "Version notes"

Metadata comes from dataset/zenodo.json. Standard library only.
"""
from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
METADATA = ROOT / "dataset" / "zenodo.json"

API = os.environ.get("ZENODO_URL", "https://zenodo.org").rstrip("/") + "/api"
TOKEN = os.environ.get("ZENODO_TOKEN", "")


class ZenodoError(RuntimeError):
    pass


def call(method: str, url: str, body=None, raw: bytes | None = None) -> dict:
    """One API request. JSON in, JSON out; raw = file upload."""
    headers = {"Authorization": f"Bearer {TOKEN}", "Accept": "application/json"}
    data = None
    if raw is not None:
        data, headers["Content-Type"] = raw, "application/octet-stream"
    elif body is not None:
        data, headers["Content-Type"] = json.dumps(body).encode(), "application/json"
    req = urllib.request.Request(url if url.startswith("http") else API + url, data=data,
                                 headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=300) as resp:
            text = resp.read().decode() or "{}"
    except urllib.error.HTTPError as e:
        raise ZenodoError(f"{method} {url}: HTTP {e.code}: {e.read().decode(errors='replace')[:800]}") from None
    return json.loads(text)


def new_version(concept_id: str) -> dict:
    """Draft of a new version, starting from the latest published version of the concept."""
    latest = None
    # /versions/latest accepts the concept ID or any version ID; the plain record URL is the older fallback
    for path in (f"/records/{concept_id}/versions/latest", f"/records/{concept_id}"):
        try:
            latest = call("GET", path)
            break
        except ZenodoError as e:
            if "HTTP 404" not in str(e):
                raise
    if latest is None:
        raise ZenodoError(
            f"No published record with ID {concept_id} on {API}. Usual causes: the ID is from the sandbox "
            "while ZENODO_URL points to zenodo.org (or the other way round), or the first version is still "
            "an unpublished draft. For the first version on this server, remove ZENODO_CONCEPT_ID; after "
            "publishing, set it to the number of the concept DOI.")
    try:
        res = call("POST", f"/deposit/depositions/{latest['id']}/actions/newversion")
    except ZenodoError as e:
        if "draft" in str(e).lower():
            raise ZenodoError("An unpublished draft of this dataset already exists on Zenodo. "
                              "Publish or discard it there, then run again.") from None
        raise
    # Older API versions return the parent with a link to the draft, newer ones the draft itself
    draft_url = res.get("links", {}).get("latest_draft")
    return call("GET", draft_url) if draft_url else res


def clear_files(dep: dict) -> None:
    """A new version starts with the files of the previous one: remove them all."""
    for f in call("GET", f"/deposit/depositions/{dep['id']}/files") or []:
        call("DELETE", f"/deposit/depositions/{dep['id']}/files/{f['id']}")


def metadata(version: str) -> dict:
    meta = json.loads(METADATA.read_text(encoding="utf-8"))
    meta["version"] = version
    meta["publication_date"] = datetime.now(timezone.utc).date().isoformat()
    orcid = os.environ.get("ORCID_ID", "").strip()
    if orcid:
        for c in meta["creators"]:
            c.setdefault("orcid", orcid)
    notes = os.environ.get("RELEASE_NOTES", "").strip()
    if notes:
        meta["notes"] = notes
    return meta


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    folder = Path(sys.argv[1])
    files = sorted(p for p in folder.iterdir() if p.is_file())
    if not files:
        raise ZenodoError(f"{folder} is empty - run scripts/build_dataset.py first")
    if not TOKEN:
        raise ZenodoError("ZENODO_TOKEN is not set")

    version = os.environ.get("DATASET_VERSION", "").strip() or datetime.now(timezone.utc).date().isoformat()
    concept = os.environ.get("ZENODO_CONCEPT_ID", "").strip()
    print(f"Zenodo: {API}  version {version}  " + (f"new version of {concept}" if concept else "first version"))

    if concept:
        dep = new_version(concept)
        clear_files(dep)
    else:
        dep = call("POST", "/deposit/depositions", body={})

    bucket = dep["links"]["bucket"]
    for p in files:
        call("PUT", f"{bucket}/{p.name}", raw=p.read_bytes())
        print(f"  uploaded {p.name} ({p.stat().st_size} bytes)")

    dep = call("PUT", f"/deposit/depositions/{dep['id']}", body={"metadata": metadata(version)})

    if os.environ.get("ZENODO_PUBLISH") == "1":
        dep = call("POST", f"/deposit/depositions/{dep['id']}/actions/publish")
        print(f"Published: DOI {dep.get('doi')}  concept DOI {dep.get('conceptdoi')}")
        print(f"  {dep['links'].get('html') or dep['links'].get('record_html')}")
        if not concept:
            print(f"Set ZENODO_CONCEPT_ID={dep.get('conceptrecid')} in the CI variables for the next versions.")
    else:
        print(f"Draft ready (not published): {dep['links'].get('html')}")
        print("Check it on Zenodo and publish there, or run with ZENODO_PUBLISH=1.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except ZenodoError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(1)

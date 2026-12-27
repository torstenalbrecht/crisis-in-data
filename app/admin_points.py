"""Map district and province names from HDX HAPI to points on the map (centres from app/refdata/admin).

HAPI names areas according to OCHA's administrative data (CODs), the points come from geoBoundaries. The names
usually match, but not always in spelling and suffix ("Kherson Oblast" / "Khersonska").
Matching, in this order:
  1. a district with the same name (if there are several: the one in the matching province),
  2. a district with a very similar name in the matching province,
  3. otherwise the centre of the province (the map then shows the province name),
  4. otherwise nothing (the value is missing on the map; unmatched() lists such names for /admin/health).
"""
from __future__ import annotations

import json
import re
import unicodedata
from difflib import SequenceMatcher
from functools import lru_cache
from pathlib import Path
from typing import Optional

DIR = Path(__file__).resolve().parent / "refdata" / "admin"

# Affixes that don't matter for the comparison
_NOISE = re.compile(r"\b(oblast|governorate|state|region|province|district|division|raion|rayon|"
                    r"township|territory|territoire|ville|city|municipality|pca|muhafazat|wilayat)\b")


# Same areas, different names (after norm())
ALIASES = {"jazirah": "gezira", "gaza strip": "gaza"}


def norm(name: str) -> str:
    s = unicodedata.normalize("NFKD", name or "").encode("ascii", "ignore").decode().lower()
    s = s.replace("'", "").replace("`", "")
    s = _NOISE.sub(" ", s)
    s = re.sub(r"[^a-z0-9]+", " ", s).strip()
    s = re.sub(r"^(al|el|ad|aj|ar|as|ash|at|az|an)\s+", "", s)     # Arabic article
    s = s.replace("ou", "u").replace("ee", "i")                    # transliteration: Younis/Yunis, Jeenin/Jinin
    s = re.sub(r"(.)\1", r"\1", s)                                  # Doppelbuchstaben
    return ALIASES.get(s, s)


def _skeleton(s: str) -> str:
    return re.sub(r"[aeiouy ]", "", s)


def _stem(s: str) -> str:
    """Ukrainian/Russian endings: Polohivskyi ~ Polohy, Khersonska ~ Kherson."""
    s = re.sub(r"(ivskyi|ivskij|ivsky|skyi|skij|sky|ska|ske|ivka)$", "", s)
    return re.sub(r"[aeiouy]+$", "", s)


def _similar(a: str, b: str) -> float:
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    if len(a) >= 4 and len(b) >= 4 and (_stem(a) == _stem(b) or _skeleton(a) == _skeleton(b)):
        return 0.9
    for x, y in ((a, b), (b, a)):          # "wad madani al kubra" ~ "madani al kubra"
        if " " in y and len(y) >= 8 and x.endswith(y):
            return 0.9
    # Ukrainian adjective forms ("khersonska", "donetska") against the base form ("kherson", "donetsk")
    for x, y in ((a, b), (b, a)):
        if x.startswith(y) and len(y) >= 4 and len(x) - len(y) <= 4:
            return 0.93
    return SequenceMatcher(None, a, b).ratio()


@lru_cache(maxsize=None)
def _ref(iso3: str) -> Optional[dict]:
    path = DIR / f"{iso3.upper()}.json"
    if not path.exists():
        return None
    data = json.loads(path.read_text(encoding="utf-8"))
    for p in data["adm1"] + data["adm2"]:
        p["k"] = norm(p["n"])
    for p in data["adm2"]:
        p["ka1"] = norm(p.get("a1", ""))
    return data


def attribution(iso3: str) -> str:
    d = _ref(iso3)
    return d["source"].split(",")[0] if d else ""


@lru_cache(maxsize=4096)
def locate(iso3: str, admin1: str, admin2: str = "") -> Optional[tuple]:
    """(lat, lon, display name, level) for an area from HAPI, or None."""
    d = _ref(iso3)
    if not d:
        return None
    k1, k2 = norm(admin1), norm(admin2)

    def in_a1(p) -> float:
        return _similar(p["ka1"], k1) if k1 else 0.0

    if k2:
        same = [p for p in d["adm2"] if p["k"] == k2]
        if same:
            p = max(same, key=in_a1)
            return (p["lat"], p["lon"], admin2, 2)
        best, score = None, 0.0
        for p in d["adm2"]:
            if k1 and in_a1(p) < 0.75:
                continue
            s = _similar(p["k"], k2)
            if s > score:
                best, score = p, s
        if best and score >= 0.86:
            return (best["lat"], best["lon"], admin2, 2)
    if k1:
        best = max(d["adm1"], key=lambda p: _similar(p["k"], k1), default=None)
        if best and _similar(best["k"], k1) >= 0.75:
            return (best["lat"], best["lon"], admin1, 1)
    return None


def district_points(iso3: str, rows: list) -> tuple[list, list]:
    """rows: (admin1, admin2, events, fatalities, civ_events, civ_fatalities). Returns (points, unmatched)."""
    pts: dict = {}
    missing = []
    for adm1, adm2, ev, fat, civ_ev, civ_fat in rows:
        loc = locate(iso3, adm1 or "", adm2 or "")
        if not loc:
            missing.append(f"{adm1} / {adm2}" if adm2 else adm1)
            continue
        lat, lon, name, level = loc
        p = pts.setdefault((lat, lon), {"lat": lat, "lon": lon, "location": name, "admin1": adm1 or "", "level": level,
                                        "events": 0, "fatalities": 0, "civilian": 0, "civilian_fatalities": 0})
        p["events"] += int(ev or 0)
        p["fatalities"] += int(fat or 0)
        p["civilian"] += int(civ_ev or 0)
        p["civilian_fatalities"] += int(civ_fat or 0)
    out = sorted(pts.values(), key=lambda p: (-p["fatalities"], -p["events"]))
    return out, sorted(set(missing))


if __name__ == "__main__":
    # Which districts from HAPI can't be matched? python -m app.admin_points
    from app import conflicts
    from app.db import SessionLocal
    from app.lage_data import district_map
    with SessionLocal() as db:
        for code in conflicts.enabled_codes():
            dm = district_map(db, code)
            n2 = sum(1 for p in dm["points"] if p["level"] == 2)
            print(f"{code}: {n2} districts, {len(dm['points']) - n2} province centres, {len(dm['missing'])} without a place")
            for m in dm["missing"]:
                print("   ", m)

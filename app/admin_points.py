"""Bezirks- und Provinznamen aus HDX HAPI auf Kartenpunkte abbilden (Mittelpunkte aus app/refdata/admin).

HAPI nennt Gebiete nach den OCHA-Verwaltungsdaten (CODs), die Punkte stammen aus geoBoundaries. Die Namen
stimmen meist ueberein, aber nicht immer in Schreibweise und Zusatz ("Kherson Oblast" / "Khersonska").
Zuordnung, in dieser Reihenfolge:
  1. Bezirk mit gleichem Namen (bei mehreren: der in der passenden Provinz),
  2. Bezirk mit sehr aehnlichem Namen in der passenden Provinz,
  3. sonst der Mittelpunkt der Provinz (die Karte zeigt dann den Provinznamen),
  4. sonst nichts (der Wert fehlt auf der Karte; unmatched() listet solche Namen fuer /admin/health).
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

# Zusaetze, die fuer den Vergleich keine Rolle spielen
_NOISE = re.compile(r"\b(oblast|governorate|state|region|province|district|division|raion|rayon|"
                    r"township|territory|territoire|ville|city|municipality|pca|muhafazat|wilayat)\b")


# Gleiche Gebiete, andere Namen (nach norm())
ALIASES = {"jazirah": "gezira", "gaza strip": "gaza"}


def norm(name: str) -> str:
    s = unicodedata.normalize("NFKD", name or "").encode("ascii", "ignore").decode().lower()
    s = s.replace("'", "").replace("`", "")
    s = _NOISE.sub(" ", s)
    s = re.sub(r"[^a-z0-9]+", " ", s).strip()
    s = re.sub(r"^(al|el|ad|aj|ar|as|ash|at|az|an)\s+", "", s)     # arabischer Artikel
    s = s.replace("ou", "u").replace("ee", "i")                    # Umschrift: Younis/Yunis, Jeenin/Jinin
    s = re.sub(r"(.)\1", r"\1", s)                                  # Doppelbuchstaben
    return ALIASES.get(s, s)


def _skeleton(s: str) -> str:
    return re.sub(r"[aeiouy ]", "", s)


def _stem(s: str) -> str:
    """Ukrainische/russische Endungen: Polohivskyi ~ Polohy, Khersonska ~ Kherson."""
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
    # ukrainische Adjektivformen ("khersonska", "donetska") gegen Grundform ("kherson", "donetsk")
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
    """(lat, lon, Anzeigename, Ebene) fuer ein Gebiet aus HAPI, oder None."""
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
    """rows: (admin1, admin2, events, fatalities, civ_events, civ_fatalities). Gibt (Punkte, nicht zugeordnet)."""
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
    # Welche Kreise aus HAPI lassen sich nicht zuordnen? python -m app.admin_points
    from app import conflicts
    from app.db import SessionLocal
    from app.lage_data import district_map
    with SessionLocal() as db:
        for code in conflicts.enabled_codes():
            dm = district_map(db, code)
            n2 = sum(1 for p in dm["points"] if p["level"] == 2)
            print(f"{code}: {n2} Kreise, {len(dm['points']) - n2} Provinzmittelpunkte, {len(dm['missing'])} ohne Ort")
            for m in dm["missing"]:
                print("   ", m)

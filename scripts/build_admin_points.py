"""Create the centres of the administrative areas for the district map (once, or for new crises).

Source: geoBoundaries (gbOpen, simplified borders), https://www.geoboundaries.org -- licence per country in the
output file. Result: app/refdata/admin/<ISO3>.json with
  adm1: [{"n": Name, "lat", "lon"}]
  adm2: [{"n": name, "a1": name of the surrounding adm1, "lat", "lon"}]
The map matches the district names from HDX HAPI to these points (app/admin_points.py).

    python scripts/build_admin_points.py            # all crises from app/conflicts.py
    python scripts/build_admin_points.py SDN COD    # only these
"""
import json
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
OUT = ROOT / "app" / "refdata" / "admin"
BASE = "https://media.githubusercontent.com/media/wmgeolab/geoBoundaries/main/releaseData/gbOpen"


def fetch(url: str):
    # nosemgrep: dynamic-urllib-use-detected -- always below BASE
    with urllib.request.urlopen(url, timeout=120) as r:
        return json.loads(r.read().decode("utf-8"))


def ring_area_centroid(ring):
    """Area (signed) and centroid of a ring (Gauss's shoelace formula)."""
    a = cx = cy = 0.0
    for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1]):
        f = x1 * y2 - x2 * y1
        a += f
        cx += (x1 + x2) * f
        cy += (y1 + y2) * f
    if abs(a) < 1e-12:
        xs, ys = [p[0] for p in ring], [p[1] for p in ring]
        return 0.0, (sum(xs) / len(xs), sum(ys) / len(ys))
    a /= 2
    return a, (cx / (6 * a), cy / (6 * a))


def polygons(geom):
    if geom["type"] == "Polygon":
        return [geom["coordinates"]]
    if geom["type"] == "MultiPolygon":
        return geom["coordinates"]
    return []


def centroid(geom):
    """Centroid of the largest partial polygon (islands and exclaves don't pull the point into the sea)."""
    best = None
    for poly in polygons(geom):
        a, c = ring_area_centroid([tuple(p[:2]) for p in poly[0]])
        if best is None or abs(a) > best[0]:
            best = (abs(a), c)
    return best[1] if best else None


def inside(pt, geom) -> bool:
    x, y = pt
    for poly in polygons(geom):
        ring = poly[0]
        hit = False
        for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1]):
            if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
                hit = not hit
        if hit:
            return True
    return False


def build(iso3: str) -> dict:
    adm1 = fetch(f"{BASE}/{iso3}/ADM1/geoBoundaries-{iso3}-ADM1_simplified.geojson")
    adm2 = fetch(f"{BASE}/{iso3}/ADM2/geoBoundaries-{iso3}-ADM2_simplified.geojson")
    meta = {lv: fetch(f"{BASE}/{iso3}/{lv}/geoBoundaries-{iso3}-{lv}-metaData.json") for lv in ("ADM1", "ADM2")}
    a1 = []
    for f in adm1["features"]:
        c = centroid(f["geometry"])
        if c:
            a1.append({"n": f["properties"]["shapeName"], "lon": round(c[0], 3), "lat": round(c[1], 3), "_g": f["geometry"]})
    a2 = []
    for f in adm2["features"]:
        c = centroid(f["geometry"])
        if not c:
            continue
        parent = next((p["n"] for p in a1 if inside(c, p["_g"])), "")
        a2.append({"n": f["properties"]["shapeName"], "a1": parent, "lon": round(c[0], 3), "lat": round(c[1], 3)})
    for p in a1:
        del p["_g"]
    return {
        "iso3": iso3,
        "source": "geoBoundaries (gbOpen), https://www.geoboundaries.org",
        "license": {lv: m.get("boundaryLicense") for lv, m in meta.items()},
        "provider": {lv: m.get("boundarySource") for lv, m in meta.items()},
        "adm1": sorted(a1, key=lambda p: p["n"]),
        "adm2": sorted(a2, key=lambda p: (p["a1"], p["n"])),
    }


def main(args):
    from app import conflicts
    isos = [a.upper() for a in args] or sorted({conflicts.get(c).iso3 for c in conflicts.all_codes()})
    OUT.mkdir(parents=True, exist_ok=True)
    for iso in isos:
        data = build(iso)
        path = OUT / f"{iso}.json"
        path.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
        print(f"{path.relative_to(ROOT)}: {len(data['adm1'])} adm1, {len(data['adm2'])} adm2")


if __name__ == "__main__":
    main(sys.argv[1:])

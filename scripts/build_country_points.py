"""Mittelpunkte aller Laender fuer die Katastrophen-Karte der Klima-Seite (app/refdata/country_points.json).

ReliefWeb liefert zu einer Katastrophe nur das Land (ISO3), keine Koordinaten. Dieses Skript berechnet je Land einen
Punkt, der sicher an Land liegt (repraesentativer Punkt der groessten Teilflaeche, damit z. B. Frankreich nicht
nach Franzoesisch-Guayana und die USA nicht nach Alaska rutschen). Quelle: Natural Earth 1:50m ueber world-atlas.

Einmalig bzw. bei Bedarf, nach `make assets` (braucht assets/node_modules):

    pip install shapely pycountry
    python scripts/build_country_points.py
"""
import json
import subprocess
from pathlib import Path

import pycountry
from shapely.geometry import shape

ROOT = Path(__file__).resolve().parent.parent
ATLAS = ROOT / "assets" / "node_modules" / "world-atlas" / "countries-50m.json"
OUT = ROOT / "app" / "refdata" / "country_points.json"
# Gebiete ohne ISO-Nummer in Natural Earth, die ReliefWeb mit eigenem Code fuehrt
EXTRA = {"XKX": (42.6, 20.9, "Kosovo")}

JS = """
const topo = require(process.argv[1]);
const { feature } = require(process.argv[2]);
process.stdout.write(JSON.stringify(feature(topo, topo.objects.countries)));
"""


def main():
    geo = json.loads(subprocess.run(
        ["node", "-e", JS, str(ATLAS), str(ROOT / "assets" / "node_modules" / "topojson-client")],
        check=True, capture_output=True, text=True).stdout)
    out = {}
    for f in geo["features"]:
        num = f.get("id")
        c = pycountry.countries.get(numeric=str(num).zfill(3)) if num else None
        if not c or not f.get("geometry"):
            continue
        g = shape(f["geometry"])
        if g.geom_type == "MultiPolygon":
            g = max(g.geoms, key=lambda p: p.area)
        p = g.representative_point()
        out[c.alpha_3] = [round(p.y, 3), round(p.x, 3), f["properties"].get("name") or c.name]
    for k, v in EXTRA.items():
        out.setdefault(k, list(v))
    OUT.write_text(json.dumps(dict(sorted(out.items())), ensure_ascii=False, separators=(",", ":")) + "\n")
    print(f"{OUT.relative_to(ROOT)}: {len(out)} Laender")


if __name__ == "__main__":
    main()

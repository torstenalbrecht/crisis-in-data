"""Mittelpunkte aller Laender fuer die Katastrophen-Karte der Klima-Seite (app/refdata/country_points.json)
und Laendernamen auf Deutsch und Englisch fuer Suche und Ortsseiten (app/refdata/countries.json).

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
NAMES = ROOT / "app" / "refdata" / "countries.json"
# Kurzformen, wo die ISO-Namen sperrig sind ("Congo, The Democratic Republic of the")
NAME_FIX = {"COD": ("DR Kongo", "DR Congo"), "COG": ("Republik Kongo", "Republic of the Congo"),
            "PSE": ("Palästina", "Palestine"), "RUS": ("Russland", "Russia"), "XKX": ("Kosovo", "Kosovo"),
            "CIV": ("Elfenbeinküste", "Côte d’Ivoire"), "MKD": ("Nordmazedonien", "North Macedonia"),
            "GBR": ("Vereinigtes Königreich", "United Kingdom"), "USA": ("Vereinigte Staaten", "United States")}
# Gebiete ohne ISO-Nummer in Natural Earth, die ReliefWeb mit eigenem Code fuehrt
EXTRA = {"XKX": (42.6, 20.9, "Kosovo")}

JS = """
const topo = require(process.argv[1]);
const { feature } = require(process.argv[2]);
process.stdout.write(JSON.stringify(feature(topo, topo.objects.countries)));
"""


def names() -> dict:
    import gettext
    de = gettext.translation("iso3166-1", pycountry.LOCALES_DIR, languages=["de"])
    out = {}
    for c in pycountry.countries:
        en = getattr(c, "common_name", None) or c.name
        g = de.gettext(getattr(c, "common_name", None) or c.name)
        if g == (getattr(c, "common_name", None) or c.name) and not getattr(c, "common_name", None):
            g = de.gettext(c.name)
        out[c.alpha_3] = [g.split(",")[0].strip(), en.split(",")[0].strip()]
    for k, v in NAME_FIX.items():
        out[k] = list(v)
    return dict(sorted(out.items()))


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
    nm = names()
    NAMES.write_text(json.dumps(nm, ensure_ascii=False, separators=(",", ":")) + "\n")
    print(f"{NAMES.relative_to(ROOT)}: {len(nm)} Namen")


if __name__ == "__main__":
    main()

"""Centres of all countries for the disaster map of the climate page (app/refdata/country_points.json)
and country names in German and English for search and place pages (app/refdata/countries.json).

For a disaster ReliefWeb only gives the country (ISO3), no coordinates. This script computes one point per country
that is certain to be on land (representative point of the largest partial area, so that e.g. France does not slip
to French Guiana and the USA to Alaska). Source: Natural Earth 1:50m via world-atlas.

Once or when needed, after `make assets` (needs assets/node_modules):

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
# Short forms where the ISO names are unwieldy ("Congo, The Democratic Republic of the")
NAME_FIX = {"COD": ("DR Kongo", "DR Congo"), "COG": ("Republik Kongo", "Republic of the Congo"),
            "PSE": ("Palästina", "Palestine"), "RUS": ("Russland", "Russia"), "XKX": ("Kosovo", "Kosovo"),
            "CIV": ("Elfenbeinküste", "Côte d’Ivoire"), "MKD": ("Nordmazedonien", "North Macedonia"),
            "GBR": ("Vereinigtes Königreich", "United Kingdom"), "USA": ("Vereinigte Staaten", "United States")}
# Areas without an ISO number in Natural Earth that ReliefWeb lists with a code of their own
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
    print(f"{OUT.relative_to(ROOT)}: {len(out)} countries")
    nm = names()
    NAMES.write_text(json.dumps(nm, ensure_ascii=False, separators=(",", ":")) + "\n")
    print(f"{NAMES.relative_to(ROOT)}: {len(nm)} names")


if __name__ == "__main__":
    main()

// Builds app/static/vendor from npm packages: fonts (self-hosted, no requests to Google Fonts),
// Leaflet and simplified country outlines for the maps (no external map tiles).
//   cd assets && npm install && npm run build
import { copyFileSync, mkdirSync, readFileSync, readdirSync, statSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { feature } from "topojson-client";

const here = dirname(fileURLToPath(import.meta.url));
const nm = join(here, "node_modules");
const out = join(here, "..", "app", "static", "vendor");

function copy(src, dst) {
  mkdirSync(dirname(dst), { recursive: true });
  copyFileSync(src, dst);
}

// ── Fonts ─── ────────────────────────────────────────────────────────────────
for (const sub of ["latin", "latin-ext"]) {
  for (const w of ["400", "600"]) {
    for (const st of ["normal", "italic"]) {
      const f = `literata-${sub}-${w}-${st}.woff2`;
      copy(join(nm, "@fontsource/literata/files", f), join(out, "fonts", f));
    }
  }
  const a = `archivo-${sub}-wdth-normal.woff2`;      // variable: width 62-125, weight 100-900
  copy(join(nm, "@fontsource-variable/archivo/files", a), join(out, "fonts", a));
}

// ── Leaflet ──────────────────────────────────────────────────────────────────
copy(join(nm, "leaflet/dist/leaflet.js"), join(out, "leaflet", "leaflet.js"));
copy(join(nm, "leaflet/dist/leaflet.css"), join(out, "leaflet", "leaflet.css"));

// ── Bildzeuge (/bildzeuge): Esri Wayback archive (ES modules) and GPS from photos ──────────────
function copyTree(src, dst, keep) {
  for (const name of readdirSync(src)) {
    const s = join(src, name), d = join(dst, name);
    if (statSync(s).isDirectory()) copyTree(s, d, keep);
    else if (keep(name)) copy(s, d);
  }
}
copyTree(join(nm, "@esri/wayback-core/dist"), join(out, "wayback-core"), (n) => n.endsWith(".js"));
copy(join(nm, "exifr/dist/full.umd.js"), join(out, "exifr", "full.umd.js"));

// ── Country outlines per conflict (Natural Earth via world-atlas) ───────────────
const REGIONS = {
  gaza: { atlas: "countries-10m.json", focus: ["Palestine"], context: ["Israel", "Egypt", "Jordan", "Lebanon", "Syria"] },
  sudan: { atlas: "countries-50m.json", focus: ["Sudan"],
           context: ["S. Sudan", "Chad", "Egypt", "Libya", "Ethiopia", "Eritrea", "Central African Rep."] },
  kongo: { atlas: "countries-50m.json", focus: ["Dem. Rep. Congo"],
           context: ["Rwanda", "Burundi", "Uganda", "Tanzania", "Zambia", "Angola", "Congo", "Central African Rep.", "S. Sudan"] },
  myanmar: { atlas: "countries-50m.json", focus: ["Myanmar"], context: ["Bangladesh", "India", "China", "Laos", "Thailand"] },
  jemen: { atlas: "countries-50m.json", focus: ["Yemen"], context: ["Saudi Arabia", "Oman", "Eritrea", "Djibouti", "Somalia", "Ethiopia"] },
  ukraine: { atlas: "countries-50m.json", focus: ["Ukraine"],
             context: ["Russia", "Belarus", "Poland", "Slovakia", "Hungary", "Romania", "Moldova"] },
  // Climate page: all countries, coarse (110m), without Antarctica
  welt: { atlas: "countries-110m.json", all: true, skip: ["Antarctica"] },
};
// Rings that cross the 180th meridian (Fiji, Chukotka), otherwise Leaflet draws a line right
// across the map: move western longitudes to > 180.
const ring = (r) => {
  const lons = r.map((p) => p[0]);
  return Math.max(...lons) - Math.min(...lons) > 180 ? r.map(([x, y]) => [x < 0 ? x + 360 : x, y]) : r;
};
const unwrap = (g) => g.type === "Polygon" ? { ...g, coordinates: g.coordinates.map(ring) }
  : g.type === "MultiPolygon" ? { ...g, coordinates: g.coordinates.map((poly) => poly.map(ring)) } : g;
const round = (c) => (typeof c[0] === "number" ? [Math.round(c[0] * 1000) / 1000, Math.round(c[1] * 1000) / 1000] : c.map(round));
for (const [key, r] of Object.entries(REGIONS)) {
  const topo = JSON.parse(readFileSync(join(nm, "world-atlas", r.atlas), "utf8"));
  const all = feature(topo, topo.objects.countries).features;
  const wanted = r.all ? null : new Set([...r.focus, ...r.context]);
  const keep = (f) => (r.all ? !(r.skip || []).includes(f.properties.name) : wanted.has(f.properties.name));
  const feats = all.filter(keep).map((f) => ({
    type: "Feature",
    properties: { name: f.properties.name, focus: r.all ? true : r.focus.includes(f.properties.name) },
    geometry: (({ type, coordinates }) => ({ type, coordinates: round(coordinates) }))(r.all ? unwrap(f.geometry) : f.geometry),
  }));
  mkdirSync(join(out, "geo"), { recursive: true });
  writeFileSync(join(out, "geo", `${key}.geojson`), JSON.stringify({ type: "FeatureCollection", features: feats }));
  console.log(`geo/${key}.geojson: ${feats.length} Laender`);
}
console.log("fertig:", out);

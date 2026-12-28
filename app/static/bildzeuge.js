
// Bildzeuge: satellite images before and after (/bildzeuge). Libraries are in /static/vendor.
import { getWaybackItems, getWaybackItemsWithLocalChanges, getMetadata } from '/static/vendor/wayback-core/index.js';

const $ = id => document.getElementById(id);
// Language of the page (/bildzeuge or /en/bildzeuge); tr(German, English)
const EN = document.querySelector('.bz')?.dataset.lang === 'en';
const tr = (de, en) => EN ? en : de;
const LOC = EN ? 'en-GB' : 'de-DE';
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
const fmtD = t => t ? new Date(t).toLocaleDateString(LOC, {day:'2-digit', month:'short', year:'numeric'}) : '–';
const isoD = t => { const d = new Date(t); return `${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}-${String(d.getDate()).padStart(2,'0')}`; };
const ATTR_ESRI = 'Esri World Imagery Wayback · Esri, Maxar, Earthstar Geographics';
const ATTR_S2 = 'Sentinel-2 cloudless – s2maps.eu by EOX IT Services GmbH (Contains modified Copernicus Sentinel data)';
const attrFor = (...its) => [...new Set(its.filter(Boolean).map(i => i.kind === 's2' ? ATTR_S2 : ATTR_ESRI))].join(' · ');
let ATTR = ATTR_ESRI;

/* ---------- Sentinel-2 cloudless (EOX): 2016, then yearly from 2018 ---------- */
const S2 = [2025, 2024, 2023, 2022, 2021, 2020, 2019, 2018, 2016].map(y => ({
  kind:'s2', year:y, releaseNum:'s2-' + y, releaseDateLabel:String(y), releaseDatetime:new Date(y, 6, 1).getTime(), maxNative:14,
  itemURL:`https://tiles.maps.eox.at/wmts/1.0.0/${y === 2016 ? 's2cloudless' : 's2cloudless-' + y}_3857/default/g/{level}/{row}/{col}.jpg`,
  md:{date:null, resolution:10, provider:'Copernicus Sentinel-2 (EOX cloudless)', source:tr('Jahresmosaik ', 'Annual mosaic ') + y}
}));
const isS2 = it => it?.kind === 's2';

/* ---------- Beispielorte ---------- */
const PLACES = [
  {n:tr('Al-Shifa-Krankenhaus', 'Al-Shifa Hospital'), s:tr('Gaza-Stadt · Krieg', 'Gaza City · war'), lat:31.5238, lon:34.4432, z:17, d:'2023-10-07'},
  {n:tr('Dramatheater', 'Drama Theatre'), s:tr('Mariupol · Angriff', 'Mariupol · attack'), lat:47.0958, lon:37.5484, z:17, d:'2022-03-16'},
  {n:tr('Flüchtlingslager Jabalia', 'Jabalia refugee camp'), s:tr('Gaza · Krieg', 'Gaza · war'), lat:31.5330, lon:34.4960, z:17, d:'2023-10-07'},
  {n:tr('Zentrum Khan Younis', 'Khan Younis centre'), s:tr('Gaza · Krieg', 'Gaza · war'), lat:31.3445, lon:34.3035, z:17, d:'2023-12-01'},
  {n:'Front Street', s:tr('Lahaina, Maui · Waldbrand', 'Lahaina, Maui · wildfire'), lat:20.8730, lon:-156.6780, z:17, d:'2023-08-08'},
  {n:tr('Dammbruch Derna', 'Derna dam collapse'), s:tr('Libyen · Flut', 'Libya · flood'), lat:32.7620, lon:22.6385, z:16, d:'2023-09-10'},
  {n:tr('Kachowka-Staudamm', 'Kakhovka dam'), s:tr('Ukraine · Dammzerstörung', 'Ukraine · dam destruction'), lat:46.7778, lon:33.3705, z:16, d:'2023-06-06'},
  {n:tr('Altstadt Antakya', 'Antakya old town'), s:tr('Türkei · Erdbeben', 'Türkiye · earthquake'), lat:36.2020, lon:36.1610, z:17, d:'2023-02-06'},
  {n:'Altadena', s:tr('Kalifornien · Eaton-Feuer', 'California · Eaton fire'), lat:34.1900, lon:-118.1310, z:17, d:'2025-01-07'},
  {n:'Altenahr', s:tr('Ahrtal · Hochwasser', 'Ahr valley · flood'), lat:50.5170, lon:6.9900, z:17, d:'2021-07-14'},
  {n:'Tesla Gigafactory', s:tr('Grünheide · Bau', 'Grünheide · construction'), lat:52.3940, lon:13.7950, z:16, d:'2020-02-01'},
];

/* ---------- Checks ---------- */
const CHECKS = [
  {id:'diff', t:tr('Verschiedene Aufnahmen', 'Different images'), d:tr('Bestätigt, dass die beiden Daten wirklich zwei verschiedene Bilder sind und nicht dieselbe Aufnahme in zwei Kartenversionen.', 'Confirms that the two dates really are two different images and not the same image in two map versions.')},
  {id:'res', t:tr('Auflösungsunterschied', 'Resolution difference'), d:tr('Warnt, wenn ein Bild deutlich schärfer ist. Mehr Details können wie neue Bebauung aussehen, obwohl sich nichts geändert hat.', 'Warns when one image is much sharper. More detail can look like new buildings even though nothing changed.')},
  {id:'gap', t:tr('Zeitabstand', 'Time gap'), d:tr('Wie weit die Aufnahmen auseinanderliegen. Bei großem Abstand kann vieles dazwischen passiert sein, das nichts mit dem Ereignis zu tun hat.', 'How far apart the images were taken. With a large gap, much may have happened in between that has nothing to do with the event.')},
  {id:'season', t:tr('Jahreszeit', 'Season'), d:tr('Warnt, wenn Laub, Schnee oder ein anderer Sonnenstand (Schattenlänge) die Bilder unterschiedlich aussehen lassen.', 'Warns when foliage, snow or a different sun angle (shadow length) make the images look different.')},
  {id:'date', t:tr('Aufnahmedatum vorhanden', 'Capture date available'), d:tr('Prüft, ob für beide Bilder ein Aufnahmedatum in Esris Metadaten steht – sonst ist nur das Veröffentlichungsdatum der Kartenversion bekannt.', 'Checks whether Esri\'s metadata gives a capture date for both images – otherwise only the release date of the map version is known.')},
  {id:'zoom', t:tr('Zoombereich', 'Zoom range'), d:tr('Datierte hochauflösende Aufnahmen liegen meist auf Zoomstufe 16–18. Außerhalb davon sind die Vergleiche wenig belastbar.', 'Dated high-resolution images are usually at zoom levels 16–18. Outside that range, comparisons are not very reliable.')},
  {id:'osm', t:tr('Was hier steht', 'What stands here'), d:tr('Listet Krankenhäuser, Schulen und Gotteshäuser im Ausschnitt laut OpenStreetMap – geschützte Orte, bei denen Veränderungen besonders zählen.', 'Lists hospitals, schools and places of worship in the area according to OpenStreetMap – protected sites where changes matter most.')},
];
let enabled = Object.fromEntries(CHECKS.map(c => [c.id, true]));
try {
  // Only take over the known checks, and only on/off
  const saved = JSON.parse(localStorage.getItem('bz-checks') || '{}');
  CHECKS.forEach(c => { if (typeof saved[c.id] === 'boolean') enabled[c.id] = saved[c.id]; });
} catch {}
$('settingsbox').innerHTML = CHECKS.map(c => `<label><input type="checkbox" data-chk="${c.id}" ${enabled[c.id] ? 'checked' : ''}> ${c.t}</label>`).join('');
$('settingsbox').onchange = e => { enabled[e.target.dataset.chk] = e.target.checked; try { localStorage.setItem('bz-checks', JSON.stringify(enabled)); } catch {} runChecks(); };
$('checkdoc').innerHTML = CHECKS.map(c => `<li><b>${c.t}.</b> ${c.d}</li>`).join('');

/* ---------- State ---------- */
let all = [];             // all Wayback versions (newest first)
let local = [];           // versions with a change at this spot, incl. md
let selB = null, selA = null;   // releaseNum
let scanPt = null;        // {lat, lon, z}
let placeName = '';
let mode = 'swipe', pos = 0.5;
let pendingEvent = null;
let lastCells = null;

/* ---------- Maps ---------- */
const map = L.map('map', {maxZoom:19, attributionControl:false}).setView([47.0958, 37.5484], 17);
const map2 = L.map('map2', {maxZoom:19, attributionControl:false, zoomControl:false}).setView([47.0958, 37.5484], 17);
map.createPane('afterPane'); map.getPane('afterPane').style.zIndex = 250;
let lB = null, lA = null, lA2 = null;
const gridL = L.layerGroup().addTo(map), gridL2 = L.layerGroup().addTo(map2);

const tileTpl = it => it.itemURL.replace('{level}','{z}').replace('{row}','{y}').replace('{col}','{x}');
const tileUrl = (it, z, x, y) => it.itemURL.replace('{level}', z).replace('{row}', y).replace('{col}', x);
const byNum = n => local.find(i => i.releaseNum === n) || S2.find(i => i.releaseNum === n) || all.find(i => i.releaseNum === n);
const parseId = v => /^s2-\d{4}$/.test(v) ? v : (+v || null);

let syncing = false;
function sync(a, b){ if (syncing || mode !== 'side') return; syncing = true; b.setView(a.getCenter(), a.getZoom(), {animate:false}); syncing = false; }
map.on('move', () => sync(map, map2));
map2.on('move', () => sync(map2, map));

function clip(){
  const pane = map.getPane('afterPane');
  if (mode !== 'swipe'){ pane.style.clip = ''; return; }
  const size = map.getSize(), nw = map.containerPointToLayerPoint([0,0]), se = map.containerPointToLayerPoint(size);
  pane.style.clip = `rect(${nw.y}px, ${se.x}px, ${se.y}px, ${nw.x + size.x*pos}px)`;
  $('divider').style.left = (pos*100) + '%';
  $('handle').setAttribute('aria-valuenow', Math.round(pos*100));
}
map.on('move zoom resize viewreset zoomend moveend', clip);

function sizeSquares(){
  for (const [id, m] of [['sq1', map], ['sq2', map2]]){
    const s = m.getSize(), side = Math.round(Math.min(s.x, s.y) * 0.6);
    $(id).style.width = $(id).style.height = side + 'px';
  }
}
map.on('resize', sizeSquares); new ResizeObserver(() => { map.invalidateSize(); map2.invalidateSize(); sizeSquares(); clip(); }).observe($('wrap'));

function setMode(m){
  mode = m;
  document.querySelectorAll('[data-mode]').forEach(b => b.setAttribute('aria-pressed', b.dataset.mode === m));
  $('wrap').className = m;
  const pane = map.getPane('afterPane');
  pane.style.opacity = m === 'side' ? 0 : m === 'fade' ? $('fade').value/100 : 1;
  setTimeout(() => { map.invalidateSize(); map2.invalidateSize(); sizeSquares(); if (m === 'side'){ syncing = false; sync(map, map2); } clip(); }, 0);
}
document.querySelectorAll('[data-mode]').forEach(b => b.onclick = () => setMode(b.dataset.mode));
$('fade').oninput = () => { if (mode === 'fade') map.getPane('afterPane').style.opacity = $('fade').value/100; };

/* Slider */
const handle = $('handle'); let drag = false;
const setPos = x => { const r = $('box1').getBoundingClientRect(); pos = clamp((x - r.left)/r.width, 0, 1); clip(); };
handle.addEventListener('pointerdown', e => { drag = true; handle.setPointerCapture(e.pointerId); map.dragging.disable(); e.preventDefault(); });
handle.addEventListener('pointermove', e => drag && setPos(e.clientX));
['pointerup','pointercancel'].forEach(t => handle.addEventListener(t, () => { drag = false; map.dragging.enable(); }));
handle.addEventListener('keydown', e => {
  const st = e.shiftKey ? .1 : .02;
  if (e.key === 'ArrowLeft') pos = clamp(pos - st, 0, 1); else if (e.key === 'ArrowRight') pos = clamp(pos + st, 0, 1); else return;
  e.preventDefault(); clip();
});

/* ---------- Status ---------- */
function status(t){ $('status').textContent = t || ''; $('status').classList.toggle('on', !!t); }
function steps(n){ [...$('steps').children].forEach((li, i) => li.className = i < n ? 'done' : i === n ? 'act' : ''); }

/* ---------- Set layers ---------- */
function mdLine(it){
  if (!it) return '–';
  if (isS2(it)) return tr(`Sentinel-2 Jahresmosaik ${it.year} · 10 m`, `Sentinel-2 annual mosaic ${it.year} · 10 m`);
  const md = it.md;
  return md?.date ? `${tr('Aufnahme', 'Captured')} ${fmtD(md.date)}${md.resolution ? ' · ' + (+md.resolution).toFixed(2) + ' m' : ''}` : tr(`Version ${fmtD(it.releaseDatetime)} (kein Aufnahmedatum)`, `Version ${fmtD(it.releaseDatetime)} (no capture date)`);
}
function setLayers(){
  const b = byNum(selB), a = byNum(selA);
  if (!a || !b) return;
  [lB, lA].forEach(l => l && map.removeLayer(l)); if (lA2) map2.removeLayer(lA2);
  const mk = (it, side, opt) => {
    const l = L.tileLayer(tileTpl(it), {maxZoom:19, maxNativeZoom:it.maxNative || 19, ...opt});
    let errs = 0;
    l.on('tileerror', () => { if (++errs === 6){ status(tr(`${side}: ${mdLine(it)} liefert hier keine Kacheln – andere Aufnahme wählen.`, `${side}: ${mdLine(it)} has no tiles here – pick another image.`)); setTimeout(status, 4000); } });
    return l;
  };
  lB = mk(b, tr('Vorher', 'Before')).addTo(map);
  lA = mk(a, tr('Nachher', 'After'), {pane:'afterPane'}).addTo(map);
  lA2 = mk(a, tr('Nachher', 'After')).addTo(map2);
  ATTR = attrFor(b, a);
  $('dL').textContent = mdLine(b); $('dR').textContent = mdLine(a);
  clip(); renderList(); runChecks(); clearGrid();
}
function choose(which, num){
  if (which === 'b') selB = num; else selA = num;
  setLayers();
}
function swap(){ [selB, selA] = [selA, selB]; setLayers(); }
$('swap').onclick = swap; $('swap2').onclick = swap;

/* ---------- Aufnahmenliste ---------- */
function renderList(){
  const tb = $('tbl').tBodies[0];
  const row = it => {
    const md = it.md || {};
    const cls = it.releaseNum === selB ? 'isb' : it.releaseNum === selA ? 'isa' : '';
    const when = isS2(it) ? `${it.year}<br><span class="mut small">${tr('Jahresmosaik', 'Annual mosaic')}</span>`
      : `${md.date ? esc(fmtD(md.date)) : `<span class="mut">${tr('kein Datum', 'no date')}</span>`}<br><span class="mut small">Version ${esc(it.releaseDateLabel)}</span>`;
    return `<tr class="${cls}"><td>${when}</td>
      <td class="opt">${md.resolution ? (+md.resolution).toFixed(isS2(it) ? 0 : 2) + ' m' : '–'}</td>
      <td class="opt">${esc(md.provider || '–')}</td>
      <td style="white-space:nowrap"><button class="pick" data-b="${esc(it.releaseNum)}" aria-pressed="${it.releaseNum === selB}">${tr('Vorher', 'Before')}</button>
      <button class="pick a" data-a="${esc(it.releaseNum)}" aria-pressed="${it.releaseNum === selA}">${tr('Nachher', 'After')}</button></td></tr>`;
  };
  tb.innerHTML =
    (local.length ? `<tr class="grp"><td colspan="4">${tr(`Esri Wayback – hochauflösend, ${local.length} Aufnahmen an dieser Stelle`, `Esri Wayback – high resolution, ${local.length} images of this spot`)}</td></tr>` + local.map(row).join('') : '') +
    `<tr class="grp"><td colspan="4">${tr('Sentinel-2 – Jahresmosaik, 10 m, weltweit', 'Sentinel-2 – annual mosaic, 10 m, worldwide')}</td></tr>` + S2.map(row).join('');
}
$('tbl').onclick = e => {
  const b = e.target.closest('button'); if (!b) return;
  if (b.dataset.b) choose('b', parseId(b.dataset.b)); else if (b.dataset.a) choose('a', parseId(b.dataset.a));
};

async function pool(arr, n, fn){
  const out = new Array(arr.length); let i = 0;
  await Promise.all(Array.from({length:Math.min(n, arr.length)}, async () => { while (i < arr.length){ const k = i++; out[k] = await fn(arr[k], k); } }));
  return out;
}

let scanId = 0;
async function scanHere(){
  const id = ++scanId;
  const c = map.getCenter();
  const z = clamp(Math.round(map.getZoom()), 10, 19);
  scanPt = {lat:c.lat, lon:c.lng, z};
  $('moved').classList.remove('on');
  steps(0); status(tr('Durchsuche das Archiv nach Aufnahmen dieser Stelle …', 'Searching the archive for images of this spot …'));
  let items;
  try {
    items = await getWaybackItemsWithLocalChanges({latitude:c.lat, longitude:c.lng}, z);
  } catch (e) {
    status(''); local = [];
    $('listhint').textContent = tr('Esri-Archiv nicht erreichbar (', 'Esri archive not reachable (') + (e?.message || e) + tr(') – Sentinel-2 steht weiter zur Verfügung.', ') – Sentinel-2 is still available.');
    autoPick(); steps(-1); return;
  }
  if (id !== scanId) return;
  status(tr(`${items.length} Aufnahmen gefunden – lese Aufnahmedaten …`, `${items.length} images found – reading capture dates …`));
  const mds = await pool(items, 6, it => getMetadata({latitude:c.lat, longitude:c.lng}, z, it.releaseNum).catch(() => null));
  if (id !== scanId) return;
  local = items.map((it, i) => ({...it, md: mds[i]}));
  // in addition: combine the same capture (date + provider + resolution) in several versions
  const seen = new Set();
  local = local.filter(it => { const k = it.md?.date ? [it.md.date, it.md.provider, it.md.resolution].join('|') : 'r' + it.releaseNum; if (seen.has(k)) return false; seen.add(k); return true; });
  status('');
  $('listhint').textContent = tr(`${local.length} verschiedene Aufnahmen an dieser Stelle (Zoomstufe ${z}). Dunkel markiert = Vorher, blau = Nachher.`, `${local.length} different images of this spot (zoom level ${z}). Dark mark = before, blue = after.`);
  if (local.length < 2){
    $('listhint').textContent += tr(' Zu wenige Esri-Aufnahmen für einen Vergleich – Auto-Auswahl nutzt deshalb Sentinel-2. Oder näher heranzoomen.', ' Too few Esri images for a comparison – auto-pick therefore uses Sentinel-2. Or zoom in closer.');
    autoPick(); steps(-1); return;
  }
  autoPick();
  steps(-1);
}
const capT = it => it.md?.date || it.releaseDatetime;
function autoPick(){
  const ev = pendingEvent || $('evt').value;
  if ($('src').value === 's2' || local.length < 2){
    const y = ev ? +ev.slice(0, 4) : null;
    const before = y ? S2.find(i => i.year < y) : S2[1];
    const after = y ? ([...S2].reverse().find(i => i.year > y) || S2[0]) : S2[0];
    selB = (before || S2[S2.length - 1]).releaseNum; selA = after.releaseNum;
    if (y && !before) $('listhint').textContent += tr(` Kein Sentinel-2-Mosaik vor ${y} (Daten ab 2016).`, ` No Sentinel-2 mosaic before ${y} (data from 2016).`);
    if (y && after.year <= y) $('listhint').textContent += tr(` Noch kein Sentinel-2-Mosaik nach ${y} – neuestes gewählt.`, ` No Sentinel-2 mosaic after ${y} yet – the latest one is selected.`);
    pendingEvent = null; return setLayers();
  }
  if (ev){
    const t = new Date(ev + 'T00:00:00').getTime();
    const before = local.filter(i => capT(i) < t).sort((a,b) => capT(b) - capT(a))[0];
    const after = local.filter(i => capT(i) >= t).sort((a,b) => capT(a) - capT(b))[0];
    selB = (before || local[local.length-1]).releaseNum;
    selA = (after || local[0]).releaseNum;
    if (!before) $('listhint').textContent += tr(' Keine Aufnahme vor dem Ereignisdatum vorhanden.', ' No image before the event date.');
    if (!after) $('listhint').textContent += tr(' Noch keine Aufnahme nach dem Ereignisdatum vorhanden.', ' No image after the event date yet.');
  } else {
    selA = local[0].releaseNum; selB = local[1].releaseNum;
  }
  pendingEvent = null;
  setLayers();
}
$('evt').onchange = () => scanPt && autoPick();
$('src').onchange = () => scanPt && autoPick();
map.on('moveend', () => {
  if (!scanPt) return;
  const c = map.getCenter(), z = clamp(Math.round(map.getZoom()), 10, 19);
  const t = (lat, lon, zz) => [Math.floor((lon+180)/360*2**zz), Math.floor((1-Math.log(Math.tan(lat*Math.PI/180)+1/Math.cos(lat*Math.PI/180))/Math.PI)/2*2**zz)].join();
  $('moved').classList.toggle('on', z !== scanPt.z || t(c.lat, c.lng, z) !== t(scanPt.lat, scanPt.lon, z));
});
$('moved').onclick = scanHere;

/* ---------- Choose a place ---------- */
function goTo(lat, lon, z, name, bounds){
  placeName = name || `${lat.toFixed(5)}, ${lon.toFixed(5)}`;
  $('title').textContent = placeName;
  if (bounds) map.fitBounds(bounds, {maxZoom:17, animate:false});
  else map.setView([lat, lon], z || 17, {animate:false});
  if (map.getZoom() < 15) map.setZoom(16, {animate:false});
  $('results').innerHTML = '';
  document.querySelector('.bz .cmp').scrollIntoView({block:'start'});
  scanHere();
}

$('search').onsubmit = async e => {
  e.preventDefault();
  const q = $('q').value.trim(); if (!q) return;
  const m = /^\s*(-?\d+(?:\.\d+)?)\s*[,; ]\s*(-?\d+(?:\.\d+)?)\s*$/.exec(q);
  if (m){
    const lat = +m[1], lon = +m[2];
    if (Math.abs(lat) > 90 || Math.abs(lon) > 180) return showResults([], tr('Ungültige Koordinaten.', 'Invalid coordinates.'));
    return goTo(lat, lon, 17);
  }
  showResults([], tr('Suche …', 'Searching …'));
  let res = [];
  try {
    const r = await fetch(`https://photon.komoot.io/api/?limit=6&lang=${EN ? 'en' : 'de'}&q=` + encodeURIComponent(q));
    const j = await r.json();
    res = j.features.map(f => {
      const p = f.properties, [lon, lat] = f.geometry.coordinates;
      const ext = p.extent; // [minLon, maxLat, maxLon, minLat]
      return {lat, lon, name: [p.name, p.city || p.county, p.state, p.country].filter(Boolean).filter((v,i,a)=>a.indexOf(v)===i).join(', '),
              bounds: ext ? [[ext[3], ext[0]], [ext[1], ext[2]]] : null};
    });
  } catch {}
  if (!res.length){
    try {
      const r = await fetch(`https://nominatim.openstreetmap.org/search?format=jsonv2&limit=6&accept-language=${EN ? 'en' : 'de'}&q=` + encodeURIComponent(q));
      res = (await r.json()).map(x => { const b = x.boundingbox.map(Number); return {lat:+x.lat, lon:+x.lon, name:x.display_name, bounds:[[b[0], b[2]], [b[1], b[3]]]}; });
    } catch {}
  }
  if (res.length === 1) return goTo(res[0].lat, res[0].lon, 17, res[0].name, res[0].bounds);
  showResults(res, res.length ? '' : tr('Nichts gefunden.', 'Nothing found.'));
};
let lastRes = [];
function showResults(res, note){
  lastRes = res;
  $('results').innerHTML = note ? `<li class="mut small" style="padding:6px 0">${esc(note)}</li>` :
    res.map((r, i) => `<li><button type="button" data-i="${i}">${esc(r.name)}</button></li>`).join('');
}
$('results').onclick = e => { const b = e.target.closest('button'); if (!b) return; const r = lastRes[+b.dataset.i]; goTo(r.lat, r.lon, 17, r.name, r.bounds); };

$('geo').onclick = () => {
  if (!navigator.geolocation) return showResults([], tr('Standort wird von diesem Browser nicht unterstützt.', 'This browser does not support location.'));
  showResults([], tr('Bestimme Standort …', 'Finding your location …'));
  navigator.geolocation.getCurrentPosition(p => goTo(p.coords.latitude, p.coords.longitude, 17, tr('Mein Standort', 'My location')),
    err => showResults([], tr('Standort nicht verfügbar: ', 'Location not available: ') + err.message), {enableHighAccuracy:true, timeout:15000});
};

/* Photo with GPS */
function loadScript(src){ return new Promise((ok, no) => { const s = document.createElement('script'); s.src = src; s.onload = ok; s.onerror = no; document.head.append(s); }); }
async function fromPhoto(file){
  if (!file) return;
  showResults([], tr('Lese GPS-Daten aus dem Foto …', 'Reading GPS data from the photo …'));
  try {
    if (!window.exifr) await loadScript('/static/vendor/exifr/full.umd.js');
    const g = await window.exifr.gps(file);
    if (!g || isNaN(g.latitude)) return showResults([], tr('Dieses Foto enthält keine GPS-Position.', 'This photo has no GPS position.'));
    goTo(g.latitude, g.longitude, 17, tr('Foto: ', 'Photo: ') + file.name);
  } catch (e) { showResults([], tr('Foto konnte nicht gelesen werden.', 'The photo could not be read.')); }
}
const drop = $('drop');
drop.onkeydown = e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); $('photo').click(); } };
$('photo').onchange = () => fromPhoto($('photo').files[0]);
['dragenter','dragover'].forEach(t => drop.addEventListener(t, e => { e.preventDefault(); drop.classList.add('over'); }));
['dragleave','drop'].forEach(t => drop.addEventListener(t, e => { e.preventDefault(); drop.classList.remove('over'); }));
drop.addEventListener('drop', e => fromPhoto(e.dataTransfer.files[0]));

/* Beispielorte */
function openPlace(p){ pendingEvent = p.d; $('evt').value = p.d; goTo(p.lat, p.lon, p.z, `${p.n} – ${p.s}`); }
$('chips').innerHTML = PLACES.map((p, i) => `<button type="button" data-p="${i}">${esc(p.n)}</button>`).join('');
$('chips').onclick = e => { const b = e.target.closest('button'); if (b) openPlace(PLACES[+b.dataset.p]); };
$('pgrid').onclick = e => { const b = e.target.closest('button'); if (b) openPlace(PLACES[+b.dataset.p]); };
function renderPlaces(){
  const it = all[0];
  $('pgrid').innerHTML = PLACES.map((p, i) => {
    const z = 15, x = Math.floor((p.lon+180)/360*2**z), y = Math.floor((1-Math.log(Math.tan(p.lat*Math.PI/180)+1/Math.cos(p.lat*Math.PI/180))/Math.PI)/2*2**z);
    const img = it ? tileUrl(it, z, x, y) : '';
    return `<button type="button" class="pcard" data-p="${i}"><span class="th" style="background-image:url('${img}')"></span><div class="t"><b>${esc(p.n)}</b><span>${esc(p.s)} · ${esc(fmtD(new Date(p.d)))}</span></div></button>`;
  }).join('');
}

/* ---------- Checks ---------- */
const SEAS = EN ? ['winter','spring','summer','autumn'] : ['Winter','Frühling','Sommer','Herbst'];
function season(t, lat){
  const m = new Date(t).getMonth(); let s = Math.floor(((m + 1) % 12) / 3); // DJF=0
  if (lat < 0) s = (s + 2) % 4;
  return s;
}
const osmCache = new Map();
async function osmHere(){
  const b = sqBounds();
  const key = b.toBBoxString();
  if (osmCache.has(key)) return osmCache.get(key);
  const bb = `${b.getSouth()},${b.getWest()},${b.getNorth()},${b.getEast()}`;
  const q = `[out:json][timeout:20];(nwr["amenity"~"^(hospital|clinic|school|kindergarten|university|college|place_of_worship)$"](${bb});nwr["healthcare"="hospital"](${bb}););out tags center 60;`;
  const r = await fetch('https://overpass-api.de/api/interpreter', {method:'POST', body:'data=' + encodeURIComponent(q), headers:{'Content-Type':'application/x-www-form-urlencoded'}});
  if (!r.ok) throw new Error('Overpass ' + r.status);
  const j = await r.json();
  const kind = t => t.amenity === 'place_of_worship' ? tr('Gotteshaus', 'Place of worship') : /hospital|clinic/.test(t.amenity || '') || t.healthcare === 'hospital' ? tr('Krankenhaus/Klinik', 'Hospital/clinic') : tr('Schule/Bildung', 'School/education');
  const out = j.elements.map(e => ({k:kind(e.tags || {}), n:(EN ? e.tags?.['name:en'] : e.tags?.['name:de']) || e.tags?.name || tr('(ohne Namen)', '(unnamed)')}));
  osmCache.set(key, out); return out;
}

let checkResults = [];
let checkRun = 0;
async function runChecks(){
  const run = ++checkRun;
  const b = byNum(selB), a = byNum(selA);
  if (!a || !b){ checkResults = []; return drawChecks(); }
  const R = [];
  const push = (id, st, txt) => R.push({id, st: enabled[id] ? st : 'off', txt: enabled[id] ? txt : tr('ausgeschaltet', 'turned off')});
  const mb = b.md || {}, ma = a.md || {};
  // 1
  if (b.releaseNum === a.releaseNum) push('diff', 'bad', tr('Vorher und Nachher sind dieselbe Version.', 'Before and after are the same version.'));
  else if (mb.date && ma.date && mb.date === ma.date && mb.provider === ma.provider) push('diff', 'bad', tr(`Beide Versionen zeigen dieselbe Aufnahme vom ${fmtD(ma.date)}.`, `Both versions show the same image from ${fmtD(ma.date)}.`));
  else if (isS2(a) || isS2(b)) push('diff', 'ok', isS2(a) && isS2(b) ? tr(`Zwei verschiedene Jahresmosaiks (${b.year} und ${a.year}).`, `Two different annual mosaics (${b.year} and ${a.year}).`) : tr('Verschiedene Quellen: Esri-Aufnahme gegen Sentinel-2-Mosaik. Farben und Schärfe weichen allein dadurch stark ab.', 'Different sources: Esri image against Sentinel-2 mosaic. Colours and sharpness differ a lot for that reason alone.'));
  else push('diff', 'ok', tr('Zwei verschiedene Aufnahmen – das Archiv meldet an dieser Stelle eine Bildänderung.', 'Two different images – the archive reports an image change at this spot.'));
  // 2
  if (mb.resolution && ma.resolution){
    const r = Math.max(mb.resolution, ma.resolution) / Math.min(mb.resolution, ma.resolution);
    const sharper = ma.resolution < mb.resolution ? tr('Nachher', 'After') : tr('Vorher', 'Before');
    push('res', r >= 1.5 ? 'warn' : 'ok', r >= 1.5 ? tr(`${sharper} ist ${r.toFixed(1)}× schärfer (${(+mb.resolution).toFixed(2)} m vs. ${(+ma.resolution).toFixed(2)} m). Mehr Details sind keine neuen Gebäude.`, `${sharper} is ${r.toFixed(1)}× sharper (${(+mb.resolution).toFixed(2)} m vs. ${(+ma.resolution).toFixed(2)} m). More detail is not new buildings.`) : tr(`Ähnliche Auflösung (${(+mb.resolution).toFixed(2)} m vs. ${(+ma.resolution).toFixed(2)} m).`, `Similar resolution (${(+mb.resolution).toFixed(2)} m vs. ${(+ma.resolution).toFixed(2)} m).`));
  } else push('res', 'info', tr('Auflösung nicht für beide Aufnahmen bekannt.', 'Resolution not known for both images.'));
  // 3
  const tb = capT(b), ta = capT(a), days = Math.round((ta - tb) / 864e5);
  if (isS2(a) || isS2(b)){
    const yb = isS2(b) ? b.year : new Date(tb).getFullYear(), ya = isS2(a) ? a.year : new Date(ta).getFullYear();
    push('gap', ya < yb ? 'warn' : ya - yb > 3 ? 'warn' : 'ok', ya < yb ? tr('„Vorher“ ist jünger als „Nachher“ – vertauscht?', '“Before” is newer than “after” – swapped?') : tr(`Etwa ${ya - yb} Jahr(e) Abstand. Ein Mosaik umfasst das ganze Jahr, ein Ereignis mitten im Jahr kann darin halb enthalten sein.`, `About ${ya - yb} year(s) apart. A mosaic covers the whole year, so an event in mid-year may be only half included.`));
  } else if (days < 0) push('gap', 'warn', tr(`„Vorher“ ist ${Math.abs(days)} Tage jünger als „Nachher“ – vertauscht?`, `“Before” is ${Math.abs(days)} days newer than “after” – swapped?`));
  else {
    const y = days / 365.25;
    push('gap', y > 3 ? 'warn' : 'ok', y >= 1 ? tr(`${y.toFixed(1)} Jahre Abstand${y > 3 ? ' – dazwischen kann viel anderes passiert sein.' : '.'}`, `${y.toFixed(1)} years apart${y > 3 ? ' – a lot else may have happened in between.' : '.'}`) : tr(`${days} Tage Abstand.`, `${days} days apart.`));
  }
  // 4
  const lat = scanPt?.lat ?? map.getCenter().lat;
  if (isS2(a) || isS2(b)) push('season', 'info', tr('Sentinel-2-Mosaiks bevorzugen wolken- und schneefreie Aufnahmen, meist aus der Vegetationszeit. Vergleich mit Esri-Bildern anderer Jahreszeit vorsichtig lesen.', 'Sentinel-2 mosaics prefer cloud- and snow-free images, mostly from the growing season. Read comparisons with Esri images from another season with care.'));
  else if (Math.abs(lat) < 23.5) push('season', 'info', tr('Tropen: Jahreszeiten spielen wenig Rolle, Regen- und Trockenzeit aber schon.', 'Tropics: seasons matter little, but rainy and dry seasons do.'));
  else {
    const sb = season(tb, lat), sa = season(ta, lat);
    push('season', sb === sa ? 'ok' : 'warn', sb === sa ? tr(`Beide im ${SEAS[sb]}.`, `Both in ${SEAS[sb]}.`) : tr(`${SEAS[sb]} gegen ${SEAS[sa]}: Laub, Schnee und Schattenlänge unterscheiden sich.`, `${SEAS[sb]} against ${SEAS[sa]}: foliage, snow and shadow length differ.`));
  }
  // 5
  const nd = [!mb.date && !isS2(b) && tr('Vorher', 'Before'), !ma.date && !isS2(a) && tr('Nachher', 'After')].filter(Boolean);
  const AND = tr(' und ', ' and ');
  if (isS2(a) || isS2(b)) push('date', nd.length ? 'warn' : 'info', (nd.length ? tr(`${nd.join(AND)} ohne Aufnahmedatum. `, `${nd.join(AND)} without capture date. `) : '') + tr('Sentinel-2-Mosaiks haben kein einzelnes Datum, nur das Jahr.', 'Sentinel-2 mosaics have no single date, only the year.'));
  else push('date', nd.length ? 'warn' : 'ok', nd.length ? tr(`${nd.join(AND)} ohne Aufnahmedatum – nur das Datum der Kartenversion ist bekannt.`, `${nd.join(AND)} without capture date – only the date of the map version is known.`) : tr(`Beide datiert: ${fmtD(mb.date)} und ${fmtD(ma.date)}.`, `Both dated: ${fmtD(mb.date)} and ${fmtD(ma.date)}.`));
  // 6
  const z = map.getZoom();
  if (isS2(a) && isS2(b)) push('zoom', z <= 14 ? 'ok' : 'warn', z <= 14 ? tr(`Zoomstufe ${z} – passend für 10-m-Mosaiks.`, `Zoom level ${z} – suitable for 10 m mosaics.`) : tr(`Zoomstufe ${z} – Sentinel-2 ist ab Stufe 15 nur hochskaliert. Besser 12–14.`, `Zoom level ${z} – from level 15 Sentinel-2 is only upscaled. 12–14 is better.`));
  else if (isS2(a) || isS2(b)) push('zoom', 'warn', tr(`Zoomstufe ${z}: Esri ist bei 16–18 scharf, Sentinel-2 nur bis 14 – eine Seite ist immer unscharf.`, `Zoom level ${z}: Esri is sharp at 16–18, Sentinel-2 only up to 14 – one side is always blurry.`));
  else push('zoom', z >= 16 && z <= 18 ? 'ok' : 'warn', z >= 16 && z <= 18 ? tr(`Zoomstufe ${z} – im Bereich datierter Aufnahmen.`, `Zoom level ${z} – within the range of dated images.`) : tr(`Zoomstufe ${z} – datierte Aufnahmen liegen meist bei 16–18.`, `Zoom level ${z} – dated images are usually at 16–18.`));
  // 7 (asynchronous)
  if (enabled.osm){
    if (z < 14) R.push({id:'osm', st:'info', txt:tr('Zum Prüfen näher heranzoomen (ab Stufe 14).', 'Zoom in closer to check (level 14 or more).')});
    else R.push({id:'osm', st:'info', txt:tr('Frage OpenStreetMap ab …', 'Querying OpenStreetMap …')});
  } else R.push({id:'osm', st:'off', txt:tr('ausgeschaltet', 'turned off')});
  checkResults = R; drawChecks();
  if (enabled.osm && z >= 14){
    try {
      const o = await osmHere(); if (run !== checkRun) return;
      const r = R.find(x => x.id === 'osm');
      if (!o.length){ r.st = 'ok'; r.txt = tr('Keine Krankenhäuser, Schulen oder Gotteshäuser im Quadrat verzeichnet.', 'No hospitals, schools or places of worship recorded in the square.'); }
      else {
        const by = {}; o.forEach(x => (by[x.k] ||= []).push(x.n));
        r.st = 'warn'; r.txt = Object.entries(by).map(([k, v]) => `${k}: ${v.slice(0, 6).join(', ')}${v.length > 6 ? ` (+${v.length - 6})` : ''}`).join(' · ');
      }
    } catch (e) { const r = R.find(x => x.id === 'osm'); r.st = 'info'; r.txt = tr('OpenStreetMap-Abfrage fehlgeschlagen (', 'OpenStreetMap query failed (') + e.message + ').'; }
    drawChecks();
  }
}
function drawChecks(){
  if (!checkResults.length){ $('checks').innerHTML = `<li class="info"><div class="ic">i</div><div><b>${tr('Wähle zwei Aufnahmen', 'Pick two images')}</b><span>${tr('Dann laufen die Prüfungen.', 'Then the checks run.')}</span></div></li>`; return; }
  const ic = {ok:'✓', warn:'!', bad:'✕', info:'i', off:'–'};
  $('checks').innerHTML = checkResults.map(r => { const c = CHECKS.find(x => x.id === r.id); return `<li class="${r.st}"><div class="ic">${ic[r.st]}</div><div><b>${esc(c.t)}</b><span>${esc(r.txt)}</span></div></li>`; }).join('');
}
map.on('zoomend', () => checkResults.length && runChecks());

/* ---------- Load images (tiles → canvas) ---------- */
function loadImg(src){ return new Promise(ok => { const i = new Image(); i.crossOrigin = 'anonymous'; i.onload = () => ok(i); i.onerror = () => ok(null); i.src = src; }); }
async function renderArea(it, bounds, z, maxPx){
  let nw, se;
  z = Math.min(z, it.maxNative || 19);
  for (;;){ nw = map.project(bounds.getNorthWest(), z).round(); se = map.project(bounds.getSouthEast(), z).round(); if (Math.max(se.x - nw.x, se.y - nw.y) <= maxPx || z <= 10) break; z--; }
  const w = se.x - nw.x, h = se.y - nw.y;
  const c = document.createElement('canvas'); c.width = w; c.height = h;
  const g = c.getContext('2d'); g.fillStyle = '#222'; g.fillRect(0, 0, w, h);
  const jobs = [];
  for (let x = Math.floor(nw.x/256); x <= Math.floor((se.x-1)/256); x++)
    for (let y = Math.floor(nw.y/256); y <= Math.floor((se.y-1)/256); y++)
      jobs.push([x, y]);
  await pool(jobs, 8, async ([x, y]) => { const im = await loadImg(tileUrl(it, z, x, y)); if (im) g.drawImage(im, x*256 - nw.x, y*256 - nw.y); });
  c.zoom = z; return c;
}
function sqBounds(){
  const s = map.getSize(), side = Math.min(s.x, s.y) * 0.6;
  return L.latLngBounds(map.containerPointToLatLng([s.x/2 - side/2, s.y/2 + side/2]), map.containerPointToLatLng([s.x/2 + side/2, s.y/2 - side/2]));
}
const curZ = () => clamp(Math.round(map.getZoom()), 10, 19);
async function squareImg(it, out = 512){
  const c = await renderArea(it, sqBounds(), curZ(), 1536);
  const o = document.createElement('canvas'); o.width = o.height = out;
  o.getContext('2d').drawImage(c, 0, 0, out, out); return o;
}
function download(blob, name){
  const a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = name;
  document.body.append(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(a.href), 4000);
}
const slug = () => (placeName || tr('ort', 'place')).toLowerCase().replace(/[^a-z0-9äöüß]+/g, '-').replace(/^-|-$/g, '').slice(0, 40);

$('dlimg').onclick = async () => {
  const b = byNum(selB), a = byNum(selA); if (!a || !b) return status(tr('Erst zwei Aufnahmen wählen.', 'Pick two images first.')), setTimeout(status, 1800);
  status(tr('Setze beide Bilder aus Kacheln zusammen …', 'Assembling both images from tiles …'));
  try {
    for (const [it, lab, name] of [[b, tr('vorher', 'before'), tr('Vorher', 'Before')], [a, tr('nachher', 'after'), tr('Nachher', 'After')]]){
      const c = await renderArea(it, map.getBounds(), curZ(), 4096);
      const g = c.getContext('2d'); g.fillStyle = 'rgba(238,241,243,.94)'; g.fillRect(0, c.height - 28, c.width, 28);
      g.fillStyle = '#1D2430'; g.font = '600 14px Archivo, sans-serif';
      g.fillText(`${name} · ${mdLine(it)} · ${ATTR}`, 8, c.height - 9);
      const blob = await new Promise(ok => c.toBlob(ok, 'image/jpeg', .92));
      download(blob, `${slug()}-${lab}-${isoD(capT(it))}.jpg`);
    }
    status('');
  } catch (e) { status(tr('Download fehlgeschlagen: ', 'Download failed: ') + e.message); setTimeout(status, 3000); }
};

/* ---------- Link & report ---------- */
function shareUrl(){
  const c = map.getCenter();
  return location.origin + location.pathname + '#@' + [c.lat.toFixed(5), c.lng.toFixed(5), map.getZoom(), selB ?? '', selA ?? '', mode, encodeURIComponent(placeName)].join(',');
}
$('copy').onclick = async () => {
  try { await navigator.clipboard.writeText(shareUrl()); $('copy').textContent = tr('Kopiert ✓', 'Copied ✓'); }
  catch { $('copy').textContent = tr('Kopieren nicht möglich', 'Copying not possible'); }
  setTimeout(() => $('copy').textContent = tr('Link kopieren', 'Copy link'), 2000);
};
$('report').onclick = () => {
  const b = byNum(selB), a = byNum(selA);
  const c = map.getCenter();
  const line = (lab, it) => isS2(it) ? `- **${lab}:** Sentinel-2 cloudless ${tr('Jahresmosaik', 'annual mosaic')} ${it.year} · 10 m · Copernicus Sentinel-2 (EOX)` : it ? `- **${lab}:** ${tr('Aufnahme', 'Captured')} ${it.md?.date ? isoD(it.md.date) : tr('unbekannt', 'unknown')} · ${tr('Kartenversion', 'Map version')} ${it.releaseDateLabel} · ${tr('Auflösung', 'Resolution')} ${it.md?.resolution ? (+it.md.resolution).toFixed(2) + ' m' : '–'} · ${tr('Anbieter', 'Provider')} ${it.md?.provider || '–'} · ${tr('Quelle', 'Source')} ${it.md?.source || '–'}` : `- **${lab}:** –`;
  const st = EN ? {ok:'OK', warn:'WARNING', bad:'ERROR', info:'Info', off:'off'} : {ok:'OK', warn:'ACHTUNG', bad:'FEHLER', info:'Info', off:'aus'};
  let md = EN
    ? `# Visual Aids – comparison report\n\n**Place:** ${placeName || '–'}  \n**Coordinates:** ${c.lat.toFixed(5)}, ${c.lng.toFixed(5)} · zoom level ${map.getZoom()}  \n**Created:** ${new Date().toLocaleString(LOC)}  \n**Link:** ${shareUrl()}\n\n## Images\n${line('Before', b)}\n${line('After', a)}\n\n## Mechanical checks\n`
    : `# Bildzeuge – Vergleichsbericht\n\n**Ort:** ${placeName || '–'}  \n**Koordinaten:** ${c.lat.toFixed(5)}, ${c.lng.toFixed(5)} · Zoomstufe ${map.getZoom()}  \n**Erstellt:** ${new Date().toLocaleString(LOC)}  \n**Link:** ${shareUrl()}\n\n## Aufnahmen\n${line('Vorher', b)}\n${line('Nachher', a)}\n\n## Mechanische Prüfungen\n`;
  md += checkResults.map(r => `- [${st[r.st]}] ${CHECKS.find(x => x.id === r.id).t}: ${r.txt}`).join('\n') || tr('- (keine)', '- (none)');
  md += tr('\n\n## Veränderungsraster (Pixelmessung, 8 × 8 Zellen im Mittelquadrat)\n', '\n\n## Change grid (pixel measurement, 8 × 8 cells in the centre square)\n');
  md += lastCells?.length ? lastCells.map(x => `- ${x.name}: ${tr('Stärke', 'strength')} ${Math.round(x.rel*100)} % – ${x.desc}`).join('\n') : tr('- nicht ausgewertet', '- not analysed');
  md += tr(`\n\n---\nBilder: ${ATTR}. Das Raster misst Pixelunterschiede und ist kein Beweis.\n`, `\n\n---\nImages: ${ATTR}. The grid measures pixel differences and is not proof.\n`);
  download(new Blob([md], {type:'text/markdown'}), `${slug()}-${tr('bericht', 'report')}.md`);
};

/* ---------- Find changes ---------- */
function stats(canvas){
  const N = 128, c = document.createElement('canvas'); c.width = c.height = N;
  const g = c.getContext('2d'); g.drawImage(canvas, 0, 0, N, N);
  const d = g.getImageData(0, 0, N, N).data;
  const Lm = new Float32Array(N*N), G = new Float32Array(N*N);
  let s = 0, s2 = 0;
  for (let i = 0; i < N*N; i++){ const r = d[i*4], gg = d[i*4+1], b = d[i*4+2]; const l = .299*r + .587*gg + .114*b; Lm[i] = l; G[i] = (2*gg - r - b) / (r + gg + b + 1); s += l; s2 += l*l; }
  const mean = s/(N*N), sd = Math.sqrt(Math.max(1, s2/(N*N) - mean*mean));
  const Z = Lm.map(v => (v - mean)/sd);
  const E = new Float32Array(N*N);
  for (let y = 1; y < N-1; y++) for (let x = 1; x < N-1; x++){
    const i = y*N + x;
    const gx = Z[i+1] - Z[i-1] + .5*(Z[i-N+1] - Z[i-N-1] + Z[i+N+1] - Z[i+N-1]);
    const gy = Z[i+N] - Z[i-N] + .5*(Z[i+N-1] - Z[i-N-1] + Z[i+N+1] - Z[i-N+1]);
    E[i] = Math.hypot(gx, gy);
  }
  return {N, L:Lm, Z, G, E};
}
function compare(sb, sa){
  const N = sb.N, K = 8, cs = N / K, cells = [];
  for (let cy = 0; cy < K; cy++) for (let cx = 0; cx < K; cx++){
    let dz = 0, eb = 0, ea = 0, lb = 0, la = 0, gb = 0, ga = 0, n = 0;
    for (let y = cy*cs; y < (cy+1)*cs; y++) for (let x = cx*cs; x < (cx+1)*cs; x++){
      const i = y*N + x; dz += Math.abs(sb.Z[i] - sa.Z[i]); eb += sb.E[i]; ea += sa.E[i]; lb += sb.L[i]; la += sa.L[i]; gb += sb.G[i]; ga += sa.G[i]; n++;
    }
    dz /= n; eb /= n; ea /= n; lb /= n; la /= n; gb /= n; ga /= n;
    const struct = Math.abs(ea - eb) / Math.max(ea, eb, .05);
    cells.push({cx, cy, score: .55*dz + .45*struct*1.6, er: ea / Math.max(eb, .05), dl: la - lb, dg: ga - gb, la});
  }
  const sc = cells.map(c => c.score).sort((a, b) => a - b);
  const med = sc[sc.length >> 1], mad = sc.map(v => Math.abs(v - med)).sort((a, b) => a - b)[sc.length >> 1] || .01;
  const thr = Math.max(med + 2.5*mad*1.4826, .25);
  const max = sc[sc.length - 1];
  cells.forEach(c => { c.flag = c.score > thr; c.rel = clamp((c.score - med) / Math.max(max - med, .01), 0, 1); c.name = 'ABCDEFGH'[c.cx] + (c.cy + 1); c.desc = describe(c); });
  return {cells, med, thr, noisy: med > .6};
}
function describe(c){
  const p = [];
  if (c.er < .7) p.push(tr(`weniger Kanten (−${Math.round((1 - c.er)*100)} %): Strukturen verschwunden oder eingeebnet`, `fewer edges (−${Math.round((1 - c.er)*100)} %): structures gone or levelled`));
  else if (c.er > 1.4) p.push(tr(`mehr Kanten (+${Math.round((c.er - 1)*100)} %): neue Strukturen, Trümmer oder Fahrzeuge`, `more edges (+${Math.round((c.er - 1)*100)} %): new structures, rubble or vehicles`));
  if (c.dg < -.05) p.push(tr('weniger Grün', 'less green'));
  else if (c.dg > .05) p.push(tr('mehr Grün', 'more green'));
  if (c.dl > 25) p.push(tr('deutlich heller (z. B. Schutt, freigelegter Boden)', 'much brighter (e.g. debris, exposed ground)'));
  else if (c.dl < -25) p.push(c.la < 60 ? tr('deutlich dunkler und sehr dunkel (z. B. Brandspuren, Wasser, Schatten)', 'much darker and very dark (e.g. burn marks, water, shadow)') : tr('deutlich dunkler', 'much darker'));
  return p.length ? p.join(' · ') : tr('Bildinhalt verändert, ohne klare Richtung', 'image content changed, no clear direction');
}
function clearGrid(){ gridL.clearLayers(); gridL2.clearLayers(); lastCells = null; $('cells').innerHTML = ''; $('cellsum').textContent = tr('Noch keine Auswertung.', 'No analysis yet.'); }
function drawGrid(bounds, res){
  gridL.clearLayers(); gridL2.clearLayers();
  if (!$('showgrid').checked) return;
  const s = bounds.getSouth(), n = bounds.getNorth(), w = bounds.getWest(), e = bounds.getEast();
  const lat = k => n - (n - s) * k / 8, lon = k => w + (e - w) * k / 8;
  for (const c of res.cells){
    if (!c.flag) continue;
    const r = [[lat(c.cy+1), lon(c.cx)], [lat(c.cy), lon(c.cx+1)]];
    const o = {color:'#B3302A', weight:2.5, fillOpacity:.12 + .35*c.rel, interactive:true};
    L.rectangle(r, o).bindTooltip(`<b>${c.name}</b><br>${esc(c.desc)}`).addTo(gridL);
    L.rectangle(r, o).bindTooltip(`<b>${c.name}</b><br>${esc(c.desc)}`).addTo(gridL2);
  }
  L.rectangle([[s, w], [n, e]], {color:'#fff', weight:1, fill:false, dashArray:'4 4', interactive:false}).addTo(gridL);
}
$('showgrid').onchange = () => lastRes2 && drawGrid(lastRes2.bounds, lastRes2.res);
let lastRes2 = null;

async function analyse(withMovie){
  const b = byNum(selB), a = byNum(selA);
  if (!a || !b || a === b){ $('cellsum').textContent = tr('Erst zwei verschiedene Aufnahmen wählen.', 'Pick two different images first.'); return; }
  const btns = ['go', 'goq', 'tl'].map($); btns.forEach(x => x.disabled = true);
  try {
    steps(0);
    const bounds = sqBounds();
    const [ib, ia] = await Promise.all([squareImg(b), squareImg(a)]);
    steps(1);
    await new Promise(r => setTimeout(r, 30));
    const res = compare(stats(ib), stats(ia));
    lastRes2 = {bounds, res};
    drawGrid(bounds, res);
    const fl = res.cells.filter(c => c.flag).sort((x, y) => y.score - x.score);
    lastCells = fl;
    $('cellsum').textContent = (fl.length ? tr(`${fl.length} von 64 Zellen heben sich deutlich ab.`, `${fl.length} of 64 cells clearly stand out.`) : tr('Keine Zelle hebt sich deutlich vom Rest ab.', 'No cell clearly stands out from the rest.')) +
      (res.noisy ? tr(' Achtung: Die Bilder unterscheiden sich insgesamt stark (Farbe, Blickwinkel, Schärfe) – Einzelwerte vorsichtig lesen.', ' Caution: the images differ a lot overall (colour, viewing angle, sharpness) – read single values with care.') : '') +
      tr(' Zellnamen: Spalten A–H von West nach Ost, Zeilen 1–8 von Nord nach Süd.', ' Cell names: columns A–H from west to east, rows 1–8 from north to south.');
    $('cells').innerHTML = fl.slice(0, 20).map(c => `<li><b>${c.name}</b>${esc(c.desc)}<div class="bar" style="width:${Math.max(6, Math.round(c.rel*100))}%"></div></li>`).join('');
    if (withMovie){
      steps(2);
      const blob = await movieCompare(ib, ia, b, a, fl);
      showMovie(blob, tr('vergleich', 'comparison'));
    }
    steps(4);
  } catch (e) {
    $('cellsum').textContent = tr('Auswertung fehlgeschlagen: ', 'Analysis failed: ') + e.message; steps(-1);
  } finally { btns.forEach(x => x.disabled = false); }
}
$('go').onclick = () => analyse(true);
$('goq').onclick = () => analyse(false);

/* ---------- Film ---------- */
function pickMime(){
  for (const m of ['video/mp4;codecs=avc1', 'video/mp4', 'video/webm;codecs=vp9', 'video/webm'])
    if (window.MediaRecorder && MediaRecorder.isTypeSupported(m)) return m;
  return null;
}
async function record(dur, draw){
  const mime = pickMime(); if (!mime) throw new Error(tr('Dieser Browser kann keine Videos aufnehmen', 'This browser cannot record videos'));
  const cv = document.createElement('canvas'); cv.width = cv.height = 720;
  const g = cv.getContext('2d');
  draw(g, 0);
  const rec = new MediaRecorder(cv.captureStream(30), {mimeType:mime, videoBitsPerSecond:6e6});
  const chunks = []; rec.ondataavailable = e => e.data.size && chunks.push(e.data);
  const done = new Promise(ok => rec.onstop = ok);
  rec.start();
  const t0 = performance.now();
  await new Promise(ok => { const tick = () => { const t = (performance.now() - t0)/1000; draw(g, Math.min(t, dur)); if (t >= dur) ok(); else requestAnimationFrame(tick); }; tick(); });
  rec.stop(); await done;
  return new Blob(chunks, {type:mime.split(';')[0]});
}
function caption(g, top, sub, accent){
  g.fillStyle = 'rgba(238,241,243,.95)'; g.fillRect(0, 0, 720, 64);
  g.fillStyle = accent ? '#2F6F8F' : '#1D2430'; g.fillRect(0, 0, 720, 4);
  g.font = '800 26px Archivo, sans-serif'; g.fillText(top, 18, 36);
  g.fillStyle = '#5A6472'; g.font = '13px "JetBrains Mono", monospace'; g.fillText(sub, 18, 56);
  g.fillStyle = 'rgba(238,241,243,.95)'; g.fillRect(0, 692, 720, 28);
  g.fillStyle = '#5A6472'; g.font = '12px Archivo, sans-serif'; g.fillText(`${placeName} · ${ATTR}`.slice(0, 110), 12, 711);
}
function movieCompare(ib, ia, b, a, cells){
  const S = 720;
  return record(10, (g, t) => {
    const f = t < 2.5 ? 0 : t < 4.5 ? (t - 2.5)/2 : 1;
    g.globalAlpha = 1; g.drawImage(ib, 0, 0, S, S);
    if (f > 0){ g.globalAlpha = f; g.drawImage(ia, 0, 0, S, S); g.globalAlpha = 1; }
    if (t > 6.5){
      const pulse = .55 + .45*Math.sin((t - 6.5) * 5);
      const cs = S/8;
      g.lineWidth = 3;
      for (const c of cells){ g.strokeStyle = `rgba(179,48,42,${pulse})`; g.fillStyle = `rgba(179,48,42,${.15 + .3*c.rel})`; g.fillRect(c.cx*cs, c.cy*cs, cs, cs); g.strokeRect(c.cx*cs + 1.5, c.cy*cs + 1.5, cs - 3, cs - 3);
        g.fillStyle = '#fff'; g.font = '700 15px "JetBrains Mono", monospace'; g.fillText(c.name, c.cx*cs + 6, c.cy*cs + 20); }
    }
    const it = f < .5 ? b : a;
    caption(g, t > 6.5 ? tr(`Veränderungen: ${cells.length} Zellen`, `Changes: ${cells.length} cells`) : f < .5 ? tr('VORHER', 'BEFORE') : tr('NACHHER', 'AFTER'), mdLine(it), f >= .5);
  });
}
async function timelapse(){
  const useS2 = $('src').value === 's2';
  if (!useS2 && local.length < 2) return $('cellsum').textContent = tr('Für einen Zeitraffer braucht es mindestens zwei Esri-Aufnahmen – oder Quelle auf Sentinel-2 stellen.', 'A time-lapse needs at least two Esri images – or set the source to Sentinel-2.');
  const list = (useS2 ? [...S2] : [...local]).sort((x, y) => capT(x) - capT(y)).slice(-30);
  ATTR = useS2 ? ATTR_S2 : ATTR_ESRI;
  const btns = ['go', 'goq', 'tl'].map($); btns.forEach(x => x.disabled = true);
  try {
    steps(0);
    let n = 0;
    const imgs = await pool(list, 3, async it => { const c = await squareImg(it); status(tr(`Lade Aufnahme ${++n} von ${list.length} …`, `Loading image ${++n} of ${list.length} …`)); return c; });
    status(''); steps(2);
    const per = 1.3, fade = .4, dur = list.length * per;
    const blob = await record(dur, (g, t) => {
      const k = Math.min(list.length - 1, Math.floor(t / per)), r = t - k*per;
      g.globalAlpha = 1; g.drawImage(imgs[k], 0, 0, 720, 720);
      if (r > per - fade && k < list.length - 1){ g.globalAlpha = (r - (per - fade))/fade; g.drawImage(imgs[k+1], 0, 0, 720, 720); g.globalAlpha = 1; }
      caption(g, `${k + 1} / ${list.length}`, mdLine(list[k]));
    });
    showMovie(blob, tr('zeitraffer', 'timelapse')); steps(4);
    ATTR = attrFor(byNum(selB), byNum(selA));
  } catch (e) { status(''); $('cellsum').textContent = tr('Zeitraffer fehlgeschlagen: ', 'Time-lapse failed: ') + e.message; steps(-1); }
  finally { btns.forEach(x => x.disabled = false); }
}
$('tl').onclick = timelapse;
function showMovie(blob, kind){
  const url = URL.createObjectURL(blob), v = $('vid');
  v.src = url; v.style.display = 'block'; v.play().catch(() => {});
  const a = $('vdl'); a.href = url; a.download = `${slug()}-${kind}.${blob.type.includes('mp4') ? 'mp4' : 'webm'}`; a.style.display = 'inline';
}

/* ---------- Start ---------- */
(async () => {
  try { all = await getWaybackItems(); } catch (e) { $('listhint').textContent = tr('Wayback-Archiv nicht erreichbar: ', 'Wayback archive not reachable: ') + e.message; }
  renderPlaces();
  renderList();
  if (all.length){ L.tileLayer(tileTpl(all[0]), {maxZoom:19}).addTo(map); L.tileLayer(tileTpl(all[0]), {maxZoom:19}).addTo(map2); }
  sizeSquares();
  const h = decodeURIComponent(location.hash);
  if (h.startsWith('#@')){
    const p = h.slice(2).split(',');
    const [lat, lon, z] = [+p[0], +p[1], +p[2]];
    if (!isNaN(lat) && !isNaN(lon)){
      placeName = p.slice(6).join(',') || ''; $('title').textContent = placeName || `${lat}, ${lon}`;
      map.setView([lat, lon], z || 17, {animate:false});
      await scanHere();
      const ib = parseId(p[3]), ia = parseId(p[4]);
      if (ib && byNum(ib)) selB = ib;
      if (ia && byNum(ia)) selA = ia;
      setLayers();
      if (['swipe','side','fade'].includes(p[5])) setMode(p[5]);
    }
  }
})();

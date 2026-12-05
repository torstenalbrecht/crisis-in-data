/* Crisis in Data: Karte auf der Lagebild-Seite.
   Keine Kachel-Server: Ländergrenzen kommen als GeoJSON aus /static/vendor/geo,
   Ereignisse aus /api/lage/<code>/points. Alles vom eigenen Server. */
(function () {
  "use strict";
  var el = document.getElementById("map");
  if (!el || typeof L === "undefined") return;

  var css = getComputedStyle(document.documentElement);
  function token(name, fallback) { return (css.getPropertyValue(name) || "").trim() || fallback; }
  var detail = el.closest(".detail");
  var accent = (detail && getComputedStyle(detail).getPropertyValue("--c").trim()) || token("--ink", "#1D2430");
  var harm = token("--harm", "#90286B");
  var rule = token("--rule", "#C9D0D7");
  var muted = token("--muted", "#5A6472");
  var raise = token("--raise", "#F7F9FA");
  var lang = el.dataset.lang || "de";
  var nf = new Intl.NumberFormat(lang === "en" ? "en-GB" : "de-DE");

  function esc(s) {
    return String(s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }
  function fill(tmpl, vals) {
    return tmpl.replace(/\{(\w)\}/g, function (_, k) { return vals[k] != null ? vals[k] : ""; });
  }

  var world = el.classList.contains("world");
  var labels = {};
  try { labels = JSON.parse(el.dataset.labels || "{}"); } catch (e) { labels = {}; }
  el.innerHTML = "";
  var map = L.map(el, {
    center: [parseFloat(el.dataset.lat), parseFloat(el.dataset.lon)],
    zoom: parseInt(el.dataset.zoom, 10) || 6,
    zoomSnap: 0.5,
    scrollWheelZoom: false,
    attributionControl: true
  });
  map.attributionControl.setPrefix(false);
  map.attributionControl.addAttribution("Natural Earth");

  fetch(el.dataset.geo).then(function (r) { return r.ok ? r.json() : null; }).then(function (geo) {
    if (!geo) return;
    function isFocus(f) { return !!(f.properties && f.properties.focus); }
    // Nachbarlaender zuerst, das Konfliktgebiet obenauf
    var context = L.geoJSON(geo, { interactive: false, filter: function (f) { return !isFocus(f); },
      style: { color: rule, weight: 0.8, fillColor: rule, fillOpacity: 0.35 } }).addTo(map);
    var focus = L.geoJSON(geo, { interactive: false, filter: isFocus,
      style: { color: muted, weight: 1.2, fillColor: raise, fillOpacity: 1 } }).addTo(map);
    focus.bringToBack();
    context.bringToBack();   // Reihenfolge: Nachbarn, Konfliktgebiet, Ereignisse
    var fb = focus.getBounds();
    if (fb.isValid() && !world) map.fitBounds(fb, { padding: [12, 12] });
  }).catch(function () {});

  fetch("/api/lage/" + encodeURIComponent(el.dataset.code) + "/points")
    .then(function (r) { return r.ok ? r.json() : { points: [] }; })
    .then(function (data) {
      if (data.attribution) map.attributionControl.addAttribution(esc(data.attribution));
      var pts = data.points || [];
      if (data.mode === "disasters") { drawDisasters(pts); return; }
      var maxF = pts.reduce(function (m, p) { return Math.max(m, p.fatalities); }, 1);
      // grösste zuerst zeichnen, damit kleine Kreise oben liegen
      pts.slice().sort(function (a, b) { return b.fatalities - a.fatalities; }).forEach(function (p) {
        var r = 2.5 + 13 * Math.sqrt(p.fatalities / maxF);
        // Einzelereignisse: Ort mit mindestens einem Angriff auf Zivilisten; Kreise: mindestens die Haelfte
        // der Todesopfer bei gezielter Gewalt gegen Zivilisten (sonst waere fast jeder Kreis markiert)
        var civ = data.mode === "districts" ? (p.civilian_fatalities > 0 && 2 * p.civilian_fatalities >= p.fatalities)
                                            : p.civilian > 0;
        var m = L.circleMarker([p.lat, p.lon], {
          radius: r, weight: 1, color: civ ? harm : accent,
          fillColor: civ ? harm : accent, fillOpacity: 0.35
        }).addTo(map);
        var place = p.location || p.admin1;
        if (p.level === 2 && p.admin1 && p.admin1 !== place) place += ", " + p.admin1;
        var html = "<strong>" + esc(place) + "</strong><br>" +
          esc(fill(el.dataset.popup, { e: nf.format(p.events), f: nf.format(p.fatalities) }));
        if (civ) html += "<br>" + esc(fill(el.dataset.popupCiv, { n: nf.format(p.civilian) }));
        m.bindPopup(html);
      });
    })
    .catch(function () {});

  // Klima-Seite: eine Katastrophe je Punkt, Farbe nach Art, kraeftig = noch aktuell
  function drawDisasters(pts) {
    var df = new Intl.DateTimeFormat(lang === "en" ? "en-GB" : "de-DE", { day: "numeric", month: "short", year: "numeric" });
    // mehrere Katastrophen im selben Land leicht versetzen, damit sie nicht exakt uebereinander liegen
    var seen = {};
    pts.slice().reverse().forEach(function (p) {
      var key = p.lat.toFixed(2) + "," + p.lon.toFixed(2);
      var n = seen[key] = (seen[key] || 0) + 1;
      var a = n * 2.39996, d = n > 1 ? 0.9 * Math.sqrt(n - 1) : 0;
      var col = token("--dis-" + p.category, accent);
      var m = L.circleMarker([p.lat + d * Math.sin(a), p.lon + d * Math.cos(a)], {
        radius: 5.5, weight: 1, color: col, fillColor: col, fillOpacity: p.ongoing ? 0.85 : 0.3
      }).addTo(map);
      var html = "<strong>" + esc(p.name) + "</strong><br>" + esc(labels[p.category] || p.category) +
        (p.country ? ", " + esc(p.country) : "") + "<br>" + esc(df.format(new Date(p.date))) +
        (p.ongoing ? " (" + esc(labels.ongoing || "") + ")" : "");
      if (p.url && /^https:\/\//.test(p.url)) html += '<br><a href="' + esc(p.url) + '" rel="noopener noreferrer">ReliefWeb</a>';
      m.bindPopup(html);
    });
  }
})();

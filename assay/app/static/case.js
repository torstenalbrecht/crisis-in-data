// The case the user is working on, and the record made from it. No DOM.

export const ENGINES = [
  { id: "google", name: "Google Lens", home: "https://images.google.com/", url: (u) => `https://lens.google.com/uploadbyurl?url=${u}` },
  { id: "yandex", name: "Yandex Images", home: "https://yandex.com/images/", url: (u) => `https://yandex.com/images/search?rpt=imageview&url=${u}` },
  // Bing dropped search by address, so it always opens its upload page
  { id: "bing", name: "Bing Visual Search", home: "https://www.bing.com/images", url: () => "https://www.bing.com/images" },
  { id: "tineye", name: "TinEye", home: "https://tineye.com/", url: (u) => `https://tineye.com/search?url=${u}` },
];
export const RESULTS = { "": "Not searched", none: "No copy found", same: "Copies, none older", older: "Older copy found" };

export const CHECKS = [
  { id: "original", q: "Is this the original?", help: "Look for a larger, longer or earlier version. Ask the source for the file from the device." },
  { id: "author", q: "Who recorded it?", help: "The uploader is often not the person who was there." },
  { id: "place", q: "Where was it recorded?", help: "Match buildings, signs, hills and roads with maps and satellite images." },
  { id: "time", q: "When was it recorded?", help: "Check weather, shadows, season and the earliest upload." },
  { id: "context", q: "Does it show what is claimed?", help: "Look for other angles, independent reports and the moments before and after." },
];
export const STATES = { open: "Open", supported: "Supported", contradicted: "Contradicted", unclear: "Cannot be settled" };

export function newCase() {
  return {
    format: "assay-record", schema: 1, title: "", source: "", claim: "", file: null,
    imageUrl: "", searches: Object.fromEntries(ENGINES.map((e) => [e.id, { result: "", note: "", opened: "" }])),
    sun: { coords: "", date: "", time: "", zone: "UTC", height: "", length: "", tol: "10", dir: "" },
    checks: Object.fromEntries(CHECKS.map((c) => [c.id, { state: "open", note: "" }])),
  };
}

export function publicUrl(text) {
  try {
    const u = new URL(text.trim());
    return u.protocol === "http:" || u.protocol === "https:" ? u.href : null;
  } catch { return null; }
}

const str = (v, max = 20000) => (typeof v === "string" ? v.slice(0, max) : typeof v === "number" ? String(v) : "");
const num = (v) => (Number.isFinite(v) ? v : null);
const IMAGE = /^data:image\/(jpeg|png|webp);base64,[A-Za-z0-9+/]+=*$/;
const pic = (p) => (p && IMAGE.test(p.data) ? { data: p.data, sha256: str(p.sha256, 64), width: num(p.width), height: num(p.height) } : null);
const list = (v, f) => (Array.isArray(v) ? v.map(f).filter(Boolean) : []);

/** Saved files may come from someone else, so take over known fields only. */
export function loadCase(raw) {
  if (raw?.format !== "assay-record" || raw.schema !== 1) throw new Error("This is not a saved record of this tool.");
  const c = newCase();
  for (const k of ["title", "source", "claim", "imageUrl"]) c[k] = str(raw[k]);
  for (const k of Object.keys(c.sun)) if (raw.sun?.[k] != null) c.sun[k] = str(raw.sun[k], 100);
  for (const [id, s] of Object.entries(c.searches)) {
    const r = raw.searches?.[id] ?? {};
    s.result = Object.hasOwn(RESULTS, str(r.result)) ? str(r.result) : ""; s.note = str(r.note); s.opened = str(r.opened, 40);
  }
  for (const [id, s] of Object.entries(c.checks)) {
    const r = raw.checks?.[id] ?? {};
    s.state = Object.hasOwn(STATES, str(r.state)) ? str(r.state) : "open"; s.note = str(r.note);
  }
  const f = raw.file;
  if (f) {
    const m = f.media ?? {}, g = f.gps ?? {}, t = f.capture_time;
    c.file = {
      name: str(f.name, 300), kind: f.kind === "video" ? "video" : "image", type: str(f.type, 40), size: num(f.size) ?? 0,
      sha256: str(f.sha256, 64), analysed: str(f.analysed, 40),
      media: { width: num(m.width), height: num(m.height), duration: num(m.duration), fps: num(m.fps), codec: str(m.codec, 40), audio: str(m.audio, 40) },
      gps: num(g.lat) !== null && num(g.lon) !== null ? { lat: g.lat, lon: g.lon, direction: num(g.direction), direction_ref: str(g.direction_ref, 20) } : {},
      capture_time: t ? { date: str(t.date, 10), time: str(t.time, 5), zone: str(t.zone, 40) || null } : null,
      metadata: list(f.metadata, (x) => x && { group: str(x.group, 80), tag: str(x.tag, 120), value: str(x.value, 2000) }),
      observations: list(f.observations, (x) => x && { title: str(x.title, 600), text: str(x.text, 1000) }),
      preview: pic(f.preview), thumbnail: pic(f.thumbnail),
      frames: list(f.frames, (x) => { const p = pic(x); return p && { ...p, t: num(x.t) ?? 0, source: str(x.source, 20), keep: !!x.keep }; }),
    };
  }
  return c;
}

export const formatTime = (s) => `${Math.floor(s / 60)}:${(s % 60).toFixed(2).padStart(5, "0")}`;
export const formatSize = (b) => (b < 1048576 ? `${Math.max(1, Math.round(b / 1024))} KB` : `${(b / 1048576).toFixed(1)} MB`);

export function fileFacts(f) {
  const m = f.media ?? {}, out = [["Name", f.name], ["Type", f.type], ["Size", `${formatSize(f.size)} (${f.size} bytes)`]];
  if (m.width) out.push(["Dimensions", `${m.width} × ${m.height} pixels`]);
  if (m.duration) out.push(["Length", `${formatTime(m.duration)} min`]);
  if (m.codec) out.push(["Encoding", [m.codec, m.fps && `${m.fps} frames/s`, m.audio ? `sound: ${m.audio}` : "no sound"].filter(Boolean).join(", ")]);
  if (f.gps?.lat != null) {
    out.push(["Coordinates", `${f.gps.lat}, ${f.gps.lon}`]);
    if (f.gps.direction != null) out.push(["Camera pointed to", `${f.gps.direction}° (${f.gps.direction_ref} north)`]);
  }
  out.push(["Analysed", f.analysed], ["SHA-256", f.sha256]);
  return out;
}

export function sunFacts(r) {
  const out = [["Place", `${r.lat}, ${r.lon}`], ["Date and zone", `${r.date}, ${r.zone}`]];
  if (r.claim) {
    out.push(["Claimed time", `${r.claim.time} (${r.claim.utc.slice(0, 16).replace("T", " ")} UTC)`],
      ["Sun", `${r.claim.elevation.toFixed(1)}° above the horizon, direction ${r.claim.azimuth.toFixed(1)}°`]);
  }
  if (r.ratio) out.push(["Measured ratio", `shadow ${r.ratio.toFixed(2)} × height${r.direction != null ? `, pointing to ${r.direction}°` : ""}`]);
  return out;
}

export const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
const facts = (rows) => `<dl>${rows.map(([k, v]) => `<dt>${esc(k)}</dt><dd>${esc(v)}</dd>`).join("")}</dl>`;
const linked = (t) => { const u = publicUrl(t); return u ? `<a href="${esc(u)}" rel="noreferrer">${esc(t)}</a>` : esc(t); };

/** Self-contained page without scripts. `sun` is the result of evaluate() or null. */
export function buildRecord(c, sun, { tool, version, now }) {
  const f = c.file, parts = [];
  const kept = f ? f.frames.filter((x) => x.keep) : [];
  if (f) {
    parts.push(`<h2>File</h2>${facts(fileFacts(f))}`);
    if (f.preview) parts.push(`<figure><img src="${f.preview.data}" alt=""><figcaption>Reduced copy made for this record</figcaption></figure>`);
    if (kept.length) parts.push(`<h2>Selected frames</h2><div class="frames">${kept.map((x) => `<figure><img src="${x.data}" alt=""><figcaption>${formatTime(x.t)} · SHA-256 of this copy: <code>${esc(x.sha256)}</code></figcaption></figure>`).join("")}</div>`);
    if (f.observations.length) parts.push(`<h2>What the file contains</h2>${f.observations.map((o) => `<p><b>${esc(o.title)}</b><br>${esc(o.text)}</p>`).join("")}`);
    if (f.thumbnail) parts.push(`<figure><img class="thumb" src="${f.thumbnail.data}" alt=""><figcaption>Thumbnail embedded in the file</figcaption></figure>`);
  }
  const s = ENGINES.filter((e) => c.searches[e.id].result || c.searches[e.id].note || c.searches[e.id].opened);
  if (s.length) {
    parts.push(`<h2>Search for earlier copies</h2>${c.imageUrl ? `<p>Image address: ${linked(c.imageUrl)}</p>` : ""}<table><tr><th>Engine</th><th>Opened</th><th>Result</th><th>Note</th></tr>${s.map((e) => { const r = c.searches[e.id]; return `<tr><td>${e.name}</td><td>${esc(r.opened || "–")}</td><td>${RESULTS[r.result]}</td><td>${linked(r.note)}</td></tr>`; }).join("")}</table>`);
  }
  if (sun && (sun.claim || sun.fits)) parts.push(`<h2>Shadows</h2><p>${esc(sun.answer)}</p>${facts(sunFacts(sun))}<p class="small">Sun position after the NOAA solar calculator. Assumes upright objects on level ground.</p>`);
  if (f?.metadata.length) parts.push(`<h2>All metadata</h2><table class="meta">${f.metadata.map((t) => `<tr><td>${esc(t.group)}</td><td>${esc(t.tag)}</td><td>${esc(t.value)}</td></tr>`).join("")}</table>`);

  return `<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'">
<title>${esc(c.title || "Verification record")}</title><style>
body{font:15px/1.5 "Helvetica Neue",Arial,sans-serif;color:#1D2430;max-width:860px;margin:40px auto;padding:0 20px}
h1{font-size:28px;line-height:1.15;margin:0 0 12px}h2{font-size:18px;border-top:3px solid #1D2430;padding-top:8px;margin:32px 0 10px}
dl{display:grid;grid-template-columns:150px minmax(0,1fr);gap:4px 16px;margin:0}dt{color:#5A6472}dd{margin:0}dd,td,p,code{overflow-wrap:anywhere}
table{width:100%;border-collapse:collapse}td,th{text-align:left;vertical-align:top;padding:6px 10px 6px 0;border-bottom:1px solid #C9D0D7}
.meta{font-size:12px;table-layout:fixed}.small,figcaption{font-size:12px;color:#5A6472}code{font-size:11px}
figure{margin:16px 0;break-inside:avoid}img{max-width:100%;max-height:480px;display:block}.thumb{max-width:200px}
.frames{display:grid;grid-template-columns:1fr 1fr;gap:16px}.frames figure{margin:0}tr{break-inside:avoid}h2{break-after:avoid}@media print{body{margin:0;max-width:none}}
</style></head><body>
<h1>${esc(c.title || "Verification record")}</h1>
${facts([["Created", now], ["Tool", `${tool} ${version}`]])}
${c.source ? `<p><b>Found at</b><br>${linked(c.source)}</p>` : ""}${c.claim ? `<p><b>Claim</b><br>${esc(c.claim)}</p>` : ""}
<h2>Assessment</h2><table><tr><th>Question</th><th>Status</th><th>Reasons</th></tr>${CHECKS.map((k) => `<tr><td>${k.q}</td><td>${STATES[c.checks[k.id].state]}</td><td>${linked(c.checks[k.id].note)}</td></tr>`).join("")}</table>
<p class="small">The status of each question was set by the person who made this record, not by the software.</p>
${parts.join("\n")}
</body></html>
`;
}

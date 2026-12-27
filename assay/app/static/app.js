import * as C from "./case.js";
import { evaluate, formatLocal } from "./sun.js";

const $ = (id) => document.getElementById(id);
// .as traegt die Einstellungen, auf der eigenen Seite wie eingebettet auf crisisindata.org
const { base, tool, version, maxMb } = document.querySelector(".as").dataset;
let state = C.newCase();
let sunResult = null;
let dirty = false;
let videoUrl = null;
let run = 0; // guards against a slow answer overwriting a newer file

function h(tag, props = {}, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (k === "class") el.className = v;
    else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k in el) el[k] = v;
    else el.setAttribute(k, v);
  }
  el.append(...kids);
  return el;
}
function status(text, bad = false) { $("status").textContent = text; $("status").classList.toggle("bad", bad); }
const stamp = () => `${new Date().toISOString().slice(0, 16).replace("T", " ")} UTC`;
const touch = () => { dirty = true; };
const factRows = (rows) => rows.flatMap(([k, v]) => [h("dt", {}, k), h("dd", { class: k === "SHA-256" ? "hash" : "" }, v)]);

// ------------------------------------------------------------------- file

function upload(file, mode) {
  return new Promise((resolve, reject) => {
    const x = new XMLHttpRequest();
    x.open("POST", `${base}/api/analyze?mode=${mode}`);
    x.setRequestHeader("Content-Type", "application/octet-stream");
    x.upload.onprogress = (e) => { if (e.lengthComputable) status(e.loaded < e.total ? `Uploading, ${Math.round(e.loaded / e.total * 100)} %` : "Analysing the file"); };
    x.onload = () => {
      let body;
      try { body = JSON.parse(x.responseText); } catch { body = {}; }
      if (x.status === 200) resolve(body);
      else reject(new Error(body.error || `The server answered with error ${x.status}. Try again later.`));
    };
    x.onerror = () => reject(new Error("The upload failed. Check your connection and try again."));
    x.send(file);
  });
}

async function analyse(file) {
  if (!file) return;
  if (file.size > maxMb * 1048576) return status(`The file is larger than ${maxMb} MB. Cut the clip shorter and try again.`, true);
  if (state.file && !confirm("Replace the current file? Your notes stay.")) return;
  const mine = ++run;
  status("Uploading");
  try {
    const data = await upload(file, document.querySelector("[name=mode]:checked").value);
    if (mine !== run) return;
    data.frames.forEach((f) => { f.keep = false; });
    state.file = { ...data, name: file.name, analysed: stamp() };
    if (videoUrl) URL.revokeObjectURL(videoUrl);
    videoUrl = data.kind === "video" ? URL.createObjectURL(file) : null;
    status(""); touch(); showFile();
    $("result").scrollIntoView({ behavior: "smooth" });
  } catch (e) {
    if (mine === run) status(e.message, true);
  }
}

function showFile() {
  const f = state.file;
  $("result").hidden = !f;
  $("usemeta").hidden = !(f && (f.gps?.lat != null || f.capture_time));
  if (!f) return;
  const v = $("viewer");
  v.replaceChildren();
  $("grab").hidden = true;
  if (videoUrl) {
    v.append(h("video", {
      src: videoUrl, controls: true, muted: true, playsInline: true, preload: "metadata",
      onloadeddata: (e) => { $("grab").hidden = !e.target.videoWidth; },
      onerror: () => v.replaceChildren(h("p", { class: "hint" }, "Your browser cannot play this format. The frames below still work.")),
    }));
  } else if (f.preview) v.append(h("img", { src: f.preview.data, alt: "The file you are checking" }));
  else v.append(h("p", { class: "hint" }, f.kind === "video" ? "Saved records do not contain the video itself." : "No preview is available for this file."));

  $("facts").replaceChildren(...factRows(C.fileFacts(f)));
  $("observations").replaceChildren(...f.observations.map((o) => h("li", {}, h("b", {}, o.title), o.text)));
  if (f.thumbnail) $("observations").append(h("li", {}, h("b", {}, "Embedded thumbnail"), "A small copy stored inside the file. It may show an earlier version.", h("img", { src: f.thumbnail.data, alt: "Embedded thumbnail" })));
  $("metacount").textContent = f.metadata.length;
  $("metabox").hidden = !f.metadata.length;
  $("metadata").replaceChildren(...f.metadata.map((t) => h("tr", {}, h("td", {}, t.group), h("td", {}, t.tag), h("td", {}, t.value))));
  showFrames();
}

function showFrames() {
  const frames = state.file.frames;
  $("framebox").hidden = state.file.kind !== "video";
  $("frames").replaceChildren(...frames.map((f) => {
    const name = `frame-${C.formatTime(f.t).replace(/[:.]/g, "-")}.jpg`;
    const card = h("div", { class: `frame${f.keep ? " on" : ""}` },
      h("img", { src: f.data, alt: `Frame at ${C.formatTime(f.t)}`, loading: "lazy" }),
      h("div", {}, h("label", {}, h("input", { type: "checkbox", checked: f.keep, onchange: (e) => { f.keep = e.target.checked; card.classList.toggle("on", f.keep); touch(); } }), ` ${C.formatTime(f.t)}`),
        h("a", { href: f.data, download: name }, "Download")));
    return card;
  }));
}

async function grabFrame() {
  const v = $("viewer").querySelector("video");
  if (!v?.videoWidth) return;
  v.pause();
  const c = h("canvas", { width: v.videoWidth, height: v.videoHeight }), t = Math.round(v.currentTime * 100) / 100;
  c.getContext("2d").drawImage(v, 0, 0);
  const data = c.toDataURL("image/jpeg", .92);
  const bytes = Uint8Array.from(atob(data.split(",")[1]), (x) => x.charCodeAt(0));
  const hash = crypto.subtle ? [...new Uint8Array(await crypto.subtle.digest("SHA-256", bytes))].map((b) => b.toString(16).padStart(2, "0")).join("") : "";
  state.file.frames.push({ t, source: "manual", data, sha256: hash, keep: true });
  state.file.frames.sort((a, b) => a.t - b.t);
  touch(); showFrames();
}

// ----------------------------------------------------------------- search

function showSearch() {
  const typed = $("imageurl").value.trim(), url = C.publicUrl(typed);
  $("searchhint").textContent = typed && !url ? "Enter a full address starting with https://."
    : url ? "Google, Yandex and TinEye receive this address when you open their link. In Bing, use the camera button and paste it there."
      : "Without an address, the links open the engines’ own upload pages. Whatever you upload there goes to that company, so think twice with unpublished material.";
  $("engines").replaceChildren(...C.ENGINES.map((e) => {
    const s = state.searches[e.id];
    const sel = h("select", { "aria-label": `Result from ${e.name}`, onchange: (ev) => { s.result = ev.target.value; touch(); } },
      ...Object.entries(C.RESULTS).map(([v, t]) => h("option", { value: v }, t)));
    sel.value = s.result;
    return h("tr", {},
      h("td", {}, h("a", { href: url ? e.url(encodeURIComponent(url)) : e.home, target: "_blank", rel: "noopener noreferrer", onclick: () => { s.opened = stamp(); touch(); } }, e.name)),
      h("td", {}, sel),
      h("td", {}, h("input", { value: s.note, "aria-label": `Note on ${e.name}`, oninput: (ev) => { s.note = ev.target.value; touch(); } })));
  }));
}

// -------------------------------------------------------------------- sun

const SUN = ["coords", "date", "time", "zone", "height", "length", "tol", "dir"];

function showSun() {
  sunResult = null;
  $("sunerror").textContent = "";
  $("sunresult").hidden = true;
  if (!state.sun.coords.trim() || !state.sun.date) return;
  try { sunResult = evaluate(state.sun); } catch (e) { $("sunerror").textContent = e.message; return; }
  $("sunresult").hidden = false;
  $("sunanswer").textContent = sunResult.answer;
  $("sunfacts").replaceChildren(...factRows(C.sunFacts(sunResult)));
  $("sunchart").replaceChildren(chart(sunResult));
}

function chart(r) {
  // drawn at the width it is shown, so that the labels stay readable on phones
  const W = Math.max(300, $("sunchart").clientWidth), H = 300, step = W < 600 ? 360 : 180, L = 44, R = 12, T = 26, B = 28;
  const max = Math.max(10, ...r.curve.map((p) => p.elevation)), top = Math.ceil(max / 15) * 15, bottom = -10;
  const start = r.curve[0].date.getTime(), span = r.curve.length * 60000;
  const x = (d) => L + (d.getTime() - start) / span * (W - L - R);
  const y = (e) => T + (top - Math.max(bottom, e)) / (top - bottom) * (H - T - B);
  const s = (tag, attrs, text) => {
    const el = document.createElementNS("http://www.w3.org/2000/svg", tag);
    for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, v);
    if (text != null) el.textContent = text;
    return el;
  };
  const svg = s("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": `Height of the sun during the day. ${r.answer}` });
  for (let e = 0; e <= top; e += 15) svg.append(s("line", { x1: L, x2: W - R, y1: y(e), y2: y(e), class: e ? "grid-l" : "horizon" }), s("text", { x: L - 8, y: y(e) + 4, "text-anchor": "end" }, `${e}°`));
  for (let i = 0; i < r.curve.length; i += step) svg.append(s("text", { x: x(r.curve[i].date), y: H - 8, "text-anchor": i ? "middle" : "start" }, formatLocal(r.curve[i].date, r.zone)));
  for (const f of r.fits ?? []) {
    const a = x(f.from), b = Math.max(a + 3, x(f.to));
    svg.append(s("rect", { x: a, y: T, width: b - a, height: y(0) - T, class: "fit" }));
  }
  svg.append(s("polyline", { class: "curve", points: r.curve.filter((p, i) => i % 5 === 0 && p.elevation >= bottom).map((p) => `${x(p.date).toFixed(1)},${y(p.elevation).toFixed(1)}`).join(" ") }));
  svg.append(s("text", { x: L, y: 14 }, "Height of the sun"));
  if (r.fits?.length) svg.append(s("text", { x: W - R, y: 14, "text-anchor": "end", class: "fit-t" }, "Shaded: measurement fits"));
  if (r.claim) {
    const cx = x(r.claim.date), right = cx > W - 160;
    svg.append(s("line", { x1: cx, x2: cx, y1: T, y2: H - B, class: "claim" }), s("circle", { cx, cy: y(r.claim.elevation), r: 5, class: "dot" }),
      s("text", { x: cx + (right ? -8 : 8), y: H - B - 6, "text-anchor": right ? "end" : "start", class: "claim-t" }, `Claimed: ${r.claim.time}`));
  }
  return svg;
}

function useMetadata() {
  const { gps, capture_time: t } = state.file;
  if (gps?.lat != null) state.sun.coords = `${gps.lat}, ${gps.lon}`;
  if (t) { state.sun.date = t.date; state.sun.time = t.time; if (t.zone) state.sun.zone = t.zone; }
  touch(); fillInputs(); showSun();
  if (t && !t.zone) $("sunerror").textContent = "The file does not record a time zone. Enter the zone of the place.";
}

// ----------------------------------------------------------------- record

function showChecks() {
  $("checks").replaceChildren(...C.CHECKS.map((k) => {
    const s = state.checks[k.id];
    const sel = h("select", { "aria-label": `Status: ${k.q}`, onchange: (e) => { s.state = e.target.value; touch(); } }, ...Object.entries(C.STATES).map(([v, t]) => h("option", { value: v }, t)));
    sel.value = s.state;
    return h("div", { class: "check" }, h("div", {}, h("h3", {}, k.q), h("p", {}, k.help)),
      h("div", {}, sel, h("textarea", { rows: 2, value: s.note, placeholder: "Reasons and links", "aria-label": `Reasons: ${k.q}`, oninput: (e) => { s.note = e.target.value; touch(); } })));
  }));
}

function fillInputs() {
  for (const k of ["title", "source", "claim"]) $(k).value = state[k];
  $("imageurl").value = state.imageUrl;
  for (const k of SUN) $(k).value = state.sun[k];
}
function showAll() { fillInputs(); showFile(); showSearch(); showSun(); showChecks(); }

function save(text, type, ext) {
  const slug = state.title.normalize("NFKD").replace(/[^\w\s-]/g, "").trim().replace(/\s+/g, "-").toLowerCase().slice(0, 60) || "record";
  const url = URL.createObjectURL(new Blob([text], { type }));
  h("a", { href: url, download: `${slug}.${ext}` }).click();
  setTimeout(() => URL.revokeObjectURL(url), 10000);
}

// ----------------------------------------------------------------- wiring

$("pick").addEventListener("change", (e) => { analyse(e.target.files[0]); e.target.value = ""; });
for (const n of ["dragenter", "dragover"]) $("drop").addEventListener(n, (e) => { e.preventDefault(); $("drop").classList.add("over"); });
for (const n of ["dragleave", "drop"]) $("drop").addEventListener(n, () => $("drop").classList.remove("over"));
// a file dropped beside the box would otherwise replace the page and lose the case
addEventListener("dragover", (e) => e.preventDefault());
addEventListener("drop", (e) => { e.preventDefault(); if ($("drop").contains(e.target)) analyse(e.dataTransfer.files[0]); });
$("grab").addEventListener("click", grabFrame);
$("usemeta").addEventListener("click", useMetadata);
for (const k of ["title", "source", "claim"]) $(k).addEventListener("input", (e) => { state[k] = e.target.value; touch(); });
$("imageurl").addEventListener("input", (e) => { state.imageUrl = e.target.value; touch(); showSearch(); });
for (const k of SUN) $(k).addEventListener("input", (e) => { state.sun[k] = e.target.value; touch(); showSun(); });

$("savehtml").addEventListener("click", () => save(C.buildRecord(state, sunResult, { tool, version, now: stamp() }), "text/html", "html"));
$("savejson").addEventListener("click", () => { save(JSON.stringify({ ...state, tool, version, saved: stamp() }), "application/json", "json"); dirty = false; });
$("resume").addEventListener("change", async (e) => {
  const file = e.target.files[0];
  e.target.value = "";
  if (!file || (dirty && !confirm("Replace what you have entered so far?"))) return;
  try {
    state = C.loadCase(JSON.parse(await file.text()));
    run++; videoUrl = null; dirty = false; status(""); showAll();
  } catch (err) { status(err instanceof SyntaxError ? "This file cannot be read. Choose the JSON file you saved here." : err.message, true); }
});
$("reset").addEventListener("click", () => {
  if (dirty && !confirm("Discard everything you have entered?")) return;
  state = C.newCase(); run++; videoUrl = null; dirty = false; status(""); showAll(); scrollTo(0, 0);
});
addEventListener("resize", () => { if (sunResult) $("sunchart").replaceChildren(chart(sunResult)); });
addEventListener("beforeunload", (e) => { if (dirty) e.preventDefault(); });

$("zones").append(...["UTC", ...(Intl.supportedValuesOf?.("timeZone") ?? [])].map((z) => h("option", { value: z })));
showAll();

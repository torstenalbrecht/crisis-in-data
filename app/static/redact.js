// Redact: removes metadata from a picture and hides parts of it, entirely in this browser tab.
// Nothing is uploaded. The clean copy is drawn fresh on a canvas, which carries no metadata at all.
import { fitArea, normRect, MIN_BOX, blockSize, cleanName, summarize, show } from "./redact-core.mjs";

const $ = (id) => document.getElementById(id);
const exifr = window.exifr;
const READ = { tiff: true, ifd0: true, exif: true, gps: true, xmp: true, iptc: true, icc: false,
               interop: false, translateValues: true, reviveValues: true, mergeOutput: true };

let bitmap = null;      // the picture as drawn, already turned upright
let boxes = [];         // { x, y, w, h, mode: "black" | "pixel" }
let drag = null;        // corner where the current box started
let ghost = null;       // box being drawn
let lastUrl = null;

const canvas = $("rd-canvas");
const ctx = canvas.getContext("2d");

function status(text, bad = false) {
  $("rd-status").textContent = text;
  $("rd-status").classList.toggle("bad", bad);
}

function h(tag, props = {}, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (k === "class") el.className = v;
    else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else el.setAttribute(k, v);
  }
  el.append(...kids);
  return el;
}

// ------------------------------------------------------------------ open

async function open(file) {
  if (!file) return;
  if (!file.type.startsWith("image/") && !/\.(heic|heif)$/i.test(file.name)) {
    status("This is not a picture. For videos, see the note below.", true);
    return;
  }
  status("Reading the picture");
  let meta = null;
  try { meta = await exifr.parse(file, READ); } catch { meta = null; }
  let probe;
  try {
    probe = await createImageBitmap(file);       // upright: browsers apply the EXIF orientation
  } catch {
    status(/heic|heif/i.test(file.type + file.name)
      ? "This browser cannot open HEIC pictures. Open it in Safari, or save it as JPEG first."
      : "This browser cannot open the picture. Try saving it as JPEG or PNG first.", true);
    return;
  }
  const size = fitArea(probe.width, probe.height);
  bitmap = size.scaled
    ? await createImageBitmap(file, { resizeWidth: size.width, resizeHeight: size.height, resizeQuality: "high" })
    : probe;
  if (size.scaled) probe.close();
  canvas.width = size.width;
  canvas.height = size.height;
  boxes = [];
  ghost = null;
  showMeta(meta, file);
  $("rd-scaled").hidden = !size.scaled;
  $("rd-format").value = file.type === "image/png" ? "image/png" : "image/jpeg";
  $("rd-check").textContent = "";
  $("rd-editor").hidden = false;
  render();
  listBoxes();
  status("");
  $("rd-editor").scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
}

function showMeta(meta, file) {
  const { groups, total } = summarize(meta);
  const box = $("rd-meta");
  box.replaceChildren();
  box.append(h("p", { class: "rd-sum" }, total
    ? `The file contains ${total} metadata fields. All of them are removed in the clean copy.`
    : "No metadata found that this page can read. The clean copy is drawn fresh anyway, so nothing hidden is carried over."));
  for (const g of groups) {
    const dl = h("dl");
    for (const [k, v] of g.rows) dl.append(h("dt", {}, k), h("dd", {}, show(v)));
    box.append(h("div", { class: `rd-group ${g.risk}` }, h("h3", {}, g.title), dl));
  }
  box.append(h("p", { class: "rd-hint" }, `File type ${file.type || "unknown"}, ${(file.size / 1048576).toFixed(1)} MB. The original name is not reused.`));
}

// ---------------------------------------------------------------- render

function render(preview = true) {
  ctx.imageSmoothingEnabled = true;
  ctx.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
  // Pixelate first, sampling the untouched picture, then black boxes on top,
  // so a pixelated box can never bring back part of a blacked-out one.
  for (const b of boxes.filter((b) => b.mode === "pixel")) pixelate(b);
  ctx.fillStyle = "#000";
  for (const b of boxes.filter((b) => b.mode === "black")) ctx.fillRect(b.x, b.y, b.w, b.h);
  if (preview && ghost) {
    const lw = Math.max(2, Math.round(canvas.width / 400));
    ctx.lineWidth = lw;
    ctx.setLineDash([lw * 3, lw * 2]);
    ctx.strokeStyle = "#fff";
    ctx.strokeRect(ghost.x, ghost.y, ghost.w, ghost.h);
    ctx.strokeStyle = "#000";
    ctx.lineDashOffset = lw * 3;
    ctx.strokeRect(ghost.x, ghost.y, ghost.w, ghost.h);
    ctx.setLineDash([]);
    ctx.lineDashOffset = 0;
  }
}

function pixelate(b) {
  const bs = blockSize(b.w, b.h);
  const tw = Math.max(1, Math.ceil(b.w / bs)), th = Math.max(1, Math.ceil(b.h / bs));
  const tmp = new OffscreenCanvas(tw, th);
  const t = tmp.getContext("2d");
  t.imageSmoothingEnabled = true;
  t.imageSmoothingQuality = "high";
  // Source coordinates refer to the bitmap, which has the canvas size.
  t.drawImage(bitmap, b.x, b.y, b.w, b.h, 0, 0, tw, th);
  ctx.imageSmoothingEnabled = false;
  ctx.drawImage(tmp, 0, 0, tw, th, b.x, b.y, b.w, b.h);
  ctx.imageSmoothingEnabled = true;
}

// ----------------------------------------------------------------- boxes

const mode = () => document.querySelector('input[name="rd-mode"]:checked').value;

function point(e) {
  const r = canvas.getBoundingClientRect();
  return [(e.clientX - r.left) * canvas.width / r.width, (e.clientY - r.top) * canvas.height / r.height];
}

canvas.addEventListener("pointerdown", (e) => {
  if (!bitmap || e.button !== 0) return;
  canvas.setPointerCapture(e.pointerId);
  drag = point(e);
  ghost = null;
});
canvas.addEventListener("pointermove", (e) => {
  if (!drag) return;
  const [x, y] = point(e);
  ghost = normRect(drag[0], drag[1], x, y, canvas.width, canvas.height);
  render();
});
function finish(e) {
  if (!drag) return;
  const [x, y] = point(e);
  const r = normRect(drag[0], drag[1], x, y, canvas.width, canvas.height);
  drag = null;
  ghost = null;
  if (r.w >= MIN_BOX && r.h >= MIN_BOX) {
    boxes.push({ ...r, mode: mode() });
    $("rd-check").textContent = "";
  }
  render();
  listBoxes();
}
canvas.addEventListener("pointerup", finish);
canvas.addEventListener("pointercancel", () => { drag = null; ghost = null; render(); });

function listBoxes() {
  const ul = $("rd-boxes");
  ul.replaceChildren();
  boxes.forEach((b, i) => {
    ul.append(h("li", {},
      `${i + 1}. ${b.mode === "black" ? "Black box" : "Pixelated"}, ${b.w} × ${b.h} px `,
      h("button", { type: "button", class: "rd-small", "aria-label": `Remove box ${i + 1}`,
        onclick: () => { boxes.splice(i, 1); render(); listBoxes(); } }, "Remove")));
  });
  $("rd-noboxes").hidden = boxes.length > 0;
  $("rd-undo").disabled = $("rd-clear").disabled = boxes.length === 0;
}

$("rd-undo").addEventListener("click", () => { boxes.pop(); render(); listBoxes(); });
$("rd-clear").addEventListener("click", () => { boxes = []; render(); listBoxes(); });

// ----------------------------------------------------------------- save

async function hasMetadata(blob) {
  const bytes = new Uint8Array(await blob.arrayBuffer());
  const text = new TextDecoder("latin1").decode(bytes.subarray(0, Math.min(bytes.length, 262144)));
  if (text.includes("Exif\0\0") || text.includes("http://ns.adobe.com/xap/") || text.includes("Photoshop 3.0")) return true;
  try {
    const left = await exifr.parse(blob, READ);
    return !!left && Object.keys(left).length > 0;
  } catch {
    return false;
  }
}

$("rd-save").addEventListener("click", () => {
  if (!bitmap) return;
  render(false);
  const type = $("rd-format").value;
  canvas.toBlob(async (blob) => {
    render();
    if (!blob) { status("The browser could not create the copy. Try PNG, or a smaller picture.", true); return; }
    const dirty = await hasMetadata(blob);
    $("rd-check").textContent = dirty
      ? "Warning: the copy still seems to contain metadata. Do not publish it; please report this."
      : `Checked: the copy contains no metadata. ${boxes.length} ${boxes.length === 1 ? "area is" : "areas are"} hidden.`;
    $("rd-check").classList.toggle("bad", dirty);
    if (dirty) return;
    if (lastUrl) URL.revokeObjectURL(lastUrl);
    lastUrl = URL.createObjectURL(blob);
    const a = h("a", { href: lastUrl, download: cleanName(type) });
    document.body.append(a);
    a.click();
    a.remove();
  }, type, 0.92);
});

$("rd-reset").addEventListener("click", () => {
  if (bitmap) bitmap.close();
  bitmap = null;
  boxes = [];
  $("rd-editor").hidden = true;
  $("rd-pick").value = "";
  $("rd-check").textContent = "";
  status("");
  if (lastUrl) { URL.revokeObjectURL(lastUrl); lastUrl = null; }
  $("rd-top").scrollIntoView();
});

// ------------------------------------------------------------- file in

$("rd-pick").addEventListener("change", (e) => open(e.target.files[0]));
const drop = $("rd-drop");
for (const ev of ["dragenter", "dragover"]) drop.addEventListener(ev, (e) => { e.preventDefault(); drop.classList.add("over"); });
for (const ev of ["dragleave", "drop"]) drop.addEventListener(ev, () => drop.classList.remove("over"));
drop.addEventListener("drop", (e) => { e.preventDefault(); open(e.dataTransfer.files[0]); });
document.addEventListener("paste", (e) => {
  const item = [...(e.clipboardData?.items || [])].find((i) => i.type.startsWith("image/"));
  if (item) open(item.getAsFile());
});

// Redact: helpers without DOM access, so they can be tested with node --test (tests/js/).

// iOS Safari refuses canvases above about 16.7 million pixels; stay below with some margin.
export const MAX_PIXELS = 16_000_000;

/** Size to draw a picture at, keeping its proportions and staying under MAX_PIXELS. */
export function fitArea(width, height, max = MAX_PIXELS) {
  const area = width * height;
  if (area <= max) return { width, height, scaled: false };
  const f = Math.sqrt(max / area);
  return { width: Math.floor(width * f), height: Math.floor(height * f), scaled: true };
}

/** A rectangle from two corner points, clamped to the picture, with whole pixels. */
export function normRect(x1, y1, x2, y2, width, height) {
  const cl = (v, max) => Math.min(Math.max(Math.round(v), 0), max);
  const x = cl(Math.min(x1, x2), width), y = cl(Math.min(y1, y2), height);
  return { x, y, w: cl(Math.max(x1, x2), width) - x, h: cl(Math.max(y1, y2), height) - y };
}

/** Boxes smaller than this would hide nothing and are usually stray clicks. */
export const MIN_BOX = 6;

/**
 * Pixel block size for a pixelated box. Coarse on purpose: small blocks can sometimes be reversed
 * for faces and text, so a box never has more than about 8 blocks across its shorter side.
 */
export function blockSize(w, h) {
  return Math.max(12, Math.ceil(Math.min(w, h) / 8));
}

/** File name for the clean copy. It never repeats the original name, which can identify a device or person. */
export function cleanName(type, date = new Date()) {
  const p = (n) => String(n).padStart(2, "0");
  const stamp = `${date.getFullYear()}${p(date.getMonth() + 1)}${p(date.getDate())}-${p(date.getHours())}${p(date.getMinutes())}`;
  return `clean-${stamp}.${type === "image/png" ? "png" : "jpg"}`;
}

const pick = (meta, keys) => keys.map((k) => [k, meta[k]]).filter(([, v]) => v !== undefined && v !== null && v !== "");

/**
 * Groups the metadata exifr found into what matters for protecting people.
 * Returns [{ id, title, risk, rows: [[label, value]] }], most sensitive first, plus the total field count.
 */
export function summarize(meta) {
  if (!meta || typeof meta !== "object") return { groups: [], total: 0 };
  const groups = [];
  const lat = meta.latitude ?? meta.GPSLatitude, lon = meta.longitude ?? meta.GPSLongitude;
  const place = [];
  if (typeof lat === "number" && typeof lon === "number") place.push(["Position", `${lat.toFixed(5)}, ${lon.toFixed(5)}`]);
  place.push(...pick(meta, ["GPSAltitude", "GPSImgDirection", "GPSDateStamp", "City", "State", "Country", "Location", "Sub-location"]));
  if (place.length) groups.push({ id: "place", title: "Where it was taken", risk: "high", rows: place });
  const device = pick(meta, ["Make", "Model", "BodySerialNumber", "SerialNumber", "InternalSerialNumber", "LensMake", "LensModel", "LensSerialNumber", "OwnerName", "CameraOwnerName"]);
  if (device.length) groups.push({ id: "device", title: "Which device took it", risk: "high", rows: device });
  const people = pick(meta, ["Artist", "Author", "Creator", "By-line", "Copyright", "Rights", "Credit", "XPAuthor", "Contact"]);
  if (people.length) groups.push({ id: "people", title: "Names", risk: "high", rows: people });
  const time = pick(meta, ["DateTimeOriginal", "CreateDate", "ModifyDate", "OffsetTime", "OffsetTimeOriginal"]);
  if (time.length) groups.push({ id: "time", title: "When it was taken or edited", risk: "medium", rows: time });
  const editing = pick(meta, ["Software", "CreatorTool", "HostComputer", "DocumentID", "OriginalDocumentID", "ImageUniqueID", "History"]);
  if (editing.length) groups.push({ id: "editing", title: "Software and file IDs", risk: "medium", rows: editing });
  const total = Object.keys(meta).length;
  return { groups, total };
}

/** Text for a value exifr returns: dates as ISO without milliseconds, arrays joined, objects as JSON. */
export function show(value) {
  if (value instanceof Date) return isNaN(value) ? "" : value.toISOString().slice(0, 19).replace("T", " ");
  if (Array.isArray(value)) return value.map(show).join(", ");
  if (value && typeof value === "object") return JSON.stringify(value);
  return String(value);
}

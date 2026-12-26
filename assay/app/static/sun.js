// Position of the sun and length of shadows. Method: NOAA solar calculator
// (after Jean Meeus, Astronomical Algorithms). Pure functions, no DOM.

const rad = Math.PI / 180;
const mod = (a, n) => ((a % n) + n) % n;

/** Azimuth (clockwise from true north) and elevation (with refraction), in degrees. */
export function sunPosition(date, lat, lon) {
  const jd = date.getTime() / 86400000 + 2440587.5;
  const T = (jd - 2451545) / 36525;
  const L0 = mod(280.46646 + T * (36000.76983 + T * 0.0003032), 360);
  const M = 357.52911 + T * (35999.05029 - 0.0001537 * T);
  const e = 0.016708634 - T * (0.000042037 + 0.0000001267 * T);
  const C = Math.sin(M * rad) * (1.914602 - T * (0.004817 + 0.000014 * T))
    + Math.sin(2 * M * rad) * (0.019993 - 0.000101 * T) + Math.sin(3 * M * rad) * 0.000289;
  const omega = 125.04 - 1934.136 * T;
  const lambda = L0 + C - 0.00569 - 0.00478 * Math.sin(omega * rad);
  const eps = 23 + (26 + (21.448 - T * (46.815 + T * (0.00059 - T * 0.001813))) / 60) / 60
    + 0.00256 * Math.cos(omega * rad);
  const decl = Math.asin(Math.sin(eps * rad) * Math.sin(lambda * rad));
  const y = Math.tan(eps / 2 * rad) ** 2;
  const eqTime = 4 / rad * (y * Math.sin(2 * L0 * rad) - 2 * e * Math.sin(M * rad)
    + 4 * e * y * Math.sin(M * rad) * Math.cos(2 * L0 * rad)
    - 0.5 * y * y * Math.sin(4 * L0 * rad) - 1.25 * e * e * Math.sin(2 * M * rad));

  const minutes = mod(date.getTime() / 60000, 1440);
  const hour = (mod(minutes + eqTime + 4 * lon, 1440) / 4 - 180) * rad;
  const phi = lat * rad;
  const sinEl = Math.sin(phi) * Math.sin(decl) + Math.cos(phi) * Math.cos(decl) * Math.cos(hour);
  const el = Math.asin(Math.max(-1, Math.min(1, sinEl))) / rad;
  const az = mod(Math.atan2(Math.sin(hour), Math.cos(hour) * Math.sin(phi) - Math.tan(decl) * Math.cos(phi)) / rad + 180, 360);
  return { azimuth: az, elevation: el + refraction(el) };
}

function refraction(el) {
  if (el > 85) return 0;
  const t = Math.tan(el * rad);
  let s;
  if (el > 5) s = 58.1 / t - 0.07 / t ** 3 + 0.000086 / t ** 5;
  else if (el > -0.575) s = 1735 + el * (-518.2 + el * (103.4 + el * (-12.79 + el * 0.711)));
  else s = -20.772 / t;
  return s / 3600;
}

/** Shadow length for an object of height 1, or null when the sun is down. */
export const shadowRatio = (elevation) => (elevation > 0 ? 1 / Math.tan(elevation * rad) : null);
export const angleBetween = (a, b) => Math.abs(mod(a - b + 180, 360) - 180);

export function parseCoords(text) {
  const m = /^\s*(-?\d+(?:\.\d+)?)\s*[,; ]\s*(-?\d+(?:\.\d+)?)\s*$/.exec(text);
  if (!m) return null;
  const lat = +m[1], lon = +m[2];
  return Math.abs(lat) <= 90 && Math.abs(lon) <= 180 ? { lat, lon } : null;
}

/** Offset from UTC in minutes. Accepts "+02:00" and names such as "Africa/Khartoum". Throws if unknown. */
export function zoneOffset(zone, date) {
  const m = /^(?:UTC|GMT)?\s*([+-])(\d{1,2})(?::?(\d\d))?$/i.exec(zone.trim());
  if (m) return (m[1] === "-" ? -1 : 1) * (+m[2] * 60 + +(m[3] || 0));
  const f = new Intl.DateTimeFormat("en-US", {
    timeZone: zone.trim(), hourCycle: "h23", year: "numeric", month: "numeric", day: "numeric",
    hour: "numeric", minute: "numeric", second: "numeric",
  });
  const p = Object.fromEntries(f.formatToParts(date).map((x) => [x.type, +x.value]));
  const local = Date.UTC(p.year, p.month - 1, p.day, p.hour, p.minute, p.second);
  return Math.round((local - Math.floor(date.getTime() / 1000) * 1000) / 60000);
}

export function localToDate(day, time, zone) {
  const naive = Date.parse(`${day}T${time}:00Z`);
  const guess = naive - zoneOffset(zone, new Date(naive)) * 60000;
  return new Date(naive - zoneOffset(zone, new Date(guess)) * 60000);
}

export function formatLocal(date, zone) {
  return new Date(date.getTime() + zoneOffset(zone, date) * 60000).toISOString().slice(11, 16);
}

/** One entry per minute of the local day. */
export function dayCurve(day, zone, lat, lon) {
  const next = new Date(Date.parse(`${day}T00:00:00Z`) + 86400000).toISOString().slice(0, 10);
  const start = localToDate(day, "00:00", zone).getTime();
  const end = localToDate(next, "00:00", zone).getTime();
  const out = [];
  for (let t = start; t < end; t += 60000) out.push({ date: new Date(t), ...sunPosition(new Date(t), lat, lon) });
  return out;
}

export const DIRECTION_TOLERANCE = 15;

/** Stretches of the day in which shadow length, and direction if given, fit the observation. */
export function findFits(curve, ratio, tolerance, direction = null) {
  const fits = [];
  let open = null;
  for (const p of curve) {
    const r = shadowRatio(p.elevation);
    const ok = r !== null && Math.abs(r - ratio) <= ratio * tolerance
      && (direction === null || angleBetween(p.azimuth + 180, direction) <= DIRECTION_TOLERANCE);
    if (ok) open ? (open.end = p.date) : (open = { start: p.date, end: p.date });
    else if (open) { fits.push(open); open = null; }
  }
  if (open) fits.push(open);
  return fits;
}

const POINTS = ["north", "north-east", "east", "south-east", "south", "south-west", "west", "north-west"];
export const compass = (deg) => POINTS[Math.round(mod(deg, 360) / 45) % 8];

/** Everything the page and the record show, from the raw inputs. Throws Error with a readable message. */
export function evaluate(input) {
  const place = parseCoords(input.coords);
  if (!place) throw new Error("Enter coordinates as latitude, longitude, for example 15.6036, 32.5265.");
  if (!/^\d{4}-\d\d-\d\d$/.test(input.date)) throw new Error("Enter a date.");
  const zone = input.zone.trim() || "UTC";
  try { zoneOffset(zone, new Date()); } catch { throw new Error("Unknown time zone. Use a name such as Africa/Khartoum or an offset such as +02:00."); }

  const curve = dayCurve(input.date, zone, place.lat, place.lon);
  const res = { ...place, date: input.date, zone, curve, claim: null, fits: null, ratio: null };
  if (input.time) {
    const date = localToDate(input.date, input.time, zone);
    const p = sunPosition(date, place.lat, place.lon);
    res.claim = { time: input.time, utc: date.toISOString(), date, ...p, ratio: shadowRatio(p.elevation), shadow: mod(p.azimuth + 180, 360) };
  }
  const h = parseFloat(input.height), l = parseFloat(input.length);
  if (h > 0 && l > 0) {
    const dir = input.dir === "" || input.dir == null ? null : parseFloat(input.dir);
    const tol = (parseFloat(input.tol) || 10) / 100;
    res.ratio = l / h;
    res.direction = dir;
    res.fits = findFits(curve, res.ratio, tol, dir).map((f) => ({ start: formatLocal(f.start, zone), end: formatLocal(f.end, zone), from: f.start, to: f.end }));
    if (res.claim) res.claim.fits = res.fits.some((f) => date_in(res.claim.date, f));
  }
  res.answer = answer(res);
  return res;
}
const date_in = (d, f) => d >= f.from && d <= f.to;

function answer(r) {
  const out = [];
  if (r.claim) {
    const c = r.claim;
    if (c.ratio === null) out.push(`At ${c.time} the sun was below the horizon, so it cast no shadows.`);
    else if (c.ratio > 20) out.push(`At ${c.time} the sun was just above the horizon, so shadows were very long and pointed ${compass(c.shadow)} (${Math.round(c.shadow)}°).`);
    else out.push(`At ${c.time} a 1 m post cast a shadow of ${c.ratio.toFixed(2)} m, pointing ${compass(c.shadow)} (${Math.round(c.shadow)}°).`);
  }
  if (r.fits) {
    const list = r.fits.map((f) => (f.start === f.end ? f.start : `${f.start} to ${f.end}`)).join(" and ");
    out.push(r.fits.length ? `Your measurement fits ${list}.` : "Your measurement fits no time on this day at this place.");
    if (r.claim) out.push(r.claim.fits ? "The claimed time is within that range." : r.fits.length ? "The claimed time is outside that range." : "");
  }
  if (!r.claim && !r.fits) out.push("Enter a claimed time, or a height and shadow length, to get an answer.");
  return out.filter(Boolean).join(" ");
}

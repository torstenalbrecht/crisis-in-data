import assert from "node:assert/strict";
import test from "node:test";
import { angleBetween, compass, dayCurve, evaluate, findFits, localToDate, parseCoords, shadowRatio, sunPosition } from "../app/static/sun.js";

const near = (a, b, tol, what) => assert.ok(Math.abs(a - b) <= tol, `${what}: ${a} instead of ${b}`);

// Reference values computed with PyEphem 4 (independent implementation), pressure 1010 hPa, 10 °C
const REFERENCE = [
  ["2024-03-20T12:00:00Z", 0, 0.5, 83.699, 88.665],
  ["2024-06-21T05:00:00Z", 15.6036, 32.5265, 70.495, 21.524],
  ["2024-12-21T11:00:00Z", 52.37, 9.73, 175.425, 14.134],
  ["2023-10-20T14:30:00Z", 31.5, 34.47, 253.632, 6.561],
  ["2025-02-10T08:15:00Z", -1.67, 29.22, 114.173, 57.292],
  ["2022-08-05T03:00:00Z", 16.87, 96.2, 83.718, 51.51],
  ["2024-01-15T20:45:00Z", -33.45, -70.66, 267.855, 37.466],
  ["2024-06-21T23:30:00Z", 69.65, 18.95, 10.049, 3.624],
  ["2025-09-01T15:10:00Z", 15.35, 44.2, 278.198, 0.886],
];
test("sun position agrees with PyEphem", () => {
  for (const [utc, lat, lon, az, el] of REFERENCE) {
    const p = sunPosition(new Date(utc), lat, lon);
    near(p.elevation, el, 0.05, `elevation ${utc} ${lat},${lon}`);
    near(angleBetween(p.azimuth, az), 0, 0.1, `azimuth ${utc} ${lat},${lon}`);
  }
});

test("local time and daylight saving", () => {
  assert.equal(localToDate("2024-07-01", "12:00", "Europe/Berlin").toISOString(), "2024-07-01T10:00:00.000Z");
  assert.equal(localToDate("2024-01-01", "12:00", "Europe/Berlin").toISOString(), "2024-01-01T11:00:00.000Z");
  assert.equal(localToDate("2024-01-01", "12:00", "+05:45").toISOString(), "2024-01-01T06:15:00.000Z");
  assert.equal(localToDate("2024-01-01", "12:00", "-03:30").toISOString(), "2024-01-01T15:30:00.000Z");
  assert.equal(dayCurve("2024-03-31", "Europe/Berlin", 52, 9).length, 23 * 60);
  assert.equal(dayCurve("2024-10-27", "Europe/Berlin", 52, 9).length, 25 * 60);
});

test("shadow length", () => {
  near(shadowRatio(45), 1, 1e-9, "45 degrees");
  assert.equal(shadowRatio(-1), null);
});

test("fits are found in the morning and afternoon, direction picks one", () => {
  const curve = dayCurve("2024-05-01", "Africa/Khartoum", 15.6036, 32.5265);
  assert.equal(findFits(curve, 1, .1).length, 2);
  assert.equal(findFits(curve, 1, .1, 270).length, 1); // shadow to the west: morning
  assert.equal(findFits(curve, 1, .1, 0).length, 0);
});

test("a measurement made from the computed shadow fits its own time", () => {
  const input = { coords: "15.6036, 32.5265", date: "2024-05-01", time: "09:30", zone: "Africa/Khartoum", height: "", length: "", tol: "10", dir: "" };
  const c = evaluate(input).claim;
  assert.equal(evaluate({ ...input, height: "2", length: String(2 * c.ratio), dir: String(c.shadow) }).claim.fits, true);
  assert.equal(evaluate({ ...input, time: "12:00", height: "2", length: String(2 * c.ratio) }).claim.fits, false);
});

test("night and polar night", () => {
  const base = { coords: "78.22, 15.65", date: "2024-12-21", time: "12:00", zone: "Arctic/Longyearbyen", tol: "10", dir: "" };
  const r = evaluate({ ...base, height: "1", length: "2" });
  assert.equal(r.fits.length, 0);
  assert.match(r.answer, /below the horizon/);
});

test("input errors", () => {
  assert.equal(parseCoords("95, 10"), null);
  assert.deepEqual(parseCoords("-1.5,29.2"), { lat: -1.5, lon: 29.2 });
  assert.throws(() => evaluate({ coords: "x", date: "2024-01-01", zone: "UTC" }), /coordinates/);
  assert.throws(() => evaluate({ coords: "1,1", date: "2024-01-01", zone: "Mars/Base" }), /time zone/);
  assert.equal(compass(359), "north");
});

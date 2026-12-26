import assert from "node:assert/strict";
import test from "node:test";
import { buildRecord, loadCase, newCase, publicUrl } from "../app/static/case.js";

const meta = { tool: "Assay", version: "0", now: "2026-01-01 00:00 UTC" };
const evil = `"><img src=x onerror=alert(1)><script>`;

test("a saved case survives a round trip", () => {
  const c = newCase();
  c.title = "Bridge"; c.checks.place = { state: "supported", note: "tower" }; c.searches.tineye.result = "older"; c.sun.coords = "1, 2";
  c.file = { name: "a.mp4", kind: "video", type: "MP4", size: 5, sha256: "ab", analysed: "now", media: { width: 2, height: 1 }, gps: {}, capture_time: null, metadata: [], observations: [], preview: null, thumbnail: null, frames: [{ t: 1.5, source: "scene", data: "data:image/jpeg;base64,AAAA", sha256: "cd", keep: true }] };
  const d = loadCase(JSON.parse(JSON.stringify(c)));
  assert.equal(d.title, "Bridge");
  assert.deepEqual(d.checks.place, c.checks.place);
  assert.equal(d.searches.tineye.result, "older");
  assert.equal(d.file.frames[0].keep, true);
  assert.match(buildRecord(d, null, meta), /0:01\.50/);
});

test("content cannot inject markup into the record", () => {
  const c = newCase();
  c.title = c.claim = c.source = c.imageUrl = c.checks.place.note = c.searches.bing.note = evil;
  c.file = { name: evil, type: evil, size: 1, sha256: evil, analysed: evil, media: {}, gps: {}, metadata: [{ group: evil, tag: evil, value: evil }], observations: [{ title: evil, text: evil }], frames: [], preview: null, thumbnail: null };
  const html = buildRecord(c, null, meta);
  assert.ok(!html.includes("<img src=x") && !html.includes("<script"));
});

test("hostile saved files are reduced to known values", () => {
  const raw = { ...newCase(), checks: { place: { state: "constructor", note: { a: 1 } } }, searches: { bing: { result: "toString" } } };
  raw.file = { preview: { data: "https://evil.example/x.png" }, frames: [{ data: `data:image/jpeg;base64,AA" onerror="x`, t: 1 }], metadata: "no", gps: { lat: evil, lon: 1 } };
  const c = loadCase(raw);
  assert.equal(c.checks.place.state, "open");
  assert.equal(c.searches.bing.result, "");
  assert.equal(c.file.preview, null);
  assert.deepEqual(c.file.frames, []);
  assert.deepEqual(c.file.gps, {});
  assert.throws(() => loadCase({ hello: 1 }), /not a saved record/);
  assert.throws(() => loadCase(null), /not a saved record/);
});

test("only web addresses become links", () => {
  assert.equal(publicUrl("javascript:alert(1)"), null);
  assert.equal(publicUrl("https://example.org/a b"), "https://example.org/a%20b");
});

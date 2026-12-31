import { test } from "node:test";
import assert from "node:assert/strict";
import { fitArea, normRect, blockSize, cleanName, summarize, show, MAX_PIXELS } from "../../app/static/redact-core.mjs";

test("large pictures are scaled below the canvas limit, small ones are left alone", () => {
  assert.deepEqual(fitArea(4000, 3000), { width: 4000, height: 3000, scaled: false });
  const big = fitArea(8064, 6048);                       // 48 MP phone camera
  assert.ok(big.scaled && big.width * big.height <= MAX_PIXELS);
  assert.ok(Math.abs(big.width / big.height - 8064 / 6048) < 0.01);
});

test("boxes are normalised and clamped to the picture", () => {
  assert.deepEqual(normRect(50, 40, 10, 10, 100, 100), { x: 10, y: 10, w: 40, h: 30 });
  assert.deepEqual(normRect(-20, 90, 30, 150, 100, 100), { x: 0, y: 90, w: 30, h: 10 });
});

test("pixel blocks stay coarse", () => {
  assert.equal(blockSize(40, 40), 12);                    // never finer than 12 px
  assert.ok(400 / blockSize(800, 400) <= 8);              // at most about 8 blocks across
});

test("the clean file name never repeats the original", () => {
  const d = new Date(2026, 11, 28, 9, 5);
  assert.equal(cleanName("image/jpeg", d), "clean-20261228-0905.jpg");
  assert.equal(cleanName("image/png", d), "clean-20261228-0905.png");
});

test("metadata is grouped by what can identify someone", () => {
  const { groups, total } = summarize({
    latitude: 15.60361, longitude: 32.52652, Make: "Apple", Model: "iPhone 15", BodySerialNumber: "X1",
    Artist: "Jane", DateTimeOriginal: new Date("2026-12-01T10:00:00Z"), Software: "17.1", ExposureTime: 0.01,
  });
  assert.deepEqual(groups.map((g) => g.id), ["place", "device", "people", "time", "editing"]);
  assert.equal(groups[0].rows[0][1], "15.60361, 32.52652");
  assert.equal(total, 9);
  assert.deepEqual(summarize(undefined), { groups: [], total: 0 });
  assert.equal(show(new Date("2026-12-01T10:00:00Z")), "2026-12-01 10:00:00");
});

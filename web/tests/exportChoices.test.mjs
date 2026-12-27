// What the export dialog starts with, brings along and remembers. Run: npm test
import assert from "node:assert/strict";
import { after, before, beforeEach, test } from "node:test";
import { createServer } from "vite";

const store = new Map();
globalThis.localStorage = { getItem: (k) => store.get(k) ?? null, setItem: (k, v) => void store.set(k, v), removeItem: (k) => void store.delete(k) };
globalThis.location ??= new URL("http://127.0.0.1:47613/");

let vite, x;
before(async () => {
  vite = await createServer({ configFile: false, logLevel: "error", appType: "custom", server: { middlewareMode: true, ws: false, watch: null }, optimizeDeps: { noDiscovery: true } });
  x = await vite.ssrLoadModule("/src/exportChoices.ts");
});
after(() => vite.close());
beforeEach(() => store.clear());

const format = (name, ...settings) => ({ name, label: name, detail: "", available: true, presets: {}, settings: settings.map((s) => ({ name: s, type: "str", default: "", optional: true })) });
const purpose = (name, ...formats) => ({ name, label: name, detail: "", options: { formats } });
const catalog = { formats: [format("pdf"), format("evidence", "reference")], purposes: [purpose("keep", "pdf"), purpose("spreadsheet", "pdf"), purpose("court", "pdf", "evidence"), purpose("ediscovery", "pdf", "evidence")] };
const refer = (c, value) => x.withSetting(catalog, c, "evidence", "reference", value);
const reference = (c) => x.settingValue(catalog, c, "evidence", "reference");
const DATES = { start: "2024-03-01", end: "" };

test("case details come along from and to every purpose that asks for them", () => {
  const memory = new x.PurposeMemory();
  const keep = refer({ ...x.recall(catalog, "keep"), formats: ["pdf", "evidence"] }, "24-1");
  const court = memory.switch(catalog, keep, "court");
  assert.equal(reference(court), "24-1");
  const table = memory.switch(catalog, refer(court, "24-2"), "spreadsheet"); // doesn't ask, and loses nothing
  assert.deepEqual(table.settings, {});
  assert.equal(reference(memory.switch(catalog, table, "keep")), "24-2");
});

test("a detail that was cleared stays cleared", () => {
  const memory = new x.PurposeMemory();
  const other = memory.switch(catalog, refer(x.recall(catalog, "court"), "24-1"), "ediscovery");
  assert.equal(reference(memory.switch(catalog, refer(other, ""), "court")), "");
});

test("a search that finds nothing still limits the export", () => {
  assert.equal(x.searchToSave("zebra", { total: 0, search: "zebra" }, false), "zebra");
  assert.equal(x.searchToSave("alex", { total: 0, search: "alex" }, true), ""); // only the name of a conversation
  assert.equal(x.searchToSave("din", { total: 3, search: "din*" }, true), "din*");
  assert.equal(x.searchToSave("din", null, true), "din"); // not answered yet
  assert.equal(x.searchToSave("", { total: 9 }, false), "");
});

test("dates from the library are days of the time zone that they were looked up in", () => {
  x.remember({ ...x.recall(catalog, "court"), time_zone: "Asia/Tokyo" });
  x.remember({ ...x.recall(catalog, "keep"), time_zone: "Asia/Tokyo" });
  assert.equal(x.recallFor(catalog, x.NO_FILTER).time_zone, "Asia/Tokyo");
  const start = x.recallFor(catalog, DATES);
  assert.equal(start.time_zone, null);
  assert.equal(new x.PurposeMemory(DATES).switch(catalog, start, "court").time_zone, null);
  assert.equal(new x.PurposeMemory().switch(catalog, start, "court").time_zone, "Asia/Tokyo");
  x.remember(start, undefined, DATES); // it was only put aside
  assert.equal(x.recall(catalog, "keep").time_zone, "Asia/Tokyo");
  x.remember({ ...start, time_zone: "UTC" }, undefined, DATES); // somebody chose this one
  assert.equal(x.recall(catalog, "keep").time_zone, "UTC");
  x.remember(start); // and here this computer's
  assert.equal(x.recall(catalog, "keep").time_zone, null);
});

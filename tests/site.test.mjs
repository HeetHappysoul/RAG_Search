// The parts of the results page that don't need a browser: node --test tests/site.test.mjs
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { EMPTY, address, cell, csv, periodOrder, pick, readAddress, scale, stories } from "../site/data.js";

const documents = {
  "acme/q1": { kind: "call", period: "Q1 FY26", date: "2025-08-01", url: "https://example.com/q1.pdf" },
  "acme/q2": { kind: "call", period: "Q2 FY26", date: "2025-11-01", url: "https://example.com/q2.pdf" },
  "acme/r": { kind: "results", period: "FY26", date: "2026-05-01", url: "https://example.com/r.pdf" },
};
const promise = (document, changes = {}) => ({
  metric: "Revenue growth", due: "FY26", low: 20, high: 25, value: -4.8, promised: "20% to 25%", basis: "", reported: "-4.8%",
  verdict: "missed", reason: "Too low.",
  promise: { document, page: 3, speaker: "A Person", quote: 'we expect "20% to 25%", easily' },
  result: { document: "acme/r", page: 9, quote: "Revenue 11,948" }, ...changes,
});
const company = { slug: "acme", name: "Acme", sector: "Tools", documents, promises: [promise("acme/q2", { verdict: "cant_tell" }), promise("acme/q1")] };
const [story] = stories([company]);

test("the same promise on two calls is one story, oldest first", () => {
  assert.equal(stories([company]).length, 1);
  assert.deepEqual(story.promises.map((p) => p.promise.document), ["acme/q1", "acme/q2"]);
  assert.equal(story.verdict, "missed");
  assert.equal(story.shown, story.promises[0]); // Not the later call, which has another verdict.
});

test("search and filters work together", () => {
  assert.equal(pick([story], { ...EMPTY, q: "acme easily" }).length, 1);
  assert.equal(pick([story], { ...EMPTY, q: "acme nothing" }).length, 0);
  assert.equal(pick([story], { ...EMPTY, verdict: "cant_tell" }).length, 1);
  assert.equal(pick([story], { ...EMPTY, verdict: "kept" }).length, 0);
  assert.equal(pick([story], { ...EMPTY, sort: "constructor" }).length, 1);
});

test("an address can be shared and read back, and old links still work", () => {
  const filters = { ...EMPTY, q: "50% & more", verdict: "kept" };
  assert.deepEqual(readAddress(address(filters, "acme.x.fy26")), { page: "", filters, open: "acme.x.fy26" });
  assert.equal(readAddress("#acme", [company]).filters.company, "acme");
  assert.equal(readAddress("#tested").page, "accuracy");
  assert.equal(readAddress("#%E0%A4%A").page, ""); // A cut-off link must not break the page.
  assert.equal(readAddress("#/?verdict=<b>").filters.verdict, "");
});

test("a spreadsheet can't run a cell as a formula", () => {
  assert.equal(cell("=1+1"), "'=1+1");
  assert.equal(cell("-cmd"), "'-cmd");
  assert.equal(cell("-4.8%"), "-4.8%");
  assert.equal(cell('a "b", c'), '"a ""b"", c"');
  assert.equal(csv([story]).trim().split("\r\n").length, 3);
});

test("the chart keeps everything on the line", () => {
  const s = scale(story);
  assert.ok(s.value > 0 && s.value < s.zero && s.zero < s.rows[0].from && s.rows[0].to < 100);
  const open = stories([{ ...company, promises: [promise("acme/q1", { high: null, value: null, result: null })] }])[0];
  assert.deepEqual([scale(open).rows[0].to, scale(open).rows[0].openRight, scale(open).value], [100, true, null]);
});

test("periods are in time order", () => {
  assert.deepEqual(["FY27", "FY26", "Q1 FY26", "H1 FY26", "Q4 FY26"].sort((a, b) => periodOrder(a) - periodOrder(b)), ["Q1 FY26", "H1 FY26", "Q4 FY26", "FY26", "FY27"]);
});

test("the published data has what the page needs", () => {
  const data = JSON.parse(readFileSync(new URL("../site/data.json", import.meta.url), "utf8"));
  const all = stories(data.companies);
  assert.ok(all.length > 0 && data.tests.length > 0);
  assert.equal(new Set(all.map((s) => s.id)).size, all.length);
  for (const s of all) for (const p of s.promises) {
    assert.ok(s.company.documents[p.promise.document].url.startsWith("https://"), s.id);
    assert.ok(p.verdict !== "missed" || (p.result && p.reason), `${s.id} is called missed without proof`);
  }
});

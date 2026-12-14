// Uses the same local linkedom setup as anonymous_browser.cjs --dom.
const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { join } = require("node:path");
const test = require("node:test");
const { runInNewContext } = require("node:vm");
const { parseHTML } = require("linkedom");

const site = join(__dirname, "../../site");
const script = readFileSync(join(site, "stats.js"), "utf8");

function load(markup, instant, fetch) {
  const { document } = parseHTML(`<html><head></head><body>${markup}</body></html>`);
  const window = {};
  class FixedDate extends Date {
    constructor() { super(instant); }
  }
  runInNewContext(script, { window, document, fetch, Date: FixedDate });
  return document;
}

test("promos expire before stats arrive and stay hidden if the request fails", async () => {
  const doc = load(`
    <div class="promos" id="expired">
      <aside data-end="2026-12-13">Past</aside><span hidden>Hidden</span>
    </div>
    <div class="promos" id="mixed">
      <div><span data-end="2026-12-13">Past</span></div>
      <a data-end="2026-12-14">Today</a>
      <a data-end="2026-12-15">Future</a>
    </div>
    <a class="hackhero" data-end="2026-12-13">Standalone</a>
    <aside data-end="2026-12-13">Unrelated</aside>
  `, "2026-12-13T16:00:00Z", async () => { throw new Error("offline"); });
  const hidden = selector => doc.querySelector(selector).style.display === "none";
  assert.ok(hidden("#expired aside"));
  assert.ok(hidden("#expired"));
  assert.ok(hidden("#mixed span"));
  assert.ok(hidden("a.hackhero"));
  assert.ok(!hidden("body > aside"));
  assert.ok(!hidden("#mixed"));
  assert.ok(!hidden("#mixed a:first-of-type"));
  assert.ok(!hidden("#mixed a:last-of-type"));
  await new Promise(setImmediate);
  assert.ok(hidden("#expired"));
});

test("legacy CHTF runs through November 28 in Shanghai with stats loaded", async () => {
  const markup = '<div class="promos"><a class="hackhero chtfhero">CHTF</a></div>';
  const fetch = async () => ({ json: () => ({ lists: {} }) });
  const before = load(markup, "2026-11-28T15:59:59Z", fetch);
  const after = load(markup, "2026-11-28T16:00:00Z", fetch);
  await new Promise(setImmediate);
  assert.match(before.querySelector("a").textContent, /1529/);
  assert.notEqual(before.querySelector(".promos").style.display, "none");
  assert.equal(after.querySelector("a").style.display, "none");
  assert.equal(after.querySelector(".promos").style.display, "none");
});

for (const page of ["szevents", "hkevents"]) {
  test(`${page} keeps the evergreen hackathon list and renders its count`, async () => {
    const html = readFileSync(join(site, "_src/pages", page, "index.html"), "utf8");
    const { document } = parseHTML(html);
    const promos = document.querySelector(".promos").outerHTML;
    const stats = { lists: { hackathons: { total: 42 } } };
    const doc = load(promos, "2030-01-01T00:00:00Z", async () => ({ json: () => stats }));
    await new Promise(setImmediate);
    const card = doc.querySelector('a.hackhero[data-end="evergreen"]');
    assert.notEqual(doc.querySelector(".promos").style.display, "none");
    assert.notEqual(card.style.display, "none");
    assert.equal(card.querySelector(".hn").textContent, "42");
  });
}

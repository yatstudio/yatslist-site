// Guard for the shared site shell (/shell.js): every wired page must load it and must not carry
// its own copy of the topbar language select. Run: node tools/check-shell.mjs  (exit 1 on failure)
// --data: also fail when generated data is stale: /<city_id>/events.json slices vs. events.json, /all/ + /categories/ +
// /categories.json vs. the source files (tools/build_views.mjs), and events.json still
// holding events that belong in events-archive.json. Run by the stats workflow after it rebuilds; not by the shell
// workflow, because the daily writer's commits (events.json + e/*.html) are stale by design until the stats bot runs.
import { readFileSync, existsSync } from "node:fs";
import { execFileSync } from "node:child_process";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");

// Pages whose topbar comes from /shell.js. Add a page here when you wire it.
const PAGES = [
  "szevents/index.html",
  "hkevents/index.html",
  "hackathons/index.html",
  "topics/index.html",
  "makerfaire/index.html",
  "chtf/index.html",
  "tglist/index.html",
  "mushenzhen/index.html",
  "xlist/index.html",
  "talks/index.html",
  "talks/tw/index.html",
  "talks/en/index.html",
  "talks/ja/index.html",
  "talks/ko/index.html",
  "talks/hi/index.html",
  "talks/ru/index.html",
  "vps/index.html",
  "btc/index.html",
  "quant/index.html",
  "altruists/index.html",
  "nomadlist/index.html",
  "szu/index.html",
  "yangmao/index.html",
  "policy/index.html",
  "problems/index.html",
  "agentic-access/index.html",
  "skills/index.html",
  "status/index.html",
  "about/index.html",
  "subscribe/index.html",
  "submit/index.html",
];

const errors = [];
if (!existsSync(join(ROOT, "shell.js"))) errors.push("shell.js: missing");
for (const p of PAGES) {
  const f = join(ROOT, p);
  if (!existsSync(f)) { errors.push(`${p}: file missing`); continue; }
  const html = readFileSync(f, "utf8");
  if (!html.includes('src="/shell.js')) errors.push(`${p}: does not load /shell.js`);
  if (!html.includes('id="yl-topbar"')) errors.push(`${p}: missing the <div id="yl-topbar"> placeholder`);
  if (/id=["']langsel["']/.test(html)) errors.push(`${p}: still has its own id="langsel" markup`);
  if (/<div class="topbar[ "]/.test(html)) errors.push(`${p}: still has its own <div class="topbar"> markup`);
}

// City pages: besides the shell, they must keep the 深圳|香港 switch, /city.js and the shell language wiring.
// These lines were lost once when someone overwrote szevents/index.html with a stale copy (6893a56).
const CITY_PAGES = { "szevents/index.html": "sz", "hkevents/index.html": "hk" };
for (const [p, city] of Object.entries(CITY_PAGES)) {
  const f = join(ROOT, p);
  if (!existsSync(f)) continue;
  const html = readFileSync(f, "utf8");
  if (!html.includes("<!-- DO NOT REMOVE: shared topbar (shell.js) + city switch.")) errors.push(`${p}: missing the "DO NOT REMOVE" comment above <div id="yl-topbar">`);
  if (!html.includes(`id="cityswitch" data-page-city="${city}"`)) errors.push(`${p}: missing the 深圳|香港 <nav class="cityswitch" id="cityswitch" data-page-city="${city}">`);
  // .cityswitch CSS: inline in the page, or in the shared /events.css loaded with <link> in <head> (render-blocking, no flash)
  const sharedCss = join(ROOT, "events.css");
  const cssOk = html.includes(".cityswitch{") ||
    (/<link[^>]+href="\/events\.css[?"]/.test(html) && existsSync(sharedCss) && readFileSync(sharedCss, "utf8").includes(".cityswitch{"));
  if (!cssOk) errors.push(`${p}: missing the .cityswitch CSS (inline or via <link href="/events.css">)`);
  if (!html.includes('src="/city.js')) errors.push(`${p}: does not load /city.js`);
  if (!html.includes("if(window.YL)LANG=YL.lang")) errors.push(`${p}: missing "if(window.YL)LANG=YL.lang" (language comes from /shell.js)`);
}

// Old city URLs that are now redirect stubs: must redirect (keeping ?query and #hash) and point canonical at the new page
const REDIRECTS = { "hk/index.html": "/hkevents/" };
for (const [p, to] of Object.entries(REDIRECTS)) {
  const f = join(ROOT, p);
  if (!existsSync(f)) { errors.push(`${p}: redirect stub missing`); continue; }
  const html = readFileSync(f, "utf8");
  if (!html.includes(`location.replace('${to}' + location.search + location.hash)`)) errors.push(`${p}: does not redirect to ${to} (with search + hash)`);
  if (!html.includes(`<link rel="canonical" href="https://yatslist.com${to}">`)) errors.push(`${p}: canonical is not https://yatslist.com${to}`);
  if (html.includes("shell.js")) errors.push(`${p}: redirect stub should not load the shell`);
}

if (process.argv.includes("--data")) {
  const run = (script, args, msg) => {
    try { execFileSync(process.execPath, [join(ROOT, "tools", script), ...args], { stdio: "pipe" }); }
    catch (e) { errors.push(msg + ": " + String(e.stderr || e.message).trim()); }
  };
  run("build_slices.mjs", ["--check"], "city slices stale");
  run("build_views.mjs", ["--check"], "/all and /categories views stale");
  run("archive_events.mjs", ["--check"], "events.json not archived");
}

if (errors.length) {
  console.error("check-shell: " + errors.length + " problem(s)\n  " + errors.join("\n  "));
  process.exit(1);
}
console.log(`check-shell: ${PAGES.length} pages use /shell.js; ${Object.keys(REDIRECTS).length} redirect stub(s) ok`);

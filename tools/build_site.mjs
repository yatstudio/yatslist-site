// Build protected pages from their templates.
//
// The page templates live in _src/pages/<path>/index.html. This script writes each one to <path>/index.html.
// The deploy workflow runs it before publishing, so a page that an automated job overwrote in the repo
// (for example a stale copy of hkevents/index.html committed with a data update) is replaced by the
// template version and never reaches the site.
//
// Run:  node tools/build_site.mjs           write the pages
//       node tools/build_site.mjs --check   exit 1 if any page differs from its template (no writes)
//
// Edit pages in _src/pages/ (Jekyll skips "_" folders, so templates are not published), never in the generated copies.
import { readFileSync, writeFileSync, existsSync, readdirSync, statSync, mkdirSync } from "node:fs";
import { dirname, join, relative } from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");
const SRC = join(ROOT, "_src", "pages");
const CHECK = process.argv.includes("--check");
const MARK = (src) => `<!-- GENERATED from ${src} by tools/build_site.mjs. Edit the template, not this file. -->`;

function walk(dir) {
  return readdirSync(dir).flatMap((name) => {
    const p = join(dir, name);
    return statSync(p).isDirectory() ? walk(p) : [p];
  });
}

// Put the marker right after the <html> tag so it never precedes the doctype.
function render(html, src) {
  const i = html.search(/<html[^>]*>/i);
  if (i < 0) throw new Error(`${src}: no <html> tag`);
  const end = html.indexOf(">", i) + 1;
  return html.slice(0, end) + "\n" + MARK(src) + html.slice(end);
}

// Data inlined into templates at build time, so the published page stays static.
// __TOPICS_JSON__ (topics page) <- /topics.json, which the data repo's maintainer edits to add a topic.
function topicsJson() {
  const f = join(ROOT, "topics.json");
  if (!existsSync(f)) throw new Error("topics.json: missing (the topics page is built from it)");
  const list = JSON.parse(readFileSync(f, "utf8"));
  if (!Array.isArray(list)) throw new Error("topics.json: must be a JSON array");
  list.forEach((t, i) => {
    for (const k of ["url", "start", "end", "title"]) if (!t || !t[k]) throw new Error(`topics.json[${i}]: missing "${k}"`);
  });
  // "</" inside a string would end the inline <script>; JSON allows escaping it
  return JSON.stringify(list, null, 2).replace(/<\//g, "<\\/");
}

function fill(html) {
  return html.includes("__TOPICS_JSON__") ? html.replace("__TOPICS_JSON__", () => topicsJson()) : html;
}

const changed = [];
for (const file of walk(SRC).filter((f) => f.endsWith(".html"))) {
  const src = relative(ROOT, file);
  const out = relative(SRC, file);
  const want = render(fill(readFileSync(file, "utf8")), src);
  const dest = join(ROOT, out);
  const have = existsSync(dest) ? readFileSync(dest, "utf8") : null;
  if (have === want) continue;
  changed.push(out);
  if (!CHECK) {
    mkdirSync(dirname(dest), { recursive: true });
    writeFileSync(dest, want);
  }
}

for (const out of changed) {
  const msg = CHECK ? `${out} differs from its template in _src/pages/` : `${out} rebuilt from _src/pages/${out}`;
  // GitHub Actions shows ::warning lines as annotations on the run, so an overwrite is visible.
  console.log(process.env.GITHUB_ACTIONS ? `::warning file=${out}::${msg}` : msg);
}
console.log(`build_site: ${changed.length} page(s) ${CHECK ? "out of date" : "written"}`);
if (CHECK && changed.length) process.exit(1);

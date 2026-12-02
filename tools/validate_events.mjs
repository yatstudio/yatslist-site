// 校验每个源文件（tools/cities.mjs 的 listSources）里的活动，city_id 按 normalize_city 的规则推导后再查。
// 硬错误（exit 1，deploy 不发布）：缺 id / title / url / city_id、同一文件内 id 重复、url 不是 http(s)、start 无法解析。
// 其余（缺 categories / format / source、未知 city_id / categories / format、end 无法解析或早于 start、
// 跨文件 id 重复 等）只是警告。用法：node tools/validate_events.mjs [--quiet]（--quiet 不逐条列警告）
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { ROOT, loadCities, cityIdOf, listSources, sourceCityOf } from "./cities.mjs";

const QUIET = process.argv.includes("--quiet");
const cities = loadCities();
const cityIds = new Set(cities.map((c) => c.id));
const idOf = cityIdOf(cities);
const schema = JSON.parse(readFileSync(join(ROOT, "events.schema.json"), "utf8"));
const item = schema.properties.events.items.properties;
const patterns = Object.keys(schema.properties.events.items.patternProperties || {}).map((p) => new RegExp(p));
const known = (k) => k in item || patterns.some((re) => re.test(k));
const CATS = new Set(item.categories.items.enum);
const FORMATS = new Set(item.format.enum);

const errors = [], warnings = [];
const owner = new Map(); // id -> first file
let total = 0;
for (const src of listSources()) {
  let d;
  try { d = JSON.parse(readFileSync(join(ROOT, src.file), "utf8")); }
  catch (e) { if (e.code === "ENOENT" && src.file === "hkevents.json") continue; errors.push(`${src.file}: unreadable (${e.message})`); continue; }
  if (!Array.isArray(d.events)) { errors.push(`${src.file}: no events array`); continue; }
  if (!d.updated_at || Number.isNaN(Date.parse(d.updated_at))) warnings.push(`${src.file}: updated_at missing or unparseable`);
  const cid = sourceCityOf(src, idOf);
  const seen = new Set();
  d.events.forEach((e, i) => {
    total++;
    const at = `${src.file} #${i}${e && e.id ? ` (${e.id})` : ""}`;
    if (!e || typeof e !== "object" || Array.isArray(e)) { errors.push(`${at}: not an object`); return; }
    const err = (m) => errors.push(`${at}: ${m}`), warn = (m) => warnings.push(`${at}: ${m}`);
    if (!e.id || typeof e.id !== "string") err("missing id");
    else {
      if (seen.has(e.id)) err(`duplicate id ${e.id} in ${src.file}`);
      seen.add(e.id);
      if (!/^[0-9a-z]{6}$/.test(e.id)) warn(`id ${e.id} is not 6 base36 chars`);
      if (owner.has(e.id) && owner.get(e.id) !== src.file) warn(`id also in ${owner.get(e.id)} (that one wins in /all/)`);
      else owner.set(e.id, src.file);
    }
    if (!e.title || typeof e.title !== "string" || !e.title.trim()) err("missing title");
    if (!e.url || typeof e.url !== "string") err("missing url");
    else if (!/^https?:\/\/[^\s/]+/i.test(e.url)) err(`bad url scheme: ${e.url.slice(0, 60)}`);
    const city = cid(e);
    if (!city) err(`no city_id (city "${e.city || ""}" matches no entry in cities.json)`);
    else if (!cityIds.has(city)) warn(`city_id ${city} is not in cities.json`);
    if (e.city_id && city && e.city_id !== city) warn(`city_id ${e.city_id} differs from derived ${city} (run tools/normalize_city.mjs)`);
    if (e.start != null && (typeof e.start !== "string" || Number.isNaN(Date.parse(e.start)))) err(`unparseable start: ${String(e.start).slice(0, 40)}`);
    if (e.end != null && (typeof e.end !== "string" || Number.isNaN(Date.parse(e.end)))) warn(`unparseable end: ${String(e.end).slice(0, 40)}`);
    else if (e.end && e.start && Date.parse(e.end) < Date.parse(e.start)) warn("end is before start");
    if (!Array.isArray(e.categories) || !e.categories.length) warn("no categories");
    else for (const c of e.categories) if (!CATS.has(c)) warn(`unknown category ${c}`);
    if (!e.format) warn("no format"); else if (!FORMATS.has(e.format)) warn(`unknown format ${e.format}`);
    if (!e.source) warn("no source");
    for (const k of Object.keys(e)) if (!known(k)) warn(`field ${k} is not in events.schema.json`);
  });
}

if (warnings.length && !QUIET) console.warn(warnings.map((w) => "warning: " + w).join("\n"));
if (errors.length) {
  console.error(errors.map((e) => "error: " + e).join("\n"));
  console.error(`validate_events: ${errors.length} error(s), ${warnings.length} warning(s) in ${total} event(s)`);
  process.exit(1);
}
console.log(`validate_events: ok, ${total} event(s) in ${listSources().map((s) => s.file).join(", ")}; ${warnings.length} warning(s)`);

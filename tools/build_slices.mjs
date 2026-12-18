// 生成各城市的数据切片：
//   1. 新规范切片 /events/city/<city_id>.json：cities.json 里每个城市各一份（含该城活动 + 匹配该城的黑客松，保留完整 7 语字段）。
//   2. 老兼容切片 /<city_id>/events.json：cities.json 里 "slice": true 的城市各一份（sz、hk），含 /<city_id>/feed.xml 与 /<city_id>/events.ics。
// 用法：node tools/build_slices.mjs          生成
//       node tools/build_slices.mjs --check  只检查切片是否与生成结果一致（CI 用，不一致 exit 1）
import { existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { ROOT, loadCities, cityIdOf, citySlice, loadCityBase, listSources, loadHackathonsNormalized } from "./cities.mjs";
import { publicEvents, buildRss, buildIcs } from "./feeds.mjs";

const CHECK = process.argv.includes("--check");
const cities = loadCities();
const idOf = cityIdOf(cities);
const masterFile = listSources()[0].file;
const data = JSON.parse(readFileSync(join(ROOT, masterFile), "utf8"));
const hackNorm = loadHackathonsNormalized(idOf);

const stale = [];
const done = [];
function put(rel, text) {
  const file = join(ROOT, rel);
  const cur = existsSync(file) ? readFileSync(file, "utf8") : null;
  if (cur === text) return false;
  if (CHECK) { stale.push(rel); return false; }
  mkdirSync(join(file, ".."), { recursive: true });
  writeFileSync(file, text);
  return true;
}

for (const c of cities) {
  if (!/^[a-z]+$/.test(c.id)) throw new Error(`build_slices: bad city id ${c.id}`);
  const base = loadCityBase(c);
  // New unified city slice: events/city/<city_id>.json (includes city hackathons, full 7-language fields)
  const fullSlice = citySlice(c, data, idOf, base, hackNorm.events);
  const wNew = put(`events/city/${c.id}.json`, JSON.stringify(fullSlice, null, 1) + "\n");
  // Web first-paint slice: upcoming/ongoing/no-date only, minified, no duplicate link.
  // List pages render from this, then merge the full slice + archive in background.
  const _t0 = Math.floor((Date.now() + 8*3600e3) / 864e5) * 864e5 - 8*3600e3;
  const webEvents = fullSlice.events.filter(e => { const ref = e.end || e.start; return !ref || Date.parse(ref) >= _t0; })
    .map(e => { const { link, ...rest } = e; return rest; });
  put(`events/city/${c.id}-web.json`, JSON.stringify({ ...fullSlice, events: webEvents }));
  let note = `${c.id}=${fullSlice.events.length}`;

  // Legacy slice + per-city RSS/ICS feeds: /<city_id>/events.json, /<city_id>/feed.xml, /<city_id>/events.ics
  if (c.slice) {
    const legacySlice = citySlice(c, data, idOf, base);
    const wOld = put(`${c.id}/events.json`, JSON.stringify(legacySlice, null, 1) + "\n");
    if (base) {
      const s = legacySlice.stats;
      note += ` (base ${s.base} + ${masterFile} ${s.master - s.overlap})`;
    }
    const pub = publicEvents(fullSlice);
    const label = c.name_en || c.name;
    const wRss = put(`${c.id}/feed.xml`, buildRss(fullSlice, pub, {
      title: `Yat's List ${c.name}活动清单`,
      link: c.page_url || "https://yatslist.com/",
      description: `${c.name}活动清单（${label}），每天更新`,
    }));
    const wIcs = put(`${c.id}/events.ics`, buildIcs(fullSlice, pub, { prodid: `-//yatslist//${c.id}//CN` }));
    if (wNew || wOld || wRss || wIcs) note += " written";
  } else if (wNew) {
    note += " written";
  }
  done.push(note);
}

if (CHECK && stale.length) {
  console.error(`check-slices: stale ${stale.join(", ")}. Run: node tools/build_slices.mjs`);
  process.exit(1);
}
console.log(`${CHECK ? "check-slices: up to date" : "build_slices"}: ${done.join("; ")}`);

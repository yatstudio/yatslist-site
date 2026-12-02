// 给每个源文件（tools/cities.mjs 的 listSources：events.json、hkevents.json、data/events/<city_id>.json）的每条活动补 city_id，
// 并把繁体写进简体 district 的已知条目统一成简体（district_tw 保持繁体）。
//   events.json：city_id 由 city 推导（见 /cities.json）；hkevents.json 一律 hk；data/events/<id>.json 一律 <id>。
// city_id 放在 city 前面（没有 city 键则追加在末尾）。幂等：数据已规范时不写文件。用法：node tools/normalize_city.mjs
import { readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { ROOT, loadCities, cityIdOf, listSources, sourceCityOf, withCityId } from "./cities.mjs";

// 繁体写进了简体 district 字段的已知条目
const DISTRICT_SIMPLIFY = { "銅鑼灣": "铜锣湾" };

const idOf = cityIdOf(loadCities());
const notes = [];
for (const src of listSources()) {
  const file = join(ROOT, src.file);
  let raw;
  try { raw = readFileSync(file, "utf8"); } catch { continue; }
  const data = JSON.parse(raw);
  const cid = sourceCityOf(src, idOf);
  let changed = 0;
  data.events = (data.events || []).map((e) => {
    if (!e || typeof e !== "object") return e;
    // city_id goes right before city: the line above (district) and below (city) rarely change,
    // so a writer's edits to fee/venue don't land next to it and rebase cleanly
    const out = withCityId(e, cid(e));
    if (DISTRICT_SIMPLIFY[out.district]) out.district = DISTRICT_SIMPLIFY[out.district];
    if (JSON.stringify(out) !== JSON.stringify(e)) changed++;
    return out;
  });
  const text = JSON.stringify(data, null, 1) + (raw.endsWith("\n") ? "\n" : "");
  if (text !== raw) writeFileSync(file, text);
  const by = {};
  for (const e of data.events) by[(e && e.city_id) || "(none)"] = (by[(e && e.city_id) || "(none)"] || 0) + 1;
  notes.push(`${src.file}: ${changed} event(s) updated; ` + Object.entries(by).map(([k, v]) => `${k}=${v}`).join(" "));
}
console.log("normalize_city: " + notes.join(" | "));

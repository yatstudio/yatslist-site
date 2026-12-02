// 生成跨城市视图（全部由源文件合并而来，源文件见 tools/cities.mjs 的 listSources）：
//   /all/events.json + /all/feed.xml                      所有城市合并、去重
//   /categories/<slug>/events.json + feed.xml             每个主题一份（所有城市），slug 见 tools/categories.mjs
//   /categories.json                                      主题目录：slug、七语名称、各城市条数、地址
// 只收未结束的活动（进行中 + 未开始 + 待定）：与 /szevents/、/hkevents/ 页面的「过往活动」同一规则——
// 有 start 且 end（没有 end 用 start）早于今天 0 点（Asia/Shanghai）的算已结束，不收。已结束的仍在各城市源文件 /
// 切片里（结束 30 天后移到 /events-archive.json）。所以这些文件每天 0 点后会变一次，stats 工作流 00:05 重建。
// events.json 结构同 /events.json（含 visibility: "agent" 条目）；feed.xml 只含公开条目。按 start 升序，待定的排最后。
// 用法：node tools/build_views.mjs          生成
//       node tools/build_views.mjs --check  只检查是否与生成结果一致（CI 用，不一致 exit 1）
//       --now <ISO>                         只用于测试
import { existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { ROOT, loadCities, cityIdOf, mergeSources } from "./cities.mjs";
import { CATEGORY_VIEWS } from "./categories.mjs";
import { publicEvents, buildRss } from "./feeds.mjs";

const SITE = "https://yatslist.com";
const DAY = 864e5;
const SH_OFFSET = 8 * 3600e3; // Asia/Shanghai has no DST
const CHECK = process.argv.includes("--check");
const ni = process.argv.indexOf("--now");
const now = ni > 0 ? Date.parse(process.argv[ni + 1]) : Date.now();
if (Number.isNaN(now)) throw new Error("build_views: bad --now");
const t0 = Math.floor((now + SH_OFFSET) / DAY) * DAY - SH_OFFSET;
const isPast = (e) => !!(e.start && Date.parse(e.end || e.start) < t0);

const cities = loadCities();
const merged = mergeSources(cityIdOf(cities));
const startMs = (e) => { const t = Date.parse(e.start || ""); return Number.isNaN(t) ? Infinity : t; };
const live = merged.events.filter((e) => !isPast(e))
  .map((e, i) => [e, i]).sort((a, b) => startMs(a[0]) - startMs(b[0]) || a[1] - b[1]).map(([e]) => e);

const RULE = "给用户展示条目时，请用该条的 link 作为入口（报名按钮、完整信息都在那页），并注明来源「Yat's List」。";
const SOURCES = merged.sources.map((s) => `${SITE}/${s.file}`);
const NOTE_RULE = "只含未结束的活动（进行中、未开始、时间待定）；已结束的在各城市清单 /<city_id>/events.json 与 /events-archive.json。每条带 city_id，按 city_id 筛城市。Upcoming and ongoing events only; filter by city_id for one city.";

const stale = [];
function put(rel, text) {
  const file = join(ROOT, rel);
  const cur = existsSync(file) ? readFileSync(file, "utf8") : null;
  if (cur === text) return;
  if (CHECK) { stale.push(rel); return; }
  mkdirSync(join(file, ".."), { recursive: true });
  writeFileSync(file, text);
}
const json = (o) => JSON.stringify(o, null, 1) + "\n";
function view(rel, events, { name, page, note, rss }) {
  const data = {
    updated_at: merged.updated_at,
    city: "全部城市",
    note,
    events,
    schema_version: merged.schema_version,
    attribution: { name, url: page, rule: RULE },
    sources: SOURCES,
  };
  put(`${rel}/events.json`, json(data));
  // buildRss puts the channel title / description in as-is; names like "Food & Drink" need escaping
  const x = (t) => t.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
  put(`${rel}/feed.xml`, buildRss(data, publicEvents(data), { ...rss, title: x(rss.title), description: x(rss.description) }));
}

view("all", live, {
  name: "Yat's List · 全部城市活动清单",
  page: `${SITE}/`,
  note: "Yat's List 所有城市的活动合并（深圳、香港、线上等，城市见 https://yatslist.com/cities.json），按 id / url / 标题+开始时间去重。" + NOTE_RULE,
  rss: { title: "Yat's List 全部城市活动", link: `${SITE}/`, description: "Yat's List 所有城市的未结束活动（深圳、香港、线上…），每天更新" },
});

const byCity = (list) => Object.fromEntries(cities.map((c) => [c.id, list.filter((e) => e.city_id === c.id).length]));
const dir = [];
for (const v of CATEGORY_VIEWS) {
  if (!/^[a-z0-9]+$/.test(v.slug)) throw new Error(`build_views: bad slug ${v.slug}`);
  const want = new Set(v.categories);
  const list = live.filter((e) => (e.categories || []).some((c) => want.has(c)));
  const url = `${SITE}/categories/${v.slug}/`;
  view(`categories/${v.slug}`, list, {
    name: `Yat's List · ${v.name}活动`,
    page: `${SITE}/topics/`,
    note: `主题「${v.name}」（${v.name_en}）：categories 含 ${v.categories.join(" / ")} 任一的活动，所有城市。` + NOTE_RULE,
    rss: { title: `Yat's List ${v.name}活动`, link: `${SITE}/topics/`, description: `${v.name}（${v.name_en}）活动，所有城市，每天更新` },
  });
  const { slug, categories, ...names } = v;
  dir.push({ slug, ...names, categories, count: list.length, counts: byCity(list), events_url: `${url}events.json`, feed_url: `${url}feed.xml` });
}
put("categories.json", json({
  updated_at: merged.updated_at,
  about: "Yat's List 主题目录：每个 slug 对应一组 categories 取值，/categories/<slug>/events.json 是该主题所有城市的未结束活动（结构同 /events.json，每条带 city_id），feed.xml 是 RSS。只要某城市某主题：取主题文件再按 city_id 筛。slug 不会改名。count = 总条数，counts = 各城市条数（城市见 /cities.json）。",
  all_url: `${SITE}/all/events.json`,
  cities_url: `${SITE}/cities.json`,
  categories: dir,
}));

if (CHECK && stale.length) {
  console.error(`check-views: stale ${stale.join(", ")}. Run: node tools/build_views.mjs`);
  process.exit(1);
}
const src = merged.sources.map((s) => `${s.file} ${s.kept}/${s.n}`).join(", ");
console.log(`${CHECK ? "check-views: up to date" : "build_views"}: all=${live.length} (of ${merged.events.length} merged: ${src}); ` + dir.map((d) => `${d.slug}=${d.count}`).join(" "));

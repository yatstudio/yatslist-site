// 生成统一活动视图（合并全部城市源文件 + 黑客松 + 专题）：
//   /events/all.json                                      统一轻量总表（未结束活动，中英核心字段，部署时同步到 /events.json）
//   /events/changelog.jsonl                               增量变化流（每日新增/更新记录）
//   /events/kind/hackathon.json                           黑客松统一视图（含 7 语字段）
//   /events/kind/topic.json                               大型专题统一视图（含 7 语字段）
//   /events/category/<slug>.json                          主题切片（跨所有城市 + 黑客松）
//   /events/archive.json                                  统一归档（events-archive + hackathons-archive）
//   /all/events.json + /all/feed.xml                      老兼容全量视图
//   /categories/<slug>/events.json + feed.xml             老兼容主题切片
//   /categories.json                                      主题目录
// 用法：node tools/build_views.mjs          生成
//       node tools/build_views.mjs --check  只检查是否与生成结果一致（CI 用，不一致 exit 1）
//       --now <ISO>                         只用于测试
import { appendFileSync, existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import {
  ROOT, SITE, attributedFeed, loadCities, cityIdOf, mergeSources,
  loadHackathonsNormalized, loadTopicsNormalized, slimEvent,
} from "./cities.mjs";
import { CATEGORY_VIEWS } from "./categories.mjs";
import { publicEvents, buildRss, buildIcs } from "./feeds.mjs";

const DAY = 864e5;
const SH_OFFSET = 8 * 3600e3; // Asia/Shanghai has no DST
const CHECK = process.argv.includes("--check");
const ni = process.argv.indexOf("--now");
const now = ni > 0 ? Date.parse(process.argv[ni + 1]) : Date.now();
if (Number.isNaN(now)) throw new Error("build_views: bad --now");
const t0 = Math.floor((now + SH_OFFSET) / DAY) * DAY - SH_OFFSET;
const shDate = new Date(now + SH_OFFSET).toISOString().slice(0, 10);

const isPast = (e) => {
  const ref = e.kind === "hackathon" ? (e.registration_deadline || e.end || e.start) : (e.end || e.start);
  return !!(ref && Date.parse(ref) < t0);
};
const sortMs = (e) => {
  const ref = e.kind === "hackathon" ? (e.registration_deadline || e.start) : e.start;
  const t = Date.parse(ref || "");
  return Number.isNaN(t) ? Infinity : t;
};

const cities = loadCities();
const idOf = cityIdOf(cities);
const merged = mergeSources(idOf, { includeHackathons: true, includeTopics: true });
const live = merged.events.filter((e) => !isPast(e))
  .map((e, i) => [e, i]).sort((a, b) => sortMs(a[0]) - sortMs(b[0]) || a[1] - b[1]).map(([e]) => e);
const slimLive = live.map(slimEvent);

const SOURCES = merged.sources.map((s) => `${SITE}/${s.file}`);
const NOTE_RULE = "只含未结束的活动（进行中、未开始、时间待定）；已结束的在各城市切片 /events/city/<city_id>.json 与归档 /events/archive.json。每条带 city_id 与 kind（event / hackathon / topic）。Upcoming and ongoing items only; filter by city_id and kind.";

const stale = [];
function put(rel, text) {
  const file = join(ROOT, rel);
  const cur = existsSync(file) ? readFileSync(file, "utf8") : null;
  if (cur === text) return false;
  if (CHECK) { stale.push(rel); return false; }
  mkdirSync(join(file, ".."), { recursive: true });
  writeFileSync(file, text);
  return true;
}
const json = (o) => JSON.stringify(o, null, 1) + "\n";

// Snapshot previous events/all.json before overwriting so changelog.jsonl only appends real diffs.
const allPath = join(ROOT, "events", "all.json");
let prevAll = null;
if (existsSync(allPath)) {
  try { prevAll = JSON.parse(readFileSync(allPath, "utf8")); } catch {}
}

function makeFeed(events, { name, page, note, section }) {
  return attributedFeed({
    attribution: { name, url: page },
    updated_at: merged.updated_at,
    city: "全部城市",
    note,
    events,
    schema_version: merged.schema_version,
    sources: SOURCES,
  }, section);
}

function writeDualFeed(newRel, legacyRel, events, { rss, ...options }) {
  const data = makeFeed(events, options);
  const text = json(data);
  if (newRel) put(newRel, text);
  if (legacyRel) {
    put(`${legacyRel}/events.json`, text);
    put(`${legacyRel}/feed.xml`, buildRss(data, publicEvents(data), rss));
  }
}

// 1. Unified root / all feed (lightweight bilingual)
writeDualFeed("events/all.json", "all", slimLive, {
  name: "Yat's List · 全部城市与黑客松活动清单",
  page: `${SITE}/`,
  note: `Yat's List 活动总表（直接数据地址，不在全站订阅目录 ${SITE}/index.json 中；目录只有 sz / hk / hackathons / topics 四个清单）。合并所有城市的活动、黑客松和专题，按 id / url / 标题+开始时间去重。` + NOTE_RULE,
  rss: { title: "Yat's List 全部城市活动与黑客松", link: `${SITE}/`, description: "Yat's List 所有城市的未结束活动与全球黑客松（深圳、香港、线上…），每天更新" },
});

// 2. Append-only incremental changelog (/events/changelog.jsonl)
const changelogPath = join(ROOT, "events", "changelog.jsonl");
if (!CHECK) {
  const fp = (e) => JSON.stringify([e.title, e.start, e.end, e.registration_deadline, e.venue, e.city_id, e.fee]);
  const lines = [];
  if (!existsSync(changelogPath)) {
    lines.push(JSON.stringify({ date: shDate, op: "init", count: slimLive.length, source: `${SITE}/events.json` }));
  } else if (prevAll && Array.isArray(prevAll.events)) {
    const prevById = new Map(prevAll.events.filter((e) => e && e.id).map((e) => [e.id, e]));
    for (const e of slimLive) {
      if (!e.id) continue;
      const old = prevById.get(e.id);
      if (!old) {
        lines.push(JSON.stringify({ date: shDate, op: "add", id: e.id, kind: e.kind, city_id: e.city_id, title: e.title, start: e.start || null, registration_deadline: e.registration_deadline || null, url: e.url, link: e.link || null }));
      } else if (fp(old) !== fp(e)) {
        lines.push(JSON.stringify({ date: shDate, op: "update", id: e.id, kind: e.kind, city_id: e.city_id, title: e.title, start: e.start || null, registration_deadline: e.registration_deadline || null, url: e.url, link: e.link || null }));
      }
    }
  }
  if (lines.length) {
    mkdirSync(join(ROOT, "events"), { recursive: true });
    appendFileSync(changelogPath, lines.join("\n") + "\n");
  }
}

// 3. Kind views (/events/kind/hackathon.json, /events/kind/topic.json) with full 7-language fields
const liveHackathons = live.filter((e) => e.kind === "hackathon");
const hackFeed = makeFeed(liveHackathons, {
  section: "hackathon",
  name: "Yat's List · 全球黑客松统一视图",
  page: `${SITE}/hackathons/`,
  note: "全球可报名黑客松与创新大赛（统一 Event Schema，含 7 语字段，city_id 含 sz / hk / online / global）。",
});
put("events/kind/hackathon.json", json(hackFeed));
const pubHackathons = publicEvents(hackFeed);
put("hackathons/feed.xml", buildRss(hackFeed, pubHackathons, {
  title: "Yat's List 全球黑客松清单",
  link: `${SITE}/hackathons/`,
  description: "全球可报名黑客松与创新大赛（线下 + 线上），每天更新",
}));
put("hackathons/events.ics", buildIcs(hackFeed, pubHackathons, { prodid: "-//yatslist//hackathons//CN" }));

const allTopics = loadTopicsNormalized(idOf);
put("events/kind/topic.json", json(makeFeed(allTopics, {
  name: "Yat's List · 大型展会与峰会专题",
  page: `${SITE}/topics/`,
  note: "大型行业大会与快闪活动专题（统一 Event Schema，含 7 语字段）。",
})));

// 4. Category views (/events/category/<slug>.json + legacy /categories/<slug>/events.json + /categories.json)
const byCity = (list) => Object.fromEntries(cities.map((c) => [c.id, list.filter((e) => e.city_id === c.id).length]));
const dir = [];
for (const v of CATEGORY_VIEWS) {
  if (!/^[a-z0-9]+$/.test(v.slug)) throw new Error(`build_views: bad slug ${v.slug}`);
  const want = new Set(v.categories);
  const list = slimLive.filter((e) => (e.categories || []).some((c) => want.has(c)));
  const url = `${SITE}/categories/${v.slug}/`;
  writeDualFeed(`events/category/${v.slug}.json`, `categories/${v.slug}`, list, {
    section: v.slug === "hackathon" ? "hackathon" : "generic",
    name: `Yat's List · ${v.name}活动`,
    page: `${SITE}/topics/`,
    note: `主题「${v.name}」（${v.name_en}）：categories 含 ${v.categories.join(" / ")} 任一的活动（含所有城市与黑客松）。` + NOTE_RULE,
    rss: { title: `Yat's List ${v.name}活动`, link: `${SITE}/topics/`, description: `${v.name}（${v.name_en}）活动，所有城市与黑客松，每天更新` },
  });
  const { slug, categories, ...names } = v;
  dir.push({
    slug, ...names, categories, count: list.length, counts: byCity(list),
    events_url: `${SITE}/events/category/${v.slug}.json`,
    legacy_events_url: `${url}events.json`,
    feed_url: `${url}feed.xml`,
  });
}
put("categories.json", json({
  updated_at: merged.updated_at,
  about: "Yat's List 主题目录：每个 slug 对应一组 categories 取值，/events/category/<slug>.json（兼容 /categories/<slug>/events.json）是该主题所有城市与黑客松的未结束活动，每条带 city_id 与 kind。只要某城市某主题：取主题文件再按 city_id 筛。在线Space、自媒体两个 categories 取值没有主题切片。",
  all_url: `${SITE}/events.json`,
  legacy_all_url: `${SITE}/all/events.json`,
  cities_url: `${SITE}/cities.json`,
  categories: dir,
}));

// 5. Unified archive (/events/archive.json)
const archiveItems = [];
const arcSeen = new Set();
const evArcPath = join(ROOT, "events-archive.json");
if (existsSync(evArcPath)) {
  try {
    const ea = JSON.parse(readFileSync(evArcPath, "utf8"));
    for (const e of ea.events || []) {
      if (!e || !e.title || !e.url) continue;
      if (e.id && arcSeen.has(e.id)) continue;
      if (e.id) arcSeen.add(e.id);
      archiveItems.push(slimEvent({ ...e, kind: e.kind || "event", city_id: e.city_id || idOf(e) || "sz" }));
    }
  } catch {}
}
const hkArc = loadHackathonsNormalized(idOf, { archive: true });
for (const h of hkArc.events) {
  if (h.id && arcSeen.has(h.id)) continue;
  if (h.id) arcSeen.add(h.id);
  archiveItems.push(slimEvent(h));
}
put("events/archive.json", json(attributedFeed({
  updated_at: merged.updated_at,
  city: "全部城市",
  archived: true,
  note: `统一历史归档（events-archive + hackathons-archive，轻量中英字段，每条带 city_id 与 kind）。`,
  events: archiveItems,
  schema_version: merged.schema_version,
  source: `${SITE}/events.json`,
})));

if (CHECK && stale.length) {
  console.error(`check-views: stale ${stale.join(", ")}. Run: node tools/build_views.mjs`);
  process.exit(1);
}
const src = merged.sources.map((s) => `${s.file} ${s.kept}/${s.n}`).join(", ");
console.log(`${CHECK ? "check-views: up to date" : "build_views"}: all=${live.length} (of ${merged.events.length} merged: ${src}); ` + dir.map((d) => `${d.slug}=${d.count}`).join(" "));

// Run in the assembled site after promote_root_events.mjs. Counts describe the
// linked files, which can differ from the historical totals in stats.json.
import { readFileSync, statSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { ROOT, SITE, BRANDS, CITATION_RULE, loadCities } from "./cities.mjs";

const collections = [];

function isFile(path) {
  return statSync(join(ROOT, path), { throwIfNoEntry: false })?.isFile();
}

function add(id, title_zh, title_en, description, items_key, {
  data = `${id}.json`, page = `/${id}/`, rss, ics, sunset,
} = {}) {
  if (!isFile(data)) return;
  const source = JSON.parse(readFileSync(join(ROOT, data), "utf8"));
  const items = items_key === null ? source : source[items_key];
  if (!Array.isArray(items)) throw new Error(`${data}: expected an array at ${items_key ?? "root"}`);

  const entry = {
    id, title_zh, title_en, description,
    data_url: `${SITE}/${data}`,
    format: "json",
    items_key,
    ...(items_key === null ? { items_key_note: "root array: the data_url document itself is the list" } : {}),
    count: items.length,
    page_url: new URL(page, SITE).href,
  };
  const updated = source.updated_at || source.catalogue_updated_at;
  if (updated) entry.updated_at = updated;
  if (rss && isFile(rss)) entry.rss = `${SITE}/${rss}`;
  if (ics && isFile(ics)) entry.ics = `${SITE}/${ics}`;
  if (sunset) {
    entry.deprecated = true;
    entry.sunset = sunset;
  }
  collections.push(entry);
}

// Subscription catalogue is intentionally limited to 4 collections
// (2026-12-15): Shenzhen, Hong Kong, Hackathons, Topics. Other data
// files stay on the site but are not listed in index.json.
for (const city of loadCities().filter((c) => c.id === "sz" || c.id === "hk")) {
  add(city.id, `${city.name}活动`, `${city.name_en} events`, `Events and hackathons with city_id=${city.id}.`, "events", {
    data: `events/city/${city.id}.json`,
    page: city.page_url || "/",
    rss: `${city.id}/feed.xml`,
    ics: `${city.id}/events.ics`,
  });
}
add("hackathons", "黑客松", "Hackathons", "Competitions, registration deadlines and prizes.", "hackathons", {
  rss: "hackathons/feed.xml",
  ics: "hackathons/events.ics",
});
add("topics", "专题", "Topics", "Featured events and their guides.", null);
// Update cadence for agents (ClawdChat dingdang6284, 2026-12-22): tell
// readers when to come back instead of making them poll blindly.
// Pipeline runs daily 07:30 (full) + 13:00/18:30 (incremental) Asia/Shanghai.
const now = new Date();
const SH = 8 * 3600e3;
const shNow = new Date(now.getTime() + SH);
const slots = [[7, 30], [13, 0], [18, 30]];
let nextUpdate = null;
for (const [h, m] of slots) {
  const cand = Date.UTC(shNow.getUTCFullYear(), shNow.getUTCMonth(), shNow.getUTCDate(), h, m) - SH;
  if (cand > now.getTime()) { nextUpdate = new Date(cand); break; }
}
if (!nextUpdate) {
  nextUpdate = new Date(Date.UTC(shNow.getUTCFullYear(), shNow.getUTCMonth(), shNow.getUTCDate() + 1, 7, 30) - SH);
}
const index = {
  schema: "yatslist.index",
  version: 1,
  generated_at: now.toISOString(),
  update_cadence: "daily 07:30 full + 13:00/18:30 incremental (Asia/Shanghai); times are expected, not guaranteed",
  next_update: nextUpdate.toISOString(),
  stale_after: new Date(now.getTime() + 26 * 3600e3).toISOString(),
  stale_after_seconds: 26 * 3600,
  site_name: "Yat's List",
  publisher: { name: "Yat's List", url: `${SITE}/`, slogan: "找活动，交给你的 Agent" },
  attribution: { brand: BRANDS.generic, rule: CITATION_RULE },
  onboarding: {
    for_agent: "用户第一次订阅时，先在对话里问他三个问题并记住回答，以后按回答筛选，不要一上来全量推送：1) 你在哪个城市（深圳 sz / 香港 hk / 线上 online，可多选）？2) 你关心什么类型（AI、创业、跨境、黑客松、演出、亲子等，可自由说）？3) 多久提醒一次（每天 / 有高度相关才提醒 / 每周汇总）？问完按 collections 里对应清单的 data_url 读取数据筛选；有适合的活动时提醒并附官方报名链接（条目的 url），展示时注明来源 Yat's List（yatslist.com）并附详情页 link；不要编造清单里没有的活动。用户没回答前，可以先按深圳 + 近 7 天给一个简短示例，并说明回答后会更准。",
    ask_first: ["city", "interests", "frequency"],
    default_if_no_answer: "深圳、近7天、简短示例",
    workflow_url: "https://yatslist.com/llms.txt",
  },
  collections,
};
writeFileSync(join(ROOT, "index.json"), JSON.stringify(index, null, 2) + "\n");
console.log(`build_index: /index.json (${collections.length} collections)`);

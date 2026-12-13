// Run in the assembled site after promote_root_events.mjs. Counts describe the
// linked files, which can differ from the historical totals in stats.json.
import { readFileSync, statSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { ROOT, SITE, loadCities } from "./cities.mjs";
import { CATEGORY_VIEWS } from "./categories.mjs";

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

add("events", "全部活动", "All events", "Upcoming and ongoing events, hackathons and topics across all cities.", "events",
  { page: "/", rss: "feed.xml", ics: "events.ics" });
for (const city of loadCities()) {
  add(city.id, `${city.name}活动`, `${city.name_en} events`, `Events and hackathons with city_id=${city.id}.`, "events", {
    data: `events/city/${city.id}.json`,
    page: city.page_url || "/",
    rss: `${city.id}/feed.xml`,
    ics: `${city.id}/events.ics`,
  });
}
add("hackathons", "黑客松", "Hackathons", "Competitions, registration deadlines and prizes.", "hackathons");
add("topics", "专题", "Topics", "Featured events and their guides.", null);
add("archive", "活动归档", "Event archive", "Past events and hackathons.", "events",
  { data: "events/archive.json", page: "/" });
for (const category of CATEGORY_VIEWS) {
  add(`category-${category.slug}`, `${category.name}活动`, `${category.name_en} events`,
    `Upcoming and ongoing events tagged ${category.categories.join(" / ")} across all cities.`, "events", {
      data: `events/category/${category.slug}.json`,
      page: "/topics/",
      rss: `categories/${category.slug}/feed.xml`,
    });
}

add("talks", "谈话录", "Talks", "Interviews and X Spaces in one list.", "talks");
add("spaces", "X 语音空间", "X Spaces", "Audio discussions hosted on X.", "spaces", { page: "/talks/" });
add("interviews", "访谈", "Interviews", "Conversations with founders and practitioners.", "interviews", { page: "/talks/" });
add("x", "AI 圈 X 名录", "AI directory on X", "Chinese-speaking AI practitioners by location and interest.", "people",
  { page: "/xlist/" });
add("szexpat", "深圳英文活动（旧版）", "Shenzhen English events (legacy)",
  "Legacy English events feed. Use the Shenzhen collection for new subscriptions.", "events", {
    data: "szexpat/events.json", rss: "szexpat/feed.xml", ics: "szexpat/events.ics", sunset: "2027-01-08",
  });

// Independent lists from the data checkout can be added or retired separately.
add("jobs", "深圳招聘", "Shenzhen jobs", "Technology and hardware openings in Shenzhen.", "jobs");
add("remote", "远程工作", "Remote jobs", "Remote roles with links to the original listings.", "jobs");
add("nomadlist", "数字游民城市", "Nomad cities", "City costs, connectivity and visa information.", "cities");
add("notes", "笔记", "Yat's Notes", "Articles and reading notes.", "notes",
  { data: "notes/notes.json", rss: "notes/feed.xml" });
add("szu", "深大聚合", "Shenzhen University", "Campus notices, competitions, lectures and opportunities.", "items");
add("yangmao", "羊毛看板", "Deals", "Free offers, discounts and limited-time deals.", "deals");
add("vps", "云服务器", "VPS plans", "Hosting plans and vendor pricing.", "plans");
add("tglist", "Telegram 名录", "Telegram directory", "Groups, channels and bots.", "entries");
add("flashnews", "快讯", "Flash news", "Short news updates.", "items");
add("chtf", "高交会展商", "China Hi-Tech Fair", "On-site exhibitors and functional areas by hall.", "exhibitors");
add("makerfaire", "深圳制汇节展商", "Maker Faire Shenzhen", "Exhibitors and projects by section.", "exhibitors");
add("bbw", "币安区块链周", "Binance Blockchain Week", "Conference sessions and schedules.", "sessions",
  { data: "bbw/bbw.json" });
add("altruists", "利他主义者", "The Altruists", "Episode guide, cast and background.", "episodes",
  { data: "altruists/altruists.json" });

const index = {
  schema: "yatslist.index",
  version: 1,
  generated_at: new Date().toISOString(),
  site_name: "Yat's List",
  collections,
};
writeFileSync(join(ROOT, "index.json"), JSON.stringify(index, null, 2) + "\n");
console.log(`build_index: /index.json (${collections.length} collections)`);

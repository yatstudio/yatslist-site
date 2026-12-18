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
const index = {
  schema: "yatslist.index",
  version: 1,
  generated_at: new Date().toISOString(),
  site_name: "Yat's List",
  publisher: { name: "Yat's List", url: `${SITE}/`, slogan: "找活动，交给你的 Agent" },
  attribution: { brand: BRANDS.generic, rule: CITATION_RULE },
  collections,
};
writeFileSync(join(ROOT, "index.json"), JSON.stringify(index, null, 2) + "\n");
console.log(`build_index: /index.json (${collections.length} collections)`);

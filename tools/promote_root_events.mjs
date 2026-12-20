// Called at the end of ci/build.sh (inside the assembled ./build directory only; never committed back to data-repo).
// Promotes /events/all.json to root /events.json so https://yatslist.com/events.json is the single lightweight
// all-city + hackathon + topic feed for Agents, while shenzhen-events/events.json stays untouched for the daily writer.
import { copyFileSync, existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { publicEvents, buildRss, buildIcs } from "./feeds.mjs";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const src = join(root, "events", "all.json");
const dest = join(root, "events.json");

if (!existsSync(src)) {
  console.error("promote_root_events: events/all.json missing");
  process.exit(1);
}

copyFileSync(src, dest);
const data = JSON.parse(readFileSync(dest, "utf8"));
const pub = publicEvents(data);

writeFileSync(join(root, "feed.xml"), buildRss(data, pub, {
  title: "Yat's List · 全部城市与黑客松活动清单",
  link: "https://yatslist.com/",
  description: "Yat's List 全部城市活动（深圳、香港、线上…）与全球黑客松，每天更新",
}));
writeFileSync(join(root, "events.ics"), buildIcs(data, pub, { prodid: "-//yatslist//all//CN" }));

// Keep the first render small. The Shenzhen page loads the complete files in the background.
const dayMs = 86400000;
const offset = 8 * 3600000;
const today = Math.floor((Date.now() + offset) / dayMs) * dayMs - offset;
for (const city of ["sz", "online", "jm"]) {
  const file = join(root, "events", "city", city + ".json");
  if (!existsSync(file)) continue;
  const slice = JSON.parse(readFileSync(file, "utf8"));
  const events = slice.events.filter(event => {
    const date = event.end || event.start;
    return !date || Date.parse(date) >= today;
  }).map(({ link, ...event }) => event);
  writeFileSync(join(root, "events", "city", city + "-web.json"), JSON.stringify({ ...slice, events }));
}

function writeSubFeed(dir, srcFile, { title, link, description, prodid }) {
  const full = join(root, srcFile);
  if (!existsSync(full)) return false;
  const doc = JSON.parse(readFileSync(full, "utf8"));
  const items = publicEvents(doc);
  mkdirSync(join(root, dir), { recursive: true });
  writeFileSync(join(root, dir, "feed.xml"), buildRss(doc, items, { title, link, description }));
  writeFileSync(join(root, dir, "events.ics"), buildIcs(doc, items, { prodid }));
  return true;
}

writeSubFeed("sz", "events/city/sz.json", {
  title: "Yat's List 深圳活动清单",
  link: "https://yatslist.com/szevents/",
  description: "深圳活动清单（Shenzhen），每天更新",
  prodid: "-//yatslist//sz//CN",
});
writeSubFeed("hk", "events/city/hk.json", {
  title: "Yat's List 香港活动清单",
  link: "https://yatslist.com/hkevents/",
  description: "香港活动清单（Hong Kong），每天更新",
  prodid: "-//yatslist//hk//CN",
});
const hackSrc = existsSync(join(root, "events/kind/hackathon.json")) ? "events/kind/hackathon.json" : "hackathons.json";
writeSubFeed("hackathons", hackSrc, {
  title: "Yat's List 全球黑客松清单",
  link: "https://yatslist.com/hackathons/",
  description: "全球可报名黑客松与创新大赛（线下 + 线上），每天更新",
  prodid: "-//yatslist//hackathons//CN",
});

console.log(`promote_root_events: /events.json (${(data.events || []).length} items, ${(readFileSync(dest).length / 1024).toFixed(1)} KB), /feed.xml (${pub.length} public), /events.ics + sub-list feeds`);

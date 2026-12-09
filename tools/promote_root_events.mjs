// Called at the end of ci/build.sh (inside the assembled ./build directory only; never committed back to data-repo).
// Promotes /events/all.json to root /events.json so https://yatslist.com/events.json is the single lightweight
// all-city + hackathon + topic feed for Agents, while shenzhen-events/events.json stays untouched for the daily writer.
import { copyFileSync, existsSync, readFileSync, writeFileSync } from "node:fs";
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
console.log(`promote_root_events: /events.json (${(data.events || []).length} items, ${(readFileSync(dest).length / 1024).toFixed(1)} KB), /feed.xml (${pub.length} public), /events.ics`);

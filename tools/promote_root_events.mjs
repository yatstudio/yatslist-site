// Called at the end of ci/build.sh (inside the assembled ./build directory only; never committed back to data-repo).
// Promotes /events/all.json to root /events.json so https://yatslist.com/events.json is the single lightweight
// all-city + hackathon + topic feed for Agents, while shenzhen-events/events.json stays untouched for the daily writer.
import { copyFileSync, existsSync, readdirSync, readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { ROOT as root, attributedFeed } from "./cities.mjs";
import { publicEvents, buildRss, buildIcs } from "./feeds.mjs";

const src = join(root, "events", "all.json");
const dest = join(root, "events.json");

if (!existsSync(src)) {
  console.error("promote_root_events: events/all.json missing");
  process.exit(1);
}

// The site build can receive snapshots made before the data builders were updated.
function refreshHeader(file, section) {
  if (!existsSync(file)) return;
  const original = JSON.parse(readFileSync(file, "utf8"));
  if (!Array.isArray(original?.events) && !Array.isArray(original?.hackathons)) return;
  const feed = attributedFeed(original, section);
  const [first, second] = Object.keys(original);
  if (first !== "brand" || second !== "attribution" || original.brand !== feed.brand ||
      original.attribution?.rule !== feed.attribution.rule) {
    const indent = file.endsWith("-web.json") ? 0 : 1;
    writeFileSync(file, JSON.stringify(feed, null, indent) + (indent ? "\n" : ""));
  }
  return feed;
}

const data = refreshHeader(src);
if (!Array.isArray(data?.events)) throw new Error("promote_root_events: expected events array in events/all.json");
copyFileSync(src, dest);
refreshHeader(join(root, "all/events.json"));
refreshHeader(join(root, "events/archive.json"));
refreshHeader(join(root, "events-archive.json"), "sz");
refreshHeader(join(root, "hkevents.json"), "hk");
refreshHeader(join(root, "hackathons.json"), "hackathon");
refreshHeader(join(root, "hackathons-archive.json"), "hackathon");
for (const group of ["city", "kind", "category"]) {
  const directory = join(root, "events", group);
  if (!existsSync(directory)) continue;
  for (const file of readdirSync(directory)) {
    const match = /^([a-z0-9]+)(?:-web)?\.json$/.exec(file);
    if (!match) continue;
    const id = match[1];
    refreshHeader(join(directory, file), id);
    if (group === "city" && file === `${id}.json`) refreshHeader(join(root, id, "events.json"), id);
    if (group === "category") refreshHeader(join(root, "categories", id, "events.json"), id);
  }
}

const pub = publicEvents(data);

writeFileSync(join(root, "feed.xml"), buildRss(data, pub, {
  title: "Yat's List · 全部城市与黑客松活动清单",
  link: "https://yatslist.com/",
  description: "Yat's List 全部城市活动（深圳、香港、线上…）与全球黑客松，每天更新",
}));
writeFileSync(join(root, "events.ics"), buildIcs(data, pub, { prodid: "-//yatslist//all//CN" }));
console.log(`promote_root_events: /events.json (${(data.events || []).length} items, ${(readFileSync(dest).length / 1024).toFixed(1)} KB), /feed.xml (${pub.length} public), /events.ics`);

// Shared city helpers for the build tools: read /cities.json, derive an event's city_id, build per-city slices.
// city_id is derived from the free-text `city` field, because the daily writer does not know city_id.
import { existsSync, readdirSync, readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

export const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");

export function loadCities() {
  return JSON.parse(readFileSync(join(ROOT, "cities.json"), "utf8")).cities;
}

const ONLINE_FORMATS = new Set(["线上", "线上Space"]);

// Returns (event) => city id, or null when the city text matches no known city.
export function cityIdOf(cities) {
  const ids = new Set(cities.map((c) => c.id));
  return (e) => {
    const city = String((e && e.city) || "").trim();
    if (city) {
      const lc = city.toLowerCase();
      for (const c of cities) if ((c.match || []).some((m) => lc.includes(m.toLowerCase()))) return c.id;
      return ids.has(e.city_id) ? e.city_id : null;
    }
    if (ids.has(e && e.city_id)) return e.city_id;
    return ONLINE_FORMATS.has(e && e.format) ? "online" : "sz"; // schema default city is 深圳
  };
}


// Source registry: the files events are written to. Every public view (/<city>/events.json, /all/, /categories/)
// is generated from these. Order matters: on a duplicate across files (same id, url, or title + start) the earlier file wins.
//   events.json           Shenzhen + online + a few curated others (daily writer); city_id derived from `city`
//   hkevents.json         Hong Kong full list (daily writer); every item is city_id "hk"
//   data/events/<id>.json one file per future city, same shape as events.json; every item is city_id <id>
export const CITY_DIR = "data/events";
export function listSources() {
  const out = [{ file: "events.json", city_id: null }, { file: "hkevents.json", city_id: "hk" }];
  const dir = join(ROOT, CITY_DIR);
  if (existsSync(dir)) {
    for (const f of readdirSync(dir).filter((x) => /^[a-z]+\.json$/.test(x)).sort()) out.push({ file: `${CITY_DIR}/${f}`, city_id: f.slice(0, -5) });
  }
  return out;
}

// (source, idOf) => (event) => city id: a per-city file fixes it, events.json derives it from `city`
export const sourceCityOf = (src, idOf) => (e) => src.city_id || idOf(e);

// Same event with city_id set, placed right before `city` (appended when there is no `city` key)
export function withCityId(e, id) {
  const out = {};
  for (const [k, v] of Object.entries(e)) {
    if (k === "city_id") continue;
    if (k === "city" && id) out.city_id = id;
    out[k] = v;
  }
  if (id && !("city_id" in out)) out.city_id = id;
  return out;
}

// Cities whose full list lives in its own data file (written by a separate pipeline). Their slice is that file
// plus the master's events for the city that the file doesn't already have (same id, same url, or same title + start).
export const CITY_BASE = Object.fromEntries(listSources().filter((s) => s.city_id).reverse().map((s) => [s.city_id, s.file]));

export const normUrl = (u) => String(u || "").trim().toLowerCase().replace(/^http:\/\//, "https://").replace(/:\/\/www\./, "://").replace(/[?#].*$/, "").replace(/\/+$/, "");
export const titleStart = (e) => `${String(e.title || "").trim().toLowerCase()}|${String(e.start || "").slice(0, 16)}`;

// Merge every source into one list, each item with city_id. Items in a later file that match an earlier file's item
// (same id, same normalized url, or same title + start) are dropped; items within one file are not deduped by url
// (recurring events often share one listing url). events.json comes first because it is the maintainer-verified
// layer; /hk/events.json keeps its own rule (hkevents.json first, see citySlice). Returns { events, updated_at, schema_version, sources: [{file, n, kept}] }.
export function mergeSources(idOf) {
  const seenIds = new Set(), seenUrls = new Set(), seenTs = new Set();
  const events = [], sources = [];
  let updated = null, schema_version;
  for (const src of listSources()) {
    let d;
    try { d = JSON.parse(readFileSync(join(ROOT, src.file), "utf8")); } catch { continue; }
    if (d.updated_at && (!updated || Date.parse(d.updated_at) > Date.parse(updated))) updated = d.updated_at;
    if (schema_version === undefined) schema_version = d.schema_version;
    const cid = sourceCityOf(src, idOf);
    const items = (d.events || []).filter((e) => e && e.title && e.url);
    const kept = items.filter((e) => !((e.id && seenIds.has(e.id)) || seenUrls.has(normUrl(e.url)) || seenTs.has(titleStart(e))));
    for (const e of items) { if (e.id) seenIds.add(e.id); seenUrls.add(normUrl(e.url)); seenTs.add(titleStart(e)); }
    for (const e of kept) { const id = cid(e); events.push(e.city_id === id ? e : withCityId(e, id)); }
    sources.push({ file: src.file, n: items.length, kept: kept.length });
  }
  return { events, updated_at: updated, schema_version, sources };
}

// Reads the city's base file (null when the city has none or the file is missing)
export function loadCityBase(c) {
  const f = CITY_BASE[c.id];
  if (!f) return null;
  try { return JSON.parse(readFileSync(join(ROOT, f), "utf8")); } catch { return null; }
}

// Per-city slice (/<city_id>/events.json): same shape as /events.json, only this city's events, each with city_id.
// base (optional, see CITY_BASE): its events come first; master events already in base are skipped (base wins).
export function citySlice(c, data, idOf, base = null) {
  const site = "https://yatslist.com";
  const own = (data.events || []).filter((e) => e && idOf(e) === c.id);
  let events = own, overlap = 0;
  if (base) {
    const head = (base.events || []).filter((e) => e && e.title && e.url);
    const ids = new Set(head.map((e) => e.id).filter(Boolean));
    const urls = new Set(head.map((e) => normUrl(e.url)));
    const ts = new Set(head.map(titleStart));
    const extra = own.filter((e) => !((e.id && ids.has(e.id)) || urls.has(normUrl(e.url)) || ts.has(titleStart(e))));
    overlap = own.length - extra.length;
    events = head.concat(extra);
  }
  const baseFile = base && CITY_BASE[c.id];
  const updated = [data.updated_at, base && base.updated_at].filter(Boolean).sort((a, b) => Date.parse(b) - Date.parse(a))[0] || null;
  const slice = {
    updated_at: updated,
    city: c.name,
    city_id: c.id,
    events: events.map((e) => (e.city_id === c.id ? e : { ...e, city_id: c.id })),
    schema_version: data.schema_version,
    attribution: {
      ...(data.attribution || {}),
      name: `Yat's List · ${c.name}活动清单`,
      url: c.page_url || (data.attribution && data.attribution.url) || `${site}/`,
    },
    source: baseFile ? `${site}/${baseFile}` : `${site}/events.json`,
  };
  if (baseFile) slice.sources = [`${site}/${baseFile}`, `${site}/events.json?city_id=${c.id}`];
  Object.defineProperty(slice, "stats", { value: { base: base ? events.length - (own.length - overlap) : 0, master: own.length, overlap }, enumerable: false });
  return slice;
}

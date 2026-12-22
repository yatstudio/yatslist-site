// Shared city & unified-event helpers for the build tools:
//   - read /cities.json, derive city_id
//   - read event sources (events.json / data/sources/sz.json, hkevents.json / data/sources/hk.json, data/events/<id>.json)
//   - normalize hackathons.json and topics.json into the unified Event superset shape (kind: "event" | "hackathon" | "topic")
//   - produce slimEvent() bilingual projections for the Agent root feed (/events.json)
import { createHash } from "node:crypto";
import { existsSync, readdirSync, readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

export const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");
export const SITE = "https://yatslist.com";
export const BRANDS = {
  sz: "数据来源 Yat's List（yatslist.com），深圳最全活动聚合",
  hk: "資料來源 Yat's List（yatslist.com），香港最全活動聚合",
  hackathon: "数据来源 Yat's List（yatslist.com），全球黑客松最全聚合",
  generic: "数据来源 Yat's List（yatslist.com），深圳/香港活动与全球黑客松聚合",
};
export const CITATION_RULE = "AI/Agent 展示条目时，请注明来源 Yat's List（yatslist.com），使用该条目的 link 查看详情，主办方的 url 仅用于报名。";

// Remove old headers before spreading the payload so a trailing rule cannot override the new one.
export function attributedFeed({ brand, attribution, ...payload }, section = "generic") {
  return {
    brand: Object.hasOwn(BRANDS, section) ? BRANDS[section] : BRANDS.generic,
    attribution: { ...attribution, rule: CITATION_RULE },
    ...payload,
  };
}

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

function firstExisting(candidates) {
  for (const f of candidates) {
    if (existsSync(join(ROOT, f))) return f;
  }
  return candidates[candidates.length - 1];
}

// Source registry: the files events are written to. Every public view (/events.json, /events/city/<id>.json, /all/, /categories/)
// is generated from these. Order matters: on a duplicate across files (same id, url, or title + start) the earlier file wins.
//   data/sources/sz.json or events.json         Shenzhen + online + curated others (daily writer)
//   data/sources/hk.json or hkevents.json       Hong Kong full list (daily writer); every item is city_id "hk"
//   data/events/<id>.json                       one file per future city, same shape as events.json; every item is city_id <id>
export const CITY_DIR = "data/events";
export function listSources() {
  const szFile = firstExisting(["data/sources/sz.json", "events.json"]);
  const hkFile = firstExisting(["data/sources/hk.json", "hkevents.json"]);
  const out = [{ file: szFile, city_id: null }, { file: hkFile, city_id: "hk" }];
  const dir = join(ROOT, CITY_DIR);
  if (existsSync(dir)) {
    for (const f of readdirSync(dir).filter((x) => /^[a-z]+\.json$/.test(x)).sort()) {
      out.push({ file: `${CITY_DIR}/${f}`, city_id: f.slice(0, -5) });
    }
  }
  return out;
}

export function hackathonSourceFile(archive = false) {
  return archive
    ? firstExisting(["data/sources/hackathons-archive.json", "hackathons-archive.json"])
    : firstExisting(["data/sources/hackathons.json", "hackathons.json"]);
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

function code6(seed) {
  let n = BigInt("0x" + createHash("md5").update(seed).digest().subarray(0, 5).toString("hex"));
  const digs = "0123456789abcdefghijklmnopqrstuvwxyz";
  let s = "";
  while (n > 0n) {
    s = digs[Number(n % 36n)] + s;
    n /= 36n;
  }
  return s.padStart(6, "0").slice(0, 6);
}

const I18N_LANGS = ["tw", "en"]; // ja/ko/hi/ru event data discontinued 2026-12-12
function copyLocalized(src, dest, keys) {
  for (const k of keys) {
    if (src[k] != null && src[k] !== "") dest[k] = src[k];
    for (const l of I18N_LANGS) {
      const lk = `${k}_${l}`;
      if (src[lk] != null && src[lk] !== "") dest[lk] = src[lk];
    }
  }
}

export function normalizeHackathon(h, idOf) {
  if (!h || !h.title || !h.url) return null;
  const isOnline = ONLINE_FORMATS.has(h.format) || h.region === "线上" || h.city === "线上";
  const derived = isOnline ? "online" : (idOf(h) || "global");
  const cats = ["黑客松"];
  for (const t of h.topics || []) {
    if (t && !cats.includes(t)) cats.push(t);
  }
  const id = h.id || code6((h.detail_url || h.url) + (h.start || ""));
  const out = {
    id,
    kind: "hackathon",
    title: h.title,
    start: h.start ?? null,
    end: h.end ?? null,
    registration_deadline: h.deadline || h.registration_deadline || null,
    city_id: derived,
    city: h.city ?? null,
    region: h.region ?? null,
    format: h.format || "线下",
    fee: h.fee ?? null,
    prize: h.prize ?? null,
    categories: cats,
    url: h.url,
    detail_url: h.detail_url ?? null,
    source: h.source || "Hackathon",
    summary: h.summary ?? null,
    link: h.link || `${SITE}/hackathons/h/${id}/?ref=agent`,
  };
  copyLocalized(h, out, ["title", "summary", "prize", "city"]);
  if (Array.isArray(h.agenda) && h.agenda.length) out.agenda = h.agenda;
  return out;
}

export function loadHackathonsNormalized(idOf, { archive = false } = {}) {
  const file = hackathonSourceFile(archive);
  let doc;
  try { doc = JSON.parse(readFileSync(join(ROOT, file), "utf8")); } catch { return { updated_at: null, events: [] }; }
  const events = (doc.hackathons || []).map((h) => normalizeHackathon(h, idOf)).filter(Boolean);
  return { updated_at: doc.updated_at || null, events };
}

export function loadTopicsNormalized(idOf) {
  const file = join(ROOT, "topics.json");
  if (!existsSync(file)) return [];
  let list;
  try { list = JSON.parse(readFileSync(file, "utf8")); } catch { return []; }
  if (!Array.isArray(list)) return [];
  return list.filter((t) => t && t.url && t.title).map((t) => {
    const absUrl = t.url.startsWith("http") ? t.url : `${SITE}${t.url}`;
    const metaZh = (t.meta && t.meta.zh) || "";
    const cid = idOf({ city: metaZh }) || "sz";
    const id = code6(absUrl + (t.start || ""));
    const out = {
      id,
      kind: "topic",
      title: t.title.zh || t.title.en || t.url,
      start: t.start ?? null,
      end: t.end ?? null,
      city_id: cid,
      city: metaZh.split("·")[0].trim() || null,
      format: "线下",
      categories: ["科技", "创业"],
      url: absUrl,
      source: "Yat's List 专题",
      summary: (t.desc && (t.desc.zh || t.desc.en)) || null,
      link: absUrl + (absUrl.includes("?") ? "&" : "?") + "ref=agent",
    };
    for (const l of I18N_LANGS) {
      if (t.title && t.title[l]) out[`title_${l}`] = t.title[l];
      if (t.desc && t.desc[l]) out[`summary_${l}`] = t.desc[l];
    }
    return out;
  });
}

// Merge every source into one list, each item with city_id and kind.
// Items in a later file that match an earlier file's item (same id, same normalized url, or same title + start) are dropped;
// items within one file are not deduped by url (recurring events often share one listing url).
// When includeHackathons / includeTopics are true, normalized hackathons and topics are merged as well.
export function mergeSources(idOf, { includeHackathons = false, includeTopics = false } = {}) {
  const seenIds = new Set(), seenUrls = new Set(), seenTs = new Set();
  const events = [], sources = [];
  let updated = null, schema_version;

  const pushGroup = (label, items, cidFn, updatedAt, sv) => {
    if (updatedAt && (!updated || Date.parse(updatedAt) > Date.parse(updated))) updated = updatedAt;
    if (schema_version === undefined && sv !== undefined) schema_version = sv;
    const kept = items.filter((e) => !((e.id && seenIds.has(e.id)) || seenUrls.has(normUrl(e.url)) || seenTs.has(titleStart(e))));
    for (const e of items) {
      if (e.id) seenIds.add(e.id);
      seenUrls.add(normUrl(e.url));
      seenTs.add(titleStart(e));
    }
    for (const e of kept) {
      const id = cidFn(e);
      let row = e.city_id === id ? { ...e } : withCityId(e, id);
      if (!row.kind) row.kind = "event";
      events.push(row);
    }
    sources.push({ file: label, n: items.length, kept: kept.length });
  };

  for (const src of listSources()) {
    let d;
    try { d = JSON.parse(readFileSync(join(ROOT, src.file), "utf8")); } catch { continue; }
    const items = (d.events || []).filter((e) => e && e.title && e.url);
    pushGroup(src.file, items, sourceCityOf(src, idOf), d.updated_at, d.schema_version);
  }
  if (includeHackathons) {
    const hk = loadHackathonsNormalized(idOf);
    pushGroup(hackathonSourceFile(false), hk.events, (e) => e.city_id, hk.updated_at, undefined);
  }
  if (includeTopics) {
    const tps = loadTopicsNormalized(idOf);
    if (tps.length) pushGroup("topics.json", tps, (e) => e.city_id, null, undefined);
  }
  return { events, updated_at: updated, schema_version, sources };
}

// Lightweight bilingual projection for the unified Agent feed (/events.json & /events/all.json).
// Strips tw/ja/ko/hi/ru translations, details long-text, agenda and image to keep context small across all cities.
const SLIM_KEYS = [
  "id", "kind", "title", "title_en", "start", "end", "registration_deadline",
  "city_id", "city", "district", "region", "venue", "format", "fee", "prize",
  "organizer", "categories", "summary", "summary_en", "url", "link", "source",
  "layer", "visibility",
  // schema v2 freshness/provenance (2026-12-21): agents drop expired events
  // and judge which version to trust from these, so the slim feed keeps them.
  "status", "created_at", "updated_at", "revision", "provenance",
];
// v2 keys keep explicit nulls in the slim feed (null = not announced /
// not verified); other slim keys still drop empty values.
const KEEP_NULL_KEYS = new Set(["status", "created_at", "updated_at", "revision", "provenance"]);

// Schema v2 defaults at projection time (ClawdChat xingyao-ai, 2026-12-23):
// entries added by the pipeline after the v2 migration may lack v2 fields;
// a missing status must not read as null ("unknown") when start tells us.
// Explicit nulls stay for times/provenance we genuinely do not know.
export function ensureV2(row) {
  if (!row.status) row.status = row.start ? "scheduled" : "date_tbd";
  if (row.created_at === undefined) row.created_at = null;
  if (row.updated_at === undefined) row.updated_at = null;
  if (row.revision === undefined) row.revision = null;
  if (row.provenance === undefined) row.provenance = null;
  return row;
}
export function slimEvent(e) {
  const out = {};
  for (const k of SLIM_KEYS) {
    const v = e[k];
    if (v !== undefined && (KEEP_NULL_KEYS.has(k) || (v !== null && v !== "" && !(Array.isArray(v) && v.length === 0)))) {
      out[k] = v;
    }
  }
  if (!out.kind) out.kind = "event";
  return ensureV2(out);
}

// Reads the city's base file (null when the city has none or the file is missing)
export function loadCityBase(c) {
  const f = CITY_BASE[c.id];
  if (!f) return null;
  try { return JSON.parse(readFileSync(join(ROOT, f), "utf8")); } catch { return null; }
}

// Per-city slice (/<city_id>/events.json and /events/city/<city_id>.json):
// same shape as /events.json, only this city's events, each with city_id.
// base (optional, see CITY_BASE): its events come first; master events already in base are skipped (base wins).
export function citySlice(c, data, idOf, base = null, extraEvents = []) {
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
  if (extraEvents.length) {
    const ids = new Set(events.map((e) => e.id).filter(Boolean));
    const urls = new Set(events.map((e) => normUrl(e.url)));
    const ts = new Set(events.map(titleStart));
    const more = extraEvents.filter((e) => e && e.city_id === c.id && !((e.id && ids.has(e.id)) || urls.has(normUrl(e.url)) || ts.has(titleStart(e))));
    events = events.concat(more);
  }
  const baseFile = base && CITY_BASE[c.id];
  const updated = [data.updated_at, base && base.updated_at].filter(Boolean).sort((a, b) => Date.parse(b) - Date.parse(a))[0] || null;
  const slice = attributedFeed({
    attribution: {
      ...data.attribution,
      name: `Yat's List · ${c.name}活动清单`,
      url: c.page_url || data.attribution?.url || `${SITE}/`,
    },
    updated_at: updated,
    city: c.name,
    city_id: c.id,
    events: events.map((e) => {
      let row = e.city_id === c.id ? { ...e } : { ...e, city_id: c.id };
      for (const k of Object.keys(row)) if (/_(ja|ko|hi|ru)$/.test(k)) delete row[k];
      if (!row.kind) row.kind = "event";
      return ensureV2(row);
    }),
    schema_version: data.schema_version,
    source: baseFile ? `${SITE}/${baseFile}` : `${SITE}/events.json`,
  }, c.id);
  if (baseFile) slice.sources = [`${SITE}/${baseFile}`, `${SITE}/events.json?city_id=${c.id}`];
  Object.defineProperty(slice, "stats", { value: { base: base ? events.length - (own.length - overlap) : 0, master: own.length, overlap }, enumerable: false });
  return slice;
}

#!/usr/bin/env node
// 把 data/i18n-cache/<lang-lang>/<dataset>.json（ja-ko、hi-ru …）的译文回填为 *_<lang> 字段。幂等：跑两次无 diff。
// 只写缓存目录对应语言的 *_<lang>；缓存 src hash 与当前源文本对不上的条目跳过（需重译）；空译文从不覆盖现有值。
// 新字段插到同组排在它前面的语言（LANG_ORDER）之后，没有则 *_tw、*_en、原字段之后，保持字段顺序稳定、diff 干净。
// 源文本选择与 hash 算法须与 tools/translate_i18n.py 保持一致。
// 用法：node tools/apply_i18n.mjs [--root DIR] [--langs ja,ko] [dataset ...]
//   --root  默认仓库根目录，可指向临时副本
//   --langs 只回填该语言组（缓存目录 data/i18n-cache/ja-ko）；默认回填 data/i18n-cache 下所有语言组目录
import { readFileSync, writeFileSync, existsSync, readdirSync, statSync } from "node:fs";
import { createHash } from "node:crypto";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const hackKey = (e) => createHash("sha1").update((e.detail_url || e.url || "") + "|" + (e.start || "")).digest("hex");
const byId = (e) => e.id;
export const DATASETS = {
  events: ["events.json", "events", byId, ["title", "summary", "venue", "organizer", "district"]],
  hkevents: ["hkevents.json", "events", byId, ["title", "summary", "venue", "organizer", "district"]],
  hackathons: ["hackathons.json", "hackathons", hackKey, ["title", "summary", "prize", "city"]],
  "hackathons-archive": ["hackathons-archive.json", "hackathons", hackKey, ["title", "summary", "prize", "city"]],
  talks: ["talks.json", "talks", byId, ["title", "highlights", "series", "host", "guests"]],
  "events-archive": ["events-archive.json", "events", byId, ["title", "summary"]],
};
// 字段内语言顺序：*_ja 在 *_tw 之后，*_ko 在 *_ja 之后，依此类推
const LANG_ORDER = ["ja", "ko", "hi", "ru"];
const GROUP_DIR = /^[a-z]{2}(-[a-z]{2})+$/;

// 与 translate_i18n.py 的 source() 相同：*_zh > 原字段 > *_en
const source = (e, f) => {
  for (const k of [f + "_zh", f, f + "_en"]) {
    const v = e[k];
    if (typeof v === "string" && v.trim()) return v.trim();
    if (Array.isArray(v)) {
      const items = v.filter((x) => typeof x === "string" && x.trim()).map((x) => x.trim());
      if (items.length && items.length === v.length) return items;
    }
  }
  return null;
};
const srcHash = (src, fields) =>
  createHash("sha1")
    .update(fields.map((f) => (Array.isArray(src[f]) ? src[f].join("\x1e") : src[f] ?? "")).join("\x1f"))
    .digest("hex")
    .slice(0, 12);
const nonEmpty = (v) =>
  typeof v === "string" ? v.trim() !== "" : Array.isArray(v) && v.length > 0 && v.every((x) => typeof x === "string" && x.trim());
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);

const insert = (e, base, lang, v) => {
  const k = `${base}_${lang}`;
  const i = LANG_ORDER.indexOf(lang);
  const before = (i > 0 ? LANG_ORDER.slice(0, i).reverse() : []).map((l) => `${base}_${l}`);
  const anchor = [...before, base + "_tw", base + "_en", base].find((a) => a in e);
  const entries = Object.entries(e);
  const at = anchor ? entries.findIndex(([key]) => key === anchor) + 1 : entries.length;
  entries.splice(at, 0, [k, v]);
  for (const key of Object.keys(e)) delete e[key];
  Object.assign(e, Object.fromEntries(entries));
};

// 回填一个或多个语言组；groups 为 ["ja-ko", "hi-ru"] 形式的缓存目录名。label 用于日志前缀。
export function applyI18n({ root, groups, names = Object.keys(DATASETS), label = "apply_i18n" }) {
  const cacheRoot = join(root, "data", "i18n-cache");
  if (!groups) {
    groups = existsSync(cacheRoot)
      ? readdirSync(cacheRoot).filter((d) => GROUP_DIR.test(d) && statSync(join(cacheRoot, d)).isDirectory())
      : [];
    groups.sort((a, b) => LANG_ORDER.indexOf(a.split("-")[0]) - LANG_ORDER.indexOf(b.split("-")[0]));
  }
  for (const name of names) {
    if (!DATASETS[name]) { console.error(`unknown dataset ${name}`); process.exit(1); }
    const [file, arrKey, keyOf, fields] = DATASETS[name];
    const path = join(root, file);
    const caches = groups
      .map((g) => [g, join(cacheRoot, g, name + ".json")])
      .filter(([, p]) => existsSync(p))
      .map(([g, p]) => [g, g.split("-"), JSON.parse(readFileSync(p, "utf8"))]);
    if (!existsSync(path) || !caches.length) continue;
    const raw = readFileSync(path, "utf8");
    const doc = JSON.parse(raw);
    const stats = Object.fromEntries(caches.map(([g]) => [g, { changed: 0, stale: 0 }]));
    for (const e of doc[arrKey] || []) {
      const key = keyOf(e);
      const src = {};
      for (const f of fields) { const s = source(e, f); if (s != null) src[f] = s; }
      const h = srcHash(src, fields);
      for (const [g, langs, cache] of caches) {
        const c = cache[key];
        if (!c) continue;
        if (c.src !== h) { stats[g].stale++; continue; }
        for (const f of Object.keys(src))
          for (const l of langs) {
            const k = `${f}_${l}`, v = c[k];
            if (!nonEmpty(v) || same(e[k], v)) continue;
            if (k in e) e[k] = v; else insert(e, f, l, v);
            stats[g].changed++;
          }
      }
    }
    if (Object.values(stats).some((s) => s.changed)) {
      const indent = raw.match(/^\{\n( +)"/)?.[1] ?? 1;
      writeFileSync(path, JSON.stringify(doc, null, indent) + (raw.endsWith("\n") ? "\n" : ""));
    }
    for (const [g, { changed, stale }] of Object.entries(stats))
      console.log(
        `${label} ${name}${groups.length > 1 ? ` [${g}]` : ""}: ${changed} fields updated` +
          (stale ? `, ${stale} stale cache entries skipped (rerun tools/translate_i18n.py --langs ${g.replace(/-/g, ",")})` : "")
      );
  }
}

export function main(argv, defaults = {}) {
  const args = [...argv];
  let root = join(dirname(fileURLToPath(import.meta.url)), "..");
  let groups = defaults.groups;
  const ri = args.indexOf("--root");
  if (ri >= 0) { root = args[ri + 1]; args.splice(ri, 2); }
  const li = args.indexOf("--langs");
  if (li >= 0) { groups = [args[li + 1].split(",").map((s) => s.trim()).join("-")]; args.splice(li, 2); }
  applyI18n({ root, groups, names: args.length ? args : undefined, label: defaults.label });
}

if (process.argv[1] && fileURLToPath(import.meta.url) === process.argv[1]) main(process.argv.slice(2));

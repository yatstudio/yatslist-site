#!/usr/bin/env python3
"""多语言翻译：为活动、黑客松、谈话录生成 *_<lang> 译文（默认日文 / 韩文 *_ja / *_ko），写入缓存（不改数据 JSON）。

数据集与字段（源文本优先简体中文 *_zh / 原字段，缺失时回退 *_en）：
  events          events.json             键 id   title summary venue organizer district
  hkevents        hkevents.json           键 id   title summary venue organizer district
  hackathons      hackathons.json         键 sha1((detail_url or url) + "|" + start)   title summary prize city
  hackathons-archive  hackathons-archive.json（存在时）同上
  talks           talks.json              键 id   title highlights(列表) series host guests(字符串列表)
  events-archive  events-archive.json     键 id   title summary

语言组（--langs，默认 ja,ko）：缓存目录为语言代码用 "-" 连接，
  --langs ja,ko -> data/i18n-cache/ja-ko/<dataset>.json   字段 title_ja, title_ko, ...
  --langs hi,ru -> data/i18n-cache/hi-ru/<dataset>.json   字段 title_hi, title_ru, ...
缓存格式：key -> {src: 源文本 hash, <field>_<lang>, ...}。
源文本变了才重译；每个批次完成后原子写盘，中断后重跑会接着做。
回填由 tools/apply_i18n.mjs 完成（hash 算法须与之保持一致；tools/apply_i18n_jako.mjs 是其 ja,ko 包装）。

引擎：默认 `claude -p --model sonnet`（stdin 读提示词、stdout 出 JSON），可用 HK_I18N_CMD 覆盖。

用法：python3 tools/translate_i18n.py [--langs hi,ru] [--datasets events,talks] [--batch 15] [--jobs 6] [--limit N] [--dry-run]
"""
import argparse
import concurrent.futures as cf
import hashlib
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CMD = os.environ.get("HK_I18N_CMD", "claude -p --model sonnet")
# 当前语言组与缓存目录，由 main() 按 --langs 设置
LANGS = ("ja", "ko")
CACHE_DIR = os.path.join(ROOT, "data", "i18n-cache", "-".join(LANGS))
LANG_NAMES = {"ja": "Japanese", "ko": "Korean", "hi": "Hindi", "ru": "Russian"}

KANA = re.compile(r"[\u3040-\u30ff\u31f0-\u31ff\uff66-\uff9f]")
KANJI = re.compile(r"[\u3400-\u9fff]")
HANGUL = re.compile(r"[\uac00-\ud7af\u1100-\u11ff\u3130-\u318f]")
DEVANAGARI = re.compile(r"[\u0900-\u097f]")
CYRILLIC = re.compile(r"[\u0400-\u04ff]")
SCRIPT = {"hi": DEVANAGARI, "ru": CYRILLIC}
PAREN = re.compile(r"[（(][^（()）]*[)）]")
NAME_FIELDS = {"venue", "organizer", "host", "guests", "series", "district", "city"}
PURE_ZH = re.compile(r"[\u3400-\u9fff·・]{1,12}")
RATE_LIMIT = re.compile(r"rate.?limit|usage limit|429|overloaded|too many requests|limit reached", re.I)


def hack_key(e):
    return hashlib.sha1(((e.get("detail_url") or e.get("url") or "") + "|" + (e.get("start") or "")).encode("utf-8")).hexdigest()


# name: (文件, 数组键, 取键函数, 字段列表)。列表字段（highlights / guests）逐项翻译。
DATASETS = {
    "events": ("events.json", "events", lambda e: e.get("id"), ["title", "summary", "venue", "organizer", "district"]),
    "hkevents": ("hkevents.json", "events", lambda e: e.get("id"), ["title", "summary", "venue", "organizer", "district"]),
    "hackathons": ("hackathons.json", "hackathons", hack_key, ["title", "summary", "prize", "city"]),
    "hackathons-archive": ("hackathons-archive.json", "hackathons", hack_key, ["title", "summary", "prize", "city"]),
    "talks": ("talks.json", "talks", lambda e: e.get("id"), ["title", "highlights", "series", "host", "guests"]),
    "events-archive": ("events-archive.json", "events", lambda e: e.get("id"), ["title", "summary"]),
}
LONG = {"summary", "highlights"}  # 长文本：日文译文必须含假名（排除原样照搬的中文）
NON_LATIN = re.compile(r"[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]")


def keep_ok(v, src, f):
    """可保留拉丁原文：不含字母的金额（"$8,000"），或源文本无中日韩文字的短字段
    （"COCO Park"、"Speed Demon 2026"、"Matt Hougan（Bitwise）"）；此时只要求译文没混进汉字。
    标点可被规范化（（） -> ()、、 -> ,），所以不要求与源文本逐字相同。"""
    if v == src and not re.search(r"[^\W\d_]", src):
        return True
    return f not in LONG and not NON_LATIN.search(src) and not KANJI.search(v)


def source(e, f):
    """字段源文本：*_zh > 原字段 > *_en。字符串返回 str，列表返回 list[str]；无内容返回 None。"""
    for k in (f + "_zh", f, f + "_en"):
        v = e.get(k)
        if isinstance(v, str) and v.strip():
            return v.strip()
        if isinstance(v, list):
            items = [x.strip() for x in v if isinstance(x, str) and x.strip()]
            if items and len(items) == len(v):
                return items
    return None


def sources(e, fields):
    return {f: s for f in fields if (s := source(e, f)) is not None}


def src_hash(src, fields):
    parts = []
    for f in fields:
        v = src.get(f)
        parts.append("\x1e".join(v) if isinstance(v, list) else (v or ""))
    return hashlib.sha1("\x1f".join(parts).encode("utf-8")).hexdigest()[:12]


def zh_name_ok(v, src, f, lang):
    """hi / ru 中汉字的唯一例外：源字段是纯中文专名（人名、场馆名等短名称字段），
    无译法时原样保留，或音译后在括号里附原文（"Шэнь Ичэн (沈以诚)"）。提示词要求优先纯音译。"""
    if f not in NAME_FIELDS or not PURE_ZH.fullmatch(src):
        return False
    rest = PAREN.sub("", v)
    return v == src or (not NON_LATIN.search(rest) and bool(SCRIPT[lang].search(rest)))


def valid_script(v, src, f, lang):
    """hi 须含天城文、ru 须含西里尔文；除 zh_name_ok 的例外外不得含中日韩文字。"""
    if zh_name_ok(v, src, f, lang):
        return True
    if NON_LATIN.search(v):
        return False
    # 短专名字段可用拉丁写法（"火币 HTX" -> "Huobi HTX"）
    if f in NAME_FIELDS and len(v) <= 40 and not re.search(r"[^\x00-\u024f\u2000-\u206f]", v):
        return True
    return bool(SCRIPT[lang].search(v))


def valid_text(v, src, f, lang):
    if not isinstance(v, str) or not v.strip():
        return False
    if keep_ok(v.strip(), src, f):
        return True
    if lang in SCRIPT:
        return valid_script(v.strip(), src, f, lang)
    if lang == "ko":
        return bool(HANGUL.search(v))
    if f in LONG and len(src) > 15:  # 极短摘要（"$20，2 小时"→"20ドル、2時間"）可能只剩汉字
        return bool(KANA.search(v))
    return bool(KANA.search(v) or KANJI.search(v))


def valid(v, src, f, lang):
    if isinstance(src, list):
        return isinstance(v, list) and len(v) == len(src) and all(valid_text(x, s, f, lang) for x, s in zip(v, src))
    return valid_text(v, src, f, lang)


PROMPT = """You translate event listings (tech events, meetups, hackathons, talk notes) from a Shenzhen / Hong Kong city guide into Japanese and Korean.
Each input item has an "id" and source fields (mostly Simplified Chinese, sometimes English). For EVERY source field X produce X_ja (natural Japanese) and X_ko (natural Korean).
Rules:
- Translate the meaning faithfully into fluent, natural Japanese / Korean. Do not add, drop or invent facts. Do not summarise.
- Keep brand, product, company, organisation, project and event-series names, person names and @handles, URLs, numbers, prices, currency symbols/amounts and dates/times unchanged (you may add a short Japanese/Korean descriptor if the source is only a name, e.g. "ETHGlobal Bangkok" -> "ETHGlobal Bangkok ハッカソン" / "ETHGlobal Bangkok 해커톤").
- Chinese person names: keep the original characters in Japanese; in Korean write the Hangul reading followed by the original in parentheses, e.g. 沈以诚 -> 심이성(沈以诚). Latin names and @handles stay as-is.
- Venue: translate descriptive parts (building, hall, floor, district, "conference center"), keep proper nouns recognisable. Place names: use the standard Japanese reading (深圳 -> 深セン, 福田区 -> 福田区, 香港 -> 香港) and standard Korean (深圳 -> 선전, 福田区 -> 푸톈구, 香港 -> 홍콩). "线上" -> "オンライン" / "온라인".
- Japanese output must be Japanese (with kana), never untranslated Chinese; Korean names in the source get a katakana reading in Japanese. Korean output must be written in Hangul; Chinese-character names get a Hangul reading with the original in parentheses.
- Fields given as arrays (highlights, guests) must be returned as arrays of the same length, same order, one translation per element.
- Keep punctuation style natural for each language; keep bracket markers like 【已延期】 translated (e.g. 【延期】 / [연기]).
- ALWAYS output both X_ja and X_ko for every source field, even when the text stays identical (e.g. a Latin brand or venue name like "COCO Park"). Never omit a field or an item.
Output ONLY one JSON object mapping each item "id" to an object with the *_ja and *_ko fields. No markdown fences, no commentary.

Input:
"""

PROMPT_HIRU = """You translate event listings (tech events, meetups, hackathons, talk notes) from a Shenzhen / Hong Kong city guide into Hindi and Russian.
Each input item has an "id" and source fields (mostly Simplified Chinese, sometimes English). For EVERY source field X produce X_hi (natural Hindi in Devanagari script) and X_ru (natural Russian in Cyrillic script).
Rules:
- Translate the meaning faithfully into fluent, natural Hindi / Russian. Do not add, drop or invent facts. Do not summarise.
- Keep Latin-script brand, product, company, organisation, project and event-series names, person names and @handles, URLs, numbers, prices, currency symbols/amounts and dates/times unchanged (you may add a short Hindi/Russian descriptor if the source is only a name, e.g. "ETHGlobal Bangkok" -> "ETHGlobal Bangkok हैकथॉन" / "Хакатон ETHGlobal Bangkok").
- NEVER output Chinese characters (not even in parentheses). Chinese person names: transliterate only (Hindi: Devanagari from pinyin; Russian: Palladius system), e.g. 沈以诚 -> शेन यीचेंग / Шэнь Ичэн; "沈以诚 @shenshenyicheng" -> "Шэнь Ичэн @shenshenyicheng". Chinese organisation / venue names are translated or transliterated, never copied.
- Venue: translate descriptive parts (building, hall, floor, district, "conference center"), keep proper nouns recognisable. Place names: use the standard Hindi / Russian names (深圳 -> शेनझेन / Шэньчжэнь, 福田区 -> फ़ुतियान ज़िला / район Футянь, 香港 -> हांगकांग / Гонконг). "线上" -> "ऑनलाइन" / "Онлайн".
- Hindi output must be written in Devanagari; Russian output must be written in Cyrillic (Latin brand names inside are fine).
- Fields given as arrays (highlights, guests) must be returned as arrays of the same length, same order, one translation per element.
- Keep punctuation natural for each language (use Latin punctuation, not Chinese full-width punctuation); translate bracket markers like 【已延期】 (e.g. [स्थगित] / [Перенесено]).
- ALWAYS output both X_hi and X_ru for every source field, even when the text stays identical (e.g. a Latin brand or venue name like "COCO Park"). Never omit a field or an item.
Output ONLY one JSON object mapping each item "id" to an object with the *_hi and *_ru fields. No markdown fences, no commentary.

Input:
"""
PROMPTS = {("ja", "ko"): PROMPT, ("hi", "ru"): PROMPT_HIRU}

_rl_lock = threading.Lock()
_rl_until = [0.0]
WORKDIR = tempfile.mkdtemp(prefix="i18n-")  # 引擎在仓库外运行，避免加载仓库上下文


def log(msg):
    sys.stderr.write(time.strftime("%H:%M:%S ") + msg + "\n")
    sys.stderr.flush()


def call_engine(items):
    prompt = PROMPTS[LANGS] + json.dumps(items, ensure_ascii=False)
    attempt = backoffs = 0
    while attempt < 3:
        wait = _rl_until[0] - time.time()
        if wait > 0:
            time.sleep(wait)
        try:
            p = subprocess.run(shlex.split(CMD), input=prompt, capture_output=True, text=True, timeout=900, cwd=WORKDIR)
            out, err, rc = p.stdout, p.stderr, p.returncode
        except subprocess.TimeoutExpired:
            out, err, rc = "", "timeout", -1
        i, j = out.find("{"), out.rfind("}")
        if rc == 0 and i >= 0 and j > i:
            try:
                return json.loads(out[i : j + 1])
            except json.JSONDecodeError:
                pass
        tail = (err or out)[-300:].strip()
        if RATE_LIMIT.search(err + out[-500:]) and backoffs < 12:
            delay = min(60 * 2 ** backoffs, 900)
            backoffs += 1
            with _rl_lock:
                _rl_until[0] = max(_rl_until[0], time.time() + delay)
            log(f"rate limited, backing off {delay}s: {tail}")
            continue
        attempt += 1
        log(f"engine attempt {attempt} failed (rc={rc}): {tail}")
    return {}


class Dataset:
    def __init__(self, name):
        self.name = name
        fn, arr, keyf, fields = DATASETS[name]
        self.path = os.path.join(ROOT, fn)
        self.fields = fields
        self.cache_path = os.path.join(CACHE_DIR, name + ".json")
        self.cache = json.load(open(self.cache_path, encoding="utf-8")) if os.path.exists(self.cache_path) else {}
        self.lock = threading.Lock()
        self.items = []  # (key, src, need)
        self.stats = {"items": 0, "todo": 0, "ok": 0, "failed": 0}
        self.failures = []
        if not os.path.exists(self.path):
            self.exists = False
            return
        self.exists = True
        seen = set()
        for e in json.load(open(self.path, encoding="utf-8")).get(arr) or []:
            k = keyf(e)
            src = sources(e, fields)
            if not k or not src or k in seen:
                continue
            seen.add(k)
            self.stats["items"] += 1
            h = src_hash(src, fields)
            c = self.cache.get(k)
            need = [f for f in src if not (c and c.get("src") == h and all(f"{f}_{l}" in c for l in LANGS))]
            if need:
                self.items.append((k, src, need))

    def save(self):
        os.makedirs(CACHE_DIR, exist_ok=True)
        tmp = self.cache_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(dict(sorted(self.cache.items())), f, ensure_ascii=False, indent=1)
            f.write("\n")
        os.replace(tmp, self.cache_path)

    def merge(self, batch, res):
        """把通过校验的译文写入缓存；返回仍缺失的 (key, src, need)。调用方持锁。"""
        missing = []
        for k, src, need in batch:
            r = res.get(k) if isinstance(res.get(k), dict) else {}
            h = src_hash(src, self.fields)
            c = self.cache.get(k)
            if not c or c.get("src") != h:
                c = {"src": h}
            left = []
            for f in need:
                for lang in LANGS:
                    v = r.get(f"{f}_{lang}")
                    if isinstance(v, str):
                        v = v.strip()
                    elif isinstance(v, list):
                        v = [x.strip() if isinstance(x, str) else x for x in v]
                    if valid(v, src[f], f, lang):
                        c[f"{f}_{lang}"] = v
                    elif f not in left:
                        left.append(f)
            if len(c) > 1:
                self.cache[k] = c
            if left:
                missing.append((k, src, left))
        return missing


def run_batch(ds, batch):
    def payload(b):
        return [dict(id=k, **{f: src[f] for f in need}) for k, src, need in b]

    res = call_engine(payload(batch))
    with ds.lock:
        missing = ds.merge(batch, res)
        ds.save()
    if missing:
        log(f"[{ds.name}] {len(missing)} item(s) invalid/missing, retrying once")
        res = call_engine(payload(missing))
        with ds.lock:
            missing = ds.merge(missing, res)
            ds.save()
    with ds.lock:
        ds.stats["failed"] += len(missing)
        ds.stats["ok"] += len(batch) - len(missing)
        for k, src, left in missing:
            ds.failures.append((k, left))
            log(f"[{ds.name}] FAILED {k}: {','.join(left)} | {str(src.get('title', ''))[:60]}")
    return len(batch) - len(missing), len(missing)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--langs", default="ja,ko", help="语言组：" + " | ".join(",".join(k) for k in PROMPTS))
    ap.add_argument("--datasets", default=",".join(DATASETS))
    ap.add_argument("--batch", type=int, default=15)
    ap.add_argument("--jobs", type=int, default=6)
    ap.add_argument("--max-chars", type=int, default=4000, help="每批源文本字数上限")
    ap.add_argument("--limit", type=int, default=0, help="每个数据集最多处理 N 条（测试用）")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()

    global LANGS, CACHE_DIR
    LANGS = tuple(x.strip() for x in a.langs.split(",") if x.strip())
    if LANGS not in PROMPTS:
        sys.exit(f"unsupported --langs {a.langs} (supported: {', '.join(','.join(k) for k in PROMPTS)})")
    CACHE_DIR = os.path.join(ROOT, "data", "i18n-cache", "-".join(LANGS))
    log(f"langs={','.join(LANGS)} cache={os.path.relpath(CACHE_DIR, ROOT)}")

    t0 = time.time()
    dss = []
    for name in a.datasets.split(","):
        if name not in DATASETS:
            sys.exit(f"unknown dataset {name}")
        ds = Dataset(name)
        if not ds.exists:
            log(f"[{name}] {DATASETS[name][0]} not found, skipped")
            continue
        if a.limit:
            ds.items = ds.items[: a.limit]
        ds.stats["todo"] = len(ds.items)
        log(f"[{name}] {ds.stats['items']} items, {len(ds.items)} need translation")
        dss.append(ds)
    if a.dry_run:
        return

    # 按条数（--batch）和源文本字数（--max-chars）切批；长文本（talks）的批次先跑，避免拖尾
    jobs = []
    for ds in dss:
        cur, size = [], 0
        for it in ds.items:
            n = len(json.dumps({f: it[1][f] for f in it[2]}, ensure_ascii=False))
            if cur and (len(cur) >= a.batch or size + n > a.max_chars):
                jobs.append((ds, cur, size))
                cur, size = [], 0
            cur.append(it)
            size += n
        if cur:
            jobs.append((ds, cur, size))
    jobs.sort(key=lambda j: -j[2])
    jobs = [(ds, b) for ds, b, _ in jobs]
    done = 0
    with cf.ThreadPoolExecutor(a.jobs) as ex:
        futs = {ex.submit(run_batch, ds, b): ds for ds, b in jobs}
        for fu in cf.as_completed(futs):
            done += 1
            ok, bad = fu.result()
            log(f"batch {done}/{len(jobs)} [{futs[fu].name}]: {ok} ok, {bad} failed")

    log(f"done in {time.time() - t0:.0f}s")
    for ds in dss:
        s = ds.stats
        log(f"SUMMARY {ds.name}: items={s['items']} todo={s['todo']} translated={s['ok']} failed={s['failed']} cached={len(ds.cache)}")
    try:
        os.rmdir(WORKDIR)
    except OSError:
        pass


if __name__ == "__main__":
    main()

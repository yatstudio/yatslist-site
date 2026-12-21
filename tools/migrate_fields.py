#!/usr/bin/env python3
"""
Yat's List events.json schema v2 idempotent field migration script (Phase A).

Reads a Shenzhen events.json file (default: materials/events.json) and produces
a schema v2 migrated JSON file (default: out/events.migrated.json) with:
  - Per-event fields: status, created_at, updated_at, revision, provenance
  - Explicit null for missing schema-v2 required fields (registration_deadline, submitted_by)
  - All existing factual fields, legacy `source` / `submitted_by`, and i18n fields untouched
  - Strictly mechanical `provenance.verified_at` backfill from `source` only (no fabricated timestamps)
  - Idempotent execution & `--check` dry-run mode (exits 0 if already up-to-date, 1 if changes needed)

Usage:
  python3 out/migrate_fields.py --input materials/events.json --output out/events.migrated.json
  python3 out/migrate_fields.py --input out/events.migrated.json --check
"""

from __future__ import annotations

import argparse
import copy
import datetime
import json
import re
import sqlite3
import sys
from collections import Counter
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

SCHEMA_V2_URL = "https://yatslist.com/schema/events.v2.json"

# ---------------------------------------------------------------------------
# Curated domain lookup table for provenance.url_kind (PLAN.md §2.5)
# Uncertain / generic / mirror / social / form domains are deliberately omitted
# so they fall back to "unknown" for manual spot-check by yat.
# ---------------------------------------------------------------------------

# Domains (exact host or suffix match) where URL is an organizer official page
# or an organizer-created ticketing / event page / WeChat official account article.
OFFICIAL_EXACT_HOSTS: set[str] = {
    # Ticketing & event platforms where organizers publish their own event pages
    "www.huodongxing.com",
    "huodongxing.com",
    "detail.damai.cn",
    "damai.cn",
    "www.showstart.com",
    "showstart.com",
    "luma.com",
    "lu.ma",
    "ra.co",
    "www.meetup.com",
    "meetup.com",
    "mp.weixin.qq.com",
    # Organizer-owned websites / university & official competition domains verified in dataset
    "a.wearesellers.com",              # 知无不言同城会官方报名页
    "aais.nankai.edu.cn",              # 南开大学前沿交叉学科研究院
    "ai.szu.edu.cn",                   # 深圳大学人工智能学院官方页
    "aipay.alipay.com",                # 支付宝AI付官网
    "carc.hitsz.edu.cn",               # 哈工大（深圳）官方通知
    "en.innoxsz.com",                  # 深圳创新院 InnoX 官网
    "fairylakecompetition.cuhk.edu.cn",# 港中深大赛官网
    "haven.hackclub.com",              # Hack Club Haven 官网
    "ic-emcc.org",                     # EMC² 会议官网
    "juejin.cn",                       # 稀土掘金官网
    "math.sustech.edu.cn",             # 南方科技大学数学系大讲堂
    "sustech.edu.cn",                  # 南方科技大学学术讲座
    "thefuturefactory.ai",             # Future Factory 官网
    "unicornnext.com",                 # Unicorn Next 赛事官网
    "worldengineeringday.net",         # WFEO 官方赛事页
    "www.52audio.com",                 # 我爱音频网官网
    "www.chaihuo.org",                 # 柴火创客空间官网
    "www.cibe.cn",                     # CIBE 美博会主办官网
    "www.dscexpo-sz.com",              # DSC Expo 官方页
    "www.icigp.org",                   # ICIGP 会议官网
    "www.imetro.org.cn",               # iMetro 官网
    "www.isle.org.cn",                 # ISLE 官网
    "www.ledchina.com",                # LED CHINA 官网
    "www.liaoyehack.top",              # 燎野官网
    "www.ln.edu.hk",                   # 岭南大学官网
    "www.shenzhenmakers.com",          # SZDIY 自家活动日历
    "www.tenclass.com",                # 十方融海活动页
    "www.w3.org",                      # W3C 官网
    "www.woshipm.com",                 # 人人都是产品经理官网
    "x2robot.com",                     # 自变量机器人官网
}

OFFICIAL_HOST_SUFFIXES: tuple[str, ...] = (
    ".hudongba.com",                   # 互动吧活动页 (h5-party-*.hudongba.com)
    ".devpost.com",                    # Devpost 官方黑客松页 (e.g. paypalaihackathon.devpost.com)
)

# Domains known to be third-party aggregators, listings, reposts, or news summaries.
AGGREGATOR_EXACT_HOSTS: set[str] = {
    "szmeetups.com",                   # SZMeetups 第三方汇总站
    "www.szmeetups.com",
    "m.bendibao.com",                  # 深圳本地宝汇总
    "sz.bendibao.com",                 # 深圳本地宝汇总
    "www.10100.com",                   # 大数跨境文章页（PLAN §2.5 点名示例）
    "10100.com",
    "www.szhuodong.com",               # 深圳活动网汇总
    "szhuodong.com",
    "hack123.henryht.sh",              # 黑123 黑客松聚合站
    "www.hkcd.com",                    # 香港商报新闻报道转载
}

AGGREGATOR_HOST_SUFFIXES: tuple[str, ...] = (
    ".bendibao.com",
)

# ---------------------------------------------------------------------------
# Regexes for mechanical parsing of legacy `source` text
# ---------------------------------------------------------------------------

# 1) Strict SCHEMA.md pattern: "YYYY-MM-DD 核实"
RE_VERIFIED_STRICT = re.compile(r"(\d{4}-\d{2}-\d{2})\s*核实")
# 2) Extended mechanical variants where a date is explicitly paired with 核实:
#    - "2026-10-30 抓取核实", "2026-12-01 浏览器核实", "2026-12-19 深挖核实"
#    - "详情页核实，2026-12-10", "实访核实，2026-12-09", "基本信息页核实（2026-12-13）"
RE_VERIFIED_EXT_BEFORE = re.compile(r"(\d{4}-\d{2}-\d{2})\s*(?:抓取|浏览器|深挖)核实")
RE_VERIFIED_EXT_AFTER = re.compile(r"核实[，,（(\s]+(\d{4}-\d{2}-\d{2})")

# Official-source indicators in `source` (SCHEMA.md §1.3)
RE_OFFICIAL_CUE = re.compile(
    r"(官方页|官网|官方详情页|官方报名页|官方通知|官方汇总帖|官方\s+[A-Za-z0-9.-]+|公众号)"
)
# Explicit negation of official page in `source` (e.g. "公开渠道未找到主办方官方活动页")
RE_OFFICIAL_NEGATION = re.compile(r"(未找到|无公开|没有)[^，。；]*官方")

# Trailing parenthetical annotations to strip when deriving `source_name`
# (deliberately avoids stripping proper-noun qualifiers like 哈工大（深圳）)
RE_TRAILING_CN_PAREN = re.compile(
    r"\s*（[^）]*(?:\d{4}-\d{2}-\d{2}|核实|抓取|发起：|localhub|维护者|线索|积压|来源：|SZDIY|Chrome|实访|投稿|改期|海报)[^）]*）\s*$"
)
RE_TRAILING_EN_PAREN = re.compile(r"\s*\([^)]*\)\s*$")
RE_TRAILING_DATE = re.compile(r"\s+\d{4}-\d{2}-\d{2}.*$")


def _is_valid_iso_date(date_str: str) -> bool:
    try:
        datetime.date.fromisoformat(date_str)
        return True
    except ValueError:
        return False


def parse_verified_date(source: str) -> tuple[str | None, str]:
    """
    Mechanically extract a real verification date (YYYY-MM-DD) from legacy `source`.
    Returns (date_str_or_None, match_kind) where match_kind is one of:
      'strict', 'extended_before', 'extended_after', 'none'.
    Never parses non-verification dates (e.g. '2026-11-28 抓取').
    """
    m = RE_VERIFIED_STRICT.search(source)
    if m and _is_valid_iso_date(m.group(1)):
        return m.group(1), "strict"

    m = RE_VERIFIED_EXT_BEFORE.search(source)
    if m and _is_valid_iso_date(m.group(1)):
        return m.group(1), "extended_before"

    m = RE_VERIFIED_EXT_AFTER.search(source)
    if m and _is_valid_iso_date(m.group(1)):
        return m.group(1), "extended_after"

    return None, "none"


def parse_verified_against(source: str, verified_at: str | None) -> str | None:
    """
    Determine `provenance.verified_against` per SCHEMA.md §1.3:
      - Only populated when `verified_at` is not None; otherwise None.
      - 'official' when `source` indicates verification against an official page/website/WeChat OA
        (excluding explicit negations like '未找到主办方官方活动页' and aggregator-only fetches
        whose parenthetical merely mentions the official domain after verification).
      - Otherwise 'unknown'.
    """
    if verified_at is None:
        return None
    if RE_OFFICIAL_NEGATION.search(source):
        return "unknown"
    # Check the text up to the verification phrase first if verification is inside parens
    # (prevents "黑123 详情页（2026-10-30 抓取核实，大赛官网 aiinnovation.com.cn）" from
    # being misclassified as verified against the official site).
    before_comma_in_paren = re.sub(r"（([^）]*核实)[，,][^）]*）", r"（\1）", source)
    if RE_OFFICIAL_CUE.search(before_comma_in_paren):
        return "official"
    # Also handle "主办方海报（2026-12-18 核实，报名二维码解码为报名工具官方报名页）"
    if "官方报名页" in source and not RE_OFFICIAL_NEGATION.search(source):
        return "official"
    return "unknown"


def extract_source_name(source: str) -> str:
    """
    Mechanically derive `provenance.source_name` from legacy `source`.
    Strips trailing verification/metadata parentheticals, semicolon notes, and dates,
    while preserving proper-noun parentheticals like '哈工大（深圳）官方通知'.
    """
    s = source.strip()
    # First split off semicolon notes that are OUTSIDE parentheses
    depth = 0
    cut_idx = None
    for i, ch in enumerate(s):
        if ch in "（(":
            depth += 1
        elif ch in "）)":
            depth = max(0, depth - 1)
        elif ch == "；" and depth == 0:
            cut_idx = i
            break
    if cut_idx is not None:
        s = s[:cut_idx].strip()

    # Strip trailing metadata parentheticals (loop in case there are multiple)
    prev = None
    while prev != s:
        prev = s
        s = RE_TRAILING_CN_PAREN.sub("", s).strip()
        s = RE_TRAILING_EN_PAREN.sub("", s).strip()

    # Strip trailing " YYYY-MM-DD ..."
    s = RE_TRAILING_DATE.sub("", s).strip()

    # Strip bare trailing "核实" left behind when date was in parens like "基本信息页核实（2026-12-13）"
    if s.endswith("页核实"):
        s = s[:-2].strip()

    return s or source.strip()


def classify_url_kind(url: str | None) -> str:
    """Classify top-level `url` using the curated domain table."""
    if not url or not isinstance(url, str):
        return "unknown"
    host = urlparse(url).netloc.lower()
    if ":" in host:
        host = host.split(":", 1)[0]
    if not host:
        return "unknown"
    if host in OFFICIAL_EXACT_HOSTS or any(host.endswith(suf) for suf in OFFICIAL_HOST_SUFFIXES):
        return "official"
    if host in AGGREGATOR_EXACT_HOSTS or any(host.endswith(suf) for suf in AGGREGATOR_HOST_SUFFIXES):
        return "aggregator"
    return "unknown"


def derive_status(event: dict[str, Any]) -> str:
    """
    Derive `status` mechanically per SCHEMA.md §1.1 & PLAN.md §2.5:
      - Preserve human-reviewed 'postponed' / 'cancelled' if already present on an existing record.
      - Otherwise: start is None and end is None -> 'date_tbd'; start is not None -> 'scheduled'.
      - Never guesses 'postponed' or 'cancelled' from summary text.
    """
    existing = event.get("status")
    if existing in ("postponed", "cancelled"):
        return existing
    start = event.get("start")
    end = event.get("end")
    if start is None and end is None:
        return "date_tbd"
    if start is not None:
        return "scheduled"
    # start is None but end is not None (edge case): treat as date_tbd and flag in validation
    return "date_tbd"


def load_intake_index(db_path: Path) -> dict[str, dict[str, Any]]:
    """
    Optional intake SQLite lookup by URL for deployment on VMISS.
    Not used in offline Phase A run (no intake DB in materials/).
    """
    index: dict[str, dict[str, Any]] = {}
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    try:
        cur = conn.cursor()
        tables = [r[0] for r in cur.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
        for tbl in tables:
            cols = {r[1] for r in cur.execute(f"PRAGMA table_info({tbl})").fetchall()}
            if "url" not in cols:
                continue
            for row in cur.execute(f"SELECT * FROM {tbl}").fetchall():
                d = dict(row)
                u = d.get("url")
                if isinstance(u, str) and u.strip():
                    index[u.strip()] = d
    finally:
        conn.close()
    return index


def build_provenance(
    event: dict[str, Any],
    intake_index: dict[str, dict[str, Any]] | None = None,
    assume_pipeline_when_unmatched: bool = False,
) -> dict[str, Any]:
    """Build or preserve `provenance` object strictly per SCHEMA.md §1.3."""
    existing_prov = event.get("provenance")
    # Never overwrite live (non-backfilled) provenance
    if isinstance(existing_prov, dict) and existing_prov.get("backfilled") is False:
        return copy.deepcopy(existing_prov)

    source = event.get("source") or ""
    url = event.get("url")
    legacy_submitted_by = event.get("submitted_by")

    verified_at, _ = parse_verified_date(source)
    verified_by = "legacy" if verified_at is not None else None
    verified_against = parse_verified_against(source, verified_at)
    source_name = extract_source_name(source)
    url_kind = classify_url_kind(url)

    # submitted_by & submitted_at resolution
    submitted_at: str | None = None
    if intake_index is not None:
        rec = intake_index.get((url or "").strip())
        if rec is not None:
            channel = (rec.get("channel") or rec.get("submitter_type") or "").lower()
            if channel == "agent":
                sub_type = "agent"
                display_name = legacy_submitted_by if isinstance(legacy_submitted_by, str) else None
            else:
                sub_type = "anonymous"
                display_name = None
            submitted_by_obj = {
                "type": sub_type,
                "display_name": display_name,
                "handle": None,
                "verified_identity": False,
            }
            raw_ts = rec.get("created_at") or rec.get("submitted_at")
            if isinstance(raw_ts, str) and re.match(
                r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}[+-]\d{2}:\d{2}$", raw_ts
            ):
                submitted_at = raw_ts
        elif assume_pipeline_when_unmatched:
            submitted_by_obj = {
                "type": "pipeline",
                "display_name": "Yat's List",
                "handle": None,
                "verified_identity": True,
            }
        else:
            submitted_by_obj = {
                "type": "unknown",
                "display_name": legacy_submitted_by if isinstance(legacy_submitted_by, str) else None,
                "handle": None,
                "verified_identity": False,
            }
    else:
        # Offline mode without intake SQLite: per SCHEMA.md §1.3 & PLAN.md §2.5,
        # when intake match precondition cannot be verified, record type="unknown".
        submitted_by_obj = {
            "type": "unknown",
            "display_name": legacy_submitted_by if isinstance(legacy_submitted_by, str) else None,
            "handle": None,
            "verified_identity": False,
        }

    return {
        "submitted_by": submitted_by_obj,
        "submitted_at": submitted_at,
        "verified_at": verified_at,
        "verified_by": verified_by,
        "verified_against": verified_against,
        "source_name": source_name,
        "source_url": None,
        "url_kind": url_kind,
        "last_change_by": None,
        "change_note": None,
        "backfilled": True,
    }


def migrate_event(
    event: dict[str, Any],
    intake_index: dict[str, dict[str, Any]] | None = None,
    assume_pipeline_when_unmatched: bool = False,
) -> dict[str, Any]:
    """
    Return a schema-v2 migrated copy of a single event.
    Preserves every existing key & value verbatim; only inserts new v2 fields
    and explicit `null` for missing required fields (`registration_deadline`, `submitted_by`).
    """
    is_live = (
        isinstance(event.get("provenance"), dict)
        and event["provenance"].get("backfilled") is False
    )

    out = copy.deepcopy(event)

    # Ensure explicit null for required legacy/v2 fields that may be absent
    if "end" not in out:
        out["end"] = None
    if "registration_deadline" not in out:
        out["registration_deadline"] = None
    if "submitted_by" not in out:
        out["submitted_by"] = None

    if is_live:
        # Live record: only ensure required v2 keys exist without mutating live values
        out.setdefault("status", derive_status(out))
        out.setdefault("created_at", None)
        out.setdefault("updated_at", None)
        out.setdefault("revision", 1)
    else:
        out["status"] = derive_status(out)
        # Preserve already-set real timestamps / revision > 1 if any
        if "created_at" not in out:
            out["created_at"] = None
        if "updated_at" not in out:
            out["updated_at"] = None
        if "revision" not in out:
            out["revision"] = 1
        out["provenance"] = build_provenance(
            out,
            intake_index=intake_index,
            assume_pipeline_when_unmatched=assume_pipeline_when_unmatched,
        )

    return out


def migrate_dataset(
    data: dict[str, Any],
    intake_index: dict[str, dict[str, Any]] | None = None,
    assume_pipeline_when_unmatched: bool = False,
) -> dict[str, Any]:
    """Migrate an entire events.json root object."""
    out = copy.deepcopy(data)
    out["schema_version"] = 2
    if "schema" not in out:
        out["schema"] = SCHEMA_V2_URL
    out["events"] = [
        migrate_event(
            ev,
            intake_index=intake_index,
            assume_pipeline_when_unmatched=assume_pipeline_when_unmatched,
        )
        for ev in data["events"]
    ]
    return out


def summarize(orig: dict[str, Any], migrated: dict[str, Any]) -> dict[str, Any]:
    orig_events = orig["events"]
    mig_events = migrated["events"]

    changed_events = sum(1 for a, b in zip(orig_events, mig_events) if a != b)
    root_changed = {k: v for k, v in orig.items() if k != "events"} != {
        k: v for k, v in migrated.items() if k != "events"
    }

    status_counts = Counter(e["status"] for e in mig_events)
    verified_at_filled = sum(1 for e in mig_events if e["provenance"]["verified_at"] is not None)
    verified_against_counts = Counter(e["provenance"]["verified_against"] for e in mig_events)
    url_kind_counts = Counter(e["provenance"]["url_kind"] for e in mig_events)
    sub_type_counts = Counter(e["provenance"]["submitted_by"]["type"] for e in mig_events)

    return {
        "total_events": len(mig_events),
        "changed_events": changed_events,
        "root_changed": root_changed,
        "needs_migration": (changed_events > 0 or root_changed),
        "status_counts": dict(status_counts),
        "verified_at_filled": verified_at_filled,
        "verified_at_null": len(mig_events) - verified_at_filled,
        "verified_against_counts": {str(k): v for k, v in verified_against_counts.items()},
        "url_kind_counts": dict(url_kind_counts),
        "submitted_by_type_counts": dict(sub_type_counts),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Idempotent schema v2 field migration for Yat's List events.json."
    )
    parser.add_argument(
        "--input",
        type=Path,
        default=Path("materials/events.json"),
        help="Input events.json path (default: materials/events.json)",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("out/events.migrated.json"),
        help="Output migrated JSON path (default: out/events.migrated.json)",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Dry-run check mode: report stats without writing; exit 0 if already migrated, 1 otherwise.",
    )
    parser.add_argument(
        "--intake-db",
        type=Path,
        default=None,
        help="Optional path to intake SQLite DB for URL matching (deployment on VMISS).",
    )
    parser.add_argument(
        "--assume-pipeline-when-unmatched",
        action="store_true",
        help="Only with --intake-db: mark unmatched records as pipeline instead of unknown.",
    )
    args = parser.parse_args(argv)

    if args.assume_pipeline_when_unmatched and args.intake_db is None:
        parser.error("--assume-pipeline-when-unmatched requires --intake-db")

    with args.input.open("r", encoding="utf-8") as f:
        orig_data = json.load(f)

    intake_index = load_intake_index(args.intake_db) if args.intake_db else None
    migrated_data = migrate_dataset(
        orig_data,
        intake_index=intake_index,
        assume_pipeline_when_unmatched=args.assume_pipeline_when_unmatched,
    )

    stats = summarize(orig_data, migrated_data)

    print(f"Input:            {args.input}")
    print(f"Total events:     {stats['total_events']}")
    print(f"Changed events:   {stats['changed_events']}")
    print(f"Root changed:     {stats['root_changed']}")
    print(f"Status counts:    {stats['status_counts']}")
    print(
        f"verified_at:      {stats['verified_at_filled']} filled / "
        f"{stats['verified_at_null']} null "
        f"({stats['verified_at_filled'] / stats['total_events'] * 100:.2f}%)"
    )
    print(f"verified_against: {stats['verified_against_counts']}")
    print(f"url_kind:         {stats['url_kind_counts']}")
    print(f"submitted_by:     {stats['submitted_by_type_counts']}")

    if args.check:
        if stats["needs_migration"]:
            print("CHECK RESULT: migration needed (dry-run, no files written).")
            return 1
        print("CHECK RESULT: already migrated and up-to-date (0 changes).")
        return 0

    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", encoding="utf-8") as f:
        json.dump(migrated_data, f, ensure_ascii=False, indent=1)
        f.write("\n")
    print(f"Wrote migrated output to: {args.output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

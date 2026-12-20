#!/usr/bin/env python3
"""Generate /status.json and /status/index.html from built collection data.

Reads counts and updated_at timestamps from the four primary collections (sz, hk,
hackathons, topics), plus optional stats.json, events/all.json, events/archive.json,
and events/changelog.jsonl. Gracefully degrades if any data file is missing or invalid.

Usage:
  python3 tools/build_status.py          write status.json and status/index.html
  python3 tools/build_status.py --check  exit 1 if outputs differ from current data
"""
import argparse
import json
import sys
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT_JSON = ROOT / "status.json"
OUT_HTML = ROOT / "status" / "index.html"
SITE = "https://yatslist.com"


def _read_json(path: Path):
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def _load_collection(candidates):
    """Try candidate (rel_path, items_key) pairs; return (count, updated_at, source_rel) or (None, None, None)."""
    for rel, items_key in candidates:
        data = _read_json(ROOT / rel)
        if data is None:
            continue
        if items_key is None:
            if isinstance(data, list):
                dates = [str(x.get("end") or x.get("start") or "") for x in data if isinstance(x, dict)]
                latest = max((d for d in dates if d), default=None)
                return len(data), None, rel, latest
            continue
        if isinstance(data, dict) and isinstance(data.get(items_key), list):
            updated = data.get("updated_at") or data.get("catalogue_updated_at")
            return len(data[items_key]), (str(updated) if updated else None), rel, None
    return None, None, None, None


def _load_changelog():
    path = ROOT / "events" / "changelog.jsonl"
    if not path.is_file():
        return {"available": False, "url": f"{SITE}/events/changelog.jsonl", "entries": 0, "latest_date": None, "recent": []}
    total = 0
    recent = []
    latest_date = None
    try:
        for raw in path.read_text(encoding="utf-8", errors="ignore").splitlines():
            line = raw.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except Exception:
                continue
            if not isinstance(obj, dict):
                continue
            total += 1
            d = obj.get("date") or obj.get("timestamp")
            if isinstance(d, str) and d:
                if latest_date is None or d > latest_date:
                    latest_date = d
            recent.append({
                "date": str(d or ""),
                "op": str(obj.get("op") or obj.get("type") or ""),
                "id": str(obj.get("id") or ""),
                "kind": str(obj.get("kind") or obj.get("collection") or ""),
                "city_id": str(obj.get("city_id") or ""),
                "title": str(obj.get("title") or "")[:120],
            })
    except OSError:
        return {"available": False, "url": f"{SITE}/events/changelog.jsonl", "entries": 0, "latest_date": None, "recent": []}
    return {
        "available": True,
        "url": f"{SITE}/events/changelog.jsonl",
        "entries": total,
        "latest_date": latest_date,
        "recent": list(reversed(recent[-5:])),
    }


def collect_status() -> dict:
    stats = _read_json(ROOT / "stats.json")
    stats_lists = stats.get("lists", {}) if isinstance(stats, dict) and isinstance(stats.get("lists"), dict) else {}
    stats_today = stats.get("today") if isinstance(stats, dict) and isinstance(stats.get("today"), str) else None

    specs = [
        {
            "id": "sz",
            "title_zh": "深圳活动",
            "title_en": "Shenzhen Events",
            "page_url": f"{SITE}/szevents/",
            "data_url": f"{SITE}/events/city/sz.json",
            "rss": f"{SITE}/sz/feed.xml",
            "ics": f"{SITE}/sz/events.ics",
            "candidates": [("events/city/sz.json", "events"), ("sz/events.json", "events"), ("events.json", "events")],
            "stats_key": "events",
        },
        {
            "id": "hk",
            "title_zh": "香港活动",
            "title_en": "Hong Kong Events",
            "page_url": f"{SITE}/hkevents/",
            "data_url": f"{SITE}/events/city/hk.json",
            "rss": f"{SITE}/hk/feed.xml",
            "ics": f"{SITE}/hk/events.ics",
            "candidates": [("events/city/hk.json", "events"), ("hk/events.json", "events"), ("hkevents.json", "events")],
            "stats_key": "hkevents",
        },
        {
            "id": "hackathons",
            "title_zh": "全球黑客松",
            "title_en": "Global Hackathons",
            "page_url": f"{SITE}/hackathons/",
            "data_url": f"{SITE}/hackathons.json",
            "rss": f"{SITE}/hackathons/feed.xml",
            "ics": f"{SITE}/hackathons/events.ics",
            "candidates": [("hackathons.json", "hackathons"), ("events/kind/hackathon.json", "events")],
            "stats_key": "hackathons",
        },
        {
            "id": "topics",
            "title_zh": "大型专题",
            "title_en": "Topics",
            "page_url": f"{SITE}/topics/",
            "data_url": f"{SITE}/topics.json",
            "rss": None,
            "ics": None,
            "candidates": [("topics.json", None), ("events/kind/topic.json", "events")],
            "stats_key": None,
        },
    ]

    collections = []
    missing_sources = []
    timestamps = []

    for sp in specs:
        count, updated_at, src_rel, _ = _load_collection(sp["candidates"])
        st_entry = stats_lists.get(sp["stats_key"]) if sp["stats_key"] else None
        if not updated_at and isinstance(st_entry, dict) and st_entry.get("updated_at"):
            updated_at = str(st_entry["updated_at"])
        if updated_at:
            timestamps.append(updated_at)
        available = count is not None
        if not available:
            missing_sources.append(sp["id"])
        item = {
            "id": sp["id"],
            "title_zh": sp["title_zh"],
            "title_en": sp["title_en"],
            "status": "ok" if available else "unavailable",
            "count": count,
            "updated_at": updated_at,
            "source_file": src_rel,
            "page_url": sp["page_url"],
            "data_url": sp["data_url"],
        }
        if sp["rss"]:
            item["rss"] = sp["rss"]
        if sp["ics"]:
            item["ics"] = sp["ics"]
        if isinstance(st_entry, dict):
            if isinstance(st_entry.get("new_today"), int):
                item["new_today"] = st_entry["new_today"]
            if isinstance(st_entry.get("new_7d"), int):
                item["new_7d"] = st_entry["new_7d"]
            if st_entry.get("last_new_day"):
                item["last_new_day"] = str(st_entry["last_new_day"])
        collections.append(item)

    unified_count, unified_updated, unified_src, _ = _load_collection([
        ("events/all.json", "events"),
        ("events.json", "events"),
    ])
    if unified_updated:
        timestamps.append(unified_updated)

    archive_count, archive_updated, archive_src, _ = _load_collection([
        ("events/archive.json", "events"),
        ("events-archive.json", "events"),
    ])
    if archive_updated:
        timestamps.append(archive_updated)

    changelog = _load_changelog()
    if changelog["latest_date"]:
        timestamps.append(changelog["latest_date"])
    if stats_today:
        timestamps.append(stats_today)

    last_updated = max(timestamps) if timestamps else None
    total_primary = sum(c["count"] for c in collections if isinstance(c["count"], int))

    return {
        "schema": "yatslist.status",
        "version": "1.0.0",
        "site_name": "Yat's List",
        "status_url": f"{SITE}/status/",
        "machine_url": f"{SITE}/status.json",
        "index_url": f"{SITE}/index.json",
        "changelog_url": f"{SITE}/events/changelog.jsonl",
        "timezone": "Asia/Shanghai",
        "last_updated": last_updated,
        "degraded": bool(missing_sources),
        "missing_sources": missing_sources,
        "total_primary_items": total_primary if len(missing_sources) < len(collections) else None,
        "collections": collections,
        "unified_feed": {
            "status": "ok" if unified_count is not None else "unavailable",
            "count": unified_count,
            "updated_at": unified_updated,
            "source_file": unified_src,
            "data_url": f"{SITE}/events.json",
        },
        "archive": {
            "status": "ok" if archive_count is not None else "unavailable",
            "count": archive_count,
            "updated_at": archive_updated,
            "source_file": archive_src,
            "data_url": f"{SITE}/events/archive.json",
        },
        "changelog": changelog,
        "freshness_policy": {
            "update_cadence": "每天早上（Asia/Shanghai）更新一次深圳、香港与全球黑客松数据；部署流水线每 10 分钟检查数据仓变更自动重建。",
            "archive_rule": "已结束活动保留在「过往活动」，结束超过 30 天自动移入归档（/events/archive.json）。",
            "verification_rule": "维护者核实层（verified）逐条对照官方页核实，新投稿均须人工审核确认后收录；最终时间、地点与余票一律以主办方官方页为准。",
        },
    }


def render_json(status: dict) -> str:
    return json.dumps(status, ensure_ascii=False, indent=2) + "\n"


def render_html(status: dict) -> str:
    esc = escape
    last_upd = status["last_updated"] or "暂不可用（构建时未检测到数据源）"
    degraded = status["degraded"]
    state_cls = "b-amber" if degraded else "b-green"
    state_txt = f"部分降级（缺失：{', '.join(status['missing_sources'])}）" if degraded else "数据正常 · 全部主清单就绪"

    cards = []
    table_rows = []
    for c in status["collections"]:
        cnt_str = str(c["count"]) if c["count"] is not None else "—"
        upd_str = c["updated_at"] or "未标注"
        c_cls = "b-green" if c["status"] == "ok" else "b-amber"
        c_lbl = "正常" if c["status"] == "ok" else "数据暂缺"
        extra_bits = []
        if "new_today" in c:
            extra_bits.append(f"今日 +{c['new_today']}")
        if "new_7d" in c:
            extra_bits.append(f"近 7 天 +{c['new_7d']}")
        extra_html = f'<div class="sub">{esc(" · ".join(extra_bits))}</div>' if extra_bits else ""
        cards.append(
            '<div class="statcard">'
            f'<div class="sk">{esc(c["title_zh"])} <code>{esc(c["id"])}</code></div>'
            f'<div class="sv">{esc(cnt_str)}</div>'
            f'<div class="sm"><span class="pill {c_cls}">{esc(c_lbl)}</span></div>'
            f'{extra_html}'
            '</div>'
        )
        feeds = [f'<a href="{esc(c["data_url"])}">JSON</a>']
        if c.get("rss"):
            feeds.append(f'<a href="{esc(c["rss"])}">RSS</a>')
        if c.get("ics"):
            feeds.append(f'<a href="{esc(c["ics"])}">ICS</a>')
        table_rows.append(
            "<tr>"
            f'<td><a href="{esc(c["page_url"])}"><strong>{esc(c["title_zh"])}</strong></a> <code>{esc(c["id"])}</code></td>'
            f'<td><strong>{esc(cnt_str)}</strong></td>'
            f'<td><span class="pill {c_cls}">{esc(c_lbl)}</span></td>'
            f'<td><code>{esc(upd_str)}</code></td>'
            f'<td>{" · ".join(feeds)}</td>'
            "</tr>"
        )

    unified = status["unified_feed"]
    archive = status["archive"]
    changelog = status["changelog"]
    fp = status["freshness_policy"]

    if changelog["available"] and changelog["recent"]:
        cl_items = []
        for row in changelog["recent"]:
            meta = " · ".join(x for x in (row["date"], row["op"], row["city_id"] or row["kind"], row["id"]) if x)
            ttl = row["title"] or "（初始化 / 汇总记录）"
            cl_items.append(f'<li><code>{esc(meta)}</code> — {esc(ttl)}</li>')
        changelog_block = (
            f'<p>已记录 <strong>{changelog["entries"]}</strong> 条增量事件，最新记录日期：<code>{esc(changelog["latest_date"] or "—")}</code>。最近变动：</p>'
            f'<ul>{"".join(cl_items)}</ul>'
        )
    elif changelog["available"]:
        changelog_block = '<p>增量文件已存在，当前尚无变更条目。</p>'
    else:
        changelog_block = '<p>当前构建环境中未检测到 <code>events/changelog.jsonl</code>（已优雅降级；完整数据构建后将自动展示最近增量记录）。</p>'

    degraded_banner = (
        '<div class="warnbox"><strong>优雅降级提示：</strong>当前构建缺少部分数据源（'
        + esc(", ".join(status["missing_sources"]))
        + '），缺失项已标为「数据暂缺」，其余入口与文档仍可正常使用。</div>'
        if degraded else ""
    )

    u_cnt = str(unified["count"]) if unified["count"] is not None else "暂缺"
    a_cnt = str(archive["count"]) if archive["count"] is not None else "暂缺"

    return f'''<!DOCTYPE html>
<!-- GENERATED from live site data by tools/build_status.py. Do not edit by hand. -->
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="color-scheme" content="light dark">
<script>(function(){{try{{var t=localStorage.getItem("szTheme")||"auto";if(t!=="light"&&t!=="dark")t="auto";var d=t==="dark"||(t==="auto"&&window.matchMedia("(prefers-color-scheme: dark)").matches);document.documentElement.setAttribute("data-theme",d?"dark":"light");document.documentElement.setAttribute("data-theme-mode",t)}}catch(e){{document.documentElement.setAttribute("data-theme","dark")}}}})();</script>
<title>Yat's List 数据新鲜度与状态（Status）</title>
<meta name="description" content="Yat's List 构建期数据新鲜度页：展示最近更新时间、深圳/香港/黑客松/专题四类主清单条目数与每日增量 changelog 入口。">
<link rel="canonical" href="https://yatslist.com/status/">
<link rel="alternate" type="application/json" href="https://yatslist.com/status.json" title="status.json — 数据新鲜度与条目统计 (JSON)">
<link rel="stylesheet" href="/article.css">
<link rel="icon" type="image/svg+xml" href="/logo-icon.svg">
<meta name="theme-color" content="#0d1218">
<style>
.note{{max-width:920px}}
.pmeta{{display:flex;flex-wrap:wrap;gap:8px 14px;align-items:center;margin:0 0 18px;font-size:.86rem;color:var(--ink-sec)}}
.statgrid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:12px;margin:16px 0 22px}}
.statcard{{background:var(--panel);border:1px solid var(--border);border-radius:12px;padding:14px 16px}}
.statcard .sk{{font-size:.84rem;color:var(--ink-sec);display:flex;align-items:center;justify-content:space-between;gap:6px}}
.statcard .sv{{font-size:1.7rem;font-weight:800;color:var(--ink);font-variant-numeric:tabular-nums;margin:6px 0 4px;line-height:1.2}}
.statcard .sm{{margin-top:4px}}
.statcard .sub{{margin-top:6px;font-size:.78rem;color:var(--ink-ter)}}
.warnbox{{background:rgba(251,191,36,.1);border:1px solid rgba(251,191,36,.32);border-radius:10px;padding:12px 14px;margin:14px 0;font-size:.9rem;color:var(--ink)}}
.pill{{display:inline-block;font-size:.75rem;font-weight:700;border-radius:999px;padding:2px 10px;white-space:nowrap}}
.b-green{{background:rgba(46,230,168,.14);color:var(--green);border:1px solid rgba(46,230,168,.3)}}
.b-amber{{background:rgba(251,191,36,.15);color:#fcd34d;border:1px solid rgba(251,191,36,.32)}}
[data-theme="light"] .b-green{{background:rgba(10,125,85,.1);color:#0a7d55;border-color:rgba(10,125,85,.28)}}
[data-theme="light"] .b-amber{{background:rgba(217,119,6,.12);color:#b45309;border-color:rgba(180,83,9,.28)}}
.sitefoot{{border-top:1px solid var(--border);padding:34px 0 42px;text-align:center;margin-top:32px}}
.sf-brand{{font-family:var(--font-mono);font-size:1.15rem;font-weight:700;color:var(--ink)}}
.sf-cur{{color:var(--green)}}
.sf-nav{{display:flex;gap:22px;justify-content:center;flex-wrap:wrap;margin:14px 0 0}}
.sf-nav a{{color:var(--ink-sec);font-weight:600;font-size:.9rem}}
.sf-nav a:hover{{color:var(--green)}}
.sf-small,.sf-copy{{margin:10px 0 0;color:var(--ink-ter);font-size:.82rem}}
</style>
</head>
<body>
<div id="yl-topbar" data-active="status" data-i18n="none"></div><script src="/shell.js?v=14"></script>
<main class="note">
  <a class="back" href="/szevents/">← 返回深圳活动清单</a>
  <p class="note-tag">DATA FRESHNESS · BUILD-TIME GENERATED</p>
  <article>
    <h1>Yat's List 数据新鲜度与状态</h1>
    <p class="orig">Data Freshness &amp; Collection Counts</p>
    <div class="pmeta">
      <span class="pill {state_cls}">{esc(state_txt)}</span>
      <span>最近数据更新：<code>{esc(last_upd)}</code></span>
      <span>时区：Asia/Shanghai (+08:00)</span>
      <span>机器可读：<a href="/status.json">status.json</a></span>
    </div>
    {degraded_banner}
    <div class="lede">
      本页所有计数与更新时间均在站点构建时由真实数据文件自动生成（无手写数字），便于读者与 AI Agent 快速确认数据是否最新。
    </div>

    <h2>四类主清单概览（与 index.json 口径一致）</h2>
    <div class="statgrid">
      {"".join(cards)}
    </div>

    <div class="tblwrap">
      <table>
        <thead><tr><th>清单</th><th>条目数</th><th>状态</th><th>最近更新时间</th><th>订阅与数据入口</th></tr></thead>
        <tbody>{"".join(table_rows)}</tbody>
      </table>
    </div>

    <h2>全站未结束总表与归档</h2>
    <ul>
      <li>全站未结束总表（<a href="/events.json"><code>/events.json</code></a>）：<strong>{esc(u_cnt)}</strong> 条（更新：<code>{esc(unified["updated_at"] or "—")}</code>）</li>
      <li>历史归档（<a href="/events/archive.json"><code>/events/archive.json</code></a>）：<strong>{esc(a_cnt)}</strong> 条</li>
      <li>全站统一订阅目录：<a href="/index.json"><code>https://yatslist.com/index.json</code></a></li>
    </ul>

    <h2>增量变化流（Changelog）</h2>
    <p>每日新增与更新记录（append-only JSONL，推荐 Agent 每日按增量拉取以节省 Token）：<a href="/events/changelog.jsonl"><code>https://yatslist.com/events/changelog.jsonl</code></a></p>
    {changelog_block}

    <h2>数据新鲜度与审核口径说明</h2>
    <ul>
      <li><strong>更新节奏：</strong>{esc(fp["update_cadence"])}</li>
      <li><strong>归档规则：</strong>{esc(fp["archive_rule"])}</li>
      <li><strong>核实与终审：</strong>{esc(fp["verification_rule"])}</li>
    </ul>

    <h2>相关治理入口</h2>
    <ul>
      <li>机器可读状态：<a href="/status.json"><code>https://yatslist.com/status.json</code></a></li>
      <li>Agent 行动规程：<a href="/llms.txt"><code>https://yatslist.com/llms.txt</code></a> · 权限标注：<a href="/agentic-access/"><code>/agentic-access/</code></a></li>
      <li>审核规则：<a href="/policy/"><code>/policy/</code></a> · 错误目录：<a href="/problems/"><code>/problems/</code></a> · 技能文档：<a href="/skills/"><code>/skills/</code></a></li>
    </ul>
  </article>
</main>
<footer class="sitefoot yl-footer" id="site-footer">
  <div class="wrap">
    <div class="yl-ft-row yl-ft-site"><a href="/about/">关于我们</a><span class="yl-sep" aria-hidden="true">·</span><a href="/policy/">投稿规则 Policy</a><span class="yl-sep" aria-hidden="true">·</span><a href="/about/#contact">联系方式</a><span class="yl-sep" aria-hidden="true">·</span><a href="/about/#community">社群</a><span class="yl-sep" aria-hidden="true">·</span><a href="/subscribe/">订阅说明</a></div>
    <div class="yl-ft-row yl-ft-machine"><a href="/index.json">index.json</a><span class="yl-sep" aria-hidden="true">·</span><a href="/llms.txt">llms.txt</a><span class="yl-sep" aria-hidden="true">·</span><a href="/AGENTS.md">AGENTS.md</a><span class="yl-sep" aria-hidden="true">·</span><a href="/sz/feed.xml">RSS</a><span class="yl-sep" aria-hidden="true">·</span><a href="/sz/events.ics">日历 .ics</a><span class="yl-sep" aria-hidden="true">·</span><a href="/status/">状态</a></div>
    <div class="yl-ft-row yl-ft-attr"><span>活动信息以主办方官方页为准</span></div>
  </div>
</footer>
</body>
</html>
'''


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="verify outputs match current data without writing")
    args = parser.parse_args()

    status = collect_status()
    want_json = render_json(status)
    want_html = render_html(status)

    targets = [(OUT_JSON, want_json), (OUT_HTML, want_html)]
    stale = []
    for path, content in targets:
        cur = path.read_text(encoding="utf-8") if path.is_file() else None
        if cur == content:
            continue
        stale.append(str(path.relative_to(ROOT)))
        if not args.check:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")

    counts_summary = ", ".join(
        f"{c['id']}={c['count'] if c['count'] is not None else 'na'}" for c in status["collections"]
    )
    if args.check:
        if stale:
            print(f"build_status --check: stale {', '.join(stale)}", file=sys.stderr)
            return 1
        print(f"build_status: up to date ({counts_summary}, degraded={status['degraded']})")
        return 0
    print(f"build_status: wrote {len(stale)} file(s) ({counts_summary}, degraded={status['degraded']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

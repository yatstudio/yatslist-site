#!/usr/bin/env python3
"""Generate /agentic-access.json and /agentic-access/index.html from site/_src/agentic-access.json.

Usage:
  python3 tools/build_agentic_access.py          write agentic-access.json and agentic-access/index.html
  python3 tools/build_agentic_access.py --check  exit 1 if outputs differ from _src/agentic-access.json
"""
import argparse
import json
import re
import sys
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "_src" / "agentic-access.json"
OUT_JSON = ROOT / "agentic-access.json"
OUT_HTML = ROOT / "agentic-access" / "index.html"

SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+$")
VALID_AUTH = {
    "none", "optional_agent_key", "agent_key", "edit_credential",
    "form_ticket", "owner_claim", "owner_session",
}
VALID_SIDE_EFFECTS = {
    "read_only", "read_only_dry_run", "write_review_queue",
    "mutate_submission", "write_report_queue", "write_identity",
}


def load_source(src_path: Path) -> dict:
    if not src_path.is_file():
        raise SystemExit(f"build_agentic_access: missing source {src_path}")
    data = json.loads(src_path.read_text(encoding="utf-8"))
    for key in ("schema", "version", "updated_at", "title", "free_boundary", "groups", "entries"):
        if not data.get(key):
            raise ValueError(f"{src_path}: missing required field {key!r}")
    if not SEMVER_RE.fullmatch(str(data["version"])):
        raise ValueError(f"{src_path}: version must be semver X.Y.Z")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(data["updated_at"])):
        raise ValueError(f"{src_path}: updated_at must be YYYY-MM-DD")
    group_ids = {g["id"] for g in data["groups"]}
    seen = set()
    for idx, entry in enumerate(data["entries"]):
        eid = entry.get("id", "")
        if not eid or eid in seen:
            raise ValueError(f"entries[{idx}]: missing or duplicate id {eid!r}")
        seen.add(eid)
        if entry.get("group") not in group_ids:
            raise ValueError(f"entries[{idx}] ({eid}): unknown group {entry.get('group')!r}")
        if entry.get("auth") not in VALID_AUTH:
            raise ValueError(f"entries[{idx}] ({eid}): invalid auth {entry.get('auth')!r}")
        if entry.get("cost") != "free":
            raise ValueError(f"entries[{idx}] ({eid}): cost must be 'free'")
        if entry.get("side_effect") not in VALID_SIDE_EFFECTS:
            raise ValueError(f"entries[{idx}] ({eid}): invalid side_effect {entry.get('side_effect')!r}")
        for req in ("name", "method", "url", "auth_label", "cost_label", "side_effect_label"):
            if not isinstance(entry.get(req), str) or not entry[req].strip():
                raise ValueError(f"entries[{idx}] ({eid}): {req} must be non-empty string")
    return data


def render_json(data: dict) -> str:
    payload = dict(data)
    payload["entry_count"] = len(data["entries"])
    return json.dumps(payload, ensure_ascii=False, indent=2) + "\n"


def _se_badge(se: str) -> str:
    if se in ("read_only", "read_only_dry_run"):
        return "b-green"
    if se in ("write_review_queue", "write_report_queue"):
        return "b-amber"
    return "b-blue"


def render_html(data: dict) -> str:
    esc = escape
    version = str(data["version"])
    updated = str(data["updated_at"])
    title = str(data["title"])
    title_en = str(data.get("title_en") or "")
    summary = str(data.get("summary") or "")
    fb = data["free_boundary"]

    by_group = {}
    for entry in data["entries"]:
        by_group.setdefault(entry["group"], []).append(entry)

    rules_html = "".join(f"<li>{esc(r)}</li>" for r in (data.get("operating_rules") or []))

    sections = []
    for grp in data["groups"]:
        rows = []
        for e in by_group.get(grp["id"], []):
            url = e["url"]
            link_cell = f'<a href="{esc(url)}"><code>{esc(url)}</code></a>' if url.startswith("http") and "<" not in url else f"<code>{esc(url)}</code>"
            human = e.get("human_url")
            if human:
                hlink = f'<a href="{esc(human)}">{esc(human)}</a>' if "<" not in human else f"<code>{esc(human)}</code>"
                link_cell += f'<div class="suburl">人读页：{hlink}</div>'
            se_cls = _se_badge(e["side_effect"])
            auth_cls = "b-green" if e["auth"] == "none" else ("b-amber" if e["auth"] == "optional_agent_key" else "b-blue")
            rows.append(
                f'<tr id="{esc(e["id"])}">'
                f'<td><strong>{esc(e["name"])}</strong><div class="subnote">{esc(e.get("notes") or "")}</div></td>'
                f'<td><code>{esc(e["method"])}</code><br>{link_cell}</td>'
                f'<td><span class="pill {auth_cls}">{esc(e["auth_label"])}</span><div class="subcode"><code>{esc(e["auth"])}</code></div></td>'
                f'<td><span class="pill b-green">{esc(e["cost_label"])}</span></td>'
                f'<td><span class="pill {se_cls}">{esc(e["side_effect_label"])}</span><div class="subcode"><code>{esc(e["side_effect"])}</code></div></td>'
                "</tr>"
            )
        sections.append(
            f'<h2 id="grp-{esc(grp["id"])}">{esc(grp["title_zh"])}</h2>\n'
            '<div class="tblwrap"><table>'
            "<thead><tr><th>入口与说明</th><th>方法与地址</th><th>认证（auth）</th><th>费用（cost）</th><th>副作用（side_effect）</th></tr></thead>"
            f'<tbody>{"".join(rows)}</tbody>'
            "</table></div>"
        )

    orig_html = f'<p class="orig">{esc(title_en)}</p>' if title_en else ""

    return f'''<!DOCTYPE html>
<!-- GENERATED from _src/agentic-access.json by tools/build_agentic_access.py. Edit _src/agentic-access.json, not this file. -->
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="color-scheme" content="light dark">
<script>(function(){{try{{var t=localStorage.getItem("szTheme")||"auto";if(t!=="light"&&t!=="dark")t="auto";var d=t==="dark"||(t==="auto"&&window.matchMedia("(prefers-color-scheme: dark)").matches);document.documentElement.setAttribute("data-theme",d?"dark":"light");document.documentElement.setAttribute("data-theme-mode",t)}}catch(e){{document.documentElement.setAttribute("data-theme","dark")}}}})();</script>
<title>{esc(title)} · v{esc(version)}</title>
<meta name="description" content="{esc(summary)}">
<link rel="canonical" href="https://yatslist.com/agentic-access/">
<link rel="alternate" type="application/json" href="https://yatslist.com/agentic-access.json" title="agentic-access.json — Agent 权限与边界标注 (JSON)">
<link rel="stylesheet" href="/article.css">
<link rel="icon" type="image/svg+xml" href="/logo-icon.svg">
<meta name="theme-color" content="#0d1218">
<style>
.note{{max-width:1040px}}
.pmeta{{display:flex;flex-wrap:wrap;gap:8px 14px;align-items:center;margin:0 0 18px;font-size:.86rem;color:var(--ink-sec)}}
.pmeta .ver{{font-family:var(--font-mono);font-weight:700;color:var(--green);background:var(--tint);border:1px solid var(--border);border-radius:999px;padding:2px 10px}}
.freebox{{background:rgba(46,230,168,.07);border:1px solid rgba(46,230,168,.28);border-radius:12px;padding:14px 16px;margin:16px 0;font-size:.93rem}}
[data-theme="light"] .freebox{{background:rgba(10,125,85,.06);border-color:rgba(10,125,85,.25)}}
.freebox strong{{color:var(--green)}}
.subnote{{margin-top:4px;font-size:.82rem;color:var(--ink-sec);line-height:1.55}}
.suburl{{margin-top:4px;font-size:.78rem;color:var(--ink-ter)}}
.subcode{{margin-top:4px;font-size:.74rem;color:var(--ink-ter)}}
.pill{{display:inline-block;font-size:.75rem;font-weight:700;border-radius:999px;padding:2px 9px;white-space:nowrap}}
.b-green{{background:rgba(46,230,168,.14);color:var(--green);border:1px solid rgba(46,230,168,.3)}}
.b-amber{{background:rgba(251,191,36,.15);color:#fcd34d;border:1px solid rgba(251,191,36,.32)}}
.b-blue{{background:rgba(124,196,255,.14);color:#93c5fd;border:1px solid rgba(124,196,255,.3)}}
[data-theme="light"] .b-green{{background:rgba(10,125,85,.1);color:#0a7d55;border-color:rgba(10,125,85,.28)}}
[data-theme="light"] .b-amber{{background:rgba(217,119,6,.12);color:#b45309;border-color:rgba(180,83,9,.28)}}
[data-theme="light"] .b-blue{{background:rgba(37,99,235,.1);color:#1d4ed8;border-color:rgba(37,99,235,.28)}}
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
<div id="yl-topbar" data-active="agentic-access" data-i18n="none"></div><script src="/shell.js?v=13"></script>
<main class="note">
  <a class="back" href="/szevents/">← 返回深圳活动清单</a>
  <p class="note-tag">AGENTIC ACCESS · DUAL-READ</p>
  <article>
    <h1>{esc(title)}</h1>
    {orig_html}
    <div class="pmeta">
      <span class="ver">v{esc(version)}</span>
      <span>更新日期：{esc(updated)}</span>
      <span>入口分组：{len(data["groups"])} 组 · {len(data["entries"])} 项</span>
      <span>机器可读：<a href="/agentic-access.json">agentic-access.json</a></span>
      <span>行动规程：<a href="/llms.txt">llms.txt</a></span>
    </div>
    <div class="lede">{esc(summary)}</div>
    <div class="freebox"><strong>免费边界声明：</strong>{esc(fb["statement"])}</div>

    <h2>Agent 接入核心约束</h2>
    <ul>{rules_html}</ul>

    {"".join(sections)}

    <h2>互链与延伸文档</h2>
    <ul>
      <li>命令行安装 <code>pip install yatslist</code> · <a href="/subscribe/#cli">使用说明</a></li>
      <li>机器可读接入矩阵：<a href="/agentic-access.json"><code>https://yatslist.com/agentic-access.json</code></a></li>
      <li>Agent 行动规程与路由表：<a href="/llms.txt"><code>https://yatslist.com/llms.txt</code></a></li>
      <li>审核规则（双读）：<a href="/policy/"><code>https://yatslist.com/policy/</code></a> · <a href="/policy.json"><code>policy.json</code></a></li>
      <li>错误与拒稿代码目录：<a href="/problems/"><code>https://yatslist.com/problems/</code></a> · <a href="/problems.json"><code>problems.json</code></a></li>
      <li>操作技能（Skills）：<a href="/skills/"><code>https://yatslist.com/skills/</code></a> · 数据新鲜度：<a href="/status/"><code>https://yatslist.com/status/</code></a></li>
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
    parser.add_argument("--check", action="store_true", help="verify outputs match _src/agentic-access.json without writing")
    args = parser.parse_args()

    data = load_source(SRC)
    want_json = render_json(data)
    want_html = render_html(data)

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

    if args.check:
        if stale:
            print(f"build_agentic_access --check: stale {', '.join(stale)}", file=sys.stderr)
            return 1
        print(f"build_agentic_access: up to date (v{data['version']}, {len(data['entries'])} entries)")
        return 0
    print(f"build_agentic_access: wrote {len(stale)} file(s) (v{data['version']}, {len(data['entries'])} entries)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

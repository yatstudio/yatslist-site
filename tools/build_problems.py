#!/usr/bin/env python3
"""Generate /problems.json and /problems/index.html from site/_src/problems.json.

Usage:
  python3 tools/build_problems.py          write problems.json and problems/index.html
  python3 tools/build_problems.py --check  exit 1 if outputs differ from _src/problems.json
"""
import argparse
import json
import re
import sys
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "_src" / "problems.json"
POLICY_SRC = ROOT / "_src" / "policy.json"
OUT_JSON = ROOT / "problems.json"
OUT_HTML = ROOT / "problems" / "index.html"

CODE_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_-]{1,63}$")
SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+$")


def load_policy_codes() -> set:
    if not POLICY_SRC.is_file():
        return set()
    doc = json.loads(POLICY_SRC.read_text(encoding="utf-8"))
    return {r.get("id") or r.get("code") for r in doc.get("rules", []) if isinstance(r, dict) and (r.get("id") or r.get("code"))}


def load_source(src_path: Path) -> dict:
    if not src_path.is_file():
        raise SystemExit(f"build_problems: missing source {src_path}")
    data = json.loads(src_path.read_text(encoding="utf-8"))
    for key in ("schema", "version", "updated_at", "title", "categories", "problems"):
        if not data.get(key):
            raise ValueError(f"{src_path}: missing required field {key!r}")
    if not SEMVER_RE.fullmatch(str(data["version"])):
        raise ValueError(f"{src_path}: version must be semver X.Y.Z")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(data["updated_at"])):
        raise ValueError(f"{src_path}: updated_at must be YYYY-MM-DD")

    cat_ids = {c["id"] for c in data["categories"]}
    policy_codes = load_policy_codes()
    seen = set()
    for idx, prob in enumerate(data["problems"]):
        code = prob.get("code", "")
        if not CODE_RE.fullmatch(code):
            raise ValueError(f"problems[{idx}]: invalid code {code!r}")
        if code in seen:
            raise ValueError(f"problems[{idx}]: duplicate code {code!r}")
        seen.add(code)
        if prob.get("category") not in cat_ids:
            raise ValueError(f"problems[{idx}] ({code}): unknown category {prob.get('category')!r}")
        for req in ("title_zh", "description", "remediation"):
            if not isinstance(prob.get(req), str) or not prob[req].strip():
                raise ValueError(f"problems[{idx}] ({code}): {req} must be a non-empty string")
        status = prob.get("http_status")
        if type(status) is not int or not 200 <= status <= 599:
            raise ValueError(f"problems[{idx}] ({code}): invalid http_status {status!r}")
        for pid in prob.get("policy_rule_ids") or []:
            if policy_codes and pid not in policy_codes:
                raise ValueError(f"problems[{idx}] ({code}): unknown policy_rule_id {pid!r}")

    if policy_codes:
        missing_policy = sorted(policy_codes - seen)
        if missing_policy:
            raise ValueError(f"{src_path}: missing policy rule entries: {', '.join(missing_policy)}")
    return data


def render_json(data: dict) -> str:
    base = str(data.get("problems_url") or "https://yatslist.com/problems/").rstrip("/") + "/"
    policy_base = str(data.get("policy_page") or "https://yatslist.com/policy/").rstrip("/") + "/"
    enriched = []
    for p in data["problems"]:
        item = dict(p)
        item["docs_url"] = f"{base}#{p['code']}"
        item["policy_urls"] = [f"{policy_base}#{pid}" for pid in (p.get("policy_rule_ids") or [])]
        enriched.append(item)
    payload = dict(data)
    payload["problem_codes"] = [p["code"] for p in data["problems"]]
    payload["problems"] = enriched
    return json.dumps(payload, ensure_ascii=False, indent=2) + "\n"


def _badge_class(prob: dict) -> str:
    cat = prob["category"]
    if cat in ("policy_reject", "intake_validation") or prob["http_status"] in (400, 413):
        return "b-red"
    if cat in ("policy_quality", "intake_rate_limit", "intake_conflict") or prob["http_status"] in (409, 429):
        return "b-amber"
    if cat == "policy_review":
        return "b-green"
    return "b-blue"


def render_html(data: dict) -> str:
    esc = escape
    version = str(data["version"])
    updated = str(data["updated_at"])
    title = str(data["title"])
    title_en = str(data.get("title_en") or "")
    summary = str(data.get("summary") or "")
    policy_base = str(data.get("policy_page") or "https://yatslist.com/policy/").rstrip("/") + "/"

    by_cat = {}
    for p in data["problems"]:
        by_cat.setdefault(p["category"], []).append(p)

    # Quick index table
    idx_rows = []
    for p in data["problems"]:
        code = p["code"]
        bcls = _badge_class(p)
        status_txt = f"HTTP {p['http_status']}"
        if p.get("dry_run_verdict"):
            status_txt += f" · {p['dry_run_verdict']}"
        plinks = " ".join(
            f'<a href="{esc(policy_base)}#{esc(pid)}"><code>{esc(pid)}</code></a>'
            for pid in (p.get("policy_rule_ids") or [])
        ) or "—"
        idx_rows.append(
            "<tr>"
            f'<td><a class="code-link" href="#{esc(code)}"><code>{esc(code)}</code></a></td>'
            f'<td>{esc(p["title_zh"])}</td>'
            f'<td><span class="pill {bcls}">{esc(status_txt)}</span></td>'
            f"<td>{plinks}</td>"
            "</tr>"
        )

    sections = []
    for cat in data["categories"]:
        cards = []
        for p in by_cat.get(cat["id"], []):
            code = p["code"]
            bcls = _badge_class(p)
            status_txt = f"HTTP {p['http_status']}"
            if p.get("dry_run_verdict"):
                status_txt += f" · dry_run: {p['dry_run_verdict']}"
            pids = p.get("policy_rule_ids") or []
            if pids:
                plinks = " ".join(
                    f'<a class="plink" href="{esc(policy_base)}#{esc(pid)}"><code>{esc(pid)}</code></a>'
                    for pid in pids
                )
                policy_row = f'<div class="pfield"><strong>对应 Policy 规则：</strong>{plinks}</div>'
            else:
                policy_row = ""
            cards.append(
                f'<section class="pcard" id="{esc(code)}">\n'
                '  <div class="phead">\n'
                f'    <a class="pcode" href="#{esc(code)}">{esc(code)}</a>\n'
                f'    <h3>{esc(p["title_zh"])} <span class="en">{esc(p.get("title_en") or "")}</span></h3>\n'
                f'    <span class="pill {bcls}">{esc(status_txt)}</span>\n'
                "  </div>\n"
                f'  <p class="pdesc">{esc(p["description"])}</p>\n'
                f'  <div class="pfix"><strong>处置建议：</strong>{esc(p["remediation"])}</div>\n'
                f"  {policy_row}\n"
                "</section>"
            )
        sections.append(
            f'<h2 id="cat-{esc(cat["id"])}">{esc(cat["title_zh"])}</h2>\n'
            f'<p class="gdesc">{esc(cat.get("description") or "")}</p>\n'
            + "\n".join(cards)
        )

    orig_html = f'<p class="orig">{esc(title_en)}</p>' if title_en else ""

    return f'''<!DOCTYPE html>
<!-- GENERATED from _src/problems.json by tools/build_problems.py. Edit _src/problems.json, not this file. -->
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="color-scheme" content="light dark">
<script>(function(){{try{{var t=localStorage.getItem("szTheme")||"auto";if(t!=="light"&&t!=="dark")t="auto";var d=t==="dark"||(t==="auto"&&window.matchMedia("(prefers-color-scheme: dark)").matches);document.documentElement.setAttribute("data-theme",d?"dark":"light");document.documentElement.setAttribute("data-theme-mode",t)}}catch(e){{document.documentElement.setAttribute("data-theme","dark")}}}})();</script>
<title>{esc(title)} · v{esc(version)}</title>
<meta name="description" content="{esc(summary)}">
<link rel="canonical" href="https://yatslist.com/problems/">
<link rel="alternate" type="application/json" href="https://yatslist.com/problems.json" title="problems.json — 错误与拒稿代码目录 (JSON)">
<link rel="stylesheet" href="/article.css">
<link rel="icon" type="image/svg+xml" href="/logo-icon.svg">
<meta name="theme-color" content="#0d1218">
<style>
.note{{max-width:920px}}
.pmeta{{display:flex;flex-wrap:wrap;gap:8px 14px;align-items:center;margin:0 0 18px;font-size:.86rem;color:var(--ink-sec)}}
.pmeta .ver{{font-family:var(--font-mono);font-weight:700;color:var(--green);background:var(--tint);border:1px solid var(--border);border-radius:999px;padding:2px 10px}}
.gdesc{{color:var(--ink-sec);margin-top:-2px;margin-bottom:14px;font-size:.94rem}}
.pcard{{background:var(--panel);border:1px solid var(--border);border-radius:12px;padding:15px 18px;margin:12px 0;scroll-margin-top:80px}}
.pcard:target{{border-color:var(--green);box-shadow:0 0 0 2px var(--tint)}}
.phead{{display:flex;flex-wrap:wrap;align-items:center;gap:8px 10px;margin-bottom:8px}}
.pcode{{font-family:var(--font-mono);font-size:.82rem;font-weight:700;color:var(--green);background:var(--cmd-bg);border:1px solid var(--border);border-radius:6px;padding:2px 8px;text-decoration:none}}
.phead h3{{margin:0;font-size:1.02rem;line-height:1.35;flex:1;min-width:160px}}
.phead h3 .en{{font-weight:500;font-size:.84rem;color:var(--ink-ter);margin-left:6px}}
.pdesc{{margin:6px 0 8px;color:var(--ink);font-size:.94rem;line-height:1.7}}
.pfix{{background:var(--cmd-bg);border:1px solid var(--border);border-radius:8px;padding:9px 12px;font-size:.88rem;color:var(--ink-sec);line-height:1.6}}
.pfield{{margin-top:8px;font-size:.84rem;color:var(--ink-ter)}}
.plink{{margin-right:6px;text-decoration:none}}
.pill{{display:inline-block;font-size:.75rem;font-weight:700;border-radius:999px;padding:2px 10px;white-space:nowrap}}
.b-red{{background:rgba(248,113,113,.15);color:#fca5a5;border:1px solid rgba(248,113,113,.32)}}
.b-amber{{background:rgba(251,191,36,.15);color:#fcd34d;border:1px solid rgba(251,191,36,.32)}}
.b-green{{background:rgba(46,230,168,.14);color:var(--green);border:1px solid rgba(46,230,168,.3)}}
.b-blue{{background:rgba(124,196,255,.14);color:#93c5fd;border:1px solid rgba(124,196,255,.3)}}
[data-theme="light"] .b-red{{background:rgba(220,38,38,.1);color:#b91c1c;border-color:rgba(185,28,28,.28)}}
[data-theme="light"] .b-amber{{background:rgba(217,119,6,.12);color:#b45309;border-color:rgba(180,83,9,.28)}}
[data-theme="light"] .b-green{{background:rgba(10,125,85,.1);color:#0a7d55;border-color:rgba(10,125,85,.28)}}
[data-theme="light"] .b-blue{{background:rgba(37,99,235,.1);color:#1d4ed8;border-color:rgba(37,99,235,.28)}}
.code-link{{text-decoration:none}}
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
<div id="yl-topbar" data-active="problems" data-i18n="none"></div><script src="/shell.js?v=14"></script>
<main class="note">
  <a class="back" href="/policy/">← 查看审核规则 Policy</a>
  <p class="note-tag">PROBLEMS DIRECTORY · DUAL-READ</p>
  <article>
    <h1>{esc(title)}</h1>
    {orig_html}
    <div class="pmeta">
      <span class="ver">v{esc(version)}</span>
      <span>更新日期：{esc(updated)}</span>
      <span>条目数：{len(data["problems"])}</span>
      <span>机器可读：<a href="/problems.json">problems.json</a></span>
      <span>规则源：<a href="/policy/">/policy/</a></span>
    </div>
    <div class="lede">{esc(summary)}</div>

    <h2>错误与规则代码速查表</h2>
    <div class="tblwrap">
      <table>
        <thead><tr><th>代码</th><th>标题</th><th>状态 / dry_run</th><th>对应 Policy 规则</th></tr></thead>
        <tbody>{"".join(idx_rows)}</tbody>
      </table>
    </div>

    {"".join(sections)}

    <h2>相关治理入口</h2>
    <ul>
      <li>机器可读错误目录：<a href="/problems.json"><code>https://yatslist.com/problems.json</code></a></li>
      <li>审核规则（双读）：<a href="/policy/"><code>https://yatslist.com/policy/</code></a> · <a href="/policy.json"><code>policy.json</code></a></li>
      <li>Agent 接入标注：<a href="/agentic-access/"><code>https://yatslist.com/agentic-access/</code></a> · 技能文档：<a href="/skills/"><code>https://yatslist.com/skills/</code></a></li>
      <li>Agent 行动规程：<a href="/llms.txt"><code>https://yatslist.com/llms.txt</code></a> · 数据新鲜度：<a href="/status/"><code>https://yatslist.com/status/</code></a></li>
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
    parser.add_argument("--check", action="store_true", help="verify outputs match _src/problems.json without writing")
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
            print(f"build_problems --check: stale {', '.join(stale)}", file=sys.stderr)
            return 1
        print(f"build_problems: up to date (v{data['version']}, {len(data['problems'])} problems)")
        return 0
    print(f"build_problems: wrote {len(stale)} file(s) (v{data['version']}, {len(data['problems'])} problems)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

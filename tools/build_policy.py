#!/usr/bin/env python3
"""Generate /policy.json and /policy/index.html from the single source site/_src/policy.json.

Usage:
  python3 tools/build_policy.py          write policy.json and policy/index.html
  python3 tools/build_policy.py --check  exit 1 if outputs differ from _src/policy.json
"""
import argparse
import json
import re
import sys
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "_src" / "policy.json"
OUT_JSON = ROOT / "policy.json"
OUT_HTML = ROOT / "policy" / "index.html"

VALID_DISPOSITIONS = ("reject", "needs_info", "pending_human")
CODE_RE = re.compile(r"^[A-Z][A-Z0-9-]{2,40}$")
SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+$")


def load_source(src_path: Path) -> dict:
    if not src_path.is_file():
        raise SystemExit(f"build_policy: missing source {src_path}")
    data = json.loads(src_path.read_text(encoding="utf-8"))
    for key in ("schema", "version", "updated_at", "title", "dispositions", "groups", "rules"):
        if not data.get(key):
            raise ValueError(f"{src_path}: missing required field {key!r}")
    if not SEMVER_RE.fullmatch(str(data["version"])):
        raise ValueError(f"{src_path}: version must be semver X.Y.Z")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(data["updated_at"])):
        raise ValueError(f"{src_path}: updated_at must be YYYY-MM-DD")
    seen = set()
    group_ids = {g["id"] for g in data["groups"]}
    for idx, rule in enumerate(data["rules"]):
        rid = rule.get("id", "")
        code = rule.get("code", "")
        if not CODE_RE.fullmatch(rid):
            raise ValueError(f"rules[{idx}]: invalid id {rid!r}")
        if code != rid:
            raise ValueError(f"rules[{idx}] ({rid}): code {code!r} must match id")
        if rid in seen:
            raise ValueError(f"rules[{idx}]: duplicate id {rid!r}")
        seen.add(rid)
        if rule.get("disposition") not in VALID_DISPOSITIONS:
            raise ValueError(f"rules[{idx}] ({rid}): invalid disposition {rule.get('disposition')!r}")
        if rule.get("group") not in group_ids:
            raise ValueError(f"rules[{idx}] ({rid}): unknown group {rule.get('group')!r}")
        for req_text in ("rule", "why", "scope"):
            val = rule.get(req_text)
            if not isinstance(val, str) or not val.strip():
                raise ValueError(f"rules[{idx}] ({rid}): {req_text} is required and must be a non-empty string")
        if not rule.get("allowed_examples") or not rule.get("disallowed_examples"):
            raise ValueError(f"rules[{idx}] ({rid}): allowed_examples and disallowed_examples are required")
    return data


def render_json(data: dict) -> str:
    payload = dict(data)
    codes = [r["id"] for r in data["rules"]]
    payload["rule_ids"] = codes
    payload["rule_codes"] = codes
    return json.dumps(payload, ensure_ascii=False, indent=2) + "\n"


def render_html(data: dict) -> str:
    esc = escape
    version = str(data["version"])
    updated = str(data["updated_at"])
    title = str(data["title"])
    title_en = str(data.get("title_en") or "")
    summary = str(data.get("summary") or "")
    dispositions = data["dispositions"]
    rules_by_group = {}
    for rule in data["rules"]:
        rules_by_group.setdefault(rule["group"], []).append(rule)

    disp_badge_cls = {
        "reject": "d-reject",
        "needs_info": "d-info",
        "pending_human": "d-human",
    }

    # Quick index table
    idx_rows = []
    for r in data["rules"]:
        rid = r["id"]
        dmeta = dispositions[r["disposition"]]
        dcls = disp_badge_cls[r["disposition"]]
        idx_rows.append(
            "<tr>"
            f'<td><a class="code-link" href="#{esc(rid)}"><code>{esc(rid)}</code></a></td>'
            f'<td>{esc(r["title_zh"])}</td>'
            f'<td><span class="disp {dcls}">{esc(dmeta["label_zh"])}</span></td>'
            f'<td>{esc(r["scope"])}</td>'
            f'<td>{esc(", ".join(r.get("fields") or []))}</td>'
            "</tr>"
        )

    # Dispositions legend
    disp_cards = []
    for dkey in ("reject", "needs_info", "pending_human"):
        dmeta = dispositions[dkey]
        dcls = disp_badge_cls[dkey]
        disp_cards.append(
            '<div class="dcard">'
            f'<span class="disp {dcls}">{esc(dmeta["label_zh"])} · {esc(dmeta["label_en"])}</span>'
            f'<p>{esc(dmeta["description"])}</p>'
            "</div>"
        )

    # Rule sections
    sections = []
    for grp in data["groups"]:
        cards = []
        for r in rules_by_group.get(grp["id"], []):
            rid = r["id"]
            dmeta = dispositions[r["disposition"]]
            dcls = disp_badge_cls[r["disposition"]]
            fields_html = "".join(f'<code class="fld">{esc(f)}</code>' for f in (r.get("fields") or []))
            fields_block = f'<div class="rfields">涉及字段：{fields_html}</div>' if fields_html else ""
            problem_link = r.get("problem_url") or f"https://yatslist.com/problems/#{rid}"
            ok_items = "".join(f"<li>{esc(x)}</li>" for x in r["allowed_examples"])
            no_items = "".join(f"<li>{esc(x)}</li>" for x in r["disallowed_examples"])
            rule_text = r.get("rule") or r.get("description") or ""
            cards.append(
                f'<section class="rcard" id="{esc(rid)}">\n'
                '  <div class="rhead">\n'
                f'    <a class="rcode" href="#{esc(rid)}">{esc(rid)}</a>\n'
                f'    <h3>{esc(r["title_zh"])} <span class="en">{esc(r.get("title_en") or "")}</span></h3>\n'
                f'    <span class="disp {dcls}">{esc(dmeta["label_zh"])}</span>\n'
                "  </div>\n"
                f'  <p class="rdesc">{esc(rule_text)}</p>\n'
                '  <dl class="rmeta">\n'
                f'    <div><dt>设立原因 / Why</dt><dd>{esc(r["why"])}</dd></div>\n'
                f'    <div><dt>适用范围 / Scope</dt><dd>{esc(r["scope"])}</dd></div>\n'
                "  </dl>\n"
                f"  {fields_block}\n"
                '  <div class="rex-grid">\n'
                f'    <div class="rex ok"><div class="rex-t">✓ 允许示例</div><ul>{ok_items}</ul></div>\n'
                f'    <div class="rex no"><div class="rex-t">✕ 不允许示例</div><ul>{no_items}</ul></div>\n'
                "  </div>\n"
                f'  <div class="rlinks">错误目录条目：<a href="{esc(problem_link)}"><code>/problems/#{esc(rid)}</code></a></div>\n'
                "</section>"
            )
        sections.append(
            f'<h2>{esc(grp["title_zh"])}</h2>\n'
            f'<p class="gdesc">{esc(grp.get("description") or "")}</p>\n'
            + "\n".join(cards)
        )

    principles_html = "".join(f"<li>{esc(p)}</li>" for p in (data.get("review_principles") or []))
    orig_html = f'<p class="orig">{esc(title_en)}</p>' if title_en else ""

    return f'''<!DOCTYPE html>
<!-- GENERATED from _src/policy.json by tools/build_policy.py. Edit _src/policy.json, not this file. -->
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="color-scheme" content="light dark">
<script>(function(){{try{{var t=localStorage.getItem("szTheme")||"auto";if(t!=="light"&&t!=="dark")t="auto";var d=t==="dark"||(t==="auto"&&window.matchMedia("(prefers-color-scheme: dark)").matches);document.documentElement.setAttribute("data-theme",d?"dark":"light");document.documentElement.setAttribute("data-theme-mode",t)}}catch(e){{document.documentElement.setAttribute("data-theme","dark")}}}})();</script>
<title>{esc(title)} · v{esc(version)}</title>
<meta name="description" content="{esc(summary)}">
<link rel="canonical" href="https://yatslist.com/policy/">
<link rel="alternate" type="application/json" href="https://yatslist.com/policy.json" title="policy.json — 审核规则 (JSON)">
<link rel="stylesheet" href="/article.css">
<link rel="icon" type="image/svg+xml" href="/logo-icon.svg">
<meta name="theme-color" content="#0d1218">
<style>
.note{{max-width:920px}}
.pmeta{{display:flex;flex-wrap:wrap;gap:8px 14px;align-items:center;margin:0 0 18px;font-size:.86rem;color:var(--ink-sec)}}
.pmeta .ver{{font-family:var(--font-mono);font-weight:700;color:var(--green);background:var(--tint);border:1px solid var(--border);border-radius:999px;padding:2px 10px}}
.dgrid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:10px;margin:14px 0 22px}}
.dcard{{background:var(--panel);border:1px solid var(--border);border-radius:10px;padding:12px 14px}}
.dcard p{{margin:8px 0 0;font-size:.88rem;color:var(--ink-sec);line-height:1.6}}
.disp{{display:inline-block;font-size:.76rem;font-weight:700;border-radius:999px;padding:2px 10px;white-space:nowrap}}
.d-reject{{background:rgba(248,113,113,.15);color:#fca5a5;border:1px solid rgba(248,113,113,.32)}}
.d-info{{background:rgba(251,191,36,.15);color:#fcd34d;border:1px solid rgba(251,191,36,.32)}}
.d-human{{background:rgba(46,230,168,.14);color:var(--green);border:1px solid rgba(46,230,168,.3)}}
[data-theme="light"] .d-reject{{background:rgba(220,38,38,.1);color:#b91c1c;border-color:rgba(185,28,28,.28)}}
[data-theme="light"] .d-info{{background:rgba(217,119,6,.12);color:#b45309;border-color:rgba(180,83,9,.28)}}
[data-theme="light"] .d-human{{background:rgba(10,125,85,.1);color:#0a7d55;border-color:rgba(10,125,85,.28)}}
.gdesc{{color:var(--ink-sec);margin-top:-2px;margin-bottom:14px;font-size:.94rem}}
.rcard{{background:var(--panel);border:1px solid var(--border);border-radius:12px;padding:16px 18px;margin:14px 0;scroll-margin-top:80px}}
.rcard:target{{border-color:var(--green);box-shadow:0 0 0 2px var(--tint)}}
.rhead{{display:flex;flex-wrap:wrap;align-items:center;gap:8px 10px;margin-bottom:8px}}
.rcode{{font-family:var(--font-mono);font-size:.82rem;font-weight:700;color:var(--green);background:var(--cmd-bg);border:1px solid var(--border);border-radius:6px;padding:2px 8px;text-decoration:none}}
.rhead h3{{margin:0;font-size:1.05rem;line-height:1.35;flex:1;min-width:160px}}
.rhead h3 .en{{font-weight:500;font-size:.84rem;color:var(--ink-ter);margin-left:6px}}
.rdesc{{margin:6px 0 10px;color:var(--ink);font-size:.95rem;line-height:1.7}}
.rmeta{{margin:0 0 10px;padding:10px 12px;border-radius:9px;background:var(--cmd-bg);border:1px solid var(--border);display:grid;gap:6px}}
.rmeta div{{display:grid;grid-template-columns:130px 1fr;gap:8px;align-items:baseline;font-size:.86rem;line-height:1.6}}
.rmeta dt{{font-weight:700;color:var(--ink-ter)}}
.rmeta dd{{margin:0;color:var(--ink-sec)}}
.rfields{{font-size:.82rem;color:var(--ink-ter);margin-bottom:10px;display:flex;flex-wrap:wrap;gap:6px;align-items:center}}
.rfields .fld{{font-size:.78rem}}
.rlinks{{margin-top:10px;font-size:.8rem;color:var(--ink-ter)}}
.rex-grid{{display:grid;grid-template-columns:1fr 1fr;gap:10px;margin-top:8px}}
.rex{{border-radius:9px;padding:10px 12px;font-size:.88rem;line-height:1.6}}
.rex.ok{{background:rgba(46,230,168,.06);border:1px solid rgba(46,230,168,.22)}}
.rex.no{{background:rgba(248,113,113,.06);border:1px solid rgba(248,113,113,.22)}}
[data-theme="light"] .rex.ok{{background:rgba(10,125,85,.05);border-color:rgba(10,125,85,.2)}}
[data-theme="light"] .rex.no{{background:rgba(220,38,38,.05);border-color:rgba(185,28,28,.2)}}
.rex-t{{font-weight:700;font-size:.8rem;margin-bottom:4px}}
.rex.ok .rex-t{{color:var(--green)}}
.rex.no .rex-t{{color:#fca5a5}}
[data-theme="light"] .rex.no .rex-t{{color:#b91c1c}}
.rex ul{{margin:0;padding-left:1.15em}}
.rex li{{margin:3px 0;color:var(--ink-sec)}}
.code-link{{text-decoration:none}}
.sitefoot{{border-top:1px solid var(--border);padding:34px 0 42px;text-align:center;margin-top:32px}}
.sf-brand{{font-family:var(--font-mono);font-size:1.15rem;font-weight:700;color:var(--ink)}}
.sf-cur{{color:var(--green)}}
.sf-nav{{display:flex;gap:22px;justify-content:center;flex-wrap:wrap;margin:14px 0 0}}
.sf-nav a{{color:var(--ink-sec);font-weight:600;font-size:.9rem}}
.sf-nav a:hover{{color:var(--green)}}
.sf-small,.sf-copy{{margin:10px 0 0;color:var(--ink-ter);font-size:.82rem}}
@media (max-width:640px){{.rex-grid{{grid-template-columns:1fr}}.rmeta div{{grid-template-columns:1fr;gap:2px}}}}
</style>
</head>
<body>
<div id="yl-topbar" data-active="policy" data-i18n="none"></div><script src="/shell.js?v=14"></script>
<main class="note">
  <a class="back" href="/szevents/">← 返回深圳活动清单</a>
  <p class="note-tag">CURATION POLICY · DUAL-READ</p>
  <article>
    <h1>{esc(title)}</h1>
    {orig_html}
    <div class="pmeta">
      <span class="ver">v{esc(version)}</span>
      <span>更新日期：{esc(updated)}</span>
      <span>适用范围：深圳活动清单（/szevents/）</span>
      <span>机器可读：<a href="/policy.json">policy.json</a></span>
      <span>错误目录：<a href="/problems/">/problems/</a></span>
    </div>
    <div class="lede">
      {esc(summary)}
    </div>

    <h2>审核原则</h2>
    <ul>{principles_html}</ul>

    <h2>处置类型说明</h2>
    <div class="dgrid">
      {"".join(disp_cards)}
    </div>

    <h2>规则代码速查表</h2>
    <div class="tblwrap">
      <table>
        <thead><tr><th>规则 ID</th><th>名称</th><th>处置</th><th>适用范围</th><th>涉及字段</th></tr></thead>
        <tbody>{"".join(idx_rows)}</tbody>
      </table>
    </div>

    {"".join(sections)}

    <h2>机器读取与投稿接入</h2>
    <ul>
      <li>规则 JSON（同源生成，带版本号与更新日期）：<a href="/policy.json"><code>https://yatslist.com/policy.json</code></a></li>
      <li>错误与拒稿代码目录：<a href="/problems/"><code>https://yatslist.com/problems/</code></a> · <a href="/problems.json"><code>problems.json</code></a></li>
      <li>Agent 权限与免费边界：<a href="/agentic-access/"><code>https://yatslist.com/agentic-access/</code></a> · 技能文档：<a href="/skills/"><code>https://yatslist.com/skills/</code></a> · 新鲜度：<a href="/status/"><code>https://yatslist.com/status/</code></a></li>
      <li>Agent 路由与行动规程：<a href="/llms.txt"><code>https://yatslist.com/llms.txt</code></a> · 全站订阅目录：<a href="/index.json"><code>https://yatslist.com/index.json</code></a></li>
      <li>投稿前请先调用 <code>POST https://submit.yatslist.com/v1/events?dry_run=true</code> 预检；审结或预检触发上述规则时，接口会回引对应规则 <code>id</code>（如 <code>REJECT-AD</code>、<code>QUALITY-TIME</code>）并附 <code>docs_url</code>，不含隐私备注文本。</li>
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
    parser.add_argument("--check", action="store_true", help="verify outputs match _src/policy.json without writing")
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
            print(f"build_policy --check: stale {', '.join(stale)}", file=sys.stderr)
            return 1
        print(f"build_policy: up to date (v{data['version']}, {len(data['rules'])} rules)")
        return 0
    print(f"build_policy: wrote {len(stale)} file(s) (v{data['version']}, {len(data['rules'])} rules)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

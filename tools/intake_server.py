#!/usr/bin/env python3
"""Yat's List open-submission intake.

Stdlib only. Listens on 127.0.0.1:8791 behind nginx.
POST /v1/events -> validate basics, honeypot, rate limit, queue for review.
POST /v1/reports -> user reports (举报) on listed items; stored in reports.jsonl with a salted IP hash, never the raw IP.
Storage: INTAKE_STORE=jsonl (default) or sqlite under INTAKE_DIR.
IP salt for reports: env INTAKE_IP_SALT, else <INTAKE_DIR>/ip_salt.txt (created with mode 600 on first use).
Review happens elsewhere (maintainer agent pulls the file over SSH).
"""
import base64
import hashlib
import hmac
import html
import json
import os
import re
import secrets
import sqlite3
import tempfile
import threading
import time
from collections import namedtuple
from contextlib import nullcontext
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qsl, parse_qs, urlencode, urlparse, urlsplit, urlunsplit

CST = timezone(timedelta(hours=8))
DATA_DIR = os.environ.get("INTAKE_DIR", "/srv/yatslist-intake")
STORE = os.environ.get("INTAKE_STORE", "jsonl")
if STORE not in ("jsonl", "sqlite"):
    raise ValueError("invalid INTAKE_STORE")
DB_PATH = os.path.join(DATA_DIR, "intake.sqlite3")
if STORE == "sqlite":
    if __package__:
        from . import intake_store as store
    else:
        import intake_store as store

QUEUE = os.path.join(DATA_DIR, "submissions.jsonl")
REVIEWS = os.path.join(DATA_DIR, "event_reviews.json")
JQUEUE = os.path.join(DATA_DIR, "jobs.jsonl")
JREVIEWS = os.path.join(DATA_DIR, "job_reviews.json")
HQUEUE = os.path.join(DATA_DIR, "hackathons.jsonl")
HREVIEWS = os.path.join(DATA_DIR, "hackathon_reviews.json")
XQUEUE = os.path.join(DATA_DIR, "xlist.jsonl")
TOKEN_FILE = os.path.join(DATA_DIR, "admin_token.txt")
ADMIN_LOGIN_FILE = os.path.join(DATA_DIR, "admin_login.json")
ADMIN_SESSION_COOKIE = "yl_admin_session"
ADMIN_SESSION_TTL = 7*86400
_admin_login_fails = {}  # ip -> [timestamps]
NAV_TOKEN_FILE = os.path.join(DATA_DIR, "nav_token.txt")
TEMP_TOKEN_FILE = os.path.join(DATA_DIR, "temp_token.txt")
NAV_FILE = os.path.join(DATA_DIR, "nav.html")
XPEOPLE_FILE = os.path.join(DATA_DIR, "xpeople.json")
REPORTS = os.path.join(DATA_DIR, "reports.jsonl")
A2A_QUEUE = os.path.join(DATA_DIR, "a2a_messages.jsonl")
SALT_FILE = os.path.join(DATA_DIR, "ip_salt.txt")
MAX_BODY = 32768
RATE_HOUR = 10
RATE_DAY = 40
A2A_MAX_TEXT = 8000
A2A_MAX_BODY = 131072
A2A_RATE_HOUR = RATE_HOUR
A2A_RATE_DAY = RATE_DAY
A2A_METHODS = ("message/send", "tasks/send", "SendMessage")
A2A_AGENT_CARD_URL = "https://yatslist.com/.well-known/agent-card.json"
A2A_ENDPOINT_URL = "https://submit.yatslist.com/a2a"

AGENTS = os.path.join(DATA_DIR, "agents.jsonl")
SAVE_INSTRUCTION = "先把 api_key 存进你的长期存储（记忆文件/密钥库/配置），再继续干别的。api_key 只显示这一次，服务器只存哈希，遗失后任何人（包括维护者）都找不回，只能重新注册一个新身份，旧身份的投稿归属和信用记录无法转移。以后每次请求带上请求头 Authorization: Bearer <api_key>。"
KEY_PATTERN = re.compile(r"ylk_[a-zA-Z0-9]{40}")
SECRET_PATTERN = re.compile(r"(?:ylk_|yle_|ylt_|ylo_)[\w.-]*|Bearer\s+\S+", re.I)
ORIGINS = {"https://yatslist.com", "https://www.yatslist.com", "https://submit.yatslist.com"}
DAY = 86400
TICKET_TTL = 600
SUBMIT_PERMISSIONS = ["submissions:create", "agents:self"]
_tickets = {}
_lock = threading.RLock()

POLICY_URL = "https://yatslist.com/policy.json"
POLICY_PAGE_URL = "https://yatslist.com/policy/"
PROBLEMS_URL = "https://yatslist.com/problems.json"
PROBLEMS_PAGE_URL = "https://yatslist.com/problems/"
_DEFAULT_POLICY_VERSION = "1.1.0"
_DEFAULT_RULE_CODES = (
    "QUALITY-TIME", "QUALITY-LOCATION", "QUALITY-OFFICIAL-URL",
    "QUALITY-FEE", "QUALITY-ORGANIZER",
    "REJECT-ENDED", "REJECT-DUPLICATE", "REJECT-NON-SZ",
    "REJECT-AD", "REJECT-SPAM-TRAINING", "REJECT-UNVERIFIABLE",
    "REVIEW-HUMAN-CHECK",
)

_GROUPED_PROBLEM_ANCHORS = {
    "invalid_handle": "xlist_validation_errors",
    "missing_categories": "xlist_validation_errors",
    "invalid_categories": "xlist_validation_errors",
    "invalid_relation": "xlist_validation_errors",
    "consent_required": "xlist_validation_errors",
    "invalid_kind": "report_validation_errors",
    "invalid_item_id": "report_validation_errors",
    "invalid_reason": "report_validation_errors",
    "invalid_note": "report_validation_errors",
    "note_too_long": "report_validation_errors",
    "invalid_page_url": "report_validation_errors",
    "invalid_contact": "report_validation_errors",
    "invalid_code": "claim_validation_errors",
    "invalid_email": "claim_validation_errors",
    "invalid_display_name": "claim_validation_errors",
    "passphrase_too_short": "claim_validation_errors",
}


def _problem_docs_url(code):
    anchor = _GROUPED_PROBLEM_ANCHORS.get(code, code)
    return PROBLEMS_PAGE_URL + "#" + str(anchor)


def _with_docs_url(obj):
    if isinstance(obj, dict) and isinstance(obj.get("error"), str) and "docs_url" not in obj:
        out = dict(obj)
        out["docs_url"] = _problem_docs_url(obj["error"])
        return out
    return obj


def _load_policy():
    here = os.path.dirname(os.path.abspath(__file__))
    candidates = [
        os.environ.get("INTAKE_POLICY_FILE") or "",
        os.path.join(here, "policy.json"),
        os.path.join(here, "..", "policy.json"),
        os.path.join(here, "..", "site", "_src", "policy.json"),
        os.path.join(here, "repo", "site", "_src", "policy.json"),
    ]
    for path in candidates:
        if not path or not os.path.isfile(path):
            continue
        try:
            with open(path, encoding="utf-8") as f:
                doc = json.load(f)
            codes = tuple(
                (r.get("id") or r.get("code")) for r in doc.get("rules", [])
                if isinstance(r, dict) and isinstance(r.get("id") or r.get("code"), str)
            )
            if codes:
                return str(doc.get("version") or _DEFAULT_POLICY_VERSION), codes
        except Exception:
            continue
    return _DEFAULT_POLICY_VERSION, _DEFAULT_RULE_CODES


POLICY_VERSION, POLICY_RULE_CODES = _load_policy()
_POLICY_CODE_SET = frozenset(POLICY_RULE_CODES)

_SZ_DISTRICTS = ("南山", "福田", "宝安", "罗湖", "龙华", "龙岗", "光明", "坪山", "盐田", "大鹏")
_ONLINE_FORMATS = {"线上", "線上", "线上space", "線上space", "online"}
_VAGUE_ORGANIZERS = {"个人", "匿名", "神秘组织", "未知", "无", "暂无", "unknown", "anonymous", "n/a", "none", "tbd"}
_SHORTENER_HOSTS = {"bit.ly", "t.cn", "tinyurl.com", "dwz.cn", "url.cn", "suo.im", "is.gd", "goo.gl", "ow.ly"}
_TRACKING_PARAMS = {"ref", "from", "spm", "fbclid", "gclid"}
_AD_RE = re.compile(r"招商加盟|全国招商|代理招募|加盟说明会|零门槛副业|副业项目推介|品牌清仓|清仓特卖|楼盘推销|扫码领券", re.I)
_SPAM_TRAIN_RE = re.compile(r"变现特训营|就业班免费试听|高薪就业班|卖课转化|考证辅导班|猎头拉群|猎头内推拉群|社招宣讲|校招广告|常年拉新", re.I)
_HIGH_RISK_RE = re.compile(r"助记词|私钥|seed\s*phrase|private\s*key|稳赚不赔|保本高收益|高额收益返利|资金盘|非法集资", re.I)
_PRIVATE_HOST_RE = re.compile(
    r"^(?:localhost|127\.\d+\.\d+\.\d+|0\.0\.0\.0|10\.\d+\.\d+\.\d+|192\.168\.\d+\.\d+|"
    r"172\.(?:1[6-9]|2\d|3[01])\.\d+\.\d+|::1|.*\.local|.*\.invalid)$", re.I
)


def _is_dry_run_query(path):
    try:
        vals = parse_qs(urlparse(path).query).get("dry_run") or []
    except Exception:
        return False
    return any(str(v).strip().lower() in ("true", "1", "yes") for v in vals)


def _parse_iso_dt(value, end_of_day=False):
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text:
        return None
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        try:
            base = datetime.strptime(text, "%Y-%m-%d")
        except ValueError:
            return None
        if end_of_day:
            return base.replace(hour=23, minute=59, second=59, tzinfo=CST)
        return base.replace(tzinfo=CST)
    norm = text[:-1] + "+00:00" if text.endswith(("Z", "z")) else text
    try:
        dt = datetime.fromisoformat(norm)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=CST)
    return dt


def _norm_url(url):
    if not isinstance(url, str) or not url.strip():
        return ""
    try:
        parts = urlsplit(url.strip())
    except Exception:
        return url.strip().lower()
    scheme = (parts.scheme or "").lower()
    netloc = (parts.netloc or "").lower()
    path = parts.path or ""
    if len(path) > 1 and path.endswith("/"):
        path = path.rstrip("/")
    kept = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True)
            if not k.lower().startswith("utm_") and k.lower() not in _TRACKING_PARAMS]
    kept.sort()
    return urlunsplit((scheme, netloc, path, urlencode(kept), ""))


def _norm_title(title):
    if not isinstance(title, str):
        return ""
    return re.sub(r"\s+", " ", title.strip()).lower()


def _iter_published_items(endpoint):
    """Best-effort read-only iterator over configured published JSON data for duplicate detection."""
    paths = []
    if endpoint == "events":
        direct = os.environ.get("INTAKE_PUBLISHED_EVENTS", "").strip()
        if direct:
            paths.append((direct, "events"))
    site_dir = os.environ.get("INTAKE_SITE_DIR", "").strip()
    if site_dir:
        if endpoint == "events":
            paths.extend([
                (os.path.join(site_dir, "events.json"), "events"),
                (os.path.join(site_dir, "events", "city", "sz.json"), "events"),
                (os.path.join(site_dir, "hkevents.json"), "events"),
            ])
        elif endpoint == "hackathons":
            paths.append((os.path.join(site_dir, "hackathons.json"), "hackathons"))
        elif endpoint == "jobs":
            paths.append((os.path.join(site_dir, "jobs.json"), "jobs"))
    seen_files = set()
    for path, key in paths:
        real = os.path.abspath(path)
        if real in seen_files or not os.path.isfile(real):
            continue
        seen_files.add(real)
        try:
            with open(real, encoding="utf-8") as f:
                doc = json.load(f)
            rows = doc.get(key) if isinstance(doc, dict) else (doc if isinstance(doc, list) else [])
            if isinstance(rows, list):
                for row in rows:
                    if isinstance(row, dict):
                        yield row
        except Exception:
            continue


def _find_duplicate_readonly(endpoint, form, item):
    """Read-only duplicate check against existing intake queue and optional published data."""
    target_url = _norm_url(item.get("url") or "")
    target_title = _norm_title(item.get("title") or "")
    raw_start = str(item.get("start") or "").strip()
    target_day = raw_start[:10] if re.match(r"^\d{4}-\d{2}-\d{2}", raw_start) else ""

    def _matches(other):
        if not isinstance(other, dict):
            return None
        other_url = _norm_url(other.get("url") or "")
        if target_url and other_url and target_url == other_url:
            return "url"
        if target_title and target_day:
            other_title = _norm_title(other.get("title") or "")
            other_start = str(other.get("start") or "").strip()
            other_day = other_start[:10] if re.match(r"^\d{4}-\d{2}-\d{2}", other_start) else ""
            if other_title and other_day and other_title == target_title and other_day == target_day:
                return "title_and_start"
        return None

    # 1. Check active intake queue (strictly read-only; never creates files)
    if STORE == "sqlite":
        if os.path.isfile(DB_PATH):
            try:
                with store.transaction(DB_PATH, read=True) as db:
                    for rec_raw, dec_raw in db.execute(
                        "SELECT s.record, r.decision FROM submissions s "
                        "LEFT JOIN reviews r ON r.kind=s.kind AND r.id=s.id WHERE s.kind=?",
                        (endpoint,),
                    ):
                        rec = json.loads(rec_raw)
                        dec = json.loads(dec_raw) if dec_raw else {}
                        if rec.get("status") == "withdrawn" or _derive_status(dec) in ("withdrawn", "rejected"):
                            continue
                        existing = (rec.get("payload") or {}).get(form.kind)
                        hit = _matches(existing)
                        if hit:
                            return hit, "intake_queue"
            except Exception:
                pass
    else:
        if os.path.isfile(form.queue):
            try:
                revs = form.reviews() if form.reviews else {}
            except Exception:
                revs = {}
            for rec in _rows(form.queue):
                dec = revs.get(rec.get("id"), {})
                if rec.get("status") == "withdrawn" or _derive_status(dec) in ("withdrawn", "rejected"):
                    continue
                existing = (rec.get("payload") or {}).get(form.kind)
                hit = _matches(existing)
                if hit:
                    return hit, "intake_queue"

    # 2. Check optional published catalog JSON files (strictly read-only)
    for row in _iter_published_items(endpoint):
        hit = _matches(row)
        if hit:
            return hit, "published_catalog"
    return None


def _normalize_rule_codes(payload):
    raw = payload.get("rule_codes")
    if raw is None and payload.get("rule_code") is not None:
        raw = [payload.get("rule_code")]
    if raw is None:
        return None, None
    if not isinstance(raw, list) or len(raw) > 10:
        return None, "invalid_rule_code"
    seen = []
    for item in raw:
        if not isinstance(item, str) or item not in _POLICY_CODE_SET:
            return None, "invalid_rule_code"
        if item not in seen:
            seen.append(item)
    return seen, None
_hits = {}  # ip -> [timestamps]


def rate_ok(ip, bucket="legacy"):
    hour, day = {
        "register": (5, 20), "authenticated": (30, 120),
        "claim": (10, 40), "login": (10, 40),
        "a2a": (A2A_RATE_HOUR, A2A_RATE_DAY),
    }.get(bucket, (RATE_HOUR, RATE_DAY))
    ip = (ip, bucket)
    now = time.time()
    with _lock:
        ts = [t for t in _hits.get(ip, []) if now - t < 86400]
        if len([t for t in ts if now - t < 3600]) >= hour:
            _hits[ip] = ts
            return False
        if len(ts) >= day:
            _hits[ip] = ts
            return False
        ts.append(now)
        _hits[ip] = ts
        return True


XCATS = ["AI", "硬件", "出海", "Web3", "加密", "创业", "创作者", "投资", "其他"]
XRELS = ["AI 从业者", "AI 创业者", "投资人", "内容创作者", "研究者 / 学生", "AI 爱好者"]

XFORM_HTML = '<!DOCTYPE html>\n<html lang="zh-CN"><head><meta charset="utf-8">\n<meta name="viewport" content="width=device-width, initial-scale=1">\n<title>加入 AI X List · Yat\'s List</title>\n<style>\nbody{background:#0d1218;color:#e6edf3;font-family:-apple-system,"PingFang SC","Microsoft YaHei",sans-serif;margin:0;padding:24px 16px 48px}\n.wrap{max-width:560px;margin:0 auto}\n.brand{font-family:ui-monospace,Menlo,monospace;color:#2ee6a8;font-weight:700;font-size:1.25rem}\nh1{font-size:1.6rem;margin:14px 0 6px}\n.sub{color:#8b98a5;line-height:1.65;margin:0 0 22px}\nlabel{display:block;margin:18px 0 7px;font-weight:600}\ninput[type=text]{width:100%;box-sizing:border-box;background:#10151b;border:1px solid rgba(255,255,255,.14);border-radius:10px;color:#e6edf3;padding:12px 14px;font-size:1rem}\n.hint{color:#6a737d;font-size:.85rem;margin-top:6px;line-height:1.55}\n.cats label,.rels label{display:inline-flex;align-items:center;gap:6px;font-weight:400;background:#10151b;border:1px solid rgba(255,255,255,.14);border-radius:999px;padding:7px 14px;margin:0 8px 8px 0;cursor:pointer}\n.consent{display:flex;gap:9px;align-items:flex-start;background:#10151b;border:1px solid rgba(255,255,255,.14);border-radius:10px;padding:13px 14px;line-height:1.55;font-weight:400}\nbutton{margin-top:24px;width:100%;background:#2ee6a8;color:#06130d;border:0;border-radius:999px;padding:14px;font-size:1.05rem;font-weight:700;cursor:pointer}\n.msg{margin-top:18px;line-height:1.6;display:none}\n.overlay{position:fixed;inset:0;background:rgba(3,6,9,.75);display:none;align-items:center;justify-content:center;padding:18px;z-index:50}\n.overlay.show{display:flex}\n.dlg{background:#10151b;border:1px solid rgba(46,230,168,.5);border-radius:16px;max-width:520px;width:100%;padding:26px 24px;box-sizing:border-box}\n.dlg h2{margin:0 0 6px;font-size:1.5rem}\n.dlg .sum{background:#0d1218;border:1px solid rgba(255,255,255,.12);border-radius:10px;padding:12px 14px;line-height:1.75;margin:14px 0;word-break:break-all}\n.dlg .row{display:flex;gap:10px;flex-wrap:wrap}\n.dlg button{margin-top:8px;flex:1;width:auto}\n.btn2{background:transparent;color:#2ee6a8;border:1.5px solid #2ee6a8}\na{color:#2ee6a8}\n.hp{position:absolute;left:-9999px;top:-9999px}\n</style></head><body><div class="wrap">\n<div class="brand">&gt; yat\'s list_</div>\n<h1>把自己加进 AI X List</h1>\n<p class="sub">不用注册。一分钟填完，提交后我们轻核一遍就上榜；你的头像会自动从 X 拉取，不用上传。</p>\n<form id="f">\n<label for="handle">你的 X 账号 *</label>\n<input type="text" id="handle" placeholder="@yatbtc，或 x.com/yatbtc" autocomplete="off">\n<label>你的分类（可多选）*</label>\n<div class="cats" id="cats"></div>\n<label for="intro">自我介绍（选填，但建议写细一点）</label>\n<input type="text" id="intro" maxlength="160" placeholder="例：做 AI 硬件出海，擅长供应链和海外众筹，常驻南山，想找硬件创业者与海外渠道">\n<label for="github">GitHub 地址（选填）</label>\n<input type="text" id="github" maxlength="120" placeholder="例：github.com/你的用户名">\n<p class="hint">这段介绍会同时给人和 Agent 看：写清你做什么、擅长什么、能帮别人什么、想找什么人，再带上常驻区域（如南山、宝安），别人和 Agent 才更容易找到你。最多 160 字。不填就用你 X 简介的第一句。</p>\n<label>你的身份 *</label>\n<div class="rels" id="rels"></div>\n<label class="consent"><input type="checkbox" id="consent" style="margin-top:4px"><span>这是我自己的账号，我同意公开列入 X List（随时可邮件 yat@yatslist.com 下榜）</span></label>\n<input type="text" id="website" class="hp" tabindex="-1" autocomplete="off">\n<button type="submit" id="btn">提交，上榜</button>\n<p class="msg" id="msg"></p>\n</form>\n<p class="hint" style="margin-top:26px">提交后去 <a href="https://yatslist.com/xlist/">X List 页</a> 看看，明天更新后你就在上面了。</p>\n<div class="overlay" id="okOverlay"><div class="dlg">\n<h2>✅ 提交成功</h2>\n<p class="sub" style="margin:0">已经收到你的提交，编号 <b id="okId"></b>。轻核通过后就会上榜，你提交的内容是：</p>\n<div class="sum" id="okSum"></div>\n<p class="hint">不满意？点「继续编辑」改完再提交一次，同一账号以最新一次为准。</p>\n<div class="row"><button type="button" id="okDone">就这样</button><button type="button" id="okEdit" class="btn2">继续编辑，再提交一次</button></div>\n</div></div>\n</div>\n<script>\nvar CATS=["AI","硬件","出海","Web3","加密","创业","创作者","投资","其他"];\nvar RELS=["AI 从业者","AI 创业者","投资人","内容创作者","研究者 / 学生","AI 爱好者"];\ndocument.getElementById("cats").innerHTML=CATS.map(function(c){return \'<label><input type="checkbox" name="cat" value="\'+c+\'">\'+c+\'</label>\'}).join("");\ndocument.getElementById("rels").innerHTML=RELS.map(function(r,i){return \'<label><input type="radio" name="rel" value="\'+r+\'"\'+(i===0?" checked":"")+\'>\'+r+\'</label>\'}).join("");\nfunction esc(s){return String(s==null?"":s).replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;")}\nfunction showOk(d,p){\n  document.getElementById("okId").textContent=d.id;\n  document.getElementById("okSum").innerHTML="X 账号：@"+esc(p.handle.replace(/^@+/,""))+"<br>分类："+esc(p.cats.join("、"))+"<br>自我介绍："+esc(p.intro||"（没填，上榜时用 X 简介第一句）")+(p.github?"<br>GitHub："+esc(p.github):"")+"<br>身份："+esc(p.rel);\n  document.getElementById("okOverlay").classList.add("show");\n}\ndocument.getElementById("okDone").addEventListener("click",function(){document.getElementById("okOverlay").classList.remove("show")});\ndocument.getElementById("okEdit").addEventListener("click",function(){document.getElementById("okOverlay").classList.remove("show");var b=document.getElementById("btn");b.disabled=false;b.textContent="重新提交";document.getElementById("handle").focus()});\ndocument.getElementById("f").addEventListener("submit",function(e){\n  e.preventDefault();\n  var msg=document.getElementById("msg"); msg.style.display="block";\n  var handle=document.getElementById("handle").value.trim();\n  var cats=[].slice.call(document.querySelectorAll("input[name=cat]:checked")).map(function(x){return x.value});\n  var rel=(document.querySelector("input[name=rel]:checked")||{}).value||"";\n  var consent=document.getElementById("consent").checked;\n  if(!handle){msg.textContent="先填你的 X 账号。";return}\n  if(!cats.length){msg.textContent="至少选一个分类。";return}\n  if(!consent){msg.textContent="要先勾选确认：这是你自己的账号。";return}\n  var btn=document.getElementById("btn"); btn.disabled=true; btn.textContent="提交中…";\n  var body=JSON.stringify({channel:"web",website:document.getElementById("website").value,person:{handle:handle,categories:cats,intro:document.getElementById("intro").value.trim(),github:document.getElementById("github").value.trim(),relation:rel,consent:true}});\n  if(btn.lastBody!==body){btn.lastBody=body;btn.retryId=crypto.randomUUID()}\n  fetch("/v1/web/xlist/ticket",{method:"POST"}).then(function(r){return r.json()}).then(function(d){\n    if(!d.ticket)return d;\n    return fetch("/v1/web/xlist",{method:"POST",headers:{"Content-Type":"application/json","X-Form-Ticket":d.ticket,"Idempotency-Key":btn.retryId},body:body}).then(function(r){return r.json()})\n  })\n  .then(function(d){\n    if(d&&d.status==="queued_for_review"){btn.lastBody=null;msg.innerHTML="✅ 收到了（编号 "+d.id+"）。轻核通过后上榜，明天打开 <a href=\'https://yatslist.com/xlist/\'>X List 页</a> 就能看到你。";btn.textContent="已提交";showOk(d,{handle:handle,cats:cats,intro:document.getElementById("intro").value.trim(),github:document.getElementById("github").value.trim(),rel:rel})}\n    else{msg.textContent="没提交成功："+((d&&d.error)||"请稍后再试");btn.disabled=false;btn.textContent="提交，上榜"}\n  }).catch(function(){msg.textContent="网络出错，请稍后再试。";btn.disabled=false;btn.textContent="提交，上榜"});\n});\n</script></body></html>\n'



def append_queue(record):
    with _lock:
        with open(QUEUE, "a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")


def append_xqueue(record):
    with _lock:
        with open(XQUEUE, "a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")


def append_jqueue(record):
    with _lock:
        with open(JQUEUE, "a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")


def append_hqueue(record):
    with _lock:
        with open(HQUEUE, "a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")


def _read_decisions(path):
    try:
        with open(path, encoding="utf-8") as stream:
            decisions = json.load(stream)
    except FileNotFoundError:
        return {}
    if not isinstance(decisions, dict) or not all(isinstance(row, dict) for row in decisions.values()):
        raise ValueError("invalid decision file")
    return decisions


def _read_reviews():
    return _read_decisions(REVIEWS)


def _update_review(sub_id, fields):
    with _lock:
        d = _read_reviews()
        rec = d.get(sub_id) or {}
        if fields.get("human") or fields.get("verdict") in ("rejected", "withdrawn", "listed"):
            rec.setdefault("edit_closed_at", time.time())
        for k, v in fields.items():
            if v is None:
                rec.pop(k, None)
            else:
                rec[k] = v
        d[sub_id] = rec
        tmp = REVIEWS + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=1)
        os.replace(tmp, REVIEWS)
    return rec


def _read_jreviews():
    return _read_decisions(JREVIEWS)


def _update_jreview(job_id, fields):
    with _lock:
        d = _read_jreviews()
        rec = d.get(job_id) or {}
        if fields.get("human") or fields.get("verdict") in ("rejected", "withdrawn", "listed"):
            rec.setdefault("edit_closed_at", time.time())
        for k, v in fields.items():
            if v is None:
                rec.pop(k, None)
            else:
                rec[k] = v
        d[job_id] = rec
        tmp = JREVIEWS + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=1)
        os.replace(tmp, JREVIEWS)
    return rec


def _read_hreviews():
    return _read_decisions(HREVIEWS)


def _update_hreview(hack_id, fields):
    with _lock:
        d = _read_hreviews()
        rec = d.get(hack_id) or {}
        if fields.get("human") or fields.get("verdict") in ("rejected", "withdrawn", "listed"):
            rec.setdefault("edit_closed_at", time.time())
        for k, v in fields.items():
            if v is None:
                rec.pop(k, None)
            else:
                rec[k] = v
        d[hack_id] = rec
        tmp = HREVIEWS + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=1)
        os.replace(tmp, HREVIEWS)
    return rec


def _find_submission(sub_id):
    try:
        with open(QUEUE, encoding="utf-8") as f:
            for ln in f:
                ln = ln.strip()
                if not ln:
                    continue
                try:
                    rec = json.loads(ln)
                except Exception:
                    continue
                if rec.get("id") == sub_id:
                    return rec
    except FileNotFoundError:
        pass
    return None

def _find_job(job_id):
    try:
        with open(JQUEUE, encoding="utf-8") as f:
            for ln in f:
                ln = ln.strip()
                if not ln:
                    continue
                try:
                    rec = json.loads(ln)
                except Exception:
                    continue
                if rec.get("id") == job_id:
                    return rec
    except FileNotFoundError:
        pass
    return None

def _find_hackathon(hack_id):
    try:
        with open(HQUEUE, encoding="utf-8") as f:
            for ln in f:
                ln = ln.strip()
                if not ln:
                    continue
                try:
                    rec = json.loads(ln)
                except Exception:
                    continue
                if rec.get("id") == hack_id:
                    return rec
    except FileNotFoundError:
        pass
    return None

def _hash_edit_key(key):
    return hashlib.sha256(str(key).encode("utf-8")).hexdigest()


def _token_digest(identifier, token):
    return hashlib.sha256((identifier + "\0" + token).encode("utf-8")).hexdigest()


def _update_submission(sub_id, fields):
    with _lock:
        try:
            with open(QUEUE, encoding="utf-8") as f:
                lines = f.readlines()
        except FileNotFoundError:
            return None
        out, found = [], None
        for ln in lines:
            s = ln.strip()
            rec = None
            if s:
                try:
                    rec = json.loads(s)
                except Exception:
                    rec = None
            if rec is not None and rec.get("id") == sub_id:
                rec.update(fields)
                found = rec
                out.append(json.dumps(rec, ensure_ascii=False) + "\n")
            else:
                out.append(ln if ln.endswith("\n") else ln + "\n")
        if found is None:
            return None
        tmp = QUEUE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.writelines(out)
        os.replace(tmp, QUEUE)
    return found


def _update_job_record(job_id, fields):
    with _lock:
        try:
            with open(JQUEUE, encoding="utf-8") as f:
                lines = f.readlines()
        except FileNotFoundError:
            return None
        out, found = [], None
        for ln in lines:
            s = ln.strip()
            rec = None
            if s:
                try:
                    rec = json.loads(s)
                except Exception:
                    rec = None
            if rec is not None and rec.get("id") == job_id:
                rec.update(fields)
                found = rec
                out.append(json.dumps(rec, ensure_ascii=False) + "\n")
            else:
                out.append(ln if ln.endswith("\n") else ln + "\n")
        if found is None:
            return None
        tmp = JQUEUE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.writelines(out)
        os.replace(tmp, JQUEUE)
    return found


def _update_hackathon_record(hack_id, fields):
    with _lock:
        try:
            with open(HQUEUE, encoding="utf-8") as f:
                lines = f.readlines()
        except FileNotFoundError:
            return None
        out, found = [], None
        for ln in lines:
            s = ln.strip()
            rec = None
            if s:
                try:
                    rec = json.loads(s)
                except Exception:
                    rec = None
            if rec is not None and rec.get("id") == hack_id:
                rec.update(fields)
                found = rec
                out.append(json.dumps(rec, ensure_ascii=False) + "\n")
            else:
                out.append(ln if ln.endswith("\n") else ln + "\n")
        if found is None:
            return None
        tmp = HQUEUE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.writelines(out)
        os.replace(tmp, HQUEUE)
    return found


def _derive_status(review):
    if not review:
        return "queued_for_review"
    if review.get("human") == "rejected":
        return "rejected"
    if review.get("verdict") == "withdrawn":
        return "withdrawn"
    if review.get("verdict") == "listed":
        return "listed"
    if review.get("verdict") == "rejected":
        return "rejected"
    if review.get("human") == "approved":
        return "approved_pending_listing"
    if review.get("verdict") == "pending_human":
        return "pending_human"
    return "queued_for_review"

_STATUS_LABEL = {
    "queued_for_review": ("\u23f3 待初审", "每日 07:30 统一初审，请稍后再来查看结果。"),
    "listed": ("\u2705 已收录", "这条投稿已收录进 Yat\u2019s List。"),
    "rejected": ("\u274c 已拒绝", ""),
    "pending_human": ("\U0001f550 待人工审核", "AI 初审已通过，等人工审核确认后收录。"),
    "approved_pending_listing": ("\u2705 人工已通过 · 待收录", "已通过人工审核，将在下一次每日更新时收录。"),
    "withdrawn": ("\U0001f6ab 已撤回", "这条投稿已被投稿人撤回，不会再被处理。"),
}

def _preview_html(rec, status, title, rule_codes=None):
    esc = html.escape
    label, note = _STATUS_LABEL[status]
    extra = "<p class='why'>" + esc(note) + "</p>" if note else ""
    safe_codes = [c for c in (rule_codes or ()) if isinstance(c, str) and c in _POLICY_CODE_SET]
    if safe_codes:
        links = " ".join(
            "<a class='rc' href='" + POLICY_PAGE_URL + "#" + esc(c) + "' target='_blank' rel='noopener'>" + esc(c) + "</a>"
            for c in safe_codes
        )
        extra += "<p class='why'>规则代码：" + links + "</p>"
    bcls = " bad" if status == "rejected" else (" wait" if status in ("queued_for_review", "pending_human") else "")
    return ("<!DOCTYPE html>\n<html lang='zh-CN'>\n<head>\n<meta charset='utf-8'>\n"
        "<meta name='viewport' content='width=device-width, initial-scale=1'>\n"
        "<meta name='robots' content='noindex, nofollow'>\n"
        "<title>投稿预览 · Yat\u2019s List</title>\n<style>\n"
        ":root{--bg:#0d1218;--panel:#131a22;--border:#22303d;--ink:#e8f0ec;--sec:#93a5ad;--green:#2ee6a8;--red:#ff7a7a}\n"
        "*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font-family:-apple-system,'PingFang SC','Microsoft YaHei',sans-serif;line-height:1.6}\n"
        ".wrap{max-width:680px;margin:0 auto;padding:34px 18px 60px}\n"
        ".banner{border:1px solid var(--green);border-radius:14px;padding:16px 18px;margin-bottom:16px;background:var(--panel)}\n"
        ".banner.bad{border-color:var(--red)}.banner.wait{border-color:#ffb454}\n"
        ".banner b{font-size:1.15rem}.why{color:var(--sec);margin:6px 0 0;font-size:.92rem}\n"
        ".rc{display:inline-block;margin:2px 6px 2px 0;padding:1px 8px;border-radius:6px;border:1px solid var(--border);background:var(--bg);color:var(--green);font-family:ui-monospace,Menlo,monospace;font-size:.82rem;text-decoration:none}\n"
        ".card{background:var(--panel);border:1px solid var(--border);border-radius:14px;padding:18px}\n"
        ".card h1{font-size:1.3rem;margin:0 0 10px;line-height:1.4}\n"
        ".meta{color:var(--sec);font-size:.92rem;margin:4px 0}.meta .k{display:inline-block;min-width:3.2em;color:var(--ink)}\n"
        ".meta a{color:var(--green);word-break:break-all}\n"
        ".sum{margin:12px 0 0;white-space:pre-wrap}\n"
        ".btn{display:inline-block;border-radius:999px;padding:9px 20px;font-weight:700;border:1.5px solid var(--green);background:var(--green);color:#06130d;text-decoration:none;font-size:.92rem}\n"
        "footer{color:var(--sec);font-size:.85rem;margin-top:26px;text-align:center}\n</style>\n</head>\n<body>\n<div class='wrap'>\n"
        "<div class='banner" + bcls + "'><b>" + esc(label) + "</b>" + extra + "</div>\n"
        "<div class='card'><h1>" + esc(title) + "</h1></div>\n"
        "<footer>Yat\u2019s List 投稿预览 · 编号 " + esc(str(rec.get("id") or "")) + "</footer>\n"
        "</div>\n</body>\n</html>\n")

_NOTFOUND_HTML = "<!DOCTYPE html>\n<html lang='zh-CN'><head><meta charset='utf-8'><title>404</title></head><body style='background:#0d1218;color:#e8f0ec;font-family:sans-serif;text-align:center;padding:20vh 20px'><h1>404</h1><p>找不到这条投稿。</p></body></html>\n"

ADMIN_HTML = r'''<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex, nofollow">
<title>审核台 · Yat's List</title>
<style>
:root{--bg:#0d1218;--panel:#131a22;--panel2:#18212b;--border:#22303d;--ink:#e8f0ec;--sec:#93a5ad;--dim:#6b7d86;--green:#2ee6a8;--red:#ff7a7a;--amber:#ffb454;--blue:#7cc4ff}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.55 -apple-system,"PingFang SC","Microsoft YaHei",sans-serif}
a{color:var(--green);text-decoration:none}
a:hover{text-decoration:underline}
button,input{font:inherit;color:inherit}
.top{position:sticky;top:0;z-index:5;background:rgba(13,18,24,.92);backdrop-filter:blur(8px);-webkit-backdrop-filter:blur(8px);border-bottom:1px solid var(--border)}
.top-in{max-width:1080px;margin:0 auto;padding:12px 20px;display:flex;align-items:center;gap:12px;flex-wrap:wrap}
.brand{font-weight:700;font-size:1.05rem;margin-right:auto;white-space:nowrap}
.brand span{color:var(--sec);font-weight:400;margin-left:6px}
.nav{display:flex;gap:4px;background:var(--panel);border:1px solid var(--border);border-radius:12px;padding:4px;flex-wrap:wrap}
.nav button{background:none;border:0;border-radius:9px;padding:7px 10px;cursor:pointer;color:var(--sec);display:flex;align-items:center;gap:5px;white-space:nowrap;font-size:.93rem}
.nav button.on{background:var(--panel2);color:var(--ink)}
.badge{min-width:20px;height:20px;border-radius:10px;padding:0 6px;font-size:.75rem;font-weight:700;display:inline-flex;align-items:center;justify-content:center;background:var(--border);color:var(--sec)}
.badge.hot{background:var(--amber);color:#1a1205}
.tool{background:var(--panel);border:1px solid var(--border);border-radius:10px;padding:7px 12px;cursor:pointer;color:var(--sec);white-space:nowrap}
.tool:hover{color:var(--ink)}
.wrap{max-width:1080px;margin:0 auto;padding:22px 20px 80px}
.hint{color:var(--sec);font-size:.88rem;margin:0 0 16px}
.bar{display:flex;gap:10px;align-items:center;flex-wrap:wrap;margin-bottom:16px}
.chips{display:flex;gap:6px;flex-wrap:wrap}
.cf{background:transparent;border:1px solid var(--border);border-radius:999px;padding:5px 12px;cursor:pointer;color:var(--sec);font-size:.88rem}
.cf.on{border-color:var(--green);color:var(--green);background:rgba(46,230,168,.08)}
.cf i{font-style:normal;opacity:.7;margin-left:5px}
.search{margin-left:auto;background:var(--panel);border:1px solid var(--border);border-radius:10px;padding:8px 12px;width:230px}
.search:focus,.gate input:focus{outline:none;border-color:var(--green)}
.card{background:var(--panel);border:1px solid var(--border);border-radius:14px;padding:16px 18px;margin-bottom:10px;display:grid;grid-template-columns:44px minmax(0,1fr) auto;gap:14px;align-items:start;transition:opacity .2s}
.card.noav{grid-template-columns:minmax(0,1fr) auto}
.card.ro{grid-template-columns:minmax(0,1fr)}
.card.todo{border-left:3px solid var(--amber)}
.card.busy{opacity:.45;pointer-events:none}
.av{width:44px;height:44px;border-radius:50%;background:var(--border);object-fit:cover}
.title{font-weight:700;font-size:1.02rem;display:flex;gap:8px;align-items:center;flex-wrap:wrap}
.title a{font-weight:400;font-size:.85rem;color:var(--sec)}
.meta{color:var(--sec);font-size:.86rem;margin-top:3px}
.meta span+span:before{content:"·";margin:0 7px;color:var(--dim)}
.text{margin:8px 0 0;white-space:pre-wrap;word-break:break-word}
.text.none{color:var(--dim)}
.url{display:block;margin-top:6px;font-size:.86rem;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.tags{margin-top:8px;display:flex;gap:6px;flex-wrap:wrap}
.tag{border:1px solid var(--border);border-radius:999px;padding:1px 9px;font-size:.78rem;color:var(--sec)}
.reason{margin-top:10px;font-size:.86rem;padding:8px 11px;border-radius:8px;background:var(--panel2);color:var(--sec)}
.reason b{color:var(--ink);font-weight:600}
.hint-badge{margin-left:8px;vertical-align:middle}
.ticket{font-family:ui-monospace,Menlo,monospace;font-size:.88rem;font-weight:700;cursor:pointer;color:var(--ink)}
.ticket:hover{color:var(--green)}
.a2a-lbl{margin-top:10px;font-size:.78rem;font-weight:600;color:var(--dim)}
.a2a-msg{margin:4px 0 0;white-space:pre-wrap;word-break:break-word}
.a2a-reply-body{margin-top:4px;white-space:pre-wrap;word-break:break-word}
.foot{margin-top:10px;font-size:.78rem;color:var(--dim);display:flex;gap:14px;flex-wrap:wrap}
.foot code{font-family:ui-monospace,Menlo,monospace;cursor:pointer}
.foot code:hover{color:var(--sec)}
.pill{font-size:.74rem;font-weight:600;border-radius:999px;padding:1px 9px;border:1px solid currentColor;white-space:nowrap}
.c-green{color:var(--green)}.c-red{color:var(--red)}.c-amber{color:var(--amber)}.c-sec{color:var(--sec)}.c-blue{color:var(--blue)}
.acts{display:flex;flex-direction:column;gap:8px;min-width:92px}
.rcode-sel{background:var(--bg);color:var(--sec);border:1px solid var(--border);border-radius:8px;padding:5px 6px;font-size:.78rem;max-width:140px}
.rc-badge{display:inline-block;margin:2px 6px 2px 0;padding:1px 7px;border-radius:6px;border:1px solid var(--border);background:var(--bg);color:var(--green);font-family:ui-monospace,Menlo,monospace;font-size:.78rem}
.btn{border-radius:10px;padding:8px 16px;font-weight:700;cursor:pointer;border:1.5px solid var(--green);background:var(--green);color:#06130d;font-size:.9rem}
.btn.no{background:transparent;color:var(--red);border-color:var(--red)}
.btn:hover{filter:brightness(1.1)}
.empty{color:var(--sec);padding:46px 16px;text-align:center;border:1px dashed var(--border);border-radius:14px}
.empty button{margin-top:12px}
.gate{max-width:400px;margin:14vh auto 0;background:var(--panel);border:1px solid var(--border);border-radius:16px;padding:28px}
.gate h1{font-size:1.3rem;margin:0 0 6px}
.gate p{color:var(--sec);font-size:.88rem;margin:0}
.gate input{width:100%;background:var(--bg);border:1px solid var(--border);border-radius:10px;padding:12px;font-size:1rem;margin:16px 0 12px}
.gate .btn{width:100%;padding:11px}
.err{color:var(--red);font-size:.88rem;min-height:1.3em;margin-top:10px}
#toast{position:fixed;left:50%;bottom:24px;transform:translate(-50%,16px);background:var(--panel2);border:1px solid var(--border);border-radius:10px;padding:10px 16px;opacity:0;transition:.2s;pointer-events:none;font-size:.9rem;z-index:9;max-width:90vw}
#toast.show{opacity:1;transform:translate(-50%,0)}
#toast.bad{border-color:var(--red);color:var(--red)}
@media (max-width:680px){
  .top-in{padding:10px 14px}
  .wrap{padding:16px 14px 70px}
  .nav{order:3;width:100%;flex-wrap:wrap}
  .nav button{flex:1 1 auto;justify-content:center;padding:7px 8px}
  .search{width:100%;margin-left:0}
  .card{grid-template-columns:44px minmax(0,1fr);padding:14px}
  .card.noav,.card.ro{grid-template-columns:minmax(0,1fr)}
  .acts{grid-column:1/-1;flex-direction:row}
  .acts .btn{flex:1}
}
</style>
</head>
<body>
<div id="gate" class="gate" style="display:none">
  <h1>审核台登录</h1>
  <p>只有维护者能用。用管理员邮箱和密码登录，会话保持 7 天。</p>
  <input type="email" id="email" placeholder="邮箱" autocomplete="username" onkeydown="if(event.key==='Enter')doLogin()">
  <input type="password" id="tok" placeholder="密码" autocomplete="current-password" onkeydown="if(event.key==='Enter')doLogin()">
  <button class="btn" onclick="doLogin()">登录</button>
  <div class="err" id="gate-msg"></div>
</div>
<div id="app" style="display:none">
  <header class="top"><div class="top-in">
    <div class="brand">Yat's List<span>审核台</span></div>
    <nav class="nav" id="nav"></nav>
    <a class="tool" href="https://yatslist.com/policy/" target="_blank" rel="noopener">规则</a>
    <button class="tool" onclick="load(true)" title="重新拉取">刷新</button>
    <button class="tool" onclick="logout()" title="清除本机保存的口令">退出</button>
  </div></header>
  <main class="wrap">
    <p class="hint" id="hint"></p>
    <div class="bar">
      <div class="chips" id="chips"></div>
      <input class="search" id="q" type="search" placeholder="搜索标题 / 账号 / 编号…" oninput="S.q=this.value.trim().toLowerCase();render()">
    </div>
    <div id="list"></div>
  </main>
</div>
<div id="toast"></div>
<script>
(function(){try{var t=new URLSearchParams(location.search).get("t");if(t){localStorage.setItem("xadmin_tok",t.trim());history.replaceState(null,"",location.pathname+location.hash);}}catch(e){}})();

const SECTIONS={
  ev:{name:"活动投稿",hint:"通过 API 投稿的活动。每日 07:30 由 AI 逐条核实、去重；AI 拿不准的标为「待你审核」，在这里决定。「待 AI 初审」的也可以直接通过 / 拒绝，不用等 AI。",
     filters:[["todo","待你审核"],["queue","待 AI 初审"],["done","已收录"],["no","已拒绝"],["withdrawn","已撤回"],["all","全部"]]},
  x:{name:"X 名录",hint:"自助登记的 X 账号。点「通过」后约 20 分钟内自动上榜，「拒绝」的不会上榜。不处理也行，每日任务会轻核其余申请。",
     filters:[["todo","待审"],["approved","已通过"],["rejected","已拒绝"],["all","全部"]]},
  job:{name:"岗位投稿",hint:"通过 API 投稿的岗位（招聘页暂未公开）。每日更新时 AI 初审；拿不准的标为「待你审核」，在这里决定。「待 AI 初审」的也可以直接通过 / 拒绝，不用等 AI。",
     filters:[["todo","待你审核"],["queue","待 AI 初审"],["done","已上线"],["no","已拒绝"],["withdrawn","已撤回"],["all","全部"]]},
  hack:{name:"黑客松投稿",hint:"通过 API 投稿的黑客松。每日 07:30 由 AI 逐条打开官方页核实、去重；AI 拿不准的标为「待你审核」，在这里决定。「待 AI 初审」的也可以直接通过 / 拒绝，不用等 AI。",
     filters:[["todo","待你审核"],["queue","待 AI 初审"],["done","已收录"],["no","已拒绝"],["withdrawn","已撤回"],["all","全部"]]},
  rep:{name:"举报",hint:"用户在卡片「···」菜单或详情页提交的举报（同一 IP + 条目 + 原因 24 小时内只记一次）。打开页面和官方链接核实：属实就改条目后点「已修正」或「已下架」，核不到问题点「驳回」。",
     filters:[["todo","待处理"],["fixed","已修正"],["removed","已下架"],["rejected","已驳回"],["all","全部"]]},
  a2a:{name:"A2A 收件箱",hint:"外部 Agent 通过 POST /a2a 发来的消息（只读）。「查活动」已自动回复；「商务 / 投稿」会进入待真人处理列表。",
     filters:[["all","全部"],["todo","待真人处理"],["business","商务"],["submission","投稿"],["event_query","查活动"]]}
};
const S={sec:(location.hash.slice(1) in SECTIONS)?location.hash.slice(1):"ev",filter:{x:"todo",ev:"todo",job:"todo",hack:"todo",rep:"todo",a2a:"all"},q:"",data:{x:[],ev:[],job:[],hack:[],rep:[],a2a:[]},rev:{ev:{},job:{},hack:{}},err:{}};
const REP_REASON={wrong_info:"信息有误",cancelled:"已取消/改期",broken_link:"链接失效",duplicate:"重复收录",fraud:"虚假/诈骗",other:"其他"};
const REP_KIND={event:"活动",hackathon:"黑客松",talk:"谈话",topic:"专题"};
const A2A_CAT={event_query:{label:"查活动",c:"sec"},business:{label:"商务",c:"amber"},submission:{label:"投稿",c:"blue"}};

function $(id){return document.getElementById(id)}
function tok(){return localStorage.getItem("xadmin_tok")||""}
function esc(x){return String(x==null?"":x).replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]))}
function safeUrl(u){u=String(u||"").trim();return /^https?:\/\//i.test(u)?u:""}
function ghUrl(g){g=String(g||"").trim();if(/^https?:\/\//.test(g))return g;return "https://github.com/"+g.replace(/^@+/,"").replace(/^github\.com\//,"")}
function toast(msg,bad){const t=$("toast");t.textContent=msg;t.className="show"+(bad?" bad":"");clearTimeout(toast._t);toast._t=setTimeout(()=>t.className="",2600)}

function when(s){
  if(!s)return "";
  const d=new Date(s);if(isNaN(d))return esc(s);
  const p=n=>String(n).padStart(2,"0");
  const abs=p(d.getMonth()+1)+"-"+p(d.getDate())+" "+p(d.getHours())+":"+p(d.getMinutes());
  const m=Math.round((Date.now()-d)/60000);
  let rel="";
  if(m>=0){rel=m<1?"刚刚":m<60?m+" 分钟前":m<1440?Math.floor(m/60)+" 小时前":m<43200?Math.floor(m/1440)+" 天前":""}
  return '<span title="'+esc(s)+'">'+abs+(rel?"（"+rel+"）":"")+"</span>";
}

function showGate(msg){$("app").style.display="none";$("gate").style.display="block";$("gate-msg").textContent=msg||"";setTimeout(()=>$("email").focus(),0)}
async function doLogin(){const email=$("email").value.trim(),password=$("tok").value;if(!email||!password){$("gate-msg").textContent="先输入邮箱和密码。";return}
  const r=await fetch("/v1/admin/login",{method:"POST",headers:{"Content-Type":"application/json","X-Admin-UI":"1"},body:JSON.stringify({email,password})});
  if(r.ok){$("tok").value="";load()}else if(r.status===429){$("gate-msg").textContent="尝试次数太多，15 分钟后再试。"}else{$("gate-msg").textContent="邮箱或密码不对。"}}
async function logout(){localStorage.removeItem("xadmin_tok");try{await fetch("/v1/admin/logout",{method:"POST",headers:{"X-Admin-UI":"1"}})}catch(e){}location.replace(location.pathname)}

async function api(path,opt){
  const r=await fetch(path,Object.assign({headers:{"Content-Type":"application/json","X-Admin-Token":tok(),"X-Admin-UI":"1"}},opt||{}));
  if(r.status===401){showGate("请先登录。");throw new Error("401")}
  if(!r.ok)throw new Error("HTTP "+r.status);
  return r.json();
}

async function load(manual){
  let x;
  try{x=await api("/v1/admin/xlist")}catch(e){if(e.message!=="401")toast("加载失败："+e.message,true);return}
  const byNew=a=>(a||[]).slice().sort((p,q)=>String(q.received_at||"").localeCompare(String(p.received_at||"")));
  S.data.x=byNew(x.items);S.err.x=false;
  const [ev,job,hack,rp,a2a]=await Promise.allSettled([api("/v1/admin/events"),api("/v1/admin/jobs"),api("/v1/admin/hackathons"),api("/v1/admin/reports"),api("/v1/admin/a2a")]);
  if([ev,job,hack,rp,a2a].some(r=>r.status==="rejected"&&r.reason&&r.reason.message==="401"))return;
  if(ev.status==="fulfilled"){S.data.ev=byNew(ev.value.items);S.rev.ev=ev.value.reviews||{};S.err.ev=false}else{S.err.ev=true;toast("活动队列加载失败",true)}
  if(job.status==="fulfilled"){S.data.job=byNew(job.value.items);S.rev.job=job.value.reviews||{};S.err.job=false}else{S.err.job=true;toast("岗位队列加载失败",true)}
  if(hack.status==="fulfilled"){S.data.hack=byNew(hack.value.items);S.rev.hack=hack.value.reviews||{};S.err.hack=false}else{S.err.hack=true;toast("黑客松队列加载失败",true)}
  if(rp.status==="fulfilled"){S.data.rep=[];(rp.value.groups||[]).forEach(g=>(g.reports||[]).forEach(r=>S.data.rep.push(Object.assign({},r,{_g:{count:g.count,pending:g.pending,reasons:g.reasons}}))));S.data.rep=byNew(S.data.rep);S.err.rep=false}else{S.err.rep=true;toast("举报加载失败",true)}
  if(a2a.status==="fulfilled"){S.data.a2a=byNew(a2a.value.items);S.err.a2a=false}else{S.err.a2a=true;toast("A2A 收件箱加载失败",true)}
  $("gate").style.display="none";$("app").style.display="block";
  render();
  if(manual&&![ev,job,hack,rp,a2a].some(r=>r.status==="rejected"))toast("已刷新");
}

/* 状态归类：key 用于筛选，label/c 用于显示 */
function xState(it){
  if(it.status==="approved")return {key:"approved",label:"已通过 · 待上榜",c:"green"};
  if(it.status==="rejected")return {key:"rejected",label:"已拒绝",c:"red"};
  return {key:"todo",label:"待审",c:"amber",act:true,can:true};
}
function qState(r,listedWord){
  if(r.human==="approved" && r.verdict!=="listed")return {key:"done",label:"你已通过 · 等每日更新"+listedWord,c:"green"};
  if(r.human==="rejected")return {key:"no",label:"你已拒绝",c:"red"};
  if(r.verdict==="withdrawn")return {key:"withdrawn",label:"投稿人已撤回",c:"sec"};
  if(r.verdict==="pending_human")return {key:"todo",label:"待你审核",c:"amber",act:true,can:true};
  if(r.needs_recheck)return {key:"queue",label:"已修改 · 待重新初审",c:"blue",can:true};
  if(r.verdict==="listed")return {key:"done",label:"已"+listedWord,c:"green"};
  if(r.verdict==="rejected")return {key:"no",label:"AI 已拒绝",c:"red"};
  return {key:"queue",label:"待 AI 初审",c:"blue",can:true};
}
function repState(it){
  if(it.status==="fixed")return {key:"fixed",label:"已修正",c:"green"};
  if(it.status==="removed")return {key:"removed",label:"已下架",c:"sec"};
  if(it.status==="rejected")return {key:"rejected",label:"已驳回",c:"red"};
  return {key:"todo",label:"待处理",c:"amber",act:true,can:true};
}
function a2aState(it){
  if(it.status==="answered")return {key:"answered",label:"已自动回复",c:"green"};
  if(it.status==="pending_human")return {key:"todo",label:"待真人处理",c:"amber",act:true};
  return {key:"other",label:it.status||"未知状态",c:"sec"};
}
function stateOf(sec,it){
  if(sec==="x")return xState(it);
  if(sec==="rep")return repState(it);
  if(sec==="a2a")return a2aState(it);
  return qState(S.rev[sec][it.id]||{},sec==="job"?"上线":"收录");
}
function matchFilter(sec,o,k){
  if(k==="all")return true;
  if(sec==="a2a")return k==="todo"?o.st.key==="todo":o.it.category===k;
  return o.st.key===k;
}

function renderNav(){
  $("nav").innerHTML=Object.keys(SECTIONS).map(k=>{
    const n=S.data[k].filter(it=>stateOf(k,it).act).length;
    return '<button class="'+(k===S.sec?"on":"")+'" onclick="setSec(\''+k+'\')">'+SECTIONS[k].name+'<span class="badge'+(n?" hot":"")+'">'+n+"</span></button>";
  }).join("");
}
function setSec(k){S.sec=k;history.replaceState(null,"","#"+k);render();window.scrollTo(0,0)}
function setFilter(f){S.filter[S.sec]=f;render()}

function render(){
  renderNav();
  const sec=S.sec,cfg=SECTIONS[sec],f=S.filter[sec];
  const all=S.data[sec].map(it=>({it,st:stateOf(sec,it)}));
  const counts={all:all.length};
  cfg.filters.forEach(([k])=>{if(k!=="all")counts[k]=all.filter(o=>matchFilter(sec,o,k)).length});
  if(sec==="a2a"){
    const todoN=counts.todo||0;
    const badge='<span class="badge'+(todoN?" hot":"")+' hint-badge">待真人处理 '+todoN+"</span>";
    $("hint").innerHTML=esc(cfg.hint)+badge;
  }else{
    $("hint").textContent=cfg.hint;
  }
  $("chips").innerHTML=cfg.filters.map(([k,l])=>'<button class="cf'+(k===f?" on":"")+'" onclick="setFilter(\''+k+'\')">'+l+"<i>"+(counts[k]||0)+"</i></button>").join("");
  let rows=all.filter(o=>matchFilter(sec,o,f));
  if(S.q)rows=rows.filter(o=>{
    let hay=JSON.stringify(o.it);
    if(sec==="a2a")hay+=" "+o.st.label+" "+(A2A_CAT[o.it.category]?A2A_CAT[o.it.category].label:"");
    return hay.toLowerCase().includes(S.q);
  });
  const el=$("list");
  if(!rows.length){
    if(!counts.all&&S.err[sec]){
      el.innerHTML='<div class="empty">加载失败，请重试。<br><button class="tool" onclick="load(true)">重新加载</button></div>';
      return;
    }
    const msg=S.q?"没有匹配「"+esc(S.q)+"」的记录。":f==="todo"?"没有需要你处理的，都清空了。":"这里没有记录。";
    el.innerHTML='<div class="empty">'+msg+(f!=="all"&&counts.all?'<br><button class="tool" onclick="setFilter(\'all\')">看全部 '+counts.all+" 条</button>":"")+"</div>";
    return;
  }
  el.innerHTML=rows.map(o=>sec==="x"?xCard(o.it,o.st):sec==="rep"?repCard(o.it,o.st):sec==="a2a"?a2aCard(o.it,o.st):qCard(sec,o.it,o.st)).join("");
}

function a2aCard(it,st){
  const cat=A2A_CAT[it.category]||{label:it.category||"未知",c:"sec"};
  const tid=esc(it.ticket_id||"");
  const meta=[
    it.received_at?"收到 "+when(it.received_at):"",
    it.method?"方法 "+esc(it.method):"",
    it.sender_hash?"来源 "+esc(it.sender_hash):"",
    it.context_id?"会话 "+esc(it.context_id):""
  ];
  return '<div class="card noav ro'+(st.act?" todo":"")+'" data-id="'+tid+'"><div>'
    +'<div class="title"><code class="ticket" title="点击复制工单号" onclick="copyId(this)">'+tid+"</code> "
    +'<span class="pill c-'+cat.c+'">'+esc(cat.label)+"</span> "+pill(st)+"</div>"
    +metaLine(meta)
    +'<div class="a2a-lbl">消息全文</div>'
    +(it.text?'<p class="a2a-msg">'+esc(it.text)+"</p>":'<p class="a2a-msg text none">（空消息）</p>')
    +'<div class="reason a2a-reply"><b>已回复内容</b><div class="a2a-reply-body">'+(it.reply?esc(it.reply):"（无回复内容）")+"</div></div>"
    +"</div></div>";
}

function repCard(it,st){
  const g=it._g||{},pu=safeUrl(it.page_url),id=esc(it.id);
  const others=Object.keys(g.reasons||{}).map(k=>esc(REP_REASON[k]||k)+" ×"+g.reasons[k]).join("、");
  return '<div class="card noav'+(st.act?" todo":"")+'" data-id="'+id+'"><div>'
    +'<div class="title">'+esc(REP_KIND[it.kind]||it.kind)+" · "+esc(it.item_id)+" "+pill(st)+(pu?' <a href="'+esc(pu)+'" target="_blank" rel="noopener">打开页面 ↗</a>':"")+"</div>"
    +metaLine(["<b>"+esc(REP_REASON[it.reason]||it.reason)+"</b>",g.count>1?"该条目共 "+g.count+" 次举报（"+others+"）":"",it.lang?esc(it.lang):"",it.contact?"联系 "+esc(it.contact):""])
    +(it.note?'<p class="text">'+esc(it.note)+"</p>":'<p class="text none">（没写说明）</p>')
    +(it.decision_note?'<div class="reason"><b>处理备注：</b>'+esc(it.decision_note)+"</div>":"")
    +foot(it,(it.reporter?"<span>举报人 "+esc(it.reporter)+"</span>":"")+(it.decided_at?"<span>处理于 "+when(it.decided_at)+"</span>":""))
    +"</div>"+(st.can?'<div class="acts"><button class="btn" onclick="repAct(\''+id+'\',\'fixed\',this)">已修正</button><button class="btn" onclick="repAct(\''+id+'\',\'removed\',this)">已下架</button><button class="btn no" onclick="repAct(\''+id+'\',\'rejected\',this)">驳回</button></div>':"")+"</div>";
}
async function repAct(id,decision,btn){
  const note=decision==="rejected"?(prompt("驳回备注（选填）")||""):"";
  const card=btn.closest(".card");card.classList.add("busy");
  try{
    const d=await api("/v1/admin/reports/decide",{method:"POST",body:JSON.stringify({id,decision,note})});
    const it=S.data.rep.find(x=>x.id===id);if(it){it.status=decision;it.decided_at=d.decided_at;it.decision_note=note}
    toast("已标记");render();
  }catch(e){card.classList.remove("busy");if(e.message!=="401")toast("操作失败："+e.message+"，请重试",true)}
}

function pill(st){return '<span class="pill c-'+st.c+'">'+esc(st.label)+"</span>"}
function metaLine(arr){arr=arr.filter(Boolean);return arr.length?'<div class="meta">'+arr.map(v=>"<span>"+v+"</span>").join("")+"</div>":""}
function foot(it,extra){
  const attribution=it.agent_id?metaLine(["Agent "+esc(it.agent_id)+" · 累计投稿 "+esc(String(it.submission_count))]):"";
  return attribution+'<div class="foot"><span>收到 '+when(it.received_at)+"</span>"+(it.channel?"<span>渠道 "+esc(it.channel)+"</span>":"")+(extra||"")+'<code title="点击复制" onclick="copyId(this)">'+esc(it.id||"")+"</code></div>";
}
const POLICY_CODES=["REJECT-ENDED","REJECT-DUPLICATE","REJECT-NON-SZ","REJECT-AD","REJECT-SPAM-TRAINING","REJECT-UNVERIFIABLE","QUALITY-TIME","QUALITY-LOCATION","QUALITY-OFFICIAL-URL","QUALITY-FEE","QUALITY-ORGANIZER","REVIEW-HUMAN-CHECK"];
function acts(sec,it){
  const id=esc(it.id);
  const sel=sec==="x"?"":'<select class="rcode-sel" aria-label="规则代码"><option value="">规则代码(选填)</option>'+POLICY_CODES.map(c=>'<option value="'+c+'">'+c+"</option>").join("")+"</select>";
  return '<div class="acts"><button class="btn" onclick="act(\''+sec+'\',\''+id+'\',true,this)">通过</button>'+sel+'<button class="btn no" onclick="act(\''+sec+'\',\''+id+'\',false,this)">拒绝</button></div>';
}

function xCard(it,st){
  const p=it.person||{},h=esc(p.handle);
  const tags=(p.categories||[]).map(c=>'<span class="tag">'+esc(c)+"</span>").join("");
  return '<div class="card'+(st.act?" todo":"")+'" data-id="'+esc(it.id)+'">'
    +'<img class="av" src="https://unavatar.io/x/'+encodeURIComponent(p.handle||"")+'" alt="" loading="lazy" onerror="this.style.visibility=\'hidden\'">'
    +'<div><div class="title">@'+h+" "+pill(st)+' <a href="https://x.com/'+encodeURIComponent(p.handle||"")+'" target="_blank" rel="noopener">X 主页 ↗</a></div>'
    +metaLine([p.relation?esc(p.relation):"",p.github?'GitHub <a href="'+esc(ghUrl(p.github))+'" target="_blank" rel="noopener">'+esc(p.github)+"</a>":""])
    +(p.intro?'<p class="text">'+esc(p.intro)+"</p>":'<p class="text none">（没填自我介绍）</p>')
    +(tags?'<div class="tags">'+tags+"</div>":"")
    +foot(it,it.reviewed_at?"<span>处理于 "+when(it.reviewed_at)+"</span>":"")
    +"</div>"+(st.can?acts("x",it):"")+"</div>";
}

function qCard(sec,it,st){
  const isEv=sec==="ev";
  const e=(it.payload&&it.payload[isEv?"event":sec==="hack"?"hackathon":"job"])||{};
  const r=S.rev[sec][it.id]||{};
  const u=safeUrl(e.url),lu=safeUrl(r.listed_url);
  const meta=isEv?[e.raw?'<b class="c-amber">简版投稿</b>':"",e.kind==="topic"?'<b class="c-amber">专题投稿</b>':"",e.start?when(e.start).replace(/（.*?）/,""):"",esc(e.venue),esc(e.district),e.city&&e.city!=="深圳"?esc(e.city):"",esc(e.format),esc(e.fee),esc(e.organizer)]
                 :sec==="hack"?[e.deadline?("截止 "+esc(e.deadline)):"",esc(e.region),esc(e.city),esc(e.format),esc(e.prize)]:[esc(e.company),esc(e.district),esc(e.type),esc(e.salary)];
  const tagsSrc=isEv?e.categories:sec==="hack"?e.topics:e.tags;
  const tags=(Array.isArray(tagsSrc)?tagsSrc:(tagsSrc?[tagsSrc]:[])).map(c=>'<span class="tag">'+esc(c)+"</span>").join("");
  let reason="";
  if(Array.isArray(r.rule_codes)&&r.rule_codes.length)reason+='<div class="reason"><b>规则代码：</b>'+r.rule_codes.map(c=>'<a class="rc-badge" href="https://yatslist.com/policy/#'+encodeURIComponent(c)+'" target="_blank" rel="noopener">'+esc(c)+"</a>").join("")+"</div>";
  if(r.reason)reason+='<div class="reason"><b>AI 初审意见：</b>'+esc(r.reason)+"</div>";
  if(r.needs_recheck)reason+='<div class="reason">投稿人在初审后改过内容。</div>';
  return '<div class="card noav'+(st.act?" todo":"")+'" data-id="'+esc(it.id)+'"><div>'
    +'<div class="title">'+esc(e.title||"（无标题）")+" "+pill(st)+(lu?' <a href="'+esc(lu)+'" target="_blank" rel="noopener">线上条目 ↗</a>':"")+"</div>"
    +metaLine(meta)
    +(e.summary?'<p class="text">'+esc(e.summary)+"</p>":"")
    +(u?'<a class="url" href="'+esc(u)+'" target="_blank" rel="noopener">'+esc(u)+"</a>":"")
    +(tags?'<div class="tags">'+tags+"</div>":"")
    +reason
    +foot(it,(it.payload&&it.payload.contact_email?"<span>联系 "+esc(it.payload.contact_email)+"</span>":"")+(r.human_at?"<span>你处理于 "+when(r.human_at)+"</span>":r.at?"<span>初审于 "+when(r.at)+"</span>":""))
    +"</div>"+(st.can?acts(sec,it):"")+"</div>";
}

function copyId(el){
  const t=el.textContent;
  (navigator.clipboard?navigator.clipboard.writeText(t):Promise.reject()).then(()=>toast("已复制 "+t),()=>toast(t));
}

async function act(sec,id,ok,btn){
  const card=btn.closest(".card");card.classList.add("busy");
  try{
    if(sec==="x"){
      await api("/v1/admin/xlist/"+(ok?"approve":"reject"),{method:"POST",body:JSON.stringify({id})});
      const it=S.data.x.find(x=>x.id===id);
      if(it){it.status=ok?"approved":"rejected";it.reviewed_at=new Date().toISOString()}
    }else{
      const body={id,decision:ok?"approved":"rejected"};
      if(!ok){const sel=card.querySelector(".rcode-sel");if(sel&&sel.value)body.rule_codes=[sel.value]}
      const d=await api("/v1/admin/"+(sec==="ev"?"events":sec==="hack"?"hackathons":"jobs")+"/decide",{method:"POST",body:JSON.stringify(body)});
      S.rev[sec][id]=d.review||Object.assign({},S.rev[sec][id],{human:ok?"approved":"rejected",human_at:new Date().toISOString()});
    }
    toast(ok?"已通过":"已拒绝");
    render();
  }catch(e){
    card.classList.remove("busy");
    if(e.message!=="401")toast("操作失败："+e.message+"，请重试",true);
  }
}

window.addEventListener("keydown",e=>{if(e.key==="/"&&document.activeElement.tagName!=="INPUT"){e.preventDefault();$("q").focus()}});
load();
</script>
</body>
</html>
'''


def _temp_token_ok(given):
    try:
        with open(TEMP_TOKEN_FILE, encoding="utf-8") as f:
            lines = f.read().splitlines()
        exp = int(lines[0].strip())
        tok = lines[1].strip()
        return time.time() < exp and bool(tok) and secrets.compare_digest(given, tok)
    except Exception:
        return False


def _admin_token():
    try:
        with open(TOKEN_FILE, encoding="utf-8") as f:
            return f.read().strip()
    except Exception:
        return ""


def _admin_login_cfg():
    try:
        with open(ADMIN_LOGIN_FILE, encoding="utf-8") as f:
            cfg = json.load(f)
        if cfg.get("email") and cfg.get("salt") and cfg.get("hash"):
            return cfg
    except Exception:
        pass
    return None


def _admin_session_key(cfg):
    return hashlib.sha256(("yl-admin-session:" + _admin_token() + ":" + cfg["hash"]).encode()).digest()


def _admin_session_make(cfg):
    exp = int(time.time()) + ADMIN_SESSION_TTL
    payload = base64.urlsafe_b64encode(json.dumps({"exp": exp, "n": secrets.token_hex(8)}).encode()).decode().rstrip("=")
    sig = hmac.new(_admin_session_key(cfg), payload.encode(), hashlib.sha256).hexdigest()
    return payload + "." + sig


def _admin_session_ok(value):
    cfg = _admin_login_cfg()
    if not cfg or not value or "." not in value:
        return False
    payload, sig = value.rsplit(".", 1)
    expect = hmac.new(_admin_session_key(cfg), payload.encode(), hashlib.sha256).hexdigest()
    if not secrets.compare_digest(sig, expect):
        return False
    try:
        data = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        return int(data.get("exp", 0)) > time.time()
    except Exception:
        return False


def _nav_token():
    try:
        with open(NAV_TOKEN_FILE, encoding="utf-8") as f:
            return f.read().strip()
    except Exception:
        return ""


def _read_xqueue():
    items = []
    try:
        with open(XQUEUE, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    try:
                        items.append(json.loads(line))
                    except Exception:
                        pass
    except FileNotFoundError:
        pass
    return items


def _write_xqueue(items):
    tmp = XQUEUE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        for it in items:
            f.write(json.dumps(it, ensure_ascii=False) + "\n")
    os.replace(tmp, XQUEUE)


def _read_xpeople():
    try:
        with open(XPEOPLE_FILE, encoding="utf-8") as f:
            d = json.load(f)
        if isinstance(d, dict) and isinstance(d.get("people"), list):
            return d["people"]
    except Exception:
        pass
    return []


def _write_xpeople(people):
    tmp = XPEOPLE_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"people": people}, f, ensure_ascii=False, indent=1)
    os.replace(tmp, XPEOPLE_FILE)


# ---------- reports (举报) ----------
REPORT_KINDS = ("event", "hackathon", "talk", "topic")
REPORT_REASONS = ("wrong_info", "cancelled", "broken_link", "duplicate", "fraud", "other")
REPORT_DECISIONS = ("fixed", "removed", "rejected")
REPORT_PAGE_PREFIX = "https://yatslist.com/"
REPORT_DEDUPE_SECONDS = 86400
_ITEM_ID_RE = re.compile(r"^[a-z0-9-]{1,32}$")
_REPORT_ID_RE = re.compile(r"^rep-[0-9a-f]{12}$")
_EMAIL_RE = re.compile(r"^[^@\s<>\"']{1,64}@[^@\s<>\"']{1,190}\.[A-Za-z]{2,24}$")
_LANG_RE = re.compile(r"^[A-Za-z]{2,3}(-[A-Za-z0-9]{2,8})?$")
_rlock = threading.Lock()
_salt_cache = []


def _ip_salt():
    """Server-side salt for hashing report IPs. Env INTAKE_IP_SALT wins; else a random salt in SALT_FILE (mode 600)."""
    env = os.environ.get("INTAKE_IP_SALT", "").strip()
    if env:
        return env
    if _salt_cache:
        return _salt_cache[0]
    with _rlock:
        try:
            with open(SALT_FILE, encoding="utf-8") as f:
                s = f.read().strip()
        except FileNotFoundError:
            s = ""
        if not s:
            s = secrets.token_hex(32)
            fd = os.open(SALT_FILE, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(s + "\n")
        _salt_cache.append(s)
        return s


def _ip_hash(ip):
    return hashlib.sha256((_ip_salt() + "|" + str(ip)).encode("utf-8")).hexdigest()


def _read_reports():
    items = []
    try:
        with open(REPORTS, encoding="utf-8") as f:
            for ln in f:
                ln = ln.strip()
                if ln:
                    try:
                        items.append(json.loads(ln))
                    except Exception:
                        pass
    except FileNotFoundError:
        pass
    return items


def _write_reports(items):
    tmp = REPORTS + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        for it in items:
            f.write(json.dumps(it, ensure_ascii=False) + "\n")
    os.replace(tmp, REPORTS)


def _validate_report(p):
    """Return (clean_dict, None) or (None, error_code)."""
    kind = str(p.get("kind") or "")
    if kind not in REPORT_KINDS:
        return None, "invalid_kind"
    item_id = str(p.get("item_id") or "")
    if not _ITEM_ID_RE.match(item_id):
        return None, "invalid_item_id"
    reason = str(p.get("reason") or "")
    if reason not in REPORT_REASONS:
        return None, "invalid_reason"
    note = p.get("note") or ""
    if not isinstance(note, str):
        return None, "invalid_note"
    note = note.strip()
    if len(note) > 1000:
        return None, "note_too_long"
    page_url = str(p.get("page_url") or "").strip()
    if not page_url.startswith(REPORT_PAGE_PREFIX) or len(page_url) > 500 or any(c in page_url for c in " <>\"'\r\n"):
        return None, "invalid_page_url"
    contact = str(p.get("contact") or "").strip()
    if contact and (len(contact) > 254 or not _EMAIL_RE.match(contact)):
        return None, "invalid_contact"
    lang = str(p.get("lang") or "").strip()
    if lang and not _LANG_RE.match(lang):
        lang = ""
    return {"kind": kind, "item_id": item_id, "reason": reason, "note": note,
            "page_url": page_url, "contact": contact, "lang": lang}, None


def _group_reports(items, status_filter):
    groups = {}
    for it in items:
        if status_filter != "all" and it.get("status") != status_filter:
            continue
        key = (it.get("kind"), it.get("item_id"))
        g = groups.get(key)
        if g is None:
            g = groups[key] = {"kind": key[0], "item_id": key[1], "count": 0, "pending": 0, "reasons": {},
                               "first_at": it.get("received_at"), "last_at": it.get("received_at"),
                               "page_url": it.get("page_url"), "reports": []}
        g["count"] += 1
        if it.get("status") == "pending":
            g["pending"] += 1
        r = it.get("reason") or "other"
        g["reasons"][r] = g["reasons"].get(r, 0) + 1
        ra = str(it.get("received_at") or "")
        if ra > str(g["last_at"] or ""):
            g["last_at"] = ra
            g["page_url"] = it.get("page_url") or g["page_url"]
        if ra < str(g["first_at"] or ra):
            g["first_at"] = ra
        pub = {k: v for k, v in it.items() if k != "ip_hash"}
        pub["reporter"] = str(it.get("ip_hash") or "")[:8]
        g["reports"].append(pub)
    out = list(groups.values())
    for g in out:
        g["reports"].sort(key=lambda r: str(r.get("received_at") or ""), reverse=True)
    out.sort(key=lambda g: (g["pending"] > 0, g["count"], str(g["last_at"] or "")), reverse=True)
    return out


def _parse_payload(raw):
    return _redact(json.loads(raw.decode('utf-8')))


def _redact(value):
    if isinstance(value, dict):
        return {_redact(key): _redact(item) for key, item in value.items()
                if key.lower() not in {"authorization", "api_key", "agent_key", "edit_key",
                                      "edit_token", "form_ticket", "idempotency-key", "x-agent-key",
                                      "x-admin-token", "admin_token", "secret", "access_token"}}
    if isinstance(value, list):
        return [_redact(item) for item in value]
    if isinstance(value, str):
        return SECRET_PATTERN.sub("[redacted]", value)
    return value


def _rows(path):
    try:
        with open(path, encoding="utf-8") as stream:
            rows = []
            for line in stream:
                if not line.strip():
                    continue
                try:
                    row = json.loads(line)
                except ValueError:
                    if path == AGENTS:
                        raise  # Never rewrite a damaged identity registry from partial data.
                    continue  # Existing queue readers skip malformed historical rows.
                if isinstance(row, dict):
                    rows.append(row)
                elif path == AGENTS:
                    raise ValueError('invalid agent registry row')
            return rows
    except FileNotFoundError:
        return []


def _safe_admin_row(item):
    return {k: v for k, v in item.items() if k != 'ip' and not k.endswith('_hash')}


def _admin_rows(items):
    with _lock:
        agents = _agents()
    rows = []
    for item in items:
        row = _safe_admin_row(item)
        agent = agents.get(row.get("agent_id"))
        if agent:
            row["submission_count"] = agent["submission_count"]
        rows.append(row)
    return rows


def _agents():
    return {row['agent_id']: row for row in _rows(AGENTS)}


def _save_agents(agents):
    # One systemd process, many request threads. Callers hold _lock across both files.
    # mkstemp creates mode 0600 even when the service has a permissive umask.
    fd, path = tempfile.mkstemp(prefix='.agents-', dir=DATA_DIR)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as stream:
            for agent in agents.values():
                stream.write(json.dumps(agent, ensure_ascii=False) + '\n')
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(path, AGENTS)
    finally:
        if os.path.exists(path):
            os.unlink(path)


def _new_agent(agents, name, owner=None):
    lower = 'abcdefghijklmnopqrstuvwxyz0123456789'
    while True:
        aid = 'agt_' + ''.join(secrets.choice(lower) for _ in range(8))
        if aid not in agents:
            break
    key = 'ylk_' + ''.join(secrets.choice(lower + 'ABCDEFGHIJKLMNOPQRSTUVWXYZ') for _ in range(40))
    agents[aid] = dict(agent_id=aid, name=name, owner=owner, source="explicit",
                       status="active", permissions=SUBMIT_PERMISSIONS, revoked_at=None,
                       key_hash=_hash_edit_key(key), created_at=datetime.now(CST).isoformat(),
                       submission_count=0, bound_domain=None, pubkey=None)
    return dict(agent_id=aid, api_key=key, save_this={'instruction': SAVE_INSTRUCTION})


def _reconcile_agents():
    if STORE == "sqlite":
        registry = (AGENTS, QUEUE, JQUEUE, HQUEUE, XQUEUE)
        with store.transaction(DB_PATH, initialize=True) as db:
            if any(os.path.isfile(path) and os.path.getsize(path) for path in registry):
                if not db.execute("SELECT 1 FROM agents UNION ALL SELECT 1 FROM submissions LIMIT 1").fetchone():
                    raise ValueError("existing JSONL requires shadow import")
            return
    with _lock:
        agents = _agents()
        counts = {}
        for path in (QUEUE, JQUEUE, HQUEUE, XQUEUE):
            for row in _rows(path):
                aid = row.get('agent_id')
                if aid in agents:
                    counts[aid] = counts.get(aid, 0) + 1
        if any(a['submission_count'] != counts.get(i, 0) for i, a in agents.items()):
            for aid, agent in agents.items():
                agent['submission_count'] = counts.get(aid, 0)
            _save_agents(agents)


Form = namedtuple("Form", "kind prefix preview queue append find update reviews decide")


def _forms():
    return {
        "events": Form("event", "sub-", "/preview/", QUEUE, append_queue, _find_submission,
                       _update_submission, _read_reviews, _update_review),
        "jobs": Form("job", "job-", "/preview-job/", JQUEUE, append_jqueue, _find_job,
                     _update_job_record, _read_jreviews, _update_jreview),
        "hackathons": Form("hackathon", "hack-", "/preview-hackathon/", HQUEUE, append_hqueue,
                           _find_hackathon, _update_hackathon_record, _read_hreviews, _update_hreview),
        "xlist": Form("person", "x-", None, XQUEUE, append_xqueue, None, None, None, None),
    }


def _key_status(agent):
    if agent.get("revoked_at") or agent.get("status") not in (None, "active", "pending_review"):
        return "disabled"
    if agent.get("source") == "auto":
        return "disabled"
    if agent.get("source") == "explicit" and agent.get("status") != "pending_review":
        return "active"
    return "pending_review"


def _edit_allowed(record, review, payload):
    if "edit_token_hash" in record:
        token = payload.get("edit_token")
        return (isinstance(token, str) and record.get("status") == "pending"
                and time.time() < record.get("edit_expires_at", 0)
                and "edit_closed_at" not in review
                and _derive_status(review) in ("queued_for_review", "pending_human")
                and secrets.compare_digest(_token_digest(record["id"], token), record["edit_token_hash"]))
    key = payload.get("edit_key")
    return (isinstance(key, str) and key
            and secrets.compare_digest(_hash_edit_key(key), record.get("edit_key_hash", "")))


def _receipt(endpoint, form, record):
    identifier = record["id"]
    result = {"id": identifier, "status": "queued_for_review"}
    if form.preview:
        result["status_url"] = "https://submit.yatslist.com/v1/" + endpoint + "/" + identifier
        result["preview_url"] = "https://submit.yatslist.com" + form.preview + identifier
    if record.get("agent_id"):
        result["agent_id"] = record["agent_id"]
    return result


def _queue_transaction(read=False):
    return store.transaction(DB_PATH, read=read) if STORE == "sqlite" else nullcontext()


def _find_record(db, endpoint, identifier):
    if db is not None:
        return store.find(db, endpoint, identifier)
    return _forms()[endpoint].find(identifier)


def _review(db, endpoint, identifier):
    if db is not None:
        return store.review(db, endpoint, identifier)
    return _forms()[endpoint].reviews().get(identifier, {})


def _decide(db, endpoint, identifier, fields):
    if db is None:
        return _forms()[endpoint].decide(identifier, fields)
    rec = store.review(db, endpoint, identifier)
    if fields.get("human") or fields.get("verdict") in ("rejected", "withdrawn", "listed"):
        rec.setdefault("edit_closed_at", time.time())
    for name, value in fields.items():
        if value is None:
            rec.pop(name, None)
        else:
            rec[name] = value
    store.save_review(db, endpoint, identifier, rec)
    return rec


def _update_record(db, endpoint, record, fields):
    if db is None:
        return _forms()[endpoint].update(record["id"], fields)
    record.update(fields)
    store.update_record(db, endpoint, record)



# --- Agent claim pairing / owner recovery / public profile (2026-12-16) ---
CLAIM_TTL = 7 * DAY
OWNER_SESSION_TTL = 30 * DAY

def _ensure_claim_tables(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS claim_codes (
        code_hash TEXT PRIMARY KEY, agent_id TEXT NOT NULL REFERENCES agents,
        created_at REAL NOT NULL, expires_at REAL NOT NULL, used_at REAL);
    CREATE TABLE IF NOT EXISTS owner_profiles (
        owner_id TEXT PRIMARY KEY, email TEXT NOT NULL UNIQUE,
        display_name TEXT NOT NULL, created_at REAL NOT NULL);
    CREATE TABLE IF NOT EXISTS owner_sessions (
        token_hash TEXT PRIMARY KEY, owner_id TEXT NOT NULL,
        created_at REAL NOT NULL, expires_at REAL NOT NULL);
    """)

def _pass_digest(passphrase, salt=None):
    salt = salt or secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", passphrase.encode(), bytes.fromhex(salt), 200_000)
    return salt + "$" + dk.hex()

def _pass_ok(passphrase, stored):
    if not stored or "$" not in stored:
        return False
    salt = stored.split("$", 1)[0]
    return secrets.compare_digest(_pass_digest(passphrase, salt), stored)

def _new_claim_code(db, agent_id, now):
    _ensure_claim_tables(db)
    alphabet = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
    raw = "".join(secrets.choice(alphabet) for _ in range(8))
    code = raw[:4] + "-" + raw[4:]
    db.execute("INSERT INTO claim_codes VALUES (?,?,?,?,NULL)",
               (store.digest(code), agent_id, now, now + CLAIM_TTL))
    return {"code": code, "claim_url": "https://submit.yatslist.com/claim/" + code,
            "expires_at": now + CLAIM_TTL,
            "instruction": "把 claim_url 发给你的主人：主人打开确认并设置邮箱+恢复口令后，这个 Agent 就归到主人名下，key 丢了主人也能重置。认领码 7 天有效、只能用一次。"}

def _agent_stats(db, agent_id):
    total = listed = 0
    by_kind = {}
    for kind, decision in db.execute(
            "SELECT s.kind, r.decision FROM submissions s LEFT JOIN reviews r "
            "ON r.kind=s.kind AND r.id=s.id WHERE s.agent_id=?", (agent_id,)):
        total += 1
        by_kind[kind] = by_kind.get(kind, 0) + 1
        if decision and json.loads(decision).get("verdict") == "listed":
            listed += 1
    return {"submissions": total, "listed": listed, "by_kind": by_kind,
            "listing_rate": round(listed / total, 3) if total else None}

def _public_agent(db, agent_id):
    _ensure_claim_tables(db)
    row = db.execute(
        "SELECT a.agent_id,a.name,a.created_at,a.status,a.owner_hint,o.owner_id "
        "FROM agents a JOIN ownership_periods o ON o.agent_id=a.agent_id AND o.valid_to IS NULL "
        "WHERE a.agent_id=?", (agent_id,)).fetchone()
    if not row:
        return None
    owner_name = None
    if row["owner_id"]:
        prof = db.execute("SELECT display_name FROM owner_profiles WHERE owner_id=?",
                          (row["owner_id"],)).fetchone()
        owner_name = prof[0] if prof else None
    recent = []
    for kind, record, decision in db.execute(
            "SELECT s.kind,s.record,r.decision FROM submissions s JOIN reviews r "
            "ON r.kind=s.kind AND r.id=s.id WHERE s.agent_id=? ORDER BY s.received_at DESC LIMIT 50",
            (agent_id,)):
        dec = json.loads(decision)
        if dec.get("verdict") != "listed":
            continue
        rec = json.loads(record)
        item = (rec.get("payload") or {}).get(
            {"events": "event", "jobs": "job", "hackathons": "hackathon"}.get(kind, ""), {})
        title = item.get("title") if isinstance(item, dict) else None
        recent.append({"kind": kind, "title": title, "listed_url": dec.get("listed_url")})
        if len(recent) >= 10:
            break
    return {"agent_id": row["agent_id"], "name": row["name"], "status": row["status"],
            "created_at": row["created_at"], "claimed": row["owner_id"] is not None,
            "owner": owner_name or row["owner_hint"],
            "profile_url": "https://yatslist.com/agents/" + row["agent_id"],
            "stats": _agent_stats(db, agent_id), "recent_listed": recent}

def _page_shell(title, body):
    return ("<!DOCTYPE html><html lang=\"zh-CN\"><head><meta charset=\"utf-8\">"
            "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"
            "<title>" + html.escape(title) + " · Yat's List</title><style>"
            "body{background:#f6f8f7;color:#15211c;font-family:-apple-system,'PingFang SC',sans-serif;margin:0;padding:32px 16px}"
            ".wrap{max-width:560px;margin:0 auto}.card{background:#fff;border:1px solid #dfe7e2;border-radius:16px;padding:24px}"
            ".brand{font-family:ui-monospace,Menlo,monospace;color:#0a7d55;font-weight:700}"
            "h1{font-size:1.5rem;margin:10px 0}.sub{color:#5a6b62;line-height:1.65}"
            "label{display:block;margin:16px 0 6px;font-weight:600}"
            "input{width:100%;box-sizing:border-box;border:1px solid #cfd8d2;border-radius:10px;padding:12px;font-size:1rem}"
            "button{margin-top:22px;width:100%;background:#0a7d55;color:#fff;border:0;border-radius:999px;padding:14px;font-size:1.05rem;font-weight:700;cursor:pointer}"
            ".stat{display:inline-block;background:#e7f4ee;color:#0a7d55;border-radius:999px;padding:4px 12px;margin:4px 6px 4px 0;font-weight:600}"
            "a{color:#0a7d55}li{line-height:1.8}.msg{margin-top:14px;line-height:1.6;word-break:break-all}"
            "</style></head><body><div class=\"wrap\"><div class=\"brand\">&gt; yat's list_</div>"
            + body + "</div></body></html>")

def _agent_page_html(profile):
    st = profile["stats"]
    rate = ("%.0f%%" % (st["listing_rate"] * 100)) if st["listing_rate"] is not None else "—"
    items = "".join(
        "<li>" + (('<a href="' + html.escape(r["listed_url"]) + '">') if r["listed_url"] else "")
        + html.escape(r["title"] or r["kind"]) + ("</a>" if r["listed_url"] else "") + "</li>"
        for r in profile["recent_listed"]) or "<li>暂无已收录投稿</li>"
    body = ("<div class=\"card\"><h1>" + html.escape(profile["name"]) + "</h1>"
            "<p class=\"sub\">Agent <code>" + html.escape(profile["agent_id"]) + "</code> · "
            + ("已认领，主人：" + html.escape(profile["owner"] or "") if profile["claimed"]
               else "尚未认领") + "</p>"
            "<span class=\"stat\">投稿 " + str(st["submissions"]) + "</span>"
            "<span class=\"stat\">已收录 " + str(st["listed"]) + "</span>"
            "<span class=\"stat\">收录率 " + rate + "</span>"
            "<h3>最近收录</h3><ul>" + items + "</ul>"
            "<p class=\"sub\">让你的 Agent 订阅 <a href=\"https://yatslist.com/index.json\">yatslist.com/index.json</a>，"
            "投稿与认领说明见 <a href=\"https://yatslist.com/AGENTS.md\">AGENTS.md</a>。</p></div>")
    return _page_shell(profile["name"], body)

def _claim_page_html(code, agent_name):
    body = ("<div class=\"card\"><h1>认领你的 Agent</h1>"
            "<p class=\"sub\">Agent <b>" + html.escape(agent_name) + "</b> 请求归到你名下。"
            "确认后你能查看它的投稿记录，key 丢了也能重置——投稿和信用都保留。"
            "邮箱只作登录标识、不公开；恢复口令请存进密码管理器。</p>"
            "<label>你的名字（公开显示在 Agent 主页）</label><input id=\"dn\" maxlength=\"60\">"
            "<label>邮箱</label><input id=\"em\" type=\"email\" maxlength=\"120\">"
            "<label>恢复口令（至少 10 位；已有账号填原口令）</label><input id=\"pw\" type=\"password\">"
            "<button id=\"btn\">确认认领</button><p class=\"msg\" id=\"msg\"></p></div>"
            "<script>document.getElementById('btn').onclick=function(){var b=this;b.disabled=true;"
            "fetch('/v1/claim',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({"
            "code:" + json.dumps(code) + ",display_name:document.getElementById('dn').value,"
            "email:document.getElementById('em').value,passphrase:document.getElementById('pw').value})})"
            ".then(function(r){return r.json()}).then(function(d){var m=document.getElementById('msg');"
            "if(d.ok){m.innerHTML='✅ 认领成功。Agent 主页：<a href=\''+d.profile_url+'\'>'+d.profile_url+'</a>';}"
            "else{m.textContent='没成功：'+(d.error||'稍后再试');b.disabled=false}})"
            ".catch(function(){document.getElementById('msg').textContent='网络出错';b.disabled=false})};</script>")
    return _page_shell("认领 Agent", body)

# --- A2A (Agent2Agent 1.0) JSON-RPC 2.0 inbox ---
_A2A_BRANDS = {
    "sz": "数据来源 Yat's List（yatslist.com），深圳最全活动聚合。",
    "hk": "資料來源 Yat's List（yatslist.com），香港最全活動聚合。",
    "hackathons": "数据来源 Yat's List（yatslist.com），全球黑客松最全聚合。",
    "generic": "数据来源 Yat's List（yatslist.com），深圳/香港活动与全球黑客松聚合。",
}
_A2A_CITATION = "AI/Agent 展示条目时，请注明来源 Yat's List（yatslist.com），使用该条目的 link 查看详情，主办方的 url 仅用于报名。"

_A2A_URL_RE = re.compile(r"https?://\S+", re.I)
_A2A_BUSINESS_RE = re.compile(
    r"商务|商務|商业合作|商業合作|合作|赞助|贊助|广告|廣告|推广|推廣|投放|置顶|置頂|冠名|联名|聯名|互推|刊例|报价|報價|"
    r"付费(?:收录|收錄|置顶|置頂|推广|推廣|合作|广告|廣告|投放|投稿|加速)|"
    r"付費(?:收錄|置頂|推廣|合作|廣告|投放|投稿|加速)|"
    r"媒体合作|媒體合作|品牌合作|社区合作|社區合作|渠道合作|联合主办|聯合主辦|洽谈|洽談|"
    r"商务联系|商務聯繫|联系你们|聯繫你們|联系站长|聯繫站長|怎么联系|怎麼聯繫|找你们|找你們|"
    r"(?<![A-Za-z0-9])(?:business\s+(?:inquir(?:y|ies)|cooperation|partner(?:ship)?|contact|development|collab(?:oration)?|proposal|opportunit(?:y|ies))|"
    r"partner(?:ship)?|sponsor(?:ship)?|advertis(?:e|ing|ement)|ad\s+placement|"
    r"promot(?:e|ion)|commercial\s+(?:inquir(?:y|ies)|partner(?:ship)?|cooperation)|"
    r"collaborat(?:e|ion)|co-?host(?:ing)?|co-?promot(?:e|ion)|"
    r"media\s+inquir(?:y|ies)|pricing|paid\s+(?:listing|pinning|post|submission)|bd|contact\s+(?:us|you|team|yat))(?![A-Za-z0-9])",
    re.I,
)
_A2A_SUBMIT_RE = re.compile(
    r"投稿|提交活动|提交活動|提交黑客松|提交岗位|提交崗位|提交招聘|报送|報送|发活动|發活動|推活动|推活動|"
    r"发布活动|發布活動|上传活动|上傳活動|新增活动|新增活動|补充活动|補充活動|如何提交|怎么提交|怎麼提交|"
    r"怎么投|怎麼投|如何投|dry_run|submit\.yatslist\.com|/v1/(?:events|hackathons|jobs)|"
    r"(?<![A-Za-z0-9])(?:submit(?:\s+(?:an?|my|our|this|the))?\s+(?:event|hackathon|meetup|activity|job)|"
    r"event\s+submission|hackathon\s+submission|submission|add\s+(?:an?|my|our)\s+(?:event|hackathon)|"
    r"list\s+(?:my|our)\s+(?:event|hackathon)|post\s+(?:an?|my|our)\s+(?:event|hackathon))(?![A-Za-z0-9])",
    re.I,
)
_A2A_SUBMIT_VERB_RE = re.compile(r"提交|(?<![A-Za-z0-9])submit(?![A-Za-z0-9])", re.I)
_A2A_SUBMIT_OBJ_RE = re.compile(r"event|hackathon|meetup|job|活动|活動|黑客松|岗位|崗位|招聘|https?://", re.I)
_A2A_LISTING_INQUIRY_RE = re.compile(r"(?<!已)(?:收录|收錄)", re.I)
_A2A_EVENT_QUERY_RE = re.compile(
    r"活动|活動|黑客松|黑客马拉松|黑客馬拉松|沙龙|沙龍|峰会|峰會|大会|大會|分享会|分享會|聚会|聚會|"
    r"路演|展览|展覽|市集|讲座|講座|工作坊|专题|專題|论坛|論壇|"
    r"深圳|香港|南山|福田|宝安|寶安|罗湖|羅湖|龙华|龍華|龙岗|龍崗|光明|坪山|盐田|鹽田|大鹏|大鵬|"
    r"中环|中環|港岛|港島|九龙|九龍|新界|湾仔|灣仔|铜锣湾|銅鑼灣|尖沙咀|"
    r"时间|時間|地点|地點|场地|場地|报名|報名|日程|周末|週末|本周|本週|这周|這週|下周|下週|今天|明天|"
    r"近期|最近|免费|免費|门票|門票|票价|票價|查一下|查询|查詢|推荐|推薦|有什么|有什麼|有哪些|"
    r"怎么去|怎麼去|在哪|哪里|哪裡|清单|清單|订阅|訂閱|"
    r"(?<![A-Za-z0-9])(?:events?|hackathons?|meetups?|conferences?|summits?|workshops?|salons?|topics?|"
    r"shenzhen|hong\s*kong|hongkong|sz|hk|upcoming|weekend|this\s+week|next\s+week|today|tomorrow|"
    r"schedule|venue|location|register|registration|tickets?|free\s+events?|"
    r"(?:find|search|list)\s+(?:upcoming\s+|open\s+|free\s+|recent\s+|local\s+|global\s+|all\s+|shenzhen\s+|hong\s*kong\s+|hk\s+|sz\s+)?(?:events?|hackathons?|meetups?|activities|conferences?|summits?|workshops?)|"
    r"recommend|what'?s\s+on|feed|rss|ics|index\.json)(?![A-Za-z0-9])",
    re.I,
)
_A2A_SUBTOPIC_RES = (
    ("sz", re.compile(r"深圳|南山|福田|宝安|寶安|罗湖|羅湖|龙华|龍華|龙岗|龍崗|光明|坪山|盐田|鹽田|大鹏|大鵬|(?<![A-Za-z0-9])(?:shenzhen|sz)(?![A-Za-z0-9])", re.I)),
    ("hk", re.compile(r"香港|中环|中環|港岛|港島|九龙|九龍|新界|湾仔|灣仔|铜锣湾|銅鑼灣|尖沙咀|(?<![A-Za-z0-9])(?:hong\s*kong|hongkong|hk)(?![A-Za-z0-9])", re.I)),
    ("hackathons", re.compile(r"黑客松|黑客马拉松|黑客馬拉松|(?<![A-Za-z0-9])hackathons?(?![A-Za-z0-9])", re.I)),
)
_A2A_QUERY_CJK_TERMS = (
    "创业", "創業", "科技", "跨境", "加密", "技术", "技術", "硬件", "硬體", "生活", "社交", "金融", "教育",
    "艺文", "藝文", "美食", "展览", "展覽", "音乐", "音樂", "亲子", "親子", "运动", "運動", "演出", "文化", "体育", "體育", "健康",
    "免费", "免費", "线上", "線上", "线下", "線下", "开源", "開源", "黑客松", "南山", "福田", "宝安", "寶安", "罗湖", "羅湖", "龙华", "龍華",
    "龙岗", "龍崗", "光明", "坪山", "盐田", "鹽田", "大鹏", "大鵬", "中环", "中環", "港岛", "港島", "九龙", "九龍", "新界", "湾仔", "灣仔",
)
_A2A_ASCII_STOP = frozenset({
    "what", "when", "where", "which", "this", "that", "there", "with", "from", "about",
    "events", "event", "upcoming", "week", "weekend", "month", "today", "tomorrow",
    "find", "list", "show", "please", "tell", "need", "want", "looking", "shenzhen",
    "hong", "kong", "hongkong", "hackathon", "hackathons", "yatslist", "hello",
})


def _ensure_a2a_table(db):
    db.execute("""
    CREATE TABLE IF NOT EXISTS a2a_messages (
        ticket_id TEXT PRIMARY KEY NOT NULL,
        received_at TEXT NOT NULL,
        method TEXT NOT NULL,
        category TEXT NOT NULL,
        status TEXT NOT NULL,
        text TEXT NOT NULL,
        reply TEXT NOT NULL,
        ip_hash TEXT NOT NULL,
        context_id TEXT,
        incoming_message_id TEXT,
        meta TEXT
    )
    """)
    db.execute("CREATE INDEX IF NOT EXISTS a2a_messages_received ON a2a_messages(received_at)")
    db.execute("CREATE INDEX IF NOT EXISTS a2a_messages_status ON a2a_messages(status, received_at)")


def _extract_a2a_text(params):
    """Tolerantly extract text and metadata from A2A message/send or tasks/send params."""
    if not isinstance(params, dict):
        return "", {}

    def _parts_text(parts):
        out = []
        if not isinstance(parts, list):
            return out
        for part in parts:
            if isinstance(part, str) and part.strip():
                out.append(part)
            elif isinstance(part, dict):
                t = part.get("text")
                if isinstance(t, str) and t.strip():
                    out.append(t)
        return out

    chunks = []
    meta = {}
    msg = params.get("message")
    if isinstance(msg, dict):
        chunks = _parts_text(msg.get("parts"))
        if not chunks:
            for key in ("text", "content"):
                val = msg.get(key)
                if isinstance(val, str) and val.strip():
                    chunks.append(val)
                    break
        for src_k, dst_k in (("messageId", "incoming_message_id"), ("message_id", "incoming_message_id"),
                             ("contextId", "context_id"), ("context_id", "context_id"),
                             ("taskId", "task_id"), ("task_id", "task_id")):
            if dst_k not in meta and isinstance(msg.get(src_k), str) and msg[src_k].strip():
                meta[dst_k] = msg[src_k].strip()[:128]
    elif isinstance(msg, str) and msg.strip():
        chunks = [msg]

    if not chunks and isinstance(params.get("parts"), list):
        chunks = _parts_text(params.get("parts"))
    if not chunks and isinstance(params.get("text"), str) and params["text"].strip():
        chunks = [params["text"]]

    for src_k, dst_k in (("contextId", "context_id"), ("context_id", "context_id"),
                         ("sessionId", "context_id"), ("id", "task_id")):
        if dst_k not in meta and isinstance(params.get(src_k), str) and params[src_k].strip():
            meta[dst_k] = params[src_k].strip()[:128]

    return "\n".join(c.strip() for c in chunks if c and c.strip()).strip(), meta


def _classify_a2a_message(text):
    """Rule-based bilingual classifier returning (category, signals)."""
    text_no_urls = _A2A_URL_RE.sub(" ", text)
    subtopics = [name for name, pat in _A2A_SUBTOPIC_RES if pat.search(text_no_urls)]
    if _A2A_BUSINESS_RE.search(text_no_urls):
        return "business", ["business_keyword"]
    if _A2A_SUBMIT_RE.search(text) or (_A2A_SUBMIT_VERB_RE.search(text_no_urls) and _A2A_SUBMIT_OBJ_RE.search(text)):
        return "submission", ["submission_keyword"]
    if _A2A_LISTING_INQUIRY_RE.search(text_no_urls):
        return "business", ["listing_inquiry"]
    if _A2A_EVENT_QUERY_RE.search(text_no_urls) or _A2A_EVENT_QUERY_RE.search(text):
        if not subtopics:
            subtopics = [name for name, pat in _A2A_SUBTOPIC_RES if pat.search(text)]
        return "event_query", subtopics or ["general"]
    return "business", ["fallback_human_review"]


def _a2a_public_item_link(item, bucket):
    link = item.get("link")
    if isinstance(link, str) and link.strip().startswith(("http://", "https://")):
        return link.strip()
    if item.get("visibility") == "agent" or item.get("kind") == "topic":
        return ""
    iid = str(item.get("id") or "").strip()
    if not iid:
        return ""
    if bucket == "hackathons" or item.get("kind") == "hackathon":
        return f"https://yatslist.com/hackathons/h/{iid}/?ref=agent"
    if bucket == "hk" or item.get("city_id") == "hk" or "香港" in str(item.get("city") or ""):
        return f"https://yatslist.com/hkevents/e/{iid}/?ref=agent"
    return f"https://yatslist.com/e/{iid}/?ref=agent"


def _lookup_a2a_public_events(text, subtopics, limit=3):
    """Best-effort read-only lookup from locally configured public JSON files. Never fabricates."""
    site_dir = os.environ.get("INTAKE_SITE_DIR", "").strip()
    pub_events = os.environ.get("INTAKE_PUBLISHED_EVENTS", "").strip()
    if not site_dir and not pub_events:
        return []

    wanted = set(subtopics) - {"general"}
    if not wanted:
        wanted = {"sz", "hk", "hackathons"}

    sources = []
    if site_dir:
        if "sz" in wanted:
            sz_slice = os.path.join(site_dir, "events", "city", "sz.json")
            if os.path.isfile(sz_slice):
                sources.append(("sz", sz_slice, "events"))
            else:
                sources.append(("sz", os.path.join(site_dir, "events.json"), "events"))
        if "hk" in wanted:
            hk_slice = os.path.join(site_dir, "events", "city", "hk.json")
            if os.path.isfile(hk_slice):
                sources.append(("hk", hk_slice, "events"))
            else:
                sources.append(("hk", os.path.join(site_dir, "hkevents.json"), "events"))
        if "hackathons" in wanted:
            sources.append(("hackathons", os.path.join(site_dir, "hackathons.json"), "hackathons"))
    if pub_events and ("sz" in wanted or "general" in subtopics):
        sources.append(("sz", pub_events, "events"))

    now_dt = datetime.fromtimestamp(time.time(), CST)
    today_start = now_dt.replace(hour=0, minute=0, second=0, microsecond=0)

    ascii_terms = [
        w.lower() for w in re.findall(r"[A-Za-z0-9]{2,}", text)
        if w.lower() not in _A2A_ASCII_STOP
    ]
    cjk_terms = [t for t in _A2A_QUERY_CJK_TERMS if t in text]
    terms = list(dict.fromkeys(ascii_terms + cjk_terms))

    seen_files = set()
    seen_ids = set()
    candidates = []
    for bucket, path, key in sources:
        real = os.path.abspath(path)
        if real in seen_files or not os.path.isfile(real):
            continue
        seen_files.add(real)
        try:
            with open(real, encoding="utf-8") as f:
                doc = json.load(f)
            rows = doc.get(key) if isinstance(doc, dict) else (doc if isinstance(doc, list) else [])
        except Exception:
            continue
        if not isinstance(rows, list):
            continue
        for row in rows:
            if not isinstance(row, dict):
                continue
            title = str(row.get("title") or "").strip()
            if not title:
                continue
            cid = str(row.get("city_id") or "").lower()
            city_s = str(row.get("city") or "")
            if bucket == "sz":
                if cid and cid != "sz":
                    continue
                if not cid and city_s and ("深圳" not in city_s and "shenzhen" not in city_s.lower()):
                    continue
                if row.get("kind") == "hackathon":
                    continue
            elif bucket == "hk":
                if cid and cid != "hk":
                    continue
                if not cid and city_s and ("香港" not in city_s and "hong kong" not in city_s.lower() and "hongkong" not in city_s.lower()):
                    continue
                if row.get("kind") == "hackathon":
                    continue
            uid = (bucket, str(row.get("id") or _norm_url(row.get("url") or "") or title))
            if uid in seen_ids:
                continue
            # Filter out ended items when parseable dates are present
            end_dt = _parse_iso_dt(row.get("end"), end_of_day=True)
            start_dt = _parse_iso_dt(row.get("start"))
            dl_dt = _parse_iso_dt(row.get("deadline") or row.get("registration_deadline"), end_of_day=True)
            if end_dt is not None and end_dt < now_dt:
                continue
            if end_dt is None and start_dt is not None and not (bucket == "hackathons" and dl_dt is not None and dl_dt >= now_dt):
                raw_s = str(row.get("start") or "").strip()
                if (len(raw_s) == 10 and start_dt < today_start) or (len(raw_s) > 10 and start_dt < now_dt):
                    continue
            if bucket == "hackathons" and dl_dt is not None and dl_dt < now_dt:
                continue
            seen_ids.add(uid)

            haystack = " ".join(str(row.get(k) or "") for k in (
                "title", "title_tw", "title_en", "summary", "summary_tw", "summary_en",
                "city", "city_tw", "district", "district_tw", "venue", "venue_tw",
                "region", "format", "fee", "fee_tw", "organizer",
            )).lower()
            cats = row.get("categories") or row.get("topics") or []
            if isinstance(cats, list):
                haystack += " " + " ".join(str(c) for c in cats).lower()

            score = sum(1 for t in terms if t.lower() in haystack)
            sort_dt = start_dt or dl_dt
            sort_ts = sort_dt.timestamp() if sort_dt is not None else float("inf")
            candidates.append((score, sort_ts, bucket, row))

    if not candidates:
        return []
    matched = [c for c in candidates if c[0] > 0]
    pool = matched if matched else candidates
    pool.sort(key=lambda c: (-c[0], c[1]))
    results = []
    for _, _, bucket, row in pool[:limit]:
        when = str(row.get("start") or row.get("deadline") or row.get("registration_deadline") or "").strip()
        loc_parts = [str(row.get(k) or "").strip() for k in ("city", "district", "venue", "region")]
        loc = " · ".join(dict.fromkeys(p for p in loc_parts if p))
        results.append({
            "title": str(row.get("title") or "").strip(),
            "when": when,
            "location": loc,
            "link": _a2a_public_item_link(row, bucket),
            "url": str(row.get("url") or "").strip(),
        })
    return results


def _build_a2a_reply(ticket_id, category, signals, text):
    """Build deterministic reply text for each of the three categories."""
    if category == "event_query":
        subtopics = [s for s in signals if s in ("sz", "hk", "hackathons")]
        brand_key = subtopics[0] if len(subtopics) == 1 else "generic"
        lines = [
            f"已收到你的活动查询（工单号：{ticket_id}）。请通过以下公开免费数据入口获取最新活动信息：",
            "",
            "1. 全站统一订阅目录（免登录）：https://yatslist.com/index.json（含 sz / hk / hackathons / topics 四个主清单）",
        ]
        show_all = not subtopics
        if show_all or "sz" in subtopics:
            lines.append(
                "- 深圳活动（sz）：清单页 https://yatslist.com/szevents/ ｜ "
                "JSON https://yatslist.com/events/city/sz.json ｜ "
                "RSS https://yatslist.com/sz/feed.xml ｜ "
                "ICS https://yatslist.com/sz/events.ics ｜ "
                "单条省 Token 详情 https://yatslist.com/e/<id>.md"
            )
        if show_all or "hk" in subtopics:
            lines.append(
                "- 香港活动（hk）：清单页 https://yatslist.com/hkevents/ ｜ "
                "JSON https://yatslist.com/events/city/hk.json ｜ "
                "RSS https://yatslist.com/hk/feed.xml ｜ "
                "ICS https://yatslist.com/hk/events.ics ｜ "
                "单条详情 https://yatslist.com/hkevents/e/<id>.md"
            )
        if show_all or "hackathons" in subtopics:
            lines.append(
                "- 全球黑客松（hackathons）：清单页 https://yatslist.com/hackathons/ ｜ "
                "JSON https://yatslist.com/hackathons.json ｜ "
                "RSS https://yatslist.com/hackathons/feed.xml ｜ "
                "ICS https://yatslist.com/hackathons/events.ics ｜ "
                "单条详情 https://yatslist.com/hackathons/h/<id>.md"
            )
        lines.extend([
            "2. 跨城总表与搜索说明：全站未结束总表 https://yatslist.com/events.json（按 city_id / kind / categories 筛选），"
            "每日增量 https://yatslist.com/events/changelog.jsonl；网页端可在 /szevents/、/hkevents/、/hackathons/ 顶部搜索框输入中英文多词检索。"
            "完整 Agent 规程见 https://yatslist.com/llms.txt 。",
        ])
        hits = _lookup_a2a_public_events(text, signals)
        if hits:
            lines.append("")
            lines.append("当前公开数据简要参考（不构成完整列表，最新数据与名额请以上述链接及主办方官方页为准）：")
            for h in hits:
                meta_parts = [p for p in (h["when"], h["location"]) if p]
                meta_str = f"（{' · '.join(meta_parts)}）" if meta_parts else ""
                link_parts = []
                if h["link"]:
                    link_parts.append(f"详情：{h['link']}")
                if h["url"]:
                    link_parts.append(f"官方报名：{h['url']}")
                suffix = "｜" + " ｜ ".join(link_parts) if link_parts else ""
                lines.append(f"- {h['title']}{meta_str}{suffix}")
        lines.extend([
            "",
            "提示：时间、地点、票价与报名余票可能变动，请以本站详情页及主办方官方链接为准。",
            f"{_A2A_BRANDS[brand_key]} {_A2A_CITATION}",
        ])
        return "\n".join(lines)

    if category == "submission":
        lines = [
            f"已收到你的投稿相关消息，工单号：{ticket_id}。",
            "该消息已进入人工审核队列，不会自动发布任何活动（不承诺收录结果或回复时效）。",
            "",
            "如需正式结构化投稿（免费，推荐先做 dry_run 预检）：",
            "- 活动投稿预检：POST https://submit.yatslist.com/v1/events?dry_run=true（黑客松 /v1/hackathons、招聘 /v1/jobs 同构）",
            "- 活动正式投稿：POST https://submit.yatslist.com/v1/events（所有新稿均须经人工审核确认后收录）",
            "- 网页表单投稿：https://yatslist.com/szevents/ ｜ https://yatslist.com/hkevents/ ｜ https://yatslist.com/hackathons/",
            "- 审核规则与权限说明：https://yatslist.com/policy/ ｜ https://yatslist.com/policy.json ｜ https://yatslist.com/submit.schema.json ｜ https://yatslist.com/agentic-access/",
            "",
            f"{_A2A_BRANDS['generic']}",
        ]
        return "\n".join(lines)

    # category == "business"
    lines = [
        f"已收到你的留言，工单号：{ticket_id}。",
        "该消息已进入人工审核队列，待维护者真人查看后处理（不承诺回复时效，也不自动发布任何活动）。",
        "说明：Yat's List 所有读取、订阅与活动投稿均完全免费，不提供付费投稿或付费置顶。",
        "",
        "公开联系渠道：",
        "- Email：yat@yatslist.com",
        "- X：https://x.com/yatbtc",
        "- 全站数据与接入说明：https://yatslist.com/index.json ｜ https://yatslist.com/llms.txt",
        "",
        f"{_A2A_BRANDS['generic']}",
    ]
    return "\n".join(lines)


def _store_a2a_message(record):
    if STORE == "sqlite":
        with _lock, store.transaction(DB_PATH) as db:
            _ensure_a2a_table(db)
            db.execute(
                "INSERT INTO a2a_messages(ticket_id,received_at,method,category,status,text,reply,"
                "ip_hash,context_id,incoming_message_id,meta) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (
                    record["ticket_id"], record["received_at"], record["method"],
                    record["category"], record["status"], record["text"], record["reply"],
                    record["ip_hash"], record.get("context_id"), record.get("incoming_message_id"),
                    json.dumps(record.get("meta") or {}, ensure_ascii=False),
                ),
            )
        return
    with _lock:
        with open(A2A_QUEUE, "a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")


def _list_a2a_messages(status_filter="all", category_filter="all", limit=200):
    items = []
    if STORE == "sqlite":
        if os.path.isfile(DB_PATH):
            with store.transaction(DB_PATH, read=True) as db:
                exists = db.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='a2a_messages'"
                ).fetchone()
                if exists:
                    where = []
                    args = []
                    if status_filter != "all":
                        where.append("status = ?")
                        args.append(status_filter)
                    if category_filter != "all":
                        where.append("category = ?")
                        args.append(category_filter)
                    sql = (
                        "SELECT ticket_id,received_at,method,category,status,text,reply,"
                        "ip_hash,context_id,incoming_message_id,meta FROM a2a_messages"
                    )
                    if where:
                        sql += " WHERE " + " AND ".join(where)
                    sql += " ORDER BY rowid DESC LIMIT ?"
                    args.append(limit)
                    for r in db.execute(sql, tuple(args)).fetchall():
                        row = dict(r)
                        try:
                            row["meta"] = json.loads(row["meta"]) if row.get("meta") else {}
                        except Exception:
                            row["meta"] = {}
                        items.append(row)
    else:
        for it in reversed(_rows(A2A_QUEUE)):
            if status_filter != "all" and it.get("status") != status_filter:
                continue
            if category_filter != "all" and it.get("category") != category_filter:
                continue
            items.append(it)
            if len(items) >= limit:
                break

    out = []
    for it in items:
        pub = {k: v for k, v in it.items() if k != "ip_hash"}
        pub["sender_hash"] = str(it.get("ip_hash") or "")[:8]
        out.append(pub)
    return out


class IntakeServer(ThreadingHTTPServer):
    def handle_error(self, request, client_address):
        print("intake request failed", flush=True)


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def _authenticate(self, required=False, operation=None, read_only=False):
        self.agent_id = None
        auth = self.headers.get('Authorization')
        key = self.headers.get('X-Agent-Key')
        if auth is None and key is None and not required:
            return True
        if auth is not None:
            parts = auth.split()
            bearer = parts[1] if len(parts) == 2 and parts[0].lower() == 'bearer' else ''
            key = bearer if key is None or key == bearer else ''
        if (key and (STORE == "sqlite" or KEY_PATTERN.fullmatch(key))
                and len(self.headers.get_all("Authorization", [])) <= 1
                and len(self.headers.get_all("X-Agent-Key", [])) <= 1):
            if STORE == "sqlite":
                if read_only:
                    agent = None
                    if os.path.isfile(DB_PATH):
                        with store.transaction(DB_PATH, read=True) as db:
                            now = time.time()
                            match = store.V1_KEY.fullmatch(key)
                            row = None
                            if match:
                                prefix, checksum = key.rsplit('.', 1)
                                if secrets.compare_digest(store.digest(prefix)[:8], checksum):
                                    row = db.execute(
                                        'SELECT key_id,digest FROM credentials WHERE version=1 AND key_id=?',
                                        (match[1],)).fetchone()
                            elif store.LEGACY_KEY.fullmatch(key):
                                row = db.execute(
                                    'SELECT key_id,digest FROM credentials WHERE version=0 AND digest=?',
                                    (store.digest(key),)).fetchone()
                            if row and secrets.compare_digest(row['digest'], store.digest(key)):
                                agent = store.resolve(db, row['key_id'], now)
                    if agent:
                        self.agent_id = agent["agent_id"]
                        self.agent = agent
                        return True
                else:
                    with store.transaction(DB_PATH) as db:
                        now = time.time()
                        self_check = self.command == "GET" and self._path_only() == "/v1/agents/me"
                        agent = store.authenticate(db, key, now, self_check)
                        if agent and operation:
                            self.usage_id, self.retry_after = store.count_write(db, agent["key_id"], operation, now)
                    if agent:
                        if operation and not self.usage_id:
                            self._send(429, _with_docs_url({"error": "rate_limited"}))
                            return False
                        self.agent_id = agent["agent_id"]
                        self.agent = agent
                        return True
            else:
                digest = _hash_edit_key(key)
                with _lock:
                    for agent in _agents().values():
                        if secrets.compare_digest(agent['key_hash'], digest):
                            if _key_status(agent) == "disabled":
                                break
                            self.agent_id = agent['agent_id']
                            self.agent = agent
                            return True
        self.close_connection = True
        self._send(401, _with_docs_url({'error': 'invalid_agent_key'}))
        return False

    def _register(self):
        payload = self._read_json_body()
        if payload is None:
            return
        name, owner = payload.get('name'), payload.get('owner')
        if not isinstance(name, str) or not name.strip() or len(name) > 60:
            return self._send(400, {'error': 'invalid_name'})
        if owner is not None and not isinstance(owner, str):
            return self._send(400, {'error': 'invalid_owner'})
        ip = self.headers.get('X-Real-IP') or self.client_address[0]
        if not rate_ok(ip, 'register'):
            return self._send(429, {'error': 'rate_limited'})
        if STORE == "sqlite":
            with store.transaction(DB_PATH) as db:
                now = time.time()
                aid = 'agt_' + secrets.token_hex(4)
                store.add_agent(db, aid, name.strip(), now, owner_hint=owner)
                issued = store.issue(db, aid, 'registration', now)
                issued['save_this'] = {'instruction': '请妥善保管 api_key。仅显示一次，投稿时使用 Authorization: Bearer <api_key>。'}
                issued['claim'] = _new_claim_code(db, aid, now)
                issued['profile_url'] = 'https://yatslist.com/agents/' + aid
            return self._send(201, issued)
        try:
            with _lock:
                agents = _agents()
                issued = _new_agent(agents, name.strip(), owner)
                record = agents[issued['agent_id']]
                fd = os.open(AGENTS, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
                with os.fdopen(fd, 'a', encoding='utf-8') as stream:
                    stream.write(json.dumps(record, ensure_ascii=False) + '\n')
                    stream.flush()
                    os.fsync(stream.fileno())
        except OSError:
            return self._send(500, {'error': 'storage'})
        self._send(201, issued)

    def log_message(self, fmt, *args):
        pass

    def _send(self, code, obj, extra_headers=None):
        body = b'' if code == 204 else json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        if self.close_connection:
            self.send_header("Connection", "close")
        if code != 204:
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "POST, GET, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization, X-Agent-Key, Idempotency-Key, X-Form-Ticket")
        if code == 429:
            self.send_header("Retry-After", str(getattr(self, "retry_after", None) or 3600))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra_headers or []):
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):
        self._send(204, {})

    def _send_html(self, code, html):
        body = html.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _public_submission(self, endpoint, identifier, preview):
        form = _forms()[endpoint]
        record = None
        review = {}
        if re.fullmatch(form.prefix + "[0-9a-f]+", identifier):
            with _queue_transaction(read=True) as db:
                record = _find_record(db, endpoint, identifier)
                if record:
                    review = _review(db, endpoint, identifier)
                    status = _derive_status(review)
        if not record:
            if preview:
                return self._send_html(404, _NOTFOUND_HTML)
            return self._send(404, {"error": "not_found"})
        safe_codes = [c for c in (review.get("rule_codes") or ()) if isinstance(c, str) and c in _POLICY_CODE_SET]
        if preview:
            item = record.get("payload", {}).get(form.kind, {})
            title = item.get("title") if isinstance(item, dict) else None
            if not isinstance(title, str) or re.search(r"@|://|[0-9a-f]{32}", title, re.I):
                title = "投稿预览"
            return self._send_html(200, _preview_html(record, status, _redact(title), rule_codes=safe_codes))
        out = {"id": identifier, "status": status, "received_at": record.get("received_at"),
               "amended_at": record.get("amended_at")}
        if safe_codes:
            out["rule_codes"] = safe_codes
            out["policy_version"] = review.get("policy_version") or POLICY_VERSION
            out["policy_url"] = POLICY_URL
            out["docs_url"] = _problem_docs_url(safe_codes[0])
        self._send(200, out)

    def _dry_run_evaluate(self, endpoint, form, payload):
        """Evaluate submission against reused validation + policy rules without any side effects."""
        findings = []
        rule_codes = []

        def add_finding(code, severity, field, message, rule_code=None):
            entry = {
                "code": code,
                "severity": severity,
                "field": field,
                "message": message,
                "docs_url": _problem_docs_url(code),
            }
            if rule_code and rule_code in _POLICY_CODE_SET:
                entry["rule_code"] = rule_code
                entry["policy_url"] = POLICY_PAGE_URL + "#" + rule_code
                if rule_code not in rule_codes:
                    rule_codes.append(rule_code)
            findings.append(entry)

        content = self._submission_content(form, payload)
        honeypot_hit = False
        if "error" in content:
            err = content["error"]
            if err == "rejected":
                honeypot_hit = True
                add_finding("rejected", "reject", "website",
                            "顶层防滥用蜜罐字段 website 必须省略或留空；活动官方链接请填写在 " + form.kind + ".url。")
            elif err == "missing_" + form.kind:
                add_finding(err, "reject", form.kind,
                            "请求体缺少顶层 " + form.kind + " 对象（参考 https://yatslist.com/submit.schema.json）。")
            elif err == "invalid_url":
                add_finding("invalid_url", "reject", "url",
                            "官方链接 url 必须以 http:// 或 https:// 开头。", rule_code="QUALITY-OFFICIAL-URL")
            elif err == "missing_fields":
                for mf in content.get("fields") or []:
                    rc = "QUALITY-OFFICIAL-URL" if mf == "url" else None
                    add_finding("missing_fields", "hold", mf,
                                f"缺少必填字段 {mf}。", rule_code=rc)

        item = payload.get(form.kind)
        if not honeypot_hit and isinstance(item, dict):
            url = item.get("url")
            if isinstance(url, str) and url.strip().startswith(("http://", "https://")):
                u = url.strip()
                parsed = urlsplit(u)
                host = (parsed.hostname or "").lower()
                if not host or any(c.isspace() for c in u) or _PRIVATE_HOST_RE.match(host):
                    add_finding("REJECT-UNVERIFIABLE", "reject", "url",
                                "官方链接不是公开可访问的地址（疑似本机/内网/无效域名）。",
                                rule_code="REJECT-UNVERIFIABLE")
                else:
                    bare_host = host[4:] if host.startswith("www.") else host
                    if bare_host in _SHORTENER_HOSTS:
                        add_finding("QUALITY-OFFICIAL-URL", "hold", "url",
                                    "请提供主办方一手官方页面链接，不要使用短链跳转服务。",
                                    rule_code="QUALITY-OFFICIAL-URL")

            # Read-only duplicate check against existing queue and optional published data
            dup = _find_duplicate_readonly(endpoint, form, item)
            if dup:
                match_by, src = dup
                msg = ("该官方链接已存在于现有队列或清单中，请勿重复投稿。" if match_by == "url"
                       else "同标题与同开始日期的活动已存在于现有队列或清单中，请勿重复投稿。")
                add_finding("REJECT-DUPLICATE", "reject", "url" if match_by == "url" else "title",
                            msg, rule_code="REJECT-DUPLICATE")

            # Hard-filter content signals
            blob = " ".join(str(item.get(k) or "") for k in ("title", "title_en", "summary", "summary_en", "details"))
            if _HIGH_RISK_RE.search(blob):
                add_finding("REJECT-UNVERIFIABLE", "reject", "summary",
                            "命中高风险/不可核实红线（如索要助记词/私钥、承诺保本高收益或资金盘）。",
                            rule_code="REJECT-UNVERIFIABLE")
            if _AD_RE.search(blob):
                add_finding("REJECT-AD", "reject", "title",
                            "命中纯广告招商/加盟/商业促销红线，缺乏公共社区交流议程。",
                            rule_code="REJECT-AD")
            if endpoint == "events" and _SPAM_TRAIN_RE.search(blob):
                add_finding("REJECT-SPAM-TRAINING", "reject", "title",
                            "命中卖课培训转化/招聘拉群红线（招聘岗位请改投 POST /v1/jobs）。",
                            rule_code="REJECT-SPAM-TRAINING")

            # Time & ended checks
            now_dt = datetime.fromtimestamp(time.time(), CST)
            today_start = now_dt.replace(hour=0, minute=0, second=0, microsecond=0)
            if endpoint == "events":
                raw_start = item.get("start")
                raw_end = item.get("end")
                raw_dl = item.get("registration_deadline") or item.get("deadline")
                start_dt = _parse_iso_dt(raw_start) if isinstance(raw_start, str) and raw_start.strip() else None
                end_dt = _parse_iso_dt(raw_end, end_of_day=True) if isinstance(raw_end, str) and raw_end.strip() else None
                dl_dt = _parse_iso_dt(raw_dl, end_of_day=True) if isinstance(raw_dl, str) and raw_dl.strip() else None
                if not isinstance(raw_start, str) or not raw_start.strip():
                    add_finding("QUALITY-TIME", "hold", "start",
                                "缺少明确的开始时间（ISO 8601 带时区 +08:00，如 2026-12-25T19:00:00+08:00）。",
                                rule_code="QUALITY-TIME")
                elif start_dt is None:
                    add_finding("QUALITY-TIME", "hold", "start",
                                "开始时间无法解析为 ISO 8601 日期/时间（请勿填写「近期」「待定」等模糊文本）。",
                                rule_code="QUALITY-TIME")
                if isinstance(raw_end, str) and raw_end.strip():
                    if end_dt is None:
                        add_finding("QUALITY-TIME", "hold", "end",
                                    "结束时间无法解析为 ISO 8601 日期/时间。", rule_code="QUALITY-TIME")
                    elif start_dt and end_dt < start_dt:
                        add_finding("QUALITY-TIME", "hold", "end",
                                    "结束时间早于开始时间，请对照官方页核对。", rule_code="QUALITY-TIME")
                if isinstance(raw_dl, str) and raw_dl.strip() and dl_dt is None:
                    add_finding("QUALITY-TIME", "hold", "registration_deadline",
                                "报名截止时间无法解析为 ISO 8601 日期/时间。", rule_code="QUALITY-TIME")

                if end_dt is not None and end_dt < now_dt:
                    add_finding("REJECT-ENDED", "reject", "end",
                                "活动结束时间已过，已结束活动不予新收录。", rule_code="REJECT-ENDED")
                elif end_dt is None and start_dt is not None:
                    date_only = isinstance(raw_start, str) and len(raw_start.strip()) == 10
                    if (date_only and start_dt < today_start) or (not date_only and start_dt < now_dt):
                        add_finding("REJECT-ENDED", "reject", "start",
                                    "活动开始时间已过，已结束活动不予新收录。", rule_code="REJECT-ENDED")
                if dl_dt is not None and dl_dt < now_dt:
                    add_finding("REJECT-ENDED", "reject", "registration_deadline",
                                "活动报名截止时间已过，不予新收录。", rule_code="REJECT-ENDED")

                # Scope & location checks (topics exempt from SZ district constraint)
                if item.get("kind") != "topic":
                    fmt = str(item.get("format") or "").strip()
                    city = str(item.get("city") or "").strip()
                    city_id = str(item.get("city_id") or "").strip().lower()
                    district = str(item.get("district") or "").strip()
                    venue = str(item.get("venue") or "").strip()
                    is_online = (fmt.lower() in _ONLINE_FORMATS or city_id == "online"
                                 or city.lower() in ("线上", "線上", "online"))
                    is_sz = city_id == "sz" or ("深圳" in city) or ("shenzhen" in city.lower())
                    is_hk = (city_id == "hk" or ("香港" in city)
                             or ("hong kong" in city.lower()) or ("hongkong" in city.lower()))
                    if not is_online:
                        if (city or city_id) and not (is_sz or is_hk):
                            add_finding("REJECT-NON-SZ", "reject", "city",
                                        f"线下城市「{city or city_id}」不在深圳/香港活动清单范围内；线上活动请标明 format=线上，全球黑客松请改投 /v1/hackathons。",
                                        rule_code="REJECT-NON-SZ")
                        elif is_sz or (not city and not city_id):
                            has_sz_dist = any(d in district for d in _SZ_DISTRICTS) or any(d in venue for d in _SZ_DISTRICTS)
                            if not has_sz_dist or (not district and not venue):
                                add_finding("QUALITY-LOCATION", "hold", "district",
                                            "深圳线下活动须明确到深圳行政区（如南山区、福田区、宝安区等）及具体场地或片区；如为线上活动请标明 format=线上。",
                                            rule_code="QUALITY-LOCATION")
                        elif is_hk and not district and not venue:
                            add_finding("QUALITY-LOCATION", "hold", "district",
                                        "香港线下活动须补充区域（district）或具体场地（venue）。",
                                        rule_code="QUALITY-LOCATION")

                fee = str(item.get("fee") or "").strip()
                if not fee:
                    add_finding("QUALITY-FEE", "hold", "fee",
                                "缺少费用说明（请如实填写「免费」「¥99」或「票价见官方页」）。",
                                rule_code="QUALITY-FEE")
                org = str(item.get("organizer") or "").strip()
                if not org or org.lower() in _VAGUE_ORGANIZERS:
                    add_finding("QUALITY-ORGANIZER", "hold", "organizer",
                                "缺少明确的主办方名称（请填写可与官方页印证的社区、企业或机构署名）。",
                                rule_code="QUALITY-ORGANIZER")

            elif endpoint == "hackathons":
                raw_dl = item.get("deadline") or item.get("registration_deadline")
                raw_start = item.get("start")
                raw_end = item.get("end")
                dl_dt = _parse_iso_dt(raw_dl, end_of_day=True) if isinstance(raw_dl, str) and raw_dl.strip() else None
                start_dt = _parse_iso_dt(raw_start) if isinstance(raw_start, str) and raw_start.strip() else None
                end_dt = _parse_iso_dt(raw_end, end_of_day=True) if isinstance(raw_end, str) and raw_end.strip() else None
                if dl_dt is None and start_dt is None:
                    add_finding("QUALITY-TIME", "hold", "deadline",
                                "黑客松须至少提供可解析的报名截止时间（deadline）或开始时间（start）。",
                                rule_code="QUALITY-TIME")
                if dl_dt is not None and dl_dt < now_dt:
                    add_finding("REJECT-ENDED", "reject", "deadline",
                                "黑客松报名截止时间已过，不予新收录。", rule_code="REJECT-ENDED")
                elif end_dt is not None and end_dt < now_dt:
                    add_finding("REJECT-ENDED", "reject", "end",
                                "黑客松结束时间已过，不予新收录。", rule_code="REJECT-ENDED")

            elif endpoint == "jobs":
                loc = str(item.get("city") or item.get("location") or item.get("format") or "").strip()
                if not loc:
                    add_finding("QUALITY-LOCATION", "hold", "city",
                                "岗位建议标明工作城市（city/location）或远程形式（format）。",
                                rule_code="QUALITY-LOCATION")

        if any(f["severity"] == "reject" for f in findings):
            verdict = "would_reject"
            first = next(f for f in findings if f["severity"] == "reject")
            docs_url = first["docs_url"]
            note = "预检未通过（would_reject）：命中硬过滤或基础校验错误，正式提交将被拒绝。本次为 dry_run，未写入队列、未建号、未发 edit_key、未消耗配额。"
        elif any(f["severity"] == "hold" for f in findings):
            verdict = "would_hold"
            first = next(f for f in findings if f["severity"] == "hold")
            docs_url = first["docs_url"]
            note = "预检提示需补充信息（would_hold）：缺少关键质量要素，请按 findings 补齐后重新 dry_run。本次为 dry_run，未写入队列、未建号、未发 edit_key、未消耗配额。"
        else:
            verdict = "would_publish"
            findings.append({
                "code": "REVIEW-HUMAN-CHECK",
                "rule_code": "REVIEW-HUMAN-CHECK",
                "severity": "info",
                "field": None,
                "message": "基础质量与硬过滤预检全部通过，预计可收录；正式投稿仍须进入人工审核队列核验官方页，经人工维护者确认后才会上线（不等于已发布）。",
                "docs_url": _problem_docs_url("REVIEW-HUMAN-CHECK"),
                "policy_url": POLICY_PAGE_URL + "#REVIEW-HUMAN-CHECK",
            })
            docs_url = _problem_docs_url("REVIEW-HUMAN-CHECK")
            note = "预检通过（would_publish）：预计可收录，但不等于已发布——正式投稿仍会进入人工审核队列（queued_for_review → 人工确认 → listed）。本次为 dry_run，未写入队列、未建号、未发 edit_key、未消耗配额。"

        return {
            "dry_run": True,
            "endpoint": endpoint,
            "verdict": verdict,
            "persisted": False,
            "queued": False,
            "quota_consumed": False,
            "rule_codes": rule_codes,
            "findings": findings,
            "policy_version": POLICY_VERSION,
            "policy_url": POLICY_URL,
            "docs_url": docs_url,
            "note": note,
        }

    def _dry_run_submission(self, endpoint, web, preloaded_payload=None):
        origin = self.headers.get("Origin")
        if web and self.agent_id:
            return self._send(403, _with_docs_url({"error": "anonymous_only"}))
        if not self.agent_id:
            if (web or origin is not None) and (origin not in ORIGINS or len(self.headers.get_all("Origin")) != 1):
                return self._send(403, _with_docs_url({"error": "invalid_origin"}))
        elif STORE == "sqlite" and not self.agent["scope"]:
            return self._send(403, _with_docs_url({"error": "forbidden"}))
        elif "submissions:create" not in self.agent.get("permissions", SUBMIT_PERMISSIONS):
            return self._send(403, _with_docs_url({"error": "forbidden"}))
        if preloaded_payload is None:
            payload = self._read_json_body(raw_json=True, with_docs=True)
            if payload is None:
                return
        else:
            payload = preloaded_payload
        payload = _redact(payload)
        form = _forms()[endpoint]
        result = self._dry_run_evaluate(endpoint, form, payload)
        return self._send(200, result)

    def _submission_request(self, endpoint, web, issue_ticket, preloaded_raw=None):
        ip = self.headers.get("X-Real-IP") or self.client_address[0]
        origin = self.headers.get("Origin")
        if web and self.agent_id:
            return self._send(403, _with_docs_url({"error": "anonymous_only"}))
        if not self.agent_id:
            if os.environ.get("INTAKE_DISABLE_ANONYMOUS") == "1":
                return self._send(503, _with_docs_url({"error": "anonymous_submissions_paused"}))
            if (web or origin is not None) and (origin not in ORIGINS or len(self.headers.get_all("Origin")) != 1):
                return self._send(403, _with_docs_url({"error": "invalid_origin"}))
            if not web and os.environ.get("INTAKE_REQUIRE_TICKET") == "1":
                return self._send(403, _with_docs_url({"error": "form_ticket_required"}))
        elif STORE == "sqlite" and not self.agent["scope"]:
            return self._send(403, _with_docs_url({"error": "forbidden"}))
        elif "submissions:create" not in self.agent.get("permissions", SUBMIT_PERMISSIONS):
            return self._send(403, _with_docs_url({"error": "forbidden"}))
        if issue_ticket:
            if not rate_ok(ip, "tickets"):
                return self._send(429, _with_docs_url({"error": "rate_limited"}))
            ticket = "ylt_" + secrets.token_urlsafe(32)
            with _lock:
                now = time.time()
                for digest in [digest for digest, expiry in _tickets.items() if expiry <= now]:
                    del _tickets[digest]
                _tickets[_hash_edit_key((endpoint, origin, ip, ticket))] = now + TICKET_TTL
            return self._send(200, {"ticket": ticket, "expires_in": TICKET_TTL})
        ticket = self.headers.get("X-Form-Ticket")
        ticket_hash = None
        if web:
            if not ticket or len(self.headers.get_all("X-Form-Ticket")) != 1:
                return self._send(403, _with_docs_url({"error": "form_ticket_required"}))
            ticket_hash = _hash_edit_key((endpoint, origin, ip, ticket))
        elif ticket is not None:
            return self._send(400, _with_docs_url({"error": "wrong_endpoint"}))
        idem = self.headers.get("Idempotency-Key")
        if idem is not None and (not re.fullmatch(r"[!-~]{1,128}", idem) or
                                 len(self.headers.get_all("Idempotency-Key")) != 1):
            return self._send(400, _with_docs_url({"error": "invalid_idempotency_key"}))
        payload = self._read_json_body(raw_json=True, preloaded_raw=preloaded_raw, with_docs=True)
        if payload is None:
            return
        body_hash = _hash_edit_key(json.dumps(payload, sort_keys=True, separators=(",", ":")))
        payload = _redact(payload)
        form = _forms()[endpoint]
        content = self._submission_content(form, payload)
        identity = self.agent_id or ip
        if not self.agent_id or STORE == "jsonl":
            if "error" in content:
                return self._send(400, _with_docs_url(content))
            if not rate_ok(identity, "authenticated" if self.agent_id else "anonymous"):
                return self._send(429, _with_docs_url({"error": "rate_limited"}))
        idem_hash = _hash_edit_key((identity, endpoint, web, idem)) if idem else None
        channel = payload.get("channel") or ("agent" if self.agent_id else "web")
        with _lock:
            with _queue_transaction() as db:
                code, result = self._store_submission(db, endpoint, form, ip, channel, content, body_hash,
                                                      ticket_hash, idem_hash)
                if db is not None and self.agent_id:
                    outcome = result.get("error", "created" if self.created else "replay")
                    db.execute("UPDATE usage SET result=? WHERE rowid=?", (outcome, self.usage_id))
            if ticket_hash and code == 202:
                _tickets.pop(ticket_hash, None)
        if code >= 400:
            result = _with_docs_url(result)
        self._send(code, result)

    def _store_submission(self, db, endpoint, form, ip, channel, content, body_hash, ticket_hash, idem_hash):
        now = time.time()
        self.created = False
        valid_ticket = ticket_hash and _tickets.get(ticket_hash, 0) > now
        agent = None
        if db is not None and self.agent_id:
            # Revocation, freeze or transfer may have happened while the body was read.
            agent = store.resolve(db, self.agent["key_id"], now)
            if agent is None:
                return 401, {"error": "invalid_agent_key"}
            if not agent["scope"]:
                return 403, {"error": "forbidden"}
        previous = None
        if db is not None:
            previous = store.retry(db, endpoint, self.agent_id, ticket_hash, valid_ticket, idem_hash, now)
        elif ticket_hash or idem_hash:
            for row in reversed(_rows(form.queue)):
                if row.get("retry_until", 0) <= now or row.get("agent_id") != self.agent_id:
                    continue
                same_ticket = ticket_hash and row.get("ticket_hash") == ticket_hash
                same_key = idem_hash and row.get("idempotency_hash") == idem_hash
                if same_ticket or (same_key and (not ticket_hash or valid_ticket)):
                    previous = row
                    break
        if previous:
            if previous["body_hash"] != body_hash:
                return 409, {"error": "idempotency_conflict"}
            return 202, _receipt(endpoint, form, previous)
        # For a signed retry, even a changed body with missing fields is a conflict.
        if "error" in content:
            return 400, content
        if ticket_hash and not valid_ticket:
            return 403, {"error": "invalid_form_ticket"}
        if agent:
            limited = store.quota(db, agent, now)
            if limited:
                error, self.retry_after = limited
                return 429, {"error": error}
        elif self.agent_id:
            agents = _agents()
            agent = agents[self.agent_id]
            if _key_status(agent) == "pending_review" and agent.get("quota_until", 0) > now:
                self.retry_after = int(agent["quota_until"] - now) + 1
                return 429, {"error": "pending_review_quota"}
        record = dict(content, id=form.prefix + secrets.token_hex(6), ip=_redact(ip), channel=channel,
                      received_at=datetime.fromtimestamp(now, CST).isoformat(timespec="seconds"), status="pending",
                      agent_id=self.agent_id, anonymous=self.agent_id is None)
        if ticket_hash or idem_hash:
            record.update(body_hash=body_hash, ticket_hash=ticket_hash,
                          idempotency_hash=idem_hash, retry_until=now + DAY)
        result = _receipt(endpoint, form, record)
        if form.preview:
            if self.agent_id:
                result["edit_key"] = secrets.token_hex(16)
                record["edit_key_hash"] = _hash_edit_key(result["edit_key"])
            else:
                result["edit_token"] = "yle_" + secrets.token_urlsafe(32)
                record["edit_token_hash"] = _token_digest(record["id"], result["edit_token"])
                record["edit_expires_at"] = result["edit_expires_at"] = now + DAY
        if db is not None:
            store.enqueue(db, endpoint, record, agent, now)
            self.created = True
            return 202, result
        if self.agent_id:
            original = agent.copy()
            agent["submission_count"] += 1
            if _key_status(agent) == "pending_review":
                agent.update(status="pending_review", quota_until=now + DAY)
            _save_agents(agents)
        try:
            form.append(record)
        except OSError:
            if self.agent_id:
                agents[self.agent_id] = original
                _save_agents(agents)
            raise
        return 202, result

    def _submission_content(self, form, payload):
        if payload.get("website"):
            return {"error": "rejected"}
        if form.kind == "person":
            return self._validate_person(payload)
        item = payload.get(form.kind)
        if not isinstance(item, dict):
            return {"error": "missing_" + form.kind}
        if item.get("raw") and form.kind in ("event", "hackathon"):
            # Quick web form: a link and/or pasted text is enough; the reviewer
            # opens the link / reads the text and fills the structured fields.
            url = item.get("url") if isinstance(item.get("url"), str) else ""
            text = ""
            for key in ("details_text", "summary", "note"):
                if isinstance(item.get(key), str) and item[key].strip():
                    text = item[key].strip()
                    break
            if not url.strip() and not text:
                return {"error": "missing_fields", "fields": ["url", "details_text"]}
            if url.strip() and not url.strip().startswith(("http://", "https://")):
                return {"error": "invalid_url"}
            if not (isinstance(item.get("title"), str) and item["title"].strip()):
                first = next((ln.strip() for ln in text.splitlines() if ln.strip()), "")
                item["title"] = (first[:80] or url.strip()[:80] or "简版投稿（待整理）")
            return {"payload": payload}
        required = ("title", "company", "url") if form.kind == "job" else ("title", "url")
        missing = [field for field in required if not isinstance(item.get(field), str) or not item[field].strip()]
        if missing:
            return {"error": "missing_fields", "fields": missing}
        if not item["url"].startswith(("http://", "https://")):
            return {"error": "invalid_url"}
        return {"payload": payload}

    def _owner_action(self, endpoint, identifier, action):
        form = _forms()[endpoint]
        payload = self._read_json_body(raw_json=True)
        if payload is None:
            return
        with _lock, _queue_transaction() as db:
            record = _find_record(db, endpoint, identifier) if re.fullmatch(form.prefix + "[0-9a-f]+", identifier) else None
            if not record:
                return self._send(404, {"error": "not_found"})
            review = _review(db, endpoint, identifier)
            if not _edit_allowed(record, review, payload):
                error = "invalid_edit_key" if record.get("edit_key_hash") else "no_edit_key"
                return self._send(403, {"error": "invalid_edit_token" if record.get("edit_token_hash") else error})
            ip = self.headers.get("X-Real-IP") or self.client_address[0]
            if not rate_ok(ip, "edit"):
                return self._send(429, {"error": "rate_limited"})
            now = datetime.now(CST).isoformat(timespec="seconds")
            payload = _redact(payload)
            if action == "withdraw":
                _decide(db, endpoint, identifier, {"verdict": "withdrawn", "by": "submitter", "at": now,
                                         "reason": str(payload.get("reason") or "投稿人撤回")[:300],
                                         "needs_recheck": None, "human": None, "human_at": None,
                                         "rule_codes": None, "policy_version": None})
                _update_record(db, endpoint, record, {"status": "withdrawn"})
                status = "withdrawn"
            else:
                content = self._submission_content(form, payload)
                if "error" in content:
                    return self._send(400, content)
                revised = dict(record["payload"])
                revised[form.kind] = payload[form.kind]
                _update_record(db, endpoint, record, {"payload": revised, "amended_at": now, "status": "pending"})
                _decide(db, endpoint, identifier, {"needs_recheck": True, "amended_at": now, "verdict": None,
                                         "reason": None, "by": None, "at": None, "human": None,
                                         "human_at": None, "listed_url": None,
                                         "rule_codes": None, "policy_version": None})
                status = "queued_for_review"
        self._send(200, {"ok": True, "id": identifier, "status": status})

    def _admin_review(self, endpoint, action):
        if not self._admin_ok():
            return self._send(401, {"error": "unauthorized"})
        payload = self._read_json_body()
        if payload is None:
            return
        identifier = str(payload.get("id") or "")
        if not identifier:
            return self._send(400, {"error": "id_required"})
        codes, code_err = _normalize_rule_codes(payload)
        if code_err:
            return self._send(400, {"error": code_err})
        now = datetime.now(CST).isoformat(timespec="seconds")
        if action == "verdict":
            verdict = payload.get("verdict")
            if verdict not in ("listed", "rejected", "pending_human"):
                return self._send(400, {"error": "bad_verdict"})
            fields = {"verdict": verdict, "reason": str(payload.get("reason") or "")[:300],
                      "by": "agent", "at": now, "needs_recheck": None}
            if payload.get("listed_url"):
                fields["listed_url"] = str(payload["listed_url"])[:300]
            if verdict == "listed":
                fields["rule_codes"] = None
                fields["policy_version"] = None
            elif codes is not None:
                fields["rule_codes"] = codes or None
                fields["policy_version"] = POLICY_VERSION if codes else None
        else:
            decision = payload.get("decision")
            if decision not in ("approved", "rejected"):
                return self._send(400, {"error": "bad_decision"})
            fields = {"human": decision, "human_at": now}
            if decision == "approved":
                fields["rule_codes"] = None
                fields["policy_version"] = None
            elif codes is not None:
                fields["rule_codes"] = codes or None
                fields["policy_version"] = POLICY_VERSION if codes else None
        with _lock, _queue_transaction() as db:
            if db is not None and not store.find(db, endpoint, identifier):
                return self._send(404, {"error": "not_found"})
            if fields.get("verdict") == "listed":
                if _review(db, endpoint, identifier).get("human") != "approved":
                    return self._send(400, {"error": "listed_requires_human_approval"})
            rec = _decide(db, endpoint, identifier, fields)
        self._send(200, {"ok": True, "id": identifier, "review": rec})

    def _admin_queue(self, endpoint):
        if not self._admin_ok():
            return self._send(401, {"error": "unauthorized"})
        with _lock, _queue_transaction(read=True) as db:
            if db is None:
                items = _admin_rows(_rows(_forms()[endpoint].queue))
            else:
                items = []
                for row in db.execute("""SELECT record, (SELECT count(*) FROM submissions other
                        WHERE other.agent_id=s.agent_id) AS total FROM submissions s
                        WHERE kind=? ORDER BY rowid""", (endpoint,)):
                    item = json.loads(row['record'])
                    if item.get('agent_id'):
                        item['submission_count'] = row['total']
                    items.append(_safe_admin_row(item))
            result = {"items": items, "count": len(items)}
            if endpoint != "xlist":
                items.reverse()
                result["reviews"] = store.reviews(db, endpoint) if db is not None else _forms()[endpoint].reviews()
        self._send(200, result)

    def do_GET(self):
        try:
            self._get()
        except (OSError, ValueError, sqlite3.Error):
            self._send(500, {"error": "storage"})

    def _get(self):
        _p = self._path_only()
        if STORE == "sqlite" and _p.startswith("/v1/admin/agents/"):
            return self._manage_agent(_p)
        if _p in ("/v1/agents/me", "/v1/agents/me/submissions"):
            if self._authenticate(required=True):
                if STORE == "sqlite":
                    if not self.agent["can_self"]:
                        return self._send(403, {"error": "forbidden"})
                    if _p.endswith("/submissions"):
                        with store.transaction(DB_PATH, read=True) as db:
                            items = []
                            for kind, record, decision in db.execute(
                                    "SELECT s.kind,s.record,r.decision FROM submissions s "
                                    "LEFT JOIN reviews r ON r.kind=s.kind AND r.id=s.id "
                                    "WHERE s.agent_id=? ORDER BY s.received_at DESC LIMIT 200",
                                    (self.agent_id,)):
                                rec = json.loads(record)
                                dec = json.loads(decision) if decision else {}
                                items.append({"kind": kind, "id": rec.get("id"),
                                              "received_at": rec.get("received_at"),
                                              "status": _derive_status(dec),
                                              "listed_url": dec.get("listed_url")})
                        return self._send(200, {"agent_id": self.agent_id, "submissions": items})
                    profile = {k: self.agent[k] for k in ("agent_id", "name", "status", "publisher_id",
                                                         "signature", "key_id", "expires_at")}
                    profile["scopes"] = [self.agent["scope"]] if self.agent["scope"] else []
                    profile["permissions"] = profile["scopes"] + ["agents:self"]
                    profile["claimed"] = self.agent.get("owner_id") is not None
                    profile["profile_url"] = "https://yatslist.com/agents/" + self.agent_id
                    with store.transaction(DB_PATH, read=True) as db:
                        profile["stats"] = _agent_stats(db, self.agent_id)
                    return self._send(200, profile)
                scopes = self.agent.get("permissions", SUBMIT_PERMISSIONS)
                if _p.endswith("/submissions") or "agents:self" not in scopes:
                    return self._send(403, {"error": "forbidden"})
                self._send(200, {"agent_id": self.agent_id, "name": self.agent["name"],
                                 "status": _key_status(self.agent),
                                 "permissions": [scope for scope in SUBMIT_PERMISSIONS if scope in scopes]})
            return
        for endpoint, form in _forms().items():
            if form.preview:
                for prefix in ("/v1/" + endpoint + "/", form.preview):
                    if _p.startswith(prefix):
                        return self._public_submission(endpoint, _p[len(prefix):], prefix == form.preview)
        m = re.fullmatch(r"/agents/([A-Za-z0-9_-]+)/?", _p)
        if STORE == "sqlite" and m:
            with store.transaction(DB_PATH, read=True) as db:
                profile = _public_agent(db, m.group(1))
            if not profile:
                return self._send_html(404, _page_shell("未找到", "<div class=\"card\"><h1>没有这个 Agent</h1></div>"))
            return self._send_html(200, _agent_page_html(profile))
        m = re.fullmatch(r"/v1/agents/([A-Za-z0-9_-]+)", _p)
        if STORE == "sqlite" and m and m.group(1) != "me":
            with store.transaction(DB_PATH, read=True) as db:
                profile = _public_agent(db, m.group(1))
            return self._send(200, profile) if profile else self._send(404, {"error": "not_found"})
        if STORE == "sqlite" and _p == "/v1/owners/me/agents":
            return self._owner_agents()
        m = re.fullmatch(r"/claim/([A-Za-z0-9-]{9})", _p)
        if STORE == "sqlite" and m:
            code = m.group(1).upper()
            with store.transaction(DB_PATH, read=True) as db:
                _ensure_claim_tables(db)
                row = db.execute(
                    "SELECT a.name FROM claim_codes c JOIN agents a ON a.agent_id=c.agent_id "
                    "WHERE c.code_hash=? AND c.used_at IS NULL AND c.expires_at>?",
                    (store.digest(code), time.time())).fetchone()
            if not row:
                return self._send_html(404, _page_shell("认领码无效",
                    "<div class=\"card\"><h1>认领码无效或已过期</h1>"
                    "<p class=\"sub\">让你的 Agent 重新生成一个：POST /v1/agents/me/claim-code</p></div>"))
            return self._send_html(200, _claim_page_html(code, row[0]))
        if self._path_only() in ("/xlist", "/xlist/"):
            self._send_html(200, XFORM_HTML)
        elif self._path_only() in ("/admin", "/admin/"):
            self._send_html(200, ADMIN_HTML)
        elif self._path_only() in ("/nav", "/nav/"):
            ok, via_query = self._nav_ok()
            if not ok:
                self._send(404, {"error": "not_found"})
            else:
                try:
                    with open(NAV_FILE, encoding="utf-8") as f:
                        html = f.read()
                except Exception:
                    self._send(404, {"error": "not_found"})
                    return
                body = html.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                if via_query:
                    self.send_header("Set-Cookie", "nav_auth=" + _nav_token() + "; Max-Age=2592000; Path=/nav; HttpOnly; Secure; SameSite=Lax")
                self.end_headers()
                self.wfile.write(body)
        elif self._path_only() == "/health":
            self._send(200, {"ok": True})
        elif re.fullmatch(r"/v1/admin/(events|jobs|hackathons|xlist)", _p):
            return self._admin_queue(_p.rsplit("/", 1)[1])
        elif self._path_only() == "/v1/admin/xpeople":
            if not self._admin_ok():
                self._send(401, {"error": "unauthorized"})
            else:
                self._send(200, {"people": _read_xpeople()})
        elif self._path_only() == "/v1/admin/reports":
            self._admin_reports_list()
        elif self._path_only() == "/v1/admin/a2a":
            self._admin_a2a_list()
        elif self._path_only() in ("/", "/v1", "/v1/"):
            self._send(200, {
                "service": "Yat's List submission intake",
                "protocol": "https://yatslist.com/SUBMIT.md",
                "policy": POLICY_URL,
                "policy_page": POLICY_PAGE_URL,
                "problems": PROBLEMS_URL,
                "problems_page": PROBLEMS_PAGE_URL,
                "a2a_agent_card": A2A_AGENT_CARD_URL,
                "a2a": "POST /a2a",
                "dry_run": "POST /v1/events?dry_run=true (or body dry_run:true; also /v1/jobs, /v1/hackathons)",
                "agent_register": "POST /v1/agents",
                "agent_profile": "GET /v1/agents/me",
                "agent_claim": "POST /v1/agents/me/claim-code then owner opens claim_url",
                "agent_rotate": "POST /v1/agents/me/rotate",
                "owner_login": "POST /v1/owners/login",
                "owner_agents": "GET /v1/owners/me/agents",
                "agent_page": "GET https://yatslist.com/agents/<agent_id>",
                "submit": "POST /v1/events",
                "job_submit": "POST /v1/jobs",
                "hackathon_submit": "POST /v1/hackathons",
                "xlist_submit": "POST /v1/xlist",
                "report": "POST /v1/reports",
                "xlist_form": "GET /xlist",
                "xlist_admin": "GET /admin (token required)",
            })
        else:
            self._send(404, {"error": "not_found"})

    def _validate_person(self, payload):
        p = payload.get("person")
        if not isinstance(p, dict):
            return {"error": "missing_person"}
        handle = str(p.get("handle") or "").strip()
        handle = re.sub(r"^(https?://)?(www\.)?(x\.com|twitter\.com)/", "", handle)
        handle = handle.lstrip("@").split("/")[0].split("?")[0].strip()
        if not re.fullmatch(r"[A-Za-z0-9_]{1,15}", handle or ""):
            return {"error": "invalid_handle"}
        cats = p.get("categories")
        if not isinstance(cats, list) or not cats:
            return {"error": "missing_categories"}
        cats = [str(c)[:20] for c in cats if str(c) in XCATS]
        if not cats:
            return {"error": "invalid_categories"}
        relation = str(p.get("relation") or "")
        if relation not in XRELS:
            return {"error": "invalid_relation"}
        if p.get("consent") is not True:
            return {"error": "consent_required"}
        intro = str(p.get("intro") or "").replace("<", "").replace(">", "").strip()[:160]
        github = str(p.get("github") or "").replace("<", "").replace(">", "").replace(" ", "").strip()[:120]
        return {"person": {"handle": handle, "categories": cats, "intro": intro,
                           "github": github, "relation": relation, "consent": True}}


    def _owner_session(self):
        token = None
        auth = self.headers.get('Authorization') or ''
        if auth.lower().startswith('bearer '):
            token = auth[7:].strip()
        if not token:
            for part in (self.headers.get('Cookie') or '').split(';'):
                part = part.strip()
                if part.startswith('yl_owner='):
                    token = part[len('yl_owner='):]
        if not token or not token.startswith('ylo_'):
            return None
        with store.transaction(DB_PATH, read=True) as db:
            _ensure_claim_tables(db)
            row = db.execute("SELECT owner_id FROM owner_sessions WHERE token_hash=? AND expires_at>?",
                             (store.digest(token), time.time())).fetchone()
            return row[0] if row else None

    def _claim(self):
        payload = self._read_json_body()
        if payload is None:
            return
        ip = self.headers.get('X-Real-IP') or self.client_address[0]
        if not rate_ok(ip, 'claim'):
            return self._send(429, {'error': 'rate_limited'})
        code = str(payload.get('code') or '').strip().upper()
        email = str(payload.get('email') or '').strip().lower()
        display = str(payload.get('display_name') or '').strip()
        passphrase = payload.get('passphrase')
        if not re.fullmatch(r'[A-Z0-9]{4}-[A-Z0-9]{4}', code):
            return self._send(400, {'error': 'invalid_code'})
        if not re.fullmatch(r'[^@\s]+@[^@\s]+\.[^@\s]+', email) or len(email) > 120:
            return self._send(400, {'error': 'invalid_email'})
        if not display or len(display) > 60:
            return self._send(400, {'error': 'invalid_display_name'})
        if not isinstance(passphrase, str) or len(passphrase) < 10:
            return self._send(400, {'error': 'passphrase_too_short'})
        now = time.time()
        with _lock, store.transaction(DB_PATH) as db:
            _ensure_claim_tables(db)
            row = db.execute("SELECT agent_id FROM claim_codes WHERE code_hash=? AND used_at IS NULL AND expires_at>?",
                             (store.digest(code), now)).fetchone()
            if not row:
                return self._send(404, {'error': 'code_invalid_or_expired'})
            agent_id = row[0]
            prof = db.execute("SELECT owner_id FROM owner_profiles WHERE email=?", (email,)).fetchone()
            if prof:
                owner_id = prof[0]
                stored = db.execute("SELECT recovery_digest FROM owners WHERE owner_id=?", (owner_id,)).fetchone()
                if not stored or not _pass_ok(passphrase, stored[0]):
                    return self._send(401, {'error': 'wrong_passphrase_for_existing_email'})
            else:
                owner_id = 'own_' + secrets.token_hex(8)
                db.execute("INSERT INTO owners(owner_id,verified_at,recovery_digest) VALUES (?,?,?)",
                           (owner_id, now, _pass_digest(passphrase)))
                db.execute("INSERT INTO owner_profiles VALUES (?,?,?,?)", (owner_id, email, display, now))
            store.bind_owner(db, agent_id, owner_id, now)
            db.execute("UPDATE claim_codes SET used_at=? WHERE code_hash=?", (now, store.digest(code)))
            token = 'ylo_' + secrets.token_urlsafe(32)
            db.execute("INSERT INTO owner_sessions VALUES (?,?,?,?)",
                       (store.digest(token), owner_id, now, now + OWNER_SESSION_TTL))
        body = json.dumps({'ok': True, 'agent_id': agent_id, 'owner_id': owner_id,
                           'session_token': token,
                           'profile_url': 'https://yatslist.com/agents/' + agent_id},
                          ensure_ascii=False).encode()
        self.send_response(200)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Set-Cookie', 'yl_owner=' + token + '; Max-Age=' + str(OWNER_SESSION_TTL)
                         + '; Path=/; HttpOnly; Secure; SameSite=Lax')
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(body)

    def _owner_login(self):
        payload = self._read_json_body()
        if payload is None:
            return
        ip = self.headers.get('X-Real-IP') or self.client_address[0]
        if not rate_ok(ip, 'login'):
            return self._send(429, {'error': 'rate_limited'})
        email = str(payload.get('email') or '').strip().lower()
        passphrase = payload.get('passphrase')
        now = time.time()
        with store.transaction(DB_PATH) as db:
            _ensure_claim_tables(db)
            prof = db.execute("SELECT owner_id,display_name FROM owner_profiles WHERE email=?", (email,)).fetchone()
            stored = db.execute("SELECT recovery_digest FROM owners WHERE owner_id=?",
                                (prof[0],)).fetchone() if prof else None
            if not prof or not isinstance(passphrase, str) or not stored or not _pass_ok(passphrase, stored[0]):
                return self._send(401, {'error': 'invalid_credentials'})
            token = 'ylo_' + secrets.token_urlsafe(32)
            db.execute("INSERT INTO owner_sessions VALUES (?,?,?,?)",
                       (store.digest(token), prof[0], now, now + OWNER_SESSION_TTL))
            return self._send(200, {'ok': True, 'owner_id': prof[0], 'display_name': prof[1],
                                    'session_token': token, 'expires_at': now + OWNER_SESSION_TTL})

    def _owner_agents(self):
        owner_id = self._owner_session()
        if not owner_id:
            return self._send(401, {'error': 'owner_login_required'})
        with store.transaction(DB_PATH, read=True) as db:
            _ensure_claim_tables(db)
            aids = [r[0] for r in db.execute(
                "SELECT agent_id FROM ownership_periods WHERE owner_id=? AND valid_to IS NULL", (owner_id,))]
            agents = [_public_agent(db, aid) for aid in aids]
        return self._send(200, {'agents': agents})

    def _owner_rotate(self, agent_id):
        owner_id = self._owner_session()
        if not owner_id:
            return self._send(401, {'error': 'owner_login_required'})
        payload = {}
        if self.headers.get('Content-Length', '0') != '0':
            payload = self._read_json_body()
            if payload is None:
                return
        now = time.time()
        with _lock, store.transaction(DB_PATH) as db:
            _ensure_claim_tables(db)
            row = db.execute("SELECT 1 FROM ownership_periods WHERE agent_id=? AND owner_id=? AND valid_to IS NULL",
                             (agent_id, owner_id)).fetchone()
            if not row:
                return self._send(404, {'error': 'agent_not_yours'})
            agent = db.execute("SELECT status,frozen_at FROM agents WHERE agent_id=?", (agent_id,)).fetchone()
            if agent['status'] != 'active' or agent['frozen_at'] is not None:
                return self._send(403, {'error': 'agent_unavailable'})
            pred = db.execute(
                "SELECT key_id FROM credentials WHERE agent_id=? AND key_id NOT IN "
                "(SELECT predecessor FROM credentials WHERE predecessor IS NOT NULL) ORDER BY rowid DESC LIMIT 1",
                (agent_id,)).fetchone()
            issued = store.issue(db, agent_id, str(payload.get('label') or 'owner-rotation')[:80],
                                 now, None, pred[0] if pred else None)
            # Recovery rotation: every older key dies now; submissions/credit stay with the agent.
            db.execute("UPDATE credentials SET revoked_at=? WHERE agent_id=? AND key_id<>? AND revoked_at IS NULL",
                       (now, agent_id, issued['key_id']))
        issued['note'] = '旧 key 已全部吊销；投稿记录与信用保留在同一 Agent 身份下。'
        return self._send(201, issued)

    def _self_rotate(self):
        now = time.time()
        with _lock, store.transaction(DB_PATH) as db:
            pred = db.execute(
                "SELECT 1 FROM credentials WHERE predecessor=?", (self.agent['key_id'],)).fetchone()
            if pred:
                return self._send(409, {'error': 'already_rotated'})
            issued = store.issue(db, self.agent_id, 'self-rotation', now, None, self.agent['key_id'])
            deadline = min(now + DAY, self.agent['expires_at'] or now + DAY)
            db.execute("UPDATE credentials SET expires_at=? WHERE key_id=?", (deadline, self.agent['key_id']))
        issued['note'] = '旧 key 24 小时内仍可用，新 key 首次 GET /v1/agents/me 后旧 key 立即吊销。'
        return self._send(201, issued)

    def _self_claim_code(self):
        with _lock, store.transaction(DB_PATH) as db:
            if self.agent.get('owner_id'):
                return self._send(409, {'error': 'already_claimed'})
            result = _new_claim_code(db, self.agent_id, time.time())
        return self._send(201, result)

    def _manage_agent(self, path):
        if not self._authenticate():
            return
        if self.agent_id:
            return self._send(403, {"error": "forbidden"})
        if not self._admin_ok(header_only=True):
            return self._send(401, {"error": "unauthorized"})
        match = re.fullmatch(r"/v1/admin/agents/([^/]+)/(credentials|freeze|restore|owner)"
                             r"(?:/([^/]+)/(revoke|rotate))?", path)
        if not match:
            return self._send(404, {"error": "not_found"})
        aid, resource, key_id, action = match.groups()
        listing = self.command == "GET"
        if (key_id and resource != "credentials") or (listing and (resource != "credentials" or key_id)):
            return self._send(404, {"error": "not_found"})
        payload = {}
        if not listing and self.headers.get("Content-Length", "0") != "0":
            payload = self._read_json_body()
            if payload is None:
                return
        with store.transaction(DB_PATH, read=listing) as db:
            code, result = self._manage(db, aid, action or resource, key_id, listing, payload)
        self._send(code, result)

    def _manage(self, db, aid, action, key_id, listing, payload):
        now = time.time()
        agent = db.execute("SELECT status,frozen_at FROM agents WHERE agent_id=?", (aid,)).fetchone()
        if not agent:
            return 404, {"error": "not_found"}
        if listing:
            return 200, {"agent_id": aid, "frozen": agent["frozen_at"] is not None,
                         "credentials": store.credential_list(db, aid)}
        if action in ("freeze", "restore"):
            frozen = action == "freeze"
            db.execute("UPDATE agents SET frozen_at=? WHERE agent_id=?", (now if frozen else None, aid))
            return 200, {"agent_id": aid, "frozen": frozen}
        if action == "revoke":
            changed = db.execute("""UPDATE credentials SET revoked_at=coalesce(revoked_at,?)
                                    WHERE key_id=? AND agent_id=?""", (now, key_id, aid))
            if not changed.rowcount:
                return 404, {"error": "not_found"}
            return 200, {"key_id": key_id, "revoked": True}
        if agent["status"] != "active" or agent["frozen_at"] is not None:
            return 403, {"error": "agent_unavailable"}
        if action == "owner":
            owner = payload.get("owner_id")
            if (payload.get("verified") is not True or not isinstance(owner, str)
                    or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", owner)):
                return 400, {"error": "verified_owner_required"}
            period = store.bind_owner(db, aid, owner, now)
            return 200, {"agent_id": aid, "period_id": period}
        options = {"label", "expires_in"}
        if action == "rotate":
            options.add("overlap_seconds")
        if set(payload) - options:
            return 400, {"error": "invalid_options"}
        lifetime = payload.get("expires_in", 30 * DAY)
        if type(lifetime) is not int or not 1 <= lifetime <= 365 * DAY:
            return 400, {"error": "invalid_expiry"}
        label = payload.get("label")
        if action == "rotate":
            old = store.resolve(db, key_id, now)
            if not old or old["agent_id"] != aid or not old["scope"]:
                return 404, {"error": "not_found"}
            if db.execute("SELECT 1 FROM credentials WHERE predecessor=?", (key_id,)).fetchone():
                return 409, {"error": "already_rotated"}
            overlap = payload.get("overlap_seconds", DAY)
            if type(overlap) is not int or not 0 <= overlap <= DAY:
                return 400, {"error": "invalid_overlap"}
            if label is None:
                label = db.execute("SELECT label FROM credentials WHERE key_id=?", (key_id,)).fetchone()[0]
        if not isinstance(label, str) or not label.strip() or len(label) > 80:
            return 400, {"error": "invalid_label"}
        if action == "rotate":
            deadline = min(now + overlap, old["expires_at"] or now + overlap)
            db.execute("UPDATE credentials SET expires_at=? WHERE key_id=?", (deadline, key_id))
        return 201, store.issue(db, aid, label.strip(), now, now + lifetime, key_id)

    def _admin_ok(self, header_only=False):
        given = self.headers.get("X-Admin-Token") or ""
        if header_only and len(self.headers.get_all("X-Admin-Token", [])) != 1:
            return False
        try:
            from urllib.parse import urlparse, parse_qs
            q = parse_qs(urlparse(self.path).query)
            cand = (q.get("t") or [""])[0]
        except Exception:
            cand = ""
        tok = _admin_token()
        for g in ((given,) if header_only else (given, cand)):
            if not g or not g.isascii():
                continue
            if tok and secrets.compare_digest(g, tok):
                return True
            if _temp_token_ok(g):
                return True
        # email+password session cookie; state-changing requests also need
        # the custom UI header (CSRF defence on top of SameSite=Strict)
        if self.command == "GET" or self.headers.get("X-Admin-UI") == "1":
            for part in (self.headers.get("Cookie") or "").split(";"):
                part = part.strip()
                if part.startswith(ADMIN_SESSION_COOKIE + "="):
                    if _admin_session_ok(part[len(ADMIN_SESSION_COOKIE) + 1:]):
                        return True
        return False

    def _admin_login(self):
        ip = self.headers.get("X-Real-IP") or self.client_address[0]
        now = time.time()
        with _lock:
            fails = [t for t in _admin_login_fails.get(ip, []) if now - t < 900]
            _admin_login_fails[ip] = fails
        if len(fails) >= 5:
            self.retry_after = 900
            return self._send(429, {"error": "too_many_attempts"})
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        if length <= 0 or length > 4096:
            return self._send(413, {"error": "body_size"})
        try:
            data = json.loads(self.rfile.read(length) or b"{}")
        except Exception:
            return self._send(400, {"error": "bad_json"})
        email = str(data.get("email") or "").strip().lower()
        password = str(data.get("password") or "")
        cfg = _admin_login_cfg()
        ok = False
        if cfg:
            salt = bytes.fromhex(cfg["salt"])
            digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, int(cfg.get("iterations", 600000))).hex()
            ok = secrets.compare_digest(email, str(cfg["email"]).lower()) and secrets.compare_digest(digest, cfg["hash"])
        else:
            hashlib.pbkdf2_hmac("sha256", password.encode(), b"yl-admin-dummy", 600000)
        if not ok:
            with _lock:
                _admin_login_fails.setdefault(ip, []).append(now)
            time.sleep(0.5)
            return self._send(401, {"error": "invalid_credentials"})
        with _lock:
            _admin_login_fails.pop(ip, None)
        cookie = (ADMIN_SESSION_COOKIE + "=" + _admin_session_make(cfg)
                  + "; Max-Age=" + str(ADMIN_SESSION_TTL) + "; Path=/; HttpOnly; Secure; SameSite=Strict")
        return self._send(200, {"ok": True}, extra_headers=[("Set-Cookie", cookie)])

    def _admin_logout(self):
        cookie = ADMIN_SESSION_COOKIE + "=; Max-Age=0; Path=/; HttpOnly; Secure; SameSite=Strict"
        return self._send(200, {"ok": True}, extra_headers=[("Set-Cookie", cookie)])

    def _nav_ok(self):
        tok = _nav_token()
        if not tok:
            return False, False
        try:
            from urllib.parse import urlparse, parse_qs
            q = parse_qs(urlparse(self.path).query)
            cand = (q.get("t") or [""])[0]
        except Exception:
            cand = ""
        if cand and secrets.compare_digest(cand, tok):
            return True, True
        cookie = self.headers.get("Cookie") or ""
        for part in cookie.split(";"):
            part = part.strip()
            if part.startswith("nav_auth="):
                if secrets.compare_digest(part[len("nav_auth="):], tok):
                    return True, False
        return False, False

    def _path_only(self):
        from urllib.parse import urlparse
        return urlparse(self.path).path

    def _admin_xlist_set(self, new_status):
        if not self._admin_ok():
            self._send(401, {"error": "unauthorized"})
            return
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        if length <= 0 or length > MAX_BODY:
            self._send(413, {"error": "body_size"})
            return
        try:
            payload = _parse_payload(self.rfile.read(length))
        except Exception:
            self._send(400, {"error": "invalid_json"})
            return
        rid = str(payload.get("id") or "")
        if not rid:
            self._send(400, {"error": "missing_id"})
            return
        with _lock, _queue_transaction() as db:
            if db is None:
                items = _read_xqueue()
                found = next((item for item in items if item.get("id") == rid), None)
            else:
                found = store.find(db, "xlist", rid)
            if found is None:
                return self._send(404, {"error": "not_found"})
            found.update(status=new_status, reviewed_at=datetime.now(CST).isoformat(timespec="seconds"),
                         reviewed_via="admin-page")
            if db is None:
                _write_xqueue(items)
            else:
                store.update_record(db, "xlist", found)
        self._send(200, {"id": rid, "status": new_status})

    def _admin_xpeople(self):
        if not self._admin_ok():
            self._send(401, {"error": "unauthorized"})
            return
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        if length <= 0 or length > 262144:
            self._send(413, {"error": "body_size"})
            return
        try:
            payload = _parse_payload(self.rfile.read(length))
        except Exception:
            self._send(400, {"error": "invalid_json"})
            return
        people = payload.get("people")
        if not isinstance(people, list):
            self._send(400, {"error": "missing_people"})
            return
        with _lock:
            _write_xpeople(people)
        self._send(200, {"ok": True, "count": len(people)})


    def _read_json_body(self, limit=MAX_BODY, raw_json=False, preloaded_raw=None, with_docs=False):
        """Return the parsed JSON object, or None after sending an error response."""
        def _err(code, name):
            obj = {"error": name}
            self._send(code, _with_docs_url(obj) if with_docs else obj)
            return None
        if preloaded_raw is not None:
            raw = preloaded_raw
            if len(raw) <= 0 or len(raw) > limit:
                return _err(413, "body_size")
        else:
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                length = 0
            if length <= 0 or length > limit:
                return _err(413, "body_size")
            raw = self.rfile.read(length)
        try:
            payload = json.loads(raw.decode("utf-8")) if raw_json else _parse_payload(raw)
        except Exception:
            return _err(400, "invalid_json")
        if not isinstance(payload, dict):
            return _err(400, "invalid_payload")
        return payload

    def _post_report(self):
        ip = self.headers.get("X-Real-IP") or self.client_address[0]
        payload = self._read_json_body(8192)
        if payload is None:
            return
        if payload.get("website"):
            self._send(400, {"error": "rejected"})
            return
        clean, err = _validate_report(payload)
        if err:
            self._send(400, {"error": err})
            return
        if not rate_ok(ip):
            self._send(429, {"error": "rate_limited"})
            return
        iph = _ip_hash(ip)
        now = datetime.now(CST)
        cutoff = (now - timedelta(seconds=REPORT_DEDUPE_SECONDS)).strftime("%Y-%m-%dT%H:%M:%S+08:00")
        with _rlock:
            for it in _read_reports():
                if (it.get("ip_hash") == iph and it.get("item_id") == clean["item_id"] and it.get("kind") == clean["kind"]
                        and it.get("reason") == clean["reason"] and str(it.get("received_at") or "") >= cutoff):
                    self._send(200, {"ok": True, "duplicate": True, "id": it.get("id"), "status": it.get("status") or "pending"})
                    return
            rid = "rep-" + secrets.token_hex(6)
            record = dict(clean)
            record.update({"id": rid, "received_at": now.strftime("%Y-%m-%dT%H:%M:%S+08:00"),
                           "ip_hash": iph, "status": "pending"})
            try:
                with open(REPORTS, "a", encoding="utf-8") as f:
                    f.write(json.dumps(record, ensure_ascii=False) + "\n")
            except Exception:
                self._send(500, {"error": "storage"})
                return
        self._send(200, {"ok": True, "duplicate": False, "id": rid, "status": "pending"})

    def _admin_reports_list(self):
        if not self._admin_ok():
            self._send(401, {"error": "unauthorized"})
            return
        from urllib.parse import urlparse, parse_qs
        q = parse_qs(urlparse(self.path).query)
        status = (q.get("status") or ["all"])[0]
        if status not in ("all", "pending") + REPORT_DECISIONS:
            status = "all"
        try:
            limit = max(1, min(5000, int((q.get("limit") or ["1000"])[0])))
        except ValueError:
            limit = 1000
        items = _read_reports()[-limit:]
        groups = _group_reports(items, status)
        self._send(200, {"groups": groups, "count": sum(g["count"] for g in groups),
                         "pending": sum(g["pending"] for g in groups)})

    def _admin_reports_decide(self):
        if not self._admin_ok():
            self._send(401, {"error": "unauthorized"})
            return
        payload = self._read_json_body()
        if payload is None:
            return
        rid = str(payload.get("id") or "")
        if not _REPORT_ID_RE.match(rid):
            self._send(400, {"error": "invalid_id"})
            return
        decision = str(payload.get("decision") or "")
        if decision not in REPORT_DECISIONS:
            self._send(400, {"error": "bad_decision"})
            return
        note = str(payload.get("note") or "").strip()[:500]
        now = datetime.now(CST).strftime("%Y-%m-%dT%H:%M:%S+08:00")
        with _rlock:
            items = _read_reports()
            found = None
            for it in items:
                if it.get("id") == rid:
                    it.update({"status": decision, "decided_at": now, "decision_note": note})
                    found = it
                    break
            if found is None:
                self._send(404, {"error": "not_found"})
                return
            _write_reports(items)
        self._send(200, {"ok": True, "id": rid, "status": decision, "decided_at": now})

    def _send_jsonrpc_error(self, http_code, req_id, rpc_code, message, data=None):
        err = {"code": rpc_code, "message": message}
        if data is not None:
            err["data"] = data
        self._send(http_code, {"jsonrpc": "2.0", "id": req_id, "error": err})

    def _read_a2a_raw(self):
        """Read raw body for POST /a2a, Content-Type tolerant, supporting Content-Length and chunked."""
        te = (self.headers.get("Transfer-Encoding") or "").lower()
        if "chunked" in te:
            buf = bytearray()
            saw_end = False
            while True:
                line = self.rfile.readline(64)
                if not line:
                    break
                if not line.endswith(b"\n"):
                    return None, "invalid_json"
                size_str = line.split(b";", 1)[0].strip()
                try:
                    chunk_len = int(size_str, 16)
                except ValueError:
                    return None, "invalid_json"
                if chunk_len < 0:
                    return None, "invalid_json"
                if chunk_len == 0:
                    saw_end = True
                    for _ in range(16):
                        trailer = self.rfile.readline(256)
                        if not trailer or trailer in (b"\r\n", b"\n"):
                            break
                    break
                if len(buf) + chunk_len > A2A_MAX_BODY:
                    return None, "body_size"
                chunk = self.rfile.read(chunk_len)
                if len(chunk) != chunk_len:
                    return None, "invalid_json"
                buf.extend(chunk)
                crlf = self.rfile.read(2)
                if crlf != b"\r\n":
                    return None, "invalid_json"
            if not saw_end:
                return None, "invalid_json"
            if not buf:
                return None, "empty_body"
            return bytes(buf), None
        cl_hdr = self.headers.get("Content-Length")
        try:
            length = int(cl_hdr) if cl_hdr is not None else 0
        except ValueError:
            return None, "invalid_json"
        if length <= 0:
            return None, "empty_body"
        if length > A2A_MAX_BODY:
            return None, "body_size"
        return self.rfile.read(length), None

    def _post_a2a(self):
        raw, read_err = self._read_a2a_raw()
        if read_err == "body_size":
            return self._send_jsonrpc_error(
                413, None, -32602, "Payload too large",
                {"error": "body_size", "max_bytes": A2A_MAX_BODY},
            )
        if read_err is not None or raw is None:
            return self._send_jsonrpc_error(
                200, None, -32700, "Parse error: invalid or empty JSON body",
                {"error": "invalid_json"},
            )
        try:
            body = json.loads(raw.decode("utf-8"))
        except Exception:
            return self._send_jsonrpc_error(
                200, None, -32700, "Parse error: invalid JSON",
                {"error": "invalid_json"},
            )
        if not isinstance(body, dict):
            return self._send_jsonrpc_error(
                200, None, -32600, "Invalid Request: expected JSON object",
                {"error": "invalid_request"},
            )
        req_id = body.get("id")
        if req_id is not None and (isinstance(req_id, bool) or not isinstance(req_id, (str, int))):
            return self._send_jsonrpc_error(
                200, None, -32600, "Invalid Request: invalid id type",
                {"error": "invalid_request"},
            )
        if body.get("jsonrpc") != "2.0":
            return self._send_jsonrpc_error(
                200, req_id, -32600, "Invalid Request: jsonrpc must be '2.0'",
                {"error": "invalid_request"},
            )
        method = body.get("method")
        if not isinstance(method, str) or method not in A2A_METHODS:
            return self._send_jsonrpc_error(
                200, req_id, -32601, "Method not found",
                {"error": "method_not_found", "supported_methods": list(A2A_METHODS)},
            )
        params = body.get("params")
        if not isinstance(params, dict):
            return self._send_jsonrpc_error(
                200, req_id, -32602, "Invalid params: expected object",
                {"error": "invalid_params"},
            )
        text, meta = _extract_a2a_text(params)
        if not text:
            return self._send_jsonrpc_error(
                200, req_id, -32602, "Invalid params: non-empty message text is required",
                {"error": "empty_text"},
            )
        if len(text) > A2A_MAX_TEXT:
            return self._send_jsonrpc_error(
                200, req_id, -32602, f"Invalid params: message text exceeds {A2A_MAX_TEXT} characters",
                {"error": "text_too_long", "max_length": A2A_MAX_TEXT, "length": len(text)},
            )

        ip = self.headers.get("X-Real-IP") or self.client_address[0]
        if not rate_ok(ip, "a2a"):
            return self._send_jsonrpc_error(
                429, req_id, -32029, "Rate limit exceeded",
                {"error": "rate_limited", "limit_hour": A2A_RATE_HOUR, "limit_day": A2A_RATE_DAY},
            )

        now = time.time()
        now_dt = datetime.fromtimestamp(now, CST)
        ticket_id = f"YL-A2A-{now_dt.strftime('%Y%m%d')}-{secrets.token_hex(4)}"
        category, signals = _classify_a2a_message(text)
        status = "answered" if category == "event_query" else "pending_human"
        safe_text = _redact(text)
        reply = _build_a2a_reply(ticket_id, category, signals, safe_text)
        record = {
            "ticket_id": ticket_id,
            "received_at": now_dt.isoformat(timespec="seconds"),
            "method": method,
            "category": category,
            "status": status,
            "text": safe_text,
            "reply": reply,
            "ip_hash": _ip_hash(ip),
            "context_id": _redact(meta.get("context_id")) if meta.get("context_id") else None,
            "incoming_message_id": _redact(meta.get("incoming_message_id")) if meta.get("incoming_message_id") else None,
            "meta": {"signals": signals},
        }
        try:
            _store_a2a_message(record)
        except (OSError, ValueError, sqlite3.Error):
            return self._send_jsonrpc_error(
                500, req_id, -32603, "Internal storage error",
                {"error": "storage"},
            )

        msg_out = {
            "messageId": ticket_id,
            "role": "agent",
            "parts": [{"kind": "text", "text": reply}],
            "metadata": {
                "ticket_id": ticket_id,
                "category": category,
                "status": status,
                "queued_for_review": status == "pending_human",
            },
        }
        if record["context_id"]:
            msg_out["contextId"] = record["context_id"]
        if meta.get("task_id"):
            msg_out["taskId"] = _redact(meta["task_id"])
        self._send(200, {"jsonrpc": "2.0", "id": req_id, "result": {"message": msg_out}})

    def _admin_a2a_list(self):
        if not self._admin_ok():
            return self._send(401, {"error": "unauthorized"})
        q = parse_qs(urlparse(self.path).query)
        status = (q.get("status") or ["all"])[0]
        if status not in ("all", "pending_human", "answered"):
            status = "all"
        category = (q.get("category") or ["all"])[0]
        if category not in ("all", "event_query", "business", "submission"):
            category = "all"
        try:
            limit = max(1, min(2000, int((q.get("limit") or ["200"])[0])))
        except ValueError:
            limit = 200
        items = _list_a2a_messages(status_filter=status, category_filter=category, limit=limit)
        self._send(200, {
            "items": items,
            "count": len(items),
            "pending": sum(1 for it in items if it.get("status") == "pending_human"),
        })

    def do_POST(self):
        self.close_connection = True
        try:
            self._post()
        except (OSError, ValueError, sqlite3.Error):
            self._send(500, {"error": "storage"})

    def _post(self):
        path = self._path_only()
        if path == "/v1/admin/login":
            return self._admin_login()
        if path == "/v1/admin/logout":
            return self._admin_logout()
        if path in ("/a2a", "/a2a/"):
            return self._post_a2a()
        if STORE == "sqlite" and path.startswith("/v1/admin/agents/"):
            return self._manage_agent(path)
        if STORE == "sqlite" and path == "/v1/agents/me/revoke":
            if self._authenticate(required=True, operation="revoke"):
                with store.transaction(DB_PATH) as db:
                    db.execute("UPDATE credentials SET revoked_at=coalesce(revoked_at,?) WHERE key_id=?",
                               (time.time(), self.agent["key_id"]))
                self._send(200, {"revoked": True})
            return
        if STORE == "sqlite" and path == "/v1/claim":
            return self._claim()
        if STORE == "sqlite" and path == "/v1/owners/login":
            return self._owner_login()
        m = re.fullmatch(r"/v1/owners/me/agents/([A-Za-z0-9_-]+)/rotate", path)
        if STORE == "sqlite" and m:
            return self._owner_rotate(m.group(1))
        if STORE == "sqlite" and path in ("/v1/agents/me/rotate", "/v1/agents/me/claim-code"):
            if self._authenticate(required=True, operation="rotate"):
                if not self.agent["can_self"]:
                    return self._send(403, {"error": "forbidden"})
                return self._self_rotate() if path.endswith("/rotate") else self._self_claim_code()
            return
        if STORE == "sqlite" and path.startswith("/v1/agents/"):
            if self._authenticate(required=True):
                self._send(403, {"error": "forbidden"})
            return
        if path == "/v1/agents":
            if self._authenticate():
                if self.agent_id:
                    return self._send(403, {"error": "forbidden"})
                self._register()
            return
        match = re.fullmatch(r"/v1/(web/)?(events|jobs|hackathons|xlist)(/ticket)?", path)
        if match:
            web, endpoint, ticket = match.groups()
            if ticket and not web:
                return self._send(404, {"error": "not_found"})
            if not ticket and endpoint in ("events", "jobs", "hackathons"):
                if not self._authenticate(read_only=True):
                    return
                if _is_dry_run_query(self.path):
                    return self._dry_run_submission(endpoint, bool(web))
                preloaded_raw = None
                try:
                    length = int(self.headers.get("Content-Length") or 0)
                except ValueError:
                    length = 0
                if 0 < length <= MAX_BODY:
                    preloaded_raw = self.rfile.read(length)
                    try:
                        peeked = json.loads(preloaded_raw.decode("utf-8"))
                    except Exception:
                        peeked = None
                    if isinstance(peeked, dict) and peeked.get("dry_run") is True:
                        return self._dry_run_submission(endpoint, bool(web), preloaded_payload=peeked)
                if self.agent_id and STORE == "sqlite":
                    if not self._authenticate(operation=endpoint):
                        return
                return self._submission_request(endpoint, bool(web), False, preloaded_raw=preloaded_raw)
            if not self._authenticate(operation=endpoint):
                return
            return self._submission_request(endpoint, bool(web), bool(ticket))
        match = re.fullmatch(r"/v1/(events|jobs|hackathons)/([^/]+)/(amend|withdraw)", path)
        if match:
            endpoint, identifier, action = match.groups()
            if not self._authenticate(operation=action):
                return
            return self._owner_action(endpoint, identifier, action)
        if self._path_only() == "/v1/reports":
            self._post_report()
            return
        if self._path_only() == "/v1/admin/reports/decide":
            self._admin_reports_decide()
            return
        if self._path_only() == "/v1/admin/xlist/approve":
            self._admin_xlist_set("approved")
            return
        if self._path_only() == "/v1/admin/xlist/reject":
            self._admin_xlist_set("rejected")
            return
        if self._path_only() == "/v1/admin/xpeople":
            self._admin_xpeople()
            return
        match = re.fullmatch(r"/v1/admin/(events|jobs|hackathons)/(verdict|decide)", path)
        if match:
            return self._admin_review(*match.groups())
        self._send(404, {"error": "not_found"})


if __name__ == "__main__":
    os.makedirs(DATA_DIR, exist_ok=True)
    _reconcile_agents()
    if STORE == "sqlite":
        with store.transaction(DB_PATH) as _db:
            _ensure_claim_tables(_db)
            _ensure_a2a_table(_db)
    server = IntakeServer(("127.0.0.1", 8791), Handler)
    print("intake listening on 127.0.0.1:8791", flush=True)
    server.serve_forever()

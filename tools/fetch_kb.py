#!/usr/bin/env python3
"""Text-only knowledge base of official event pages.

Fetches the official page of every item in events.json / hkevents.json /
hackathons.json and the official sites of topic pages, extracts plain text
(no images or page chrome) and writes one JSON record per item to
data/kb/<dataset>/<key>.json plus data/kb/index.json.

Usage: python3 tools/fetch_kb.py [--dataset events hkevents hackathons topics]
                                 [--force] [--limit N] [--domain luma.com]
                                 [--no-headless]

Optional helpers (looked up at runtime, never installed into the repo):
  * trafilatura: importable, or in a venv given by $KB_VENV (default /tmp/kbvenv)
  * headless Chrome: puppeteer-core in $KB_PUPPETEER_DIR (default /tmp/kbpup)
    and Chrome at $KB_CHROME (default /Applications/Google Chrome.app/...)
Docs: docs/kb.md
"""
import argparse
import glob
import gzip
import hashlib
import html as htmlmod
import json
import os
import random
import re
import select
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import urllib.robotparser
import zlib
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from urllib.parse import urljoin, urlparse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KB_DIR = os.path.join(ROOT, "data", "kb")
TZ8 = timezone(timedelta(hours=8))
UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
TIMEOUT = 20
MAX_CHARS = 20000
SKIP_DAYS = 7
CONCURRENCY = 8
DELAY = (1.0, 2.0)
# Slower pacing for platforms that rate-limit by IP (huodongxing switches to a Geetest captcha
# after ~80 requests at 1-2 s spacing).
DOMAIN_DELAY = {"huodongxing.com": (6.0, 9.0)}
BLOCK_PAUSE = 180      # seconds to pause a domain after consecutive anti-bot responses
BLOCK_PAUSE_AFTER = 3  # consecutive blocks before pausing
BLOCK_GIVEUP_AFTER = 6 # consecutive blocks before skipping the rest of the domain for this run
MIN_TEXT = 200

# trafilatura is optional
try:
    import trafilatura  # noqa
except Exception:  # pragma: no cover
    trafilatura = None
    for sp in glob.glob(os.path.join(os.environ.get("KB_VENV", "/tmp/kbvenv"), "lib", "python*", "site-packages")):
        sys.path.append(sp)
        try:
            import warnings
            warnings.filterwarnings("ignore")
            import trafilatura  # noqa
            break
        except Exception:
            trafilatura = None

PUP_DIR = os.environ.get("KB_PUPPETEER_DIR", "/tmp/kbpup")
CHROME = os.environ.get("KB_CHROME", "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")

# Domains whose pages are rendered client-side; headless fallback is allowed only here.
JS_HEAVY = ("dorahacks.io", "devpost.com", "zindi.africa", "zindi.world", "herox.com", "cvent.com",
            "lablab.ai", "lablab.build", "devfolio.co", "unstop.com", "modelscope.cn", "hack123.henryht.sh",
            "sola.day", "luma.com", "lu.ma", "meetup.com",
            "eventbrite.com", "gdg.community.dev", "feishu.cn", "gitcode.com", "mec.me", "vercel.app",
            "hackertrip.space", "worldaic.com.cn", "mushenzhen.xyz", "binanceblockchainweek.com")

CANON = [  # order matters: first match wins
    ("议程/Agenda", r"议程|日程|流程|赛程|时间安排|活动安排|agenda|schedule|timeline|programme|program\b|itinerary"),
    ("嘉宾/Speakers", r"嘉宾|讲者|讲师|演讲人|分享人|评委|导师|speakers?|guests?|judges|mentors|lineup|panelists"),
    ("地点/Venue", r"地点|地址|场地|交通|location|venue|address|where\b|getting there"),
    ("主办方/Organizer", r"主办|承办|协办|组织方|主理|organi[sz]er|organi[sz]ed by|hosted by|^hosts?$|about the host"),
    ("注意事项/Notes", r"注意|须知|温馨提示|说明事项|常见问题|faq|notes?\b|good to know|refund|退款"),
    ("费用与报名/Tickets & registration", r"费用|门票|票务|票价|报名|tickets?|registration|register|pricing|price|fees?\b|how to (join|apply)"),
    ("活动介绍/About", r"活动介绍|活动详情|活动简介|活动内容|赛事介绍|简介|介绍|关于|概述|overview|about|details|description|summary"),
]
CANON_RE = [(h, re.compile(p, re.I)) for h, p in CANON]
PRIORITY = {"活动介绍/About": 0, "时间/Date & time": 0, "地点/Venue": 1, "费用与报名/Tickets & registration": 1,
            "议程/Agenda": 2, "嘉宾/Speakers": 2, "主办方/Organizer": 2, "注意事项/Notes": 4}

DROP_SECTION = re.compile(r"related|similar events|you may also like|more events|other events|recommended|"
                          r"相关活动|推荐活动|猜你喜欢|往期|热门活动|评论|comments|share this|分享|related topics|"
                          r"events in |attendees|参与者|who's going|photos|相册|活动咨询|同类(比赛|活动)|还在报名", re.I)
LINE_STRONG = re.compile(r"扫码|扫描.{0,6}二维码|二维码|长按识别|识别图中|关注公众号|阅读原文|分享到|分享至|"
                         r"share (this|on)|copy link|cookie|accept all|隐私政策|privacy policy|terms of (service|use)|"
                         r"related events|you may also like|download (the )?app|下载.{0,4}app|open in app|打开app|"
                         r"小红书 ?@|一对一咨询|ios 下载|android 下载|举报活动|开启人脉智能匹配", re.I)
LINE_WEAK = re.compile(r"^(log ?in|sign ?(in|up)|登录|注册|report event|举报|follow|关注|subscribe|订阅|"
                       r"get tickets|register|立即报名|我要报名|报名参加|收藏|like|喜欢|more|更多|查看更多|"
                       r"show more|read more|back|返回|menu|菜单|home|首页|contact host|联系主办方|"
                       r"登录后参加活动)$", re.I)
GEN_PREFIX = ("时间 Time:", "地址 Address:", "费用 Price:", "主办 Organizer:", "形式 Format:", "状态 Status:",
              "退款 Refund:", "日历 Calendar:", "报名 Registration:", "公众号 Account:")

FREE_MAIL = re.compile(r"@(qq|foxmail|163|126|yeah|sina|sohu|gmail|googlemail|outlook|hotmail|live|yahoo|icloud|"
                       r"me|aliyun|139|189|protonmail|msn)\.(com|cn|net)", re.I)
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
CN_MOBILE = re.compile(r"(?<![\d-])(?:\+?86[- ]?)?1[3-9]\d[- ]?\d{4}[- ]?\d{4}(?!\d)")
HK_MOBILE = re.compile(r"(?:\+?852[- ]?)[5679]\d{3}[- ]?\d{4}(?!\d)")
WECHAT_ID = re.compile(r"((?:微信号?|vx|v信|wechat(?: id)?|weixin)\s*[:：]?\s*)[A-Za-z][-_A-Za-z0-9]{5,19}", re.I)

LOGIN_PAT = re.compile(r"请先登录|登录后查看|登录以继续|log in to (continue|view|see)|sign in to (continue|view)|"
                       r"you must be logged in|login required|请登录", re.I)
REMOVED_PAT = re.compile(r"活动不存在|活动已删除|已被删除|已删除|页面不存在|内容不存在|已下架|已被下架|已失效|"
                         r"该内容已被发布者删除|此内容因违规无法查看|已结束|event not found|page not found|"
                         r"this event (has been|was) (removed|deleted|cancelled)|event (is )?no longer available|"
                         r"couldn'?t find (this|the) (event|page)|404 not found|this page (does not|doesn't) exist|"
                         r"sorry, this event|has ended|expired", re.I)
CAPTCHA_PAT = re.compile(r"captcha|验证码|安全验证|人机验证|just a moment|attention required|access denied|"
                         r"verify you are human|are you a robot|环境异常|请完成验证|访问太快|访问过于频繁|请求过于频繁|too many requests|"
                         r"rate limit|javascript is disabled[\s\S]{0,60}verify|enable javascript and cookies to continue", re.I)

# Platforms that put each event on its own subdomain; pace them as one site.
SHARED_SITES = ("devpost.com", "huodongxing.com", "devfolio.co")


def site_key(host):
    host = host.lower()
    for s in SHARED_SITES:
        if host == s or host.endswith("." + s):
            return s
    return host


_print_lock = threading.Lock()


def log(*a):
    with _print_lock:
        print(time.strftime("%H:%M:%S"), *a, flush=True)


def now_iso():
    return datetime.now(TZ8).replace(microsecond=0).isoformat()


# ---------------------------------------------------------------- inputs

def load_items(datasets):
    items = []
    if "events" in datasets:
        for x in json.load(open(os.path.join(ROOT, "events.json")))["events"]:
            items.append(("events", x["id"], x.get("url")))
    if "hkevents" in datasets:
        for x in json.load(open(os.path.join(ROOT, "hkevents.json")))["events"]:
            items.append(("hkevents", x["id"], x.get("url")))
    if "hackathons" in datasets:
        for x in json.load(open(os.path.join(ROOT, "hackathons.json")))["hackathons"]:
            items.append(("hackathons", x["id"], x.get("detail_url") or x.get("url")))
    if "topics" in datasets:
        items.extend(load_topics())
    return [(d, k, u) for d, k, u in items if u and u.startswith("http")]


def load_topics():
    src = open(os.path.join(ROOT, "_src", "pages", "topics", "index.html"), encoding="utf-8").read()
    m = re.search(r"var TOPICS\s*=\s*\[(.*?)\n\];", src, re.S)
    urls = re.findall(r'url:\s*"([^"]+)"', m.group(1) if m else src)
    out = []
    for u in urls:
        slug = u.strip("/").split("/")[-1] or "home"
        path = os.path.join(ROOT, u.strip("/"), "index.html")
        if not os.path.exists(path):
            log("topic", u, "local page missing, skip")
            continue
        page = open(path, encoding="utf-8").read()
        official = None
        for href, text in re.findall(r'<a\b[^>]*href="(https?://[^"]+)"[^>]*>(.*?)</a>', page, re.S):
            t = re.sub(r"<[^>]+>", "", text)
            if re.search(r"官网|官方网站|official (web)?site", t, re.I) and "yatslist.com" not in href:
                official = htmlmod.unescape(href)
                break
        if official:
            out.append(("topics", slug, official))
        else:
            log("topic", u, "no official external link, skip")
    return out


def safe_key(k):
    return re.sub(r"[^A-Za-z0-9._-]", "_", str(k))[:120]


def rec_path(dataset, key):
    return os.path.join(KB_DIR, dataset, safe_key(key) + ".json")


def read_rec(dataset, key):
    try:
        with open(rec_path(dataset, key), encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def write_atomic(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".tmp-", suffix=".json")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
        f.write("\n")
    os.replace(tmp, path)


# ---------------------------------------------------------------- HTTP

class DomainGate:
    """Polite per-domain pacing plus cached robots.txt."""

    def __init__(self):
        self.lock = threading.Lock()
        self.last = {}
        self.robots = {}
        self.robot_locks = defaultdict(threading.Lock)

    def wait(self, host):
        host = site_key(host)
        with self.lock:
            last = self.last.get(host)
        if last is not None:
            gap = random.uniform(*DOMAIN_DELAY.get(host, DELAY)) - (time.time() - last)
            if gap > 0:
                time.sleep(gap)

    def done(self, host):
        host = site_key(host)
        with self.lock:
            self.last[host] = time.time()

    def allowed(self, url):
        p = urlparse(url)
        base = f"{p.scheme}://{p.netloc}"
        with self.robot_locks[base]:
            if base not in self.robots:
                rp = urllib.robotparser.RobotFileParser()
                try:
                    st, _, body, _ = http_get(base + "/robots.txt", max_bytes=500_000)
                    if st == 200:
                        rp.parse(decode(body, {}).splitlines())
                    else:
                        rp.allow_all = True  # 4xx/5xx: no usable robots.txt
                except Exception:
                    rp.allow_all = True
                self.robots[base] = rp
                self.done(p.netloc)
            rp = self.robots[base]
        return rp.can_fetch(UA, url)


class NoRedirect304(urllib.request.HTTPRedirectHandler):
    pass


def http_get(url, headers=None, max_bytes=8_000_000):
    h = {"User-Agent": UA, "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
         "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8", "Accept-Encoding": "gzip, deflate"}
    h.update(headers or {})
    req = urllib.request.Request(url, headers=h)
    try:
        r = urllib.request.urlopen(req, timeout=TIMEOUT)
        status, final, hdrs = r.status, r.geturl(), r.headers
        body = r.read(max_bytes)
    except urllib.error.HTTPError as e:
        status, final, hdrs = e.code, e.geturl() or url, e.headers
        try:
            body = e.read(max_bytes)
        except Exception:
            body = b""
    enc = (hdrs.get("Content-Encoding") or "").lower() if hdrs else ""
    if enc == "gzip" or body[:2] == b"\x1f\x8b":
        try:
            body = gzip.decompress(body)
        except Exception:
            pass
    elif enc == "deflate":
        try:
            body = zlib.decompress(body)
        except Exception:
            try:
                body = zlib.decompress(body, -zlib.MAX_WBITS)
            except Exception:
                pass
    return status, final, body, hdrs


def decode(body, hdrs):
    cs = None
    ct = (hdrs.get("Content-Type") if hdrs else "") or ""
    m = re.search(r"charset=([\w-]+)", ct, re.I)
    if m:
        cs = m.group(1)
    else:
        m = re.search(rb'<meta[^>]+charset=["\']?([\w-]+)', body[:4000], re.I)
        if m:
            cs = m.group(1).decode()
    for c in [cs, "utf-8", "gb18030"]:
        if not c:
            continue
        try:
            return body.decode(c)
        except Exception:
            continue
    return body.decode("utf-8", "replace")


# ---------------------------------------------------------------- headless

HEADLESS_JS = r"""
const puppeteer = require(process.env.KB_PUPPETEER_DIR + '/node_modules/puppeteer-core');
const readline = require('readline');
(async () => {
  const browser = await puppeteer.launch({executablePath: process.env.KB_CHROME, headless: true,
    args: ['--no-sandbox', '--disable-gpu', '--lang=zh-CN,zh,en']});
  const rl = readline.createInterface({input: process.stdin});
  for await (const line of rl) {
    const {url, ua} = JSON.parse(line);
    const out = {status: 0, finalUrl: url, title: '', text: ''};
    let page;
    try {
      page = await browser.newPage();
      await page.setUserAgent(ua);
      await page.setRequestInterception(true);
      page.on('request', r => ['image', 'media', 'font'].includes(r.resourceType()) ? r.abort() : r.continue());
      const resp = await page.goto(url, {waitUntil: 'networkidle2', timeout: 25000}).catch(e => { out.navError = String(e); return null; });
      if (resp) out.status = resp.status();
      await new Promise(r => setTimeout(r, 1500));
      Object.assign(out, await page.evaluate(() => {
        const kill = ['img','picture','svg','video','audio','iframe','canvas','script','style','noscript','nav',
          'body > header','body > footer','footer','aside','form','button','[role=dialog]','[class*=cookie]','[id*=cookie]',
          '[class*=share]','[class*=related]','[class*=recommend]','[class*=qrcode]','[aria-hidden=true]'];
        for (const s of kill) document.querySelectorAll(s).forEach(e => e.remove());
        const root = document.querySelector('main') || document.querySelector('article') || document.body;
        root.querySelectorAll('h1,h2,h3,h4').forEach(h => { h.textContent = '\n## ' + h.textContent.trim() + '\n'; });
        root.querySelectorAll('li').forEach(li => { li.insertAdjacentText('afterbegin', '- '); });
        return {finalUrl: location.href, title: document.title, text: root.innerText};
      }));
    } catch (e) { out.error = String(e); }
    try { if (page) await page.close(); } catch (e) {}
    process.stdout.write(JSON.stringify(out) + '\n');
  }
  await browser.close();
})();
"""


class Headless:
    def __init__(self, enabled):
        self.enabled = enabled and os.path.isdir(os.path.join(PUP_DIR, "node_modules", "puppeteer-core")) \
            and os.path.exists(CHROME) and shutil.which("node")
        self.lock = threading.Lock()
        self.proc = None
        self.script = None
        self.used = Counter()

    def _start(self):
        if not self.script:
            fd, self.script = tempfile.mkstemp(prefix="kb-headless-", suffix=".js")
            with os.fdopen(fd, "w") as f:
                f.write(HEADLESS_JS)
        env = dict(os.environ, KB_PUPPETEER_DIR=PUP_DIR, KB_CHROME=CHROME)
        self.proc = subprocess.Popen(["node", self.script], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.DEVNULL, env=env, text=True, bufsize=1)

    def render(self, url):
        if not self.enabled:
            return None
        with self.lock:
            for _ in range(2):
                if not self.proc or self.proc.poll() is not None:
                    self._start()
                try:
                    self.proc.stdin.write(json.dumps({"url": url, "ua": UA}) + "\n")
                    self.proc.stdin.flush()
                    r, _, _ = select.select([self.proc.stdout], [], [], 60)
                    if r:
                        line = self.proc.stdout.readline()
                        if line:
                            self.used[urlparse(url).netloc] += 1
                            return json.loads(line)
                except Exception:
                    pass
                self.close(keep_script=True)
            return None

    def close(self, keep_script=False):
        if self.proc:
            try:
                self.proc.kill()
                self.proc.wait(5)
            except Exception:
                pass
            self.proc = None
        if not keep_script and self.script and os.path.exists(self.script):
            os.remove(self.script)
            self.script = None


# ---------------------------------------------------------------- HTML -> text

SKIP_TAGS = {"script", "style", "noscript", "svg", "img", "picture", "figure", "video", "audio", "iframe",
             "canvas", "nav", "footer", "form", "button", "select", "textarea", "template", "object", "embed",
             "map", "aside", "head"}
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track",
        "wbr"}
BLOCK = {"p", "div", "section", "article", "main", "ul", "ol", "table", "tbody", "thead", "blockquote",
         "pre", "dl", "dt", "dd", "header", "center"}
JUNK_ATTR = re.compile(r"cookie|share|social|related|recommend|qrcode|qr-code|advert|\bads?\b|banner|breadcrumb|"
                       r"comment|footer|navbar|sidebar|modal|popup|subscribe", re.I)


class Html2Text(HTMLParser):
    """Small readability-ish converter producing markdown-like text.

    root_id: only capture inside the element with that id.
    only_main: only capture inside <main>/<article>.
    """

    def __init__(self, root_id=None, only_main=False):
        super().__init__(convert_charrefs=True)
        self.out = []
        self.stack = []  # (tag, skip, capture_root)
        self.skip = 0
        self.root_id = root_id
        self.only_main = only_main
        self.inside = 0 if (root_id or only_main) else 1

    def handle_starttag(self, tag, attrs):
        if tag in VOID:
            if tag == "br" and self.inside and not self.skip:
                self.out.append("\n")
            return
        a = dict(attrs)
        junk = tag in SKIP_TAGS or bool(JUNK_ATTR.search((a.get("class") or "") + " " + (a.get("id") or "")))
        is_root = (self.root_id and a.get("id") == self.root_id) or (self.only_main and tag in ("main", "article"))
        if junk and is_root:
            junk = False
        if a.get("style") and re.search(r"display\s*:\s*none", a["style"]) and not is_root:
            junk = True
        self.stack.append((tag, junk, bool(is_root)))
        if junk:
            self.skip += 1
        if is_root:
            self.inside += 1
        if not self.inside or self.skip:
            return
        if re.fullmatch(r"h[1-6]", tag):
            self.out.append("\n\n## ")
        elif tag == "li":
            self.out.append("\n- ")
        elif tag == "tr":
            self.out.append("\n")
        elif tag in ("td", "th"):
            self.out.append(" | ")
        elif tag in BLOCK:
            self.out.append("\n\n")

    def handle_endtag(self, tag):
        if tag in VOID or not any(t == tag for t, _, _ in self.stack):
            return
        while self.stack:
            t, junk, root = self.stack.pop()
            if junk:
                self.skip -= 1
            if root:
                self.inside -= 1
            if self.inside and not self.skip and (re.fullmatch(r"h[1-6]", t) or t in BLOCK):
                self.out.append("\n\n")
            if t == tag:
                break

    def handle_data(self, data):
        if self.inside and not self.skip:
            self.out.append(data)

    def text(self):
        return "".join(self.out)


def html_to_md(fragment, root_id=None, only_main=False):
    p = Html2Text(root_id=root_id, only_main=only_main)
    try:
        p.feed(fragment)
        p.close()
    except Exception:
        pass
    return p.text()


def clean_md(md):
    md = md.replace("\r", "").replace("\u00a0", " ").replace("\u200b", "").replace("\ufeff", "")
    md = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", md)                    # images
    md = re.sub(r"\[([^\]]*)\]\((?:[^()]|\([^)]*\))*\)", r"\1", md)  # links -> text
    md = re.sub(r"<[^>]+>", "", md)
    lines = []
    for ln in md.split("\n"):
        s = ln.strip()
        if "{{" in s or "}}" in s:
            continue
        if re.fullmatch(r"\|?[\s:|-]+\|?", s) and "-" in s:  # table separator
            continue
        if s.startswith("|") or s.count(" | ") >= 1:
            cells = [c.strip() for c in s.strip("|").split("|")]
            s = " | ".join(c for c in cells if c)
        s = re.sub(r"[ \t]+", " ", s)
        lines.append(s)
    return "\n".join(lines)


def md_to_sections(md):
    md = clean_md(md)
    sections, head, buf = [], None, []

    def flush():
        txt = "\n".join(buf).strip()
        txt = re.sub(r"\n{3,}", "\n\n", txt)
        if txt or head:
            sections.append({"heading": head or "", "text": txt})

    for ln in md.split("\n"):
        s = ln.strip()
        m = re.match(r"^#{1,6}\s*(.+?)\s*#*$", s)
        bold = re.fullmatch(r"\*\*([^*]{2,40})\*\*[:：]?", s)
        if m or bold:
            h = (m or bold).group(1).strip().strip("*").strip()
            if h:
                flush()
                head, buf = h, []
                continue
        s = re.sub(r"\*\*|__|(?<!\w)\*(?!\s)|`", "", s)
        if s or (buf and buf[-1] != ""):
            buf.append(s)
    flush()
    return [s for s in sections if s["text"]]


# ---------------------------------------------------------------- section helpers

def canon_heading(h):
    hs = h.strip().strip(":：").strip()
    hs = re.sub(r"^[\d一二三四五六七八九十]+[、.．)）]\s*|^[（(][\d一二三四五六七八九十]+[)）]\s*", "", hs)
    if not hs:
        return h
    cjk = len(re.findall(r"[\u4e00-\u9fff]", hs))
    if (cjk and len(hs) > 12) or (not cjk and len(hs) > 32):
        return h
    for name, rx in CANON_RE:
        if rx.search(hs):
            return name
    return h


def normalize_sections(sections, first_default="活动介绍/About"):
    out = []
    for i, s in enumerate(sections):
        h = s["heading"] or (first_default if i == 0 else "")
        h = canon_heading(h) if h else h
        if not h and out:
            out[-1]["text"] += "\n\n" + s["text"]
            continue
        h = h or first_default
        if out and out[-1]["heading"] == h:
            out[-1]["text"] += "\n\n" + s["text"]
        else:
            out.append({"heading": h, "text": s["text"]})
    return out


def scrub_pii(text):
    def email(m):
        e = m.group(0)
        return "[邮箱已隐去]" if FREE_MAIL.search(e) else e
    text = EMAIL_RE.sub(email, text)
    text = CN_MOBILE.sub("[电话已隐去]", text)
    text = HK_MOBILE.sub("[电话已隐去]", text)
    text = WECHAT_ID.sub(lambda m: m.group(1) + "[微信号已隐去]", text)
    return text


IMAGE_URL = re.compile(r"(?:https?:)?//\S+?\.(?:png|jpe?g|webp|gif|svg|avif)(?:\?\S*)?", re.I)


def filter_lines(text):
    out, seen = [], set()
    for ln in text.split("\n"):
        # text only: drop image URLs (e.g. Meetup photo links inside descriptions)
        s = IMAGE_URL.sub("", ln).strip()
        if s and len(s) < 120 and LINE_STRONG.search(s) and not s.startswith(GEN_PREFIX):
            continue
        if s and len(s) < 40 and LINE_WEAK.match(s.lstrip("- ").strip()):
            continue
        if re.fullmatch(r"[-–—_=·•|*#~\s]+", s):
            continue
        key = s.lower()
        if s and len(s) > 30 and key in seen:   # repeated paragraph within a page
            continue
        seen.add(key)
        out.append(s)
    txt = "\n".join(out)
    return re.sub(r"\n{3,}", "\n\n", txt).strip()


def finalize_sections(sections):
    out = []
    for s in sections:
        if DROP_SECTION.search(s["heading"]) and s["heading"] not in PRIORITY:
            continue
        t = filter_lines(scrub_pii(s["text"]))
        h = scrub_pii(s["heading"]).strip()[:200]
        if t:
            out.append({"heading": h, "text": t})
    return out


def text_len(sections):
    return sum(len(s["heading"]) + len(s["text"]) for s in sections)


def meaningful(sections):
    return len(re.sub(r"\s", "", "".join(s["text"] for s in sections)))


def truncate(sections, limit=MAX_CHARS):
    if text_len(sections) <= limit:
        return sections, False
    secs = [dict(s) for s in sections]
    order = sorted(range(len(secs)), key=lambda i: (-PRIORITY.get(secs[i]["heading"], 3), -i))
    for i in order:
        over = text_len(secs) - limit
        if over <= 0:
            break
        keep = len(secs[i]["text"]) - over - 2
        if PRIORITY.get(secs[i]["heading"], 3) <= 1:
            keep = max(keep, 0)
        if keep < 200:
            secs[i]["text"] = ""
        else:
            secs[i]["text"] = secs[i]["text"][:keep].rstrip() + "…"
    secs = [s for s in secs if s["text"]]
    while text_len(secs) > limit and secs:  # still over: trim last section
        s = secs[-1]
        over = text_len(secs) - limit
        if len(s["text"]) - over > 200:
            s["text"] = s["text"][:len(s["text"]) - over - 1] + "…"
        else:
            secs.pop()
    return secs, True


def detect_lang(text):
    t = re.sub(r"\s", "", text)[:5000]
    if not t:
        return None
    kana = len(re.findall(r"[\u3040-\u30ff]", t))
    hangul = len(re.findall(r"[\uac00-\ud7af]", t))
    cjk = len(re.findall(r"[\u4e00-\u9fff]", t))
    latin = len(re.findall(r"[A-Za-z]", t))
    cyr = len(re.findall(r"[\u0400-\u04ff]", t))
    if kana > 20 and kana > cjk * 0.2:
        return "ja"
    if hangul > 20:
        return "ko"
    if cyr > latin and cyr > 20:
        return "ru"
    if cjk * 3 >= latin * 0.6 and cjk > 10:
        return "zh"
    if latin:
        return "en"
    return None


# ---------------------------------------------------------------- extractors

def jload(s):
    try:
        return json.loads(s)
    except Exception:
        return None


def next_data(html):
    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', html, re.S)
    return jload(m.group(1)) if m else None


def ld_events(html):
    out = []
    for m in re.findall(r'<script[^>]*type=["\']application/ld\+json["\'][^>]*>(.*?)</script>', html, re.S | re.I):
        j = jload(m.strip())
        if j is None:
            continue
        stack = j if isinstance(j, list) else [j]
        while stack:
            x = stack.pop(0)
            if isinstance(x, list):
                stack.extend(x)
                continue
            if not isinstance(x, dict):
                continue
            if "@graph" in x:
                stack.extend(x["@graph"] if isinstance(x["@graph"], list) else [x["@graph"]])
            t = x.get("@type")
            ts = t if isinstance(t, list) else [t]
            if any(isinstance(tt, str) and (tt.endswith("Event") or tt in ("Hackathon",)) for tt in ts):
                out.append(x)
    return out


def meta(html, prop):
    m = re.search(r'<meta[^>]+(?:property|name)=["\']%s["\'][^>]*content=["\']([^"\']*)' % re.escape(prop), html, re.I) \
        or re.search(r'<meta[^>]+content=["\']([^"\']*)["\'][^>]*(?:property|name)=["\']%s["\']' % re.escape(prop), html, re.I)
    return htmlmod.unescape(m.group(1)).strip() if m else ""


def page_title(html):
    t = meta(html, "og:title")
    if not t:
        m = re.search(r"<title[^>]*>(.*?)</title>", html, re.S | re.I)
        t = htmlmod.unescape(re.sub(r"\s+", " ", m.group(1))).strip() if m else ""
    return t


def fmt_addr(loc):
    if isinstance(loc, list):
        return "; ".join(filter(None, (fmt_addr(x) for x in loc)))
    if isinstance(loc, str):
        return loc
    if not isinstance(loc, dict):
        return ""
    parts = [loc.get("name")]
    a = loc.get("address")
    if isinstance(a, dict):
        parts += [a.get("streetAddress"), a.get("addressLocality"), a.get("addressRegion"), a.get("addressCountry")
                  if isinstance(a.get("addressCountry"), str) else None]
    elif isinstance(a, str):
        parts.append(a)
    if loc.get("@type") == "VirtualLocation":
        parts.append("Online")
    seen, out = set(), []
    for p in parts:
        if p and isinstance(p, str) and p.strip() and p.strip() not in seen:
            seen.add(p.strip())
            out.append(p.strip())
    return ", ".join(out)


def fmt_offers(off):
    offs = off if isinstance(off, list) else [off]
    out = []
    for o in offs:
        if not isinstance(o, dict):
            continue
        cur = o.get("priceCurrency") or ""
        lo, hi = o.get("lowPrice"), o.get("highPrice")
        if lo is not None or hi is not None:
            try:
                lo_f, hi_f = float(lo or 0), float(hi if hi is not None else lo or 0)
            except (TypeError, ValueError):
                lo_f = hi_f = None
            if lo_f == 0 and hi_f == 0:
                p = "免费 Free"
            elif lo_f is not None and lo_f == hi_f:
                p = f"{cur} {lo_f:g}"
            elif lo_f is not None:
                p = f"{cur} {lo_f:g}–{hi_f:g}"
            else:
                p = f"{cur} {lo}–{hi}"
            out.append(f"{o.get('name') or ''} {p}".strip())
        elif o.get("price") is not None:
            p = o.get("price")
            out.append(f"{o.get('name') or ''} {'免费 Free' if str(p) in ('0', '0.0', '0.00') else (cur + ' ' + str(p))}".strip())
        av = o.get("availability")
        if isinstance(av, str) and av:
            out[-1:] = [(out[-1] + " · " if out else "") + av.rsplit("/", 1)[-1]]
    return "; ".join(dict.fromkeys(x for x in out if x))


def ld_sections(ev):
    secs = []
    sd, ed = ev.get("startDate"), ev.get("endDate")
    if sd:
        secs.append({"heading": "时间/Date & time", "text": f"时间 Time: {sd}" + (f" – {ed}" if ed else "")})
    loc = fmt_addr(ev.get("location"))
    if loc:
        secs.append({"heading": "地点/Venue", "text": f"地址 Address: {loc}"})
    off = fmt_offers(ev.get("offers"))
    if off:
        secs.append({"heading": "费用与报名/Tickets & registration", "text": f"费用 Price: {off}"})
    org = ev.get("organizer")
    orgs = org if isinstance(org, list) else [org]
    names = [o.get("name") if isinstance(o, dict) else o for o in orgs if o]
    names = [n for n in names if isinstance(n, str) and n.strip()]
    if names:
        secs.append({"heading": "主办方/Organizer", "text": "主办 Organizer: " + "; ".join(dict.fromkeys(names))})
    return secs


def ld_description(ev):
    d = ev.get("description") or ""
    if not isinstance(d, str):
        return ""
    if "<" in d and ">" in d:
        d = html_to_md(d)
    return htmlmod.unescape(d).strip()


def merge_structured(body, structured):
    """Body sections first; add structured sections whose heading is missing."""
    have = {s["heading"] for s in body}
    out = list(body)
    for s in structured:
        if s["heading"] in have:
            for b in out:
                if b["heading"] == s["heading"] and s["text"] not in b["text"]:
                    b["text"] = s["text"] + "\n" + b["text"]
                    break
        else:
            out.append(s)
            have.add(s["heading"])
    return out


def readability(html, url):
    """trafilatura if available, else stdlib parser."""
    md = ""
    if trafilatura is not None:
        try:
            md = trafilatura.extract(html, url=url, include_tables=True, include_images=False,
                                     include_comments=False, include_links=False, favor_recall=True,
                                     output_format="markdown") or ""
        except Exception:
            md = ""
    name = "trafilatura" if md else "stdlib"
    if not md:
        md = html_to_md(html, only_main=bool(re.search(r"<(main|article)\b", html, re.I)))
        if len(re.sub(r"\s", "", md)) < MIN_TEXT:
            md = html_to_md(html)
    return md_to_sections(md), name


def ex_generic(html, url):
    evs = ld_events(html)
    body, name = readability(html, url)
    body = normalize_sections(body)
    extractor = name
    if evs:
        ev = evs[0]
        desc = ld_description(ev)
        if len(desc) > meaningful(body):
            body = normalize_sections(md_to_sections(desc))
        body = merge_structured(body, ld_sections(ev))
        extractor = "jsonld+" + name
        title = ev.get("name") or page_title(html)
    else:
        title = page_title(html)
    return {"title": title, "sections": body, "extractor": extractor}


def prosemirror_md(node, depth=0):
    if isinstance(node, list):
        return "".join(prosemirror_md(n, depth) for n in node)
    if not isinstance(node, dict):
        return ""
    t = node.get("type")
    kids = node.get("content") or []
    if t == "text":
        return node.get("text", "")
    if t in ("image", "video", "embed", "iframe"):
        return ""
    if t == "hard_break":
        return "\n"
    if t == "heading":
        return "\n\n## " + prosemirror_md(kids, depth).strip() + "\n\n"
    if t in ("bullet_list", "ordered_list"):
        return "\n" + prosemirror_md(kids, depth + 1) + "\n"
    if t == "list_item":
        return "\n" + "  " * max(depth - 1, 0) + "- " + prosemirror_md(kids, depth).strip()
    if t in ("paragraph", "blockquote", "code_block"):
        return "\n" + prosemirror_md(kids, depth) + "\n"
    if t == "horizontal_rule":
        return "\n\n"
    return prosemirror_md(kids, depth)


def fmt_dt(iso, tz):
    try:
        from zoneinfo import ZoneInfo
        d = datetime.fromisoformat(iso.replace("Z", "+00:00"))
        if tz:
            d = d.astimezone(ZoneInfo(tz))
        return d.strftime("%Y-%m-%d %H:%M")
    except Exception:
        return iso


def ex_luma(html, url):
    nd = next_data(html)
    try:
        init = nd["props"]["pageProps"]["initialData"]
    except Exception:
        init = None
    if not init or init.get("kind") != "event" or not isinstance(init.get("data"), dict):
        if init is None and nd is not None and "404" in json.dumps(nd.get("page", "")):
            return {"title": "", "sections": [], "extractor": "luma", "status": "removed"}
        return None
    d = init["data"]
    ev = d.get("event") or {}
    tz = ev.get("timezone")
    secs = []
    if ev.get("start_at"):
        t = fmt_dt(ev["start_at"], tz) + (" – " + fmt_dt(ev["end_at"], tz) if ev.get("end_at") else "")
        secs.append({"heading": "时间/Date & time", "text": f"时间 Time: {t}" + (f" ({tz})" if tz else "")})
    body = prosemirror_md(d.get("description_mirror") or {})
    if not body.strip():
        ld = ld_events(html)
        body = ld_description(ld[0]) if ld else ""
    main = normalize_sections(md_to_sections(body)) if body.strip() else []
    for s in d.get("sessions") or []:
        if isinstance(s, dict) and s.get("name"):
            main.append({"heading": "议程/Agenda", "text": f"- {fmt_dt(s.get('start_at', ''), tz)} {s['name']}"})
    geo = ev.get("geo_address_info")
    if isinstance(geo, str):
        geo = jload(geo)
    loc = ""
    if isinstance(geo, dict):
        loc = geo.get("full_address") or ", ".join(filter(None, [geo.get("address"), geo.get("city_state")]))
        if not loc and geo.get("mode") == "obfuscated":
            loc = (geo.get("city_state") or "") + "（报名后可见完整地址 / address shown after registration）"
    if ev.get("location_type") == "online" and not loc:
        loc = "Online"
    struct = []
    if loc:
        struct.append({"heading": "地点/Venue", "text": f"地址 Address: {loc}"})
    ti = d.get("ticket_info") or {}
    price = []
    if ti.get("is_free"):
        price.append("免费 Free")
    elif ti.get("price"):
        p = ti["price"]
        cents = p.get("cents") if isinstance(p, dict) else None
        cur = (p.get("currency") or "").upper() if isinstance(p, dict) else ""
        if cents is not None:
            price.append(f"{cur} {cents / 100:g}" + (f"–{ti['max_price']['cents'] / 100:g}" if isinstance(ti.get('max_price'), dict) and ti['max_price'].get('cents') else ""))
    for tt in d.get("ticket_types") or []:
        if isinstance(tt, dict) and tt.get("name") and not tt.get("is_hidden"):
            c = tt.get("cents")
            price.append(f"{tt['name']}: " + ("免费 Free" if not c else f"{(tt.get('currency') or '').upper()} {c / 100:g}"))
    if ti.get("require_approval"):
        price.append("需主办方审核 Approval required")
    if d.get("sold_out") or ti.get("is_sold_out"):
        price.append("已售罄 Sold out")
    if price:
        struct.append({"heading": "费用与报名/Tickets & registration", "text": "费用 Price: " + "; ".join(dict.fromkeys(price))})
    hosts = [h.get("name") for h in d.get("hosts") or [] if isinstance(h, dict) and h.get("name")]
    cal = (d.get("calendar") or {}).get("name")
    org = []
    if cal and cal.lower() != "personal":
        org.append(f"日历 Calendar: {cal}")
    if hosts:
        org.append("主办 Organizer: " + ", ".join(hosts))
    if org:
        struct.append({"heading": "主办方/Organizer", "text": "\n".join(org)})
    return {"title": ev.get("name") or page_title(html), "sections": secs + merge_structured(main, struct),
            "extractor": "luma:__NEXT_DATA__"}


def ex_eventbrite(html, url):
    nd = next_data(html)
    ctx = None
    try:
        ctx = nd["props"]["pageProps"]["context"]
    except Exception:
        pass
    evs = ld_events(html)
    if not ctx and not evs:
        return None
    ev = evs[0] if evs else {}
    body_md = ""
    if ctx:
        for m in (ctx.get("structuredContent") or {}).get("modules") or []:
            if isinstance(m, dict) and m.get("type") == "text" and m.get("text"):
                body_md += "\n\n" + html_to_md(m["text"])
    summary = ((ctx or {}).get("basicInfo") or {}).get("summary") or ""
    if not body_md.strip():
        body_md = ld_description(ev)
    elif summary and summary not in body_md:
        body_md = summary + "\n\n" + body_md
    main = normalize_sections(md_to_sections(body_md)) if body_md.strip() else []
    widgets = ((ctx or {}).get("structuredContent") or {}).get("widgets") or {}
    agenda = widgets.get("agenda")
    if agenda:
        lines = []

        def walk(o):
            if isinstance(o, dict):
                st = o.get("startTime") or o.get("start_time") or ""
                ti = o.get("title") or o.get("name")
                if isinstance(ti, str) and ti.strip():
                    lines.append(f"- {st} {ti}".replace("-  ", "- "))
                    ds = o.get("description")
                    if isinstance(ds, str) and ds.strip():
                        lines.append("  " + html_to_md(ds).strip())
                for v in o.values():
                    if isinstance(v, (dict, list)):
                        walk(v)
            elif isinstance(o, list):
                for v in o:
                    walk(v)
        walk(agenda)
        if lines:
            main.append({"heading": "议程/Agenda", "text": "\n".join(lines)})
    faqs = widgets.get("faqs") or []
    fq = []
    for f in faqs:
        if isinstance(f, dict):
            q, a = f.get("question") or f.get("title"), f.get("answer") or f.get("text") or ""
            if q:
                fq.append(f"Q: {q}\nA: {html_to_md(a).strip() if isinstance(a, str) else ''}")
    if fq:
        main.append({"heading": "注意事项/Notes", "text": "\n\n".join(fq)})
    struct = ld_sections(ev)
    gk = (ctx or {}).get("goodToKnow") or {}
    rp = gk.get("refundPolicy") or {}
    hl = gk.get("highlights") or {}
    notes = []
    if rp.get("policyType"):
        notes.append("退款 Refund: " + str(rp["policyType"]).replace("_", " "))
    if hl.get("ageRestriction"):
        notes.append(f"Age: {hl['ageRestriction']}")
    if hl.get("durationInMinutes"):
        notes.append(f"Duration: {hl['durationInMinutes']} min")
    if notes:
        struct.append({"heading": "注意事项/Notes", "text": "\n".join(notes)})
    if (ctx or {}).get("salesStatus", {}).get("salesStatus") if isinstance((ctx or {}).get("salesStatus"), dict) else False:
        ss = ctx["salesStatus"]["salesStatus"]
        if ss and ss != "on_sale":
            struct.append({"heading": "费用与报名/Tickets & registration", "text": f"状态 Status: {ss}"})
    title = ((ctx or {}).get("basicInfo") or {}).get("name") or ev.get("name") or page_title(html)
    return {"title": title, "sections": merge_structured(main, struct), "extractor": "eventbrite:next+ld"}


def ex_meetup(html, url):
    nd = next_data(html)
    try:
        e = nd["props"]["pageProps"]["event"]
    except Exception:
        e = None
    if not isinstance(e, dict):
        evs = ld_events(html)
        if not evs:
            return None
        g = ex_generic(html, url)
        g["extractor"] = "meetup:ld"
        return g
    secs = []
    if e.get("dateTime"):
        secs.append({"heading": "时间/Date & time", "text": f"时间 Time: {e['dateTime']}" + (f" – {e['endTime']}" if e.get("endTime") else "")})
    main = normalize_sections(md_to_sections(e.get("description") or ""))
    struct = []
    v = e.get("venue") or {}
    if e.get("eventType") == "ONLINE":
        struct.append({"heading": "地点/Venue", "text": "地址 Address: Online"})
    elif isinstance(v, dict) and (v.get("name") or v.get("address")):
        a = ", ".join(dict.fromkeys(x for x in [v.get("name"), v.get("address"), v.get("city"),
                                               (v.get("country") or "").upper()] if x))
        struct.append({"heading": "地点/Venue", "text": f"地址 Address: {a}"})
    if e.get("howToFindUs"):
        struct.append({"heading": "地点/Venue", "text": str(e["howToFindUs"])})
    fs = e.get("feeSettings")
    if isinstance(fs, dict) and fs.get("amount"):
        struct.append({"heading": "费用与报名/Tickets & registration", "text": f"费用 Price: {fs.get('currency', '')} {fs['amount']}"})
    else:
        struct.append({"heading": "费用与报名/Tickets & registration", "text": "费用 Price: 免费 Free (Meetup RSVP)"})
    g = e.get("group") or {}
    if g.get("name"):
        struct.append({"heading": "主办方/Organizer", "text": f"主办 Organizer: {g['name']}"})
    if e.get("status") and e["status"] != "ACTIVE":
        struct.append({"heading": "注意事项/Notes", "text": f"状态 Status: {e['status']}"})
    return {"title": e.get("title") or page_title(html), "sections": secs + merge_structured(main, struct),
            "extractor": "meetup:__NEXT_DATA__"}


def ex_huodongxing(html, url):
    m = re.search(r"<script type=['\"]x-template['\"] id=['\"]tpContent['\"]>(.*?)</script>", html, re.S)
    if not m:
        return None
    frag = m.group(1)
    sub = re.search(r"<script type=['\"]x-template['\"] id=['\"]tpSubContent['\"]>(.*?)</script>", html, re.S)
    if sub:
        frag += "\n" + sub.group(1)
    main = normalize_sections(md_to_sections(html_to_md(frag)))
    secs = []
    t = re.search(r"ativityTimeEn\s*=\s*[\"`]([^\"`]+)", html)
    if t:
        # the page labels local (Beijing) time as "GMT"
        parts = []
        for p in t.group(1).split("～"):
            try:
                parts.append(datetime.strptime(p.strip().replace(" GMT", ""), "%a, %d %b %Y %H:%M:%S").strftime("%Y-%m-%d %H:%M"))
            except ValueError:
                parts.append(p.strip())
        secs.append({"heading": "时间/Date & time", "text": "时间 Time: " + " – ".join(parts) + " (UTC+8)"})
    struct = []
    a = re.search(r"var addressContent\s*=\s*`([^`]*)`", html)
    if a and a.group(1).strip():
        struct.append({"heading": "地点/Venue", "text": f"地址 Address: {htmlmod.unescape(a.group(1)).strip()}"})
    o = re.search(r"text1-1\",\s*\{value:\s*`([^`]+)`", html) or \
        re.search(r"org-userLogo\"[^>]*:user-name='`([^`]+)`'", html)
    if o:
        struct.append({"heading": "主办方/Organizer", "text": f"主办 Organizer: {htmlmod.unescape(o.group(1)).strip()}"})
    title = meta(html, "og:title") or page_title(html)
    return {"title": title, "sections": secs + merge_structured(main, struct), "extractor": "huodongxing:tpContent"}


def ex_wechat(html, url):
    if 'id="js_content"' not in html:
        return None
    main = normalize_sections(md_to_sections(html_to_md(html, root_id="js_content")))
    title = meta(html, "og:title") or page_title(html)
    acct = re.search(r'id="js_name"[^>]*>\s*([^<]+?)\s*<', html)
    if acct:
        main.append({"heading": "主办方/Organizer", "text": f"公众号 Account: {acct.group(1).strip()}"})
    return {"title": title, "sections": main, "extractor": "wechat:#js_content"}


SITE_EXTRACTORS = [
    (("luma.com", "lu.ma"), ex_luma),
    (("eventbrite.",), ex_eventbrite),
    (("meetup.com",), ex_meetup),
    (("huodongxing.com",), ex_huodongxing),
    (("mp.weixin.qq.com",), ex_wechat),
]


def host_match(host, pats):
    host = host.lower()
    for p in pats:
        if p.endswith("."):
            if p in host:
                return True
        elif host == p or host.endswith("." + p):
            return True
    return False


def extract(html, url):
    host = urlparse(url).netloc
    for pats, fn in SITE_EXTRACTORS:
        if host_match(host, pats):
            try:
                r = fn(html, url)
            except Exception as e:
                log("extractor error", fn.__name__, url, e)
                r = None
            if r is not None and (r.get("status") or meaningful(r["sections"]) >= 20):
                return r
    return ex_generic(html, url)


# ---------------------------------------------------------------- per item

def classify(html_text, title, final_url, sections, http_status):
    """Return (status, reason) for non-ok pages, else None."""
    body = " ".join(s["text"] for s in sections)
    n = meaningful(sections)
    probe = (title or "") + " " + body[:1500]
    fu = final_url.lower()
    if re.search(r"/(login|signin|sign-in|passport|account/login)\b|[?&](redirect|return|next)_?(url|to)?=", fu) and n < 600:
        return "login_required", "redirected to login"
    if n < 600 and CAPTCHA_PAT.search(probe):
        return "http_error", "captcha/rate-limit page"
    if n < 400 and LOGIN_PAT.search(probe):
        return "login_required", "login wall"
    if n < 400 and REMOVED_PAT.search(probe):
        return "removed", "page says removed/ended/not found"
    if REMOVED_PAT.search(title or "") and n < 1500:
        return "removed", "title says removed/not found"
    return None


def prev_valid(prev):
    """An earlier ok record that today's quality filters would reject (e.g. a saved rate-limit page)."""
    if not prev or prev.get("status") != "ok":
        return bool(prev)
    if prev.get("duplicate_of"):
        return True
    return classify("", prev.get("title"), prev.get("final_url") or "", prev.get("sections") or [], None) is None


def build_record(dataset, key, url):
    return {"key": key, "dataset": dataset, "source_url": url, "final_url": url, "fetched_at": now_iso(),
            "http_status": None, "status": "empty", "lang": None, "title": "", "sections": [], "text_chars": 0,
            "content_hash": None, "extractor": None}


def content_hash(title, sections):
    norm = re.sub(r"\s+", " ", (title or "") + "\n" + "\n".join(s["heading"] + "\n" + s["text"] for s in sections)).strip()
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()


def fetch_item(dataset, key, url, gate, headless, force, prev):
    rec = build_record(dataset, key, url)
    host = urlparse(url).netloc
    if not gate.allowed(url):
        rec.update(status="blocked_by_robots", reason="robots.txt disallows this path")
        return rec
    headers = {}
    if prev and not force and prev.get("source_url") == url and prev.get("status") == "ok":
        if prev.get("etag"):
            headers["If-None-Match"] = prev["etag"]
        if prev.get("last_modified"):
            headers["If-Modified-Since"] = prev["last_modified"]
    resp, err = None, None
    for attempt in range(2):
        gate.wait(host)
        try:
            resp = http_get(url, headers)
            err = None
        except (socket.timeout, TimeoutError) as e:
            err = ("timeout", str(e))
        except urllib.error.URLError as e:
            err = ("timeout" if isinstance(e.reason, socket.timeout) else "http_error", str(e.reason))
        except Exception as e:  # connection reset etc.
            err = ("http_error", f"{type(e).__name__}: {e}")
        finally:
            gate.done(host)
        if resp:
            break
    if not resp:
        rec.update(status=err[0], reason=err[1][:200])
        return rec
    status, final, body, hdrs = resp
    rec["http_status"] = status
    rec["final_url"] = final
    fp = urlparse(final)
    if re.match(r"(verify|captcha|challenge)\.", fp.netloc) or re.search(r"/(gt3|captcha|challenge)\b", fp.path):
        rec.update(status="http_error", reason=f"HTTP {status} anti-bot verification ({fp.netloc}{fp.path})",
                   blocked=True)
        return rec
    if status == 304 and prev:
        for k in ("lang", "title", "sections", "text_chars", "content_hash", "extractor", "etag", "last_modified",
                  "content_changed_at", "shared_with", "duplicate_of"):
            if k in prev:
                rec[k] = prev[k]
        rec["status"] = "ok"
        rec["http_status"] = 304
        return rec
    ctype = (hdrs.get("Content-Type") or "").lower() if hdrs else ""
    html = decode(body, hdrs) if body else ""
    if status in (404, 410):
        rec.update(status="removed", reason=f"HTTP {status}")
        return rec
    if ctype and "html" not in ctype and "xml" not in ctype and not html.lstrip()[:200].lower().startswith(("<!doctype", "<html")):
        rec.update(status="empty", reason=f"non-HTML content ({ctype.split(';')[0]})")
        return rec
    if status >= 400:
        reason = f"HTTP {status}"
        if CAPTCHA_PAT.search(html[:20000]):
            reason += " (captcha/anti-bot)"
        if status in (403, 429):
            rec["blocked"] = True
        # some SPAs return 4xx/5xx to bots; let headless try
        if headless.enabled and host_match(host, JS_HEAVY):
            hr = headless.render(url)
            if hr and hr.get("text") and hr.get("status", 0) < 400:
                return finish_headless(rec, hr)
        rec.update(status="http_error", reason=reason)
        return rec
    r = extract(html, final)
    if r.get("status"):
        rec.update(status=r["status"], extractor=r["extractor"], reason="extractor: not an event page")
        return rec
    sections = finalize_sections(r["sections"])
    spa = bool(re.search(r'<div id="(root|app|__next|__nuxt)"[^>]*>\s*</div>', html))
    n = meaningful(sections)
    site_specific = ":" in (r.get("extractor") or "")
    # Site-specific extractors read the platform's own event data, so a short result there is the real
    # (often poster-only) description; rendering would only add page chrome. Generic results on JS-heavy
    # domains are often just the server-rendered shell, so render those unless they are already long.
    want = headless.enabled and (host_match(host, JS_HEAVY) or spa) and (
        n < 50 if site_specific else n < (800 if host_match(host, JS_HEAVY) else MIN_TEXT))
    if want:
        hr = headless.render(final)
        if hr and hr.get("text"):
            evs = ld_events(html)
            hrec = finish_headless(dict(rec), hr, ld_struct=ld_sections(evs[0]) if evs else [])
            hn = meaningful(hrec["sections"])
            if (hrec["status"] == "ok" and hn > max(n * 1.5, n + 200)) or (hrec["status"] != "ok" and n < 50):
                return hrec
    rec["etag"] = hdrs.get("ETag") if hdrs else None
    rec["last_modified"] = hdrs.get("Last-Modified") if hdrs else None
    return finish(rec, r.get("title") or "", sections, r["extractor"], html)


def finish_headless(rec, hr, ld_struct=None):
    secs = normalize_sections(md_to_sections(hr.get("text") or ""))
    if ld_struct:
        secs = merge_structured(secs, ld_struct)
    secs = finalize_sections(secs)
    rec["final_url"] = hr.get("finalUrl") or rec["final_url"]
    if hr.get("status"):
        rec["http_status"] = hr["status"]
    title = re.sub(r"\s*[|·-]\s*(DoraHacks|Devpost|Zindi|HeroX|Luma|Hackathon \| DoraHacks)\s*$", "", hr.get("title") or "", flags=re.I)
    return finish(rec, title, secs, "headless-chrome", "")


def finish(rec, title, sections, extractor, html):
    title = scrub_pii(re.sub(r"\s+", " ", htmlmod.unescape(title or ""))).strip()[:300]
    rec["extractor"] = extractor
    bad = classify(html, title, rec["final_url"], sections, rec["http_status"])
    if bad:
        rec.update(status=bad[0], reason=bad[1], title=title)
        if bad[1].startswith("captcha"):
            rec["blocked"] = True
        return rec
    if meaningful(sections) < (20 if ":" in (extractor or "") else 50):
        rec.update(status="empty", reason="no meaningful text extracted", title=title)
        return rec
    sections, cut = truncate(sections)
    rec["title"] = title
    rec["sections"] = sections
    rec["text_chars"] = text_len(sections)
    rec["lang"] = detect_lang(title + " " + " ".join(s["text"] for s in sections))
    rec["content_hash"] = content_hash(title, sections)
    rec["status"] = "ok"
    if cut:
        rec["truncated"] = True
    return rec


# ---------------------------------------------------------------- post passes

def boilerplate_pass(records):
    """Strip lines repeated across many pages of the same domain (generic extractors only)."""
    by_dom = defaultdict(list)
    for r in records:
        if r["status"] == "ok" and r.get("sections") and r.get("extractor") and \
                (r["extractor"].startswith(("trafilatura", "stdlib", "headless", "jsonld"))):
            by_dom[urlparse(r["final_url"]).netloc].append(r)
    changed = []
    for dom, rs in by_dom.items():
        if len(rs) < 5:
            continue
        cnt = Counter()
        for r in rs:
            cnt.update({ln.strip().lower() for s in r["sections"] for ln in s["text"].split("\n") if ln.strip()})
        thr = max(5, int(len(rs) * 0.5))
        bp = {ln for ln, c in cnt.items() if c >= thr and len(ln) < 200 and not ln.startswith(tuple(p.lower() for p in GEN_PREFIX))}
        if not bp:
            continue
        for r in rs:
            new = []
            for s in r["sections"]:
                t = "\n".join(ln for ln in s["text"].split("\n") if ln.strip().lower() not in bp)
                t = re.sub(r"\n{3,}", "\n\n", t).strip()
                if t:
                    new.append({"heading": s["heading"], "text": t})
            if new != r["sections"]:
                r["sections"] = new
                r["text_chars"] = text_len(new)
                r["content_hash"] = content_hash(r["title"], new)
                if meaningful(new) < 50:
                    r.update(status="empty", reason="only site boilerplate", sections=[], text_chars=0)
                changed.append(r)
    return changed


def dedupe_pass(records):
    """Identical text across items: first record keeps the text, the rest point at it."""
    groups = defaultdict(list)
    for r in records:
        if r["status"] == "ok" and r.get("content_hash"):
            groups[r["content_hash"]].append(r)
    changed = []
    for h, rs in groups.items():
        holders = [r for r in rs if r.get("sections") and not r.get("duplicate_of")]
        if not holders:
            # the record that held the text is gone or changed: refetch these next run
            for r in rs:
                r.pop("duplicate_of", None)
                r.pop("shared_with", None)
                r.update(status="empty", reason="duplicate target changed; refetch pending",
                         fetched_at="1970-01-01T00:00:00+08:00")
                changed.append(r)
            continue
        canon = holders[0]
        cid = f"{canon['dataset']}/{canon['key']}"
        ids = [cid] + [f"{r['dataset']}/{r['key']}" for r in rs if r is not canon]
        for r in rs:
            before = (r.get("shared_with"), r.get("duplicate_of"), len(r.get("sections") or []))
            me = f"{r['dataset']}/{r['key']}"
            if len(rs) == 1:
                r.pop("shared_with", None)
                r.pop("duplicate_of", None)
            elif r is canon:
                r.pop("duplicate_of", None)
                r["shared_with"] = ids[1:]
            else:
                r["duplicate_of"] = cid
                r["shared_with"] = [i for i in ids if i != me]
                r["sections"] = []
                r["text_chars"] = 0
            if before != (r.get("shared_with"), r.get("duplicate_of"), len(r.get("sections") or [])):
                changed.append(r)
    return changed


def write_index(records, datasets_all):
    idx = {"generated_at": now_iso(), "max_chars": MAX_CHARS, "datasets": {}, "records": {}}
    for ds in datasets_all:
        rs = sorted((r for r in records if r["dataset"] == ds), key=lambda r: r["key"])
        if not rs:
            continue
        st = Counter(r["status"] for r in rs)
        idx["datasets"][ds] = {"total": len(rs), "by_status": dict(st.most_common()),
                               "text_chars": sum(r["text_chars"] for r in rs)}
        idx["records"][ds] = [{"key": r["key"], "status": r["status"], "text_chars": r["text_chars"],
                               "fetched_at": r["fetched_at"]} for r in rs]
    write_atomic(os.path.join(KB_DIR, "index.json"), idx)
    return idx


# ---------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dataset", nargs="+", default=["events", "hkevents", "hackathons", "topics"],
                    choices=["events", "hkevents", "hackathons", "topics"])
    ap.add_argument("--force", action="store_true", help="refetch even if fetched within 7 days")
    ap.add_argument("--limit", type=int, default=0, help="max items per dataset (for testing)")
    ap.add_argument("--domain", help="only items whose url host contains this string")
    ap.add_argument("--no-headless", action="store_true")
    args = ap.parse_args()

    t0 = time.time()
    items = load_items(args.dataset)
    if args.domain:
        items = [i for i in items if args.domain in urlparse(i[2]).netloc]
    if args.limit:
        per = Counter()
        lim = []
        for it in items:
            if per[it[0]] < args.limit:
                per[it[0]] += 1
                lim.append(it)
        items = lim
    log(f"{len(items)} items; trafilatura={'yes' if trafilatura else 'no'}")
    dom = Counter(urlparse(u).netloc.lower() for _, _, u in items)
    log("top domains:", ", ".join(f"{d} {c}" for d, c in dom.most_common(15)))

    gate = DomainGate()
    headless = Headless(not args.no_headless)
    log("headless:", "on" if headless.enabled else "off")
    cutoff = datetime.now(TZ8) - timedelta(days=SKIP_DAYS)
    todo, results, skipped = defaultdict(list), {}, 0
    for ds, key, url in items:
        prev = read_rec(ds, key)
        if prev and not prev_valid(prev):
            prev = None
        if prev and not args.force and prev.get("source_url") == url and \
                prev.get("status") in ("ok", "empty", "removed", "blocked_by_robots", "login_required"):
            try:
                fresh = datetime.fromisoformat(prev["fetched_at"]) > cutoff
            except Exception:
                fresh = False
            if fresh:
                results[(ds, key)] = prev
                skipped += 1
                continue
        todo[site_key(urlparse(url).netloc)].append((ds, key, url, prev))
    log(f"skipping {skipped} fresh records; fetching {sum(len(v) for v in todo.values())}")

    done = [0]
    total = sum(len(v) for v in todo.values())
    lock = threading.Lock()

    def run_domain(host):
        streak, gave_up = 0, False
        for ds, key, url, prev in todo[host]:
            if gave_up:
                rec = build_record(ds, key, url)
                rec.update(status="http_error", reason="not attempted: domain kept returning anti-bot responses this run")
            else:
                try:
                    rec = fetch_item(ds, key, url, gate, headless, args.force, prev)
                except Exception as e:
                    rec = build_record(ds, key, url)
                    rec.update(status="http_error", reason=f"internal: {type(e).__name__}: {e}"[:200])
                if rec.pop("blocked", False):
                    streak += 1
                    if streak >= BLOCK_GIVEUP_AFTER:
                        gave_up = True
                        log(f"{host}: {streak} consecutive anti-bot responses, skipping rest of domain")
                    elif streak % BLOCK_PAUSE_AFTER == 0:
                        log(f"{host}: {streak} consecutive anti-bot responses, pausing {BLOCK_PAUSE}s")
                        time.sleep(BLOCK_PAUSE)
                else:
                    streak = 0
            if rec["status"] in ("http_error", "timeout") and prev and prev.get("status") == "ok" \
                    and prev.get("source_url") == url:
                # transient failure: keep the last good text, note the failed attempt
                prev = dict(prev)
                prev["last_error"] = {"at": rec["fetched_at"], "status": rec["status"], "reason": rec.get("reason")}
                rec = prev
            elif rec["status"] == "ok":
                old = prev.get("content_hash") if prev else None
                rec["content_changed_at"] = prev.get("content_changed_at", prev.get("fetched_at")) \
                    if (prev and old == rec["content_hash"]) else rec["fetched_at"]
            rec = {k: v for k, v in rec.items() if v is not None or k in ("http_status", "lang", "content_hash")}
            write_atomic(rec_path(ds, key), rec)
            with lock:
                results[(ds, key)] = rec
                done[0] += 1
                n = done[0]
            log(f"[{n}/{total}] {rec['status']:<17} {rec.get('text_chars', 0):>6} {ds}/{key} {url[:90]}"
                + (f"  ({rec.get('reason')})" if rec.get("reason") and rec["status"] != "ok" else ""))

    # largest domains first so the long tails overlap
    hosts = sorted(todo, key=lambda h: -len(todo[h]))
    try:
        with ThreadPoolExecutor(max_workers=CONCURRENCY) as ex:
            list(ex.map(run_domain, hosts))
    finally:
        headless.close()

    # post passes and index cover every current input item, not only this run's subset
    all_items = load_items(["events", "hkevents", "hackathons", "topics"])
    records = []
    for ds, key, url in all_items:
        r = results.get((ds, key)) or read_rec(ds, key)
        if r:
            records.append(r)
    changed = {id(r): r for r in boilerplate_pass(records)}
    changed.update({id(r): r for r in dedupe_pass(records)})
    for r in changed.values():
        write_atomic(rec_path(r["dataset"], r["key"]), r)
    idx = write_index(records, ["events", "hkevents", "hackathons", "topics"])
    for ds, s in idx["datasets"].items():
        log(ds, s["total"], s["by_status"])
    if headless.used:
        log("headless used:", dict(headless.used))
    log(f"done in {time.time() - t0:.0f}s")


if __name__ == "__main__":
    main()

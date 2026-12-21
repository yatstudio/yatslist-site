#!/usr/bin/env python3
"""Build the Shenzhen event pages /e/<id>/index.html (same layout as /hkevents/e/<id>/ and the in-page panel).

Sources, in this order (first wins for an id):
  1. events.json, then events-archive.json: every item with an id, except visibility "agent" (no public page).
     Built in 7 languages (zh default; *_<lang> fields, ja / ko / hi / ru fall back to *_en, then zh).
  2. Orphans: e/<id>/ directories whose id is in neither file (event removed). Their page is never deleted (the URL may
     be shared or indexed); it is rebuilt from its own content. Each page we write carries the event as JSON in
     <script type="application/json" id="yl-event">, which is read back first; older pages (written by the daily
     writer from tools/build_share.py's PAGE template) are parsed from their markup instead.
     Pages that are not event pages (redirect / 已下架 stubs) are left as they are.

og:image comes from the existing page (the share card is rendered elsewhere); a page without one gets none.

The daily writer commits its own e/<id>/index.html files; the deploy and stats workflows run this script, so whatever is
committed, the published pages come from here.

  python3 tools/build_sz_details.py           write pages
  python3 tools/build_sz_details.py --check   exit 1 if any page differs from what would be written
"""
import json
import re
import sys
from html import escape, unescape
from pathlib import Path
from urllib.parse import quote, urlsplit

import detail_common as dc

ROOT = Path(__file__).resolve().parents[1]
BASE = 'https://yatslist.com'
DIR = ROOT / 'e'
FEEDS = ('events.json', 'events-archive.json')
DEFAULT = 'zh'
CATDISP = dc.load_catdisp('_src/pages/szevents/index.html')

# fields kept in the page's JSON blob (enough to rebuild the page once the event has left the data files)
FIELDS = ('id', 'title', 'start', 'end', 'venue', 'district', 'city', 'format', 'organizer', 'fee', 'registration_deadline',
          'deadline_text', 'categories', 'url', 'source', 'summary', 'agenda', 'details', 'image')
I18N_FIELDS = ('title', 'summary', 'details', 'venue', 'district', 'organizer', 'fee')

HOME = {'zh': '深圳活动', 'tw': '深圳活動', 'en': 'Shenzhen events', 'ja': '深センのイベント', 'ko': '선전 이벤트',
        'hi': 'शेन्ज़ेन के इवेंट', 'ru': 'События в Шэньчжэне'}
# same wording as the list page (feeNa / feeFree / feePaid in _src/pages/szevents/index.html)
FEE = {'zh': ('票价见官方页', '免费', '付费'), 'tw': ('票價見官方頁', '免費', '付費'), 'en': ('See official page for pricing', 'Free', 'Paid'),
       'ja': ('料金は公式ページをご確認ください', '無料', '有料'), 'ko': ('요금은 공식 페이지 참고', '무료', '유료'),
       'hi': ('फ़ीस के लिए आधिकारिक पेज देखें', 'मुफ़्त', 'सशुल्क'), 'ru': ('Цены — на официальной странице', 'Бесплатно', 'Платно')}
FEE_FROM = {'en': 'from {}', 'ja': '{}〜', 'ko': '{}부터', 'hi': '{} से', 'ru': 'от {}', 'zh': '{} 起', 'tw': '{} 起'}
# "feed the whole list to your Agent" box: (heading, text, docs label, copy, copied)
AGENT = {
    'zh': ('把整个清单喂给你的 Agent', '一次订阅，之后 130+ 场深圳活动的新增、截止与余位，你的 Agent 按它的巡检节奏替你盯，命中就喊你。', '说明文档', '复制', '已复制'),
    'tw': ('把整份清單餵給你的 Agent', '一次訂閱，之後 130+ 場深圳活動的新增、截止與餘位，你的 Agent 按它的巡檢節奏替你盯，命中就叫你。', '說明文件', '複製', '已複製'),
    'en': ('Feed the whole list to your Agent', 'Subscribe once. Your Agent then watches 130+ Shenzhen events for new listings, deadlines and open spots on its own schedule, and tells you when something matches.', 'docs', 'Copy', 'Copied'),
    'ja': ('リスト全体をあなたの Agent に', '一度登録すれば、深センの 130 件以上のイベントの新着・締切・残席を Agent が自分の巡回ペースで見張り、条件に合えば知らせてくれます。', '説明', 'コピー', 'コピーしました'),
    'ko': ('전체 목록을 당신의 Agent에게', '한 번 구독하면 선전 이벤트 130개 이상의 신규 등록, 마감, 잔여석을 Agent가 자기 점검 주기에 맞춰 지켜보고 조건에 맞으면 알려 줍니다.', '문서', '복사', '복사됨'),
    'hi': ('पूरी सूची अपने Agent को दें', 'एक बार सब्सक्राइब करें। फिर आपका Agent अपने तय समय पर शेन्ज़ेन के 130+ इवेंट में नए इवेंट, आखिरी तारीख और खाली सीटों पर नज़र रखेगा और मेल खाने पर आपको बताएगा।', 'दस्तावेज़', 'कॉपी करें', 'कॉपी हो गया'),
    'ru': ('Подключите весь список к своему Agent', 'Подпишитесь один раз, и ваш Agent будет по своему расписанию следить за новыми событиями, дедлайнами и свободными местами среди 130+ событий Шэньчжэня и сообщит, когда что-то подойдёт.', 'документация', 'Копировать', 'Скопировано'),
}
STYLE = ('<style>.yl-agent{margin:18px 0 0;padding:clamp(16px,4vw,22px)}.yl-agent h2{margin:0 0 6px;font-size:1.02rem;line-height:1.4;color:var(--ink)}'
         '.yl-agent p{margin:0 0 12px;font-size:.88rem;line-height:1.7;color:var(--ink-sec)}'
         '.yl-cmd{display:flex;align-items:center;gap:10px;margin-top:8px;padding:9px 12px;background:var(--cmd-bg);border:1px solid var(--border);border-radius:var(--r-md,12px);font-family:var(--font-mono);font-size:.8rem;color:var(--green);min-width:0}'
         '.yl-cmd span{flex:1 1 auto;min-width:0;overflow-wrap:anywhere}'
         '.yl-cmd button{flex:none;margin-left:auto;background:none;border:1px solid var(--border-hover);border-radius:999px;padding:3px 12px;font:inherit;font-family:var(--font-sans);font-size:.76rem;font-weight:600;color:var(--ink-sec);cursor:pointer}'
         '.yl-cmd button:hover{border-color:var(--green);color:var(--green)}</style>')
# view / go beacon (same request as the daily writer's pages); k=go when the official link is clicked; [data-copy] rows
TAIL = ('<script>(function(){{var id="{id}",r=(new URLSearchParams(location.search).get("ref")||"direct").replace(/[^a-z0-9_-]/gi,"").slice(0,20)||"direct";'
        'function hit(k){{try{{navigator.sendBeacon("https://submit.yatslist.com/v1/hit?e="+id+"&k="+k+"&r="+encodeURIComponent(r))}}catch(e){{}}}}'
        'hit("view");document.addEventListener("click",function(ev){{var t=ev.target.closest&&ev.target.closest("[data-yl-go]");if(t)hit("go")}});'
        'document.addEventListener("click",function(ev){{var b=ev.target.closest&&ev.target.closest("[data-copy]");if(!b)return;'
        'try{{navigator.clipboard.writeText(b.getAttribute("data-copy"))}}catch(e){{}}var t=b.textContent;b.textContent=b.getAttribute("data-done");'
        'setTimeout(function(){{b.textContent=t}},1600)}})}})();</script>')
CITIES = {'深圳', '香港', '江门', '线上'}
JS_SAFE = "-_.!~*'()"  # encodeURIComponent


# ---------- view model ----------
def record_of(e):
    """Event dict from events.json -> the fields the page needs (stored in the page as JSON)."""
    r = {k: e[k] for k in FIELDS if e.get(k) not in (None, '', [])}
    for k in I18N_FIELDS:
        for l in dc.LANGS[1:]:
            if e.get(f'{k}_{l}'):
                r[f'{k}_{l}'] = e[f'{k}_{l}']
    return r


def page_langs(r):
    """zh always; another language only when the record has a translated title (orphans parsed from old pages: zh only)."""
    return [l for l in dc.LANGS if l == DEFAULT or r.get(f'title_{l}')]


def is_online(r):
    return r.get('format') in ('线上', '线上Space')


def fee_text(r, lang):
    own = r.get(f'fee_{lang}') or (r.get('fee_en') if lang in ('ja', 'ko', 'hi', 'ru') else '')
    if own:
        return own
    f = (r.get('fee') or '').strip()
    na, free, paid = FEE[lang]
    if not f or '见官方页' in f:
        return na
    if lang in ('zh', 'tw'):
        return f
    if f.startswith('免费'):
        return free
    m = re.search(r'[¥￥]\s?\d[\d,.–\-~]*\d|[¥￥]\s?\d', f) or re.search(r'[A-Z]{3}\s?\d[\d,]*', f)
    if not m:
        return paid
    txt = re.sub(r'\s+', '', m[0])
    if f.count('¥') > 1 or '；' in f or ('/' in f and len(f) > 20):
        txt = FEE_FROM[lang].format(txt)
    return txt


def map_url(r):
    if is_online(r) or not r.get('venue'):
        return ''
    if r.get('city') == '香港':
        return 'https://www.google.com/maps/search/?api=1&query=' + quote(' '.join(filter(None, (r['venue'], r.get('district'), '香港'))), safe=JS_SAFE)
    return 'https://uri.amap.com/marker?position=&name=' + quote((r.get('city') or '') + (r.get('district') or '') + r['venue'], safe=JS_SAFE) + '&src=yat'


def source_text(r, lang):
    s = dc.strip_source(r.get('source'), lang)
    return s if lang in ('zh', 'tw') else re.sub(r'\s*[（(][^）)]*[）)]', '', s).strip()


def agent_box(lang):
    h, p, docs, copy, done = AGENT[lang]
    rows = (('$ pip install yatslist', 'pip install yatslist'),
            ('$ subscribe: yatslist.com/index.json', 'https://yatslist.com/index.json'),
            (f'$ {docs} yatslist.com/AGENTS.md', 'https://yatslist.com/AGENTS.md'))
    cmds = ''.join(f'<div class="yl-cmd"><span>{escape(label)}</span><button type="button" data-copy="{escape(val)}" data-done="{escape(done)}">{escape(copy)}</button></div>'
                   for label, val in rows)
    return f'<section class="ydp-card yl-agent"><h2>{escape(h)}</h2><p>{escape(p)}</p>{cmds}</section>'


def content(r, lang):
    """One language: back link + article (dc.article, same as HK pages) + the Agent box."""
    eid = r['id']
    page = f'/e/{eid}/'
    title = dc.localized(r, 'title', lang) or eid
    online = is_online(r)
    hk = r.get('city') == '香港'
    view = {
        'title': title, 'chips': [CATDISP.get(lang, {}).get(c, c) for c in r.get('categories') or []],
        'summary': dc.localized(r, 'summary', lang), 'url': r['url'], 'source': source_text(r, lang),
        'start': r.get('start'), 'end': r.get('end'), 'deadline': r.get('registration_deadline'), 'deadline_text': r.get('deadline_text'),
        'tz_key': 'tzHK' if hk else 'tzSZ', 'venue': dc.localized(r, 'venue', lang) if r.get('venue') else '',
        'district': dc.localized(r, 'district', lang) if r.get('district') else '', 'city': '' if online else r.get('city') or '',
        'online': online, 'hybrid': r.get('format') == '线上+线下', 'map_url': map_url(r),
        'organizer': dc.localized(r, 'organizer', lang) if r.get('organizer') else '', 'fee': fee_text(r, lang), 'agenda': r.get('agenda') or [],
        'details': dc.localized(r, 'details', lang),
        'page': page, 'loc': ' '.join(filter(None, (r.get('venue'), r.get('district'), r.get('city')))),
        'back_href': '/szevents/' + ('' if lang == DEFAULT else f'?lang={lang}'), 'back_label': HOME[lang],
        'primary_attrs': ' data-yl-go',
    }
    return dc.article(view, lang, 'event', dc.report_button('event', eid, title, r['url'], page, lang, BASE)) + agent_box(lang)


# ---------- schema.org Event ----------
def offer(r):
    """Emit an Offer only when the fee text yields a concrete price:
    headline-free stays 0; HK$N / ¥N / $N / CODE N / N元 with thousands
    separators; availability is SoldOut only when the fee text itself
    says so. Otherwise omit the Offer (as in tools/build_share.py)."""
    fee = r.get('fee') or ''
    if not fee:
        return None
    is_hk = r.get('city') == '香港'
    url = r['url']
    city_ccy = 'HKD' if is_hk else 'CNY'
    num = r'(\d[\d,]*(?:\.\d+)?)'
    fee_s = fee.strip()
    # Headline-free events stay 0 even when the note mentions money that is
    # not a ticket price ('免费（¥49 出席保证金，签到全额退）', '免费参赛（奖池 ¥120,000）').
    if fee_s.startswith(('免费', '免費')) or fee_s.lower() in ('free', 'free admission'):
        price, ccy = 0, city_ccy
    # Concrete price patterns before the bare '免费' fallback: a fee like
    # '¥199（前10名免费票已售罄）' is a paid event, not a free one.
    elif (m := re.search(r'HK\$\s*' + num, fee)):
        price, ccy = float(m.group(1).replace(',', '')), 'HKD'
    elif (m := re.search(r'[¥￥]\s*' + num, fee)):
        price, ccy = float(m.group(1).replace(',', '')), 'CNY'
    elif (m := re.search(r'(?:US)?\$\s*' + num, fee)):
        price, ccy = float(m.group(1).replace(',', '')), 'USD'
    elif (m := re.search(r'\b(USD|SGD|AUD|EUR|GBP|JPY|HKD|CNY|RMB)\s*' + num, fee)):
        price, ccy = float(m.group(2).replace(',', '')), ('CNY' if m.group(1) == 'RMB' else m.group(1))
    elif (m := re.search(num + r'\s*元', fee)):
        price, ccy = float(m.group(1).replace(',', '')), 'CNY'
    elif '免费' in fee or '免費' in fee or fee.strip().lower() in ('free', 'free admission'):
        price, ccy = 0, city_ccy
    else:
        return None
    if price == int(price): price = int(price)
    sold_out = ('报名已关闭' in fee or 'sold out' in fee.lower()
                or ('售罄' in fee and not (price > 0 and '免费票' in fee)))
    return {'@type': 'Offer', 'url': url, 'price': price, 'priceCurrency': ccy,
            'availability': 'https://schema.org/' + ('SoldOut' if sold_out else 'InStock')}


def jsonld(r, url, summary):
    if not r.get('start'):  # schema.org Event needs a startDate
        return ''
    fmt = r.get('format') or '线下'
    online, offline = '线上' in fmt, '线下' in fmt or '线上' not in fmt
    official_url = (r.get('url') or '').strip()
    s = {'@context': 'https://schema.org', '@type': 'Event', '@id': url + '#event', 'url': url, 'sameAs': r.get('url'),
         'name': r['title'], 'description': summary, 'startDate': r['start']}
    if not official_url:
        del s['sameAs']
    if r.get('end'):
        s['endDate'] = r['end']
    s['eventStatus'] = 'https://schema.org/EventScheduled'
    s['eventAttendanceMode'] = ('https://schema.org/MixedEventAttendanceMode' if online and offline else
                                'https://schema.org/OnlineEventAttendanceMode' if online else 'https://schema.org/OfflineEventAttendanceMode')
    if r.get('image'):
        s['image'] = r['image']
    if r.get('organizer'):
        s['organizer'] = {'@type': 'Organization', 'name': r['organizer']}
    if offline:
        hk = r.get('city') == '香港'
        addr = {'@type': 'PostalAddress', 'addressLocality': r.get('city') if r.get('city') in ('深圳', '香港', '江门') else '深圳',
                'addressCountry': 'HK' if hk else 'CN'}
        if r.get('district'):
            addr['addressRegion'] = r['district']
        s['location'] = {'@type': 'Place', 'name': r.get('venue') or addr['addressLocality'], 'address': addr}
        if online and official_url:
            s['location'] = [s['location'], {'@type': 'VirtualLocation', 'url': official_url}]
    else:
        s['location'] = {'@type': 'VirtualLocation', 'url': r['url']}
    o = offer(r) if official_url else None
    if o:
        s['offers'] = o
        fee = (r.get('fee') or '').strip().casefold()
        if o.get('price') == 0 and fee in ('免费', '免費', 'free', 'free admission'):
            s['isAccessibleForFree'] = True
        raw = r.get('registration_deadline') or ''
        desc = ' '.join(r.get(k) or '' for k in ('title', 'summary', 'summary_en'))
        if ('T' in raw and raw <= (r.get('start') or '')
                and (fee in ('免费', '免費', 'free', 'free admission')
                     or re.fullmatch(r'(?:[¥￥]|hk\$|us\$|\$|cny|hkd|usd)\s*\d+(?:\.\d+)?', fee))
                and not re.search(r'早鸟|早鳥|early[ -]?bird|售罄|sold out', desc, re.I)):
            o['validThrough'] = raw
    return dc.json_script(s)


def build(r):
    if r.get('format') == '线上+线下' and not r.get('url'):
        r = dict(r, url='')
    eid = r['id']
    url = f'{BASE}/e/{eid}/'
    title = r['title']
    summary = r.get('summary') or ' · '.join(filter(None, (title, r.get('start'), r.get('venue'))))
    desc = escape(summary[:110])
    langs = page_langs(r)
    img = r.get('image')
    meta = (f'<meta property="og:type" content="article"><meta property="og:site_name" content="Yat\'s List">'
            f'<meta property="og:title" content="{escape(title)}"><meta property="og:description" content="{desc}">'
            + (f'<meta property="og:image" content="{escape(img)}">' if img else '') + f'<meta property="og:url" content="{url}">'
            f'<meta name="twitter:card" content="{"summary_large_image" if img else "summary"}"><meta name="twitter:title" content="{escape(title)}">'
            f'<meta name="twitter:description" content="{desc}">' + (f'<meta name="twitter:image" content="{escape(img)}">' if img else ''))
    alts = dc.alternates(url, DEFAULT, langs) if len(langs) > 1 else ''
    blob = dc.json_script(r, 'type="application/json" id="yl-event"')
    templates = ''.join(f'<template id="{l}">{content(r, l)}</template>' for l in langs)
    return (f'<!doctype html><html lang="{dc.HTML_LANG[DEFAULT]}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">\n'
            f'{dc.head()}{STYLE}<title>{escape(title)} · Yat\'s List 深圳活动</title><meta name="description" content="{desc}"><link rel="canonical" href="{url}"><link rel="icon" type="image/svg+xml" href="/logo-icon.svg">\n'
            f'{meta}\n{alts}{jsonld(r, url, summary)}\n{blob}</head>'
            f'{dc.detail_body("sz", content(r, DEFAULT), templates, TAIL.format(id=eid))}</html>\n')


# ---------- reading existing pages ----------
def _text(html):
    return unescape(re.sub(r'<[^>]+>', '', html or '')).strip()


def _blob(html):
    m = re.search(r'<script type="application/json" id="yl-event">(.*?)</script>', html, re.S)
    return json.loads(m[1]) if m else None


def og_image(html):
    m = re.search(r'<meta property="og:image" content="([^"]*)"', html or '')
    return unescape(m[1]) if m else None


def parse_page(eid, html):
    """Event record from an existing page: our JSON blob if present, else the daily writer's markup. None if not an event page."""
    b = _blob(html)
    if b is not None:
        return b
    h1 = re.search(r'<h1>(.*?)</h1>', html, re.S)
    reg = re.search(r'<a class="btn" id="reg" href="([^"]*)"', html)
    if not h1 or not reg:
        return None
    ld = {}
    m = re.search(r'<script type="application/ld\+json">(.*?)</script>', html, re.S)
    if m:
        try:
            ld = json.loads(m[1].replace('<\\/', '</'))
        except ValueError:
            ld = {}
    rows = {_text(k): _text(v) for k, v in re.findall(r'<div class="row"><b>(.*?)</b><span>(.*?)</span></div>', html, re.S)}
    r = {'id': eid, 'title': _text(h1[1])}
    if ld.get('startDate'):
        r['start'] = ld['startDate']
    if ld.get('endDate'):
        r['end'] = ld['endDate']
    mode = ld.get('eventAttendanceMode', '')
    r['format'] = '线上' if mode.endswith('/OnlineEventAttendanceMode') else '线上+线下' if mode.endswith('/MixedEventAttendanceMode') else '线下'
    location = ld.get('location') or {}
    if isinstance(location, list):
        location = next((item for item in location if item.get('@type') == 'Place'), {})
    loc = location.get('address') or {}
    city = {'Hong Kong': '香港', 'Shenzhen': '深圳', 'Jiangmen': '江门'}.get(loc.get('addressLocality'), '')
    # 地点 = build_share.py venue_line(): venue [· city] [· district] [（详细地址见官方页）]
    place = re.sub(r'（详细地址见官方页）$', '', rows.get('地点', '')).strip()
    segs = [s for s in place.split(' · ')] if place and place != '地点见官方页' else []
    if len(segs) > 1 and segs[-1] not in CITIES and len(segs[-1]) <= 6 and not re.search(r'\d', segs[-1]):
        r['district'] = segs.pop()
    if len(segs) > 1 and segs[-1] in CITIES:
        city = city or segs[-1]
        segs.pop()
    venue = ' · '.join(segs)
    if r['format'] == '线上':
        city = '线上'
    if venue and venue != city:
        r['venue'] = venue
    if city:
        r['city'] = city
    org = rows.get('主办', '')
    if org and org != '见官方页':
        r['organizer'] = org
    if rows.get('费用'):
        r['fee'] = rows['费用']
    if rows.get('报名截止'):
        r['deadline_text'] = rows['报名截止']
    meta = re.search(r'<div class="meta">(.*?)</div>', html, re.S)
    cats = [_text(c) for c in re.findall(r'<span class="chip">(.*?)</span>', meta[1] if meta else '')]
    cats = [c for c in cats if c and c != '已核实']
    if cats:
        r['categories'] = cats
    r['url'] = unescape(reg[1])
    s = re.search(r'<div class="sum">(.*?)</div>', html, re.S)
    if s and _text(s[1]):
        r['summary'] = _text(s[1])
    if og_image(html):
        r['image'] = og_image(html)
    return {k: r[k] for k in FIELDS if k in r}


# ---------- main ----------
def _redirected():
    try:
        r=json.loads((ROOT/"redirects.json").read_text()).get("redirects",{})
    except Exception:
        return set()
    return {k.strip("/").split("/")[-1] for k in r if k.startswith("/e/")}


def plan():
    """[(path, html)] for every page, plus counts and warnings."""
    out, warn, seen, agent = [], [], set(), set()
    redirected = _redirected()
    n_data = 0
    for f in FEEDS:
        for e in json.loads((ROOT / f).read_text())['events']:
            eid = e.get('id')
            if not eid or eid in seen or eid in agent or eid in redirected:
                continue
            if not re.fullmatch(r'[A-Za-z0-9_-]+', eid) or urlsplit(e.get('url') or '').scheme not in ('http', 'https'):
                raise ValueError(f'{f}: invalid id or url for {eid!r}')
            if e.get('visibility') == 'agent':
                agent.add(eid)
                continue
            seen.add(eid)
            path = DIR / eid / 'index.html'
            r = record_of(e)
            old = path.read_text() if path.exists() else ''
            img = og_image(old) or (_blob(old) or {}).get('image') if old else None
            if img:
                r['image'] = img
            out.append((path, build(r)))
            n_data += 1
    n_orphan, skipped = 0, []
    for d in sorted(p for p in DIR.iterdir() if p.is_dir()):
        eid = d.name
        if eid in seen:
            continue
        path = d / 'index.html'
        if eid in agent:
            if path.exists():
                warn.append(f'e/{eid}/: visibility "agent" item has a page (left as is)')
            continue
        if not path.exists():
            continue
        r = parse_page(eid, path.read_text())
        if not r or urlsplit(r.get('url') or '').scheme not in ('http', 'https'):
            skipped.append(eid)
            continue
        out.append((path, build(r)))
        n_orphan += 1
    return out, n_data, n_orphan, skipped, sorted(agent), warn


def main():
    check = '--check' in sys.argv[1:]
    pages, n_data, n_orphan, skipped, agent, warn = plan()
    stale = [p for p, html in pages if not p.exists() or p.read_text() != html]
    for w in warn:
        print('warning: ' + w, file=sys.stderr)
    summary = (f'{n_data} data pages, {n_orphan} orphan pages rebuilt, {len(skipped)} non-event pages left as is'
               f' ({" ".join(skipped)}), {len(agent)} agent-only items without a page')
    if check:
        if stale:
            print(f'build_sz_details --check: {len(stale)} page(s) differ from tools/build_sz_details.py output:', file=sys.stderr)
            for p in stale[:20]:
                print('  ' + str(p.relative_to(ROOT)), file=sys.stderr)
            sys.exit(1)
        print('build_sz_details --check: ok; ' + summary)
        return
    for p, html in pages:
        if p in stale:
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(html)
    print(f'{len(stale)} written; ' + summary)


if __name__ == '__main__':
    main()

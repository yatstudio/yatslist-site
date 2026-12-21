"""Build crawlable hackathon pages (/hackathons/h/<id>/) and their directory from hackathons.json + hackathons-archive.json.

Each hackathon gets a frozen 6-char id (base36 md5 of detail_url||url + start, like build_share.py code_for).
An id already stored on an item is kept; items without one get the deterministic id, so re-runs and items that move
to the archive keep the same id. Both feeds get `id` and `link` written back.
"""
import hashlib
import json
import re
from html import escape
from pathlib import Path
from urllib.parse import urlsplit

import detail_common as dc

ROOT = Path(__file__).resolve().parents[1]
BASE = 'https://yatslist.com'
DIRECTORY = '/hackathons/h/'
FEEDS = ('hackathons.json', 'hackathons-archive.json')  # first wins when both hold the same hackathon
LABELS = {
    'zh': ('全球黑客松', '比赛时间', '报名截止', '地区', '形式', '主题', '奖金', '来源', '官方页面与报名', '时间待定'),
    'tw': ('全球黑客松', '比賽時間', '報名截止', '地區', '形式', '主題', '獎金', '來源', '官方頁面與報名', '時間待定'),
    'en': ('Global hackathons', 'Dates', 'Registration deadline', 'Location', 'Format', 'Themes', 'Prizes', 'Source', 'Official page & registration', 'Dates TBA'),
    'ja': ('世界のハッカソン', '開催日', '申込締切', '開催地', '形式', 'テーマ', '賞金', '出典', '公式ページ・参加登録', '日程未定'),
    'ko': ('글로벌 해커톤', '대회 일정', '신청 마감', '지역', '형식', '주제', '상금', '출처', '공식 페이지 및 신청', '일정 미정'),
    'hi': ('दुनिया भर के हैकाथॉन', 'तारीखें', 'रजिस्ट्रेशन की आखिरी तारीख', 'स्थान', 'प्रारूप', 'थीम', 'इनाम', 'स्रोत', 'आधिकारिक पेज और रजिस्ट्रेशन', 'तारीखें तय नहीं'),
    'ru': ('Хакатоны по всему миру', 'Даты', 'Регистрация до', 'Место', 'Формат', 'Темы', 'Призы', 'Источник', 'Официальная страница и регистрация', 'Даты уточняются'),
}
HTML_LANG = {'zh': 'zh-CN', 'tw': 'zh-TW', 'en': 'en', 'ja': 'ja', 'ko': 'ko', 'hi': 'hi', 'ru': 'ru'}
# ja / ko / hi / ru pages fall back to the English fields and display names, then the original (simplified Chinese) ones
FALLBACK = {'ja': ('en',), 'ko': ('en',), 'hi': ('en',), 'ru': ('en',)}



def code_for(url, start):
    seed = url + (start or '')
    n = int.from_bytes(hashlib.md5(seed.encode()).digest()[:5], 'big')
    digs = '0123456789abcdefghijklmnopqrstuvwxyz'; s = ''
    while n: s = digs[n % 36] + s; n //= 36
    return s.rjust(6, '0') if len(s) < 6 else s[:6]


def key_of(h):
    return (h.get('detail_url') or h['url']) + (h.get('start') or '')


def load_disp():
    """Region / city / format / topic display names, shared with the list page (const DISP in hackathons/index.html)."""
    m = re.search(r'const DISP=(\{.*?\});\n', (ROOT / 'hackathons' / 'index.html').read_text())
    return json.loads(m[1]) if m else {}


DISP = load_disp()


def disp(kind, value, lang):
    for k in (lang, *FALLBACK.get(lang, ())):
        v = (DISP.get(kind, {}).get(k) or {}).get(value)
        if v:
            return v
    return value or ''


def assign_ids(feeds):
    """Keep stored ids; give the rest code_for(key), bumping the seed on a clash with a different hackathon."""
    owner = {}  # id -> key
    for items in feeds:
        for h in items:
            if h.get('id'):
                if not re.fullmatch(r'[0-9a-z]{6}', h['id']):
                    raise ValueError(f'Invalid hackathon id: {h["id"]}')
                if owner.setdefault(h['id'], key_of(h)) != key_of(h):
                    raise ValueError(f'Duplicate hackathon id for different hackathons: {h["id"]}')
    by_key = {k: i for i, k in owner.items()}
    for items in feeds:
        for h in items:
            if h.get('id'):
                continue
            k = key_of(h)
            if k in by_key:
                h['id'] = by_key[k]; continue
            n, hid = 0, code_for(h.get('detail_url') or h['url'], h.get('start'))
            while hid in owner:
                n += 1; hid = code_for(h.get('detail_url') or h['url'], (h.get('start') or '') + f'#{n}')
            owner[hid] = k; by_key[k] = hid; h['id'] = hid


def with_id_link(h):
    """Same item with `id` first and `link` last, other fields in their existing order."""
    out = {'id': h['id']}
    out.update((k, v) for k, v in h.items() if k not in ('id', 'link'))
    out['link'] = BASE + DIRECTORY + h['id'] + '/?ref=agent'
    return out


def field(h, key, lang):
    if lang != 'zh':
        for k in (lang, *FALLBACK.get(lang, ())):
            if h.get(f'{key}_{k}'):
                return h[f'{key}_{k}']
    return h.get(key) or ''


def article(h, lang):
    """One language of the page: same layout as the in-page panel (/detail-panel.js), styled by /detail.css."""
    home = LABELS[lang][0]
    where = disp('reg', h.get('region'), lang)
    if h.get('region') != '线上' and h.get('city'):
        where += ' · ' + ((h.get(f'city_{lang}') if lang not in ('zh', 'tw') else '') or disp('city', h['city'], lang))
    fmt = '' if h.get('format') == h.get('region') else disp('fmt', h.get('format'), lang)
    source = h.get('source') or ''
    if source == '黑123' and lang not in ('zh', 'tw'):
        source = 'Hack123'
    page = DIRECTORY + h['id'] + '/'
    title = field(h, 'title', lang)
    view = {
        'title': title, 'chips': [disp('fmt', h.get('format'), lang)], 'summary': field(h, 'summary', lang), 'url': h['url'],
        'source': source, 'start': h.get('start'), 'end': h.get('end'), 'deadline': h.get('deadline'),
        'format_city': ' · '.join(x for x in (fmt, where) if x), 'prize': field(h, 'prize', lang),
        'topics': [disp('topic', t, lang) for t in h.get('topics') or []], 'agenda': h.get('agenda') or [],
        'page': page, 'loc': h.get('city') or '',
        'back_href': '/hackathons/' + ('' if lang == 'zh' else f'?lang={lang}'), 'back_label': home,
    }
    return dc.article(view, lang, 'hackathon', dc.report_button('hackathon', h['id'], title, h['url'], page, lang, BASE))


def alternates(url):
    """hreflang links: the page renders every language client-side and honours ?lang= (see /shell.js)."""
    links = ''.join(f'<link rel="alternate" hreflang="{HTML_LANG[l]}" href="{url}' + ('' if l == 'zh' else f'?lang={l}') + '">' for l in LABELS)
    return links + f'<link rel="alternate" hreflang="x-default" href="{url}">'


def build(h):
    if h.get('format') == '线上+线下' and not h.get('url'):
        h = dict(h, url='')
    url = BASE + DIRECTORY + h['id'] + '/'
    name = h.get('title') or ''
    summary = h.get('summary') or ' · '.join(filter(None, (name, h.get('start'), h.get('city'))))
    head_ld = ''
    if h.get('start'):  # schema.org Event needs a startDate
        schema = {'@context': 'https://schema.org', '@type': 'Event', '@id': url + '#event', 'url': url, 'name': name,
                  'description': summary, 'startDate': h['start']}
        official_url = h['url'].strip()
        if official_url:
            schema['sameAs'] = h['url']
        if h.get('end'):
            schema['endDate'] = h['end']
        if h.get('format') == '线上':
            schema['eventAttendanceMode'] = 'https://schema.org/OnlineEventAttendanceMode'
            schema['location'] = {'@type': 'VirtualLocation', 'url': h['url']}
        else:
            schema['eventAttendanceMode'] = ('https://schema.org/MixedEventAttendanceMode' if h.get('format') == '线上+线下'
                                             else 'https://schema.org/OfflineEventAttendanceMode')
            city = (h.get('city') or '').strip()
            if city and city != '线上':
                schema['location'] = {'@type': 'Place', 'name': h['city'],
                                      'address': {'@type': 'PostalAddress', 'addressLocality': h['city'], 'addressRegion': h.get('region') or ''}}
            else:
                region = (h.get('region') or '').strip()
                schema['location'] = {'@type': 'Place', 'name': region or '见官方页'}
                if region:
                    schema['location']['address'] = {'@type': 'PostalAddress', 'addressRegion': region}
            if h.get('format') == '线上+线下' and official_url:
                schema['location'] = [schema['location'], {'@type': 'VirtualLocation', 'url': official_url}]
        markup = json.dumps(schema, ensure_ascii=False).replace('<', '\\u003c')
        head_ld = f'\n<script type="application/ld+json">{markup}</script>'
    head_ld = alternates(url) + head_ld
    translations = ''.join(f'<template id="{lang}">{article(h, lang)}</template>' for lang in LABELS)
    return f'''<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(name)} · 全球黑客松 · Yat's List</title><meta name="description" content="{escape(summary)}"><link rel="canonical" href="{url}">
<meta property="og:title" content="{escape(name)}"><meta property="og:description" content="{escape(summary)}"><meta property="og:url" content="{url}">{dc.head()}{head_ld}</head>{dc.detail_body('hackathon', article(h, 'zh'), translations)}</html>\n'''


def main():
    docs = [json.loads((ROOT / f).read_text()) for f in FEEDS]
    feeds = [d['hackathons'] for d in docs]
    for items in feeds:
        for h in items:
            if urlsplit(h.get('url') or '').scheme not in {'http', 'https'}:
                raise ValueError(f'Hackathon without an http(s) url: {h.get("title")}')
    assign_ids(feeds)
    try:
        _r=json.loads((ROOT/"redirects.json").read_text()).get("redirects",{})
    except Exception:
        _r={}
    redirected={k.strip("/").split("/")[-1] for k in _r if k.startswith("/hackathons/h/")}
    built, entries = set(), []
    for items in feeds:
        for h in items:
            if h['id'] in built:
                continue
            built.add(h['id'])
            path = DIRECTORY + h['id'] + '/'
            dest = ROOT / path.strip('/') / 'index.html'
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(build(h))
            entries.append(f'<li><a href="{path}">{escape(h.get("title") or h["id"])}</a></li>')
    for f, d in zip(FEEDS, docs):
        d['hackathons'] = [with_id_link(h) for h in d['hackathons']]
        (ROOT / f).write_text(json.dumps(d, ensure_ascii=False, indent=1))
    (ROOT / DIRECTORY.strip('/') / 'index.html').write_text(dc.directory_page('zh-CN', '黑客松详情目录', '/hackathons/', '全球黑客松', BASE + DIRECTORY, entries, 'hackathon'))
    print(f'{len(built)} hackathon pages ({len(feeds[0])} open, {len(feeds[1])} archived)')


if __name__ == '__main__':
    main()

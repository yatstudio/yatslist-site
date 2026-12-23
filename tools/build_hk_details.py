"""Build crawlable Hong Kong event pages and their directory from the public feed."""
import json
import re
from datetime import datetime, timedelta, timezone
from html import escape
from pathlib import Path
from urllib.parse import quote, urlsplit

import detail_common as dc
from agent_feeds import attributed_feed

ROOT = Path(__file__).resolve().parents[1]
BASE = 'https://yatslist.com'
DIRECTORY = '/hkevents/e/'
TZ = timezone(timedelta(hours=8))
LABELS = {
    'tw': ('香港活動', '時間（香港時間）', '地點', '主辦', '費用', '報名截止', '來源', '官方活動與報名'),
    'zh': ('香港活动', '时间（香港时间）', '地点', '主办', '费用', '报名截止', '来源', '官方活动与报名'),
    'en': ('Hong Kong events', 'Time (Hong Kong)', 'Location', 'Organizer', 'Admission', 'Registration deadline', 'Source', 'Official event & registration'),
    'ja': ('香港のイベント', '日時（香港時間）', '場所', '主催', '料金', '申込締切', '出典', '公式ページ・参加登録'),
    'ko': ('홍콩 이벤트', '일시(홍콩 시간)', '장소', '주최', '참가비', '신청 마감', '출처', '공식 페이지 및 신청'),
    'hi': ('हांगकांग के इवेंट', 'समय (हांगकांग)', 'स्थान', 'आयोजक', 'शुल्क', 'रजिस्ट्रेशन की आखिरी तारीख', 'स्रोत', 'आधिकारिक इवेंट और रजिस्ट्रेशन'),
    'ru': ('События в Гонконге', 'Время (Гонконг)', 'Место', 'Организатор', 'Стоимость', 'Регистрация до', 'Источник', 'Официальная страница и регистрация'),
}
# ja / ko / hi / ru pages fall back to the English fields, then the original (simplified Chinese) ones
FALLBACK = {'ja': ('en',), 'ko': ('en',), 'hi': ('en',), 'ru': ('en',)}
HREFLANG = {'tw': 'zh-HK', 'zh': 'zh-CN', 'en': 'en', 'ja': 'ja', 'ko': 'ko', 'hi': 'hi', 'ru': 'ru'}
# common Chinese fee strings localized per language (data fee is simplified Chinese;
# without tw/en here the 繁體/English pages showed the simplified raw value)
FEE = {'免费': {'tw': '免費', 'en': 'Free', 'ja': '無料', 'ko': '무료', 'hi': 'मुफ़्त', 'ru': 'Бесплатно'},
       '免费（已售罄）': {'tw': '免費（已售罄）', 'en': 'Free (sold out)', 'ja': '無料（完売）', 'ko': '무료(매진)', 'hi': 'मुफ़्त (बिक गए)', 'ru': 'Бесплатно (мест нет)'},
       '票价见官方页': {'tw': '票價見官方頁', 'en': 'See official page for pricing', 'ja': '料金は公式ページをご確認ください', 'ko': '요금은 공식 페이지 참고', 'hi': 'शुल्क आधिकारिक पेज पर देखें', 'ru': 'Цена на официальной странице'}}

def stamp(value):
    return datetime.fromisoformat(value.replace('Z', '+00:00')).astimezone(TZ).strftime('%Y-%m-%d %H:%M') if value else ''


CATDISP = dc.load_catdisp('_src/pages/hkevents/index.html')


def article(e, lang, ended=False):
    """One language of the page: same layout as the in-page panel (/detail-panel.js), styled by /detail.css."""
    home = LABELS[lang][0]
    def field(key):
        for k in (lang, *FALLBACK.get(lang, ())):
            if e.get(f'{key}_{k}'):
                return e[f'{key}_{k}']
        if key == 'fee' and lang in FEE.get(e.get(key), {}):
            return FEE[e[key]][lang]
        return e.get(key) or ''
    online = e.get('format') in ('线上', '线上Space')
    page = DIRECTORY + e['id'] + '/'
    title = field('title')
    map_url = '' if online or not e.get('venue') else 'https://www.google.com/maps/search/?api=1&query=' + quote(' '.join(filter(None, (e['venue'], e.get('district'), '香港'))))
    view = {
        'title': title, 'chips': [CATDISP.get(lang, {}).get(c, c) for c in e.get('categories') or []], 'summary': field('summary'),
        'url': e['url'], 'source': dc.strip_source(e.get('source'), lang), 'start': e.get('start'), 'end': e.get('end'),
        'deadline': e.get('registration_deadline'), 'tz_key': 'tzHK', 'venue': field('venue'), 'district': field('district'),
        'city': '' if online else '香港', 'online': online, 'hybrid': e.get('format') == '线上+线下', 'map_url': map_url,
        'organizer': field('organizer'), 'fee': field('fee'), 'agenda': e.get('agenda') or [],
        'page': page, 'loc': ' '.join(filter(None, (e.get('venue'), e.get('district'), '香港'))),
        'ended': ended,
        'back_href': '/hkevents/' + ('' if lang == 'tw' else f'?lang={lang}'), 'back_label': home,
    }
    return dc.article(view, lang, 'event', dc.report_button('event', e['id'], title, e['url'], page, lang, BASE))


def alternates(url):
    """hreflang links: the page renders every language client-side and honours ?lang= (see /shell.js)."""
    links = ''.join(f'<link rel="alternate" hreflang="{HREFLANG[l]}" href="{url}' + ('' if l == 'tw' else f'?lang={l}') + '">' for l in LABELS)
    return links + f'<link rel="alternate" hreflang="x-default" href="{url}">'


def build(e, ended=False):
    if e.get('format') == '线上+线下' and not e.get('url'):
        e = dict(e, url='')
    url = BASE + DIRECTORY + e['id'] + '/'
    name = e.get('title_tw') or e['title']
    place = e.get('venue_tw') or e.get('venue')
    summary = e.get('summary_tw') or e.get('summary') or ' · '.join(filter(None, (name, stamp(e['start']), place)))
    schema = {'@context': 'https://schema.org', '@type': 'Event', '@id': url+'#event', 'url': url, 'name': name, 'description': summary, 'startDate': e['start']}
    official_url = e['url'].strip()
    if official_url:
        schema['sameAs'] = e['url']
    if e.get('end'):
        schema['endDate'] = e['end']
    schema['eventStatus'] = 'https://schema.org/EventScheduled'
    fmt = e.get('format') or ''
    if fmt == '线上':
        schema['eventAttendanceMode'] = 'https://schema.org/OnlineEventAttendanceMode'
        schema['location'] = {'@type': 'VirtualLocation', 'url': e['url']}
    else:
        schema['eventAttendanceMode'] = ('https://schema.org/MixedEventAttendanceMode' if fmt == '线上+线下'
                                         else 'https://schema.org/OfflineEventAttendanceMode')
        # Google treats a missing location on an offline event as a critical
        # error, so fall back to the district / Hong Kong when no venue is recorded.
        schema['location'] = {'@type': 'Place', 'name': place or e.get('district_tw') or e.get('district') or '香港',
                              'address': {'@type': 'PostalAddress', 'addressLocality': e.get('district_tw') or '香港', 'addressRegion': '香港', 'addressCountry': 'HK'}}
        if fmt == '线上+线下' and official_url:
            schema['location'] = [schema['location'], {'@type': 'VirtualLocation', 'url': official_url}]
    if e.get('organizer'):
        schema['organizer'] = {'@type': 'Organization', 'name': e.get('organizer_tw') or e['organizer']}
    fee = e.get('fee') or ''
    price = None
    if fee.strip().startswith(('免费', '免費')):
        price = 0
    else:
        m = re.search(r'HK\$\s*(\d[\d,]*(?:\.\d+)?)', fee)
        if m:
            price = float(m.group(1).replace(',', ''))
    if price is not None:
        if price == int(price):
            price = int(price)
        sold_out = ended or '售罄' in fee or '已售罄' in fee or '报名已关闭' in fee
        schema['offers'] = {'@type': 'Offer', 'url': e['url'], 'priceCurrency': 'HKD', 'price': price,
                            'availability': 'https://schema.org/' + ('SoldOut' if sold_out else 'InStock')}
    markup = json.dumps(schema, ensure_ascii=False).replace('<', '\\u003c')
    translations = ''.join(f'<template id="{lang}">{article(e,lang,ended)}</template>' for lang in LABELS)
    return f'''<!doctype html><html lang="zh-HK"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
{dc.head()}<title>{escape(name)} · 香港活動 · Yat's List</title><meta name="description" content="{escape(summary)}"><link rel="canonical" href="{url}">
<meta property="og:title" content="{escape(name)}"><meta property="og:description" content="{escape(summary)}"><meta property="og:url" content="{url}"><meta property="og:image" content="https://img.yatslist.com/share/hk/{e['id']}.png"><meta name="twitter:card" content="summary_large_image"><meta name="twitter:image" content="https://img.yatslist.com/share/hk/{e['id']}.png">
{alternates(url)}<script type="application/ld+json">{markup}</script></head>{dc.detail_body('hk', article(e,'tw',ended), translations)}</html>\n'''


def main():
    feed = ROOT / 'hkevents.json'
    data = json.loads(feed.read_text())
    arch_path = ROOT / 'hkevents-archive.json'
    archived = json.loads(arch_path.read_text())['events'] if arch_path.exists() else []
    # Some ended Hong Kong events were archived into the Shenzhen archive file
    # (events-archive.json, city_id hk) before the HK list split; they only got
    # /e/<id>/ pages, so /hkevents/e/<id>/ 404ed. Render them here too.
    sz_arch_path = ROOT / 'events-archive.json'
    if sz_arch_path.exists():
        archived += [e for e in json.loads(sz_arch_path.read_text())['events'] if e.get('city_id') == 'hk' and e.get('visibility') != 'agent']
    seen = set()
    entries = []
    n_arch = 0
    for is_arch, events in ((False, data['events']), (True, archived)):
        for e in events:
            key = e['id']
            if key in seen:
                continue
            if not re.fullmatch(r'[A-Za-z0-9_-]+', key) or urlsplit(e['url']).scheme not in {'http','https'}:
                raise ValueError(f'Invalid or duplicate Hong Kong event: {key}')
            seen.add(key)
            path = DIRECTORY + key + '/'
            dest = ROOT / path.strip('/') / 'index.html'
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(build(e, dc.is_ended(e, archived=is_arch)))
            entries.append(f'<li><a href="{path}">{escape(e.get("title_tw") or e["title"])}</a></li>')
            if is_arch:
                n_arch += 1
            else:
                e['link'] = BASE + path + '?ref=agent'
    data = attributed_feed("hkevents", data)
    data['attribution'].update(name="Yat's List · 香港活動清單", url=BASE+'/hkevents/')
    feed.write_text(json.dumps(data, ensure_ascii=False, indent=1)+'\n')
    (ROOT / DIRECTORY.strip('/') / 'index.html').write_text(dc.directory_page('zh-HK', '香港活動詳情目錄', '/hkevents/', '香港活動', BASE + DIRECTORY, entries, 'hk'))
    print(f'{len(seen)} Hong Kong event pages ({n_arch} archived)')


if __name__ == '__main__':
    main()

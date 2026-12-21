"""Shared markup for the standalone detail pages (/e/<id>/, /hkevents/e/<id>/, /hackathons/h/<id>/).

Same layout and class names as the in-page panel (/detail-panel.js) and the same stylesheet (/detail.css), so the
panel and the page cannot drift. UI strings are read from the JSON block between /*S*/ and /*/S*/ in detail-panel.js.
Time-dependent bits (the 进行中 / N 天后 / 已结束 status line) are left empty here and filled in the browser by
YLDetail.enhance(), because a static page is rebuilt only once a day.
"""
import json
import re
from datetime import datetime, timedelta, timezone
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CSS_HREF = '/detail.css?v=5'
PANEL_JS = '/detail-panel.js?v=4'
LANGS = ('zh', 'tw', 'en', 'ja', 'ko', 'hi', 'ru')
HTML_LANG = {'zh': 'zh-CN', 'tw': 'zh-TW', 'en': 'en', 'ja': 'ja', 'ko': 'ko', 'hi': 'hi', 'ru': 'ru'}
TZ8 = timezone(timedelta(hours=8))

# Same inline script as the list pages (top of _src/pages/szevents/index.html): applies szTheme before first paint.
THEME_BOOT = ('<script>(function(){try{var t=localStorage.getItem("szTheme")||"auto";if(t!=="light"&&t!=="dark")t="auto";'
              'var d=t==="dark"||(t==="auto"&&window.matchMedia("(prefers-color-scheme: dark)").matches);'
              'document.documentElement.setAttribute("data-theme",d?"dark":"light");document.documentElement.setAttribute("data-theme-mode",t)}'
              'catch(e){document.documentElement.setAttribute("data-theme","dark")}})();</script>')

UMAMI = ('<script defer src="https://stats.carromking.shop/script.js" '
         'data-website-id="3491fc29-b40f-4815-b12e-49ffe1746c81"></script>')

_FOOTER_FEEDS = {
    'sz': ('/sz/feed.xml', '/sz/events.ics', '/subscribe/', '关于我们', '投稿规则 Policy', '联系方式', '社群', '订阅说明', '日历 .ics', '状态', '活动信息以主办方官方页为准'),
    'hk': ('/hk/feed.xml', '/hk/events.ics', '/subscribe/#hk', '關於我們', '投稿規則 Policy', '聯絡方式', '社群', '訂閱說明', '日曆 .ics', '狀態', '活動資訊以主辦方官方頁為準'),
    'hackathon': ('/hackathons/feed.xml', '/hackathons/events.ics', '/subscribe/#hackathons', '关于我们', '投稿规则 Policy', '联系方式', '社群', '订阅说明', '日历 .ics', '状态', '活动信息以主办方官方页为准'),
}


def sitefoot(section):
    rss, ics, sub_href, about_lbl, policy_lbl, contact_lbl, comm_lbl, sub_lbl, ics_lbl, status_lbl, disc_lbl = _FOOTER_FEEDS.get(section, _FOOTER_FEEDS['sz'])
    sep = '<span class="yl-sep" aria-hidden="true">·</span>'
    row_site = sep.join((
        f'<a href="/about/">{about_lbl}</a>',
        f'<a href="/policy/">{policy_lbl}</a>',
        f'<a href="/about/#contact">{contact_lbl}</a>',
        f'<a href="/about/#community">{comm_lbl}</a>',
        f'<a href="{sub_href}">{sub_lbl}</a>',
    ))
    row_machine = sep.join((
        '<a href="/index.json">index.json</a>',
        '<a href="/llms.txt">llms.txt</a>',
        '<a href="/AGENTS.md">AGENTS.md</a>',
        f'<a href="{rss}">RSS</a>',
        f'<a href="{ics}">{ics_lbl}</a>',
        f'<a href="/status/">{status_lbl}</a>',
    ))
    row_attr = f'<span>{disc_lbl}</span>'
    return (f'<footer class="sitefoot yl-footer" id="site-footer"><div class="wrap">'
            f'<div class="yl-ft-row yl-ft-site">{row_site}</div>'
            f'<div class="yl-ft-row yl-ft-machine">{row_machine}</div>'
            f'<div class="yl-ft-row yl-ft-attr">{row_attr}</div>'
            '</div></footer>')


_DETAILS_STRINGS = {
    'zh': '活动详情',
    'tw': '活動詳情',
    'en': 'Event Details',
    'ja': 'イベント詳細',
    'ko': '행사 상세',
    'hi': 'कार्यक्रम विवरण',
    'ru': 'Подробнее о событии',
}



# Archive (ended) pages: prominent badge + guide back home / to Agent discovery (user rule 2026-12-21).
ENDED = {
    'zh': ('活动已结束', '这场活动已经结束，以下为存档信息。找新活动：回首页浏览，或把清单喂给你的 Agent 让它替你盯。', '回首页找活动', '用 Agent 找活动'),
    'tw': ('活動已結束', '這場活動已經結束，以下為存檔資訊。找新活動：回首頁瀏覽，或把清單餵給你的 Agent 讓它替你盯。', '回首頁找活動', '用 Agent 找活動'),
    'en': ('Event ended', 'This event has ended; the details below are archived. Find new events on the home page, or feed the list to your Agent and let it watch for you.', 'Browse events', 'Find events with your Agent'),
    'ja': ('イベント終了', 'このイベントは終了しました。以下はアーカイブ情報です。新しいイベントはトップページで探すか、リストを Agent に渡して見張ってもらいましょう。', 'イベントを探す', 'Agent で探す'),
    'ko': ('행사 종료', '이 행사는 종료되었습니다. 아래는 보관된 정보입니다. 새 행사는 홈에서 찾거나, 목록을 Agent에게 맡겨 지켜보게 하세요.', '행사 둘러보기', 'Agent로 찾기'),
    'hi': ('कार्यक्रम समाप्त', 'यह कार्यक्रम समाप्त हो चुका है; नीचे संग्रहीत जानकारी है। नए इवेंट होम पेज पर खोजें, या सूची अपने Agent को देकर उससे नज़र रखवाएँ।', 'इवेंट देखें', 'Agent से खोजें'),
    'ru': ('Событие завершено', 'Это событие уже завершилось; ниже архивная информация. Новые события ищите на главной странице или подключите список к своему Agent.', 'Смотреть события', 'Найти через Agent'),
}


def is_ended(e, archived=False):
    """Ended when the record lives in an archive feed, or end (else start) is before today (UTC+8)."""
    if archived:
        return True
    v = (e or {}).get('end') or (e or {}).get('start')
    if not v:
        return False
    try:
        d, _ = _parse(str(v))
    except Exception:
        return False
    return d.date() < datetime.now(TZ8).date()


def ended_banner(lang):
    badge, text, home_lbl, agent_lbl = ENDED.get(lang, ENDED['zh'])
    return (f'<div class="ydp-ended" role="note"><span class="ydp-ended-badge">{escape(badge)}</span>'
            f'<p>{escape(text)}</p><p class="ydp-ended-links"><a href="/">{escape(home_lbl)} →</a>'
            f'<a href="/subscribe/">{escape(agent_lbl)} →</a>'
            f'<a href="/index.json">index.json</a></p></div>')


def _load_strings():
    js = (ROOT / 'detail-panel.js').read_text()
    strings = json.loads(js.split('/*S*/', 1)[1].split('/*/S*/', 1)[0])
    for lang, label in _DETAILS_STRINGS.items():
        if lang in strings:
            strings[lang].setdefault('details', label)
    return strings


S = _load_strings()


def t(key, lang):
    return S.get(lang, S['zh']).get(key, S['zh'].get(key))


def load_catdisp(page='_src/pages/hkevents/index.html'):
    """Category display names (const CATDISP in the list page; keys are quoted or bare identifiers)."""
    m = re.search(r'const CATDISP=(\{.*?\});', (ROOT / page).read_text())
    if not m:
        return {}
    return json.loads(re.sub(r'([{,])([A-Za-z_][A-Za-z0-9_]*):', r'\1"\2":', m[1]))


def head(theme_color='#0d1218'):
    """<head> additions: theme bootstrap before any stylesheet, then the site and detail CSS."""
    return (f'<meta name="color-scheme" content="light dark"><meta name="theme-color" content="{theme_color}">{THEME_BOOT}'
            f'<link rel="stylesheet" href="/events.css?v=10"><link rel="stylesheet" href="{CSS_HREF}">')


# ---------- dates (wall clock in UTC+8; date-only values are calendar dates) ----------
def _is_date(v):
    return isinstance(v, str) and re.fullmatch(r'\d{4}-\d{2}-\d{2}', v) is not None


def _parse(v):
    if _is_date(v):
        return datetime.strptime(v, '%Y-%m-%d'), True
    return datetime.fromisoformat(v.replace('Z', '+00:00')).astimezone(TZ8), False


def _fmt_date(dt, lang):
    s = S.get(lang, S['zh'])
    wd = s['wd'][(dt.weekday() + 1) % 7]
    mon = s['mon'][dt.month - 1] if s.get('mon') else str(dt.month)
    return s['dateY'].replace('{y}', str(dt.year)).replace('{m}', str(dt.month)).replace('{d}', str(dt.day)).replace('{wd}', wd).replace('{mon}', mon)


def fmt_range(start, end, lang):
    """Always with the year: the page outlives the year it was built in."""
    if not start:
        return t('tba', lang)
    a, date_only = _parse(start)
    out = _fmt_date(a, lang) + ('' if date_only else ' ' + a.strftime('%H:%M'))
    if end:
        b, _ = _parse(end)
        if b.date() != a.date():
            out += ' – ' + _fmt_date(b, lang) + ('' if date_only else ' ' + b.strftime('%H:%M'))
        elif not date_only and b.strftime('%H:%M') != a.strftime('%H:%M'):
            out += '–' + b.strftime('%H:%M')
    return out


# ---------- summary paragraphs (same rule as paragraphs() in detail-panel.js) ----------
_CJK_END = re.compile(r'[\u3000-\u303f\uff00-\uffef]$')


def paragraphs(text):
    text = (text or '').strip()
    if not text:
        return []
    # CJK: break after 。；！？. Latin / Cyrillic: break only after . ! ? (or ;) that is followed by a capital letter,
    # so no paragraph starts with a lowercase word.
    marked = re.sub(r'([。；！？])\s*', r'\1\n', text)
    marked = re.sub(r'([.!?;])\s+(?=[A-ZА-ЯЁ0-9"«(])', r'\1\n', marked)
    bits = [b.strip() for b in re.split(r'\n+', marked) if b.strip()]
    if len(text) < 140 or len(bits) < 2:
        return [b.strip() for b in text.split('\n') if b.strip()]
    out, cur = [], ''
    for b in bits:
        cur += ('' if not cur or _CJK_END.search(cur) else ' ') + b
        if len(cur) >= 70:
            out.append(cur); cur = ''
    if cur:
        if out and len(cur) < 30:
            out[-1] += ('' if _CJK_END.search(out[-1]) else ' ') + cur
        else:
            out.append(cur)
    return [re.sub(r'；$', '。', re.sub(r';$', '.', p)) for p in out]


def strip_source(source, lang):
    """Drop maintainer notes such as 「（2026-11-30 抓取）」 from the source name in every language."""
    return re.sub(r'\s*[（(][^）)]*\d{4}-\d{2}-\d{2}[^）)]*[）)]', '', source or '').strip()


def _row(label, html):
    return f'<dt>{escape(label)}</dt><dd>{html}</dd>' if html else ''


_DOT = '<span class="ydp-dot">·</span>'


def _sub(items):
    items = [i for i in items if i]
    return '<span class="ydp-sub">' + _DOT.join(items) + '</span>' if items else ''


def article(v, lang, kind, report_html):
    """v: view dict (see detail-panel.js header). Returns the <article> plus the back link, for one language."""
    hack = kind == 'hackathon'
    ended = bool(v.get('ended'))
    chips = ([t('hack', lang)] if hack else []) + list(v.get('chips') or [])
    chips = [c for i, c in enumerate(chips) if c and c not in chips[:i]]
    h = []
    if ended:
        h.append(ended_banner(lang))
    if chips:
        h.append('<ul class="ydp-kicker">' + ''.join(f'<li class="ydp-chip">{escape(c)}</li>' for c in chips) + '</ul>')
    h.append(f'<h1 class="ydp-title">{escape(v["title"])}</h1><p class="ydp-status" hidden></p>')
    cal = f'<button type="button" class="ydp-link" data-ydp-act="ics">{escape(t("cal", lang))}</button>' if v.get('start') and not ended else ''
    f = [_row(t('time', lang), escape(fmt_range(v.get('start'), v.get('end'), lang)) + _sub([escape(t(v['tz_key'], lang)) if v.get('tz_key') and v.get('start') else '', cal]))]
    if hack:
        f.append(_row(t('fmtCity', lang), escape(v.get('format_city') or '')))
        f.append(_row(t('prize', lang), escape(v.get('prize') or '')))
        f.append(_row(t('dl', lang), escape(fmt_range(v['deadline'], None, lang)) if v.get('deadline') else ''))
        if v.get('topics'):
            f.append(_row(t('topics', lang), '<span class="ydp-tags">' + ''.join(f'<span class="ydp-chip">{escape(x)}</span>' for x in v['topics']) + '</span>'))
    else:
        city = (t('city', lang) or {}).get(v.get('city'), v.get('city') or '')
        area = ' · '.join(dict.fromkeys(x for x in (v.get('district'), city) if x))
        if v.get('online'):
            venue = v.get('venue') or ''
            place = escape(t('online', lang)) + (' · ' + escape(venue) if venue and not re.fullmatch(r'(线上|線上|online)', venue, re.I) else '')
            area = ''
        else:
            place = (escape(t('online', lang)) + ' + ' if v.get('hybrid') else '') + escape(v.get('venue') or t('tba', lang))
        mp = f'<a href="{escape(v["map_url"])}" target="_blank" rel="noopener">{escape(t("map", lang))} ↗</a>' if v.get('map_url') else ''
        f.append(_row(t('place', lang), place + _sub([escape(area), mp])))
        f.append(_row(t('org', lang), escape(v.get('organizer') or '')))
        f.append(_row(t('fee', lang), escape(v.get('fee') or '')))
        # deadline_text: display-only value when no machine-readable deadline is known (rebuilt /e/ pages)
        f.append(_row(t('dl', lang), escape(fmt_range(v['deadline'], None, lang)) if v.get('deadline') else escape(v.get('deadline_text') or '')))
    h.append('<dl class="ydp-facts">' + ''.join(f) + '</dl>')
    ps = paragraphs(v.get('summary'))
    if ps:
        h.append(f'<section class="ydp-sec"><h2>{escape(t("about", lang))}</h2>' + ''.join(f'<p>{escape(p)}</p>' for p in ps) + '</section>')
    if v.get('agenda'):
        items = ''.join(f'<li><span class="ydp-at">{escape(a.get("time") or "")}</span><span class="ydp-ai">{escape(a.get("title") or "")}'
                        + (f'<span class="ydp-aw">{escape(a["who"])}</span>' if a.get('who') else '') + '</span></li>' for a in v['agenda'])
        h.append(f'<section class="ydp-sec"><h2>{escape(t("agenda", lang))}</h2><ol class="ydp-agenda">{items}</ol></section>')
    if kind == 'event':
        dps = paragraphs(v.get('details'))
        if dps:
            h.append(f'<section class="ydp-sec"><h2>{escape(t("details", lang))}</h2>' + ''.join(f'<p>{escape(p)}</p>' for p in dps) + '</section>')
    # primary_attrs: extra attributes on the official-page link (e.g. data-yl-go for the /e/ click beacon)
    if ended:
        _badge, _text, home_lbl, agent_lbl = ENDED.get(lang, ENDED['zh'])
        acts = [f'<a class="ydp-btn ydp-primary" href="/">{escape(home_lbl)}</a>',
                f'<a class="ydp-btn" href="/subscribe/">{escape(agent_lbl)}</a>',
                f'<button type="button" class="ydp-btn" data-ydp-act="copy">{escape(t("copy", lang))}</button>']
    else:
        acts = [f'<a class="ydp-btn ydp-primary" href="{escape(v["url"])}" target="_blank" rel="noopener"{v.get("primary_attrs") or ""}>{escape(t("reg", lang))}</a>',
                f'<button type="button" class="ydp-btn" data-ydp-act="copy">{escape(t("copy", lang))}</button>']
    if v.get('start') and not ended:
        acts.append(f'<button type="button" class="ydp-btn" data-ydp-act="ics">{escape(t("cal", lang))}</button>')
    acts.append(report_html)
    h.append('<div class="ydp-actions">' + ''.join(acts) + '</div>')
    src = strip_source(v.get('source'), lang)
    h.append('<p class="ydp-foot">' + (escape(t('source', lang) + t('sep', lang) + src) + ' · ' if src else '') + escape(t('note', lang)) + '</p>')
    data = {'lang': lang, 'start': v.get('start') or '', 'end': v.get('end') or '', 'deadline': v.get('deadline') or '', 'tz': 'Asia/Shanghai',
            'title': v['title'], 'url': v['url'], 'page': v['page'], 'loc': v.get('loc') or '', 'desc': v.get('summary') or ''}
    attrs = ''.join(f' data-{k}="{escape(str(val))}"' for k, val in data.items() if val)
    back = f'<p class="ydp-back"><a href="{escape(v["back_href"])}">← {escape(v["back_label"])}</a></p>'
    return f'{back}<article class="ydp-art ydp-card" data-static{attrs}>{"".join(h)}</article>'


def localized(e, key, lang, base_langs=('zh',)):
    """e[key_<lang>], for ja / ko / hi / ru then e[key_en], then the original e[key] (the base language: zh, or tw on HK)."""
    if lang not in base_langs:
        for k in (lang, 'en') if lang in ('ja', 'ko', 'hi', 'ru') else (lang,):
            if e.get(f'{key}_{k}'):
                return e[f'{key}_{k}']
    return e.get(key) or ''


def alternates(url, default_lang, langs=LANGS, hreflang=HTML_LANG):
    """hreflang links: the page renders every language client-side and honours ?lang= (see /shell.js)."""
    links = ''.join(f'<link rel="alternate" hreflang="{hreflang[l]}" href="{url}' + ('' if l == default_lang else f'?lang={l}') + '">' for l in langs)
    return links + f'<link rel="alternate" hreflang="x-default" href="{url}">'


def json_script(obj, attrs='type="application/ld+json"'):
    """<script> holding JSON; '<' escaped so the payload cannot close the tag."""
    return f'<script {attrs}>' + json.dumps(obj, ensure_ascii=False, separators=(',', ':')).replace('<', '\\u003c') + '</script>'


def report_button(kind, item_id, title, url, page, lang, base):
    """「举报」: /report-ui.js opens its modal on data-yl-report; without JS the mailto still works (subject starts with 【举报】)."""
    from urllib.parse import quote
    mail = 'mailto:event.submit@yatslist.com?subject=' + quote('【举报】' + title) + '&body=' + quote(f'{base}{page}\n{url}\n')
    attrs = ''.join(f' data-{k}="{escape(v)}"' for k, v in (('kind', kind), ('id', item_id), ('title', title), ('url', url), ('page', page)))
    return f'<a class="ydp-btn" href="{escape(mail)}" data-yl-report{attrs}>{escape(t("report", lang))}</a>'


def detail_body(section, content, templates, tail=''):
    active = 'hackathons' if section == 'hackathon' else ('hkevents' if section == 'hk' else 'szevents')
    default_lang = ' data-lang-default="tw"' if section == 'hk' else ''
    label = {'sz': '提交活动', 'hk': '提交活動', 'hackathon': '提交黑客松'}[section]
    target = 'kind=hackathon' if section == 'hackathon' else f'kind=event&amp;city={section}'
    button = f'<a class="nav-submit" href="/submit/?{target}" data-yl-submit>{label}</a>'
    return (f'<body class="ydp-page"><div id="yl-topbar" data-active="{active}"{default_lang}></div>'
            f'<script src="/shell.js?v=15"></script>\n<main>{content}</main>'
            f'<footer class="ydp-submit">{button}</footer>{sitefoot(section)}{templates}'
            f'<script src="{PANEL_JS}"></script><script src="/hkevents/detail.js?v=4"></script>'
            f'<script src="/report-ui.js?v=3" defer></script><script src="/submit-{section}.js?v=2" defer></script>'
            f'<script src="/submit-ui.js?v=15" defer></script>{UMAMI}{tail}</body>')


def directory_page(lang_attr, title, back_href, back_label, canonical, entries, section='sz'):
    return (f'<!doctype html><html lang="{lang_attr}"><head><meta charset="utf-8"><title>{escape(title)} · Yat\'s List</title>'
            f'<meta name="viewport" content="width=device-width,initial-scale=1"><link rel="canonical" href="{canonical}">{head()}</head>'
            f'<body class="ydp-page"><main><p class="ydp-back"><a href="{back_href}">← {escape(back_label)}</a></p>'
            f'<div class="ydp-card ydp-dir"><h1>{escape(title)}</h1><ul>{"".join(entries)}</ul></div></main>{sitefoot(section)}{UMAMI}</body></html>\n')

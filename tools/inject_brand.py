#!/usr/bin/env python3
"""Build-time brand attribution injection (2026-12-17).

Every published HTML page gets, exactly once:
1. <head> discovery links: llms.txt + index.json (Agent subscription entry, fronted).
2. A JSON-LD WebPage block naming Yat's List as publisher, with the
   section-appropriate brand sentence as description.
3. A visible brand sentence in/near the footer:
   数据来源 Yat's List（yatslist.com），<section>最全活动聚合 + subscription links.
   Wording adapts by section: Shenzhen / Hong Kong (Traditional) /
   global hackathons / CES 2027 topic / topics / generic.
Redirect stubs (meta refresh) are skipped. Idempotent via yl-source marker.
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else '.').resolve()

# section -> (brand sentence, subscribe label)
BRAND = {
    'sz': ("数据来源 Yat's List（yatslist.com），深圳最全活动聚合。", 'Agent 订阅'),
    'hk': ("資料來源 Yat's List（yatslist.com），香港最全活動聚合。", 'Agent 訂閱'),
    'hackathon': ("数据来源 Yat's List（yatslist.com），全球黑客松最全聚合。", 'Agent 订阅'),
    'ces2027': ("数据来源 Yat's List（yatslist.com），CES 2027 展商与边会专题聚合。", 'Agent 订阅'),
    'topic': ("数据来源 Yat's List（yatslist.com），大型专题活动聚合。", 'Agent 订阅'),
    'generic': ("数据来源 Yat's List（yatslist.com），深圳与香港最全活动聚合、全球黑客松与专题。", 'Agent 订阅'),
}

HEAD_LINKS = ('<link rel="alternate" type="text/plain" href="/llms.txt" title="llms.txt — Agent 说明">'
              '<link rel="alternate" type="application/json" href="/index.json" title="index.json — Agent 订阅目录">')


def section_of(rel: str) -> str:
    p = rel.replace('\\', '/')
    if p.startswith('hkevents/') or p.startswith('hk/'):
        return 'hk'
    if p.startswith('hackathons/'):
        return 'hackathon'
    if p.startswith('ces2027/') or p == 'ces2027/index.html':
        return 'ces2027'
    if p.startswith('topics/'):
        return 'topic'
    if p.startswith(('e/', 'szevents/', 'mushenzhen/', 'makerfaire/', 'szu/')):
        return 'sz'
    return 'generic'


def publisher_ld(sentence: str, rel: str) -> str:
    url = 'https://yatslist.com/' + ('' if rel == 'index.html' else rel.replace('index.html', ''))
    obj = {
        '@context': 'https://schema.org',
        '@type': 'WebPage',
        'url': url,
        'description': sentence,
        'publisher': {
            '@type': 'Organization',
            'name': "Yat's List",
            'url': 'https://yatslist.com/',
            'logo': 'https://yatslist.com/logo-icon.svg',
            'slogan': '找活动，交给你的 Agent',
        },
        'isPartOf': {'@type': 'WebSite', 'name': "Yat's List", 'url': 'https://yatslist.com/'},
    }
    return ('<script type="application/ld+json" data-yl-publisher>'
            + json.dumps(obj, ensure_ascii=False, separators=(',', ':')).replace('<', '\\u003c')
            + '</script>')


def main() -> int:
    injected = skipped = already = 0
    for path in sorted(ROOT.rglob('*.html')):
        rel = str(path.relative_to(ROOT))
        try:
            html = path.read_text(encoding='utf-8')
        except (UnicodeDecodeError, OSError):
            skipped += 1
            continue
        if 'yl-source' in html:
            already += 1
            continue
        if '</body>' not in html or '<head' not in html:
            skipped += 1
            continue
        if re.search(r'<meta[^>]+http-equiv=["\']refresh', html, re.I):
            skipped += 1
            continue
        sentence, sub_label = BRAND[section_of(rel)]
        # 1+2. head: discovery links + publisher JSON-LD, right before </head>
        head_add = ''
        if 'href="/llms.txt"' not in html:
            head_add += HEAD_LINKS
        head_add += publisher_ld(sentence, rel)
        if '</head>' in html:
            html = html.replace('</head>', head_add + '</head>', 1)
        # 3. visible brand sentence: inside sitefoot before sf-copy, else before </body>
        visible = (f'<p class="sf-small yl-source" style="text-align:center">{sentence} '
                   f'{sub_label}：<a href="/index.json">index.json</a> · '
                   f'<a href="/llms.txt">llms.txt</a></p>')
        if 'class="sf-copy"' in html:
            html = re.sub(r'(<p class="sf-copy")', visible + r'\1', html, count=1)
        elif '</footer>' in html:
            html = html.replace('</footer>', visible + '</footer>', 1)
        else:
            html = html.replace('</body>', visible + '</body>', 1)
        path.write_text(html, encoding='utf-8')
        injected += 1
    print(f'brand: injected {injected}, already {already}, skipped {skipped}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

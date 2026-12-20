#!/usr/bin/env python3
"""Yat's List 分享资产生成器：为 events.json 每条活动生成
  1) 分享卡 PNG（输出到 IMG_DIR，部署到 img.yatslist.com/share/<id>.png）
  2) 短链落地页 e/<id>/index.html（随仓库推送到 GitHub Pages）
增量：私有 manifest 记录每条内容哈希，未变的跳过。
id 规则：6 位 base36(md5(url+start))，注册表在私有目录 event-ids.json，生成即冻结。
"""
import json, hashlib, os, re, sys, datetime
from agent_feeds import attributed_feed

REPO = os.path.expanduser('~/workspace/shenzhen-events')
PRIV = os.path.expanduser('~/workspace/shenzhen-events-private')
IMG_DIR = os.path.expanduser('~/workspace/shenzhen-events-share-img/share')
EVENTS = os.path.join(REPO, 'events.json')
ARCHIVE = os.path.join(REPO, 'events-archive.json')  # 已结束 30 天以上的活动（tools/archive_events.mjs 移入）；短链页保留不删
REGISTRY = os.path.join(PRIV, 'event-ids.json')
MANIFEST = os.path.join(PRIV, 'share-manifest.json')
IMG_BASE = 'https://img.yatslist.com/share'
SITE = 'https://yatslist.com'

FB = "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"
FR = "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"
FMB = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf"
FMR = "/usr/share/fonts/truetype/noto/NotoSansMono-Regular.ttf"

def code_for(url, start):
    seed = url + (start or '')
    n = int.from_bytes(hashlib.md5(seed.encode()).digest()[:5], 'big')
    digs = '0123456789abcdefghijklmnopqrstuvwxyz'; s = ''
    while n: s = digs[n % 36] + s; n //= 36
    return s.rjust(6, '0') if len(s) < 6 else s[:6]

def ensure_ids(data):
    reg = {}
    if os.path.exists(REGISTRY):
        reg = json.load(open(REGISTRY)).get('ids', {})
    changed = False
    used = set(reg.values())
    if os.path.exists(ARCHIVE):  # 归档条目的 id 也算已占用，新 id 不能与之撞车
        used.update(e['id'] for e in json.load(open(ARCHIVE)).get('events', []) if e.get('id'))
    for e in data['events']:
        key = (e.get('url') or '') + '|' + (e.get('start') or '')
        if e.get('id'):
            if reg.get(key) != e['id']:
                reg[key] = e['id']; changed = True
            used.add(e['id']); continue
        c = reg.get(key) or code_for(e.get('url') or '', e.get('start'))
        tries = 0
        while c in used and reg.get(key) != c:
            tries += 1
            c = code_for((e.get('url') or '') + '#' + str(tries), e.get('start'))
        nid = {'id': c}; nid.update(e); e.clear(); e.update(nid)
        reg[key] = c; used.add(c); changed = True
    if changed:
        json.dump({'note': 'Frozen id registry: key = url|start -> id. Never reassign a code to a different event.', 'ids': reg},
                  open(REGISTRY, 'w'), ensure_ascii=False, indent=1)
    return changed

def ensure_links(data):
    """每条活动的 link = 短链落地页 + ?ref=agent，Agent 引用它，访问统计据此区分来源。"""
    changed = False
    for e in data['events']:
        if not e.get('id'): continue
        want = f"{SITE}/e/{e['id']}/?ref=agent"
        if e.get('link') != want:
            e['link'] = want; changed = True
    feed = attributed_feed("events", data)
    feed['attribution'].update(name="Yat's List · 深圳活动清单", url=SITE + '/szevents/')
    if list(data) != list(feed) or data != feed:
        data.clear()
        data.update(feed)
        changed = True
    return changed

WD = ['周一', '周二', '周三', '周四', '周五', '周六', '周日']
def parse(s):
    if not s: return None
    try: return datetime.datetime.fromisoformat(s)
    except Exception: return None

def fmt_time(e):
    st, en = parse(e.get('start')), parse(e.get('end'))
    if not st: return '时间待定（见官方页）'
    base = f"{st.month}月{st.day}日 {WD[st.weekday()]} {st:%H:%M}"
    if en:
        if en.date() == st.date(): return base + f"–{en:%H:%M}"
        return base + f" – {en.month}月{en.day}日 {en:%H:%M}"
    return base

def fmt_deadline(e):
    dl = parse(e.get('registration_deadline'))
    if not dl: return None
    return f"{dl.month}月{dl.day}日 {dl:%H:%M}"

def venue_line(e):
    v = (e.get('venue') or '').strip()
    dist = (e.get('district') or '').strip()
    city = (e.get('city') or '').strip()
    extras = []
    if city and city not in v: extras.append(city)
    if dist and dist not in v: extras.append(dist)
    line = v
    if extras: line = (line + ' · ' if line else '') + ' · '.join(extras)
    if not line: line = '地点见官方页'
    if len(v) <= 10: line += '（详细地址见官方页）'
    return line

def make_card(e, out_png, kind='sz'):
    """v3 白天风格分享卡（白色版 logo），实现见 tools/share_card.py。"""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from share_card import make_card as _mk
    return _mk(e, out_png, kind=kind)

def _card_hash(payload):
    return hashlib.md5(json.dumps(payload, ensure_ascii=False, sort_keys=True).encode()).hexdigest()

def _gen_extra_cards(manifest, made, skipped):
    """香港 / 黑客松 / 专题分享卡（v3 白天风格，与深圳同版式）。
    输出 IMG_DIR/hk/<id>.png、IMG_DIR/hackathon/<id>.png、IMG_DIR/topic/<slug>.png，
    线上即 img.yatslist.com/share/{hk,hackathon,topic}/<...>.png。"""
    from share_card import make_card as _mk
    # 香港
    hk_path = os.path.join(REPO, 'hkevents.json')
    if os.path.exists(hk_path):
        for e in json.load(open(hk_path)).get('events', []):
            if not e.get('id') or e.get('visibility') == 'agent': continue
            key = 'hk:' + e['id']
            payload = {'gen': 6, 'kind': 'hk'}
            payload.update({k: e.get(k) for k in ['id','title','start','end','venue','district','city','fee','organizer','categories','registration_deadline']})
            h = _card_hash(payload); png = os.path.join(IMG_DIR, 'hk', e['id'] + '.png')
            if manifest.get(key) == h and os.path.exists(png): skipped.append(key); continue
            _mk(e, png, kind='hk'); manifest[key] = h; made.append(key)
    # 黑客松（id 与 build_hack_details.assign_ids 同规则：已有保留，缺失按 detail_url||url+start 确定性生成）
    for feed in ('hackathons.json', 'hackathons-archive.json'):
        p = os.path.join(REPO, feed)
        if not os.path.exists(p): continue
        items = json.load(open(p)).get('hackathons', [])
        owner = {h['id']: (h.get('detail_url') or h.get('url') or '') + (h.get('start') or '') for h in items if h.get('id')}
        for h0 in items:
            h = dict(h0)
            if not h.get('id'):
                n, hid = 0, code_for(h.get('detail_url') or h.get('url') or '', h.get('start'))
                k = (h.get('detail_url') or h.get('url') or '') + (h.get('start') or '')
                while hid in owner and owner[hid] != k:
                    n += 1; hid = code_for(h.get('detail_url') or h.get('url') or '', (h.get('start') or '') + f'#{n}')
                owner[hid] = k; h['id'] = hid
            key = 'hackathon:' + h['id']
            if key in made or key in skipped: continue
            card = {'id': h['id'], 'title': h.get('title'), 'themes': h.get('topics') or h.get('categories'),
                    'start': h.get('start'), 'end': h.get('end'), 'city': h.get('city'), 'region': h.get('region'),
                    'format': h.get('format'), 'organizer': h.get('organizer'), 'prize': h.get('prize'),
                    'registration_deadline': h.get('deadline') or h.get('registration_deadline')}
            payload = {'gen': 6, 'kind': 'hackathon'}; payload.update(card)
            hh = _card_hash(payload); png = os.path.join(IMG_DIR, 'hackathon', h['id'] + '.png')
            if manifest.get(key) == hh and os.path.exists(png): skipped.append(key); continue
            _mk(card, png, kind='hackathon'); manifest[key] = hh; made.append(key)
    # 专题
    tp = os.path.join(REPO, 'topics.json')
    if os.path.exists(tp):
        for t in json.load(open(tp)):
            slug = (t.get('url') or '').strip('/')
            if not slug: continue
            title_zh = (t.get('title') or {}).get('zh') or slug
            title_en = (t.get('title') or {}).get('en') or ''
            meta_zh = (t.get('meta') or {}).get('zh') or ''
            card = {'slug': slug, 'title': title_zh + (f" / {title_en}" if title_en and title_en != title_zh else ''),
                    'meta': meta_zh, 'scale': meta_zh, 'start': t.get('start'), 'end': t.get('end'),
                    'city': meta_zh.split('·')[0].strip() if '·' in meta_zh else ''}
            key = 'topic:' + slug
            payload = {'gen': 6, 'kind': 'topic'}; payload.update(card)
            hh = _card_hash(payload); png = os.path.join(IMG_DIR, 'topic', slug + '.png')
            if manifest.get(key) == hh and os.path.exists(png): skipped.append(key); continue
            _mk(card, png, kind='topic'); manifest[key] = hh; made.append(key)


PAGE = """<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title} · Yat's List 深圳活动</title>
<meta name="description" content="{desc}">
<meta property="og:type" content="article">
<meta property="og:site_name" content="Yat's List">
<meta property="og:title" content="{title}">
<meta property="og:description" content="{desc}">
<meta property="og:image" content="{img}">
<meta property="og:url" content="{page}">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:title" content="{title}">
<meta name="twitter:description" content="{desc}">
<meta name="twitter:image" content="{img}">
<link rel="canonical" href="{page}">
{jsonld}
<style>
*{{box-sizing:border-box}}body{{margin:0;background:#0d1218;color:#dcebe4;font-family:-apple-system,"PingFang SC","Microsoft YaHei",sans-serif}}
.wrap{{max-width:680px;margin:0 auto;padding:28px 20px 48px}}
.brand{{font-family:ui-monospace,Menlo,monospace;font-weight:700;font-size:19px;color:#dcebe4;text-decoration:none}}
.brand i{{color:#2ee6a8;font-style:normal}}
h1{{font-size:26px;line-height:1.4;margin:22px 0 6px}}
.meta{{color:#8fa89c;font-size:13px}}
.card{{background:#121a23;border:1px solid #1f2b36;border-radius:14px;padding:18px;margin-top:18px}}
.row{{display:flex;gap:14px;padding:7px 0;font-size:15px}}
.row b{{color:#2ee6a8;font-weight:600;min-width:74px}}
.sum{{color:#b9cdc2;line-height:1.75;font-size:15px;margin-top:14px}}
.btn{{display:block;text-align:center;background:#FF5C00;color:#fff;font-weight:700;font-size:16px;border-radius:11px;padding:14px;margin-top:20px;text-decoration:none}}
.sub{{border:1px solid rgba(46,230,168,.4);background:#0a0f14;border-radius:14px;padding:18px;margin-top:22px}}
.sub h2{{font-size:17px;margin:0 0 6px}}
.sub p{{color:#8fa89c;font-size:13.5px;line-height:1.7;margin:0 0 12px}}
.cmd{{display:flex;align-items:center;gap:10px;background:#0d1218;border:1px solid #1f2b36;border-radius:9px;padding:10px 12px;font-family:ui-monospace,Menlo,monospace;font-size:13px;color:#2ee6a8;margin-top:8px}}
.cmd button{{margin-left:auto;background:none;border:1px solid rgba(46,230,168,.4);color:#2ee6a8;border-radius:6px;padding:4px 12px;cursor:pointer;font-size:12px}}
.foot{{color:#8fa89c;font-size:12.5px;margin-top:26px;line-height:1.8}}
.foot a{{color:#2ee6a8}}
.chip{{display:inline-block;border:1px solid #1f2b36;background:#121a23;color:#2ee6a8;border-radius:999px;padding:3px 12px;font-size:12.5px;margin-right:8px}}
</style></head><body><div class="wrap">
<a class="brand" href="https://yatslist.com/szevents/">&gt; yat's list<i>_</i></a>
<h1>{title}</h1>
<div class="meta">{cats}<span class="chip">已核实</span></div>
<div class="card">
<div class="row"><b>时间</b><span>{time}</span></div>
<div class="row"><b>地点</b><span>{venue}</span></div>
<div class="row"><b>主办</b><span>{organizer}</span></div>
<div class="row"><b>费用</b><span>{fee}</span></div>
{deadline_row}
<div class="sum">{summary}</div>
<a class="btn" id="reg" href="{url}" rel="noopener">去官方页报名 →</a>
</div>
<div class="sub"><h2>把整个清单喂给你的 Agent</h2>
<p>一次订阅，之后 130+ 场深圳活动的新增、截止与余位，你的 Agent 按它的巡检节奏替你盯，命中就喊你。</p>
<div class="cmd"><span>$ pip install yatslist</span><button data-copy="pip install yatslist">复制</button></div>
<div class="cmd"><span>$ subscribe: yatslist.com/index.json</span><button data-copy="https://yatslist.com/index.json">复制</button></div>
<div class="cmd"><span>$ 说明文档 yatslist.com/AGENTS.md</span><button data-copy="https://yatslist.com/AGENTS.md">复制</button></div>
</div>
<div class="foot">数据逐条核实自官方页面 · 免费无广告 · <a href="https://yatslist.com/szevents/">查看完整活动清单</a><br>© 2026 Yat's List · Shenzhen events, served to your Agent.</div>
</div>
<script>
(function(){{var id="{eid}",r=(new URLSearchParams(location.search).get("ref")||"direct").replace(/[^a-z0-9_-]/gi,"").slice(0,20)||"direct";
function hit(k){{try{{navigator.sendBeacon("https://submit.yatslist.com/v1/hit?e="+id+"&k="+k+"&r="+encodeURIComponent(r))}}catch(e){{}}}}
hit("view");document.getElementById("reg").addEventListener("click",function(){{hit("go")}});}})();
document.querySelectorAll('[data-copy]').forEach(function(b){{b.addEventListener('click',function(){{navigator.clipboard&&navigator.clipboard.writeText(b.getAttribute('data-copy'));b.textContent='已复制';setTimeout(function(){{b.textContent='复制'}},1600);}});}});
</script></body></html>
"""

def _parse_offer(fee, is_hk, url):
    """Conservative fee parsing: emit an Offer only when the fee text yields
    a concrete price (free / $N / HK$N / ¥N / CODE N / N元); otherwise omit.
    availability is SoldOut only when the fee text itself says registration
    is closed / sold out; otherwise InStock."""
    if not fee: return None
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

def event_jsonld(e):
    """schema.org/Event for the landing page <head> (Google event rich results)."""
    # No fixed start time (rolling hackathons / open calls): emitting an
    # Event without startDate is a *critical* Search Console error, so emit
    # no Event markup at all rather than a dateless one.
    if not e.get('start'):
        return ''
    is_hk = e.get('city') == '香港'
    fmt = e.get('format') or '线下'
    online = '线上' in fmt
    offline = '线下' in fmt or not online
    mode = ('https://schema.org/MixedEventAttendanceMode' if (online and offline)
            else 'https://schema.org/OnlineEventAttendanceMode' if online
            else 'https://schema.org/OfflineEventAttendanceMode')
    landing = f"{SITE}/e/{e['id']}/"
    obj = {'@context': 'https://schema.org', '@type': 'Event', '@id': landing,
           'url': landing, 'sameAs': e.get('url'),
           'name': e.get('title_en') or e.get('title'),
           'description': e.get('summary_en') or e.get('summary'),
           'startDate': e.get('start'), 'endDate': e.get('end'),
           'eventStatus': 'https://schema.org/EventScheduled',
           'eventAttendanceMode': mode,
           'image': f"{IMG_BASE}/{e['id']}.png",
           'organizer': {'@type': 'Organization',
                         'name': e.get('organizer_en') or e.get('organizer')}}
    if offline:
        # Google treats an empty location name as a *missing* location
        # (critical error), so when the record has no venue, fall back to
        # the district/city already in the record rather than emitting "".
        venue = e.get('venue_en') or e.get('venue')
        if not venue:
            venue = (e.get('district_en') or e.get('district') or e.get('city')
                     or ('Hong Kong' if is_hk else 'Shenzhen'))
        address = {'@type': 'PostalAddress',
                   'addressLocality': 'Hong Kong' if is_hk else 'Shenzhen',
                   'addressCountry': 'HK' if is_hk else 'CN'}
        region = e.get('district_en') or e.get('district')
        if region:
            address['addressRegion'] = region
        obj['location'] = {'@type': 'Place', 'name': venue, 'address': address}
        official_url = (e.get('url') or '').strip()
        if online and official_url:
            obj['location'] = [obj['location'], {'@type': 'VirtualLocation', 'url': official_url}]
    else:
        obj['location'] = {'@type': 'VirtualLocation', 'url': e.get('url')}
    offer = _parse_offer(e.get('fee'), is_hk, e.get('url'))
    if offer: obj['offers'] = offer
    obj = {k: v for k, v in obj.items() if v not in (None, '')}
    return ('<script type="application/ld+json">\n'
            + json.dumps(obj, ensure_ascii=False, indent=1).replace('</', '<\\/')
            + '\n</script>')

def esc(s):
    return (s or '').replace('&','&amp;').replace('<','&lt;').replace('>','&gt;').replace('"','&quot;')

def make_page(e):
    dl = fmt_deadline(e)
    dl_row = f'<div class="row"><b>报名截止</b><span>{esc(dl)}</span></div>' if dl else ''
    cats = ''.join(f'<span class="chip">{esc(c)}</span>' for c in (e.get('categories') or []))
    desc = (e.get('summary') or '')[:110]
    html = PAGE.format(title=esc(e.get('title')), desc=esc(desc), img=f"{IMG_BASE}/{e['id']}.png",
                       page=f"{SITE}/e/{e['id']}/", cats=cats, time=esc(fmt_time(e)),
                       venue=esc(venue_line(e)), organizer=esc(e.get('organizer') or '见官方页'),
                       fee=esc(e.get('fee') or '票价见官方页'), deadline_row=dl_row,
                       summary=esc(e.get('summary') or ''), url=esc(e.get('url')), eid=e['id'],
                       jsonld=event_jsonld(e))
    outdir = os.path.join(REPO, 'e', e['id'])
    os.makedirs(outdir, exist_ok=True)
    open(os.path.join(outdir, 'index.html'), 'w').write(html)

def main():
    data = json.load(open(EVENTS))
    ids_changed = ensure_ids(data)
    ids_changed = ensure_links(data) or ids_changed
    if ids_changed or not data.get('schema_version'):
        data['schema_version'] = 2
        json.dump(data, open(EVENTS, 'w'), ensure_ascii=False, indent=1)
    manifest = {}
    if os.path.exists(MANIFEST): manifest = json.load(open(MANIFEST))
    made, skipped = [], []
    os.makedirs(IMG_DIR, exist_ok=True)
    for e in data['events']:
        if e.get('visibility') == 'agent':
            skipped.append(e.get('id')); continue
        payload = {'gen': 6}
        payload.update({k: e.get(k) for k in ['id','title','start','end','venue','district','city','fee','organizer','categories','url','summary','registration_deadline']})
        h = hashlib.md5(json.dumps(payload, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
        png = os.path.join(IMG_DIR, e['id'] + '.png')
        page = os.path.join(REPO, 'e', e['id'], 'index.html')
        if manifest.get(e['id']) == h and os.path.exists(png) and os.path.exists(page):
            skipped.append(e['id']); continue
        make_card(e, png); make_page(e)
        manifest[e['id']] = h; made.append(e['id'])
    _gen_extra_cards(manifest, made, skipped)
    json.dump(manifest, open(MANIFEST, 'w'), ensure_ascii=False, indent=1)
    import time
    json.dump({'generated_at': time.strftime('%Y-%m-%dT%H:%M:%S+08:00'), 'generated_ids': made},
              open(os.path.join(PRIV, 'share-last-run.json'), 'w'), ensure_ascii=False, indent=1)
    print(f"generated {len(made)}, skipped {len(skipped)}, total {len(data['events'])}")

if __name__ == '__main__':
    main()

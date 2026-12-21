#!/usr/bin/env python3
"""Regenerate sitemap.xml for yatslist.com.

Sources:
- Top/list pages: static list below (all verified live 2026-11-29).
- Event detail pages: /e/<id>/ for every entry in local events.json whose page exists
  and /hkevents/e/<id>/ for each Hong Kong event.
  Also writes e/ids.json (ids with an /e/<id>/ page) for the /szevents/ title links.
- Hackathon detail pages: /hackathons/h/ and /hackathons/h/<id>/ (tools/build_hack_details.py).
- Talks full-text pages: note_url of every item in live talks.json.

Run after build_share.py, before pushing. Output: <repo-root>/sitemap.xml
"""
import json
from datetime import datetime, timezone, timedelta
from pathlib import Path
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parent.parent
BASE = "https://yatslist.com"
CST = timezone(timedelta(hours=8))
TODAY = datetime.now(CST).strftime("%Y-%m-%d")

# (path, changefreq, priority)
TOP_PAGES = [
    ("/", "daily", "1.0"),
    ("/szevents/", "daily", "1.0"),
    ("/hkevents/", "daily", "0.9"),
    ("/hackathons/", "daily", "0.9"),
    ("/mushenzhen/", "daily", "0.8"),
    ("/topics/", "weekly", "0.7"),
    ("/subscribe/", "weekly", "0.7"),
    ("/submit/", "monthly", "0.6"),
    ("/talks/", "daily", "0.8"),
    ("/talks/tw/", "daily", "0.6"),
    ("/talks/en/", "daily", "0.6"),
    ("/talks/ja/", "daily", "0.6"),
    ("/talks/ko/", "daily", "0.6"),
    ("/talks/hi/", "daily", "0.6"),
    ("/talks/ru/", "daily", "0.6"),
    ("/notes/", "weekly", "0.6"),
    ("/spaces/", "weekly", "0.6"),
    ("/szexpat/", "daily", "0.7"),
    ("/xlist/", "daily", "0.7"),
    ("/tglist/", "weekly", "0.6"),
    ("/remote/", "daily", "0.6"),
    ("/nomadlist/", "weekly", "0.6"),
    ("/bbw/", "daily", "0.6"),
    ("/ces2027/", "weekly", "0.8"),
    ("/chtf/", "weekly", "0.6"),
    ("/vps/", "weekly", "0.5"),
    ("/claudeteam/", "weekly", "0.5"),
    ("/altruists/", "weekly", "0.5"),
    ("/flashnews/", "daily", "0.5"),
    ("/szu/", "daily", "0.6"),
    ("/yangmao/", "daily", "0.5"),
    ("/gowest/", "weekly", "0.6"),
    ("/policy/", "weekly", "0.6"),
    ("/problems/", "weekly", "0.6"),
    ("/agentic-access/", "weekly", "0.6"),
    ("/skills/", "weekly", "0.6"),
    ("/status/", "daily", "0.6"),
    ("/about/", "monthly", "0.6"),
    ("/en/", "daily", "0.6"),
]


def main():
    urls = {}  # loc -> (lastmod, changefreq, priority)

    for path, freq, prio in TOP_PAGES:
        urls[BASE + path] = (TODAY, freq, prio)

    # Event detail pages from local events.json
    ev_path = ROOT / "events.json"
    data = json.loads(ev_path.read_text(encoding="utf-8"))
    ev_lastmod = (data.get("updated_at") or TODAY)[:10]
    n_events = 0
    page_ids = []  # /e/<id>/ pages present in the repo (build_share.py skips agent-only items)
    for e in data.get("events", []):
        eid = e.get("id")
        if eid and (ROOT / "e" / eid / "index.html").exists():
            urls[f"{BASE}/e/{eid}/"] = (ev_lastmod, "weekly", "0.7")
            page_ids.append(eid)
            n_events += 1
    # /szevents/ links a card title to /e/<id>/ only when the id is listed here, else to the official page
    arc_path = ROOT / "events-archive.json"
    arc = json.loads(arc_path.read_text(encoding="utf-8")).get("events", []) if arc_path.exists() else []
    page_ids += [e["id"] for e in arc if e.get("id") and (ROOT / "e" / e["id"] / "index.html").exists()]
    # ended archive pages stay indexed (low priority) so their search weight is kept
    for e in arc:
        eid = e.get("id")
        loc = f"{BASE}/e/{eid}/"
        if eid and loc not in urls and (ROOT / "e" / eid / "index.html").exists():
            urls[loc] = ((e.get("end") or e.get("start") or ev_lastmod)[:10], "monthly", "0.4")
    (ROOT / "e" / "ids.json").write_text(
        json.dumps({"ids": sorted(set(page_ids))}, separators=(",", ":")) + "\n", encoding="utf-8")

    hk = json.loads((ROOT / "hkevents.json").read_text())
    updated = (hk.get("updated_at") or TODAY)[:10]
    urls[BASE + "/hkevents/e/"] = (updated, "daily", "0.6")
    for e in hk["events"]:
        urls[f"{BASE}/hkevents/e/{e['id']}/"] = (updated, "weekly", "0.7")
        n_events += 1
    hk_arc_path = ROOT / "hkevents-archive.json"
    hk_arc = json.loads(hk_arc_path.read_text()).get("events", []) if hk_arc_path.exists() else []
    for e in hk_arc:
        loc = f"{BASE}/hkevents/e/{e['id']}/"
        if loc not in urls and (ROOT / "hkevents" / "e" / e["id"] / "index.html").exists():
            urls[loc] = ((e.get("end") or e.get("start") or updated)[:10], "monthly", "0.4")

    # Hackathon detail pages from tools/build_hack_details.py (open + archived)
    hack = json.loads((ROOT / "hackathons.json").read_text())
    hack_updated = (hack.get("updated_at") or TODAY)[:10]
    urls[BASE + "/hackathons/h/"] = (hack_updated, "daily", "0.6")
    arch_path = ROOT / "hackathons-archive.json"
    hack_arch = json.loads(arch_path.read_text())["hackathons"] if arch_path.exists() else []
    n_hacks = 0
    for i, h in enumerate(hack["hackathons"] + hack_arch):
        hid = h.get("id")
        loc = f"{BASE}/hackathons/h/{hid}/"
        if hid and loc not in urls and (ROOT / "hackathons" / "h" / hid / "index.html").exists():
            open_item = i < len(hack["hackathons"])
            urls[loc] = (hack_updated, "weekly" if open_item else "monthly", "0.6" if open_item else "0.4")
            n_hacks += 1

    talks = json.loads((ROOT / "talks.json").read_text())
    n_talks = 0
    for it in talks if isinstance(talks, list) else talks["talks"]:
        note = it.get("note_url")
        if note:
            loc = BASE + note if note.startswith("/") else note
            urls[loc] = ((it.get("date") or TODAY)[:10], "monthly", "0.6")
            n_talks += 1

    lines = ['<?xml version="1.0" encoding="UTF-8"?>',
             '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for loc in sorted(urls):
        lastmod, freq, prio = urls[loc]
        lines.append("  <url>")
        lines.append(f"    <loc>{escape(loc)}</loc>")
        lines.append(f"    <lastmod>{lastmod}</lastmod>")
        lines.append(f"    <changefreq>{freq}</changefreq>")
        lines.append(f"    <priority>{prio}</priority>")
        lines.append("  </url>")
    lines.append("</urlset>")

    out = ROOT / "sitemap.xml"
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"sitemap.xml: {len(urls)} URLs "
          f"(top {len(TOP_PAGES)}, events {n_events}, hackathons {n_hacks}, talks {n_talks})")


if __name__ == "__main__":
    main()

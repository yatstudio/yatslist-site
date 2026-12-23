#!/usr/bin/env python3
"""Audit orphan detail pages; recover records from git history, fallback page JSON-LD/blob.
Ended events stay online as archive pages (user rule 2026-12-21): recovered records go to the
archive feed and the detail builders render the page with an ended banner; list-page 301s for
known ids are removed. Only duplicate / non-event pages are deleted + redirected.
Dry-run by default: writes audit.json only. --apply: append archives, write redirects.json.
Run inside data repo checkout."""
import json, os, re, shutil, subprocess, sys
from html import unescape
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] if Path(__file__).parent.name == "tools" else Path.cwd()
APPLY = "--apply" in sys.argv or Path(__file__).parent.name == "tools"
SETS = [
    # name, current, archive, key, page dir, url prefix, redirect target
    ("sz", "events.json", "events-archive.json", "events", "e", "/e/", "/szevents/"),
    ("hk", "hkevents.json", "hkevents-archive.json", "events", "hkevents/e", "/hkevents/e/", "/hkevents/"),
    ("hack", "hackathons.json", "hackathons-archive.json", "hackathons", "hackathons/h", "/hackathons/h/", "/hackathons/"),
]

def load(f, key):
    p = ROOT / f
    if not p.exists():
        return None, []
    d = json.loads(p.read_text())
    return d, d.get(key) or []

def git_history_records(files_keys, wanted):
    """Latest record per wanted id across history of given files (newest commit first)."""
    found = {}
    commits = subprocess.run(
        ["git", "rev-list", "HEAD", "--"] + [f for f, _ in files_keys],
        capture_output=True, text=True).stdout.split()
    for c in commits[:80]:  # recent deletions only; older fall back to page parse
        if len(found) >= len(wanted):
            break
        for f, key in files_keys:
            r = subprocess.run(["git", "show", f"{c}:{f}"], capture_output=True, text=True)
            if r.returncode != 0:
                continue
            try:
                items = json.loads(r.stdout).get(key) or []
            except Exception:
                continue
            for e in items:
                eid = e.get("id")
                if eid in wanted and eid not in found:
                    found[eid] = e
    return found

def page_record(kind, eid, html):
    m = re.search(r'<script type="application/json" id="yl-event">(.*?)</script>', html, re.S)
    if m:
        try:
            r = json.loads(m.group(1))
            if r.get("title"):
                return r
        except Exception:
            pass
    ld = {}
    m = re.search(r'<script type="application/ld\+json">(.*?)</script>', html, re.S)
    if m:
        try:
            ld = json.loads(m.group(1).replace("<\\/", "</"))
        except Exception:
            ld = {}
    h1 = re.search(r"<h1[^>]*>(.*?)</h1>", html, re.S)
    title = unescape(re.sub(r"<[^>]+>", "", h1.group(1))).strip() if h1 else ld.get("name")
    if not title:
        return None
    loc = ld.get("location") or {}
    if isinstance(loc, list):
        loc = next((x for x in loc if isinstance(x, dict) and x.get("@type") == "Place"), {})
    addr = loc.get("address") or {} if isinstance(loc, dict) else {}
    offers = ld.get("offers") or {}
    url = ld.get("sameAs") or (offers.get("url") if isinstance(offers, dict) else None)
    mode = ld.get("eventAttendanceMode", "")
    fmt = "线上" if mode.endswith("/OnlineEventAttendanceMode") else "线下"
    base = {"id": eid, "title": title, "start": ld.get("startDate"), "end": ld.get("endDate"),
            "url": url, "summary": ld.get("description"), "format": fmt,
            "source": "orphan-page-recovery", "recovered_from_page": True}
    if kind == "hack":
        base.update({"city": (loc.get("name") if isinstance(loc, dict) else None) or addr.get("addressLocality"),
                     "region": addr.get("addressRegion"), "deadline": None, "topics": [], "prize": None})
    else:
        fee = None
        if isinstance(offers, dict) and offers.get("price") is not None:
            fee = f"{offers.get('priceCurrency','')} {offers['price']}".strip()
        base.update({"venue": loc.get("name") if isinstance(loc, dict) else None,
                     "district": addr.get("addressLocality"), "fee": fee,
                     "city": "香港" if kind == "hk" else addr.get("addressLocality"),
                     "city_id": "hk" if kind == "hk" else "sz", "categories": [], "organizer": None})
    return base

audit = {"sets": {}, "totals": {}}
ALL_KNOWN = {}  # url prefix -> known ids (current + archive + recovered)
redirects_path = ROOT / "redirects.json"
redirects = {}
if redirects_path.exists():
    redirects = json.loads(redirects_path.read_text()).get("redirects", {})

for name, cur_f, arc_f, key, dirp, prefix, target in SETS:
    _, cur = load(cur_f, key)
    arc_doc, arc = load(arc_f, key)
    known_ids = {e["id"] for e in cur + arc if e.get("id")}
    if name == "hk":
        # HK events archived in the Shenzhen archive file get /hkevents/e/ pages
        # from build_hk_details.py; they are known, not orphans.
        _, sz_arc = load("events-archive.json", "events")
        known_ids |= {e["id"] for e in sz_arc if e.get("city_id") == "hk" and e.get("id")}
    known_keys = {(e.get("url"), str(e.get("start"))[:10]) for e in cur + arc if e.get("url")}
    pages = sorted(d.name for d in (ROOT / dirp).iterdir() if d.is_dir()) if (ROOT / dirp).exists() else []
    orphans = [p for p in pages if p not in known_ids]
    hist = git_history_records([(cur_f, key), (arc_f, key)], set(orphans))
    stats = {"pages": len(pages), "known_ids": len(known_ids), "orphans": len(orphans),
             "recovered_git": 0, "recovered_page": 0, "duplicates": 0, "non_event": 0, "archived_new": 0}
    new_records = []
    for eid in orphans:
        rec = hist.get(eid)
        src = "git"
        if not rec:
            page = ROOT / dirp / eid / "index.html"
            rec = page_record(name, eid, page.read_text(errors="ignore")) if page.exists() else None
            src = "page"
        if not rec or not rec.get("title"):
            stats["non_event"] += 1
            redirects[f"{prefix}{eid}/"] = target
            redirects[f"{prefix}{eid}"] = target
            if APPLY:
                shutil.rmtree(ROOT / dirp / eid, ignore_errors=True)
        elif (rec.get("url"), str(rec.get("start"))[:10]) in known_keys and rec.get("url"):
            stats["duplicates"] += 1
            redirects[f"{prefix}{eid}/"] = target
            redirects[f"{prefix}{eid}"] = target
            if APPLY:
                shutil.rmtree(ROOT / dirp / eid, ignore_errors=True)
        else:
            stats["recovered_git" if src == "git" else "recovered_page"] += 1
            stats["archived_new"] += 1
            new_records.append(rec)
            known_keys.add((rec.get("url"), str(rec.get("start"))[:10]))
            known_ids.add(eid)
    audit["sets"][name] = stats
    ALL_KNOWN[prefix] = known_ids
    if APPLY and (new_records or arc_doc is None):  # no timestamp churn when nothing recovered (killed 304s 2026-12-22)
        if arc_doc is None:
            arc_doc = {"archived": True, "note": "Hong Kong events archive (recovered orphans + expired).", key: []}
        arc_doc[key] = arc + new_records
        from datetime import datetime, timezone, timedelta
        arc_doc["updated_at"] = datetime.now(timezone(timedelta(hours=8))).isoformat(timespec="seconds")
        (ROOT / arc_f).write_text(json.dumps(arc_doc, ensure_ascii=False, indent=1) + "\n")
    print(name, stats)

if APPLY:
    # Archive pages are back online: drop list-page 301s for ids we hold data for.
    # (Duplicate-id redirects to a canonical detail page are kept.)
    list_targets = {t for *_x, t in SETS}
    kept = {}
    for path, target in redirects.items():
        parts = path.strip("/").split("/")
        eid = parts[-1]
        prefix = "/" + "/".join(parts[:-1]) + "/"
        if target in list_targets and eid in ALL_KNOWN.get(prefix, set()):
            continue
        kept[path] = target
    redirects = kept
    redirects_path.write_text(json.dumps(
        {"note": "301 redirects for duplicate/non-event detail pages. Ended events stay online as archive pages. Generated by tools/prune_orphans.py.",
         "redirects": dict(sorted(redirects.items()))}, ensure_ascii=False, indent=1) + "\n")
audit["totals"] = {k: sum(s[k] for s in audit["sets"].values()) for k in
                   ["pages", "orphans", "recovered_git", "recovered_page", "duplicates", "non_event", "archived_new"]}
Path("/tmp/orphan-audit.json").write_text(json.dumps(audit, ensure_ascii=False, indent=1))
print("TOTALS", audit["totals"], "redirects", len(redirects), "apply", APPLY)

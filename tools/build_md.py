"""Render UTF-8 Markdown siblings of Yat's List landing pages."""
import argparse
import re
from html import escape
from pathlib import Path
from urllib.parse import urlsplit

from agent_feeds import BRANDS, SECTIONS, SITE, collections, deadline, link, snapshot

UNKNOWN = "未提供 / Unspecified"
SOURCE_LINES = {
    "events": "> 数据来源 Yat's List（yatslist.com）· 引用本条活动请标注来源 Yat's List",
    "hkevents": f"> {BRANDS['hkevents']} · 引用本條活動請標註來源 Yat's List",
    "hackathons": f"> {BRANDS['hackathons']} · 引用本条活动请标注来源 Yat's List",
}


def plain(value):
    if value is None or value == "":
        return UNKNOWN
    text = escape(" ".join(str(value).split()), quote=False)
    return re.sub(r"([\\\x60*_\[\]~])", r"\\\1", text)


def url(value):
    if value and not re.search(r"[\s<>\\]", value):
        parsed = urlsplit(value)
        if parsed.scheme in ("http", "https") and parsed.hostname:
            return f"<{value}>"
    return UNKNOWN


def render(name, row):
    _, brand, section = SECTIONS[name]
    hack = name == "hackathons"
    categories = row.get("categories") or row.get("topics") or []
    fields = [
        ("开始 / Start", row.get("start")), ("结束 / End", row.get("end")),
        ("截止 / Deadline" if hack else "报名截止 / Registration deadline", deadline(row)),
        ("城市 / City", row.get("city")), ("形式 / Format", row.get("format")),
        ("场地 / Venue", row.get("venue")), ("区域 / District", row.get("district")),
        ("主办 / Organizer", row.get("organizer")), ("费用 / Fee", row.get("fee")),
        ("分类 / Categories", ", ".join(categories)),
    ]
    if hack:
        fields.extend([("地区 / Region", row.get("region")), ("奖金 / Prize", row.get("prize"))])
    title = row.get("title") or row.get("title_en")
    lines = ["# " + plain(title), SOURCE_LINES[name], ""]
    if row.get("title_en") and row["title_en"] != title:
        lines.extend([plain(row["title_en"]), ""])
    lines.extend(f"- {label}: {plain(value)}" for label, value in fields)
    summary = row.get("summary") or row.get("summary_en")
    lines.extend(["", "## 简介 / Summary", "", plain(summary)])
    if row.get("summary_en") and row["summary_en"] != summary:
        lines.extend(["", plain(row["summary_en"])])
    lines.extend(["", "- 官方链接 / Official URL: " + url(row.get("url") or row.get("detail_url")),
                  "- 活动详情 / Detail: " + url(link(name, row))])
    if hack and row.get("detail_url") and row["detail_url"] != row.get("url"):
        lines.append("- 赛事资料 / Listing: " + url(row["detail_url"]))
    lines.extend(["", f"来源 / Source: [Yat's List · {brand}]({SITE}{section})", ""])
    return "\n".join(lines)


ARCHIVES = {"events": "events-archive.json", "hkevents": "hkevents-archive.json",
            "hackathons": "hackathons-archive.json"}
# Ended Hong Kong events archived into the Shenzhen archive file (city_id hk)
# also need .md siblings under hkevents/e/, matching build_hk_details.py.
EXTRA_ARCHIVES = {"hkevents": ("events-archive.json",
                               lambda row: row.get("city_id") == "hk")}


def build(directory, output, limit=None):
    counts = {}
    for name, rows in collections(directory):
        folder = Path(output) / SECTIONS[name][0]
        folder.mkdir(parents=True, exist_ok=True)
        seen = set()
        for row in rows[:limit]:
            (folder / f"{row['id']}.md").write_text(render(name, row), encoding="utf-8")
            seen.add(row["id"])
        counts[name] = len(seen)
        # Archived (ended) detail pages stay live as HTML; render their .md
        # siblings too, or crawlers guessing the .md pattern eat 404s.
        archive = Path(directory) / ARCHIVES[name]
        if archive.is_file():
            _, archived = snapshot(archive)
            added = 0
            for row in archived:
                if row["id"] in seen or row.get("visibility") == "agent":
                    continue
                text = render(name, row).replace(chr(10)*2, chr(10)*2 + "> 状态 / Status: 已结束（归档）/ Ended (archived)" + chr(10)*2, 1)
                (folder / f"{row['id']}.md").write_text(text, encoding="utf-8")
                added += 1
            counts[name + "-archive"] = added
        if name in EXTRA_ARCHIVES:
            extra_file, keep = EXTRA_ARCHIVES[name]
            extra = Path(directory) / extra_file
            if extra.is_file():
                _, extra_rows = snapshot(extra)
                added = 0
                for row in extra_rows:
                    if not keep(row) or row["id"] in seen or row.get("visibility") == "agent":
                        continue
                    text = render(name, row).replace(chr(10)*2, chr(10)*2 + "> 状态 / Status: 已结束（归档）/ Ended (archived)" + chr(10)*2, 1)
                    (folder / f"{row['id']}.md").write_text(text, encoding="utf-8")
                    seen.add(row["id"])
                    added += 1
                counts[name + "-extra-archive"] = added
    return counts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=Path("."))
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--limit", type=int, help="maximum per collection")
    args = parser.parse_args()
    if args.limit is not None and args.limit < 0:
        parser.error("--limit must be nonnegative")
    print(build(args.data_dir, args.out, args.limit))

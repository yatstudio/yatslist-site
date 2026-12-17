"""Shared conventions for the three local Yat's List feeds."""
import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import NamedTemporaryFile

LOCAL = timezone(timedelta(hours=8))
SITE = "https://yatslist.com"
SECTIONS = {
    "events": ("e", "深圳活动清单", "/szevents/"),
    "hkevents": ("hkevents/e", "香港活動清單", "/hkevents/"),
    "hackathons": ("hackathons/h", "全球黑客松", "/hackathons.html"),
}


def instant(value):
    if not isinstance(value, str):
        return None
    try:
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return result if result.tzinfo else result.replace(tzinfo=LOCAL)


def snapshot(path):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if isinstance(data, list):
        rows = data
    elif isinstance(data, dict):
        rows = data.get("events", data.get("hackathons"))
    else:
        rows = None
    if not isinstance(rows, list):
        raise ValueError(f"{path}: expected events or hackathons array")
    ids = set()
    for row in rows:
        key = row.get("id") if isinstance(row, dict) else None
        if not isinstance(key, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", key) or key in ids:
            raise ValueError(f"{path}: missing, unsafe or duplicate id {key!r}")
        ids.add(key)
    return data, rows


def collections(directory):
    for name in SECTIONS:
        _, rows = snapshot(Path(directory) / (name + ".json"))
        yield name, [row for row in rows if row.get("visibility") != "agent"]


def deadline(row):
    return row.get("registration_deadline") or row.get("deadline")


def link(name, row):
    return row.get("link") or f"{SITE}/{SECTIONS[name][0]}/{row['id']}/?ref=agent"


def replace_text(path, content):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False, mode="w", encoding="utf-8") as tmp:
        temp = Path(tmp.name)
        try:
            tmp.write(content)
            tmp.close()
            temp.chmod(path.stat().st_mode & 0o777 if path.exists() else 0o644)
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)

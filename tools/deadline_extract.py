"""Extract explicit registration cutoffs, retaining the source's precision."""
import argparse
import json
import re
import unicodedata
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

from agent_feeds import LOCAL, instant, replace_text, snapshot

MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()
MONTH = r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sept?(?:ember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\.?"
DAY = r"\d{1,2}(?:st|nd|rd|th)?"
DATE = rf"""(?<![\d./-])(?P<day>
    (?:\d{{4}}\s*年\s*)?\d{{1,2}}\s*月\s*\d{{1,2}}(?:\s*[日号號]|(?!\d|\s*[日号號]))
    |(?:\d{{4}}[-/.])?\d{{1,2}}[-/.]\d{{1,2}}
    |(?:{MONTH}\s+{DAY}|{DAY}\s+{MONTH})(?:,?\s+\d{{4}})?
)(?:(?<=[日号號])|(?!\d|[./-]\d))"""
CLOCK = r"""(?:[\s,]*(?:at\s+|T|于|於)?(?P<ampm>上午|下午|晚上|晚|中午)?
    \s*(?P<hour>\d{1,2})\s*(?:(?::|点|點|时|時)\s*(?P<minute>\d{2})\s*分?(?::(?P<second>\d{2}))?
    |[点點时時]|(?=\s*[ap]m\b))\s*(?P<meridian>[ap]m\b)?
    (?:\s*\(?(?P<zone>Z\b|HKT\b|北京时间|香港時間|香港时间|(?:GMT|UTC)?[+-]\d{1,2}(?::?\d\d)?|UTC\b|GMT\b)\)?)?
)?"""
STAMP = DATE + CLOCK
SIGNUP = r"(?:报名|報名|注册|註冊|登記|登记)"
CUTOFF = rf"(?:{SIGNUP}\s*(?:截止|截至|结束|結束)(?:时间|時間|日期|日)?|截止\s*{SIGNUP}|{SIGNUP}至)"
LABEL = rf"""(?:{CUTOFF}|\b(?:registration|sign[- ]?up|enrol(?:l)?ment)\s+
    (?:deadline|closes?|closed|ends?|cut[- ]?off)|\bregister\s+by|\bdeadline\b)"""
PATTERNS = [
    re.compile(pattern, re.I | re.X) for pattern in (
        LABEL + r"\s*(?:is\b|on\b|at\b|为|為|于|於|至|到)?\s*[:：]?\s*" + STAMP,
        rf"{SIGNUP}\s*(?:已?[于於])?\s*" + STAMP + r"\s*(?:截止|结束|結束)",
        STAMP + rf"\s*(?:为|為|是)?\s*{CUTOFF}",
    )
]
# Reject qualifiers that change whose deadline it is or make the date uncertain.
OTHER = re.compile(
    r"早[鸟鳥]|优惠|優惠|投稿|作品提交|主会口径|主會口徑|参展|招募|暂定|暫定|未确定|不是|并非|预计|預計|出入"
    r"|early[- ]?bird|submission|payment|abstract|proposal|exhibitor|speaker|main[- ]conference"
    r"|tentative|estimated|\bnot\b|unconfirmed|extended\s+to|延期|延长|延長|推迟|推遲|待定|TBD", re.I)
TRAILING = re.compile(
    rf"^\s*(?:[:：]\d|[-~–—至到/,]\s*(?:\d|{MONTH})|\d|at\b|noon|midnight|上午|中午|下午|晚|半|"
    r"当地时间|當地時間|[+-]\d|\(|(?:UTC|GMT|[A-Z]{1,4}T)\b|[ap]m\b|前|左右|或|or\b|to\b|[?])", re.I)


def parse_match(match, start):
    raw = match["day"].strip()
    parts = [int(n) for n in re.findall(r"\d+", raw)]
    month_word = re.search(MONTH, raw, re.I)
    if month_word:
        month = MONTHS.index(month_word[0][:3].lower()) + 1
        day = parts[0]
        year = parts[1] if len(parts) == 2 else None
    else:
        month, day = parts[-2:]
        year = parts[0] if len(parts) == 3 else None
    if year is None:
        year = start.year
        if start.month <= 2 and month >= 11:
            year -= 1
    value = date(year, month, day)
    if match["hour"] is None:
        return value.isoformat() if value <= start.date() else None

    hour = int(match["hour"])
    period = (match["ampm"] or match["meridian"] or "").lower()
    if period:
        if not 1 <= hour <= 12 or (period == "中午" and hour != 12):
            return None
        hour = hour % 12 + (0 if period in ("am", "上午") else 12)
    clock = time(hour, int(match["minute"] or 0), int(match["second"] or 0))
    zone = (match["zone"] or "").upper()
    tz = start.tzinfo
    if zone in ("Z", "UTC", "GMT"):
        tz = timezone.utc
    elif zone in ("HKT", "北京时间", "香港時間", "香港时间"):
        tz = LOCAL
    elif zone:
        sign, h, m = re.fullmatch(r"(?:UTC|GMT)?([+-])(\d{1,2})(?::?(\d\d))?", zone).groups()
        if int(h) > 14 or int(m or 0) >= 60:
            return None
        tz = timezone(timedelta(hours=int(h), minutes=int(m or 0)) * (-1 if sign == "-" else 1))
    result = datetime.combine(value, clock, tz)
    return result.isoformat() if result <= start else None


def extract(row):
    start = instant(row.get("start"))
    if not start or row.get("registration_deadline") or row.get("deadline"):
        return None
    candidates = set()
    for key in ("title", "summary", "summary_en"):
        text = unicodedata.normalize("NFKC", row.get(key) or "")
        text = re.sub(r"([ap])\.m\.", r"\1m", text, flags=re.I)
        for pattern in PATTERNS:
            for match in pattern.finditer(text):
                context = text[max(0, match.start()-48):match.end()+28]
                if match[0].lower().startswith("deadline") and re.search(r"\w\s*$", text[:match.start()]):
                    continue
                if OTHER.search(context) or TRAILING.match(text[match.end():]):
                    return None
                try:
                    candidate = parse_match(match, start)
                except ValueError:
                    return None
                if not candidate:
                    return None
                candidates.add(candidate)
    # A translation may omit the time. Never resolve competing dates or clocks.
    precise = {s for s in candidates if "T" in s}
    if len({s[:10] for s in candidates}) == 1 and len(precise) <= 1:
        return next(iter(precise or candidates))
    return None


def enrich(rows):
    before = sum(bool(r.get("registration_deadline")) for r in rows)
    changed = []
    for row in rows:
        value = extract(row)
        if value:
            row["registration_deadline"] = value
            changed.append(row["id"])
    return {"total": len(rows), "before": before, "after": before + len(changed),
            "changed_ids": changed}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.input.resolve() == args.output.resolve():
        parser.error("use a distinct staging file")
    data, rows = snapshot(args.input)
    report = enrich(rows)
    replace_text(args.output, json.dumps(data, ensure_ascii=False, indent=1) + "\n")
    print(json.dumps(report, ensure_ascii=False))


if __name__ == "__main__":
    main()

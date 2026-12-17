"""Diff two snapshots of one collection and write deterministic JSON Lines."""
import argparse
import fcntl
import json
import os
from datetime import datetime
from pathlib import Path

from agent_feeds import SECTIONS, deadline, replace_text, snapshot

FIELDS = ("start", "end", "venue", "fee", "deadline", "title")


def values(row):
    return {k: deadline(row) if k == "deadline" else row.get(k) for k in FIELDS}


def entries(before, after, collection, timestamp):
    stamp = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
    if stamp.tzinfo is None:
        raise ValueError("timestamp must include a UTC offset or Z")
    old = {row["id"]: values(row) for row in before if row.get("visibility") != "agent"}
    new = {row["id"]: values(row) for row in after if row.get("visibility") != "agent"}
    for key in sorted(old.keys() | new.keys()):
        event = {"timestamp": timestamp, "collection": collection, "id": key}
        if key not in old:
            yield dict(event, type="added", after=new[key])
        elif key not in new:
            yield dict(event, type="removed", before=old[key])
        elif old[key] != new[key]:
            changes = {k: {"old": old[key][k], "new": new[key][k]}
                       for k in FIELDS if old[key][k] != new[key][k]}
            yield dict(event, type="changed", changes=changes)


def write_log(path, records, append=False):
    records = list(records)
    path.parent.mkdir(parents=True, exist_ok=True)
    # The log inode changes on atomic replacement. Lock its stable parent instead.
    directory = os.open(path.parent, os.O_RDONLY)
    try:
        fcntl.flock(directory, fcntl.LOCK_EX)
        return update(path, records, append)
    finally:
        os.close(directory)


def update(path, records, append):
    prefix = ""
    if append and path.exists():
        prefix = path.read_text(encoding="utf-8")
        existing = {}
        for line in prefix.split("\n"):
            if line.strip():
                item = json.loads(line)
                existing[item["collection"], item["timestamp"], item["id"]] = item
        pending = []
        for item in records:
            key = item["collection"], item["timestamp"], item["id"]
            if key not in existing:
                pending.append(item)
            elif existing[key] != item:
                raise ValueError(f"conflicting retry for {key}")
        if not pending:
            return 0
        records = pending
        if prefix and not prefix.endswith("\n"):
            prefix += "\n"
    suffix = "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records)
    replace_text(path, prefix + suffix)
    return len(records)


def identify(data):
    if isinstance(data, dict):
        if "hackathons" in data:
            return "hackathons"
        return {"香港": "hkevents", "深圳": "events"}.get(data.get("city"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--collection", choices=SECTIONS)
    parser.add_argument("--timestamp", required=True)
    parser.add_argument("--append", action="store_true")
    args = parser.parse_args()
    if args.output.resolve() in (args.before.resolve(), args.after.resolve()):
        parser.error("output must differ from inputs")
    old_data, before = snapshot(args.before)
    data, after = snapshot(args.after)
    names = {identify(old_data), identify(data), args.collection} - {None}
    if len(names) > 1:
        parser.error("snapshots must belong to the same collection")
    name = next(iter(names), args.after.stem if args.after.stem in SECTIONS else "events")
    count = write_log(args.output, entries(before, after, name, args.timestamp), args.append)
    print(f"{name}: wrote {count} entries")

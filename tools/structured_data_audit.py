"""Measure feed gaps and render the supplied generator's Event JSON-LD in memory."""
import argparse
import importlib.util
import json
from pathlib import Path

from agent_feeds import collections, deadline, instant, link


def generator(path):
    spec = importlib.util.spec_from_file_location("share_reference", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def missing(rows, fields):
    return {field: sum(row.get(field) in (None, "", {}) for row in rows) for field in fields}


def has_location(row):
    mode = row.get("format") or ""
    if "线上" in mode and "线下" not in mode:
        return bool(row.get("url"))
    return any(row.get(k) for k in ("venue", "venue_en", "district", "district_en", "city"))


def audit(name, rows, share):
    objects = []
    wrong_path = 0
    for row in rows:
        script = share.event_jsonld(row)
        if not script:
            continue
        obj = json.loads(script.split(">", 1)[1].rsplit("</script>", 1)[0])
        objects.append(obj)
        if obj.get("url") != link(name, row).split("?")[0]:
            wrong_path += 1
    offers = [obj["offers"] for obj in objects if obj.get("offers")]
    raw = missing(rows, ("start", "venue", "url", "link", "fee", "registration_deadline"))
    raw["deadline"] = sum(not deadline(row) for row in rows)
    raw["location"] = sum(not has_location(row) for row in rows)
    return {
        "rows": len(rows), "missing_data": raw,
        "deadline_after_start": sum(1 for row in rows if (end := instant(deadline(row)))
                                    and (start := instant(row.get("start"))) and end > start),
        "generator_scope": "detail" if name == "events" else "simulation only",
        "events_emitted": len(objects), "skipped": len(rows) - len(objects),
        "missing_on_emitted": missing(objects, ("startDate", "location", "offers", "url",
                                                "sameAs", "isAccessibleForFree")),
        "url_path_mismatch": wrong_path,
        "offers": len(offers), "missing_on_offers": missing(offers, ("url", "validThrough")),
        "events_without_validThrough": sum(not obj.get("offers", {}).get("validThrough")
                                           for obj in objects),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=Path("."))
    parser.add_argument("--generator", type=Path, default=Path("build_share.py"))
    args = parser.parse_args()
    share = generator(args.generator)
    print(json.dumps({name: audit(name, rows, share) for name, rows in collections(args.data_dir)},
                     indent=2))

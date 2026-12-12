"""Inventory a private, offline agents.jsonl snapshot and optionally stage a reviewed copy."""
import argparse
import hashlib
import json
import os
import re
from datetime import datetime
from pathlib import Path

from intake_server import CST, SUBMIT_PERMISSIONS, _key_status


def inventory(snapshot, evidence):
    records = []
    seen = set()
    digests = set()
    counts = dict(auto=0, explicit=0, unknown=0, already_disabled=0)
    groups = {category: [] for category in counts}
    if not isinstance(evidence, dict):
        raise ValueError
    for line in snapshot.splitlines():
        if not line.strip():
            continue
        record = json.loads(line)
        identifier = record["agent_id"]
        digest = record["key_hash"]
        if (not re.fullmatch(r"agt_[a-z0-9]{8}", identifier) or identifier in seen
                or not re.fullmatch(r"[0-9a-f]{64}", digest) or digest in digests):
            raise ValueError
        seen.add(identifier)
        digests.add(digest)
        source = record.get("source", "unknown")
        if identifier in evidence:
            verified = evidence[identifier]
            if verified not in ("explicit", "auto") or source not in ("unknown", verified):
                raise ValueError
            source = verified
        if source not in ("explicit", "auto"):
            source = "unknown"
        category = source
        if record.get("revoked_at") or record.get("status") not in (None, "active", "pending_review"):
            category = "already_disabled"
        elif source == "explicit" and record.get("status") == "pending_review" and identifier not in evidence:
            category = source = "unknown"
        counts[category] += 1
        groups[category].append(identifier)
        record["source"] = source
        if category == "explicit":
            record["status"] = "active"
        record["status"] = _key_status(record)
        allowed = record.get("permissions", SUBMIT_PERMISSIONS) if record["status"] != "disabled" else []
        record["permissions"] = [scope for scope in SUBMIT_PERMISSIONS if scope in allowed]
        records.append(record)
    if set(evidence) - seen:
        raise ValueError
    report = dict(counts=counts, total=len(records), groups=groups,
                  inventory_sha256=hashlib.sha256(snapshot).hexdigest())
    return report, records


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("--evidence", type=Path, help="Verified agent ID to explicit/auto JSON map")
    parser.add_argument("--reviewed", type=Path, help="Previously reviewed report for this snapshot")
    parser.add_argument("--stage", type=Path, help="New private output file, never overwrites a registry")
    args = parser.parse_args()
    if bool(args.reviewed) != bool(args.stage):
        parser.error("--reviewed and --stage must be supplied together")
    try:
        evidence = json.loads(args.evidence.read_text()) if args.evidence else {}
        report, records = inventory(args.snapshot.read_bytes(), evidence)
        if args.stage:
            if json.loads(args.reviewed.read_text()) != report:
                parser.error("inventory changed, review a fresh report")
            now = datetime.now(CST).isoformat()
            for record in records:
                if record["status"] == "disabled" and not record.get("revoked_at"):
                    record["revoked_at"] = now
                record.setdefault("revoked_at", None)
            data = "".join(json.dumps(record, ensure_ascii=False) + "\n" for record in records)
            descriptor = os.open(args.stage, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
    except (OSError, ValueError, KeyError, TypeError):
        parser.error("check private input files, unique IDs and hashes, evidence and unused output path")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()

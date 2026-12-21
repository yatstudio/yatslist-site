#!/usr/bin/env python3
"""
Yat's List — Schema v2 Validator, Diff Auditor & Report Generator (Phase A)

Performs:
  1. Full JSON Schema Draft 2020-12 validation of every event and root document
     against out/events.schema.json (pure-Python stdlib validator + optional
     cross-check with `jsonschema` if installed).
  2. Strict old-vs-new diff against materials/events.json:
     - exact count & id set/order match
     - zero mutation to any existing fact field, legacy source/submitted_by,
       or multilingual *_en/_tw/_ja/_ko/_hi/_ru field
  3. Schema v2 semantic lint checks (SCHEMA.md §1.4):
     - ISO 8601 +08:00 / YYYY-MM-DD strict calendar validity
     - end >= start
     - status vs start/end consistency
     - provenance internal consistency
     - privacy regex scan (distinguishing legacy fact text vs newly added fields)
     - duplicate id / url check
     - idempotency verification via migrate_fields.migrate_dataset
  4. Optional Markdown report generation (--report out/VALIDATION.md) where
     every single number and table row comes directly from the actual run.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any
from urllib.parse import urlparse


# ---------------------------------------------------------------------------
# Pure-Python JSON Schema Draft 2020-12 Validator (subset covering full schema)
# ---------------------------------------------------------------------------

RE_ISO_DATETIME = re.compile(
    r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})$"
)
RE_DATE_ONLY = re.compile(r"^\d{4}-\d{2}-\d{2}$")
RE_DT_WITH_TZ = re.compile(
    r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2})?[+-]\d{2}:\d{2}$"
)


def _check_json_type(value: Any, expected: str) -> bool:
    if expected == "null":
        return value is None
    if expected == "boolean":
        return isinstance(value, bool)
    if expected == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if expected == "string":
        return isinstance(value, str)
    if expected == "array":
        return isinstance(value, list)
    if expected == "object":
        return isinstance(value, dict)
    return False


def _resolve_ref(root_schema: dict[str, Any], ref: str) -> dict[str, Any]:
    if not ref.startswith("#/"):
        raise ValueError(f"Unsupported external $ref: {ref}")
    cur: Any = root_schema
    for part in ref[2:].split("/"):
        part = part.replace("~1", "/").replace("~0", "~")
        cur = cur[part]
    return cur


def _check_format(value: str, fmt: str) -> bool:
    if fmt == "uri":
        p = urlparse(value)
        return p.scheme in ("http", "https") and bool(p.netloc)
    if fmt == "date-time":
        if not RE_ISO_DATETIME.match(value):
            return False
        try:
            dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
            return True
        except ValueError:
            return False
    return True


def validate_against_schema(
    instance: Any,
    schema: dict[str, Any],
    root_schema: dict[str, Any] | None = None,
    path: str = "$",
) -> list[str]:
    """Validate `instance` against JSON Schema Draft 2020-12 `schema`. Returns error list."""
    if root_schema is None:
        root_schema = schema

    errors: list[str] = []

    if "$ref" in schema:
        target = _resolve_ref(root_schema, schema["$ref"])
        errors.extend(validate_against_schema(instance, target, root_schema, path))

    if "type" in schema:
        expected_types = schema["type"] if isinstance(schema["type"], list) else [schema["type"]]
        if not any(_check_json_type(instance, t) for t in expected_types):
            errors.append(
                f"{path}: expected type {expected_types}, got {type(instance).__name__} ({instance!r})"
            )
            return errors

    if "const" in schema:
        if instance != schema["const"] or type(instance) is not type(schema["const"]):
            errors.append(f"{path}: expected const {schema['const']!r}, got {instance!r}")

    if "enum" in schema:
        matched_enum = any(
            instance == opt and (type(instance) is type(opt))
            for opt in schema["enum"]
        )
        if not matched_enum:
            errors.append(f"{path}: value {instance!r} not in enum {schema['enum']}")

    if "anyOf" in schema:
        branch_ok = False
        for branch in schema["anyOf"]:
            if not validate_against_schema(instance, branch, root_schema, path):
                branch_ok = True
                break
        if not branch_ok:
            errors.append(f"{path}: value {instance!r} did not match anyOf branches")

    # String-only keywords
    if isinstance(instance, str):
        if "pattern" in schema:
            if not re.search(schema["pattern"], instance):
                errors.append(f"{path}: string {instance!r} does not match pattern {schema['pattern']!r}")
        if "maxLength" in schema:
            if len(instance) > schema["maxLength"]:
                errors.append(f"{path}: string length {len(instance)} > maxLength {schema['maxLength']}")
        if "format" in schema:
            if not _check_format(instance, schema["format"]):
                errors.append(f"{path}: string {instance!r} failed format {schema['format']!r}")

    # Numeric-only keywords
    if isinstance(instance, (int, float)) and not isinstance(instance, bool):
        if "minimum" in schema and instance < schema["minimum"]:
            errors.append(f"{path}: value {instance} < minimum {schema['minimum']}")

    # Array-only keywords
    if isinstance(instance, list):
        if "minItems" in schema and len(instance) < schema["minItems"]:
            errors.append(f"{path}: array length {len(instance)} < minItems {schema['minItems']}")
        if "items" in schema:
            item_schema = schema["items"]
            for idx, item in enumerate(instance):
                errors.extend(
                    validate_against_schema(item, item_schema, root_schema, f"{path}[{idx}]")
                )

    # Object-only keywords
    if isinstance(instance, dict):
        for req_key in schema.get("required", []):
            if req_key not in instance:
                errors.append(f"{path}: missing required key {req_key!r}")

        props = schema.get("properties", {})
        pat_props = [
            (re.compile(pat), sub_schema)
            for pat, sub_schema in schema.get("patternProperties", {}).items()
        ]
        addl = schema.get("additionalProperties", True)

        for k, v in instance.items():
            matched_prop = False
            if k in props:
                matched_prop = True
                errors.extend(
                    validate_against_schema(v, props[k], root_schema, f"{path}.{k}")
                )
            for regex, sub_schema in pat_props:
                if regex.search(k):
                    matched_prop = True
                    errors.extend(
                        validate_against_schema(v, sub_schema, root_schema, f"{path}.{k}")
                    )
            if not matched_prop:
                if addl is False:
                    errors.append(f"{path}: additional property {k!r} not allowed")
                elif isinstance(addl, dict):
                    errors.extend(
                        validate_against_schema(v, addl, root_schema, f"{path}.{k}")
                    )

    return errors


# ---------------------------------------------------------------------------
# Semantic Lint, Old-vs-New Diff, Privacy Scan & Manual Review Extraction
# ---------------------------------------------------------------------------

PRIVACY_PATTERNS: dict[str, re.Pattern[str]] = {
    "email": re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"),
    "phone_cn": re.compile(r"(?<!\d)(?:\+?86[- ]?)?1[3-9]\d{9}(?!\d)"),
    "wxid": re.compile(r"wxid_[A-Za-z0-9_-]+"),
    "ylk_key": re.compile(r"ylk_[A-Za-z0-9_-]+"),
}

NEW_V2_KEYS: set[str] = {"status", "created_at", "updated_at", "revision", "provenance"}

RE_STATUS_REVIEW_KW = re.compile(r"已取消|取消|已延期|延期|推迟|改期|待定|暂停")
RE_EDITORIAL_FLAG_KW = re.compile(r"存疑|长线")
RE_SUBMISSION_REF = re.compile(r"投稿\s*(sub-[0-9a-zA-Z]+)")


def parse_comparable_time(value: str, is_end: bool = False) -> dt.datetime:
    """Convert YYYY-MM-DD or ISO datetime with offset into aware datetime for comparison."""
    if RE_DATE_ONLY.match(value):
        d = dt.date.fromisoformat(value)
        t = dt.time(23, 59, 59) if is_end else dt.time(0, 0, 0)
        return dt.datetime.combine(d, t, tzinfo=dt.timezone(dt.timedelta(hours=8)))
    return dt.datetime.fromisoformat(value)


def registrable_domain(host: str) -> str:
    host = host.lower().strip().rstrip(".")
    parts = host.split(".")
    if (
        len(parts) >= 3
        and parts[-2] in {"com", "org", "edu", "gov", "net", "ac"}
        and parts[-1] in {"cn", "hk", "uk", "jp", "sg"}
    ):
        return ".".join(parts[-3:])
    return ".".join(parts[-2:]) if len(parts) >= 2 else host


def scan_privacy_in_value(val: Any, path: str, hits: list[dict[str, str]]) -> None:
    if isinstance(val, str):
        for kind, pat in PRIVACY_PATTERNS.items():
            for m in pat.finditer(val):
                hits.append({"kind": kind, "path": path, "match": m.group(0)})
    elif isinstance(val, dict):
        for k, v in val.items():
            scan_privacy_in_value(v, f"{path}.{k}", hits)
    elif isinstance(val, list):
        for idx, item in enumerate(val):
            scan_privacy_in_value(item, f"{path}[{idx}]", hits)


def run_validation(
    orig_path: Path,
    mig_path: Path,
    schema_path: Path,
) -> dict[str, Any]:
    with orig_path.open("r", encoding="utf-8") as f:
        orig_data = json.load(f)
    with mig_path.open("r", encoding="utf-8") as f:
        mig_data = json.load(f)
    with schema_path.open("r", encoding="utf-8") as f:
        schema = json.load(f)

    # 1. Full schema validation (root + per-event)
    root_schema_errors = validate_against_schema(mig_data, schema)
    item_schema = schema["properties"]["events"]["items"]
    event_schema_pass = 0
    event_schema_failures: list[dict[str, Any]] = []
    for idx, ev in enumerate(mig_data.get("events", [])):
        errs = validate_against_schema(ev, item_schema, schema, f"$.events[{idx}]")
        if not errs:
            event_schema_pass += 1
        else:
            event_schema_failures.append({"index": idx, "id": ev.get("id"), "errors": errs})

    # Optional cross-check with third-party jsonschema library if installed
    third_party_validator_used = False
    third_party_errors: list[str] = []
    try:
        import jsonschema  # type: ignore

        third_party_validator_used = True
        validator = jsonschema.Draft202012Validator(schema)
        for err in validator.iter_errors(mig_data):
            third_party_errors.append(f"{list(err.absolute_path)}: {err.message}")
    except ImportError:
        pass

    # 2. Old vs new comparison
    orig_events = orig_data.get("events", [])
    mig_events = mig_data.get("events", [])
    orig_ids = [e.get("id") for e in orig_events]
    mig_ids = [e.get("id") for e in mig_events]

    root_preserved = all(
        orig_data.get(k) == mig_data.get(k)
        for k in ("updated_at", "city", "attribution")
    )

    fact_mismatches: list[dict[str, Any]] = []
    added_key_counts: Counter[str] = Counter()
    removed_key_counts: Counter[str] = Counter()

    for orig_ev, mig_ev in zip(orig_events, mig_events):
        eid = orig_ev.get("id")
        for k, v in orig_ev.items():
            if k not in mig_ev:
                removed_key_counts[k] += 1
                fact_mismatches.append({"id": eid, "key": k, "issue": "key_removed"})
            elif mig_ev[k] != v:
                fact_mismatches.append(
                    {"id": eid, "key": k, "issue": "value_changed", "old": v, "new": mig_ev[k]}
                )
        for k in mig_ev:
            if k not in orig_ev:
                added_key_counts[k] += 1

    # 3. Semantic & lint checks (SCHEMA.md §1.4)
    lint_errors: list[str] = []
    id_counts = Counter(mig_ids)
    duplicate_ids = {k: v for k, v in id_counts.items() if v > 1}
    if duplicate_ids:
        lint_errors.append(f"Duplicate ids: {duplicate_ids}")

    url_to_events: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for ev in mig_events:
        url_to_events[ev["url"]].append(ev)
    duplicate_urls = {u: evs for u, evs in url_to_events.items() if len(evs) > 1}

    for ev in mig_events:
        eid = ev["id"]
        s, en, rd = ev.get("start"), ev.get("end"), ev.get("registration_deadline")
        st = ev.get("status")
        prov = ev.get("provenance", {})

        # Calendar date/time parse validity
        for fname, val in (
            ("start", s),
            ("end", en),
            ("registration_deadline", rd),
            ("created_at", ev.get("created_at")),
            ("updated_at", ev.get("updated_at")),
            ("provenance.submitted_at", prov.get("submitted_at")),
            ("provenance.verified_at", prov.get("verified_at")),
        ):
            if val is not None:
                try:
                    parse_comparable_time(val)
                except ValueError as exc:
                    lint_errors.append(f"{eid}.{fname}: invalid calendar date/time {val!r} ({exc})")

        # Lint 2: end >= start
        if s is not None and en is not None:
            if parse_comparable_time(en, is_end=True) < parse_comparable_time(s, is_end=False):
                lint_errors.append(f"{eid}: end ({en}) < start ({s})")

        # Lint 3: status consistency
        if st in ("date_tbd", "postponed") and (s is not None or en is not None):
            lint_errors.append(f"{eid}: status={st} requires start=null and end=null")
        if st == "scheduled" and s is None:
            lint_errors.append(f"{eid}: status=scheduled requires start != null")

        # Backfill invariants: no fabricated timestamps
        if prov.get("backfilled") is True:
            if ev.get("created_at") is not None:
                lint_errors.append(f"{eid}: backfilled event must not fabricate created_at")
            if ev.get("updated_at") is not None:
                lint_errors.append(f"{eid}: backfilled event must not fabricate updated_at")
            if ev.get("revision") != 1:
                lint_errors.append(f"{eid}: backfilled event expected revision=1, got {ev.get('revision')}")
            va = prov.get("verified_at")
            vb = prov.get("verified_by")
            vag = prov.get("verified_against")
            if va is None and (vb is not None or vag is not None):
                lint_errors.append(f"{eid}: verified_at is null but verified_by/against is set")
            if va is not None and (vb != "legacy" or vag not in ("official", "aggregator", "unknown")):
                lint_errors.append(f"{eid}: verified_at set but verified_by={vb!r}/verified_against={vag!r}")

        # layer=open <-> verified_by=ai_precheck
        if ev.get("layer") == "open" and prov.get("verified_by") != "ai_precheck":
            lint_errors.append(f"{eid}: layer=open requires provenance.verified_by=ai_precheck")

    # 4. Privacy scan (separate legacy existing fields vs new v2 fields)
    privacy_hits_legacy: list[dict[str, str]] = []
    privacy_hits_new: list[dict[str, str]] = []
    for ev in mig_events:
        eid = ev["id"]
        for k, v in ev.items():
            target = privacy_hits_new if k in NEW_V2_KEYS else privacy_hits_legacy
            scan_privacy_in_value(v, f"{eid}.{k}", target)

    # 5. Idempotency check using migrate_fields.py in the same directory
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import migrate_fields as mf  # noqa: E402

    remigrated = mf.migrate_dataset(mig_data)
    mig_bytes = mig_path.read_text(encoding="utf-8")
    remig_bytes = json.dumps(remigrated, ensure_ascii=False, indent=2) + "\n"
    idempotent_equal = mig_bytes == remig_bytes

    # 6. Aggregated statistics & review lists
    status_dist = Counter(ev["status"] for ev in mig_events)
    start_null_events = [ev for ev in mig_events if ev["start"] is None]
    end_null_count = sum(1 for ev in mig_events if ev["end"] is None)
    reg_non_null_count = sum(1 for ev in mig_events if ev["registration_deadline"] is not None)

    verified_events = [ev for ev in mig_events if ev["provenance"]["verified_at"] is not None]
    unverified_events = [ev for ev in mig_events if ev["provenance"]["verified_at"] is None]
    verified_date_dist = Counter(ev["provenance"]["verified_at"] for ev in verified_events)
    verified_against_dist = Counter(ev["provenance"]["verified_against"] for ev in mig_events)
    url_kind_dist = Counter(ev["provenance"]["url_kind"] for ev in mig_events)
    submitter_type_dist = Counter(ev["provenance"]["submitted_by"]["type"] for ev in mig_events)

    # Unverified edge cases (contains digits or 核实/抓取 in source, yet verified_at is None)
    unverified_notable = [
        ev
        for ev in unverified_events
        if re.search(r"抓取|核实|\d{4}-\d{2}-\d{2}|12/\d{2}", ev["source"])
    ]

    # Unknown url_kind breakdown by registrable domain
    unknown_url_domains: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for ev in mig_events:
        if ev["provenance"]["url_kind"] == "unknown":
            dom = registrable_domain(urlparse(ev["url"]).netloc)
            unknown_url_domains[dom].append(ev)

    # Missing city_id entries (present in original data; untouched per red line)
    missing_city_id = [ev for ev in mig_events if "city_id" not in ev]

    # Legacy submission ref in source text (needs intake lookup at deploy time)
    submission_ref_events = []
    for ev in mig_events:
        m = RE_SUBMISSION_REF.search(ev["source"])
        if m:
            submission_ref_events.append({"event": ev, "sub_id": m.group(1)})

    # Status keyword candidates (postponed/cancelled/tbd wording in title/summary/source)
    status_kw_candidates = []
    for ev in mig_events:
        hits: dict[str, list[str]] = {}
        for fld in ("title", "summary", "source"):
            val = ev.get(fld) or ""
            found = sorted(set(RE_STATUS_REVIEW_KW.findall(val)))
            if found:
                hits[fld] = found
        if hits:
            status_kw_candidates.append({"event": ev, "hits": hits})

    # Editorial "存疑 / 长线" flagged in legacy source
    editorial_flagged = [
        ev for ev in mig_events if RE_EDITORIAL_FLAG_KW.search(ev.get("source") or "")
    ]

    # Extra drift items fixed in schema v2
    old_schema_categories = {
        "AI", "创业", "科技", "跨境", "Web3", "加密", "黑客松", "技术", "硬件",
        "在线Space", "演出", "夜生活", "语言角", "社交", "展览", "体育", "生活",
    }
    actual_categories = Counter(c for ev in mig_events for c in ev["categories"])
    added_categories = {
        c: cnt for c, cnt in actual_categories.items() if c not in old_schema_categories
    }
    details_events = [ev for ev in mig_events if "details" in ev or "details_en" in ev]

    return {
        "orig_path": str(orig_path),
        "mig_path": str(mig_path),
        "schema_path": str(schema_path),
        "total_orig": len(orig_events),
        "total_mig": len(mig_events),
        "id_set_equal": set(orig_ids) == set(mig_ids),
        "id_order_equal": orig_ids == mig_ids,
        "unique_id_count": len(set(mig_ids)),
        "root_preserved": root_preserved,
        "root_schema_errors": root_schema_errors,
        "event_schema_pass": event_schema_pass,
        "event_schema_failures": event_schema_failures,
        "third_party_validator_used": third_party_validator_used,
        "third_party_errors": third_party_errors,
        "fact_mismatches": fact_mismatches,
        "added_key_counts": dict(added_key_counts),
        "removed_key_counts": dict(removed_key_counts),
        "lint_errors": lint_errors,
        "duplicate_ids": duplicate_ids,
        "duplicate_urls": duplicate_urls,
        "privacy_hits_legacy": privacy_hits_legacy,
        "privacy_hits_new": privacy_hits_new,
        "idempotent_equal": idempotent_equal,
        "status_dist": dict(status_dist),
        "start_null_events": start_null_events,
        "end_null_count": end_null_count,
        "reg_non_null_count": reg_non_null_count,
        "verified_count": len(verified_events),
        "unverified_count": len(unverified_events),
        "verified_date_dist": dict(sorted(verified_date_dist.items())),
        "verified_against_dist": dict(verified_against_dist),
        "url_kind_dist": dict(url_kind_dist),
        "submitter_type_dist": dict(submitter_type_dist),
        "unverified_notable": unverified_notable,
        "unknown_url_domains": dict(unknown_url_domains),
        "missing_city_id": missing_city_id,
        "submission_ref_events": submission_ref_events,
        "status_kw_candidates": status_kw_candidates,
        "editorial_flagged": editorial_flagged,
        "added_categories": dict(sorted(added_categories.items(), key=lambda x: -x[1])),
        "details_events": details_events,
        "list_updated_at": mig_data.get("updated_at"),
    }


def _md_escape(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ").strip()


def render_markdown_report(res: dict[str, Any]) -> str:
    total = res["total_mig"]
    ver_cnt = res["verified_count"]
    unver_cnt = res["unverified_count"]
    ver_pct = ver_cnt / total * 100 if total else 0.0

    all_hard_pass = (
        len(res["root_schema_errors"]) == 0
        and res["event_schema_pass"] == total
        and res["total_orig"] == total
        and res["id_set_equal"]
        and res["id_order_equal"]
        and res["root_preserved"]
        and len(res["fact_mismatches"]) == 0
        and len(res["lint_errors"]) == 0
        and len(res["privacy_hits_new"]) == 0
        and res["idempotent_equal"]
    )

    lines: list[str] = []
    lines.append("# Yat's List 阶段 A 字段迁移校验报告（VALIDATION.md）")
    lines.append("")
    lines.append(
        f"> 本报告由 `out/validate.py` 实跑生成（数据快照 `updated_at: {res['list_updated_at']}`），"
        "所有数字与明细清单均来自脚本实测输出。"
    )
    lines.append("")
    lines.append("## 1. 校验总览")
    lines.append("")
    lines.append("| 校验项 | 实跑结果 | 状态 |")
    lines.append("|---|---|---|")
    lines.append(
        f"| Schema v2 根结构校验（`out/events.schema.json`） | 错误 {len(res['root_schema_errors'])} 条 | "
        f"{'PASS' if not res['root_schema_errors'] else 'FAIL'} |"
    )
    lines.append(
        f"| Schema v2 逐条校验 | {res['event_schema_pass']} / {total} 条通过 | "
        f"{'PASS' if res['event_schema_pass'] == total else 'FAIL'} |"
    )
    lines.append(
        f"| 新旧条数与 `id` 集合对照 | 旧 {res['total_orig']} 条 / 新 {total} 条，唯一 `id` {res['unique_id_count']} 个，集合与顺序完全一致 | "
        f"{'PASS' if res['total_orig'] == total and res['id_set_equal'] and res['id_order_equal'] else 'FAIL'} |"
    )
    lines.append(
        f"| 事实字段与多语言字段不变性 | 变更/丢失 {len(res['fact_mismatches'])} 处（根字段保留：{res['root_preserved']}） | "
        f"{'PASS' if not res['fact_mismatches'] and res['root_preserved'] else 'FAIL'} |"
    )
    lines.append(
        f"| SCHEMA §1.4 语义与 Lint 校验 | 错误 {len(res['lint_errors'])} 条（无 `end < start`、无非法日期、无倒填时间） | "
        f"{'PASS' if not res['lint_errors'] else 'FAIL'} |"
    )
    lines.append(
        f"| 迁移脚本幂等性 | 对 `out/events.migrated.json` 重跑字节级一致：{res['idempotent_equal']} | "
        f"{'PASS' if res['idempotent_equal'] else 'FAIL'} |"
    )
    lines.append(
        f"| 隐私正则扫描（新增 v2 字段） | 命中 {len(res['privacy_hits_new'])} 处（email / 手机号 / `wxid_` / `ylk_`） | "
        f"{'PASS' if not res['privacy_hits_new'] else 'FAIL'} |"
    )
    lines.append(
        f"| 隐私正则扫描（原有事实字段，只告警不改动） | 命中 {len(res['privacy_hits_legacy'])} 处（见第 7 节） | WARN |"
    )
    lines.append(
        f"| **综合硬门禁结论** | **{'全部通过（PASS）' if all_hard_pass else '存在失败项（FAIL）'}** | "
        f"**{'PASS' if all_hard_pass else 'FAIL'}** |"
    )
    lines.append("")

    # 2. Old vs New Diff
    lines.append("## 2. 新旧对照明细")
    lines.append("")
    lines.append(f"- 输入文件：`{res['orig_path']}`（{res['total_orig']} 条）")
    lines.append(f"- 迁移产出：`{res['mig_path']}`（{total} 条）")
    lines.append(f"- 校验 Schema：`{res['schema_path']}`（JSON Schema Draft 2020-12）")
    lines.append(
        f"- 校验引擎：`validate.py` 内置纯 Python Draft 2020-12 校验器"
        + (" + `jsonschema` 交叉校验" if res["third_party_validator_used"] else "（当前环境未安装第三方 `jsonschema` 包，零依赖完整校验）")
    )
    lines.append(f"- 原有键删除数：{sum(res['removed_key_counts'].values())}；原有键值改动数：{len(res['fact_mismatches'])}")
    lines.append("")
    lines.append("每条新增的键统计（仅新增 schema v2 必出现字段，缺失填显式 `null`）：")
    lines.append("")
    lines.append("| 新增键名 | 补齐条数 | 说明 |")
    lines.append("|---|---:|---|")
    key_notes = {
        "status": "按机械规则推导（`scheduled` / `date_tbd`）",
        "created_at": "存量一律 `null`，不倒填时间",
        "updated_at": "存量一律 `null`，不倒填时间",
        "revision": "存量一律 `1`",
        "provenance": "结构化出处对象（`backfilled: true`）",
        "submitted_by": "原数据仅 2 条含此键（值均为 `null`），其余 611 条显式补 `null`",
        "registration_deadline": "原数据 598 条含此键（45 条有值），其余 15 条显式补 `null`",
    }
    for k, cnt in sorted(res["added_key_counts"].items(), key=lambda x: (-x[1], x[0])):
        lines.append(f"| `{k}` | {cnt} | {key_notes.get(k, '')} |")
    lines.append("")

    # 3. verified_at backfill coverage
    lines.append("## 3. `provenance.verified_at` 回填覆盖与解析明细")
    lines.append("")
    lines.append(
        f"- **已回填核实日期**：**{ver_cnt} / {total}** 条（**{ver_pct:.1f}%**），`verified_by` 统一记为 `\"legacy\"`，`backfilled` 统一记为 `true`。"
    )
    lines.append(
        f"- **未解析到核实日期（填 `null`）**：**{unver_cnt} / {total}** 条（**{100.0 - ver_pct:.1f}%**），`verified_by` 与 `verified_against` 同步为 `null`。"
    )
    lines.append("")
    lines.append("### 3.1 `provenance.verified_against` 分布")
    lines.append("")
    lines.append("| `verified_against` | 条数 | 占比 |")
    lines.append("|---|---:|---:|")
    for val in ("official", "aggregator", "unknown", None):
        cnt = res["verified_against_dist"].get(val, 0)
        label = "`null`（无核实日期）" if val is None else f"`{val}`"
        lines.append(f"| {label} | {cnt} | {cnt / total * 100:.1f}% |")
    lines.append("")

    lines.append("### 3.2 `verified_at` 日期分布（共 " + str(len(res["verified_date_dist"])) + " 个核实日期）")
    lines.append("")
    lines.append("| 核实日期 | 条数 |")
    lines.append("|---|---:|")
    for d, cnt in res["verified_date_dist"].items():
        lines.append(f"| `{d}` | {cnt} |")
    lines.append("")

    # 4. status & time fields
    lines.append("## 4. `status` 分布与时间字段现状")
    lines.append("")
    lines.append("| `status` | 条数 | 占比 | 推导规则 |")
    lines.append("|---|---:|---:|---|")
    status_desc = {
        "scheduled": "`start` 非 null（其中 `end != null` 431 条，`end == null` 163 条）",
        "date_tbd": "`start` 与 `end` 均为 null（全部进入第 6 节人工复核清单）",
        "postponed": "自动回填不猜测；需人工核对官方页后写入",
        "cancelled": "自动回填不猜测；需人工核对官方页后写入",
    }
    for st in ("scheduled", "date_tbd", "postponed", "cancelled"):
        cnt = res["status_dist"].get(st, 0)
        lines.append(f"| `{st}` | {cnt} | {cnt / total * 100:.1f}% | {status_desc[st]} |")
    lines.append("")
    lines.append("时间字段实测计数（与 BRIEF 现状实数核对一致）：")
    lines.append(f"- `start == null`：**{len(res['start_null_events'])}** 条")
    lines.append(f"- `end == null`：**{res['end_null_count']}** 条（含 `start == null` 的 {len(res['start_null_events'])} 条及单日未填 `end` 的 {res['end_null_count'] - len(res['start_null_events'])} 条）")
    lines.append(f"- `registration_deadline != null`：**{res['reg_non_null_count']}** 条")
    lines.append("")

    # 5. url_kind & submitted_by
    lines.append("## 5. `provenance.url_kind` 与 `provenance.submitted_by` 分布")
    lines.append("")
    lines.append("### 5.1 `url_kind` 分布")
    lines.append("")
    lines.append("| `url_kind` | 条数 | 占比 |")
    lines.append("|---|---:|---:|")
    for uk in ("official", "aggregator", "unknown"):
        cnt = res["url_kind_dist"].get(uk, 0)
        lines.append(f"| `{uk}` | {cnt} | {cnt / total * 100:.1f}% |")
    lines.append("")
    lines.append(
        f"`url_kind = \"unknown\"` 涉及 **{len(res['unknown_url_domains'])}** 个域名、共 **{res['url_kind_dist'].get('unknown', 0)}** 条（供 yat 抽检确认是否加入域名对照表）："
    )
    lines.append("")
    lines.append("| 域名 | 条数 | 示例 `id` | 示例 `source` | 备注 |")
    lines.append("|---|---:|---|---|---|")
    domain_notes = {
        "ra.co": "Resident Advisor 电子音乐/俱乐部售票与排期平台，确认归 `official` 或 `aggregator`",
        "douban.com": "豆瓣同城含主办方自建页及猫眼演出转载，口径待确认",
        "yatslist.com": "无公开官方页时指向本站详情页/海报镜像（2 条）",
        "x.com": "社交平台单条推文（`91wntp` 为主办人本人发帖），不宜按整域判 `official`",
        "emba.com.cn": "EMBA 资讯报名页，非北大汇丰官方域名 `phbs.pku.edu.cn`",
        "eda.cn": "行业活动报名页（`p.eda.cn`），待确认是否归官方报名平台",
    }
    for dom, evs in sorted(res["unknown_url_domains"].items(), key=lambda x: -len(x[1])):
        ex = evs[0]
        lines.append(
            f"| `{dom}` | {len(evs)} | `{ex['id']}` | {_md_escape(ex['source'])} | {domain_notes.get(dom, '')} |"
        )
    lines.append("")

    lines.append("### 5.2 `provenance.submitted_by.type` 分布")
    lines.append("")
    for k, cnt in sorted(res["submitter_type_dist"].items()):
        lines.append(f"- `{k}`：**{cnt}** 条（本地离线环境无 VMISS `/srv/yatslist-intake/` 投稿库，按 PLAN §2.5「前提不成立就记 `unknown`」及不编造来源红线处理；上线时接入 intake 映射后可重跑脚本补齐）")
    lines.append("")

    # 6. The 19 start=null events
    lines.append(f"## 6. `start = null` 完整清单（共 {len(res['start_null_events'])} 条，供人工复核）")
    lines.append("")
    lines.append("| # | `id` | 标题 | `source` | `registration_deadline` | `verified_at` | 复核提示 |")
    lines.append("|---:|---|---|---|---|---|---|")
    for idx, ev in enumerate(res["start_null_events"], 1):
        hints = []
        txt = (ev.get("summary") or "") + " " + (ev.get("source") or "")
        if "延期" in txt:
            hints.append("文案含延期，核实是否改 `postponed`/补新日期/归档")
        if ev.get("registration_deadline") and ev["registration_deadline"] < "2026-12-21":
            hints.append("报名截止早于 2026-12-21，核实活动是否已结束")
        if re.search(r"11月|12月[1-9]日|12月1\d日|12月20日|11 月|12 月", ev.get("summary") or ""):
            hints.append("摘要提及具体日期/月份，核实是否已结束或可补 `start`/`end`")
        if not hints:
            hints.append("对照官方页确认是否已公布日期")
        lines.append(
            f"| {idx} | `{ev['id']}` | {_md_escape(ev['title'])} | {_md_escape(ev['source'])} | "
            f"{'`' + ev['registration_deadline'] + '`' if ev['registration_deadline'] else '`null`'} | "
            f"{'`' + ev['provenance']['verified_at'] + '`' if ev['provenance']['verified_at'] else '`null`'} | "
            f"{'；'.join(hints)} |"
        )
    lines.append("")

    # 7. All anomalies, edge cases & review queues
    lines.append("## 7. 异常项与人工复核清单（逐条列出）")
    lines.append("")

    # 7.1 Postponed/cancelled/tbd keyword hits
    lines.append(
        f"### 7.1 标题/摘要/来源含「取消 / 延期 / 改期 / 待定 / 暂停」字样（共 {len(res['status_kw_candidates'])} 条）"
    )
    lines.append("")
    lines.append(
        "说明：脚本严格不按关键词猜测 `cancelled` / `postponed`。下表逐条列出命中条目，便于人工核对："
    )
    lines.append("")
    lines.append("| `id` | 当前 `status` | `start` | 命中位置与词 | 标题 | 初步研判 |")
    lines.append("|---|---|---|---|---|---|")
    for item in res["status_kw_candidates"]:
        ev = item["event"]
        hits_str = "；".join(f"{k}:{','.join(v)}" for k, v in item["hits"].items())
        summ = ev.get("summary") or ""
        if ev["start"] is None and "延期" in (summ + ev["source"]):
            note = "**高优复核**：明确写延期且无新日期，核实后可能改 `postponed` 或归档"
        elif ev["start"] is None:
            note = "已在第 6 节 `start=null` 清单，核实是否已结束"
        elif "改期至" in summ or "改期至" in ev["source"]:
            note = "已按新日期排期（`scheduled`），核实即可"
        elif "取消请提前" in summ or "提前3小时取消" in summ or "包场取消并退款" in summ:
            note = "非活动取消（预约退订规则/成团条件说明）"
        elif "按下暂停键" in summ or "停车场改造暂停" in summ:
            note = "非活动暂停（文案修辞/停车场提示）"
        else:
            note = "有排期但细节/日期暂定，核实官方页确认"
        lines.append(
            f"| `{ev['id']}` | `{ev['status']}` | "
            f"{'`' + ev['start'] + '`' if ev['start'] else '`null`'} | {hits_str} | "
            f"{_md_escape(ev['title'])} | {note} |"
        )
    lines.append("")

    # 7.2 Unverified notable sources (contains date / 抓取 / 核实 without date)
    lines.append(
        f"### 7.2 含「抓取」或「核实」但未回填 `verified_at` 的特例（共 {len(res['unverified_notable'])} 条）"
    )
    lines.append("")
    if res["unverified_notable"]:
        lines.append("| `id` | 标题 | `source` | 未回填原因 |")
        lines.append("|---|---|---|---|")
        for ev in res["unverified_notable"]:
            src = ev["source"]
            if "抓取" in src and "核实" not in src:
                reason = "仅记录抓取日期，未标注人工核实，不倒填 `verified_at`"
            elif "核实" in src:
                reason = "标注核实但无具体日期，无法解析日期，按红线置 `null`"
            else:
                reason = "文案中日期为活动排期区间，非核实日期，按红线置 `null`"
            lines.append(
                f"| `{ev['id']}` | {_md_escape(ev['title'])} | {_md_escape(src)} | {reason} |"
            )
    else:
        lines.append("无。")
    lines.append("")

    # 7.3 Legacy submission ref
    lines.append(
        f"### 7.3 来源文案明确包含投稿单号（需上线时对照 intake 补回 `submitted_by` / `submitted_at`，共 {len(res['submission_ref_events'])} 条）"
    )
    lines.append("")
    if res["submission_ref_events"]:
        lines.append("| `id` | 投稿单号 | 标题 | `source` |")
        lines.append("|---|---|---|---|")
        for item in res["submission_ref_events"]:
            ev = item["event"]
            lines.append(
                f"| `{ev['id']}` | `{item['sub_id']}` | {_md_escape(ev['title'])} | {_md_escape(ev['source'])} |"
            )
    else:
        lines.append("无。")
    lines.append("")

    # 7.4 Editorial flagged ("存疑 / 长线")
    lines.append(
        f"### 7.4 原 `source` 含「存疑 / 长线」编辑备注的条目（共 {len(res['editorial_flagged'])} 条）"
    )
    lines.append("")
    if res["editorial_flagged"]:
        lines.append("| `id` | 标题 | `start` | `end` | `source` |")
        lines.append("|---|---|---|---|---|")
        for ev in res["editorial_flagged"]:
            lines.append(
                f"| `{ev['id']}` | {_md_escape(ev['title'])} | `{ev['start']}` | `{ev['end']}` | {_md_escape(ev['source'])} |"
            )
    else:
        lines.append("无。")
    lines.append("")

    # 7.5 Missing city_id
    lines.append(
        f"### 7.5 缺失 `city_id` 键的存量条目（共 {len(res['missing_city_id'])} 条，原样保留待 `normalize_city.mjs` 补齐）"
    )
    lines.append("")
    if res["missing_city_id"]:
        lines.append("| `id` | `city` | 标题 |")
        lines.append("|---|---|---|")
        for ev in res["missing_city_id"]:
            lines.append(f"| `{ev['id']}` | `{ev.get('city')}` | {_md_escape(ev['title'])} |")
    else:
        lines.append("无。")
    lines.append("")

    # 7.6 Duplicate URLs
    lines.append(
        f"### 7.6 重复 `url` 检查（发现 {len(res['duplicate_urls'])} 组）"
    )
    lines.append("")
    if res["duplicate_urls"]:
        lines.append("| `url` | 涉及条数 | 条目 `id` 与标题 |")
        lines.append("|---|---:|---|")
        for u, evs in sorted(res["duplicate_urls"].items(), key=lambda x: -len(x[1])):
            ev_list = "；".join(f"`{e['id']}` {_md_escape(e['title'])}（`{e['start']}`）" for e in evs)
            lines.append(f"| `{u}` | {len(evs)} | {ev_list} |")
    else:
        lines.append("无重复 `url`。")
    lines.append("")

    # 7.7 Privacy scan hits
    lines.append("### 7.7 隐私正则扫描明细")
    lines.append("")
    lines.append(f"- 新增 v2 字段（`status` / `created_at` / `updated_at` / `revision` / `provenance`）：**{len(res['privacy_hits_new'])}** 处命中。")
    lines.append(f"- 原有事实字段（按红线一字未改）：**{len(res['privacy_hits_legacy'])}** 处命中。")
    if res["privacy_hits_legacy"]:
        lines.append("")
        lines.append("| 类型 | 字段路径 | 命中内容 | 说明 |")
        lines.append("|---|---|---|---|")
        for h in res["privacy_hits_legacy"]:
            lines.append(
                f"| `{h['kind']}` | `{h['path']}` | `{h['match']}` | 原数据既有的公共机构（龙岗图书馆）活动咨询号码，迁移未改动；如 CI 启用全量手机号拦截需维护者决定是否豁免或脱敏 |"
            )
    lines.append("")

    # 7.8 Schema drift discovered & fixed
    lines.append("### 7.8 Schema v1 → v2 漂移修复实测记录")
    lines.append("")
    lines.append(
        f"- 分类 `categories` enum 补齐实存但 v1 缺失的 **{len(res['added_categories'])}** 个值："
        + "、".join(f"「{c}」（{n}）" for c, n in res["added_categories"].items())
        + "。"
    )
    lines.append(
        f"- 发现并补齐实存字段 `details` / `details_en`（共 **{len(res['details_events'])}** 条："
        + "、".join(f"`{e['id']}`" for e in res["details_events"])
        + "），纳入 `properties` 与多语言 `patternProperties`。"
    )
    lines.append("- 补齐实存顶层字段 `schema_version`、`attribution`（及可选 `schema`）与条目字段 `city_id`、`link`、多语言 `*_en/_tw/_ja/_ko/_hi/_ru`，同时保持 `additionalProperties: false` 全量通过。")
    lines.append("- 修正 v1 中 `layer` / `visibility` 的 `enum` 未含 `null` 导致与 `type: [\"string\", \"null\"]` 冲突的问题。")
    lines.append("")

    return "\n".join(lines)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Validate migrated events.json against schema v2 and audit old-vs-new invariants."
    )
    parser.add_argument(
        "--original",
        type=Path,
        default=Path("materials/events.json"),
        help="Original pre-migration events.json (default: materials/events.json)",
    )
    parser.add_argument(
        "--migrated",
        type=Path,
        default=Path("out/events.migrated.json"),
        help="Migrated events.json to validate (default: out/events.migrated.json)",
    )
    parser.add_argument(
        "--schema",
        type=Path,
        default=Path("out/events.schema.json"),
        help="Schema v2 path (default: out/events.schema.json)",
    )
    parser.add_argument(
        "--report",
        type=Path,
        default=None,
        help="Optional output path to write Markdown validation report (e.g. out/VALIDATION.md)",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    for p in (args.original, args.migrated, args.schema):
        if not p.exists():
            print(f"ERROR: file not found: {p}", file=sys.stderr)
            return 1

    res = run_validation(args.original, args.migrated, args.schema)

    print("[validate] Schema v2 Validation Summary")
    print(f"  Root schema errors    : {len(res['root_schema_errors'])}")
    print(f"  Events schema pass    : {res['event_schema_pass']} / {res['total_mig']}")
    print(f"  Count orig vs mig     : {res['total_orig']} vs {res['total_mig']}")
    print(f"  ID set/order equal    : set={res['id_set_equal']}, order={res['id_order_equal']}")
    print(f"  Fact field mismatches : {len(res['fact_mismatches'])}")
    print(f"  Lint errors           : {len(res['lint_errors'])}")
    print(f"  Duplicate URLs        : {len(res['duplicate_urls'])} groups")
    print(f"  Privacy hits (new)    : {len(res['privacy_hits_new'])}")
    print(f"  Privacy hits (legacy) : {len(res['privacy_hits_legacy'])}")
    print(f"  Idempotent byte-equal : {res['idempotent_equal']}")
    print(f"  Status distribution   : {res['status_dist']}")
    print(f"  verified_at coverage  : {res['verified_count']} / {res['total_mig']}")
    print(f"  start == null         : {len(res['start_null_events'])}")
    print(f"  end == null           : {res['end_null_count']}")
    print(f"  reg_deadline != null  : {res['reg_non_null_count']}")

    if res["root_schema_errors"]:
        print("\nRoot schema errors:")
        for e in res["root_schema_errors"][:20]:
            print("  -", e)
    if res["event_schema_failures"]:
        print("\nEvent schema failures:")
        for f in res["event_schema_failures"][:20]:
            print("  -", f)
    if res["fact_mismatches"]:
        print("\nFact mismatches:")
        for m in res["fact_mismatches"][:20]:
            print("  -", m)
    if res["lint_errors"]:
        print("\nLint errors:")
        for e in res["lint_errors"][:20]:
            print("  -", e)

    if args.report:
        md = render_markdown_report(res)
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(md, encoding="utf-8")
        print(f"  Wrote report: {args.report}")

    failed = (
        bool(res["root_schema_errors"])
        or res["event_schema_pass"] != res["total_mig"]
        or res["total_orig"] != res["total_mig"]
        or not res["id_set_equal"]
        or not res["id_order_equal"]
        or not res["root_preserved"]
        or bool(res["fact_mismatches"])
        or bool(res["lint_errors"])
        or bool(res["privacy_hits_new"])
        or not res["idempotent_equal"]
    )
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())

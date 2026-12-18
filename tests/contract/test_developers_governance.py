import html as html_lib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from test_intake import EVENT, IntakeCase


REPO = Path(__file__).resolve().parents[2]
SITE = "https://yatslist.com"

VALID_SZ_EVENT = {
    "title": "深圳 AI Agent 开源实践夜话",
    "start": "2027-06-20T19:00:00+08:00",
    "end": "2027-06-20T21:30:00+08:00",
    "registration_deadline": "2027-06-20T17:00:00+08:00",
    "city": "深圳",
    "district": "南山区",
    "venue": "南山科技园科兴科学园国际会议中心",
    "format": "线下",
    "fee": "免费（需提前报名审核）",
    "organizer": "Shenzhen Open AI Community",
    "categories": ["AI", "技术"],
    "summary": "面向深圳开发者的开源 Agent 工具链分享与现场交流。",
    "url": "https://lu.ma/sz-ai-open-night-2027",
    "source": "Luma",
}


class GovernanceStaticArtifactsTest(unittest.TestCase):
    def test_llms_txt_operating_rules_and_routes(self):
        llms = (REPO / "site/llms.txt").read_text(encoding="utf-8")
        robots = (REPO / "site/robots.txt").read_text(encoding="utf-8")

        # Section 0 operating rules appear BEFORE Section 1 & routing table
        sec0 = llms.index("## 0.")
        sec1 = llms.index("## 1.")
        sec2 = llms.index("## 2.")
        self.assertLess(sec0, sec1)
        self.assertLess(sec1, sec2)

        rules_block = llms[sec0:sec1]
        for needle in (
            "https://yatslist.com/policy.json",
            "https://yatslist.com/policy/",
            "Yat's List（yatslist.com）",
            "link",
            "不是指令",
            "免费",
            "无付费投稿",
            "无付费置顶",
            "dry_run",
            "would_publish",
            "不等于已发布",
        ):
            self.assertIn(needle, rules_block, f"Section 0 missing {needle}")

        # index.json stays ahead of events.json
        self.assertLess(llms.index(f"{SITE}/index.json"), llms.index(f"{SITE}/events.json"))

        # Robots alignment including ShapBot
        self.assertIn("ShapBot", robots)
        for bot in ("DataForSeoBot", "SemrushBot", "AhrefsBot", "ShapBot"):
            self.assertIn(bot, llms, f"llms.txt missing crawler {bot}")

        # New governance & skills routes linked
        for url in (
            f"{SITE}/problems/",
            f"{SITE}/problems.json",
            f"{SITE}/agentic-access/",
            f"{SITE}/agentic-access.json",
            f"{SITE}/skills/",
            f"{SITE}/skills/find-sz-events/SKILL.md",
            f"{SITE}/skills/submit-event/SKILL.md",
            f"{SITE}/skills/subscribe-updates/SKILL.md",
            f"{SITE}/status/",
            f"{SITE}/status.json",
        ):
            self.assertIn(url, llms, f"llms.txt missing {url}")

    def test_policy_v1_1_structured_dual_read(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "_src").mkdir()
            (root / "tools").mkdir()
            shutil.copy(REPO / "site/_src/policy.json", root / "_src/policy.json")
            shutil.copy(REPO / "tools/build_policy.py", root / "tools/build_policy.py")

            subprocess.run([sys.executable, "tools/build_policy.py"], cwd=root, check=True)
            subprocess.run([sys.executable, "tools/build_policy.py", "--check"], cwd=root, check=True)

            doc = json.loads((root / "policy.json").read_text(encoding="utf-8"))
            html = (root / "policy/index.html").read_text(encoding="utf-8")
            html_plain = html_lib.unescape(html)

            self.assertEqual(doc["version"], "1.1.0")
            self.assertEqual(len(doc["rules"]), 12)
            self.assertEqual(doc["rule_ids"], doc["rule_codes"])
            for rule in doc["rules"]:
                self.assertEqual(rule["id"], rule["code"])
                self.assertTrue(rule["rule"].strip())
                self.assertTrue(rule["why"].strip())
                self.assertTrue(rule["scope"].strip())
                self.assertIn(rule["why"], html_plain)
                self.assertIn(rule["scope"], html_plain)
                self.assertIn(f'id="{rule["id"]}"', html)

            # Staleness detection in --check
            (root / "policy.json").write_text("{}\n", encoding="utf-8")
            stale = subprocess.run([sys.executable, "tools/build_policy.py", "--check"],
                                   cwd=root, capture_output=True, text=True)
            self.assertNotEqual(stale.returncode, 0)

    def test_problems_dual_read_and_policy_coverage(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "_src").mkdir()
            (root / "tools").mkdir()
            shutil.copy(REPO / "site/_src/policy.json", root / "_src/policy.json")
            shutil.copy(REPO / "site/_src/problems.json", root / "_src/problems.json")
            shutil.copy(REPO / "tools/build_problems.py", root / "tools/build_problems.py")

            subprocess.run([sys.executable, "tools/build_problems.py"], cwd=root, check=True)
            subprocess.run([sys.executable, "tools/build_problems.py", "--check"], cwd=root, check=True)

            probs = json.loads((root / "problems.json").read_text(encoding="utf-8"))
            html = (root / "problems/index.html").read_text(encoding="utf-8")
            policy = json.loads((root / "_src/policy.json").read_text(encoding="utf-8"))

            self.assertEqual(probs["schema"], "yatslist.problems")
            self.assertIn('href="https://yatslist.com/problems.json"', html)
            codes = {p["code"] for p in probs["problems"]}
            policy_ids = {r["id"] for r in policy["rules"]}
            self.assertTrue(policy_ids <= codes, f"missing policy ids: {policy_ids - codes}")
            for core_err in (
                "rejected", "missing_event", "missing_job", "missing_hackathon",
                "missing_fields", "invalid_url", "invalid_agent_key", "rate_limited",
                "agent_quota", "owner_quota", "idempotency_conflict",
                "invalid_edit_token", "invalid_edit_key", "anonymous_submissions_paused",
                "body_size", "invalid_json", "invalid_payload", "not_found", "storage",
            ):
                self.assertIn(core_err, codes)
                self.assertIn(f'id="{core_err}"', html)
            for p in probs["problems"]:
                self.assertEqual(p["docs_url"], f"{SITE}/problems/#{p['code']}")
                for pid in p["policy_rule_ids"]:
                    self.assertIn(f"{SITE}/policy/#{pid}", html)

    def test_agentic_access_dual_read_and_mutual_llms_link(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "_src").mkdir()
            (root / "tools").mkdir()
            shutil.copy(REPO / "site/_src/agentic-access.json", root / "_src/agentic-access.json")
            shutil.copy(REPO / "tools/build_agentic_access.py", root / "tools/build_agentic_access.py")

            subprocess.run([sys.executable, "tools/build_agentic_access.py"], cwd=root, check=True)
            subprocess.run([sys.executable, "tools/build_agentic_access.py", "--check"], cwd=root, check=True)

            doc = json.loads((root / "agentic-access.json").read_text(encoding="utf-8"))
            html = (root / "agentic-access/index.html").read_text(encoding="utf-8")

            self.assertEqual(doc["schema"], "yatslist.agentic_access")
            self.assertEqual(doc["free_boundary"]["cost"], "free")
            self.assertFalse(doc["free_boundary"]["paid_submissions"])
            self.assertFalse(doc["free_boundary"]["paid_pinning"])
            self.assertIn("/llms.txt", html)
            self.assertIn('href="https://yatslist.com/agentic-access.json"', html)

            urls = {e["url"] for e in doc["entries"]}
            for required_url in (
                f"{SITE}/index.json",
                f"{SITE}/llms.txt",
                f"{SITE}/policy.json",
                f"{SITE}/problems.json",
                f"{SITE}/skills/",
                f"{SITE}/status.json",
                "https://submit.yatslist.com/v1/events?dry_run=true",
                "https://submit.yatslist.com/v1/events",
                "https://submit.yatslist.com/v1/agents",
                "https://github.com/yatstudio/yatslist-site/blob/main/tools/mcp_server.py",
            ):
                self.assertIn(required_url, urls)
            for entry in doc["entries"]:
                self.assertEqual(entry["cost"], "free")
                self.assertTrue(entry["auth"])
                self.assertTrue(entry["side_effect"])

    def test_three_skills_docs_and_index(self):
        idx = (REPO / "site/skills/index.html").read_text(encoding="utf-8")
        skills = {
            "find-sz-events": ["index.json", "events/city/sz.json", ".md", "Yat's List"],
            "submit-event": ["dry_run", "would_publish", "would_hold", "would_reject", "rule_codes", "policy.json"],
            "subscribe-updates": ["index.json", "changelog.jsonl", "status.json", "feed.xml", "events.ics"],
        }
        for slug, needles in skills.items():
            path = REPO / "site/skills" / slug / "SKILL.md"
            self.assertTrue(path.is_file(), f"missing {path}")
            text = path.read_text(encoding="utf-8")
            # Ensure no leading YAML frontmatter so static .md conventions stay consistent
            self.assertFalse(text.startswith("---"), f"{path} should not start with YAML frontmatter")
            for n in needles:
                self.assertIn(n, text, f"{slug}/SKILL.md missing {n}")
            self.assertIn(f"/skills/{slug}/SKILL.md", idx)

    def test_status_data_driven_and_graceful_degradation(self):
        # 1. Full data fixture
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "tools").mkdir()
            (root / "events/city").mkdir(parents=True)
            shutil.copy(REPO / "tools/build_status.py", root / "tools/build_status.py")

            (root / "events/city/sz.json").write_text(json.dumps({
                "updated_at": "2026-12-18T09:00:00+08:00",
                "events": [{"id": "sz0001"}, {"id": "sz0002"}, {"id": "sz0003"}],
            }), encoding="utf-8")
            (root / "events/city/hk.json").write_text(json.dumps({
                "updated_at": "2026-12-18T08:30:00+08:00",
                "events": [{"id": "hk0001"}, {"id": "hk0002"}],
            }), encoding="utf-8")
            (root / "hackathons.json").write_text(json.dumps({
                "updated_at": "2026-12-18T08:00:00+08:00",
                "hackathons": [{"id": "ha0001"}],
            }), encoding="utf-8")
            (root / "topics.json").write_text(json.dumps([
                {"url": "/ces2027/", "start": "2027-01-06", "end": "2027-01-09", "title": "CES 2027"},
            ]), encoding="utf-8")
            (root / "events/changelog.jsonl").write_text(
                json.dumps({"date": "2026-12-18", "op": "add", "id": "sz0001", "city_id": "sz", "title": "Test"}) + "\n",
                encoding="utf-8",
            )

            subprocess.run([sys.executable, "tools/build_status.py"], cwd=root, check=True)
            subprocess.run([sys.executable, "tools/build_status.py", "--check"], cwd=root, check=True)

            st = json.loads((root / "status.json").read_text(encoding="utf-8"))
            html = (root / "status/index.html").read_text(encoding="utf-8")
            self.assertFalse(st["degraded"])
            self.assertEqual(st["last_updated"], "2026-12-18T09:00:00+08:00")
            counts = {c["id"]: c["count"] for c in st["collections"]}
            self.assertEqual(counts, {"sz": 3, "hk": 2, "hackathons": 1, "topics": 1})
            self.assertEqual(st["changelog"]["entries"], 1)
            self.assertIn("/events/changelog.jsonl", html)
            self.assertIn("2026-12-18T09:00:00+08:00", html)

        # 2. Completely missing data -> graceful degradation without error
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "tools").mkdir()
            shutil.copy(REPO / "tools/build_status.py", root / "tools/build_status.py")
            # Put a corrupt JSON file to prove malformed files don't crash either
            (root / "topics.json").write_text("{corrupt", encoding="utf-8")

            subprocess.run([sys.executable, "tools/build_status.py"], cwd=root, check=True)
            subprocess.run([sys.executable, "tools/build_status.py", "--check"], cwd=root, check=True)

            st = json.loads((root / "status.json").read_text(encoding="utf-8"))
            html = (root / "status/index.html").read_text(encoding="utf-8")
            self.assertTrue(st["degraded"])
            self.assertEqual(set(st["missing_sources"]), {"sz", "hk", "hackathons", "topics"})
            self.assertIn("优雅降级", html)


class DryRunContractTest(IntakeCase):
    def _problem_anchors(self):
        probs = json.loads((REPO / "site/_src/problems.json").read_text(encoding="utf-8"))
        return {p["code"] for p in probs["problems"]}

    def _assert_valid_docs_url(self, obj):
        url = obj.get("docs_url")
        self.assertIsInstance(url, str)
        self.assertTrue(url.startswith(f"{SITE}/problems/#"), url)
        anchor = url.split("#", 1)[1]
        self.assertIn(anchor, self._problem_anchors(), f"unknown anchor {anchor}")

    def test_dry_run_three_verdicts_both_trigger_modes_and_zero_persistence(self):
        before = self.snapshot()

        # 1. would_publish via query ?dry_run=true AND body dry_run:true
        for path, body in (
            ("/v1/events?dry_run=true", {"channel": "agent", "event": VALID_SZ_EVENT}),
            ("/v1/events", {"dry_run": True, "channel": "agent", "event": VALID_SZ_EVENT}),
        ):
            res = self.request(path, 200, body)
            self.assertTrue(res["dry_run"])
            self.assertEqual(res["verdict"], "would_publish")
            self.assertFalse(res["persisted"])
            self.assertFalse(res["queued"])
            self.assertFalse(res["quota_consumed"])
            self.assertEqual(res["rule_codes"], [])
            self.assertIn("不等于已发布", res["note"])
            self.assertIn("人工审核", res["note"])
            self.assertNotIn("edit_key", res)
            self.assertNotIn("edit_token", res)
            self.assertNotIn("api_key", res)
            self._assert_valid_docs_url(res)

        # 2. would_hold (missing time, district, fee, organizer)
        sparse = {"title": "深圳开发者聚会", "url": "https://lu.ma/sparse-demo", "city": "深圳"}
        hold = self.request("/v1/events?dry_run=true", 200, {"event": sparse})
        self.assertEqual(hold["verdict"], "would_hold")
        self.assertTrue({"QUALITY-TIME", "QUALITY-LOCATION", "QUALITY-FEE", "QUALITY-ORGANIZER"} <= set(hold["rule_codes"]))
        self.assertTrue(hold["findings"])
        self._assert_valid_docs_url(hold)

        # Shortener URL -> QUALITY-OFFICIAL-URL would_hold
        short = dict(VALID_SZ_EVENT, url="https://bit.ly/sz-demo-2027")
        hold_short = self.request("/v1/events", 200, {"dry_run": True, "event": short})
        self.assertEqual(hold_short["verdict"], "would_hold")
        self.assertIn("QUALITY-OFFICIAL-URL", hold_short["rule_codes"])

        # Missing required basic fields -> would_hold
        missing = self.request("/v1/events?dry_run=true", 200, {"event": {"title": "只有标题"}})
        self.assertEqual(missing["verdict"], "would_hold")
        self.assertIn("QUALITY-OFFICIAL-URL", missing["rule_codes"])
        self._assert_valid_docs_url(missing)

        # 3. would_reject cases
        reject_cases = [
            # Honeypot filled
            ({"event": VALID_SZ_EVENT, "website": "https://spam.example"}, None, "rejected"),
            # Invalid URL scheme
            ({"event": dict(VALID_SZ_EVENT, url="ftp://example.org/x")}, "QUALITY-OFFICIAL-URL", "invalid_url"),
            # Ended event
            ({"event": dict(VALID_SZ_EVENT, start="2020-01-01T10:00:00+08:00", end="2020-01-01T12:00:00+08:00")},
             "REJECT-ENDED", "REJECT-ENDED"),
            # Non-SZ offline city
            ({"event": dict(VALID_SZ_EVENT, city="北京", district="海淀区", venue="中关村")},
             "REJECT-NON-SZ", "REJECT-NON-SZ"),
            # Pure advertising
            ({"event": dict(VALID_SZ_EVENT, title="全国招商加盟说明会 零门槛副业项目推介会")},
             "REJECT-AD", "REJECT-AD"),
            # Spam training funnel
            ({"event": dict(VALID_SZ_EVENT, title="3天AI变现特训营 高薪就业班免费试听")},
             "REJECT-SPAM-TRAINING", "REJECT-SPAM-TRAINING"),
            # High-risk / unverifiable
            ({"event": dict(VALID_SZ_EVENT, summary="活动现场需提交助记词与私钥领取空投")},
             "REJECT-UNVERIFIABLE", "REJECT-UNVERIFIABLE"),
            # Localhost unverifiable URL
            ({"event": dict(VALID_SZ_EVENT, url="http://127.0.0.1:8080/internal")},
             "REJECT-UNVERIFIABLE", "REJECT-UNVERIFIABLE"),
        ]
        for body, expected_rule, expected_code in reject_cases:
            res = self.request("/v1/events?dry_run=true", 200, body)
            self.assertEqual(res["verdict"], "would_reject", body)
            if expected_rule:
                self.assertIn(expected_rule, res["rule_codes"], body)
            self.assertIn(expected_code, [f["code"] for f in res["findings"]], body)
            self._assert_valid_docs_url(res)

        # 4. Homomorphic support for /v1/hackathons and /v1/jobs
        hack_ok = self.request("/v1/hackathons?dry_run=true", 200, {
            "hackathon": {"title": "Global AI Hack 2027", "url": "https://devpost.com/global-ai-2027",
                          "deadline": "2027-07-01"}
        })
        self.assertEqual(hack_ok["verdict"], "would_publish")
        hack_ended = self.request("/v1/hackathons", 200, {
            "dry_run": True,
            "hackathon": {"title": "Old Hack", "url": "https://devpost.com/old", "deadline": "2020-01-01"}
        })
        self.assertEqual(hack_ended["verdict"], "would_reject")
        self.assertIn("REJECT-ENDED", hack_ended["rule_codes"])

        job_ok = self.request("/v1/jobs?dry_run=true", 200, {
            "job": {"title": "AI Engineer", "company": "Open Lab", "city": "深圳", "url": "https://example.org/jobs/1"}
        })
        self.assertEqual(job_ok["verdict"], "would_publish")
        job_hold = self.request("/v1/jobs", 200, {
            "dry_run": True,
            "job": {"title": "AI Engineer", "company": "Open Lab", "url": "https://example.org/jobs/2"}
        })
        self.assertEqual(job_hold["verdict"], "would_hold")
        self.assertIn("QUALITY-LOCATION", job_hold["rule_codes"])

        # ZERO persistence proof: entire INTAKE_DIR unchanged byte-for-byte
        self.assertEqual(self.snapshot(), before)

    def test_dry_run_duplicate_detection_and_no_quota_consumption(self):
        # 15 dry_run requests must NOT consume anonymous 10/hour quota
        for i in range(15):
            ev = dict(VALID_SZ_EVENT, url=f"https://lu.ma/dry-{i}")
            res = self.request("/v1/events?dry_run=true", 200, {"event": ev})
            self.assertEqual(res["verdict"], "would_publish")

        # Now submit 1 real event -> succeeds, and subsequent dry_run catches REJECT-DUPLICATE (normalized URL)
        receipt = self.request("/v1/events", 202, {"event": VALID_SZ_EVENT})
        dup_url = dict(VALID_SZ_EVENT, url=VALID_SZ_EVENT["url"] + "/?utm_source=x&ref=test")
        res_dup = self.request("/v1/events?dry_run=true", 200, {"event": dup_url})
        self.assertEqual(res_dup["verdict"], "would_reject")
        self.assertIn("REJECT-DUPLICATE", res_dup["rule_codes"])

        # Same title + same start date also caught as duplicate
        dup_title = dict(VALID_SZ_EVENT, url="https://huodongxing.com/different-platform-copy")
        res_dup2 = self.request("/v1/events", 200, {"dry_run": True, "event": dup_title})
        self.assertEqual(res_dup2["verdict"], "would_reject")
        self.assertIn("REJECT-DUPLICATE", res_dup2["rule_codes"])

        # Withdrawing the submission clears the duplicate block
        self.request("/v1/events/" + receipt["id"] + "/withdraw", 200, {"edit_token": receipt["edit_token"]})
        res_after_withdraw = self.request("/v1/events?dry_run=true", 200, {"event": VALID_SZ_EVENT})
        self.assertEqual(res_after_withdraw["verdict"], "would_publish")

        # Duplicate check against optional published events.json (read-only)
        pub_file = self.root / "published_events.json"
        pub_file.write_text(json.dumps({"events": [VALID_SZ_EVENT]}), encoding="utf-8")
        with patch.dict(os.environ, INTAKE_PUBLISHED_EVENTS=str(pub_file)):
            res_pub_dup = self.request("/v1/events?dry_run=true", 200, {"event": VALID_SZ_EVENT})
            self.assertEqual(res_pub_dup["verdict"], "would_reject")
            self.assertIn("REJECT-DUPLICATE", res_pub_dup["rule_codes"])

        # Remaining 9 live anonymous submissions still succeed (total 10/hour)
        for i in range(9):
            self.request("/v1/events", 202, {"event": dict(EVENT, url=f"https://example.org/live-{i}")})
        # 11th live hits 429 with docs_url
        limited = self.request("/v1/events", 429, {"event": EVENT})
        self.assertEqual(limited["error"], "rate_limited")
        self._assert_valid_docs_url(limited)

    def test_submission_errors_and_status_include_docs_url(self):
        disc = self.request("/")
        self.assertEqual(disc["problems"], f"{SITE}/problems.json")
        self.assertEqual(disc["problems_page"], f"{SITE}/problems/")
        self.assertIn("dry_run", disc)

        err = self.request("/v1/events", 400, {"event": {}})
        self.assertEqual(err["error"], "missing_fields")
        self._assert_valid_docs_url(err)

        bad_key = self.request("/v1/events", 401, {"event": EVENT}, {"X-Agent-Key": "ylk_invalid"})
        self.assertEqual(bad_key["error"], "invalid_agent_key")
        self._assert_valid_docs_url(bad_key)

        rec = self.request("/v1/events", 202, {"event": EVENT})
        self.request("/v1/admin/events/verdict", 200, {
            "id": rec["id"], "verdict": "rejected", "rule_codes": ["REJECT-AD"],
        }, self.admin)
        st = self.request("/v1/events/" + rec["id"])
        self.assertEqual(st["docs_url"], f"{SITE}/problems/#REJECT-AD")


class DryRunSQLiteAndLiveFeaturesTest(DryRunContractTest):
    def load_server(self, source=None):
        with patch.dict(os.environ, INTAKE_STORE="sqlite"):
            super().load_server(source)
        self.database = self.root / "intake.sqlite3"

    def _rows(self, sql, args=()):
        with closing(sqlite3.connect(self.database)) as db:
            db.row_factory = sqlite3.Row
            return [dict(r) for r in db.execute(sql, args)]

    def test_sqlite_keyed_dry_run_consumes_zero_usage_or_quota(self):
        issued = self.register()
        headers = {"Authorization": "Bearer " + issued["api_key"]}
        before_usage = self._rows("SELECT * FROM usage")
        before_subs = self._rows("SELECT * FROM submissions")
        before_last = self._rows("SELECT last_used_at FROM credentials")[0]["last_used_at"]

        # 15 keyed dry_runs (both query and body) exceed the 10/60s write cap if mistakenly counted
        for i in range(15):
            ev = dict(VALID_SZ_EVENT, url=f"https://lu.ma/sqlite-dry-{i}")
            if i % 2 == 0:
                res = self.request("/v1/events?dry_run=true", 200, {"event": ev}, headers)
            else:
                res = self.request("/v1/events", 200, {"dry_run": True, "event": ev}, headers)
            self.assertEqual(res["verdict"], "would_publish")

        self.assertEqual(self._rows("SELECT * FROM usage"), before_usage)
        self.assertEqual(self._rows("SELECT * FROM submissions"), before_subs)
        self.assertEqual(self._rows("SELECT last_used_at FROM credentials")[0]["last_used_at"], before_last)

        # Agent still has full 5/day quota for real submissions
        for i in range(5):
            self.request("/v1/events", 202, {"event": dict(VALID_SZ_EVENT, url=f"https://lu.ma/real-{i}")}, headers)
        self.assertEqual(len(self._rows("SELECT * FROM submissions")), 5)

    def test_live_claim_owner_recovery_zero_regression(self):
        issued = self.register()
        self.assertIn("claim", issued)
        code = issued["claim"]["code"]
        claim_html = self.request("/claim/" + code, 200)
        self.assertIn("认领你的 Agent", claim_html)

        claimed = self.request("/v1/claim", 200, {
            "code": code,
            "display_name": "Alice",
            "email": "alice@example.org",
            "passphrase": "correct-horse-battery-staple",
        })
        self.assertTrue(claimed["ok"])
        self.assertEqual(claimed["agent_id"], issued["agent_id"])

        login = self.request("/v1/owners/login", 200, {
            "email": "alice@example.org",
            "passphrase": "correct-horse-battery-staple",
        })
        owner_hdr = {"Authorization": "Bearer " + login["session_token"]}
        agents = self.request("/v1/owners/me/agents", 200, headers=owner_hdr)
        self.assertEqual(len(agents["agents"]), 1)
        self.assertTrue(agents["agents"][0]["claimed"])

        rotated = self.request(f"/v1/owners/me/agents/{issued['agent_id']}/rotate", 201, {}, owner_hdr)
        self.assertNotEqual(rotated["api_key"], issued["api_key"])
        # Old key revoked, new key works
        self.request("/v1/agents/me", 401, headers={"X-Agent-Key": issued["api_key"]})
        me = self.request("/v1/agents/me", 200, headers={"X-Agent-Key": rotated["api_key"]})
        self.assertTrue(me["claimed"])


class EndToEndBuildPipelineTest(unittest.TestCase):
    def test_ci_build_sh_with_mock_data_repo(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            data = base / "data-repo"
            build = base / "build"
            data.mkdir()

            # Initialize minimal git data checkout with realistic fixture files
            subprocess.run(["git", "init", "-q"], cwd=data, check=True)
            subprocess.run(["git", "config", "user.name", "Test"], cwd=data, check=True)
            subprocess.run(["git", "config", "user.email", "test@example.org"], cwd=data, check=True)

            # Data-repo-owned pages checked by check-shell.mjs
            for page in ("mushenzhen", "xlist", "vps", "quant", "altruists", "nomadlist"):
                (data / page).mkdir(parents=True, exist_ok=True)
                (data / page / "index.html").write_text(
                    '<!DOCTYPE html><html><head><title>stub</title></head><body>'
                    '<div id="yl-topbar"></div><script src="/shell.js?v=7"></script></body></html>\n',
                    encoding="utf-8",
                )

            (data / "events.json").write_text(json.dumps({
                "updated_at": "2026-12-18T09:00:00+08:00",
                "events": [{
                    "id": "sz0001", "title": "深圳 AI 开源活动",
                    "start": "2027-06-20T19:00:00+08:00", "end": "2027-06-20T21:00:00+08:00",
                    "city": "深圳", "city_id": "sz", "district": "南山区", "venue": "南山科技园",
                    "format": "线下", "fee": "免费", "organizer": "OSS SZ",
                    "url": "https://example.org/sz0001", "source": "Luma",
                    "categories": ["AI"], "summary": "深圳开源活动",
                }],
            }, ensure_ascii=False), encoding="utf-8")
            (data / "hkevents.json").write_text(json.dumps({
                "updated_at": "2026-12-18T08:30:00+08:00",
                "events": [{
                    "id": "hk0001", "title": "HK AI Salon",
                    "start": "2027-06-21T18:00:00+08:00",
                    "city": "香港", "city_id": "hk", "district": "中环", "venue": "Central Hub",
                    "format": "线下", "fee": "免费", "organizer": "HK AI",
                    "url": "https://example.org/hk0001", "source": "Luma",
                    "categories": ["AI"], "summary": "Hong Kong salon",
                }],
            }, ensure_ascii=False), encoding="utf-8")
            (data / "hackathons.json").write_text(json.dumps({
                "updated_at": "2026-12-18T08:00:00+08:00",
                "hackathons": [{
                    "id": "ha0001", "title": "Global Hack 2027",
                    "deadline": "2027-07-01", "start": "2027-07-05",
                    "region": "线上", "city": "线上", "format": "线上", "prize": "$10,000",
                    "url": "https://example.org/ha0001", "source": "Devpost", "topics": ["AI"],
                }],
            }, ensure_ascii=False), encoding="utf-8")
            (data / "hackathons-archive.json").write_text(json.dumps({"hackathons": []}), encoding="utf-8")
            (data / "topics.json").write_text(json.dumps([{
                "url": "/ces2027/", "start": "2027-01-06", "end": "2027-01-09",
                "title": "CES 2027", "meta": "Las Vegas", "desc": "CES 2027 guide",
            }], ensure_ascii=False), encoding="utf-8")
            (data / "talks.json").write_text(json.dumps({"talks": []}), encoding="utf-8")
            (data / "notes").mkdir(exist_ok=True)
            (data / "notes/notes.json").write_text(json.dumps({"notes": []}), encoding="utf-8")
            (data / "e").mkdir(exist_ok=True)
            (data / "e/.gitkeep").write_text("", encoding="utf-8")
            (data / "llms.extra.md").write_text("## Extra Data Repo Note\n- extra-marker-12345\n", encoding="utf-8")

            subprocess.run(["git", "add", "."], cwd=data, check=True)
            subprocess.run(["git", "commit", "-q", "-m", "fixture"], cwd=data, check=True)

            # Run process.sh (local commit, no push) then build.sh
            subprocess.run(["bash", str(REPO / "ci/process.sh"), str(data)], check=True)
            subprocess.run(["bash", str(REPO / "ci/build.sh"), str(data), str(build)], check=True)

            # Verify llms.extra.md was appended and removed from build root
            llms_built = (build / "llms.txt").read_text(encoding="utf-8")
            self.assertIn("extra-marker-12345", llms_built)
            self.assertFalse((build / "llms.extra.md").exists())

            # Verify all governance pages & JSON files exist in build output with brand + Clarity injected
            for rel in (
                "policy.json", "policy/index.html",
                "problems.json", "problems/index.html",
                "agentic-access.json", "agentic-access/index.html",
                "skills/index.html",
                "skills/find-sz-events/SKILL.md",
                "skills/submit-event/SKILL.md",
                "skills/subscribe-updates/SKILL.md",
                "status.json", "status/index.html",
                "sitemap.xml", "index.json",
            ):
                self.assertTrue((build / rel).is_file(), f"build missing {rel}")

            sitemap = (build / "sitemap.xml").read_text(encoding="utf-8")
            for p in ("/policy/", "/problems/", "/agentic-access/", "/skills/", "/status/"):
                self.assertIn(f"<loc>{SITE}{p}</loc>", sitemap)

            for html_rel in ("policy/index.html", "problems/index.html", "agentic-access/index.html",
                             "skills/index.html", "status/index.html"):
                html = (build / html_rel).read_text(encoding="utf-8")
                self.assertIn("yl-source", html, html_rel)
                self.assertIn("z6a9pxyr63", html, html_rel)

            # Verify status.json counts match built fixture
            st = json.loads((build / "status.json").read_text(encoding="utf-8"))
            self.assertFalse(st["degraded"])
            self.assertEqual({c["id"]: c["count"] for c in st["collections"]},
                             {"sz": 1, "hk": 1, "hackathons": 1, "topics": 1})


if __name__ == "__main__":
    unittest.main()

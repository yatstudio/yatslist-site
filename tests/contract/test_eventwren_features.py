import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from unittest.mock import patch

from test_intake import IntakeCase, EVENT


REPO = Path(__file__).resolve().parents[2]


class SearchContract(unittest.TestCase):
    def run_search(self, events, query):
        script = (
            "const YLSearch = require(process.argv[1]);\n"
            "const events = JSON.parse(process.argv[2]);\n"
            "const q = process.argv[3];\n"
            "const hits = YLSearch.filter(events, q).map(e => e.id);\n"
            "console.log(JSON.stringify(hits));\n"
        )
        res = subprocess.run(
            ["node", "-e", script, str(REPO / "site" / "search.js"), json.dumps(events, ensure_ascii=False), query],
            capture_output=True, text=True, check=True,
        )
        return json.loads(res.stdout)

    def test_multiword_shenzhen_ai_founders_and_chinese_regressions(self):
        # Fixture modeled on e/4yjbi5 (12-25 宝安中心) plus distractor events
        events = [
            {
                "id": "4yjbi5",
                "title": "AI见未来 Christmas Party",
                "title_en": "AI See the Future Christmas Party",
                "start": "2026-12-25T19:00:00+08:00",
                "city": "深圳",
                "district": "宝安区",
                "venue": "宝安中心",
                "organizer": "Founders Community",
                "summary": "12月25日宝安中心 AI 创始人与创业者圣诞聚会",
                "summary_en": "Shenzhen gathering for AI builders and founders on Christmas night.",
                "categories": ["AI", "创业"],
            },
            {
                "id": "szweb3",
                "title": "Shenzhen Web3 Builder Night",
                "start": "2026-12-26T19:00:00+08:00",
                "city": "深圳",
                "district": "南山区",
                "venue": "后海",
                "organizer": "Web3 Club",
                "summary": "深圳 Web3 开发者交流会",
                "categories": ["Web3"],
            },
            {
                "id": "szai02",
                "title": "深圳 AI 开源技术沙龙",
                "start": "2026-12-27T14:00:00+08:00",
                "city": "深圳",
                "district": "福田区",
                "venue": "福田中心",
                "organizer": "OSS SZ",
                "summary": "开源大模型部署实战分享",
                "categories": ["AI", "技术"],
            },
        ]
        # Core bug fix: multi-word English query finds e/4yjbi5 via AND (excludes Web3 & non-founder AI events)
        self.assertEqual(self.run_search(events, "Shenzhen AI Founders"), ["4yjbi5"])
        # Single-word queries still work
        self.assertIn("4yjbi5", self.run_search(events, "Shenzhen"))
        self.assertEqual(self.run_search(events, "Founders"), ["4yjbi5"])
        self.assertEqual(self.run_search(events, "Founder"), ["4yjbi5"])
        # Chinese & existing queries do not regress
        self.assertEqual(self.run_search(events, "AI见未来"), ["4yjbi5"])
        self.assertEqual(self.run_search(events, "圣诞"), ["4yjbi5"])
        self.assertEqual(self.run_search(events, "Christmas Party"), ["4yjbi5"])
        self.assertEqual(self.run_search(events, "宝安中心"), ["4yjbi5"])
        # Mixed CJK+ASCII without space
        self.assertEqual(self.run_search(events, "深圳AI"), ["4yjbi5", "szai02"])
        # Synonym/city match when literal "Shenzhen" is absent in English fields
        no_en_sz = [dict(events[0], summary_en="Christmas meetup for founders"), events[1]]
        self.assertEqual(self.run_search(no_en_sz, "Shenzhen AI Founders"), ["4yjbi5"])
        # OR degradation when AND yields zero results: highest token overlap wins
        self.assertEqual(self.run_search(events, "Shenzhen Founders UnmatchedToken"), ["4yjbi5"])
        # Single completely unmatched query returns empty
        self.assertEqual(self.run_search(events, "NonexistentXYZ123"), [])


class SublistFeedsContract(unittest.TestCase):
    def test_pages_declare_alternate_and_visible_feeds(self):
        checks = [
            (
                REPO / "site/_src/pages/szevents/index.html",
                'type="application/rss+xml"',
                "https://yatslist.com/sz/feed.xml",
                "https://yatslist.com/events/city/sz.json",
                "/sz/feed.xml",
                "/sz/events.ics",
            ),
            (
                REPO / "site/_src/pages/hkevents/index.html",
                'type="application/rss+xml"',
                "https://yatslist.com/hk/feed.xml",
                "https://yatslist.com/events/city/hk.json",
                "/hk/feed.xml",
                "/hk/events.ics",
            ),
            (
                REPO / "site/hackathons/index.html",
                'type="application/rss+xml"',
                "https://yatslist.com/hackathons/feed.xml",
                "https://yatslist.com/hackathons.json",
                "/hackathons/feed.xml",
                "/hackathons/events.ics",
            ),
        ]
        for path, *needles in checks:
            html = path.read_text(encoding="utf-8")
            for needle in needles:
                self.assertIn(needle, html, f"{path.name} missing {needle}")

    def test_generated_sublist_rss_and_ics_valid(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        (root / "tools").mkdir()
        for tool in ("cities.mjs", "categories.mjs", "feeds.mjs", "build_slices.mjs",
                     "build_views.mjs", "promote_root_events.mjs", "build_index.mjs"):
            shutil.copy(REPO / "tools" / tool, root / "tools")
        shutil.copy(REPO / "site/cities.json", root)
        (root / "topics.json").write_text("[]", encoding="utf-8")
        (root / "events.json").write_text(json.dumps({
            "updated_at": "2026-12-18T09:00:00+08:00",
            "events": [
                {
                    "id": "4yjbi5", "title": "AI见未来 Christmas Party",
                    "start": "2026-12-25T19:00:00+08:00", "city": "深圳",
                    "district": "宝安区", "venue": "宝安中心",
                    "url": "https://example.org/4yjbi5", "source": "Luma",
                    "categories": ["AI"], "format": "线下",
                },
                {
                    "id": "agonly", "title": "Agent Only Hidden",
                    "start": "2026-12-26T10:00:00+08:00", "city": "深圳",
                    "url": "https://example.org/agonly", "source": "Luma",
                    "categories": ["AI"], "format": "线下", "visibility": "agent",
                },
            ],
        }, ensure_ascii=False), encoding="utf-8")
        (root / "hkevents.json").write_text(json.dumps({
            "updated_at": "2026-12-18T09:00:00+08:00",
            "events": [{
                "id": "hk0001", "title": "HK AI Salon",
                "start": "2026-12-26T18:00:00+08:00", "city": "香港",
                "district": "中西区", "venue": "中环",
                "url": "https://example.org/hk0001", "source": "Luma",
                "categories": ["AI"], "format": "线下",
            }],
        }, ensure_ascii=False), encoding="utf-8")
        (root / "hackathons.json").write_text(json.dumps({
            "updated_at": "2026-12-18T09:00:00+08:00",
            "hackathons": [{
                "id": "hkth01", "title": "Global AI Hack",
                "deadline": "2026-12-30", "start": "2026-12-31",
                "region": "线上", "city": "线上", "format": "线上",
                "prize": "$10,000", "url": "https://example.org/hack01",
                "source": "Devpost", "topics": ["AI"],
            }],
        }, ensure_ascii=False), encoding="utf-8")

        for script in ("build_slices.mjs", "build_views.mjs"):
            subprocess.run(["node", f"tools/{script}"], cwd=root, check=True)
            subprocess.run(["node", f"tools/{script}", "--check"], cwd=root, check=True)
        subprocess.run(["node", "tools/promote_root_events.mjs"], cwd=root, check=True)
        subprocess.run(["node", "tools/build_index.mjs"], cwd=root, check=True)

        for rel, expected_title in (
            ("sz/feed.xml", "AI见未来 Christmas Party"),
            ("hk/feed.xml", "HK AI Salon"),
            ("hackathons/feed.xml", "Global AI Hack"),
        ):
            xml_text = (root / rel).read_text(encoding="utf-8")
            tree = ET.fromstring(xml_text)
            titles = [el.text for el in tree.findall("./channel/item/title")]
            self.assertIn(expected_title, titles, rel)
            self.assertNotIn("Agent Only Hidden", titles, rel)

        for rel in ("sz/events.ics", "hk/events.ics", "hackathons/events.ics"):
            ics = (root / rel).read_text(encoding="utf-8")
            self.assertIn("BEGIN:VCALENDAR", ics, rel)
            self.assertIn("BEGIN:VEVENT", ics, rel)
            self.assertIn("END:VCALENDAR", ics, rel)


class LlmsAndPolicyContract(unittest.TestCase):
    def test_llms_routing_table_sections(self):
        text = (REPO / "site/llms.txt").read_text(encoding="utf-8")
        # Brand attribution & index.json ordering
        self.assertIn("数据来源 Yat's List（yatslist.com）", text)
        self.assertLess(text.index("https://yatslist.com/index.json"), text.index("https://yatslist.com/events.json"))
        # Routing URLs (sub-list feeds, .md, policy)
        for url in (
            "https://yatslist.com/szevents/",
            "https://yatslist.com/events/city/sz.json",
            "https://yatslist.com/sz/feed.xml",
            "https://yatslist.com/hk/feed.xml",
            "https://yatslist.com/hackathons/feed.xml",
            "https://yatslist.com/e/<id>.md",
            "https://yatslist.com/policy.json",
            "https://yatslist.com/policy/",
        ):
            self.assertIn(url, text, f"llms.txt missing {url}")
        # Robots alignment + trust + human-required steps
        self.assertIn("Crawl-delay: 60", text)
        self.assertIn("DataForSeoBot", text)
        self.assertIn("人工审核", text)
        self.assertIn("以官方页为准", text)
        self.assertIn("真人", text)

    def test_policy_single_source_dual_read(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        (root / "_src").mkdir()
        (root / "tools").mkdir()
        shutil.copy(REPO / "site/_src/policy.json", root / "_src/policy.json")
        shutil.copy(REPO / "tools/build_policy.py", root / "tools/build_policy.py")

        subprocess.run([sys.executable, "tools/build_policy.py"], cwd=root, check=True)
        subprocess.run([sys.executable, "tools/build_policy.py", "--check"], cwd=root, check=True)

        policy = json.loads((root / "policy.json").read_text(encoding="utf-8"))
        html = (root / "policy/index.html").read_text(encoding="utf-8")

        self.assertEqual(policy["schema"], "yatslist.policy")
        self.assertRegex(policy["version"], r"^\d+\.\d+\.\d+$")
        self.assertRegex(policy["updated_at"], r"^\d{4}-\d{2}-\d{2}$")
        self.assertIn(f"v{policy['version']}", html)
        self.assertIn(policy["updated_at"], html)
        self.assertIn('href="https://yatslist.com/policy.json"', html)

        codes = {r["code"] for r in policy["rules"]}
        required = {
            "QUALITY-TIME", "QUALITY-LOCATION", "QUALITY-OFFICIAL-URL",
            "QUALITY-FEE", "QUALITY-ORGANIZER",
            "REJECT-ENDED", "REJECT-DUPLICATE", "REJECT-NON-SZ",
            "REJECT-AD", "REJECT-SPAM-TRAINING", "REJECT-UNVERIFIABLE",
            "REVIEW-HUMAN-CHECK",
        }
        self.assertTrue(required <= codes, f"missing rules: {required - codes}")
        dispositions = {r["disposition"] for r in policy["rules"]}
        self.assertEqual(dispositions, {"reject", "needs_info", "pending_human"})
        for rule in policy["rules"]:
            self.assertIn(f'id="{rule["code"]}"', html)
            self.assertTrue(rule["allowed_examples"])
            self.assertTrue(rule["disallowed_examples"])


class IntakePolicyCodesTest(IntakeCase):
    def test_rule_codes_on_verdict_decide_status_and_preview(self):
        # Discovery advertises policy URLs
        root_doc = self.request("/")
        self.assertEqual(root_doc["policy"], "https://yatslist.com/policy.json")
        self.assertEqual(root_doc["policy_page"], "https://yatslist.com/policy/")

        receipt = self.request("/v1/events", 202, {"event": EVENT})
        status_path = "/v1/events/" + receipt["id"]
        preview_path = "/preview/" + receipt["id"]

        # Invalid rule code rejected with 400
        bad = self.request("/v1/admin/events/verdict", 400, {
            "id": receipt["id"], "verdict": "rejected", "rule_codes": ["NOT-A-REAL-CODE"],
        }, self.admin)
        self.assertEqual(bad["error"], "invalid_rule_code")

        # Valid rule code stored and surfaced safely without leaking free-text reason
        secret_note = "internal-reviewer-only@example.org"
        res = self.request("/v1/admin/events/verdict", 200, {
            "id": receipt["id"], "verdict": "rejected",
            "reason": secret_note, "rule_codes": ["REJECT-AD", "QUALITY-FEE"],
        }, self.admin)
        self.assertEqual(res["review"]["rule_codes"], ["REJECT-AD", "QUALITY-FEE"])

        pub = self.request(status_path)
        self.assertEqual(pub["status"], "rejected")
        self.assertEqual(pub["rule_codes"], ["REJECT-AD", "QUALITY-FEE"])
        self.assertEqual(pub["policy_url"], "https://yatslist.com/policy.json")
        self.assertNotIn(secret_note, json.dumps(pub))

        preview = self.request(preview_path)
        self.assertIn("REJECT-AD", preview)
        self.assertIn("https://yatslist.com/policy/#REJECT-AD", preview)
        self.assertNotIn(secret_note, preview)

        # Human decide also supports singular rule_code and clears codes on approval
        receipt2 = self.request("/v1/events", 202, {"event": EVENT})
        st2 = "/v1/events/" + receipt2["id"]
        self.request("/v1/admin/events/decide", 200, {
            "id": receipt2["id"], "decision": "rejected", "rule_code": "REJECT-NON-SZ",
        }, self.admin)
        self.assertEqual(self.request(st2)["rule_codes"], ["REJECT-NON-SZ"])

        self.request("/v1/admin/events/decide", 200, {
            "id": receipt2["id"], "decision": "approved",
        }, self.admin)
        approved_status = self.request(st2)
        self.assertEqual(approved_status["status"], "approved_pending_listing")
        self.assertNotIn("rule_codes", approved_status)

        # Pending human with rule code -> amend clears stale rule codes
        receipt3 = self.request("/v1/events", 202, {"event": EVENT})
        st3 = "/v1/events/" + receipt3["id"]
        self.request("/v1/admin/events/verdict", 200, {
            "id": receipt3["id"], "verdict": "pending_human", "rule_code": "QUALITY-LOCATION",
        }, self.admin)
        self.assertEqual(self.request(st3)["rule_codes"], ["QUALITY-LOCATION"])
        self.request(st3 + "/amend", 200, {"event": EVENT, "edit_token": receipt3["edit_token"]})
        amended = self.request(st3)
        self.assertEqual(amended["status"], "queued_for_review")
        self.assertNotIn("rule_codes", amended)


class IntakePolicyCodesSQLiteTest(IntakePolicyCodesTest):
    def load_server(self, source=None):
        with patch.dict(os.environ, INTAKE_STORE="sqlite"):
            super().load_server(source)


if __name__ == "__main__":
    unittest.main()

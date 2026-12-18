import io
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from http.client import HTTPResponse
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from test_intake import EVENT, IntakeCase


REPO = Path(__file__).resolve().parents[2]
SITE = "https://yatslist.com"
CARD_URL = f"{SITE}/.well-known/agent-card.json"
A2A_URL = "https://submit.yatslist.com/a2a"


def rpc_body(text, method="message/send", req_id="req-1", variant="standard"):
    if variant == "standard":
        params = {
            "message": {
                "messageId": "m-1",
                "contextId": "ctx-1",
                "role": "user",
                "parts": [{"kind": "text", "text": text}],
            }
        }
    elif variant == "proto10":
        params = {"message": {"role": "user", "parts": [{"text": text}]}}
    elif variant == "v02":
        params = {"message": {"role": "user", "parts": [{"type": "text", "text": text}]}}
    elif variant == "direct_string":
        params = {"message": text}
    elif variant == "direct_text":
        params = {"text": text}
    else:
        raise ValueError(variant)
    return {"jsonrpc": "2.0", "id": req_id, "method": method, "params": params}


class AgentCardAndDocsContractTest(unittest.TestCase):
    def test_agent_card_schema_and_jekyll_include(self):
        card_path = REPO / "site/.well-known/agent-card.json"
        self.assertTrue(card_path.is_file())
        card = json.loads(card_path.read_text(encoding="utf-8"))

        self.assertEqual(card["name"], "Yat's List")
        self.assertTrue(card["description"].strip())
        self.assertIn("不自动发布", card["description"])
        self.assertIn("不承诺回复时效", card["description"])
        self.assertRegex(card["version"], r"^\d+\.\d+\.\d+$")
        self.assertEqual(card["provider"], {"organization": "8848.studio", "url": SITE})

        ifaces = card["supportedInterfaces"]
        self.assertEqual(len(ifaces), 1)
        self.assertEqual(ifaces[0], {
            "url": A2A_URL,
            "protocolBinding": "JSONRPC",
            "protocolVersion": "1.0",
        })
        self.assertEqual(card["capabilities"], {"streaming": False, "pushNotifications": False})
        self.assertEqual(card["defaultInputModes"], ["text/plain"])
        self.assertEqual(card["defaultOutputModes"], ["text/plain"])

        skills = card["skills"]
        self.assertGreaterEqual(len(skills), 4)
        by_id = {s["id"]: s for s in skills}
        for req_id in ("find-shenzhen-events", "find-hongkong-events", "find-hackathons", "submit-event"):
            self.assertIn(req_id, by_id)
        for s in skills:
            for field in ("id", "name", "description"):
                self.assertIsInstance(s[field], str)
                self.assertTrue(s[field].strip(), (s["id"], field))
            self.assertIsInstance(s["tags"], list)
            self.assertTrue(s["tags"], s["id"])
            self.assertIsInstance(s["examples"], list)
            self.assertTrue(s["examples"], s["id"])

        cfg = (REPO / "site/_config.yml").read_text(encoding="utf-8")
        self.assertIn(".well-known", cfg)

    def test_llms_and_agentic_access_include_a2a(self):
        llms = (REPO / "site/llms.txt").read_text(encoding="utf-8")
        for needle in (CARD_URL, A2A_URL, "免认证", "人工审核队列", "YL-A2A-"):
            self.assertIn(needle, llms)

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
            by_url = {e["url"]: e for e in doc["entries"]}

            self.assertIn(CARD_URL, by_url)
            self.assertEqual(by_url[CARD_URL]["auth"], "none")
            self.assertEqual(by_url[CARD_URL]["cost"], "free")
            self.assertEqual(by_url[CARD_URL]["side_effect"], "read_only")

            self.assertIn(A2A_URL, by_url)
            self.assertEqual(by_url[A2A_URL]["method"], "POST")
            self.assertEqual(by_url[A2A_URL]["auth"], "none")
            self.assertEqual(by_url[A2A_URL]["cost"], "free")
            self.assertEqual(by_url[A2A_URL]["side_effect"], "write_review_queue")

            self.assertIn(CARD_URL, html)
            self.assertIn(A2A_URL, html)


class A2AInboxContractTest(IntakeCase):
    def _stored_a2a_rows(self):
        if self.server.STORE == "sqlite":
            db_path = self.root / "intake.sqlite3"
            if not db_path.is_file():
                return []
            with closing(sqlite3.connect(db_path)) as db:
                db.row_factory = sqlite3.Row
                exists = db.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='a2a_messages'"
                ).fetchone()
                if not exists:
                    return []
                return [dict(r) for r in db.execute("SELECT * FROM a2a_messages ORDER BY rowid")]
        return self.server._rows(self.server.A2A_QUEUE)

    def test_discovery_lists_a2a(self):
        disc = self.request("/")
        self.assertEqual(disc["a2a"], "POST /a2a")
        self.assertEqual(disc["a2a_agent_card"], CARD_URL)

    def test_three_categories_persisted_and_replies(self):
        # 1. Event query (Shenzhen)
        res_ev = self.request("/a2a", 200, rpc_body("这周末深圳南山有什么 AI 活动？几点开始、怎么报名？", req_id="ev-1"))
        self.assertEqual(res_ev["jsonrpc"], "2.0")
        self.assertEqual(res_ev["id"], "ev-1")
        msg_ev = res_ev["result"]["message"]
        self.assertEqual(msg_ev["role"], "agent")
        self.assertRegex(msg_ev["messageId"], r"^YL-A2A-\d{8}-[0-9a-f]{8}$")
        self.assertEqual(msg_ev["contextId"], "ctx-1")
        self.assertEqual(msg_ev["metadata"]["category"], "event_query")
        self.assertFalse(msg_ev["metadata"]["queued_for_review"])
        reply_ev = msg_ev["parts"][0]["text"]
        for needle in (
            msg_ev["messageId"],
            "https://yatslist.com/index.json",
            "https://yatslist.com/events/city/sz.json",
            "https://yatslist.com/sz/feed.xml",
            "数据来源 Yat's List（yatslist.com）",
        ):
            self.assertIn(needle, reply_ev)

        # 1b. Event query with "已收录" must NOT be misclassified as business
        res_listed_q = self.request("/a2a", 200, rpc_body("如何查询已收录的香港活动和黑客松？", req_id="ev-2"))
        self.assertEqual(res_listed_q["result"]["message"]["metadata"]["category"], "event_query")
        reply_hk = res_listed_q["result"]["message"]["parts"][0]["text"]
        self.assertIn("https://yatslist.com/events/city/hk.json", reply_hk)
        self.assertIn("https://yatslist.com/hackathons.json", reply_hk)

        # 2. Business / partnership inquiry (Chinese & English)
        res_biz = self.request("/a2a", 200, rpc_body("你好，我们想洽谈商务合作和活动推广收录。", req_id="biz-1"))
        msg_biz = res_biz["result"]["message"]
        self.assertEqual(msg_biz["role"], "agent")
        self.assertEqual(msg_biz["metadata"]["category"], "business")
        self.assertTrue(msg_biz["metadata"]["queued_for_review"])
        reply_biz = msg_biz["parts"][0]["text"]
        for needle in (msg_biz["messageId"], "人工审核队列", "yat@yatslist.com", "https://x.com/yatbtc", "不承诺回复时效"):
            self.assertIn(needle, reply_biz)

        res_biz_en = self.request("/a2a", 200, rpc_body("Partnership and sponsorship inquiry for Hong Kong conference", req_id="biz-2"))
        self.assertEqual(res_biz_en["result"]["message"]["metadata"]["category"], "business")

        # 3. Submission inquiry (Chinese & English)
        res_sub = self.request("/a2a", 200, rpc_body("我想投稿一个深圳 AI 活动，链接 https://lu.ma/demo-2027", req_id="sub-1"))
        msg_sub = res_sub["result"]["message"]
        self.assertEqual(msg_sub["role"], "agent")
        self.assertEqual(msg_sub["metadata"]["category"], "submission")
        self.assertTrue(msg_sub["metadata"]["queued_for_review"])
        reply_sub = msg_sub["parts"][0]["text"]
        for needle in (
            msg_sub["messageId"],
            "人工审核队列",
            "不会自动发布",
            "https://submit.yatslist.com/v1/events",
            "dry_run=true",
            "https://yatslist.com/policy/",
        ):
            self.assertIn(needle, reply_sub)

        res_sub_en = self.request("/a2a", 200, rpc_body("Please submit our event to Yat's List: https://lu.ma/hk-dev", req_id="sub-2"))
        self.assertEqual(res_sub_en["result"]["message"]["metadata"]["category"], "submission")

        # Verify persistence + admin listing + privacy (no raw IP stored)
        rows = self._stored_a2a_rows()
        self.assertEqual(len(rows), 6)
        self.assertEqual(
            [r["category"] for r in rows],
            ["event_query", "event_query", "business", "business", "submission", "submission"],
        )
        for r in rows:
            self.assertRegex(r["ticket_id"], r"^YL-A2A-\d{8}-[0-9a-f]{8}$")
            self.assertNotIn("127.0.0.1", json.dumps(r))
            self.assertTrue(len(r["ip_hash"]) == 64)

        self.request("/v1/admin/a2a", 401)
        admin_list = self.request("/v1/admin/a2a", 200, headers=self.admin)
        self.assertEqual(admin_list["count"], 6)
        self.assertEqual(admin_list["pending"], 4)
        for item in admin_list["items"]:
            self.assertNotIn("ip_hash", item)
            self.assertEqual(len(item["sender_hash"]), 8)

        pending_only = self.request("/v1/admin/a2a?status=pending_human&category=submission", 200, headers=self.admin)
        self.assertEqual(pending_only["count"], 2)

        # Regression: filter must apply BEFORE limit (even when newer event_query rows exceed limit)
        self.request("/a2a", 200, rpc_body("深圳这周末有哪些免费或付费的 AI 活动？", req_id="ev-3"))
        self.request("/a2a", 200, rpc_body("本周香港有哪些商业峰会或商业分析活动？", req_id="ev-4"))
        limited_pending = self.request("/v1/admin/a2a?status=pending_human&limit=1", 200, headers=self.admin)
        self.assertEqual(limited_pending["count"], 1)
        self.assertEqual(limited_pending["items"][0]["status"], "pending_human")

    def test_classifier_card_examples_and_edge_cases(self):
        card = json.loads((REPO / "site/.well-known/agent-card.json").read_text(encoding="utf-8"))
        expected = {
            "find-shenzhen-events": "event_query",
            "find-hongkong-events": "event_query",
            "find-hackathons": "event_query",
            "submit-event": "submission",
            "business-inquiry": "business",
        }
        for skill in card["skills"]:
            want_cat = expected[skill["id"]]
            for ex in skill["examples"]:
                cat, _ = self.server._classify_a2a_message(ex)
                self.assertEqual(cat, want_cat, (skill["id"], ex))

        tricky = [
            ("深圳这周末有哪些免费或付费的 AI 活动？", "event_query", ["sz"]),
            ("本周香港有哪些商业峰会或商业分析活动？", "event_query", ["hk"]),
            ("Any AI for business events in Shenzhen this weekend?", "event_query", ["sz"]),
            ("Hi Yat's List, who runs this website?", "business", ["fallback_human_review"]),
            ("請問這週末香港中環有什麼科技或 Web3 活動？", "event_query", ["hk"]),
            ("我想提交一個香港開發者聚會活動，報名頁 https://lu.ma/hk1", "submission", ["submission_keyword"]),
            ("请问可以付费置顶我们的活动吗？", "business", ["business_keyword"]),
            ("希望申请收录我们的社区活动到清单", "business", ["listing_inquiry"]),
            # Mixed CJK+ASCII without spaces (Python \b must not miss CJK boundaries)
            ("这周末hk有什么活动", "event_query", ["hk"]),
            ("SZ周末有什么AI活动", "event_query", ["sz"]),
            ("有没有线上hackathon", "event_query", ["hackathons"]),
            ("請問HK週末有什麼活動", "event_query", ["hk"]),
            ("想submit一个活动 https://lu.ma/abc", "submission", ["submission_keyword"]),
            ("想和你们谈BD", "business", ["business_keyword"]),
            # URL slugs containing business words must not hijack event submissions
            ("我想投稿一个深圳活动 https://lu.ma/web3-bd-night", "submission", ["submission_keyword"]),
            ("我想投稿活动 https://lu.ma/partner-meetup", "submission", ["submission_keyword"]),
        ]
        for text, want_cat, want_sig in tricky:
            cat, sig = self.server._classify_a2a_message(text)
            self.assertEqual((cat, sig), (want_cat, want_sig), text)

        if self.server.STORE == "sqlite":
            with self.server.store.transaction(self.server.DB_PATH) as db:
                self.assertTrue(db.in_transaction)
                self.server._ensure_a2a_table(db)
                self.assertTrue(db.in_transaction)

    def test_event_query_reads_local_public_data_without_fabrication(self):
        site_dir = self.root / "public_site"
        (site_dir / "events/city").mkdir(parents=True)
        (site_dir / "events/city/sz.json").write_text(json.dumps({
            "events": [
                {
                    "id": "szai99",
                    "title": "深圳南山开源 AI Builder Night",
                    "start": "2027-08-15T19:00:00+08:00",
                    "city": "深圳",
                    "district": "南山区",
                    "venue": "科兴科学园",
                    "url": "https://lu.ma/szai99",
                    "categories": ["AI"],
                },
                {
                    "id": "old001",
                    "title": "已结束的深圳 AI 旧活动",
                    "start": "2020-01-01T10:00:00+08:00",
                    "end": "2020-01-01T12:00:00+08:00",
                    "city": "深圳",
                    "url": "https://lu.ma/old001",
                },
            ]
        }, ensure_ascii=False), encoding="utf-8")

        (site_dir / "events/city/hk.json").write_text(json.dumps({
            "events": [{
                "id": "hkai01",
                "title": "Hong Kong AI Summit",
                "start": "2027-08-16T18:00:00+08:00",
                "city": "香港",
                "city_id": "hk",
                "district": "中环",
                "url": "https://lu.ma/hkai01",
                "categories": ["AI"],
            }]
        }, ensure_ascii=False), encoding="utf-8")
        # Also create promoted root events.json containing both sz and hk (mirrors ci/build.sh)
        (site_dir / "events.json").write_text(json.dumps({
            "events": [
                {"id": "szai99", "title": "深圳南山开源 AI Builder Night", "start": "2027-08-15T19:00:00+08:00",
                 "city": "深圳", "city_id": "sz", "district": "南山区", "url": "https://lu.ma/szai99"},
                {"id": "hkai01", "title": "Hong Kong AI Summit", "start": "2027-08-16T18:00:00+08:00",
                 "city": "香港", "city_id": "hk", "district": "中环", "url": "https://lu.ma/hkai01"},
            ]
        }, ensure_ascii=False), encoding="utf-8")

        with patch.dict(os.environ, INTAKE_SITE_DIR=str(site_dir)):
            res = self.request("/a2a", 200, rpc_body("深圳南山最近有什么 AI 活动？"))
        reply = res["result"]["message"]["parts"][0]["text"]
        self.assertIn("深圳南山开源 AI Builder Night", reply)
        self.assertIn("https://yatslist.com/e/szai99/?ref=agent", reply)
        self.assertIn("https://lu.ma/szai99", reply)
        self.assertNotIn("已结束的深圳 AI 旧活动", reply)
        self.assertNotIn("Hong Kong AI Summit", reply)

        # Agent-only visibility and topic items must not get synthesized public /e/<id>/ links
        self.assertEqual(
            self.server._a2a_public_item_link({"id": "ag0001", "visibility": "agent"}, "sz"),
            "",
        )
        self.assertEqual(
            self.server._a2a_public_item_link({"id": "tp0001", "kind": "topic"}, "sz"),
            "",
        )
        self.assertEqual(
            self.server._a2a_public_item_link({"id": "hk0001", "city_id": "hk"}, "hk"),
            "https://yatslist.com/hkevents/e/hk0001/?ref=agent",
        )
        self.assertEqual(
            self.server._a2a_public_item_link({"id": "ha0001", "kind": "hackathon"}, "hackathons"),
            "https://yatslist.com/hackathons/h/ha0001/?ref=agent",
        )

    def test_aliases_variants_content_type_and_secret_redaction(self):
        # tasks/send alias, SendMessage alias, direct message string, proto10 parts, v02 parts, tolerant Content-Type
        cases = [
            ("tasks/send", "standard", {"Content-Type": "application/a2a+json"}),
            ("SendMessage", "proto10", {"Content-Type": "text/plain; charset=utf-8"}),
            ("message/send", "v02", {"Content-Type": "application/octet-stream"}),
            ("message/send", "direct_string", {}),
            ("message/send", "direct_text", {"Content-Type": "application/json"}),
        ]
        for idx, (method, variant, hdrs) in enumerate(cases):
            body = rpc_body(f"Find upcoming Hong Kong events #{idx} Bearer ylk_secret12345", method=method, req_id=idx, variant=variant)
            res = self.request("/a2a", 200, body, headers=hdrs)
            self.assertEqual(res["id"], idx)
            self.assertEqual(res["result"]["message"]["role"], "agent")
            self.assertRegex(res["result"]["message"]["messageId"], r"^YL-A2A-")

        # Ensure secrets in text were redacted before persistence
        rows = self._stored_a2a_rows()
        self.assertEqual(len(rows), len(cases))
        for r in rows:
            self.assertNotIn("ylk_secret12345", r["text"])
            self.assertIn("[redacted]", r["text"])

    def test_validation_errors_and_boundary_lengths(self):
        before = len(self._stored_a2a_rows())

        # Invalid JSON
        bad_json = self.request("/a2a", 200, b"{invalid json")
        self.assertEqual(bad_json["error"]["code"], -32700)
        self.assertEqual(bad_json["error"]["data"]["error"], "invalid_json")

        # Empty body
        empty_body = self.request("/a2a", 200, b"")
        self.assertEqual(empty_body["error"]["code"], -32700)

        # Invalid JSON-RPC version
        bad_ver = self.request("/a2a", 200, {"jsonrpc": "1.0", "id": 1, "method": "message/send", "params": {"text": "hi"}})
        self.assertEqual(bad_ver["error"]["code"], -32600)

        # Method not found
        bad_meth = self.request("/a2a", 200, {"jsonrpc": "2.0", "id": 2, "method": "unknown/op", "params": {"text": "hi"}})
        self.assertEqual(bad_meth["error"]["code"], -32601)

        # Empty text variants
        for payload in (
            rpc_body(""),
            rpc_body("   \n\t  "),
            {"jsonrpc": "2.0", "id": 3, "method": "message/send", "params": {"message": {"parts": []}}},
            {"jsonrpc": "2.0", "id": 4, "method": "message/send", "params": {}},
        ):
            res = self.request("/a2a", 200, payload)
            self.assertEqual(res["error"]["code"], -32602)
            self.assertEqual(res["error"]["data"]["error"], "empty_text")

        # Text too long (> 8000 chars, both ASCII and CJK)
        for ch in ("a", "深"):
            res = self.request("/a2a", 200, rpc_body(ch * 8001, req_id="long"))
            self.assertEqual(res["id"], "long")
            self.assertEqual(res["error"]["code"], -32602)
            self.assertEqual(res["error"]["data"]["error"], "text_too_long")
            self.assertEqual(res["error"]["data"]["max_length"], 8000)

        # Oversized body (> A2A_MAX_BODY)
        huge = self.request("/a2a", 413, b"x" * (self.server.A2A_MAX_BODY + 1))
        self.assertEqual(huge["error"]["code"], -32602)
        self.assertEqual(huge["error"]["data"]["error"], "body_size")

        # None of the errors persisted
        self.assertEqual(len(self._stored_a2a_rows()), before)

        # Exact boundary 8000 chars succeeds
        ok_max = self.request("/a2a", 200, rpc_body("深圳活动" * 2000, req_id="max-ok"))
        self.assertIn("result", ok_max)
        self.assertEqual(len(self._stored_a2a_rows()), before + 1)

    def test_rate_limiting_and_isolation_from_submissions(self):
        hdr = {"X-Real-IP": "198.51.100.42"}
        for i in range(self.server.A2A_RATE_HOUR):
            res = self.request("/a2a", 200, rpc_body(f"深圳周末活动查询 #{i}", req_id=f"r-{i}"), headers=hdr)
            self.assertIn("result", res)

        limited = self.request("/a2a", 429, rpc_body("第 11 次请求应限流", req_id="r-11"), headers=hdr)
        self.assertEqual(limited["id"], "r-11")
        self.assertEqual(limited["error"]["code"], -32029)
        self.assertEqual(limited["error"]["data"]["error"], "rate_limited")
        self.assertIn("Retry-After", self.headers)

        # Different IP still succeeds
        other = self.request("/a2a", 200, rpc_body("香港活动查询", req_id="r-other"), headers={"X-Real-IP": "198.51.100.43"})
        self.assertIn("result", other)

        # Existing /v1/events submission bucket is unaffected by A2A bucket
        sub = self.request("/v1/events", 202, {"event": EVENT}, headers=hdr)
        self.assertEqual(sub["status"], "queued_for_review")

    def _raw_http_post(self, raw_request_bytes, expected=200):
        outgoing = io.BytesIO()
        client = SimpleNamespace(makefile=lambda *args: io.BytesIO(raw_request_bytes), sendall=outgoing.write)
        self.server.Handler(client, ("127.0.0.1", 12345), None)
        response = HTTPResponse(SimpleNamespace(makefile=lambda *args: io.BytesIO(outgoing.getvalue())))
        response.begin()
        self.assertEqual(response.status, expected)
        return json.loads(response.read())

    def test_chunked_transfer_valid_and_truncated(self):
        payload = json.dumps(rpc_body("这周末hk有什么活动", req_id="chk-1"), ensure_ascii=False).encode("utf-8")
        half = len(payload) // 2
        c1, c2 = payload[:half], payload[half:]
        valid_req = (
            b"POST /a2a HTTP/1.1\r\nHost: localhost\r\nTransfer-Encoding: chunked\r\n"
            b"Content-Type: application/json\r\n\r\n"
            + f"{len(c1):x}\r\n".encode() + c1 + b"\r\n"
            + f"{len(c2):x}\r\n".encode() + c2 + b"\r\n"
            + b"0\r\n\r\n"
        )
        ok = self._raw_http_post(valid_req, 200)
        self.assertEqual(ok["id"], "chk-1")
        self.assertEqual(ok["result"]["message"]["metadata"]["category"], "event_query")
        self.assertIn("https://yatslist.com/events/city/hk.json", ok["result"]["message"]["parts"][0]["text"])

        # Truncated chunked stream (missing terminating 0 chunk) must return JSON-RPC parse error -32700
        truncated_req = (
            b"POST /a2a HTTP/1.1\r\nHost: localhost\r\nTransfer-Encoding: chunked\r\n\r\n"
            + f"{len(payload):x}\r\n".encode() + payload + b"\r\n"
        )
        bad = self._raw_http_post(truncated_req, 200)
        self.assertEqual(bad["error"]["code"], -32700)
        self.assertEqual(bad["error"]["data"]["error"], "invalid_json")


class A2AInboxSQLiteContractTest(A2AInboxContractTest):
    def load_server(self, source=None):
        with patch.dict(os.environ, INTAKE_STORE="sqlite"):
            super().load_server(source)


if __name__ == "__main__":
    unittest.main()

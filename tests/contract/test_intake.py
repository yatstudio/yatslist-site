import hashlib
import importlib.util
import io
import json
import os
import secrets
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stderr, redirect_stdout
from http.client import HTTPResponse
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch


SERVER = Path(__file__).resolve().parents[2] / "tools/intake_server.py"
ME = "/v1/agents/me"
HISTORY = ME + "/submissions"
ORIGIN = {"Origin": "https://yatslist.com"}
EVENT = {"title": "本地测试", "url": "https://example.org/A?Code=Foo"}
PERSON = {"handle": "@example", "categories": ["AI"], "relation": "研究者 / 学生", "consent": True}
FORMS = {
    "events": ("event", EVENT, "sub-", "/preview/"),
    "jobs": ("job", dict(EVENT, company="Example"), "job-", "/preview-job/"),
    "hackathons": ("hackathon", EVENT, "hack-", "/preview-hackathon/"),
}


class IntakeCase(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.load_server()
        self.admin = {"X-Admin-Token": secrets.token_hex(16)}
        Path(self.server.TOKEN_FILE).write_text(self.admin["X-Admin-Token"])

    def load_server(self, source=None):
        source = source or os.environ.get("INTAKE_TEST_SOURCE", SERVER)
        spec = importlib.util.spec_from_file_location("intake", source)
        self.server = importlib.util.module_from_spec(spec)
        with patch.dict(os.environ, INTAKE_DIR=str(self.root)), \
                patch.object(sys, 'path', [str(Path(source).parent), *sys.path]):
            spec.loader.exec_module(self.server)
        self.assertEqual(Path(self.server.DATA_DIR), self.root)
        self.server._reconcile_agents()

    def request(self, path, expected=200, body=None, headers=None, method=None):
        method = method or ("GET" if body is None else "POST")
        raw = b"" if body is None else body if isinstance(body, bytes) else json.dumps(body).encode()
        fields = {"Host": "localhost", "Connection": "close", "Content-Type": "application/json",
                  "Content-Length": str(len(raw)), **(headers or {})}
        lines = [f"{method} {path} HTTP/1.1", *(f"{key}: {value}" for key, value in fields.items())]
        incoming = ("\r\n".join(lines) + "\r\n\r\n").encode() + raw
        outgoing = io.BytesIO()
        client = SimpleNamespace(makefile=lambda *args: io.BytesIO(incoming), sendall=outgoing.write)
        self.server.Handler(client, ("127.0.0.1", 12345), None)
        response = HTTPResponse(SimpleNamespace(makefile=lambda *args: io.BytesIO(outgoing.getvalue())))
        response.begin()
        self.assertEqual(response.status, expected, (method, path.split("?")[0]))
        self.headers = response.headers
        content = response.read()
        if response.headers.get_content_type() == "application/json":
            self.assertEqual(response.headers["Cache-Control"], "no-store")
            return json.loads(content)
        return content.decode()

    def register(self):
        return self.request("/v1/agents", 201, {"name": " Example ", "owner": "self"})

    def snapshot(self):
        return {file.name: file.read_bytes() for file in self.root.iterdir()}

    def ticket(self, endpoint):
        ticket = self.request("/v1/web/" + endpoint + "/ticket", 200, {}, ORIGIN)
        return {**ORIGIN, "X-Form-Ticket": ticket["ticket"]}


class CompatibilityTest(IntakeCase):
    def test_discovery_health_cors(self):
        listing = self.request("/")
        self.assertEqual(listing["agent_register"], "POST /v1/agents")
        self.assertEqual(listing["agent_profile"], "GET " + ME)
        self.assertNotIn("agent_submissions", listing)
        for path in ("/v1", "/v1/"):
            self.assertEqual(self.request(path), listing)
        self.assertEqual(self.request("/health"), {"ok": True})
        self.assertEqual(self.request("/v1/events", 204, method="OPTIONS"), "")
        self.assertNotIn("Content-Length", self.headers)
        self.assertEqual(self.headers["Access-Control-Allow-Origin"], "*")
        self.assertEqual(set(self.headers["Access-Control-Allow-Headers"].split(", ")),
                         {"Content-Type", "Authorization", "X-Agent-Key", "X-Form-Ticket", "Idempotency-Key"})
        self.request("/unknown", 404)
        self.request("/unknown", 404, {})

    def test_registration_and_auth(self):
        for name in (" ", "x" * 61, 123):
            self.assertEqual(self.request("/v1/agents", 400, {"name": name})["error"], "invalid_name")
        self.assertEqual(self.request("/v1/agents", 400, {"name": "a", "owner": []})["error"], "invalid_owner")
        issued = self.register()
        self.assertEqual(set(issued), {"agent_id", "api_key", "save_this"})
        self.assertRegex(issued["agent_id"], r"^agt_[a-z0-9]{8}$")
        key = issued["api_key"]
        self.assertRegex(key, r"^ylk_[A-Za-z0-9]{40}$")
        registry = Path(self.server.AGENTS)
        self.assertEqual(registry.stat().st_mode & 0o777, 0o600)
        self.assertNotIn(key, registry.read_text())
        self.assertEqual(json.loads(registry.read_text())["key_hash"], hashlib.sha256(key.encode()).hexdigest())
        bearer = {"Authorization": "Bearer " + key}
        alternate = {"X-Agent-Key": key}
        profile = self.request(ME, headers=bearer)
        self.assertEqual(profile, {"agent_id": issued["agent_id"], "name": "Example", "status": "active",
                                   "permissions": ["submissions:create", "agents:self"]})
        self.request("/v1/agents", 403, {"name": "another"}, bearer)
        self.assertEqual(profile, self.request(ME, headers=alternate))
        self.assertEqual(profile, self.request(ME, headers={**bearer, **alternate}))
        other = self.register()
        before = self.snapshot()
        for path in (ME, HISTORY):
            self.request(path, 401)
        for headers in ({"Authorization": "Basic invalid"}, {**bearer, "X-Agent-Key": other["api_key"]}):
            for path in (ME, HISTORY):
                self.request(path, 401, headers=headers)
            for endpoint in ("agents", *FORMS, "xlist"):
                result = self.request("/v1/" + endpoint, 401, {}, headers)
                self.assertEqual(result["error"], "invalid_agent_key")
        self.assertEqual(self.snapshot(), before)

    def test_anonymous_receipts_and_public_fields(self):
        for endpoint, (kind, item, prefix, preview) in FORMS.items():
            for extra in ({}, {"channel": "web", "website": "", "lang": "zh"}):
                private = "private@example.org"
                body = {kind: dict(item, email=private, contact={"email": private}, summary=private),
                        "contact_email": private, **extra}
                receipt = self.request("/v1/" + endpoint, 202, body)
                self.assertEqual(receipt["status"], "queued_for_review")
                self.assertRegex(receipt["id"], "^" + prefix + "[a-f0-9]{12}$")
                self.assertNotIn("agent_id", receipt)
                self.assertNotIn("agent", receipt)
                self.assertNotIn("api_key", receipt)
                self.assertNotIn("edit_key", receipt)
                path = "/v1/" + endpoint + "/" + receipt["id"]
                self.assertEqual(receipt["status_url"], "https://submit.yatslist.com" + path)
                self.assertEqual(receipt["preview_url"], "https://submit.yatslist.com" + preview + receipt["id"])
                status = self.request(path)
                self.assertEqual(set(status), {"id", "status", "amended_at", "received_at"})
                html = self.request(preview + receipt["id"])
                self.assertIn(item["title"], html)
                self.assertEqual(self.headers["Cache-Control"], "no-store")
                token = receipt["edit_token"]
                self.assertNotIn(token, html + json.dumps(status))
                self.assertNotIn(private, html + json.dumps(status))
                self.assertFalse(any(token.encode() in data for data in self.snapshot().values()))
                self.request("/v1/admin/" + endpoint + "/verdict", 200,
                             {"id": receipt["id"], "verdict": "rejected", "reason": private}, self.admin)
                self.assertNotIn(private, self.request(preview + receipt["id"]) + json.dumps(self.request(path)))
            self.request(preview + prefix + "dead", 404)
            self.request("/v1/" + endpoint + "/" + prefix + "dead", 404)
        for extra in ({}, {"channel": "web-modal"}):
            receipt = self.request("/v1/xlist", 202, {"person": PERSON, **extra})
            self.assertEqual(set(receipt), {"id", "status"})
            self.assertRegex(receipt["id"], r"^x-[a-f0-9]{12}$")
            self.assertEqual(self.server._rows(self.server.XQUEUE)[-1]["channel"], extra.get("channel", "web"))
        self.assertFalse(Path(self.server.AGENTS).exists())

    def test_history_and_isolation(self):
        agent, other = self.register(), self.register()
        headers = {"Authorization": "Bearer " + agent["api_key"]}
        records = [(endpoint, {kind: item}) for endpoint, (kind, item, *_) in FORMS.items()]
        records += [("events", {"channel": "web", "event": dict(EVENT, kind="topic", start="2027-03-12")}),
                    ("xlist", {"person": PERSON})]
        expected = {}
        for endpoint, body in records:
            receipt = self.request("/v1/" + endpoint, 202, body, headers)
            self.assertNotIn("agent", receipt)
            self.assertEqual(receipt["agent_id"], agent["agent_id"])
            expected[receipt["id"]] = endpoint.rstrip("s")
        self.request("/v1/events", 202, {"event": EVENT}, {"X-Agent-Key": other["api_key"]})
        self.request(HISTORY, 403, headers=headers)
        self.request(HISTORY, 403, headers={"X-Agent-Key": other["api_key"]})
        for endpoint in (*FORMS, "xlist"):
            listing = self.request("/v1/admin/" + endpoint, headers=self.admin)
            for row in listing["items"]:
                self.assertNotIn("ip", row)
                self.assertEqual(row["submission_count"], 5 if row["id"] in expected else 1)

    def test_owner_permissions_and_recheck(self):
        owner = {"X-Agent-Key": self.register()["api_key"]}
        other = {"X-Agent-Key": self.register()["api_key"]}
        for endpoint, (kind, item, *_) in FORMS.items():
            base = "/v1/" + endpoint
            receipt = self.request(base, 202, {kind: item, "contact_email": "private@example.org"}, owner)
            path = base + "/" + receipt["id"]
            revised = {kind: dict(item, title="Updated"), "contact_email": "changed@example.org"}
            credential = {"edit_key": receipt["edit_key"]}
            before = self.snapshot()
            for action in ("/amend", "/withdraw"):
                self.request(path + action, 403, revised, other)
                self.request(path + action, 401, credential, {"X-Agent-Key": "invalid"})
                self.request(path + action, 403, {"edit_key": "invalid"})
                self.request(path + action, 403, revised, owner)
            self.assertEqual(self.snapshot(), before)
            self.request(path + "/amend", 200, {**credential, **revised})
            status = self.request(path)
            self.assertNotIn("contact_email", status)
            listing = self.request("/v1/admin/" + endpoint, headers=self.admin)
            row = listing["items"][0]
            self.assertEqual(row["payload"][kind]["title"], "Updated")
            self.assertTrue(listing["reviews"][receipt["id"]]["needs_recheck"])
            self.assertEqual(row["payload"]["contact_email"], "private@example.org")
            self.request(path + "/withdraw", 200, credential)
            self.assertEqual(self.request(path)["status"], "withdrawn")

    def test_legacy_rows(self):
        for endpoint, (kind, item, prefix, *_) in FORMS.items():
            storage = {"events": self.server.QUEUE, "jobs": self.server.JQUEUE, "hackathons": self.server.HQUEUE}
            key = secrets.token_hex(16)
            row = {"id": prefix + "aaa", "payload": {kind: item}, "channel": "agent"}
            keyed = dict(row, id=prefix + "bbb", edit_key_hash=hashlib.sha256(key.encode()).hexdigest())
            Path(storage[endpoint]).write_text(json.dumps(row) + "\n" + json.dumps(keyed) + "\n")
            base = "/v1/" + endpoint + "/" + prefix
            for action in ("/amend", "/withdraw"):
                result = self.request(base + "aaa" + action, 403, {"edit_key": key})
                self.assertEqual(result["error"], "no_edit_key")
                self.request(base + "bbb" + action, 200, {"edit_key": key, kind: item})
            self.assertEqual(self.request(base + "bbb")["status"], "withdrawn")
            self.request(base + "ccc/amend", 404, {})

    def test_admin_and_navigation(self):
        for endpoint in (*FORMS, "xlist", "xpeople", "reports"):
            self.request("/v1/admin/" + endpoint, 401)
        for suffix in ("", "/"):
            self.request("/xlist" + suffix)
            self.request("/admin" + suffix, 401)
            self.request("/nav" + suffix, 404, headers=self.admin)
        temporary = secrets.token_hex(16)
        nav = secrets.token_hex(16)
        Path(self.server.NAV_TOKEN_FILE).write_text(nav)
        Path(self.server.NAV_FILE).write_text("private navigation")
        with patch("time.time", return_value=1000):
            Path(self.server.TEMP_TOKEN_FILE).write_text("1001\n" + temporary)
            self.request("/admin?t=" + temporary)
            self.request("/v1/admin/events", headers={"X-Admin-Token": temporary})
            Path(self.server.TEMP_TOKEN_FILE).write_text("1000\n" + temporary)
            self.request("/admin?t=" + temporary, 401)
        self.request("/admin/", headers=self.admin)
        self.request("/admin?t=" + self.admin["X-Admin-Token"])
        self.request("/admin?t=" + nav, 401)
        self.assertEqual(self.request("/nav?t=" + nav), "private navigation")
        cookie = self.headers["Set-Cookie"]
        self.assertIn("Path=/nav; HttpOnly; Secure; SameSite=Lax", cookie)
        self.request("/nav/", headers={"Cookie": cookie.split(";")[0]})
        self.assertNotIn("Set-Cookie", self.headers)

    def test_human_approval_before_listing(self):
        headers = {"X-Agent-Key": self.register()["api_key"]}
        for endpoint, (kind, item, *_) in FORMS.items():
            receipt = self.request("/v1/" + endpoint, 202, {kind: item}, headers)
            status = "/v1/" + endpoint + "/" + receipt["id"]
            base = "/v1/admin/" + endpoint
            verdict = {"id": receipt["id"], "verdict": "listed"}
            decision = {"id": receipt["id"], "decision": "approved"}
            self.request(base + "/verdict", 401, verdict)
            self.request(base + "/decide", 401, decision)
            result = self.request(base + "/verdict", 400, verdict, self.admin)
            self.assertEqual(result["error"], "listed_requires_human_approval")
            self.request(base + "/verdict", 200, dict(verdict, verdict="pending_human"), self.admin)
            self.assertEqual(self.request(status)["status"], "pending_human")
            self.request(base + "/decide", 200, decision, self.admin)
            self.assertEqual(self.request(status)["status"], "approved_pending_listing")
            self.request(base + "/verdict", 200, verdict, self.admin)
            self.assertEqual(self.request(status)["status"], "listed")
            self.request(status + "/amend", 200, {kind: item, "edit_key": receipt["edit_key"]})
            self.request(base + "/verdict", 400, verdict, self.admin)
            self.request(base + "/decide", 200, dict(decision, decision="rejected"), self.admin)
            self.assertEqual(self.request(status)["status"], "rejected")
            self.request(base + "/verdict", 400, verdict, self.admin)

    def test_xlist_moderation_and_people(self):
        self.request("/v1/xlist", 400, {"person": dict(PERSON, consent=False)})
        receipt = self.request("/v1/xlist", 202, {"person": PERSON})
        self.request("/v1/xlist/" + receipt["id"] + "/amend", 404, {})
        self.request("/v1/xlist/" + receipt["id"] + "/withdraw", 404, {})
        for action, expected in (("approve", "approved"), ("reject", "rejected")):
            path = "/v1/admin/xlist/" + action
            self.request(path, 401, {"id": receipt["id"]})
            self.request(path, 200, {"id": receipt["id"]}, self.admin)
            row = self.request("/v1/admin/xlist", headers=self.admin)["items"][0]
            self.assertEqual((row["person"]["handle"], row["status"]), ("example", expected))
        people = {"people": [{"handle": "example"}]}
        self.request("/v1/admin/xpeople", 401, people)
        self.request("/v1/admin/xpeople", 200, people, self.admin)
        self.assertEqual(self.request("/v1/admin/xpeople", headers=self.admin), people)

    def test_reports(self):
        report = {"kind": "event", "item_id": "abc123", "reason": "duplicate",
                  "page_url": "https://yatslist.com/e/abc123/"}
        self.request("/v1/reports", 400, dict(report, item_id=""))
        self.request("/v1/reports", 413, b" " * 8193)
        with patch.dict(os.environ, INTAKE_IP_SALT=""):
            first = self.request("/v1/reports", 200, report)
            second = self.request("/v1/reports", 200, report)
        self.assertFalse(first["duplicate"])
        self.assertTrue(second["duplicate"])
        self.assertEqual(first["id"], second["id"])
        self.assertFalse(Path(self.server.AGENTS).exists())
        stored = json.loads(Path(self.server.REPORTS).read_text())
        self.assertIn("ip_hash", stored)
        self.assertNotIn("127.0.0.1", json.dumps(stored))
        path = "/v1/admin/reports"
        groups = self.request(path + "?status=pending", headers=self.admin)
        self.assertEqual(groups["pending"], 1)
        self.assertNotIn("ip_hash", groups["groups"][0]["reports"][0])
        body = {"id": first["id"], "decision": "fixed"}
        self.request(path + "/decide", 401, body)
        self.request(path + "/decide", 200, body, self.admin)
        self.assertEqual(self.request(path, headers=self.admin)["pending"], 0)

    def test_validation_before_issue(self):
        before = self.snapshot()
        for endpoint, (kind, item, *_) in FORMS.items():
            path = "/v1/" + endpoint
            self.request(path, 400, b"[]")
            self.request(path, 400, {kind: item, "website": "filled"})
            self.request(path, 400, {kind: dict(item, url="ftp://example.org")})
            result = self.request(path, 400, {kind: {}})
            required = ["title", "company", "url"] if kind == "job" else ["title", "url"]
            self.assertEqual(result["fields"], required)
        self.assertEqual(before, self.snapshot())

    def test_web_and_legacy_forms(self):
        timed = dict(EVENT, start="2027-03-12T19:00:00+08:00")
        offline = dict(timed, city="深圳", city_id="sz", venue="一号厅")
        online = dict(timed, city="线上", city_id="online", format="线上")
        topic = dict(EVENT, kind="topic", start="2027-03-12", end="2027-03-12", city="香港",
                     city_id="hk", schedule_url="https://example.org/agenda")
        contest = dict(EVENT, start="2027-03-12", end="2027-03-12", format="线上+线下", city="深圳")
        legacy = dict(offline, summary="简介", end="2027-03-12T21:00:00+08:00")
        self.request("/v1/events", 202, {"event": legacy})
        for kind, item in (("event", offline), ("event", online), ("event", topic), ("hackathon", contest)):
            body = {"channel": "web", "website": "", "lang": "zh", kind: item}
            receipt = self.request("/v1/" + kind + "s", 202, body)
            self.assertNotIn("agent", receipt)
            self.assertIn("edit_token", receipt)
        self.assertEqual(len(self.server._rows(self.server.QUEUE)), 4)
        self.assertEqual(len(self.server._rows(self.server.HQUEUE)), 1)

    def test_redaction_on_create_and_amend(self):
        key = self.register()["api_key"]
        for endpoint, (kind, item, *_) in FORMS.items():
            path = "/v1/" + endpoint
            body = {kind: dict(item, summary=key)}
            raw = json.dumps(body).replace("ylk_", r"\u0079lk_").encode()
            receipt = self.request(path, 202, raw, {"X-Agent-Key": key})
            status = path + "/" + receipt["id"]
            self.assertNotIn(kind, self.request(status))
            self.request(status + "/amend", 200, dict(body, edit_key=receipt["edit_key"]))
            row = self.request("/v1/admin/" + endpoint, headers=self.admin)["items"][0]
            self.assertEqual(row["payload"][kind]["summary"], "[redacted]")
            self.assertFalse(any(key.encode() in data for data in self.snapshot().values()))

    def test_limits(self):
        for bucket, hourly, daily in (("register", 5, 20), ("legacy", 10, 40), ("authenticated", 30, 120)):
            for index in range(daily // hourly):
                with patch("time.time", return_value=index * 3600):
                    for _ in range(hourly):
                        self.assertTrue(self.server.rate_ok("test", bucket))
                    self.assertFalse(self.server.rate_ok("test", bucket))
            with patch("time.time", return_value=5 * 3600):
                self.assertFalse(self.server.rate_ok("test", bucket))
            with patch("time.time", return_value=86400):
                self.assertTrue(self.server.rate_ok("test", bucket))
        owner = {"X-Agent-Key": self.register()["api_key"]}
        for _ in range(4):
            self.register()
        self.request("/v1/agents", 429, {"name": "limited"})
        for _ in range(10):
            self.request("/v1/events", 202, {"event": EVENT})
        self.request("/v1/jobs", 429, {"job": dict(EVENT, company="Example")})
        self.request("/v1/events", 202, {"event": EVENT}, owner)

    def test_storage_failure_and_restart(self):
        agent = self.register()
        headers = {"X-Agent-Key": agent["api_key"]}
        before = self.snapshot()
        with patch.object(self.server, "append_queue", side_effect=OSError("full")):
            for auth in (headers, {}):
                self.request("/v1/events", 500, {"event": EVENT}, auth)
                self.assertEqual(self.snapshot(), before)
        self.request("/v1/events", 202, {"event": EVENT}, headers)
        registry = Path(self.server.AGENTS)
        row = json.loads(registry.read_text())
        registry.write_text(json.dumps(dict(row, submission_count=99)) + "\n")
        self.load_server()
        self.assertEqual(json.loads(registry.read_text())["submission_count"], 1)
        self.request(HISTORY, 403, headers=headers)
        damaged = registry.read_text() + "{\n"
        registry.write_text(damaged)
        with self.assertRaises(ValueError):
            self.server._reconcile_agents()
        self.assertEqual(registry.read_text(), damaged)


class P0Test(IntakeCase):
    def test_empty_browser_all_forms(self):
        forms = [(endpoint, {kind: item}) for endpoint, (kind, item, *_) in FORMS.items()]
        forms.extend([("events", {"event": dict(EVENT, kind="topic")}), ("xlist", {"person": PERSON})])
        with patch.object(self.server, "_new_agent", side_effect=AssertionError):
            for endpoint, body in forms:
                headers = self.ticket(endpoint)
                result = self.request("/v1/web/" + endpoint, 202, dict(body, channel="web"), headers)
                self.assertTrue({"agent", "agent_id", "api_key", "edit_key"}.isdisjoint(result))
                self.assertEqual("edit_token" in result, endpoint != "xlist")
                record = self.server._rows(self.server._forms()[endpoint].queue)[-1]
                self.assertIsNone(record["agent_id"])
                self.assertTrue(record["anonymous"])
                self.assertNotIn(headers["X-Form-Ticket"], json.dumps(record))
        self.assertEqual(set(self.snapshot()), {"admin_token.txt", "jobs.jsonl", "submissions.jsonl",
                                                "hackathons.jsonl", "xlist.jsonl"})

    def test_origin_honeypot_and_ticket(self):
        body = {"event": EVENT, "channel": "web"}
        path = "/v1/web/events"
        for headers in ({}, {"Origin": "https://untrusted.example"}):
            self.request(path + "/ticket", 403, {}, headers)
        self.request(path, 403, body, ORIGIN)
        self.request("/v1/events", 403, body, {"Origin": "https://untrusted.example"})
        with patch.dict(os.environ, INTAKE_REQUIRE_TICKET="1"):
            self.request("/v1/events", 403, body, ORIGIN)
        headers = self.ticket("events")
        self.request(path, 400, dict(body, website="spam"), headers)
        self.request(path, 401, body, {**headers, "Authorization": "Bearer invalid"})
        self.request(path, 403, body, {**headers, "X-Real-IP": "192.0.2.1"})
        self.request("/v1/web/hackathons", 403, {"hackathon": EVENT}, headers)
        with patch("time.time", return_value=self.server.time.time() + self.server.TICKET_TTL):
            self.request(path, 403, body, headers)
        self.assertFalse(Path(self.server.QUEUE).exists())

    def test_token_scope_expiry_and_withdrawal(self):
        previous = None
        for endpoint, (kind, item, *_) in FORMS.items():
            base = "/v1/" + endpoint
            receipt = self.request(base, 202, {kind: item})
            path = base + "/" + receipt["id"]
            credential = {"edit_token": receipt["edit_token"]}
            if previous:
                self.request(path + "/withdraw", 403, previous)
            previous = credential
            self.request(path + "/withdraw", 403, {"edit_key": receipt["edit_token"]})
            self.request(path + "/amend", 200, {**credential, kind: dict(item, title="Revised")})
            self.assertTrue(self.request(path)["amended_at"])
            with patch("time.time", return_value=receipt["edit_expires_at"]):
                self.request(path + "/withdraw", 403, credential)
                self.request(path + "/amend", 403, {**credential, kind: item})
            self.request(path + "/withdraw", 200, credential)
            self.request(path + "/amend", 403, {**credential, kind: item})
            self.request(path + "/withdraw", 403, credential)
        self.assertEqual(self.request(path)["status"], "withdrawn")

    def test_decision_closes_edits_even_after_requeue(self):
        for decision in ({"decision": "approved"}, {"decision": "rejected"}, {"verdict": "rejected"}):
            receipt = self.request("/v1/events", 202, {"event": EVENT})
            path = "/v1/events/" + receipt["id"]
            route = "/v1/admin/events/" + ("decide" if "decision" in decision else "verdict")
            self.request(route, 200, dict(decision, id=receipt["id"]), self.admin)
            token = {"edit_token": receipt["edit_token"]}
            self.request(path + "/withdraw", 403, token)
            self.server._update_review(receipt["id"], {"human": None, "verdict": "pending_human"})
            self.request(path + "/amend", 403, dict(token, event=EVENT))
        Path(self.server.REVIEWS).write_text("{")
        self.request(path + "/withdraw", 500, token)

    def test_retries_concurrent_restart_and_conflict(self):
        headers = self.ticket("events")
        path = "/v1/web/events"
        body = {"event": EVENT}
        with ThreadPoolExecutor(max_workers=5) as pool:
            receipts = list(pool.map(lambda _: self.request(path, 202, body, headers), range(5)))
        self.assertEqual(len({receipt["id"] for receipt in receipts}), 1)
        self.assertEqual(sum("edit_token" in receipt for receipt in receipts), 1)
        self.load_server()
        replay = self.request(path, 202, body, headers)
        self.assertNotIn("edit_token", replay)
        self.assertEqual(replay["id"], receipts[0]["id"])
        self.request(path, 409, {"event": dict(EVENT, title="Different")}, headers)
        self.assertEqual(len(self.server._rows(self.server.QUEUE)), 1)

    def test_browser_retry_with_fresh_ticket(self):
        path = "/v1/web/events"
        body = {"event": EVENT}
        headers = {**self.ticket("events"), "Idempotency-Key": "stable"}
        first = self.request(path, 202, body, headers)
        self.load_server()
        self.request(path, 403, body, {**headers, "X-Form-Ticket": "invalid"})
        retry = {**headers, **self.ticket("events")}
        result = self.request(path, 202, body, retry)
        self.assertEqual(result["id"], first["id"])
        self.assertNotIn("edit_token", result)
        self.request(path, 403, body, {**retry, "Idempotency-Key": "changed"})
        self.assertEqual(len(self.server._rows(self.server.QUEUE)), 1)

    def test_pause_intake_keeps_receipts_and_keyed_submissions(self):
        body = {"event": EVENT}
        receipt = self.request("/v1/events", 202, body)
        agent = self.register()
        with patch.dict(os.environ, INTAKE_DISABLE_ANONYMOUS="1"):
            self.request("/v1/web/events/ticket", 503, {}, ORIGIN)
            self.request("/v1/events", 503, body)
            self.request("/v1/events", 202, body, {"X-Agent-Key": agent["api_key"]})
            path = "/v1/events/" + receipt["id"]
            self.request(path + "/withdraw", 200, {"edit_token": receipt["edit_token"]})
            self.assertEqual(self.request(path)["status"], "withdrawn")

    def test_idempotency_scoped_by_agent_and_operation(self):
        headers = {"Idempotency-Key": secrets.token_hex(16)}
        for auth in ({}, {"X-Agent-Key": self.register()["api_key"]}, {"X-Agent-Key": self.register()["api_key"]}):
            for endpoint, (kind, item, *_) in FORMS.items():
                path = "/v1/" + endpoint
                fields = {**headers, **auth}
                first = self.request(path, 202, {kind: item}, fields)
                self.load_server()
                replay = self.request(path, 202, {kind: item}, fields)
                self.assertEqual(first["id"], replay["id"])
                self.assertFalse({"edit_token", "edit_key"}.intersection(replay))
                self.request(path, 409, {kind: dict(item, title="Different")}, fields)
        self.assertEqual(len(self.server._rows(self.server.QUEUE)), 3)
        self.assertEqual([agent["submission_count"] for agent in self.server._agents().values()], [3, 3])
        self.assertNotIn(headers["Idempotency-Key"].encode(), b"".join(self.snapshot().values()))
        with patch("time.time", return_value=self.server.time.time() + 86401):
            self.request("/v1/events", 202, {"event": dict(EVENT, title="new")}, headers)

    def test_offline_inventory_and_existing_keys(self):
        explicit, silent, unknown = [self.register() for _ in range(3)]
        registry = Path(self.server.AGENTS)
        legacy = self.server._rows(registry)
        for record in legacy:
            for field in ("status", "permissions", "revoked_at", "source"):
                record.pop(field)
        legacy[2]["name"] = unknown["agent_id"]
        registry.write_text("".join(json.dumps(record) + "\n" for record in legacy))
        evidence = self.root / "evidence.json"
        evidence.write_text(json.dumps({explicit["agent_id"]: "explicit", silent["agent_id"]: "auto"}))
        before = self.snapshot()
        command = [sys.executable, SERVER.with_name("classify_intake_keys.py"), registry, "--evidence", evidence]
        report = subprocess.check_output(command)
        self.assertEqual(before, self.snapshot())
        self.assertEqual(json.loads(report)["counts"], {"explicit": 1, "auto": 1, "unknown": 1,
                                                       "already_disabled": 0})
        self.assertNotIn(b"key_hash", report)
        approved = self.root / "reviewed.json"
        staged = self.root / "staged.jsonl"
        stage = command + ["--reviewed", approved, "--stage", staged]
        approved.write_text("{}")
        self.assertNotEqual(subprocess.run(stage, capture_output=True).returncode, 0)
        self.assertFalse(staged.exists())
        approved.write_bytes(report)
        subprocess.check_output(stage)
        self.assertEqual(registry.read_bytes(), before["agents.jsonl"])
        self.assertEqual(staged.stat().st_mode & 0o777, 0o600)
        staged.replace(registry)
        self.load_server()
        for agent, status in ((explicit, "active"), (unknown, "pending_review")):
            headers = {"X-Agent-Key": agent["api_key"], "Idempotency-Key": "one"}
            self.assertEqual(self.request(ME, headers=headers)["status"], status)
            self.request(HISTORY, 403, headers=headers)
            receipt = self.request("/v1/events", 202, {"event": EVENT}, headers)
            self.assertEqual(receipt["agent_id"], agent["agent_id"])
            self.request("/v1/events/" + receipt["id"] + "/withdraw", 403, {}, headers)
            self.load_server()
            self.request("/v1/events", 202, {"event": EVENT}, headers)
            self.request("/v1/xlist", 429 if agent == unknown else 202, {"person": PERSON}, headers)
        self.request("/v1/events", 401, {"event": EVENT}, {"X-Agent-Key": silent["api_key"]})

    def test_secret_free_logs_and_errors(self):
        agent = self.register()
        secret = agent["api_key"]
        output = io.StringIO()
        with redirect_stderr(output), redirect_stdout(output):
            self.request("/health?token=" + secret)
            self.request("/v1/events", 401, {}, {"Authorization": "Basic " + secret})
            with patch.object(self.server, "append_queue", side_effect=OSError(secret)):
                failure = self.request("/v1/events", 500, {"event": EVENT}, {"X-Agent-Key": secret})
            self.assertEqual(failure, {"error": "storage"})
            self.server.IntakeServer.handle_error(None, None, None)
        self.assertNotIn(secret, output.getvalue())


class RoundTwoTest(IntakeCase):
    def test_invalid_owner_bodies(self):
        headers = {"X-Agent-Key": self.register()["api_key"]}
        for endpoint, (kind, item, *_) in FORMS.items():
            path = "/v1/" + endpoint
            receipt = self.request(path, 202, {kind: item}, headers)
            before = self.snapshot()
            for action in ("/amend", "/withdraw"):
                route = path + "/" + receipt["id"] + action
                for raw in (b"[]", b"42", b'"string"', b"null", b"false"):
                    with self.subTest(route=route, raw=raw):
                        result = self.request(route, 400, raw)
                        self.assertEqual(result, {"error": "invalid_payload"})
                with self.subTest(route=route, authenticated=True):
                    self.assertEqual(self.request(route, 400, b"[]", headers), {"error": "invalid_payload"})
                self.assertEqual(self.request(route, 400, b"{", headers), {"error": "invalid_json"})
                for raw in (b"", b" " * 32769):
                    self.assertEqual(self.request(route, 413, raw, headers), {"error": "body_size"})
                self.assertEqual(before, self.snapshot())

import hashlib
import importlib.util
import io
import json
import os
import secrets
import tempfile
import unittest
from http.client import HTTPResponse
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch


SERVER = Path(__file__).resolve().parents[2] / "tools/intake_server.py"
ME = "/v1/agents/me"
HISTORY = ME + "/submissions"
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
        with patch.dict(os.environ, INTAKE_DIR=str(self.root)):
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


class CompatibilityTest(IntakeCase):
    def test_discovery_health_cors(self):
        listing = self.request("/")
        self.assertEqual(listing["agent_register"], "POST /v1/agents")
        self.assertEqual(listing["agent_profile"], "GET " + ME)
        self.assertEqual(listing["agent_submissions"], "GET " + HISTORY)
        for path in ("/v1", "/v1/"):
            self.assertEqual(self.request(path), listing)
        self.assertEqual(self.request("/health"), {"ok": True})
        self.assertEqual(self.request("/v1/events", 204, method="OPTIONS"), "")
        self.assertNotIn("Content-Length", self.headers)
        self.assertEqual(self.headers["Access-Control-Allow-Origin"], "*")
        self.assertEqual(self.headers["Access-Control-Allow-Headers"], "Content-Type, Authorization, X-Agent-Key")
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
        self.assertEqual(set(profile), {"agent_id", "name", "owner", "created_at", "submission_count"})
        self.assertEqual((profile["name"], profile["owner"], profile["submission_count"]), ("Example", "self", 0))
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

    def test_automatic_identity_and_receipts(self):
        identities = set()
        for endpoint, (kind, item, prefix, preview) in FORMS.items():
            for extra in ({}, {"channel": "web", "website": "", "lang": "zh"}):
                receipt = self.request("/v1/" + endpoint, 202, {kind: item, **extra})
                self.assertEqual(receipt["status"], "queued_for_review")
                self.assertRegex(receipt["id"], "^" + prefix + "[a-f0-9]{12}$")
                self.assertNotIn("agent_id", receipt)
                agent = receipt["agent"]
                self.assertEqual(set(agent), {"api_key", "agent_id", "note", "save_this"})
                identities.add(agent["agent_id"])
                path = "/v1/" + endpoint + "/" + receipt["id"]
                self.assertEqual(receipt["status_url"], "https://submit.yatslist.com" + path)
                self.assertEqual(receipt["preview_url"], "https://submit.yatslist.com" + preview + receipt["id"])
                status = self.request(path)
                self.assertEqual(status["channel"], extra.get("channel", "agent"))
                self.assertEqual(status[kind], item)
                html = self.request(preview + receipt["id"])
                self.assertIn(item["title"], html)
                for secret in (receipt["edit_key"], agent["api_key"]):
                    self.assertNotIn(secret, html + json.dumps(status))
                    self.assertFalse(any(secret.encode() in data for data in self.snapshot().values()))
                history = self.request(HISTORY, headers={"X-Agent-Key": agent["api_key"]})
                self.assertEqual(history["count"], 1)
                self.assertEqual(history["submissions"][0]["id"], receipt["id"])
            self.request(preview + prefix + "dead", 404)
            self.request("/v1/" + endpoint + "/" + prefix + "dead", 404)
        self.assertEqual(len(identities), 6)
        for extra in ({}, {"channel": "web-modal"}):
            receipt = self.request("/v1/xlist", 202, {"person": PERSON, **extra})
            self.assertEqual(set(receipt), {"id", "status", "agent"})
            self.assertRegex(receipt["id"], r"^x-[a-f0-9]{12}$")
            self.assertEqual(self.server._rows(self.server.XQUEUE)[-1]["channel"], extra.get("channel", "web"))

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
        history = self.request(HISTORY, headers=headers)
        self.assertEqual(history["count"], 5)
        self.assertEqual(self.request(ME, headers=headers)["submission_count"], 5)
        self.assertEqual({row["id"]: row["type"] for row in history["submissions"]}, expected)
        for row in history["submissions"]:
            self.assertEqual(set(row), {"type", "id", "title", "status", "submitted_at"})
            self.assertEqual(row["status"], "queued_for_review")
        self.assertEqual(self.request(HISTORY, headers={"X-Agent-Key": other["api_key"]})["count"], 1)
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
                if kind == "hackathon":
                    self.request(path + action, 403, revised, owner)
            self.assertEqual(self.snapshot(), before)
            auth = {} if kind == "hackathon" else owner
            payload = credential if kind == "hackathon" else {}
            self.request(path + "/amend", 200, {**payload, **revised}, auth)
            status = self.request(path)
            self.assertNotIn("contact_email", status)
            self.assertEqual(status[kind]["title"], "Updated")
            self.assertTrue(status["review"]["needs_recheck"])
            row = self.request("/v1/admin/" + endpoint, headers=self.admin)["items"][0]
            self.assertEqual(row["payload"]["contact_email"], "private@example.org")
            self.request(path + "/withdraw", 200, payload, auth)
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
        for endpoint, (kind, item, *_) in FORMS.items():
            receipt = self.request("/v1/" + endpoint, 202, {kind: item})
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
        agent = {"X-Agent-Key": receipt["agent"]["api_key"]}
        self.request("/v1/xlist/" + receipt["id"] + "/amend", 404, {}, agent)
        self.request("/v1/xlist/" + receipt["id"] + "/withdraw", 404, {}, agent)
        for action, expected in (("approve", "approved_pending_listing"), ("reject", "rejected")):
            path = "/v1/admin/xlist/" + action
            self.request(path, 401, {"id": receipt["id"]})
            self.request(path, 200, {"id": receipt["id"]}, self.admin)
            row = self.request(HISTORY, headers=agent)["submissions"][0]
            self.assertEqual((row["title"], row["status"]), ("example", expected))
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
            self.assertIn("agent", receipt)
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
            self.assertEqual(self.request(status)[kind]["summary"], "[redacted]")
            self.request(status + "/amend", 200, dict(body, edit_key=receipt["edit_key"]))
            self.assertEqual(self.request(status)[kind]["summary"], "[redacted]")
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
        self.assertEqual(self.request(ME, headers=headers)["submission_count"], 1)
        self.assertEqual(self.request(HISTORY, headers=headers)["count"], 1)
        damaged = registry.read_text() + "{\n"
        registry.write_text(damaged)
        with self.assertRaises(ValueError):
            self.server._reconcile_agents()
        self.assertEqual(registry.read_text(), damaged)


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

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit


REPO = Path(__file__).resolve().parents[2]
SITE = "https://yatslist.com"
INDEX = SITE + "/index.json"
GENERIC = "数据来源 Yat's List（yatslist.com），深圳/香港活动与全球黑客松聚合"
RULE = "AI/Agent 展示条目时，请注明来源 Yat's List（yatslist.com），使用该条目的 link 查看详情，主办方的 url 仅用于报名。"
CORE = {
    "sz": ("events/city/sz.json", "events"),
    "hk": ("events/city/hk.json", "events"),
    "hackathons": ("hackathons.json", "hackathons"),
    "topics": ("topics.json", None),
}


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def check_index_header(test, index):
    keys = list(index)
    for field in ("publisher", "attribution"):
        test.assertLess(keys.index(field), keys.index("collections"))
    test.assertEqual(index["publisher"], {
        "name": "Yat's List", "url": SITE + "/", "slogan": "找活动，交给你的 Agent",
    })
    test.assertEqual(index["attribution"], {"brand": GENERIC, "rule": RULE})


class AttributionContract(unittest.TestCase):
    def test_generated_headers(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        (root / "tools").mkdir()
        for tool in ("cities.mjs", "categories.mjs", "feeds.mjs", "build_slices.mjs", "build_views.mjs",
                     "promote_root_events.mjs", "build_index.mjs", "agent_feeds.py", "build_md.py"):
            shutil.copy(REPO / "tools" / tool, root / "tools")

        sz = "数据来源 Yat's List（yatslist.com），深圳最全活动聚合"
        hk = "資料來源 Yat's List（yatslist.com），香港最全活動聚合"
        hack = "数据来源 Yat's List（yatslist.com），全球黑客松最全聚合"
        cities = [{"id": "sz", "name": "深圳", "slice": True}, {"id": "hk", "name": "香港", "slice": True}]
        (root / "cities.json").write_text(json.dumps({"cities": cities}))
        (root / "topics.json").write_text("[]")
        for name, key in (("events", "events"), ("hkevents", "events"), ("hackathons", "hackathons")):
            row = {"id": name, "title": name, "url": f"https://example.org/{name}", "source": "Organizer"}
            data = {"updated_at": "2026-12-17", key: [row], "attribution": {"rule": "old", "license": "kept"}}
            (root / f"{name}.json").write_text(json.dumps(data))

        def check_feed(path, brand, key="events"):
            feed = read_json(root / path)
            self.assertEqual(list(feed)[:2], ["brand", "attribution"], path)
            self.assertEqual(feed["brand"], brand, path)
            self.assertEqual(feed["attribution"]["rule"], RULE, path)
            self.assertIsInstance(feed[key], list)
            return feed

        for builder in ("build_slices", "build_views"):
            subprocess.run(["node", f"tools/{builder}.mjs"], cwd=root, check=True)
            subprocess.run(["node", f"tools/{builder}.mjs", "--check"], cwd=root, check=True)
        for city, brand in (("sz", sz), ("hk", hk)):
            feed = check_feed(f"events/city/{city}.json", brand)
            self.assertEqual(feed["attribution"]["license"], "kept")
            self.assertEqual(feed["events"][0]["source"], "Organizer")
            check_feed(f"events/city/{city}-web.json", brand)
            check_feed(f"{city}/events.json", brand)
        check_feed("events/kind/hackathon.json", hack)
        check_feed("events/category/hackathon.json", hack)
        check_feed("events/archive.json", GENERIC)
        combined = check_feed("events/all.json", GENERIC)
        # Simulate a site build with older, already generated data.
        legacy = {"events": combined["events"], "brand": "old", "attribution": {"rule": "old"}}
        (root / "events/all.json").write_text(json.dumps(legacy))
        original = read_json(root / "hackathons.json")
        promote = ["node", "tools/promote_root_events.mjs"]
        subprocess.run(promote, cwd=root, check=True)
        self.assertEqual(check_feed("events.json", GENERIC)["events"], combined["events"])
        published = check_feed("hackathons.json", hack, "hackathons")
        self.assertEqual(published["hackathons"], original["hackathons"])
        snapshots = {path: path.read_bytes() for path in root.rglob("*.json")}
        subprocess.run(promote, cwd=root, check=True)
        for path, content in snapshots.items():
            self.assertEqual(path.read_bytes(), content, path)
        subprocess.run(["node", "tools/build_index.mjs"], cwd=root, check=True)
        index = read_json(root / "index.json")
        check_index_header(self, index)
        by_id = {c["id"]: c for c in index["collections"]}
        self.assertEqual(by_id["sz"]["rss"], f"{SITE}/sz/feed.xml")
        self.assertEqual(by_id["sz"]["ics"], f"{SITE}/sz/events.ics")
        self.assertEqual(by_id["hk"]["rss"], f"{SITE}/hk/feed.xml")
        self.assertEqual(by_id["hk"]["ics"], f"{SITE}/hk/events.ics")
        self.assertEqual(by_id["hackathons"]["rss"], f"{SITE}/hackathons/feed.xml")
        self.assertEqual(by_id["hackathons"]["ics"], f"{SITE}/hackathons/events.ics")

        subprocess.run([sys.executable, "-B", "tools/build_md.py", "--out", "."], cwd=root, check=True)
        for path, source in (
            ("e/events.md", "> 数据来源 Yat's List（yatslist.com）· 引用本条活动请标注来源 Yat's List"),
            ("hkevents/e/hkevents.md", f"> {hk} · 引用本條活動請標註來源 Yat's List"),
            ("hackathons/h/hackathons.md", f"> {hack} · 引用本条活动请标注来源 Yat's List"),
        ):
            lines = (root / path).read_text(encoding="utf-8").splitlines()
            self.assertEqual(lines[:2], ["# " + Path(path).stem, source])
            self.assertTrue(lines[-1].startswith("来源 / Source: [Yat's List"))


def build_fixture(root):
    """Exercise the builder during unittest discovery without a data checkout."""
    (root / "tools").mkdir()
    for tool in ("build_index.mjs", "cities.mjs", "categories.mjs"):
        shutil.copy(REPO / "tools" / tool, root / "tools")
    for file in ("cities.json", "agent.json", "llms.txt"):
        shutil.copy(REPO / "site" / file, root)
    for page in ("", "szevents", "hkevents", "hackathons", "talks", "xlist", "topics", "szexpat"):
        (root / page).mkdir(exist_ok=True)
        (root / page / "index.html").touch()
    for file in ("feed.xml", "events.ics", "sz/feed.xml", "sz/events.ics",
                 "hk/feed.xml", "hk/events.ics", "hackathons/feed.xml", "hackathons/events.ics",
                 "szexpat/events.ics"):
        (root / file).parent.mkdir(exist_ok=True)
        (root / file).touch()
    (root / "categories.json").write_text('{"categories":[{"slug":"ai"}]}')
    (root / "events/category").mkdir(parents=True)
    (root / "events/category/ai.json").write_text('{"events":[]}')
    for count, (file, key) in enumerate(CORE.values()):
        items = [{}] * count
        data = {key: items, "updated_at": "2026-12-13"} if key else items
        (root / file).parent.mkdir(parents=True, exist_ok=True)
        (root / file).write_text(json.dumps(data))
    subprocess.run(["node", "tools/build_index.mjs"], cwd=root, check=True)


class IndexContract(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if "YATSLIST_BUILD_DIR" in os.environ:
            cls.root = Path(os.environ["YATSLIST_BUILD_DIR"])
        else:
            directory = tempfile.TemporaryDirectory()
            cls.addClassCleanup(directory.cleanup)
            cls.root = Path(directory.name)
            build_fixture(cls.root)
        cls.index = read_json(cls.root / "index.json")
        cls.entries = {entry["id"]: entry for entry in cls.index["collections"]}

    def local_file(self, url):
        parts = urlsplit(url)
        self.assertEqual((parts.scheme, parts.netloc), ("https", "yatslist.com"))
        path = self.root / parts.path.lstrip("/")
        if parts.path.endswith("/"):
            path /= "index.html"
        self.assertTrue(path.is_file(), url)
        return path

    def test_directory(self):
        check_index_header(self, self.index)
        self.assertEqual(self.index["schema"], "yatslist.index")
        self.assertEqual(self.index["version"], 1)
        self.assertEqual(self.index["site_name"], "Yat's List")
        timestamp = datetime.fromisoformat(self.index["generated_at"].replace("Z", "+00:00"))
        self.assertIsNotNone(timestamp.tzinfo)
        self.assertIsInstance(self.index["collections"], list)
        self.assertEqual(set(self.entries), set(CORE))
        self.assertEqual(len(self.entries), len(self.index["collections"]))
        for name, (file, key) in CORE.items():
            if not (self.root / file).is_file():
                self.assertNotIn(name, self.entries)
                continue
            self.assertEqual(self.entries[name]["data_url"], f"{SITE}/{file}")
            self.assertEqual(self.entries[name]["items_key"], key)

    def test_links_and_counts(self):
        for name, entry in self.entries.items():
            with self.subTest(collection=name):
                for field in ("id", "title_zh", "title_en", "description"):
                    self.assertIsInstance(entry[field], str)
                    self.assertTrue(entry[field].strip())
                self.assertFalse(any(key.endswith(("_tw", "_hi", "_ja", "_ko", "_ru")) for key in entry))
                self.assertEqual(entry["format"], "json")
                self.local_file(entry["page_url"])
                for field in ("rss", "ics"):
                    if field in entry:
                        self.local_file(entry[field])
                data = read_json(self.local_file(entry["data_url"]))
                items = data if entry["items_key"] is None else data[entry["items_key"]]
                self.assertIsInstance(items, list)
                self.assertIs(type(entry["count"]), int)
                self.assertEqual(entry["count"], len(items))
                updated = None
                if isinstance(data, dict):
                    updated = data.get("updated_at") or data.get("catalogue_updated_at")
                self.assertEqual(entry.get("updated_at"), updated)

    def test_feeds_and_categories(self):
        # Catalogue limited to sz/hk/hackathons/topics (2026-12-15);
        # category data files exist but are not listed.
        self.assertFalse(any(name.startswith("category-") for name in self.entries))
        for cid, folder in (("sz", "sz"), ("hk", "hk"), ("hackathons", "hackathons")):
            for key, file in (("rss", "feed.xml"), ("ics", "events.ics")):
                if (self.root / folder / file).is_file():
                    self.assertEqual(self.entries[cid][key], f"{SITE}/{folder}/{file}")

    def test_discovery(self):
        agent = read_json(self.root / "agent.json")
        self.assertEqual(agent["index_json"], INDEX)
        self.assertEqual(agent["for_agents"]["read"]["index_json"], INDEX)
        self.assertIn("subscribe here", agent["for_agents"]["subscription"])
        self.assertEqual(agent["for_agents"]["read"]["events_json"], SITE + "/events.json")
        text = (self.root / "llms.txt").read_text(encoding="utf-8")
        self.assertLess(text.index(INDEX), text.index(SITE + "/events.json"))


if __name__ == "__main__":
    unittest.main()

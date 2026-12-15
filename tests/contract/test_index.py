import json
import os
import shutil
import subprocess
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit


REPO = Path(__file__).resolve().parents[2]
SITE = "https://yatslist.com"
INDEX = SITE + "/index.json"
CORE = {
    "sz": ("events/city/sz.json", "events"),
    "hk": ("events/city/hk.json", "events"),
    "hackathons": ("hackathons.json", "hackathons"),
    "topics": ("topics.json", None),
}


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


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
    for file in ("feed.xml", "events.ics", "hk/feed.xml", "szexpat/events.ics"):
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
        for key, file in (("rss", "feed.xml"), ("ics", "events.ics")):
            if (self.root / "hk" / file).is_file():
                self.assertEqual(self.entries["hk"][key], f"{SITE}/hk/{file}")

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

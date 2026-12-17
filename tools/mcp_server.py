"""Read-only local MCP server. One UTF-8 JSON-RPC message per line."""
import json
import os
import re
import sys
import unicodedata
from datetime import date, datetime

from agent_feeds import LOCAL, SECTIONS, collections, deadline, instant, link

VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
FILTERS = {
    "city": {"type": "string", "description": "City name or code, e.g. 深圳, Shenzhen, hk, online"},
    "keyword": {"type": "string", "description": "Substring in titles, summaries, venues or organizers"},
    "category": {"type": "string", "description": "Exact category or hackathon topic"},
    "date_from": {"type": "string", "format": "date", "description": "First start day, inclusive"},
    "date_to": {"type": "string", "format": "date", "description": "Last start day, inclusive"},
    "only_open_registration": {"type": "boolean", "description": "Require a future stated cutoff, availability unverified"},
    "limit": {"type": "integer", "minimum": 1, "maximum": 100, "default": 20},
}
FIELDS = ("id", "title", "title_en", "city", "city_id", "start", "end", "registration_deadline",
          "deadline", "categories", "topics", "venue", "district", "organizer", "fee", "format",
          "prize", "url", "detail_url")
CITIES = {"shenzhen": "深圳", "sz": "深圳", "hk": "香港", "hong kong": "香港",
          "hongkong": "香港", "online": "线上", "線上": "线上"}
CLOSED = re.compile(r"售罄|已满|已滿|(?:报名|報名)已(?:截止|关闭|關閉|结束|結束)|sold out|registration (?:is )?closed", re.I)


def tool(name, description, properties, required=()):
    return {"name": name, "description": description, "annotations": {"readOnlyHint": True},
            "inputSchema": {"type": "object", "properties": properties, "required": list(required),
                            "additionalProperties": False}}


TOOLS = [
    tool("search_events", "Search local events and hackathons by start date. Cite link and Yat's List.", FILTERS),
    tool("get_event", "Read one event by stable ID. Use collection:id for ambiguous IDs.",
         {"id": {"type": "string"}}, ["id"]),
    tool("list_collections", "List local collections and record counts.", {}),
]


def fold(value):
    return unicodedata.normalize("NFKC", value or "").strip().casefold()


def city_key(value):
    key = fold(value)
    return CITIES.get(key, key)


def day(value):
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise ValueError("expected YYYY-MM-DD")
    return date.fromisoformat(value)


def open_registration(row, now):
    cutoff = instant(deadline(row))
    if not cutoff or cutoff <= now:
        return False
    end = instant(row.get("end"))
    if end and end <= now:
        return False
    return not any(CLOSED.search(row.get(field) or "") for field in ("fee", "title", "summary", "summary_en"))


class Catalog:
    def __init__(self, directory):
        self.feeds = dict(collections(directory))
        self.rows = []
        for name, rows in self.feeds.items():
            for row in rows:
                self.rows.append(dict(row, collection=name, link=link(name, row),
                                      attribution="Yat's List · " + SECTIONS[name][1]))

    def search(self, args, now):
        limit = args.get("limit", 20)
        if not 1 <= limit <= 100:
            raise ValueError("limit must be 1..100")
        lower = day(args["date_from"]) if "date_from" in args else None
        upper = day(args["date_to"]) if "date_to" in args else None
        if lower and upper and lower > upper:
            raise ValueError("date_from exceeds date_to")
        city, category, keyword = city_key(args.get("city")), fold(args.get("category")), fold(args.get("keyword"))
        results = []
        for row in self.rows:
            if city and city not in (city_key(row.get("city")), city_key(row.get("city_id"))):
                continue
            tags = row.get("categories") or row.get("topics") or []
            if category and category not in map(fold, tags):
                continue
            if keyword and not any(keyword in fold(value) for key, value in row.items()
                                   if key.split("_")[0] in ("title", "summary", "organizer", "venue")):
                continue
            start = instant(row.get("start"))
            start_day = start.astimezone(LOCAL).date() if start else None
            if lower and (not start_day or start_day < lower):
                continue
            if upper and (not start_day or start_day > upper):
                continue
            if args.get("only_open_registration") and not open_registration(row, now):
                continue
            results.append(row)
        results.sort(key=lambda row: (row.get("start") or "9999", row["collection"], row["id"]))
        fields = FIELDS + ("collection", "link", "attribution")
        return [{k: row[k] for k in fields if k in row} for row in results[:limit]]

    def call(self, name, args):
        spec = next((t["inputSchema"] for t in TOOLS if t["name"] == name), None)
        if spec is None:
            raise ValueError("unknown tool")
        if not isinstance(args, dict) or not set(spec["required"]) <= args.keys():
            raise ValueError("missing or invalid arguments")
        types = {"integer": int, "boolean": bool, "string": str}
        for key, value in args.items():
            prop = spec["properties"].get(key)
            if not prop or type(value) is not types[prop["type"]]:
                raise ValueError(f"unexpected argument or type: {key}")
        if name == "list_collections":
            return [{"collection": key, "count": len(rows), "name": SECTIONS[key][1]}
                    for key, rows in self.feeds.items()]
        if name == "get_event":
            matches = [row for row in self.rows if args["id"] in
                       (row["id"], f"{row['collection']}:{row['id']}")]
            if len(matches) != 1:
                raise ValueError("ambiguous id; use collection:id" if matches else "unknown id")
            return matches[0]
        return self.search(args, datetime.now(LOCAL))


def error(key, code, message):
    return {"jsonrpc": "2.0", "id": key, "error": {"code": code, "message": message}}


def respond(message, catalog):
    if not isinstance(message, dict) or message.get("jsonrpc") != "2.0" or not isinstance(message.get("method"), str):
        return error(None, -32600, "Invalid Request")
    if "id" not in message:
        return None
    key, method, params = message["id"], message["method"], message.get("params", {})
    if type(key) not in (int, str):
        return error(None, -32600, "Invalid id")
    if not isinstance(params, dict):
        return error(key, -32602, "Invalid params")
    if method == "initialize":
        version = params.get("protocolVersion")
        result = {"protocolVersion": version if version in VERSIONS else VERSIONS[0],
                  "capabilities": {"tools": {}}, "serverInfo": {"name": "yatslist", "version": "1.0"}}
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {"tools": TOOLS}
    elif method == "tools/call":
        if not isinstance(params.get("name"), str):
            return error(key, -32602, "Missing tool name")
        try:
            data = catalog.call(params["name"], params.get("arguments", {}))
            result = {"content": [{"type": "text", "text": json.dumps(data, ensure_ascii=False)}]}
        except ValueError as exc:
            result = {"isError": True, "content": [{"type": "text", "text": str(exc)}]}
    else:
        return error(key, -32601, "Method not found")
    return {"jsonrpc": "2.0", "id": key, "result": result}


def main():
    catalog = Catalog(os.environ.get("YATSLIST_DATA_DIR", "."))
    for line in sys.stdin.buffer:
        try:
            reply = respond(json.loads(line), catalog)
        except (ValueError, RecursionError):
            reply = error(None, -32700, "Parse error")
        if reply is not None:
            print(json.dumps(reply), flush=True)


if __name__ == "__main__":
    main()

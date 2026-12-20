#!/usr/bin/env python3
"""Ensure every published HTML page loads Umami exactly once (defer, footer
position before </body>). Run by ci/build.sh against assembled build tree;
covers generator pages that omit the tag (policy/status/skills/problems/
agentic-access/remote/groupqrcode) and future pages. Redirects and _src
templates skipped, mirroring inject_clarity.py.
Usage: python3 tools/inject_umami.py [root]
"""
import re, sys
from pathlib import Path
WEBSITE_ID = "3491fc29-b40f-4815-b12e-49ffe1746c81"
SNIPPET = (f"<script defer src=\"https://stats.carromking.shop/script.js\" "
           f"data-website-id=\"{WEBSITE_ID}\"></script>\n")
SKIP_DIRS = {"_src", ".github", ".git", "node_modules", "__pycache__"}
REFRESH = re.compile(r"<meta[^>]+http-equiv=[\"\x27]?refresh", re.I)
def main() -> int:
    root = Path(sys.argv[1] if len(sys.argv) > 1 else ".")
    added = already = skipped = 0
    for f in sorted(root.rglob("*.html")):
        if SKIP_DIRS & set(f.relative_to(root).parts):
            continue
        html = f.read_text(encoding="utf-8", errors="replace")
        if WEBSITE_ID in html:
            already += 1; continue
        if REFRESH.search(html) or "</body>" not in html:
            skipped += 1; continue
        i = html.rfind("</body>")
        f.write_text(html[:i] + SNIPPET + html[i:], encoding="utf-8")
        added += 1
    print(f"umami: {added} page(s) injected, {already} already had it, {skipped} redirect/no-body skipped")
    return 0
if __name__ == "__main__":
    raise SystemExit(main())

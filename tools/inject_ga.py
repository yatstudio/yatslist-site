#!/usr/bin/env python3
"""Ensure every published HTML page loads Google Analytics (gtag.js) exactly
once, in footer position (immediately before </body>).

Performance contract (2026-12-20 analytics review): gtag.js is ~160 KB gzip,
by far the heaviest of the three trackers (Umami 2.3 KB, Clarity ~26 KB), so
it is NOT loaded eagerly. The snippet below only registers a loader that
fires on requestIdleCallback (3s timeout) or after window load, and only on
the production hostname yatslist.com — local previews, staging mirrors and
file:// copies send nothing.

Run by ci/build.sh against the assembled build tree, mirroring
inject_umami.py / inject_clarity.py. Redirects and _src templates skipped.

Usage: python3 tools/inject_ga.py [root]   (default: cwd)
"""
import re
import sys
from pathlib import Path

MEASUREMENT_ID = "G-B7XH989EEV"
SNIPPET = (
    "<!-- Google Analytics (delayed, production hostname only) -->\n"
    "<script>\n"
    "(function(){\n"
    "  if(location.hostname!==\"yatslist.com\")return;\n"
    "  var loaded=false;\n"
    "  function load(){\n"
    "    if(loaded)return;loaded=true;\n"
    "    window.dataLayer=window.dataLayer||[];\n"
    "    function gtag(){dataLayer.push(arguments);}\n"
    "    window.gtag=gtag;\n"
    "    gtag(\"js\",new Date());\n"
    f"    gtag(\"config\",\"{MEASUREMENT_ID}\");\n"
    "    var s=document.createElement(\"script\");s.async=true;\n"
    f"    s.src=\"https://www.googletagmanager.com/gtag/js?id={MEASUREMENT_ID}\";\n"
    "    document.head.appendChild(s);\n"
    "  }\n"
    "  if(\"requestIdleCallback\" in window){requestIdleCallback(load,{timeout:3000});}\n"
    "  else if(document.readyState===\"complete\"){setTimeout(load,0);}\n"
    "  else{window.addEventListener(\"load\",function(){setTimeout(load,0);},{once:true});}\n"
    "})();\n"
    "</script>\n"
)
SKIP_DIRS = {"_src", ".github", ".git", "node_modules", "__pycache__"}
REFRESH = re.compile(r'<meta[^>]+http-equiv=["\']?refresh', re.I)


def main() -> int:
    root = Path(sys.argv[1] if len(sys.argv) > 1 else ".")
    added = already = skipped = 0
    for f in sorted(root.rglob("*.html")):
        if SKIP_DIRS & set(f.relative_to(root).parts):
            continue
        html = f.read_text(encoding="utf-8", errors="replace")
        if MEASUREMENT_ID in html:
            already += 1
            continue
        if REFRESH.search(html) or "</body>" not in html:
            skipped += 1
            continue
        i = html.rfind("</body>")
        f.write_text(html[:i] + SNIPPET + html[i:], encoding="utf-8")
        added += 1
    print(f"ga: {added} page(s) injected, {already} already had it, "
          f"{skipped} redirect/no-body skipped")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

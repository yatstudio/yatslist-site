#!/usr/bin/env python3
"""Ensure every published HTML page loads Microsoft Clarity exactly once, in
footer position (immediately before </body>).

Run by ci/build.sh against the assembled build tree, so pages owned by the
data repo (vps/, quant/, notes/, spaces/, ...) and any future page are
covered without editing each source file. Pages that already carry the tag
(site-repo pages, detail pages from tools/detail_common.py) are untouched.
Pure redirects (meta refresh: root, /hk/, szexpat/, tombstone stubs) are
skipped — they leave before Clarity could record anything. Templates under
_src/ are not published pages and are skipped too.

Usage: python3 tools/inject_clarity.py [root]   (default: cwd)
"""
import re
import sys
from pathlib import Path

TAG_ID = "z6a9pxyr63"
SNIPPET = (
    "<!-- Microsoft Clarity -->\n"
    '<script type="text/javascript">\n'
    "    (function(c,l,a,r,i,t,y){\n"
    "        c[a]=c[a]||function(){(c[a].q=c[a].q||[]).push(arguments)};\n"
    '        t=l.createElement(r);t.async=1;t.src="https://www.clarity.ms/tag/"+i;\n'
    "        y=l.getElementsByTagName(r)[0];y.parentNode.insertBefore(t,y);\n"
    f'    }})(window, document, "clarity", "script", "{TAG_ID}");\n'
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
        if TAG_ID in html:
            already += 1
            continue
        if REFRESH.search(html) or "</body>" not in html:
            skipped += 1
            continue
        i = html.rfind("</body>")
        f.write_text(html[:i] + SNIPPET + html[i:], encoding="utf-8")
        added += 1
    print(f"clarity: {added} page(s) injected, {already} already had it, "
          f"{skipped} redirect/no-body skipped")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Add <link rel=alternate type=text/markdown> to detail pages that have a .md sibling."""
import sys
from pathlib import Path
ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else ".")
SITE = "https://yatslist.com"
n = 0
for pattern, prefix in [("e/*/index.html", "e"), ("hkevents/e/*/index.html", "hkevents/e"), ("hackathons/h/*/index.html", "hackathons/h")]:
    for page in ROOT.glob(pattern):
        md = page.parent.parent / (page.parent.name + ".md")
        if not md.is_file():
            continue
        html = page.read_text(encoding="utf-8", errors="ignore")
        if 'type="text/markdown"' in html or "</head>" not in html:
            continue
        link = f'<link rel="alternate" type="text/markdown" href="{SITE}/{prefix}/{page.parent.name}.md">'
        page.write_text(html.replace("</head>", link + "</head>", 1), encoding="utf-8")
        n += 1
print(f"md alternate injected: {n}")

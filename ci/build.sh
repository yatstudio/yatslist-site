#!/usr/bin/env bash
# Assemble the site: data checkout + this repo's site/ and tools/ on top (ours win), then
# rebuild template pages and /e/<id>/ pages and run the checks. Jekyll runs after this (workflow step).
#
# Usage: ci/build.sh <data-checkout> <build-dir>
# Writes <build-dir>/../overlay-drift.txt: owned files whose data-repo copy differs from ours.
set -euo pipefail

SITE_ROOT=$(cd "$(dirname "$0")/.." && pwd)
DATA=$(cd "$1" && pwd)
BUILD=$2
warn() { if [ -n "${GITHUB_ACTIONS:-}" ]; then echo "::warning title=$1::$2"; else echo "WARNING $1: $2"; fi; }

# 1. copy the data checkout (committed state only, no .git)
rm -rf "$BUILD"
mkdir -p "$BUILD"
git -C "$DATA" archive --format=tar HEAD | tar -x -C "$BUILD"
BUILD=$(cd "$BUILD" && pwd)
DRIFT="$(dirname "$BUILD")/overlay-drift.txt"

# 2. owned files that the data repo changed: list them before overwriting
#    (site/<p> overlays <p>; tools/<p> overlays tools/<p>)
owned() {
  (cd "$SITE_ROOT/site" && find . -type f | sed 's|^\./||' | sed 's|^|site\t|')
  (cd "$SITE_ROOT/tools" && find . -type f -not -path '*/__pycache__/*' | sed 's|^\./|tools/|' | sed 's|^|tools\t|')
}
: > "$DRIFT"
while IFS=$'\t' read -r src p; do
  if [ "$src" = site ]; then ours="$SITE_ROOT/site/$p"; else ours="$SITE_ROOT/$p"; fi
  if [ -f "$BUILD/$p" ] && ! cmp -s "$BUILD/$p" "$ours"; then
    last=$(git -C "$DATA" log -1 --format='%h %ae %ad' --date=format:'%Y-%m-%d %H:%M' -- "$p" || true)
    printf '%s\t%s\n' "$p" "$last" >> "$DRIFT"
  fi
done < <(owned | sort -t$'\t' -k2)

# 3. overlay (site wins)
cp -R "$SITE_ROOT/site/." "$BUILD/"
mkdir -p "$BUILD/tools"
cp -R "$SITE_ROOT/tools/." "$BUILD/tools/"

# 4. text the data repo may append: llms.extra.md -> /llms.txt, AGENTS.extra.md -> /AGENTS.md
for pair in llms.extra.md:llms.txt AGENTS.extra.md:AGENTS.md; do
  extra=${pair%%:*}; dest=${pair##*:}
  if [ -s "$BUILD/$extra" ]; then
    printf '\n' >> "$BUILD/$dest"
    cat "$BUILD/$extra" >> "$BUILD/$dest"
    [ -z "$(tail -c1 "$BUILD/$dest")" ] || printf '\n' >> "$BUILD/$dest"
    echo "appended $extra to $dest"
  fi
  # published only as part of $dest
  rm -f "$BUILD/$extra"
done

cd "$BUILD"
# muShenzhen comes from the data checkout. Update its subscription UI only in the published copy.
python3 - <<'PY'
from pathlib import Path

page = Path("mushenzhen/index.html")
if page.is_file():
    html = page.read_text(encoding="utf-8")
    html = html.replace('<span class="u">https://yatslist.com/events.json</span>',
                        '<span class="u">https://yatslist.com/index.json</span>')
    html = html.replace('const t="https://yatslist.com/events.json";',
                        'const t=this.previousElementSibling.textContent.trim();')
    html = html.replace("让 Agent 每天读主清单数据、只挑 muShenzhen 条目提醒你。",
                        "让 Agent 每天先查 index.json，再从 events 清单的 data_url 获取活动，只提醒你参加 muShenzhen 子活动。")
    html = html.replace("讓 Agent 每天讀主清單數據、只挑 muShenzhen 條目提醒你。",
                        "讓 Agent 每天先查 index.json，再從 events 清單的 data_url 取得活動，只提醒你參加 muShenzhen 子活動。")
    html = html.replace("Have your Agent read the main events feed daily and surface only the muShenzhen ones.",
                        "Ask your Agent to check index.json daily, follow the events collection’s data_url and flag only muShenzhen events.")
    page.write_text(html, encoding="utf-8")
PY

# 5. rebuild template pages (the topics page inlines /topics.json), /e/<id>/ pages, and governance pages (/policy/, /problems/, /agentic-access/, /status/)
node tools/build_site.mjs
python3 tools/build_sz_details.py
python3 tools/prune_orphans.py --apply
python3 tools/build_policy.py
python3 tools/build_problems.py
python3 tools/build_agentic_access.py
python3 tools/build_status.py

# pages generated from site/_src/pages/ count as owned too (szevents/, hkevents/, topics/)
while read -r p; do
  if [ -f "$BUILD/$p" ] && git -C "$DATA" cat-file -e "HEAD:$p" 2>/dev/null \
     && ! git -C "$DATA" show "HEAD:$p" | cmp -s - "$BUILD/$p"; then
    last=$(git -C "$DATA" log -1 --format='%h %ae %ad' --date=format:'%Y-%m-%d %H:%M' -- "$p" || true)
    printf '%s\t%s\n' "$p" "$last" >> "$DRIFT"
  fi
done < <(cd "$SITE_ROOT/site/_src/pages" && find . -name '*.html' | sed 's|^\./||' | sort)
if [ -s "$DRIFT" ]; then
  warn "Site files changed in the data repo" "$(wc -l < "$DRIFT" | tr -d ' ') owned file(s) differ in yatstudio/shenzhen-events; yatslist-site's copy was published instead: $(cut -f1 "$DRIFT" | paste -sd ' ' -)"
  sed 's/^/  drift: /' "$DRIFT"
else
  echo "overlay: no owned file differs in the data repo"
fi

# 6. checks: any failure stops the deploy and the site keeps the last good version
node tools/build_site.mjs --check
python3 tools/build_sz_details.py --check
python3 tools/build_policy.py --check
python3 tools/build_problems.py --check
python3 tools/build_agentic_access.py --check
python3 tools/build_status.py --check
node --check shell.js
node --check city.js
node --check search.js
node tools/check-shell.mjs
node tools/validate_events.mjs --quiet

# 7. promote /events/all.json -> /events.json (single unified Agent feed in the published site only)
node tools/promote_root_events.mjs

# 7a2. Normalize stale detail pages (expired HK/hackathon pages keep old shell/footer pins).
python3 "$SITE_ROOT/tools/normalize_detail_shell.py" .

# 7b. Microsoft Clarity on every published page (footer position, exactly once).
# Site-repo and detail pages already carry it; this covers data-repo pages
# (vps/, quant/, notes/, spaces/, ...) and future pages. Redirects are skipped.
python3 "$SITE_ROOT/tools/inject_clarity.py" .

# 7b2. Umami on every published page (same footer injection pattern).
python3 "$SITE_ROOT/tools/inject_umami.py" .

# 7b3. Google Analytics on every published page (same pattern; snippet itself
# delays gtag.js to idle/load and only fires on yatslist.com).
python3 "$SITE_ROOT/tools/inject_ga.py" .

# 7c. Brand attribution on every published page: section-appropriate source
# sentence (Shenzhen/Hong Kong/hackathons/topics), publisher JSON-LD, and
# llms.txt + index.json discovery links in <head> (Agent subscription entry).
python3 "$SITE_ROOT/tools/inject_brand.py" .

# 7d. Markdown detail pages for Agents (/e/<id>.md etc) + alternate links.
python3 "$SITE_ROOT/tools/build_md.py" --data-dir . --out .
python3 "$SITE_ROOT/tools/inject_md_alternate.py" .

# 8. Index the final published files, including the promoted feed and its RSS/calendar.
node tools/build_index.mjs
YATSLIST_BUILD_DIR="$BUILD" python3 "$SITE_ROOT/tests/contract/test_index.py"

python3 - <<'PY'
import json
from pathlib import Path

card_path = Path(".well-known/agent-card.json")
if not card_path.is_file():
    raise SystemExit("build: missing .well-known/agent-card.json")
card = json.loads(card_path.read_text(encoding="utf-8"))
for key in ("name", "description", "version", "provider", "supportedInterfaces", "capabilities",
            "defaultInputModes", "defaultOutputModes", "skills"):
    if key not in card:
        raise SystemExit(f"build: agent-card.json missing {key}")
ifaces = card["supportedInterfaces"]
if (not ifaces or ifaces[0].get("url") != "https://submit.yatslist.com/a2a"
        or ifaces[0].get("protocolBinding") != "JSONRPC"
        or ifaces[0].get("protocolVersion") != "1.0"):
    raise SystemExit("build: agent-card.json invalid supportedInterfaces")
if card["capabilities"] != {"streaming": False, "pushNotifications": False}:
    raise SystemExit("build: agent-card.json capabilities must disable streaming and pushNotifications")
if card["defaultInputModes"] != ["text/plain"] or card["defaultOutputModes"] != ["text/plain"]:
    raise SystemExit("build: agent-card.json default modes must be ['text/plain']")
if len(card["skills"]) < 4:
    raise SystemExit("build: agent-card.json requires at least 4 skills")
for s in card["skills"]:
    if not all(s.get(k) for k in ("id", "name", "description", "tags", "examples")):
        raise SystemExit(f"build: agent-card.json incomplete skill {s.get('id')!r}")
cfg = Path("_config.yml").read_text(encoding="utf-8")
if ".well-known" not in cfg:
    raise SystemExit("build: _config.yml must include .well-known for Jekyll")
print(f"agent-card: ok ({card['name']} v{card['version']}, {len(card['skills'])} skills)")
PY

node -e '
  const fs = require("fs"), path = require("path");
  let bad = 0, n = 0;
  (function walk(d) {
    for (const e of fs.readdirSync(d, { withFileTypes: true })) {
      const p = path.join(d, e.name);
      if (e.isDirectory()) { if (e.name !== "node_modules") walk(p); continue; }
      if (!e.name.endsWith(".json")) continue;
      n++;
      try { JSON.parse(fs.readFileSync(p, "utf8")); }
      catch (err) { bad++; console.log(`::error file=${p}::invalid JSON: ${err.message}`); }
    }
  })(".");
  console.log(`json: ${n} file(s) checked, ${bad} invalid`);
  process.exit(bad ? 1 : 0);'

# python bytecode written by the builders
find . -name '__pycache__' -type d -prune -exec rm -rf {} +
echo "build: ready in $BUILD (data $(git -C "$DATA" rev-parse --short HEAD))"

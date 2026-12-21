#!/usr/bin/env bash
# Data processing (was .github/workflows/stats.yml in yatstudio/shenzhen-events).
#
# Runs this repo's tools against the data checkout and commits the generated data back to the data repo.
# The tools find the repo root from their own location (tools/..) and build_stats.mjs reads git history,
# so they run inside the data checkout: site/ and tools/ are copied over it first (ours win), then put
# back to the data repo's committed versions before staging. Only $FILES (same list as stats.yml) is committed.
#
# Usage: ci/process.sh <data-checkout> [--push]
#   without --push the commit stays local (dry run)
set -euo pipefail

SITE_ROOT=$(cd "$(dirname "$0")/.." && pwd)
DATA=$(cd "$1" && pwd)
PUSH=${2:-}

FILES="stats.json events.json events-archive.json hkevents.json hkevents-archive.json redirects.json hkevents/e hackathons.json hackathons-archive.json hackathons/h hackathons/feed.xml hackathons/events.ics talks.json e events sitemap.xml hk sz all categories categories.json szevents/index.html hkevents/index.html topics/index.html policy.json policy/index.html problems.json problems/index.html agentic-access.json agentic-access/index.html status.json status/index.html notes"

LIST=$(mktemp)
trap 'rm -f "$LIST"' EXIT
{ (cd "$SITE_ROOT/site" && find . -type f | sed 's|^\./||')
  (cd "$SITE_ROOT/tools" && find . -type f -not -path '*/__pycache__/*' | sed 's|^\./|tools/|'); } > "$LIST"

overlay() {
  cp -R "$SITE_ROOT/site/." "$DATA/"
  mkdir -p "$DATA/tools"
  cp -R "$SITE_ROOT/tools/." "$DATA/tools/"
}

# every overlaid path back to the data repo's committed version (or removed if the data repo lacks it)
unoverlay() {
  local p
  while read -r p; do
    if git -C "$DATA" cat-file -e "HEAD:$p" 2>/dev/null; then
      git -C "$DATA" checkout -q HEAD -- "$p"
    else
      rm -f "$DATA/$p"
    fi
  done < "$LIST"
}

pipeline() {
  ( cd "$DATA"
    node tools/build_site.mjs
    python3 tools/build_policy.py
    python3 tools/build_problems.py
    python3 tools/build_agentic_access.py
    # Yat's Notes: Markdown full text, RSS, notes/llms.txt (was notes.yml in the data repo)
    python3 tools/build_notes.py
    node tools/normalize_city.mjs
    node tools/apply_hk_i18n.mjs
    # ja / ko and hi / ru fields from the committed translation caches (no API calls)
    node tools/apply_i18n.mjs --langs ja,ko
    node tools/apply_i18n.mjs --langs hi,ru
    node tools/archive_events.mjs
    python3 tools/build_hk_details.py
    python3 tools/build_hack_details.py
    # /e/<id>/ pages; before build_sitemap.py, which lists ids that have a page
    python3 tools/build_sz_details.py
    # orphan detail pages: recover data to archive, page stays online as ended archive page (user rule 2026-12-21)
    python3 tools/prune_orphans.py --apply
    python3 tools/build_sitemap.py
    node tools/build_slices.mjs
    node tools/build_views.mjs
    node tools/build_stats.mjs
    python3 tools/build_status.py
    node tools/validate_events.mjs --quiet
    node tools/check-shell.mjs --data
  )
}

cd "$DATA"
git config user.name "yatslist-stats[bot]"
git config user.email "41898282+github-actions[bot]@users.noreply.github.com"

for i in 1 2 3; do
  overlay
  pipeline
  unoverlay
  # data/events/<city_id>.json: per-city sources (city_id added by normalize_city); the folder may not exist yet
  # shellcheck disable=SC2086
  git add -A $FILES $(ls -d data/events 2>/dev/null)
  if git diff --cached --quiet; then
    echo "process: no data change"
    break
  fi
  git commit -q -m "stats: rebuild list counts, city_id, archive, city slices [skip ci]"
  if [ "$PUSH" != "--push" ]; then
    echo "process: committed locally, not pushed: $(git rev-parse --short HEAD)"
    break
  fi
  if git push -q origin HEAD:main; then
    echo "process: pushed $(git rev-parse --short HEAD) to the data repo"
    break
  fi
  if [ "$i" = 3 ]; then echo "::error::could not push the data commit after 3 tries"; exit 1; fi
  # main moved (e.g. the daily writer pushed): rebuild on top of it instead of rebasing generated files
  sleep 5
  git fetch -q origin main
  git reset -q --hard origin/main
done

# leave the checkout exactly at its committed state
git reset -q --hard HEAD
git clean -fdq
echo "process: data checkout at $(git rev-parse HEAD)"

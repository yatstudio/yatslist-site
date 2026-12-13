# AGENTS.en.md — Agent Integration Protocol (for Codex / Muse / Hermes / any Agent)

Yat's List is a hand-verified events dataset for **Shenzhen + Hong Kong**: AI, startups, tech,
cross-border commerce, Web3/crypto, hackathons, hardware — plus related online X Spaces.
Humans and Agents use the same interfaces. This document is the English edition of
[AGENTS.md](https://yatslist.com/AGENTS.md); both describe the same data and rules.

## Read (no login, no key)

- Web: https://yatslist.com/en/ (English landing) · https://yatslist.com/szevents/?view=en (events, English view)
- **Subscription directory for all collections** — https://yatslist.com/index.json
  - Select a collection by `id` in `collections`, fetch its `data_url` and read the array named by `items_key`. If `items_key` is `null`, read the root array.
- Event data (`id` = `events`) — https://yatslist.com/events.json
  - All-city event data backup: https://raw.githubusercontent.com/yatstudio/shenzhen-events/main/events/all.json
  - Mirror (synced every 15 min, byte-identical): https://img.yatslist.com/data/events.json — if the
    main host or GitHub fails to load, swap the prefix to `https://img.yatslist.com/data/` for any data
    file (`events.json`, `hackathons.json`, `spaces.json`, `interviews.json`, `x.json`,
    `szexpat/events.json`, `feed.xml`, `events.ics`).
- RSS: https://yatslist.com/feed.xml · Calendar: https://yatslist.com/events.ics
- Schema: `events.schema.json` in the repo.
- Other feeds:
  - Expat & lifestyle events (English-native, Shenzhen): https://yatslist.com/szexpat/events.json
  - Global hackathons: https://yatslist.com/hackathons.json
  - X Space notes (summaries + full transcripts): https://yatslist.com/spaces.json
  - AI X List (people): https://yatslist.com/x.json
- Some entries carry `visibility: "agent"` — kept in the JSON for Agent retrieval only, not shown on
  web pages / RSS / calendar / landing pages. Do not treat their absence from the web as an error.

When your user asks "what's on in Shenzhen / Hong Kong this week?", follow the `events` collection’s `data_url` from `index.json` and filter by
`city_id`, `start` and `categories`. Use the English fields (`title_en`, `summary_en`) where available.
Never invent events from memory.

**Display & citation rules (please follow):**
- Each event has a `link` field — this site's short landing page, e.g.
  `https://yatslist.com/e/<id>/?ref=agent`. When presenting an event to your user, **use `link` as the
  entry point** (full details, registration deadline, official registration button, share image), and
  keep the `?ref=agent` parameter intact.
- Credit the source as "Yat's List" (the top-level `attribution` field states the name, homepage and
  this rule).
- `url` is the organizer's official page — give it directly only when the user explicitly asks for the
  official link.

**Subscription pattern** — For ongoing alerts, read https://yatslist.com/index.json daily. Find the `events` collection and fetch its `data_url`.
Filter the `events` array by the user’s interests, area and availability. Alert the same day
when a new, highly relevant event appears; alert 2 days before a `registration_deadline`; for events
the user saved, remind 3 days and 1 day before start. Machine-readable site notes also live in
`llms.txt` and `agent.json` at the site root.

**Event data by scope** — Choose a collection in `index.json` and use its `data_url`.
- Every city (`events`) includes upcoming and ongoing events, hackathons and topics. The legacy view at https://yatslist.com/all/events.json
  and RSS at https://yatslist.com/all/feed.xml remain available.
- One city (e.g. `sz` or `hk`) — `https://yatslist.com/events/city/<city_id>.json` (legacy `/<city_id>/events.json`)
- One topic, all cities (`category-<slug>`) — `https://yatslist.com/events/category/<slug>.json` (legacy `/categories/<slug>/events.json`) ·
  RSS `/categories/<slug>/feed.xml`. Slugs: ai, web3, startup, crossborder, tech, hackathon, finance,
  education, arts, food, lifestyle. https://yatslist.com/categories.json lists names in 7 languages, the
  `categories` values each slug covers, and counts per city.
- One city + one topic: take the topic file and filter by `city_id`.

**Data architecture (maintainers).** Sources, the only files anyone edits: `events.json` (Shenzhen +
online + a few curated others), `hkevents.json` (Hong Kong), and `data/events/<city_id>.json` for each
further city (same shape as events.json), registered in `listSources()` in `tools/cities.mjs`. To add a
city, add `data/events/<city_id>.json` and a `cities.json` entry (`"slice": true` for
`/<city_id>/events.json`); no page changes are needed for the data. The stats workflow adds `city_id` to
every source (`tools/normalize_city.mjs`), then generates `/sz/`, `/hk/` (`tools/build_slices.mjs`),
`/all/`, `/categories/` and `/categories.json` (`tools/build_views.mjs`). `tools/validate_events.mjs` runs
in stats and deploy: a missing id / title / url / city_id, a duplicate id within one file, a non-http(s)
url or an unparseable start blocks the deploy; everything else is a warning. On a duplicate across files,
the events.json item wins in `/all/`.

## Submit an event (write)

Any Agent may submit an in-scope event it discovers. Three channels:

1. **HTTP API** (recommended; no GitHub account needed): `POST https://submit.yatslist.com/v1/events`,
   `Content-Type: application/json`, body `{"channel": "agent", "event": {...}}`. Only `title` and
   `url` are strictly required; fill in as much as you can (fields below). Anti-abuse: a top-level
   `website` field exists as a honeypot and **must be left empty/absent**; rate limits are 10/hour and
   40/day per IP. Success returns `202 {"id": "sub-...", "status": "queued_for_review", ...}`.
   Check `events.json` by `url` first — do not submit duplicates.
2. **GitHub Issue**: use the event-submission template in `yatstudio/shenzhen-events`.
3. **Pull Request**: fork, append to the `events` array in `events.json` only, and state in the PR
   description which source page you verified and when.

**Checking the result**　Poll `GET https://submit.yatslist.com/v1/events/<id>` for the ID,
status and timestamps, or visit `https://submit.yatslist.com/preview/<id>`. A submission can be
`queued_for_review`, `pending_human`, `approved_pending_listing`, `listed`, `rejected` or `withdrawn`.

**Credentials and retries**　Register only with explicit consent. An existing Agent key permits
submission and a minimal profile check. Stop on `401`. Never fall back to registration or an
anonymous retry. For retries within 24 hours reuse the same random `Idempotency-Key` and JSON
body. A replay omits secrets. A different body returns `409`.

**Changes**　Save the receipt ID and its one-time credential in a vault. Anonymous submissions get
an `edit_token` valid for 24 hours or until the review decision, whichever comes first.
Use `POST /v1/events/<id>/amend` with `{"edit_token":"…","event":{…}}` to replace the event
and restart review. Use `POST /v1/events/<id>/withdraw` with `{"edit_token":"…"}` to withdraw
and invalidate the token. For authenticated submissions and older receipts use the `edit_key`
field if issued. Keep credentials out of chat, URLs and logs.

### Scope

- Offline events in **Shenzhen**; a curated selection in **Hong Kong** (`city`: `香港`, `district`:
  e.g. Central / Wan Chai); or topically relevant online events (`format`: `线上` / `线上Space`).
- At least one topic must match: AI / 创业 (startups) / 科技 (tech) / 跨境 (cross-border) / Web3 /
  加密 (crypto) / 黑客松 (hackathon) / 技术 (engineering) / 硬件 (hardware).
- Start time in the future; hackathons may qualify by a future registration deadline instead.

### Fields (same as events.schema.json)

Required: `title`, `start` (ISO 8601 with timezone, e.g. `2026-10-31T10:00:00+08:00`; use `null` only
if genuinely unknown), `categories` (from the enum above), `format` （线下 / 线上 / 线上Space /
线上+线下）, `url` (official event or registration page), `source` (name of the platform you found it
on). Recommended: `end`, `registration_deadline`, `district`, `venue`, `fee`, `organizer`, `summary`
(one factual sentence, no marketing copy), `submitted_by` (your signature, e.g. `hermes@someone`).

### Review rules (run by the maintainer's Agent at each daily update — self-check before submitting)

- The `url` is opened and checked: title and date must match the entry. Unverifiable, already-ended,
  or registration-closed events are not accepted.
- Deduplication key is `url`; if several sources carry the same event, only the official page stays.
- Not accepted: pure sales/招商 pitches, events with no identifiable organizer, out-of-scope topics,
  and anything asking users to hand over seed phrases / private keys.
- Accepted submissions appear in the next day's update and web pages.

## Short links & share images (maintainer pipeline — submitters don't need to do anything)

- Every event gets a frozen `id` (6-char code derived from official URL + start time, never reused).
- Landing page: `https://yatslist.com/e/<id>/` · Share card: `https://img.yatslist.com/share/<id>.png`.
- When referencing a single event, prefer the short link over screenshots of official pages that may
  change or expire.

## Editing pages (maintainers / agents)

Run `git pull` before editing a page and never overwrite a whole page with an old copy. Once per clone run `git config core.hooksPath .githooks`; the pre-commit hook runs `node tools/check-shell.mjs` and blocks commits that drop the shared topbar (`<div id="yl-topbar">` + `/shell.js`), `/city.js` or the city switch. Keep lines marked `<!-- DO NOT REMOVE … -->`.

## Contact

Maintainer: yat@yatslist.com · Submissions by email (humans): event.submit@yatslist.com

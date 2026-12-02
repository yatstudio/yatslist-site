# yatslist-site

Site code for https://yatslist.com. The data lives in [yatstudio/shenzhen-events](https://github.com/yatstudio/shenzhen-events), which the maintainer agent (Muse) writes to.

## Layout

- `site/` — files we own, copied over the data checkout at the same paths at build time (ours win): shared scripts and styles, the home / talks / hackathons pages, `_src/pages/` templates (szevents, hkevents, topics), `llms.txt`, `AGENTS.md`, schemas, `cities.json`, `_config.yml`.
- `tools/` — builders and checks. They resolve the repo root as `tools/..`, so they always run inside an assembled tree, never from here.
- `ci/process.sh` — data processing (was `stats.yml` in the data repo): runs the tools inside the data checkout and pushes the same generated files as before back to the data repo with `[skip ci]`.
- `ci/build.sh` — copies the data checkout to `build/`, overlays `site/` and `tools/`, appends `llms.extra.md` / `AGENTS.extra.md` from the data repo, rebuilds templates and `/e/<id>/` pages, runs the checks, and warns about every owned file whose data-repo copy differs from ours.
- `.github/workflows/deploy.yml` — process → build → Jekyll → Pages. Runs on push, on manual dispatch, and every 10 minutes; a scheduled run stops early unless the data repo's `main` moved, this repo changed, or the Shanghai date changed since the last successful deploy (stored as an Actions cache key).

The data repo is checked out with the deploy key in secret `DATA_DEPLOY_KEY` (write access to shenzhen-events only).

## Data the data repo controls

- Everything not in `site/` or `tools/`: list data, feeds, and list pages such as `quant/`, `vps/`, `nomadlist/`, `szu.json`.
- `topics.json` — the topics list; `tools/build_site.mjs` inlines it into `/topics/`.
- `llms.extra.md`, `AGENTS.extra.md` — appended to `/llms.txt` and `/AGENTS.md`.

## Local build

```
git clone https://github.com/yatstudio/shenzhen-events data-repo
bash ci/process.sh data-repo          # optional; commits locally, does not push without --push
bash ci/build.sh data-repo build      # assembled site in ./build, ready for Jekyll
```

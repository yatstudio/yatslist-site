# Changes

## 2026-12-14 · Homepage promo expiry

`site/stats.js` hides dated promos after their end date in Shanghai, even when `/stats.json` is unavailable. It hides the promo strip when all its children are hidden and keeps November 28, 2026 as the default end date for legacy CHTF banners.

The Shenzhen and Hong Kong templates mark the global hackathon list as `data-end="evergreen"`, document the date requirement for temporary promos and load `stats.js?v=20261214a`.

All 44 Python contract tests and four LinkeDOM tests in `tests/contract/promo_expiry.cjs` passed. `node --check site/stats.js` and `git diff --check` passed.

## 2026-12-14 · Remaining subscription pages

Subscription commands and agent prompts start at `https://yatslist.com/index.json`. Prompts tell agents to find the page's `id` in `collections` and read the data at its `data_url`.

- `site/hackathons/index.html` and `site/talks/index.html` update the command, clipboard actions and generic, Doubao, WorkBuddy and Codex prompts in seven languages. The same Talks changes apply to `site/talks/{tw,en,ja,ko,hi,ru}/index.html`, including static prompts, metadata, tours and the endpoint list. The directory comes first, followed by labeled data links for talks, spaces and interviews.
- `site/szu/index.html`, `site/yangmao/index.html` and `site/makerfaire/index.html` use the directory for subscriptions. Maker Faire copies the collection lookup with its command.
- `site/chtf/index.html` and `site/tglist/index.html` update the fetch command, full prompt, both copyable examples and footer instructions in Simplified Chinese, Traditional Chinese and English.
- `site/en/index.html` specifies the `events` lookup and labels the data rows. `site/_src/pages/hkevents/index.html` puts the directory before Hong Kong data in the agent box. `site/llms.txt` updates guidance for Hackathons, Shenzhen University and Deals.
- `tools/build_notes.py` generates directory-based subscription instructions for `/notes/llms.txt`. `tools/apply_i18n*.mjs` writes translations to data files. The site build overlays the static pages and regenerates Hong Kong from its template. All edited browser code is inline, so the existing external asset versions still apply.

### Pages supplied by the data repository

In the local `yatstudio/shenzhen-events` snapshot `93c4ef05`, `/vps/` and `/notes/` still display and copy dataset URLs. `/remote/` and `/flashnews/` tell agents to poll individual files. `/nomadlist/` describes a separate lightweight index, city files and change feed. These HTML sources live in the data repository. The existing `ci/build.sh` step handles `/mushenzhen/` during assembly. Other data-owned pages include `/xlist/`, `/quant/`, `/bbw/` and `/altruists/`.

### Local verification

All 44 contract tests and four assembled index checks passed using the processed snapshot. The build found 37 collections, 1,957 valid JSON files and the same 156 event-data warnings as the previous build. Simulated clipboard and DOM checks covered 309 prompt cases, including language switching and the short examples. Compared 38 JavaScript fetch calls with `HEAD` and verified the data paths. Regenerated the Notes guide and checked the subscription entries with `grep`.

## 2026-12-14 · Subscription directory

The primary subscription address is `https://yatslist.com/index.json`. Daily prompts open the directory, find a collection by `id` and follow its `data_url` before filtering events.

### Files changed

- `site/_src/pages/szevents/index.html` and `site/_src/pages/hkevents/index.html` update subscription commands, clipboard actions, metadata, footer links, endpoint cards and generic, Doubao, WorkBuddy and Codex prompts across all seven UI languages. Shenzhen uses `events` for multi-city filtering. Hong Kong uses `hk` for its city list.
- `site/en/index.html` puts the directory first in the sample prompt and endpoint table. `site/chtf/index.html` adds the directory to the page description and the Simplified Chinese, Traditional Chinese and English data links.
- `site/AGENTS.md`, `site/AGENTS.en.md`, `site/README.md`, `site/README.en.md` and `site/llms.txt` describe directory discovery and daily reminders.
- `site/agent.json`, `site/cities.json` and `site/events.schema.json` identify the subscription directory and explain which links return event records. `tools/build_views.mjs` labels the generated all-city data as the `events` collection.
- `tools/build_sz_details.py` and `tools/build_share.py` update event detail commands, copy values and the share-card subscription label. Share generator version 5 refreshes cached cards on its next run.
- `ci/build.sh` updates the muShenzhen command, copy action and three language strings in the assembled site. The page comes from the data checkout.
- `CHANGES.md` records the audit and verification.

### Retained data paths

- `events.json` serves event records for dataset links, CHTF title searches, legacy API fields, source files and submission workflows. `hkevents.json`, city and category slices, RSS, calendars, archives and changelogs keep their data URLs.
- The homepage and `/hk/` redirect to the city pages. The seven Talks pages use `/szexpat/events.json` for a count and `talks.json` for the Talks collection. All page fetch paths are preserved.
- All changed browser scripts are inline, so the existing JavaScript and CSS `?v=` values still apply.

### Local verification

- All 44 contract tests passed. The assembled build used a temporary processed tree from data snapshot `93c4ef05`. All four index checks passed with 37 collections and 1,957 valid JSON files. Event validation reported the same 156 warnings as the preceding build.
- DOM checks with a simulated clipboard covered all 56 city prompt variants, command and endpoint copies, generic cards, footer links and the muShenzhen command. Compared 1,343 generated detail pages and 7,912 subscription copy values with the previous build. `build_sz_details.py --check` passed with the Shenzhen source data before the build promotes the all-city feed to `/events.json`.
- Generated sample share HTML and verified the card label and URL with simulated drawing calls. Rendering a PNG requires the share worker's image libraries and fonts.
- `bash -n ci/build.sh`, `node --check tools/build_views.mjs` and `git diff --check` passed.

## 2026-12-12 · Round 9 投稿 P0

### 存量凭证清点

**生产清点未完成，暂缓停钥和上线。** 本地只有 `intake_prod.py` 代码快照，未提供生产 `agents.jsonl` 或经核验的签发记录。下表的“待查”不能当作零。本次未改生产数据，实际停用 0 把。操作员须先把生产汇总数填入本表，复核逐条依据并备份，再分批处理。不要把逐条清单、账号、密钥或摘要提交到仓库。

| 数据范围 | 总数 | 确认静默误发，拟停用 | 确认显式注册，保留投稿 | 来源未知，待核 | 已停用 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 生产 | 待查 | 待查 | 待查 | 待查 | 待查 |
| 本地可用的真实存量记录 | 0 | 0 | 0 | 0 | 0 |
| 用生产代码生成的隔离样本，无签发证据 | 3 | 0 | 0 | 3 | 0 |
| 同一批样本，核实两条签发路径后 | 3 | 1 | 1 | 1 | 0 |

旧代码没有记录签发来源。用旧代码在临时目录提交一条网页活动并显式注册两次，只为其中一次注册和网页误发提供来源证明。两次只读清点前后文件逐字节一致。名称、邮箱、投稿次数或自报渠道均不能证明签发来源。

### 操作员复核

1. 确认服务只有一个写进程，清点外部审核脚本，备份凭证、四个队列和审核记录。只在私有目录处理一致快照。按签发审计记录核实 ID，将已确认的 ID 映射为 `auto` 或 `explicit`，保存成私有 JSON 对象 `verified.json`，其余留空。无证据时省略 `--evidence`。工具也识别注册表已有的 `source`。
2. 用 `umask 077` 和 `python3 tools/classify_intake_keys.py "$PRIVATE/agents.jsonl" --evidence "$PRIVATE/verified.json" > "$PRIVATE/report.json"` 生成只读报告。检查总数、分组和拟停用 ID。文件缺失、证据冲突、哈希或 ID 重复均中止。先补齐本表生产行并取得操作员确认。
3. 复核通过后，可在上述命令中去掉输出重定向并追加 `--reviewed "$PRIVATE/report.json" --stage "$PRIVATE/agents.staged.jsonl"`。工具校验快照和分组是否仍与报告一致，仅新建权限为 `0600` 的候选文件。不会覆盖原文件。停写后如有变化，重新清点。核对摘要、归属和稿件数未变，按批验证后由操作员切换。已撤销记录保持停用，禁止用备份覆盖撤销。
4. 先切 intake，再切网页脚本 `v=8`。检查 nginx 覆盖 `X-Real-IP`，透传 `Origin`、`X-Form-Ticket`、`Idempotency-Key` 和鉴权头。代理日志只记路径、状态等必要信息，排除查询串、请求体、凭证头和响应体。另库 MCP 维持 `YATSLIST_READ_ONLY=1`，暂停分发旧 Skill 包，避免无钥自动调用注册。该仓库不控制外部 MCP、旧包分发或数据仓库追加的说明。
5. 旧网页过渡期仍支持无钥 `/v1/{events,jobs,hackathons,xlist}`，校验浏览器提供的来源，允许无 Origin 的旧客户端，共用匿名限额。旧网页无法展示新凭证，应及时刷新缓存。确认旧表单退场后设置 `INTAKE_REQUIRE_TICKET=1`。回滚可用 `INTAKE_DISABLE_ANONYMOUS=1` 暂停匿名收稿，网页可改用邮件，保留已发单稿凭证和旧钥限制。禁止恢复自动注册版本。

### 接口变化

- 仅明确请求 `POST /v1/agents` 才签发长期凭证。活动、专题、比赛、岗位和 X 名录匿名提交都不创建身份。新网页向 `/v1/web/<集合>/ticket` 发 POST，再把十分钟单次票据放在 `X-Form-Ticket` 中提交到 `/v1/web/<集合>`。票据绑定来源、IP 和集合，蜜罐保持启用。网页不写浏览器存储。
- 匿名可改撤的稿件只在首次 `202` 返回 `edit_token`，随机 32 字节，服务端保存含稿件类型前缀及编号的摘要。24 小时、审核结案、撤回三者最早发生时失效。改稿重新审核。X 名录保持无改撤流程。有钥投稿和旧稿继续按单稿 `edit_key` 校验。
- 有效 Agent 凭证仅允许投稿和最小自查。保留 Bearer 和 `X-Agent-Key`，错误或冲突返回 `401`。禁止批量历史和凭 Agent 密钥改撤或增发。来源未知按 `pending_review` 处理，跨集合每滚动 24 小时限 1 篇新稿，重启保留。原稿和审计关联保留。
- 状态 JSON 仅含 `id`、`status`、`received_at`、`amended_at`。预览保留经过筛选的标题、编号和状态，隐藏投稿正文、联系信息、链接与审核意见。回执禁缓存，应用不记录请求、异常正文或密钥。
- `Idempotency-Key` 在同一入口、集合及 Agent 或匿名 IP 内有效 24 小时。票据及重试摘要与稿件同条持久化。相同 JSON 重试返回原编号且不补发凭证，异文 `409`。匿名投稿与取票分别每 IP 10 次/小时、40 次/天，重试计请求次数。内存限流和未使用票据随重启清空。

### 本地验证

- `python3 -m unittest discover -s tests/contract` 通过 26 项。覆盖五类匿名投稿零建号、公开字段、显式旧钥、停用与待核配额、单稿越权与失效、冲突头、日志脱敏、五路并发、重启重试、故障回退及旧稿兼容。
- `node tests/contract/anonymous_browser.cjs --dom` 使用本机缓存的 `linkedom@0.18.15`，执行真实表单脚本，内存转发到 Python Handler，强制票据。活动、专题、黑客松、X 名录共入队 4 条，新增身份 0，持久化明文凭证 0。岗位由接口测试覆盖。
- Chrome 受沙箱限制，提权请求失败，未完成真实浏览器验证。具备 Playwright 和 Chrome 时运行 `node tests/contract/anonymous_browser.cjs`，用独立空浏览器上下文验证本地存储、会话存储和 Cookie。该测试拦截所有外部请求。
- `node --check` 检查网页脚本及浏览器测试，`python3 -m json.tool` 检查 `site/agent.json`，`git diff --check` 通过。未推送、未部署。

## 2026-12-12

- Restored Hackathons in the shared header and Shenzhen and Hong Kong page footers.
- Removed the Shenzhen cross link and set both city homepage promo strips to Hackathons and Maker Faire.
- Kept the Maker Faire exhibitor count pipeline and localized its promo card labels.
- Kept Maker Faire in the English homepage count cards and restored Hackathons in its navigation.

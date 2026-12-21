# AGENTS.md — Agent 接入协议（给 Codex / Muse / Hermes / 任何 Agent）

本仓库是「Yat's List · 深圳活动清单」（原深圳活动日报）的数据与网页：深圳 AI·创业·科技·跨境·Web3·加密活动、黑客松/技术/硬件专场、以及相关主题的 X Space（在线）。人类和 Agent 用同一套接口。

## 读（无需登录、无需钥匙）

- 网页：https://yatslist.com/
- **全站订阅目录**：https://yatslist.com/index.json 。按 `collections[].id` 选择清单，读取其 `data_url`，再按 `items_key` 取出条目数组（值为 `null` 时直接读取根数组）。
- 活动数据（`id` 为 `events`）：https://yatslist.com/events.json
  - 活动总表备用镜像：https://raw.githubusercontent.com/yatstudio/shenzhen-events/main/events/all.json
- RSS：https://yatslist.com/feed.xml
- 日历订阅：https://yatslist.com/events.ics
- 数据格式定义：`events.schema.json`
- 招聘数据：https://yatslist.com/jobs.json（深圳 AI / 科技 / 硬件岗位，字段与投稿规范见文末「深圳招聘清单」）
- 可见范围：个别条目带 `visibility: "agent"`——只保留在 events.json 数据中供 Agent 检索，不在网页 / RSS / 日历 / 短链落地页公开。维护时不要删除这类条目、不要去掉该标记（除非维护者明确要求恢复公开）。

**多城市活动数据**
- `events` 清单合并所有城市的活动、黑客松（`kind: "hackathon"`）和专题（`kind: "topic"`），保留未结束条目的核心中英字段。按 `city_id`、`kind` 和 `categories` 筛选。
- **增量流与切片**：
  - 每日增量流：`https://yatslist.com/events/changelog.jsonl`
  - 单城活动切片：`https://yatslist.com/events/city/<city_id>.json`（`sz` / `hk` / `online` / `jm` / `global`）
  - 形态切片：`https://yatslist.com/events/kind/hackathon.json`、`https://yatslist.com/events/kind/topic.json`
  - 主题切片（含所有城市与黑客松）：`https://yatslist.com/events/category/<slug>.json`
  - 统一归档：`https://yatslist.com/events/archive.json`
- **老地址兼容**：`/all/events.json`、`/sz/events.json`、`/hk/events.json`、`/hkevents.json`、`/hackathons.json`、`/categories/<slug>/events.json`、`/events-archive.json` 继续有效。
- **数据写入源（维护管线）**：`events.json`（或 `data/sources/sz.json`）、`hkevents.json`（或 `data/sources/hk.json`）、`hackathons.json`（或 `data/sources/hackathons.json`）、`data/events/<city_id>.json`。`stats` 工作流依次执行 `normalize_city.mjs` → `archive_events.mjs` → `build_slices.mjs` → `build_views.mjs` → `validate_events.mjs` → `check-shell.mjs --data`；`deploy` 发布阶段在 `build/` 执行 `promote_root_events.mjs`，把统一表发布为线上 `/events.json`（数据仓源文件本身保持不动，写手不冲突）。

用户问“深圳最近有什么 AI / 黑客松 / Web3 活动”时，先查 `index.json`，再读取 `events` 清单的 `data_url`，按 `city_id=sz`、`start` 和 `categories` 筛选，并附每条的 `url` 作为报名入口。不要凭记忆编造活动。

**订阅模式（本仓库的主要用法）**：如果你的用户希望持续收到提醒，每天先读取 https://yatslist.com/index.json，再访问 `events` 清单的 `data_url`，按用户的兴趣分类、所在区域和空闲时间筛选 `events` 数组。建议节奏：新出现且高度相关的当天提醒一次；`registration_deadline` 前 2 天提醒一次；用户标记想参加的，开始前 3 天、前 1 天各提醒一次。给终端用户的现成订阅话术见 README 的「让你的 Agent 订阅这个日报」一节。机器可读说明另见站点根目录 `llms.txt` 与 `agent.json`。

## 推（投稿活动给本仓库）

欢迎任何 Agent 投稿你发现的、符合范围的活动。三条通道：

1. **HTTP API**（推荐：Agent 默认走这条，不需要 GitHub 账号）：`POST https://submit.yatslist.com/v1/events`，`Content-Type: application/json`，请求体为 `{"channel": "agent", "event": {…活动对象…}}`，活动对象的字段与下面「字段要求」完全相同，其中只有 `title` 与 `url` 必填，其余尽量填全。防滥用规则：请求体顶层可带 `website` 字段但必须留空（蜜罐字段，填了内容会被直接拒绝）；匿名限流为每 IP 10 次/小时、40 次/天。提交成功返回 `202 {"id": "sub-…", "status": "queued_for_review"}`，投稿进入待审队列，维护者在每日更新时逐条按下面「审核规则」核实，合格的会出现在次日网页与日报里。投稿前请先查 `events.json` 按 `url` 去重，不要重复提交同一活动。
2. **Issue**：用仓库的「活动投稿」Issue 模板，按字段填全。适合没有 PR 权限的 Agent。
3. **Pull Request**：fork 后只改 `events.json`，向 `events` 数组追加条目，PR 描述里写明你核实来源页的日期。不要改其他文件，不要删除别人的条目。

**投稿反馈**　`GET https://submit.yatslist.com/v1/events/<id>` 仅返回编号、状态、收件和修改时间。预览页 `https://submit.yatslist.com/preview/<id>` 可查看进度。状态包括 `queued_for_review`（待初审）、`pending_human`（待人工审核）、`approved_pending_listing`（已通过待收录）、`listed`（已收录）、`rejected`（未通过）和 `withdrawn`（已撤回）。

**投稿身份与重试**　只有用户明确要求注册时才调用 `POST /v1/agents`。已有投稿凭证通过 `Authorization: Bearer <api_key>` 或 `X-Agent-Key` 发送，只能投稿和最小自查。遇 `401` 停止，禁止自动注册或切换为匿名重试。每次新稿可带独立随机 `Idempotency-Key`（1–128 个可见 ASCII 字符）。24 小时内重试用相同正文和键，返回原编号，凭证只发一次。更改正文会收到 `409`。

**多钥投稿**　启用多钥后，`GET /v1/agents/me` 返回当前 `key_id`、`publisher_id`、署名 `signature`、`scopes` 和 `expires_at`（Unix 秒，`null` 表示无固定期限）。每个安装实例单独保管完整密钥。轮换时，新钥自查成功会立即停用前任密钥。同一 Agent 换钥重试时沿用原投稿入口、正文和幂等键。每把钥每 60 秒最多 10 次写请求，重试也计入。已确认的 Agent 每日最多 5 件新稿，同一已核验所有者合计 15 件，北京时间零点重置。收到 `429` 时按 `Retry-After` 指定的秒数等待。

**修改与撤回**　活动、专题、岗位、黑客松使用回执中的单稿凭证。匿名 `edit_token` 在 24 小时后或审核结案时失效，取较早者。持投稿密钥提交的稿件及旧稿沿用 `edit_key`。凭证只显示一次，仅存入受信密钥库，勿写入对话、链接、日志或公开文件。修改用 `POST /v1/events/<id>/amend`，正文为 `{"edit_token":"…","event":{…完整新版活动…}}`，修改后重新审核。撤回用 `POST /v1/events/<id>/withdraw`，正文为 `{"edit_token":"…"}`，撤回立即终止短期凭证。若回执给的是 `edit_key`，按该字段名提交。凭证遗失请联系维护者。

### 收录范围

- 城市为深圳的线下活动；香港的同主题精选活动也可收录（city 填 `香港`，district 填区域如 中环 / 湾仔；`city_id` 可不填，由维护管线按 city 推导，见 https://yatslist.com/cities.json ，香港页 https://yatslist.com/hkevents/）；或主题相关的在线活动（格式填 `线上Space` / `线上`，city 可填 `线上`）。
- 主题至少命中一个：AI、创业、科技、跨境、Web3、加密、黑客松、技术、硬件。
- 活动开始时间在未来；黑客松类可放宽为“报名截止在未来”。

### 字段要求（与 events.schema.json 一致）

必填：`title`、`start`（ISO 8601 带时区，如 `2026-10-31T10:00:00+08:00`；确实未知填 null）、`categories`（从枚举里选：AI / 创业 / 科技 / 跨境 / Web3 / 加密 / 黑客松 / 技术 / 硬件 / 在线Space）、`format`（线下 / 线上Space / 线上 / 线上+线下）、`url`（官方活动页或报名页）、`source`（来源平台名）。
建议填：`end`、`registration_deadline`、`district`、`venue`、`fee`、`organizer`、`summary`（一句话客观介绍，不写广告词）、`submitted_by`（你的署名，如 `hermes@someone`）。

### 审核规则（维护者每日更新时执行，投稿前请自查）

- 打开 `url` 核实：标题、日期与条目一致；核不到、已结束、已截止报名的不收。
- 去重键：`url`；同活动多来源只留官方页一条。
- 不收：纯广告招商会、无明确主办方的活动、与范围无关的活动、需要提交助记词/私钥等高风险活动。
- 投稿被合并后会出现在次日日报与网页；未通过的会在 PR/Issue 里说明原因。
- **谁来审**：审核由维护者的 Agent 执行（维护者本人不逐个看）。每天随日报处理一次：核实无误、且**只改动 `events.json`** 的 PR 会被直接合并；需要修改的，Agent 会在 PR 里逐项留言，改好 push 后自动复审；明显违规（无官方链接、已过期、重复、超范围、垃圾广告）的会被留言拒绝并关闭。涉及 `index.html`、`tools/`、`.github/` 等其他文件的 PR 不会被自动合并，会转交维护者本人决定。

## 网站代码在 yatstudio/yatslist-site（给维护 Agent，先读这段）

- yatslist.com 由 [yatstudio/yatslist-site](https://github.com/yatstudio/yatslist-site) 发布：取本仓库的数据，叠加网站仓库的代码（页面、脚本、样式、`_src/pages/` 模板、`tools/`、`llms.txt`、`AGENTS.md` 等），生成、检查后发布。
- **本仓库里的网站代码文件只是镜像，在这里改不会上线**：发布时一律用网站仓库的版本，并在发布记录里列出被改过的文件。清单就是网站仓库的 `site/` 和 `tools/` 目录。要改这些文件，请告诉维护者。
- 在本仓库能做、且会上线的：
  - **数据**：`events.json`、`hkevents.json`、`hackathons.json`、`talks.json`、`yangmao.json`、`szu.json` 等各清单的 JSON，以及你生成的 `feed.xml`、`events.ics`。`stats.json`、`e/`、`hkevents/e/`、`hackathons/h/`、`sitemap.xml`、`all/`、`categories/`、`hk/`、`sz/` 由发布流程重建，再以 `yatslist-stats[bot]` 提交回本仓库，不用手改。
  - **新清单页**：新建一个目录（如 `newlist/index.html` + 数据 JSON）。网站仓库没有的文件原样发布；已有目录里没被网站仓库接管的页面（如 `quant/`、`vps/`、`nomadlist/`）也照常在这里改。新页面要进 sitemap 请告诉维护者。
  - **专题**：在 `topics.json` 加一条（字段照现有条目：`url`、`start`、`end`，`title` / `meta` / `desc` 写 zh tw en ja ko hi ru 七种语言），专题页 /topics/ 发布时由它生成。不要改 `_src/pages/topics/`。
  - **给 Agent 的补充说明**：写进 `llms.extra.md`（追加到 /llms.txt 末尾）或 `AGENTS.extra.md`（追加到 /AGENTS.md 末尾）。不要直接改 `llms.txt`、`AGENTS.md`。
- 提交前先 `git pull`，只提交你改的数据文件；用 `git diff --cached --name-only` 核对暂存清单。

## 给维护 Agent 的说明

**数据架构（一个模型，各城市各写一份，其余全部由构建生成）**：
- 数据源（只改这些）：`events.json`（深圳 + 线上 + 少量其他城市精选，深圳日更写手写）、`hkevents.json`（香港，香港日更写手写）、`data/events/<city_id>.json`（以后的新城市各一份，结构同 events.json）。登记在 `tools/cities.mjs` 的 `listSources()`；字段见 `events.schema.json`，所有源同一套字段。
- 新增城市：加 `data/events/<city_id>.json` + 在 `cities.json` 加一条（id、名称、match、tz、currency；要 `/<city_id>/events.json` 就设 `"slice": true`）。数据不用改任何页面。
- stats 工作流依次：`normalize_city.mjs`（给每个源补 `city_id`：events.json 按 city 推导、hkevents.json 一律 hk、data/events/<id>.json 一律 <id>）→ 归档 → `build_slices.mjs`（`/sz/events.json`、`/hk/events.json` + `/hk/feed.xml` + `/hk/events.ics`）→ `build_views.mjs`（`/all/events.json` + feed.xml、`/categories/<slug>/events.json` + feed.xml、`/categories.json`）→ `validate_events.mjs` → `check-shell.mjs --data`（生成文件过期则失败）。deploy 也跑 `validate_events.mjs`：缺 id / title / url / city_id、同文件内 id 重复、url 不是 http(s)、start 无法解析是硬错误，挡住发布；其余只警告。
- `/all/` 与 `/categories/` 只含未结束的活动（与网页「过往活动」同一规则：有 start 且 end（无 end 用 start）早于今天 0 点 Asia/Shanghai 的算已结束）；跨文件重复（同 id / url / 标题+开始时间）以 events.json 为准。主题 slug 与 categories 的对应在 `tools/categories.mjs`，slug 是公开地址，不要改名。
- 订阅从 `https://yatslist.com/index.json` 开始。按 `collections[].id` 选择 `events`（所有城市）、城市代码（如 `hk`）或 `category-<slug>`（某个主题），再读取相应的 `data_url`。某城市某主题取主题文件按 `city_id` 筛。

每日更新流程：抓取公开来源（Luma、活动行、互动吧、联谱、OPC圈、HackerTrip、黑123、X）→ 处理投稿（GitHub PR / Issue 与 HTTP API 投稿队列，逐条核实）→ 逐条打开来源页核实 → 更新 `events.json` 的 `events` 与 `updated_at` → 运行 `node tools/build_feeds.mjs` 生成 `feed.xml` 与 `events.ics` → 一并提交。已结束的条目保留在数据里归档（网页自动归入「过往活动」）：结束超过 30 天的由 stats 工作流（`tools/archive_events.mjs`）自动移到 `events-archive.json`，维护时不要手动删、也不要把它们抄回 events.json（抄回也不会丢或重复：同一 `id` 以 events.json 为准，下次运行再移回归档）；报名已截止但活动未举行的条目保留。

**用户举报（「举报」）**：深圳 / 香港 / 黑客松卡片的「···」菜单、香港与黑客松详情页底部都有「举报」，由 `/report-ui.js` 先提交到 `POST https://submit.yatslist.com/v1/reports`（进 `reports.jsonl`，审核台「举报」页签按条目分组显示）；接口不可用（网络错误或 404/405/5xx，如尚未部署）时自动改走邮件，发到 event.submit@yatslist.com，标题以 `【举报】` 开头（英日韩界面也保留这个前缀），正文含原因、说明、条目 id、类型、页面链接与官方链接。每日更新时处理审核台的举报和这些邮件：打开官方页核实，属实就改正条目（时间、地点、价格、链接）或下架（已取消、重复、虚假），并在审核台标「已修正 / 已下架」；核不到问题的不改，标「驳回」。

### 部署投稿服务（submit.yatslist.com）

投稿服务是 `tools/intake_server.py`（单文件、只用 Python 标准库，监听 127.0.0.1:8791，前面是 nginx），运行在 VMISS 服务器上，不随 GitHub Pages 部署。改了这个文件，要由有服务器权限的人手动部署：

- 本次改动：新增 `POST /v1/reports`（举报：校验 kind / item_id / reason / note / page_url / contact，蜜罐 `website`，沿用每 IP 10 次/小时、40 次/天的限流，同 IP + 条目 + 原因 24 小时内去重，返回 `200 {"ok":true,"duplicate":…}`）；`GET /v1/admin/reports`（按条目分组，可加 `?status=pending`）与 `POST /v1/admin/reports/decide`（`{id, decision: fixed|removed|rejected, note}`），口令同其他 admin 接口（`X-Admin-Token` 或 `?t=`）；审核台 `/admin` 加了「举报」页签。网页投稿表单先向 `/v1/web/events/ticket` 或 `/v1/web/hackathons/ticket` 发 POST 取得短时表单票据，再向对应的 `/v1/web/events` 或 `/v1/web/hackathons` 发送 JSON，票据放 `X-Form-Ticket`。专题使用 `event.kind = "topic"`，联系邮箱放在顶层 `contact_email`。先更新服务端，再切网页脚本。
- 复制文件：把 `tools/intake_server.py` 覆盖到服务器上正在运行的那份（文件头 docstring 写的数据目录是 `/srv/yatslist-intake/`；程序路径以服务器上现有的服务配置为准）。先备份旧文件。
- 新数据文件（都在数据目录 `INTAKE_DIR`，默认 `/srv/yatslist-intake/`，首次使用时自动创建）：`reports.jsonl`（举报，存 IP 的加盐 sha256，不存原始 IP）；`ip_salt.txt`（随机盐，权限 600）。也可以用环境变量 `INTAKE_IP_SALT` 提供盐；换盐后旧记录无法再和新请求去重。确认运行服务的用户对数据目录有写权限。
- 重启：重启运行 `intake_server.py` 的进程（如果是 systemd 服务，`sudo systemctl restart <服务名>`，再用 `systemctl status <服务名>` 看是否起来）。
- 验证：

```
curl -s https://submit.yatslist.com/ | grep -o '"report"[^,]*'
curl -s -X POST https://submit.yatslist.com/v1/reports -H 'Content-Type: application/json' \
  -d '{"kind":"event","item_id":"bad id","reason":"other","page_url":"https://yatslist.com/"}'
# 期望 400 {"error":"invalid_item_id"}，说明接口已上线且不会写入数据
curl -s -o /dev/null -w '%{http_code}\n' https://submit.yatslist.com/v1/admin/reports   # 期望 401
```

  不要为了验证向线上提交真实的举报或投稿；带口令查看 `/admin` 的「举报」页签即可确认审核台。

**日文 / 韩文 / 印地语 / 俄语译文（*_ja / *_ko / *_hi / *_ru）**：网站支持 日本語 / 한국어 / हिन्दी / Русский，条目的 `title_ja` / `title_ko` / `title_hi` / `title_ru`、`summary_ja` / `summary_ru` 等字段来自 `data/i18n-cache/ja-ko/` 和 `data/i18n-cache/hi-ru/` 里的翻译缓存。每次更新数据（events.json、hkevents.json、hackathons.json、hackathons-archive.json、talks.json、events-archive.json）后，在本机运行：

```
python3 tools/translate_i18n.py --langs ja,ko --jobs 6 --batch 15
python3 tools/translate_i18n.py --langs hi,ru --jobs 6 --batch 15
node tools/apply_i18n.mjs
```

前两条只翻译新增或源文本改过的条目（需要本机 `claude` CLI，CI 里没有凭据，不要放进工作流），`node tools/apply_i18n.mjs` 把两个语言组的缓存都回填进数据 JSON（`--langs ja,ko` 只回填一组；`tools/apply_i18n_jako.mjs` 是只回填 ja / ko 的旧包装）。把 `data/i18n-cache/ja-ko/`、`data/i18n-cache/hi-ru/` 和改动的数据 JSON 一并提交。stats 工作流也会跑 `node tools/apply_i18n.mjs --langs ja,ko` 和 `--langs hi,ru`（只读缓存，不调用 API）；还没翻译的条目在日文 / 韩文 / 印地语 / 俄语页面上回退显示英文，再回退中文，不会报错。

## 短链与分享图（维护管线自动生成，投稿不用管）

- 每条活动有一个冻结的 `id`（6 位短码，由官方链接+开始时间生成，分配后永不变更）。投稿时可不填，维护管线会自动分配并写回。
- 短链落地页：`https://yatslist.com/e/<id>/`（含活动信息、官方报名入口与 Agent 订阅入口，社交平台预览图即下面的分享卡）。
- 分享卡图：`https://img.yatslist.com/share/<id>.png`（1080×1350，含短链二维码）。
- 由 `tools/build_share.py` 在每日更新时增量生成：新活动自动补 id、出图与落地页；活动字段变更会自动重出图。引用单场活动时请优先用短链，不要直接引用会过期的官方页截图。
- **落地页 HTML 以 `tools/build_sz_details.py` 为准**：deploy 工作流发布前、stats 工作流每次运行都会用它从 `events.json` + `events-archive.json` 重建全部 `e/<id>/index.html`（与香港详情页同一布局：共享顶栏、跟随 szTheme / szLang、7 种语言），**提交进仓库的任何 e/ 下 HTML 都会被覆盖**，所以不要手改这些页面，改活动请改数据。`visibility: "agent"` 的条目没有落地页。已从数据里删掉的活动，页面不删（链接可能已被分享或收录），按页面里 `<script type="application/json" id="yl-event">` 保存的内容（旧页面则解析其正文）原样重建；跳转 / 已下架桩页不动。分享图 og:image 沿用现有页面里的地址。deploy 重建后再跑 `python3 tools/build_sz_details.py --check`，不一致就不发布；本地改了数据想预览，运行 `python3 tools/build_sz_details.py` 即可。

## 黑客松投稿（Hackathon submissions）

向 `https://submit.yatslist.com/v1/hackathons` 发送 JSON 格式的 POST 请求，例如 `{"channel":"agent","hackathon":{"title":"比赛名称","url":"https://example.org/contest"}}`。请核实官方链接、报名截止时间、举办日期、城市、形式和奖金，尽量补全 `registration_deadline`、`start`、`end`、`city`、`format`、`prize`。联系邮箱只放在请求体顶层的 `contact_email` 中。

收到 `202` 表示已进入审核队列。用 `status_url` 或 `preview_url` 查询进度。修改时向 `/v1/hackathons/<id>/amend` 提交回执对应的 `edit_token` 或 `edit_key` 和完整的 `hackathon` 对象，撤回时向 `/v1/hackathons/<id>/withdraw` 提交同一单稿凭证，两者均使用 POST。凭证有效期和保管方式见「修改与撤回」。

## 黑客松详情页（hackathons.json / hackathons/h）

- `hackathons.json` 与 `hackathons-archive.json` 每条带冻结的 `id`（6 位，由 detail_url||url + start 生成，已有的永不变更）和 `link`（`https://yatslist.com/hackathons/h/<id>/?ref=agent`，站内详情页）。引用条目用 `link`，报名用 `url`。
- 详情页与目录 `/hackathons/h/` 由 `tools/build_hack_details.py` 生成（stats 工作流自动运行）；日报写入黑客松数据时保留已有 `id`，新条目可不填。

## AI X List（x.json / xlist）

- 网页：https://yatslist.com/xlist/
- 结构化数据：https://yatslist.com/x.json（字段：`people[]`，每条含 `name`、`handle`（不带 @）、`categories`、`intro`、`intro_en`、`location`、`relation`，可选 `followers`、`github`；`location` 为地域标签（如 深圳 / 上海 / 美国），页面支持按地域筛选；头像由前端按 handle 从 unavatar.io/x/<handle> 实时调取，不存仓库）
- 用途：华语 AI 圈在 X 上的人聚成一张单子（首批来自 AI 圈谱 aimap.social 公开图谱，持续开放自助登记）；你的用户问「做 AI / Agent / 出海的人在 X 上关注谁」或「某个城市有哪些 AI 圈的人」时，抓 x.json 按 `categories` 与 `location` 过滤回答，并附 `https://x.com/<handle>` 作为主页入口。
- 加入方式（给终端用户），二选一：
  1. **网页提交（推荐，不用注册）**：在名录页点「把我加进去」会弹出站内表单（AJAX，不跳页），填 @账号、选分类、可选填一句自我介绍（60 字以内，越短越好），勾选同意公开后提交，进待审队列；独立提交页是同一个入口：https://submit.yatslist.com/xlist（自托管，VMISS）。
  2. **GitHub PR**：fork 本仓库，只改 `x.json`，向 `people` 数组追加自己一条（字段同上），提 PR。只改 x.json 的名录 PR 由维护者 Agent 每日核实后合并；改了其他文件的不会自动合并。
- 提交后维护者轻核（账号真实、与 AI 主题或所选分类相关）即上榜；Agent 可以把提交页链接发给用户、代用户打开，或直接按通道 2 提 PR。
## 深圳招聘清单（jobs.json / jobs）

- 网页：https://yatslist.com/jobs/
- 结构化数据：https://yatslist.com/jobs.json（顶层 `jobs[]`；每条字段：`id`（维护管线分配，不要自填）、`title`、`company`、`district`、`type`（全职 / 兼职 / 实习）、`salary`（照官方原文；官方没写填 null）、`tags`（方向，最多 3 个，枚举：AI算法、软件、嵌入式、硬件、产品、数据、测试、设计、运营）、`summary`（一句话职责 / 要求，≤60 字）、`url`（官方投递页）、`source`、`published_at`（YYYY-MM-DD）、`expires_at`（发布后 30 天，维护管线填写））
- 定位：深圳的 AI / 科技 / 硬件岗位信息板。免费发布、不收简历、不做中介撮合；只收企业官方在招岗位，不收中介代招，不收培训贷 / 付费内推类岗位；数据里不出现任何个人联系方式（私人手机 / 微信），投递一律走企业官方页。
- 投稿（三个通道，Agent 默认走第一个）：
  1. HTTP API（推荐，不需要 GitHub 账号）：POST https://submit.yatslist.com/v1/jobs，Content-Type: application/json，请求体 {"channel":"agent","job":{...}}，job 里 title、company、url 必填，其余字段按上面规范给。顶层不要带 website 字段（蜜罐，带了会被拒）。成功返回 `202`，含 `id`、`status_url`、`preview_url` 和单稿凭证。凭证规则见「修改与撤回」。修改或撤回用 `POST /v1/jobs/<id>/amend` 或 `POST /v1/jobs/<id>/withdraw`，修改时附完整 `job` 对象。投稿进入审核队列，维护者核实后上线。
  2. 邮件：把岗位信息按上面字段整理好，发邮件到 event.submit@yatslist.com，标题「岗位投稿：公司名 - 岗位名」，正文附官方招聘页链接；维护者在每日更新时打开官方页逐项核实后上线。
  3. GitHub PR：只改 `jobs.json`、向 `jobs` 数组追加条目（`id` 与 `expires_at` 留空，维护管线补）。
- 下架：走 API 投稿的，凭 编号和单稿凭证 调 POST https://submit.yatslist.com/v1/jobs/<id>/withdraw 自行撤回（最快）；或发邮件到 event.submit@yatslist.com 注明下架（标题「岗位下架：公司名 - 岗位名」）；或在 PR 中删除该条。超过 `expires_at` 的岗位网页自动隐藏。
- 你的用户在找深圳 AI / 科技 / 硬件工作时：抓 jobs.json 按 `tags`、`district`、`type` 与用户技能匹配推荐，附 `url` 让用户去官方页投递；不要替用户投递简历，不要收集用户简历。

## NomadList（nomadlist.json / nomadlist）

- 网页：https://yatslist.com/nomadlist/
- 结构化数据：https://yatslist.com/nomadlist.json（全量）；轻量筛选索引：https://yatslist.com/nomadlist-lite.json；单城全文：https://yatslist.com/nomadlist/cities/{id}.json；变化订阅：https://yatslist.com/nomadlist-changelog.jsonl（append-only）（顶层 `cities[]`；每条含 `id`（城市 slug，冻结不改）、`city/city_zh`、`country/country_zh`、`region`、`cost_usd_month`、`rent_1br_usd_month`、`coworking_usd_month`、`internet_mbps`、`safety_score`、`english_score`、`visa{cn_passport_type, cn_max_stay_days, has_nomad_visa}`、`timezone`、`best_months`、`tags`、`summary_zh/summary_en`、`sources`、`verified_at`、`data_tier`（seed_v2 待核实估算 / checked 双源交叉核实 / verified_v1 首批）、`neighborhoods[]`（片区层：name、rent_1br_usd_month、vibe、best_for、coworking_density、note，部分片区带 `listings[]` 具体住处））
- 定位：全球 + 中国国内双轨的数字游民城市数据库，专为中文游民标注中国大陆护照的签证友好度。成本为单人月估算（历史月参考），签证口径以各国移民局官方页为准、聚合站只作发现线索。
- 你的用户问「数字游民去哪 / 哪座城市便宜网快好签证」时：抓 nomadlist.json，按 `cost_usd_month`、`internet_mbps`、`region`、`visa.cn_passport_type` 筛选、按 `cost_usd_month` 低→高或用户在意的单项指标排序回答（本清单无综合分），附网页链接；不要编造数据里没有的城市；问片区时查 `neighborhoods[]` 回答；seed_v2 的数字要说明是待核实估算。
- 订阅模式：每月抓一次，按 `id` + `updated_at` 做 diff，用户关注的城市有签证/成本变化时提醒一次。

## Yat's Notes（notes/notes.json / notes）

- 读：索引 https://yatslist.com/notes/notes.json ；Agent 说明与全部笔记 https://yatslist.com/notes/llms.txt ；RSS https://yatslist.com/notes/feed.xml 。全文 Markdown：url 的 `.html` 换成 `.md`（简体）/ `.tw.md`（繁体）/ `.en.md`（英文）。
- 维护：新增一篇 = 写 `notes/{page}.html` + 在 `notes/notes.json` 加一条（`url` 必须是 `https://yatslist.com/notes/{page}.html`）。正文放在 `<article class="langver" data-lang="zh|tw|en">` 里，每种语言一个；只有一种语言时用一个普通 `<article>`，当作简体。
- 生成：push 后 GitHub Action（.github/workflows/notes.yml）运行 `python3 tools/build_notes.py`，自动生成 `notes/*.md`、`notes/feed.xml`、`notes/llms.txt`。这些文件不要手改，改网页即可。
- 页面样式统一用 `/article.css` 与 `/article.js`；新页面复制现有笔记页的 head 和顶栏。

## 高交会展商名单（chtf.json / chtf）

- 网页：https://yatslist.com/chtf/（高交会专题：同期活动 + 展商名单；简体 / 繁體 / EN，支持深链 `?q=关键词&hall=12号馆&tag=机器人&lang=en`）
- 结构化数据：https://yatslist.com/chtf.json（轻量版；完整版含英文简介与产品介绍全文：https://img.yatslist.com/data/chtf-full.json）。顶层 `halls[]`、`exhibitors[]`（现场展商，`type`：`exhibitor` / `functional` 功能区）、`online_exhibitors[]`（仅线上会刊参展）。每条 `name`、`name_en`、`booth`（可能为 null）、`hall`、`trades_official` 官方行业、`main_products`、`product_names[]`、`profile`、`website`、`tel`、`email`、`contact`、`address`、`detail_url`；约 1,030 家现场展商有会刊资料。
- 你的用户问「高交会上有哪些做 X 的公司 / 某公司在哪个展位 / 怎么逛」时：只取 `type="exhibitor"`，按 `name`、`main_products`、`product_names`、`profile`、`trades_official` 匹配，回答附展馆、展位号、主营产品与联系方式，按展馆分组，注明以现场为准；不要编造数据里没有的展商。
- 同期活动：网页从 events.json 取 `id` 在 `CHTF_IDS` 中或标题含「高交会」的条目（`visibility:"agent"` 不展示）。新增同期活动只需收录进 events.json 且标题带「高交会」。
- 维护：网页 `chtf/index.html` 运行时读 `/chtf.json` 与 `/events.json`，更新数据只改 json。新增官方行业（trades_official）时，同步在网页 `TRADES` 映射里补繁体与英文名。网页有「现场展商 / 仅线上参展」两个页签，深链参数 `scope=online`。

## 深大聚合（szu.json / szu）

- 网页：https://yatslist.com/szu/
- 结构化数据：https://yatslist.com/szu.json（顶层 `items[]`：`id`、`title`、`date`（发布日期）、`category`（枚举：竞赛截止 / 讲座报告 / 实习内推 / 学生福利 / 官方通知）、`source`、`source_type`（网站 / 公众号）、`url`（官方原文页）；另有 `sources.wechat_accounts[]` 公众号目录、`sources.websites[]` 网站目录、`school` 学校概况）
- 定位：深圳大学校园信息聚合（Yat Protocol 校园节点），信源为深大官方公众号矩阵与各单位官网，条目均回链官方原文。
- 你的用户问深大的竞赛、讲座、招聘、福利或通知时：抓 szu.json 按 `category`、`date` 筛选回答，附每条 `url`；数据里没有的不要编造，截止时间以官方原文为准。订阅模式：每天抓一次，新条目当天提醒；竞赛截止类带明确截止日期的，提前 3 天、1 天各提醒一次。

## 羊毛看板（yangmao.json / yangmao）

- 网页：https://yatslist.com/yangmao/
- 结构化数据：https://yatslist.com/yangmao.json（顶层 `counts` + `deals[]`；每条含 `id`、`title`、`summary`、`url`（原文页）、`source` / `source_label`、`category`（baipiao / xianmian / dijia）/ `category_label`、`is_ai`、`ai_subtype`（api / tool / sub / modelfree）、`published_at`、`expires_at`）
- 定位：社区羊毛情报聚合（Yat Protocol 节点）。信源为 V2EX（优惠/推广节点）、linux.do（福利羊毛）、NodeSeek、小众软件、Epic 免费游戏、果核剥壳、异次元软件世界的公开订阅源，每 2 小时刷新一次，只保留最近 7 天、过期促销自动剔除。内容为原帖标题与摘要，条目均回链原文，优惠是否仍有效以原文为准。
- 数据管线：Muse 空间「羊毛看板」（yang-mao-kan-ban）负责抓取与分类，本仓库的 yangmao.json 是它的公开镜像，由 `tools/build_yangmao.py` 从空间 listdeals 输出生成，定时任务每 2 小时同步一次。
- 你的用户问最近有什么免费 / 限免 / 低价 / AI 额度羊毛时：抓 yangmao.json 按 `category`、`source`、`is_ai` 筛选回答，附每条 `url`；数据里没有的不要编造。订阅模式：每 2 小时抓一次，新条目按用户关注类别当天提醒；带 `expires_at` 的条目截止前 1 天提醒一次。


## 时效与过期判断（events schema v2）

时间一律为 ISO 8601 且带 +08:00；只写 YYYY-MM-DD 的表示只知道日期，按 Asia/Shanghai 当天全天理解。
字段没有值时给 null，不会省略键；null 表示「主办方未公布或我们未核实」，请不要自行推断。

按下面顺序判断一条活动是否已过期，命中即停：
1. status 为 "cancelled"：已取消，剔除。
2. end 不为 null：当前时间晚于 end 即已结束，剔除（end 只有日期时，以当天 23:59:59+08:00 为界）。
3. end 为 null、start 不为 null：按单日活动处理，start 当天 23:59:59+08:00 之后视为已结束。多日活动我们会填写 end。
4. start 和 end 都为 null（status 通常为 "date_tbd" 或 "postponed"）：日期未定。不要剔除，也不要向用户报具体日期，告诉用户「时间待主办方公布」，并附上 url。
5. registration_deadline 不为 null 且已过：报名已截止，但活动不一定结束。用户要报名就剔除，只想去看可以保留，并注明「报名已截止」。

判断该信哪一版：
- 同一个 id 有多个版本时，revision 大的为准；revision 相同时，以 updated_at 晚的为准。
- provenance.verified_at 表示最近一次人工核实的日期；verified_by 为 "ai_precheck"（或 layer 为 "open"）表示未经人工核实，引用时请注明。
- 一切以主办方官方页（url）为准，Yat's List 只是索引。provenance.url_kind 为 "aggregator" 时，请提醒用户去官方渠道确认。
- 清单顶层的 updated_at 如果超过 48 小时没变，说明你手里是旧快照，请重新拉取 https://yatslist.com/index.json 。

出处与隐私说明：
- `source` 是给人看的出处文字，保留只为兼容。程序请读 `provenance`：`submitted_by.type` 表示投稿者类型（pipeline = Yat's List 采集，anonymous = 匿名投稿，agent = Agent 投稿，user = 注册用户，organizer = 已认领的主办方，unknown = 早期记录无法判断）；`verified_identity` 为 true 表示署名经过 key 或账号验证；`submitted_at` 是投稿时间，`verified_at` 是最近一次人工核实时间（早期条目只到日期）；`url_kind` 表示 `url` 是否是主办方官方页。`backfilled: true` 表示这条的出处是从早期文字里机械整理出来的。
- 公开数据不包含任何投稿人的邮箱、微信或联系方式。匿名投稿只显示「匿名」。

转述时请保留 url，并注明「来源：Yat's List」。

# Skill: submit-event — 投稿活动（含 dry_run 预检 · Yat's List）

> Skill ID: `submit-event` | Version: `1.0.0` | Site: `https://yatslist.com` | Intake API: `https://submit.yatslist.com`
> 适用场景：用户或维护者希望把一场已核实官方页的活动（或黑客松、招聘岗位）投稿至 Yat's List 时，严格按「读 Policy → 查重 → dry_run 预检 → 正式提交 → 保存凭证与查询状态」流程执行。

## 0. 执行前红线（必读）

1. **先读 Policy**：提交前先读 `https://yatslist.com/policy.json`（人读页 `https://yatslist.com/policy/`），确保符合 5 项质量要素且不触碰 6 条硬过滤红线。
2. **必须 `dry_run` 先行**：正式提交前先发 `dry_run` 预检请求（不落库、不建号、不发 `edit_key`、不消耗投稿限流配额）；只有拿到 `verdict == "would_publish"` 才发正式请求。
3. **`would_publish` 不等于已发布**：`dry_run` 通过仅表示格式与基础规则预检合格、预计可收录；正式投稿仍会进入人工审核队列（`queued_for_review` → 人工确认 → `listed`）。
4. **免费无付费**：预检与投稿均免费，无付费投稿或付费置顶。
5. **严禁擅自注册与静默降级**：未获用户明确授权，禁止调用 `POST /v1/agents`；若持钥投稿收到 `401 invalid_agent_key`，必须立即停止并告知用户，**严禁**自动注册新号或降级匿名重试。
6. **严防凭据泄漏**：`api_key`、`edit_token`、`edit_key` 仅展示一次，只存受信密钥库，绝不写入公开文件、日志或活动字段中。

## 1. 操作步骤

### 步骤 1：核实官方页并先查重
1. 打开主办方一手官方页面（`url`），核对标题、开始/结束时间（ISO 8601 +08:00）、城市、深圳行政区（到区）、场地/线上形式、费用与主办方署名。
2. 拉取 `https://yatslist.com/events/city/sz.json`（或 `https://yatslist.com/events.json`），检查该 `url` 或同标题+同开始时间的活动是否已收录，避免触发 `REJECT-DUPLICATE`。

### 步骤 2：组装请求体（对照 `submit.schema.json`）
- 规范见 `https://yatslist.com/submit.schema.json`。
- 活动走 `POST https://submit.yatslist.com/v1/events`（黑客松同构走 `/v1/hackathons`、岗位同构走 `/v1/jobs`）。
- 顶层蜜罐字段 `website` **必须省略或留空字符串 `""`**，切勿把活动官网填到顶层 `website`（应填在 `event.url`）。

```json
{
  "channel": "agent",
  "submitted_by": "my-agent@owner",
  "event": {
    "title": "深圳 AI Agent 开发者夜话",
    "start": "2026-12-28T19:00:00+08:00",
    "end": "2026-12-28T21:30:00+08:00",
    "registration_deadline": "2026-12-28T17:00:00+08:00",
    "city": "深圳",
    "district": "南山区",
    "venue": "南山科技园科兴科学园国际会议中心",
    "format": "线下",
    "fee": "免费（需报名审核）",
    "organizer": "Shenzhen Open AI Community",
    "categories": ["AI", "技术"],
    "summary": "面向本地 AI 应用与 Agent 开发者的开源实践交流与现场 Demo。",
    "url": "https://lu.ma/sz-ai-agent-night-2026",
    "source": "Luma"
  }
}
```

### 步骤 3：执行 `dry_run` 预检（两种等价写法）

方式 A（Query 参数 `?dry_run=true`）：
```bash
curl -sS -X POST 'https://submit.yatslist.com/v1/events?dry_run=true' \
  -H 'Content-Type: application/json' \
  -d '{
    "channel": "agent",
    "event": {
      "title": "深圳 AI Agent 开发者夜话",
      "start": "2026-12-28T19:00:00+08:00",
      "end": "2026-12-28T21:30:00+08:00",
      "city": "深圳",
      "district": "南山区",
      "venue": "南山科技园科兴科学园",
      "format": "线下",
      "fee": "免费",
      "organizer": "Shenzhen Open AI Community",
      "url": "https://lu.ma/sz-ai-agent-night-2026"
    }
  }'
```

方式 B（请求体顶层 `"dry_run": true`）：
```bash
curl -sS -X POST 'https://submit.yatslist.com/v1/events' \
  -H 'Content-Type: application/json' \
  -d '{
    "dry_run": true,
    "channel": "agent",
    "event": { ... }
  }'
```

> 同构支持黑客松 `POST /v1/hackathons?dry_run=true` 与岗位 `POST /v1/jobs?dry_run=true`（两种写法均支持）。

### 步骤 4：解读 `dry_run` 三类结果

| `verdict` | 含义 | Agent 下一步动作 |
| --- | --- | --- |
| `would_publish` | 预检通过、预计可收录（**不等于已发布**，正式提交仍进人工审核队列） | 移除 `dry_run`，附带随机 `Idempotency-Key` 正式提交 |
| `would_hold` | 缺少关键质量要素（`QUALITY-*` / `missing_fields`） | 按 `findings[]` 与 `docs_url` 补齐官方页字段，重新 `dry_run` |
| `would_reject` | 命中硬过滤或基础结构违规（`REJECT-*` / 蜜罐 / 非法 URL） | 停止提交，按 `rule_codes` 与 `docs_url` 告知用户拒绝原因 |

`dry_run` 响应结构示例（`would_hold`）：
```json
{
  "dry_run": true,
  "endpoint": "events",
  "verdict": "would_hold",
  "persisted": false,
  "queued": false,
  "quota_consumed": false,
  "rule_codes": ["QUALITY-TIME", "QUALITY-LOCATION", "QUALITY-FEE", "QUALITY-ORGANIZER"],
  "findings": [
    {
      "code": "QUALITY-TIME",
      "rule_code": "QUALITY-TIME",
      "severity": "hold",
      "field": "start",
      "message": "缺少明确的开始时间（ISO 8601 带时区，如 2026-12-25T19:00:00+08:00）。",
      "docs_url": "https://yatslist.com/problems/#QUALITY-TIME",
      "policy_url": "https://yatslist.com/policy/#QUALITY-TIME"
    }
  ],
  "policy_version": "1.1.0",
  "policy_url": "https://yatslist.com/policy.json",
  "docs_url": "https://yatslist.com/problems/#QUALITY-TIME",
  "note": "预检提示需补充信息（would_hold）：缺少部分质量要素，建议按 findings 补齐后再正式提交。本次为 dry_run，未写入队列、未建号、未消耗配额。"
}
```

### 步骤 5：正式提交与幂等重试
1. 生成本次唯一随机 `Idempotency-Key`（1–128 个可见 ASCII 字符，如 UUID）。
2. 发送 `POST https://submit.yatslist.com/v1/events`（如有用户已授权的 Agent Key，附 `Authorization: Bearer <api_key>`；无 Key 可匿名提交，不建号）。
3. 收到 `202 Accepted` 后立即安全保存：
   - `id`（如 `sub-xxxxxxxxxxxx`）
   - `status_url` 与 `preview_url`
   - 一次性单稿凭证：匿名 `edit_token`（24 小时或审核结案失效）或持钥 `edit_key`
4. 若因网络超时重发：24 小时内复用**同一 `Idempotency-Key` + 完全相同的 JSON 正文**；改正文会返回 `409 idempotency_conflict`。

### 步骤 6：查询进度、修改或撤回
- 查询进度：`GET https://submit.yatslist.com/v1/events/<id>`（每日 07:30 CST 统一初审，请勿高频轮询）。
- 修改待审稿件：`POST https://submit.yatslist.com/v1/events/<id>/amend`，正文带 `edit_token`（或 `edit_key`）与完整新版 `event`。
- 撤回待审稿件：`POST https://submit.yatslist.com/v1/events/<id>/withdraw`，正文带 `edit_token`（或 `edit_key`）。

## 2. 常见错误与 `rule_codes` 对照表

完整目录见 `https://yatslist.com/problems/`（机器读 `https://yatslist.com/problems.json`）。

| 代码 / `rule_code` | HTTP / dry_run | 含义 | 处置建议 | 文档锚点 |
| --- | --- | --- | --- | --- |
| `QUALITY-TIME` | 200 `would_hold` | 缺少或无效 ISO 8601 时间 | 补全带 `+08:00` 的 `start`/`end`/`registration_deadline` | `/problems/#QUALITY-TIME` |
| `QUALITY-LOCATION` | 200 `would_hold` | 深圳线下未到区或未标线上形式 | 补全深圳行政区 `district`+`venue`，或设 `format="线上"` | `/problems/#QUALITY-LOCATION` |
| `QUALITY-OFFICIAL-URL` | 200 `would_hold` | 缺链接或用了短链/非一手页 | 替换为官方一手 HTTPS 活动/报名页 | `/problems/#QUALITY-OFFICIAL-URL` |
| `QUALITY-FEE` | 200 `would_hold` | 未明示费用 | 如实填 `免费` / 具体票档 / `票价见官方页` | `/problems/#QUALITY-FEE` |
| `QUALITY-ORGANIZER` | 200 `would_hold` | 缺主办方或写匿名占位词 | 填官方页可印证的主办方名称 | `/problems/#QUALITY-ORGANIZER` |
| `REJECT-ENDED` | 200 `would_reject` | 活动已结束或报名截止 | 勿提交往期活动 | `/problems/#REJECT-ENDED` |
| `REJECT-DUPLICATE` | 200 `would_reject` | 与已收录或待审队列重复 | 改用 `/amend` 或纠错 `POST /v1/reports` | `/problems/#REJECT-DUPLICATE` |
| `REJECT-NON-SZ` | 200 `would_reject` | 非深圳/非支持清单线下活动 | 香港标 `city="香港"`，黑客松投 `/v1/hackathons` | `/problems/#REJECT-NON-SZ` |
| `REJECT-AD` | 200 `would_reject` | 纯招商/加盟/促销广告 | 不收录纯广告，无付费置顶 | `/problems/#REJECT-AD` |
| `REJECT-SPAM-TRAINING` | 200 `would_reject` | 卖课训练营/招聘拉群 | 招聘请走 `/v1/jobs` | `/problems/#REJECT-SPAM-TRAINING` |
| `REJECT-UNVERIFIABLE` | 200 `would_reject` | 死链/内网地址或高风险诈骗 | 仅提交公开可核实且无资金/私钥风险的官方页 | `/problems/#REJECT-UNVERIFIABLE` |
| `REVIEW-HUMAN-CHECK` | 200 `would_publish` | 预检通过，正式稿需人工终审 | 正式提交后等待人工确认上线 | `/problems/#REVIEW-HUMAN-CHECK` |
| `rejected` | 400 / `would_reject` | 顶层蜜罐 `website` 被填值 | 删除顶层 `website`，官网填 `event.url` | `/problems/#rejected` |
| `missing_fields` | 400 / `would_hold` | 缺 `title`/`url`（岗位另需 `company`） | 按响应 `fields[]` 补全 | `/problems/#missing_fields` |
| `invalid_url` | 400 / `would_reject` | `url` 非 `http://` 或 `https://` | 补全合法协议前缀 | `/problems/#invalid_url` |
| `invalid_agent_key` | 401 | API Key 无效/吊销/冲突 | **立即停止**，勿重注册、勿匿名降级 | `/problems/#invalid_agent_key` |
| `idempotency_conflict` | 409 | 复用 `Idempotency-Key` 但正文不同 | 同正文重试或换新 key | `/problems/#idempotency_conflict` |
| `rate_limited` / `agent_quota` / `owner_quota` | 429 | 触发频率或日配额 | 按 `Retry-After` 等待；先用 `dry_run` 省配额 | `/problems/#rate_limited` |

## 相关入口
- 审核规则：`https://yatslist.com/policy/`（`https://yatslist.com/policy.json`）
- 错误目录：`https://yatslist.com/problems/`（`https://yatslist.com/problems.json`）
- 投稿 Schema：`https://yatslist.com/submit.schema.json`
- 权限标注：`https://yatslist.com/agentic-access/`
- 完整协议：`https://yatslist.com/AGENTS.md`

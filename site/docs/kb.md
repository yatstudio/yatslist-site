# 官方活动页知识库（data/kb）

`data/kb/` 是 Yat's List 收录条目的**官方页面纯文本库**：对 `events.json`、`hkevents.json`、`hackathons.json` 里每条活动的官方链接，以及专题页（`_src/pages/topics/index.html` 的 `TOPICS`）里标为「官网」的外链，抓取页面正文，只保留文字（标题、段落、列表、表格、议程、嘉宾等），丢弃图片、视频、iframe、脚本、导航、页脚、Cookie 提示、分享组件、相关推荐、广告和「扫码/二维码」类提示。

它是给后续页面和 Agent 用的数据源，不规定展示方式；页面怎么呈现这些文字以后可以随时改。

## 目录结构

```
data/kb/
  index.json                 # 汇总：每个数据集按状态计数 + 每条 {key, status, text_chars, fetched_at}
  events/<id>.json           # events.json 的 id
  hkevents/<id>.json         # hkevents.json 的 id
  hackathons/<id>.json       # hackathons.json 的 id（优先 detail_url，否则 url）
  topics/<slug>.json         # 专题页 slug，如 mushenzhen、bbw；没有官网外链的专题跳过
```

## 记录字段

| 字段 | 说明 |
| --- | --- |
| `key` / `dataset` | 条目 id 与所属数据集 |
| `source_url` | 数据里的官方链接 |
| `final_url` | 跟随跳转后的实际地址 |
| `fetched_at` | 抓取时间，ISO 8601，+08:00 |
| `http_status` | HTTP 状态码（304 表示服务端确认未变，沿用上次内容） |
| `status` | `ok` / `empty` / `blocked_by_robots` / `http_error` / `timeout` / `login_required` / `removed` |
| `reason` | 非 ok 时的原因（如 `HTTP 403 (captcha/anti-bot)`、`robots.txt disallows this path`） |
| `lang` | 检测出的主要语言：`zh` / `en` / `ja` / `ko` / `ru` |
| `title` | 页面上的活动标题 |
| `sections` | `[{heading, text}]`。能识别时统一成：`活动介绍/About`、`时间/Date & time`、`议程/Agenda`、`嘉宾/Speakers`、`地点/Venue`、`费用与报名/Tickets & registration`、`主办方/Organizer`、`注意事项/Notes`；其余保留页面原标题 |
| `text_chars` | 正文字符数（标题+各段），单条上限 20,000，超出时先截短次要段落，带 `truncated: true` |
| `content_hash` | 规范化文本的 sha256，用于判断内容是否变化 |
| `content_changed_at` | 内容最近一次变化的时间 |
| `extractor` | 使用的抽取器，如 `luma:__NEXT_DATA__`、`eventbrite:next+ld`、`meetup:__NEXT_DATA__`、`huodongxing:tpContent`、`wechat:#js_content`、`jsonld+trafilatura`、`trafilatura`、`stdlib`、`headless-chrome` |
| `shared_with` / `duplicate_of` | 多个条目指向同一页面、正文完全相同时，第一条保留正文并列出 `shared_with`，其余只记录 `duplicate_of`，不重复存文字 |
| `etag` / `last_modified` | 服务器缓存头，下次抓取时做条件请求 |

非 `ok` 的记录不保存正文。登录墙、验证码页、「活动不存在/已删除/已结束」页会被识别并标成对应状态。

隐私：私人手机号（大陆/香港手机号格式）、个人邮箱（qq、163、gmail 等免费邮箱）和微信号会替换为 `[电话已隐去]` / `[邮箱已隐去]` / `[微信号已隐去]`；机构域名邮箱和座机等公开联系方式保留。

## 抽取顺序

1. 平台专用抽取器：Luma（`__NEXT_DATA__` 里的活动描述、时间、地点、票种、主办）、Eventbrite（`__NEXT_DATA__` + ld+json）、Meetup（`__NEXT_DATA__`）、活动行（页面内 `tpContent` 模板）、微信公众号文章（`#js_content`）。
2. 通用 schema.org `Event` ld+json：描述、时间、地点、票价、主办方。
3. 正文抽取：trafilatura（可用时），否则标准库 HTMLParser。
4. 对 JS 渲染的平台（DoraHacks、Devpost、Zindi、HeroX、sola.day 等），静态结果过短时用 headless Chrome（puppeteer-core）渲染后取 `main/article` 的 innerText。

抓取礼仪：真实浏览器 UA，超时 20 秒，跟随跳转，每个域名同时只有 1 个请求、请求间隔 1–2 秒，总并发约 8；遵守 robots.txt（禁止时记为 `blocked_by_robots`，例如 mp.weixin.qq.com 的 robots.txt 禁止抓取文章）；网络错误重试一次。

## 刷新

```bash
python3 tools/fetch_kb.py [--dataset events hkevents hackathons topics] [--force] [--limit N] [--domain luma.com] [--no-headless]
```

- 默认增量：同一 `source_url` 在 7 天内抓过（且不是网络错误）就跳过；`--force` 全部重抓。
- 每条抓完立即原子写入，中途中断不丢已完成的结果；最后统一做跨条目去重、同域名重复模板行清理，并重写 `index.json`。
- `--limit N` 每个数据集只抓前 N 条，用于测试；`--domain` 只抓某个域名。

可选依赖（不装也能跑，只是效果差一些）：

```bash
python3 -m venv /tmp/kbvenv && /tmp/kbvenv/bin/pip install trafilatura lxml_html_clean   # 正文抽取
mkdir -p /tmp/kbpup && (cd /tmp/kbpup && npm i puppeteer-core@23)                   # headless 渲染
```

脚本会自动在 `/tmp/kbvenv` 和 `/tmp/kbpup` 查找，也可以用环境变量 `KB_VENV`、`KB_PUPPETEER_DIR`、`KB_CHROME`（默认 `/Applications/Google Chrome.app/...`）指定。

**维护者每天更新完活动数据后跑一次**（增量模式几分钟内完成，只抓新条目和超过 7 天的条目）。

已知限制（2026-11-30 首次全量）：

- **活动行（huodongxing.com）**：按 IP 限速，约 80 个请求后跳到 `verify.huodongxing.com/gt3` 极验验证码，封禁持续 40 分钟以上。脚本对它单独放慢到 6–9 秒/次，连续 3 次被拦暂停 3 分钟，连续 6 次放弃本轮剩余条目（记为 `http_error`，下次运行自动重试，已有的 ok 文本不会被覆盖）。需要分几天增量跑完。
- **Devpost（*.devpost.com）**：对非浏览器请求和 headless Chrome 都返回 403 安全验证页，目前抓不到。
- **微信公众号、x.com、小红书**：robots.txt 禁止，记为 `blocked_by_robots`。
- 海报图片链接（img.yatslist.com/poster/…）没有文字，记为 `empty`。

目前**没有接入 CI**：部分平台（Devpost 等）会拦截数据中心 IP 或弹验证码，部分平台需要本机 headless Chrome 才能拿到正文，在本机住宅网络下运行效果最好。

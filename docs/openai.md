# OpenAI 官方文章与修订

## 使用

按[订阅迁移](opml.md)导入新版[订阅包](feeds.opml)。五组共 16 个入口，其中 OpenAI 改为[官方 RSS](https://openai.com/news/rss.xml)。已添加的旧聚合源仍能按栏目查询，导入新地址会增加订阅。迁移不会删除历史、迁移星标或合并这两个订阅的引擎 ID。

以下接口均需本地读者授权，前缀为 `/api/v1`。

| 接口 | 行为 |
| --- | --- |
| `GET /items?publisher=openai&section=engineering` | 工程取 RSS Engineering 标签，研究用 research，新闻用 news 包含整个官方订阅。可叠加 source 和 limit，翻页保留筛选条件 |
| `GET /items/{id}` | 订阅刚发现时，summary 是原摘要，content_status 为 pending，revision 为 0，保留原链接。补齐后 content 为清理后的 HTML，markdown 为转换结果 |
| `POST /items/{id}/fetch-content` | 按[厂商正文补齐规则](recovery.md)获取原文。第一次有效正文为版本 1，后续只在正文哈希变化时新增修订。订阅停用时返回 409。不会覆盖已有抓取规则 |
| `GET /items/{id}/revisions` | 按版本升序返回原文、作者、Markdown 和取得时间。先核对引擎条目仍可访问 |

Miniflux 负责轮询、按 GUID 去重、收藏和已读。官网 RSS 的 GUID 是原文 URL。正文修订按 Miniflux 条目 ID 关联，保存在 `AI_READER_DB` 指定的 SQLite 文件，默认 `data/reader.sqlite`。请和对应的引擎库成对备份与还原。补充入口导入首发未知的链接时加 `unknown-published` 标签，应用返回空日期。[Miniflux 导入接口](https://github.com/miniflux/v2/blob/a5ff7e7430ac37b1586fc1497ce640cf74ac258c/internal/api/entry_handlers.go)会给未传日期的条目写入当前时间，无法只凭这个字段还原缺失日期。本次官方 RSS 的 1,487 条均提供 pubDate。

## 脱敏样本

```powershell
uv run --frozen --project server python -X utf8 -m unittest discover -s tests -p test_articles.py
```

用固定 Miniflux 接口响应与临时 SQLite 测试栏目分页、摘要状态、新链接、未知首发、正文变化、只更新 lastmod、推荐卡片变化和停用后继续阅读。复查样本将站点地图时间变化重放为引擎元数据变化，正文相同仍为版本 1。没有启用独立的站点地图轮询。

## Windows 联网试采

按[原生依赖说明](native-engine.md)准备二进制。下列命令在临时目录中运行 PostgreSQL、Miniflux 和本地 API，使用回环端口 35435、38085 和 38005。可追加 `--bin-dir` 指定二进制目录。

```powershell
uv run --frozen --project server python -X utf8 tests/native_openai.py --online
```

2026-12-22 UTC，Windows 原生 Miniflux 2.3.6。07:53:26 直接核对官方 RSS，HTTP 200，1,487 条。08:01:28 引擎导入及首次刷新成功，逐页核对 API 计数。下表栏目页计数为 HTML 首屏不同的站内 `/index/` 链接数，时间为本次栏目请求时间。正文列是单篇实际抽查的 HTML 字符数。

| 栏目与时间 | 栏目页 HTTP / 站内链接 | 引擎筛选条数 | 原文样例与首发时间 UTC | 补齐接口 |
| --- | --- | ---: | --- | --- |
| [工程](https://openai.com/news/engineering/) 08:01:29 | 200 / 9 | 26 | [Intelligent UI](https://openai.com/index/how-we-built-intelligent-ui) 12-18 08:00 | 200，ready，36,091 |
| [研究](https://openai.com/research/index/) 08:01:32 | 200 / 7 | 215 | [人类监督研究](https://openai.com/index/human-oversight-of-ai-research) 12-18 11:30 | 200，ready，18,254 |
| [新闻](https://openai.com/news/) 08:01:35 | 200 / 8 | 1,487 | [Voyager](https://openai.com/index/voyager) 12-21 14:00 | 200，ready，36,552 |

三篇原文在 07:56:40 至 07:56:53 直连时均由 308 转到同站带末尾斜杠的地址，返回 200。栏目卡片日期与 RSS 一致，研究卡片未标时区，表中时区取 RSS。08:01:31 至 08:01:39 通过 API 逐篇检查摘要、星标、补齐、条目 ID、Markdown 和再次读取。未逐篇检查整个订阅的正文。

[引擎默认正文提取](https://github.com/miniflux/v2/blob/a5ff7e7430ac37b1586fc1497ce640cf74ac258c/internal/reader/scraper/scraper.go)对前两篇只返回空段落，对第三篇只返回图注。三页均有唯一的 article 元素，改用引擎原有的 scraper_rules 选取该元素后取得正文，移除文章末尾变化频繁的推荐卡片。三篇都未遇到拒绝访问。栏目页首屏站内样例均能在 RSS 找到，研究页还展示 Release、Product 等标签的文章，这些可从新闻查看。独立安全站点链接和网页后续加载内容未计入首屏统计。

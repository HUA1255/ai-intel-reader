# Anthropic 与 Alignment

## 如何阅读

1. 通过已登录的 `POST /api/v1/import` 以 XML 导入[起始订阅包](feeds.opml)。工程、研究和新闻使用第三方 RSS。再导入 [Alignment 补充包](alignment.opml)，独立订阅官方博客。
2. 若上述三个 RSS 无法更新，另导入[官网目录补充包](anthropic.opml)。两个补充包使用本项目能识别的 HTML 目录地址，须由本地 API 导入。原来的五组 16 源不变。
3. 查询 `GET /api/v1/items?publisher=anthropic&section=engineering`。将栏目换成 `research`、`news`、`alignment` 可分别浏览。栏目跟随实际订阅。比如工程文章也可能发布在研究路径下。
4. 列表中各订阅保留独立的条目 ID 和阅读状态。详情 `GET /api/v1/items/{id}` 的 `origins` 和 `sections` 汇总引擎里原文 URL 相同的各个入口。只有标题、链接或摘要时，正文状态为 `pending`。通过 `POST /api/v1/items/{id}/fetch-content` [补齐正文](recovery.md)，成功后状态为 `ready`。可通过原文链接核对。

HTML 入口在 Miniflux 内停用 RSS 轮询。应用记录独立的暂停与刷新状态，抓取成功后下次检查间隔为 6 小时，网络失败后 30 分钟重试，429 遵守 Retry-After，401 或 403 暂停。普通 RSS 沿用引擎默认策略。[Miniflux 2.3.6 的条目导入](https://github.com/miniflux/v2/blob/v2.3.6/internal/api/entry_handlers.go#L360-L471)会为已有条目设置已读状态。为保留阅读进度，适配器记录已导入链接的摘要值，并在重试插入前核对引擎已有链接。

## 固定样本

`uv run --frozen --project server python -m unittest discover -s tests -p test_anthropic.py` 用虚构数据从本地 API 验证四个栏目、相同 URL 的多处发现、原文所属域名、未知日期、目录缺失、403、429、部分导入重试和正文补齐。无须外网。

## Windows 联网验证

2026-12-22，以下时间均为 UTC。复现官网目录与正文测试前准备 Windows 原生 Miniflux 与 PostgreSQL，指定两者所在的目录。脚本使用临时数据库与三个回环端口 35436、38086、38006，退出后停止本次进程并删除临时数据。

```powershell
uv run --frozen --project server python tests/native_anthropic.py --bin-dir data --online
```

08:07:35 四个目录导入成功。表中条目数统计本次从首屏 HTML 文档识别并写入引擎的不同链接，每栏各核对一篇。日期按官网显示的日历日期记录，接口以 UTC 零点表示日期，未提供时留空。原网页和本地补齐接口均返回 200。四篇均从待补变为可读且保留条目 ID、已读和收藏。

| 时间 | 栏目与 HTTP 状态 | 条目数 | 原文与首发日期 | 已验证正文 |
|---|---|---:|---|---|
| 08:07:36 | [工程](https://www.anthropic.com/engineering) 200 | 24 | [迁移 Messages API](https://www.anthropic.com/research/migrating-api-to-rust) · 2026-11-25 | 1 篇 |
| 08:07:38 | [研究](https://www.anthropic.com/research) 200 | 24 | [对齐方法](https://www.anthropic.com/research/aligning-claude) · 2026-12-21 | 1 篇 |
| 08:07:41 | [新闻](https://www.anthropic.com/news) 200 | 25 | [模型发布](https://www.anthropic.com/claude-opus-5-6-and-sonnet-5-6) · 2026-12-21 | 1 篇 |
| 08:07:44 | [Alignment](https://alignment.anthropic.com/) 200 | 54 | [预训练数据与对齐](https://alignment.anthropic.com/2026/pretraining-misalignment/) · 2026-12-09 | 1 篇 |

工程与研究重合 3 个链接，抽查[安全评估文章](https://www.anthropic.com/research/building-strong-safety-evaluations)详情可见两处来源。其他条目只验证了发现。未遍历动态加载的历史页。Alignment 仅收录官方目录中能识别的文章链接，排除站外文件夹。07:56:29 试查其 [feed.xml](https://alignment.anthropic.com/feed.xml)、[rss.xml](https://alignment.anthropic.com/rss.xml)、[index.xml](https://alignment.anthropic.com/index.xml) 均为 404，均无条目或正文。

### 第三方聚合源

07:56:07 通过 Windows 当前用户网络逐个读取聚合 XML，得到下表结果，仅确认元数据。08:03:01 隔离的 Miniflux 直连这三个地址均被重置，未取得上游 HTTP 状态，各写入 0 篇，首次刷新均报告网络失败。官方目录是这台节点上单独验证过的补充入口。

| XML 与 HTTP 状态 | 条目数 | 样例链接与订阅提供的首发日期 |
|---|---:|---|
| [工程](https://raw.githubusercontent.com/Olshansk/rss-feeds/main/feeds/feed_anthropic_engineering.xml) 200 | 30 | [迁移 Messages API](https://www.anthropic.com/research/migrating-api-to-rust) · 2026-11-25 |
| [研究](https://raw.githubusercontent.com/Olshansk/rss-feeds/main/feeds/feed_anthropic_research.xml) 200 | 218 | [对齐方法](https://www.anthropic.com/research/aligning-claude) · 2026-12-21 |
| [新闻](https://raw.githubusercontent.com/Olshansk/rss-feeds/main/feeds/feed_anthropic_news.xml) 200 | 301 | [更新 Claude 宪法](https://www.anthropic.com/news/updating-claudes-constitution) · 2026-12-21 |

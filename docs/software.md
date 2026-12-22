# 版本、论文与模型

在 Folo 的「设置 → 订阅源」导入 [software.opml](software.opml)。也可以在本地登录后将文件作为 XML 提交给 `POST /api/v1/import`。已导入起始包时会跳过三条相同地址，保留原有分组和阅读状态。首次刷新失败的来源在订阅源页面单独重试。

- **02 AI 软件**固定关注 vLLM、PyTorch 的 GitHub Releases 和 Hugging Face 博客。标签可能包含候选版本或内部构建。标题前缀显示完整标签，原题就是标签时只加「版本」。
- **06 主题发现**收录 arXiv 的 cs.AI 公告、热门模型、GitHub Trending 和 Hacker News。榜单只发现项目，不自动订阅各项目。[模型榜](https://github.com/hanishrao/trending-collection#api)和 [GitHub 榜](https://github.com/mshibanami/GitHubTrendingRSS)使用第三方公开 RSS，时效和覆盖范围取决于提供方。
- **今日精选**中相同标识只占一席，保留最新发现的一条。同仓不同标签分别保留。论文链接中的版本号或公告开头的版本号会显示在标题中。公告只说明替换而未给出版本号时，显示「论文修订」。到「全部动态」按来源查看引擎保留的各条报道，各自的已读和收藏状态互不影响。

`GET /api/v1/items` 和 `GET /api/v1/items/{id}` 返回展示标题、`original_title` 和 `software`。其中 `channel` 区分固定订阅和主题发现，`kind` 区分发布、博客、论文、模型、项目和社区，`key` 用于跨渠道匹配。论文各版共用 arXiv 编号，`version` 与 `revised` 区分修订。原文链接和引擎条目 ID 不变。主题发现时间见 `discovered_at`，首发时间留空。订阅里的摘要、评论链接和项目说明可在详情阅读，`content_status` 保持 `pending`，全文请打开原链接。未保存独立的论文全文历史。

## 脱敏样本

```powershell
uv run --frozen --project server python -m unittest discover -s tests -p test_software.py
uv run --frozen --project server python tests/native_software.py --bin-dir data
```

通过阅读 API 核对同题不同版本、标签中的斜杠、论文修订、模型和社区重复报道、保留有意义的查询参数。在[临时原生引擎](native-engine.md)通过 REST 导入订阅并暂停刷新，写入两次软件发布、两版论文和一条论文转发。全部动态有 5 条，精选有 3 条，详情均可读。使用回环端口 35457、38117、38107。

## Windows 联网试采

2026-12-22 UTC。下表前四列为 Windows 当前用户使用 PowerShell `Invoke-WebRequest` 读取各订阅 XML 的结果。最后一列为隔离 Miniflux 直连，08:40:46 本地 API 导入 7 条，重导跳过 7 条。首次刷新 5 条失败，失败时未取得上游 HTTP 响应，成功时引擎也不返回上游状态码。可用以下命令复测引擎链路。

```powershell
uv run --frozen --project server python tests/native_software.py --bin-dir data --online
```

| 时间 | 订阅入口 | HTTP / 条数 | 样例与 XML 正文情况 | 引擎入库 |
|---|---|---|---|---|
| 08:36:52 | [vLLM](https://github.com/vllm-project/vllm/releases.atom) | 200 / 10 | [v0.36.0rc1](https://github.com/vllm-project/vllm/releases/tag/v0.36.0rc1)，含版本说明片段 | 0，连接失败 |
| 08:36:54 | [PyTorch](https://github.com/pytorch/pytorch/releases.atom) | 200 / 10 | [viable/strict/1797924080](https://github.com/pytorch/pytorch/releases/tag/viable%2Fstrict%2F1797924080)，含版本说明片段 | 0，超时 |
| 08:37:01 | [Hugging Face](https://huggingface.co/blog/feed.xml) | 200 / 100 | [LFM3](https://huggingface.co/blog/LiquidAI/lfm3-dflash2)，仅链接与元数据 | 0，超时 |
| 08:37:01 | [arXiv](https://rss.arxiv.org/rss/cs.AI) | 200 / 0 | 空列表，无样例或正文 | 0，刷新成功 |
| 08:37:02 | [GitHub Trending](https://mshibanami.github.io/GitHubTrendingRSS/daily/all.xml) | 200 / 17 | [agentic-awesome-skills](https://github.com/sickn33/agentic-awesome-skills)，项目说明和 README | 17，已打开首条详情 |
| 08:37:03 | [Hacker News](https://news.ycombinator.com/rss) | 200 / 30 | [报道](https://www.comentr.com/aiml/01MAE52ZVHW781P059B8JC3B27)，仅评论链接 | 0，超时 |
| 08:38:07 | [热门模型](https://cdn.jsdelivr.net/gh/hanishrao/trending-collection@main/api/huggingface/daily/models.xml) | 200 / 20 | [DeepSeek-V4.1-Flash-1214](https://huggingface.co/deepseek-ai/DeepSeek-V4.1-Flash-1214)，仅榜单数据 | 0，连接失败 |

未另抓外站正文。arXiv 实际修订数据本次未覆盖。采集沿用 Miniflux 默认轮询，不改变服务网络配置。

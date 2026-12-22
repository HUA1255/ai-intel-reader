# 厂商正文缺失与恢复

在 Folo 打开 OpenAI、Anthropic 或 Alignment 文章。刚导入时只有摘要或链接，正文上方显示「打开原文」与「获取正文」。获取后仍可从同一位置打开官网或「更新正文」。两端使用相同的服务。关闭页面无需重新请求厂商，已有正文和修订留在本地服务。整源刷新结果在订阅管理里查看。

## 请求与状态

- Miniflux 负责订阅、调度、采集、已读和收藏。原生 2.3.6 的 `fetch-content` 对上游失败统一报 500，缺少 `Retry-After`。只有[已登记厂商](../server/publishers.py)的正文补齐用单次直接请求，沿用已验证的正文选择器。无需修改引擎抓取规则。其他订阅不走此路径。
- 点按钮调用 `POST /api/v1/items/{id}/fetch-content`。只允许登记的 HTTPS 主机，最多三次同主机 HTTPS 重定向，响应解压后最多 5 MiB。用 Beautiful Soup 选取正文、移除表单及非文章元素，将相对链接转为绝对地址，使用 nh3 清洗 HTML。正文为空或与摘要相同时报告失败。
- `GET /api/v1/items/{id}` 返回原链接和摘要。没有正文时 `content_status` 为 pending、failed 或 restricted。若旧版本可用，状态保持 ready，另有 `content_error` 和 `retry_at` 说明最近一次失败。新正文哈希变化才追加版本。成功后清除失败信息。修订可查 `GET /api/v1/items/{id}/revisions`。
- 401 和 403 暂停该条目，不自动重试。429 按秒数或 HTTP 日期限制同主机的正文请求，缺失或无效时等待一小时。超时、服务器错误和解析失败从 30 秒开始退避，上限一小时。时间到后可手动重试。失败状态与修订存放在同一 SQLite 库。整个来源失败时 `/api/v1/runs` 的 count 留空，不能据此推断没有新文。

## 脱敏样本

运行 `uv run --frozen --project server python -X utf8 -m unittest discover -s tests`。临时 SQLite 与虚构上游响应覆盖 403、429、重启后限流、超时后同一条目继续读、正文修订与收藏保留、5xx、解析失败、跨域重定向、响应过大、代码与表格、整源失败和空计数。

## Windows 联网试采

2026-12-22 UTC，隔离 Windows 原生引擎。分别按 [OpenAI](openai.md) 和 [Anthropic](anthropic.md) 的联网命令复验。下表 HTTP 为栏目页和正文补齐 API 的实测结果。OpenAI 数量取引擎中的栏目计数，Anthropic 取首屏导入数。每栏只抽一篇，均确认首发时间、同一条目 ID、收藏和正文。未在真实网站触发拒绝或限流。

| 栏目与时间 | 栏目页 / 补齐 HTTP | 条目 | 样例与结果 |
|---|---|---:|---|
| [OpenAI 工程](https://openai.com/news/engineering/) 08:18:29 | 200 / 200 | 26 | [Intelligent UI](https://openai.com/index/how-we-built-intelligent-ui) ready |
| [OpenAI 研究](https://openai.com/research/index/) 08:18:31 | 200 / 200 | 215 | [人类监督](https://openai.com/index/human-oversight-of-ai-research) ready |
| [OpenAI 新闻](https://openai.com/news/) 08:18:33 | 200 / 200 | 1,487 | [Voyager](https://openai.com/index/voyager) ready |
| [Anthropic 工程](https://www.anthropic.com/engineering) 08:18:02 | 200 / 200 | 24 | [迁移 API](https://www.anthropic.com/research/migrating-api-to-rust) ready |
| [Anthropic 研究](https://www.anthropic.com/research) 08:18:05 | 200 / 200 | 24 | [对齐方法](https://www.anthropic.com/research/aligning-claude) ready |
| [Anthropic 新闻](https://www.anthropic.com/news) 08:18:07 | 200 / 200 | 25 | [模型发布](https://www.anthropic.com/claude-opus-5-6-and-sonnet-5-6) ready |
| [Alignment](https://alignment.anthropic.com/) 08:18:10 | 200 / 200 | 54 | [预训练与对齐](https://alignment.anthropic.com/2026/pretraining-misalignment/) ready |

## 真实客户端复验

按[本机构建说明](../client/LOCAL.md)和[原生引擎说明](native-engine.md)准备依赖。以下命令在临时数据库上使用回环端口 35707、38708 和 38707。常规服务使用其他端口时，请用对应地址重新构建桌面端。

```powershell
pwsh -File scripts/windows/build-folo.ps1 -ServiceUrl http://127.0.0.1:38707
uv run --frozen --project server python -X utf8 tests/native_recovery.py --bin-dir data --online
```

脚本导入 OpenAI 官方 RSS，Web 和 Electron 各选一篇待补条目，使用快捷键 S 收藏后获取正文。Web 在第一次点击时模拟本地连接中断，第二次点击发出真实请求。验证段落与 API 正文一致，重新载入仍可阅读且收藏保留。本机截图位于 `client/apps/desktop/out/reader/*-recovery.png`，不随源码分发。

2026-12-22 08:27:49 UTC，[OpenAI RSS](https://openai.com/news/rss.xml) 导入 API 返回 200，核对 1,487 条。08:28:00 Chrome 打开 [Voyager](https://openai.com/index/voyager) 并取得 39,712 字符的正文 HTML。08:28:10 Electron 打开 [GPT-Ada 与物理研究](https://openai.com/index/gpt-ada-physics) 并取得 10,335 字符。两端刷新后正文、已读与收藏均保持。测试运行在 Windows，未验证 Mac。

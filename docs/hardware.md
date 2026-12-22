# 硬件厂商原文

在 Folo 的设置 → 订阅源，先导入[起始包](feeds.opml)，再导入[补充包](hardware.opml)。前者含 NVIDIA 开发者和 SK 海力士，后者增加 6 个入口，沿用「03 硬件与系统」。单独导入补充包也可以。Miniflux 负责订阅、刷新和保留。失败时可在同一页查看原因、暂停或重试。

在全部动态选择订阅或搜索主题。标题前缀标明厂商和类型。按标题、原始标签和栏目识别计算、GPU、CPU、存储、HBM、网络、服务器和数据中心，一篇可包含多个主题。业绩、产品、技术按标题关键词依次匹配，开发者栏目默认归为技术，其他未命中条目保留为动态。这些提示可能漏标或误判，不能据此生成财务指标。

已授权的调用方可查询下列接口。

- `GET /api/v1/items?topic=存储` 跨厂商查找。可组合 `source` 订阅 ID 或 `publisher` 厂商标识。主题检索也会命中标题、标签和正文。
- `GET /api/v1/items?publisher=cisco&section=datacenter` 只看 Cisco 数据中心。厂商与栏目对应关系见下表。
- `GET /api/v1/items?view=featured` 在今日精选内合并重复链接，忽略片段和 `utm_*`，保留版本等查询参数。命中多个已登记的硬件或社区订阅时优先打开厂商原文，`origins` 列出本次命中的订阅地址。全部动态与单条详情保留每条记录各自的 ID、原始链接、出处、已读和收藏。
- 详情中的 `original_title` 保留原题，`vendor` 和 `topics` 给出厂商和分类。订阅可能只给摘要或截断内容，先保留在 `summary`。`POST /api/v1/items/{id}/fetch-content` 按厂商域名与正文选择器补齐，复用原有正文清理、失败状态和修订。未取得正文时可打开原链接。

## 脱敏样本

`uv run --frozen --project server python -m unittest discover -s tests -p test_hardware.py` 通过 5 项本地 API 测试。覆盖六家厂商、跨来源筛选、摘要与正文区分、站外链接拒绝、补齐后检索、跟踪参数去重、版本区分和社区交叉发现。样本为虚构标题和内容，未使用真实个人数据。

## Windows 联网试采

按[原生准备](native-engine.md)备好依赖后运行下列命令。使用独立临时目录与回环端口 35458、38098、38018。退出时停止试验进程并删除临时数据库。

```powershell
uv run --frozen --project server python tests/native_hardware.py --bin-dir data --online
```

2026-12-22，UTC。仅从起始包导入两个厂商入口，再导入补充包。共保存 8 个，补充包重导跳过 6 个，7 个入口刷新成功，取得 170 条。HTTP 列为同机独立检查订阅地址的结果，Miniflux 未向应用透传成功响应码。条数为隔离引擎导入后按来源查询的结果。每个成功来源仅抽查第一篇，正文列为补齐 API 状态码及详情中清理后的 HTML 字符数。7 篇均为 ready，未核对每段原文，也未验证其余 163 篇全文。

| UTC | 厂商 / 栏目 | 订阅入口 | HTTP | 条数 | 原文样例 | 正文 |
|---|---|---|---|---:|---|---|
| 08:47:26 | nvidia / blog | [综合博客](https://blogs.nvidia.com/feed/) | 连接重置 | 0 | 无 | 未尝试 |
| 08:47:27 | amd / press | [AMD 公告](https://ir.amd.com/news-events/press-releases/rss) | 200 | 10 | [管理层调整](https://ir.amd.com/news-events/press-releases/detail/1309/amd-announces-executive-appointments-and-leadership-transitions-to-support-next-phase-of-growth) | 200，5892 |
| 08:47:30 | cisco / datacenter | [数据中心](https://blogs.cisco.com/datacenter/feed) | 200 | 9 | [存储网络交换机](https://blogs.cisco.com/datacenter/a-quantum-safe-foundation-for-storage-networking-cisco-mds-modular-platforms-and-64g-fabric-switches/) | 200，16742 |
| 08:47:33 | cisco / networking | [网络](https://blogs.cisco.com/networking/feed) | 200 | 9 | [广域网](https://blogs.cisco.com/networking/understanding-quantum-risk-and-the-role-of-pqc-in-the-wan/) | 200，10638 |
| 08:47:37 | dell / blog | [Dell 博客](https://www.dell.com/en-us/blog/feed/) | 200 | 20 | [AI 工作站](https://www.dell.com/en-us/blog/agentic-ai-and-you-sizing-an-ai-workstation) | 200，15308 |
| 08:47:38 | nvidia / developer | [开发者博客](https://developer.nvidia.com/blog/feed/) | 200 | 100 | [推理引擎](https://developer.nvidia.com/blog/run-any-inference-engine-in-its-own-container-with-a-more-modular-dynamo/) | 200，24449 |
| 08:47:41 | sk-hynix / newsroom | [SK 海力士](https://news.skhynix.com/feed/) | 302 → 200 | 10 | [HBM 平台](https://news.skhynix.com/en/hbm-stco-in-iedm-2026/) | 200，26595 |
| 08:47:44 | intel / press | [Intel 公告](https://www.intc.com/news-events/press-releases/rss) | 200 | 12 | [投资者会议](https://www.intc.com/news-events/press-releases/detail/1788/intel-corporation-to-participate-in-upcoming-investor) | 200，2522 |

08:47:44–46 以主题查询，计算 75、存储 15、网络 25、服务器 11、数据中心 54、业绩 4，命中可重叠。NVIDIA 综合博客未取得 HTTP 响应，已保存失败状态，开发者博客可独立阅读。另于 08:42 探查时，[Intel 新闻室](https://newsroom.intel.com/feed/) 返回 301 指向 404 处理页，[Lenovo Press](https://lenovopress.lenovo.com/rss) 返回 302 指向区域检查，[Supermicro](https://ir.supermicro.com/news/default.aspx) 与 [HPE](https://investors.hpe.com/news-and-events/news-releases/default.aspx) 返回 403。未继续采集这些入口，未将它们写入补充包。

# 来源策略与验证清单

从 [五组 16 个订阅源](feeds.opml) 导入。OpenAI 使用[官方 RSS](openai.md)，其他实验室栏目可用第三方聚合源发现文章，保留厂商原文链接。检查更新时间和栏目漏收，不把列表条目当成全文。重导相同文件不新增副本。

每类先跑通一个来源，记录最后成功时间、近期新增、正文取得比例和失败原因。RSS 和 Atom 沿用 Miniflux 默认调度。表中频率只适用于引擎未覆盖的独立采集任务，遵守来源条款、缓存与限额。

| 优先级 | 入口和采集对象 | 建议首次策略 |
|---|---|---|
| P0 | OpenAI [工程](https://openai.com/news/engineering/) / [研究](https://openai.com/research/index/) / [新闻](https://openai.com/news/) | 优先订阅 RSS，覆盖不足时补查站点地图或可访问栏目，按文章 URL 区分首发和修订 |
| P0 | Anthropic [工程](https://www.anthropic.com/engineering) / [研究](https://www.anthropic.com/research) / [新闻](https://www.anthropic.com/news) / [Alignment](https://alignment.anthropic.com/) | 单独导入 [Alignment](alignment.opml)。聚合源不可用时可补充[主站目录](anthropic.opml)，见[用法与 Windows 试采](anthropic.md) |
| P1 | [vLLM](https://github.com/vllm-project/vllm/releases.atom)、[PyTorch](https://github.com/pytorch/pytorch/releases.atom)、[Hugging Face](https://huggingface.co/blog/feed.xml)、arXiv、GitHub Trending、Hacker News | 导入[软件与论文订阅包](software.opml)，[区分版本、论文修订与主题发现](software.md) |
| P1 | NVIDIA 开发者与 SK 海力士在起始包，另导入[硬件补充包](hardware.opml)跟踪 NVIDIA 综合博客、AMD、Intel、Cisco 和 Dell | [厂商栏目、主题检索与 Windows 试采](hardware.md)，区分技术、产品与业绩公告 |
| P1 | [中文财经与科技热榜、RSS、主题搜索](discovery.md) | 热榜每 30 分钟，搜索每日。榜单只保留命中关注范围的条目及排名时间，搜索供应商缺失时单独停用 |
| P1 | [台积电月营收](https://investor.tsmc.com/schinese/monthly-revenue/2026)、[SEC EDGAR](https://www.sec.gov/search-filings/edgar-application-programming-interfaces)、[UN Comtrade](https://comtradeplus.un.org/)、[GDELT 与贸易查询](industry.md) | 每日检查披露，贸易按月更新。月报按年份发现，跨年切换。注册企业别名、证券标识和报告期 |

## 管理订阅与查看刷新

打开 Folo 的设置 → 订阅源，或点击订阅栏的加号。填写公开 RSS 或 Atom 地址，分组可选。导入 OPML 时，新增、跳过、导入失败、首次刷新失败分开计数。已保存但首次刷新失败的来源可单独重试。导出只包含可迁移的公开订阅。暂停会保留历史文章，仍由引擎按原策略清理。确认删除订阅会一并删除该订阅的文章与收藏。

| 阅读器接口 | 行为 |
|---|---|
| GET /api/v1/sources | 上次检查、下次检查、暂停和错误。引擎未提供的时间留空。检查时间不代表抓取成功 |
| POST /api/v1/sources | 接受 url 和可选的 category，复用 [OPML 迁移](opml.md)的去重和结果报告 |
| PATCH /api/v1/sources/{id} | paused 取布尔值。刷新期间的启停和删除返回 409 |
| DELETE /api/v1/sources/{id} | 由 Miniflux 删除，成功返回 204 |
| POST /api/v1/sources/{id}/refresh | 返回 202 和 task_id，同一来源正在运行时返回原任务。暂停时返回 409 |
| GET /api/v1/runs | 最近 100 个阅读器任务，可用 source 参数筛选。包括手动刷新、导入后的首次刷新、补充目录采集。普通 RSS 的引擎自主轮询状态见来源列表 |

阅读器以单进程运行，同一进程内按来源共享任务。启动时把中断的任务标为失败，随即检查[补充目录](anthropic.md)，之后每分钟仅检查独立适配器是否到期。到期任务依照已保存的游标和限流时间恢复。RSS 与 Atom 的轮询及清理仍由 Miniflux 负责。核对本次原生启动脚本、配置和服务端代码，均未指定 Miniflux 轮询或清理参数。

在[原生准备](native-engine.md)和[双端构建](../client/LOCAL.md)后，从仓库根目录依次运行下列命令。第一条使用隔离端口 35438、38088、38008。最后一条会启动 Chrome 与 Electron，在临时目录中验证订阅栏入口、暂停与恢复、刷新、导入、导出文件内容和删除。测试用 example.invalid 稳定触发网络失败，不依赖厂商站点可用。

~~~powershell
uv run --frozen --project server python tests/native_sources.py --bin-dir data
uv run --frozen --project server python -m unittest discover -s tests
uv run --frozen --project server python scripts/windows/start-reader.py --test
~~~

## 参考实现与差异

- [Agents Radar 官网发现](https://github.com/duanyytop/agents-radar/blob/master/src/web.ts) 与 [项目搜索](https://github.com/duanyytop/agents-radar/blob/master/src/trending.ts) 分开。其 OpenAI 逻辑仅取元数据，不能承诺全文。Mac 调研时两家部分入口返回 403，Windows 需分别实测。若整个入口失败，标为来源不可用，不能误报零更新；已知链接才可保留元数据。
- [TrendRadar 配置](https://github.com/sansan0/TrendRadar/blob/master/config/config.yaml) 将热榜、RSS、主题搜索拆开。独立实现这些接口。OpenCode Go 的模型能力不等于联网搜索能力，避免默认绑定付费搜索。
- [HORUS 调度](https://github.com/carbon-evolution/horus/blob/main/etl/flows.py) 按行业选择来源，[企业新闻](https://github.com/carbon-evolution/horus/blob/main/etl/sources/company_news.py) 按企业补充检索。样例数据和推断关系不能混入真实采集结果。

## 开发验证

每个适配器保留脱敏最小样本，覆盖空列表、重复、更新、缺字段、限流与解析变化。另做一次联网试采，记录时间、入口、状态码、条目数、原文样例链接和正文状态。固定样本通过与真实网络通过分开报告。遇拒绝访问时遵守站点限制，改查允许的公开入口或记录待恢复。普通订阅由引擎导入，独立接口按需回填近 30 天，来源不足时标明可见范围，历史任务不得挤占新增轮询。

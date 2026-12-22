# 台积电月报与 SEC 披露

Miniflux 保存文章，无法按申报编号、报告期和单位查询本次原始数值与前次修订。披露适配器使用阅读器现有调度、任务记录和应用 SQLite 库，和文章清理相互独立。参考了 [HORUS 的 SEC 适配器](https://github.com/carbon-evolution/horus/blob/7510c9f0115ab668ce670bb366dd813442ada722/etl/sources/sec_facts.py)（MIT）的标签和期间筛选思路。独立实现，未复制其代码或样本。

## 启用与查询

默认关闭。根据需要在 Windows 前台启动阅读器前设置进程环境变量，例如 `$env:AI_READER_FILINGS = "twse"`。多个入口用逗号分隔。需要代理时由运行者显式设置 `AI_READER_FILINGS_PROXY`，仅传给披露请求，不修改系统网络配置。服务进程要能取得相同环境变量。该配置和 SEC 身份均不进入任务、返回数据或日志。

| 名称 | 内容和前提 |
| --- | --- |
| twse | [台湾证券交易所公开月报](https://openapi.twse.com.tw/v1/opendata/t187ap05_L)，按公司代号 2330 取当月营收。依据[政府开放资料及授权](https://data.gov.tw/dataset/18420)保留新台币千元。接口是滚动表，历史通过本地观测保留，另附报告年份的官网表链接 |
| tsmc | 台北当年与上一年的[合并月营收](https://investor.tsmc.com/schinese/monthly-revenue/2026)，新台币百万元，跳过总计。仅在符合[站点使用条件](https://www.tsmc.com/english/legal_and_trademark)且获准访问时启用。受限时可独立使用 twse |
| sec | [EDGAR Company Facts](https://data.sec.gov/api/xbrl/companyfacts/CIK0001046179.json)。按[SEC 自动访问要求](https://www.sec.gov/about/webmaster-frequently-asked-questions)设置 `AI_READER_SEC_USER_AGENT`，填真实名称、空格和联系邮箱。没有身份时不发请求。只取 CIK 0001046179 的 ifrs-full:Revenue，20-F 或 20-F/A、FY、335 至 395 天。按报告起止日区分比较期，不以申报年份覆盖往年 |

每天检查一次。启动后检查到期任务，运行中触发同源刷新复用原任务。HTTP 401、403 暂停，429 遵守 Retry-After，其他失败一小时后再试。受限原因解除后可手动恢复。结果保留上次成功时间。空响应、解析异常不会替换已保存的结果。

- 带阅读授权请求 `GET /api/v1/observations?company=TSM&metric=revenue&period=2025-12`。企业接受台积电、台積電、TSMC、TSM、2330、CIK。报告期按 YYYY 或 YYYY-MM 精确匹配。可再按 source、unit、basis 筛选。limit 默认为 50，最大 100。按本地写入顺序倒序排列，继续请求时保留筛选条件并传入上页的 next_cursor。
- items 每条包含报告起止日、企业、证券代号、单位、币种、口径、原值字符串、披露日和原始链接。缺失为 null。月表无单月公告日期，出表日期单列在 details.generated_on。SEC 的 published_at 取 filed，申报表、编号和标签在 details 内。相同口径下的不同申报以及同一证据内容更正均追加 revision，重复采集不追加。版本号表示本地收录次序，比较期再披露也可能同值。
- sources 给出各入口状态。管理授权可调用 `POST /api/v1/observations/twse/refresh`（替换为已启用的入口名），返回 202 和 task_id，在 `GET /api/v1/runs` 中核对。

## 固定样本

运行 `uv run --frozen --project server python -m unittest discover -s tests -p test_filings.py`。测试使用临时应用库、虚构身份和模拟 HTTP 响应，经应用生命周期和授权 API 验证跨年、证券识别、修订重放、币种、缺数、限流和失败保留。生产入口不加载样本。

## Windows 联网试采

下列时间均为 2026-12-22 UTC。原始响应只用于当次核对，未提交抓取库。

| 时间 | 入口及结果 | 样例与正文 |
| --- | --- | --- |
| 08:46:50–51 | [2025](https://investor.tsmc.com/schinese/monthly-revenue/2025)、[2026](https://investor.tsmc.com/schinese/monthly-revenue/2026) 均 HTTP 403 | 各 0 条。仅得访问验证页，未取得月表，未尝试绕过 |
| 08:46:54、08:54:09 | [交易所月表](https://openapi.twse.com.tw/v1/opendata/t187ap05_L) HTTP 200。1090 条中命中 1 条，使用本机会话网络环境和临时应用库再次经调度及授权查询通过 | 2330，资料年月 11511，出表 1151217，取得完整结构化数据。2026 年 11 月为 561906541 千 TWD，换算取整与[官网原表](https://investor.tsmc.com/english/monthly-revenue/2026)的 561,907 百万一致 |
| 08:54:09、08:55:53 | [SEC](https://data.sec.gov/api/xbrl/companyfacts/CIK0001046179.json) 缺少可用实名联系配置，未发请求，无 HTTP 状态码 | 0 条。任务显示 restricted，未取得接口正文 |
| 08:55:53 | 隔离 Windows 前台启动器，未配置代理，交易所直连网络失败，无 HTTP 状态码 | 0 条。验证开关、401、受限信息和进程退出。未验证正式服务或显式代理下的前台联网 |

另通过网页核对，和上表中的本机自动试采分开。台积电[2025 年 12 月表](https://investor.tsmc.com/english/monthly-revenue/2025)为 335,003 百万新台币，[次年 1 月 9 日公告](https://pr.tsmc.com/english/news/3278)同时标明 TWSE 2330 与 NYSE TSM。SEC [申报索引](https://www.sec.gov/Archives/edgar/data/1046179/000162828026025362/0001628280-26-025362-index.htm)为 2026-04-16，编号 0001628280-26-025362。[20-F 原表](https://www.sec.gov/Archives/edgar/data/1046179/000162828026025362/tsm-20251231.htm)截至 2025-12-31 的合并净营收为 3,809,054.3 百万新台币，同时列示 121,423.5 百万美元。此处仅为独立核对，未把网页数字填入应用。

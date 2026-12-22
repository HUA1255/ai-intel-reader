# 按企业查贸易背景和新闻

阅读器用[已有企业别名和观测](filings.md)关联台积电，避免为每个别名重复入库。Miniflux 的订阅列表没有贸易报告期和海关口径，也不能按 GDELT 的发现时间回查。两类查询复用应用库和采集调度。参考了 HORUS 对[商品代码](https://github.com/carbon-evolution/horus/blob/7510c9f0115ab668ce670bb366dd813442ada722/etl/sources/comtrade.py)及[新闻别名](https://github.com/carbon-evolution/horus/blob/7510c9f0115ab668ce670bb366dd813442ada722/etl/sources/company_news.py)的处理思路（MIT），独立实现，没有复制代码或样例。

## 启用和查询

默认关闭。启动 Windows 前台阅读器前可设置进程环境变量 `$env:AI_READER_INDUSTRY = "comtrade,gdelt"`，也可只填其中一个。可沿用 `AI_READER_FILINGS_PROXY`。请按 [UN Comtrade 使用条件](https://comtrade.un.org/licenseagreement.html)和各新闻来源许可使用数据。接口须带阅读授权。

- `GET /api/v1/observations?company=2330&metric=trade_value&period=2026-09` 查询贸易背景。来源为 comtrade，企业字段仅用于关联，`details.scope=industry`。指标表示美国从全球进口集成电路的月度金额，不能推断台积电的出口、订单或营收。按 [UN Comtrade 公开预览](https://comtrade.un.org/en/api-docs)核对美国 842、伙伴和第二伙伴 0、进口 M、HS 8542、海关 C00、运输方式 0。保留原字段 primaryValue（USD）、汇总和报告标志，未知发布日期留空。每月取 UTC 当月往前第三个月，为发布延迟预留时间。单次仅查询一个月，不回填更早月份。相同月份更正追加版本。
- `GET /api/v1/company-news?company=TSMC&period=2025-12` 按 [GDELT DOC 2.0](https://blog.gdeltproject.org/gdelt-doc-2-0-api-debuts/) 记录时间 seen_at 的 UTC 月查询，省略 period 可查全部。每天取过去两天最新 75 条候选，按标题核对 TSMC 或中英文名称，忽略单独的 TSM 和数字代码。按规范网址去重，保留原网址 url、标题 title、语言 language 和本地发现时间 discovered_at。接口不提供可靠首发日，published_at 留空。新闻仅保存发现信息，点击原文链接阅读。新闻和热度均不写入指标。
- 两个接口均返回 items、next_cursor 和 sources。默认每页 50 条，limit 最大 100，下一页带回相同筛选和 cursor。来源状态给出上次成功时间、脱敏错误和下次尝试时间。启用后可通过 `POST /api/v1/observations/comtrade/refresh` 或 `POST /api/v1/observations/gdelt/refresh` 手动刷新，在 `GET /api/v1/runs` 核对 task_id。401 和 403 暂停，429 遵守 Retry-After，未给时默认一小时。失败保留历史，不加载样本。GDELT 受限期间可从已有产业链报道订阅读取新闻，来源单独标明。

## 固定样本

在仓库根目录运行 `uv run --frozen --project server python -m unittest discover -s tests -p test_industry.py`。测试使用临时应用库、虚构授权和模拟供应商响应。覆盖别名、证据链接、月份、零与缺失、修订、错误口径、重放、新闻去重与分页、拒绝访问、限流及保留上次结果。

## Windows 联网试采

2026-12-22 UTC，使用当前会话网络环境。联网取数与上面的固定样本分开，未提交抓取库。

| 时间 | 入口与结果 | 样例和正文 |
| --- | --- | --- |
| 08:59:43、09:00:05 | UN Comtrade 公开预览传入多个月份，HTTP 400，0 条 | 仅错误信息，确认每次限一个月 |
| 09:00:11、09:02:27–32 | [UN Comtrade 单月预览](https://comtradeapi.un.org/public/v1/preview/C/M/HS?period=202609&reporterCode=842&flowCode=M&partnerCode=0&partner2Code=0&cmdCode=8542&customsCode=C00&motCode=0) HTTP 200，1 条。随后临时应用库经调度和授权查询同样返回 1 条 | 取得完整结构化记录。2026 年 9 月美国自全球进口 HS 8542，primaryValue 为 5284279966.0 USD，H6 汇总值 |
| 08:59:46 | [GDELT DOC 新闻列表](https://api.gdeltproject.org/api/v2/doc/doc?query=%28TSMC+OR+%22Taiwan+Semiconductor+Manufacturing%22%29&mode=artlist&format=json&timespan=2d&sort=datedesc&maxrecords=75) HTTP 429，0 条 | 已停止本轮请求，未取得新闻样例或正文。未验证联网成功解析或原站正文可用性 |

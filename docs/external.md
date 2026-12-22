# 外部程序只读查询

按 [服务配置](service.md) 设置独立的 `AI_READER_READONLY_TOKEN`。未设置时不开放外部授权。只读令牌与个人令牌相同时服务拒绝启动。仅将只读令牌交给调用程序，使用 HTTP 请求头 `Authorization: Bearer <只读令牌>`，不要放在 URL 中。订阅器需支持自定义请求头。

以下均为 `/api/v1` 下的 GET 请求。缺少或无效授权返回 401。只读端访问个人数据、管理功能或写入接口返回 403。参数或游标无效返回 422。引擎不可用时保留进度并稍后重试。

| 路径 | 只读程序可见的内容 |
|---|---|
| `/feed.xml` | RSS 2.0 最新标题、原文链接和条目 ID。支持来源 ID `source` 和条数 `limit`。跳过无可用原文链接的条目 |
| `/items` | 按发现时间、ID 倒序的条目元数据。支持 `source`、`publisher`、`section`、`q`、`topic`、`since`、`until`、`timezone`、`limit`、`cursor`、`after`，视图固定为 `all` |
| `/items/{id}` | 元数据、可用的原文正文或来源摘要，缺失条目返回 404 |
| `/observations`、`/company-news` | [指标与企业新闻](industry.md)，不含采集任务状态。使用各自的 `next_cursor` 分页 |

`limit` 默认为 50，范围为 1–100。条目的 `since` 和 `until` 按首发日期筛选，包含两端，时区默认 UTC。外部 `q` 与 `topic` 是临时关键词，在标题、作者、厂商、正文或来源摘要中匹配，不检索本地订阅显示名。禁止按已读、收藏、稍后读、个人专题或精选结果筛选。

## 增量拉取新文章

1. 首次请求例如 `GET /api/v1/items?publisher=openai&limit=20`。暂存第一页的 `checkpoint`。
2. 有 `next_cursor` 时，将其作为 `cursor` 请求下一页，保留原筛选和本轮的 `after`。所有游标按原样进行 URL 编码。翻页期间新发现的文章留到下轮。
3. 收到 `next_cursor: null` 且整轮成功保存后，才将暂存的 `checkpoint` 用作下轮的 `after`，去掉 `cursor`，从第一页开始。若检查点为空，下一轮省略 `after`。中断后可按旧检查点重试，用条目 ID 幂等保存。

每组筛选单独记录进度。增量按新发现的条目计算，正文修订和删除不单独推送。首次接入只能读取引擎当前保留的条目。

## 回环验证

在仓库根目录执行 `uv run --frozen --project server python tests/native_external.py --bin-dir <原生程序目录>`。使用临时数据库、虚构令牌、固定 Atom 样本和回环端口 35427、38027、38127，验证权限、个人状态隔离、RSS、筛选绑定和两轮分页期间插入新文。管理与写入拒绝另见 `uv run --frozen --project server python -m unittest tests.test_reader`。

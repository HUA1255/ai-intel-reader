# 从热榜和搜索确认新来源

打开 Folo 的设置 → 订阅源 → 发现新来源。每个候选域名下列出原文链接、入口、原名次和本地采样时间。查阅链接不会添加订阅。找到该域名提供的公开 RSS 或 Atom 后，填入完整地址并点「确认订阅」。同一域名只需确认一次。没有可用订阅时可以保留候选或点「不再提示」。该决定保存在阅读器数据库中，后续采样和重启都不会再次推荐。仍可通过普通订阅表单手动添加。使用不同域名的 RSS 也走普通表单。

## 在服务端启用

三项均为运行环境配置。默认不对外发出发现请求。需要开启时，在启动服务前设置对应变量。只启用热榜不需要搜索配置。修改配置在下次启动时生效。

| 变量 | 值与作用 |
| --- | --- |
| `AI_DISCOVERY_HOT` | `1` 启用 IT 之家日榜和新浪财经点击榜。两个入口各自每 30 分钟调度 |
| `AI_DISCOVERY_SEARCH` | `algolia` 每天向 HN Algolia 查询一次。留空或未识别的供应商停用搜索 |
| `AI_DISCOVERY_TOPIC` | 公开搜索词，默认 `GPU`，取前 100 个字符。会传给搜索服务，勿填私密信息 |

Miniflux 继续负责普通订阅。启用的发现入口可各自点「立即采集」。采集只访问固定的 HTTPS 列表，不跟随跳转，不加载候选正文。限流时遵守 Retry-After，拒绝访问后停止自动检查。网络与格式错误保留上次结果，在下一调度周期重试。入口恢复后可手动重试。IT 之家读取当前日榜，新浪财经取上海日期当天点击量前 20，HN 取搜索结果首屏，序号表示按时间排序的位置。只覆盖当前可见结果，不提供历史排行回填。

标题须命中 AI、模型、计算、硬件或数据中心相关词，规则在 [discovery.py](../server/discovery.py)。搜索标题还必须包含搜索词，忽略大小写。每个入口按原链接去重，保留最新名次与采样时间，同标题的不同链接及不同渠道分别记录。成功采样时清理超过 30 天的命中记录，已处理域名的决定独立保留。已订阅的网站与订阅地址所在域名不会提示。

| 授权接口 | 结果 |
| --- | --- |
| GET /api/v1/discovery | 各入口最近成功时间、下次检查时间和错误，按域名分组的候选 |
| POST /api/v1/discovery/{channel}/refresh | `ithome`、`sina` 或 `algolia`。返回 202 和任务 ID，可在 /api/v1/runs 核对命中数。未启用时返回 409，限流等待期返回 429 |
| POST /api/v1/discovery/{domain}/reject | 不再提示该域名，成功返回 204 |
| POST /api/v1/discovery/{domain}/subscribe | 正文与添加订阅相同，`url` 必须与候选域名一致。复用订阅导入和首次刷新报告。首次刷新失败时订阅仍已保存 |

## 固定样本

从仓库根目录执行。双端验收使用[独立构建](../client/LOCAL.md)，构建时传入 `-ServiceUrl http://127.0.0.1:18119`。仅使用临时数据和回环端口 15519、18219、18119，支持 `--bin-dir` 指定原生程序目录。虚构的 .invalid 订阅仅验证明确确认后保存，无法获取正文。

~~~powershell
uv run --frozen --project server python -m unittest discover -s tests -p test_discovery.py
uv run --frozen --project server python tests/native_discovery.py
~~~

[脱敏样本](../tests/test_discovery.py)覆盖标题与链接过滤、排名变化、空列表与格式错误、拒绝后重启、确认前鉴权、失败与限流、独立调度。搜索关闭或限流时，热榜和固定源仍可刷新。双端脚本从原订阅栏进入，分别检查原文链接、拒绝和确认，再核对服务端订阅。

## Windows 联网试采

2026-12-22 使用临时数据库运行实际适配器。下表按 UTC 记录。均为列表元数据，每个入口都未请求或保存文章正文，未创建订阅。条目数为过滤前总数与过滤去重后的命中数。HN 搜索接口偶有返回标题不含搜索词的结果，已在本地二次检查。

| 时间 | 入口 | HTTP | 总数 → 命中 | 原文样例 |
| --- | --- | --- | --- | --- |
| 09:01:03 | [IT 之家日榜](https://www.ithome.com/) | 200 | 12 → 7 | 第 1 名，[DeepSeek 计费消息](https://www.ithome.com/1/045/360.htm) |
| 09:01:03 | [新浪财经汇总日榜](https://top.finance.sina.com.cn/ws/GetTopDataList.php?top_type=day&top_cat=finance_0_suda&top_time=20261222&top_show_num=20&top_order=DESC&js_var=all_1_data&get_new=1) | 200 | 20 → 3 | 第 9 名，[英伟达员工信](https://finance.sina.com.cn/stock/usstock/c/2026-12-22/doc-inkeyaue2701782.shtml) |
| 09:01:12 | [HN Algolia 搜索 GPU](https://hn.algolia.com/api/v1/search_by_date?tags=story&query=GPU&restrictSearchableAttributes=title) | 200 | 20 → 1 | 第 8 条，[NVIDIA B200 GPU 报道](https://www.tomshardware.com/tech-industry/semiconductors/foxconn-fires-subsidiary-employees-for-stealing-nvidia-b200-gpus-ingrasys-workers-accused-of-lifting-hundreds-of-chips-and-selling-them-in-china) |

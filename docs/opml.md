# T01 五组订阅迁移

## 使用

在运行[本地 API](native-engine.md) 的节点上，从仓库根目录运行下面的 PowerShell 命令。需要读者会话，使用环境已注入的授权。只有导入会修改订阅。公开来源首次刷新需要联网，连接受限时可能需要等待数分钟。

```powershell
$api = 'http://127.0.0.1:18000/api/v1'
$headers = @{ Authorization = "Bearer $env:AI_READER_TOKEN" }
$report = Invoke-RestMethod -Uri "$api/import" -Method Post -Headers $headers -ContentType application/xml -InFile docs/feeds.opml
$report | ConvertTo-Json -Depth 4
Invoke-RestMethod -Uri "$api/sources" -Headers $headers | Select-Object -ExpandProperty sources | Group-Object category
$file = Join-Path $env:TEMP ("feeds-" + [guid]::NewGuid() + ".opml")
Invoke-WebRequest -Uri "$api/export" -Headers $headers -OutFile $file
$file
```

仅导入可信的公开 HTTP(S) 订阅。文件须为 UTF-8 OPML，不含 DTD，最大 1 MiB。使用标题、最近一级分组和 xmlUrl，忽略上传文件中的代理、抓取规则及其他引擎设置。导出包含可迁移的公开订阅，排除未通过地址校验的来源及引擎扩展字段。请勿在标题或地址中填写凭据。采集和重定向由 Miniflux 处理，联网时保持私网访问关闭。

结果的每一项含 title、category、url，失败项含 reason。无效地址不回显。

| 字段 | 含义 |
| --- | --- |
| added | 本次新增的订阅。即使刷新失败也会保留，仍可导出 |
| skipped | 地址已存在或在本批中重复，保留原分组，不再刷新 |
| failed | 地址无效或引擎导入失败 |
| fetch_failed | 新增后首次刷新未成功的子集。统计输入条数时只加前三项 |

## 复测

按[原生验证说明](native-engine.md)准备引擎。下面两条命令各建独立的临时数据库，使用回环端口 25432、28080 和 28000，禁用引擎私网访问。默认用保留域名 example.invalid 触发预期的解析失败，加 `--online` 才请求[随附订阅包](feeds.opml)的公开来源。可加 `--bin-dir` 指定准备好的二进制目录。

```powershell
uv run --frozen --project server python -X utf8 tests/native_opml.py
uv run --frozen --project server python -X utf8 tests/native_opml.py --online
```

2026-12-22 Windows 原生 Miniflux 2.3.6 与 PostgreSQL 17.9 实测。直接调用引擎 `POST /v1/import` 两次均返回 201 和整批成功消息，订阅仍为 16 条，文章 0 条。依据[上游实现](https://github.com/miniflux/v2/blob/a5ff7e7430ac37b1586fc1497ce640cf74ac258c/internal/reader/opml/handler.go)，引擎导入跳过重复地址，创建订阅时不会立即采集。应用逐条交给该接口，在单个 API 进程内依次核对和写入，随后仅对新增来源调用刷新。同一主机串行，最多四个主机同时刷新。仍沿用引擎定时调度和清理。

| 分组 | 新增 | 首次刷新未成功 |
| --- | ---: | --- |
| 01 实验室博客 | 4 | OpenAI 新闻与开发者博客，Anthropic 工程、研究、新闻均连接失败 |
| 02 AI 软件 | 4 | Hugging Face 超时，vLLM、PyTorch 连接失败 |
| 03 硬件与系统 | 3 | 无 |
| 04 产业链报道 | 3 | The Next Platform 无法识别订阅格式 |
| 05 中文快讯 | 2 | 无 |

首次新增 16、跳过 0、导入失败 0，首次刷新失败 8。重导新增 0、跳过 16、导入失败 0，未再次刷新。来源列表和导出的分组、地址逐项匹配输入。刷新结果仅反映本次网络和引擎返回状态，未逐篇核实正文完整性。

混合样本中，缺地址、回环地址、含令牌或密码的地址分别报告导入失败，保留域名订阅成功后另报首次刷新失败。两个请求同时提交同一新地址，合计新增一次、跳过一次、刷新失败一次。以上验证覆盖 API 和引擎，客户端操作另行联调。

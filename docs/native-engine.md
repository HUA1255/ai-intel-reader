# T01 原生采集与查询验证

在 Windows 11 专业版 x64 10.0.26300、Python 3.12.13、uv 0.12.3 下实测。运行入口需要 Python 3.11+、uv、curl.exe 和 tar.exe，工作目录为仓库根目录。

```powershell
python scripts/windows/prepare_native.py
uv run --frozen --project server python -m unittest discover -s tests -v
uv run --frozen --project server python tests/native_engine.py
```

准备脚本把归档、工具链、Go 模块缓存和引擎放入忽略的 data/，按 SHA-256 核对三个归档。下载中断后可再次运行。FastAPI、httpx 和 Uvicorn 版本由 server/uv.lock 固定。脚本不安装系统服务。跨 worktree 使用时，可跳过准备步骤并向 tests/native_engine.py 传入 `--bin-dir <已准备好的 data 目录>`。

## 样本和联调

联网迁移公开订阅另见[五组订阅迁移](opml.md)。它使用独立实例，不在回环 Atom 样本实例上导入公开来源。

- 每次运行创建独立的临时数据库目录。PostgreSQL、Miniflux、API 依次绑定 127.0.0.1 的 15432、18080、18000 端口。端口被占用时停止。测试提供独立回环 Atom 站点，只有测试引擎开启 FETCHER_ALLOW_PRIVATE_NETWORKS。固定测试凭据只适用于隔离样本，禁止接入个人数据或外部来源。
- 加 `--serve` 保留第二次启动后的进程。看到 `ready` 后用测试请求头 `Authorization: Bearer sample-reader-only` 访问 http://127.0.0.1:18000/api/v1/items 。按 Ctrl+C 结束，也可在启动时加 `--stop-file <尚不存在的文件路径>`，联调完成后在该路径创建文件，脚本会关闭进程并清除临时数据。切勿用强制终止父进程代替正常退出。
- API 单独启动命令为 `uv run --frozen --project server python -m uvicorn server.app:create_app --factory --host 127.0.0.1 --port 18000`。通过运行环境提供 AI_READER_TOKEN、MINIFLUX_URL（引擎根地址）、MINIFLUX_USERNAME 和 MINIFLUX_PASSWORD。当前授权面向单个本地读者，允许更新其阅读状态。
- 接口见[设计](design.md#本地接口约定)。本次支持来源列表、条目列表（source、limit、cursor）、详情和已读收藏写回。id 与 source 为十进制字符串。详情的 content 是引擎提供的 HTML，展示时仍视为外部数据。PATCH 只接受 read 或 starred 布尔值，写回后重新读取详情。

## 实测结果

| 操作 | 观察 |
|---|---|
| 空库与匿名请求 | 持有测试授权的读者得到空 items 和空游标。无授权访问列表或详情返回 401 |
| 通过 Miniflux 添加[固定样本](../tests/sample.atom)，再手动刷新 | 首次 2 条，刷新后仍为同样的 2 条，标识与发现时间稳定 |
| 停止并重新启动 PostgreSQL、Miniflux 和 API | 两个原文链接（含查询参数）和首次发布时间保留，UTC 时间分别为 2026-12-20 09:00 和 2026-12-21 10:30。详情保留 pre、code、table 和单元格 |
| 按来源每页取 1 条，重复设置已读和收藏 | 第二页恰好 1 条并结束，跨来源范围使用游标返回 422。直接向 Miniflux 查询可见已读和星标，未读 2 → 1。仅取消星标不改变已读，最后还原初始状态 |
| 引擎不可达 | 查询返回 503，已确认不存在的条目返回 404 |

## 引擎与依赖依据

采用 [Miniflux 2.3.6 源码](https://github.com/miniflux/v2/tree/a5ff7e7430ac37b1586fc1497ce640cf74ac258c)（Apache-2.0），使用 [Go 1.27.5](https://go.dev/dl/) 在 Windows 本机编译，配合 [EDB 的 PostgreSQL 17.9 x64 二进制包](https://www.enterprisedb.com/download-postgresql-binaries)。依赖留在开发机，不随仓库分发。

依据该版本的[配置源码](https://github.com/miniflux/v2/blob/a5ff7e7430ac37b1586fc1497ce640cf74ac258c/internal/config/options.go)和[默认值测试](https://github.com/miniflux/v2/blob/a5ff7e7430ac37b1586fc1497ce640cf74ac258c/internal/config/options_parsing_test.go)，默认轮询调度为 round_robin，轮询周期 60 分钟，清理周期 24 小时，已读和未读归档期限分别为 60 和 180 天。启动配置没有覆盖轮询和清理参数。本次验证使用手动刷新及进程重启，未等待定时清理周期、重启主机或安装 Windows Service。

## 引擎删除后的同步

Miniflux 负责决定何时删除文章。阅读器启动和后续调度时轮流核对有扩展记录的条目，每轮至多 100 个 ID。已读和未读列表只用于跳过确定存在的文章。列表遗漏时另查单篇，只有引擎返回该 ID 的 `removed`，或单篇接口返回 Miniflux 的 `404 {"error_message":"resource not found"}`，才清除关联数据。停用订阅、网络故障、鉴权失败和代理的错误页都不能触发删除。

- 登录后可调用 `POST /api/v1/me/sync`，无请求体时核对全部扩展记录。传入 `{"entry_ids":["1","2"]}` 时仅核对指定的 ID，每批最多 100 个，返回值如 `{"removed":["1"]}`。客户端登录、重连、切回窗口及前台定期同步时会核对本地副本，按确认删除的 ID 移除离线正文、收藏记录与搜索缓存。
- 服务端在一个 SQLite 事务里删除模型缓存、正文修订及失败记录、稍后读、阅读位置、专题关联和阅读反馈。搜索直接查询引擎和正文修订。模型用量、独立指标、专题定义和个人设置不受影响。迟到模型请求只允许更新原先预留的那一条缓存。
- 在仓库根目录运行 `uv run --frozen --project server python -m unittest tests.test_cleanup`，用本地样本和回环模型验证异常与并发。运行 `uv run --frozen --project server python tests/native_cleanup.py --bin-dir <原生程序目录>`，以临时库核对停用、经引擎删除订阅、服务重启和重复同步。使用回环端口 25424、28424、28024。按[客户端构建说明](../client/LOCAL.md)带 `-ServiceUrl http://127.0.0.1:28024` 构建后，可给测试命令加 `--client` 验证 Chrome 和 Electron。

Miniflux 2.3.6 拒绝通过 `PUT /entries` 将状态设为 `removed`。该分支用 HTTP 响应样本验证，真实引擎验证的是删除订阅后的结构化 404。未修改引擎表或等待自然清理周期。

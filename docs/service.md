# Windows 前台运行与常驻服务

## 启动个人阅读器

先在仓库根目录按[原生引擎](native-engine.md)准备程序，按[客户端说明](../client/LOCAL.md)做常规构建。后端开发可省略客户端构建，此时只有 API。Windows 终端执行以下命令即可启动，保持窗口打开。

```powershell
uv run --frozen --project server python scripts/windows/start-reader.py --dev
```

浏览器打开 http://127.0.0.1:18000 。终端仅在连接交互控制台时显示本次随机开发阅读令牌，重定向输出不含令牌。已有授权可以通过进程环境 AI_READER_TOKEN 传入，脚本不会回显它。AI_READER_READONLY_TOKEN 单独传递给 API，只读范围由查询接口控制。不要复用两种令牌。另开终端用同一命令将 `--dev` 换成 `--desktop` 可打开已构建的 Electron 客户端。

- 空库默认没有来源。首次需要联网采集时在 `--dev` 后加 `--import-feeds all`，会按顺序导入 [16 个起始订阅，含 OpenAI 官方 RSS](feeds.opml)、[Anthropic 官网栏目](anthropic.opml)和 [Alignment](alignment.opml)。只导入起始包用 `starter`，只导入两个补充包用 `official`。也可重复传入 `--opml <本地文件.opml>`。每包显示新增、跳过、导入失败和首次刷新失败的数量。导入走本地 API，重复地址跳过。下次不用再传导入参数，已有订阅仍会自动采集。
- 按 Ctrl+C 停止，等待进程全部退出。数据默认保存在 Git 忽略的 `data/reader/`。用 `--home <目录>` 切换到独立实例，请选只有当前用户可访问的目录。已有库缺少配套凭据时不会自动重置密码。隔离验证可传 `--ports 35414 38014 38114` 依次指定 PostgreSQL、Miniflux 和 API 的回环端口，传 `--bin-dir <目录>` 共用已准备的原生程序。传 `--stop-file <尚不存在的路径>` 后可创建该文件请求停止。
- 无参数与 `--test` 仍使用隔离的双端临时样本，退出删除临时数据。默认端口与个人服务相同，请分开运行。使用独立浏览器配置避免不同数据集的客户端缓存混用。

## 服务演练

[服务命令](../scripts/windows/service.py)使用 pywin32 311 实现 Windows 服务控制协议。运行版本由 server/uv.lock 锁定。一个服务按 PostgreSQL、Miniflux、API 的顺序启动，在 API 能授权查询引擎后报告运行。三者默认仅绑定 127.0.0.1 的 15432、18080、18000。服务启动不会打开浏览器、Electron 或自动导入订阅。普通 RSS 调度与清理由 Miniflux 决定，不继承外部引擎参数。

```powershell
uv run --frozen --project server python scripts/windows/service.py install
uv run --frozen --project server python scripts/windows/service.py status
```

除内部入口 host 外，所有管理动作默认输出 JSON 计划。status 只查当前服务状态，在运行时同时检查引擎和 API。仅运行且两项健康时退出码为 0。来源新鲜度与失败原因请登录后查看订阅管理或 `/api/v1/sources` 和 `/api/v1/runs`，进程健康不代表上游可访问。

## 获授权后的部署

下列变更须在有安装授权的主机由管理员执行。每次升级先停止并完成备份，保留原程序目录。不要使用映射盘、用户目录中的 Python 或开发检出直接安装。

1. 准备 `%ProgramFiles%\AIIntelCollector\releases\<版本号>`。按仓库相对路径放入 server/（排除现有虚拟环境）、scripts/windows/、构建好的 client/apps/desktop/out/web/、data/pgsql/ 和 data/miniflux.exe。保留客户端对应的源码下载与许可证。不要带入开发数据。保持 Program Files 默认权限，确认虚拟服务账户仅能读取和执行程序。
2. 在版本目录使用 Program Files 下的系统 Python 3.11+ 执行 `uv sync --frozen --project server --python <系统解释器绝对路径>`，后续使用该版本的 `server\.venv\Scripts\python.exe scripts/windows/service.py <动作>`。先检查演练输出。需要执行时再追加 `--apply`。
3. 首次 install 前通过临时运行环境提供 AI_READER_TOKEN，按需另设 AI_READER_READONLY_TOKEN。使用密码管理器生成至少 32 个可见 ASCII 字符的独立随机值，不要把令牌写入命令或文件。install 只注册或更新同名已停止服务，初始化受限目录和 DPAPI 加密的运行授权，再设置延迟自动启动和故障恢复。已有授权不会被重装覆盖。更新授权使用 configure，需要服务已停止。完成后清除管理员终端的临时授权。
4. start 启动，status 检查。stop 请求 API 和引擎依次退出，再停止 PostgreSQL。卸载用 uninstall，保留数据和配置。服务进程异常退出或连续三次健康检查失败会触发故障恢复计划，依次等待 10 秒、30 秒和 120 秒。主动停止不会请求重启。跨机访问按[节点说明](windows.md#从-mac-阅读和复制)另行配置受控 HTTPS 入口，脚本不修改防火墙或代理。

## 备份与恢复

维护命令、独立恢复与迁移失败演练见[离线备份、升级和回滚](backup.md)。从当前版本目录执行，保留旧版及其配套快照。

服务账户为 `NT SERVICE\AIIntelCollector`。服务运行根目录为 `%ProgramData%\AIIntelCollector`。开发模式则为 `--home` 指定的目录。两个模式的相对结构一致。

| 相对目录 | 权限与内容 |
| --- | --- |
| data/ | 服务可修改。cluster/ 为 PostgreSQL 17 集群，reader.sqlite 为 AI_READER_DB。两库连同 attachments/ 和 runtime.json 配对备份和恢复 |
| config/ | 服务只读。engine.dpapi 封装 PostgreSQL 管理员、Miniflux 库用户及 API 内部密码，access.dpapi 为服务阅读授权。正式安装用本机 DPAPI 配合 ACL，开发模式引擎凭据使用当前用户 DPAPI，无明文回退。不得放入普通备份 |
| logs/ | 服务可修改。reader.log 每 1 MiB 轮转，保留 5 份旧日志。记录启停和导入汇总，不保存子进程输出、正文、链接和口令 |
| backups/ | 仅管理员和 SYSTEM。快照应与活动数据目录隔离 |

停写并确认服务已停止后，维护工具可复用 [reader_runtime.py](../scripts/windows/reader_runtime.py) 的 `credentials(home)` 及 `with postgres(binaries, home, port, keys)`，只拉起隔离的数据库，不运行 Miniflux 或 API。使用 `DB_NAME`、`DB_USER`（均为 miniflux）和临时子进程环境 `PGPASSWORD=keys["database"]` 调用 pg_dump。不得把密码传给命令行或输出到日志。恢复到不同机器或不同实例时需另行配置凭据，尤其要使 Miniflux 已有账户 reader 与本机内部授权匹配。仅导入数据库不会重置该账户密码。恢复后以带授权的 API 查询核对条目、阅读状态及游标。

## 验证记录

2026-12-22，Windows 11 x64，Python 3.12.13，pywin32 311，PostgreSQL 17.9，Miniflux 2.3.6。

```powershell
uv run --frozen --project server python -X utf8 tests/native_service.py
uv run --frozen --project server python -X utf8 tests/test_service.py
```

使用临时目录和 35414、38014、38114 回环端口，实测随机授权启动、匿名拒绝、显式虚构授权查询、无效 OPML 导入报告、日志轮转、正常关闭及端口释放。第二次启动核对 PostgreSQL 系统标识未变。服务命令核对安装、重复安装、启停和卸载的演练输出，本机只读状态为未安装。未安装真实服务，未实测虚拟服务账户、ACL、开机无人登录、SCM 故障恢复、真实断网补采、跨机鉴权或 Mac 剪贴板。未使用本入口重新联网导入公开来源。

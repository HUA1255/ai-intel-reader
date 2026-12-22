# Windows 离线备份、升级和回滚

[维护脚本](../scripts/windows/maintenance.py)适用于按[服务说明](service.md)部署的单机实例。所有动作默认只打印计划。核对目标、授权与可用磁盘空间后，加 `--apply` 执行。命令失败会以非零状态退出，必须逐条检查。下列命令均从**变更前的版本目录**执行，保留该目录、配套 Python 环境、Miniflux 和 PostgreSQL 17。快照不包含程序副本。

## 停写和备份

正式服务需管理员和操作授权。先停止服务，确认状态为 stopped。前台实例用 Ctrl+C 正常退出，维护命令另加 `--home <实例根目录>`，如使用独立依赖则加 `--bin-dir <原生程序目录>`。停用其他直接访问数据库的工具。命令与日常启动共用实例独占锁，拒绝运行中的服务、前台进程和未正常停止的数据库。维护默认只用 127.0.0.1 的 35425 端口临时启动 PostgreSQL，可用 `--port` 更换。

```powershell
$python = ".\server\.venv\Scripts\python.exe"
$service = ".\scripts\windows\service.py"
$tool = ".\scripts\windows\maintenance.py"
& $python $service stop --apply
& $python $service status
& $python $tool backup weekly-01 --apply
& $python $tool verify weekly-01 --apply
```

快照名使用 1 至 64 个英文字母、数字、下划线或短横线，禁止重用。实例的 `backups/<快照名>/` 包含以下内容。

- `engine.dump` 由 pg_dump 自定义格式生成，使用 pg_restore 检查目录。条目、原文、已读收藏、订阅、条件请求进度和下一次轮询时间均属引擎库。
- `reader.sqlite` 使用 SQLite 备份接口复制并做 integrity_check。包含阅读位置、模板、补充采集进度和指标等应用数据。
- `attachments/` 对应实例 `data/attachments/`，仅在存在文件时备份。此处只放应用附件，不得放密钥或链接。
- `runtime.json` 记录上次启动时的回环端口和已知公开来源开关，供核对环境。不会自动变更网络配置。来源选择按原运行环境重新注入，身份、代理、密钥须另行配置。
- `manifest.json` 记录旧版本目录名、服务端代码、原生程序和快照文件的 SHA-256。校验只用于发现文件损坏或错配。只恢复可信、受访问控制的备份。

快照包含私人阅读数据和引擎内部账户记录，按敏感数据保管。日志和 DPAPI 授权文件不进快照。下述恢复要求原实例的本机 DPAPI 引擎凭据仍可用，不支持仅凭快照迁往新机器。备份中断时保留未完成目录，换新名称重试。完成备份且没有后续操作时，显式启动原服务。

[文章助手设置](reader-ai.md)保存在 `data/reader.ai.dpapi`。独立恢复不会复制此文件，启动副本前请核对服务环境变量，以免启用已有环境密钥。同一实例回滚时保留回滚前的当前设置，包含曾经清除密钥或停用助手的选择。

## 独立恢复

为目标选择原实例之外、仅当前管理员可访问的父目录。末级目录必须不存在。恢复会先核对清单、程序及文件摘要，再初始化独立集群，使用 pg_restore 单事务导入。新集群密码独立生成，已有 Miniflux 内部账户授权由原实例重新封装为当前用户 DPAPI。不会复制正式服务的阅读令牌。

```powershell
$copy = Join-Path $env:LOCALAPPDATA "reader-restore-01"
& $python $tool restore weekly-01 --to $copy --apply
& $python .\scripts\windows\start-reader.py --dev --home $copy --ports 35425 38025 38125
```

启动副本后原订阅会正常调度。只在允许相应网络访问时启动，纯离线演练使用下方本地样本。通过临时授权核对 `/api/v1/items` 的总条目、下一页及原文，`/api/v1/sources` 的订阅和下次采集时间，以及收藏、模板、阅读位置、指标。停止副本后再启动正式实例。

## 升级和失败处理

按服务文档准备完整的独立候选版本和 Python 环境，保持 PostgreSQL 17 同一主版本。先停写。upgrade 会创建新的配套快照，校验成功后才运行候选 Miniflux 迁移和应用初始化，最后调用候选版本的服务安装入口切换程序。前台模式仅迁移数据，使用当前 Python 及指定的共享原生程序，成功后从新版本目录启动。所有步骤均不自动启动服务。

```powershell
$new = Join-Path (Split-Path $PWD) "v2"
& $python $tool upgrade before-v2 --release $new --apply
```

若迁移或服务切换失败，`config/maintenance` 会阻止前台和服务启动。不要删标记，也不要手工修改引擎表。**回到原版本目录**，使用原程序和同名快照回滚。回滚在独立目录先恢复配套库和附件，保留替换前的数据于输出目录的 `previous/`，再切回原服务程序。保留足够空间同时容纳原库、快照与恢复副本。恢复失败仍保持停写，排除原因后可用同一快照重试。若升级后已恢复写入，回滚会使快照之后的变更退出活动数据，先停写并另行保全。

```powershell
& $python $tool rollback before-v2 --apply
```

仅在升级或回滚成功后使用对应版本的 `service.py start --apply`，再查 status 并核对阅读与采集进度。卸载 `service.py uninstall --apply` 只停止并注销服务，保留程序、数据、配置和备份。

## 隔离验收

```powershell
uv run --frozen --project server python -X utf8 tests/native_backup.py
uv run --frozen --project server python -X utf8 tests/test_service.py
```

2026-12-22，Windows 11 x64，Python 3.12.13、PostgreSQL 17.9、Miniflux 2.3.6。使用临时目录、虚构授权、回环端口 35425、38025、38125 和本地 Atom 样本。独立恢复后比对两条原文、订阅、收藏、已读、稍后读、位置、模板、附件、指标样本、分页游标、引擎 ETag 和下次轮询时间。故意损坏附件，确认恢复在创建目标前拒绝。临时候选版本删除阅读位置表并抛错，确认重启被拒、错配快照被拒，旧版本回滚后读取到原数据。换成可正常初始化的同版副本再次升级，确认可从新目录启动。服务管理只验证命令计划，未安装、切换或卸载真实 Windows 服务，未验证跨机器恢复、PostgreSQL 跨主版本升级或系统重启。

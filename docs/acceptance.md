# Windows 阅读器验收记录

2026-12-22 在 Windows 11 x64（10.0.26300）使用隔离目录和回环端口验证。**本机 Web、Electron、前台采集和恢复演练通过。整体验收仍开放**，实际 Windows 服务及主机重启、Mac 跨机、系统剪贴板和真实模型均未验证。[试读入口](../README.md)与[验收条件](product.md)可分别查看。

## 公开源码快照

2026-12-22 公开版完成 Web 与 Electron 构建，122 项后端和命令行测试通过。在隔离的本机服务中，两端均验证了打开文章后自动获取正文、生成中文摘要和再次打开时使用缓存。模型使用固定测试响应，未调用个人账号。下方保留早期集成测试的复现方法和环境说明。

## 早期集成构建与测试

**最终集成回归于 2026-12-22 10:47 UTC 完成，14/14 组连续通过。** 使用同一份 Web 和 Electron 业务构建，执行下列命令，依次完成 12 组样本和 2 组 OpenAI 官网验收。

```powershell
uv run --frozen --project server python -u scripts/windows/start-reader.py --test --all --online
```

此前两轮自动化检查分别遇到侧栏转场期间同时存在两个分组按钮、界面取消星标早于服务端写入的问题。调整后的测试等到目标文章侧栏出现且旧侧栏退出后再定位分组和订阅。收藏测试等待 API 确认星标已取消，再检查稍后读不会改变收藏。两处仍严格核对最终状态。

全新检出验证在独立工作树进行，初始没有 `client/node_modules`、`server/.venv` 或原生程序。后续集成构建包含阅读视图和状态同步修正。各来源文档还包括早期独立试采记录，网络结果只代表对应时间、进程与入口。

- Python 3.12.13、uv、Node 24.19、pnpm 12.5.1、Chrome、Electron 44.4.3。用校验后的本地 Folo 和 Electron ZIP、冻结锁、npm 和 pnpm 缓存全新安装构建，未复用其他工作树的依赖目录。使用正常服务地址，未启用基线模式。导入检查 2 项通过。构建仍报告大文件、路由可选导出和部分依赖注解警告。
- 用三个缓存 ZIP 重新校验、解压和编译 PostgreSQL 17.9、Go 1.27.5 和 Miniflux 2.3.6 所需程序。Go 模块仍需联网。没有验证完全离线安装或从零下载所有归档。
- 最终渲染器 `tsc --noEmit` 及 374 项测试通过。服务端与 Windows 命令行 `unittest` 共 102 项通过，包括串行入口的样本与联网计划、失败输出及非零退出码。原生集成与界面检查另计。

## 最终回归重点

- **双端阅读专项**另跑 [native_review.py](../tests/native_review.py)。按订阅跨页标记 51 条已读，保留星标和稍后读，另一订阅的 2 条仍未读。再按分组操作，组内未读清零。Chrome 和 Electron 切回窗口时，精选与全部动态按原顺序更新已读和星标。订阅切换到视频后与文章视图分离，重新打开可恢复所选视图。
- **额度和断网**。Windows 模型每日额度设为 0 时返回 429，模型调用为 0 次。回环请求超过配置的 1 秒时限返回 504。模拟网络中断时核对本地原文和失败回滚，恢复连接后同步阅读状态。未切断主机网络或调用真实模型。
- **官网实测**。第 13 组从 OpenAI RSS 读到 1,487 条。Chrome 补齐 Voyager，Electron 补齐 GPT-Ada 与物理研究。第 14 组对照官网核验署名和 8 段代码，重启临时服务后继续分页，在新 Chrome 配置恢复收藏和位置。

## 逐项核对

| 需求 | 验证结果和证据 | 限制及待验 |
|---|---|---|
| R1 来源覆盖 | 本次真实导入 [OpenAI](openai.md) 并打开官方文章。此前 [Anthropic 工程、研究、新闻和 Alignment](anthropic.md) 各核对一篇正文。[硬件](hardware.md) 覆盖计算、存储、网络、服务器和数据中心。[软件](software.md) 验证版本、论文修订和多渠道标识 | 部分聚合订阅、软件源直连失败。arXiv 联网返回空，修订用样本。未逐篇验源 |
| R2 原文保留 | [联网接续阅读](device.md) 对照官网作者 Michael Bolin 和 8 段代码，双端逐字检查通过。两篇 Atom 核对原链接、时间、表格和代码。[补齐测试](recovery.md) 与 `test_articles.py` 覆盖正文修订、图片引用、仅更新时间变化、拒绝、限流、超时和同 ID 恢复 | 仅核对抽样文章。受限正文保留链接和状态 |
| R3 发现与管理 | [起始包](opml.md) 前序实测新增 16、重导跳过 16、五组导出一致，首次刷新失败 8。此次 `native_sources.py` 核对暂停、恢复、刷新、删除、同源任务复用。 [热点和搜索](discovery.md) 已有 IT 之家、新浪、HN 元数据，样本验证候选确认与拒绝 | 受限来源见各试采表。未验证长时间断网后的完整历史回填或自然清理周期 |
| R4 个人阅读 | `test_articles.py` 测 0、1、50 条与每日 10 条上限。`native_timeline.py --web` 测插入、分页重试、返回原位。`native_search.py` 核对推理、HBM、AI 芯片。`native_topics.py` 核对兴趣与重复报道。[双端阅读](../client/LOCAL.md) 检查收藏、已读、稍后读和位置 | 生产规模下中文分页回退的性能未测 |
| R5 交接模板 | Chrome 在安全上下文逐字比对翻译、存储指令与预览。`native_backup.py` 核对自定义内容和默认选项跨恢复保留。拒绝权限、特殊字符、仅链接、附正文见[双端复制](../client/LOCAL.md#复制给-agent) | 写入由内存替身截获。未操作真实系统剪贴板，未向外部 Agent 发送 |
| R6 独立查询 | 用持久化前台入口在无客户端时采集。`native_external.py` 通过[只读授权](external.md)、RSS、JSON 检查点、分页中插入和个人字段隔离。无授权访问被拒绝 | 未验证第三方订阅器。增量仅覆盖新增条目 |
| R7 可选模型与清理 | `test_ai.py` 和 `test_cleanup.py` 通过。回环模型覆盖翻译、问答、摘要、标签、缓存、失败与用量。模型关闭时通过联网阅读与分页。[清理验证](native-engine.md#引擎删除后的同步) 覆盖误删保护及迟到结果 | 未提供真实 OpenCode Go 凭据，未测供应商质量、时延及额度。[配置与限制](reader-ai.md) |
| R8 节点恢复 | `native_service.py` 验证前台重启、日志轮转和端口释放。`native_backup.py` 验证独立恢复、回滚和同版本升级。Chrome 切回后同步 Electron 的已读、收藏和计数 | [服务操作](service.md) 仅演练。未安装或重启服务、改网络、重启主机。无人登录、SCM 异常恢复、真实断网补采及 [Mac HTTPS](device.md#mac-chrome-实机待验) 待验证 |
| R9 产业证据 | [月报与 SEC](filings.md) 记录交易所 2330 月表和原表核对。[贸易和新闻](industry.md) 有 Comtrade 单月实测。测试覆盖跨年、单位、币种、口径、修订、缺失与零值。[二级看板](dashboard.md) 从样本追溯来源 | 台积电部分入口 403，GDELT 429，SEC 未提供实名联系配置，未完成相应接口联网验证 |
| R10 Folo 体验 | 正式构建使用原渲染器。Chrome 与 Electron 的 `--test` 和 `--test --layout` 均通过，含无效令牌、分组、键盘、主题、字体、分栏、窄屏和全新配置恢复。无需官方登录 | 仅 Windows 实测。未验证真实 Mac、其他浏览器及与用户曾用的具体发行版本逐像素一致 |

## 持久化、清理及截图

从仓库之外调用 `Start-Reader.cmd --dev`，指定临时 `--home`、独立回环端口和只含 OpenAI 官方 RSS 的 `--opml`。新增 1、跳过 0、导入失败 0、刷新失败 0。通过授权接口保存收藏和位置，停止后不带 OPML 重启，原订阅、收藏和位置仍在。未将个人数据或测试授权写入仓库。

[备份演练](backup.md) 先确认活动实例拒绝备份。停写后保存并校验两库及附件，故意损坏副本时拒绝恢复。在独立目录恢复、模拟迁移中断后回滚、再次升级三轮均核对条目、来源、ETag、下次检查、分页游标、交接模板、专题关键词与手工收录、推荐反馈、位置、已读、稍后读、收藏和指标证据。未跨 PostgreSQL 主版本。

`native_cleanup.py` 通过真实引擎 API 暂停来源，确认专题收录仍在。删除订阅后单篇返回明确 404，重启同步清除关联，再次同步为空。模拟测试覆盖已删除标记、正文修订、模型缓存、反馈和位置，其他文章、独立指标、专题定义与偏好保留。没有直接改引擎表。

截图仅保存在本机 `client/apps/desktop/out/reader/`。标准验收输出 `web.png`、`electron.png`。布局验收按 `web-` 和 `electron-` 前缀生成 `wide-code`、`wide-light`、`wide-dark`、`settings`、`narrow-list`、`narrow-sidebar`、`narrow-search`、`narrow-light`、`narrow-dark`、`starred`、`resume` 等 PNG。桌面端保留标题栏，窄屏用折叠侧栏。联网续读输出 `device-resume.png`。原快照对照和独立端口专项见[客户端说明](../client/LOCAL.md)，不把截图、日志、图标或数据库加入 Git。

## 复现

先按 [README](../README.md) 准备原生程序和常规构建。依次运行，确保同一组端口只由一个实例使用。标准双端测试故意制造 401、连接失败和 `example.invalid` 刷新失败，以 Web 与 Electron 各自的 PASS 和退出码为准。

**界面专项统一入口**为 `.\Test-Reader.cmd --all`。在自动化环境中用 `uv run --frozen --project server python scripts/windows/start-reader.py --test --all`，完成后直接返回退出码。追加 `--list` 只列计划。默认使用样本，只有显式追加 `--online` 才尝试从 OpenAI 官网导入、补齐并核对原文。

| 顺序 | 操作 |
|---|---|
| 1–4 | 标准双端、布局与偏好、两端接续阅读、Chrome 时间线分页与重试 |
| 5–10 | 交接模板、数据看板、热点发现、专题、搜索、删除后重连清理 |
| 11–12 | 回环模型启用和禁用时的阅读 |
| 13–14（仅联网） | 双端补齐官方文章、官网文章跨端接续阅读 |

统一入口在各测试子进程设置 `AI_READER_E2E_PORT=18000`，让临时 API 和浏览器与常规 Electron 的构建地址一致。只测 Chrome 的时间线沿用 18100。PostgreSQL、Miniflux 保留各专项默认端口，不修改系统变量、客户端授权或应用配置。各组按顺序启动、退出并清除临时库。单独执行原专项脚本时默认端口不变，仍可按各专项说明使用独立构建。验收入口不负责安装依赖，后端单元测试、独立服务维护演练、供应商接口和 Mac 实机不包含在这 12 组内。

**分项检查**按以下命令执行。已跑统一入口时可跳过相同的客户端用例。

```powershell
uv run --frozen --project server python -m unittest discover -s tests -v
uv run --frozen --project server python tests/native_review.py --bin-dir data
uv run --frozen --project server python scripts/windows/start-reader.py --test
uv run --frozen --project server python scripts/windows/start-reader.py --test --layout
uv run --frozen --project server python tests/native_device.py --online
uv run --frozen --project server python tests/native_timeline.py --web
foreach ($name in 'sources','search','topics','service','backup','cleanup','external') {
    uv run --frozen --project server python -X utf8 "tests/native_$name.py" --bin-dir data
    if ($LASTEXITCODE) { throw "$name failed" }
}
Push-Location client/apps/desktop/layer/renderer
try {
    & ../../../../node_modules/.bin/tsc.cmd --noEmit
    & ../../../../node_modules/.bin/vitest.cmd run --typecheck
} finally {
    Pop-Location
}
```

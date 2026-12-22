# 本地阅读器技术设计

## 单仓库目录与一次性导入

Windows 在当前项目 worktree 内开发。下面是目标目录，各目录随实现创建。

| 目录 | 责任 |
|---|---|
| client/ | Folo 原工作区、共享组件、Web 与 Electron 客户端以及本地数据适配器 |
| server/ | Python/FastAPI、本地会话、内容补齐、搜索、精选、AI 与产业数据 |
| scripts/windows/ | 构建、安装、服务管理、备份与恢复 |
| tests/ | 客户端与后端共同使用的契约样本、集成和验收测试 |

选定 [RSSNext/Folo 快照](https://github.com/RSSNext/Folo/tree/0da9abaa2eb88e354ba5ddb927631f4ac3592496)，提交为 `0da9abaa2eb88e354ba5ddb927631f4ac3592496`。这是本次调研时的源码基线，未核实用户试用客户端的精确构建号。用下列 PowerShell 命令一次性提取，要求 client 目录尚不存在，工作目录为本仓库根目录。

```powershell
$commit = '0da9abaa2eb88e354ba5ddb927631f4ac3592496'
if (Test-Path client) { throw 'client 已存在，停止导入并检查已有内容' }
$zip = Join-Path $env:TEMP "folo-$commit.zip"
Invoke-WebRequest "https://github.com/RSSNext/Folo/archive/$commit.zip" -OutFile $zip
$stage = Join-Path $env:TEMP ([guid]::NewGuid().ToString())
Expand-Archive -LiteralPath $zip -DestinationPath $stage
$dirs = @(Get-ChildItem -LiteralPath $stage -Directory)
if ($dirs.Count -ne 1) { throw '归档结构异常' }
$root = $dirs[0].FullName
if (!(Test-Path "$root/LICENSE") -or !(Test-Path "$root/apps/desktop")) { throw '缺少许可或客户端' }
Move-Item -LiteralPath $root -Destination client
```

保留原许可证、版权和原始依赖锁文件，在 client/ 中记录来源、提交、归档摘要与本地修改。检查忽略规则和工作区链接，确保所需文件均能从本仓库全新检出并构建。客户端沿用 AGPL-3.0，提供对应源码入口。不要创建 Fork 远程、子模块或上游更新任务。禁用发行版自动更新，避免覆盖本地改动。

## 客户端接入

保留 apps/desktop 的渲染层，在数据入口连接本地服务。Web 使用同源接口；桌面端使用配置的本机服务地址。用个人账户初始化设置和会话。开发入口直连自己的服务，替换官方开发代理。无须复制官方账户、计费或整套同步协议。

| 快照中的入口 | 本地实现与验证行为 |
|---|---|
| apps/desktop/layer/renderer/src/lib/api-client.ts | 集中配置服务地址、会话、错误提示及重连。应用启动时取得本地读者和偏好 |
| packages/internal/store/src/context.ts | 注入本地适配器，按模块接管调用。原生客户端组件不直接访问数据库或持有引擎密钥 |
| store 中的 subscription、feed、entry | 把分组、订阅、条目和分页结果映射到原有展示类型。稳定 ID 用于列表选中、返回及深链接 |
| unread、collection、sync | 已读收藏在写入后更新计数，失败回滚。启动、重新聚焦和重连时取最新状态。另一设备重新聚焦能看见变动 |
| translation、summary 与阅读助手 | 使用自己的模型配置，标题下展示自动中文摘要、核心要点和关键词。正文工具栏保留手动翻译、短摘要及问答 |

## Windows 运行结构

遵循 [服务决策](adr/0001-service.md) 和 [单仓库决策](adr/0002-local-folo.md)。通过 [Miniflux REST API](https://miniflux.app/docs/api.html) 复用订阅、OPML、轮询、文章、已读和收藏。引擎是本地依赖。由后端适配器负责把状态写回唯一权威来源，禁止直接改引擎表。应用独立保存专题、稍后读、位置、模板、文章修订、指标和模型结果。

```mermaid
flowchart LR
  A[公开 RSS 与 Atom] --> B[Miniflux]
  B --> C[(PostgreSQL 引擎数据)]
  B <-->|REST| D[本地 API]
  E[热点和产业披露] --> D
  D <--> F[(应用数据)]
  D <--> G[可选 OpenCode Go]
  D <--> H[Folo Web 与桌面端]
```

Windows 上验证 Miniflux 编译、调度、导入和接口行为。复用引擎的订阅管理、轮询、条目去重、全文提取、搜索、已读和收藏。若遇到能力缺口，记录实际用例与验证结果，仅补缺失部分。部署问题优先解决引擎运行条件，不另建 RSS 引擎。

## 数据生命周期

Miniflux 决定文章何时清理。安装脚本、配置模板和应用均不设置轮询与清理参数，也不再运行一套按文章年龄删除的任务。按 [Miniflux 官方手册](https://miniflux.app/miniflux.1.html) 当前默认值，已读条目保留 60 天，未读条目保留 180 天，每 24 小时运行一次清理。上述数字只作说明，实际以安装版本为准。

- 引擎自动清理跳过已收藏或已分享的条目。Folo 星标映射到 Miniflux 收藏。稍后读、入选精选、复制给 Agent 均不自动改变收藏或分享状态。取消收藏后仍按引擎规则处理。
- 应用按引擎条目 ID 关联扩展数据。确认原条目已删除时，幂等清除该条目的译文、摘要、正文修订、搜索副本、阅读位置和关联记录。迟到的模型任务不得重新写入已删除条目。保留其他条目、独立指标、专题定义和个人设置。
- 引擎自行清理时，应用在同步过程中通过引擎 API 核对有扩展数据的条目。只有确认原条目已不存在才清除。分页缺失、来源停用、网络失败、鉴权失败或服务暂不可用均不能作为删除依据。

下表描述逻辑记录，引擎管理的字段只做映射。

## 数据边界

| 记录 | 稳定标识与要求 |
|---|---|
| source / run | 来源 ID、入口、调度、启停、缓存标识、游标。每轮保存开始结束时间、状态、计数、脱敏错误和下一次尝试 |
| item / revision | 来源内外部 ID 或规范 URL 唯一。保留原链接、标题、作者、语言、发布与发现时间、正文状态。正文哈希变化才新增版本，保留 Markdown 和媒体引用 |
| event / membership | 同一事件可关联多条原文，解除分组不影响文章及收藏。同篇跨渠道保留各发现出处 |
| observation | 对象、指标、报告期、口径、单位、币种、披露时间、原始值和证据链接。修订可追溯，缺失值不补零 |
| reader_state / topic / template | 状态以用户与条目联合标识，含已读、收藏、稍后读和位置。专题、兴趣、模板和默认选择归用户所有 |
| job / enrichment | 任务类型、输入版本、尝试次数、下次运行时间。增强缓存按正文版本、模型、提示词版本、语言和任务区分 |

## 从发现到阅读

1. 普通订阅直接交给 Miniflux 采集与提取正文。下述游标、重试和调度逻辑仅用于引擎未覆盖的外部数据接口或补充任务。自建适配器提供发现和正文获取两个独立动作。按来源互斥，支持条件请求、分页和限速。发现页的数据、待处理任务与游标同事务提交，崩溃后可重放。回填使用独立游标。
2. URL 只移除已知跟踪参数和片段，保留有语义的查询参数。发布日期未知留空，不拿站点地图更新时间冒充首发。存储用 UTC，按用户时区展示。
3. 发现后即可查询。正文状态为 pending、ready、restricted 或 failed。超时和 5xx 采用有上限的退避，429 遵守 Retry-After，拒绝访问暂停该入口并记录原因。解析异常不覆盖旧正文。重启后收回过期任务，补一次错过的轮询。
4. 清理脚本、表单及危险链接，保留代码、表格和图片来源。只接受许可的公开 HTTP(S) 地址，校验重定向目标，限制响应大小。候选域名不可自动成为订阅。未授权的调用者不能变更来源或读取个人数据。
5. 先按关注、时效、来源和重复程度选条目。可选 [OpenCode Go](https://opencode.ai/docs/console/go/) 只处理选中的公开内容，按需返回译题、全文翻译、短摘要、标签、问答或相关性建议。启用助手且本设备允许自动摘要时，阅读区打开文章后才请求 `brief`。服务先核对公开订阅，对支持的 `pending` 条目补齐原文，再按正文版本等复用本地缓存。仅有目录标签时不交给模型。验证结构，设置超时和用量上限，失败沿用基础排序。文章不能触发工具动作。服务兼容环境密钥，也允许本机读者在[文章助手设置](reader-ai.md)中替换或清除密钥。服务端用 Windows DPAPI 保护[本机设置](adr/0003-local-ai-settings.md)，不回显密钥，客户端存储、日志、导出和备份均不包含密钥。
6. 搜索上线前用中文短词、英文缩写和混合词验证召回，先测试引擎搜索，仅在确认召回不足时增加中文切分索引或短词回退。索引可从原文重建。

## 本地接口约定

| 方法与路径 | 用途 |
|---|---|
| GET /api/v1/me 与 PATCH /api/v1/me/settings | 读取本地会话与偏好，保存主题、布局和模板 |
| POST /api/v1/import 与 GET /api/v1/export | 导入、导出 OPML，返回新增、跳过及失败详情 |
| POST /api/v1/items/{id}/ai | 请求自动中文摘要、手动翻译、摘要或问答，返回结果和缓存命中标记 |
| GET /api/v1/jobs/{id} | 返回待处理、成功或失败与可重试原因 |
| GET /health | 仅给出存活状态。来源错误在管理端显示 |
| GET /api/v1/items | 支持 source、topic、q、state、view、limit、cursor，将精选与全部分开 |
| GET /api/v1/items/{id} | 返回原始字段、正文状态、原文链接、内容及独立增强字段 |
| PATCH /api/v1/me/items/{id} | 显式设置已读、收藏、稍后读和位置，重复设置幂等 |
| GET /api/v1/observations | 按企业、指标、报告期查询并返回出处 |
| GET /api/v1/sources 与 GET /api/v1/runs | 展示引擎提供的状态与时间，未提供的字段留空 |
| POST /api/v1/sources 与 PATCH /api/v1/sources/{id} | 添加、配置、启停或归档来源 |
| POST /api/v1/sources/{id}/refresh | 返回 202 与任务 ID。同源已有任务时复用 |
| GET /api/v1/feed.xml | 面向授权订阅者的标题与原文链接，排除个人阅读状态 |

列表响应示例（只有元数据仍是有效条目）：

```json
{"items":[{"id":"a1","source":"openai","title":"示例文章","url":"https://example.org/article","published_at":null,"discovered_at":"2026-12-22T04:00:00Z","content_status":"pending"}],"next_cursor":null}
```

全部动态按发现时间与 ID 倒序，游标绑定过滤条件。新插入的数据下次刷新呈现。不存在的条目返回 404，无效参数返回 422。管理写入与阅读接口分权，默认只允许本机。仅一个读者，外部程序使用单独只读授权，不以请求传入的用户 ID 作为身份。授权范围和增量查询步骤见 [只读查询](external.md)。

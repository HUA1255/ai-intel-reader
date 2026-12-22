# AI Intel Reader

在 Windows 桌面端和浏览器阅读同一批订阅，收藏、阅读进度与搜索结果由本机服务提供。项目基于 [Folo 客户端](client/LOCAL.md) 独立开发，与 Folo 官方无隶属关系，无需登录官方账号。Miniflux 负责采集，FastAPI 提供阅读接口。

## 中文摘要与隐私

[文章助手](docs/reader-ai.md) 默认关闭。使用个人模式时，可以在「设置 → AI」配置自己的 OpenCode Go 密钥，默认模型为 GLM-5.3-Flash。启用后，打开公开文章会自动尝试获取正文，并将标题和所需正文发送给模型生成中文摘要。结果保存在本机，命中缓存时不重复请求模型。可单独关闭自动摘要。

仓库中的 OPML 是公开订阅示例。不要提交个人订阅导出、数据库、缓存、日志、令牌或密钥。反馈问题前请检查截图和命令输出，遮盖个人信息。

## Windows 本机试读

**已构建的目录可直接双击 [Start-Reader.cmd](Start-Reader.cmd)**。首次检出先按下节准备。启动后保持命令窗口打开，等待浏览器和 Electron 出现。在两端各输入窗口显示的样本令牌 `sample-reader-only`。

1. 从「今日精选」打开「推理代码示例」，在正文按 `S` 收藏。切回另一端，在「收藏」里找这篇文章。
2. 按 `Ctrl+K` 搜索 `HBM`，打开表格。用正文工具栏预览「复制给 Agent」的翻译或存储模板。复制后可自行粘贴，不会自动发送。
3. 关闭样本网页，从桌面端菜单退出应用。等命令窗口结束，临时数据库随之清除。只在样本中试读两篇本地 Atom 文章，个人数据请用下方独立模式。

**双击 [Test-Reader.cmd](Test-Reader.cmd)** 可自动操作 Chrome 和 Electron 并退出。命令窗口保留结果，截图在 `client/apps/desktop/out/reader/`。样本、自动验收和个人服务都需要本机回环端口 15432、18080 和 18000，请一次只运行一种。若启动失败，先检查依赖是否准备完成及端口是否空闲，不要强制关闭其他实例。

要跑全部界面专项，在仓库根目录打开 PowerShell。使用默认地址的同一份构建即可。下面三条命令任选一条。

```powershell
.\Test-Reader.cmd --all --list    # 只看执行顺序
.\Test-Reader.cmd --all           # 依次运行 12 组样本验收
.\Test-Reader.cmd --all --online  # 另加 2 组 OpenAI 官网实测
```

各组使用独立临时库。首个失败会停止后续项目并保留输出。详细范围与单项复现见[验收说明](docs/acceptance.md#复现)。

## 首次检出

在 Windows x64 安装 Git、PowerShell 7.3+、Python 3.11+、uv、Node.js 24（含 npm）和 Chrome。使用系统的 curl.exe 和 tar.exe。在仓库根目录打开 PowerShell，依次运行以下命令。首次准备需要联网，安装与编译可能持续数分钟。

```powershell
python scripts/windows/prepare_native.py
uv sync --frozen --project server
pwsh -NoProfile -File scripts/windows/build-folo.ps1
.\Start-Reader.cmd
```

依赖和产物保存在当前检出，不安装 Windows 服务，不改防火墙。构建使用锁定的 [Folo 快照和客户端许可](client/LOCAL.md)，已下载归档可用 `-FoloZip` 和 `-ElectronZip`。原生程序、校验与引擎版本见[原生采集](docs/native-engine.md)。常规构建请省略 `-Baseline`。

## 使用个人订阅

先退出样本。使用单独的浏览器配置，避免两套数据的离线缓存混用。首次导入会联网，推荐从以下命令开始。

```powershell
.\Start-Reader.cmd --dev --import-feeds all
```

看到 `ready` 后打开 [本机阅读器](http://127.0.0.1:18000)，输入当前交互终端生成的临时阅读令牌。已配置个人授权时用自己的令牌，脚本不回显。要同时打开桌面端，在另一个终端运行 `.\Start-Reader.cmd --desktop`。

- `all` 包括[五组 16 个起始订阅](docs/feeds.opml)、[Anthropic 官网栏目](docs/anthropic.opml)及 [Alignment](docs/alignment.opml)。终端分别列出新增、跳过、导入失败和刷新失败。检查「设置 → 订阅源」并重试受限来源。可另行导入[软件与论文](docs/software.opml)和[硬件](docs/hardware.opml)。
- 结束时按 `Ctrl+C` 等待退出。个人数据保留在 `data/reader/`。下次只需 `.\Start-Reader.cmd --dev`，无需重复导入。未经配置的开发令牌每次启动都会变化。

## 使用与验收

| 想了解的内容 | 入口 |
|---|---|
| 阅读、复制、专题和设置 | [阅读交互](docs/reader.md) · [文章助手](docs/reader-ai.md) · [看板](docs/dashboard.md) |
| 采集与来源可用性 | [信息源](docs/sources.md) · [订阅迁移](docs/opml.md) · [热点发现](docs/discovery.md) |
| 部署与恢复 | [前台与服务](docs/service.md) · [只读 API 和 RSS](docs/external.md) · [备份回滚](docs/backup.md) · [跨设备](docs/device.md) |
| 实测与限制 | [R1–R10 验收记录](docs/acceptance.md) · [任务清单](docs/tasks.md) · [Windows 节点](docs/windows.md) |
| 产品与开发 | [需求](docs/product.md) · [术语](GLOSSARY.md) · [设计](docs/design.md) · [决策](docs/adr/0002-local-folo.md) · [开发约定](AGENTS.md) |

开发时先核对 Git 状态，从最新远程默认分支创建独立工作树。每个工作树单独安装依赖。正式服务安装、网络变更与主机重启须先获得授权。

## 源码与许可

本项目以 [AGPL-3.0-only](LICENSE) 发布。客户端保留 [Folo 原许可及例外](client/LICENSE) 和[第三方图标署名及许可](client/third-party-licenses/README.md)。修改范围、上游版本及校验方法见[客户端说明](client/LOCAL.md)。

本仓库仅发布源码。上游限制再分发的图标未包含在仓库中，构建脚本会从固定上游快照中提取供本机使用。请勿分发这些图标或含有它们的构建产物。

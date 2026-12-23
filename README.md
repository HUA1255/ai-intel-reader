<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/banner-dark.png">
  <img src="docs/assets/banner-light.png" width="100%" alt="AI Intel Reader，基于 Folo 改造的自托管 AI 阅读器。今日精选合并同一事件的报道，启用文章助手后，打开文章可自动补齐正文、生成并缓存中文摘要，还可切换到双语对读。订阅保存在自己的电脑上，无需 Folo 账号。使用自己的模型密钥，Windows、macOS 和 Web 可接续阅读。">
</picture>

**AI Intel Reader 是一款基于 [Folo](https://github.com/RSSNext/Folo) 改造的个人 RSS 阅读器。**<br>
在 Mac 或 Windows 上直接安装，用熟悉的三栏界面跟踪 AI 研究、工程博客和产业动态。<br>
每天从「今日精选」读起，点开英文长文，先看中文要点，再对照原文。

<p>
  <a href="https://github.com/HUA1255/ai-intel-reader/releases/latest"><img src="https://img.shields.io/github/v/release/HUA1255/ai-intel-reader?style=flat-square&color=e45a1c" alt="最新版本"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-AGPL--3.0-3568ac?style=flat-square" alt="AGPL-3.0"></a>
  <img src="https://img.shields.io/badge/client-Windows%20%2B%20macOS%20%2B%20Web-e45a1c?style=flat-square" alt="Windows、macOS 与 Web">
  <img src="https://img.shields.io/badge/feeds-RSS%20%2F%20Atom-277c68?style=flat-square" alt="RSS 和 Atom">
</p>

[下载安装](#下载安装) · [快速上手](#快速上手) · [功能演示](#我们做了哪些改造) · [中文摘要](#开启中文摘要) · [多设备阅读](#多设备阅读) · [源码构建](#源码构建与部署)

</div>

## 下载安装

| 你的电脑 | 最新版安装包 | 安装方式 |
| --- | --- | --- |
| Mac · Apple 芯片（M 系列） | [下载 macOS arm64](https://github.com/HUA1255/ai-intel-reader/releases/latest/download/AI-Intel-Reader-macos-arm64.dmg) | 打开 DMG，把应用拖到「应用程序」 |
| Mac · Intel | [下载 macOS x64](https://github.com/HUA1255/ai-intel-reader/releases/latest/download/AI-Intel-Reader-macos-x64.dmg) | 打开 DMG，把应用拖到「应用程序」 |
| Windows · x64 | [下载 Windows 安装程序](https://github.com/HUA1255/ai-intel-reader/releases/latest/download/AI-Intel-Reader-windows-x64-setup.exe) | 运行 EXE，按向导安装到当前账户 |

不确定 Mac 该选哪个版本？打开苹果菜单 →「关于本机」。看到 Apple M 系列芯片就选 **arm64**，看到 Intel 处理器就选 **x64**。

> Mac 版目前使用临时签名，未经 Apple 开发者签名和公证。Windows 版未做发布者签名。请从[正式发布页](https://github.com/HUA1255/ai-intel-reader/releases/latest)下载，并对照同一版本的 [SHA-256 校验文件](https://github.com/HUA1255/ai-intel-reader/releases/latest/download/SHA256SUMS.txt)核对安装包。Mac 可在终端运行 `shasum -a 256 文件名`，Windows 可在 PowerShell 运行 `Get-FileHash 文件名`。

## 快速上手

**第一次使用，推荐点「本地使用」。** 应用会在这台电脑上启动内置服务，创建一个空资料库。无需 Folo 账号、服务器地址或阅读令牌，普通阅读也无需模型密钥。

| 启动页选项 | 适用场景 | 资料保存在哪里 |
| --- | --- | --- |
| **本地使用** | 只在这台电脑上订阅和阅读 | 当前电脑。退出应用后内置服务停止，下次打开继续使用 |
| **连接已有服务器** | 多台电脑共享订阅、收藏、进度和摘要 | 自己的[独立阅读服务](#多设备阅读)。连接时需要 HTTPS 根地址和个人阅读令牌 |

应用会记住上次选择。要切换模式，打开「AI Intel Reader → 服务器与登录」，Mac 按 `⌘,`，Windows 按 `Ctrl+,`。两份资料库相互独立，切换时不会自动合并或迁移数据。

**备份本地资料库**　先完全退出应用，再备份应用用户数据目录下的 `LocalReader` 文件夹。加密凭据依赖原系统账户，换机时建议用 OPML 迁移订阅列表。请勿公开上传资料库。

### 导入订阅

点左侧栏的 **＋**，或打开「设置 → 订阅源」。

- **先试一个订阅。** 在「公开 RSS 或 Atom 地址」中粘贴 `https://openai.com/news/rss.xml`，可选填分组，点击「添加订阅」。
- **已有订阅列表。** 点击「导入 OPML」，选择从其他阅读器导出的 `.opml` 或 `.xml` 文件。也可以下载[五组起始订阅](https://raw.githubusercontent.com/HUA1255/ai-intel-reader/main/docs/feeds.opml)、[Anthropic 官网栏目](https://raw.githubusercontent.com/HUA1255/ai-intel-reader/main/docs/anthropic.opml)或 [Alignment](https://raw.githubusercontent.com/HUA1255/ai-intel-reader/main/docs/alignment.opml) 后导入。

首次刷新需要联网。先到「全部动态」查看文章，按 `S` 收藏感兴趣的内容。列表仍为空时，在「订阅源」查看上次检查结果，或点击「立即刷新」。「导出 OPML」可迁移订阅列表，不包含文章、收藏或阅读进度。

## 开启中文摘要

文章助手默认关闭。在本地模式打开「设置 → AI」。如果连接的是独立 Windows 服务，请在服务器所在电脑打开[本机阅读器](http://127.0.0.1:18000)，用个人阅读令牌登录后进入「设置 → AI」。远程客户端无法修改服务器的密钥。

1. 填入自己的 **OpenCode Go API 密钥**。默认模型为 `glm-5.3-flash`，可改成账号有权使用的其他兼容模型。
2. 设置每日请求上限，勾选「启用文章助手」并保存。上限设为 `0` 时只读取已有缓存。「测试连接」会占用一次请求。
3. 打开一篇公开文章。阅读器会尝试补齐正文，在右侧标题下显示中文摘要、3–5 条要点和关键词。想改为手动生成，可关闭「打开文章时自动生成中文摘要」。

只浏览文章列表不会调用模型。再次打开同一篇文章时，会优先复用缓存。正文、模型或提示词变化后会重新生成。遇到原站限制时，可以点「打开原文」继续阅读。

> **隐私提示**　启用自动摘要后，阅读服务会把公开文章的标题和所需正文发给 OpenCode Go。使用文章问答还会发送你的问题。本地模式同样适用。启用前请确认这些内容可以发送给服务商。请勿将阅读令牌、模型密钥、个人订阅或阅读记录贴到公开反馈中。[了解密钥保存与缓存规则](docs/reader-ai.md)

## 从 Folo 继承了什么

我们从 [Folo 的一个固定版本](https://github.com/RSSNext/Folo/tree/0da9abaa2eb88e354ba5ddb927631f4ac3592496) 出发，直接复用了 Web 和 Electron 客户端的[文章列表](client/apps/desktop/layer/renderer/src/modules/entry-column/index.tsx)和[正文视图](client/apps/desktop/layer/renderer/src/modules/entry-content/EntryContent.tsx)。

- **选文章时看得见正文。** 左边切换订阅，中间浏览时间线，右边读正文。拖动分隔线，就能给长文或代码留出更多空间。
- **技术文章读起来更方便。** 正文里可以直接查看图片、代码块和表格。深浅主题、字体、字号和行距都可以在外观设置里调整。
- **不用离开正文就能操作。** 保留原来的工具栏和快捷键，按 `S` 切换收藏，用搜索框查找文章。

## 我们做了哪些改造

订阅 Anthropic 的研究栏目时，有些条目只给出标题、链接和一个「Alignment」标签。我们把[正文补齐](docs/recovery.md)和[中文摘要](client/apps/desktop/layer/renderer/src/modules/entry-content/actions/ReaderAI.tsx)接进了同一个阅读流程。启用文章助手后，点开这类条目，阅读器会尝试从官网取回正文，在标题下显示摘要、3–5 条要点和关键词。往下滚动就能核对英文原文。

<p align="center">
  <img src="docs/screenshots/demo.gif" width="100%" alt="在今日精选打开文章，自动获取正文并显示中文摘要。按 S 收藏，再从收藏打开同一篇文章，摘要显示已缓存。">
</p>

上图录自 Web 客户端，使用隔离样本和固定的模型回复，部分图标已替换。演示中第一次打开文章时抓取正文并生成摘要，按 `S` 收藏后再次打开，直接读到「已缓存」的结果。

| 使用场景 | 我们做的改造 |
| --- | --- |
| **用自己的电脑管理订阅** | 通过[本地接口适配器](client/apps/desktop/layer/renderer/src/lib/local-reader.ts)把 Folo 界面接到自己的资料库。桌面安装包内置 Miniflux、PostgreSQL 和阅读 API，选择「本地使用」后随应用启动和退出。 |
| **每天只看最关心的更新** | 增加[今日精选](server/timeline.py)和兴趣专题。每天最多选 10 条，优先展示关注内容和一手来源，同一事件的其他报道可展开查看。想看完整时间线，切到「全部动态」即可。 |
| **读英文研究和工程长文** | 为 [OpenAI](docs/openai.md)、[Anthropic 和 Alignment](docs/anthropic.md) 适配正文提取。加入可选的[文章助手](docs/reader-ai.md)，用自己的 OpenCode Go 密钥生成摘要、双语对读或针对正文提问。只浏览列表不调用模型。 |
| **从桌面切到浏览器继续读** | 把稍后读、阅读位置和摘要缓存保存在本机服务。桌面端和浏览器连接同一台独立服务器就能[接着读](docs/device.md)。窄屏下，我们把原先的应用下载提示换成了可折叠的文章列表和正文视图。 |
| **凭正文里的一句话找回文章** | 在原搜索框接入[中英文混合检索](client/LOCAL.md#搜索与筛选)。即使订阅只提供了标题，也能在后来补齐的正文里查找「推理」或「HBM」，还可以按来源、栏目和时间筛选。 |
| **从行业新闻追到原始数据** | 增加[数据看板](docs/dashboard.md)。例如查看台积电月度营收时，可以核对报告期、原始单位和修订记录，再沿来源链接查看披露材料。 |
| **把文章交给其他工具** | 新增[复制给 Agent](client/apps/desktop/layer/renderer/src/modules/entry-content/actions/AgentCopy.tsx)，可预览翻译或存储指令，确认后自行粘贴。自建独立服务后，定时取数的程序可用单独授权的[只读 API 和 RSS](docs/external.md)，无需交出个人阅读令牌。 |

**项目范围**　我们在[同一仓库](docs/adr/0002-local-folo.md)维护这份客户端和本地服务，不会自动同步 Folo 的后续更新。公开版聚焦个人阅读，未移植官方账号、会员、社交网络或原生移动应用。

## 多设备阅读

如果希望 Mac、Windows 和浏览器都能接着读同一篇文章，请让它们连接同一个独立服务。**在两台电脑上分别选择「本地使用」，会创建两个独立资料库。**

### 首次连接与自动登录

1. **准备服务。** 已有后台可跳过部署。新建后台可参考 [Windows 独立服务](#windows-独立服务)和[常驻服务说明](docs/service.md)。保持主机在线，建议配置固定的个人阅读令牌。
2. **配置私网入口。** 将受信任的 HTTPS 根地址转发到主机上的 `http://127.0.0.1:18000`，仅允许受信任设备访问。参见 [Tailscale 示例](docs/device.md#windows-私网入口示例)。无需对公网开放数据库或 Miniflux。
3. **连接客户端。** 在「连接已有服务器」填写 HTTPS 根地址，例如 `https://reader.example.com`，末尾不加 `/api/v1`。输入**个人阅读令牌**，点击「连接并加密保存」。模型 API 密钥和只读令牌不能用于登录。

桌面端借助系统加密能力保存连接信息，启动时自动重连。点「忘记连接」会移除这台设备保存的连接信息。成功解密时，应用还会清除该连接的本机阅读缓存。服务器数据和本地资料库都会保留。浏览器可以打开同一 HTTPS 地址，需要单独登录。[查看跨设备验证步骤](docs/device.md)

## 源码构建与部署

只想使用桌面端，直接[下载安装包](#下载安装)即可。下面的步骤供开发者或需要常驻后台的用户使用。

### 一键源码构建

**macOS**　安装 Git、Python 3.12、uv、Go 1.26+、Node.js 24（含 npm）和 Xcode 命令行工具。使用与本机芯片匹配的 Node.js。首次构建会下载锁定的客户端、Python 依赖、Go 模块和数据库组件。

```bash
git clone https://github.com/HUA1255/ai-intel-reader.git
cd ai-intel-reader
./scripts/macos/build.sh
open "dist/AI Intel Reader.app"
```

已有检出时先更新源码。构建脚本会检查开源图标、编译界面和本机服务，并为当前芯片组装应用。

### Windows 安装包构建

准备 Git、PowerShell 7.3+、Python 3.12、uv、Go 1.26+、Node.js 24 和 Inno Setup 6.3+。在仓库根目录用 PowerShell 执行 `./scripts/windows/installer.ps1`，安装包输出到 `dist/release/`。三端的自动构建与发布流程见[桌面发行说明](docs/adr/0005-desktop-release.md)。

### Windows 独立服务

以下命令用于在 Windows x64 上运行独立后台和 Web 客户端。这里的资料库与安装包的「本地使用」分开保存。

先安装 Git、PowerShell 7.3+、Python 3.11+、uv、Node.js 24（含 npm）和 Chrome。构建还会用到 Windows 自带的 `curl.exe` 和 `tar.exe`。

在 PowerShell 中执行以下命令。首次准备需要联网下载依赖，后续启动可以跳过构建。

```powershell
git clone https://github.com/HUA1255/ai-intel-reader.git
cd ai-intel-reader
python scripts/windows/prepare_native.py
uv sync --frozen --project server
pwsh -NoProfile -File scripts/windows/build-folo.ps1
```

构建产物留在当前目录。脚本不会安装 Windows 服务或修改防火墙。已有官方归档时，可按[客户端构建说明](client/LOCAL.md)传入 `-ElectronZip`。

#### 先试读两篇样本

在仓库根目录双击 [Start-Reader.cmd](Start-Reader.cmd)，或运行以下命令。

```powershell
.\Start-Reader.cmd
```

1. 保持命令窗口打开。系统默认浏览器和桌面端启动后，分别输入窗口显示的**样本令牌**。
2. 在「今日精选」打开「推理代码示例」，按 `S` 收藏。切到另一端，在「收藏」里找到它。再按 `Ctrl+K` 搜索 `HBM`。
3. 关闭样本网页，从桌面端菜单退出应用。等命令窗口结束，临时数据库会随之清除。

样本模式不需要模型密钥。要使用真实订阅或开启摘要，请先退出样本，切到个人模式。

#### 在独立服务中导入订阅

在仓库根目录打开 PowerShell，首次使用可以导入仓库提供的公开订阅。它们包括[五组起始订阅](docs/feeds.opml)、[Anthropic 官网栏目](docs/anthropic.opml)和 [Alignment](docs/alignment.opml)。

```powershell
.\Start-Reader.cmd --dev --import-feeds all
```

如果已有自己的 OPML 文件，首次启动也可以改用下面这条命令，先把示例路径换成实际文件位置。

```powershell
.\Start-Reader.cmd --dev --opml ".\docs\software.opml"
```

看到 `ready` 后，用独立的浏览器配置打开 [本机阅读器](http://127.0.0.1:18000)，输入当前交互终端显示的**个人阅读令牌**。如果已经配置固定令牌，脚本不会回显它。想同时使用桌面端，在另一个终端运行 `.\Start-Reader.cmd --desktop`。

- **日常启动**只需 `.\Start-Reader.cmd --dev`。默认开发令牌每次启动都会变化。
- **停止服务**按 `Ctrl+C` 并等待退出。个人数据保留在 `data/reader/`，无需反复导入。
- **部分来源没有更新**时，在「设置 → 订阅源」检查刷新结果。首次导入和刷新需要联网，原站可能限制访问。

## 文档与测试

[桌面构建工作流](https://github.com/HUA1255/ai-intel-reader/actions/workflows/macos-source.yml)在 Apple 芯片 Mac、Intel Mac 和 Windows x64 上验证本地启动、重启恢复和远程连接。Windows 还会实际安装并启动程序。另有 [Chrome 和 Electron 阅读验收](docs/acceptance.md)，覆盖跨端收藏、阅读进度与摘要缓存。自动化测试使用[模拟模型](tests/native_ai.py)，不需要个人密钥。

| 主题 | 参考文档 |
| --- | --- |
| 阅读与分析 | [阅读交互](docs/reader.md) · [文章助手](docs/reader-ai.md) · [数据看板](docs/dashboard.md) |
| 订阅与采集 | [来源可用性](docs/sources.md) · [OPML 迁移](docs/opml.md) · [热点发现](docs/discovery.md) · [硬件订阅](docs/hardware.opml) |
| 部署与维护 | [原生引擎](docs/native-engine.md) · [Windows 服务](docs/service.md) · [只读 API 与 RSS](docs/external.md) · [备份与回滚](docs/backup.md) |
| 开发与验收 | [需求](docs/product.md) · [术语](GLOSSARY.md) · [设计](docs/design.md) · [架构决策](docs/adr/0002-local-folo.md) · [开发约定](AGENTS.md) · [任务清单](docs/tasks.md) · [实测记录](docs/acceptance.md) |

参与开发前，请按[开发约定](AGENTS.md)检查 Git 状态，从最新 `origin/main` 创建独立工作树（worktree）和 `codex/` 分支。每个工作树单独安装依赖，测试使用隔离数据。

<details>
<summary>运行 Windows 自动验收</summary>

先完成常规构建并退出样本和个人服务。默认配置使用本机端口 `15432`、`18080` 和 `18000`，一次运行一种模式。

```powershell
.\Test-Reader.cmd                 # 在 Chrome 和 Electron 中试读样本
.\Test-Reader.cmd --all --list    # 查看专项顺序
.\Test-Reader.cmd --all           # 运行 12 组样本验收
.\Test-Reader.cmd --all --online  # 另加 2 组 OpenAI 官网实测
```

每组使用独立临时库，首个失败会停止后续检查。截图保存在 `client/apps/desktop/out/reader/`。

</details>

## 源码与许可

AI Intel Reader 基于 [RSSNext/Folo](https://github.com/RSSNext/Folo) 独立开发，与 Folo 官方无隶属关系。项目采用 [AGPL-3.0-only](LICENSE)，保留 [Folo 原许可及例外](client/LICENSE)和[第三方图标署名及许可](client/third-party-licenses/README.md)。

安装包随附客户端、运行时和第三方许可。原版受限的 `icons/mgc` 资源已由锁定的 Apache-2.0 图标集替代。各版本对应的源码与构建脚本见 [Releases](https://github.com/HUA1255/ai-intel-reader/releases)。

[客户端来源与修改记录](client/LOCAL.md) · [首图源文件](docs/assets/banner.html)

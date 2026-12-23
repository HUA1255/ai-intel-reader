<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/banner-dark.png">
  <img src="docs/assets/banner-light.png" width="100%" alt="AI Intel Reader，基于 Folo 改造的自托管 AI 阅读器。今日精选合并同一事件的报道，启用文章助手后，打开文章可自动补齐正文、生成并缓存中文摘要，还可切换到双语对读。订阅保存在自己的电脑上，无需 Folo 账号。使用自己的模型密钥，Windows、macOS 和 Web 可接续阅读。">
</picture>

**AI Intel Reader 是我们基于 [Folo](https://github.com/RSSNext/Folo) 改造的个人阅读器，专为跟踪 AI 研究、工程博客和计算产业设计。**

保留 Folo 的三栏阅读界面，订阅和阅读记录可保存在当前 Mac 或 Windows 电脑，也可连接自己的私网服务，无需 Folo 账号。<br>
「今日精选」每天最多推荐 10 条。开启文章助手后，点开英文文章就能先读中文要点，再决定是否细读原文。

<p>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-AGPL--3.0-3568ac?style=flat-square" alt="AGPL-3.0"></a>
  <img src="https://img.shields.io/badge/client-Windows%20%2B%20macOS%20%2B%20Web-e45a1c?style=flat-square" alt="Windows、macOS 与 Web">
  <img src="https://img.shields.io/badge/feeds-RSS%20%2F%20Atom-277c68?style=flat-square" alt="RSS 和 Atom">
</p>

<p><a href="#下载安装">下载安装</a> · <a href="#从-folo-继承了什么">继承自 Folo</a> · <a href="#我们做了哪些改造">我们的改造</a> · <a href="#快速上手">快速上手</a> · <a href="#导入订阅">导入订阅</a> · <a href="#开启中文摘要">开启中文摘要</a> · <a href="#在-mac-上接着读">Mac 源码构建</a> · <a href="#文档与测试">文档与测试</a></p>

</div>

## 下载安装

| 设备 | 安装包 |
| --- | --- |
| Mac · Apple 芯片（M 系列） | [下载 arm64 DMG](https://github.com/HUA1255/ai-intel-reader/releases/latest/download/AI-Intel-Reader-macos-arm64.dmg) |
| Mac · Intel | [下载 x64 DMG](https://github.com/HUA1255/ai-intel-reader/releases/latest/download/AI-Intel-Reader-macos-x64.dmg) |
| Windows · 64 位 | [下载 x64 安装程序](https://github.com/HUA1255/ai-intel-reader/releases/latest/download/AI-Intel-Reader-windows-x64-setup.exe) |

在 [Releases](https://github.com/HUA1255/ai-intel-reader/releases/latest) 获取同版本源码与 SHA-256 校验文件。Mac 打开 DMG，将应用拖进「应用程序」。Windows 运行安装程序，安装到当前用户。Mac 版使用临时签名，未做 Apple 开发者签名和公证。Windows 版未做发布者签名。系统可能提示无法验证开发者，请先核实来源和校验值。

**首次打开时选择一种使用方式。**

- **本地使用**　点击后自动建立独立资料库。无需配置服务器、令牌或开发工具。通过侧栏的加号添加公开 RSS，也可以导入自己的 OPML。退出应用后后台停止，下次打开会继续使用同一份数据。刷新订阅、抓取正文和请求模型仍需联网。
- **连接已有服务器**　填入私网 HTTPS 根地址和个人阅读令牌，多台电脑共享服务器上的订阅、收藏、阅读进度和摘要。详见[连接步骤](#首次连接与自动登录)。

在应用菜单「AI Intel Reader → 服务器与登录」切换模式，Mac 用 `⌘,`，Windows 用 `Ctrl+,`。本地和远程资料库互相独立，不自动迁移。忘记远程连接不会删除本地资料库。卸载前如需备份，请先退出应用并保存用户数据目录中的 `LocalReader`。加密设置依赖原系统账户。

## 从 Folo 继承了什么

我们从 [Folo 的一个固定版本](https://github.com/RSSNext/Folo/tree/0da9abaa2eb88e354ba5ddb927631f4ac3592496) 出发，直接复用了 Web 和 Electron 客户端的[文章列表](client/apps/desktop/layer/renderer/src/modules/entry-column/index.tsx)和[正文视图](client/apps/desktop/layer/renderer/src/modules/entry-content/EntryContent.tsx)。

- **选文章时看得见正文。** 左边切换订阅，中间浏览时间线，右边读正文。拖动分隔线，就能给长文或代码留出更多空间。
- **技术文章读起来更方便。** 正文里可以直接查看图片、代码块和表格。深浅主题、字体、字号和行距都可以在外观设置里调整。
- **不用离开正文就能操作。** 保留原来的工具栏和快捷键，按 `S` 切换收藏，按 `Ctrl+K` 打开搜索框。

## 我们做了哪些改造

订阅 Anthropic 的研究栏目时，有些条目只给出标题、链接和一个「Alignment」标签。我们把[正文补齐](docs/recovery.md)和[中文摘要](client/apps/desktop/layer/renderer/src/modules/entry-content/actions/ReaderAI.tsx)接进了同一个阅读流程。启用文章助手后，点开这类条目，阅读器会尝试从官网取回正文，在标题下显示摘要、3–5 条要点和关键词。往下滚动就能核对英文原文。

<p align="center">
  <img src="docs/screenshots/demo.gif" width="100%" alt="在今日精选打开文章，自动获取正文并显示中文摘要。按 S 收藏，再从收藏打开同一篇文章，摘要显示已缓存。">
</p>

上图录自 Web 客户端，使用隔离样本和固定的模型回复，部分图标已替换。演示中第一次打开文章时抓取正文并生成摘要，按 `S` 收藏后再次打开，直接读到「已缓存」的结果。

| 使用场景 | 我们做的改造 |
| --- | --- |
| **用自己的电脑管理订阅** | 增加[本地接口适配器](client/apps/desktop/layer/renderer/src/lib/local-reader.ts)，把 Folo 的订阅、文章、未读数和收藏操作接到本机服务。Miniflux 负责采集和保存阅读状态，FastAPI 让 Windows 桌面端和浏览器共用这些数据。 |
| **每天只看最关心的更新** | 增加[今日精选](server/timeline.py)和兴趣专题。每天最多选 10 条，优先展示关注内容和一手来源，同一事件的其他报道可展开查看。想看完整时间线，切到「全部动态」即可。 |
| **读英文研究和工程长文** | 为 [OpenAI](docs/openai.md)、[Anthropic 和 Alignment](docs/anthropic.md) 适配正文提取。加入可选的[文章助手](docs/reader-ai.md)，用自己的 OpenCode Go 密钥生成摘要、双语对读或针对正文提问。只浏览列表不调用模型。 |
| **从桌面切到浏览器继续读** | 把稍后读、阅读位置和摘要缓存保存在本机服务。两端连接同一服务就能[接着读](docs/device.md)。窄屏下，我们把原先的应用下载提示换成了可折叠的文章列表和正文视图。 |
| **凭正文里的一句话找回文章** | 在原搜索框接入[中英文混合检索](client/LOCAL.md#搜索与筛选)。即使订阅只提供了标题，也能在后来补齐的正文里查找「推理」或「HBM」，还可以按来源、栏目和时间筛选。 |
| **从行业新闻追到原始数据** | 增加[数据看板](docs/dashboard.md)。例如查看台积电月度营收时，可以核对报告期、原始单位和修订记录，再沿来源链接查看披露材料。 |
| **把文章交给其他工具** | 新增[复制给 Agent](client/apps/desktop/layer/renderer/src/modules/entry-content/actions/AgentCopy.tsx)，可预览翻译或存储指令，确认后自行粘贴。需要定时取数的程序可用单独授权的[只读 API 和 RSS](docs/external.md)，无需交出个人阅读令牌。 |

**项目范围**　我们在[同一仓库](docs/adr/0002-local-folo.md)维护这份客户端和本地服务，不会自动同步 Folo 的后续更新。公开版聚焦个人阅读，未移植官方账号、会员、社交网络或原生移动应用。

## 快速上手

日常使用直接[下载安装](#下载安装)。以下步骤供需要自行运行常驻后台或开发的人使用。

### 首次检出

本节用于 **Windows x64 后台和客户端**。已有后台的 Mac 用户请直接看[一键源码构建](#一键源码构建)。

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

### 先试读两篇样本

在仓库根目录双击 [Start-Reader.cmd](Start-Reader.cmd)，或运行以下命令。

```powershell
.\Start-Reader.cmd
```

1. 保持命令窗口打开。系统默认浏览器和桌面端启动后，分别输入窗口显示的**样本令牌**。
2. 在「今日精选」打开「推理代码示例」，按 `S` 收藏。切到另一端，在「收藏」里找到它。再按 `Ctrl+K` 搜索 `HBM`。
3. 关闭样本网页，从桌面端菜单退出应用。等命令窗口结束，临时数据库会随之清除。

样本模式不需要模型密钥。要使用真实订阅或开启摘要，请先退出样本，切到个人模式。

## 导入订阅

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

## 开启中文摘要

文章助手默认关闭。选择「本地使用」后，打开「设置 → AI」。若连接已有服务器，在服务器本机管理模型配置。

1. 填入自己的 **OpenCode Go API 密钥**。初始模型为 `glm-5.3-flash`，可改为服务商支持的其他文本模型。实际可用性取决于账号权限。
2. 设置每日请求上限，开启「启用文章助手」并保存。设为 `0` 时只读缓存。「测试连接」也会占用一次请求。
3. 打开一篇公开文章，停留约半秒。阅读器会尝试从支持的来源补齐正文，在标题下方显示摘要。如果只想手动调用，可在当前设备关闭「打开文章时自动生成中文摘要」。

仅浏览列表不会请求模型。再次打开同一版本的文章时，服务会优先复用本地缓存。正文、模型或提示词发生变化后会重新生成。原站限制抓取时仍可打开原文链接。

> **隐私提示**　启用自动摘要后，文章标题和所需正文会发送给 OpenCode Go。文章问答还会发送你的问题。请只对适合发送给该服务的公开内容使用。本地模式由操作系统保护加密密钥，独立 Windows 服务使用 DPAPI，常规备份不包含密钥。反馈问题前请移除令牌、密钥、个人订阅和阅读记录。[了解数据发送与缓存规则](docs/reader-ai.md)

## 在 Mac 上接着读

Mac 可以独立选择「本地使用」。如果要和 Windows 共用同一份资料库，请在 Mac 上连接已有的 Windows 阅读服务。两端共用订阅、收藏、阅读进度和摘要缓存。Mac 不需要安装 PostgreSQL 或 Miniflux，也不需要保存模型密钥。

### 一键源码构建

在 Mac 上安装 Git、Python 3.12、uv、Go 1.26+、Node.js 24（含 npm）和 Xcode 命令行工具。使用与本机芯片匹配的 Node.js。首次构建会下载锁定的客户端、Python 依赖、Go 模块和数据库组件。

```bash
git clone https://github.com/HUA1255/ai-intel-reader.git
cd ai-intel-reader
./scripts/macos/build.sh
open "dist/AI Intel Reader.app"
```

已有检出时先更新源码。构建脚本会检查开源图标、编译界面和本机服务，并为当前芯片组装应用。Windows 构建安装包请参见[桌面发行说明](docs/adr/0005-desktop-release.md)。

### 首次连接与自动登录

以下步骤只适用于连接已有服务器的模式。

1. **先准备 Windows 后台。** 按[导入订阅](#导入订阅)启动个人服务并保持主机在线。建议使用[固定个人阅读令牌](docs/service.md)。临时开发令牌在服务重启后会变化。
2. **配置 HTTPS 入口。** Windows 默认只监听本机。通过受控私网，将一个受 Mac 信任的 HTTPS 根地址转发到 Windows 的 `http://127.0.0.1:18000`。私网应限制访问设备，并允许客户端直接提交阅读令牌。不要把服务、数据库或 Miniflux 直接开放到公网。构建脚本不会修改网络配置。可参考 [Tailscale 私网示例](docs/device.md#windows-私网入口示例)。
3. **打开 Mac 应用。** 填写自己的 HTTPS 根地址，例如 `https://reader.example.com`，不附加 `/api/v1`。输入个人阅读令牌，点击「连接并加密保存」。应用会先校验授权。请核对地址，不要使用样本令牌、只读令牌或模型密钥。
4. **下次启动自动连接。** macOS 钥匙串保护加密密钥，服务器地址与令牌以密文保存在 Mac 的应用数据目录。启动时离线会自动重试。令牌失效时请重新输入。重建应用后，系统可能再次请求钥匙串访问权限。

按 `⌘,` 打开「服务器与登录」，可切换地址或忘记连接。更换服务器或令牌时会使用独立的本机配置，请重新确认自动摘要偏好。忘记连接会删除本机连接密文，能解密时也会清理该连接的本机阅读缓存，不影响 Windows 数据。模型设置继续在 Windows 本机管理。

也可以用 Mac Chrome 打开同一个 HTTPS 地址。浏览器登录与桌面端钥匙串相互独立。详见[连接说明与验收步骤](docs/device.md)和[客户端设计](docs/adr/0004-macos-reader.md)。

## 文档与测试

我们在 Windows 上用 Chrome 和 Electron [验证了同一套阅读流程](docs/acceptance.md)，包括分栏与主题设置、跨端收藏、阅读进度恢复和摘要缓存。自动摘要用[本地模拟模型](tests/native_ai.py)验证，真实模型的回答质量和账号可用性需要另行确认。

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

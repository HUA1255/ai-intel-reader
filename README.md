<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/banner-dark.png">
  <img src="docs/assets/banner-light.png" width="100%" alt="AI Intel Reader · 从 RSS 订阅里打开一篇英文研究文章，先看中文摘要、核心要点和标签，再读原文">
</picture>

**AI Intel Reader 是一款自己部署的 RSS 阅读器，适合跟踪 AI 研究、工程博客和计算产业。**

在 Windows 上收集订阅，用桌面端或浏览器接着读。打开一篇英文文章，先看中文要点，再决定要不要细读原文。<br>
订阅、阅读进度和摘要缓存都保存在自己的电脑上。无需 Folo 账号，关闭 AI 也能正常阅读。

<p>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-AGPL--3.0-3568ac?style=flat-square" alt="AGPL-3.0"></a>
  <img src="https://img.shields.io/badge/client-Windows%20%2B%20Web-e45a1c?style=flat-square" alt="Windows 桌面端与 Web">
  <img src="https://img.shields.io/badge/feeds-RSS%20%2F%20Atom-277c68?style=flat-square" alt="RSS 和 Atom">
</p>

<p><a href="#快速上手">快速上手</a> · <a href="#导入订阅">导入订阅</a> · <a href="#开启中文摘要">开启中文摘要</a> · <a href="#在-mac-上接着读">在 Mac 上接着读</a> · <a href="#文档与测试">文档与测试</a></p>

</div>

## 打开一篇文章

<p align="center">
  <img src="docs/screenshots/demo.gif" width="100%" alt="在今日精选打开文章，自动获取正文并显示中文摘要。按 S 收藏，再从收藏打开同一篇文章，摘要显示已缓存。">
</p>

这段演示录自 Web 客户端。隔离环境使用样本文章和固定的模型回复，两次打开只抓取一次正文、生成一次摘要。演示中部分图标已替换。

| 想做什么 | 在阅读器里怎么做 |
| --- | --- |
| 追踪一组信息源 | 从 OPML 导入订阅，在「今日精选」浏览更新，或按来源和专题筛选。 |
| 判断一篇论文值不值得读 | 启用文章助手后，标题下方会显示中文摘要、3–5 条要点和关键词。往下滚动可对照原文、代码和表格。 |
| 找回之前读过的文章 | 按 `Ctrl+K` 搜索，按 `S` 收藏。桌面和网页连接同一服务时，共享已读、收藏、稍后读和阅读位置。 |
| 深入读一篇文章 | 用「文章助手」翻译标题、双语对读或针对正文提问。也可以用「复制给 Agent」预览并复制指令，自行决定粘贴到哪里。 |

## 快速上手

### 首次检出

当前提供 **Windows x64 源码构建**。先安装 Git、PowerShell 7.3+、Python 3.11+、uv、Node.js 24（含 npm）和 Chrome。构建还会用到 Windows 自带的 `curl.exe` 和 `tar.exe`。

在 PowerShell 中执行以下命令。首次准备需要联网下载依赖，后续启动可以跳过构建。

```powershell
git clone https://github.com/HUA1255/ai-intel-reader.git
cd ai-intel-reader
python scripts/windows/prepare_native.py
uv sync --frozen --project server
pwsh -NoProfile -File scripts/windows/build-folo.ps1
```

构建产物留在当前目录。脚本不会安装 Windows 服务或修改防火墙。已有官方归档时，可按[客户端构建说明](client/LOCAL.md)传入 `-FoloZip` 和 `-ElectronZip`。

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

文章助手默认关闭。先在 Windows 本机用个人阅读令牌登录，再打开「设置 → AI」。

1. 填入自己的 **OpenCode Go API 密钥**。初始模型为 `glm-5.3-flash`，可改为服务商支持的其他文本模型。实际可用性取决于账号权限。
2. 设置每日请求上限，开启「启用文章助手」并保存。设为 `0` 时只读缓存。「测试连接」也会占用一次请求。
3. 打开一篇公开文章，停留约半秒。阅读器会尝试从支持的来源补齐正文，在标题下方显示摘要。如果只想手动调用，可在当前设备关闭「打开文章时自动生成中文摘要」。

仅浏览列表不会请求模型。再次打开同一版本的文章时，服务会优先复用本地缓存。正文、模型或提示词发生变化后会重新生成。原站限制抓取时仍可打开原文链接。

> **隐私提示**　启用自动摘要后，文章标题和所需正文会发送给 OpenCode Go。文章问答还会发送你的问题。请只对适合发送给该服务的公开内容使用。密钥由 Windows 当前运行账户加密保存，常规备份不包含密钥。反馈问题前请移除令牌、密钥、个人订阅和阅读记录。[了解数据发送与缓存规则](docs/reader-ai.md)

## 在 Mac 上接着读

**Mac 不会自动发现 Windows 后台。** 在 Mac 上使用 Chrome 即可，无需再装采集程序。当前没有提供 macOS 安装包。

1. 保持 Windows 主机和个人阅读服务运行。默认地址 `127.0.0.1:18000` 只能在该主机访问。
2. 在受控私网内配置带身份校验的 HTTPS 入口，将请求转发到 Windows 本机的阅读器端口。证书需要受 Mac 信任。不要把数据库、Miniflux 或阅读器端口直接开放到公网。
3. 在 Mac Chrome 打开这个 HTTPS 地址，输入同一位读者的个人阅读令牌。再打开已收藏的文章，核对星标和阅读位置。模型密钥仍在 Windows 本机管理。

Windows 上已验证 Chrome 与 Electron 接续阅读。Mac 跨机访问和系统剪贴板仍待实机验证，详见[节点配置](docs/windows.md#从-mac-阅读和复制)和[跨设备验收](docs/device.md)。

## 文档与测试

Miniflux 负责采集和保存订阅，FastAPI 提供阅读、搜索与文章助手接口。基于 Folo 的 Web 和 Electron 客户端共用这套服务。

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

本仓库仅发布源码。上游限制再分发的图标未包含在仓库中，构建脚本会从固定快照中提取供本机使用。请勿分发这些图标或含有它们的构建产物。

[客户端来源与修改记录](client/LOCAL.md) · [首图源文件](docs/assets/banner.html)

# 可分发桌面客户端和本地模式

## 决定

沿用现有 Electron 连接窗口和 Folo 阅读页，支持 Apple 芯片、Intel Mac 与 Windows x64。在启动页提供「本地使用」和已有服务器连接。远程模式继续限制为 HTTPS。本地模式在当前用户目录下创建独立资料库，无需连接其他机器。独立 Windows 常驻服务的安装、端口和数据目录保持不变。

本地运行同一套 FastAPI、Miniflux 和 PostgreSQL。Electron 主进程用系统 safeStorage 保护本机凭据，通过子进程管道传入启动配置。每次启动创建新的 API 令牌，服务只绑定回环地址。只有本机资料库可以通过内置连接管理本机 AI 设置。切换到远程服务器或退出应用时关闭管道并停库。切换不合并两边数据。

## 来源和发布

- 界面图标用 [MingCute Design](https://github.com/Richard9394/MingCute) 的 Apache-2.0 公开集替换受限资源。类名映射见 [reader-icons.json](../../client/packages/configs/tailwindcss/reader-icons.json)，构建不再接触被排除的目录。
- 采集使用 [Miniflux 2.3.6](https://github.com/miniflux/v2/tree/2.3.6)，数据库使用 [embedded-postgres](https://github.com/leinelissen/embedded-postgres) 提供的 PostgreSQL 17.12 原生包。下载校验和、Go 编译和 Python 冻结见 [build_service.py](../../scripts/desktop/build_service.py)。分发时携带相应的 Apache-2.0、MIT、PostgreSQL 许可及依赖声明。
- 使用 Git、Node 24、Python 3.12、uv、Go 1.26+。Mac 需要 Xcode 命令行工具，执行 `./scripts/macos/build.sh`。Windows x64 需要 PowerShell 7.3+ 和 Inno Setup 6.3+，执行 `./scripts/windows/installer.ps1`。独立服务仍按原命令构建。
- 调整 `macos/package.json` 版本和 [发布说明](../release.md)，在 main 手动运行 Desktop installers 并勾选 publish，或推送指向 main 的对应版本标签。未勾选的手动运行只构建测试。工作流分别验证内置服务、应用和远程连接，检查打包目录，仅上传三个安装包。待三端通过后独立发布任务生成 SHA-256 和对应源码标签。首次发行不包含开发者证书，macOS 仅临时签名，Windows 未签名。

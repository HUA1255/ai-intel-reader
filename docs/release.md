## 选择安装包

- **Apple 芯片 Mac** 下载 `AI-Intel-Reader-macos-arm64.dmg`，**Intel Mac** 下载 `AI-Intel-Reader-macos-x64.dmg`。打开后将应用拖进「应用程序」。
- **Windows x64** 下载 `AI-Intel-Reader-windows-x64-setup.exe`，按向导安装到当前账户。

首次启动选「本地使用」即可创建自己的订阅库。也可以填写已有服务器的私网 HTTPS 地址和个人令牌。应用菜单里的「服务器与登录」可切换模式，两个资料库互相独立。中文摘要可在本机 AI 设置中启用，需要自己的 OpenCode Go 密钥。

Mac 版仅临时签名，未经 Apple 开发者签名和公证。Windows 安装程序未签名。请从本仓库下载，并使用 `SHA256SUMS.txt` 核对文件。Mac 可用 `shasum -a 256 文件名`，Windows 可用 `Get-FileHash 文件名`。本页的 Source code 对应该版本的源码及构建脚本。

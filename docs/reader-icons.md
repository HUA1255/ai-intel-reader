# 订阅图标

侧栏、文章列表和阅读标题沿用 Folo 的 `FeedIcon`。同一来源共用一次授权查询，图片解码失败或无可用图标时显示原来的彩色首字。Web 和 Electron 均不把站点地址发送给 Folo 或第三方图标服务。

`GET /api/v1/sources/{id}/icon` 只接受个人阅读授权。响应的 `icon` 为图片数据 URI 或 `null`。服务先读 Miniflux 已缓存的来源图标，检查文件类型、文件头和 256 KiB 上限。没有可用缓存且订阅未暂停时，再按以下规则尝试公开站点。

- 已登记的 OpenAI 和 Anthropic 来源使用对应官网的 `/favicon.ico`，包括第三方订阅镜像、Anthropic 官网索引和 Alignment。
- 其他来源只尝试已订阅主机的 HTTPS `/favicon.ico`，不转发订阅路径、参数、凭据或文章地址，也不跟随订阅中任意指定的站点域名。下载时沿用公开图片的网络校验。站点仍可见服务端的访问 IP。
- 同一站点的并发请求合并，服务进程按小时缓存成功及失败结果，最多保留 128 个缓存项。重启服务会清空这部分缓存。

## 隔离验证

用 `-ServiceUrl http://127.0.0.1:18200` 运行 [Windows 构建脚本](../scripts/windows/build-folo.ps1)，准备[原生引擎](native-engine.md)后，在仓库根目录运行以下命令。

```powershell
uv run --frozen --project server python -m unittest tests.test_sources
uv run --frozen --project server python tests/native_icons.py
```

第二条命令用回环端口 18200–18203 和临时数据库，通过本地 Atom 站点验证 Miniflux 图标、Web 和 Electron 三处显示、页面无外部请求，以及 Web 坏图回退。若复用其他构建，可将 `AI_READER_E2E_PORT` 指向对应的空闲服务端口。

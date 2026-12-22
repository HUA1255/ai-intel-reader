# 本地 Folo 客户端

源码来自 [RSSNext/Folo 0da9abaa2eb88e354ba5ddb927631f4ac3592496](https://github.com/RSSNext/Folo/tree/0da9abaa2eb88e354ba5ddb927631f4ac3592496) 的 [ZIP](https://codeload.github.com/RSSNext/Folo/zip/0da9abaa2eb88e354ba5ddb927631f4ac3592496)，作者 Folo Team。2026-12-22 核对 Git 归档注释与提交号，ZIP 的 SHA-256 是 784f1136c388f147717c8928f149510f7fd835f298d4364122982076478aa26c。保留 [AGPL-3.0 许可与例外](LICENSE)、[上游声明](README.md)、原锁文件和工作区定义。对应修改源码在本仓库同一版本的 [client/](./)，沿用该许可。没有上游 Git 关联。

## AI Intel Reader 公开版修改记录（2026-12-22）

本版提供 Web 与 Electron 客户端，接入本机订阅、阅读状态、全文与中文摘要缓存。仅保留这两个客户端所需的应用和共享包，移除上游移动应用、发布配置和第三方服务预设密钥。查找栏使用重新绘制的箭头与关闭图形。其余图标的来源见[第三方许可](third-party-licenses/README.md)。

## 导入差异

- MingCute 保留 icons/mgc 下全部版权，禁止再分发。此目录和据此生成的移动图标不进 Git。个人本机构建前用 Python 3.11 运行 `python client/restore_icons.py`，可传入已下载 ZIP 的路径，校验后仅提取图标。勿发布含这些图标的构建产物。
- 排除签名材料 dev.pfx、certificate.pem 、移动端 Google 服务配置和 iOS 的 .xcode.env，省略上游忽略的 buildServer.json。不使用官方签名和发布流程。
- [导入检查](../tests/client/test_folo_import.py) 可从项目根目录直接用 Python 运行。检查原许可、工作区和锁文件摘要、作者与入口。

## Windows 本地构建和基线

2026-12-22 在 Windows x64、PowerShell 7、Python 3.11、Node 24、pnpm 12.5.1、Chrome、Electron 44.4.3 下验证。从项目根目录运行以下脚本。首次安装要求能访问 npm、GitHub 和 Electron 官方发行包。脚本将 pnpm 装在 client/.generated/tools 内，用冻结锁并跳过依赖生命周期脚本，单独准备 Electron，不注册 Git 钩子。

~~~powershell
pwsh -NoProfile -File scripts/windows/build-folo.ps1 -Baseline
~~~

可用 -FoloZip 和 -ElectronZip 指定已下载的官方归档。前者检查固定提交及 SHA-256，后者使用锁定 Electron 包附带的 checksums.json 检查 Windows x64 文件。相同检出已安装并还原图标时可用 -SkipInstall。不要在不同检出之间直接共享 node_modules，其中的工作区链接指向各自的源码。

- 基线模式设置 VITE_FOLO_BASELINE=1，使用 [回环样本](../tests/client/fixture.mjs)，仅监听 127.0.0.1:38537，模拟上游 SDK 的最小读接口。增量同步端点故意返回 404，让原组件使用订阅、条目和计数查询。样本不接模型，原摘要框显示不可用。控制台未注册统计器的警告来自已停用的埋点。停用本地构建的官方统计初始化、默认 Firebase 推送、应用更新、渲染层热更新和自动安装。
- [验收脚本](../tests/client/baseline.mjs) 使用临时配置启动 Chrome 和 Electron。展开 AI 研究分组，选中首篇文章，检查第二篇只有一行、代码块可读、设置中的源码可下载。已有基线构建时可单独运行 node tests/client/baseline.mjs。截图保存在本机 client/apps/desktop/out/baseline/web.png 和 electron.png，不分发图标。两端都是 1440 × 900、单倍缩放、简体中文、默认字体、浅色。Windows 标题栏让列表与正文下移约 20 像素。
- 常规构建省略 -Baseline，可用 -ServiceUrl 指定本地服务根地址，默认为 http://127.0.0.1:18000。Web 输出在 client/apps/desktop/out/web，Electron 在 client/apps/desktop/dist。请用同源静态服务器提供 Web 根目录并支持前端路由回退。设置 → 关于的源码入口指向 /folo-source.zip。构建脚本用 Git 的 HEAD 导出已提交的客户端、构建和验收源码。交付前从干净检出重新构建，确保压缩包与二进制对应。

## 打开本地阅读器

常规构建完成后，FastAPI 在同一个地址提供 Web 页面和数据接口。刷新时间线与设置深链接会回到原路由。先按[原生引擎说明](../docs/native-engine.md)准备本机程序，执行上方构建命令时省略 `-Baseline`。从仓库根目录运行以下任一命令。

~~~powershell
# 启动临时采集链路，打开浏览器和桌面端
uv run --frozen --project server python scripts/windows/start-reader.py

# 启动临时采集链路，自动验收两端并关闭
uv run --frozen --project server python scripts/windows/start-reader.py --test

# 已有个人 FastAPI 服务时，只启动桌面端
uv run --frozen --project server python scripts/windows/start-reader.py --desktop
~~~

前两条命令可加 `--bin-dir <原生程序目录>`。它们使用临时数据库与两篇本地 Atom 文章，端口见原生引擎说明。样本地址为 http://127.0.0.1:18000 ，两端分别输入样本阅读令牌 `sample-reader-only`。保持终端打开，完成后从桌面端菜单退出，脚本会关闭临时服务并清除临时数据。禁止将样本令牌、数据库或允许私人地址的采集配置用于个人部署。

个人服务按原生引擎说明启动，浏览器访问服务根地址。两端输入服务端配置的阅读令牌，客户端无需引擎凭据。Web 令牌仅保存在同源标签页的 sessionStorage。桌面令牌由主进程保存在内存，桌面配置保存在忽略的 data/reader-profile。切换服务时应隔离浏览器配置及桌面配置，以免不同数据集复用条目 ID 和离线缓存。个人服务与临时样本请勿同时监听同一端口。

[客户端适配器](apps/desktop/layer/renderer/src/lib/local-reader.ts)将原版订阅、条目、阅读计数和收藏请求转换到本地 API。新增接口可以直接使用 `readerFetch("/api/v1/…", options)`，方法与正文通过 options 指定，桌面端限回环服务和文本请求体。未适配的 SDK 路径返回 404。收藏排序时间暂用发现时间，引擎没有在当前接口中提供收藏发生时间。

[双端验收](../tests/client/reader.mjs)在 Chrome 与 Electron 上使用临时配置，覆盖无效令牌、分组展开、选择订阅、代码和表格、自动已读、快捷键 S 切换收藏、刷新及返回。同一测试还检查样本读取期间渲染页面无外部 HTTP 请求。Web 特别检查另一调用者修改收藏后切回标签页，以及中断一次实际写请求后的界面回滚。测试输出的 401 与 ERR_CONNECTION_FAILED 分别来自无效令牌和网络故障用例。截图保存在本机 client/apps/desktop/out/reader/，仅供本地核对。测试未覆盖真实 Mac、服务安装及联网文章。

## 已读、收藏和稍后读

打开正文后自动记为已读。正文获得焦点时按 S 切换星标。使用正文工具栏的时钟加入或移出稍后读，侧栏的收藏、稍后读和已读分别打开原生条目列表。切回窗口、重连和刷新时重新获取状态。

- Miniflux 保存已读和收藏，取消收藏后按引擎原策略处理。稍后读只在阅读器的 SQLite 中记录用户和条目 ID，不设置星标或分享，不延长正文保留时间。
- 登录后的 `PATCH /api/v1/me/items/{id}` 接受 `read`、`starred`、`later` 布尔值，重复写同一值保持幂等。列表和详情返回这三个字段。`GET /api/v1/items?state=later` 可改用 `read`、`unread`、`starred`。翻页要保留筛选条件并原样传回 `next_cursor`。
- 在仓库根目录执行 `uv run --frozen --project server python tests/native_later.py`，可加 `--bin-dir <原生程序目录>`。该测试使用回环端口 15439、18089、18009，重启隔离的数据库、引擎和服务后核对状态，直接通过引擎 API 检查星标与分享。双端操作沿用上方验收命令。

## 复制给 Agent

正文工具栏的复制按钮直接复制默认指令，初始为翻译。旁边的箭头打开交接模板。列表悬停或键盘聚焦时也可打开，触屏直接点列表中的复制图标。切换翻译或存储后可编辑、预览、恢复预设和设为默认。点「保存」写入个人偏好，点「复制」只使用本次预览。只有勾选「附上正文」才附上已载入的文章文本，每次打开菜单都要重新选择。也可只复制原文链接。剪贴板不可用时手动复制已选文本。

模板支持 `{{title}}`、`{{source}}`、`{{published_at}}` 和 `{{url}}`。缺少链接变量会另起一行补上发布方链接。日期使用 UTC 日期，缺失时显示「未披露」。个人设置中的 `templates` 对象保存 `translate`、`store` 两段指令与 `default` 选择。复制不会主动向外部 Agent 发送消息。

在测试检出按上文构建，加 `-ServiceUrl http://127.0.0.1:21300`。运行 `uv run --frozen --project server python tests/native_copy.py`，可加 `--bin-dir <原生程序目录>`。测试占用回环端口 21300、21301、21302，使用临时数据库和合成文章。Chrome 和 Electron 用内存替身拦截剪贴板写入，核对安全上下文、点击激活、指令全文、权限拒绝和手动选择。测试也从引擎检查收藏与分享状态。系统剪贴板与 Mac 跨机复制仍需按 [Windows 验收说明](../docs/windows.md) 实测。

## 今日精选与全部动态

直接进入首页默认打开「今日精选」。沿用原侧栏和时间线，可在底部或侧栏切到「全部动态」。浏览器和桌面端传入自己的 IANA 时区，按发现日期选当天内容。相同原文链接只保留最新一条，优先已识别的厂商订阅，再按发现时间和 ID 倒序，最多 10 条。无匹配时显示空态，不补前一天的文章。点击工具栏刷新才从头获取新条目。

`GET /api/v1/items?view=featured&timezone=Asia/Shanghai` 返回单页。直接调用未传时区时按 UTC 计算。`view=all` 是 API 默认值。翻页时原样传回 `next_cursor` 并保持筛选一致。引擎按发现时间、ID 倒序输出，日期 `before` 条件针对首发时间，因此服务端根据双列边界校准引擎偏移量。

双端验收沿用上面的 `start-reader.py --test`。另在构建完成后执行 `uv run --frozen --project server python tests/native_timeline.py --web`，可通过 `--bin-dir` 指定原生程序目录。临时端口 15433、18180、18100。先用 50 条记录验证翻页期间新增文章，再验证 Chrome 翻页失败后继续重试和从正文返回。不加 `--web` 时只测 API。

## 搜索与筛选

从侧栏放大镜或 Ctrl+K（Mac 用 ⌘K）进入 Folo 原搜索框。搜索范围覆盖全部动态。可留空关键词，只选来源、厂商、栏目、阅读状态、主题或首发日期。上下键选择，回车打开正文，标题链接回到原站。重置筛选保留关键词。

`GET /api/v1/items` 新增 `q`、`topic`、`since`、`until`。主题按标签、标题或正文中的词匹配，空格分隔的词需全部出现。日期格式为 YYYY-MM-DD，按 `timezone` 计算，包含首尾两天，缺少首发日期的条目不参与日期筛选。搜索与 `source`、`publisher`、`section`、`state` 可组合。更换条件时从第一页重新查。

Windows 原生 Miniflux 2.3.6 在本仓库的两条 Atom 样本上，`search` 查询“推理”“HBM”“AI 芯片”分别命中 0、1、0 条。英文沿用引擎搜索。中文混排及引擎未收录的补齐正文需要回退到分页读取，按可见文本匹配，不另存搜索副本。大库里筛选低频词可能较慢。外部内容通过 nh3 过滤，正文链接和媒体只接受通过公开地址检查的 HTTP(S) 地址。

在仓库根目录执行 `uv run --frozen --project server python tests/native_search.py` 可对照引擎和 API 的召回，支持 `--bin-dir <原生程序目录>`。测试独占回环端口 15511、18211、18111。若要同时跑 Chrome 和 Electron，在独立测试检出中按上文构建，加 `-ServiceUrl http://127.0.0.1:18111`，再给测试命令加 `--client`。浏览器测试还会检查窄屏长代码。测试专用构建不要用于正式服务。

## 阅读布局、偏好和进度

首次从首页进入「今日精选」。以后从首页打开上次的文章视图或订阅，明确指定的条目链接仍优先。窗口宽度不足 768 像素时，通过列表左上角展开侧栏，点正文左上角返回。原生移动时间线保留列表锚点。Ctrl+K 聚焦搜索框，输入关键词后按回车阅读。设置 → 外观可改主题、字号、行距和字体。拖动侧栏或时间线分隔线可调宽度。

授权后的 `GET /api/v1/me` 在 `settings` 中返回个人偏好。`PATCH /api/v1/me/settings` 按顶层字段替换，返回合并后的偏好对象。支持 `view`、`theme`、`layout`、`appearance`、`templates`（对象）和 `interests`（字符串列表）。例如发送 `{"view":"all","theme":"dark"}` 即可保留其他字段。两端登录时载入偏好。逐篇保存 `PATCH /api/v1/me/items/{id}` 的 `position` 非负整数，单位为正文滚动像素。字号、图片加载或窗口宽度变化会令同一位置对应的段落略有偏移。

常规构建后执行 `uv run --frozen --project server python scripts/windows/start-reader.py --test --layout`，可加 `--bin-dir <原生程序目录>`。两端先在相同样本上阅读和调整设置，再分别以空白配置重启并读取服务端状态。单独用 `tests/native_later.py` 验证引擎、应用与数据库重启后仍有逐篇进度。

对照图仅在本机构建目录 `client/apps/desktop/out/reader/` 中保存。对照 Chrome 和 Electron 的 `wide-code`、`wide-light`、`wide-dark`、`settings`、`narrow-list`、`narrow-sidebar`、`starred`、`narrow-search`、`narrow-light`、`narrow-dark` 和 `resume`，均用简体中文、单倍缩放、同一份 `tests/sample.atom`。宽屏为 1440 × 900，窄屏为 420 × 820。Windows 桌面端保留标题栏和窗口控件，正文和列表相对浏览器下移约 20 像素。窄屏原快照显示下载入口，本地版改用原有折叠列表与正文，辅助动作归入更多菜单。深色和浅色截图分别使用中等和默认字号，分栏调整后侧栏加宽约 26 像素。基线构建仍保留快照下载入口。

# 变更日志 / Changelog

格式参考 Keep a Changelog，版本遵循语义化版本。

## [1.1.0] — 2026-12-13

新增「RK 工作台」：自研 DSH 插件 + 工具箱入口级集成。

### 背景

调研 `dsh-lynx-releases`（韦东山 LYNX，闭源 `UNLICENSED` 的 DeepSeek Harness 全志插件）后，
决定**按公开功能描述做独立实现**（不反编译、不复制、不再分发其代码），并把平台换成瑞芯微。
详见 `docs/lynx-research.md`。

### 新增

- `plugins/dsh-rk-workbench/`：独立 MIT 插件（Node/ESM，无 bundler）。
  官方 bundle 规范：`package.json` 的 `dsh.bundle.patch` + `dsh.client`、`cordis.patch.yml`、
  `index.js`（Host，25 个 `rk_*` 工具）、`client.js`（`window.__ModuleLoader__` + 右栏 tab）。
  `lib/` 下零第三方依赖：板卡 CRUD、文档站检索、**rkdeveloptool / upgrade_tool 烧录计划
  （默认 dry-run）**、共享串口状态机、SSH 命令、SDK 探测、会话关联；
  `lib/soc.js` 是 SoC 单一源（4 个型号）。
- 工具箱入口级集成：侧栏第三个工具页（`#rk`）+ `app/api/rk.py` 的只读
  `GET /api/rk/status` + `app/web/js/rk.js`。状态探测只读本机文件与 PATH、只 GET
  DSH Web 探活，**不启动/不执行 dsh/npm**，不碰四个单一源，不新增 Python 依赖。
- `tests/test_rk.py` 9 项回归（状态结构、SoC 单一源、缓存、bundle 契约、前端接线）。

### 验证

- 插件：`npm test` 8 项全绿（含 jsdom 真实挂载 `client.js` 并点击交互）；
  `npm run check`（`dsh-plugin verify .`）通过：打包 14 文件 → 安装 tarball → 导入 host → 挂载面板。
- 工具箱：`python -m unittest discover -s tests -t . -v` **49 项全绿**（原 40 + 新 9）。
- 临时起 8799 实测 `/api/rk/status` 200、首页含 `#rk`，Chrome headless 截图
  `data/shots/rk_entry.png` 核对布局正常。

### 补记：同日实机部署（12:35–12:45）

用户在 `D:\DSH` 装好桌面版 Harness `0.3.0-rc.1` 并打开后，实跑
`dsh plugin --profile desktop add "D:/Function tools/plugins/dsh-rk-workbench"`：
pnpm 把插件以 `link:` 写进 `~/.dsh/profiles/desktop/package.json` 的 `dependencies`
并追加到 `dsh.profile.bundles`；用 profile 副本 `--dump-config` 确认
`# == dsh-rk-workbench` 层挂载，后端 host 进程以该 profile 为根启动。
桌面版 CLI 不在 PATH，故 `app/api/rk.py` 新增 `_find_dsh()` 只读探测桌面版默认路径，
安装命令同步改为 `--profile desktop`；全量测试 **50 项全绿**（原 49 + 1）。
详见 `docs/verification.md` 第 9.1 节与 `plugins/dsh-rk-workbench/README.md` 的"部署机制"。

### 补记：工作台交互 Bug 修复（13:xx，同日）

用户实机反馈三个问题，逐一修复（全部在 `plugins/dsh-rk-workbench/`）：

1. **串口要自动识别**：client 半体跑在浏览器里无法 spawn 系统命令，改为 host 半体
   经 `webServer` 服务暴露只读端点 `GET /rk/serial-ports`（内部调已有 `listPorts()`，
   对标 `dsh-plugin-toolkit` 的 `/toolkit/check` 用法），client 侧 `fetch` 填充下拉框；
   识别不到时给"手动输入 + 重新扫描"兜底。`inject` 增补 `webServer`。
2. **波特率选项太少**：`BAUDS` 从 6 档扩到 9 档（9600/19200/38400/57600/115200/
   230400/460800/921600/1500000）。
3. **界面不能滚轮 + 保存提示鸡肋**：主区容器加 `height:100% + overflow-y:auto`；
   保存按钮旁改成一句面向零基础用户的说明（"保存后点左侧『新会话』提问，AI 自动带上你填的开发板信息"），
   并配 `role=status` 的保存结果反馈。

插件 `npm test` 8 项全绿、`npm run check` 通过（packed 17 file(s)）。串口自动枚举的
`webServer` 端点已确认 DSH 桌面版 host 挂载了该服务（`ctx.webServer.protocol/port`），
但"真实窗口里下拉框是否列出 COM 口"仍需用户重启 DSH 后确认。

### 明确未验证（UI 已标 `!`）

右栏面板在真实 DSH 窗口中的显示、25 个 `rk_*` 工具被 AI 实际调用，
以及真实 RK 板子的烧录 / 串口 / SSH 实机联调（默认 dry-run 或明确 `not_implemented`）。
详见 `plugins/dsh-rk-workbench/README.md` 与 `docs/verification.md`。

## [1.0.3] — 2026-12-08

彻底解决抖音「只拿到作品信息, 没有拿到视频直链」，不再要求用户手动 F12 抓直链。

### 根因

旧实现用 `--dump-dom` 后在 DOM 里正则找播放地址。但抖音播放器拿到地址后立刻换成
`blob:` 播放，**地址根本没留在 DOM 里**；`_ROUTER_DATA` 也只剩页面配置。
所以这不是"有时抓不到"，而是**只要页面走了 blob 就必然抓不到**。

### 变更

- 新增 `browser.render()`：一次 Chrome 调用同时产出 DOM 与 **netlog（浏览器实际发出的
  每个请求）**。取数改为从请求记录里拿媒体 URL，不再依赖"地址还留在 DOM 里"。
  - `--net-log-capture-mode=Default`：含完整 URL 查询串（签名参数不能截断），但不记 cookie；
  - `--autoplay-policy=no-user-gesture-required`：否则播放器可能只挂封面不请求媒体流；
  - netlog 约 17MB，**只在临时目录生成、读完立刻删除**，只提取 URL，隐私面收敛在一个函数。
- **归属校验三道关**，确保不下错片子：
  1. `__vid == aweme_id` 直接采纳；
  2. 无 `__vid` 但同播放会话（`ft`/`l`）→ 待验证；
  3. 取前 256KB 解析 MP4 `mvhd` 时长，与确认流相差 >1s 的丢弃。
     实测同一作品 1000/1220/2110kbps 三条流时长都是 16.21s，相邻作品则必然不同。
- 去重：多 CDN 副本按 `/video/tos/` 路径合并；不同码率是不同清晰度，按 `br` 去重后从高到低
  排序，第一条标「原画」，最多 3 条。
- 每条流用 `Range` 探测真实大小与 `content-type`，界面上的「原画 · 4.2MB」是真数字；
  顺带过滤 403/404 死链。解析出的 `duration` 也回填到作品信息（此前抖音是 0）。
- 重试目标从 3 个减到 2 个（PC 页 7s → 分享页 9s），失败时 warnings 会写明
  "渲染了几个页面 / 记录了多少条请求 / 多少条播放地址 / 多少条属其它作品"。
- 明确**不猜封面**：netlog 里的图片候选混着信息流其它作品，宁可留空也不给错图。

### 验证

- 3 条真实链接：18.7s / 17.7s / 19.9s，各 **2 条流**（原画 + 标清），时长校验一致。
- 下载链路：`206`、`content-range: bytes 0-1023/4379469`、文件头 `ftypisom`。
- 同一链接 5 分钟内二次解析 **0.0s**；B 站回归 0.9s / 6 条流。
- 测试 32 → **40 项全绿**（新增流选择 5 项 + MP4 时长解析 3 项）。

## [1.0.2] — 2026-12-07

修复启动即报 `[Errno 10048]`（端口被占用）、`run.bat` 窗口闪退，以及抖音偶发"只拿到作品信息"。

### 修复

- **端口冲突自愈**：`run.py` 启动前探测端口 —— 是"本服务"就直接提示已在运行并打开浏览器
  （退出码 0，不再报错）；是"别的程序"就自动顺延到 8767…8778，并把实际端口写入 `data/port.txt`。
- **浏览器就绪后再打开**：不再先弹一个打不开的页面（原 `run.bat` 里的 `start` 时机错误，已移除）。
- **`run.bat` 一闪而过的真正原因**：脚本里的 UTF-8 中文被 cmd 按控制台代码页解析，
  多字节字符把 `echo` 截成 `ho`，整段脚本错乱。现改为**纯 ASCII**（非 ASCII 字节数 = 0），
  中文提示全部由 Python 打印（走 Unicode 控制台 API）。
- 新增 **`stop.bat`**：按 `data/port.txt`（或 8766）找到监听进程，**只结束 python 进程**，
  占用者是其它程序时跳过并提示。
- **抖音解析抗抖**：单页单次渲染常因播放器初始化时机而抓不到地址，改为三目标重试
  （PC 页 9s → 分享页 13s → 移动分享页 13s）；播放地址域名放宽到
  `douyinvod / zjcdn / byteicdn / douyincdn / amemv / snssdk`；图集作品会捞 `aweme-images`。
- **诊断信息**：当页面里抓到播放地址但 `__vid` 全不匹配时提前放弃（防止下错相邻视频），
  并把"渲染了几个页面 / 匹配几条 / 丢弃几条"写进 warnings，便于定位。
- **解析缓存**：同一 URL 5 分钟内重复解析直接命中缓存（抖音第二次 0 秒）。

### 验证

- 三种启动场景实测：重复启动 → 提示已在运行且 exit 0；端口被外部占用 → 自动 8778 且健康检查通过；正常启动 → 200。
- 抖音 3 条真实链接：9.0s / 12.3s / 12.6s，均 1 次尝试拿到直链；同一链接二次解析 0.0s。
- B 站回归：1.0s，6 条流。

## [1.0.1] — 2026-12-07

修复"解析抖音提示 Failed to fetch"以及抖音直链获取。

### 修复

- **`Failed to fetch` 的真正原因**：上一轮启动的后台服务进程随会话结束被回收，浏览器连不上。
  现已改为常驻启动，并在前端加了断线提示条（可原地"重连"，无需刷新）。
- 前端在"根本没连上"时不再抛出浏览器原文，而是给出可操作提示：
  区分"服务已退出"与"用 file:// 直接打开了 index.html"，后者会显示全屏指引。
- 解析结果现在会展示 `warnings`（此前接口返回了但界面没渲染）。
- 无直链的"部分成功"场景不再空白，改为显示手动直链的操作步骤。

### 变更

- **抖音解析器改为三级策略**：分享页 HTTP → 本机 Chrome/Edge 无头渲染 → JSON-LD 元数据。
  平台已不再从分享页返回视频数据（`videoInfoRes` 消失），旧路径必然失败。
- 新增 `services/video/browser.py`：把本机浏览器当 JS 执行引擎（`--dump-dom`），
  自动探测 Chrome/Edge，可用 `TOOLBOX_CHROME` 指定路径，找不到时静默降级。
- 直链正确性校验：只接受 `__vid` 等于目标作品 ID 的流，避免抓到推荐位/合集里的相邻视频。
- 新增 4 个单测（抖音 DOM 抽取、浏览器桥），共 32 项。

### 实测

- 抖音真实链接：解析 9.4s → 6.0MB 无水印 MP4，`206 + content-range` 正常，文件头 `ftypisom` 合法。

## [1.0.0] — 2026-12-07

首次交付。两个工具端到端可用。

### 视频解析助手

- 新增 B 站解析：元数据、多分P（章节带累计时间码）、多清晰度（DASH + MP4 合一 + 音频轨）、字幕（登录态）。
- 新增抖音解析：分享页 `_ROUTER_DATA` 抽取、多码率、`playwm→play` 无水印、图文作品。
- 新增小红书解析：`__INITIAL_STATE__` 抽取、`masterUrl` + `originVideoKey` 双路、图文作品。
- 新增通用兜底：`og:video` / `<video src>` / 直链 mp4。
- 新增令牌化代理下载：带 Referer/UA、支持 `Range`（网页内可拖动进度条）、UTF-8 文件名。
- 新增内容总结：LLM（OpenAI 兼容，map-reduce）与本地抽取式双引擎，自动降级并在 UI 标注引擎。
- 分享文案自动提链接（抖音"复制打开抖音…"整段粘贴可用）。
- 深链 `?u=<url>&sum=1` 直接进入解析结果。

### 电路元器件封装助手

- 新增 6 大封装族参数化生成：CHIP / SOIC(双列) / QFP(四边) / QFN·DFN(无引脚) / BGA / DIP·排针。
- 新增 IPC-7351 风格补偿（密度 A/B/C 的 toe/heel/side、环宽、钻孔余量、庭院外扩）。
- 新增 27 个封装预设 + 前端由 schema 动态渲染表单（加字段不改前端）。
- 新增规格书辅助解析：页面打分定位、2.2x 渲染、型号/引脚数/间距/本体正则抽取、尺寸原文行。
- 新增导出：KiCad `.kicad_mod`、Altium DelphiScript `.pas`、Allegro padstack `.pad` + SKILL `.il` + 位置 CSV、STEP AP214、DXF R12、焊盘 CSV、参数说明 Markdown、整套 README。
- 新增 SVG 预览（焊盘编号、1 号脚标记、庭院虚线、通孔钻孔）。
- 新增格式自检矩阵：括号/引用/段结构/XML 合法性；未实机验证的项标 `!`。
- 一键 ZIP 打包，产物落 `data/exports/<eid>/`。

### 工程

- `run.py` 启动器：自动探测离线环境 site-packages（本机 PyPI 不可用）。
- 28 项 unittest（几何、导出、解析样张、总结、API 冒烟）。
- 规格书样张生成脚本 `tests/make_sample_datasheet.py`。
- 文档：README / HANDOFF / ARCHITECTURE / video-parser / footprint-engine / verification / roadmap / DECISIONS。

### 已知问题

- Altium / Allegro 导出脚本**未在实机验证**（本机无对应软件），详见 `docs/verification.md`。
- 抖音 / 小红书**未用真实链接实测**，仅有样张单测。
- DASH 高画质流无音轨，合并需 ffmpeg（未集成，UI 已提示）。
- 无字幕视频的总结依赖简介，内容可能偏薄。
- BGA 的 3D 只有本体，不含焊球。

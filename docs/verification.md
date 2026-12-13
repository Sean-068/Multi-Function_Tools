# 验证矩阵 / Verification

本文档记录**每一项能力到底怎么被验证过**，以及哪些只是"按规范写好了但没实机跑过"。
接手时请以本表为准，而不是以"代码看起来完整"为准。

最后更新：2026-12-13

## 1. 自动化测试

```bash
python -m unittest discover -s tests -t . -v
```

结果：**50 项全部通过**（v1.1.0 起；原 40 项 + `tests/test_rk.py` 10 项，约 0.6s）。

覆盖内容：

| 测试 | 断言要点 |
| --- | --- |
| `FootprintGeometryTests.test_all_presets_build` | 27 个预设都能生成；焊盘编号唯一；焊盘数 = pin_count（EP 除外） |
| `test_courtyard_contains_pads` | 所有焊盘包围盒都落在庭院内 |
| `test_pad_centers_on_grid` | SOIC-8 焊盘中心 = `(±1.905 / ±0.635, ±2.475)`，与 KiCad 官方库一致 |
| `test_pin1_position_dual` | 双列 1 号脚在左下 |
| `test_qfp_numbering_counterclockwise` | 1、8 同属左边且 1 在上；9 已转到下边 |
| `test_bad_params` | 奇数引脚双列 / 非 4 倍数四边 / `lead_width ≥ pitch` 均抛 `SpecError` |
| `test_kicad_mod` | 括号配平、庭院层存在、焊盘数一致 |
| `test_step` | 每条实例以 `;` 结尾、引用完整、`AUTOMOTIVE_DESIGN` 头 |
| `test_step_entities_balanced` | DATA 段括号配平 |
| `test_dxf` | 段结构、EOF、LINE 数量下限 |
| `test_altium_script` | 焊盘落地语句数 = 焊盘数；关键函数存在 |
| `test_allegro_export` | padstack 文件含 `PAD_STACK_NAME`/`UNITS MM`；place CSV 行数 = 焊盘数+1 |
| `VideoUtilTests` | 分享文案提链接、平台识别、文件名安全、HTML 内嵌 JSON（含 `undefined`/尾逗号） |
| `DouyinParseTests` | 内置 `_ROUTER_DATA` 样张：标题/作者/时长/多码率/无水印替换 |
| `XhsParseTests` | 内置 `__INITIAL_STATE__` 样张：h264 + `originVideoKey` 兜底 + 图文 |
| `SummaryTests` | 有简介→本地摘要；无内容→`engine=none` 且给出说明 |
| `ApiSmokeTests` | `/api/health`、首页、`families`、`generate`、`preview`、非法参数 400 |
| `DouyinDomTests` | 从真实 DOM 结构抽取直链；只接受 `__vid` 匹配目标作品的流 |
| `BrowserBridgeTests` | 找不到浏览器时返回 None 而不抛异常 |
| `DouyinStreamSelectTests` | 保留无 `__vid` 的高码率流；拒绝其它作品/其它会话；CDN 副本与重复码率去重 |
| `Mp4HeadTests` | 从文件头解析 `mvhd` 时长（用于判定"是不是同一支片子"） |
| `RkStatusTests` | `/api/rk/status` 结构、5 项检查、SoC 名单来自插件 `lib/soc.js`、10s 缓存 |
| `RkPluginFilesTests` | bundle manifest / patch / `__ModuleLoader__` / `ctx.inject` / 前端接线 |

## 2. 真实网络实测（B 站）

| 用例 | 结果 |
| --- | --- |
| `POST /api/video/parse` BV1GJ411x7h7 | ✅ 标题/作者/时长/统计正确；列出 720P 合一 mp4 + 480/360 DASH + 音频轨 |
| `POST /api/video/parse` BV1eh1oz7ETt | ✅ 多分P（4P）→ 章节列表带累计时间码 |
| `GET /api/video/download/<token>` + `Range: bytes=0-1023` | ✅ 返回 `206`、`content-range: bytes 0-1023/51973319`、`content-type: video/mp4`、文件名 UTF-8 编码正确 |
| `POST /api/video/summarize`（有简介） | ✅ `engine=heuristic`，5 条要点 + 章节 |
| `POST /api/video/summarize`（无简介无字幕） | ✅ `engine=none` + 明确说明 |
| `POST /api/video/parse` 会员/付费视频 | ✅ 正确返回 `no_stream` + 可操作提示（非崩溃） |

> 抖音另有实测（v1.0.3，网抓版）：`POST /api/video/parse` 真实链接 → **2 条无水印 MP4**
> （原画 4.2MB / 标清 2.4MB）→ `Range` 请求返回 `206`、
> `content-range: bytes 0-1023/4379469`、文件头 `\x00\x00\x00 ftypisom`。
> 冷启动约 20s（Chrome 渲染 + 17MB netlog 落盘），同链接二次解析 0.0s。
>
> 注：小红书**仍无真实链接实测**（游客态基本是登录墙），只有样张单测覆盖。

## 3. 规格书解析实测

样张：`tests/fixtures/sample_qfn32.pdf`（由 `tests/make_sample_datasheet.py` 生成）

```bash
python tests/make_sample_datasheet.py
curl -X POST "http://127.0.0.1:8766/api/footprint/upload?filename=sample_qfn32.pdf" \
     -H "Content-Type: application/pdf" --data-binary @tests/fixtures/sample_qfn32.pdf
```

抽取结果：`family=QFN`、`pin_count=32`、`pitch=0.5`、`body=[5.0, 5.0]`、置信度 `high`。
页面渲染正常（2.2x），`snippets` 列出 5 条含尺寸关键字的原文行。

边界情况：

| 情况 | 行为 |
| --- | --- |
| 扫描件（无文字层） | `has_text_layer=false` + 明确提示"只能看图手填"，不假装成功 |
| 截图上传 | 只渲染图片，`hints` 为空，UI 提示手填 |
| 尺寸表里同时有本体和散热盘 | 通过"行内关键词 + 面积"打分，选中本体（本例 3.10×3.10 与 5.0×5.0 的歧义已消除） |

## 4. 界面验证

用 Chrome headless 截图核对（截图在 `data/shots/`，可删除）：

| 页面 | 结论 |
| --- | --- |
| 视频页（空态） | 侧栏/标题/输入区/说明卡布局正常 |
| 视频页（解析完成 + 总结） | 播放器带封面、元信息、统计、摘要、章节、标签、降级说明齐全 |
| 封装页（SOIC-8） | 预设 chips、动态表单、预览 SVG（焊盘编号、1 号脚红点、庭院虚线）正常 |
| 封装页（LQFP-48 生成后） | 48 焊盘四边、6 项格式检查（4 ✓ + 2 `!` 未实测）、13 个文件下载、ZIP 按钮 |
| RK 入口页（v1.1.0） | 侧栏第三项、安装命令、5 项状态检查（✓/!/✗）、4 个 SoC chips、六大能力两列、`!` 未实机验证提示；截图 `data/shots/rk_entry.png` |

## 5. 未验证清单（按风险排序）

| # | 项目 | 风险 | 建议动作 |
| --- | --- | --- | --- |
| 1 | Altium `.pas` 实跑 | 高（用户主目标平台） | 在 AD 里跑一遍，按 HANDOFF P0-1 的清单微调 |
| 2 | Allegro padstack/`.il` | 高 | Padstack Editor 打开 `.pad` 验证；`.il` 三处 TODO |
| 3 | ~~抖音真实链接~~ | ~~中~~ | ✅ 已回归（2026-12-07），见上表 |
| 3 | 小红书真实链接 | 中（预期需 Cookie） | 用真实笔记链接回归，并把"手填直链"路径走一遍 |
| 5 | LLM 总结 | 中 | 配 `TOOLBOX_LLM_BASE_URL/KEY` 后跑一次，确认 JSON 解析与降级 |
| 6 | KiCad 打开 `.kicad_mod` | 低 | 丢进 `.pretty` 库，看 DRC 是否报错 |
| 7 | STEP 在 CAD 中打开 | 低 | SolidWorks/Fusion 打开，确认是实体而非曲面片 |
| 8 | ~~DSH 插件在真实 Harness 中加载~~ | ~~高~~ | ✅ 已实跑（2026-12-13）：桌面版 0.3.0-rc.1，`dsh plugin --profile desktop add` 装入 profile 并用副本 `--dump-config` 确认 `# == dsh-rk-workbench` 层；**右栏面板显示与 AI 工具调用仍待逐项确认**，见第 9 节 |
| 9 | **RK 板实机烧录 / 串口 / SSH** | 高 | 接真实 RK3568/3588 板，核对 `parameter.txt`/GPT 的 LBA，验证 `rkdeveloptool db/wl/rd`；真实串口桥与 SSH PTY 尚未实现 |

## 6. 复现验证的最小步骤

```bash
# 1. 起服务
python run.py

# 2. 健康检查 + 环境自检（是否配了 LLM / Cookie）
curl -s http://127.0.0.1:8766/api/health

# 3. 视频（B 站，无需 Cookie）
curl -s -X POST http://127.0.0.1:8766/api/video/parse \
  -H "Content-Type: application/json" \
  -d '{"url":"https://www.bilibili.com/video/BV1GJ411x7h7"}'

# 4. 封装：预设一键生成
curl -s -X POST http://127.0.0.1:8766/api/footprint/generate \
  -H "Content-Type: application/json" \
  -d '{"preset":"SOIC-8_3.9x4.9mm_P1.27mm"}'

# 5. 全量测试
python -m unittest discover -s tests -t . -v
```

## 7. 启动链路（v1.0.2 新增）

| 场景 | 命令 | 期望 | 实测 |
| --- | --- | --- | --- |
| 重复启动（端口被本服务占用） | `python run.py` | 提示"服务已在运行"，退出码 0，不报 10048 | ✅ |
| 端口被外部程序占用 | 先占 8777，再 `TOOLBOX_PORT=8777 python run.py` | 自动改用 8778，`/api/health` 200，`data/port.txt`=8778 | ✅ |
| 正常启动 | `python run.py` | 200，就绪后才开浏览器 | ✅ |
| 停止 | `stop.bat` | 只结束占用端口的 python 进程 | ✅（脚本逻辑，非本机强制杀进程场景） |
| 双击 `run.bat`（含窗口保持） | 通过 cmd 执行 run.bat | 打印横幅 → 服务起来 → `/api/health` 200 → 窗口停住 | ✅ 8791 实测 200 |
| `.bat` 编码 | 统计非 ASCII 字节 | 必须为 0（否则 cmd 解析错位） | ✅ run.bat=0 / stop.bat=0 |

## 8. 抖音：网抓 vs 旧 DOM 方案（v1.0.3）

**同一批链接的对照**

| 链接 | 旧方案（抠 DOM） | 新方案（netlog） |
| --- | --- | --- |
| `7581086331011353856` | 常只拿到元数据 | 2 条流（1611 / 1000 kbps） |
| `7580947158149385506` | 同上 | 2 条流（1105 / 713 kbps） |
| `7580741775929724196` | 同上 | 2 条流（2110 / 1220 kbps），时长均 16.21s |

**为什么旧方案会失败**：播放器拿到地址后立刻换成 `blob:`，DOM 里没有地址；
`_ROUTER_DATA` 也只剩页面配置。netlog 记的是"浏览器真正发出的请求"，不依赖 DOM 残留。

**代价**：冷启动 18–23s（Chrome 启停 + 约 17MB 日志落盘）。同一链接 5 分钟内二次解析 0.0s。

**缓存**：只缓存"拿到直链"的结果；半成功/失败每次重试。

> 仍无法覆盖的情形：作品为图集（无视频流，会返回 `aweme-images`）、
> 直播回放、以及页面在 13s 内仍未初始化播放器的极端网络环境。

## 9. RK 工作台（v1.1.0）

**插件侧**（`plugins/dsh-rk-workbench/`，独立于本 FastAPI 工程，Node 22）：

| 命令 | 结果 |
| --- | --- |
| `npm test` | ✅ 8 项全绿：SoC 单一源、板卡 CRUD 落盘、文档站抽取/打分、烧录计划（dry-run / 白名单 / SHA-256）、串口共享日志、SSH/SDK/会话；**含 jsdom 真实挂载 `client.js` 并点击 SoC 与复制按钮** |
| `npm run check`（`dsh-plugin verify .`） | ✅ `packed 14 file(s), installed the tarball, mounted the panel`：打包 tarball → 安装 → 导入 host half → 从安装副本挂载右栏面板 |

**工具箱侧**：临时起 `127.0.0.1:8799` 实测 `GET /api/rk/status` 200、首页含 `#rk` 与 `rk.js`；
Chrome headless 截图 `data/shots/rk_entry.png` 核对布局。接口只读，不执行 dsh/npm。

**"已验证"的准确含义**：bundle 能被打包/安装/导入/挂载，**不等于**在真实
DeepSeek Harness 里跑过，更不等于接了真实 RK 板子。烧录默认 dry-run，
真实串口字节读写明确返回 `not_implemented`。UI 上这些能力一律标 `!`。

### 9.1 实机部署补记（2026-12-13）

用户装好并打开 DeepSeek Harness 后，在本机实跑了部署链路：

| 步骤 | 结果 |
| --- | --- |
| 环境探测 | 桌面版 `0.3.0-rc.1`，`D:\DSH\DeepSeek Harness.exe`；CLI `D:\DSH\resources\runtime\cli\bin\dsh.cmd`（不在 PATH）；profile 只有 `desktop` |
| `dsh plugin --profile desktop add "D:/Function tools/plugins/dsh-rk-workbench"` | ✅ pnpm v11.28.5，`+ dsh-rk-workbench 0.1.0 <- D:\Function tools\plugins\dsh-rk-workbench`，1.8s |
| 产物核对 | `~/.dsh/profiles/desktop/package.json` 的 `dependencies` 为 `link:...`，`dsh.profile.bundles` 末尾追加 `dsh-rk-workbench`；`node_modules/dsh-rk-workbench` symlink 指回源码；`pnpm-lock.yaml` 生成；用户层 `cordis.patch.yml` 未改动 |
| 配置树 | 桌面版拒绝 `dsh --profile desktop --dump-config`（`managed exclusively by the Electron application`）；用 profile 副本 + `CI=true ... plugin install` 后 `--dump-config` 出现 `# == dsh-rk-workbench / - id: rk-workbench / name: dsh-rk-workbench` |
| 运行时 | 后端 host 进程命令行携带 `C:\Users\klin\.dsh\profiles\desktop` 作为 profile 根；用户手动重启后 5 个 DSH 进程正常，界面无报错，截图 `data/shots/dsh_after_install.png` |
| 工具箱入口 | `app/api/rk.py` 增加桌面版 CLI 路径只读探测（`_find_dsh()`），状态卡现在正确显示 `已装：desktop`；`python -m unittest discover -s tests -t .` **50 项全绿** |

仍未验证：左栏「RK 工作台」入口在真实窗口中的显示、25 个 `rk_*` 工具被 AI 调用、
真实 RK 板烧录/串口/SSH。pnpm 对 `link:` 依赖的 `@deepseek-ai/cordis` peer 警告未处理
（插件不 import cordis，不影响加载）。

### 9.2 UI 入口缺失的根因与修复（2026-12-13）

用户反馈插件装进 DSH 后**左侧栏没有任何入口**（截图里「自动化任务」是 DSH 自带，不是本插件）。
排查确认根因是**上一版 `client.js` 的 UI 注册契约用错了**：

- 上一版 `dsh.client.inject` 写的是 `@deepseek-ai/dsh-client-ui-conversation`（桌面版 0.3.0
  无此包 / 不提供 sidebar slot），且 factory 只返回一个没人消费的 React 组件，**从没往
  `sidebar.panellist` 注册入口** —— 所以 25 个后端工具能加载，界面却一个图标都没有。
- DSH 桌面版 UI 扩展的正确机制是 **slot 系统**（对照官方最小 UI 插件样板
  `dsh-plugin-my-bench`）：`client.js` 返回 `{ inject: ['slots','locale'], apply(ctx) }`，
  在 apply 里 `ctx.slots.inject('sidebar.panellist', …)` 注册左栏图标入口 +
  `ctx.slots.inject('main', …)` 注册同 id 的主区整页（`main` 的 key 必须等于入口 id）。
- `dsh.client.inject` 改为 `@deepseek-ai/dsh-client-ui-sidebar` + `@deepseek-ai/dsh-client-ui-layout`；
  新增 `icon.svg` 与 `locale/{zh,en}.json`（Plugins 页展示标题/描述/图标）。

按用户要求，主区整页升级为可交互工作台：**选择开发板 SoC、填板卡名称、填官网链接、
选串口、设波特率（115200/1500000/921600/…）、选烧录策略（full_erase/keep_data/dry-run）**，
并「保存到会话上下文」汇总表单。兼容旧宿主：额外注册 `sidebar.right.pane.tab`（无此槽则静默跳过）。

验证：`npm test` 8 项全绿（含 jsdom 真挂载 `main` slot 并切换 SoC / 填表单 / 保存）；
`npm run check` = `dsh-plugin verify .` 通过（`packed 17 file(s), installed the tarball, mounted the panel`）。
client 半体需重启 DSH 或刷新页面才生效（link 指向源码，改动即时可见，无需重装）。

### 9.3 启用失败：`dsh-llm` 导出 `CallLld` 版本错配（2026-12-13）

用户启用插件时报 `failed to import: SyntaxError: The requested module '@deepseek-ai/dsh-llm'
does not provide an export named 'CallLld'`，且左栏仍无入口。

**根因**：上一版 `package.json` 把 `@deepseek-ai/dsh-tools` 写死在 `dependencies:
"0.0.1-rc.1"`（极旧）。该旧版 dsh-tools 的 peer `@deepseek-ai/dsh-llm` 解析到 rc.5，导出 `CallId`；
而桌面版 0.3.0-rc.1 host 内置的 `dsh-llm@0.3.0-rc.1` 把 `CallId` 改名为 `CallLld`。插件被 host
import 时，`dsh-llm` peer 解析到 host 的新版，旧 dsh-tools 代码 `import { CallId }` 找不到 → 整行
`rk-workbench` 无法 activate，client 半体随之不渲染。

**修复**：让所有 `@deepseek-ai/dsh-*` 运行时包走 **peerDependencies**（由 host 提供，永不版本错配）：
- `peerDependencies`: `@deepseek-ai/cordis ~4.2.0`、`@deepseek-ai/dsh-tools 0.3.0-rc.1`；
- `devDependencies` 保留 `@deepseek-ai/dsh-tools@0.3.0-rc.1` 仅用于本地测试/verify（官方 peer 规则：host 共享包须 peer + dev 双声明）；
- `engines.dsh` 改 `>=0.3.0-rc.1 <0.4.0`（README Requirements 同步）。

确认：`dsh-tools@0.3.0-rc.1` 仍导出 `defineTool`（API 未变，`index.js` 无需改）；
`parameterSpec.required` 只能是 `required?: true`（省略=可选），与现有 `index.js` 写法一致。
验证：`npm test` 8 项全绿；`npm run check` 通过；`CI=true dsh plugin --profile desktop install`
刷新依赖（`Already up to date`）。需**重启 DSH** 让 host 重新 import 插件后验证。

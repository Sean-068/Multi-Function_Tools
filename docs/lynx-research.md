# LYNX (`dsh-lynx-releases`) 调研记录

> 目的：搞清楚 `https://github.com/dshanpi/dsh-lynx-releases` 是干什么的，
> 并评估"把它加入多功能工具箱"的可行形态。
> 调研日期：2026-12-13 · 状态：**调研 + 已落地**（v1.1.0 按第 6 节实施了「独立插件 + 入口级集成」）。

---

## 1. 一句话结论

这不是一个可以 clone 下来跑的开源项目，而是**韦东山 / 东山Π（DshanPI, 100ask）团队为
DeepSeek Harness 做的闭源商业插件「LYNX」的公开发行仓库**：只放编译好的 `.tgz` 发行包、
安装说明与问题反馈。它面向**嵌入式 Linux 开发板（主要是全志 Allwinner 平台）**，
把"查文档、烧系统、开串口、连 SSH、配 SDK、跑实机验证"整条链路交给 AI，
人只负责确认关键决策。

---

## 2. 它跑在什么上面

| 层 | 内容 |
| --- | --- |
| 宿主 | **DeepSeek Harness（DSH）0.2.x+**：DeepSeek 开源的插件化 coding agent 运行时（MIT），Node.js + Cordis 依赖注入内核，CLI 为 `dsh`，Web UI 默认 `127.0.0.1:3080` |
| 插件形态 | `dsh plugin --profile web\|desktop add <url/to/dsh-lynx-x.y.z.tgz>`；装完重启 Harness，左侧栏出现 **LYNX** 入口 |
| 发行包 | `dist/index.js` + `dist/client.js` + `cordis.patch.yml` + `locale/*.json` + `icon.png` + `vendor/*` + `package.json` + `README.md` + `LICENSE`，共 **12 个编译运行文件** |
| 源码 | **私有仓库，不分发**；包内不含 `src/`、测试、内部脚本、文档源与 sourcemap |
| 许可 | `UNLICENSED` 闭源商业软件：允许终端用户安装使用官方编译包，**禁止再分发、反编译、修改、商业再授权**；第三方 xterm.js 为 MIT |
| 终端 UI | 基于 **xterm.js** 的串口 / SSH 终端 |

安装命令（v0.1.2）：

```
dsh plugin --profile web     add https://github.com/dshanpi/dsh-lynx-releases/releases/download/v0.1.2/dsh-lynx-0.1.2.tgz
dsh plugin --profile desktop add https://github.com/dshanpi/dsh-lynx-releases/releases/download/v0.1.2/dsh-lynx-0.1.2.tgz
# 找不到 dsh 时：
npx @deepseek-ai/dsh plugin --profile desktop add <同上 .tgz>
```

系统要求：Windows 10/11、macOS、Linux；**Windows 串口桥接依赖系统 PowerShell**；
烧录工具链（OpenixCLI、ADB）由插件在自身目录自动下载并做 SHA-256 校验，**不写系统 PATH**。

---

## 3. 六大能力（来自官方 README / Release Notes）

1. **板卡建档 + 多文档站点检索**：按芯片厂商 / SoC 新建板卡，绑定多个官方文档站点，
   AI 自动检索手册、原理图与引脚定义。界面厂商列表含 全志 Allwinner / 瑞芯微 Rockchip /
   嘉楠 Canaan / 恩智浦 NXP。
2. **全志一键烧录（OpenixCLI FEL/FES）**：IMAGEWTY 镜像解析、`full_erase` / `keep_data` /
   `partition` / `partition_erase` 策略、ADB 自动切入 FEL、多设备并行、实时进度条、
   下载镜像后 SHA-256 校验、写后校验并自动重启。
   v0.1.2 追加：Windows FEL 原厂驱动检测与一键安装（`pnputil` 中英文兼容、识别 Zadig 误绑
   WinUSB）、离线导入驱动包、开放 `lynx_install_driver` 工具供 AI 烧录前自动引导。
3. **人机共享串口**：人与 AI 后台协同操作同一个串口互不干扰，切换视图不断连；
   断开后进入只读历史态（隐藏光标、雾灰、时间戳分隔线）；`RX / TX` 实时流量徽章。
4. **独立 SSH 终端**：xterm.js，工具栏清屏 / `<kbd>` 快捷键状态底栏。
5. **SDK 开发环境联动**：本机 / WSL / VMware / SSH 远程主机自动探测，给出定制编译方案；
   敏感凭据交给 DSH 凭据服务（macOS 走 Keychain）。
6. **会话与板卡关联**：「AI 协助」里选本地工作区发起任务，会话顶栏板卡徽章随时切换关联硬件。

---

## 4. 介绍视频说了什么

文件：`韦东山LYNX.mp4`（7,243,977 B / 111.958 s / H.264 AVC + AAC，B 站转码，
`Bilibili VXCode Swarm Transcoder` / `Lavf61.7.106`）。
证据：音频转写 + Chrome headless 抽帧截图 `data/shots/lynx_t{10,25,40,50,58,72,92,99,105}.png`。
> 转写为机器 ASR，术语已按画面与官方 README 校正（Harness / LYNX / FEL / SHA-256 /
> COM16 / E907 / 127 字节行缓冲等）。

演示板卡：**T153-OminiGate（全志 T153）**，文档站示例 `https://dshanpi.100ask.net/docs/T153SDK/`。
视频按 6 个章节走完整闭环：

| # | 章节 | 画面 / 旁白要点 |
| --- | --- | --- |
| 01 | 零配置新建板卡 | 「新建板卡工作台」表单：板卡名称、芯片型号、文档站点地址（选填，配置后 AI 可直接检索在线文档与硬件手册） |
| 02 | AI 协助发起任务 | 右上角「AI 协助 → 新建开发任务」选工作区；AI 自动载入板卡型号与文档上下文。LYNX 面板有 **烧录 / 串口 / SSH** 三个页签，含「固件」「镜像路径」「烧录设备」「等待任务」「烧录日志」 |
| 03 | 一句话烧录 | 用户说"烧录最新系统镜像"→ AI 检索官方文档、核对分区与存储约束 → 弹出**交互卡片**让用户确认"选哪个固件 / eMMC 原数据怎么处理（按默认全盘擦写 `full_erase`）"→ 自动下载并校验 SHA-256、解析分区表、ADB 切入 FEL、`15.7 MB/s` 写完 **9 个分区**、写后校验并自动重启 |
| 04 | 秒查原理图与定制开发环境 | AI 直接整理出底板 / 核心板原理图 PDF、引脚定义与下载直链；询问环境搭建时自动探测本机 WSL 与虚拟机配置，给出 Tina SDK 编译方案（含磁盘 100GB、编译耗时预估等） |
| 05 | 异构通信实机压测 | 让 AI 实测 **Linux 与 E907（RISC-V）核心**的异构通信，多轮消息回传压测并生成报告；报告指出交互终端需要真实串口 |
| 06 | 串口直连 E907 定位底层边界 | 板卡配置选 **COM16 / 115200 8N1** 保存 → 回到 AI 对话"串口已配置好" → AI 直连实时终端交互测试；挖出固件 **127 字节行缓冲截断**的隐藏边界，给出源码定位（`rtos/lichee/rtos-components/aw/multi_console/shell.c`）与 ADB exec / 串口 msh 两种通道分工建议 |

收尾口号：**"把硬件掌控权留给你，把查文档、刷机与实机验证交给 AI"**。

---

## 5. 版本与可信度

| 版本 | 日期 | 要点 |
| --- | --- | --- |
| 0.1.0 | 2026-12-11 | 首个官方发行版：板卡与多文档站、FEL/FES 烧录、共享串口、SSH 终端、WSL/远程 SDK 联动；724 用例 |
| 0.1.1 | 2026-12-11 | 串口断开只读历史态、清屏、`<kbd>` 状态底栏、发行包元数据脱敏；728 用例 |
| **0.1.2** | **2026-12-11** | 全志 FEL 驱动检测与一键安装、macOS 原生适配（Apple Silicon OpenixCLI / Keychain / `ioreg` / `/dev/cu.*`）、串口卡顿与多行突发输出修复、RX/TX 流量、串口锚点选择器、崩溃恢复与脱敏诊断日志 |

- v0.1.2 包：`dsh-lynx-0.1.2.tgz`，495,110 B（483.5 KiB），
  SHA-256 `8bcbbdb7fb6b5ef2f11b18890ebc6a8685fe05f104fd9dee77967c58713e6aca`。
- 仓库活动：**0 star / 0 fork / 0 issue**，极新项目；已被 `dshplugin.app`、`dshfind.com`
  等第三方 DSH 插件索引收录（分类 Terminal & TUI / Developer Tools / Remote Execution / #hardware）。
- 第三方索引明确标注：`Not tested yet`（无运行时兼容性测试）、`License Not Declared`、
  `Package Manifest Not Found`。**DSH 社区插件与一等公民权限相同**，安装前务必校验 SHA-256。

相关链接：
- 官方文档站 <https://dshanpi.100ask.net/>
- 插件手册随发行包内 `README.md` 提供
- Issues：<https://github.com/dshanpi/dsh-lynx-releases/issues>

---

## 6. 「加入工具箱」的可行性判断（重要）

### 6.1 不能直接做的原因

| 维度 | 本工具箱 | LYNX |
| --- | --- | --- |
| 运行时 | Python 3.13 / FastAPI 单进程 / uvicorn | Node.js / Cordis / DeepSeek Harness |
| 前端 | 原生 HTML + 3 个 JS + 1 个 CSS，无构建 | 编译后的 `dist/client.js`（DSH 插件模块注册） |
| 依赖 | 仅 fastapi/uvicorn/pydantic/pymupdf/httpx，**PyPI 被阻断** | 需 DSH 0.2.x+、npm/npx、OpenixCLI、ADB、系统 PowerShell 串口桥、FEL 驱动 |
| 许可 | 自有代码 | `UNLICENSED`，**禁止再分发 / 反编译 / 修改** |
| 状态 | 有数据库？无；有队列？无 | 需要长驻终端、后台设备扫描、凭据服务 |

所以「把项目合并进 `app/services/`」既跑不起来也违反许可。
`registry.PARSERS`、`Footprint`、`FIELD_SPECS`、`store` 这四个单一源都不该为它改动。

### 6.2 三种可落地的形态

- **A. 入口级集成（✅ v1.1.0 已落地）**：工具箱侧栏第三项「RK 工作台 · 入口」，
  展示定位/六大能力/4 个 SoC /安装命令复制、指向 DSH Web（`127.0.0.1:3080`）的跳转按钮；
  后端加只读 `GET /api/rk/status` 探测 `dsh`/`node`/profile/Harness，
  前端用 `!` 标注"未实机验证"。零新 Python 依赖、零构建、不碰四个单一源。
- **B. 能力级借鉴（自行重做，不搬代码）**：把"板卡建档 + 文档站检索"做成本工具箱风格的第三工具
  （`data/boards/*.json` + httpx 抓文档站 + 复用 `services/summary.py` 的本地摘要）。
  串口 / 烧录 / SSH 需要 pyserial、ADB、OpenixCLI 与系统驱动，**不塞进 FastAPI 单进程**，
  最多做"命令生成 / 复制 + 状态面板"。
- **C. 不做**：解包 `.tgz` 挂到 `/static`、反编译 `dist/index.js`、把插件代码 fork 进仓库。

### 6.3 若实施 A，涉及的文件（✅ 已按此落地）

```
plugins/dsh-rk-workbench/     独立 MIT 插件工程（见其 README），不是本仓库的 app/services/
app/web/index.html            侧栏 nav 加第三项 + <section id="page-rk">
app/web/js/app.js             导航 hash 通用化 + window.RK.onShow()
app/web/js/rk.js              状态渲染 / 命令复制 / 跳转
app/web/css/app.css           #rkCaps 两列布局
app/api/rk.py                 新路由：只读 status 探测（标准库 + 已有 httpx），10s 缓存
app/main.py                   include_router(rk_api.router)
tests/test_rk.py              9 项单测（状态结构 / SoC 单一源 / 缓存 / bundle 契约 / 前端接线）
docs/verification.md          新增第 9 节 + 未验证清单 8/9
HANDOFF.md / CHANGELOG.md     留痕（v1.1.0）
```

注意接口最终命名为 `/api/rk/status`（不是调研时拟的 `/api/lynx/status`），
因为插件是自己的 `dsh-rk-workbench`，与 LYNX 无关。

---

## 7. 本次调研的证据与未验证项

已核实：GitHub README / Releases 全文、第三方插件索引条目、DeepSeek Harness 背景资料、
视频音频转写、9 个时间点的画面抽帧。

未核实（别当成事实）：
- **已更新（2026-12-13 12:45）**：本机已装 DeepSeek Harness 桌面版 0.3.0-rc.1，并实跑
  `dsh plugin --profile desktop add` 部署了自研插件（见 `docs/verification.md` 第 9.1 节）；
  **LYNX 仍未安装**，自研插件的右栏面板、AI 工具调用与真实 RK 板联调仍未实测；
- 未下载 LYNX 的 `.tgz` 校验 SHA-256，未检查包内 `dist/index.js` 实际行为（**也不该做**：许可禁止反编译）；
- 视频演示的性能数字（15.7 MB/s、9 分区、127 字节边界）属厂商演示，未复现；
- dshanpi 官方文档站本次抓取失败（`WebFetch local fallback disabled`），文档站内容未逐页核对。

v1.1.0 已完成的落地与验证：`plugins/dsh-rk-workbench/` 独立插件（8 项单测 + `dsh-plugin verify`
通过）、`app/api/rk.py` 只读入口、`#rk` 页面与 10 项回归单测，工具箱共 **50 项全绿**；
插件已实机装入桌面版 `desktop` profile。
详见 `docs/verification.md` 第 9 节与 `CHANGELOG.md` 1.1.0。

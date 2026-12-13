# DSH 插件「RK 工作台」开发全记录

> 一份如实记录 `plugins/dsh-rk-workbench/` 从 0 到可用的开发笔记：怎么做起来的、踩过哪些坑、每个坑怎么定位和解决的。
> 目标读者：接手这个插件的人，或者想照着做第二个 DSH 插件的人。

最后更新：2026-12-13 · 对应版本 v0.1.0

---

## 1. 背景与目标

- **起因**：调研韦东山团队的 `dsh-lynx-releases`（闭源 `UNLICENSED` 的全志板卡 AI 插件）后，
  决定**按公开功能描述独立实现**一个自己的 DSH 插件，平台换成**瑞芯微 SoC 开发板**
  （RK3568 / RK3506J / RK3576 / RK3588）。
- **硬红线**：LYNX 是闭源商业软件，禁止反编译、复制、再分发其发行包。我们的插件是 MIT，
  代码、界面、资源全部独立编写，只对标"功能描述"，不对标"实现"。
- **交付形态**：一个 Node/ESM 的 Cordis 插件 + 工具箱（FastAPI 站）里的入口级状态页。

### 目标能力（六大能力）

| # | 能力 | 落地工具 |
| --- | --- | --- |
| 1 | 板卡建档 + 多文档站检索 | `rk_board_*`、`rk_docs_search` |
| 2 | Rockchip 一键烧录 | `rk_flash_plan` / `rk_image_sha256` / `rk_flash_run` |
| 3 | 人机共享串口 | `rk_serial_*`（含自动枚举 COM 口） |
| 4 | 独立 SSH 终端 | `rk_ssh_*` |
| 5 | SDK 环境联动 | `rk_sdk_probe` / `rk_sdk_plan` |
| 6 | 会话与板卡关联 | `rk_session_attach` / `rk_session_current` |

---

## 2. 架构总览

DSH 插件是「**两层半体**」，分别在两个进程里运行：

```
┌─────────────────────────────────────────────────────┐
│  DSH 桌面版（Electron）                              │
│                                                     │
│  ┌────────────────────────────┐  ┌───────────────┐  │
│  │  Host 半体（index.js）     │  │ Client 半体    │  │
│  │  跑在 Node 进程            │  │ （client.js）  │  │
│  │  · 注册 25 个 AI 工具      │  │  跑在浏览器    │  │
│  │  · 能 spawn 系统命令       │  │  渲染 UI 表单  │  │
│  │  · 暴露 /rk/serial-ports   │──│  只能 fetch    │  │
│  └────────────────────────────┘  └───────────────┘  │
│          ↑ HTTP 端点 / webServer 服务                │
│          （host→client 通信）                        │
└─────────────────────────────────────────────────────┘
```

关键认知（这是后面所有坑的根源）：

- **Host 半体**（`index.js`）运行在 Node 进程，能 `import { spawn } from 'node:child_process'`，
  能枚举串口、能算 SHA-256。
- **Client 半体**（`client.js`）运行在**浏览器环境**。它的 `window.__ModuleLoader__.load` 里的
  `require` 只能加载「已注册的 npm 包」（React、zod 等），**没有 Node 内置模块**——不能
  `require('child_process')`，不能直接读系统设备。
- 两层之间要通信，只有两条官方路径：① `webServer` HTTP 端点（简单）；② Typert remote RPC（重）。

### 目录结构

```
plugins/dsh-rk-workbench/
├── package.json          dsh.bundle.patch + dsh.client 声明 + engines.dsh
├── cordis.patch.yml      插入一行 host 插件（bundle 层真正被加载）
├── index.js              Host 半体：25 个 AI 工具 + /rk/serial-ports 端点
├── client.js             Client 半体：左栏入口 + 主区工作台整页
├── icon.svg              插件图标
├── locale/zh.json, en.json
├── lib/                  业务逻辑（零第三方依赖，可离线单测）
│   ├── soc.js            SoC 单一源
│   ├── boards.js         板卡 CRUD
│   ├── docs.js           文档站检索
│   ├── flash.js          烧录计划
│   ├── serial.js         串口枚举 + 共享日志
│   ├── ssh.js / sdk.js / session.js
└── test/                 node --test 单测（8 项）
```

---

## 3. 开发过程时间线

1. **调研阶段**：读 `dsh-lynx-releases` 的仓库与视频，确认它是发行仓库（只发 `.tgz`）、闭源。
   决定做独立实现，平台改瑞芯微。
2. **搭建插件骨架**：按 DSH 官方 bundle 规范写 `package.json`（`dsh.bundle.patch` + `dsh.client`）、
   `cordis.patch.yml`、`index.js`（工具层）、`client.js`（UI 层）。
3. **实现六大能力**：`lib/` 下逐个实现，全部零第三方依赖、可单测。
4. **工具箱入口集成**：`app/api/rk.py` 只读探测 + 状态页，不碰插件本身。
5. **实机部署**：用 `dsh plugin --profile desktop add` 装进桌面版 DSH，逐项踩坑修复（见下）。
6. **UI 打磨**：按用户实机反馈修串口自动识别、波特率档位、滚动、深色模式等交互问题。

---

## 4. 踩过的坑与解决（重点）

### 坑 1：插件装了但左侧栏没有任何入口

**现象**：`dsh plugin add` 成功，重启 DSH 后左侧栏「插件」下方**看不到** RK 工作台按钮。

**根因**：第一版 `client.js` 的 `dsh.client.inject` 写错了包名，而且**根本没注册 slot**。
DSH 的 UI 扩展是 **slot 系统**：左栏图标不是"自动出现"的，必须显式 `ctx.slots.inject('sidebar.panellist', ...)`
注册一个入口，再 `ctx.slots.inject('main', ...)` 注册主区整页（key 必须与入口 id 一致）。

**解决**：重写 `client.js` 为 slot 系统：
- `dsh.client.inject` 必须含 `@deepseek-ai/dsh-client-ui-sidebar` 和 `@deepseek-ai/dsh-client-ui-layout`，
  否则这两个 slot 根本不存在、入口不会渲染；
- `apply(ctx)` 里 `ctx.effect(() => ctx.slots.inject('sidebar.panellist', () => ctx.slots.register({...}, Icon)))`；
- 主区 `ctx.slots.inject('main', () => ctx.slots.register({ name:'main', key: PANEL_ID }, Page))`。

**教训**：DSH 插件 UI 是"注册制"，不是"声明即显示"。slot 名、inject 服务名、入口 id 三处要严格对齐。

---

### 坑 2：`dsh-plugin verify` 里挂载检查硬编码了 slot

**现象**：主路径用 `sidebar.panellist` + `main` 后，`npm run check`（verify）反而挂载失败。

**根因**：toolkit 的 verify 内部 `mountClient` **硬编码了 `sidebar.right.pane.tab`** 这个 slot 去挂载面板。
主路径换成 `main` 后，verify 找不到它要的槽，挂载检查失败。

**解决**：在 `client.js` 里**同时**注册一个兼容的右栏 tab（`sidebar.right.pane.tab`），让 verify 通过，
但主路径仍是左栏入口 + `main` 整页。两条路不冲突（不同 slot 名）。

**教训**：工具链的验证逻辑可能和你的目标 slot 不一致，需要"兼容注册"而不是"放弃验证"。

---

### 坑 3：插件启用失败 `CallLld` 导入错误（最隐蔽）

**现象**：启用插件报错
`failed to import: ... '@deepseek-ai/dsh-llm' does not provide an export named 'CallLld'`，左栏仍无入口。

**根因**：`package.json` 把 `@deepseek-ai/dsh-tools` 写死在 `dependencies: 0.0.1-rc.1`（极旧版本）。
这个旧版 dsh-tools 的 peer `dsh-llm` 解析到 rc.5（导出的是 `CallId`）；而桌面版 0.3.0-rc.1 的 host
内置 `dsh-llm@0.3.0-rc.1`，把 `CallId` **改名成了 `CallLld`**。插件被 host import 时，peer 解析到
host 的新版 dsh-llm，但旧 dsh-tools 还在找 `CallId` → 找不到 → 整行插件无法 activate。

**解决**（关键教训）：**DSH 运行时包必须走 `peerDependencies`，由 host 提供，不能写死旧版本进 `dependencies`。**
- `peerDependencies`：`@deepseek-ai/cordis ~4.2.0` + `@deepseek-ai/dsh-tools 0.3.0-rc.1`；
- `devDependencies` 保留同版本 dsh-tools 仅供本地测试（官方 peer 规则是 peer + dev 双声明）；
- `engines.dsh` 改为 `>=0.3.0-rc.1 <0.4.0`（README 也要声明 host 范围，否则 verify 的 doctor 报错）。

**排查方法备忘**：`npm view @deepseek-ai/dsh-tools versions` 看最新是否到 `0.3.0-rc.1`，
再 `npm pack` 解包 `lib/index.js` 确认 `defineTool` 还在、`lib/types/schema.d.ts` 看参数 spec 规则。

---

### 坑 4：串口无法"自动识别"，只能手输

**现象**：用户要求串口下拉框自动列出电脑所有 COM 口，而不是手动输入 `COM16`。

**根因**：这是 client↔host 通信问题。枚举串口要 `spawn('powershell.exe', ...)`，但 client 半体
跑在浏览器里，`require` 只能加载 npm 包、没有 Node 内置模块，**根本不能 spawn 系统命令**。
而 host 半体虽然能 spawn（`lib/serial.js` 的 `listPorts()` 已实现），但 client 拿不到它的结果。

**解决**：用 DSH 官方的 `webServer` 服务打通 host→client：
- **Host 侧**（`index.js`）：`inject: ['tools', 'webServer']`，用
  `ctx.inject(['webServer'], (c) => c.webServer.register({ kind:'exact', path:'/rk/serial-ports', handler }))`
  注册一个只读 HTTP 端点，内部调 `listPorts()` 返回 `{ ok, ports, os }`。
- **Client 侧**（`client.js`）：`useEffect` 里 `fetch('/rk/serial-ports')` 拿端口列表填下拉框；
  识别不到时给「手动输入 + 重新扫描」兜底。

**确认可行**：反查 DSH 桌面版 asar 源码，确认 host 确实挂了 `@deepseek-ai/dsh-host-webserver@0.3.0-rc.1`
（`super(ctx, "webServer")`），且 `ctx.webServer.protocol/port` 被使用——桌面版 host 是真有 HTTP 服务的。

**教训**：client 半体是"纯浏览器"，要做系统能力必须走 host 侧的 HTTP 端点（或 Typert RPC）桥接。

---

### 坑 5：深色模式下 `<select>` 下拉选项"白字白底"看不清

**现象**：浅色模式正常；切到深色模式后，点开串口/波特率下拉框，**未选中的选项文字变成近白色**，
落在白色的原生下拉列表背景上几乎看不见，只有当前高亮项（蓝底）能看清。

**根因**：`<select>` 复用了 `input` 样式里的 `color: 'inherit'`。深色主题下文字继承成浅色，
但**原生下拉列表（popup）背景是浏览器/系统默认的白色**，于是"白字白底"。收起时的框体因为用了
主题背景变量所以看起来正常，只有展开的列表露馅。

**解决**：给 `<select>` 单独一个 `selectStyle`：
```js
const selectStyle = {
  ...input,
  colorScheme: 'light dark',   // 关键：让原生下拉 popup 跟随主题配色
  color: 'var(--dsw-alias-label-primary, inherit)',
  backgroundColor: 'var(--dsw-alias-bg-input, transparent)',
};
```
`color-scheme: light dark` 让浏览器按 `prefers-color-scheme` 决定原生下拉的深浅；DSH 深色模式会通过
`nativeTheme.themeSource` 反向驱动渲染进程的 `prefers-color-scheme`（已在 DSH preload 源码确认），
所以下拉列表会正确变深色。两个主题变量是兜底，确保文字/背景始终跟随 DSH 主题。

**教训**：`<select>` 的展开列表是浏览器原生渲染，不继承自定义背景，必须用 `color-scheme` 声明。

---

### 坑 6：主区页面无法用鼠标滚轮滚动

**现象**：工作台内容超出视口，但滚轮无效，底部的"六大能力"卡片看不到。

**根因**：主区容器只写了 `padding + maxWidth`，没有高度约束和 `overflow`，内容溢出后外层容器
没有滚动上下文。

**解决**：给根容器加 `height: '100%' + overflowY: 'auto' + boxSizing: 'border-box'`。

---

### 坑 7：GUI 应用无法从工具沙箱代启动

**现象**：想用脚本帮用户启动 DSH，进程立即退出（`app.quit`，exit 0）。

**根因**：Electron **单实例锁**——已有一个 DSH 实例在跑，第二个实例启动即退出。

**解决**：放弃代启动，改由用户手动重启 DSH。所有需要 DSH 重新加载插件的场景，都明确告知用户
"完全退出并重启"。

---

## 5. 验证方式

| 验证项 | 命令 | 结果 |
| --- | --- | --- |
| 插件单测 | `npm test` | 8 项全绿（含 jsdom 真实挂载 client.js 的 main slot + 点击交互） |
| 打包/挂载 | `npm run check`（`dsh-plugin verify .`） | packed 17 file(s) → 安装 tarball → 导入 host → 挂载面板 |
| 实机部署 | `dsh plugin --profile desktop add <路径>` | bundle 层 `# == dsh-rk-workbench` 挂载确认 |
| 工具箱回归 | `python -m unittest discover -s tests -t . -v` | 50 项全绿 |

---

## 6. 尚未验证（诚实边界）

- 左栏「RK 工作台」入口、25 个工具被 AI 实际调用、真实 RK 板烧录/串口/SSH 联调：**未逐项确认**。
- 串口自动枚举的 `/rk/serial-ports` 端点已确认 host 挂了 webServer 服务，但"真实窗口下拉框是否列出
  本机 COM 口"仍需实机确认。
- 烧录默认 dry-run、串口字节读写明确 `not_implemented`——不做"能显示就等于能通信"的假象。

详见 `plugins/dsh-rk-workbench/README.md` 与 `docs/verification.md`。

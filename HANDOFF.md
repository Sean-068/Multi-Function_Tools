# HANDOFF —— 交接说明

> 写给接下来接手这个项目的 Codex / Gemini / 人类工程师。
> 目标：你读完这一份，就能判断**哪些能用、哪些没验证、下一步该做什么**，不需要重新考古。

最后更新：2026-12-13 · 版本 1.1.0

---

## 1. 一句话现状

两个工具都已端到端可用：视频解析在 B 站上实测通过（含 51MB 文件的 Range 下载），
封装的几何/格式全部通过自动化自检，桌面端两个软件（Altium / Allegro）的脚本按官方 API 编写但**未实机验证**。
v1.1.0 新增第三个入口「RK 工作台」：独立的 DSH 插件 `plugins/dsh-rk-workbench/`（MIT，瑞芯微平台）
+ 工具箱里的只读状态页。**插件已于 2026-12-13 实机装进桌面版 Harness 的 `desktop` profile
  （bundle 层挂载已确认），但右栏面板与 25 个工具的实际调用、RK 板实机联调仍未做**；入口页只是启动台。

---

## 2. 环境事实（很重要，别踩）

| 项 | 情况 |
| --- | --- |
| Python | 3.13.14（`C:\Users\klin\.workbuddy\binaries\python\versions\3.13.12\python.exe`） |
| PyPI | **不可用**。任何 `pip install` 都会失败（清华镜像返回 no matching distribution） |
| 可用包 | 位于 `C:\Users\klin\.workbuddy\binaries\python\envs\default\Lib\site-packages`：fastapi、uvicorn、pydantic、pymupdf、httpx |
| 缺失包 | `python-multipart` → 所以上传接口**不用** `UploadFile`，改为原始 body + `?filename=` |
| 缺失工具 | 无 yt-dlp、无 ffmpeg、无 playwright；`dsh` 不在 PATH 但桌面版自带 `D:\DSH\resources\runtime\cli\bin\dsh.cmd`（`app/api/rk.py` 会探这个路径）；`npx` 可用 |
| Node | 22.23.4 / npm 10.9.9（在 WorkBuddy 自带 node 目录）；`npm install` 可用，插件 dev 依赖装于 `plugins/dsh-rk-workbench/node_modules/`，**不入库** |
| 浏览器 | **Chrome 已安装**（Program Files 下），抖音解析依赖它做 JS 渲染；可用 `TOOLBOX_CHROME` 指定其它路径 |
| 外网 | 可访问（能直连 bilibili / baidu），但 pip 源被拦 |

因此：**不要引入任何新依赖**。现有代码只用上面这几个包 + 标准库。如果确实需要
（比如 ffmpeg 合并音视频、whisper 转写），先确认能否落二进制文件，再改 `requirements.txt` 并在本文档记录。

---

## 3. 已验证 / 未验证（先看这张表，再看代码）

| 功能 | 状态 | 怎么验证的 |
| --- | --- | --- |
| B 站解析（元数据/分P/多清晰度） | ✅ 实测 | 真实调用 `BV1GJ411x7h7`、`BV1eh1oz7ETt` |
| B 站下载代理 + Range 断点 | ✅ 实测 | `206 Partial Content`，`content-range: bytes 0-1023/51973319` |
| 抖音解析 | ✅ 实测 | 真实链接 → **2 条**无水印 MP4（原画/标清）→ 下载 4.2MB（`ftypisom` 校验）。改走「本机 Chrome + netlog 抓真实请求」，18–23s |
| 小红书解析 | ⚠️ 仅单测 | 同上；游客态大概率触发登录墙 |
| 内容总结（本地抽取式） | ✅ 实测 | 有简介的视频得到 5 条要点；无字幕无简介正确返回 `engine=none` |
| 内容总结（LLM） | ⚠️ 未实测 | 代码路径完整（map-reduce + JSON 解析 + 失败降级），但没有 API Key 可用 |
| 封装几何（6 族 / 27 预设） | ✅ 实测 | 单测 40 项全绿；焊盘数、编号唯一性、庭院包住焊盘、坐标网格比对 |
| KiCad `.kicad_mod` | ✅ 语法级 | 括号配平 + 层/庭院/焊盘数自检；**未在 KiCad 中打开** |
| STEP AP214 | ✅ 语法级 | 每条实体带分号、`#id` 引用完整、括号配平；**未在 CAD 中打开** |
| DXF R12 | ✅ 语法级 | 段结构/EOF 自检 |
| Altium `.pas` 脚本 | ❌ 未实测 | 文本语法自检通过；**本机无 Altium** |
| Allegro `.pad` / `.il` | ❌ 未实测 | 按 Cadence 文本格式编写；**本机无 Allegro** |
| 规格书解析（PDF 文字层） | ✅ 实测 | 自造样张 `tests/fixtures/sample_qfn32.pdf` 正确抽出 QFN/32/0.5/5.0×5.0 |
| 规格书解析（扫描件/截图） | 设计为人工录入 | 明确回落到"看图手填"，不假装 OCR |
| 前端两个页面 | ✅ 截图验证 | Chrome headless 截图，含解析结果页与生成结果页 |
| RK 工作台 DSH 插件（部署） | ✅ 实机 | 桌面版 0.3.0-rc.1 实跑 `dsh plugin --profile desktop add`；profile 副本 `--dump-config` 确认 `# == dsh-rk-workbench` 层；后端 host 以该 profile 为根启动 |
| RK 工作台（面板 / AI 工具 / RK 板） | ❌ 未实测 | 右栏面板显示、25 个 `rk_*` 工具被 AI 调用、真实 RK 板烧录/串口/SSH 均未逐项确认；烧录默认 dry-run、串口字节读写 `not_implemented` |

**"语法级验证"的含义**：能保证文件结构不会把软件直接噎死，但不能保证几何被正确解读。
这就是为什么每个导出包都同时给 CSV 与 Markdown 参数表 —— 万一某条路不通，工程师 5 分钟能手工建出来。

---

## 4. 下一步该做什么（按优先级）

### P0 — 把未验证的两条闭环

1. **在真实 Altium 里跑一遍 `.pas`**（脚本在 `app/services/footprint/exporters/altium.py`）。
   预期可能需要微调的三处：
   - `PCBLib.CreateNewFootprint(name)`：个别版本叫 `CreateNewComponent` / 需要先 `PCBLib.CurrentComponent`；
   - `Pad.Mode := ePadMode_Simple` 后设置 `TopXSize/MidXSize/BotXSize` 是否都生效；
   - `Footprint.AddPCBObject(Pad)` 与 `PCBLib.CurrentComponent := Footprint` 的顺序。
   跑通后把结论写进 `docs/verification.md`，并把脚本里 `{...}` 头注释改成"已在 AD xx 验证"。
2. **在 Allegro 里验证 padstack**。建议顺序：先 `Padstack Editor` 打开 `padstacks/*.pad` 看是否报错，
   再走 DXF+CSV 手工路径验证几何。SKILL `.il` 里三个 `TODO-` 是已知的不确定点。

### P0.5 — 启动体验（已完成，2026-12-07）

- `run.py` 已实现单实例探测、端口顺延、就绪后再开浏览器、`data/port.txt` 记录实际端口；
- 新增 `stop.bat`（只结束占用该端口的 python 进程）；
- 抖音改为 **PC 页 → 分享页** 两级重试（预算 7s/9s），并在候选流全属其它作品时提前放弃；
- 解析结果按 URL 缓存 5 分钟：同一链接第二次点「解析」为 0 秒。

### P1 — 真实样本回归

3. ~~抖音真实链接回归~~ ✅ 已完成（2026-12-07）。**小红书**仍未实测：游客态是登录墙，
   需要一条真实笔记链接 + 登录 Cookie 才能验证。
4. 给视频模块加**离线回归样本**：把当时成功的 HTML/JSON 存到 `tests/fixtures/`，
   站点改版时先看 fixture 测试是否变红，快速定位是"代码 bug"还是"站点改版"。

### P2 — 能力补齐

5. **B 站 DASH 音视频合并**：需要 ffmpeg。现在 DASH 高画质是无音轨的（已在 UI 提示）。
   引入 ffmpeg 二进制后，在 `api/video.py` 增加 `/api/video/merge/{token_v}/{token_a}` 即可。
6. **ASR 转写**：无字幕视频的总结目前只能靠简介。接 whisper（本地二进制）或
   OpenAI 兼容的 `/audio/transcriptions`，入口在 `app/services/summary.py` 的 `_transcript()`。
7. **BGA 球体 3D**：`step.py` 目前 BGA 只出本体方盒。把球做出来需要 `CIRCLE` 轮廓 +
   半/全球面，或换 OCCT/CadQuery 重建。
8. **散热焊盘钢窗分格**：现在只提示不切窗（见 `generator.py` 的 `_warnings`）。

---

## 5. 关键设计约束（改代码前请守住）

1. **不引入依赖、不引入构建链**。前端是三个原生 JS 文件 + 一个 CSS。加 React/Vite 会让
   交接成本翻倍，而这两个页面根本不需要。
2. **平台直链绝不下发前端**。`store.register()` 返回 token，`/api/video/stream|download/<token>`
   再把 token 映射回 (url, headers)。这条同时解决防盗链和 SSRF，别为了方便绕过它。
3. **解析器插件化**。站点改版时只改对应平台那个文件。`registry.PARSERS` 的顺序即优先级，
   `GenericParser` 必须最后。
4. **几何只有一份数据源**：`Footprint` 模型。新增导出格式 = 写一个遍历 `fp` 的函数，
   不要在各导出器里重算焊盘。
5. **补偿常数只在 `ipc7351.py`**。几何函数里出现魔法数字就是 bug。
6. **抖音的媒体 URL 只可信"__vid 匹配"的那条**, 无 `__vid` 的必须过时长校验才能采用 ——
   页面会预加载相邻作品, 放松这个校验就会给用户下错片子。
7. **netlog 含页面请求信息**, 只在临时目录生成、读完立刻删, 只提取 URL
   (`browser._urls_from_netlog`), 不进日志、不落盘。
8. **`.bat` 一律纯 ASCII**。cmd 按控制台代码页解析批处理，UTF-8 中文会被截断成半字节，
   把 `echo` 变成 `ho` 这类错误极难从现象反推。中文提示放在 Python 里打印。
9. **人机边界要诚实**：datasheet 抽取只做"辅助预填"，绝不在信息不足时编造尺寸。
   宁可让用户多填两个框，也不能生成一个看起来对、实际错的封装。
10. **DSH 插件与工具箱是两套工程**：`plugins/dsh-rk-workbench/` 是 Node/ESM/Cordis，
    工具箱是 Python/FastAPI。入口级集成只允许"只读探测 + 命令复制 + 跳转"，
    不要试图把插件塞进 `app/services/` 或 `/static/`。LYNX 是 `UNLICENSED` 闭源软件，
    我们的是**按公开功能描述独立实现**，不得反编译、复制或再分发其发行包。
11. **SoC 名单只有一份源**：`plugins/dsh-rk-workbench/lib/soc.js`。工具箱的
    `app/api/rk.py:_soc_ids()` 用正则读它，不复制一份名单。

---

## 6. 常见故障 → 大概原因

| 现象 | 原因 / 处理 |
| --- | --- |
| `ModuleNotFoundError: fastapi` | 没用 `python run.py` 启动，或 `envs/default` 路径变了。改 `run.py` 里的 `CANDIDATE_SITE_PACKAGES` |
| B 站解析报 `no_stream` | 视频是会员/付费/地区限制；或直链需登录。配 `data/cookies/bilibili.txt` |
| 下载 403 | 直链过期（约 6h）→ 重新解析；或 `store` 里的 headers 丢了 Referer |
| 抖音 `no_data` | 分享页结构变了 + 浏览器也没抓到媒体请求（风控/需登录）→ 先配 `data/cookies/douyin.txt` |
| 小红书 `login_required` | 预期行为。配 Cookie，或走"手填直链" |
| 生成封装报"参数有误" | `SpecError`，看返回的 message；常见是 pin_count 不能被 4 整除、lead_width ≥ pitch |
| 前端按钮无反应 | 看浏览器 Console；多半是某个接口 500，服务端 `server.log` 有栈 |
| 提示 `Failed to fetch` | **服务进程没在跑**。运行 `run.py` / `run.bat`；若是双击 `index.html` 打开的，改访问 `http://127.0.0.1:8766` |
| `[Errno 10048]` 端口被占用 | v1.0.2 起已自愈：若占用者是本服务，直接提示"已在运行"；若是别的程序，自动顺延端口。仍想强行释放：`stop.bat` |
| `run.bat` 窗口一闪就退 | **根因是 .bat 里写了 UTF-8 中文**：cmd 按控制台代码页解析脚本，多字节字符会把 `echo` 拆成 `ho`，整段逻辑崩掉。v1.0.2 已把两个 .bat 改成**纯 ASCII**（中文提示改由 Python 打印，走 Unicode 控制台 API）。**以后不要往 .bat 里放中文** |
| 抖音解析约 20 秒 | 正常（v1.0.3 起）：Chrome 启停 + 约 17MB netlog 落盘。同一链接 5 分钟内二次解析是 0 秒 |
| 抖音「只拿到作品信息」 | 先看返回的 `warnings`：写明了渲染页面数 / 请求数 / 播放地址数。若 `netlog_urls` 很大但 `urls` 为 0，说明播放器没请求媒体流 → 调大 `browser.render(wait_ms=…)`；若是图文作品，会改为返回图片列表 |

日志位置：项目根目录 `server.log`（`run.py` 重定向输出）。

---

## 7. 接口速查

```
GET  /api/health
GET  /api/video/platforms
POST /api/video/parse        {url}
GET  /api/video/stream/{t}                     # 内联播放, 支持 Range
GET  /api/video/download/{t}                   # 附件下载
POST /api/video/summarize    {url, style}

GET  /api/footprint/families                   # 封装族 + 字段 schema + 预设
POST /api/footprint/upload?filename=x.pdf      # body 为原始字节
GET  /api/footprint/doc/{doc_id}/page/{name}
POST /api/footprint/preview  {spec}
POST /api/footprint/generate {spec|preset}
GET  /api/footprint/export/{eid}/zip
GET  /api/footprint/export/{eid}/{fname}

GET  /api/rk/status                 # RK 工作台入口：只读状态体检（不执行 DSH）
```

深链（方便分享与自动化验证）：

```
/?u=<encodeURIComponent(视频链接)>&sum=1
/?preset=SOIC-8_3.9x4.9mm_P1.27mm&gen=1
```

---

## 8. 给 AI 助手的接手提示（可直接复制）

> 这是一个本地 FastAPI + 原生前端的工具箱项目，位于 `D:/Function tools`。
> 先读 `HANDOFF.md` 第 2、3 节了解环境限制（PyPI 不可用、无 ffmpeg、无 Altium/Allegro）。
> 视频解析器在 `app/services/video/`，一个平台一个文件，改版只需改对应文件。
> 封装几何唯一数据源是 `app/services/footprint/model.py` 的 `Footprint`；
> 补偿常数只在 `ipc7351.py`；新增导出格式请在 `exporters/` 下加文件并接到 `build.py`。
> 改动后必须跑 `python -m unittest discover -s tests -t . -v` 并保持全绿。
> 若新增依赖，先确认本机能否安装（大概率不能），否则用标准库实现。

---

## 9. 版本与变更

见 `CHANGELOG.md`。本版为 1.1.0（新增 RK 工作台入口与独立 DSH 插件）；
插件自身的安装、能力边界与未验证项见 `plugins/dsh-rk-workbench/README.md`。

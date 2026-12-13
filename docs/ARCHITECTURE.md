# 架构说明 / Architecture

## 1. 整体形态

```
┌─────────────────────────────────────────────────────────────┐
│ 浏览器 (app/web: index.html + 3 个 JS + 1 个 CSS, 无构建)     │
└───────────────┬─────────────────────────────────────────────┘
                │ 同源 fetch（JSON；上传用原始 body）
┌───────────────▼─────────────────────────────────────────────┐
│ FastAPI 单进程 (app/main.py)                                 │
│                                                              │
│  api/video.py ─────► services/video/registry ──► 各平台 parser │
│         │                    │                                │
│         │                    └──► http.py (httpx, 短链/JSON 抽取)│
│         ├──► services/video/store.py  (直链令牌 → 代理下载)     │
│         └──► services/summary.py      (LLM / 本地摘要)         │
│                                                              │
│  api/footprint.py ─► services/footprint/                     │
│         ├── datasheet.py   (PDF → 页面图 + 尺寸候选)           │
│         ├── spec.py        (参数 + 字段 schema + 预设)          │
│         ├── ipc7351.py     (补偿常数)                          │
│         ├── generator.py   (几何)                              │
│         ├── preview.py     (SVG)                              │
│         └── build.py ──► exporters/*  (6 种文本格式) + 自检     │
└───────────────┬─────────────────────────────────────────────┘
                │
        data/ (uploads / exports / cookies / downloads)
```

进程内状态只有一个：`store.MediaStore`（直链 token → URL+headers，TTL 6h，内存）。
其余全部无状态。**没有数据库、没有任务队列、没有定时器**——这是刻意的：
一个人接手就能跑，进程重启最多丢几个下载 token。

## 2. 视频链路

1. `POST /api/video/parse {url}` → `registry.parse_url()`：
   - `extract_url()` 从分享文案里抠第一个 http(s) 链接；
   - `pick_parser()` 按 host 选解析器（B 站 → 抖音 → 小红书 → 通用）；
   - 解析器输出统一的 `VideoInfo`（标题/作者/统计/字幕/章节/`Variant[]`）。
2. 对每个 `Variant`，`MediaStore.register(url, headers, filename)` 换一个 token；
   下发给前端的是 `/api/video/stream/<token>` 与 `/api/video/download/<token>`。
3. `_proxy()` 用 `httpx` 流式拉取，透传 `Range`，回填 `Content-Range`/`Content-Length`，
   内联时 `Content-Disposition: inline`，下载时 `attachment; filename*=UTF-8''...`。
4. 总结：`services/summary.summarize(info)`，先拼文本（标题+简介+字幕），
   有 LLM 配置走 map-reduce，否则本地词频抽取；任何 LLM 异常都降级，不 500。

**为什么代理而不是给直链**：
- 防盗链（B 站要 `Referer: bilibili.com`，抖音要移动端 UA）；
- CORS：直链域名不给跨域头，`<video src>` 拉不到；
- 安全：只允许代理"解析器产出过的 URL"，避免变成任意 URL 代理（SSRF）。

## 3. 封装链路

1. `POST /api/footprint/upload?filename=x.pdf`（原始字节）→ `datasheet.analyze()`：
   - PyMuPDF 逐页打分（关键词命中：land pattern / package outline / 封装 / 尺寸 …）；
   - 取前 6 页用 2.2x 渲染成 PNG，供前端放大对照；
   - 正则抽取 family / pin_count / pitch / body / ball，并给出置信度；
   - 扫出含尺寸关键字的原文行（`snippets`）供复制。
2. 前端 `spec.py:families()` 拿到**字段 schema**，动态渲染表单（所以新增封装族前端零改动）。
3. `POST /api/footprint/preview {spec}` → `generator.build()` → `Footprint` → `preview.render()` → SVG。
4. `POST /api/footprint/generate {spec}` → `build.generate()`：
   - 生成 6 类文本产物 + 参数说明 + README；
   - 对每个格式跑自检（括号、引用、段结构、XML 合法性）；
   - 落盘 `data/exports/<eid>/` 并打 zip，返回文件清单与校验结果。

## 4. 数据流的关键约束

- **唯一的几何源**：`Footprint`（`model.py`）。所有 exporter 只读不写。
- **唯一的补偿源**：`ipc7351.py`。几何函数里不允许出现魔法数字。
- **唯一的下发 URL**：`store` token。前端拿不到直链。
- **唯一的前端 schema**：`spec.FIELD_SPECS`。前端不硬编码字段。

改这四处以外的代码，基本不会破坏别的功能。

## 5. 扩展点

| 想做的事 | 改哪里 |
| --- | --- |
| 支持新视频站点 | 新建 `services/video/<site>.py`，在 `registry.PARSERS` 注册 |
| 新增导出格式（如 IPC-2581） | 新建 `exporters/xxx.py`，在 `build.generate()` 里加一行 + 自检 |
| 新增封装族（如 LGA/TO-220） | `spec.py` 加字段 schema + `generator.py` 加几何函数 + `presets` |
| 换大模型厂商 | `summary._llm_chat()` 的请求体；其余流程不变 |
| 接 ASR | `summary._transcript()`：无字幕时从音频轨转写 |
| 要持久化历史 | 加 SQLite + `data/` 里的索引，注意别把 token 落盘 |

## 6. 失败处理原则

- 用户可修正的问题 → `ParseError` / `SpecError`，返回 400 + `{code, message, hint}`，
  前端展示 `hint`（"该怎么做"），而不是抛栈。
- 增强功能失败 → 降级 + `warnings` / `note`（例如字幕拿不到、LLM 挂了）。
- 未验证的产物 → 明确标 `unverified: true`，UI 用 `!` 而不是 `✓`。

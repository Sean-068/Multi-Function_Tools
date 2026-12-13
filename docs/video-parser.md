# 视频解析：实现细节与失效排查

## 0. 合规边界（先看）

本模块用于**个人学习、研究与内容备份**。请遵守：

- 各平台用户协议（多数明确禁止未授权抓取/下载）；
- 著作权法：不要二次传播他人作品；
- 不要用于批量采集、商业分发、绕过付费内容。

代码层面刻意**不实现**：付费/会员内容绕过、批量爬取、账号池、验证码破解。
遇到需要登录才能看的内容，工具只会提示"需要 Cookie"，不会伪造身份。

## 1. 架构约定

```
registry.PARSERS = [Bilibili, Douyin, Xiaohongshu, Generic]
```

- 每个 parser 实现 `match(url) -> bool` 与 `async parse(url) -> VideoInfo`。
- 站点改版时**只改对应文件**，不要动 `base.py`（契约）与 `api/video.py`（上层）。
- 失败时抛 `ParseError(message, hint, code)`：
  - `message` 给用户看"发生了什么"；
  - `hint` 给用户看"该怎么办"（这是本项目的强约定，不要写"未知错误"）。

## 2. B 站

**接口**（2026-12 实测可用，游客态）：

| 用途 | 接口 | 关键参数 |
| --- | --- | --- |
| 元数据 | `api.bilibili.com/x/web-interface/view` | `bvid` 或 `aid` |
| 播放地址 | `api.bilibili.com/x/player/playurl` | `bvid,cid,qn,fnval` |
| 字幕/看点 | `api.bilibili.com/x/player/v2` | `bvid,cid` |

**要点**

- 短链 `b23.tv/xxx` 先 HEAD 展开（`http.expand_short_link`）。
- 链接里的 `?p=N` 决定取第 N 个分P；`pages[]` 的 `duration` 是**每P时长**，
  章节的累计时间由代码自己累加（`bilibili.py` 里的 `acc`）。
- 清晰度两条路一起拿：
  - `fnval=16` → DASH（最高画质，但**video/audio 分离**，合并要 ffmpeg）；
  - `fnval=1` → `durl`，音视频一体的 mp4（游客一般 360P/720P）。UI 默认推荐这个。
- 媒体直链必须带 `Referer: https://www.bilibili.com/video/<bvid>` 与 PC UA，否则 403。
  这些头由 `store.register()` 存下来，代理时自动补。
- 字幕：`player/v2 → data.subtitle.subtitles[]`，`subtitle_url` 常以 `//` 开头，
  需要补 `https:`。**AI 字幕多数要登录**，游客态常为空 → 总结降级为"按简介"。

**失效时先查**

1. `view` 返回 `code != 0` → 视频被删/私密/地区限制；
2. `playurl` 返回空 `dash`/`durl` → 需要登录或会员；
3. 直链 403 → Referer/UA 变了，或直链过期（约 6 小时）；
4. 若接口要求 wbi 签名，在 `_headers()` 与参数里加 `w_rid`/`wts`（需要实现 wbi 算法）。

## 3. 抖音（2026-12 平台变更，已改用「浏览器请求记录」）

### 3.1 发生了什么

- 分享页 `iesdouyin.com/share/video/<id>/` 过去内嵌 `window._ROUTER_DATA` →
  `videoInfoRes.item_list[0].video.play_addr`。**现在只剩页面配置**（ua/isSpider/query…），
  没有任何视频数据。
- `www.douyin.com/aweme/v1/web/aweme/detail/` 需要 `a_bogus` 签名，游客态 403（返回 46 字节）。
- 老的 `iteminfo` / `amemv` / `snssdk` 接口均返回 0 字节（已下线）。
- 播放器用 `blob:` 播放，**播放地址不出现在 DOM 里**（只在 XHR 响应体里出现一次）。

结论：**纯 HTTP 拿不到直链**，这不是本项目 bug，而是平台策略变化。
参考站点（如 parsedock）也是在自己的后端调第三方 provider，前端没有可借用的算法。

### 3.2 三级策略（`douyin.py`）

| 级别 | 手段 | 能拿到什么 | 耗时 |
| --- | --- | --- | --- |
| 1 | 分享页 HTTP + `_ROUTER_DATA` | 若平台恢复内嵌数据 → 完整信息 + 多码率直链 | <1s |
| 2 | **本机 Chrome/Edge 无头 + netlog** | 浏览器**实际请求过**的媒体 URL（含签名参数）+ 标题/简介 | 10–20s |
| 3 | schema.org JSON-LD（蜘蛛 UA） | 只有元数据，**无直链** | <1s |

### 3.3 为什么从「抠 DOM」改成「记请求」

此前是 `--dump-dom` 后正则找 `douyinvod.com/...mime_type=video_mp4`。它有个致命前提：
**地址必须还在 DOM 里**。抖音的播放器把地址拿到后立刻换成 `blob:`，DOM 里往往一条都没有 ——
这就是用户反复看到"只拿到作品信息"的直接原因。

现在一次 Chrome 调用同时拿两样（`browser.render()`）：

```
--dump-dom                       → 渲染后的 DOM（标题/简介/封面）
--log-net-log=<tmp>/netlog.json  → 浏览器发出的每个请求（真实 URL）
--net-log-capture-mode=Default    → 含完整 URL 查询串，但不记 cookie/请求头
--autoplay-policy=no-user-gesture-required → 否则播放器可能只挂封面不请求媒体流
```

netlog 单个页面约 17MB。**只提取 URL、读完立刻 `rmtree`**，不落盘、不上报、不进日志，
隐私面收敛在 `browser._urls_from_netlog()` 一个函数里。

### 3.4 归属校验：绝不下错片子

抖音页面会顺带请求推荐位/合集里相邻作品的流，其中**高码率那条常常不带 `__vid`**。
只认 `__vid` 会丢画质，只认会话参数会下错片子。所以按可靠度分级：

1. `__vid == aweme_id` —— 铁证，直接采纳；
2. 无 `__vid`，但与已确认流共享 `ft`/`l`（同一次播放会话）—— 先采纳；
3. 全都无 `__vid` 时，只有全部候选同属一个会话才采纳。

采纳之后再补一道**时长校验**：取每条流前 256KB，解析 MP4 的 `mvhd` 时长，与
"带 `__vid` 的确认流"比对，误差 >1s 的直接丢弃。不同片子几乎不可能时长完全一致，
这一步把"下错视频"的概率压到接近零（实测同一作品的 1000/1220/2110kbps 三条流，
时长都是 16.21s）。

去重规则：同一路流的多 CDN 副本按 `/video/tos/` 路径合并；不同码率是不同的清晰度，
按 `br` 去重后从高到低排序，第一条标「原画」，最多给 3 条。

### 3.5 探测与展示

解析末尾用 `Range: bytes=0-262143` 探测每条流（约 0.3s）：拿到文件大小、校验收到的
`content-type` 是视频、顺带过滤 403/404 死链。所以界面上的「原画 · 4.2MB」是真数字，
不是猜的。

### 3.6 若仍然失败

1. 先确认 Chrome 能正常打开抖音（部分网络环境需要代理）；
2. 看接口返回的 `warnings`：它会写"渲染了几个页面 / 记录了多少条请求 / 多少条播放地址 /
   多少条属其它作品"；
3. `netlog_urls` 很大但 `urls` 为 0 → 播放器没请求媒体流，试试把 `wait_ms` 调大；
4. 若抖音改成分片（m3u8）或加密流，需要 ffmpeg 下载分片合并，见 `docs/roadmap.md`。

## 4. 小红书

**取数方式**：笔记页 `__INITIAL_STATE__`（注意页面会输出 JS 的 `undefined`，
`extract_json_after` 会替换为 `null`，并容错尾逗号）。

```
note.noteDetailMap[noteId].note
  ├─ title / desc / tagList[] / interactInfo
  ├─ user { nickname, userId }
  ├─ video.media.stream.h264[0].masterUrl     → mp4
  ├─ video.media.video.consumer.originVideoKey → https://sns-video-bd.xhscdn.com/<key>
  └─ imageList[] → 图文
```

**必须保留 URL 上的 `xsec_token` / `xsec_source`**：从 App 复制出来的分享链接带这两个参数，
少了它基本必被拦。代码里直接用原 URL 请求，不重新拼。

**已知现实**：游客态大概率返回登录墙，这是平台策略不是 bug。
处理路径（按优先级）：
1. 配 Cookie（见第 5 节）；
2. 走"手填直链"：浏览器 F12 → Network → 找 `.mp4` 请求 → 复制 URL → 直接粘进输入框
   （会被 `GenericParser` 接住，支持直接下载）。

## 5. Cookie 配置（三个平台通用）

```
data/cookies/bilibili.txt        # 整行 Cookie 字符串
data/cookies/douyin.txt
data/cookies/xiaohongshu.txt
```

获取：浏览器登录后 F12 → Network → 任一请求 → 右键 "Copy as cURL" → 从
`-H 'Cookie: ...'` 里复制整串。文件里**只放一行 Cookie**，不要带 `Cookie:` 前缀。

- 文件不存在或为空 → 走游客态，不报错；
- 平台风控变化时，优先尝试更新 Cookie，而不是改代码；
- Cookie 属于敏感凭据：`data/` 已在 `.gitignore` 里，别提交。

## 6. 新增一个平台（模板）

```python
# app/services/video/weibo.py
from app.services.video import http as H
from app.services.video.base import ParseError, Variant, VideoInfo

class WeiboParser:
    name = "weibo"
    display = "微博"

    def match(self, url: str) -> bool:
        return "weibo.com" in url or "weibo.cn" in url

    async def parse(self, url: str) -> VideoInfo:
        _, html = await H.get_text(url)
        payload = H.extract_json_after(html, "$render_data")
        if not payload:
            raise ParseError("没找到页面数据", "配置 Cookie 后重试", "no_data")
        ...
        return VideoInfo(platform=self.name, video_id=..., title=..., source_url=url,
                         variants=[Variant(id="v0", label="默认", url=..., headers={...})])
```

然后 `registry.py` 的 `PARSERS` 里加一行（放在 `GenericParser` 之前）。

## 7. 调试技巧

- 单独跑一个 parser，不启服务：
  ```bash
  python -c "import asyncio;from app.services.video.douyin import DouyinParser as P;print(asyncio.run(P().parse('https://v.douyin.com/xxx/')))"
  ```
- 想看原始响应：临时把 `http.get_text` 的返回写文件，或加 `print(html[:2000])`。
- 站点改版后的第一件事：**保存当时的 HTML 到 `tests/fixtures/`**，再写单测。
  这样下次改版时，fixture 测试失败 = 代码问题；通过 = 站点问题。
- 直链过期很快，调试下载问题时先确认"是不是过期了"，别一头扎进 headers。

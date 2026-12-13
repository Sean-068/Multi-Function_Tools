"""
抖音解析器 / douyin parser.

【2026-12 平台变化 —— 必读】
历史上分享页 `iesdouyin.com/share/video/<id>/` 会内嵌 `window._ROUTER_DATA`,
里面有 `videoInfoRes.item_list[0].video.play_addr`, 是最省事的取数方式。
现在该字段只剩页面配置(ua/isSpider/query…), **不再返回视频数据**;
`aweme/v1/web/aweme/detail` 则要求 `a_bogus` 签名, 游客态 403。

因此本解析器采用**三级策略**, 逐级降级:

  1. 分享页轻量解析(HTTP)      —— 平台哪天恢复内嵌数据, 这条最快, 保留。
  2. 本机浏览器渲染(Chrome/Edge) —— 主力: 无头打开页面, **同时**拿两样东西:
       a. 渲染后的 DOM  → 标题/简介/封面;
       b. 浏览器请求记录(netlog) → 播放器实际请求过的媒体 URL。
     第 b 项是关键。以前只从 DOM 正则抠地址, 但抖音的地址经常只存在于
     XHR 响应体里、随后被 `blob:` 顶掉, DOM 里一条都没有 —— 这正是
     "只拿到作品信息" 的成因。
  3. schema.org JSON-LD(蜘蛛 UA)—— 兜底只拿元数据(标题/简介/时长/封面), 无直链。

【归属校验】页面会顺带请求推荐位/合集里相邻视频的流, 所以必须判断
"这条流属于目标作品": 优先用 `__vid`==aweme_id; 无 `__vid` 的流只在
与已确认流共享同一次播放会话(`ft`/`l` 参数)时才采纳 —— 否则会下错片子。

若只拿到元数据, 返回"部分成功"(variants 为空 + warnings), 前端提示改用手动直链,
而不是甩一个硬失败。

【无水印】直链里若出现 `playwm`, 换成 `play`(浏览器渲染拿到的通常已无水印)。
"""

from __future__ import annotations

import asyncio
import json
import re
from urllib.parse import urlparse

from app import config
from app.services.video import browser
from app.services.video import http as H
from app.services.video.base import ParseError, Variant, VideoInfo

_ID_PATTERNS = [
    r"/video/(\d{6,})",
    r"/note/(\d{6,})",
    r"/slides/(\d{6,})",
    r"[?&]modal_id=(\d{6,})",
    r"/share/video/(\d{6,})",
    r"/share/note/(\d{6,})",
]

_UA_SPIDER = "Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)"


class DouyinParser:
    name = "douyin"
    display = "抖音"

    def match(self, url: str) -> bool:
        host = (urlparse(url).netloc or "").lower()
        return any(h in host for h in ("douyin.com", "iesdouyin.com"))

    # ------------------------------------------------------------ parse
    async def parse(self, url: str) -> VideoInfo:
        if H.is_short_link(url):
            url = H.expand_short_link(url, ua=config.UA_DOUYIN)

        aweme_id = ""
        for pat in _ID_PATTERNS:
            m = re.search(pat, url)
            if m:
                aweme_id = m.group(1)
                break
        if not aweme_id:
            raise ParseError(
                "没能识别到作品 ID",
                "请粘贴抖音 App「分享」出来的完整链接, 或形如 /video/7xxxxxxxxxx 的链接",
                "bad_url",
            )

        page_url = f"https://www.douyin.com/video/{aweme_id}"
        share_url = f"https://www.iesdouyin.com/share/video/{aweme_id}/"
        cookie = config.load_cookie("douyin")
        warnings: list[str] = []
        partial: VideoInfo | None = None

        # ---------- 1) 分享页(轻量, 历史路径) ----------
        try:
            _, html = await H.get_text(
                share_url,
                headers={"Referer": "https://www.douyin.com/"},
                cookie=cookie,
                ua=config.UA_DOUYIN,
            )
            item = _find_item(H.extract_json_after(html, "_ROUTER_DATA") or {})
            if item:
                info = self._build(item, aweme_id, url)
                if info.variants or info.images:
                    return info
        except ParseError:
            pass  # 静默降级: 这一级失败是常态, 不是错误

        # ---------- 2) 本机浏览器渲染(主力) ----------
        # 单页单次渲染不一定抓到播放地址(页面初始化时机/网络抖动), 因此按
        # "PC 页 → 分享页 → 移动分享页" 依次重试, 预算也逐渐放宽。
        if browser.available():
            targets = [
                (page_url, 7000),
                (share_url, 9000),
            ]
            diag = {
                "attempts": 0,
                "dom_bytes": 0,
                "netlog_urls": 0,
                "urls": 0,
                "rejected_vid": 0,
                "rejected_mime": 0,
            }
            for target, budget in targets:
                diag["attempts"] += 1
                try:
                    res = await asyncio.to_thread(browser.render, target, wait_ms=budget)
                except browser.BrowserError as exc:
                    warnings.append(f"浏览器渲染失败({urlparse(target).netloc}): {exc}")
                    continue
                info, d = self._from_render(res, aweme_id, url)
                for k in ("dom_bytes", "netlog_urls", "urls", "rejected_vid", "rejected_mime"):
                    diag[k] += d.get(k, 0)
                diag["dom_bytes"] = max(diag["dom_bytes"], d.get("dom_bytes", 0))
                if info.variants:
                    dur = await _attach_sizes(info.variants, aweme_id)
                    if not info.duration and dur:
                        info.duration = dur
                    info.warnings.extend(warnings)
                    info.warnings.append(
                        f"抖音分享页已不再返回直链，本次通过本机 Chrome 记录真实网络请求获取"
                        f"（{diag['attempts']} 次尝试，约 10–20 秒）"
                    )
                    return info
                if info.title and partial is None:
                    partial = info
                if d.get("urls") and d.get("rejected_vid") >= d.get("urls"):
                    # 页面里确实有播放地址, 但都属于别的作品(推荐位/合集),
                    # 换页面也大概率同样, 不必把三次预算都烧掉。
                    warnings.append("页面里存在播放地址，但都属于推荐位里的其它作品，已放弃以免下错片子")
                    break
            else:
                if diag["attempts"]:
                    warnings.append(
                        f"浏览器渲染了 {diag['attempts']} 个页面(最大 {diag['dom_bytes'] // 1024}KB)，"
                        f"记录到 {diag['netlog_urls']} 条请求、{diag['urls']} 条播放地址"
                        + (f"(其中 {diag['rejected_vid']} 条属其它作品被丢弃)" if diag["rejected_vid"] else "")
                        + (f"(其中 {diag['rejected_mime']} 条不是视频)" if diag["rejected_mime"] else "")
                    )
        else:
            warnings.append("未检测到 Chrome/Edge，无法走浏览器渲染路径")

        # ---------- 3) JSON-LD 元数据(只有信息, 没有直链) ----------
        if partial is None:
            partial = await self._jsonld(share_url, aweme_id, url, cookie)
        if partial is not None:
            partial.warnings.extend(warnings)
            partial.warnings.append(
                "只拿到作品信息, 没有拿到视频直链。抖音现已需要签名请求 —— "
                "请用「手动直链」方式: 浏览器打开视频页 → F12 → Network → 过滤 mp4 → 复制 URL 粘进来"
            )
            return partial

        raise ParseError(
            "抖音解析失败: 分享页不返回数据, 浏览器渲染也没拿到直链",
            "① 确认本机装了 Chrome(或用环境变量 TOOLBOX_CHROME 指定路径); "
            "② 备选: 浏览器打开视频页 → F12 → Network → 过滤 .mp4 → 复制 URL 直接粘进输入框",
            "no_data",
        )

    # ------------------------------------------------------------ DOM 路径
    def _from_dom(self, dom: str, aweme_id: str, src_url: str) -> tuple[VideoInfo, dict]:
        """从渲染后的 DOM 抽取信息。返回 (info, 诊断计数)。

        诊断计数用于两件事: ① 决定是否值得换页面重试; ② 失败时给用户/开发者
        一句能定位问题的话, 而不是笼统的"没拿到"。
        """
        diag = {"dom_bytes": len(dom), "urls": 0, "rejected_vid": 0, "rejected_mime": 0}

        title = H.first_match([r"<title[^>]*>(.*?)</title>"], dom, "")
        title = re.sub(r"\s*-\s*抖音\s*$", "", title).strip()
        desc = H.first_match(
            [r'<meta[^>]+name=["\']description["\'][^>]+content=["\']([^"\']+)'], dom
        ).strip()

        info = VideoInfo(
            platform=self.name,
            video_id=aweme_id,
            title=title or f"抖音作品 {aweme_id}",
            source_url=src_url,
            description=desc,
        )
        m = re.search(r"-\s*([^\-]{1,24}?)于\d{8}发布在抖音", desc)
        if m:
            info.author = m.group(1).strip()
        og = H.first_match(
            [r'<meta[^>]+property=["\']og:image["\'][^>]+content=["\']([^"\']+)'], dom
        )
        if og:
            info.cover = og

        headers = {"User-Agent": config.UA_PC, "Referer": "https://www.douyin.com/"}
        seen: set[str] = set()
        for u in _VIDEO_URL_RE.findall(dom):
            u = _unescape(u)
            diag["urls"] += 1
            if not _looks_video(u):
                diag["rejected_mime"] += 1
                continue
            vid = H.query_value(u, "__vid")
            # 关键校验: 只接受属于本作品的流, 防止抓到推荐位/合集的相邻视频
            if vid and vid != aweme_id:
                diag["rejected_vid"] += 1
                continue
            key = _stream_key(u)
            if not key or key in seen:
                continue
            seen.add(key)
            if len(seen) > 2:  # 同一路流的多 CDN 备份留两条即可
                break
            info.variants.append(
                Variant(
                    id=f"dom-{len(info.variants)}",
                    label=f"无水印 MP4 · 线路 {len(info.variants) + 1}",
                    url=u,
                    headers=headers,
                    quality="原画",
                    format="mp4",
                    has_audio=True,
                )
            )

        # 图文作品: 没有视频流时, 尽量把图集捞出来, 至少不是空手
        if not info.variants:
            imgs, img_seen = [], set()
            for u in _IMAGE_URL_RE.findall(dom):
                u = _unescape(u)
                if "aweme-images" not in u:
                    continue
                key = u.split("?")[0]
                if key in img_seen:
                    continue
                img_seen.add(key)
                imgs.append(u)
                if len(imgs) >= 12:
                    break
            info.images = imgs
        return info, diag

    # ------------------------------------------------------------ 渲染结果
    def _from_render(self, res, aweme_id: str, src_url: str) -> tuple[VideoInfo, dict]:
        """把一次浏览器渲染(DOM + netlog)翻译成 VideoInfo。

        DOM 负责元数据, 媒体流以 **netlog 为准** —— 播放地址常常只出现在
        XHR 响应体里, 随后被 `blob:` 顶掉, DOM 里查不到。
        """
        info, diag = self._from_dom(res.dom, aweme_id, src_url)

        # netlog 里 2000+ 条请求绝大多数是 JS/图片/埋点; 只把媒体域名交给选择器,
        # 否则诊断计数(以及候选列表)全是噪音。
        net_urls = [u for u in (res.urls or []) if _MEDIA_HOST_RE.search(u)]
        diag["netlog_urls"] = len(res.urls)
        diag["netlog_media"] = len(net_urls)

        candidates = list(_VIDEO_URL_RE.findall(res.dom)) + net_urls
        picked, sel = _select_streams(candidates, aweme_id)
        for k in ("urls", "rejected_vid", "rejected_mime"):
            diag[k] = sel[k]

        if not picked:
            return info, diag

        headers = {"User-Agent": config.UA_PC, "Referer": "https://www.douyin.com/"}
        variants: list[Variant] = []
        for i, (u, br) in enumerate(picked):
            variants.append(
                Variant(
                    id=f"net-{i}",
                    label=f"无水印 MP4 · 线路 {i + 1}",  # 校验完再重排文案
                    url=u,
                    headers=headers,
                    format="mp4",
                    bandwidth=br * 1000,  # 抖音的 br 单位是 kbps
                    has_audio=True,
                )
            )
        info.variants = variants
        info.images = []  # 有视频就不是图文, 清掉 DOM 里可能误捞的图片
        if not info.cover:
            og = H.first_match(
                [r'<meta[^>]+property=["\']og:image["\'][^>]+content=["\']([^"\']+)'], res.dom
            )
            if og:
                info.cover = og
        return info, diag

    # ------------------------------------------------------------ JSON-LD
    async def _jsonld(self, share_url: str, aweme_id: str, src_url: str, cookie: str) -> VideoInfo | None:
        try:
            _, html = await H.get_text(share_url, ua=_UA_SPIDER, cookie=cookie)
        except ParseError:
            return None
        blocks = re.findall(
            r'<script[^>]*type=["\']application/ld\+json["\'][^>]*>(.*?)</script>', html, re.S
        )
        for b in blocks:
            try:
                d = json.loads(b)
            except json.JSONDecodeError:
                continue
            if isinstance(d, list):
                d = next((x for x in d if isinstance(x, dict) and x.get("@type") == "VideoObject"), None)
            if not isinstance(d, dict) or d.get("@type") != "VideoObject":
                continue
            info = VideoInfo(
                platform=self.name,
                video_id=aweme_id,
                title=str(d.get("name") or f"抖音作品 {aweme_id}").strip(),
                source_url=src_url,
                description=str(d.get("description") or "").strip(),
                duration=_iso_duration(str(d.get("duration") or "")),
                published_at=str(d.get("uploadDate") or "")[:19].replace("T", " "),
            )
            thumbs = d.get("thumbnailUrl")
            if isinstance(thumbs, list) and thumbs:
                info.cover = thumbs[0]
            elif isinstance(thumbs, str):
                info.cover = thumbs
            m = re.search(r"-\s*([^\-]{1,24}?)于\d{8}发布在抖音", info.description)
            if m:
                info.author = m.group(1).strip()
            if info.title or info.description:
                return info
        return None

    # ------------------------------------------------------------ 历史: 内嵌数据
    def _build(self, item: dict, aweme_id: str, src_url: str) -> VideoInfo:
        author = item.get("author") or {}
        video = item.get("video") or {}
        avatar = ((author.get("avatar_thumb") or {}).get("url_list") or [""])[0]
        cover = ((video.get("cover") or video.get("origin_cover") or {}).get("url_list") or [""])[0]
        stats = item.get("statistics") or {}

        info = VideoInfo(
            platform=self.name,
            video_id=str(item.get("aweme_id") or aweme_id),
            title=(item.get("desc") or "").strip() or f"抖音作品 {aweme_id}",
            source_url=src_url,
            author=author.get("nickname", ""),
            author_id=str(author.get("unique_id") or author.get("sec_uid") or ""),
            avatar=avatar,
            cover=cover,
            duration=float(video.get("duration") or 0) / (1000.0 if (video.get("duration") or 0) > 10000 else 1.0),
            description=(item.get("desc") or "").strip(),
            published_at=_ts(item.get("create_time")),
        )
        info.stats = {
            "点赞": stats.get("digg_count", 0),
            "评论": stats.get("comment_count", 0),
            "收藏": stats.get("collect_count", 0),
            "分享": stats.get("share_count", 0),
        }
        for t in (item.get("text_extra") or []):
            tag = (t.get("hashtag_name") or "").strip()
            if tag:
                info.tags.append(tag)

        for img in (item.get("images") or []):
            urls = img.get("url_list") or []
            if urls:
                info.images.append(urls[-1])

        if not video.get("play_addr") and info.images:
            info.warnings.append("该作品是图文(非视频), 已在下方列出图片直链")
            return info

        headers = {"User-Agent": config.UA_DOUYIN, "Referer": "https://www.douyin.com/"}
        seen: set[str] = set()

        for br in (video.get("bit_rate") or []):
            for u in ((br.get("play_addr") or {}).get("url_list") or []):
                u = _normalize(u)
                if u in seen:
                    continue
                seen.add(u)
                gear = br.get("gear_name") or ""
                w, h = int(br.get("width") or 0), int(br.get("height") or 0)
                info.variants.append(
                    Variant(
                        id=f"br-{br.get('bit_rate') or len(seen)}",
                        label=f"{gear} · {w}×{h}" if w else (gear or "视频流"),
                        url=u,
                        headers=headers,
                        quality=_quality_label(h),
                        format=(br.get("format") or "mp4").lower(),
                        bandwidth=int(br.get("bit_rate") or 0),
                    )
                )

        for u in ((video.get("play_addr") or {}).get("url_list") or []):
            u = _normalize(u)
            if u in seen:
                continue
            seen.add(u)
            info.variants.append(
                Variant(
                    id="play",
                    label="默认播放地址（无水印）",
                    url=u,
                    headers=headers,
                    quality=_quality_label(int(video.get("height") or 0)),
                    format="mp4",
                )
            )

        music = item.get("music") or {}
        murl = ((music.get("play_url") or {}).get("url_list") or [""])[0]
        if murl:
            info.variants.append(
                Variant(
                    id="music",
                    label=f"仅音频 · {music.get('title', '原声')}",
                    url=murl,
                    headers=headers,
                    quality="audio",
                    format="mp3",
                    kind="audio",
                )
            )

        info.variants.sort(key=lambda v: (v.kind == "video", v.bandwidth), reverse=True)
        return info


# ---------------------------------------------------------------- helpers
_VIDEO_URL_RE = re.compile(
    r"https?://[A-Za-z0-9\-.]+(?:douyinvod|zjcdn|byteicdn|douyincdn|amemv|snssdk)\.com/[^\"'\s<>\\]+"
)
_IMAGE_URL_RE = re.compile(r"https?://[A-Za-z0-9\-.]+douyinpic\.com/[^\"'\s<>\\]+")
# 只把媒体域名的请求交给流选择器(netlog 里还有大量 JS/埋点请求)
_MEDIA_HOST_RE = re.compile(r"(?:douyinvod|zjcdn|byteicdn|douyincdn|amemv|snssdk)\.com", re.I)


def _unescape(u: str) -> str:
    """还原 HTML 实体与 JSON 转义: &amp; / \\u0026 / \\/"""
    return u.replace("&amp;", "&").replace("\\u0026", "&").replace("\\/", "/")


def _looks_video(u: str) -> bool:
    from urllib.parse import unquote

    low = unquote(u).lower()
    path = low.split("?")[0]
    if path.endswith(".mp4"):
        return True
    if "mime_type=" in low:
        # 明确带 mime 的: 只认 video_mp4, image_jpeg/audio 一律排除
        return "mime_type=video_mp4" in low
    return "/video/tos/" in low


def _stream_key(u: str) -> str:
    """同一路流会在多个 CDN 域名下出现, 用 tos 之后的部分做去重键。"""
    seg = u[u.find("/video/tos/"):] if "/video/tos/" in u else u
    return seg.split("?")[0]


def _stream_meta(u: str) -> dict:
    """拆出播放地址里的归属线索: __vid(作品 ID) / ft,l(播放会话) / br(码率)。"""
    from urllib.parse import parse_qs, urlparse

    q = parse_qs(urlparse(u).query)

    def one(k: str) -> str:
        v = q.get(k) or [""]
        return v[0]

    br = one("br") or one("bt")
    return {
        "url": u,
        "vid": one("__vid"),
        "ft": one("ft"),
        "l": one("l"),
        "br": int(br) if br.isdigit() else 0,
    }


def _select_streams(urls: list[str], aweme_id: str, limit: int = 3) -> tuple[list[tuple[str, int]], dict]:
    """从候选 URL 里挑出属于目标作品的视频流, 返回 ((url, 码率kbps), 诊断)。

    归属判断(按可靠度从高到低):
    1. `__vid` == aweme_id —— 铁证;
    2. 没有 `__vid`, 但与已确认的流共享 `ft`/`l` —— 同一次播放会话, 同一路片子;
    3. 一条 `__vid` 都没有时, 只有全部候选同属一个会话才敢全收(否则可能下错相邻视频)。

    这样既能拿到高码率的那条(它常常不带 `__vid`), 又不会误抓推荐位。
    """
    diag = {"urls": 0, "rejected_mime": 0, "rejected_vid": 0}
    metas: list[dict] = []
    seen: set[str] = set()
    for raw in urls:
        u = _unescape(raw or "")
        if not u or u in seen:
            continue
        seen.add(u)
        diag["urls"] += 1
        if not _looks_video(u):
            diag["rejected_mime"] += 1
            continue
        metas.append(_stream_meta(u))

    strong = [m for m in metas if m["vid"] == aweme_id]
    if strong:
        sessions = {m["ft"] for m in strong if m["ft"]} | {m["l"] for m in strong if m["l"]}
        keep = [
            m
            for m in metas
            if m["vid"] == aweme_id or (not m["vid"] and (m["ft"] in sessions or m["l"] in sessions))
        ]
    elif metas:
        sessions = {m["ft"] or m["l"] for m in metas if (m["ft"] or m["l"])}
        keep = metas if len(sessions) == 1 else []
    else:
        keep = []
    diag["rejected_vid"] = len(metas) - len(keep)

    # ① 同一路流的多 CDN 副本: 按路径去重, 留码率高的那条
    by_path: dict[str, dict] = {}
    for m in keep:
        k = _stream_key(m["url"])
        if k in by_path and by_path[k]["br"] >= m["br"]:
            continue
        by_path[k] = m

    # ② 不同码率是不同的片子(分辨率/清晰度), 按码率去重后从高到低排
    out: list[tuple[str, int]] = []
    used_br: set[int] = set()
    for m in sorted(by_path.values(), key=lambda x: x["br"], reverse=True):
        if m["br"] and m["br"] in used_br:
            continue
        if m["br"]:
            used_br.add(m["br"])
        out.append((m["url"], m["br"]))
        if len(out) >= limit:
            break
    return out, diag


async def _attach_sizes(variants: list[Variant], aweme_id: str = "") -> float:
    """探测每条流的文件大小, 并用 MP4 时长做"同一支片子"的最终校验。

    为什么需要时长校验: 抖音的信息流会预加载相邻作品, 那些流不带 `__vid`,
    只靠 `ft`/`l` 会话参数有时不够。取 256KB 文件头解析 `mvhd` 时长,
    与"带 `__vid` 的确认流"比对 —— 不同片子几乎不可能时长完全一致。

    返回(确认流的)时长, 顺带当作 info.duration。
    `size == -1` 表示确认不可用, 会被剔除。
    """
    import struct

    import httpx

    ref_dur = 0.0
    heads: dict[int, float] = {}  # id(variant) -> 时长
    async with httpx.AsyncClient(timeout=10, follow_redirects=True) as c:
        for v in variants:
            try:
                h = dict(v.headers)
                h["Range"] = "bytes=0-262143"
                r = await c.get(v.url, headers=h)
            except Exception:  # noqa: BLE001 - 探测失败不该影响解析结果
                continue
            if r.status_code >= 400:
                v.size = -1
                continue
            cr = r.headers.get("content-range", "")
            if "/" in cr:
                try:
                    v.size = int(cr.rsplit("/", 1)[1])
                except ValueError:
                    pass
            ct = (r.headers.get("content-type") or "").lower()
            if ct and "video" not in ct and "octet-stream" not in ct:
                v.size = -1
                continue
            dur = _mp4_duration(r.content)
            if dur:
                heads[id(v)] = dur
            if aweme_id and H.query_value(v.url, "__vid") == aweme_id and dur:
                ref_dur = dur

    # 有时长基准时, 丢弃"时长对不上"的流(那是相邻作品), 否则原样保留
    if ref_dur:
        variants[:] = [v for v in variants if v.size != -1 and abs(heads.get(id(v), ref_dur) - ref_dur) <= 1.0]
    else:
        variants[:] = [v for v in variants if v.size != -1]

    # 剔除后按码率从高到低重排, 文案与清晰度标签在这里统一生成(序号才是最终的)
    variants.sort(key=lambda v: v.bandwidth, reverse=True)
    for i, v in enumerate(variants):
        v.label = ("无水印 MP4 · 原画" if i == 0 else f"无水印 MP4 · 线路 {i + 1}") + (
            f" · {_fmt_size(v.size)}" if v.size else ""
        )
        v.quality = "原画" if i == 0 else ("高清" if v.bandwidth >= 1_500_000 else "标清")
    return ref_dur


def _mp4_duration(buf: bytes) -> float:
    """从 MP4 头部(含 moov/mvhd)读出时长(秒); 读不到返回 0。"""
    import struct

    i = buf.find(b"mvhd")
    if i < 0:
        return 0.0
    ver = buf[i + 4]
    try:
        if ver == 0:
            ts, dur = struct.unpack(">II", buf[i + 16 : i + 24])
        else:
            ts, dur = struct.unpack(">IQ", buf[i + 24 : i + 36])
    except struct.error:
        return 0.0
    return round(dur / ts, 2) if ts else 0.0


def _fmt_size(n: int) -> str:
    if n >= 1024 * 1024:
        return f"{n / 1024 / 1024:.1f}MB"
    if n >= 1024:
        return f"{n / 1024:.0f}KB"
    return f"{n}B"


def _find_item(payload: dict) -> dict | None:
    loader = (payload or {}).get("loaderData") or {}
    for _, page in loader.items():
        if not isinstance(page, dict):
            continue
        res = page.get("videoInfoRes") or page.get("noteInfoRes")
        if isinstance(res, dict):
            items = res.get("item_list") or res.get("items") or []
            if items:
                return items[0]
    return None


def _normalize(url: str) -> str:
    if not url:
        return ""
    if url.startswith("//"):
        url = "https:" + url
    return url.replace("/playwm/", "/play/").replace("playwm", "play")


def _quality_label(h: int) -> str:
    if h >= 2160:
        return "4K"
    if h >= 1080:
        return "1080P"
    if h >= 720:
        return "720P"
    if h >= 540:
        return "540P"
    if h > 0:
        return f"{h}P"
    return "未知"


_ISO = re.compile(r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:([\d.]+)S)?")


def _iso_duration(s: str) -> float:
    """PT0H0M16S -> 16.0"""
    m = _ISO.search(s or "")
    if not m:
        return 0.0
    d, h, mi, sec = (float(x) if x else 0.0 for x in m.groups())
    return d * 86400 + h * 3600 + mi * 60 + sec


def _ts(v) -> str:
    import datetime as _dt

    if not v:
        return ""
    try:
        return _dt.datetime.fromtimestamp(int(v)).strftime("%Y-%m-%d %H:%M")
    except (ValueError, OSError, OverflowError):
        return ""

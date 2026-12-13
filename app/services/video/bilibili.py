"""
B 站解析器 / bilibili parser.

接口(截至 2026-12 实测可用, 无需登录):
  GET https://api.bilibili.com/x/web-interface/view         -> 标题/封面/时长/分P
  GET https://api.bilibili.com/x/player/playurl             -> DASH 或 durl 直链
  GET https://api.bilibili.com/x/player/v2                  -> 字幕/看点(部分需登录)

【改版应急】若 B 站换签名, 优先看: 是否需要 wbi 签名 / 是否要在 params 里加
`platform=html5`。把所有请求集中在 _headers() 里, 方便统一加 Cookie。
媒体直链必须带 Referer, 否则 403 —— 由 store 在下载时补上。
"""

from __future__ import annotations

import re
from urllib.parse import urlparse

from app import config
from app.services.video import http as H
from app.services.video.base import ParseError, SubtitleCue, Variant, VideoInfo

API_VIEW = "https://api.bilibili.com/x/web-interface/view"
API_PLAYURL = "https://api.bilibili.com/x/player/playurl"
API_PLAYER = "https://api.bilibili.com/x/player/v2"

QUALITY = {
    127: ("8K", "8K 超高清"),
    126: ("HDR", "杜比视界"),
    125: ("HDR", "HDR 真彩"),
    120: ("4K", "4K 超清"),
    116: ("1080P60", "1080P 60帧"),
    112: ("1080P+", "1080P 高码率"),
    80: ("1080P", "1080P 高清"),
    74: ("720P60", "720P 60帧"),
    64: ("720P", "720P 高清"),
    32: ("480P", "480P 清晰"),
    16: ("360P", "360P 流畅"),
}

CODEC = {7: "H.264", 12: "H.265", 13: "AV1"}

_BV_RE = re.compile(r"(BV[0-9A-Za-z]{10})")
_AV_RE = re.compile(r"av(\d+)", re.I)
_P_RE = re.compile(r"[?&]p=(\d+)")


class BilibiliParser:
    name = "bilibili"
    display = "哔哩哔哩"

    def match(self, url: str) -> bool:
        host = (urlparse(url).netloc or "").lower()
        return any(h in host for h in ("bilibili.com", "b23.tv"))

    # ------------------------------------------------------------ headers
    def _headers(self, referer: str = "https://www.bilibili.com/") -> dict[str, str]:
        return {
            "User-Agent": config.UA_PC,
            "Referer": referer,
            "Origin": "https://www.bilibili.com",
        }

    # ------------------------------------------------------------ parse
    async def parse(self, url: str) -> VideoInfo:
        if H.is_short_link(url):
            url = H.expand_short_link(url, ua=config.UA_PC)

        bvid = ""
        aid = ""
        m = _BV_RE.search(url)
        if m:
            bvid = m.group(1)
        else:
            m2 = _AV_RE.search(url)
            if m2:
                aid = m2.group(1)
        if not bvid and not aid:
            raise ParseError(
                "没能从链接里识别到 BV 号",
                "请粘贴形如 https://www.bilibili.com/video/BVxxxxxxxxxx 的链接",
                "bad_url",
            )

        params = {"bvid": bvid} if bvid else {"aid": aid}
        cookie = config.load_cookie("bilibili")
        view = await H.get_json(API_VIEW, params=params, headers=self._headers(), cookie=cookie)
        if view.get("code") != 0:
            raise ParseError(
                f"B 站接口返回 {view.get('code')}: {view.get('message', '未知错误')}",
                "视频可能已删除/私密, 或需要在 data/cookies/bilibili.txt 配置 Cookie",
                "api_error",
            )
        data = view["data"]
        bvid = data.get("bvid", bvid)
        pages = data.get("pages") or []
        page_no = int(_P_RE.search(url).group(1)) if _P_RE.search(url) else 1
        page_no = max(1, min(page_no, len(pages) or 1))
        page = pages[page_no - 1] if pages else {}
        cid = page.get("cid") or data.get("cid")

        info = VideoInfo(
            platform=self.name,
            video_id=bvid or str(data.get("aid")),
            title=data.get("title", ""),
            source_url=f"https://www.bilibili.com/video/{bvid}" + (f"?p={page_no}" if page_no > 1 else ""),
            author=(data.get("owner") or {}).get("name", ""),
            author_id=str((data.get("owner") or {}).get("mid", "")),
            avatar=H.absolute((data.get("owner") or {}).get("face", ""), "https://www.bilibili.com"),
            cover=H.absolute(data.get("pic", ""), "https://www.bilibili.com"),
            duration=float(page.get("duration") or data.get("duration") or 0),
            description=data.get("desc", "") or "",
            published_at=_ts(data.get("pubdate")),
        )
        if len(pages) > 1:
            info.warnings.append(f"该视频共 {len(pages)} 个分P, 当前解析第 {page_no} P: {page.get('part', '')}")
            acc = 0.0
            chapters = []
            for p in pages:
                chapters.append({"time": _ts_short(acc), "name": f"P{p.get('page')} {p.get('part', '')}"})
                acc += float(p.get("duration") or 0)
            info.chapters = chapters
        if data.get("tname"):
            info.tags.append(data["tname"])
        for t in (data.get("tag") or []):
            if isinstance(t, dict) and t.get("tag_name"):
                info.tags.append(t["tag_name"])

        stat = data.get("stat") or {}
        info.stats = {
            "播放": stat.get("view", 0),
            "点赞": stat.get("like", 0),
            "弹幕": stat.get("danmaku", 0),
            "收藏": stat.get("favorite", 0),
            "投币": stat.get("coin", 0),
        }

        # ---------------- 直链 ----------------
        info.variants.extend(await self._play_variants(bvid, cid, cookie))
        if not info.variants:
            raise ParseError(
                "没有拿到可下载的直链",
                "该视频可能需要登录(大会员/付费/地区限制)。可尝试配置 Cookie 后重试",
                "no_stream",
            )

        # ---------------- 字幕/看点(失败不影响主流程) ----------------
        try:
            await self._subtitles(info, bvid, cid, cookie, page_no)
        except Exception:  # noqa: BLE001 - 字幕是增强项, 任何异常都降级
            info.warnings.append("字幕接口不可用, 总结将只依据标题与简介")
        return info

    # ------------------------------------------------------------ stream
    async def _play_variants(self, bvid: str, cid: int, cookie: str) -> list[Variant]:
        referer = f"https://www.bilibili.com/video/{bvid}"
        media_headers = {
            "User-Agent": config.UA_PC,
            "Referer": referer,
            "Origin": "https://www.bilibili.com",
        }
        variants: list[Variant] = []

        # 1) DASH: 最高画质(不含音轨, 合并需 ffmpeg)
        dash = await H.get_json(
            API_PLAYURL,
            params={"bvid": bvid, "cid": cid, "qn": 127, "fnval": 16, "fourk": 1},
            headers=self._headers(referer),
            cookie=cookie,
        )
        d = dash.get("data") or {}
        videos = ((d.get("dash") or {}).get("video")) or []
        for v in videos:
            qid = int(v.get("id") or 0)
            qcode, qlabel = QUALITY.get(qid, (str(qid), f"清晰度 {qid}"))
            codec = CODEC.get(int(v.get("codecid") or 0), "")
            variants.append(
                Variant(
                    id=f"dash-{qid}-{v.get('codecid')}",
                    label=f"{qlabel} · {codec or '未知编码'}（无音轨）",
                    url=H.absolute(v.get("baseUrl") or v.get("base_url") or "", "https://www.bilibili.com"),
                    headers=media_headers,
                    quality=qcode,
                    format="m4s",
                    codec=codec,
                    bandwidth=int(v.get("bandwidth") or 0),
                    has_audio=False,
                )
            )
        # 音频轨(若用户要"只要音频")
        audios = ((d.get("dash") or {}).get("audio")) or []
        if audios:
            best = max(audios, key=lambda a: int(a.get("bandwidth") or 0))
            variants.append(
                Variant(
                    id="audio-m4a",
                    label="仅音频（m4a）",
                    url=H.absolute(best.get("baseUrl") or best.get("base_url") or "", "https://www.bilibili.com"),
                    headers=media_headers,
                    quality="audio",
                    format="m4a",
                    codec="AAC",
                    bandwidth=int(best.get("bandwidth") or 0),
                    kind="audio",
                )
            )

        # 2) durl: 音视频一体的 mp4(默认下载项, 免 ffmpeg 即可用)
        prog = await H.get_json(
            API_PLAYURL,
            params={"bvid": bvid, "cid": cid, "qn": 80, "fnval": 1, "fourk": 1},
            headers=self._headers(referer),
            cookie=cookie,
        )
        pdata = prog.get("data") or {}
        p_q = QUALITY.get(int(pdata.get("quality") or 0), ("", ""))
        for i, item in enumerate(pdata.get("durl") or []):
            variants.append(
                Variant(
                    id=f"mp4-{i}",
                    label=f"MP4 音视频合一 · {p_q[1] or '原始画质'}（推荐）",
                    url=H.absolute(item.get("url", ""), "https://www.bilibili.com"),
                    headers=media_headers,
                    quality=p_q[0] or "MP4",
                    format="mp4",
                    has_audio=True,
                )
            )
        # 去重(同 URL)
        seen: set[str] = set()
        uniq: list[Variant] = []
        for v in variants:
            if not v.url or v.url in seen:
                continue
            seen.add(v.url)
            uniq.append(v)
        # 画质高的排前面, 但"音视频合一"优先展示
        uniq.sort(key=lambda v: (v.has_audio, _rank(v.quality), v.bandwidth), reverse=True)
        return uniq

    # ------------------------------------------------------------ subtitle
    async def _subtitles(self, info: VideoInfo, bvid: str, cid: int, cookie: str, page_no: int) -> None:
        referer = f"https://www.bilibili.com/video/{bvid}"
        j = await H.get_json(
            API_PLAYER,
            params={"bvid": bvid, "cid": cid},
            headers=self._headers(referer),
            cookie=cookie,
        )
        data = j.get("data") or {}

        # 看点(章节点)
        vps = data.get("view_points") or []
        if vps:
            info.chapters = info.chapters or [
                {"time": _ts_short(vp.get("from", 0)), "name": vp.get("content", "")} for vp in vps
            ]

        subs = ((data.get("subtitle") or {}).get("subtitles")) or []
        if not subs:
            return
        # 优先中文
        subs.sort(key=lambda s: (0 if str(s.get("lan", "")).startswith("zh") else 1))
        chosen = subs[0]
        sub_url = H.absolute(chosen.get("subtitle_url", ""), "https://www.bilibili.com")
        if not sub_url:
            return
        payload = await H.get_json(sub_url, headers={"User-Agent": config.UA_PC})
        body = payload.get("body") or []
        info.subtitles = [
            SubtitleCue(start=float(b.get("from", 0)), end=float(b.get("to", 0)), text=str(b.get("content", "")).strip())
            for b in body
            if str(b.get("content", "")).strip()
        ]
        info.subtitle_lang = str(chosen.get("lan_doc") or chosen.get("lan") or "")


def _rank(q: str) -> int:
    from app.services.video.base import _qrank

    return _qrank(q)


def _ts(v) -> str:
    import datetime as _dt

    if not v:
        return ""
    try:
        return _dt.datetime.fromtimestamp(int(v)).strftime("%Y-%m-%d %H:%M")
    except (ValueError, OSError, OverflowError):
        return ""


def _ts_short(seconds) -> str:
    s = int(seconds or 0)
    h, rem = divmod(s, 3600)
    m, sec = divmod(rem, 60)
    return f"{h}:{m:02d}:{sec:02d}" if h else f"{m:02d}:{sec:02d}"

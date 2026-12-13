"""
小红书解析器 / xiaohongshu parser.

【现实约束 - 务必读】
小红书是三个平台里反爬最严的: 未登录访问笔记页大概率返回"登录后查看"或空
__INITIAL_STATE__。因此本解析器的设计是:
  1) 先按游客态解析(能拿到就拿到, 部分公开笔记可以);
  2) 失败时抛出**可操作**的错误, 指向 data/cookies/xiaohongshu.txt;
  3) 仍然失败 -> 前端提供"手填直链"兜底入口(见 docs/video-parser.md)。

数据来源: 笔记页内嵌 window.__INITIAL_STATE__
  note.noteDetailMap[noteId].note
    .video.media.stream.h264[0].masterUrl     -> mp4 直链
    .video.video.consumer.originVideoKey      -> 拼 https://sns-video-bd.xhscdn.com/<key>
    .imageList[].urlDefault                   -> 图文笔记图片
"""

from __future__ import annotations

import re
from urllib.parse import urlparse

from app import config
from app.services.video import http as H
from app.services.video.base import ParseError, Variant, VideoInfo

_NOTE_RE = [
    r"/(?:explore|discovery/item|note)/([0-9a-fA-F]{16,32})",
    r"[?&]noteId=([0-9a-fA-F]{16,32})",
]

CDN_BASE = "https://sns-video-bd.xhscdn.com/"


class XiaohongshuParser:
    name = "xiaohongshu"
    display = "小红书"

    def match(self, url: str) -> bool:
        host = (urlparse(url).netloc or "").lower()
        return any(h in host for h in ("xiaohongshu.com", "xhslink.com"))

    async def parse(self, url: str) -> VideoInfo:
        if H.is_short_link(url):
            url = H.expand_short_link(url, ua=config.UA_PC)

        note_id = ""
        for pat in _NOTE_RE:
            m = re.search(pat, url)
            if m:
                note_id = m.group(1)
                break
        if not note_id:
            raise ParseError(
                "没能识别到笔记 ID",
                "请粘贴小红书「分享」出的完整链接(带 xsec_token 的那种最稳)",
                "bad_url",
            )

        cookie = config.load_cookie("xiaohongshu")
        headers = {
            "User-Agent": config.UA_PC,
            "Referer": "https://www.xiaohongshu.com/",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9",
        }
        # 关键: 保留原 URL 上的 xsec_token/xsec_source 参数, 少了它必被拦
        _, html = await H.get_text(url, headers=headers, cookie=cookie)

        state = H.extract_json_after(html, "__INITIAL_STATE__")
        note = _pick_note(state, note_id)
        if not note:
            raise ParseError(
                "笔记数据为空, 被登录墙拦截了",
                "把浏览器里已登录小红书的 Cookie 整串写入 data/cookies/xiaohongshu.txt "
                "后重试; 或用「手填直链」模式(附操作步骤于 docs/video-parser.md)",
                "login_required",
            )

        return self._build(note, note_id, url)

    # ------------------------------------------------------------ build
    def _build(self, note: dict, note_id: str, src_url: str) -> VideoInfo:
        user = note.get("user") or {}
        interact = note.get("interactInfo") or {}
        info = VideoInfo(
            platform=self.name,
            video_id=note_id,
            title=(note.get("title") or "").strip() or (note.get("desc") or "").strip()[:40] or f"小红书笔记 {note_id}",
            source_url=src_url,
            author=user.get("nickname", "") or user.get("nickName", ""),
            author_id=str(user.get("userId", "")),
            avatar=user.get("avatar", "") or user.get("image", ""),
            cover=_first_img(note),
            description=(note.get("desc") or "").strip(),
            published_at=_ts(note.get("time")),
        )
        info.stats = {
            "点赞": interact.get("likedCount", ""),
            "收藏": interact.get("collectedCount", ""),
            "评论": interact.get("commentCount", ""),
            "分享": interact.get("shareCount", ""),
        }
        for t in (note.get("tagList") or []):
            if t.get("name"):
                info.tags.append(t["name"])

        headers = {"User-Agent": config.UA_PC, "Referer": "https://www.xiaohongshu.com/"}

        video = note.get("video") or {}
        media = (video.get("media") or {})
        stream = (media.get("stream") or {})
        duration = float((media.get("video") or {}).get("duration") or video.get("duration") or 0)
        info.duration = duration / 1000.0 if duration > 10000 else duration

        seen: set[str] = set()
        for codec_key, codec_name in (("h264", "H.264"), ("h265", "H.265"), ("av1", "AV1"), ("h266", "H.266")):
            for idx, s in enumerate(stream.get(codec_key) or []):
                url = s.get("masterUrl") or s.get("master_url") or ""
                if not url or url in seen:
                    continue
                seen.add(url)
                w, h = int(s.get("width") or 0), int(s.get("height") or 0)
                info.variants.append(
                    Variant(
                        id=f"{codec_key}-{idx}",
                        label=f"{w}×{h} · {codec_name}" if w else f"视频流 {idx} · {codec_name}",
                        url=url,
                        headers=headers,
                        quality=_q(h),
                        format="mp4",
                        codec=codec_name,
                        size=int(s.get("size") or 0) or None,
                    )
                )

        # originVideoKey 兜底(经常是唯一的无水印源)
        key = ((media.get("video") or {}).get("consumer") or {}).get("originVideoKey") or video.get("consumer", {}).get("originVideoKey", "")
        if key:
            u = key if key.startswith("http") else CDN_BASE + key.lstrip("/")
            if u not in seen:
                seen.add(u)
                info.variants.append(
                    Variant(
                        id="origin",
                        label="原始视频源（originVideoKey）",
                        url=u,
                        headers=headers,
                        quality="原画",
                        format="mp4",
                    )
                )

        # 图文笔记
        for img in (note.get("imageList") or []):
            u = img.get("urlDefault") or img.get("urlPre") or ""
            if u:
                info.images.append(u)

        if not info.variants and info.images:
            info.warnings.append("该笔记是图文, 已列出图片直链; 无视频可下")
        if not info.variants and not info.images:
            raise ParseError("笔记里既没有视频也没有图片", "可能已被删除或仅粉丝可见", "empty_note")
        return info


def _pick_note(state: dict | None, note_id: str) -> dict | None:
    if not state:
        return None
    note_root = state.get("note") or {}
    detail_map = note_root.get("noteDetailMap") or {}
    # 正常情况下 key 就是 note_id; 也兼容 key 前缀不同的情况
    entry = detail_map.get(note_id)
    if not entry:
        for k, v in detail_map.items():
            if note_id and note_id in str(k):
                entry = v
                break
    if not entry:
        # 取第一个非空
        for v in detail_map.values():
            if isinstance(v, dict) and v.get("note"):
                entry = v
                break
    if not isinstance(entry, dict):
        return None
    note = entry.get("note")
    if isinstance(note, dict) and note.get("noteId"):
        return note
    return None


def _first_img(note: dict) -> str:
    imgs = note.get("imageList") or []
    if imgs:
        return imgs[0].get("urlDefault") or imgs[0].get("urlPre") or ""
    return ((note.get("video") or {}).get("image") or {}).get("thumbnailFileid", "") or ""


def _q(h: int) -> str:
    if h >= 2160:
        return "4K"
    if h >= 1080:
        return "1080P"
    if h >= 720:
        return "720P"
    return f"{h}P" if h else "未知"


def _ts(v) -> str:
    import datetime as _dt

    if not v:
        return ""
    try:
        n = int(v)
        if n > 1e12:  # 毫秒
            n //= 1000
        return _dt.datetime.fromtimestamp(n).strftime("%Y-%m-%d %H:%M")
    except (ValueError, OSError, OverflowError):
        return ""

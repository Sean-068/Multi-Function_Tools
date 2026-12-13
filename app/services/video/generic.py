"""
通用兜底解析器 / generic fallback.

适用: 直接给 .mp4 直链, 或页面里有 og:video / <video src> 的站点。
不追求覆盖面, 只在没有专用 parser 时给出"能下就下"的结果。
"""

from __future__ import annotations

import re
from urllib.parse import urlparse

from app import config
from app.services.video import http as H
from app.services.video.base import ParseError, Variant, VideoInfo

_VIDEO_EXT = (".mp4", ".m4v", ".mov", ".webm", ".flv", ".mkv")


class GenericParser:
    name = "generic"
    display = "通用"

    def match(self, url: str) -> bool:
        return url.startswith(("http://", "https://"))

    async def parse(self, url: str) -> VideoInfo:
        path = urlparse(url).path.lower()
        headers = {"User-Agent": config.UA_PC, "Referer": url}

        if path.endswith(_VIDEO_EXT):
            return VideoInfo(
                platform=self.name,
                video_id=_slug(url),
                title=path.rsplit("/", 1)[-1] or "直接媒体链接",
                source_url=url,
                variants=[
                    Variant(id="direct", label="直接链接", url=url, headers=headers, quality="原始", format=path.rsplit(".", 1)[-1])
                ],
            )

        _, html = await H.get_text(url)
        cands: list[str] = []
        for pat in (
            r'<meta[^>]+property=["\']og:video(?::url)?["\'][^>]+content=["\']([^"\']+)',
            r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+property=["\']og:video',
            r'<video[^>]+src=["\']([^"\']+)',
            r'"playUrl"\s*:\s*"([^"]+)"',
            r'"video_url"\s*:\s*"([^"]+)"',
        ):
            for m in re.finditer(pat, html, re.I):
                cands.append(H.absolute(m.group(1), url))

        seen, variants = set(), []
        for c in cands:
            if c in seen or c.startswith("data:"):
                continue
            seen.add(c)
            variants.append(Variant(id=f"v{len(variants)}", label="页面内媒体", url=c, headers=headers))
        if not variants:
            raise ParseError(
                "该站点暂不支持",
                "目前原生支持 B 站/抖音/小红书, 其它站点可把 .mp4 直链直接粘进来",
                "unsupported_site",
            )

        title = H.first_match([r"<title>([^<]{1,120})</title>"], html, "未命名视频")
        return VideoInfo(platform=self.name, video_id=_slug(url), title=title, source_url=url, variants=variants)


def _slug(url: str) -> str:
    return urlparse(url).path.strip("/").replace("/", "-")[-40:] or "media"

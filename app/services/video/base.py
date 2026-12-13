"""
视频解析统一数据模型 / normalized video model.

【交接重点】
站点的 HTML/接口随时会变, 但**下层的 API 契约保持稳定**:
任何 parser 只负责把站点数据翻译成 VideoInfo, 上层(下载代理/总结/前端)不感知平台。
新增平台 = 新建一个 parser 文件 + 在 registry 注册, 不用改其它代码。
"""

from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Any


class ParseError(Exception):
    """可预期的解析失败(带用户可读中文原因 + 建议动作)。"""

    def __init__(self, message: str, hint: str = "", code: str = "parse_failed"):
        super().__init__(message)
        self.message = message
        self.hint = hint
        self.code = code

    def to_dict(self) -> dict:
        return {"code": self.code, "message": self.message, "hint": self.hint}


@dataclass
class Variant:
    """一条可下载的媒体流。

    url 是平台直链, **绝不下发给前端**(有签名/防盗链), 前端只拿 token。
    由 store.MediaStore 负责把 token 映射回 (url, headers)。
    """

    id: str
    label: str
    url: str
    headers: dict[str, str] = field(default_factory=dict)
    quality: str = ""
    format: str = "mp4"
    codec: str = ""
    bandwidth: int = 0
    size: int | None = None
    has_audio: bool = True
    kind: str = "video"  # video | audio | image


@dataclass
class SubtitleCue:
    start: float
    end: float
    text: str


@dataclass
class VideoInfo:
    platform: str
    video_id: str
    title: str
    source_url: str
    author: str = ""
    author_id: str = ""
    avatar: str = ""
    cover: str = ""
    duration: float = 0.0  # 秒
    description: str = ""
    tags: list[str] = field(default_factory=list)
    stats: dict[str, Any] = field(default_factory=dict)
    variants: list[Variant] = field(default_factory=list)
    images: list[str] = field(default_factory=list)
    subtitles: list[SubtitleCue] = field(default_factory=list)
    subtitle_lang: str = ""
    chapters: list[dict] = field(default_factory=list)
    published_at: str = ""
    warnings: list[str] = field(default_factory=list)

    def best_variant(self) -> Variant | None:
        vids = [v for v in self.variants if v.kind == "video"]
        if not vids:
            return None
        # 优先: 带音轨(可直接看) > 有分辨率的 > 带宽高的
        return sorted(
            vids,
            key=lambda v: (v.has_audio, _qrank(v.quality), v.bandwidth),
            reverse=True,
        )[0]

    def plain_text(self) -> str:
        """给总结模块用的纯文本(标题+简介+字幕)。"""
        parts = [f"标题: {self.title}", f"作者: {self.author}"]
        if self.description:
            parts.append(f"简介: {self.description}")
        if self.subtitles:
            parts.append("字幕全文:\n" + " ".join(c.text for c in self.subtitles))
        if self.chapters:
            parts.append(
                "章节:\n"
                + "\n".join(f"- {c.get('time')} {c.get('name')}" for c in self.chapters)
            )
        return "\n".join(p for p in parts if p)

    def public_dict(self) -> dict:
        d = asdict(self)
        d.pop("variants", None)
        d.pop("subtitles", None)
        d["has_subtitles"] = bool(self.subtitles)
        d["subtitle_count"] = len(self.subtitles)
        return d


_QUALITY_RANK = {
    "8K": 90,
    "HDR": 85,
    "4K": 80,
    "2K": 78,
    "1080P60": 72,
    "1080P+": 70,
    "1080P": 68,
    "720P60": 62,
    "720P": 60,
    "540P": 50,
    "480P": 40,
    "360P": 30,
    "标清": 25,
}


def _qrank(q: str) -> int:
    return _QUALITY_RANK.get((q or "").upper(), 0)

"""
解析器注册表 / parser registry.

新增平台只需:
  1) 写一个 PParser 类(实现 match/parse);
  2) 在本文件 PARSERS 里加一行。
顺序即优先级: 专用解析器在前, GenericParser 永远最后。
"""

from __future__ import annotations

import re

from app.services.video.base import ParseError, VideoInfo
from app.services.video.bilibili import BilibiliParser
from app.services.video.douyin import DouyinParser
from app.services.video.generic import GenericParser
from app.services.video.xiaohongshu import XiaohongshuParser

PARSERS = [
    BilibiliParser(),
    DouyinParser(),
    XiaohongshuParser(),
    GenericParser(),  # 必须最后
]

_SUPPORTED = [p for p in PARSERS if p.name != "generic"]

_URL_RE = re.compile(r"https?://[^\s\u4e00-\u9fff\"'<>]+")


def pick_parser(url: str):
    for p in PARSERS:
        try:
            if p.match(url):
                return p
        except Exception:  # noqa: BLE001 - 单个 parser 的 match 不该拖垮全部
            continue
    return None


def extract_url(text: str) -> str:
    """从"分享文案 + 链接"的整段文本里取出第一个 URL。

    抖音/小红书的分享文本形如:
      "3.14 复制打开抖音... https://v.douyin.com/xxxxx/"
    """
    m = _URL_RE.search((text or "").strip())
    return m.group(0).rstrip(".,;)") if m else ""


async def parse_url(raw_text: str) -> tuple[str, VideoInfo]:
    url = extract_url(raw_text) or (raw_text or "").strip()
    if not url.startswith(("http://", "https://")):
        raise ParseError(
            "没找到有效链接",
            "把视频页面地址或 App 分享出来的整段文字粘进来即可, 会自动提取链接",
            "no_url",
        )
    parser = pick_parser(url)
    if parser is None:
        raise ParseError("暂不支持该站点", "支持: B 站 / 抖音 / 小红书 / 直链 mp4", "unsupported_site")
    info = await parser.parse(url)
    return url, info


def supported_platforms() -> list[dict]:
    return [{"name": p.name, "display": p.display} for p in _SUPPORTED]

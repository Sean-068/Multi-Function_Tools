"""
媒体直链令牌化存储 / media token store.

为什么要它:
1. **安全**: 平台直链带签名, 直接给前端等于把后端当开放代理(SSRF 风险)。
   这里只允许"解析器产出过的 URL"被代理, 前端拿到的是随机 token。
2. **可用性**: 直链必须带 Referer/UA 才能下载(否则 403), 浏览器直接访问取不到。
3. **省事**: 前端不需要知道任何防盗链细节。

生命周期: 内存字典 + TTL(默认 6h)。进程重启即清空 —— 这是**有意的**,
不落盘可以避免签名泄漏。要持久化请改这里并注意清理策略。
"""

from __future__ import annotations

import re
import secrets
import threading
import time
from dataclasses import dataclass, field
from urllib.parse import unquote

from app import config

_ILLEGAL = re.compile(r'[\\/:*?"<>|\r\n\t]+')


def safe_filename(name: str, fallback: str = "video") -> str:
    name = _ILLEGAL.sub("_", (name or "").strip()).strip(". ")
    name = re.sub(r"\s+", " ", name)
    return (name[:120] or fallback)


@dataclass
class MediaEntry:
    url: str
    headers: dict[str, str] = field(default_factory=dict)
    filename: str = "video.mp4"
    content_type: str = ""
    size: int | None = None
    created: float = field(default_factory=time.time)
    hits: int = 0


class MediaStore:
    def __init__(self, ttl: int | None = None):
        self._data: dict[str, MediaEntry] = {}
        self._lock = threading.Lock()
        self.ttl = ttl or config.MEDIA_TOKEN_TTL

    def register(self, url: str, headers: dict[str, str] | None = None, filename: str = "video.mp4") -> str:
        token = secrets.token_urlsafe(12)
        with self._lock:
            self._data[token] = MediaEntry(
                url=url,
                headers=dict(headers or {}),
                filename=safe_filename(filename),
            )
        return token

    def get(self, token: str) -> MediaEntry | None:
        with self._lock:
            e = self._data.get(token)
            if not e:
                return None
            if time.time() - e.created > self.ttl:
                self._data.pop(token, None)
                return None
            e.hits += 1
            return e

    def cleanup(self) -> int:
        now = time.time()
        with self._lock:
            dead = [k for k, v in self._data.items() if now - v.created > self.ttl]
            for k in dead:
                self._data.pop(k, None)
        return len(dead)

    def __len__(self) -> int:
        return len(self._data)


store = MediaStore()


def guess_filename(title: str, ext: str = "mp4") -> str:
    base = safe_filename(title or "video")
    ext = (ext or "mp4").lstrip(".")
    return f"{base}.{ext}" if not base.lower().endswith("." + ext) else base


def decode_filename(raw: str | None, default: str) -> str:
    if not raw:
        return default
    return safe_filename(unquote(raw), default)

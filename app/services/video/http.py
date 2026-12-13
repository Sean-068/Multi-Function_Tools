"""
HTTP 小工具 / shared http helpers.

统一处理: UA、Cookie、重定向展开(短链)、错误翻译。
站点改版时 90% 的问题出在 UA/Cookie/Referer 上, 所以这里集中管理。
"""

from __future__ import annotations

import re
from urllib.parse import urljoin, urlparse, parse_qs

import httpx

from app import config
from app.services.video.base import ParseError

_SHORT_HOSTS = {
    "b23.tv": "bilibili",
    "v.douyin.com": "douyin",
    "xhslink.com": "xiaohongshu",
    "www.xhslink.com": "xiaohongshu",
}


def is_short_link(url: str) -> bool:
    host = (urlparse(url).netloc or "").lower()
    return host in _SHORT_HOSTS or host.endswith(".xhslink.com")


def client(follow_redirects: bool = True) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        follow_redirects=follow_redirects,
        timeout=config.HTTP_TIMEOUT,
        max_redirects=config.HTTP_MAX_REDIRECTS,
        headers={"User-Agent": config.UA_PC, "Accept-Language": "zh-CN,zh;q=0.9"},
        trust_env=True,  # 走系统代理, 国内网络环境常见
    )


def expand_short_link(url: str, ua: str | None = None) -> str:
    """展开 b23.tv / v.douyin.com / xhslink.com 短链。

    用 HEAD 优先(省流量), 部分站点不支持 HEAD 时退回 GET。
    """
    headers = {"User-Agent": ua or config.UA_PC}
    try:
        with httpx.Client(
            follow_redirects=True,
            timeout=config.HTTP_TIMEOUT,
            headers=headers,
            trust_env=True,
        ) as c:
            try:
                r = c.head(url)
                final = str(r.url)
            except httpx.HTTPError:
                r = c.get(url)
                final = str(r.url)
        return final
    except httpx.TimeoutException as exc:
        raise ParseError("短链展开超时", "请检查网络/代理后重试", "timeout") from exc
    except httpx.HTTPError as exc:
        raise ParseError(
            f"短链展开失败: {type(exc).__name__}", "可直接粘贴完整的视频页链接", "shortlink_failed"
        ) from exc


async def get_text(
    url: str,
    *,
    headers: dict[str, str] | None = None,
    cookie: str = "",
    ua: str | None = None,
    accept: str = "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
) -> tuple[str, str]:
    """GET 一个页面, 返回 (最终URL, HTML文本)。"""
    h = {"User-Agent": ua or config.UA_PC, "Accept": accept}
    if headers:
        h.update(headers)
    if cookie:
        h["Cookie"] = cookie
    try:
        async with client() as c:
            r = await c.get(url, headers=h)
            r.raise_for_status()
            return str(r.url), r.text
    except httpx.HTTPStatusError as exc:
        raise ParseError(
            f"目标站返回 {exc.response.status_code}",
            "可能是风控拦截, 尝试在 data/cookies/ 下配置 Cookie",
            "http_status",
        ) from exc
    except httpx.TimeoutException as exc:
        raise ParseError("请求目标站超时", "检查网络或代理", "timeout") from exc
    except httpx.HTTPError as exc:
        raise ParseError(f"网络错误: {type(exc).__name__}", "检查网络或代理", "network") from exc


async def get_json(
    url: str,
    *,
    params: dict | None = None,
    headers: dict[str, str] | None = None,
    cookie: str = "",
) -> dict:
    h = {"User-Agent": config.UA_PC, "Accept": "application/json, text/plain, */*"}
    if headers:
        h.update(headers)
    if cookie:
        h["Cookie"] = cookie
    try:
        async with client() as c:
            r = await c.get(url, params=params, headers=h)
            r.raise_for_status()
            return r.json()
    except httpx.HTTPStatusError as exc:
        raise ParseError(
            f"接口返回 {exc.response.status_code}", "参考 docs/video-parser.md 的排查表", "http_status"
        ) from exc
    except ValueError as exc:
        raise ParseError("接口返回了非 JSON 内容", "通常是被风控页拦截, 尝试配置 Cookie", "bad_json") from exc
    except httpx.TimeoutException as exc:
        raise ParseError("接口请求超时", "检查网络或代理", "timeout") from exc
    except httpx.HTTPError as exc:
        raise ParseError(f"网络错误: {type(exc).__name__}", "检查网络或代理", "network") from exc


def extract_json_after(html: str, marker: str) -> dict | None:
    """从 HTML 里抠出 `marker = {...}` 形式的 JSON(括号配平, 比正则可靠)。

    抖音的 window._ROUTER_DATA、小红书的 window.__INITIAL_STATE__ 都用它。
    """
    idx = html.find(marker)
    if idx < 0:
        return None
    start = html.find("{", idx)
    if start < 0:
        return None

    depth = 0
    in_str = False
    esc = False
    quote = ""
    for i in range(start, len(html)):
        ch = html[i]
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == quote:
                in_str = False
            continue
        if ch in "\"'":
            in_str = True
            quote = ch
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                raw = html[start : i + 1]
                # 小红书会输出 JS 的 undefined, 必须替换后才能 json.loads
                raw = re.sub(r"(?<=[:,\[])\s*undefined\s*(?=[,}\]])", "null", raw)
                # 有些页面序列化会留尾逗号, 一并容错
                raw = re.sub(r",\s*([}\]])", r"\1", raw)
                import json

                try:
                    return json.loads(raw)
                except json.JSONDecodeError:
                    return None
    return None


def first_match(patterns: list[str], text: str, default: str = "") -> str:
    for p in patterns:
        m = re.search(p, text, re.S | re.I)
        if m:
            return m.group(1).strip()
    return default


def absolute(url: str, base: str) -> str:
    if not url:
        return ""
    if url.startswith("//"):
        return "https:" + url
    return urljoin(base, url)


def query_value(url: str, key: str) -> str:
    vals = parse_qs(urlparse(url).query).get(key)
    return vals[0] if vals else ""

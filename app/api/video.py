"""
视频解析 API / video endpoints.

契约:
  POST /api/video/parse       {url}                 -> 元数据 + 可选直链(令牌化)
  GET  /api/video/stream/{t}                        -> 内联播放(支持 Range)
  GET  /api/video/download/{t}                      -> 附件下载
  POST /api/video/summarize   {url, style}          -> 摘要
  GET  /api/video/platforms                          -> 支持的平台
"""

from __future__ import annotations

import time
from typing import Any

import httpx
from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.services.summary import summarize as do_summarize
from app.services.video import registry
from app.services.video.base import ParseError
from app.services.video.store import decode_filename, guess_filename, store

router = APIRouter(prefix="/api/video", tags=["video"])

# 解析结果短缓存: 让"解析"与"总结"两次点击不必重复打平台接口
_CACHE: dict[str, tuple[float, Any]] = {}
_CACHE_TTL = 300


class ParseRequest(BaseModel):
    url: str = Field(..., description="视频链接, 或 App 分享出来的整段文字")


class SummarizeRequest(BaseModel):
    url: str
    style: str = "brief"


@router.get("/platforms")
async def platforms() -> dict:
    return {"ok": True, "data": registry.supported_platforms()}


@router.post("/parse")
async def parse(req: ParseRequest) -> dict:
    # 命中缓存: 抖音要靠浏览器渲染(约 10s), 同一链接重复解析不该反复付这个成本。
    # 只缓存"拿到直链"的结果 —— 失败/半成功每次都要重新试。
    cached = _CACHE.get(req.url.strip())
    if cached and time.time() - cached[0] < _CACHE_TTL and getattr(cached[1], "variants", None):
        url, info = req.url.strip(), cached[1]
    else:
        url, info = await registry.parse_url(req.url)

    variants: list[dict] = []
    for v in info.variants:
        if not v.url:
            continue
        token = store.register(v.url, v.headers, guess_filename(info.title, v.format))
        variants.append(
            {
                "id": v.id,
                "label": v.label,
                "quality": v.quality,
                "format": v.format,
                "codec": v.codec,
                "bandwidth": v.bandwidth,
                "size": v.size,
                "has_audio": v.has_audio,
                "kind": v.kind,
                "stream_url": f"/api/video/stream/{token}",
                "download_url": f"/api/video/download/{token}",
            }
        )

    cover_url = ""
    if info.cover:
        ctok = store.register(info.cover, {"User-Agent": "", "Referer": info.source_url}, "cover.jpg")
        cover_url = f"/api/video/stream/{ctok}"

    images = []
    for i, img in enumerate(info.images[:24]):
        itok = store.register(img, {"Referer": info.source_url}, f"image-{i+1}.jpg")
        images.append(f"/api/video/stream/{itok}")

    payload = info.public_dict()
    payload.update(
        {
            "variants": variants,
            "cover_url": cover_url,
            "image_urls": images,
            "best": next((v["id"] for v in variants if v["id"] == (info.best_variant().id if info.best_variant() else "")), ""),
            "chapters": info.chapters,
            "source_url": info.source_url,
            "resolved_url": url,
        }
    )
    _CACHE[url] = (time.time(), info)
    _CACHE[req.url.strip()] = (time.time(), info)  # 也按用户原始输入缓存(可能是短链)
    return {"ok": True, "data": payload}


@router.post("/summarize")
async def summarize(req: SummarizeRequest) -> dict:
    cached = _CACHE.get(req.url)
    if cached and time.time() - cached[0] < _CACHE_TTL:
        info = cached[1]
    else:
        url, info = await registry.parse_url(req.url)
        _CACHE[url] = (time.time(), info)
    data = await do_summarize(info, style=req.style)
    data["title"] = info.title
    data["platform"] = info.platform
    return {"ok": True, "data": data}


# ---------------------------------------------------------------- proxy
def _upstream_headers(entry, request: Request) -> dict[str, str]:
    h = {k: v for k, v in entry.headers.items() if v}
    rng = request.headers.get("range")
    if rng:
        h["Range"] = rng
    return h


async def _proxy(request: Request, token: str, as_attachment: bool):
    entry = store.get(token)
    if not entry:
        raise ParseError(
            "链接已失效",
            "平台直链有时效(约 6 小时), 请重新解析一次",
            "token_expired",
        )

    client = httpx.AsyncClient(
        timeout=httpx.Timeout(connect=15, read=None, write=None, pool=None),
        follow_redirects=True,
        trust_env=True,
    )
    try:
        upstream = await client.send(
            client.build_request("GET", entry.url, headers=_upstream_headers(entry, request)),
            stream=True,
        )
    except httpx.HTTPError as exc:
        await client.aclose()
        raise ParseError(f"上游拉流失败: {type(exc).__name__}", "直链可能已过期, 重新解析", "upstream") from exc

    if upstream.status_code >= 400:
        await upstream.aclose()
        await client.aclose()
        raise ParseError(
            f"上游返回 {upstream.status_code}",
            "通常说明直链过期或需要重新获取 Cookie",
            "upstream_status",
        )

    filename = decode_filename(request.query_params.get("filename"), entry.filename)
    headers = {
        "Accept-Ranges": upstream.headers.get("accept-ranges", "bytes"),
        "Cache-Control": "private, max-age=600",
    }
    for k in ("content-length", "content-range", "content-type"):
        if k in upstream.headers:
            headers[k.title()] = upstream.headers[k]
    if as_attachment:
        from urllib.parse import quote

        headers["Content-Disposition"] = f"attachment; filename*=UTF-8''{quote(filename)}"
    else:
        headers["Content-Disposition"] = "inline"

    async def body():
        try:
            async for chunk in upstream.aiter_bytes(64 * 1024):
                yield chunk
        finally:
            await upstream.aclose()
            await client.aclose()

    return StreamingResponse(
        body(),
        status_code=upstream.status_code,
        headers=headers,
        media_type=upstream.headers.get("content-type"),
    )


@router.get("/stream/{token}")
async def stream(token: str, request: Request):
    return await _proxy(request, token, as_attachment=False)


@router.get("/download/{token}")
async def download(token: str, request: Request):
    return await _proxy(request, token, as_attachment=True)

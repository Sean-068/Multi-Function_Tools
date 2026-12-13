"""
FastAPI 入口 / application entry.

启动: python run.py   (默认 http://127.0.0.1:8766)
文档: http://127.0.0.1:8766/api/docs

设计约束(交接必读):
- 单进程、无数据库、无前端构建链。所有状态都在内存或 data/ 目录里。
  这样做的目的: 交接时任何人 clone 下来 `python run.py` 就能跑, 不用配环境。
- 前端是原生 HTML/JS(无 npm), 静态文件在 app/web/。
"""

from __future__ import annotations

import traceback

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app import config
from app.api import footprint as footprint_api
from app.api import rk as rk_api
from app.api import video as video_api
from app.services.video.base import ParseError
from app.services.video.store import store

app = FastAPI(
    title="多功能工具箱 / Toolbox",
    version="1.0.0",
    description="视频解析下载 + 电路元器件封装生成。",
    docs_url="/api/docs",
    redoc_url=None,
)

app.include_router(video_api.router)
app.include_router(footprint_api.router)
app.include_router(rk_api.router)

app.mount("/static", StaticFiles(directory=str(config.WEB_DIR)), name="static")


@app.get("/", include_in_schema=False)
async def index():
    return FileResponse(config.WEB_DIR / "index.html")


@app.get("/favicon.ico", include_in_schema=False)
async def favicon():
    p = config.WEB_DIR / "favicon.svg"
    if p.exists():
        return FileResponse(p, media_type="image/svg+xml")
    return JSONResponse({}, status_code=204)


@app.get("/api/health")
async def health() -> dict:
    store.cleanup()
    return {"ok": True, "data": {**config.runtime_report(), "media_tokens": len(store)}}


# ---------------------------------------------------------------- errors
@app.exception_handler(ParseError)
async def parse_error_handler(request: Request, exc: ParseError):
    return JSONResponse(
        {"ok": False, "error": {"code": exc.code, "message": exc.message, "hint": exc.hint}},
        status_code=400,
    )


@app.exception_handler(Exception)
async def unhandled(request: Request, exc: Exception):
    # 前端需要可读的错误, 同时保留服务端栈便于排查
    traceback.print_exc()
    return JSONResponse(
        {"ok": False, "error": {"code": "internal", "message": f"{type(exc).__name__}: {exc}", "hint": "详情见服务端控制台"}},
        status_code=500,
    )

"""
全局配置 / Global configuration.

设计原则（交接要点）:
- 所有可变配置集中在本文件 + 环境变量, 不散落在业务代码里。
- 无 PyPI 依赖新增: 只用已安装的 fastapi / uvicorn / pymupdf / httpx。
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

# ---------------------------------------------------------------- 路径
BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.getenv("TOOLBOX_DATA_DIR") or (BASE_DIR / "data"))
UPLOAD_DIR = DATA_DIR / "uploads"
EXPORT_DIR = DATA_DIR / "exports"
DOWNLOAD_DIR = DATA_DIR / "downloads"
COOKIE_DIR = DATA_DIR / "cookies"
WEB_DIR = BASE_DIR / "app" / "web"

for _d in (DATA_DIR, UPLOAD_DIR, EXPORT_DIR, DOWNLOAD_DIR, COOKIE_DIR):
    _d.mkdir(parents=True, exist_ok=True)

# ---------------------------------------------------------------- HTTP
# 各平台对 UA 极度敏感, 这里集中定义便于站点改版时统一调整。
UA_PC = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
UA_IPHONE = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 "
    "(KHTML, like Gecko) Version/17.5 Mobile/15E148 Safari/604.1"
)
UA_DOUYIN = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 "
    "(KHTML, like Gecko) Version/17.5 Mobile/15E148 Safari/604.1"
)

HTTP_TIMEOUT = float(os.getenv("TOOLBOX_HTTP_TIMEOUT", "20"))
HTTP_MAX_REDIRECTS = 8

# ---------------------------------------------------------------- 任务/缓存
# 解析结果的临时直链缓存有效期(秒): 平台直链本身带签名会过期, 给 6 小时。
MEDIA_TOKEN_TTL = int(os.getenv("TOOLBOX_MEDIA_TTL", str(6 * 3600)))
# 上传文档保留期限(秒)
UPLOAD_TTL = int(os.getenv("TOOLBOX_UPLOAD_TTL", str(24 * 3600)))

# ---------------------------------------------------------------- LLM(可选)
LLM_BASE_URL = os.getenv("TOOLBOX_LLM_BASE_URL", "").rstrip("/")
LLM_API_KEY = os.getenv("TOOLBOX_LLM_API_KEY", "")
LLM_MODEL = os.getenv("TOOLBOX_LLM_MODEL", "gpt-4o-mini")


def load_cookie(platform: str) -> str:
    """读取 data/cookies/<platform>.txt 中的 Cookie 串(整行即可)。

    平台反爬升级后, 用户可把自己的浏览器 Cookie 粘进该文件, 无需改代码。
    返回空串表示未配置。
    """
    path = COOKIE_DIR / f"{platform}.txt"
    if not path.exists():
        return ""
    try:
        raw = path.read_text(encoding="utf-8").strip()
    except OSError:
        return ""
    return raw


def runtime_report() -> dict:
    """给 /api/health 用的环境自检, 方便接手者一眼看出缺什么。"""
    return {
        "python": sys.version.split()[0],
        "executable": sys.executable,
        "data_dir": str(DATA_DIR),
        "llm_configured": bool(LLM_BASE_URL and LLM_API_KEY),
        "llm_model": LLM_MODEL if LLM_BASE_URL else None,
        "cookies": {
            p: bool(load_cookie(p)) for p in ("bilibili", "douyin", "xiaohongshu")
        },
    }

"""RK 工作台入口级集成 / read-only status probe.

契约:
  GET /api/rk/status   -> 本机 DSH / 插件 / profile 的只读体检 + 安装命令

设计约束(交接必读):
- 只读探测, 不执行 dsh/npm, 不写任何文件, 不引入新依赖(只用标准库 + 已有 httpx)。
- 不复制、不加载、不反编译 DSH 插件代码; 仅读它的 package.json 与 SoC 单一源。
- 平台直链令牌(store) 与其它四个单一源一律不碰。
"""

from __future__ import annotations

import json
import os
import re
import shutil
import time
from pathlib import Path

import httpx
from fastapi import APIRouter

from app import config

router = APIRouter(prefix="/api/rk", tags=["rk"])

PLUGIN_DIR = config.BASE_DIR / "plugins" / "dsh-rk-workbench"
PLUGIN_NAME = "dsh-rk-workbench"
HARNESS_URL = os.getenv("TOOLBOX_DSH_URL", "http://127.0.0.1:3080").rstrip("/")
INSTALL_CMD = "dsh plugin --profile desktop add ./plugins/dsh-rk-workbench"
NPX_CMD = "npx @deepseek-ai/dsh plugin --profile desktop add ./plugins/dsh-rk-workbench"
# Windows 桌面版把 CLI 藏在 resources/runtime 里, 不会加进 PATH。
_DSH_CLI_CANDIDATES = (
    "D:/DSH/resources/runtime/cli/bin/dsh.cmd",
    "C:/Program Files/DeepSeek Harness/resources/runtime/cli/bin/dsh.cmd",
)


def _find_dsh() -> str:
    """只读探测 dsh CLI: PATH -> 环境变量覆盖 -> 桌面版默认安装路径。"""
    found = shutil.which("dsh")
    if found:
        return found
    for candidate in (os.getenv("TOOLBOX_DSH_CLI", ""), *_DSH_CLI_CANDIDATES):
        if candidate and Path(candidate).is_file():
            return candidate
    return ""

_CACHE: dict[str, tuple[float, dict]] = {}
_CACHE_TTL = 10


def _read_json(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _soc_ids() -> list[str]:
    """SoC 单一源在插件的 lib/soc.js; 这里只读它的键, 不复制一份名单。"""
    try:
        src = (PLUGIN_DIR / "lib" / "soc.js").read_text(encoding="utf-8")
    except OSError:
        return []
    return re.findall(r"^  (RK[A-Z0-9]+):\s*\{", src, flags=re.M)


def _profiles() -> tuple[list[str], list[str]]:
    """返回 (已装本插件的 profile 名, 所有 profile 名)。"""
    root = Path.home() / ".dsh" / "profiles"
    found, all_names = [], []
    if not root.is_dir():
        return found, all_names
    for d in sorted(root.iterdir()):
        if not d.is_dir():
            continue
        all_names.append(d.name)
        pkg = _read_json(d / "package.json")
        bundles = (pkg.get("dsh") or {}).get("profile", {}).get("bundles", [])
        deps = pkg.get("dependencies", {})
        if PLUGIN_NAME in bundles or PLUGIN_NAME in deps:
            found.append(d.name)
    return found, all_names


def _harness_up() -> bool:
    try:
        r = httpx.get(HARNESS_URL, timeout=1.0, follow_redirects=True)
        return r.status_code < 500
    except httpx.HTTPError:
        return False


def probe() -> dict:
    pkg = _read_json(PLUGIN_DIR / "package.json")
    version = pkg.get("version", "")
    cli = {c: shutil.which(c) for c in ("dsh", "node", "npm", "npx")}
    in_path = bool(shutil.which("dsh"))
    cli["dsh"] = _find_dsh()
    dsh_detail = (
        "未找到；可用 npx @deepseek-ai/dsh 代替（下方给出命令）" if not cli["dsh"]
        else cli["dsh"] if in_path else cli["dsh"] + "（桌面版 CLI，未加入 PATH）"
    )
    installed, profiles = _profiles()
    up = _harness_up()
    node_ok = all(cli[c] for c in ("node", "npm", "npx"))

    checks = [
        {
            "key": "plugin",
            "label": "插件工程",
            "ok": bool(version),
            "detail": f"plugins/dsh-rk-workbench · v{version}" if version else "缺少 plugins/dsh-rk-workbench/package.json",
            "level": "ok" if version else "todo",
        },
        {
            "key": "node",
            "label": "Node.js 工具链",
            "ok": node_ok,
            "detail": "node / npm / npx 均可用" if node_ok else "缺少 node / npm / npx，无法安装 DSH 插件",
            "level": "ok" if node_ok else "todo",
        },
        {
            "key": "dsh",
            "label": "dsh 命令",
            "ok": bool(cli["dsh"]),
            "detail": dsh_detail,
            "level": "ok" if cli["dsh"] else "warn",
        },
        {
            "key": "profile",
            "label": "插件已装入 profile",
            "ok": bool(installed),
            "detail": ("已装：" + "、".join(installed)) if installed else (
                f"未检测到 {PLUGIN_NAME}；现有 profile：{'、'.join(profiles) or '无'}"
            ),
            "level": "ok" if installed else "todo",
        },
        {
            "key": "harness",
            "label": "DeepSeek Harness Web",
            "ok": up,
            "detail": f"{HARNESS_URL} 可访问" if up else (
                f"{HARNESS_URL} 未监听（桌面版通常不监听 3080；可用 TOOLBOX_DSH_URL 指向实际地址）"
            ),
            "level": "ok" if up else "warn",
        },
    ]
    return {
        "plugin": {
            "name": PLUGIN_NAME, "version": version,
            "path": str(PLUGIN_DIR), "socs": _soc_ids(),
            "capabilities": 6,
        },
        "harness_url": HARNESS_URL,
        "install_command": INSTALL_CMD,
        "npx_command": NPX_CMD,
        "checks": checks,
        "ready": all(c["ok"] for c in checks if c["level"] != "warn"),
        # 入口级集成本身是"状态展示 + 跳转", 真实插件运行需在 DSH 里实机验证
        "verified": False,
        "note": "入口级集成：只做本机状态探测、命令复制与跳转，不启动/不执行 DSH，不改插件代码。",
    }


@router.get("/status")
def status() -> dict:  # 同步路由: FastAPI 放线程池, 1s 探活不阻塞事件循环
    hit = _CACHE.get("status")
    if hit and time.time() - hit[0] < _CACHE_TTL:
        return {"ok": True, "data": hit[1]}
    data = probe()
    _CACHE["status"] = (time.time(), data)
    return {"ok": True, "data": data}

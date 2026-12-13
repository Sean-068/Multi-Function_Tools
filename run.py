"""
启动器 / Launcher.

本文件解决三件事:

1) **依赖可见性**：本机 PyPI 被网络策略阻断，但 WorkBuddy 自带的
   `envs/default` 里装好了 fastapi/uvicorn/pymupdf/httpx；PATH 上的 `python`
   是另一个裸解释器。这里在 import 前把候选 site-packages 补进 sys.path。
   能正常 pip install 的机器上，这段会自动跳过。

2) **单实例**：端口被"自己的服务"占用时，不报错、不再起第二个进程，
   直接提示并打开浏览器。这样双击 run.bat 反复执行也不会看到
   `[Errno 10048]` 那种吓人的报错。

3) **端口冲突自愈**：端口被**别的程序**占用时，自动顺延到 8767…8776，
   并打印实际地址；同时把地址写进 data/port.txt，方便前端/脚本查询。

可用环境变量：
  TOOLBOX_PORT=8766        指定端口
  TOOLBOX_HOST=127.0.0.1   监听地址
  TOOLBOX_NO_BROWSER=1     启动后不自动开浏览器
  TOOLBOX_SITE_PACKAGES=... 额外指定 site-packages 路径
"""

from __future__ import annotations

import json
import os
import socket
import sys
import threading
import time
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent

CANDIDATE_SITE_PACKAGES = [
    Path(os.getenv("TOOLBOX_SITE_PACKAGES", "")) if os.getenv("TOOLBOX_SITE_PACKAGES") else None,
    Path(r"C:\Users\klin\.workbuddy\binaries\python\envs\default\Lib\site-packages"),
    Path.home() / ".workbuddy" / "binaries" / "python" / "envs" / "default" / "Lib" / "site-packages",
]


# ---------------------------------------------------------------- deps
def _ensure_import_paths() -> None:
    """把能 import fastapi 的 site-packages 加进 sys.path。"""
    try:
        import fastapi  # noqa: F401
        return
    except ImportError:
        pass

    for path in CANDIDATE_SITE_PACKAGES:
        if not path or not path.is_dir():
            continue
        if str(path) in sys.path:
            continue
        sys.path.append(str(path))
        try:
            import fastapi  # noqa: F401
            print(f"[toolbox] 使用离线依赖路径: {path}")
            return
        except ImportError:
            continue


# ---------------------------------------------------------------- port
def probe(port: int, host: str = "127.0.0.1") -> str:
    """返回 'free' | 'ours' | 'other'。

    先试 TCP 连接判断是否被占用, 再打 /api/health 判断是不是"我们这个应用"。
    """
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(0.35)
    try:
        s.connect((host, port))
    except OSError:
        return "free"
    finally:
        s.close()

    try:
        with urllib.request.urlopen(f"http://{host}:{port}/api/health", timeout=2.0) as resp:
            data = json.loads(resp.read().decode("utf-8", "ignore"))
        if data.get("ok") and isinstance(data.get("data"), dict) and "data_dir" in data["data"]:
            return "ours"
    except (urllib.error.URLError, OSError, ValueError, json.JSONDecodeError):
        pass
    return "other"


def pick_port(start: int, host: str, span: int = 12) -> tuple[int, str]:
    """返回 (可用端口, 说明)。若 start 被自己占用, 端口仍返回 start(由调用方处理)。"""
    state = probe(start, host)
    if state in ("free", "ours"):
        return start, ""
    for p in range(start + 1, start + span + 1):
        if probe(p, host) == "free":
            return p, f"端口 {start} 被其它程序占用，已自动改用 {p}"
    return 0, f"端口 {start}~{start + span} 都被占用，请先释放端口或用 TOOLBOX_PORT 指定其它端口"


def _open_browser_when_ready(host: str, port: int, timeout: float = 12.0) -> None:
    """轮询 /api/health, 就绪后再打开浏览器(避免先开出一个打不开的页面)。"""
    deadline = time.time() + timeout
    url = f"http://{host}:{port}"
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url + "/api/health", timeout=1.0) as r:
                if r.status == 200:
                    break
        except (urllib.error.URLError, OSError):
            time.sleep(0.25)
    try:
        webbrowser.open(url)
    except Exception:  # noqa: BLE001 - 打不开浏览器不影响服务
        pass


def _write_port_file(port: int) -> None:
    try:
        (BASE_DIR / "data").mkdir(exist_ok=True)
        (BASE_DIR / "data" / "port.txt").write_text(str(port), encoding="utf-8")
    except OSError:
        pass


# ---------------------------------------------------------------- main
def main() -> int:
    _ensure_import_paths()
    try:
        import uvicorn
    except ImportError:
        print(
            "[fatal] 找不到 fastapi/uvicorn。\n"
            "  方案A(离线机): 确认 WorkBuddy 的 envs/default site-packages 存在, "
            "或用 TOOLBOX_SITE_PACKAGES 指定。\n"
            "  方案B(联网机): pip install -r requirements.txt",
            file=sys.stderr,
        )
        return 2

    host = os.getenv("TOOLBOX_HOST", "127.0.0.1")
    want = int(os.getenv("TOOLBOX_PORT", "8766"))

    port, note = pick_port(want, host)
    if port == 0:
        print(f"[fatal] {note}", file=sys.stderr)
        return 2
    if note:
        print(f"[toolbox] {note}")

    if probe(port, host) == "ours":
        print(f"[toolbox] 服务已在运行: http://{host}:{port}")
        print("[toolbox] 直接使用即可，无需重复启动。若要重启: 先运行 stop.bat")
        _write_port_file(port)
        if not os.getenv("TOOLBOX_NO_BROWSER"):
            try:
                webbrowser.open(f"http://{host}:{port}")
            except Exception:  # noqa: BLE001
                pass
        return 0

    _write_port_file(port)
    print(f"[toolbox] http://{host}:{port}    (Ctrl+C 停止)")
    print(f"[toolbox] 接口文档 http://{host}:{port}/api/docs")

    if not os.getenv("TOOLBOX_NO_BROWSER"):
        threading.Thread(target=_open_browser_when_ready, args=(host, port), daemon=True).start()

    try:
        uvicorn.run("app.main:app", host=host, port=port, reload=False, log_level="info")
    except OSError as exc:
        # 极端的竞态: 刚查空闲, 启动时被别人抢走
        print(
            f"\n[fatal] 无法监听 {host}:{port} —— {exc}\n"
            f"  多半是端口被占用。换一个端口: set TOOLBOX_PORT=8770 && python run.py\n"
            f"  或先释放端口: 运行 stop.bat",
            file=sys.stderr,
        )
        return 2
    except KeyboardInterrupt:
        print("\n[toolbox] 已停止")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

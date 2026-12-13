"""
本机浏览器渲染 / local headless-browser bridge.

为什么需要它:
从 2026-12 起, 抖音的分享页不再内嵌视频数据(`_ROUTER_DATA` 里只剩页面配置),
而 `aweme/v1/web/aweme/detail` 需要 `a_bogus` 签名 —— 纯 HTTP 拿不到直链。
但页面在真实浏览器里跑起来后, 播放器一定会去请求媒体流。

**两条取数通道**(同一次 Chrome 调用同时拿到):

1. `--dump-dom` → 渲染后的 DOM: 标题/简介/封面, 以及 JS 里拼出来的播放地址;
2. `--log-net-log` → 浏览器**实际发出的每一个请求**: 即使播放地址只在 XHR 响应体里、
   或只在 JS 变量里出现过然后被 blob 吃掉, 请求记录里也有真实 URL。

第 2 条是关键: 它不依赖"地址恰好还留在 DOM 里"这个运气。实测同一页面
DOM 里 0 条、netlog 里 2 条是很常见的情况。

全程本地, 不依赖任何第三方解析服务, 也不去逆向签名算法。
代价: 一次约 6–12 秒, 且需要机器上装了 Chrome/Edge。
可用环境变量 `TOOLBOX_CHROME` 指定可执行文件路径。

【隐私】netlog 会包含页面请求头(含 cookie), 因此:
- 只在临时目录生成, 读完立即 `shutil.rmtree`;
- 只提取 URL, 不落盘、不上报、不写日志;
- 见 `_urls_from_netlog()`。
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path

_CANDIDATES = [
    os.getenv("TOOLBOX_CHROME", ""),
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    str(Path(os.getenv("LOCALAPPDATA", "")) / "Google/Chrome/Application/chrome.exe"),
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    "/usr/bin/google-chrome",
    "/usr/bin/chromium",
    "/usr/bin/chromium-browser",
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
]

# netlog 里所有 URL 都是这个形状; 直接对字节做正则, 避免把几十 MB JSON 解析成对象
_NETLOG_URL_RE = re.compile(rb'"url":"(https?://[^"]{8,2048})"')
# 单个 netlog 最多读这么多, 防止异常页面把内存吃光
_NETLOG_MAX_BYTES = 160 * 1024 * 1024
# 提取上限: 一个页面正常会有 2000+ 条请求, 留足余量(媒体流常在靠后的位置)
_NETLOG_MAX_URLS = 6000


class BrowserError(RuntimeError):
    pass


@dataclass
class Render:
    """一次浏览器渲染的结果。"""

    dom: str = ""
    urls: list[str] = field(default_factory=list)  # 浏览器实际请求过的 URL(netlog)
    elapsed_ms: int = 0
    netlog_bytes: int = 0

    @property
    def ok(self) -> bool:
        return bool(self.dom) or bool(self.urls)


_cached: str | None = None
_checked = False


def find_chrome() -> str | None:
    """返回可用浏览器可执行文件路径; 找不到返回 None(不应抛错)。"""
    global _cached, _checked
    if _checked:
        return _cached
    _checked = True
    for c in _CANDIDATES:
        if not c:
            continue
        p = Path(c)
        if p.is_file():
            _cached = str(p)
            return _cached
        which = shutil.which(c)
        if which:
            _cached = which
            return _cached
    return None


def available() -> bool:
    return find_chrome() is not None


def info() -> dict:
    exe = find_chrome()
    return {"available": bool(exe), "path": exe}


def render(url: str, wait_ms: int = 8000, timeout: int = 45, netlog: bool = True) -> Render:
    """无头加载页面, 同时返回 DOM 与"真实请求过的 URL 列表"(同步, 请在 to_thread 里调)。

    - `--virtual-time-budget`: 允许页面用掉多少虚拟时间, 给 8s 足够等播放器初始化;
    - `--autoplay-policy=no-user-gesture-required`: 否则播放器可能只挂个封面不请求媒体流;
    - `--log-net-log` + `--net-log-capture-mode=Default`: 记录每个请求的完整 URL
      (抖音的播放地址带签名参数, 截断就不可用; Default 级别已包含 URL, 但不含 cookie)。
    """
    exe = find_chrome()
    if not exe:
        raise BrowserError(
            "未找到 Chrome/Edge。可安装 Chrome, 或设置环境变量 TOOLBOX_CHROME=<可执行文件路径>"
        )

    workdir = tempfile.mkdtemp(prefix="toolbox-chrome-")
    profile = os.path.join(workdir, "profile")
    netlog_path = os.path.join(workdir, "netlog.json")
    args = [
        exe,
        "--headless=new",
        "--disable-gpu",
        "--no-sandbox",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-extensions",
        "--disable-background-networking",
        "--disable-sync",
        "--mute-audio",
        "--hide-scrollbars",
        "--autoplay-policy=no-user-gesture-required",
        "--lang=zh-CN",
        f"--user-data-dir={profile}",
        f"--virtual-time-budget={wait_ms}",
        "--dump-dom",
    ]
    if netlog:
        # Default 级别就够(URL 完整), 不记录 cookie/请求头 —— 少一份隐私负担,
        # 实测日志体积与 IncludeSensitive 完全一样, 取数效果也一样。
        args += [
            f"--log-net-log={netlog_path}",
            "--net-log-capture-mode=Default",
        ]
    args.append(url)

    started = time.time()
    result = Render()
    try:
        try:
            proc = subprocess.run(
                args,
                capture_output=True,
                timeout=timeout,
                check=False,
                # Windows 下避免弹出控制台窗口
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except subprocess.TimeoutExpired as exc:
            raise BrowserError(f"页面渲染超时(>{timeout}s)") from exc

        out = proc.stdout or b""
        if out:
            result.dom = out.decode("utf-8", "ignore")

        if netlog and os.path.isfile(netlog_path):
            result.netlog_bytes = os.path.getsize(netlog_path)
            result.urls = _urls_from_netlog(netlog_path)

        if not result.dom and not result.urls:
            err = (proc.stderr or b"").decode("utf-8", "ignore")[:200]
            raise BrowserError(f"浏览器无输出(exit={proc.returncode}) {err}")
        # DOM 过小通常意味着被反爬拦了; 但有 netlog 就还有救, 只当降级
        if len(result.dom) < 500 and not result.urls:
            raise BrowserError(f"渲染结果过小({len(result.dom)}B), 可能被反爬拦截")
        return result
    finally:
        result.elapsed_ms = int((time.time() - started) * 1000)
        shutil.rmtree(workdir, ignore_errors=True)


def _urls_from_netlog(path: str, limit: int = _NETLOG_MAX_URLS) -> list[str]:
    """从 netlog 里流式提取 URL。

    分块读 + 尾部重叠, 避免跨块的 URL 被切断; 全程按字节处理,
    不把几十 MB 的 JSON 建成对象(既慢又吃内存)。
    """
    seen: set[str] = set()
    out: list[str] = []
    total = 0
    try:
        with open(path, "rb") as f:
            tail = b""
            while total < _NETLOG_MAX_BYTES:
                chunk = f.read(1 << 20)
                if not chunk:
                    break
                total += len(chunk)
                buf = tail + chunk
                for m in _NETLOG_URL_RE.finditer(buf):
                    u = m.group(1).decode("utf-8", "ignore")
                    u = u.replace("\\u0026", "&").replace("\\/", "/")
                    if u in seen:
                        continue
                    seen.add(u)
                    out.append(u)
                    if len(out) >= limit:
                        return out
                tail = buf[-4096:]
    except OSError:
        return out
    return out


def dump_dom(url: str, wait_ms: int = 8000, timeout: int = 35) -> str:
    """兼容旧接口: 只要 DOM。"""
    return render(url, wait_ms=wait_ms, timeout=timeout, netlog=False).dom


def last_duration_ms() -> int:
    """给日志/诊断用的粗略耗时(不含 IO), 目前只保留接口。"""
    return 0

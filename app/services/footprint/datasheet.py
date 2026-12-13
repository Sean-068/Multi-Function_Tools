"""
规格书解析 / datasheet assisted extraction.

【诚实定位】这是"辅助录入", 不是"全自动 OCR 出封装"。原因:
  - 规格书的尺寸表是自由排版的表格, 通用抽取不可能 100% 对;
  - 真正致命的错误(比如把 E 和 E1 搞反)机器很难发现, 人一眼能发现。
所以本模块做三件事, 把人的工作量压到最低:
  1) 自动定位到含封装图的页, 并渲染成大图给用户**对照着填**;
  2) 用正则把能确定的信息先抽出来(QFN-32 / 0.5mm pitch / 5x5mm / 引脚数);
  3) 把该页原文里含尺寸关键字的行**原样列出**, 供用户复制粘贴。

扫描件(PDF 无文字层)会明确提示"只能看图, 需人工填写", 不做假装成功。
"""

from __future__ import annotations

import hashlib
import json
import re
import time
from pathlib import Path

from app import config

try:
    import pymupdf  # PyMuPDF >= 1.24 的新导入名
except ImportError:  # 兼容旧版本
    import fitz as pymupdf  # type: ignore

DOCS_DIR = config.UPLOAD_DIR

# 页面相关性关键词(权重)
PAGE_KEYWORDS = {
    "package": 6,
    "mechanical": 6,
    "dimensions": 5,
    "land pattern": 9,
    "recommended": 5,
    "footprint": 8,
    "package outline": 9,
    "封装": 7,
    "尺寸": 5,
    "焊盘": 6,
    "引脚": 3,
    "pitch": 6,
    "qfn": 3,
    "qfp": 3,
    "soic": 3,
    "bga": 3,
    "sot": 3,
    "dip": 3,
}

DIM_WORDS = (
    "pitch", "ball", "lead", "body", "span", "height", "thickness", "terminal",
    "间距", "引脚", "本体", "高度", "跨距", "焊盘", "尺寸", "球径",
)


class DocError(ValueError):
    pass


def analyze(filename: str, data: bytes) -> dict:
    if not data:
        raise DocError("文件为空")
    ext = Path(filename or "").suffix.lower()
    doc_id = hashlib.sha256(data + str(time.time()).encode()).hexdigest()[:16]
    ddir = DOCS_DIR / doc_id
    ddir.mkdir(parents=True, exist_ok=True)

    if ext == ".pdf" or data[:4] == b"%PDF":
        return _analyze_pdf(doc_id, ddir, filename, data)
    if ext in (".png", ".jpg", ".jpeg", ".bmp", ".webp", ".gif"):
        return _analyze_image(doc_id, ddir, filename, data, ext)
    raise DocError("只支持 PDF 或图片(png/jpg/webp/bmp)")


# ---------------------------------------------------------------- PDF
def _analyze_pdf(doc_id: str, ddir: Path, filename: str, data: bytes) -> dict:
    (ddir / "source.pdf").write_bytes(data)
    try:
        doc = pymupdf.open(stream=data, filetype="pdf")
    except Exception as exc:  # noqa: BLE001
        raise DocError(f"PDF 打不开: {exc}") from exc

    pages: list[dict] = []
    text_pages: list[str] = []
    for i, page in enumerate(doc):
        text = page.get_text("text") or ""
        text_pages.append(text)
        score = _score(text)
        pages.append({"index": i, "score": score, "chars": len(text.strip())})

    ranked = sorted(pages, key=lambda p: p["score"], reverse=True)
    top = [p for p in ranked if p["score"] > 0][:6] or ranked[:3]

    # 渲染候选页(2x, 清晰到能读小字)
    out_pages: list[dict] = []
    for p in sorted(top, key=lambda p: p["index"]):
        page = doc[p["index"]]
        pix = page.get_pixmap(matrix=pymupdf.Matrix(2.2, 2.2))
        img_name = f"page-{p['index']+1}.png"
        (ddir / img_name).write_bytes(pix.tobytes("png"))
        out_pages.append(
            {
                "index": p["index"],
                "label": f"P{p['index']+1}",
                "score": p["score"],
                "image": img_name,
                "width": pix.width,
                "height": pix.height,
            }
        )

    full_text = "\n".join(text_pages)
    has_text = len(full_text.strip()) > 200
    hints = _extract_hints(full_text)
    snippets = _dim_snippets(full_text)

    meta = {
        "doc_id": doc_id,
        "kind": "pdf",
        "filename": filename,
        "page_count": len(pages),
        "has_text_layer": has_text,
        "pages": out_pages,
        "hints": hints,
        "snippets": snippets,
        "notice": "" if has_text else "该 PDF 没有文字层(扫描件), 只提供页面图, 尺寸请人工填写",
    }
    (ddir / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    doc.close()
    return meta


# ---------------------------------------------------------------- image
def _analyze_image(doc_id: str, ddir: Path, filename: str, data: bytes, ext: str) -> dict:
    ext = ".jpg" if ext in (".jpeg",) else ext
    img_name = "source" + ext
    (ddir / img_name).write_bytes(data)
    try:
        pix = pymupdf.Pixmap(data)
        w, h = pix.width, pix.height
    except Exception:  # noqa: BLE001 - 不阻断, 交给浏览器显示
        w = h = 0

    meta = {
        "doc_id": doc_id,
        "kind": "image",
        "filename": filename,
        "page_count": 1,
        "has_text_layer": False,
        "pages": [{"index": 0, "label": "截图", "score": 0, "image": img_name, "width": w, "height": h}],
        "hints": {},
        "snippets": [],
        "notice": "图片无法自动识别尺寸, 请对照图片在右侧表单填写(或先转成带文字层的 PDF)",
    }
    (ddir / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    return meta


def load_meta(doc_id: str) -> dict | None:
    p = DOCS_DIR / doc_id / "meta.json"
    if not p.exists():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def page_path(doc_id: str, name: str) -> Path | None:
    base = (DOCS_DIR / doc_id).resolve()
    target = (base / name).resolve()
    if not str(target).startswith(str(base)) or not target.exists():
        return None
    return target


# ---------------------------------------------------------------- heuristics
def _score(text: str) -> int:
    low = text.lower()
    return sum(w for k, w in PAGE_KEYWORDS.items() if k in low)


_FAMILY_RE = re.compile(
    r"\b(QFN|DFN|LQFP|TQFP|QFP|SOIC|SOP|TSSOP|SSOP|MSOP|SOT-?\d+|BGA|WLCSP|DIP|SON)\s*[-_]?\s*(\d{1,3})\b",
    re.I,
)
_PITCH_RE = re.compile(r"(?:pitch|间距|e\s*=)\D{0,12}?([01]?\.\d{1,3})\s*(?:mm)?", re.I)
_PITCH2_RE = re.compile(r"([01]?\.\d{1,3})\s*mm\s*(?:pitch|间距)", re.I)
_BODY_RE = re.compile(r"(\d{1,3}(?:\.\d{1,2})?)\s*(?:mm)?\s*[x×*]\s*(\d{1,3}(?:\.\d{1,2})?)\s*mm", re.I)
_BALL_RE = re.compile(r"(?:ball|球径)\D{0,10}?([01]?\.\d{1,3})\s*mm", re.I)
_PINS_RE = re.compile(r"(\d{1,3})\s*(?:pin|pins|引脚|leads)\b", re.I)


def _extract_hints(text: str) -> dict:
    hints: dict = {"family": "", "pin_count": 0, "pitch": 0.0, "body": [], "ball": 0.0, "confidence": "low"}
    m = _FAMILY_RE.search(text)
    if m:
        raw = m.group(1).upper().replace(" ", "")
        hints["family"] = raw
        hints["pin_count"] = int(m.group(2))
    if not hints["pin_count"]:
        m = _PINS_RE.search(text)
        if m and int(m.group(1)) <= 400:
            hints["pin_count"] = int(m.group(1))
    m = _PITCH_RE.search(text) or _PITCH2_RE.search(text)
    if m:
        hints["pitch"] = round(float(m.group(1)), 4)
    sizes = []
    for m in _BODY_RE.finditer(text):
        a, b = float(m.group(1)), float(m.group(2))
        if 0.4 <= a <= 60 and 0.4 <= b <= 60:
            line = _line_around(text, m.start(), m.end())
            score = 0.0
            if re.search(r"body|本体|package size|D\s*[x×]\s*E", line, re.I):
                score += 10
            if re.search(r"thermal|exposed|散热|焊盘|pad|land|paste", line, re.I):
                score -= 8
            # 本体通常是图上最大的实体, 面积作为二级权重
            score += min(a * b, 400) / 100.0
            sizes.append((score, a, b))
    if sizes:
        # 取评分最高者; 同分取面积大的
        sizes.sort(key=lambda s: (s[0], s[1] * s[2]), reverse=True)
        hints["body"] = [sizes[0][1], sizes[0][2]]
        hints["body_candidates"] = [[round(a, 2), round(b, 2)] for _, a, b in sizes[:4]]
    m = _BALL_RE.search(text)
    if m:
        hints["ball"] = round(float(m.group(1)), 4)
    filled = sum(1 for k in ("family", "pin_count", "pitch") if hints[k])
    hints["confidence"] = "high" if filled >= 3 else "medium" if filled == 2 else "low"
    return hints


def _line_around(text: str, start: int, end: int) -> str:
    """取匹配所在的那一整行, 用于判断"这个尺寸属于本体还是散热盘"。"""
    ls = text.rfind("\n", 0, start) + 1
    le = text.find("\n", end)
    return text[ls : le if le >= 0 else len(text)]


def _dim_snippets(text: str, limit: int = 24) -> list[str]:
    """挑出含尺寸关键字的原文行, 交给用户在界面上对照。"""
    out: list[str] = []
    for line in text.splitlines():
        s = line.strip()
        if not s or len(s) < 4 or len(s) > 160:
            continue
        low = s.lower()
        if not any(w in low for w in DIM_WORDS):
            continue
        if not re.search(r"\d", s):
            continue
        out.append(s)
        if len(out) >= limit:
            break
    return out

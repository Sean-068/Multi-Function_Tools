"""
DXF 导出 / DXF R12 exporter.

用途: 给 Altium / Allegro / SolidWorks / 任何 CAD 兜底导入几何。
只写 LINE 和 CIRCLE, 兼容性最好(R12 不用 LWPOLYLINE/SPLINE)。

图层约定:
  PAD_TOP   焊盘轮廓(铜)
  PAD_DRILL 钻孔(圆)
  SILK      丝印
  COURT     庭院
  ASSY      装配
"""

from __future__ import annotations

from app.services.footprint.model import Footprint

_LAYERS = [
    ("PAD_TOP", 1),
    ("PAD_DRILL", 1),
    ("SILK", 7),
    ("COURT", 8),
    ("ASSY", 4),
]


def export(fp: Footprint) -> str:
    ent: list[str] = []

    for p in fp.pads:
        if p.shape == "circle":
            ent.extend(_circle("PAD_TOP", p.x, p.y, p.w / 2))
        elif p.shape in ("roundrect", "rect", "oval"):
            ent.extend(_rect("PAD_TOP", p.x - p.w / 2, p.y - p.h / 2, p.x + p.w / 2, p.y + p.h / 2))
        if p.layer == "th" and p.drill:
            ent.extend(_circle("PAD_DRILL", p.x, p.y, p.drill / 2))

    for g in fp.graphics:
        layer = {"silk": "SILK", "fab": "ASSY", "courtyard": "COURT", "assy": "ASSY"}.get(g.layer, "SILK")
        if g.kind == "rect":
            ent.extend(_rect(layer, g.x1, g.y1, g.x2, g.y2))
        elif g.kind == "line":
            ent.extend(_line(layer, g.x1, g.y1, g.x2, g.y2))
        elif g.kind == "circle":
            ent.extend(_circle(layer, g.cx, g.cy, g.r))

    out: list[str] = []
    out += ["0", "SECTION", "2", "HEADER", "9", "$ACADVER", "1", "AC1009", "0", "ENDSEC"]
    out += ["0", "SECTION", "2", "TABLES"]
    out += ["0", "TABLE", "2", "LAYER", "70", str(len(_LAYERS))]
    for name, color in _LAYERS:
        out += ["0", "LAYER", "2", name, "70", "0", "62", str(color), "6", "CONTINUOUS"]
    out += ["0", "ENDTAB", "0", "ENDSEC"]
    out += ["0", "SECTION", "2", "ENTITIES"]
    out += ent
    out += ["0", "ENDSEC", "0", "EOF"]
    return "\n".join(out) + "\n"


def _line(layer: str, x1: float, y1: float, x2: float, y2: float) -> list[str]:
    return [
        "0", "LINE", "8", layer,
        "10", f"{x1:.6f}", "20", f"{y1:.6f}", "30", "0.0",
        "11", f"{x2:.6f}", "21", f"{y2:.6f}", "31", "0.0",
    ]


def _rect(layer: str, x1: float, y1: float, x2: float, y2: float) -> list[str]:
    out: list[str] = []
    for a, b in (((x1, y1), (x2, y1)), ((x2, y1), (x2, y2)), ((x2, y2), (x1, y2)), ((x1, y2), (x1, y1))):
        out.extend(_line(layer, a[0], a[1], b[0], b[1]))
    return out


def _circle(layer: str, cx: float, cy: float, r: float) -> list[str]:
    return [
        "0", "CIRCLE", "8", layer,
        "10", f"{cx:.6f}", "20", f"{cy:.6f}", "30", "0.0",
        "40", f"{r:.6f}",
    ]


def filename(fp: Footprint) -> str:
    return f"{fp.name}.dxf"


def selfcheck(text: str) -> list[str]:
    problems: list[str] = []
    if not text.rstrip().endswith("EOF"):
        problems.append("DXF 未以 EOF 结束")
    if "ENTITIES" not in text:
        problems.append("缺少 ENTITIES 段")
    if text.count("SECTION") != text.count("ENDSEC"):
        problems.append("SECTION/ENDSEC 数量不匹配")
    return problems

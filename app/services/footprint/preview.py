"""
SVG 预览 / inline SVG preview.

只画几何(焊盘/丝印/庭院/钻孔/编号), **不画标题和图例** —— 文字交给页面用 HTML
排版, 这样任何尺寸的封装在面板里都不会出现"字被缩放成蚂蚁"的问题。

设计动机: 封装工具最容易出错的地方是 1 号脚方向、焊盘间距、庭院是否包住焊盘。
预览就是给人眼做最后一道检查用的, 所以宁可画大、画清楚。
"""

from __future__ import annotations

from app.services.footprint.model import Footprint

C_PAD = "#c9812f"
C_PAD_EDGE = "#96591f"
C_DRILL = "#ffffff"
C_SILK = "#33475b"
C_CRT = "#8fa7bd"
C_FAB = "#cfd8e1"
C_PIN1 = "#d64545"
C_NUM = "#3a2a18"

PAD_PX = 24.0  # 每毫米的目标像素(仅用于决定字号/线宽, 最终由 CSS 缩放)


def render(fp: Footprint) -> str:
    x1, y1, x2, y2 = fp.courtyard
    w = max(x2 - x1, 0.2)
    h = max(y2 - y1, 0.2)

    pad = 0.04 * max(w, h) + 0.15  # 四周留白(mm)
    s = PAD_PX * (6.0 / max(w, h)) ** 0.35  # 小封装放大一点, 大封装收敛
    s = max(min(s, PAD_PX * 2.2), PAD_PX * 0.55)

    width = (w + 2 * pad) * s
    height = (h + 2 * pad) * s
    cx = width / 2 - ((x1 + x2) / 2) * s
    cy = height / 2 + ((y1 + y2) / 2) * s

    def X(x: float) -> float:
        return cx + x * s

    def Y(y: float) -> float:
        return cy - y * s

    def lw(v: float) -> float:
        return max(v * s, 0.7)

    parts: list[str] = []
    add = parts.append
    add(
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width:.2f} {height:.2f}" '
        f'width="100%" font-family="ui-monospace, SFMono-Regular, Consolas, monospace">'
    )
    add(f'<rect x="0" y="0" width="{width:.2f}" height="{height:.2f}" fill="#ffffff"/>')

    # 庭院(虚线, 最底层)
    add(
        f'<rect x="{X(x1):.2f}" y="{Y(y2):.2f}" width="{(x2-x1)*s:.2f}" height="{(y2-y1)*s:.2f}" '
        f'fill="none" stroke="{C_CRT}" stroke-width="{lw(0.05)*1.6:.2f}" '
        f'stroke-dasharray="{0.25*s:.1f} {0.2*s:.1f}"/>'
    )

    # 本体(装配层)
    for g in fp.graphics:
        if g.layer == "fab" and g.kind == "rect":
            add(
                f'<rect x="{X(g.x1):.2f}" y="{Y(g.y2):.2f}" width="{(g.x2-g.x1)*s:.2f}" '
                f'height="{(g.y2-g.y1)*s:.2f}" fill="none" stroke="{C_FAB}" stroke-width="{lw(g.width):.2f}"/>'
            )

    # 丝印
    for g in fp.graphics:
        if g.layer not in ("silk", "assy"):
            continue
        if g.kind == "rect":
            add(
                f'<rect x="{X(g.x1):.2f}" y="{Y(g.y2):.2f}" width="{(g.x2-g.x1)*s:.2f}" '
                f'height="{(g.y2-g.y1)*s:.2f}" fill="none" stroke="{C_SILK}" stroke-width="{lw(g.width):.2f}"/>'
            )
        elif g.kind == "circle":
            add(
                f'<circle cx="{X(g.cx):.2f}" cy="{Y(g.cy):.2f}" r="{max(g.r*s,1.5):.2f}" '
                f'fill="{C_PIN1 if g.filled else "none"}" stroke="{C_SILK}" stroke-width="{lw(0.1):.2f}"/>'
            )
        elif g.kind == "arc":
            add(
                f'<path d="M {X(g.cx-g.r):.2f} {Y(g.cy):.2f} A {g.r*s:.2f} {g.r*s:.2f} 0 0 0 '
                f'{X(g.cx+g.r):.2f} {Y(g.cy):.2f}" fill="none" stroke="{C_SILK}" stroke-width="{lw(g.width):.2f}"/>'
            )
        elif g.kind == "line":
            add(
                f'<line x1="{X(g.x1):.2f}" y1="{Y(g.y1):.2f}" x2="{X(g.x2):.2f}" y2="{Y(g.y2):.2f}" '
                f'stroke="{C_SILK}" stroke-width="{lw(g.width):.2f}"/>'
            )

    # 焊盘(散热盘先画, 压在最底下)
    for p in sorted(fp.pads, key=lambda p: p.number == "EP"):
        pw, ph = p.w * s, p.h * s
        rx = 0.0
        if p.shape == "roundrect":
            rx = min(pw, ph) * p.corner_ratio
        elif p.shape in ("circle", "oval"):
            rx = min(pw, ph) / 2
        add(
            f'<rect x="{X(p.x)-pw/2:.2f}" y="{Y(p.y)-ph/2:.2f}" width="{pw:.2f}" height="{ph:.2f}" '
            f'rx="{rx:.2f}" fill="{C_PAD}" stroke="{C_PAD_EDGE}" stroke-width="0.9"/>'
        )
        if p.layer == "th" and p.drill:
            add(
                f'<circle cx="{X(p.x):.2f}" cy="{Y(p.y):.2f}" r="{p.drill*s/2:.2f}" fill="{C_DRILL}" '
                f'stroke="{C_PAD_EDGE}" stroke-width="0.9"/>'
            )

    # 焊盘编号: 依据最小间距决定字号, 太密就不画
    if fp.pads and len(fp.pads) <= 120:
        gap_px = _min_gap(fp) * s
        fs = max(min(0.42 * min(_min_pad_px(fp) , 30), 11), 3.2)
        if gap_px > 9 and fs >= 3.2:
            for p in fp.pads:
                if p.number == "EP":
                    continue
                label = p.number if len(p.number) <= 3 else p.number[-3:]
                add(
                    f'<text x="{X(p.x):.2f}" y="{Y(p.y)+fs*0.36:.2f}" font-size="{fs:.2f}" '
                    f'fill="{C_NUM}" opacity="0.72" text-anchor="middle">{_esc(label)}</text>'
                )

    add("</svg>")
    return "".join(parts)


def _min_gap(fp: Footprint) -> float:
    xs = sorted({round(p.x, 3) for p in fp.pads})
    ys = sorted({round(p.y, 3) for p in fp.pads})
    gaps = [b - a for vals in (xs, ys) for a, b in zip(vals, vals[1:])]
    return min(gaps) if gaps else 999.0


def _min_pad_px(fp: Footprint) -> float:
    if not fp.pads:
        return 30.0
    return min(min(p.w, p.h) for p in fp.pads) * PAD_PX


def _esc(s: str) -> str:
    return (s or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

"""
KiCad 封装导出 / .kicad_mod (v6/7/8 语法).

为什么先做它: 纯文本、语法明确、可被 KiCad 直接校验, 还能作为"几何是否正确"的
人工核对基准。其它格式的几何都以它为参照。

注意: KiCad footprint 的 Y 轴与我们的模型相反(+Y 向下), 所以所有 y 取负。
"""

from __future__ import annotations

from app.services.footprint.model import Footprint, Graphic, Pad


def export(fp: Footprint) -> str:
    lines: list[str] = []
    add = lines.append

    y1, y2 = fp.courtyard[1], fp.courtyard[3]
    ref_y = -(y2 + 1.2)
    val_y = -(y1 - 1.2)

    add(f'(footprint "{_q(fp.name)}"')
    add("\t(version 20221018)")
    add("\t(generator toolbox-footprint)")
    add('\t(layer "F.Cu")')
    if fp.description:
        add(f'\t(descr "{_q(fp.description)}")')
    add("\t(attr smd)" if all(p.layer == "smd" for p in fp.pads) and fp.pads else "\t(attr through_hole)")
    add(
        f'\t(fp_text reference "REF**" (at 0 {ref_y:.4f}) (layer "F.SilkS")\n'
        "\t\t(effects (font (size 1 1) (thickness 0.15))))"
    )
    add(
        f'\t(fp_text value "{_q(fp.name)}" (at 0 {val_y:.4f}) (layer "F.Fab")\n'
        "\t\t(effects (font (size 1 1) (thickness 0.15))))"
    )

    for g in fp.graphics:
        lines.extend(_graphic(g))

    for p in fp.pads:
        lines.extend(_pad(p))

    add(")")
    return "\n".join(lines) + "\n"


def _pad(p: Pad) -> list[str]:
    y = -p.y
    layers = '"*.Cu" "*.Mask"' if p.layer == "th" else '"F.Cu" "F.Paste" "F.Mask"'
    out: list[str] = []
    shape = {"roundrect": "roundrect", "rect": "rect", "circle": "circle", "oval": "oval"}.get(p.shape, "rect")
    head = f'\t(pad "{_q(p.number)}" {p.layer if p.layer=="th" else "smd"} {shape} (at {p.x:.4f} {y:.4f}) (size {p.w:.4f} {p.h:.4f})'
    out.append(head)
    if p.layer == "th" and p.drill:
        out.append(f"\t\t(drill {p.drill:.4f})")
    out.append(f'\t\t(layers {layers})')
    if shape == "roundrect":
        out.append(f"\t\t(roundrect_rratio {p.corner_ratio:.3f})")
    if p.mask_margin:
        out.append(f"\t\t(solder_mask_margin {p.mask_margin:.4f})")
    if p.layer == "th":
        out.append("\t\t(zone_connect 2)")
    out[-1] = out[-1] + ")"
    return out


def _graphic(g: Graphic) -> list[str]:
    layer = {
        "silk": "F.SilkS",
        "fab": "F.Fab",
        "courtyard": "F.CrtYd",
        "assy": "F.Fab",
    }.get(g.layer, "F.SilkS")
    w = g.width or 0.12
    stroke = f"(stroke (width {w:.4f}) (type solid)) (fill none) (layer \"{layer}\")"
    if g.kind == "rect":
        x1, y1 = g.x1, -g.y2
        x2, y2 = g.x2, -g.y1
        return [f"\t(fp_rect (start {x1:.4f} {y1:.4f}) (end {x2:.4f} {y2:.4f})\n\t\t{stroke})"]
    if g.kind == "line":
        return [
            f"\t(fp_line (start {g.x1:.4f} {-g.y1:.4f}) (end {g.x2:.4f} {-g.y2:.4f})\n\t\t{stroke})"
        ]
    if g.kind == "circle":
        fill = "(fill solid)" if g.filled else "(fill none)"
        return [
            f"\t(fp_circle (center {g.cx:.4f} {-g.cy:.4f}) (end {g.cx + g.r:.4f} {-g.cy:.4f})\n"
            f'\t\t(stroke (width {w:.4f}) (type solid)) {fill} (layer "{layer}"))'
        ]
    if g.kind == "arc":
        x0 = g.cx - g.r
        return [
            f"\t(fp_arc (start {x0:.4f} {-g.cy:.4f}) (mid {g.cx:.4f} {-g.cy - g.r:.4f}) "
            f"(end {g.cx + g.r:.4f} {-g.cy:.4f})\n\t\t{stroke})"
        ]
    return []


def _q(s: str) -> str:
    return (s or "").replace("\\", "\\\\").replace('"', '\\"')


def validate(text: str) -> list[str]:
    """轻量语法自检: 括号配平 + 焊盘数 + 必填字段。返回问题列表(空=通过)。"""
    problems: list[str] = []
    depth = 0
    in_str = False
    esc = False
    for ch in text:
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth < 0:
                problems.append("右括号多于左括号")
                break
    if depth != 0:
        problems.append(f"括号未配平(差 {depth})")
    if "(layer \"F.CrtYd\")" not in text:
        problems.append("缺少庭院层 F.CrtYd")
    if "(pad " not in text:
        problems.append("没有任何焊盘")
    return problems

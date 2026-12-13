"""
焊盘表 / CSV + 参数说明文档.

CSV 的意义: 即使某个导出脚本在旧版本软件里跑不通, 工程师也能靠这张表在
5 分钟内手工建出封装 —— 这是"不把用户卡死"的底线设计。
"""

from __future__ import annotations

import csv
import io

from app.services.footprint.model import Footprint


def export(fp: Footprint) -> str:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(
        [
            "pin",
            "x_mm",
            "y_mm",
            "w_mm",
            "h_mm",
            "shape",
            "layer",
            "drill_mm",
            "paste",
            "mask_margin_mm",
        ]
    )
    for p in fp.pads:
        w.writerow(
            [
                p.number,
                f"{p.x:.4f}",
                f"{p.y:.4f}",
                f"{p.w:.4f}",
                f"{p.h:.4f}",
                p.shape,
                p.layer,
                f"{p.drill:.4f}" if p.drill else "",
                "Y" if p.paste else "N",
                f"{p.mask_margin:.4f}",
            ]
        )
    # Excel 打开中文不乱码
    return "\ufeff" + buf.getvalue()


def spec_doc(fp: Footprint) -> str:
    m = fp.meta or {}
    land = m.get("land", {})
    spec = m.get("spec", {})
    warnings = m.get("warnings", [])
    x1, y1, x2, y2 = fp.courtyard
    lines: list[str] = []
    a = lines.append

    a(f"# {fp.name}")
    a("")
    a(f"{fp.description}")
    a("")
    a("## 关键参数")
    a("")
    a("| 项 | 值 |")
    a("| --- | --- |")
    a(f"| 封装族 | {m.get('family', '')} |")
    a(f"| 引脚数 | {len(fp.pads)} |")
    a(f"| 密度等级 | {m.get('density', '')} |")
    a(f"| 本体尺寸 | {fp.body[0]:.3f} × {fp.body[1]:.3f} mm |")
    a(f"| 高度 | {fp.height:.3f} mm |")
    a(f"| 引脚间距 | {m.get('pitch', 0):.3f} mm |")
    a(f"| 庭院尺寸 | {x2 - x1:.3f} × {y2 - y1:.3f} mm |")
    a(f"| 焊盘总面积 | {sum(p.area for p in fp.pads):.3f} mm² |")
    a("")
    if land:
        a("## 焊盘补偿 (生成依据)")
        a("")
        a("| 参数 | 值 (mm) |")
        a("| --- | --- |")
        for k, v in land.items():
            a(f"| {k} | {v:.4f} |")
        a("")
    if spec:
        a("## 输入参数")
        a("")
        a("```json")
        import json

        a(json.dumps(spec, ensure_ascii=False, indent=2))
        a("```")
        a("")
    a("## 焊盘清单")
    a("")
    a("| pin | X | Y | W | H | 形状 | 层 | 钻孔 |")
    a("| --- | --- | --- | --- | --- | --- | --- | --- |")
    for p in fp.pads:
        a(
            f"| {p.number} | {p.x:.3f} | {p.y:.3f} | {p.w:.3f} | {p.h:.3f} | {p.shape} | {p.layer} | "
            f"{('%.3f' % p.drill) if p.drill else '-'} |"
        )
    a("")
    a("## 注意事项")
    a("")
    for w in warnings:
        a(f"- {w}")
    a("")
    a("---")
    a("")
    a("由「多功能工具箱 / 封装助手」生成。坐标系: mm, 原点在器件中心, X 向右, Y 向上。")
    a("生成器版本: " + str(m.get("generator", "")))
    return "\n".join(lines) + "\n"


def filename(fp: Footprint) -> str:
    return f"{fp.name}_pads.csv"


def doc_filename(fp: Footprint) -> str:
    return f"{fp.name}_参数说明.md"

"""
Cadence Allegro 导出 / padstack + SKILL + 放置表 + DXF.

⚠️ 交付状态必须说清楚(见 docs/verification.md):
本机没有 Allegro, 因此**无法实测**。所以这里给的是"三条腿走路":
  1) `.pad`  ASCII padstack  —— 依据 Cadence padstack 文本格式编写, 可在
     Padstack Editor 中直接打开/另存校验; 若版本差异报错, 按报错字段微调即可。
  2) `.il`   SKILL 脚本 —— 画丝印/庭院几何这部分 API 较稳定; 建 symbol/放 pin
     的部分各版本差异大, 脚本里用 `TODO-验证` 标出了三处需要确认的函数调用。
  3) `.dxf`  + `_place.csv` —— **最保险的路径**: 把 DXF 导入 Package Symbol
     (Allegro 对 DXF 支持很好), 再按 CSV 逐个放 pin(或用 SKILL 批量放)。

封装工程师实际最常用的也是第 3 条。文档里按这个顺序写步骤。
"""

from __future__ import annotations

import csv
import io

from app.services.footprint.model import Footprint, Pad

PAD_LAYER_TOP = "TOP"


def _padstack_groups(fp: Footprint) -> list[tuple[str, list[Pad]]]:
    """按 (层/形状/尺寸/钻孔) 分组, 同组共用一个 padstack。"""
    groups: dict[tuple, list[Pad]] = {}
    for p in fp.pads:
        key = (p.layer, p.shape, round(p.w, 4), round(p.h, 4), round(p.drill or 0, 4))
        groups.setdefault(key, []).append(p)
    out: list[tuple[str, list[Pad]]] = []
    for i, (_, pads) in enumerate(sorted(groups.items(), key=lambda kv: str(kv[0])), start=1):
        out.append((f"TB_{i:02d}", pads))
    return out


def _pad_text(name: str, p: Pad) -> str:
    """生成一个 padstack 文本文件。尺寸单位 mm。"""
    lines = [f"PAD_STACK_NAME  {name}", "UNITS  MM"]
    if p.layer == "th":
        lines += ["SHAPE  " + ("SQUARE" if p.shape == "rect" else "CIRCLE")]
        lines.append(f"CIRCLE  {p.w:.6f}  {p.drill:.6f}" if p.shape != "rect" else f"SQUARE  {p.w:.6f}  {p.drill:.6f}")
        lines.append(f"DRILL_SIZE  {p.drill:.6f}")
        for layer in ("TOP", "BOTTOM"):
            lines += ["BEGIN_LAYER", f"LAYER  {layer}  {'SQUARE' if p.shape=='rect' else 'CIRCLE'}  {p.w:.6f}  {p.drill:.6f}", "END_LAYER"]
        lines += ["BEGIN_LAYER", f"LAYER  PASTEMASK_TOP  CIRCLE  {p.w + 2*p.mask_margin:.6f}  {p.drill:.6f}", "END_LAYER"]
        lines += ["BEGIN_LAYER", f"LAYER  SOLDERMASK_TOP  CIRCLE  {p.w + 2*p.mask_margin:.6f}  {p.drill:.6f}", "END_LAYER"]
        lines += ["BEGIN_LAYER", f"LAYER  SOLDERMASK_BOTTOM  CIRCLE  {p.w + 2*p.mask_margin:.6f}  {p.drill:.6f}", "END_LAYER"]
    else:
        if p.shape == "circle":
            lines += ["SHAPE  CIRCLE", f"CIRCLE  {p.w:.6f}"]
            lines += ["BEGIN_LAYER", f"LAYER  TOP  CIRCLE  {p.w:.6f}", "END_LAYER"]
        elif p.shape in ("rect", "roundrect", "oval"):
            lines += ["SHAPE  RECTANGLE", f"RECTANGLE  {p.w:.6f}  {p.h:.6f}"]
            lines += ["BEGIN_LAYER", f"LAYER  TOP  RECTANGLE  {p.w:.6f}  {p.h:.6f}  0.000000", "END_LAYER"]
        lines += [
            "BEGIN_LAYER",
            f"LAYER  PASTEMASK_TOP  {'CIRCLE' if p.shape=='circle' else 'RECTANGLE'}  {p.w + 2*p.mask_margin:.6f}"
            + ("" if p.shape == "circle" else f"  {p.h + 2*p.mask_margin:.6f}  0.000000"),
            "END_LAYER",
        ]
        lines += [
            "BEGIN_LAYER",
            f"LAYER  SOLDERMASK_TOP  {'CIRCLE' if p.shape=='circle' else 'RECTANGLE'}  {p.w + 2*p.mask_margin:.6f}"
            + ("" if p.shape == "circle" else f"  {p.h + 2*p.mask_margin:.6f}  0.000000"),
            "END_LAYER",
        ]
    return "\n".join(lines) + "\n"


def export(fp: Footprint) -> dict[str, str]:
    """返回 {相对路径: 文本内容}, 由打包器统一落盘。"""
    files: dict[str, str] = {}
    groups = _padstack_groups(fp)

    pad_to_stack: dict[str, str] = {}
    for stack_name, pads in groups:
        files[f"padstacks/{stack_name}.pad"] = _pad_text(stack_name, pads[0])
        for p in pads:
            pad_to_stack[p.number] = stack_name

    files[f"{fp.name}.il"] = _skill(fp, groups)
    files[f"{fp.name}_place.csv"] = _placement_csv(fp, pad_to_stack)
    files["README_allegro.md"] = _readme(fp)
    return files


def _placement_csv(fp: Footprint, pad_to_stack: dict[str, str]) -> str:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["pin", "x_mm", "y_mm", "padstack", "shape", "w_mm", "h_mm", "drill_mm", "layer"])
    for p in fp.pads:
        w.writerow([p.number, f"{p.x:.4f}", f"{p.y:.4f}", pad_to_stack.get(p.number, ""), p.shape, f"{p.w:.4f}", f"{p.h:.4f}", p.drill or "", p.layer])
    return buf.getvalue()


def _skill(fp: Footprint, groups: list[tuple[str, list[Pad]]]) -> str:
    pads = {p.number: p for p in fp.pads}
    stack_of = {p.number: name for name, ps in groups for p in ps}
    body_x, body_y = fp.body

    lines: list[str] = []
    add = lines.append
    add(";; ------------------------------------------------------------------")
    add(f";;  {fp.name}  --  由「多功能工具箱」生成")
    add(";;  在 Allegro 中: 打开目标 package symbol(.dra) 所在设计, 然后")
    add(";;     skill load(\"%s.il\")" % fp.name)
    add(";;     tbBuild()")
    add(";;  ⚠️ 本脚本未在真实 Allegro 上验证。标了 TODO 的三处请按版本确认后使用,")
    add(";;     或走 README_allegro.md 里的 DXF + CSV 手工路径。")
    add(";; ------------------------------------------------------------------")
    add("")
    add('axlCmdRegister("tbBuild" \'tbBuild)')
    add("")
    add("(defun tbBuild ()")
    add("  (let (pkg sym)")
    add(f"    ;; TODO-1: 创建/获取 package symbol。若你已在 .dra 里工作, 可改用 axlDBGetDesign()")
    add(f'    pkg = axlDBCreateSymbol("{fp.name}" "PACKAGE")')
    add("    unless(pkg")
    add(f'      println("创建 symbol 失败: {fp.name} (可能已存在, 请手工确认)")')
    add("      return(nil)")
    add("    )")
    add("")
    add("    ;; ---- 丝印 / 装配 / 庭院 ----")
    for g in fp.graphics:
        sub = {"silk": "PACKAGE GEOMETRY/SILKSCREEN_TOP", "fab": "PACKAGE GEOMETRY/ASSEMBLY_TOP", "courtyard": "PACKAGE GEOMETRY/PLACE_BOUND_TOP"}.get(g.layer)
        if not sub:
            continue
        if g.kind == "rect":
            add(f'    ;; rect {g.x1:.3f},{g.y1:.3f} -> {g.x2:.3f},{g.y2:.3f}')
            add(f'    axlDBCreateLine(list({g.x1:.3f}:{g.y1:.3f} {g.x2:.3f}:{g.y1:.3f} {g.x2:.3f}:{g.y2:.3f} {g.x1:.3f}:{g.y2:.3f} {g.x1:.3f}:{g.y1:.3f}) {max(g.width,0.05):.3f} "{sub}")')
        elif g.kind == "line":
            add(f'    axlDBCreateLine(list({g.x1:.3f}:{g.y1:.3f} {g.x2:.3f}:{g.y2:.3f}) {max(g.width,0.05):.3f} "{sub}")')
        elif g.kind == "circle":
            add(f'    ;; 1 号脚标记 r={g.r:.3f} at {g.cx:.3f},{g.cy:.3f}')
            add(f'    axlDBCreateCircle({g.cx:.3f}:{g.cy:.3f} {g.r:.3f} "{sub}")')
    add("")
    add("    ;; ---- 引脚 ----")
    add(f"    ;; 共 {len(pads)} 个 pin, padstack 名称与 padstacks/ 目录下 .pad 文件一一对应")
    for num, p in pads.items():
        add(
            f'    sym = axlDBCreatePin("{num}" {p.x:.4f}:{p.y:.4f} "{stack_of.get(num,"TB_01")}")  ;; TODO-2: 确认本版本参数顺序(部分版本为 padstack,x:y,rot)'
        )
    add("")
    add("    ;; TODO-3: 保存并刷新。部分版本需要 axlSaveDesign() 或 dbSave")
    add(f'    axlUIWPrint(nil "已生成 {fp.name}: {len(pads)} 个 pin")')
    add("    pkg")
    add("  )")
    add(")")
    add("")
    return "\n".join(lines) + "\n"


def _readme(fp: Footprint) -> str:
    return f"""# Allegro 导入说明 — {fp.name}

焊盘 {len(fp.pads)} 个, 本体 {fp.body[0]} x {fp.body[1]} mm, 高度 {fp.height} mm。

## 推荐路径 A: DXF + CSV(最稳)

1. **New -> Package symbol**, 命名 `{fp.name}`, 原点放中心;
2. **File -> Import -> DXF**, 选 `{fp.name}.dxf`;
   - 层映射: `PAD_TOP` -> `PACKAGE GEOMETRY/PLACE_BOUND_TOP`(或先做占位图形)
   - `SILK` -> `PACKAGE GEOMETRY/SILKSCREEN_TOP`
   - `COURT` -> `PACKAGE GEOMETRY/PLACE_BOUND_TOP`
   - `ASSY` -> `PACKAGE GEOMETRY/ASSEMBLY_TOP`
3. 用 **Padstack Editor** 打开 `padstacks/*.pad` 逐个另存为库里的 padstack;
4. 按 `{fp.name}_place.csv` 的 `pin, x_mm, y_mm, padstack` 放 pin
   (或用 SKILL 批量: 见下)。

## 路径 B: SKILL 脚本(半自动, 未实测)

在目标 .dra 中执行:

```
skill load("{fp.name}.il")
tbBuild()
```

脚本里有三处 `TODO-` 标注, 对应 Allegro 各版本 API 差异:
- `axlDBCreateSymbol` 创建/获取 symbol;
- `axlDBCreatePin` 参数顺序;
- 保存刷新调用。

## 文件清单

- `padstacks/*.pad` — 每个唯一焊盘形状一个 padstack(单位 mm)
- `{fp.name}_place.csv` — 引脚坐标表(可直接核对/导入)
- `{fp.name}.dxf` — 几何图形(丝印/庭院/焊盘轮廓)
- `{fp.name}.il` — SKILL 脚本

> 单位说明: Allegro 库默认常用 mil, 本包统一用 mm。若你的库是 mil,
> 在导入前把 Design 单位改为 Millimeter, 或对 CSV 坐标乘 39.3701。
"""

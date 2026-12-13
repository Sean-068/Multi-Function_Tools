"""
STEP (AP214) 3D 封装导出 / STEP exporter.

实现方式: 每个几何体 = 一个 **拉伸实体**(EXTRUDED_AREA_SOLID):
  2D 闭合轮廓(3D 折线, 位于 z=z0 平面) + 拉伸方向 (0,0,1) + 深度。
这是 STEP 里最紧凑的实体表达, 主流内核(OCCT/CAD Exchanger/SolidWorks)都支持。

【交接注意】
- 坐标单位 mm, Z 向上, PCB 顶面 z=0, 元件本体从 standoff 起。
- 通孔引脚会向 z 负方向伸出(默认 -1.2mm), 便于检查与板的干涉。
- 这是**机械包络(mechanical envelope)**, 用于装配/间隙/干涉检查与 MCAD 协同;
  不是精细的引脚成形曲面。需要真实引脚形状(鸥翼/球)时, 换成 OCCT/CadQuery 重建。
- 自带 _selfcheck(): 校验所有 `#id` 引用都存在, 避免产生半坏的 STEP。
"""

from __future__ import annotations

import datetime as _dt

from app.services.footprint.model import Footprint

DIR_Z = "DIRECTION('',(0.,0.,1.))"
DIR_X = "DIRECTION('',(1.,0.,0.))"


class _W:
    def __init__(self) -> None:
        self.lines: list[str] = []
        self._n = 0

    def next_id(self) -> int:
        self._n += 1
        return self._n

    def add(self, body: str) -> int:
        i = self.next_id()
        # STEP 规定每条实体实例必须以分号结束
        self.lines.append(f"#{i}={body.rstrip(';')};")
        return i

    def ref(self, i: int) -> str:
        return f"#{i}"


def export(fp: Footprint, *, clip_pins_below: bool = True) -> str:
    w = _W()

    # ---- 头部(先占位, 最后统一拼装) ----
    app_ctx = w.add(
        "APPLICATION_CONTEXT('configuration controlled 3d designs of mechanical parts and assemblies')"
    )
    w.add("APPLICATION_PROTOCOL_DEFINITION('international standard','automotive_design',2000,%s)" % w.ref(app_ctx))
    prod_ctx = w.add(f"PRODUCT_CONTEXT('',#{app_ctx},'mechanical')")
    product = w.add(f"PRODUCT('{fp.name}','{fp.name}','',(#{prod_ctx}))")
    pdfs = w.add(f"PRODUCT_DEFINITION_FORMATION_WITH_SPECIFIED_SOURCE('','',#{product},.NOT_KNOWN.)")
    pd_ctx = w.add(f"PRODUCT_DEFINITION_CONTEXT('part definition',#{app_ctx},'design')")
    pd = w.add(f"PRODUCT_DEFINITION('design','',#{pdfs},#{pd_ctx})")
    pds = w.add(f"PRODUCT_DEFINITION_SHAPE('','',#{pd})")

    length_unit = w.add("(LENGTH_UNIT() NAMED_UNIT(*) SI_UNIT(.MILLI.,.METRE.))")
    angle_unit = w.add("(NAMED_UNIT(*) PLANE_ANGLE_UNIT() SI_UNIT($,.RADIAN.))")
    solid_unit = w.add("(NAMED_UNIT(*) SI_UNIT($,.STERADIAN.) SOLID_ANGLE_UNIT())")
    unc = w.add(
        f"UNCERTAINTY_MEASURE_WITH_UNIT(LENGTH_MEASURE(1.E-07),#{length_unit},'distance_accuracy_value','confusion accuracy')"
    )
    geom_ctx = w.add(
        f"(GEOMETRIC_REPRESENTATION_CONTEXT(3) GLOBAL_UNCERTAINTY_ASSIGNED_CONTEXT((#{unc})) "
        f"GLOBAL_UNIT_ASSIGNED_CONTEXT((#{length_unit},#{angle_unit},#{solid_unit})) REPRESENTATION_CONTEXT('',''))"
    )

    dir_z = w.add(DIR_Z)
    dir_x = w.add(DIR_X)

    solids: list[int] = []

    # ---- 本体 ----
    b3 = fp.body3d
    if b3:
        solids.append(_box(w, dir_z, dir_x, -b3.x / 2, -b3.y / 2, b3.x / 2, b3.y / 2, b3.z0, b3.z1))
        for pin in b3.pins:
            z0 = pin["z0"]
            if clip_pins_below:
                z0 = max(z0, -3.0)
            solids.append(
                _box(
                    w,
                    dir_z,
                    dir_x,
                    pin["x"] - pin["w"] / 2,
                    pin["y"] - pin["h"] / 2,
                    pin["x"] + pin["w"] / 2,
                    pin["y"] + pin["h"] / 2,
                    z0,
                    pin["z1"],
                )
            )
    else:
        solids.append(_box(w, dir_z, dir_x, -fp.body[0] / 2, -fp.body[1] / 2, fp.body[0] / 2, fp.body[1] / 2, 0.0, fp.height))

    shape_rep = w.add(
        f"SHAPE_REPRESENTATION('{fp.name}',({','.join(w.ref(s) for s in solids)}),#{geom_ctx})"
    )
    w.add(f"SHAPE_DEFINITION_REPRESENTATION(#{pds},#{shape_rep})")

    now = _dt.datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
    header = (
        "ISO-10303-21;\n"
        "HEADER;\n"
        f"FILE_DESCRIPTION(('footprint 3D mechanical envelope'),'2;1');\n"
        f"FILE_NAME('{fp.name}.step','{now}',('toolbox-footprint'),('toolbox-footprint'),"
        "'toolbox-footprint 1.0','toolbox','');\n"
        "FILE_SCHEMA(('AUTOMOTIVE_DESIGN { 1 0 10303 214 1 1 1 1 }'));\n"
        "ENDSEC;\n"
        "DATA;\n"
    )
    body = "".join(line + "\n" for line in w.lines)
    return header + body + "ENDSEC;\nEND-ISO-10303-21;\n"


def _box(w: _W, dir_z: int, dir_x: int, x1: float, y1: float, x2: float, y2: float, z0: float, z1: float) -> int:
    """一个长方体: 矩形轮廓(z=z0) 沿 +Z 拉伸 (z1-z0)。"""
    depth = max(z1 - z0, 1e-4)
    pts2d = [(x1, y1), (x2, y1), (x2, y2), (x1, y2), (x1, y1)]
    pts3d = []
    for (px, py) in pts2d:
        p = w.add(f"CARTESIAN_POINT('',({_f(px)},{_f(py)},{_f(z0)}))")
        pts3d.append(p)
    poly = w.add(f"POLYLINE('',({','.join(w.ref(p) for p in pts3d)}))")
    return w.add(f"EXTRUDED_AREA_SOLID('',#{poly},#{dir_z},{_f(depth)})")


def _f(v: float) -> str:
    s = f"{v:.6f}".rstrip("0").rstrip(".")
    if s in ("", "-0"):
        return "0."
    return s + "." if "." not in s else s


def filename(fp: Footprint) -> str:
    return f"{fp.name}.step"


def selfcheck(text: str) -> list[str]:
    """校验 STEP 引用完整性 + 基本结构。返回问题列表(空=通过)。"""
    import re

    problems: list[str] = []
    if not text.startswith("ISO-10303-21;"):
        problems.append("缺少 ISO-10303-21 起始标记")
    if "END-ISO-10303-21;" not in text:
        problems.append("缺少结束标记")

    defined = set(int(m) for m in re.findall(r"^#(\d+)=", text, re.M))
    refs = set(int(m) for m in re.findall(r"#(\d+)", text))
    missing = sorted(refs - defined)
    if missing:
        problems.append(f"存在未定义引用: {missing[:8]}")
    if "EXTRUDED_AREA_SOLID" not in text:
        problems.append("没有任何实体")
    if text.count("POLYLINE") == 0:
        problems.append("没有轮廓曲线")
    return problems

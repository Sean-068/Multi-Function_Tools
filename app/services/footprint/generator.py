"""
几何生成器 / footprint geometry builder.

输入 PackageSpec -> 输出 Footprint(焊盘+丝印+庭院+3D 包络)。

【改这里之前先读】
- 所有补偿量来自 ipc7351.py, 不要在几何函数里写死数字。
- 坐标系: X 右, Y 上, 原点中心。编号方向遵循 JEDEC/IPC 习惯:
  * 双列: 1 号脚在左下, 逆时针(下排左->右, 上排右->左)
  * 四边: 1 号脚在左上, 逆时针
  * BGA : A1 在左上, 行用字母(跳过 I/O/Q/S/X/Z), 列用数字
"""

from __future__ import annotations

import re

from app.services.footprint import ipc7351 as IPC
from app.services.footprint.model import Body3D, Footprint, Graphic, Pad
from app.services.footprint.spec import PackageSpec


class SpecError(ValueError):
    """参数不合法(用户可修正)。"""


# ---------------------------------------------------------------- entry
def build(spec: PackageSpec) -> Footprint:
    fam = (spec.family or "").upper()
    builders = {
        "CHIP": _chip,
        "SOIC": _dual,
        "QFP": _quad,
        "QFN": _qfn,
        "BGA": _bga,
        "DIP": _through_hole,
        "PIN_HEADER": _through_hole,
    }
    if fam not in builders:
        raise SpecError(f"不支持的封装族: {spec.family}。可选: {', '.join(builders)}")
    _validate(spec)
    if fam == "CHIP":
        spec.pin_count = 2  # 片式元件恒为两端子
    fp = builders[fam](spec)
    fp.name = _sanitize(spec.name) if spec.name else derive_name(spec)
    fp.description = f"{spec.family} · {spec.pin_count} pin · 密度 {spec.density}"
    _finalize(fp, spec)
    return fp


# ---------------------------------------------------------------- CHIP
def _chip(spec: PackageSpec) -> Footprint:
    toe, heel, side = IPC.get("chip", spec.density)
    length, width = spec.body_x, spec.body_y
    t = spec.effective_lead_length()

    pad_len = t + toe + heel
    pad_w = width + 2 * side
    cx = length / 2 + toe - pad_len / 2

    fp = Footprint(name="", body=(length, width), height=spec.height)
    for num, x in (("1", -cx), ("2", cx)):
        fp.pads.append(_pad(num, x, 0.0, pad_len, pad_w, spec, shape="roundrect"))
    _rect(fp, "silk", -length / 2, -width / 2, length / 2, width / 2)
    _rect(fp, "fab", -length / 2, -width / 2, length / 2, width / 2, width=0.05)
    fp.body3d = Body3D(x=length, y=width, z0=spec.standoff, z1=spec.height)
    fp.meta["land"] = {"toe": toe, "heel": heel, "side": side, "pad_len": pad_len, "pad_w": pad_w}
    fp.meta["pitch"] = 0.0
    return fp


# ---------------------------------------------------------------- 双列
def _dual(spec: PackageSpec) -> Footprint:
    toe, heel, side = IPC.get("gull_wing", spec.density)
    n = spec.pin_count
    counts = spec.pins_per_side
    if counts:
        if sum(counts) != n:
            raise SpecError(f"两侧引脚数之和({sum(counts)})与引脚总数({n})不一致")
        m_bottom, m_top = counts[0], counts[1]
    else:
        if n % 2:
            raise SpecError(f"引脚数 {n} 为奇数, 双列封装需为偶数; 异形请用「两侧引脚数」显式指定")
        m_bottom = m_top = n // 2

    span = spec.effective_span()
    pad_len = spec.lead_length + toe + heel
    pad_w = spec.lead_width + 2 * side
    cy = span / 2 + toe - pad_len / 2

    fp = Footprint(name="", body=(spec.body_x, spec.body_y), height=spec.height)

    # 下排: 左 -> 右, 1..m_bottom
    for i in range(m_bottom):
        x = _spread_x(i, m_bottom, spec.pitch)
        fp.pads.append(_pad(str(i + 1), x, -cy, pad_w, pad_len, spec))
    # 上排: 左 -> 右 对应 n..m_bottom+1 (逆时针)
    for i in range(m_top):
        x = _spread_x(i, m_top, spec.pitch)
        num = n - i
        fp.pads.append(_pad(str(num), x, cy, pad_w, pad_len, spec))

    _rect(fp, "silk", -spec.body_x / 2, -spec.body_y / 2, spec.body_x / 2, spec.body_y / 2)
    _rect(fp, "fab", -spec.body_x / 2, -spec.body_y / 2, spec.body_x / 2, spec.body_y / 2, width=0.05)
    _pin1_dot(fp, -spec.body_x / 2 + 0.45, -spec.body_y / 2 + 0.45)

    # 3D 引脚(海鸥翼): 从本体边缘伸到跨距端
    body_half = spec.body_y / 2
    tip = span / 2
    lead_h = max(tip - body_half, 0.2)
    for p in fp.pads:
        sign = 1 if p.y > 0 else -1
        fp.body3d_pin(_2d_pin(p.x, sign * (body_half + lead_h / 2), spec.lead_width, lead_h, spec.standoff, spec.standoff + 0.25))

    fp.meta["land"] = {"toe": toe, "heel": heel, "side": side, "pad_len": pad_len, "pad_w": pad_w}
    fp.meta["pitch"] = spec.pitch
    return fp


# ---------------------------------------------------------------- 四边
def _quad(spec: PackageSpec) -> Footprint:
    toe, heel, side = IPC.get("gull_wing", spec.density)
    n = spec.pin_count
    if n % 4:
        raise SpecError(f"四边封装引脚数需为 4 的倍数, 当前 {n}")
    k = n // 4

    span = spec.effective_span()
    pad_len = spec.lead_length + toe + heel
    pad_w = spec.lead_width + 2 * side
    c = span / 2 + toe - pad_len / 2  # 焊盘中心到原点距离

    fp = Footprint(name="", body=(spec.body_x, spec.body_y), height=spec.height)
    half_span_axis = spec.pitch * (k - 1) / 2

    for i in range(k):  # 左边: 上 -> 下, 1..k
        y = half_span_axis - i * spec.pitch
        fp.pads.append(_pad(str(i + 1), -c, y, pad_len, pad_w, spec))
    for i in range(k):  # 下边: 左 -> 右, k+1..2k
        x = -half_span_axis + i * spec.pitch
        fp.pads.append(_pad(str(k + 1 + i), x, -c, pad_w, pad_len, spec))
    for i in range(k):  # 右边: 下 -> 上, 2k+1..3k
        y = -half_span_axis + i * spec.pitch
        fp.pads.append(_pad(str(2 * k + 1 + i), c, y, pad_len, pad_w, spec))
    for i in range(k):  # 上边: 右 -> 左, 3k+1..4k
        x = half_span_axis - i * spec.pitch
        fp.pads.append(_pad(str(3 * k + 1 + i), x, c, pad_w, pad_len, spec))

    _rect(fp, "silk", -spec.body_x / 2, -spec.body_y / 2, spec.body_x / 2, spec.body_y / 2)
    _rect(fp, "fab", -spec.body_x / 2, -spec.body_y / 2, spec.body_x / 2, spec.body_y / 2, width=0.05)
    _pin1_dot(fp, -spec.body_x / 2 + 0.4, spec.body_y / 2 - 0.4)

    body_half = spec.body_y / 2
    lead_h = max(span / 2 - body_half, 0.2)
    for p in fp.pads:
        if abs(p.x) > abs(p.y):  # 左右边: 引脚沿 X 伸出
            sign = 1 if p.x > 0 else -1
            fp.body3d_pin(_2d_pin(sign * (body_half + lead_h / 2), p.y, lead_h, spec.lead_width, spec.standoff, spec.standoff + 0.25))
        else:  # 上下边
            sign = 1 if p.y > 0 else -1
            fp.body3d_pin(_2d_pin(p.x, sign * (body_half + lead_h / 2), spec.lead_width, lead_h, spec.standoff, spec.standoff + 0.25))

    fp.meta["land"] = {"toe": toe, "heel": heel, "side": side, "pad_len": pad_len, "pad_w": pad_w}
    fp.meta["pitch"] = spec.pitch
    return fp


# ---------------------------------------------------------------- 无引脚
def _qfn(spec: PackageSpec) -> Footprint:
    toe, heel, side = IPC.get("no_lead", spec.density)
    n = spec.pin_count
    sides = 4 if spec.sides != 2 else 2
    if n % sides:
        raise SpecError(f"引脚数 {n} 不能被 {sides} 边整除")
    k = n // sides

    terminal = spec.effective_lead_length()
    pad_len = terminal + toe
    pad_w = spec.lead_width + 2 * side
    # 无引脚焊盘相对本体略外扩(toe), 其余向内
    if sides == 4:
        c_x = spec.body_x / 2 + toe - pad_len / 2
        c_y = spec.body_y / 2 + toe - pad_len / 2
    else:
        c_x = spec.body_x / 2 + toe - pad_len / 2
        c_y = 0.0

    fp = Footprint(name="", body=(spec.body_x, spec.body_y), height=spec.height)

    if sides == 4:
        half = spec.pitch * (k - 1) / 2
        for i in range(k):
            fp.pads.append(_pad(str(i + 1), -c_x, half - i * spec.pitch, pad_len, pad_w, spec))
        for i in range(k):
            fp.pads.append(_pad(str(k + 1 + i), -half + i * spec.pitch, -c_y, pad_w, pad_len, spec))
        for i in range(k):
            fp.pads.append(_pad(str(2 * k + 1 + i), c_x, -half + i * spec.pitch, pad_len, pad_w, spec))
        for i in range(k):
            fp.pads.append(_pad(str(3 * k + 1 + i), half - i * spec.pitch, c_y, pad_w, pad_len, spec))
    else:  # DFN: 左右两排, 沿 Y 排布
        half = spec.pitch * (k - 1) / 2
        for i in range(k):
            fp.pads.append(_pad(str(i + 1), -c_x, half - i * spec.pitch, pad_len, pad_w, spec))
        for i in range(k):
            fp.pads.append(_pad(str(k + 1 + (k - 1 - i)), c_x, half - i * spec.pitch, pad_len, pad_w, spec))

    # 散热焊盘
    if spec.thermal_x > 0 and spec.thermal_y > 0:
        fp.pads.append(
            Pad(
                number="EP",
                x=0.0,
                y=0.0,
                w=spec.thermal_x,
                h=spec.thermal_y,
                shape="rect",
                layer="smd",
                paste=True,
                mask_margin=0.0,  # 散热焊盘通常与阻焊同窗, 由钢窗另开
            )
        )
        fp.meta["thermal"] = {"x": spec.thermal_x, "y": spec.thermal_y}

    _rect(fp, "silk", -spec.body_x / 2, -spec.body_y / 2, spec.body_x / 2, spec.body_y / 2)
    _rect(fp, "fab", -spec.body_x / 2, -spec.body_y / 2, spec.body_x / 2, spec.body_y / 2, width=0.05)
    _pin1_dot(fp, -spec.body_x / 2 + 0.35, spec.body_y / 2 - 0.35, r=0.13)

    fp.body3d = Body3D(x=spec.body_x, y=spec.body_y, z0=spec.standoff * 0.2, z1=spec.height)
    fp.meta["land"] = {"toe": toe, "heel": heel, "side": side, "pad_len": pad_len, "pad_w": pad_w}
    fp.meta["pitch"] = spec.pitch
    return fp


# ---------------------------------------------------------------- BGA
def _bga(spec: PackageSpec) -> Footprint:
    n = spec.pin_count
    rows, cols = spec.rows, spec.cols
    if not rows or not cols:
        rows, cols = _best_grid(n)
    if rows * cols < n:
        raise SpecError(f"阵列 {rows}×{cols} 容不下 {n} 个球")

    pad_d = spec.ball_diameter * IPC.ball_factor(spec.density)
    fp = Footprint(name="", body=(spec.body_x, spec.body_y), height=spec.height)
    labels = _bga_labels(rows)
    idx = 0
    for r in range(rows):
        for c in range(cols):
            idx += 1
            if idx > n:
                continue
            x = (c - (cols - 1) / 2) * spec.pitch
            y = ((rows - 1) / 2 - r) * spec.pitch
            fp.pads.append(
                Pad(
                    number=f"{labels[r]}{c + 1}",
                    x=round(x, 4),
                    y=round(y, 4),
                    w=round(pad_d, 4),
                    h=round(pad_d, 4),
                    shape="circle",
                    layer="smd",
                    mask_margin=spec.mask_margin,
                    corner_ratio=1.0,
                )
            )

    _rect(fp, "silk", -spec.body_x / 2, -spec.body_y / 2, spec.body_x / 2, spec.body_y / 2)
    _rect(fp, "fab", -spec.body_x / 2, -spec.body_y / 2, spec.body_x / 2, spec.body_y / 2, width=0.05)
    _pin1_dot(fp, -spec.body_x / 2 + 0.5, spec.body_y / 2 - 0.5)
    fp.body3d = Body3D(x=spec.body_x, y=spec.body_y, z0=0.0, z1=spec.height)
    fp.meta["land"] = {"pad_diameter": round(pad_d, 4), "ball": spec.ball_diameter}
    fp.meta["grid"] = {"rows": rows, "cols": cols}
    fp.meta["pitch"] = spec.pitch
    return fp


# ---------------------------------------------------------------- 通孔
def _through_hole(spec: PackageSpec) -> Footprint:
    n = spec.pin_count
    ann = IPC.annular(spec.density)
    drill_auto = spec.pin_width + IPC.drill_extra(spec.density)
    drill = spec.drill or drill_auto
    pad_d = drill + 2 * ann

    fp = Footprint(name="", body=(spec.body_x or 0.0, spec.body_y), height=spec.height)
    two_row = spec.row_spacing > 0

    if two_row:
        if n % 2:
            raise SpecError(f"双排通孔封装引脚数需为偶数, 当前 {n}")
        m = n // 2
        for i in range(m):  # 下排 1..m
            x = _spread_x(i, m, spec.pitch)
            fp.pads.append(_th_pad(str(i + 1), x, -spec.row_spacing / 2, pad_d, drill, spec, square=(i == 0)))
        for i in range(m):  # 上排 n..m+1
            x = _spread_x(i, m, spec.pitch)
            fp.pads.append(_th_pad(str(n - i), x, spec.row_spacing / 2, pad_d, drill, spec, square=False))
    else:
        for i in range(n):  # 单排
            x = _spread_x(i, n, spec.pitch)
            fp.pads.append(_th_pad(str(i + 1), x, 0.0, pad_d, drill, spec, square=(i == 0)))

    body_x = spec.body_x or ((n - 1) * spec.pitch + 2.54 if not two_row else (n // 2 - 1) * spec.pitch + 2.54)
    body_y = spec.body_y or spec.row_spacing or 2.54
    fp.body = (body_x, body_y)
    _rect(fp, "silk", -body_x / 2, -body_y / 2, body_x / 2, body_y / 2)
    _rect(fp, "fab", -body_x / 2, -body_y / 2, body_x / 2, body_y / 2, width=0.05)
    # 缺口(1 号脚端)
    notch = min(1.0, body_y / 2)
    fp.graphics.append(Graphic(kind="arc", layer="silk", width=0.12, cx=-body_x / 2 + notch, cy=0, r=notch))
    _pin1_dot(fp, -body_x / 2 + 0.6, -body_y / 2 + 0.6, r=0.15)

    # 3D: 引脚从板下 1.2mm 穿到本体
    for p in fp.pads:
        fp.body3d_pin(_2d_pin(p.x, p.y, spec.pin_width, spec.pin_width, -1.2, spec.standoff))
    fp.body3d = Body3D(x=body_x, y=body_y, z0=spec.standoff, z1=spec.height,
                       pins=fp.body3d.pins if fp.body3d else [])
    fp.meta["land"] = {"drill": drill, "pad_diameter": round(pad_d, 4), "annular": ann}
    fp.meta["pitch"] = spec.pitch
    return fp


# ---------------------------------------------------------------- helpers
def _pad(num: str, x: float, y: float, w: float, h: float, spec: PackageSpec, shape: str | None = None) -> Pad:
    return Pad(
        number=num,
        x=round(x, 4),
        y=round(y, 4),
        w=round(w, 4),
        h=round(h, 4),
        shape=shape or ("roundrect" if spec.pad_shape == "roundrect" else "rect"),
        layer="smd",
        paste=True,
        mask_margin=spec.mask_margin,
    )


def _th_pad(num: str, x: float, y: float, pad_d: float, drill: float, spec: PackageSpec, square: bool) -> Pad:
    return Pad(
        number=num,
        x=round(x, 4),
        y=round(y, 4),
        w=round(pad_d, 4),
        h=round(pad_d, 4),
        shape="rect" if square else "circle",
        layer="th",
        drill=round(drill, 3),
        paste=False,
        mask_margin=spec.mask_margin,
        corner_ratio=1.0,
    )


def _spread_x(i: int, count: int, pitch: float) -> float:
    return round((i - (count - 1) / 2) * pitch, 4)


def _rect(fp: Footprint, layer: str, x1: float, y1: float, x2: float, y2: float, width: float = 0.12) -> None:
    fp.graphics.append(Graphic(kind="rect", layer=layer, x1=round(x1, 4), y1=round(y1, 4), x2=round(x2, 4), y2=round(y2, 4), width=width))


def _pin1_dot(fp: Footprint, cx: float, cy: float, r: float = 0.18) -> None:
    fp.graphics.append(Graphic(kind="circle", layer="silk", cx=round(cx, 4), cy=round(cy, 4), r=r, filled=True, width=0.1))


def _2d_pin(x: float, y: float, w: float, h: float, z0: float, z1: float) -> dict[str, float]:
    return {"x": round(x, 4), "y": round(y, 4), "w": round(w, 4), "h": round(h, 4), "z0": z0, "z1": z1}


def _best_grid(n: int) -> tuple[int, int]:
    best = (n, 1)
    best_diff = n
    for r in range(1, n + 1):
        c = -(-n // r)
        diff = abs(r - c) + (r * c - n) * 2
        if diff < best_diff:
            best_diff = diff
            best = (r, c)
    return best


_BGA_SKIP = set("IOQSXZ")


def _bga_labels(rows: int) -> list[str]:
    out: list[str] = []
    letters = [c for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ" if c not in _BGA_SKIP]
    i = 0
    while len(out) < rows:
        prefix, rem = divmod(i, len(letters))
        out.append(("" if prefix == 0 else _alpha(prefix)) + letters[rem])
        i += 1
    return out


def _alpha(n: int) -> str:
    s = ""
    while n > 0:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


def _validate(spec: PackageSpec) -> None:
    if spec.pin_count <= 0:
        raise SpecError("引脚数必须大于 0")
    if spec.family != "CHIP" and spec.pitch <= 0:
        raise SpecError("引脚间距(pitch)必须大于 0")
    if spec.body_y <= 0:
        raise SpecError("本体 Y 尺寸必须大于 0")
    if spec.body_x <= 0 and spec.family != "PIN_HEADER":
        raise SpecError("本体 X 尺寸必须大于 0")
    if spec.density.upper() not in ("A", "B", "C"):
        raise SpecError("密度等级只能是 A/B/C")
    if spec.family == "SOIC" and spec.span and spec.span < spec.body_y:
        raise SpecError("跨距不能小于本体宽")
    if spec.family in ("QFP", "QFN") and spec.lead_width >= spec.pitch:
        raise SpecError("引脚宽不能大于等于引脚间距")


def _finalize(fp: Footprint, spec: PackageSpec) -> None:
    margin = IPC.courtyard_margin(spec.density)
    body_x, body_y = (fp.body[0] or spec.body_x), (fp.body[1] or spec.body_y)
    px1, py1, px2, py2 = fp.pad_bounds()
    bx1, by1, bx2, by2 = -body_x / 2, -body_y / 2, body_x / 2, body_y / 2
    x1 = min(px1, bx1) - margin
    y1 = min(py1, by1) - margin
    x2 = max(px2, bx2) + margin
    y2 = max(py2, by2) + margin
    fp.courtyard = (round(x1, 4), round(y1, 4), round(x2, 4), round(y2, 4))
    fp.graphics.append(
        Graphic(kind="rect", layer="courtyard", x1=round(x1, 4), y1=round(y1, 4), x2=round(x2, 4), y2=round(y2, 4), width=0.05)
    )
    if fp.body3d is None:
        fp.body3d = Body3D(x=body_x, y=body_y, z0=spec.standoff, z1=spec.height)
    else:
        fp.body3d.x, fp.body3d.y = body_x, body_y
        fp.body3d.z1 = spec.height

    fp.meta.update(
        {
            "family": spec.family,
            "density": spec.density.upper(),
            "pin_count": len(fp.pads),
            "spec": spec.to_dict(),
            "generator": "toolbox-footprint/1.0",
        }
    )
    fp.meta["warnings"] = _warnings(fp, spec)


def _warnings(fp: Footprint, spec: PackageSpec) -> list[str]:
    out: list[str] = []
    smd = [p for p in fp.pads if p.layer == "smd" and p.number != "EP"]
    if any(min(p.w, p.h) < 0.15 for p in smd):
        out.append("存在小于 0.15mm 的焊盘, 多数板厂做不出来, 建议改小密度或换封装")
    if spec.pitch > 0 and spec.family in ("SOIC", "QFP", "QFN"):
        gap = spec.pitch - spec.lead_width - 2 * IPC.get(
            "no_lead" if spec.family == "QFN" else "gull_wing", spec.density
        )[2]
        if gap < 0.1:
            out.append(f"相邻焊盘间距仅 {gap:.3f}mm, 低于 0.1mm 常见工艺极限, 请确认板厂能力")
    if spec.family == "QFN" and spec.thermal_x > 0:
        out.append("散热焊盘建议钢网开 50–70% 并分格, 整窗易产生空洞/立碑(本工具未自动切窗)")
    if spec.family == "BGA":
        out.append("BGA 焊盘按 NSMD(焊盘≥球径)生成, 若板厂要求 SMD 需减小焊盘并加大阻焊开窗")
    if spec.family == "SOIC" and spec.pins_per_side and spec.pin_count % 2:
        out.append("异形双排封装(SOT-23 类)已按指定两侧引脚数布置, 请核对 1 号脚位置")
    out.append("补偿常数是 IPC-7351 标称思路的工程近似, 量产前请对照 datasheet 推荐焊盘与自家 DFM 规则复核")
    return out


def _sanitize(name: str) -> str:
    return re.sub(r'[\\/:*?"<>|\s]+', "_", name.strip())[:80]


def derive_name(spec: PackageSpec) -> str:
    fam = spec.family.upper()
    if fam == "CHIP":
        base = f"CHIP-{_n(spec.body_x)}x{_n(spec.body_y)}mm"
    elif fam == "SOIC":
        base = f"SOIC-{spec.pin_count}_{_n(spec.body_y)}x{_n(spec.body_x)}mm_P{_n(spec.pitch)}mm"
    elif fam == "QFP":
        base = f"QFP-{spec.pin_count}_{_n(spec.body_x)}x{_n(spec.body_y)}mm_P{_n(spec.pitch)}mm"
    elif fam == "QFN":
        base = f"QFN-{spec.pin_count}_{_n(spec.body_x)}x{_n(spec.body_y)}mm_P{_n(spec.pitch)}mm"
    elif fam == "BGA":
        rows, cols = (spec.rows, spec.cols) if spec.rows and spec.cols else _best_grid(spec.pin_count)
        base = f"BGA-{spec.pin_count}_{_n(spec.body_x)}x{_n(spec.body_y)}mm_P{_n(spec.pitch)}mm"
    elif fam == "DIP":
        base = f"DIP-{spec.pin_count}_W{_n(spec.row_spacing)}mm"
    else:
        rows = 2 if spec.row_spacing > 0 else 1
        cols = spec.pin_count // rows
        base = f"HDR-{rows}x{cols}_P{_n(spec.pitch)}mm"
    return _sanitize(base)


def _n(v: float) -> str:
    s = f"{v:.4f}".rstrip("0").rstrip(".")
    return s or "0"

"""
封装几何规范模型 / canonical footprint model.

这是所有导出器的**唯一数据源**(Altium / Allegro / KiCad / STEP / SVG 都从这里读)。
好处: 新增一个导出格式 = 写一个函数遍历 Footprint, 不用碰几何算法。

坐标系: 单位 mm, X 向右, Y 向上, 原点在器件中心(与 Altium / Allegro 一致)。
KiCad 的 Y 轴方向相反, 由 kicad_mod 导出器负责取负。
"""

from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Any, Literal

PadShape = Literal["rect", "roundrect", "circle", "oval"]
Layer = Literal["smd", "th"]
GfxLayer = Literal["silk", "fab", "courtyard", "assy"]


@dataclass
class Pad:
    """一个焊盘。w/h 已经是最终 X/Y 尺寸(不做旋转补偿)。"""

    number: str
    x: float
    y: float
    w: float
    h: float
    shape: PadShape = "roundrect"
    layer: Layer = "smd"
    drill: float | None = None  # 通孔直径; smd 为 None
    rot: float = 0.0  # 仅用于异形(BGA 无旋转需求时保持 0)
    paste: bool = True
    mask_margin: float = 0.05  # 阻焊外扩(mm, 每边)
    corner_ratio: float = 0.25  # roundrect 圆角比例
    plated: bool = True

    @property
    def area(self) -> float:
        return self.w * self.h

    def bounds(self) -> tuple[float, float, float, float]:
        return (self.x - self.w / 2, self.y - self.h / 2, self.x + self.w / 2, self.y + self.h / 2)


@dataclass
class Graphic:
    """非焊盘的图形: 丝印/装配/庭院。"""

    kind: Literal["line", "rect", "circle", "arc"]
    layer: GfxLayer
    width: float = 0.12
    x1: float = 0.0
    y1: float = 0.0
    x2: float = 0.0
    y2: float = 0.0
    cx: float = 0.0
    cy: float = 0.0
    r: float = 0.0
    filled: bool = False


@dataclass
class Body3D:
    """3D 本体: 长方体 + 可选引脚块。

    z 以 PCB 顶面为 0(Altium/STEP 均为 Z 向上)。
    """

    x: float
    y: float
    z0: float = 0.05  # 站立高度(standoff)
    z1: float = 1.0
    pins: list[dict[str, float]] = field(default_factory=list)  # {x,y,w,h,z0,z1}


@dataclass
class Footprint:
    name: str
    description: str = ""
    pads: list[Pad] = field(default_factory=list)
    graphics: list[Graphic] = field(default_factory=list)
    courtyard: tuple[float, float, float, float] = (0.0, 0.0, 0.0, 0.0)
    body: tuple[float, float] = (0.0, 0.0)  # 本体 X/Y 尺寸
    height: float = 1.0
    body3d: Body3D | None = None
    meta: dict[str, Any] = field(default_factory=dict)
    units: str = "mm"

    # ------------------------------------------------------------ helpers
    def pad_bounds(self) -> tuple[float, float, float, float]:
        xs = [p.bounds() for p in self.pads]
        if not xs:
            return (-1.0, -1.0, 1.0, 1.0)
        return (
            min(b[0] for b in xs),
            min(b[1] for b in xs),
            max(b[2] for b in xs),
            max(b[3] for b in xs),
        )

    def pad_count(self) -> int:
        return len(self.pads)

    def body3d_pin(self, pin: dict[str, float]) -> None:
        """追加一个 3D 引脚块(生成器内部用)。"""
        if self.body3d is None:
            self.body3d = Body3D(x=self.body[0], y=self.body[1], z0=0.05, z1=self.height)
        self.body3d.pins.append(pin)

    def to_dict(self) -> dict:
        d = asdict(self)
        d["pad_count"] = len(self.pads)
        return d

    def summary(self) -> dict:
        x1, y1, x2, y2 = self.pad_bounds()
        return {
            "name": self.name,
            "pad_count": len(self.pads),
            "body": {"x": round(self.body[0], 3), "y": round(self.body[1], 3), "height": round(self.height, 3)},
            "pad_area_mm2": round(sum(p.area for p in self.pads), 3),
            "extent": {"x1": round(x1, 3), "y1": round(y1, 3), "x2": round(x2, 3), "y2": round(y2, 3)},
            "text": self.description,
        }

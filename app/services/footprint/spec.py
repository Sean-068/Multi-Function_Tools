"""
封装参数定义 / package spec + presets + UI field schema.

【设计要点】FIELD_SPECS 不只给后端校验用, 也是**前端表单的渲染源**:
前端拉 /api/footprint/families 拿到字段定义后动态生成输入框。
新增一个封装族时, 只需在这里补几何算法 + 字段声明, 前端零改动。
"""

from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Any


@dataclass
class PackageSpec:
    family: str = "SOIC"
    pin_count: int = 8
    pitch: float = 1.27
    body_x: float = 4.9  # 本体 X 尺寸(引脚排布方向)
    body_y: float = 3.9  # 本体 Y 尺寸
    height: float = 1.75

    # 引脚尺寸
    lead_width: float = 0.6  # b
    lead_length: float = 1.05  # L
    span: float = 6.0  # 引脚顶端跨距(tip-to-tip); 0 = body_y + 2*lead_length

    # 无引脚(QFN/DFN)
    terminal_length: float = 0.0  # 端头长度, 0 = 用 lead_length
    thermal_x: float = 0.0
    thermal_y: float = 0.0

    # BGA
    ball_diameter: float = 0.45
    rows: int = 0
    cols: int = 0

    # 通孔
    drill: float = 0.0  # 0 = 自动按引脚宽度推算
    row_spacing: float = 0.0  # 双排间距(DIP 7.62 / 2.54 排针)
    pin_width: float = 0.5  # 通孔引脚截面宽(用于推算钻孔)

    # 通用
    density: str = "B"
    sides: int = 4  # QFN/DFN 用 2 或 4
    pins_per_side: list[int] | None = None  # 双排异形(SOT-23 = [2,1])
    pad_shape: str = "roundrect"
    mask_margin: float = 0.05
    standoff: float = 0.05
    name: str = ""

    def to_dict(self) -> dict:
        return asdict(self)

    def effective_lead_length(self) -> float:
        return self.terminal_length or self.lead_length

    def effective_span(self) -> float:
        if self.span > 0:
            return self.span
        return self.body_y + 2 * self.lead_length


# ---------------------------------------------------------------- 字段声明
_NUM = "number"
_INT = "int"

_COMMON_TAIL = [
    {"key": "density", "label": "密度等级", "type": "select", "default": "B",
     "options": [{"value": "A", "label": "A 宽松"}, {"value": "B", "label": "B 标称(推荐)"}, {"value": "C", "label": "C 紧凑"}],
     "help": "影响 toe/heel/side 补偿量与庭院大小"},
    {"key": "mask_margin", "label": "阻焊外扩", "unit": "mm", "type": _NUM, "default": 0.05, "advanced": True},
]

FIELD_SPECS: dict[str, dict[str, Any]] = {
    "CHIP": {
        "label": "片式元件 (电阻/电容/电感)",
        "desc": "两端子贴片, 如 0402/0603/0805/1206/2512、钽电容 CASE-A~D",
        "fields": [
            {"key": "body_x", "label": "本体长 (L)", "unit": "mm", "type": _NUM, "required": True, "default": 1.6},
            {"key": "body_y", "label": "本体宽 (W)", "unit": "mm", "type": _NUM, "required": True, "default": 0.8},
            {"key": "lead_length", "label": "端头金属化长度", "unit": "mm", "type": _NUM, "required": True, "default": 0.3},
            {"key": "height", "label": "高度 (T)", "unit": "mm", "type": _NUM, "default": 0.55},
            {"key": "pin_count", "label": "焊端数", "type": _INT, "default": 2, "readonly": True},
            *_COMMON_TAIL,
        ],
    },
    "SOIC": {
        "label": "双列鸥翼 (SOP/SOIC/TSSOP/SSOP/SOT-23)",
        "desc": "两排海鸥翼引脚; 支持不等排(SOT-23 的 [2,1])",
        "fields": [
            {"key": "pin_count", "label": "引脚总数", "unit": "个", "type": _INT, "required": True, "default": 8},
            {"key": "pitch", "label": "引脚间距 e", "unit": "mm", "type": _NUM, "required": True, "default": 1.27},
            {"key": "body_x", "label": "本体长 (D)", "unit": "mm", "type": _NUM, "required": True, "default": 4.9},
            {"key": "body_y", "label": "本体宽 (E)", "unit": "mm", "type": _NUM, "required": True, "default": 3.9},
            {"key": "lead_width", "label": "引脚宽 b", "unit": "mm", "type": _NUM, "required": True, "default": 0.6},
            {"key": "lead_length", "label": "引脚长 L", "unit": "mm", "type": _NUM, "required": True, "default": 1.05},
            {"key": "span", "label": "跨距(顶端到顶端)", "unit": "mm", "type": _NUM, "default": 6.0,
             "help": "datasheet 里的 E1+2L 或 \"span\" 值; 留 0 则按本体+2×引脚长估算"},
            {"key": "height", "label": "高度 A", "unit": "mm", "type": _NUM, "default": 1.75},
            {"key": "pins_per_side", "label": "两侧引脚数", "type": "int_list", "default": None, "advanced": True,
             "help": "仅异形封装用, 如 SOT-23 填 2,1; 常规留空即自动均分"},
            *_COMMON_TAIL,
        ],
    },
    "QFP": {
        "label": "四边鸥翼 (LQFP/TQFP/QFP)",
        "desc": "四边海鸥翼, 逆时针编号, 1 号脚在左上",
        "fields": [
            {"key": "pin_count", "label": "引脚总数", "unit": "个", "type": _INT, "required": True, "default": 48},
            {"key": "pitch", "label": "引脚间距 e", "unit": "mm", "type": _NUM, "required": True, "default": 0.5},
            {"key": "body_x", "label": "本体 X", "unit": "mm", "type": _NUM, "required": True, "default": 7.0},
            {"key": "body_y", "label": "本体 Y", "unit": "mm", "type": _NUM, "required": True, "default": 7.0},
            {"key": "lead_width", "label": "引脚宽 b", "unit": "mm", "type": _NUM, "required": True, "default": 0.3},
            {"key": "lead_length", "label": "引脚长 L", "unit": "mm", "type": _NUM, "required": True, "default": 0.6},
            {"key": "span", "label": "跨距(顶端到顶端)", "unit": "mm", "type": _NUM, "default": 9.0},
            {"key": "height", "label": "高度 A", "unit": "mm", "type": _NUM, "default": 1.6},
            *_COMMON_TAIL,
        ],
    },
    "QFN": {
        "label": "无引脚 (QFN/DFN/SON)",
        "desc": "底部端子 + 可选散热焊盘; sides=2 即 DFN",
        "fields": [
            {"key": "pin_count", "label": "引脚总数", "unit": "个", "type": _INT, "required": True, "default": 32},
            {"key": "pitch", "label": "引脚间距 e", "unit": "mm", "type": _NUM, "required": True, "default": 0.5},
            {"key": "body_x", "label": "本体 X", "unit": "mm", "type": _NUM, "required": True, "default": 5.0},
            {"key": "body_y", "label": "本体 Y", "unit": "mm", "type": _NUM, "required": True, "default": 5.0},
            {"key": "lead_width", "label": "端子宽 b", "unit": "mm", "type": _NUM, "required": True, "default": 0.25},
            {"key": "terminal_length", "label": "端子长 L", "unit": "mm", "type": _NUM, "required": True, "default": 0.4},
            {"key": "thermal_x", "label": "散热焊盘 X", "unit": "mm", "type": _NUM, "default": 3.1},
            {"key": "thermal_y", "label": "散热焊盘 Y", "unit": "mm", "type": _NUM, "default": 3.1},
            {"key": "sides", "label": "端子边数", "type": "select", "default": 4,
             "options": [{"value": 4, "label": "4 边 (QFN)"}, {"value": 2, "label": "2 边 (DFN)"}]},
            {"key": "height", "label": "高度 A", "unit": "mm", "type": _NUM, "default": 0.9},
            *_COMMON_TAIL,
        ],
    },
    "BGA": {
        "label": "球栅阵列 (BGA/CSP/WLCSP)",
        "desc": "JEDEC 编号: 行 A,B,C…(跳过 I/O/Q/S/X/Z), 列 1,2,3…",
        "fields": [
            {"key": "pin_count", "label": "球数", "unit": "个", "type": _INT, "required": True, "default": 64},
            {"key": "pitch", "label": "球间距 e", "unit": "mm", "type": _NUM, "required": True, "default": 0.8},
            {"key": "ball_diameter", "label": "球径", "unit": "mm", "type": _NUM, "required": True, "default": 0.45},
            {"key": "body_x", "label": "本体 X", "unit": "mm", "type": _NUM, "required": True, "default": 8.0},
            {"key": "body_y", "label": "本体 Y", "unit": "mm", "type": _NUM, "required": True, "default": 8.0},
            {"key": "rows", "label": "行数", "type": _INT, "default": 0, "help": "留 0 自动取最接近的正方形阵列"},
            {"key": "cols", "label": "列数", "type": _INT, "default": 0},
            {"key": "height", "label": "高度 A", "unit": "mm", "type": _NUM, "default": 1.0},
            *_COMMON_TAIL,
        ],
    },
    "DIP": {
        "label": "双列直插 (DIP/SKILL 通孔)",
        "desc": "通孔封装, 1 号脚为方焊盘, 带缺口丝印",
        "fields": [
            {"key": "pin_count", "label": "引脚总数", "unit": "个", "type": _INT, "required": True, "default": 8},
            {"key": "pitch", "label": "引脚间距 e", "unit": "mm", "type": _NUM, "required": True, "default": 2.54},
            {"key": "row_spacing", "label": "两排间距", "unit": "mm", "type": _NUM, "required": True, "default": 7.62},
            {"key": "body_x", "label": "本体长 (D)", "unit": "mm", "type": _NUM, "required": True, "default": 9.4},
            {"key": "body_y", "label": "本体宽 (E)", "unit": "mm", "type": _NUM, "required": True, "default": 6.4},
            {"key": "pin_width", "label": "引脚截面宽", "unit": "mm", "type": _NUM, "default": 0.5},
            {"key": "drill", "label": "钻孔直径", "unit": "mm", "type": _NUM, "default": 0,
             "help": "留 0 按引脚宽 + 密度余量自动取标准钻头"},
            {"key": "height", "label": "高度 A", "unit": "mm", "type": _NUM, "default": 3.3},
            *_COMMON_TAIL,
        ],
    },
    "PIN_HEADER": {
        "label": "排针 / 排母",
        "desc": "通孔排针, 支持单排(row_spacing=0)与双排",
        "fields": [
            {"key": "pin_count", "label": "引脚总数", "unit": "个", "type": _INT, "required": True, "default": 4},
            {"key": "pitch", "label": "间距", "unit": "mm", "type": _NUM, "required": True, "default": 2.54},
            {"key": "row_spacing", "label": "两排间距", "unit": "mm", "type": _NUM, "default": 0,
             "help": "单排填 0; 双排 2.54mm 填 2.54"},
            {"key": "pin_width", "label": "引脚截面宽", "unit": "mm", "type": _NUM, "default": 0.64},
            {"key": "drill", "label": "钻孔直径", "unit": "mm", "type": _NUM, "default": 1.0},
            {"key": "body_x", "label": "本体长", "unit": "mm", "type": _NUM, "default": 0,
             "help": "留 0 按 (pin_count-1)*pitch + 2.54 估算"},
            {"key": "body_y", "label": "本体宽", "unit": "mm", "type": _NUM, "default": 2.54},
            {"key": "height", "label": "高度", "unit": "mm", "type": _NUM, "default": 8.5},
            *_COMMON_TAIL,
        ],
    },
}


# ---------------------------------------------------------------- 预设
def _p(family: str, name: str, **kw) -> dict:
    d = PackageSpec(family=family).to_dict()
    d.update(kw)
    d["name"] = name
    if family == "CHIP":
        d["pin_count"] = 2  # 片式元件固定两个焊端, 避免预设漏填导致元数据不一致
    return d


PRESETS: list[dict] = [
    # 片式
    _p("CHIP", "R0402", body_x=1.0, body_y=0.5, lead_length=0.2, height=0.35),
    _p("CHIP", "R0603", body_x=1.6, body_y=0.8, lead_length=0.3, height=0.55),
    _p("CHIP", "R0805", body_x=2.0, body_y=1.25, lead_length=0.35, height=0.6),
    _p("CHIP", "R1206", body_x=3.2, body_y=1.6, lead_length=0.4, height=0.6),
    _p("CHIP", "R2512", body_x=6.3, body_y=3.2, lead_length=0.5, height=0.7),
    _p("CHIP", "CASE-A-TANT", body_x=3.2, body_y=1.6, lead_length=0.4, height=1.6),
    # 双列
    _p("SOIC", "SOT-23", pin_count=3, pitch=0.95, body_x=2.9, body_y=1.3, lead_width=0.5,
       lead_length=0.6, span=2.4, height=1.1, pins_per_side=[2, 1]),
    _p("SOIC", "SOIC-8_3.9x4.9mm_P1.27mm", pin_count=8, pitch=1.27, body_x=4.9, body_y=3.9,
       lead_width=0.6, lead_length=1.05, span=6.0, height=1.75),
    _p("SOIC", "SOIC-14_3.9x8.65mm_P1.27mm", pin_count=14, pitch=1.27, body_x=8.65, body_y=3.9,
       lead_width=0.6, lead_length=1.05, span=6.0, height=1.75),
    _p("SOIC", "SOIC-16_3.9x9.9mm_P1.27mm", pin_count=16, pitch=1.27, body_x=9.9, body_y=3.9,
       lead_width=0.6, lead_length=1.05, span=6.0, height=1.75),
    _p("SOIC", "TSSOP-20_4.4x6.5mm_P0.65mm", pin_count=20, pitch=0.65, body_x=6.5, body_y=4.4,
       lead_width=0.25, lead_length=0.6, span=6.4, height=1.2),
    _p("SOIC", "SSOP-28_5.3x10.2mm_P0.65mm", pin_count=28, pitch=0.65, body_x=10.2, body_y=5.3,
       lead_width=0.3, lead_length=0.75, span=7.8, height=2.0),
    # 四边
    _p("QFP", "LQFP-32_7x7mm_P0.8mm", pin_count=32, pitch=0.8, body_x=7.0, body_y=7.0,
       lead_width=0.45, lead_length=0.6, span=9.0, height=1.6),
    _p("QFP", "LQFP-48_7x7mm_P0.5mm", pin_count=48, pitch=0.5, body_x=7.0, body_y=7.0,
       lead_width=0.3, lead_length=0.6, span=9.0, height=1.6),
    _p("QFP", "LQFP-64_10x10mm_P0.5mm", pin_count=64, pitch=0.5, body_x=10.0, body_y=10.0,
       lead_width=0.3, lead_length=0.75, span=12.0, height=1.6),
    _p("QFP", "TQFP-100_14x14mm_P0.5mm", pin_count=100, pitch=0.5, body_x=14.0, body_y=14.0,
       lead_width=0.3, lead_length=0.75, span=16.0, height=1.6),
    # 无引脚
    _p("QFN", "QFN-32_5x5mm_P0.5mm", pin_count=32, pitch=0.5, body_x=5.0, body_y=5.0,
       lead_width=0.25, terminal_length=0.4, thermal_x=3.1, thermal_y=3.1, height=0.9),
    _p("QFN", "QFN-48_7x7mm_P0.5mm", pin_count=48, pitch=0.5, body_x=7.0, body_y=7.0,
       lead_width=0.3, terminal_length=0.4, thermal_x=5.15, thermal_y=5.15, height=0.9),
    _p("QFN", "DFN-8_2x2mm_P0.5mm", pin_count=8, pitch=0.5, body_x=2.0, body_y=2.0, sides=2,
       lead_width=0.25, terminal_length=0.35, thermal_x=1.2, thermal_y=0.6, height=0.75),
    _p("QFN", "DFN-8_3x3mm_P0.5mm", pin_count=8, pitch=0.5, body_x=3.0, body_y=3.0, sides=2,
       lead_width=0.25, terminal_length=0.4, thermal_x=1.6, thermal_y=2.3, height=0.9),
    # BGA
    _p("BGA", "BGA-64_8x8mm_P0.8mm", pin_count=64, pitch=0.8, ball_diameter=0.45,
       body_x=8.0, body_y=8.0, rows=8, cols=8, height=1.0),
    _p("BGA", "BGA-196_14x14mm_P0.65mm", pin_count=196, pitch=0.65, ball_diameter=0.35,
       body_x=14.0, body_y=14.0, rows=14, cols=14, height=1.4),
    _p("BGA", "WLCSP-36_3x3mm_P0.4mm", pin_count=36, pitch=0.4, ball_diameter=0.25,
       body_x=3.0, body_y=3.0, rows=6, cols=6, height=0.5),
    # 通孔
    _p("DIP", "DIP-8_W7.62mm", pin_count=8, pitch=2.54, row_spacing=7.62, body_x=9.4,
       body_y=6.4, pin_width=0.5, height=3.3),
    _p("DIP", "DIP-16_W7.62mm", pin_count=16, pitch=2.54, row_spacing=7.62, body_x=19.3,
       body_y=6.4, pin_width=0.5, height=3.3),
    _p("PIN_HEADER", "HDR-1x4_P2.54mm", pin_count=4, pitch=2.54, row_spacing=0,
       pin_width=0.64, drill=1.0, body_x=0, body_y=2.54, height=8.5),
    _p("PIN_HEADER", "HDR-2x5_P2.54mm", pin_count=10, pitch=2.54, row_spacing=2.54,
       pin_width=0.64, drill=1.0, body_x=12.7, body_y=5.08, height=8.5),
]


def preset_by_name(name: str) -> dict | None:
    for p in PRESETS:
        if p["name"] == name:
            return p
    return None


def families() -> list[dict]:
    out = []
    for key, meta in FIELD_SPECS.items():
        out.append(
            {
                "family": key,
                "label": meta["label"],
                "desc": meta["desc"],
                "fields": meta["fields"],
                "presets": [
                    {"name": p["name"], "family": p["family"]}
                    for p in PRESETS
                    if p["family"] == key
                ],
            }
        )
    return out

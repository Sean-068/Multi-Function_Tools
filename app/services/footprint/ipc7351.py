"""
IPC-7351 焊盘补偿常数 / land pattern constants.

⚠️ 重要声明(也是交接必读):
下面的常数是**依据 IPC-7351B「标称(nominal)」思路整理的工程近似值**, 按密度等级
(Least=A / Nominal=B / Most=C) 给出 toe/heel/side 补偿量, 用于自动生成可用的
起始封装。它不是标准原文的逐字复刻(标准原文受版权保护), 也不能替代:
  - 你所用板厂的工艺能力(最小线宽/间距/阻焊桥);
  - 器件 datasheet 给出的 **Recommended Land Pattern**(有的话应以它为准);
  - 量产前的 DFM 检查。

因此在生成结果的 `warnings` 里会明确提示, 且所有常数都集中在 DENSITY 常量里,
想按自家工艺调, 只改这一处即可。
"""

from __future__ import annotations

# (toe, heel, side) 单位 mm
DENSITY: dict[str, dict[str, tuple[float, float, float]]] = {
    # 海鸥翼引脚: SOIC / SOP / TSSOP / QFP / SOT
    "gull_wing": {
        "A": (0.55, 0.45, 0.05),
        "B": (0.35, 0.35, 0.03),
        "C": (0.15, 0.25, 0.01),
    },
    # 无引脚: QFN / DFN / SON
    "no_lead": {
        "A": (0.20, 0.10, 0.05),
        "B": (0.15, 0.05, 0.03),
        "C": (0.10, 0.00, 0.01),
    },
    # 片式元件: 电阻/电容/电感(端头金属化)
    "chip": {
        "A": (0.50, 0.50, 0.05),
        "B": (0.35, 0.35, 0.03),
        "C": (0.20, 0.20, 0.01),
    },
    # 焊球(BGA/CSP): 焊盘直径 = 球径 × 系数 (NSMD 常用 1.0)
    "ball_factor": {"A": 1.00, "B": 0.95, "C": 0.90},
    # 通孔: 单边环宽(mm)
    "annular": {"A": 0.50, "B": 0.35, "C": 0.25},
    # 通孔: 钻孔相对引脚直径的余量(mm)
    "drill_extra": {"A": 0.25, "B": 0.20, "C": 0.15},
    # 庭院( Courtyard )相对焊盘外扩(mm)
    "courtyard": {"A": 0.50, "B": 0.25, "C": 0.10},
}

DENSITY_LABELS = {
    "A": "A · 最宽松(适合手工/波峰焊/低密度板)",
    "B": "B · 标称(推荐, 兼顾密度与可制造性)",
    "C": "C · 最紧凑(高密度板, 需确认板厂能力)",
}

# 标准钻孔规格(通孔优先取标准钻头)
DRILL_TABLE = [
    0.20, 0.25, 0.30, 0.35, 0.40, 0.45, 0.50, 0.55, 0.60, 0.65, 0.70, 0.75, 0.80,
    0.85, 0.90, 0.95, 1.00, 1.10, 1.20, 1.30, 1.40, 1.50, 1.60, 1.80, 2.00, 2.30, 2.50,
    3.00, 3.20, 3.50, 4.00,
]

MIN_PAD = {"smd": 0.20, "th_annular": 0.10}  # 最小焊盘/环宽, 用于生成 warnings


def get(style: str, density: str) -> tuple[float, float, float]:
    d = DENSITY.get(style, DENSITY["gull_wing"])
    return d.get(density.upper(), d["B"])


def courtyard_margin(density: str) -> float:
    return DENSITY["courtyard"].get(density.upper(), 0.25)


def ball_factor(density: str) -> float:
    return DENSITY["ball_factor"].get(density.upper(), 0.95)


def annular(density: str) -> float:
    return DENSITY["annular"].get(density.upper(), 0.35)


def drill_extra(density: str) -> float:
    return DENSITY["drill_extra"].get(density.upper(), 0.20)


def nearest_drill(d: float) -> float:
    """向上取最近的标准化钻头, 避免非标钻孔加价。"""
    for v in DRILL_TABLE:
        if v >= d - 1e-9:
            return v
    return round(d + 0.1, 2)

# 封装引擎：算法、约定与格式说明

## 1. 数据模型

`services/footprint/model.py`

```
Footprint
 ├─ pads: list[Pad]          焊盘（number, x, y, w, h, shape, layer, drill, mask_margin…）
 ├─ graphics: list[Graphic]  非焊盘图形（silk / fab / courtyard 的线、矩形、圆、弧）
 ├─ courtyard: (x1,y1,x2,y2)
 ├─ body: (X, Y)             本体尺寸
 ├─ height: float            本体高度
 ├─ body3d: Body3D           3D 包络（长方体 + 引脚块列表）
 └─ meta: dict               spec 原始参数、补偿量、warnings、generator 版本
```

坐标约定：**单位 mm，原点在器件中心，X 向右，Y 向上**（与 Altium / Allegro 一致）。

**所有导出器只读这个模型**。新增格式不要重算几何。

## 2. IPC-7351 补偿

`ipc7351.py` 的 `DENSITY` 表按 "引脚类型 × 密度等级" 给 `(toe, heel, side)`：

| 引脚类型 | 适用 | A(宽松) | B(标称) | C(紧凑) |
| --- | --- | --- | --- | --- |
| gull_wing | SOIC/SOP/TSSOP/QFP/SOT | 0.55 / 0.45 / 0.05 | 0.35 / 0.35 / 0.03 | 0.15 / 0.25 / 0.01 |
| no_lead | QFN/DFN/SON | 0.20 / 0.10 / 0.05 | 0.15 / 0.05 / 0.03 | 0.10 / 0.00 / 0.01 |
| chip | 电阻/电容/电感 | 0.50 / 0.50 / 0.05 | 0.35 / 0.35 / 0.03 | 0.20 / 0.20 / 0.01 |
| ball_factor | BGA/CSP | 1.00 | 0.95 | 0.90 |
| annular | 通孔环宽 | 0.50 | 0.35 | 0.25 |
| drill_extra | 钻孔余量 | 0.25 | 0.20 | 0.15 |
| courtyard | 庭院外扩 | 0.50 | 0.25 | 0.10 |

> ⚠️ 这些是**依据 IPC-7351 标称思路整理的工程近似值**，不是标准原文的逐字复刻
> （标准文本受版权保护）。用途是给出一个合理起点，量产前必须按 datasheet 的
> Recommended Land Pattern 与实际板厂能力复核。要按自家工艺调，只改这张表。

**几何公式**

设 `(toe, heel, side) = DENSITY[引脚类型][密度]`：

- **CHIP**
  - `pad_len = t + toe + heel`（t = 端头金属化长度）
  - `pad_w = W + 2·side`
  - `cx = L/2 + toe − pad_len/2`（焊盘中心到原点距离）
- **双列（SOIC 等）**
  - `span = 跨距(tip-to-tip)`，默认 `E + 2·L`
  - `pad_len_y = L + toe + heel`，`pad_w_x = b + 2·side`
  - `cy = span/2 + toe − pad_len_y/2`
  - `x_i = (i − (m−1)/2)·pitch`
- **四边（QFP）**
  - `k = n/4`，`pad_len = L + toe + heel`
  - `c = span/2 + toe − pad_len/2`
  - 左/右边焊盘：宽 = `pad_len`（沿 X），高 = `b+2·side`；上/下边反之
- **无引脚（QFN/DFN）**
  - `pad_len = terminal + toe`，`pad_w = b + 2·side`
  - `c = body/2 + toe − pad_len/2`（焊盘相对本体略微外扩，其余向内）
  - 散热盘 `EP` 独立一个 Pad，`mask_margin=0`
- **BGA**
  - `pad_d = ball · ball_factor`
  - 网格居中，行标签跳过 `I/O/Q/S/X/Z`（JEDEC）
- **通孔（DIP/排针）**
  - `drill = 指定值 或 pin_width + drill_extra`，并向上取最近的 `DRILL_TABLE` 标准钻头
  - `pad_d = drill + 2·annular`；1 号脚为方形焊盘
- **庭院** = `(焊盘包围盒 ∪ 本体) + courtyard_margin`

## 3. 编号与朝向约定

| 族 | 1 号脚位置 | 编号方向 |
| --- | --- | --- |
| 双列（SOIC/SOT） | 左下 | 逆时针：下排左→右 1..m，上排右→左 m+1..n |
| 四边（QFP/QFN） | 左上 | 逆时针：左边上→下 1..k，下边左→右，右边下→上，上边右→左 |
| 通孔双列（DIP） | 左下（方形焊盘） | 同双列 |
| BGA | 左上 A1 | 行字母 × 列数字 |

> 双列"1 号脚在左下"与 Altium 的 IPC 向导一致；KiCad 官方库习惯放在左上，
> 属**约定差异**（相当于整体旋转 180°），不影响网表连通性，但对比时别误判。
> 丝印上的红点/小圆点就是 1 号脚标记，预览里也会显示。

## 4. 预设与字段 schema

- `spec.FIELD_SPECS` 定义每个族的字段（key / 标签 / 单位 / 类型 / 默认值 / 帮助文本），
  **前端据此动态渲染表单**，所以新增字段不用改前端。
- `spec.PRESETS` 是 27 个常用封装（0402~2512、SOT-23、SOIC/TSSOP/SSOP、
  LQFP-32/48/64、TQFP-100、QFN-32/48、DFN-8、BGA-64/196、WLCSP-36、DIP-8/16、排针）。
- 命名风格沿用 KiCad：`SOIC-8_3.9x4.9mm_P1.27mm`（`E×D`，注意是**宽×长**）。

## 5. 导出格式细节

### 5.1 KiCad `.kicad_mod`（v6/7/8 语法）

- **Y 取负**：KiCad footprint 坐标系 Y 向下，模型 Y 向上，导出时统一取负（几何不变，只是表达）。
- 层：`F.Cu / F.Paste / F.Mask`；通孔用 `*.Cu / *.Mask` + `(drill …)`。
- 庭院 `F.CrtYd`，装配 `F.Fab`，丝印 `F.SilkS`。
- 阻焊外扩写成 `(solder_mask_margin …)`。
- 自检：`kicad_mod.validate()` 检查括号配平、庭院层、焊盘存在。

### 5.2 Altium `.pas`（DelphiScript）

- 坐标换算：Altium 内部 1 单位 = 1/10000 mil → `MM(v) = MilsToCoord(v*1000/25.4)`。
- 对象：`PCBServer.PCBObjectFactory(ePadObject/eTrackObject/eArcObject, …)` +
  `Footprint.AddPCBObject(obj)`。
- 层：焊盘 `eTopLayer`（贴片）/ `eMultiLayer`（通孔）；丝印 `eTopOverlay`；
  装配 `eTopAssembly`；**庭院 `eMechanical13`**（AD 无原生庭院层，本工具约定放 M13，
  可在 Board Options 里重命名为 Courtyard）。
- 脚本会先查同名元件，存在则跳过，避免覆盖手改。
- 3D：导出的 STEP 用 `Place → 3D Body → Generic 3D Model` 挂上，偏移 (0,0,0)。

### 5.3 Allegro（padstack + SKILL + DXF）

- `padstacks/TB_xx.pad`：每个唯一 (层/形状/尺寸/钻孔) 组合一个，单位 **mm**。
- `<name>_place.csv`：`pin, x_mm, y_mm, padstack, …`，可核对或批量导入。
- `<name>.il`：SKILL 脚本，画丝印/庭院几何 + 放 pin；**三处标了 TODO**（版本差异）。
- `<name>.dxf`：几何轮廓，**最稳的导入路径**（详见包内 `README_allegro.md`）。

### 5.4 STEP AP214

- 每个几何体 = 一个 `EXTRUDED_AREA_SOLID`：3D 闭合折线（位于 z=z0 平面）+ 方向 (0,0,1) + 深度。
  比 `FACETED_BREP` 少一个数量级的实体，且主流内核（OCCT / CAD Exchanger / SolidWorks）都吃。
- 单位 mm，Z 向上，PCB 顶面 z=0，本体自 `standoff` 起。
- 通孔引脚向 z 负方向伸出（默认 −1.2mm，`clip_pins_below` 可截断）。
- BGA 目前只出本体方盒（焊球未建模）。
- 自检：每条实体以 `;` 结尾、所有 `#id` 引用已定义、括号配平、存在实体与轮廓。

### 5.5 DXF R12 / CSV

- DXF 只用 `LINE` 与 `CIRCLE`，图层 `PAD_TOP / PAD_DRILL / SILK / COURT / ASSY`。
- CSV 带 UTF-8 BOM（Excel 打开中文不乱码），列：`pin,x_mm,y_mm,w_mm,h_mm,shape,layer,drill_mm,paste,mask_margin_mm`。

## 6. 新增一个封装族

1. `spec.py`
   - `FIELD_SPECS["LGA"] = {"label":…, "desc":…, "fields":[…]}`（字段就是前端表单）；
   - 在 `PRESETS` 里加 1–2 个样本。
2. `generator.py`
   - 写 `_lga(spec) -> Footprint`，只产出 pads / graphics；
   - 在 `build()` 的 `builders` 字典注册；
   - 在 `derive_name()` 加命名规则；
   - 必要时在 `_warnings()` 加专属提醒。
3. 跑测试；如果现有测试的假设不成立（比如 pad 数≠pin_count），在 `tests/test_all.py` 里显式放开。
4. 文档：在本文件第 2、3 节补公式与编号方向。

不需要改：`model.py`、任何 exporter、`preview.py`、`build.py`（它们都面向 Footprint）。

## 7. 已知局限（诚实清单）

- 散热焊盘的**钢网开窗分格**没做（只提示 50–70% 开窗）。
- BGA 焊球 3D、引脚成形曲面（鸥翼/球）未建模，3D 是机械包络。
- 不支持异形焊盘（长圆/多边形）、不支持焊盘阵列、不支持多部件封装。
- 未做 DFM 规则引擎（最小环宽/阻焊桥/铜到板边），只给阈值级 warning。
- IPC 常数是近似值，非标准原文。

"""
Altium Designer 导出 / DelphiScript (.pas).

【为什么是脚本而不是 .PcbLib】
.PcbLib 是 OLE 复合文档(二进制), 直接写出合法文件的成本远高于收益, 且无法人工复核。
生成 DelphiScript 是目前最稳的自动化路径: 在 AD 里运行脚本 -> 在当前 PcbLib 中
新建元件并逐焊盘落地。脚本本身是**纯文本**, 任何人可以 review / 改参数 / 重跑。

【使用步骤】(也写在导出包的 ALTium使用说明.txt 里)
  1. AD 中 File -> Open 一个 .PcbLib (没有就 File -> New -> PCB Library);
  2. DXP / File -> Run Script... -> 选择本 .pas (或先 Browse 加到 Script Project);
  3. 运行 `BuildFootprint`, 弹窗成功后在 Projects 面板里即可看到元件。
【坐标系】Altium 内部坐标 = 1/10000 mil, 由 MM() 统一换算; Y 轴向上, 与模型一致。
【验证状态】脚本按 AD 脚本 API(IPCB_Library / PCBObjectFactory)编写, 已在语法层面
自检, 但**未在真实 AD 中运行过**(本机无 AD), 见 docs/verification.md。
"""

from __future__ import annotations

from app.services.footprint.model import Footprint, Graphic, Pad


def export(fp: Footprint) -> str:
    out: list[str] = []
    add = out.append

    add("{--------------------------------------------------------------------------}")
    add(f"{{  {fp.name}")
    add("   由「多功能工具箱 / 封装助手」自动生成, 请勿手改后忘记回写参数。")
    add(f"   焊盘数: {len(fp.pads)}   本体: {fp.body[0]} x {fp.body[1]} mm   高: {fp.height} mm")
    add("   用法: 先打开一个 .PcbLib, 再 File -> Run Script 运行 BuildFootprint。")
    add("   注意: 若同名的 Footprint 已存在, 会自动跳过(避免覆盖你的修改)。")
    add("{--------------------------------------------------------------------------}")
    add("")
    add("Function MM(V : Real) : TCoord;")
    add("Begin")
    add("    Result := MilsToCoord(V * 1000.0 / 25.4);")
    add("End;")
    add("")
    add("Procedure SetPadSize(Pad : IPCB_Pad; W, H : Real);")
    add("Begin")
    add("    Pad.TopXSize    := MM(W);")
    add("    Pad.TopYSize    := MM(H);")
    add("    Pad.MidXSize    := MM(W);")
    add("    Pad.MidYSize    := MM(H);")
    add("    Pad.BotXSize    := MM(W);")
    add("    Pad.BotYSize    := MM(H);")
    add("End;")
    add("")
    add("Function FindFootprint(PCBLib : IPCB_Library; Const AName : String) : IPCB_LibComponent;")
    add("Var")
    add("    I : Integer;")
    add("Begin")
    add("    Result := Nil;")
    add("    For I := 0 To PCBLib.ComponentCount - 1 Do")
    add("        If PCBLib.Components(I).Name = AName Then")
    add("            Result := PCBLib.Components(I);")
    add("End;")
    add("")
    add("Procedure BuildFootprint;")
    add("Var")
    add("    PCBLib    : IPCB_Library;")
    add("    Footprint : IPCB_LibComponent;")
    add("    Pad       : IPCB_Pad;")
    add("    Track     : IPCB_Track;")
    add("    Arc       : IPCB_Arc;")
    add("Begin")
    add("    If PCBServer = Nil Then")
    add("    Begin")
    add("        ShowMessage('未连接到 PCB 服务, 请在 PCB 编辑器中运行。');")
    add("        Exit;")
    add("    End;")
    add("")
    add("    PCBLib := PCBServer.GetCurrentPCBLibrary;")
    add("    If PCBLib = Nil Then")
    add("    Begin")
    add("        ShowMessage('请先打开或新建一个 .PcbLib 文件, 然后重新运行本脚本。');")
    add("        Exit;")
    add("    End;")
    add("")
    add(f"    Footprint := FindFootprint(PCBLib, '{_q(fp.name)}');")
    add("    If Footprint <> Nil Then")
    add("    Begin")
    add(f"        ShowMessage('{_q(fp.name)} 已存在, 已跳过。');")
    add("        Exit;")
    add("    End;")
    add("")
    add(f"    Footprint := PCBLib.CreateNewFootprint('{_q(fp.name)}');")
    add("    If Footprint = Nil Then Exit;")
    add("")
    add(f"    Footprint.Name := '{_q(fp.name)}';")
    add(f"    Footprint.Description := '{_q(fp.description)}';")
    add(f"    Footprint.Height := MM({fp.height:.4f});")
    add("    PCBLib.CurrentComponent := Footprint;")
    add("")
    add("    // ---------------- 焊盘 ----------------")
    for p in fp.pads:
        out.extend(_pad_block(p))
    add("")
    add("    // ---------------- 丝印 / 装配 / 庭院 ----------------")
    for g in fp.graphics:
        out.extend(_graphic_block(g))
    add("")
    add("    PCBLib.CurrentComponent := Footprint;")
    add("    Footprint.Board.ViewManager_FullUpdate;")
    add("    ShowMessage('已生成: ' + Footprint.Name);")
    add("End;")
    add("")
    add("// 双击运行入口(在 Script Project 中右键 Run 时也可以直接选) ")
    add("Procedure Run;")
    add("Begin")
    add("    BuildFootprint;")
    add("End;")
    return "\n".join(out) + "\n"


def _pad_block(p: Pad) -> list[str]:
    o: list[str] = ["", "    // Pad " + p.number]
    o.append("    Pad := PCBServer.PCBObjectFactory(ePadObject, eNoDimension, eCreate_Default);")
    o.append(f"    Pad.Name := '{_q(p.number)}';")
    o.append("    Pad.Mode := ePadMode_Simple;")
    if p.layer == "th":
        o.append("    Pad.Layer := eMultiLayer;")
        o.append(f"    Pad.HoleSize := MM({p.drill:.4f});")
        o.append(f"    Pad.Plated := {'True' if p.plated else 'False'};")
        shape = "eRectangular" if p.shape == "rect" else "eCircular"
        o.append(f"    Pad.TopShape := {shape};")
        o.append(f"    Pad.BottomShape := {shape};")
    else:
        o.append("    Pad.Layer := eTopLayer;")
        o.append("    Pad.HoleSize := 0;")
        o.append(f"    Pad.TopShape := {_alt_shape(p.shape)};")
        if p.shape == "roundrect":
            o.append(f"    Pad.TopCornerRadius := MM({max(min(p.w, p.h) * p.corner_ratio, 0.02):.4f});")
    o.append(f"    SetPadSize(Pad, {p.w:.4f}, {p.h:.4f});")
    o.append(f"    Pad.X := MM({p.x:.4f});")
    o.append(f"    Pad.Y := MM({p.y:.4f});")
    if p.rot:
        o.append(f"    Pad.Rotation := {p.rot:.2f};")
    o.append("    Footprint.AddPCBObject(Pad);")
    return o


def _graphic_block(g: Graphic) -> list[str]:
    layer = {
        "silk": "eTopOverlay",
        "fab": "eTopAssembly",
        "courtyard": "eMechanical13",  # AD 无原生庭院层, 约定放 Mechanical 13
        "assy": "eTopAssembly",
    }.get(g.layer, "eTopOverlay")
    width = max(g.width, 0.05)
    o: list[str] = []
    if g.kind == "rect":
        for (x1, y1, x2, y2) in (
            (g.x1, g.y1, g.x2, g.y1),
            (g.x2, g.y1, g.x2, g.y2),
            (g.x2, g.y2, g.x1, g.y2),
            (g.x1, g.y2, g.x1, g.y1),
        ):
            o.extend(_track(layer, width, x1, y1, x2, y2))
    elif g.kind == "line":
        o.extend(_track(layer, width, g.x1, g.y1, g.x2, g.y2))
    elif g.kind == "circle":
        o.append("    Arc := PCBServer.PCBObjectFactory(eArcObject, eNoDimension, eCreate_Default);")
        o.append(f"    Arc.Layer := {layer};")
        o.append(f"    Arc.LineWidth := MM({width:.3f});")
        o.append(f"    Arc.XCenter := MM({g.cx:.4f});")
        o.append(f"    Arc.YCenter := MM({g.cy:.4f});")
        o.append(f"    Arc.Radius := MM({g.r:.4f});")
        o.append("    Arc.StartAngle := 0;")
        o.append("    Arc.EndAngle := 360;")
        o.append("    Footprint.AddPCBObject(Arc);")
    elif g.kind == "arc":
        o.append("    Arc := PCBServer.PCBObjectFactory(eArcObject, eNoDimension, eCreate_Default);")
        o.append(f"    Arc.Layer := {layer};")
        o.append(f"    Arc.LineWidth := MM({width:.3f});")
        o.append(f"    Arc.XCenter := MM({g.cx:.4f});")
        o.append(f"    Arc.YCenter := MM({g.cy:.4f});")
        o.append(f"    Arc.Radius := MM({g.r:.4f});")
        o.append("    Arc.StartAngle := 90;")
        o.append("    Arc.EndAngle := 270;")
        o.append("    Footprint.AddPCBObject(Arc);")
    return o


def _track(layer: str, width: float, x1: float, y1: float, x2: float, y2: float) -> list[str]:
    return [
        "    Track := PCBServer.PCBObjectFactory(eTrackObject, eNoDimension, eCreate_Default);",
        f"    Track.Layer := {layer};",
        f"    Track.Width := MM({width:.3f});",
        f"    Track.X1 := MM({x1:.4f}); Track.Y1 := MM({y1:.4f});",
        f"    Track.X2 := MM({x2:.4f}); Track.Y2 := MM({y2:.4f});",
        "    Footprint.AddPCBObject(Track);",
    ]


def _alt_shape(shape: str) -> str:
    return {"rect": "eRectangular", "roundrect": "eRounded", "circle": "eCircular", "oval": "eRounded"}.get(
        shape, "eRounded"
    )


def _q(s: str) -> str:
    return (s or "").replace("'", "''")


def filename(fp: Footprint) -> str:
    return f"{fp.name}.pas"


def readme(fp: Footprint, files: dict[str, str]) -> str:
    return f"""Altium Designer 导入说明
========================
封装: {fp.name}
焊盘: {len(fp.pads)}   本体: {fp.body[0]} x {fp.body[1]} mm   高度: {fp.height} mm

步骤
----
1) Altium 中 File -> New -> PCB Library (或打开已有 .PcbLib);
2) 菜单 File -> Run Script... -> 选择 {filename(fp)}
   (若提示"未添加到工程", 先 Browse 找到该文件再执行);
3) 在弹出对话框里选 BuildFootprint (或 Run) 运行;
4) 成功后 Projects/PCB Library 面板里出现名为 {fp.name} 的元件。

关于图层
--------
- 焊盘: Top Layer / Multi-Layer(通孔)
- 丝印: Top Overlay
- 装配: Top Assembly
- 庭院(Courtyard): Mechanical 13 (Altium 无原生庭院层, 本工具约定放 M13;
  如需 IPC 合规, 可在 Board Options 里把 M13 重命名为 Courtyard)

关于 3D
-------
{filename(fp).replace('.pas', '.step')} 是等比例的机械包络(含本体与引脚)。
在 AD 中: 打开该 Footprint -> Place -> 3D Body -> 选 "Embedded" 或
"Generic 3D Model" -> 选 STEP 文件即可贴合。定位偏移应为 (0,0,0)。

其它文件
--------
{chr(10).join('- ' + k + ' : ' + v for k, v in files.items())}
"""

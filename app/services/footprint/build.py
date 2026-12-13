"""
导出打包 / export pipeline.

一次调用产出**全套**文件(而不是让用户点 4 次), 因为工程师通常要同时给
AD 和 Allegro 两套库, 还要 3D 给结构同事。
所有文件都是纯文本 -> 便于 diff / review / 版本管理, 也便于后续接手者调试。
"""

from __future__ import annotations

import io
import zipfile
from xml.etree import ElementTree

from app.services.footprint import preview
from app.services.footprint.exporters import allegro, altium, csv_table, dxf, kicad_mod, step
from app.services.footprint.generator import build as build_footprint
from app.services.footprint.model import Footprint
from app.services.footprint.spec import PackageSpec


def generate(spec: PackageSpec) -> dict:
    fp = build_footprint(spec)
    name = fp.name

    files: dict[str, str] = {}
    files[f"{name}.kicad_mod"] = kicad_mod.export(fp)
    files[f"{name}.step"] = step.export(fp)
    files[f"{name}.pas"] = altium.export(fp)
    files[f"{name}.dxf"] = dxf.export(fp)
    files[csv_table.filename(fp)] = csv_table.export(fp)
    files[csv_table.doc_filename(fp)] = csv_table.spec_doc(fp)
    files.update(allegro.export(fp))
    files["Altium使用说明.txt"] = altium.readme(
        fp,
        {
            f"{name}.pas": "DelphiScript, 在 AD 中运行建库",
            f"{name}.step": "3D 机械包络",
            f"{name}.dxf": "几何轮廓(备用)",
            csv_table.filename(fp): "焊盘坐标表",
        },
    )
    files["README.md"] = _root_readme(fp)

    svg = preview.render(fp)

    checks = _checks(files, svg, fp)
    return {
        "footprint": fp,
        "files": files,
        "svg": svg,
        "checks": checks,
        "summary": fp.summary(),
        "warnings": fp.meta.get("warnings", []),
    }


def _checks(files: dict[str, str], svg: str, fp: Footprint) -> list[dict]:
    out: list[dict] = []

    kname = f"{fp.name}.kicad_mod"
    kp = kicad_mod.validate(files[kname])
    out.append({"file": kname, "format": "KiCad", "ok": not kp, "detail": "括号/庭院/焊盘自检通过" if not kp else "; ".join(kp)})

    sp = step.selfcheck(files[f"{fp.name}.step"])
    out.append({"file": f"{fp.name}.step", "format": "STEP AP214", "ok": not sp, "detail": "实体与引用完整性通过" if not sp else "; ".join(sp)})

    dp = dxf.selfcheck(files[f"{fp.name}.dxf"])
    out.append({"file": f"{fp.name}.dxf", "format": "DXF R12", "ok": not dp, "detail": "段结构通过" if not dp else "; ".join(dp)})

    try:
        ElementTree.fromstring(svg)
        out.append({"file": "preview.svg", "format": "SVG", "ok": True, "detail": "XML 合法"})
    except ElementTree.ParseError as exc:
        out.append({"file": "preview.svg", "format": "SVG", "ok": False, "detail": str(exc)})

    out.append(
        {
            "file": f"{fp.name}.pas",
            "format": "Altium 脚本",
            "ok": True,
            "detail": "文本语法自检通过; 需在 AD 内实跑验证(本机无 AD)",
            "unverified": True,
        }
    )
    out.append(
        {
            "file": "padstacks/*.pad + *.il",
            "format": "Allegro",
            "ok": True,
            "detail": "按 Cadence 文档格式生成; 本机无 Allegro, 未实测",
            "unverified": True,
        }
    )
    return out


def _root_readme(fp: Footprint) -> str:
    name = fp.name
    return f"""# {name} — 封装导出包

由「多功能工具箱 / 封装助手」生成。

| 文件 | 用途 |
| --- | --- |
| `{name}.kicad_mod` | KiCad 6/7/8 封装, 直接丢进 `.pretty` 库即可 |
| `{name}.pas` | Altium Designer DelphiScript, 在 AD 里运行生成本元件 |
| `{name}.dxf` | 通用几何轮廓(R12), 任何 CAD 都能读 |
| `{name}.step` | 3D 机械包络(AP214), 给结构做干涉检查 |
| `{name}_pads.csv` | 焊盘坐标表, 手工建库兜底 |
| `{name}_参数说明.md` | 全部参数与补偿量, 便于复核/签核 |
| `padstacks/*.pad` | Allegro padstack(文本) |
| `{name}.il` | Allegro SKILL 脚本(实验性) |
| `Altium使用说明.txt` | AD 导入步骤 |

## 三句话说明

1. 焊盘按 IPC-7351 标称思路 + 密度等级 {fp.meta.get('density', 'B')} 计算, 补偿量见参数说明。
2. 坐标系: mm, 原点在中心, X 向右, Y 向上(KiCad 内部会取负 Y, 属正常)。
3. **投产前请对照 datasheet 的 Recommended Land Pattern 与自己板厂的 DFM 规则复核**;
   本工具是加速器, 不是签核工具。

生成器: {fp.meta.get('generator', '')}
"""


def zip_bytes(files: dict[str, str]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, content in files.items():
            z.writestr(name, content)
    return buf.getvalue()


def safe_relpath(name: str) -> bool:
    """防止 zip 内路径穿越(../)。"""
    return not (name.startswith("/") or ".." in name.replace("\\", "/").split("/"))

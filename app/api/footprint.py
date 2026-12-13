"""
封装 API / footprint endpoints.

契约:
  GET  /api/footprint/families                      -> 封装族 + 字段定义 + 预设
  POST /api/footprint/upload?filename=xx.pdf        -> 上传规格书/截图(body 为原始字节)
  GET  /api/footprint/doc/{doc_id}/page/{file}      -> 页面/截图
  POST /api/footprint/generate  {spec, preset}       -> 生成全套封装文件
  GET  /api/footprint/export/{eid}/zip               -> 打包下载
  GET  /api/footprint/export/{eid}/{path}            -> 单个文件

【为什么上传用原始 body 而不是 multipart】
本机环境缺 python-multipart, 而 fastapi 的 File()/UploadFile 依赖它。
用 `body: <File>` + `?filename=` 传参零依赖、也更快, 前端用 fetch 直接发 File 即可。
如果接手环境能装 python-multipart, 可以无缝改成 UploadFile。
"""

from __future__ import annotations

import json
import uuid
from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel

from app import config
from app.services.footprint import build, datasheet, ipc7351, preview, spec as spec_mod
from app.services.footprint.generator import SpecError, build as build_fp
from app.services.footprint.spec import PackageSpec

router = APIRouter(prefix="/api/footprint", tags=["footprint"])


class GenerateRequest(BaseModel):
    spec: dict = {}
    preset: str | None = None
    doc_id: str | None = None


@router.get("/families")
async def families() -> dict:
    return {
        "ok": True,
        "data": {
            "families": spec_mod.families(),
            "presets": spec_mod.PRESETS,
            "density": ipc7351.DENSITY_LABELS,
        },
    }


# ---------------------------------------------------------------- upload
@router.post("/upload")
async def upload(request: Request, filename: str = "datasheet.pdf"):
    data = await request.body()
    if len(data) > 40 * 1024 * 1024:
        return JSONResponse({"ok": False, "error": {"message": "文件超过 40MB"}}, status_code=413)
    try:
        meta = datasheet.analyze(filename, data)
    except datasheet.DocError as exc:
        return JSONResponse({"ok": False, "error": {"message": str(exc)}}, status_code=400)
    for p in meta.get("pages", []):
        p["url"] = f"/api/footprint/doc/{meta['doc_id']}/page/{p['image']}"
    return {"ok": True, "data": meta}


@router.get("/doc/{doc_id}/page/{name}")
async def doc_page(doc_id: str, name: str):
    p = datasheet.page_path(doc_id, name)
    if not p:
        return JSONResponse({"ok": False, "error": {"message": "文件不存在"}}, status_code=404)
    return FileResponse(p)


# ---------------------------------------------------------------- generate
@router.post("/generate")
async def generate(req: GenerateRequest):
    raw = dict(req.spec or {})
    if req.preset:
        preset = spec_mod.preset_by_name(req.preset)
        if preset:
            merged = dict(preset)
            merged.update({k: v for k, v in raw.items() if v not in (None, "")})
            raw = merged
    allowed = {f for f in PackageSpec().__dataclass_fields__}
    clean = {k: v for k, v in raw.items() if k in allowed}
    if "pins_per_side" in clean and isinstance(clean["pins_per_side"], str):
        clean["pins_per_side"] = _parse_int_list(clean["pins_per_side"])

    try:
        sp = PackageSpec(**clean)
        result = build.generate(sp)
    except SpecError as exc:
        return JSONResponse({"ok": False, "error": {"message": str(exc), "code": "bad_spec"}}, status_code=400)
    except (TypeError, ValueError) as exc:
        return JSONResponse({"ok": False, "error": {"message": f"参数有误: {exc}", "code": "bad_spec"}}, status_code=400)

    fp = result["footprint"]
    eid = uuid.uuid4().hex[:12]
    outdir = config.EXPORT_DIR / eid
    outdir.mkdir(parents=True, exist_ok=True)
    for name, content in result["files"].items():
        target = (outdir / name).resolve()
        if not str(target).startswith(str(outdir.resolve())):
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    (outdir / "preview.svg").write_text(result["svg"], encoding="utf-8")
    (outdir / "meta.json").write_text(
        json.dumps({"spec": sp.to_dict(), "name": fp.name, "checks": result["checks"]}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    (outdir / f"{fp.name}.zip").write_bytes(build.zip_bytes(result["files"]))

    file_list = [
        {"name": name, "size": len(content.encode("utf-8")), "url": f"/api/footprint/export/{eid}/{name}"}
        for name, content in result["files"].items()
    ]
    return {
        "ok": True,
        "data": {
            "export_id": eid,
            "name": fp.name,
            "svg": result["svg"],
            "summary": result["summary"],
            "warnings": result["warnings"],
            "checks": result["checks"],
            "files": file_list,
            "zip_url": f"/api/footprint/export/{eid}/zip",
        },
    }


@router.get("/export/{eid}/zip")
async def export_zip(eid: str):
    d = (config.EXPORT_DIR / eid).resolve()
    if not str(d).startswith(str(config.EXPORT_DIR.resolve())) or not d.is_dir():
        return JSONResponse({"ok": False, "error": {"message": "导出不存在或已过期"}}, status_code=404)
    zips = list(d.glob("*.zip"))
    if not zips:
        return JSONResponse({"ok": False, "error": {"message": "压缩包不存在"}}, status_code=404)
    return FileResponse(zips[0], media_type="application/zip", filename=zips[0].name)


@router.get("/export/{eid}/{fname}")
async def export_file(eid: str, fname: str):
    base = (config.EXPORT_DIR / eid).resolve()
    target = (base / fname).resolve()
    if not str(target).startswith(str(base)) or not target.is_file():
        return JSONResponse({"ok": False, "error": {"message": "文件不存在"}}, status_code=404)
    return FileResponse(target, filename=fname)


# ---------------------------------------------------------------- preview only
class PreviewRequest(BaseModel):
    spec: dict = {}


@router.post("/preview")
async def preview_only(req: PreviewRequest):
    """只出预览图(参数微调时高频调用, 不读写磁盘)。"""
    allowed = {f for f in PackageSpec().__dataclass_fields__}
    clean = {k: v for k, v in (req.spec or {}).items() if k in allowed}
    try:
        fp = build_fp(PackageSpec(**clean))
    except (SpecError, TypeError, ValueError) as exc:
        return JSONResponse({"ok": False, "error": {"message": str(exc)}}, status_code=400)
    return {"ok": True, "data": {"svg": preview.render(fp), "summary": fp.summary(), "name": fp.name, "warnings": fp.meta.get("warnings", [])}}


def _parse_int_list(v: str) -> list[int]:
    parts = [p for p in v.replace("，", ",").replace("、", ",").split(",") if p.strip()]
    return [int(float(p)) for p in parts]

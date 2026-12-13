# AGENTS.md —— 给 AI 编码助手的入口

本文件给 Codex / Claude Code / 其它读取 `AGENTS.md` 的代理看。人类请读 `HANDOFF.md`。

## 项目速览

- 本地 Web 工具站：FastAPI 单进程 + 原生 HTML/JS（无构建链、无数据库）。
- 两个工具：`app/services/video/`（视频解析下载）、`app/services/footprint/`（封装生成）。
- 启动：`python run.py` → <http://127.0.0.1:8766>。测试：`python -m unittest discover -s tests -t . -v`。

## 硬约束（违反会直接坏掉）

1. **禁止新增第三方依赖**。本机 PyPI 不可用，现有依赖只有 fastapi / uvicorn / pydantic / pymupdf / httpx。
2. 上传接口用**原始 body + `?filename=`**，不要改成 `UploadFile`（缺 `python-multipart`）。
3. 视频直链**不能**下发给前端；必须经 `services/video/store.py` 的 token 代理。
4. 几何只在 `model.py` 的 `Footprint` 里表达；补偿常数只在 `ipc7351.py`；前端表单 schema 只在 `spec.py` 的 `FIELD_SPECS`。
5. 不要在几何/导出代码里写魔法数字。

## 完成定义

- 测试全绿（40 项）。
- 新增能力如果**未实机验证**，必须在 UI/接口返回里标 `unverified`，并在 `docs/verification.md` 登记。
- 改了架构/格式，同步更新 `docs/` 与 `CHANGELOG.md`。

## 常见任务入口

| 任务 | 文件 |
| --- | --- |
| 修某个平台解析失效 | `app/services/video/<platform>.py` |
| 支持新站点 | 新建 parser + `app/services/video/registry.py` 注册 |
| 加封装族 | `spec.py`(字段) + `generator.py`(几何) + `PRESETS` |
| 加导出格式 | 新建 `footprint/exporters/xxx.py` + `build.generate()` 里接一行 + 自检 |
| 改前端两个页面 | `app/web/{index.html,css/app.css,js/*.js}` |

详细背景见 `HANDOFF.md`、`docs/ARCHITECTURE.md`、`DECISIONS.md`。

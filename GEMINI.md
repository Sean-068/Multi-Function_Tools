# GEMINI.md

本项目的 AI 助手入口说明与 `AGENTS.md` 一致，先读它，再读 `HANDOFF.md`。

## 三句话摘要

1. 本地工具站：FastAPI + 原生前端，`python run.py` 启动，端口 8766。
2. 两个工具：视频解析下载（`app/services/video/`）、元器件封装生成（`app/services/footprint/`）。
3. 本机 **装不了任何包**（PyPI 被拦），只能使用 fastapi/uvicorn/pydantic/pymupdf/httpx + 标准库。

## 必须遵守

- 不新增依赖；上传用原始 body 而非 multipart。
- 平台直链只经 token 代理下发，不给前端。
- 几何唯一源 `footprint/model.py`；补偿唯一源 `ipc7351.py`；表单 schema 唯一源 `spec.py`。
- 改完跑 `python -m unittest discover -s tests -t . -v` 并保持全绿。
- 未实机验证的能力必须标 `unverified` 并登记到 `docs/verification.md`。

完整约束、待办与已知坑：见 `AGENTS.md` 与 `HANDOFF.md`。

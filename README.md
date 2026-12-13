# 多功能工具箱 / Toolbox

一个本地运行的多功能工具站，目前包含两个完整工具 + 一个外部插件入口：

| 工具 | 能力 |
| --- | --- |
| **视频解析助手** | 粘贴抖音 / 小红书 / B 站链接或分享文案 → 解析出可下载直链（后端代理，带防盗链头）→ 可选内容总结 |
| **电路元器件封装助手** | 导入器件规格书 PDF 或封装截图 → 辅助提取尺寸 → 生成 Altium / Allegro / KiCad 封装与 STEP 3D 模型 |
| **RK 工作台 · 入口** | 自研 DSH 插件 `dsh-rk-workbench`（瑞芯微 RK3568 / RK3506J / RK3576 / RK3588）的启动台：本机状态体检、安装命令复制、跳转 DeepSeek Harness。**只做入口级集成**，插件本身跑在 Harness 里 |

技术栈刻意保持"零构建、零外部服务"：FastAPI + 原生 HTML/JS，不连数据库，不依赖云服务。

---

## 快速开始

```bash
# Windows: 双击 run.bat（窗口别关），或
python run.py
```

打开 <http://127.0.0.1:8766> 。接口文档在 <http://127.0.0.1:8766/api/docs>。

启动器现在会自动处理三件烦人的事：

- **单实例**：端口已被本服务占用时不再报 `[Errno 10048]`，而是提示"服务已在运行"并直接打开浏览器；
- **端口自愈**：被别的程序占用时自动顺延到 8767…8778，并把实际端口写进 `data/port.txt`；
- **就绪后再开浏览器**：不会先弹出一个打不开的页面。

停止服务：双击 `stop.bat`（只结束占用该端口的 python 进程，不动别的程序）。

> 关闭 `run.bat` 的窗口 = 服务停止。若想长期挂着，最小化窗口即可。

> **本机环境特别注意**：这台机器的 PyPI 被网络策略阻断（`pip install` 全部失败），
> FastAPI / PyMuPDF / httpx 都来自 WorkBuddy 自带的 `envs/default` 虚拟环境。
> `run.py` 会自动把该环境的 `site-packages` 补进 `sys.path`，所以直接 `python run.py` 即可。
> 换到能联网的机器时，`pip install -r requirements.txt` 后同样能跑，`run.py` 的兼容逻辑会自动跳过。

跑测试：

```bash
python -m unittest discover -s tests -t . -v
```

> **抖音解析需要本机有 Chrome/Edge**：抖音的播放地址不留在页面 DOM 里（播放器用 `blob:`），
> 所以工具让本机 Chrome 真实打开页面，**读取浏览器实际发出的网络请求**来拿直链 ——
> 全程本地，不经过任何第三方解析服务。冷启动约 15–20 秒，同一链接 5 分钟内再解析是 0 秒。
>
> 界面提示 `Failed to fetch`：99% 是服务没在跑（后台进程被回收），重新 `python run.py` 即可；
> 也不要直接双击 `app/web/index.html` —— 它必须通过 `http://127.0.0.1:8766` 打开。

---

## 目录结构

```
app/
  main.py                  FastAPI 入口（路由挂载、异常处理）
  config.py                全局配置（UA / Cookie / LLM / 目录）
  api/
    video.py               视频接口
    footprint.py           封装接口
    rk.py                  RK 工作台入口：只读状态探测（不执行 DSH）
  services/
    video/                 视频解析引擎
      base.py              统一数据模型 + ParseError
      http.py              HTTP 工具（短链展开 / HTML 内嵌 JSON 抽取）
      registry.py          解析器注册表（新增平台只改这里）
      bilibili.py           B 站解析器
      douyin.py             抖音解析器
      xiaohongshu.py        小红书解析器
      generic.py            通用兜底（og:video / 直链）
      store.py             直链令牌化存储（防 SSRF + 补防盗链头）
    summary.py             内容总结（LLM + 本地抽取式双引擎）
    footprint/
      model.py             封装规范化模型（Pad / Graphic / Body3D / Footprint）
      spec.py              参数定义 + 27 个预设 + 前端表单 schema
      ipc7351.py           IPC-7351 补偿常数（集中可调）
      generator.py         6 大封装族几何生成
      datasheet.py         规格书解析（定位页面 / 提取尺寸候选）
      preview.py           SVG 预览
      build.py             打包全套产物 + 格式自检
      exporters/
        kicad_mod.py        KiCad .kicad_mod
        altium.py           Altium DelphiScript .pas
        allegro.py          Allegro padstack + SKILL + 放置表
        step.py             STEP AP214（拉伸实体）
        dxf.py              DXF R12（通用兜底）
        csv_table.py        焊盘 CSV + 参数说明 Markdown
  web/                      前端（无构建）
plugins/
  dsh-rk-workbench/         独立的 DSH 插件工程（Node/ESM，MIT，见其 README）
    lib/soc.js              SoC 单一源：RK3568 / RK3506J / RK3576 / RK3588
docs/                       设计文档、排查手册、验证矩阵、路线图
tests/                       unittest 测试 + 规格书样张生成脚本
data/                       运行时数据（上传文档、导出包）—— 不入库
```

---

## 三个需要先知道的事实

1. **视频直链一律经后端代理**。平台直链带签名且校验 `Referer`，前端直接访问会 403；
   同时代理做了"只能访问解析器产出过的 URL"的白名单（令牌化），避免变成开放代理。
2. **封装的 IPC 补偿常数是工程近似值**。依据 IPC-7351 标称思路整理，用于生成可用的
   起始封装；量产前必须对照 datasheet 的 Recommended Land Pattern 与自家 DFM 规则。
3. **Altium / Allegro 的自动化脚本本机未实测**（机器上没有这两个软件）。
   交付形态与验证状态见 `docs/verification.md`，里面逐项标了"已验证 / 待实测"。

---

## 相关文档

- `HANDOFF.md` —— **接手先读这个**：现状、待办、坑、扩展点
- `docs/ARCHITECTURE.md` —— 架构与数据流
- `docs/video-parser.md` —— 各平台解析细节 + 失效排查手册
- `docs/footprint-engine.md` —— 封装几何算法与格式说明
- `docs/verification.md` —— 验证矩阵（哪些是真的验证过的）
- `docs/roadmap.md` —— 后续规划
- `docs/lynx-research.md` —— **LYNX / `dsh-lynx-releases` 调研**：它是什么、视频演示拆解、能否接入本工具箱
- `DECISIONS.md` —— 关键技术决策记录（ADR）
- `CHANGELOG.md` —— 变更日志

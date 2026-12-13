# 路线图 / Roadmap

按"对用户的收益 / 实现成本"排序。P0 = 影响交付可用性，P2 = 锦上添花。

## P0 — 让当前两条链路真正闭环

- [ ] **Altium 脚本实机验证**：在 AD17/AD20/AD24 各跑一次 `BuildFootprint`，记录版本差异，
      把 `altium.py` 里可能的三处 API 差异改成兼容分支（`Try/Except` 或按版本判断）。
- [ ] **Allegro padstack 实机验证**：`Padstack Editor` 打开 `.pad`；确认 `.il` 里
      `axlDBCreateSymbol` / `axlDBCreatePin` 的参数顺序。
- [ ] **抖音 / 小红书真实链接回归**，并把失败路径的提示文案校准到"用户照着就能做完"。

## P1 — 补齐体验断层

- [ ] **ffmpeg 集成**（二进制随包或检测系统安装）：
      - DASH 音视频合并 → 直接给 1080P/4K 成品；
      - 可选转封装为 mp4，兼容更多播放器。
- [ ] **ASR 转写**：无字幕视频用 whisper（本地）或 OpenAI 兼容 `/audio/transcriptions`，
      产出字幕后走现有总结链路；`summary._transcript()` 是唯一入口。
- [ ] **字幕/总结结果缓存**：同一链接第二次解析不必重复打接口，也便于离线复看。
- [ ] **封装批量模式**：一次上传 BOM 表（型号 + 封装 + 尺寸），批量出包。

## P2 — 精度与覆盖面

- [ ] **从规格书自动读尺寸表**：现在只做关键词行抽取；下一步用 PyMuPDF 的
      `find_tables()` + 符号匹配（A/A1/b/e/D/E），把"符号 → 数值"自动对上。
      必须保留人工确认步骤（错一个符号就是废板）。
- [ ] **散热焊盘钢窗分格**：按 2×2 / 3×3 切窗，paste 面积比可调。
- [ ] **BGA 焊球 3D** + 引脚成形曲面（鸥翼/球/海鸥翼脚）→ 需要 OCCT/CadQuery。
- [ ] **DFM 规则引擎**：最小环宽、阻焊桥、铜到板边、钻孔到铜间距，输出可签核的检查表。
- [ ] **多部件封装**（如带散热片的 TO-220、连接器 + 定位柱）。
- [ ] **库管理**：把生成的封装归档成"私有库"，支持搜索/版本/差异对比。

## P3 — 平台化

- [ ] 插件机制：把 `app/services/*` 抽象成"工具注册表"，前端自动生成导航（现在侧栏是硬编码的两个 + 占位）。
- [x] **Rockchip 工作台入口**（v1.1.0 已落地，见 `docs/lynx-research.md` 与 `plugins/dsh-rk-workbench/README.md`）：
      侧栏第三张工具卡 + 只读 `GET /api/rk/status` 探测 `dsh` / Node / profile / Harness
      + 安装命令复制与跳转。同时新增独立 MIT 插件 `dsh-rk-workbench`（功能对标 LYNX，平台换成
      RK3568/RK3506J/RK3576/RK3588）。**LYNX 是闭源 `UNLICENSED` Cordis 插件，不能并入本 FastAPI 工程**，
      所以走的是「独立实现 + 入口级集成」两条路。
- [ ] 实机闭环：安装 DeepSeek Harness 跑一次 `dsh plugin add`，接真实 RK 板验证烧录/串口/SSH
      （当前默认 dry-run，UI 标 `!`）。
- [ ] 任务化：长任务（视频转码、批量封装）走后台队列 + 进度条。
- [ ] 导出到云端库（若用户的 Altium/Allegro 有托管库）。
- [ ] 桌面封装（Tauri/Electron）以脱离浏览器。

## 明确不做

- 破解付费/会员内容、批量爬取、账号池 —— 合规红线。
- 在服务端保存用户 Cookie 到日志或导出包 —— 凭据不出 `data/cookies/`。
- 为了"看起来智能"而在信息不足时猜测封装尺寸 —— 错一个尺寸的代价远高于多填两个框。

/* RK 工作台入口级集成：只读状态体检 + 命令复制 + 跳转 DSH Web */
(function () {
  "use strict";

  const { api, toast, esc, $ } = window.TB;

  const CAPS = [
    { n: 1, t: "板卡建档 + 多文档站检索", d: "按 SoC 建档、绑定厂商文档站，AI 检索手册 / 原理图 / 引脚定义。", v: true },
    { n: 2, t: "Rockchip 一键烧录", d: "rkdeveloptool / upgrade_tool、SHA-256 校验、四种分区策略、写后重启。", v: false },
    { n: 3, t: "人机共享串口", d: "共享历史、只读历史态、RX/TX 流量、突发多行输出合并。", v: false },
    { n: 4, t: "独立 SSH 终端", d: "连接命令与会话状态，凭据交由系统 ssh-agent / DSH 凭据服务。", v: false },
    { n: 5, t: "SDK 环境联动", d: "探测本机 / WSL / 远程主机，生成编译方案模板（不自动编译）。", v: true },
    { n: 6, t: "会话与板卡关联", d: "AI 会话绑定板卡，工具调用自动带上平台上下文。", v: true },
  ];

  let state = null;

  function renderCaps() {
    $("#rkCaps").innerHTML = CAPS.map((c) =>
      '<div class="step"><span class="step-n">' + (c.v ? "✓" : "!") + "</span>" +
      "<div><b>" + esc(c.n + " · " + c.t) + "</b><p>" + esc(c.d) + "</p></div></div>"
    ).join("");
    $("#rkWarn").innerHTML = "<b>未实机验证</b><ul>" +
      "<li>烧录 / 串口 / SSH 的真实设备链路未接板验证，插件内标 <code>!</code>，烧录默认 dry-run。</li>" +
      "<li>本页只是入口：不启动、不执行 DSH，也不读取插件运行数据。</li></ul>";
  }

  function renderChecks(d) {
    $("#rkVersion").textContent = d.plugin && d.plugin.version ? "插件 v" + d.plugin.version : "";
    $("#rkChecks").innerHTML = (d.checks || []).map((c) => {
      const cls = c.ok ? "ok" : (c.level === "warn" ? "v" : "bad");
      const mark = c.ok ? "✓" : (c.level === "warn" ? "!" : "✗");
      return '<div class="ck ' + cls + '"><span class="st">' + mark + "</span>" +
        '<span><span class="fm">' + esc(c.label) + "</span><br>" + esc(c.detail) + "</span></div>";
    }).join("");
    const socs = (d.plugin && d.plugin.socs) || [];
    $("#rkSocs").innerHTML = socs.map((s) => '<span class="preset">' + esc(s) + "</span>").join("");
    $("#rkNote").textContent = d.note || "";
  }

  async function refresh(showError) {
    const btn = $("#rkRefresh");
    if (btn) btn.disabled = true;
    try {
      const d = await api("/api/rk/status");
      state = d;
      $("#rkCmd").value = d.install_command || "";
      renderChecks(d);
      const err = $("#rkError");
      err.classList.add("hidden");
    } catch (e) {
      if (showError) {
        const err = $("#rkError");
        err.innerHTML = "<b>" + esc(e.message) + "</b><div class='alert-hint'>" + esc((e.detail && e.detail.hint) || "") + "</div>";
        err.classList.remove("hidden");
      } else {
        toast("状态检查失败", true);
      }
    } finally {
      if (btn) btn.disabled = false;
    }
  }

  function copy() {
    const text = $("#rkCmd").value || (state && state.install_command) || "";
    if (!text) { toast("还没有安装命令", true); return; }
    const done = () => toast("已复制安装命令");
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(done, fallback);
    } else fallback();

    function fallback() {
      const ta = document.createElement("textarea");
      ta.value = text;
      ta.style.position = "absolute";
      ta.style.left = "-9999px";
      document.body.appendChild(ta);
      ta.select();
      try { document.execCommand("copy"); done(); } catch (e) { toast("复制失败，请手动选中输入框", true); }
      ta.remove();
    }
  }

  function openHarness() {
    const url = (state && state.harness_url) || "http://127.0.0.1:3080";
    const up = state && state.checks && state.checks.some((c) => c.key === "harness" && c.ok);
    window.open(url, "_blank", "noopener");
    if (!up) toast("DSH Web 似乎没在跑，页面可能打不开", true);
  }

  $("#rkCopy").addEventListener("click", copy);
  $("#rkOpen").addEventListener("click", openHarness);
  $("#rkRefresh").addEventListener("click", () => refresh(true));
  $("#rkCmd").addEventListener("click", (e) => e.target.select());

  renderCaps();
  refresh(false);

  window.RK = { onShow: () => refresh(false) };
})();

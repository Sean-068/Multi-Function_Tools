/* 应用外壳: 导航、请求封装、提示、环境自检 */
(function () {
  "use strict";

  const $ = (sel, root) => (root || document).querySelector(sel);
  const $$ = (sel, root) => Array.from((root || document).querySelectorAll(sel));

  async function api(path, opts) {
    const o = Object.assign({ method: "GET", headers: {} }, opts || {});
    if (o.body !== undefined && !(o.body instanceof Blob)) {
      o.headers["Content-Type"] = "application/json";
      o.body = JSON.stringify(o.body);
    }

    let res;
    try {
      res = await fetch(path, o);
    } catch (e) {
      // fetch 只有在"根本没连上"时才 reject（服务没起 / 用 file:// 打开 / 端口不对）
      throw networkError();
    }

    let data = null;
    const ct = res.headers.get("content-type") || "";
    if (ct.indexOf("json") >= 0) {
      try { data = await res.json(); } catch (e) { data = null; }
    }
    if (!res.ok || (data && data.ok === false)) {
      const info = (data && data.error) || { message: "HTTP " + res.status };
      const err = new Error(info.message || "请求失败");
      err.detail = info;
      throw err;
    }
    return data ? data.data : null;
  }

  function networkError() {
    const isFile = location.protocol === "file:";
    const err = new Error(isFile ? "页面是以文件方式打开的，无法访问接口" : "无法连接本地服务");
    err.detail = {
      code: "network",
      message: isFile
        ? "当前页面是 file:// 打开的，浏览器不允许它访问后端接口"
        : "浏览器连不上 http://127.0.0.1:8766 —— 服务进程可能已经退出",
      hint: isFile
        ? "请改用 http://127.0.0.1:8766 打开（双击项目里的 run.bat，或命令行 python run.py）"
        : "重新运行 run.py（或双击 run.bat）后再试；页面可以保持打开，服务起来后点一次「解析」即可",
    };
    if (!isFile) showConnBar();
    return err;
  }

  /* 断线提示条：服务退出后不用刷新页面，重启服务再点一次就行 */
  let connBarShown = false;
  function showConnBar() {
    if (connBarShown || location.protocol === "file:") return;
    connBarShown = true;
    const bar = document.createElement("div");
    bar.className = "conn-bar";
    bar.innerHTML =
      "<b>本地服务已断开</b><span>请重新运行 <code>run.py</code>（或双击 <code>run.bat</code>），然后点右侧按钮重连。</span>" +
      '<button class="btn btn-sm btn-primary" id="connRetry">重连</button>';
    document.body.appendChild(bar);
    bar.querySelector("#connRetry").addEventListener("click", async () => {
      try {
        await api("/api/health");
        bar.remove();
        connBarShown = false;
        toast("已重新连接");
      } catch (e) {
        toast("仍然连不上，请确认 run.py 正在运行", true);
      }
    });
  }



  let toastTimer = null;
  function toast(msg, isErr) {
    const el = $("#toast");
    el.textContent = msg;
    el.className = "toast show" + (isErr ? " err" : "");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { el.className = "toast"; }, 3200);
  }

  function esc(s) {
    return String(s == null ? "" : s)
      .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function fmtDur(sec) {
    sec = Math.round(sec || 0);
    if (!sec) return "";
    const h = Math.floor(sec / 3600), m = Math.floor((sec % 3600) / 60), s = sec % 60;
    const p = (n) => String(n).padStart(2, "0");
    return h ? h + ":" + p(m) + ":" + p(s) : m + ":" + p(s);
  }

  function fmtSize(bytes) {
    if (!bytes) return "";
    if (bytes < 1024) return bytes + " B";
    if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + " KB";
    return (bytes / 1024 / 1024).toFixed(1) + " MB";
  }

  function loading(btn, on) {
    if (!btn) return;
    btn.disabled = !!on;
    btn.classList.toggle("is-loading", !!on);
  }

  /* 导航 */
  $$(".nav-item[data-page]").forEach((btn) => {
    btn.addEventListener("click", () => {
      $$(".nav-item[data-page]").forEach((b) => b.classList.toggle("is-active", b === btn));
      $$(".page").forEach((p) => p.classList.toggle("is-active", p.id === "page-" + btn.dataset.page));
      location.hash = btn.dataset.page;
      if (btn.dataset.page === "footprint" && window.FP) window.FP.onShow();
      if (btn.dataset.page === "rk" && window.RK) window.RK.onShow();
    });
  });

  const initial = location.hash.replace("#", "");
  const b = $$('.nav-item[data-page]').find((x) => x.dataset.page === initial);
  if (b) b.click();

  /* 环境自检 */
  (async function health() {
    const box = $("#envStatus");
    const text = $(".env-text", box);
    try {
      const d = await api("/api/health");
      const bits = [];
      bits.push(d.llm_configured ? "大模型已配置" : "本地摘要模式");
      const ck = Object.entries(d.cookies || {}).filter(([, v]) => v).map(([k]) => k);
      if (ck.length) bits.push("Cookie: " + ck.join("/"));
      text.textContent = bits.join(" · ");
      box.classList.add("is-ok");
    } catch (e) {
      text.textContent = "服务未就绪";
      box.classList.add("is-warn");
    }
  })();

  window.TB = { api, toast, esc, fmtDur, fmtSize, loading, $, $$ };
})();

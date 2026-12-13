/* 封装助手页 */
(function () {
  "use strict";
  const { api, toast, esc, fmtSize, loading, $, $$ } = window.TB;

  const state = {
    families: [],
    presets: [],
    family: "SOIC",
    doc: null,
    zoom: 1,
    timer: null,
    inited: false,
    lastSvg: "",
  };

  const familySel = $("#familySel");
  const fieldGrid = $("#fieldGrid");

  /* ---------------------------------------------------------------- 初始化 */
  async function init() {
    try {
      const d = await api("/api/footprint/families");
      state.families = d.families || [];
      state.presets = d.presets || [];
      familySel.innerHTML = state.families
        .map((f) => '<option value="' + f.family + '">' + esc(f.label) + "</option>")
        .join("");
      familySel.value = "SOIC";
      renderFamily("SOIC");
      previewSoon(60);
    } catch (e) {
      fieldGrid.innerHTML = '<p class="placeholder">加载封装族失败：' + esc(e.message) + "</p>";
    }
    state.inited = true;
  }

  function familyMeta(key) {
    return state.families.find((f) => f.family === key);
  }

  function renderFamily(key) {
    state.family = key;
    const meta = familyMeta(key);
    if (!meta) return;

    // 预设
    const presetRow = $("#presetRow");
    presetRow.innerHTML = (meta.presets || []).length
      ? (meta.presets || []).map((p) =>
          '<button class="preset" data-name="' + esc(p.name) + '">' + esc(p.name) + "</button>").join("")
      : "";
    $$("#presetRow .preset").forEach((b) => {
      b.addEventListener("click", () => applyPreset(b.dataset.name));
    });

    // 字段
    fieldGrid.className = "field-grid show-adv";
    fieldGrid.innerHTML = "";
    (meta.fields || []).forEach((f) => {
      fieldGrid.appendChild(fieldEl(f));
    });
    fieldGrid.querySelectorAll("input,select").forEach((el) => {
      el.addEventListener("input", () => previewSoon());
      el.addEventListener("change", () => previewSoon());
    });
    previewSoon(30);
  }

  function fieldEl(f) {
    const wrap = document.createElement("div");
    wrap.className = "field" + (f.type === "int_list" || f.help ? " full" : "") + (f.advanced ? " advanced" : "");
    wrap.dataset.key = f.key;
    wrap.dataset.typ = f.type || "number";

    const lab = document.createElement("label");
    lab.textContent = f.label + (f.required ? " *" : "");
    wrap.appendChild(lab);

    if (f.type === "select") {
      const sel = document.createElement("select");
      (f.options || []).forEach((o) => {
        const opt = document.createElement("option");
        opt.value = String(o.value);
        opt.textContent = o.label;
        sel.appendChild(opt);
      });
      if (f.default != null) sel.value = String(f.default);
      wrap.appendChild(sel);
    } else {
      const row = document.createElement("div");
      row.className = "wrap";
      const inp = document.createElement("input");
      inp.type = f.type === "int_list" ? "text" : "number";
      if (f.type !== "int_list") { inp.step = "any"; inp.min = "0"; }
      if (f.type === "int") inp.step = "1";
      if (f.default != null && f.default !== "") inp.value = f.default;
      if (f.type === "int_list") inp.placeholder = "如 2,1（留空自动均分）";
      row.appendChild(inp);
      if (f.unit) {
        const u = document.createElement("span");
        u.className = "unit";
        u.textContent = f.unit;
        row.appendChild(u);
      }
      wrap.appendChild(row);
    }

    if (f.help) {
      const h = document.createElement("div");
      h.className = "fh";
      h.textContent = f.help;
      wrap.appendChild(h);
    }
    return wrap;
  }

  function applyPreset(name) {
    const p = state.presets.find((x) => x.name === name);
    if (!p) return;
    if (p.family !== state.family) {
      familySel.value = p.family;
      renderFamily(p.family);
    }
    Object.keys(p).forEach((k) => {
      if (k === "family" || k === "name") return;
      const wrap = fieldGrid.querySelector('.field[data-key="' + k + '"]');
      if (!wrap) return;
      const el = wrap.querySelector("input,select");
      if (!el) return;
      if (Array.isArray(p[k])) el.value = p[k].join(",");
      else if (p[k] != null) el.value = p[k];
    });
    toast("已套用预设 " + name);
    previewSoon(30);
  }

  /* ---------------------------------------------------------------- 取值 */
  function collect() {
    const spec = { family: state.family };
    fieldGrid.querySelectorAll(".field").forEach((wrap) => {
      const key = wrap.dataset.key;
      const typ = wrap.dataset.typ;
      const el = wrap.querySelector("input,select");
      if (!el) return;
      const raw = (el.value || "").trim();
      if (raw === "") return;
      if (typ === "int_list") {
        const arr = raw.replace(/，/g, ",").replace(/、/g, ",").split(",")
          .map((s) => parseInt(s, 10)).filter((n) => !isNaN(n));
        if (arr.length) spec[key] = arr;
      } else if (typ === "int") {
        const n = parseInt(raw, 10);
        if (!isNaN(n)) spec[key] = n;
      } else if (typ === "select") {
        const n = Number(raw);
        spec[key] = isNaN(n) ? raw : n;
      } else {
        const n = Number(raw);
        if (!isNaN(n)) spec[key] = n;
      }
    });
    return spec;
  }

  /* ---------------------------------------------------------------- 预览 */
  function previewSoon(delay) {
    clearTimeout(state.timer);
    state.timer = setTimeout(doPreview, delay == null ? 380 : delay);
  }

  async function doPreview() {
    const spec = collect();
    const box = $("#fpPreview");
    try {
      const d = await api("/api/footprint/preview", { method: "POST", body: { spec } });
      state.lastSvg = d.svg;
      box.innerHTML = d.svg;
      renderSummary(d.summary);
      renderWarn(d.warnings);
      showFpError(null);
    } catch (e) {
      box.innerHTML = '<p class="placeholder">预览失败：' + esc(e.message) + "</p>";
    }
  }

  function renderSummary(s) {
    if (!s) return;
    const chips = [
      s.name,
      s.pad_count + " pads",
      "本体 " + s.body.x + "×" + s.body.y + " mm",
      "高 " + s.body.height + " mm",
      "庭院 " + (s.extent.x2 - s.extent.x1).toFixed(2) + "×" + (s.extent.y2 - s.extent.y1).toFixed(2) + " mm",
      "焊盘面积 " + s.pad_area_mm2 + " mm²",
    ];
    $("#fpSummary").innerHTML = chips.map((c) => '<span class="chip">' + esc(c) + "</span>").join("");
  }

  function renderWarn(list) {
    const el = $("#fpWarn");
    if (!list || !list.length) { el.innerHTML = ""; return; }
    el.innerHTML = "<b>需要注意</b><ul>" + list.map((w) => "<li>" + esc(w) + "</li>").join("") + "</ul>";
  }

  function showFpError(msg) {
    const el = $("#fpError");
    if (!msg) { el.classList.add("hidden"); el.innerHTML = ""; return; }
    el.classList.remove("hidden");
    el.innerHTML = "<b>" + esc(msg) + "</b>";
  }

  /* ---------------------------------------------------------------- 生成 */
  async function doGenerate() {
    const spec = collect();
    const missing = [];
    fieldGrid.querySelectorAll(".field").forEach((wrap) => {
      const el = wrap.querySelector("input,select");
      const lab = wrap.querySelector("label");
      if (!el || !lab) return;
      if (lab.textContent.indexOf("*") < 0) return;
      if ((el.value || "").trim() === "") missing.push(lab.textContent.replace(" *", ""));
    });
    if (missing.length) {
      showFpError("请先填写必填项：" + missing.join("、"));
      return;
    }

    const btn = $("#genBtn");
    loading(btn, true);
    showFpError(null);
    try {
      const d = await api("/api/footprint/generate", { method: "POST", body: { spec } });
      $("#fpPreview").innerHTML = d.svg;
      renderSummary(d.summary);
      renderWarn(d.warnings);
      renderChecks(d.checks);
      renderFiles(d);
      toast("已生成 " + d.files.length + " 个文件");
    } catch (e) {
      showFpError(e.message + (e.detail && e.detail.hint ? "（" + e.detail.hint + "）" : ""));
    } finally {
      loading(btn, false);
    }
  }

  function renderChecks(checks) {
    $("#fpChecks").innerHTML = (checks || []).map((c) => {
      const cls = c.ok ? (c.unverified ? "v" : "ok") : "bad";
      const mark = c.ok ? (c.unverified ? "!" : "✓") : "✗";
      return '<div class="ck ' + cls + '"><span class="st">' + mark + '</span>' +
        '<span><span class="fm">' + esc(c.format) + " · " + esc(c.file) + "</span><br>" + esc(c.detail) + "</span></div>";
    }).join("");
  }

  function renderFiles(d) {
    const rows = d.files.map((f) =>
      '<a class="fl" href="' + esc(f.url) + '" download>' +
      '<span class="fn">' + esc(f.name) + '</span><span class="fs">' + fmtSize(f.size) + " ↓</span></a>"
    ).join("");
    $("#fpFiles").innerHTML = rows +
      '<a class="btn btn-ghost btn-sm zip" href="' + esc(d.zip_url) + '">下载整包 ZIP</a>';
  }

  /* ---------------------------------------------------------------- 规格书 */
  const drop = $("#dropZone");
  const fileInput = $("#fileInput");

  ["dragenter", "dragover"].forEach((ev) =>
    drop.addEventListener(ev, (e) => { e.preventDefault(); drop.classList.add("is-over"); }));
  ["dragleave", "drop"].forEach((ev) =>
    drop.addEventListener(ev, (e) => { e.preventDefault(); drop.classList.remove("is-over"); }));
  drop.addEventListener("drop", (e) => {
    const f = e.dataTransfer.files && e.dataTransfer.files[0];
    if (f) uploadFile(f);
  });
  fileInput.addEventListener("change", () => {
    if (fileInput.files && fileInput.files[0]) uploadFile(fileInput.files[0]);
  });

  async function uploadFile(file) {
    if (file.size > 40 * 1024 * 1024) { toast("文件超过 40MB", true); return; }
    toast("正在解析 " + file.name + " …");
    try {
      const res = await fetch("/api/footprint/upload?filename=" + encodeURIComponent(file.name), {
        method: "POST",
        body: file,
        headers: { "Content-Type": file.type || "application/octet-stream" },
      });
      const j = await res.json();
      if (!j.ok) throw new Error((j.error && j.error.message) || "上传失败");
      state.doc = j.data;
      renderDoc();
      autofill(j.data.hints || {});
    } catch (e) {
      toast("解析失败：" + e.message, true);
    }
  }

  function renderDoc() {
    const d = state.doc;
    const info = $("#docInfo");
    info.classList.remove("hidden");
    info.innerHTML =
      "<div>" + esc(d.filename) + " · " + (d.kind === "pdf" ? d.page_count + " 页" : "图片") +
      " · " + (d.has_text_layer ? "含文字层" : "无文字层") + "</div>" +
      (d.notice ? '<div class="warn-line">' + esc(d.notice) + "</div>" : "");

    const tabs = $("#pageTabs");
    tabs.innerHTML = d.pages.map((p, i) =>
      '<button data-i="' + i + '" class="' + (i === 0 ? "is-active" : "") + '">' + esc(p.label) + "</button>").join("");
    $$("#pageTabs button").forEach((b) => {
      b.addEventListener("click", () => {
        $$("#pageTabs button").forEach((x) => x.classList.toggle("is-active", x === b));
        showPage(Number(b.dataset.i));
      });
    });
    showPage(0);
    renderSnippets(d.snippets || []);
  }

  function showPage(i) {
    const p = state.doc.pages[i];
    if (!p) return;
    $("#pageViewer").classList.remove("hidden");
    const img = $("#pageImg");
    img.src = p.url;
    img.style.width = state.zoom * 100 + "%";
    $("#zoomVal").textContent = Math.round(state.zoom * 100) + "%";
    $("#pageOpen").href = p.url;
  }

  function renderSnippets(snips) {
    const el = $("#snippets");
    if (!snips.length) {
      el.innerHTML = '<div class="empty">未提取到尺寸文本（图片或扫描件）。请对照左侧图在中间手工填写。</div>';
      return;
    }
    el.innerHTML = snips.map((s) =>
      '<div class="snip" title="点击复制">' + esc(s) + "</div>").join("");
    $$("#snippets .snip").forEach((n) => {
      n.addEventListener("click", () => {
        const t = n.textContent;
        if (navigator.clipboard) navigator.clipboard.writeText(t);
        toast("已复制：" + t.slice(0, 28));
      });
    });
  }

  function autofill(h) {
    if (!h || (!h.family && !h.pitch && !h.pin_count)) {
      toast("已载入页面，尺寸请手工填写", true);
      return;
    }
    const fam = mapFamily(h.family);
    let filled = 0;
    if (fam) {
      familySel.value = fam;
      renderFamily(fam);
      filled++;
    }
    const set = (key, val) => {
      const wrap = fieldGrid.querySelector('.field[data-key="' + key + '"]');
      if (!wrap || val == null || val === "" || val === 0) return;
      const el = wrap.querySelector("input,select");
      if (!el) return;
      el.value = val;
      filled++;
    };
    set("pin_count", h.pin_count);
    set("pitch", h.pitch);
    if (Array.isArray(h.body) && h.body.length === 2) {
      const [a, b] = h.body;
      set("body_x", Math.max(a, b));
      set("body_y", Math.min(a, b));
    }
    if (fam === "BGA") set("ball_diameter", h.ball);
    if (/DFN/i.test(h.family || "")) set("sides", 2);
    toast("已从规格书预填 " + filled + " 项，请核对后生成");
    previewSoon(120);
  }

  function mapFamily(raw) {
    const s = (raw || "").toUpperCase();
    if (!s) return "";
    if (/^(QFN|DFN|SON)/.test(s)) return "QFN";
    if (/QFP/.test(s)) return "QFP";
    if (/(SOIC|SOP|TSSOP|SSOP|MSOP|SOT)/.test(s)) return "SOIC";
    if (/(BGA|WLCSP|CSP)/.test(s)) return "BGA";
    if (/DIP/.test(s)) return "DIP";
    return "";
  }

  /* ---------------------------------------------------------------- 事件 */
  familySel.addEventListener("change", () => renderFamily(familySel.value));
  $("#genBtn").addEventListener("click", doGenerate);
  $("#previewBtn").addEventListener("click", () => previewSoon(0));
  $("#zoomIn").addEventListener("click", () => { state.zoom = Math.min(3, state.zoom + 0.25); showPageCurrent(); });
  $("#zoomOut").addEventListener("click", () => { state.zoom = Math.max(0.35, state.zoom - 0.25); showPageCurrent(); });

  function showPageCurrent() {
    const active = $("#pageTabs button.is-active");
    if (active) showPage(Number(active.dataset.i));
  }

  window.FP = {
    onShow() {
      if (!state.inited) init();
      else if (!state.lastSvg) previewSoon(30);
    },
  };

  init();

  /* 深链: /?preset=SOIC-8_3.9x4.9mm_P1.27mm&gen=1
     便于把"某个封装"直接发给同事, 也用于端到端验证。 */
  const qs = new URLSearchParams(location.search);
  if (qs.get("preset")) {
    setTimeout(() => {
      const nav = $('.nav-item[data-page="footprint"]');
      if (nav) nav.click();
      applyPreset(qs.get("preset"));
      if (qs.get("gen") === "1") setTimeout(doGenerate, 700);
    }, 400);
  }
})();

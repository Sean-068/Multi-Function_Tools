/* 视频解析页 */
(function () {
  "use strict";
  const { api, toast, esc, fmtDur, fmtSize, loading, $, $$ } = window.TB;

  let current = null; // 最近一次解析结果

  const urlInput = $("#videoUrl");
  const parseBtn = $("#parseBtn");
  const errBox = $("#videoError");

  function showError(err) {
    const d = err.detail || {};
    errBox.classList.remove("hidden");
    errBox.innerHTML =
      "<b>" + esc(d.message || err.message) + "</b>" +
      (d.hint ? '<div class="alert-hint">建议: ' + esc(d.hint) + "</div>" : "");
  }
  function clearError() { errBox.classList.add("hidden"); errBox.innerHTML = ""; }

  async function doParse() {
    const raw = urlInput.value.trim();
    if (!raw) { toast("请先粘贴链接", true); return; }
    clearError();
    loading(parseBtn, true);
    const slow = /douyin|iesdouyin/i.test(raw);
    startTimer(slow);
    try {
      const data = await api("/api/video/parse", { method: "POST", body: { url: raw } });
      current = data;
      render(data);
      toast("解析成功");
    } catch (e) {
      $("#videoResult").classList.add("hidden");
      $("#videoIntro").classList.remove("hidden");
      showError(e);
    } finally {
      stopTimer();
      loading(parseBtn, false);
    }
  }

  /* 抖音要本机浏览器渲染, 15–20 秒的等待必须有反馈, 否则像卡死 */
  let timerId = null;
  function startTimer(slow) {
    const el = $("#parseTimer");
    if (!el) return;
    let s = 0;
    el.classList.remove("hidden");
    el.textContent = "· 解析中… 0s";
    timerId = setInterval(() => {
      s += 1;
      let extra = "";
      if (slow && s >= 3) extra = "（抖音需本机浏览器打开页面，请稍等）";
      else if (s >= 8) extra = "（上游较慢，仍在进行）";
      el.textContent = "· 解析中… " + s + "s" + extra;
    }, 1000);
  }
  function stopTimer() {
    if (timerId) clearInterval(timerId);
    timerId = null;
    const el = $("#parseTimer");
    if (el) { el.classList.add("hidden"); el.textContent = ""; }
  }

  function render(d) {
    $("#videoIntro").classList.add("hidden");
    $("#videoResult").classList.remove("hidden");
    $("#vPlatform").textContent = platformName(d.platform);
    $("#vTitle").textContent = d.title || "(无标题)";
    $("#vAuthor").textContent = [d.author, fmtDur(d.duration)].filter(Boolean).join(" · ");

    const cover = $("#vCover");
    if (d.cover_url) { cover.src = d.cover_url; cover.style.display = ""; }
    else { cover.style.display = "none"; }

    const stats = d.stats || {};
    $("#vStats").innerHTML = Object.entries(stats)
      .filter(([, v]) => v !== "" && v !== 0 && v != null)
      .map(([k, v]) => "<span>" + esc(k) + " " + esc(fmtNum(v)) + "</span>")
      .join("");

    renderPlayer(d);
    renderVariants(d);
    renderDetail(d);
    renderImages(d);
    renderWarnings(d);
    resetSummary();
  }

  function renderWarnings(d) {
    const box = $("#videoWarn");
    const list = d.warnings || [];
    if (!list.length) { box.innerHTML = ""; return; }
    box.innerHTML = "<b>提示</b><ul>" + list.map((w) => "<li>" + esc(w) + "</li>").join("") + "</ul>";
  }

  function platformName(p) {
    return { bilibili: "哔哩哔哩", douyin: "抖音", xiaohongshu: "小红书", generic: "通用链接" }[p] || p;
  }

  function fmtNum(v) {
    const n = Number(v);
    if (!isFinite(n)) return v;
    if (n >= 10000) return (n / 10000).toFixed(1) + "万";
    return String(n);
  }

  function renderPlayer(d) {
    const box = $("#videoPlayer");
    const playable = (d.variants || []).find((v) => v.kind === "video" && v.has_audio)
      || (d.variants || []).find((v) => v.kind === "video");
    if (!playable) {
      box.innerHTML = d.image_urls && d.image_urls.length
        ? '<div class="ph">该内容为图文，无视频可播放</div>'
        : '<div class="ph">没有拿到可播放的直链</div>';
      return;
    }
    box.innerHTML =
      '<video controls preload="metadata" playsinline poster="' + esc(d.cover_url || "") + '" src="' +
      esc(playable.stream_url) + '"></video>';
  }

  function renderVariants(d) {
    const list = $("#variantList");
    const vs = (d.variants || []).filter((v) => v.kind !== "image");
    if (!vs.length) {
      list.innerHTML = '<p class="placeholder">这条只解析到了作品信息，没有拿到可下载的直链。</p>';
      $("#downloadNote").textContent =
        "手动直链：在浏览器打开该视频 → F12 打开开发者工具 → Network 面板 → 筛选 mp4 → " +
        "刷新并播放 → 右键复制那条 .mp4 请求的地址 → 粘回上方输入框，即可下载。";
      return;
    }
    list.innerHTML = vs.map((v) => {
      const meta = [v.format, v.codec, v.size ? fmtSize(v.size) : (v.bandwidth ? Math.round(v.bandwidth / 1000) + " kbps" : "")]
        .filter(Boolean).join(" · ");
      return '<div class="variant">' +
        '<span class="q">' + esc(v.quality || "—") + "</span>" +
        '<span class="vt" title="' + esc(v.label) + '">' + esc(v.label) + "</span>" +
        '<span class="fmt">' + esc(meta) + "</span>" +
        '<a class="dl" href="' + esc(v.download_url) + '" download>下载</a>' +
        "</div>";
    }).join("");

    const dashOnly = vs.some((v) => v.kind === "video" && !v.has_audio) &&
      !vs.some((v) => v.kind === "video" && v.has_audio);
    const notes = [];
    if (dashOnly) notes.push("当前只有 DASH 分离流（画面无音轨）。要带声音的成品，请配置 Cookie 后重新解析获取 MP4 合一版本。");
    if (!d.has_subtitles) notes.push("未取到字幕：总结将仅依据标题与简介。");
    $("#downloadNote").textContent = notes.join(" ");
  }

  function renderDetail(d) {
    const rows = [
      ["平台", platformName(d.platform)],
      ["ID", d.video_id],
      ["作者", d.author || "—"],
      ["发布", d.published_at || "—"],
      ["时长", fmtDur(d.duration) || "—"],
      ["标签", (d.tags || []).slice(0, 12).join(" / ") || "—"],
      ["字幕", d.has_subtitles ? d.subtitle_count + " 条" : "无"],
      ["章节", (d.chapters || []).length ? d.chapters.length + " 个" : "无"],
      ["源地址", d.source_url || "—"],
    ];
    if (d.description) rows.push(["简介", d.description]);
    $("#detailList").innerHTML = rows.map(([k, v]) =>
      "<dt>" + esc(k) + "</dt><dd>" + esc(v) + "</dd>").join("");
  }

  function renderImages(d) {
    const wrap = $("#imgsWrap");
    const imgs = d.image_urls || [];
    if (!imgs.length) { wrap.classList.add("hidden"); return; }
    wrap.classList.remove("hidden");
    $("#imgGrid").innerHTML = imgs.map((u, i) =>
      '<a href="' + esc(u) + '" target="_blank" rel="noopener"><img loading="lazy" src="' + esc(u) + '" alt="图 ' + (i + 1) + '"></a>'
    ).join("");
  }

  function resetSummary() {
    $("#sumBody").innerHTML = '<p class="placeholder">点击「生成总结」。有字幕时依据字幕，无字幕时依据简介；未配置大模型会使用本地摘要。</p>';
    $("#sumEngine").textContent = "";
  }

  async function doSummary() {
    if (!current) return;
    const btn = $("#sumBtn");
    loading(btn, true);
    $("#sumBody").innerHTML = '<p class="placeholder">正在分析内容…</p>';
    try {
      const d = await api("/api/video/summarize", {
        method: "POST",
        body: { url: current.source_url || urlInput.value.trim(), style: $("#sumStyle").value },
      });
      renderSummary(d);
    } catch (e) {
      $("#sumBody").innerHTML = '<p class="placeholder">总结失败：' + esc(e.message) + "</p>";
      showError(e);
    } finally {
      loading(btn, false);
    }
  }

  function renderSummary(d) {
    $("#sumEngine").textContent = d.engine_label || d.engine || "";
    let html = "";
    if (d.tldr) html += '<p class="tldr">' + esc(d.tldr) + "</p>";
    if (d.points && d.points.length) {
      html += "<ul>" + d.points.map((p) => "<li>" + esc(p) + "</li>").join("") + "</ul>";
    }
    if (d.outline && d.outline.length) {
      html += '<div class="outline">' + d.outline.map((o) =>
        '<div class="row"><span class="t">' + esc(o.desc || "") + "</span><span>" + esc(o.title || "") + "</span></div>"
      ).join("") + "</div>";
    }
    if (d.tags && d.tags.length) {
      html += '<div class="tags">' + d.tags.map((t) => '<span class="tag">' + esc(t) + "</span>").join("") + "</div>";
    }
    if (d.note) html += '<p class="note" style="margin-top:12px">' + esc(d.note) + "</p>";
    $("#sumBody").innerHTML = html || '<p class="placeholder">没有可用内容。</p>';
  }

  /* 事件 */
  parseBtn.addEventListener("click", doParse);
  urlInput.addEventListener("keydown", (e) => {
    if (e.key === "Enter") { e.preventDefault(); doParse(); }
  });
  document.addEventListener("keydown", (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key === "Enter" && $("#page-video").classList.contains("is-active")) {
      doParse();
    }
  });

  $$(".tab").forEach((tab) => {
    tab.addEventListener("click", () => {
      $$(".tab").forEach((t) => t.classList.toggle("is-active", t === tab));
      $$(".tab-pane").forEach((p) => p.classList.toggle("is-active", p.dataset.pane === tab.dataset.tab));
    });
  });

  $("#sumBtn").addEventListener("click", doSummary);

  /* 深链: /?u=<encodeURIComponent(视频链接)>  可选 &sum=1 自动总结
     既方便分享具体解析结果, 也是端到端验证的入口。 */
  const qs = new URLSearchParams(location.search);
  if (qs.get("u")) {
    urlInput.value = qs.get("u");
    doParse().then(() => {
      if (qs.get("sum") === "1") {
        const tab = $('.tab[data-tab="summary"]');
        if (tab) tab.click();
        doSummary();
      }
    });
  }
})();

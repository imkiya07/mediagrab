"use strict";

// ---------- tabs ----------
document.querySelectorAll(".tab").forEach(btn => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".tab").forEach(b => b.classList.toggle("active", b === btn));
    document.querySelectorAll(".panel").forEach(p => p.classList.toggle("active", p.id === "tab-" + btn.dataset.tab));
  });
});

// ---------- helpers ----------
function showStatus(el, msg, kind) {
  el.hidden = !msg;
  el.textContent = msg || "";
  el.className = "status " + (kind || "info");
}
async function copyText(text, btn) {
  try { await navigator.clipboard.writeText(text); }
  catch (e) {
    const ta = document.createElement("textarea");
    ta.value = text; document.body.appendChild(ta); ta.select();
    document.execCommand("copy"); ta.remove();
  }
  if (btn) { const old = btn.textContent; btn.textContent = "✅ Copied"; setTimeout(() => btn.textContent = old, 1200); }
}
function fileNameFromUrl(u, fallback) {
  try {
    const path = new URL(u).pathname;
    const base = path.split("/").pop() || "";
    return base.length > 3 ? base : fallback;
  } catch (e) { return fallback; }
}
function downloadHref(mediaUrl, name) {
  return "/api/download?url=" + encodeURIComponent(mediaUrl) + "&name=" + encodeURIComponent(name);
}

// ---------- save / share ----------
function showToast(msg, kind) {
  let t = document.getElementById("toast");
  if (!t) { t = document.createElement("div"); t.id = "toast"; document.body.appendChild(t); }
  t.textContent = msg;
  t.className = "toast" + (kind === "error" ? " error" : "");
  t.hidden = false;
  clearTimeout(showToast._timer);
  showToast._timer = setTimeout(() => { t.hidden = true; }, 3600);
}
function mimeFromName(name) {
  const ext = (name.split(".").pop() || "").toLowerCase();
  return { jpg: "image/jpeg", jpeg: "image/jpeg", png: "image/png", webp: "image/webp",
           gif: "image/gif", mp4: "video/mp4", webm: "video/webm", mov: "video/quicktime",
           m4v: "video/mp4" }[ext] || "";
}
function triggerBlobDownload(blob, name) {
  const a = document.createElement("a");
  const href = URL.createObjectURL(blob);
  a.href = href; a.download = name;
  document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(href), 4000);
}
async function shareBlob(blob, name) {
  const file = new File([blob], name, { type: blob.type || mimeFromName(name) });
  let canShareFiles = false;
  try { canShareFiles = !!(navigator.canShare && navigator.canShare({ files: [file] })); }
  catch (e) { canShareFiles = false; }
  if (canShareFiles) {
    try { await navigator.share({ files: [file] }); return; }
    catch (e) { if (e && e.name === "AbortError") return; /* other errors: fall back to download */ }
  }
  triggerBlobDownload(blob, name);
  showToast("Share not supported here — file downloaded instead");
}
async function shareMedia(mediaUrl, name, btn) {
  const old = btn.textContent;
  btn.disabled = true; btn.textContent = "⏳ Preparing…";
  try {
    const resp = await fetch(downloadHref(mediaUrl, name));
    if (!resp.ok) throw new Error("fetch failed");
    const blob = await resp.blob();
    await shareBlob(blob, name);
  } catch (e) {
    showToast("⚠️ Couldn't fetch the file for sharing — try Download instead.", "error");
  } finally {
    btn.disabled = false; btn.textContent = old;
  }
}
function buildShareButton(mediaUrl, name, className) {
  const b = document.createElement("button");
  b.className = className;
  b.textContent = "📤 Save / Share";
  b.addEventListener("click", () => shareMedia(mediaUrl, name, b));
  return b;
}

// ---------- downloader ----------
const urlInput = document.getElementById("urlInput");
const extractBtn = document.getElementById("extractBtn");
const extractStatus = document.getElementById("extractStatus");
const results = document.getElementById("results");
let currentImages = [];

extractBtn.addEventListener("click", async () => {
  const url = urlInput.value.trim();
  if (!url) { showStatus(extractStatus, "Paste a product or video link first.", "error"); return; }
  extractBtn.disabled = true;
  extractBtn.textContent = "⏳ Extracting…";
  showStatus(extractStatus, "Fetching the page and reading its media…", "info");
  results.hidden = true;
  try {
    const resp = await fetch("/api/extract", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url })
    });
    const data = await resp.json();
    if (data.error) {
      showStatus(extractStatus, data.error, "error");
      return;
    }
    showStatus(extractStatus, "", "info");
    renderResults(data);
  } catch (e) {
    showStatus(extractStatus, "Something went wrong while fetching. Try again.", "error");
  } finally {
    extractBtn.disabled = false;
    extractBtn.textContent = "Extract media";
  }
});
urlInput.addEventListener("keydown", e => { if (e.key === "Enter") extractBtn.click(); });

function renderResults(data) {
  document.getElementById("platformBadge").textContent = data.platform || "";
  document.getElementById("pageTitle").textContent = data.page_title || "Untitled page";
  const note = document.getElementById("resultNote");
  if (note) {
    note.hidden = !data.note;
    note.textContent = data.note || "";
  }
  const grid = document.getElementById("imageGrid");
  const vlist = document.getElementById("videoList");
  grid.innerHTML = ""; vlist.innerHTML = "";
  currentImages = data.images || [];

  document.getElementById("imagesHead").hidden = currentImages.length === 0;
  document.getElementById("downloadAllBtn").hidden = currentImages.length < 2;
  currentImages.forEach((img, i) => {
    const name = fileNameFromUrl(img.url, "image-" + (i + 1) + ".jpg");
    const div = document.createElement("div");
    div.className = "media-item";
    const im = document.createElement("img");
    im.src = img.url; im.alt = ""; im.loading = "lazy"; im.referrerPolicy = "no-referrer";
    const a = document.createElement("a");
    a.className = "dl"; a.textContent = "⬇️ Download";
    a.href = downloadHref(img.url, name);
    const wm = document.createElement("button");
    wm.className = "wm-btn"; wm.textContent = "🧽 Watermark সরাও / Remove";
    const panel = buildCleanPanel(img.url, "image");
    panel.hidden = true;
    wm.addEventListener("click", () => { panel.hidden = !panel.hidden; });
    div.appendChild(im); div.appendChild(a);
    div.appendChild(buildShareButton(img.url, name, "share-btn"));
    div.appendChild(wm); div.appendChild(panel);
    grid.appendChild(div);
  });

  const videos = data.videos || [];
  document.getElementById("videosHead").hidden = videos.length === 0;
  videos.forEach((v, i) => {
    const row = document.createElement("div");
    row.className = "video-row";
    const q = document.createElement("span");
    q.className = "q"; q.textContent = "🎬 " + (v.quality || "video") + " · " + (v.ext || "mp4");
    const vname = "video-" + (v.quality || i) + "." + (v.ext || "mp4");
    const a = document.createElement("a");
    a.className = "dl"; a.textContent = "⬇️ Download";
    a.href = downloadHref(v.url, vname);
    const wm = document.createElement("button");
    wm.className = "btn small"; wm.textContent = "🧽 Watermark সরাও / Remove";
    const wrap = document.createElement("div");
    wrap.className = "video-wrap";
    const panel = buildCleanPanel(v.url, "video");
    panel.hidden = true;
    wm.addEventListener("click", () => { panel.hidden = !panel.hidden; });
    row.appendChild(q); row.appendChild(a);
    row.appendChild(buildShareButton(v.url, vname, "btn small"));
    row.appendChild(wm);
    wrap.appendChild(row); wrap.appendChild(panel);
    vlist.appendChild(wrap);
  });

  results.hidden = false;
  results.scrollIntoView({ behavior: "smooth", block: "start" });
}

document.getElementById("downloadAllBtn").addEventListener("click", () => {
  // Browsers throttle multi-downloads; stagger slightly.
  currentImages.forEach((img, i) => {
    setTimeout(() => {
      const a = document.createElement("a");
      a.href = downloadHref(img.url, fileNameFromUrl(img.url, "image-" + (i + 1) + ".jpg"));
      document.body.appendChild(a); a.click(); a.remove();
    }, i * 450);
  });
});

// ---------- watermark remover ----------
function buildCleanPanel(mediaUrl, mediaType) {
  const panel = document.createElement("div");
  panel.className = "clean-panel";

  const regionRow = document.createElement("div");
  regionRow.className = "clean-row";
  const regionSel = document.createElement("select");
  regionSel.className = "clean-region";
  [["bottom-right", "↘ Bottom-right"], ["bottom-left", "↙ Bottom-left"],
   ["top-right", "↗ Top-right"], ["top-left", "↖ Top-left"]].forEach(([val, label]) => {
    const o = document.createElement("option"); o.value = val; o.textContent = label;
    regionSel.appendChild(o);
  });
  const modeSel = document.createElement("select");
  modeSel.className = "clean-mode";
  [["delogo", "Delogo (blend over)"], ["crop", "Crop (cut strip off)"]].forEach(([val, label]) => {
    const o = document.createElement("option"); o.value = val; o.textContent = label;
    modeSel.appendChild(o);
  });
  regionRow.appendChild(regionSel); regionRow.appendChild(modeSel);
  panel.appendChild(regionRow);

  const sizeRow = document.createElement("div");
  sizeRow.className = "clean-row sliders";
  function slider(label, cls, min, max, val) {
    const wrap = document.createElement("label");
    wrap.className = "slider-wrap";
    const span = document.createElement("span");
    span.textContent = label + " " + val + "%";
    const input = document.createElement("input");
    input.type = "range"; input.min = min; input.max = max; input.value = val;
    input.className = cls;
    input.addEventListener("input", () => { span.textContent = label + " " + input.value + "%"; });
    wrap.appendChild(span); wrap.appendChild(input);
    return wrap;
  }
  sizeRow.appendChild(slider("Width", "clean-w", 5, 60, 22));
  sizeRow.appendChild(slider("Height", "clean-h", 4, 40, 12));
  panel.appendChild(sizeRow);

  const btnRow = document.createElement("div");
  btnRow.className = "clean-row";
  const btn = document.createElement("button");
  btn.className = "btn primary clean-go";
  btn.textContent = "🧽 Remove watermark";
  const status = document.createElement("span");
  status.className = "clean-status";
  const out = document.createElement("a");
  out.className = "dl clean-out";
  out.textContent = "⬇️ Download cleaned file";
  out.hidden = true;
  const shareOut = document.createElement("button");
  shareOut.className = "btn small clean-share";
  shareOut.textContent = "📤 Save / Share";
  shareOut.hidden = true;
  shareOut.addEventListener("click", () => { if (out._blob) shareBlob(out._blob, out.download || "mediagrab-clean"); });
  btnRow.appendChild(btn); btnRow.appendChild(status); btnRow.appendChild(out); btnRow.appendChild(shareOut);
  panel.appendChild(btnRow);

  btn.addEventListener("click", async () => {
    btn.disabled = true;
    out.hidden = true;
    shareOut.hidden = true;
    out._blob = null;
    status.textContent = "⏳ Processing on the server — this can take a minute…";
    try {
      const resp = await fetch("/api/clean", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          media_url: mediaUrl,
          media_type: mediaType,
          region: regionSel.value,
          mode: modeSel.value,
          w_pct: Number(panel.querySelector(".clean-w").value),
          h_pct: Number(panel.querySelector(".clean-h").value)
        })
      });
      const ctype = resp.headers.get("Content-Type") || "";
      if (!resp.ok || ctype.includes("application/json")) {
        const data = await resp.json().catch(() => ({}));
        status.textContent = "⚠️ " + (data.error || "Cleaning failed. Try again.");
        return;
      }
      const blob = await resp.blob();
      if (out.href && out.href.startsWith("blob:")) URL.revokeObjectURL(out.href);
      out.href = URL.createObjectURL(blob);
      out.download = mediaType === "video" ? "mediagrab-clean.mp4" : "mediagrab-clean.png";
      out._blob = blob;
      out.hidden = false;
      shareOut.hidden = false;
      status.textContent = "✅ Done";
    } catch (e) {
      status.textContent = "⚠️ Cleaning failed. Try again.";
    } finally {
      btn.disabled = false;
    }
  });
  return panel;
}

const cleanLoadBtn = document.getElementById("cleanLoadBtn");
if (cleanLoadBtn) {
  cleanLoadBtn.addEventListener("click", () => {
    const url = document.getElementById("cleanUrlInput").value.trim();
    const holder = document.getElementById("cleanStandalone");
    holder.innerHTML = "";
    if (!url) return;
    const lower = url.toLowerCase().split("?")[0];
    const type = /\.(mp4|webm|mov|m4v|mkv)$/.test(lower) ? "video" : "image";
    holder.appendChild(buildCleanPanel(url, type));
  });
}

// ---------- generator ----------
const genStatus = document.getElementById("genStatus");
const regenBtn = document.getElementById("regenBtn");

async function runGenerate() {
  const name = document.getElementById("gName").value.trim();
  if (!name) { showStatus(genStatus, "Enter the product name first.", "error"); return; }
  showStatus(genStatus, "", "info");
  const payload = {
    name,
    price: document.getElementById("gPrice").value.trim(),
    benefits: document.getElementById("gBenefits").value.trim(),
    platform: document.getElementById("gPlatform").value,
    language: document.getElementById("gLanguage").value,
    tone: document.getElementById("gTone").value
  };
  try {
    const resp = await fetch("/api/generate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload)
    });
    const data = await resp.json();
    renderGenerated(data);
    regenBtn.hidden = false;
  } catch (e) {
    showStatus(genStatus, "Generation failed. Try again.", "error");
  }
}
document.getElementById("generateBtn").addEventListener("click", runGenerate);
regenBtn.addEventListener("click", runGenerate);

function renderGenerated(data) {
  const list = document.getElementById("titleList");
  list.innerHTML = "";
  (data.titles || []).forEach((t, i) => {
    const div = document.createElement("div");
    div.className = "title-item";
    const n = document.createElement("span");
    n.className = "n"; n.textContent = (i + 1) + ".";
    div.appendChild(n);
    div.appendChild(document.createTextNode(t));
    div.title = "Tap to copy";
    div.addEventListener("click", () => copyText(t, null));
    list.appendChild(div);
  });
  document.getElementById("captionOut").textContent = data.caption || "";
  document.getElementById("descOut").textContent = data.description || "";
  document.getElementById("tagsOut").textContent = data.hashtags || "";
  document.getElementById("genResults").hidden = false;
}

document.querySelectorAll(".copy-btn").forEach(btn => {
  btn.addEventListener("click", () => {
    const el = document.getElementById(btn.dataset.copy);
    if (el) copyText(el.textContent, btn);
  });
});

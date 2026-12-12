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
    div.appendChild(im); div.appendChild(a);
    grid.appendChild(div);
  });

  const videos = data.videos || [];
  document.getElementById("videosHead").hidden = videos.length === 0;
  videos.forEach((v, i) => {
    const row = document.createElement("div");
    row.className = "video-row";
    const q = document.createElement("span");
    q.className = "q"; q.textContent = "🎬 " + (v.quality || "video") + " · " + (v.ext || "mp4");
    const a = document.createElement("a");
    a.className = "dl"; a.textContent = "⬇️ Download";
    a.href = downloadHref(v.url, "video-" + (v.quality || i) + "." + (v.ext || "mp4"));
    row.appendChild(q); row.appendChild(a);
    vlist.appendChild(row);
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

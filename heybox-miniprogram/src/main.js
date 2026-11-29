/**
 * PackLore · Heybox offline wiki (retrieval only, no AI).
 * Data lives in ./public/data (bundled; production CSP blocks page network).
 */
import { ui } from "@heybox/hb-sdk";

const DATA = "./data";
const cache = { catalog: null, search: null, items: null, kubejs: null, chapters: {} };

async function loadJSON(path) {
  const r = await fetch(path);
  if (!r.ok) throw new Error(`加载失败 ${path}: ${r.status}`);
  return r.json();
}

async function ensureCatalog() {
  if (!cache.catalog) cache.catalog = await loadJSON(`${DATA}/catalog.json`);
  return cache.catalog;
}
async function ensureSearch() {
  if (!cache.search) cache.search = await loadJSON(`${DATA}/search.json`);
  return cache.search;
}
async function ensureItems() {
  if (!cache.items) cache.items = await loadJSON(`${DATA}/items.json`);
  return cache.items;
}
async function ensureKube() {
  if (!cache.kubejs) cache.kubejs = await loadJSON(`${DATA}/kubejs.json`);
  return cache.kubejs;
}
async function loadChapter(id) {
  if (!cache.chapters[id]) {
    cache.chapters[id] = await loadJSON(`${DATA}/chapters/${id}.json`);
  }
  return cache.chapters[id];
}

function $(sel) {
  return document.querySelector(sel);
}

function setTitle(t) {
  $("#page-title").textContent = t;
}

function navigate(hash) {
  location.hash = hash;
}

function parseRoute() {
  const h = (location.hash || "#/").replace(/^#/, "");
  const [path, qs] = h.split("?");
  const parts = path.split("/").filter(Boolean);
  const params = Object.fromEntries(new URLSearchParams(qs || ""));
  return { parts, params };
}

function matchHomeCategory(groupTitle, cat) {
  return (cat.match || []).some((k) => groupTitle.includes(k));
}

function renderHome(view, catalog) {
  setTitle("乌托邦整合包 Wiki");
  const cats = catalog.home_categories || [];
  view.innerHTML = `
    <section class="hero">
      <h2>超级全面 · 离线检索百科</h2>
      <p>收录任务 Wiki、机制必看、维度/BOSS、商店、饮食、装备与 KubeJS 魔改说明。无 AI 对话，全部来自整合包本地导出数据。</p>
      <p class="muted" style="margin-top:.5rem">章节 ${catalog.chapter_count} · 任务 ${catalog.quest_count}</p>
    </section>
    <div class="search-box">
      <input id="q" placeholder="搜：机制 / 鞘翅 / 蜜蜂世界 / BOSS…" />
      <button type="button" id="go-search">搜索</button>
    </div>
    <h3 style="margin:.4rem 0 .55rem;font-size:.95rem;color:var(--gold)">分类入口</h3>
    <div class="grid" id="cat-grid"></div>
    <h3 style="margin:1rem 0 .55rem;font-size:.95rem;color:var(--gold)">全部任务分组</h3>
    <div class="list" id="group-list"></div>
    <div style="margin-top:1rem">
      <button type="button" class="btn" id="btn-kube">查看 KubeJS 配方魔改</button>
    </div>
  `;
  const grid = $("#cat-grid");
  for (const c of cats) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "tile";
    btn.innerHTML = `<strong>${c.id}</strong><span>点进浏览相关章节</span>`;
    btn.onclick = () => navigate(`#/category/${encodeURIComponent(c.id)}`);
    grid.appendChild(btn);
  }
  const glist = $("#group-list");
  for (const g of catalog.groups || []) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "row";
    btn.innerHTML = `<div>${g.title}</div><div class="meta">${(g.chapters || []).length} 个章节</div>`;
    btn.onclick = () => navigate(`#/group/${encodeURIComponent(g.title)}`);
    glist.appendChild(btn);
  }
  $("#go-search").onclick = () => {
    const q = $("#q").value.trim();
    if (q) navigate(`#/search?q=${encodeURIComponent(q)}`);
  };
  $("#q").addEventListener("keydown", (e) => {
    if (e.key === "Enter") $("#go-search").click();
  });
  $("#btn-kube").onclick = () => navigate("#/kubejs");
}

function renderCategory(view, catalog, catId) {
  const cat = (catalog.home_categories || []).find((c) => c.id === catId);
  setTitle(catId);
  const groups = (catalog.groups || []).filter((g) =>
    cat ? matchHomeCategory(g.title, cat) : false
  );
  view.innerHTML = `<p class="muted">匹配分组 ${groups.length} 个</p><div class="list" id="list"></div>`;
  const list = $("#list");
  if (!groups.length) {
    list.innerHTML = `<p class="muted">未匹配到分组，请从「全部任务分组」进入。</p>`;
    return;
  }
  for (const g of groups) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "row";
    btn.innerHTML = `<div>${g.title}</div><div class="meta">${g.chapters.length} 章节</div>`;
    btn.onclick = () => navigate(`#/group/${encodeURIComponent(g.title)}`);
    list.appendChild(btn);
  }
}

async function renderGroup(view, catalog, groupTitle) {
  setTitle(groupTitle);
  const g = (catalog.groups || []).find((x) => x.title === groupTitle);
  view.innerHTML = `<div class="list" id="list"></div>`;
  const list = $("#list");
  if (!g) {
    list.innerHTML = `<p class="error">找不到分组</p>`;
    return;
  }
  for (const cid of g.chapters) {
    let title = cid;
    try {
      const ch = await loadChapter(cid);
      title = ch.title || cid;
    } catch (_) {}
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "row";
    btn.innerHTML = `<div>${title}</div><div class="meta">章节 ID ${cid}</div>`;
    btn.onclick = () => navigate(`#/chapter/${cid}`);
    list.appendChild(btn);
  }
}

async function renderChapter(view, chapterId) {
  const ch = await loadChapter(chapterId);
  const items = await ensureItems();
  setTitle(ch.title || chapterId);
  const details = ch.quest_details || [];
  view.innerHTML = `
    <p class="muted">${ch.group || ""} · ${details.length} 个任务条目</p>
    <article class="detail" style="margin-bottom:.75rem">${escapeHtml(ch.text || "")}</article>
    <div class="list" id="list"></div>
  `;
  const list = $("#list");
  for (const q of details) {
    const wrap = document.createElement("article");
    wrap.className = "detail";
    wrap.style.marginBottom = ".55rem";
    const itemChips = (q.items || [])
      .map((id) => {
        const name = items[id] || id;
        return `<button type="button" class="chip" data-item="${escapeAttr(id)}">${escapeHtml(name)}</button>`;
      })
      .join("");
    wrap.innerHTML = `
      <strong style="color:var(--gold)">${escapeHtml(q.title)}</strong>
      <div class="chips">${itemChips || '<span class="muted">无物品关联</span>'}</div>
      <div>${escapeHtml(q.text || "")}</div>
    `;
    wrap.querySelectorAll("[data-item]").forEach((el) => {
      el.onclick = () => navigate(`#/item/${encodeURIComponent(el.dataset.item)}`);
    });
    list.appendChild(wrap);
  }
}

async function renderSearch(view, q) {
  setTitle(`搜索：${q}`);
  const data = await ensureSearch();
  const needle = q.trim().toLowerCase();
  const hits = (data.entries || [])
    .map((e) => {
      const hay = `${e.title} ${e.keywords || ""} ${e.group || ""} ${e.chapter || ""}`.toLowerCase();
      let score = 0;
      if (e.title && e.title.toLowerCase().includes(needle)) score += 5;
      for (const part of needle.split(/\s+/)) {
        if (part && hay.includes(part)) score += 1;
      }
      return { e, score };
    })
    .filter((x) => x.score > 0)
    .sort((a, b) => b.score - a.score)
    .slice(0, 80);

  view.innerHTML = `<p class="muted">命中 ${hits.length} 条</p><div class="list" id="list"></div>`;
  const list = $("#list");
  if (!hits.length) {
    list.innerHTML = `<p class="muted">没有结果。试试更短的关键词。</p>`;
    return;
  }
  for (const { e } of hits) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "row";
    btn.innerHTML = `<div>${escapeHtml(e.title)}</div><div class="meta">${escapeHtml(e.kind)} · ${escapeHtml(e.group || "")} ${escapeHtml(e.chapter || "")}</div>`;
    btn.onclick = () => {
      if (e.kind === "chapter" && e.id.startsWith("chapter:")) {
        navigate(`#/chapter/${e.id.slice(8)}`);
      } else if (e.kind === "quest") {
        openQuest(e).catch(console.error);
      } else if (e.kind === "kubejs") {
        navigate("#/kubejs");
      }
    };
    list.appendChild(btn);
  }
}

async function openQuest(entry) {
  const catalog = await ensureCatalog();
  // find chapter file containing this quest id
  for (const g of catalog.groups || []) {
    for (const cid of g.chapters || []) {
      try {
        const ch = await loadChapter(cid);
        if ((ch.quest_details || []).some((q) => `quest:${q.id}` === entry.id || q.id === entry.id.replace(/^quest:/, ""))) {
          navigate(`#/chapter/${cid}`);
          return;
        }
      } catch (_) {}
    }
  }
  try {
    ui.showToast({ title: "已定位到搜索结果，请从章节进入", icon: "none" });
  } catch (_) {}
}

async function renderItem(view, itemId) {
  const items = await ensureItems();
  const name = items[itemId] || itemId;
  setTitle(name);
  const search = await ensureSearch();
  const hits = (search.entries || []).filter((e) =>
    (e.keywords || "").includes(itemId)
  );
  view.innerHTML = `
    <article class="detail">
      <div><strong>${escapeHtml(name)}</strong></div>
      <div class="muted" style="margin-top:.35rem"><code>${escapeHtml(itemId)}</code></div>
    </article>
    <h3 style="margin:1rem 0 .5rem;color:var(--gold);font-size:.95rem">出现在任务/说明（${hits.length}）</h3>
    <div class="list" id="list"></div>
  `;
  const list = $("#list");
  for (const e of hits.slice(0, 60)) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "row";
    btn.innerHTML = `<div>${escapeHtml(e.title)}</div><div class="meta">${escapeHtml(e.group || "")} · ${escapeHtml(e.chapter || "")}</div>`;
    btn.onclick = () => openQuest(e);
    list.appendChild(btn);
  }
}

async function renderKube(view) {
  setTitle("KubeJS 配方魔改");
  const docs = await ensureKube();
  view.innerHTML = `<p class="muted">${docs.length} 个脚本片段</p><div class="list" id="list"></div>`;
  const list = $("#list");
  for (const d of docs) {
    const art = document.createElement("article");
    art.className = "detail";
    art.style.marginBottom = ".55rem";
    art.innerHTML = `<strong style="color:var(--gold)">${escapeHtml(d.title)}</strong>\n${escapeHtml(d.text)}`;
    list.appendChild(art);
  }
}

function escapeHtml(s) {
  return String(s)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;");
}
function escapeAttr(s) {
  return escapeHtml(s).replaceAll('"', "&quot;");
}

async function render() {
  const view = $("#view");
  view.innerHTML = `<p class="muted">加载中…</p>`;
  try {
    const { parts, params } = parseRoute();
    const catalog = await ensureCatalog();
    if (!parts.length) return renderHome(view, catalog);
    const [a, b] = parts;
    if (a === "category" && b) return renderCategory(view, catalog, decodeURIComponent(b));
    if (a === "group" && b) return renderGroup(view, catalog, decodeURIComponent(b));
    if (a === "chapter" && b) return renderChapter(view, decodeURIComponent(b));
    if (a === "search") return renderSearch(view, params.q || "");
    if (a === "item" && b) return renderItem(view, decodeURIComponent(b));
    if (a === "kubejs") return renderKube(view);
    return renderHome(view, catalog);
  } catch (err) {
    view.innerHTML = `<p class="error">${escapeHtml(err.message || String(err))}</p>
      <p class="muted">若提示找不到 data 文件，请先在 PackLore 根目录运行：
      python ingest/export_heybox.py --pack &lt;你的整合包路径&gt;</p>`;
  }
}

$("#btn-home").onclick = () => navigate("#/");
$("#btn-search").onclick = () => {
  const q = prompt("输入搜索关键词");
  if (q) navigate(`#/search?q=${encodeURIComponent(q)}`);
};

window.addEventListener("hashchange", () => {
  render().catch(console.error);
});

render().catch(console.error);

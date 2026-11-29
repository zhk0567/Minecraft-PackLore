/**
 * Minecraft PackLore · Heybox offline wiki (retrieval only, no AI).
 * 数据由 vite 插件内联到 window.__PACKLORE_DATA__（CSP 禁止 fetch）。
 */
import { ui } from "@heybox/hb-sdk";

function dataRoot() {
  const d = window.__PACKLORE_DATA__;
  if (!d) {
    throw new Error("百科数据未注入。请先运行 python ingest/export_heybox.py 后重启 hb-sdk dev");
  }
  return d;
}

const CAT_EMOJI = {
  "机制必看": "⚙️",
  "整合包Wiki": "📖",
  "旅途探索": "🗺️",
  "商店交易": "🏪",
  "载具运输": "🚚",
  "饮食酿造": "🍲",
  "建筑装饰": "🏡",
  "装备职业": "⚔️",
  "BOSS": "🐉",
  "维度": "🌌",
  "成就": "🏆",
};

async function ensureCatalog() {
  return dataRoot().catalog;
}
async function ensureSearch() {
  return dataRoot().search;
}
async function ensureItems() {
  return dataRoot().items;
}
async function ensureKube() {
  return dataRoot().kubejs;
}
async function loadChapter(id) {
  const ch = dataRoot().chapters?.[id];
  if (!ch) throw new Error(`找不到章节数据：${id}`);
  return ch;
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
function escapeHtml(s) {
  return String(s)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;");
}
function escapeAttr(s) {
  return escapeHtml(s).replaceAll('"', "&quot;");
}
function proseHtml(text) {
  return String(text || "")
    .split(/\n/)
    .map((line) => `<p>${escapeHtml(line)}</p>`)
    .join("");
}
function matchHomeCategory(groupTitle, cat) {
  return (cat.match || []).some((k) => groupTitle.includes(k));
}
function groupEmoji(title) {
  for (const [k, e] of Object.entries(CAT_EMOJI)) {
    if (title.includes(k.replace("必看", "")) || title.includes(k)) return e;
  }
  if (title.includes("机制") || title.includes("快捷键")) return "⚙️";
  if (title.includes("Wiki")) return "📖";
  if (title.includes("旅途")) return "🗺️";
  if (title.includes("商店") || title.includes("以物易物")) return "🏪";
  if (title.includes("载具")) return "🚚";
  if (title.includes("饮食") || title.includes("酿造")) return "🍲";
  if (title.includes("建筑") || title.includes("装饰")) return "🏡";
  if (title.includes("装备") || title.includes("职业")) return "⚔️";
  if (title.includes("BOSS")) return "🐉";
  if (title.includes("维度")) return "🌌";
  if (title.includes("成就")) return "🏆";
  if (title.includes("鸣谢")) return "🙏";
  return "📌";
}
function itemGlyph(id, name) {
  const label = (name || id || "?").trim().slice(0, 1) || "?";
  return `<div class="item-glyph" aria-hidden="true">${escapeHtml(label)}</div>`;
}

function renderHome(view, catalog) {
  setTitle("Minecraft 乌托邦 Wiki");
  const cats = catalog.home_categories || [];
  view.innerHTML = `
    <section class="hero">
      <div class="hero-art">🧭</div>
      <h2>图文离线百科</h2>
      <p>任务 Wiki、机制必看、维度 / BOSS、商店与魔改说明。无 AI，全部来自整合包本地导出。</p>
      <div class="stats-row">
        <span class="pill">章节 ${catalog.chapter_count || 0}</span>
        <span class="pill">任务 ${catalog.quest_count || 0}</span>
        <span class="pill">离线可用</span>
      </div>
    </section>
    <div class="search-box">
      <input id="q" placeholder="搜：机制 / 鞘翅 / 蜜蜂世界 / BOSS…" />
      <button type="button" id="go-search">搜索</button>
    </div>
    <div class="section-h">分类入口</div>
    <div class="grid" id="cat-grid"></div>
    <div class="section-h">全部任务分组</div>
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
    const emoji = CAT_EMOJI[c.id] || groupEmoji(c.id);
    btn.innerHTML = `<div class="emoji">${emoji}</div><strong>${escapeHtml(c.id)}</strong><span>点进浏览相关章节</span>`;
    btn.onclick = () => navigate(`#/category/${encodeURIComponent(c.id)}`);
    grid.appendChild(btn);
  }
  const glist = $("#group-list");
  for (const g of catalog.groups || []) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "row";
    btn.innerHTML = `
      <div class="badge">${groupEmoji(g.title)}</div>
      <div>
        <div>${escapeHtml(g.title)}</div>
        <div class="meta">${(g.chapters || []).length} 个章节</div>
      </div>`;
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
  view.innerHTML = `
    <section class="hero">
      <div class="hero-art">${CAT_EMOJI[catId] || "📚"}</div>
      <h2>${escapeHtml(catId)}</h2>
      <p>匹配分组 ${groups.length} 个</p>
    </section>
    <div class="list" id="list"></div>`;
  const list = $("#list");
  if (!groups.length) {
    list.innerHTML = `<p class="muted">未匹配到分组，请从「全部任务分组」进入。</p>`;
    return;
  }
  for (const g of groups) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "row";
    btn.innerHTML = `<div class="badge">${groupEmoji(g.title)}</div><div><div>${escapeHtml(g.title)}</div><div class="meta">${g.chapters.length} 章节</div></div>`;
    btn.onclick = () => navigate(`#/group/${encodeURIComponent(g.title)}`);
    list.appendChild(btn);
  }
}

async function renderGroup(view, catalog, groupTitle) {
  setTitle(groupTitle);
  const g = (catalog.groups || []).find((x) => x.title === groupTitle);
  view.innerHTML = `
    <section class="hero">
      <div class="hero-art">${groupEmoji(groupTitle)}</div>
      <h2>${escapeHtml(groupTitle)}</h2>
      <p>选择章节阅读详细说明</p>
    </section>
    <div class="list" id="list"></div>`;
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
    btn.innerHTML = `<div class="badge">📄</div><div><div>${escapeHtml(title)}</div><div class="meta">章节</div></div>`;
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
    <section class="hero">
      <div class="hero-art">📖</div>
      <h2>${escapeHtml(ch.title || chapterId)}</h2>
      <p>${escapeHtml(ch.group || "")} · ${details.length} 个任务条目</p>
    </section>
    <article class="detail" style="margin-bottom:.75rem"><div class="prose">${proseHtml(ch.text || "")}</div></article>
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
      <div class="item-hero">
        ${itemGlyph((q.items || [])[0] || q.title, q.title)}
        <strong style="color:var(--gold)">${escapeHtml(q.title)}</strong>
      </div>
      <div class="chips">${itemChips || '<span class="muted">无物品关联</span>'}</div>
      <div class="prose">${proseHtml(q.text || "")}</div>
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
    const badge = e.kind === "kubejs" ? "🧩" : e.kind === "chapter" ? "📂" : "🧾";
    btn.innerHTML = `<div class="badge">${badge}</div><div><div>${escapeHtml(e.title)}</div><div class="meta">${escapeHtml(e.kind)} · ${escapeHtml(e.group || "")} ${escapeHtml(e.chapter || "")}</div></div>`;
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
    ui.showToast({ title: "请从章节进入详情", icon: "none" });
  } catch (_) {}
}

async function renderItem(view, itemId) {
  const items = await ensureItems();
  const name = items[itemId] || itemId;
  setTitle(name);
  const search = await ensureSearch();
  const hits = (search.entries || []).filter((e) => (e.keywords || "").includes(itemId));
  view.innerHTML = `
    <article class="detail">
      <div class="item-hero">
        ${itemGlyph(itemId, name)}
        <div>
          <strong>${escapeHtml(name)}</strong>
          <div class="muted" style="margin-top:.35rem"><code>${escapeHtml(itemId)}</code></div>
        </div>
      </div>
    </article>
    <div class="section-h">出现在任务/说明（${hits.length}）</div>
    <div class="list" id="list"></div>
  `;
  const list = $("#list");
  for (const e of hits.slice(0, 60)) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "row";
    btn.innerHTML = `<div class="badge">🔗</div><div><div>${escapeHtml(e.title)}</div><div class="meta">${escapeHtml(e.group || "")} · ${escapeHtml(e.chapter || "")}</div></div>`;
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
    art.innerHTML = `<div class="item-hero">${itemGlyph("k", "K")}<strong style="color:var(--gold)">${escapeHtml(d.title)}</strong></div><div class="prose">${proseHtml(d.text)}</div>`;
    list.appendChild(art);
  }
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
      <p class="muted">若缺数据，请在 PackLore 根目录运行：
      python ingest/export_heybox.py（会写入 src/data，供离线打包）</p>`;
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

/**
 * Minecraft PackLore · 本机数据 Wiki（离线，无 AI）
 * 数据：window.__PACKLORE_DATA__
 */
import { ui } from "@heybox/hb-sdk";

function dataRoot() {
  const d = window.__PACKLORE_DATA__;
  if (!d || !d.entries) {
    throw new Error("百科数据未注入。请运行 python ingest/export_heybox.py 后重启 hb-sdk dev");
  }
  return d;
}

function $(sel) {
  return document.querySelector(sel);
}
function initNavLabels() {
  const labels = {
    "#btn-back": "返回",
    "#btn-home": "首页",
    "#btn-search": "搜索",
  };
  for (const [sel, text] of Object.entries(labels)) {
    const el = $(sel);
    if (el) el.textContent = text;
  }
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
function prettyId(id) {
  const name = String(id || "").split(":").pop() || String(id || "");
  return name.replace(/_/g, " ");
}
function displayTitle(e, kind) {
  const t = String(e?.title || "").trim();
  const k = kind || e?.kind;
  if (!t) return prettyId(e?.id);
  if (k === "lore" || k === "structure" || k === "mob") return t;
  if (/找到|抵达|也许|群系|需要|可以|击败|获得|按下/.test(t)) return prettyId(e?.id);
  if (/[\u4e00-\u9fff]/.test(t) && t.length > 12) return prettyId(e?.id);
  return t;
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

const historyStack = [];

function pushHistory(hash) {
  const cur = location.hash || "#/";
  if (historyStack.length === 0 || historyStack[historyStack.length - 1] !== cur) {
    if (cur && cur !== hash) historyStack.push(cur);
  }
}

function goBack() {
  while (historyStack.length) {
    const prev = historyStack.pop();
    if (prev && prev !== location.hash) {
      location.hash = prev;
      return;
    }
  }
  navigate("#/");
}

function crumb(parts) {
  const el = $("#crumb");
  if (!el) return;
  el.innerHTML = parts
    .map((p, i) => {
      if (p.href && i < parts.length - 1) {
        return `<a href="${escapeAttr(p.href)}">${escapeHtml(p.label)}</a>`;
      }
      return `<span>${escapeHtml(p.label)}</span>`;
    })
    .join('<span class="sep">/</span>');
}

function iconFor(id) {
  const icons = dataRoot().icons || {};
  if (icons[id]) return `<img class="pix" src="${icons[id]}" alt="" width="40" height="40" />`;
  return `<div class="item-glyph" aria-hidden="true">◻</div>`;
}

function entryIconId(entry, fallbackId = "") {
  if (!entry || typeof entry !== "object") return fallbackId;
  if (entry.spawn_egg) return entry.spawn_egg;
  const refs = Array.isArray(entry.image_refs) ? entry.image_refs : [];
  for (const ref of refs) {
    if (ref?.kind === "item_icon" && typeof ref.id === "string" && ref.id.includes(":")) {
      return ref.id;
    }
  }
  return fallbackId || entry.id || "";
}

function iconForEntry(entry, fallbackId = "") {
  const id = entryIconId(entry, fallbackId);
  return iconFor(id);
}

function firstIconIdForKind(kind, preferredIds = []) {
  const entries = dataRoot().entries || {};
  for (const pid of preferredIds) {
    if ((dataRoot().icons || {})[pid]) return pid;
  }
  for (const e of Object.values(entries)) {
    if (!e || e.kind !== kind) continue;
    const iconId = entryIconId(e, e.id);
    if ((dataRoot().icons || {})[iconId]) return iconId;
  }
  return preferredIds[0] || "";
}

function mountGlobalSearch(view, preset = "") {
  if (!view || view.querySelector(".global-search")) return;
  const box = document.createElement("section");
  box.className = "global-search";
  box.innerHTML = `
    <input id="global-q" placeholder="全站搜索" value="${escapeAttr(preset)}" />
    <button type="button" id="global-go">搜索</button>
  `;
  view.prepend(box);
  const input = box.querySelector("#global-q");
  const go = box.querySelector("#global-go");
  const trigger = () => {
    const q = (input?.value || "").trim();
    if (!q) return;
    pushHistory(location.hash);
    navigate(`#/search?q=${encodeURIComponent(q)}`);
  };
  if (go) go.onclick = trigger;
  if (input) {
    input.addEventListener("keydown", (e) => {
      if (e.key === "Enter") trigger();
    });
  }
}

function linkEntry(id, title, kind) {
  const href = `#/e/${encodeURIComponent(kind || "item")}/${encodeURIComponent(id)}`;
  return `<a class="entry-link" href="${href}">${escapeHtml(title || id)}</a>`;
}

function recipeBlock(r, nameOf) {
  const results = (r.results || [])
    .map((x) => `${nameOf(x.item)} ×${x.count || 1}`)
    .join("、");
  const ings = (r.ingredients || [])
    .slice(0, 12)
    .map((id) => {
      if (String(id).startsWith("#")) return escapeHtml(id);
      return linkEntry(id, nameOf(id), "item");
    })
    .join("、");
  return `<div class="recipe-card"><div class="meta">类型 ${escapeHtml(r.type || "")}</div>
    <div>产出：${results || "—"}</div>
    <div>材料：${ings || "—"}</div></div>`;
}

function nameOf(id) {
  const e = dataRoot().entries[id];
  return e ? displayTitle(e) : prettyId(id);
}

function renderHome(view) {
  setTitle("PackLore Wiki");
  crumb([{ label: "首页" }]);
  const meta = dataRoot().meta?.stats || {};
  view.innerHTML = `
    <section class="hero">
      <h2>欢迎来到 PackLore Wiki</h2>
      <p>本机数据百科。内容来自整合包本地导出，不是官方 Wiki 镜像。</p>
      <p class="meta-line">${meta.items || 0} 物品 · ${meta.mobs || 0} 生物 · ${meta.structures || 0} 结构 · ${meta.lore || 0} 说明</p>
    </section>
    <div class="search-box">
      <input id="q" placeholder="搜索 PackLore Wiki" />
      <button type="button" id="go-search">搜索</button>
    </div>
    <div class="section-h">常用页面</div>
    <div class="mw-catgrid" id="type-grid"></div>
  `;
  const types = [
    { kind: "item", title: "物品", icon: "minecraft:diamond" },
    { kind: "item", title: "方块", icon: "minecraft:oak_planks", scope: "blocks" },
    { kind: "mob", title: "生物", icon: firstIconIdForKind("mob", ["minecraft:creeper_spawn_egg"]) },
    { kind: "structure", title: "结构", icon: firstIconIdForKind("structure", ["minecraft:chest"]) },
    { kind: "lore", title: "机制说明", icon: firstIconIdForKind("lore", ["minecraft:writable_book"]) },
    { kind: "lore", title: "合成", icon: "minecraft:crafting_table", q: "合成" },
    { kind: "lore", title: "烧炼", icon: "minecraft:furnace", q: "烧炼" },
    { kind: "lore", title: "附魔", icon: "minecraft:enchanting_table", q: "附魔" },
  ];
  const grid = $("#type-grid");
  for (const t of types) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "mw-cat";
    btn.innerHTML = `${iconFor(t.icon)}<span>${escapeHtml(t.title)}</span>`;
    btn.onclick = () => {
      pushHistory("#/");
      if (t.q) navigate(`#/search?q=${encodeURIComponent(t.q)}`);
      else if (t.scope) navigate(`#/browse/${t.kind}?scope=${encodeURIComponent(t.scope)}`);
      else navigate(`#/browse/${t.kind}`);
    };
    grid.appendChild(btn);
  }
  $("#go-search").onclick = () => {
    const q = $("#q").value.trim();
    if (q) {
      pushHistory("#/");
      navigate(`#/search?q=${encodeURIComponent(q)}`);
    }
  };
  $("#q").addEventListener("keydown", (e) => {
    if (e.key === "Enter") $("#go-search").click();
  });
}

function renderGroupedBrowse(view, kind, groups, title) {
  setTitle(title);
  crumb([{ label: "首页", href: "#/" }, { label: title }]);
  if (!groups?.length) {
    view.innerHTML = `<p class="muted">无条目</p>`;
    return;
  }
  const PREVIEW = 48;
  view.innerHTML = groups
    .map((g) => {
      const all = g.entries || [];
      const shown = all.slice(0, PREVIEW);
      const chips = shown
        .map((e) => {
          const name = displayTitle(e, kind);
          const full = (dataRoot().entries || {})[e.id] || e;
          return `<button type="button" class="mw-item-chip" data-id="${escapeAttr(e.id)}">${iconForEntry(full, e.id)}<span>${escapeHtml(name)}</span></button>`;
        })
        .join("");
      const more =
        all.length > PREVIEW
          ? `<button type="button" class="mw-tab-more" data-tab="${escapeAttr(g.id)}">展开更多（${all.length}）</button>`
          : "";
      return `<section class="mw-browse-group" data-tab="${escapeAttr(g.id)}">
        <h2 class="section-h">${escapeHtml(g.title)} <span class="meta">${all.length}</span></h2>
        <div class="mw-item-cols" data-full="0">${chips}</div>${more}
      </section>`;
    })
    .join("");
  view.querySelectorAll(".mw-item-chip").forEach((btn) => {
    btn.onclick = () => {
      pushHistory(location.hash);
      navigate(`#/e/${encodeURIComponent(kind)}/${encodeURIComponent(btn.dataset.id)}`);
    };
  });
  view.querySelectorAll(".mw-tab-more").forEach((btn) => {
    btn.onclick = () => {
      const g = groups.find((x) => x.id === btn.dataset.tab);
      const section = view.querySelector(`.mw-browse-group[data-tab="${CSS.escape(btn.dataset.tab)}"] .mw-item-cols`);
      if (!g || !section) return;
      section.innerHTML = (g.entries || [])
        .map((e) => {
          const name = displayTitle(e, kind);
          const full = (dataRoot().entries || {})[e.id] || e;
          return `<button type="button" class="mw-item-chip" data-id="${escapeAttr(e.id)}">${iconForEntry(full, e.id)}<span>${escapeHtml(name)}</span></button>`;
        })
        .join("");
      section.querySelectorAll(".mw-item-chip").forEach((chip) => {
        chip.onclick = () => {
          pushHistory(location.hash);
          navigate(`#/e/${encodeURIComponent(kind)}/${encodeURIComponent(chip.dataset.id)}`);
        };
      });
      btn.remove();
    };
  });
}

function renderBrowse(view, kind, params = {}) {
  const labels = { item: "物品", mob: "生物", structure: "结构建筑", lore: "机制说明" };
  const browse = dataRoot().browse || {};
  const scope = params.scope || "";
  if (kind === "item") {
    const groups =
      scope === "blocks"
        ? browse.block_groups || browse.item_groups
        : browse.item_groups;
    if (groups?.length) {
      renderGroupedBrowse(view, kind, groups, scope === "blocks" ? "方块" : "物品");
      return;
    }
  }
  setTitle(labels[kind] || kind);
  crumb([{ label: "首页", href: "#/" }, { label: labels[kind] || kind }]);
  const key = kind === "item" ? "items" : kind === "mob" ? "mobs" : kind === "structure" ? "structures" : "lore";
  const list = browse[key] || [];
  view.innerHTML = `<div class="list" id="list"></div>`;
  const el = $("#list");
  for (const e of list.slice(0, 400)) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "row";
    const title = displayTitle(e, kind);
    const entry = (dataRoot().entries || {})[e.id];
    btn.innerHTML = `<div class="badge-wrap">${kind === "item" || kind === "mob" || kind === "structure" ? iconForEntry(entry, e.id) : `<div class="badge">${escapeHtml((title || "?").slice(0, 1))}</div>`}</div>
      <div><div>${escapeHtml(title)}</div><div class="meta">${escapeHtml(e.group || e.id)}</div></div>`;
    btn.onclick = () => {
      pushHistory(location.hash);
      navigate(`#/e/${encodeURIComponent(kind)}/${encodeURIComponent(e.id)}`);
    };
    el.appendChild(btn);
  }
}

function renderSearch(view, q) {
  setTitle(`搜索：${q}`);
  crumb([{ label: "首页", href: "#/" }, { label: `搜索「${q}」` }]);
  const needle = q.trim().toLowerCase();
  const hits = (dataRoot().search?.entries || [])
    .map((e) => {
      const hay = `${e.title} ${e.keywords || ""} ${e.id}`.toLowerCase();
      let score = 0;
      if ((e.title || "").toLowerCase().includes(needle)) score += 5;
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
    const kindLabel = { item: "物品", mob: "生物", structure: "结构", lore: "说明" }[e.kind] || e.kind;
    btn.innerHTML = `<div class="badge">${escapeHtml(kindLabel.slice(0, 2))}</div>
      <div><div>${escapeHtml(displayTitle(e))}</div><div class="meta">${escapeHtml(kindLabel)}</div></div>`;
    btn.onclick = () => {
      pushHistory(location.hash);
      navigate(`#/e/${encodeURIComponent(e.kind)}/${encodeURIComponent(e.id)}`);
    };
    list.appendChild(btn);
  }
}

function renderEntry(view, kind, id) {
  const entries = dataRoot().entries || {};
  let e = entries[id];
  if (!e && kind === "lore" && !id.startsWith("lore:")) e = entries[`lore:${id}`];
  if (!e) {
    view.innerHTML = `<p class="error">未找到词条</p>`;
    return;
  }
  kind = e.kind || kind;
  const title = displayTitle(e, kind);
  setTitle(title || id);
  crumb([
    { label: "首页", href: "#/" },
    { label: { item: "物品", mob: "生物", structure: "结构", lore: "说明" }[kind] || kind, href: `#/browse/${kind}` },
    { label: title || id },
  ]);

  const iconId = e.spawn_egg || (kind === "item" ? e.id : null);
  const kindLabel = { item: "物品", mob: "生物", structure: "结构", lore: "机制说明" }[kind] || kind;
  let body = `
    <div class="entry-layout">
    <div class="infobox">
      <div class="ibox-title">${escapeHtml(title || id)}</div>
      <div class="ibox-icon">${iconId ? iconFor(iconId) : `<div class="item-glyph">${escapeHtml((title || "?").slice(0, 1))}</div>`}</div>
      <table><tbody>
        <tr><th>类型</th><td>${escapeHtml(kindLabel)}</td></tr>
        ${e.durability != null ? `<tr><th>耐久</th><td>${escapeHtml(String(e.durability))}</td></tr>` : ""}
      </tbody></table>
    </div>
    <div>
    <h2 class="reader-title">${escapeHtml(title || id)}</h2>`;

  if (kind === "item") {
    body += `<section class="detail"><h3 class="section-h" style="margin-top:0">信息</h3>`;
    if (e.durability != null) body += `<p>耐久度：<strong>${escapeHtml(String(e.durability))}</strong></p>`;
    else body += `<p class="muted">耐久度：知识库未收录</p>`;
    body += `</section>`;

    body += `<section class="detail"><h3 class="section-h" style="margin-top:0">获取 / 合成</h3>`;
    if (e.crafted_by?.length) {
      body += e.crafted_by.map((r) => recipeBlock(r, nameOf)).join("");
    } else {
      body += `<p class="muted">未找到以该物品为产出的配方（可能来自战利品、交易或任务）。</p>`;
    }
    if (e.loot_tables?.length) {
      body += `<p class="meta-line">相关战利品表：${e.loot_tables.map((x) => escapeHtml(x)).join("、")}</p>`;
    }
    body += `</section>`;

    body += `<section class="detail"><h3 class="section-h" style="margin-top:0">用作材料</h3>`;
    if (e.used_in?.length) {
      body += e.used_in
        .map((r) => {
          const outs = (r.results || []).map((x) => linkEntry(x.item, nameOf(x.item), "item")).join("、");
          return `<div class="recipe-card">可合成：${outs || "—"}</div>`;
        })
        .join("");
    } else {
      body += `<p class="muted">暂无「用作材料」配方边。</p>`;
    }
    body += `</section>`;

    if (e.lore?.length) {
      body += `<section class="detail"><h3 class="section-h" style="margin-top:0">相关说明</h3>`;
      for (const sn of e.lore.slice(0, 5)) {
        body += `<div class="lore-snip"><strong>${escapeHtml(sn.title || "")}</strong>
          <div class="meta">${escapeHtml(sn.group || "")} · ${escapeHtml(sn.chapter || "")}</div>
          <div class="prose">${proseHtml(sn.text || "")}</div></div>`;
      }
      body += `</section>`;
    }
  } else if (kind === "mob") {
    body += `<section class="detail"><h3 class="section-h" style="margin-top:0">信息</h3>`;
    const kv = e.lore_kv || {};
    if (Object.keys(kv).length) {
      body += Object.entries(kv)
        .map(([k, v]) => `<p><strong>${escapeHtml(k)}</strong>：${escapeHtml(v)}</p>`)
        .join("");
    } else {
      body += `<p class="muted">暂无结构化属性；见下方说明。</p>`;
    }
    if (e.spawn_egg) {
      body += `<p>生成蛋：${linkEntry(e.spawn_egg, nameOf(e.spawn_egg), "item")}</p>`;
    }
    body += `</section>`;
    if (e.loot_items?.length) {
      body += `<section class="detail"><h3 class="section-h" style="margin-top:0">掉落</h3><div class="chips">`;
      body += e.loot_items
        .slice(0, 24)
        .map((id) => `<a class="chip" href="#/e/item/${encodeURIComponent(id)}">${escapeHtml(nameOf(id))}</a>`)
        .join("");
      body += `</div></section>`;
    }
    if (e.lore?.length) {
      body += `<section class="detail"><h3 class="section-h" style="margin-top:0">相关说明</h3>`;
      for (const sn of e.lore.slice(0, 5)) {
        body += `<div class="lore-snip"><div class="prose">${proseHtml(sn.text || "")}</div></div>`;
      }
      body += `</section>`;
    }
  } else if (kind === "structure") {
    body += `<section class="detail"><h3 class="section-h" style="margin-top:0">概述</h3>
      <p>${escapeHtml(e.notes || "知识库未收录更多说明。")}</p></section>`;
    if (e.mobs?.length) {
      body += `<section class="detail"><h3 class="section-h" style="margin-top:0">相关生物</h3><div class="chips">`;
      body += e.mobs
        .map((id) => {
          const mob = entries[id];
          const title = mob?.title || nameOf(id);
          return `<a class="chip" href="#/e/mob/${encodeURIComponent(id)}">${escapeHtml(title)}</a>`;
        })
        .join("");
      body += `</div></section>`;
    }
    if (e.loot_items?.length) {
      body += `<section class="detail"><h3 class="section-h" style="margin-top:0">战利品（本机战利品表）</h3><div class="chips">`;
      body += e.loot_items
        .slice(0, 30)
        .map((id) => `<a class="chip" href="#/e/item/${encodeURIComponent(id)}">${escapeHtml(nameOf(id))}</a>`)
        .join("");
      body += `</div></section>`;
    } else {
      body += `<section class="detail"><p class="muted">战利品明细：知识库未收录或数据包中无对应表。</p></section>`;
    }
  } else if (kind === "lore") {
    body += `<article class="detail"><div class="prose">${proseHtml(e.text || "")}</div></article>`;
  }

  body += `<details class="tech"><summary>技术信息</summary><p><code>${escapeHtml(e.id || id)}</code></p></details></div></div>`;
  view.innerHTML = body;
}

async function render() {
  const view = $("#view");
  view.innerHTML = `<p class="muted">加载中…</p>`;
  try {
    dataRoot();
    const { parts, params } = parseRoute();
    if (!parts.length) {
      renderHome(view);
      mountGlobalSearch(view);
      return;
    }
    const [a, b, c] = parts;
    if (a === "browse" && b) {
      renderBrowse(view, decodeURIComponent(b), params);
      mountGlobalSearch(view);
      return;
    }
    if (a === "search") {
      renderSearch(view, params.q || "");
      mountGlobalSearch(view, params.q || "");
      return;
    }
    if (a === "e" && b && c) {
      renderEntry(view, decodeURIComponent(b), decodeURIComponent(c));
      mountGlobalSearch(view);
      return;
    }
    renderHome(view);
    mountGlobalSearch(view);
  } catch (err) {
    view.innerHTML = `<p class="error">${escapeHtml(err.message || String(err))}</p>
      <p class="muted">请运行：python ingest/export_heybox.py</p>`;
  }
}

$("#btn-home").onclick = () => {
  historyStack.length = 0;
  navigate("#/");
};
$("#btn-back").onclick = () => goBack();
$("#btn-search").onclick = () => {
  const q = prompt("输入搜索关键词");
  if (q) {
    pushHistory(location.hash);
    navigate(`#/search?q=${encodeURIComponent(q)}`);
  }
};

window.addEventListener("hashchange", () => {
  render().catch(console.error);
});

render().catch(console.error);
initNavLabels();

const SOURCE_ICON = {
  ftbquests: "任", kubejs: "脚", lang: "语", config: "配", recipe: "方", tag: "标", crash: "崩", mod_ondemand: "模",
};
const SOURCE_LABEL = {
  ftbquests: "任务",
  kubejs: "KubeJS",
  lang: "语言",
  config: "配置",
  recipe: "配方",
  tag: "标签",
  crash: "日志",
  mod_ondemand: "模组",
};
const KIND_LABEL = { item: "物品", mob: "生物", structure: "结构", lore: "机制说明" };
const TAB_LABEL = {
  building_blocks: "建筑方块",
  colored_blocks: "彩色方块",
  natural: "天然方块",
  functional: "功能方块",
  redstone: "红石",
  tools: "工具与实用",
  combat: "战斗用品",
  food: "食物与饮料",
  ingredients: "原材料",
  spawn_eggs: "刷怪蛋",
  misc: "杂项",
};
const RECIPE_TYPE_LABEL = {
  "minecraft:crafting_shaped": "工作台 · 有序合成",
  "minecraft:crafting_shapeless": "工作台 · 无序合成",
  "minecraft:smelting": "熔炉",
  "minecraft:blasting": "高炉",
  "minecraft:smoking": "烟熏炉",
  "minecraft:campfire_cooking": "营火",
  "minecraft:stonecutting": "切石机",
  "minecraft:smithing": "锻造台",
  "minecraft:smithing_transform": "锻造台 · 升级",
  "minecraft:smithing_trim": "锻造台 · 纹饰",
  "minecraft:brewing": "酿造台",
  "farmersdelight:cooking": "厨锅",
  "farmersdelight:cutting": "砧板",
  "create:crushing": "粉碎轮",
  "create:milling": "碾磨机",
  "create:mixing": "搅拌机",
  "create:cutting": "机械锯",
  "create:pressing": "冲压机",
  "travelersbackpack:backpack_shaped": "旅行背包 · 有序",
  "travelersbackpack:backpack_upgrade": "旅行背包 · 升级",
};
const RECIPE_TYPE_FALLBACK = [
  [/smithing/i, "锻造台"],
  [/stonecutting|cutting/i, "切石 / 切割"],
  [/smelting|furnace/i, "熔炉"],
  [/blasting/i, "高炉"],
  [/smoking/i, "烟熏炉"],
  [/campfire/i, "营火"],
  [/brewing/i, "酿造台"],
  [/cooking|pot|stove|kettle|roaster/i, "烹饪器具"],
  [/milling|crushing|mixing|pressing/i, "加工机器"],
  [/crafting_shaped|shaped/i, "工作台 · 有序合成"],
  [/crafting_shapeless|shapeless/i, "工作台 · 无序合成"],
  [/crafting/i, "工作台"],
];
const EXAMPLES = ["鞘翅", "下界要塞", "机制修改", "蜜蜂世界", "BOSS"];
const BROWSE_PAGE = 48;
const TAB_PAGE = 72;
const RECIPE_PREVIEW = 4;
const LAZY_PLACEHOLDER = "data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///ywAAAAAAQABAAACAUwAOw==";
let currentEntryId = null;
let wikiKind = "";
let wikiScope = "";
let wikiHasList = false;
let wikiBrowse = { offset: 0, hasMore: false, total: 0, kind: "", scope: "", mode: "" };
let wikiIconObserver = null;

async function fetchJSON(url, opts) {
  const r = await fetch(url, opts);
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(data.detail || data.message || r.statusText);
  return data;
}
function escapeHtml(s) {
  return String(s).replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;");
}
function kindLabel(kind) {
  return KIND_LABEL[kind] || kind || "";
}
function sourceLabel(source) {
  return SOURCE_LABEL[source] || source || "";
}
function tabLabel(tab) {
  return TAB_LABEL[tab] || tab || "";
}
function recipeTypeLabel(type) {
  if (!type) return "配方";
  const exact = RECIPE_TYPE_LABEL[type];
  if (exact) return exact;
  const raw = String(type);
  for (const [re, label] of RECIPE_TYPE_FALLBACK) {
    if (re.test(raw)) return label;
  }
  const leaf = raw.split(":").pop()?.replaceAll("_", " ") || "配方";
  return leaf;
}
function renderMarkdownLite(text) {
  const lines = String(text || "").split(/\n/);
  const html = [];
  let inList = false;
  for (let line of lines) {
    const bold = (t) => escapeHtml(t).replace(/`([^`]+)`/g, "<code>$1</code>").replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
    if (/^###?\s+/.test(line)) { if (inList) { html.push("</ul>"); inList = false; } html.push(`<h3>${bold(line.replace(/^###?\s+/, ""))}</h3>`); continue; }
    if (/^[-*]\s+/.test(line)) { if (!inList) { html.push("<ul>"); inList = true; } html.push(`<li>${bold(line.replace(/^[-*]\s+/, ""))}</li>`); continue; }
    if (inList) { html.push("</ul>"); inList = false; }
    if (!line.trim()) { html.push("<p></p>"); continue; }
    html.push(`<p>${bold(line)}</p>`);
  }
  if (inList) html.push("</ul>");
  return html.join("");
}
function selectedSources() {
  return [...document.querySelectorAll('input[name="src"]:checked')].map((x) => x.value);
}
function switchTab(name) {
  document.querySelectorAll(".tab, .mw-top-link").forEach((b) => {
    if (b.dataset.tab) b.classList.toggle("active", b.dataset.tab === name);
  });
  document.querySelectorAll(".panel").forEach((p) => p.classList.toggle("active", p.id === `panel-${name}`));
  if (name === "settings" || name === "more") loadLlmSettings();
}

const CAT_TILES = [
  { kind: "item", title: "物品", icon: "minecraft:diamond" },
  { kind: "item", title: "方块", icon: "minecraft:oak_planks", scope: "blocks" },
  { kind: "mob", title: "生物", icon: "minecraft:creeper_spawn_egg" },
  { kind: "structure", title: "结构", icon: "minecraft:chiseled_stone_bricks" },
  { kind: "lore", title: "机制说明", icon: "minecraft:writable_book" },
  { kind: "lore", title: "合成", icon: "minecraft:crafting_table", q: "合成" },
  { kind: "lore", title: "烧炼", icon: "minecraft:furnace", q: "烧炼" },
  { kind: "lore", title: "附魔", icon: "minecraft:enchanting_table", q: "附魔" },
];

function bootCatGrid() {
  const grid = document.getElementById("cat-grid");
  if (!grid) return;
  grid.innerHTML = CAT_TILES.map(
    (t) => `<button type="button" class="mw-cat" data-kind="${t.kind}" data-q="${escapeHtml(t.q || "")}" data-scope="${escapeHtml(t.scope || "")}">
      <img src="/api/icon?id=${encodeURIComponent(t.icon)}" alt="" width="48" height="48" decoding="async" />
      <span>${escapeHtml(t.title)}</span>
    </button>`
  ).join("");
  grid.querySelectorAll(".mw-cat").forEach((b) => {
    b.onclick = () => {
      wikiKind = b.dataset.kind || "";
      wikiScope = b.dataset.scope || "";
      document.getElementById("wiki-q").value = b.dataset.q || "";
      runWikiSearch().catch(console.error);
    };
  });
}

function showWikiHome() {
  wikiHasList = false;
  wikiKind = "";
  wikiScope = "";
  document.getElementById("wiki-home").hidden = false;
  document.getElementById("wiki-results").hidden = true;
  document.getElementById("wiki-results").innerHTML = "";
  document.getElementById("wiki-entry").hidden = true;
  document.querySelectorAll(".mw-side-link").forEach((x) => x.classList.remove("active"));
}
function setProviderUi(provider) {
  const isOllama = provider === "ollama";
  document.getElementById("settings-ollama").classList.toggle("hidden", !isOllama);
  document.getElementById("settings-deepseek").classList.toggle("hidden", isOllama);
  document.querySelectorAll('input[name="llm-provider"]').forEach((r) => { r.checked = r.value === provider; });
}
async function refreshOllamaModels() {
  const status = document.getElementById("ollama-status");
  const list = document.getElementById("ollama-model-list");
  status.textContent = "正在连接 Ollama…";
  try {
    const data = await fetchJSON("/api/llm/ollama/models");
    if (!data.ok) throw new Error(data.error || "无法连接 Ollama");
    list.innerHTML = (data.models || []).map((m) => `<option value="${escapeHtml(m.name)}"></option>`).join("");
    status.textContent = data.models?.length ? `已检测到 ${data.models.length} 个模型` : "已连接，但未发现可用聊天模型";
  } catch (e) { status.textContent = `Ollama 不可用：${e.message || e}`; }
}
async function loadLlmSettings() {
  try {
    const s = await fetchJSON("/api/llm/settings");
    setProviderUi(s.provider || "ollama");
    const o = s.ollama || {}; const d = s.deepseek || {};
    document.getElementById("ollama-base").value = o.base_url || "http://127.0.0.1:11434";
    document.getElementById("ollama-model").value = o.model || "qwen3:8b";
    document.getElementById("deepseek-base").value = d.base_url || "https://api.deepseek.com";
    document.getElementById("deepseek-model").value = d.model || "deepseek-chat";
    document.getElementById("deepseek-key").value = d.has_api_key ? "********" : "";
    document.getElementById("llm-save-msg").textContent = s.ready ? `当前生效：${s.provider} / ${s.active?.model || ""}` : "DeepSeek 尚未填写 API Key";
    if ((s.provider || "ollama") === "ollama") refreshOllamaModels();
  } catch (e) { document.getElementById("llm-save-msg").textContent = e.message || String(e); }
}
function updateAskLlmHint(health) {
  const el = document.getElementById("ask-llm-hint");
  if (!el) return;
  const llm = health?.llm;
  if (!llm) { el.textContent = ""; return; }
  el.textContent = `当前 AI：${llm.provider} · ${llm.model} · ${llm.ready ? "就绪" : "未就绪"}`;
}
function setEntryContext(id, title) {
  currentEntryId = id || null;
  const hint = document.getElementById("ask-entry-hint");
  if (!hint) return;
  if (!id) { hint.hidden = true; hint.textContent = ""; return; }
  hint.hidden = false;
  hint.innerHTML = `已绑定词条：<strong>${escapeHtml(title || id)}</strong> · 提问将附带该词条上下文 <button type="button" class="chip" id="clear-entry">清除</button>`;
  document.getElementById("clear-entry").onclick = () => setEntryContext(null);
}
function renderHits(el, hits) {
  if (!hits?.length) { el.innerHTML = `<article class="hit"><div class="hit-badge">无</div><div><div class="meta">无命中</div></div></article>`; return; }
  el.innerHTML = hits.map((h) => `
    <article class="hit">
      <div class="hit-badge">${SOURCE_ICON[h.source] || "源"}</div>
      <div>
        <h3>${escapeHtml(h.title || "")}</h3>
        <div class="meta">${escapeHtml(sourceLabel(h.source))} / ${escapeHtml(kindLabel(h.kind) || h.kind || "")}</div>
        <div class="body">${escapeHtml(h.text || "")}</div>
      </div>
    </article>`).join("");
}
function renderItems(el, items) {
  if (!items?.length) { el.innerHTML = ""; return; }
  el.innerHTML = items.map((it) => `
    <article class="item-card" title="${escapeHtml(it.item_id)}">
      <img src="${escapeHtml(it.icon || `/api/icon?id=${encodeURIComponent(it.item_id)}`)}" alt="" loading="lazy" decoding="async" />
      <strong>${escapeHtml(it.display_name)}</strong>
      <button type="button" class="chip open-wiki" data-id="${escapeHtml(it.item_id)}">打开词条</button>
    </article>`).join("");
  el.querySelectorAll(".open-wiki").forEach((btn) => {
    btn.onclick = () => { switchTab("wiki"); openWikiEntry(btn.dataset.id); };
  });
}
function itemIdLabel(id) {
  const s = String(id || "");
  if (s.startsWith("#")) {
    const bare = s.slice(1);
    return bare.split("/").pop()?.replaceAll("_", " ") || bare;
  }
  return s.split(":")[1]?.replaceAll("_", " ") || s;
}
function tagMembersOf(r, tagId) {
  const map = r?.tag_members;
  if (!map || typeof map !== "object") return [];
  const list = map[tagId];
  return Array.isArray(list) ? list.filter((x) => typeof x === "string" && x && !x.startsWith("#")) : [];
}
function inferRecipeKey(pattern, ingredients) {
  if (pattern?.length && ingredients?.length) {
    const chars = [];
    const seen = new Set();
    for (const row of pattern) {
      for (const ch of String(row)) {
        if (ch === " " || seen.has(ch)) continue;
        seen.add(ch);
        chars.push(ch);
      }
    }
    if (chars.length) {
      const key = {};
      chars.forEach((ch, i) => {
        if (ingredients[i]) key[ch] = ingredients[i];
      });
      return key;
    }
  }
  return null;
}
function recipeIconSrc(id) {
  if (!id || String(id).startsWith("#")) return "";
  return `/api/icon?id=${encodeURIComponent(id)}`;
}
function craftSlotHtml(id, count, opts = {}) {
  if (!id) return `<div class="mc-slot" aria-hidden="true"></div>`;
  const recipe = opts.recipe || null;
  const isTag = String(id).startsWith("#");
  const countHtml = count && count > 1 ? `<span class="mc-count">${count}</span>` : "";
  if (isTag) {
    const members = tagMembersOf(recipe, id);
    const iconId = members[0] || null;
    const tagName = itemIdLabel(id);
    const title = `标签（任选其一）：${tagName}${members.length ? ` · ${members.slice(0, 6).map(itemIdLabel).join("、")}` : ""}`;
    const src = iconId ? recipeIconSrc(iconId) : "";
    return `<div class="mc-slot mc-slot-tag" title="${escapeHtml(title)}">
      ${src ? `<img src="${escapeHtml(src)}" alt="" width="32" height="32" loading="lazy" decoding="async" />` : `<span class="mc-slot-fallback">标</span>`}
      <span class="mc-tag-badge">标签</span>
      ${countHtml}
    </div>`;
  }
  const label = itemIdLabel(id);
  const src = recipeIconSrc(id);
  return `<button type="button" class="mc-slot wiki-jump" data-id="${escapeHtml(id)}" title="${escapeHtml(label)}">
    ${src ? `<img src="${escapeHtml(src)}" alt="" width="32" height="32" loading="lazy" decoding="async" />` : `<span class="mc-slot-fallback">${escapeHtml((label || "?").slice(0, 2))}</span>`}
    ${countHtml}
  </button>`;
}
function materialListHtml(ids, recipe) {
  const list = (ids || []).slice(0, 12);
  if (!list.length) return `<span class="muted">—</span>`;
  return list
    .map((id) => {
      if (String(id).startsWith("#")) {
        const members = tagMembersOf(recipe, id);
        const tagName = itemIdLabel(id);
        const head = `<span class="mc-mat-tag" title="${escapeHtml(id)}">标签 · ${escapeHtml(tagName)}（任选其一）</span>`;
        if (!members.length) return head;
        const links = members.slice(0, 8).map((mid) =>
          `<button type="button" class="entry-link wiki-jump" data-id="${escapeHtml(mid)}">${escapeHtml(itemIdLabel(mid))}</button>`
        ).join('<span class="mc-mat-sep">/</span>');
        return `<span class="mc-mat-tag-block">${head}<span class="mc-mat-members">：${links}${members.length > 8 ? "…" : ""}</span></span>`;
      }
      return `<button type="button" class="entry-link wiki-jump" data-id="${escapeHtml(id)}">${escapeHtml(itemIdLabel(id))}</button>`;
    })
    .join('<span class="mc-mat-sep">、</span>');
}
function recipeKind(type) {
  const t = String(type || "");
  if (/smithing/i.test(t)) return "smithing";
  if (/smelting|blasting|smoking|campfire_cooking/i.test(t)) return "cooking";
  if (/stonecutting/i.test(t)) return "stonecutting";
  if (/brewing/i.test(t)) return "brewing";
  // IMPORTANT: do not use /craft/i — it matches the substring inside "minecraft:"
  if (/crafting_shaped|backpack_shaped|tagless_shaped/i.test(t)) return "shaped";
  if (/crafting_shapeless|shapeless/i.test(t)) return "shapeless";
  if (/crafting/i.test(t)) return "crafting";
  if (/cutting|milling|crushing|mixing|pressing|cooking|pot|stove|kettle/i.test(t)) return "machine";
  return "other";
}
function craftingGridSlots(r) {
  const kind = recipeKind(r.type);
  if (kind !== "shaped" && kind !== "shapeless" && kind !== "crafting") return null;
  const ings = r.ingredients || [];
  const pattern = Array.isArray(r.pattern) ? r.pattern : null;
  const key = (r.key && typeof r.key === "object" && r.key ? r.key : null) || inferRecipeKey(pattern, ings);
  if ((kind === "shaped" || (pattern && key)) && pattern && key) {
    const rows = [];
    for (let y = 0; y < 3; y++) {
      const row = String(pattern[y] || "").padEnd(3, " ");
      for (let x = 0; x < 3; x++) {
        const ch = row[x] || " ";
        rows.push(ch === " " ? null : key[ch] || null);
      }
    }
    return rows;
  }
  if (kind === "shapeless" || kind === "crafting" || r.slots) {
    const slots = (r.slots || ings).slice(0, 9);
    const grid = Array(9).fill(null);
    slots.forEach((id, i) => {
      grid[i] = id;
    });
    return grid;
  }
  return null;
}
function smithingSlots(r) {
  const template = r.template || null;
  const base = r.base || null;
  const addition = r.addition || null;
  if (template || base || addition) return { template, base, addition };
  const ings = r.ingredients || [];
  // Prefer new order template/base/addition; fall back to legacy base/addition/template
  if (ings.length >= 3 && /template|upgrade/i.test(String(ings[0]))) {
    return { template: ings[0], base: ings[1], addition: ings[2] };
  }
  if (ings.length >= 3 && /template|upgrade/i.test(String(ings[2]))) {
    return { template: ings[2], base: ings[0], addition: ings[1] };
  }
  return { template: ings[0] || null, base: ings[1] || null, addition: ings[2] || null };
}
function recipeVisualHtml(r) {
  const result = (r.results || [])[0];
  const resultId = result?.item;
  const resultCount = result?.count || 1;
  const kind = recipeKind(r.type);
  const slotOpts = { recipe: r };

  if (kind === "smithing") {
    const s = smithingSlots(r);
    return `<div class="mc-craft mc-craft-smithing">
      <div class="mc-smithing" title="锻造台：模板 + 基底 + 附加">
        <div class="mc-smith-slot">${craftSlotHtml(s.template, 1, slotOpts)}<span class="mc-slot-cap">模板</span></div>
        <div class="mc-smith-slot">${craftSlotHtml(s.base, 1, slotOpts)}<span class="mc-slot-cap">基底</span></div>
        <div class="mc-smith-slot">${craftSlotHtml(s.addition, 1, slotOpts)}<span class="mc-slot-cap">附加</span></div>
      </div>
      <div class="mc-arrow" aria-hidden="true">→</div>
      <div class="mc-result">${craftSlotHtml(resultId, resultCount, slotOpts)}</div>
    </div>`;
  }
  if (kind === "cooking") {
    const input = r.input || (r.ingredients || [])[0] || null;
    const fuelHint = /campfire/i.test(String(r.type || "")) ? "营火" : (/blasting/i.test(String(r.type || "")) ? "高炉" : (/smoking/i.test(String(r.type || "")) ? "烟熏" : "燃料"));
    return `<div class="mc-craft mc-craft-furnace">
      <div class="mc-furnace">
        ${craftSlotHtml(input, 1, slotOpts)}
        <div class="mc-fuel" title="${escapeHtml(fuelHint)}">🔥</div>
      </div>
      <div class="mc-arrow" aria-hidden="true">→</div>
      <div class="mc-result">${craftSlotHtml(resultId, resultCount, slotOpts)}</div>
    </div>`;
  }
  if (kind === "stonecutting" || kind === "brewing") {
    const input = r.input || (r.ingredients || [])[0] || null;
    const extra = kind === "brewing" ? (r.ingredients || []).slice(1, 3) : [];
    return `<div class="mc-craft mc-craft-simple">
      <div class="mc-simple-ins">${craftSlotHtml(input, 1, slotOpts)}${extra.map((id) => craftSlotHtml(id, 1, slotOpts)).join("")}</div>
      <div class="mc-arrow" aria-hidden="true">→</div>
      <div class="mc-result">${craftSlotHtml(resultId, resultCount, slotOpts)}</div>
    </div>`;
  }

  const grid = craftingGridSlots(r);
  if (grid) {
    const slots = grid.map((id) => craftSlotHtml(id, 1, slotOpts)).join("");
    return `<div class="mc-craft">
      <div class="mc-grid">${slots}</div>
      <div class="mc-arrow" aria-hidden="true">→</div>
      <div class="mc-result">${craftSlotHtml(resultId, resultCount, slotOpts)}</div>
    </div>`;
  }
  if (kind === "machine" || (r.ingredients || []).length) {
    const inputs = (r.ingredients || []).slice(0, 4);
    return `<div class="mc-craft mc-craft-simple">
      <div class="mc-simple-ins">${inputs.map((id) => craftSlotHtml(id, 1, slotOpts)).join("") || craftSlotHtml(null)}</div>
      <div class="mc-arrow" aria-hidden="true">→</div>
      <div class="mc-result">${craftSlotHtml(resultId, resultCount, slotOpts)}</div>
    </div>`;
  }
  return "";
}
function recipeHtml(r) {
  const visual = recipeVisualHtml(r);
  const typeName = recipeTypeLabel(r.type);
  if (visual) {
    return `<article class="mc-recipe">
      <table class="mc-recipe-table">
        <thead><tr><th>材料</th><th>配方 · ${escapeHtml(typeName)}</th></tr></thead>
        <tbody><tr>
          <td class="mc-mats">${materialListHtml(r.ingredients, r)}</td>
          <td class="mc-viz">${visual}</td>
        </tr></tbody>
      </table>
    </article>`;
  }
  const outs = (r.results || [])
    .map((x) => `<button type="button" class="chip wiki-jump" data-id="${escapeHtml(x.item)}">${escapeHtml(itemIdLabel(x.item))} ×${x.count || 1}</button>`)
    .join(" ");
  const ings = materialListHtml(r.ingredients, r);
  return `<article class="entry-card"><h3>${escapeHtml(typeName)}</h3><p>产出：${outs || "—"}</p><p>材料：${ings || "—"}</p></article>`;
}
function infoboxRows(rows) {
  return rows
    .filter((r) => r[1] != null && r[1] !== "")
    .map(([k, v]) => `<tr><th>${escapeHtml(k)}</th><td>${v}</td></tr>`)
    .join("");
}

function ensureWikiIconObserver() {
  if (wikiIconObserver) return wikiIconObserver;
  wikiIconObserver = new IntersectionObserver((entries, obs) => {
    entries.forEach((entry) => {
      if (!entry.isIntersecting) return;
      const img = entry.target;
      const src = img.dataset.src;
      if (src && img.src !== src) img.src = src;
      obs.unobserve(img);
    });
  }, { rootMargin: "200px 0px" });
  return wikiIconObserver;
}

function observeWikiIcons(scope) {
  const root = scope || document;
  const observer = ensureWikiIconObserver();
  root.querySelectorAll("img.lazy-icon[data-src]").forEach((img) => observer.observe(img));
}

function renderRecipeSection(title, recipes, total, key) {
  const list = recipes || [];
  if (!list.length) {
    return `<section class="entry-section"><h2 class="entry-section-title">${title}</h2><p class="muted">暂无。</p></section>`;
  }
  const preview = `<div class="mc-recipe-list">${list.slice(0, RECIPE_PREVIEW).map(recipeHtml).join("")}</div>`;
  if (list.length <= RECIPE_PREVIEW && total <= list.length) {
    return `<section class="entry-section"><h2 class="entry-section-title">${title}</h2>${preview}</section>`;
  }
  const rest = `<div class="mc-recipe-list">${list.slice(RECIPE_PREVIEW).map(recipeHtml).join("")}</div>`;
  const remaining = Math.max((total || list.length) - RECIPE_PREVIEW, 0);
  const label = remaining > 0 ? `展开其余 ${remaining} 条` : "展开其余内容";
  return `<section class="entry-section"><h2 class="entry-section-title">${title}</h2>${preview}<details class="advanced entry-detail" data-expand="${key}"><summary>${label}</summary>${rest || `<p class="muted">更多记录未加载。</p>`}</details></section>`;
}

function renderWikiImages(images, opts = {}) {
  const title = opts.title || "示意图 / 图片";
  const list = Array.isArray(images) ? images.filter((x) => x?.url) : [];
  if (!list.length) {
    return `<section class="wiki-media">
      <h2 class="mw-h2">${escapeHtml(title)}</h2>
      <div class="wiki-media-empty" role="status">暂无可用图片，本地索引将优先展示生成蛋、掉落物或已收录截图。</div>
    </section>`;
  }
  return `<section class="wiki-media">
    <h2 class="mw-h2">${escapeHtml(title)}</h2>
    <div class="wiki-media-grid">
      ${list.map((img) => `
        <figure class="wiki-media-card">
          <img
            src="${escapeHtml(img.url)}"
            alt="${escapeHtml(img.label || "词条图片")}"
            loading="lazy"
            decoding="async"
            width="${Number(img.width) || 320}"
            height="${Number(img.height) || 180}"
          />
          <figcaption>${escapeHtml(img.label || "")}</figcaption>
        </figure>
      `).join("")}
    </div>
  </section>`;
}

function plainSummary(text, fallback = "知识库暂未提供摘要。", limit = 120) {
  const raw = String(text || "").replace(/\s+/g, " ").trim();
  if (!raw) return fallback;
  return raw.length > limit ? `${raw.slice(0, limit)}…` : raw;
}

function entryLeadSummary(e, kindLabel) {
  const loreText = Array.isArray(e.lore) && e.lore.length ? (e.lore[0]?.text || e.lore[0]?.title || "") : "";
  const seed = e.notes || e.text || loreText || "";
  const summary = plainSummary(seed, "本词条已收录核心信息，可继续查看配方、掉落与关联条目。", 136);
  return `<section class="entry-hero">
    <div class="entry-hero-head">
      <h1 class="mw-h1">${escapeHtml(e.title)}</h1>
      <div class="entry-kind">${escapeHtml(kindLabel)}</div>
    </div>
    <p class="entry-summary">${escapeHtml(summary)}</p>
    <div class="entry-hero-actions">
      <button type="button" class="primary" id="ask-about-entry">针对此词条提问</button>
    </div>
  </section>`;
}

function metricCard(label, value) {
  return `<article class="entry-metric-card"><span>${escapeHtml(label)}</span><strong>${escapeHtml(String(value))}</strong></article>`;
}

function renderMetricPanel(e) {
  const metrics = [];
  if (e.kind === "item") {
    if (e.crafted_by_total != null) metrics.push(metricCard("可获取配方", e.crafted_by_total));
    if (e.used_in_total != null) metrics.push(metricCard("材料用途", e.used_in_total));
    if (e.loot_tables?.length) metrics.push(metricCard("战利品表", e.loot_tables.length));
    if (e.lore?.length) metrics.push(metricCard("说明片段", e.lore.length));
  } else if (e.kind === "mob") {
    if (e.loot_item_links?.length) metrics.push(metricCard("掉落关联", e.loot_item_links.length));
    if (e.images?.length) metrics.push(metricCard("图片数量", e.images.length));
    if (e.lore_kv && Object.keys(e.lore_kv).length) metrics.push(metricCard("属性字段", Object.keys(e.lore_kv).length));
  } else if (e.kind === "structure") {
    if (e.mob_links?.length) metrics.push(metricCard("生物关联", e.mob_links.length));
    if (e.loot_item_links?.length) metrics.push(metricCard("战利品关联", e.loot_item_links.length));
    if (e.images?.length) metrics.push(metricCard("图片数量", e.images.length));
  }
  if (!metrics.length) return "";
  return `<section class="entry-metrics">${metrics.join("")}</section>`;
}

function renderLinkCard(title, links, emptyText) {
  const list = links || [];
  const body = list.length
    ? `<div class="entry-pill-row">${list.join("")}</div>`
    : `<p class="muted">${escapeHtml(emptyText || "暂无。")}</p>`;
  return `<section class="entry-section"><h2 class="entry-section-title">${escapeHtml(title)}</h2><div class="entry-card">${body}</div></section>`;
}

function renderChartPlaceholder(e) {
  const hasData = (e.crafted_by_total || 0) + (e.used_in_total || 0) + (e.loot_tables?.length || 0) + (e.images?.length || 0);
  if (!hasData) return "";
  return `<section class="entry-section">
    <h2 class="entry-section-title">数据概览</h2>
    <div class="entry-card entry-chart-placeholder">
      <div class="entry-chart-bars" aria-hidden="true">
        <span style="height:${Math.min(88, 20 + (e.crafted_by_total || 0) * 3)}%"></span>
        <span style="height:${Math.min(88, 18 + (e.used_in_total || 0) * 2)}%"></span>
        <span style="height:${Math.min(88, 16 + (e.loot_tables?.length || 0) * 10)}%"></span>
        <span style="height:${Math.min(88, 14 + (e.images?.length || 0) * 12)}%"></span>
      </div>
      <p class="muted">该区域预留为后续统计图表（分布、掉落概率或版本变化）展示位。</p>
    </div>
  </section>`;
}

async function openWikiEntry(id) {
  switchTab("wiki");
  const home = document.getElementById("wiki-home");
  const results = document.getElementById("wiki-results");
  const box = document.getElementById("wiki-entry");
  home.hidden = true;
  results.hidden = true;
  box.hidden = false;
  box.innerHTML = `<p class="muted">加载词条…</p>`;
  try {
    const e = await fetchJSON(`/api/wiki/entry?id=${encodeURIComponent(id)}`);
    const icon = e.icon || (e.spawn_egg ? `/api/icon?id=${encodeURIComponent(e.spawn_egg)}` : "");
    const kLabel = kindLabel(e.kind);
    let ibox = `<div class="infobox"><div class="ibox-title">${escapeHtml(e.title)}</div>
      ${icon ? `<div class="ibox-icon"><img src="${escapeHtml(icon)}" alt="" /></div>` : ""}
      <table><tbody>${infoboxRows([
        ["类型", escapeHtml(kLabel)],
        ["耐久", e.kind === "item" ? (e.durability != null ? String(e.durability) : "知识库未收录") : ""],
        ["生成蛋", e.spawn_egg ? `<button type="button" class="wiki-jump" data-id="${escapeHtml(e.spawn_egg)}">${escapeHtml(e.spawn_egg)}</button>` : ""],
        ["分类", e.tab ? escapeHtml(tabLabel(e.tab)) : ""],
      ])}</tbody></table></div>`;

    let main = `<div class="mw-back"><button type="button" id="wiki-back">← 返回</button></div>${entryLeadSummary(e, kLabel)}${renderMetricPanel(e)}`;

    if (e.kind === "item") {
      main += renderRecipeSection("获取 / 合成", e.crafted_by || [], e.crafted_by_total || 0, "crafted-by");
      main += renderRecipeSection("用作材料", e.used_in || [], e.used_in_total || 0, "used-in");
      if (e.loot_tables?.length) {
        main += renderLinkCard(
          "出现于战利品表",
          e.loot_tables.map((x) => `<span class="entry-pill">${escapeHtml(x)}</span>`),
          "未收录战利品表"
        );
      }
      if (e.lore?.length) {
        const lorePreview = e.lore.slice(0, 2).map((s) => `<article class="entry-card"><h3>${escapeHtml(s.title || "相关说明")}</h3><p>${escapeHtml(plainSummary(s.text || "", "暂无。", 110))}</p></article>`).join("");
        const loreMore = e.lore.slice(2).map((s) => `<article class="entry-card"><h3>${escapeHtml(s.title || "相关说明")}</h3><p style="white-space:pre-wrap">${escapeHtml(s.text || "")}</p></article>`).join("");
        main += `<section class="entry-section"><h2 class="entry-section-title">相关说明</h2><div class="entry-card-grid">${lorePreview}</div>${loreMore ? `<details class="advanced entry-detail"><summary>展开完整说明</summary><div class="entry-card-grid">${loreMore}</div></details>` : ""}</section>`;
      }
      main += renderChartPlaceholder(e);
    } else if (e.kind === "mob") {
      const kv = e.lore_kv || {};
      main += renderWikiImages(e.images, { title: "示意图 / 图片" });
      main += `<section class="entry-section"><h2 class="entry-section-title">信息</h2><div class="entry-card-grid">${Object.keys(kv).length ? Object.entries(kv).map(([k, v]) => `<article class="entry-card"><h3>${escapeHtml(k)}</h3><p>${escapeHtml(v)}</p></article>`).join("") : `<p class="muted">暂无结构化属性</p>`}</div></section>`;
      main += renderLinkCard(
        "掉落关联",
        (e.loot_item_links || []).map((x) => `<button type="button" class="entry-pill wiki-jump" data-id="${escapeHtml(x.id)}">${escapeHtml(x.title)}</button>`),
        "暂无掉落关联"
      );
      main += renderChartPlaceholder(e);
    } else if (e.kind === "structure") {
      main += renderWikiImages(e.images, { title: "示意图 / 图片" });
      main += `<section class="entry-section"><h2 class="entry-section-title">概述</h2><div class="entry-card"><p>${escapeHtml(e.notes || "知识库未收录更多说明。")}</p></div></section>`;
      main += renderLinkCard(
        "相关生物",
        (e.mob_links || []).map((x) => `<button type="button" class="entry-pill wiki-jump" data-id="${escapeHtml(x.id)}">${escapeHtml(x.title)}</button>`),
        "暂无相关生物"
      );
      main += renderLinkCard(
        "战利品",
        (e.loot_item_links || []).map((x) => `<button type="button" class="entry-pill wiki-jump" data-id="${escapeHtml(x.id)}">${escapeHtml(x.title)}</button>`),
        "战利品明细未收录"
      );
      main += renderChartPlaceholder(e);
    } else if (e.kind === "lore") {
      const fullText = escapeHtml(e.text || "");
      main += `<section class="entry-section"><h2 class="entry-section-title">机制摘要</h2><div class="entry-card"><p>${escapeHtml(plainSummary(e.text || "", "暂无说明", 180))}</p></div><details class="advanced entry-detail"><summary>展开全文</summary><div class="entry-card"><p style="white-space:pre-wrap">${fullText}</p></div></details></section>`;
    }
    main += `<details class="advanced entry-detail"><summary>技术信息</summary><code>${escapeHtml(e.id)}</code></details>`;

    box.innerHTML = `<div class="mw-article-main">${main}</div>${ibox}`;
    document.getElementById("wiki-back").onclick = () => {
      box.hidden = true;
      if (wikiHasList && (document.getElementById("wiki-results").innerHTML || "").trim()) {
        document.getElementById("wiki-results").hidden = false;
      } else showWikiHome();
    };
    document.getElementById("ask-about-entry").onclick = () => {
      setEntryContext(e.id, e.title);
      switchTab("ask");
      document.getElementById("question").value = `${e.title} 有哪些获取方式与用途？`;
    };
    box.querySelectorAll(".wiki-jump").forEach((b) => { b.onclick = () => openWikiEntry(b.dataset.id); });
  } catch (err) {
    box.innerHTML = `<p>${escapeHtml(err.message || err)}</p>`;
  }
}
function itemChipHtml(h) {
  const icon = h.icon
    ? `<img class="pix lazy-icon" src="${LAZY_PLACEHOLDER}" data-src="${escapeHtml(h.icon)}" width="20" height="20" alt="" loading="lazy" decoding="async" />`
    : `<span class="mw-chip-gap"></span>`;
  return `<button type="button" class="mw-item-chip" data-open="${escapeHtml(h.id)}" title="${escapeHtml(h.id)}">
        ${icon}<span class="mw-chip-name">${escapeHtml(h.title)}</span>
      </button>`;
}
function resultRowHtml(h) {
  // 搜索命中仍用稍大的行；创造栏浏览用 chip
  if (wikiBrowse.mode === "grouped" || wikiBrowse.mode === "tab") return itemChipHtml(h);
  const icon = h.icon
    ? `<img class="pix lazy-icon" src="${LAZY_PLACEHOLDER}" data-src="${escapeHtml(h.icon)}" width="32" height="32" alt="" loading="lazy" decoding="async" />`
    : `<span></span>`;
  const meta = [kindLabel(h.kind), h.tab ? tabLabel(h.tab) : ""].filter(Boolean).join(" · ");
  return `<button type="button" class="mw-result" data-open="${escapeHtml(h.id)}">
        ${icon}
        <div><h3>${escapeHtml(h.title)}</h3><div class="meta">${escapeHtml(meta)}</div></div>
      </button>`;
}
function bindResultClicks(el) {
  el.querySelectorAll("[data-open]").forEach((n) => {
    n.onclick = () => openWikiEntry(n.dataset.open);
  });
}
function paintResultList(el, hits, opts = {}) {
  const { append = false, hasMore = false, total = 0 } = opts;
  const prevMore = el.querySelector("#wiki-more");
  if (prevMore) prevMore.remove();
  const rows = (hits || []).map(resultRowHtml).join("");
  if (!append) {
    el.innerHTML = rows || `<p class="muted">无条目</p>`;
  } else if (rows) {
    el.insertAdjacentHTML("beforeend", rows);
  }
  if (hasMore) {
    const shown = el.querySelectorAll(".mw-result, .mw-item-chip").length;
    el.insertAdjacentHTML(
      "beforeend",
      `<button type="button" class="mw-more" id="wiki-more">加载更多${total ? `（${shown} / ${total}）` : ""}</button>`
    );
    document.getElementById("wiki-more").onclick = () => loadMoreBrowse().catch(console.error);
  }
  bindResultClicks(el);
  observeWikiIcons(el);
  wikiHasList = el.querySelectorAll(".mw-result, .mw-item-chip").length > 0;
}

function paintGroupedBrowse(el, groups) {
  if (!groups?.length) {
    el.innerHTML = `<p class="muted">无条目</p>`;
    wikiHasList = false;
    return;
  }
  const toc = `<nav class="mw-wiki-toc" aria-label="分类目录">${groups
    .map(
      (g) =>
        `<a class="mw-wiki-toc-link" href="#sec-${escapeHtml(g.id)}">${escapeHtml(g.title)}<span>${g.total || 0}</span></a>`
    )
    .join("")}</nav>`;
  const body = groups
    .map((g) => {
      const chips = (g.entries || []).map(itemChipHtml).join("");
      const more = g.has_more
        ? `<button type="button" class="mw-more mw-tab-more" data-tab="${escapeHtml(g.id)}">展开「${escapeHtml(g.title)}」更多（${g.total}）</button>`
        : "";
      return `<section class="mw-browse-group" id="sec-${escapeHtml(g.id)}" data-tab="${escapeHtml(g.id)}">
        <h2 class="mw-browse-group-title">${escapeHtml(g.title)}<span class="mw-group-count">${g.total || 0}</span></h2>
        <div class="mw-item-cols">${chips}</div>${more}
      </section>`;
    })
    .join("");
  el.innerHTML = toc + body;
  el.querySelectorAll(".mw-wiki-toc-link").forEach((a) => {
    a.addEventListener("click", (ev) => {
      ev.preventDefault();
      const id = a.getAttribute("href")?.slice(1);
      const target = id ? document.getElementById(id) : null;
      if (target) target.scrollIntoView({ behavior: "smooth", block: "start" });
    });
  });
  el.querySelectorAll(".mw-tab-more").forEach((btn) => {
    btn.onclick = () => expandBrowseTab(btn.dataset.tab).catch(console.error);
  });
  bindResultClicks(el);
  observeWikiIcons(el);
  wikiHasList = true;
}

async function expandBrowseTab(tabId) {
  const section = document.querySelector(`.mw-browse-group[data-tab="${CSS.escape(tabId)}"]`);
  if (!section) return;
  const cols = section.querySelector(".mw-item-cols");
  const moreBtn = section.querySelector(".mw-tab-more");
  if (moreBtn) {
    moreBtn.disabled = true;
    moreBtn.textContent = "加载中…";
  }
  const kind = wikiBrowse.kind || wikiKind || "item";
  const scope = wikiBrowse.scope || wikiScope || "";
  const shown = cols.querySelectorAll(".mw-item-chip").length;
  const scopeQ = scope ? `&scope=${encodeURIComponent(scope)}` : "";
  const data = await fetchJSON(
    `/api/wiki/browse?kind=${encodeURIComponent(kind)}&tab=${encodeURIComponent(tabId)}&limit=${TAB_PAGE}&offset=${shown}${scopeQ}`
  );
  const entries = data.entries || [];
  if (entries.length) cols.insertAdjacentHTML("beforeend", entries.map(itemChipHtml).join(""));
  bindResultClicks(cols);
  observeWikiIcons(cols);
  if (moreBtn) {
    if (data.has_more) {
      moreBtn.disabled = false;
      const now = cols.querySelectorAll(".mw-item-chip").length;
      moreBtn.textContent = `继续加载（${now} / ${data.total || now}）`;
    } else {
      moreBtn.remove();
    }
  }
}

async function loadBrowsePage(append) {
  const el = document.getElementById("wiki-results");
  const offset = append ? wikiBrowse.offset : 0;
  if (!append) el.innerHTML = `<p class="muted">检索中…</p>`;
  else {
    const more = document.getElementById("wiki-more");
    if (more) {
      more.disabled = true;
      more.textContent = "加载中…";
    }
  }
  try {
    const kind = wikiBrowse.kind || wikiKind;
    const scope = wikiBrowse.scope || wikiScope || "";
    const tab = wikiBrowse.tab || "";
    const scopeQ = scope ? `&scope=${encodeURIComponent(scope)}` : "";
    const tabQ = tab ? `&tab=${encodeURIComponent(tab)}` : "";
    const data = await fetchJSON(
      `/api/wiki/browse?kind=${encodeURIComponent(kind)}&limit=${BROWSE_PAGE}&offset=${offset}${scopeQ}${tabQ}`
    );
    wikiBrowse.mode = data.mode || "flat";
    wikiBrowse.total = data.total || 0;
    if (data.mode === "grouped") {
      paintGroupedBrowse(el, data.groups || []);
      wikiBrowse.hasMore = false;
      return;
    }
    const entries = data.entries || [];
    wikiBrowse.offset = offset + entries.length;
    wikiBrowse.hasMore = Boolean(data.has_more);
    paintResultList(el, entries, {
      append,
      hasMore: wikiBrowse.hasMore,
      total: wikiBrowse.total,
    });
  } catch (err) {
    el.innerHTML = `<p class="muted">加载失败：${escapeHtml(err.message || err)}</p>`;
    wikiHasList = false;
  }
}

async function loadMoreBrowse() {
  if (!wikiBrowse.hasMore) return;
  await loadBrowsePage(true);
}

async function runWikiSearch() {
  const q = document.getElementById("wiki-q").value.trim();
  const el = document.getElementById("wiki-results");
  const home = document.getElementById("wiki-home");
  const entry = document.getElementById("wiki-entry");
  if (!q && !wikiKind) {
    showWikiHome();
    return;
  }
  home.hidden = true;
  entry.hidden = true;
  el.hidden = false;
  el.innerHTML = `<p class="muted">检索中…</p>`;
  if (!q) {
    wikiBrowse = {
      offset: 0,
      hasMore: false,
      total: 0,
      kind: wikiKind,
      scope: wikiScope,
      mode: "",
      tab: "",
    };
    await loadBrowsePage(false);
    return;
  }
  const kindQ = wikiKind ? `&kind=${encodeURIComponent(wikiKind)}` : "";
  const data = await fetchJSON(`/api/wiki/search?q=${encodeURIComponent(q)}&limit=24${kindQ}`);
  wikiBrowse = { offset: 0, hasMore: false, total: 0, mode: "search" };
  paintResultList(el, data.hits || []);
}
function paintHomeIdentity(h) {
  const packEl = document.getElementById("wiki-id-pack");
  const countsEl = document.getElementById("wiki-id-counts");
  const aiEl = document.getElementById("wiki-id-ai");
  if (!packEl || !countsEl) return;
  const pack = h.pack || {};
  let packLabel = h.pack_label || pack.pack_name || "未指定整合包";
  if (pack.mc_version) packLabel += ` · MC ${pack.mc_version}`;
  packEl.textContent = packLabel;
  const ws = h.wiki_stats || {};
  const s = h.stats || {};
  if (ws.items != null || ws.mobs != null) {
    countsEl.textContent = `${ws.items || 0} 物品 · ${ws.mobs || 0} 生物 · ${ws.structures || 0} 结构 · ${ws.lore || 0} 说明`;
  } else if (s.total_docs != null) {
    countsEl.textContent = `${s.total_docs} 篇文档 · ${s.items || 0} 物品名`;
  } else {
    countsEl.textContent = "索引未就绪";
  }
  if (aiEl) {
    if (h.llm?.ready) aiEl.textContent = `可选 · 已就绪 ${h.llm.provider}/${h.llm.model}`;
    else aiEl.textContent = "可选（本机「AI 设置」）";
  }
}
async function refreshStats() {
  const el = document.getElementById("stats");
  const built = document.getElementById("built");
  try {
    const h = await fetchJSON("/api/health");
    updateAskLlmHint(h);
    paintHomeIdentity(h);
    if (!h.db_exists) { el.innerHTML = `<span class="pill">知识库未构建</span>`; return; }
    const s = h.stats;
    el.innerHTML = `文档 ${s.total_docs}<br>物品名 ${s.items}${h.llm ? `<br>AI ${escapeHtml(h.llm.provider)}/${escapeHtml(h.llm.model)}` : ""}`;
    const builtAt = s.meta?.built_at || h.wiki_built_at;
    if (built) built.textContent = builtAt ? `索引 ${builtAt}` : "";
  } catch (e) { el.innerHTML = `<span class="pill">${escapeHtml(e.message || e)}</span>`; }
}

document.querySelectorAll(".tab, .mw-top-link, .mw-logo").forEach((btn) => {
  btn.addEventListener("click", (ev) => {
    if (btn.dataset.tab) {
      ev.preventDefault();
      switchTab(btn.dataset.tab);
      if (btn.dataset.tab === "wiki" && (btn.classList.contains("mw-logo") || btn.textContent.trim() === "首页")) showWikiHome();
    }
  });
});
function setSideActive(el) {
  document.querySelectorAll(".mw-side-link").forEach((x) => x.classList.toggle("active", x === el));
}
document.querySelectorAll(".mw-side-link").forEach((b) => {
  b.addEventListener("click", () => {
    setSideActive(b);
    if (b.dataset.tab) {
      switchTab(b.dataset.tab);
      if (b.dataset.more) {
        document.querySelectorAll("#more-tabs .chip").forEach((x) => x.classList.toggle("active", x.dataset.more === b.dataset.more));
        const crash = b.dataset.more === "crash";
        document.getElementById("more-crash").classList.toggle("hidden", !crash);
        document.getElementById("more-settings").classList.toggle("hidden", crash);
        if (!crash) loadLlmSettings();
      }
      return;
    }
    if (b.dataset.kind) {
      switchTab("wiki");
      wikiKind = b.dataset.kind;
      wikiScope = b.dataset.scope || "";
      document.getElementById("wiki-q").value = b.dataset.q || "";
      runWikiSearch().catch(console.error);
    }
  });
});
document.getElementById("header-search").addEventListener("submit", (e) => {
  e.preventDefault();
  switchTab("wiki");
  wikiKind = "";
  wikiScope = "";
  runWikiSearch().catch(console.error);
});
document.getElementById("wiki-q").addEventListener("keydown", (e) => {
  if (e.key === "Enter") {
    e.preventDefault();
    document.getElementById("header-search").requestSubmit();
  }
});
document.getElementById("example-chips").innerHTML = EXAMPLES.map((x) => `<button type="button" class="chip" data-ex="${x}">${x}</button>`).join("");
document.getElementById("example-chips").querySelectorAll(".chip").forEach((b) => {
  b.onclick = () => { document.getElementById("question").value = `${b.dataset.ex}相关内容有哪些？`; document.getElementById("btn-ask").click(); };
});
document.getElementById("btn-ask").addEventListener("click", async () => {
  const q = document.getElementById("question").value.trim();
  if (!q) return;
  const btn = document.getElementById("btn-ask");
  const answer = document.getElementById("answer");
  btn.disabled = true; answer.classList.remove("empty"); answer.innerHTML = `<p class="muted">检索并生成中…</p>`;
  try {
    const body = { question: q, sources: selectedSources(), limit: 8 };
    if (currentEntryId) body.entry_id = currentEntryId;
    const data = await fetchJSON("/api/ask", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    const meta = data.provider || data.model ? `<p class="muted">模型：${escapeHtml(data.provider || "")} / ${escapeHtml(data.model || "")}</p>` : "";
    answer.innerHTML = meta + renderMarkdownLite(data.answer || "");
    renderItems(document.getElementById("ask-items"), data.items || []);
    renderHits(document.getElementById("ask-hits"), data.hits || []);
  } catch (e) { answer.innerHTML = `<p>${escapeHtml(e.message || e)}</p>`; }
  finally { btn.disabled = false; }
});
document.getElementById("question").addEventListener("keydown", (e) => {
  if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); document.getElementById("btn-ask").click(); }
});
document.querySelectorAll("#more-tabs .chip").forEach((b) => {
  b.onclick = () => {
    document.querySelectorAll("#more-tabs .chip").forEach((x) => x.classList.remove("active"));
    b.classList.add("active");
    const crash = b.dataset.more === "crash";
    document.getElementById("more-crash").classList.toggle("hidden", !crash);
    document.getElementById("more-settings").classList.toggle("hidden", crash);
    if (!crash) loadLlmSettings();
  };
});
document.querySelectorAll('input[name="llm-provider"]').forEach((r) => {
  r.addEventListener("change", () => { if (r.checked) { setProviderUi(r.value); if (r.value === "ollama") refreshOllamaModels(); } });
});
document.getElementById("btn-refresh-ollama").onclick = () => refreshOllamaModels();
document.getElementById("btn-save-llm").onclick = async () => {
  const msg = document.getElementById("llm-save-msg");
  const provider = document.querySelector('input[name="llm-provider"]:checked')?.value || "ollama";
  msg.textContent = "保存中…";
  try {
    await fetchJSON("/api/llm/settings", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        provider,
        ollama: { base_url: document.getElementById("ollama-base").value.trim(), model: document.getElementById("ollama-model").value.trim() },
        deepseek: { base_url: document.getElementById("deepseek-base").value.trim(), model: document.getElementById("deepseek-model").value.trim(), api_key: document.getElementById("deepseek-key").value },
      }),
    });
    msg.textContent = "已保存"; await refreshStats(); await loadLlmSettings();
  } catch (e) { msg.textContent = e.message || String(e); }
};
document.getElementById("btn-crash").onclick = async () => {
  const text = document.getElementById("crash-text").value.trim();
  if (text.length < 20) return;
  const out = document.getElementById("crash-out"); const btn = document.getElementById("btn-crash");
  btn.disabled = true; out.classList.remove("empty"); out.innerHTML = `<p class="muted">分析中…</p>`;
  try {
    const data = await fetchJSON("/api/crash/analyze", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text }) });
    const a = data.analysis || {};
    out.innerHTML = `<h3>崩溃摘要</h3><p><strong>描述</strong>：${escapeHtml(a.description || "（无）")}</p><p><strong>异常</strong>：<code>${escapeHtml(a.exception || "（无）")}</code></p><h3>助手建议</h3>${renderMarkdownLite(data.advice?.answer || "")}`;
    renderHits(document.getElementById("crash-hits"), data.related || []);
  } catch (e) { out.innerHTML = `<p>${escapeHtml(e.message || e)}</p>`; }
  finally { btn.disabled = false; }
};
bootCatGrid();
refreshStats();

/**
 * Minecraft PackLore · 本机数据 Wiki（离线，无 AI）
 * 数据：window.__PACKLORE_DATA__
 */
import { ui, viewport } from "@heybox/hb-sdk";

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

function kindLabel(kind) {
  return KIND_LABEL[kind] || kind || "";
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
function hasCjk(s) {
  return /[\u4e00-\u9fff]/.test(String(s || ""));
}

function clampInset(n, max) {
  const v = Math.max(0, Number(n) || 0);
  return Math.min(v, max);
}

async function applySafeAreaInsets() {
  const root = document.documentElement;
  const applyEnvFallback = () => {
    // Keep CSS env() values when host API is unavailable (browser preview).
    root.style.removeProperty("--safe-area-top");
    root.style.removeProperty("--safe-area-right");
    root.style.removeProperty("--safe-area-bottom");
    root.style.removeProperty("--safe-area-left");
  };
  try {
    const info = await viewport.getWindowInfo();
    const insetObj = info?.safeAreaInsets && typeof info.safeAreaInsets === "object" ? info.safeAreaInsets : null;
    const area = info?.safeArea && typeof info.safeArea === "object" ? info.safeArea : null;
    // Prefer explicit insets; avoid treating safeArea rect bottom/right edges as inset sizes.
    let top = clampInset(insetObj?.top ?? info?.statusBarHeight ?? 0, 80);
    if (top <= 0 && area && Number(area.top) > 0 && Number(area.top) < 120) {
      top = clampInset(area.top, 80);
    }
    // iPhone WebView often omits env(safe-area-inset-*); keep header clear of the status bar.
    if (top <= 0 && /iPhone|iPad|iPod/i.test(navigator.userAgent || "")) {
      top = 47;
    }
    const left = clampInset(insetObj?.left ?? 0, 48);
    const right = clampInset(insetObj?.right ?? 0, 48);
    let bottom = clampInset(insetObj?.bottom ?? 0, 64);
    if (bottom <= 0 && area && info?.windowHeight) {
      const edge = Number(area.bottom);
      const wh = Number(info.windowHeight);
      // Only treat as edge-rect when bottom looks like a Y coordinate near the screen bottom.
      if (wh > 0 && edge > wh * 0.5) {
        bottom = clampInset(wh - edge, 64);
      } else if (edge > 0 && edge < 80) {
        bottom = clampInset(edge, 64);
      }
    }
    // Prefer host-measured insets when they report a real status-bar offset.
    if (top > 0 || left > 0 || right > 0 || bottom > 0) {
      root.style.setProperty("--safe-area-top", `${top}px`);
      root.style.setProperty("--safe-area-right", `${right}px`);
      root.style.setProperty("--safe-area-bottom", `${bottom}px`);
      root.style.setProperty("--safe-area-left", `${left}px`);
      return;
    }
    applyEnvFallback();
  } catch {
    applyEnvFallback();
  }
}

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
  // 运行时注入中文，避免构建链路编码导致导航乱码
  const labels = {
    "#btn-back": "返回",
    "#btn-home": "首页",
    "#btn-search": "搜索",
  };
  for (const [sel, text] of Object.entries(labels)) {
    const el = $(sel);
    if (el) el.textContent = text;
  }
  const crumb = $("#crumb");
  if (crumb && !crumb.getAttribute("aria-label")) crumb.setAttribute("aria-label", "面包屑");
  const foot = document.querySelector("footer.foot");
  if (foot) foot.textContent = "Minecraft PackLore · 本机数据百科 · 离线";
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
  const k = kind || e?.kind;
  const candidates = [];
  const push = (v) => {
    const s = String(v || "").trim();
    if (s) candidates.push(s);
  };
  push(e?.title);
  push(e?.display_name);
  if (Array.isArray(e?.aliases)) e.aliases.forEach(push);
  // 物品：优先短中文名；过滤任务句
  if (k === "item") {
    const good = candidates.filter((t) => {
      if (/找到|抵达|也许|群系|需要|可以|击败|获得|按下/.test(t)) return false;
      if (hasCjk(t) && t.length > 12) return false;
      return true;
    });
    const zh = good.find(hasCjk);
    if (zh) return zh;
    if (good[0]) return good[0];
    return prettyId(e?.id);
  }
  if (k === "lore" || k === "structure" || k === "mob") {
    const zh = candidates.find(hasCjk);
    return zh || candidates[0] || prettyId(e?.id);
  }
  return candidates[0] || prettyId(e?.id);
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

function hasRealIcon(id) {
  const icons = dataRoot().icons || {};
  return Boolean(id && icons[id]);
}

function iconFor(id) {
  const icons = dataRoot().icons || {};
  if (icons[id]) return `<img class="pix" src="${icons[id]}" alt="" width="40" height="40" />`;
  return `<div class="item-glyph" aria-hidden="true">◻</div>`;
}

function entryIconCandidates(entry, fallbackId = "") {
  const out = [];
  const seen = new Set();
  const push = (id) => {
    if (!id || typeof id !== "string" || !id.includes(":") || seen.has(id)) return;
    seen.add(id);
    out.push(id);
  };
  if (!entry || typeof entry !== "object") {
    push(fallbackId);
    return out;
  }
  if (entry.spawn_egg) push(entry.spawn_egg);
  const refs = Array.isArray(entry.image_refs) ? entry.image_refs : [];
  for (const ref of refs) {
    if (ref?.kind === "item_icon" && typeof ref.id === "string") push(ref.id);
    if (ref?.kind === "local_file" && typeof ref.path === "string") push(`local:${ref.path}`);
  }
  if (entry.kind === "structure") {
    for (const id of [
      "minecraft:chest",
      "minecraft:barrel",
      "minecraft:chiseled_stone_bricks",
      "minecraft:map",
    ]) {
      push(id);
    }
  }
  push(fallbackId);
  if (entry.kind === "item") push(entry.id);
  return out;
}

function entryIconId(entry, fallbackId = "") {
  const icons = dataRoot().icons || {};
  const cands = entryIconCandidates(entry, fallbackId);
  for (const id of cands) {
    if (icons[id]) return id;
  }
  return cands[0] || fallbackId || entry?.id || "";
}

function entryHasListIcon(entry, fallbackId = "") {
  const icons = dataRoot().icons || {};
  return entryIconCandidates(entry, fallbackId).some((id) => Boolean(icons[id]));
}

function iconForEntry(entry, fallbackId = "") {
  const id = entryIconId(entry, fallbackId);
  return iconFor(id);
}

/** Browse / home / search：无真实图标的 item/mob/structure 不展示占位符。 */
function filterListEntries(list, kind) {
  if (!Array.isArray(list)) return [];
  if (kind === "lore") return list;
  return list.filter((e) => {
    const full = (dataRoot().entries || {})[e.id] || e;
    return entryHasListIcon(full, e.id);
  });
}

function filterBrowseGroups(groups, kind) {
  if (!Array.isArray(groups)) return [];
  return groups
    .map((g) => {
      const entries = filterListEntries(g.entries || [], kind);
      return { ...g, entries };
    })
    .filter((g) => (g.entries || []).length > 0);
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
function craftSlotHtml(id, nameOf, count, recipe) {
  if (!id) return `<div class="mc-slot" aria-hidden="true"></div>`;
  const isTag = String(id).startsWith("#");
  const countHtml = count && count > 1 ? `<span class="mc-count">${count}</span>` : "";
  if (isTag) {
    const members = tagMembersOf(recipe, id);
    const iconId = members[0] || null;
    const tagName = itemIdLabel(id);
    const title = `标签（任选其一）：${tagName}${members.length ? ` · ${members.slice(0, 6).map((m) => nameOf(m)).join("、")}` : ""}`;
    return `<div class="mc-slot mc-slot-tag" title="${escapeAttr(title)}">
      ${iconId ? iconFor(iconId) : `<span class="mc-slot-fallback">标</span>`}
      <span class="mc-tag-badge">标签</span>
      ${countHtml}
    </div>`;
  }
  const label = nameOf(id);
  const href = `#/e/${encodeURIComponent("item")}/${encodeURIComponent(id)}`;
  return `<a class="mc-slot" href="${href}" title="${escapeAttr(label)}">
    ${iconFor(id)}
    ${countHtml}
  </a>`;
}
function materialListHtml(ids, nameOf, recipe) {
  const list = (ids || []).slice(0, 12);
  if (!list.length) return `<span class="muted">—</span>`;
  return list
    .map((id) => {
      if (String(id).startsWith("#")) {
        const members = tagMembersOf(recipe, id);
        const tagName = itemIdLabel(id);
        const head = `<span class="mc-mat-tag" title="${escapeAttr(id)}">标签 · ${escapeHtml(tagName)}（任选其一）</span>`;
        if (!members.length) return head;
        const links = members.slice(0, 8).map((mid) => linkEntry(mid, nameOf(mid), "item")).join('<span class="mc-mat-sep">/</span>');
        return `<span class="mc-mat-tag-block">${head}<span class="mc-mat-members">：${links}${members.length > 8 ? "…" : ""}</span></span>`;
      }
      return linkEntry(id, nameOf(id), "item");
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
  if (ings.length >= 3 && /template|upgrade/i.test(String(ings[0]))) {
    return { template: ings[0], base: ings[1], addition: ings[2] };
  }
  if (ings.length >= 3 && /template|upgrade/i.test(String(ings[2]))) {
    return { template: ings[2], base: ings[0], addition: ings[1] };
  }
  return { template: ings[0] || null, base: ings[1] || null, addition: ings[2] || null };
}
function recipeVisualHtml(r, nameOf) {
  const result = (r.results || [])[0];
  const resultId = result?.item;
  const resultCount = result?.count || 1;
  const kind = recipeKind(r.type);

  if (kind === "smithing") {
    const s = smithingSlots(r);
    return `<div class="mc-craft mc-craft-smithing">
      <div class="mc-smithing" title="锻造台：模板 + 基底 + 附加">
        <div class="mc-smith-slot">${craftSlotHtml(s.template, nameOf, 1, r)}<span class="mc-slot-cap">模板</span></div>
        <div class="mc-smith-slot">${craftSlotHtml(s.base, nameOf, 1, r)}<span class="mc-slot-cap">基底</span></div>
        <div class="mc-smith-slot">${craftSlotHtml(s.addition, nameOf, 1, r)}<span class="mc-slot-cap">附加</span></div>
      </div>
      <div class="mc-arrow" aria-hidden="true">→</div>
      <div class="mc-result">${craftSlotHtml(resultId, nameOf, resultCount, r)}</div>
    </div>`;
  }
  if (kind === "cooking") {
    const input = r.input || (r.ingredients || [])[0] || null;
    const fuelHint = /campfire/i.test(String(r.type || "")) ? "营火" : (/blasting/i.test(String(r.type || "")) ? "高炉" : (/smoking/i.test(String(r.type || "")) ? "烟熏" : "燃料"));
    return `<div class="mc-craft mc-craft-furnace">
      <div class="mc-furnace">
        ${craftSlotHtml(input, nameOf, 1, r)}
        <div class="mc-fuel" title="${escapeAttr(fuelHint)}">🔥</div>
      </div>
      <div class="mc-arrow" aria-hidden="true">→</div>
      <div class="mc-result">${craftSlotHtml(resultId, nameOf, resultCount, r)}</div>
    </div>`;
  }
  if (kind === "stonecutting" || kind === "brewing") {
    const input = r.input || (r.ingredients || [])[0] || null;
    const extra = kind === "brewing" ? (r.ingredients || []).slice(1, 3) : [];
    return `<div class="mc-craft mc-craft-simple">
      <div class="mc-simple-ins">${craftSlotHtml(input, nameOf, 1, r)}${extra.map((id) => craftSlotHtml(id, nameOf, 1, r)).join("")}</div>
      <div class="mc-arrow" aria-hidden="true">→</div>
      <div class="mc-result">${craftSlotHtml(resultId, nameOf, resultCount, r)}</div>
    </div>`;
  }

  const grid = craftingGridSlots(r);
  if (grid) {
    return `<div class="mc-craft">
      <div class="mc-grid">${grid.map((id) => craftSlotHtml(id, nameOf, 1, r)).join("")}</div>
      <div class="mc-arrow" aria-hidden="true">→</div>
      <div class="mc-result">${craftSlotHtml(resultId, nameOf, resultCount, r)}</div>
    </div>`;
  }
  if (kind === "machine" || (r.ingredients || []).length) {
    const inputs = (r.ingredients || []).slice(0, 4);
    return `<div class="mc-craft mc-craft-simple">
      <div class="mc-simple-ins">${inputs.map((id) => craftSlotHtml(id, nameOf, 1, r)).join("") || craftSlotHtml(null, nameOf)}</div>
      <div class="mc-arrow" aria-hidden="true">→</div>
      <div class="mc-result">${craftSlotHtml(resultId, nameOf, resultCount, r)}</div>
    </div>`;
  }
  return "";
}
function recipeBlock(r, nameOf) {
  const visual = recipeVisualHtml(r, nameOf);
  const typeName = recipeTypeLabel(r.type);
  if (visual) {
    return `<article class="mc-recipe">
      <table class="mc-recipe-table">
        <thead><tr><th>材料</th><th>配方 · ${escapeHtml(typeName)}</th></tr></thead>
        <tbody><tr>
          <td class="mc-mats">${materialListHtml(r.ingredients, nameOf, r)}</td>
          <td class="mc-viz">${visual}</td>
        </tr></tbody>
      </table>
    </article>`;
  }
  const results = (r.results || [])
    .map((x) => `${linkEntry(x.item, nameOf(x.item), "item")} ×${x.count || 1}`)
    .join("、");
  return `<div class="recipe-card"><div class="meta">类型 ${escapeHtml(typeName)}</div>
    <div>产出：${results || "—"}</div>
    <div>材料：${materialListHtml(r.ingredients, nameOf, r)}</div></div>`;
}

function nameOf(id) {
  const e = dataRoot().entries[id];
  return e ? displayTitle(e) : prettyId(id);
}

function homeIdentityHtml(rootMeta) {
  const stats = rootMeta?.stats || {};
  const packName = rootMeta?.pack_name || rootMeta?.instance_name || "未指定整合包";
  const packVer = rootMeta?.pack_version || "—";
  const mcVer = rootMeta?.mc_version || "—";
  const instance = rootMeta?.instance_name || "—";
  const iconCount = rootMeta?.icons ?? Object.keys(dataRoot().icons || {}).length;
  const rows = [
    ["整合包", `<span class="pack-name">${escapeHtml(packName)}</span>`],
    ["版本", escapeHtml(String(packVer))],
    ["MC 版本", escapeHtml(String(mcVer))],
    ["实例名", escapeHtml(String(instance))],
    [
      "条目",
      `${stats.items || 0} 物品 · ${stats.mobs || 0} 生物 · ${stats.structures || 0} 结构 · ${stats.lore || 0} 说明`,
    ],
    ["配方/战利品", `${stats.recipes || 0} 配方 · ${stats.loots || 0} 战利品表`],
    ["图标", `${iconCount} 已解析${rootMeta?.icons_missing_hidden ? ` · 缺图标隐藏 ${rootMeta.icons_missing_hidden}` : ""}`],
    ["来源", "任务 / KubeJS / 配方 / 战利品 / 语言本地文件"],
    ["模式", "离线数据包 · 无 AI"],
  ];
  return rows
    .map(([dt, dd]) => `<div><dt>${escapeHtml(dt)}</dt><dd>${dd}</dd></div>`)
    .join("");
}

function renderHome(view) {
  setTitle("PackLore Wiki");
  crumb([{ label: "首页" }]);
  const rootMeta = dataRoot().meta || {};
  view.innerHTML = `
    <section class="hero identity">
      <h2>PackLore Wiki</h2>
      <p>本机整合包百科 · 对应下方这套整合包的本地知识库（非官方 Wiki 镜像）。</p>
      <dl class="id-meta">${homeIdentityHtml(rootMeta)}</dl>
    </section>
    <div class="search-box">
      <input id="q" placeholder="全站搜索 PackLore Wiki" />
      <button type="button" id="go-search">搜索</button>
    </div>
    <div class="section-h">常用入口</div>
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
  const browse = dataRoot().browse || {};
  const scope = params.scope || "";
  if (kind === "item") {
    const rawGroups =
      scope === "blocks"
        ? browse.block_groups || browse.item_groups
        : browse.item_groups;
    const groups = filterBrowseGroups(rawGroups, kind);
    if (groups?.length) {
      renderGroupedBrowse(view, kind, groups, scope === "blocks" ? "方块" : "物品");
      return;
    }
  }
  const label = kindLabel(kind) || kind;
  setTitle(label);
  crumb([{ label: "首页", href: "#/" }, { label }]);
  const key = kind === "item" ? "items" : kind === "mob" ? "mobs" : kind === "structure" ? "structures" : "lore";
  const list = filterListEntries(browse[key] || [], kind);
  if (!list.length) {
    view.innerHTML = `<p class="muted">暂无${escapeHtml(label)}条目</p>`;
    return;
  }
  view.innerHTML = `<div class="list" id="list"></div><div id="list-more-wrap"></div>`;
  const el = $("#list");
  const moreWrap = $("#list-more-wrap");
  const CHUNK = 200;
  let rendered = 0;
  const drawMore = () => {
    const end = Math.min(rendered + CHUNK, list.length);
    for (const e of list.slice(rendered, end)) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "row";
      const title = displayTitle(e, kind);
      const entry = (dataRoot().entries || {})[e.id];
      const meta = tabLabel(e.tab) || tabLabel(e.group) || e.group || kindLabel(kind) || e.id;
      btn.innerHTML = `<div class="badge-wrap">${kind === "item" || kind === "mob" || kind === "structure" ? iconForEntry(entry, e.id) : `<div class="badge">${escapeHtml((title || "?").slice(0, 1))}</div>`}</div>
        <div><div>${escapeHtml(title)}</div><div class="meta">${escapeHtml(meta)}</div></div>`;
      btn.onclick = () => {
        pushHistory(location.hash);
        navigate(`#/e/${encodeURIComponent(kind)}/${encodeURIComponent(e.id)}`);
      };
      el.appendChild(btn);
    }
    rendered = end;
    if (rendered >= list.length) {
      moreWrap.innerHTML = "";
      return;
    }
    moreWrap.innerHTML = `<button type="button" class="mw-tab-more" id="list-more-btn">加载更多（${rendered}/${list.length}）</button>`;
    const btn = $("#list-more-btn");
    if (btn) btn.onclick = drawMore;
  };
  drawMore();
}

function renderSearch(view, q) {
  setTitle(`搜索：${q}`);
  crumb([{ label: "首页", href: "#/" }, { label: `搜索「${q}」` }]);
  const needle = q.trim().toLowerCase();
  const exactId = needle.includes(":");
  const hits = (dataRoot().search?.entries || [])
    .map((e) => {
      const hay = `${e.title} ${e.keywords || ""} ${e.id}`.toLowerCase();
      let score = 0;
      if ((e.title || "").toLowerCase().includes(needle)) score += 5;
      if ((e.id || "").toLowerCase() === needle) score += 20;
      for (const part of needle.split(/\s+/)) {
        if (part && hay.includes(part)) score += 1;
      }
      return { e, score };
    })
    .filter((x) => {
      if (x.score <= 0) return false;
      // 精确 id 搜索仍可命中（含无图标条目）；普通搜索隐藏无图标 item/mob/structure
      if (exactId && (x.e.id || "").toLowerCase() === needle) return true;
      if (x.e.kind === "lore") return true;
      const full = (dataRoot().entries || {})[x.e.id] || x.e;
      return entryHasListIcon(full, x.e.id);
    })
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
    const kLabel = kindLabel(e.kind);
    const kind = e.kind;
    const entry = (dataRoot().entries || {})[e.id] || e;
    const showIcon = kind === "item" || kind === "mob" || kind === "structure";
    // 与 browse 列表一致：有真实图标则用 pix，否则 lore 等用文字徽章
    btn.innerHTML = `<div class="badge-wrap">${
      showIcon
        ? iconForEntry(entry, e.id)
        : `<div class="badge">${escapeHtml((kLabel || "?").slice(0, 2))}</div>`
    }</div>
      <div><div>${escapeHtml(displayTitle(e))}</div><div class="meta">${escapeHtml(kLabel)}</div></div>`;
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
    { label: kindLabel(kind) || kind, href: `#/browse/${kind}` },
    { label: title || id },
  ]);

  const iconId = e.spawn_egg || (kind === "item" ? e.id : null);
  const kLabel = kindLabel(kind);
  let body = `
    <div class="entry-layout">
    <div class="infobox">
      <div class="ibox-title">${escapeHtml(title || id)}</div>
      <div class="ibox-icon">${iconId ? iconFor(iconId) : `<div class="item-glyph">${escapeHtml((title || "?").slice(0, 1))}</div>`}</div>
      <table><tbody>
        <tr><th>类型</th><td>${escapeHtml(kLabel)}</td></tr>
        ${e.tab ? `<tr><th>分类</th><td>${escapeHtml(tabLabel(e.tab))}</td></tr>` : ""}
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
      body += e.used_in.map((r) => recipeBlock(r, nameOf)).join("");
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
      document.body.classList.add("route-home");
      renderHome(view);
      // Home already has the global search entry — avoid a second bar that forces scroll.
      return;
    }
    document.body.classList.remove("route-home");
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
    document.body.classList.add("route-home");
    renderHome(view);
  } catch (err) {
    document.body.classList.remove("route-home");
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

initNavLabels();
applySafeAreaInsets().catch(() => {});
viewport.setNavigationBarStyle({ foregroundStyle: "light" }).catch(() => {});
window.addEventListener("resize", () => {
  applySafeAreaInsets().catch(() => {});
});
render().catch(console.error);

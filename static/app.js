const SOURCE_ICON = {
  ftbquests: "任", kubejs: "KJ", lang: "语", config: "配", recipe: "方", tag: "标", crash: "崩", mod_ondemand: "模",
};
const EXAMPLES = ["鞘翅", "下界要塞", "机制修改", "蜜蜂世界", "BOSS"];
let currentEntryId = null;
let wikiKind = "";

async function fetchJSON(url, opts) {
  const r = await fetch(url, opts);
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(data.detail || data.message || r.statusText);
  return data;
}
function escapeHtml(s) {
  return String(s).replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;");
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
  document.querySelectorAll(".tab").forEach((b) => b.classList.toggle("active", b.dataset.tab === name));
  document.querySelectorAll(".panel").forEach((p) => p.classList.toggle("active", p.id === `panel-${name}`));
  if (name === "settings" || name === "more") loadLlmSettings();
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
        <div class="meta">${escapeHtml(h.source)} / ${escapeHtml(h.kind)}</div>
        <div class="body">${escapeHtml(h.text || "")}</div>
      </div>
    </article>`).join("");
}
function renderItems(el, items) {
  if (!items?.length) { el.innerHTML = ""; return; }
  el.innerHTML = items.map((it) => `
    <article class="item-card" title="${escapeHtml(it.item_id)}">
      <img src="${escapeHtml(it.icon || `/api/icon?id=${encodeURIComponent(it.item_id)}`)}" alt="" loading="lazy" />
      <strong>${escapeHtml(it.display_name)}</strong>
      <button type="button" class="chip open-wiki" data-id="${escapeHtml(it.item_id)}">打开词条</button>
    </article>`).join("");
  el.querySelectorAll(".open-wiki").forEach((btn) => {
    btn.onclick = () => { switchTab("wiki"); openWikiEntry(btn.dataset.id); };
  });
}
function recipeHtml(r) {
  const outs = (r.results || []).map((x) => `<button type="button" class="chip wiki-jump" data-id="${escapeHtml(x.item)}">${escapeHtml(x.item.split(":")[1] || x.item)} ×${x.count || 1}</button>`).join(" ");
  const ings = (r.ingredients || []).slice(0, 12).map((id) => String(id).startsWith("#") ? escapeHtml(id) : `<button type="button" class="chip wiki-jump" data-id="${escapeHtml(id)}">${escapeHtml(id.split(":")[1] || id)}</button>`).join(" ");
  return `<div class="hit" style="grid-template-columns:1fr"><div><div class="meta">${escapeHtml(r.type || "")}</div><div>产出：${outs || "—"}</div><div>材料：${ings || "—"}</div></div></div>`;
}
async function openWikiEntry(id) {
  const box = document.getElementById("wiki-entry");
  box.hidden = false;
  box.classList.remove("empty");
  box.innerHTML = `<p class="muted">加载词条…</p>`;
  try {
    const e = await fetchJSON(`/api/wiki/entry?id=${encodeURIComponent(id)}`);
    let html = `<div style="display:flex;gap:.75rem;align-items:center;margin-bottom:.75rem">
      ${e.icon || e.spawn_egg ? `<img src="${escapeHtml(e.icon || `/api/icon?id=${encodeURIComponent(e.spawn_egg)}`)}" width="48" height="48" style="image-rendering:pixelated" />` : ""}
      <div><h2 style="margin:0;font-family:var(--display)">${escapeHtml(e.title)}</h2>
      <div class="meta">${escapeHtml(e.kind)}</div></div></div>
      <button type="button" class="primary" id="ask-about-entry">针对此词条提问</button>`;
    if (e.kind === "item") {
      html += `<h3>信息</h3><p>耐久度：${e.durability != null ? e.durability : "知识库未收录"}</p>`;
      html += `<h3>获取 / 合成</h3>` + ((e.crafted_by || []).map(recipeHtml).join("") || `<p class="muted">未找到产出配方</p>`);
      html += `<h3>用作材料</h3>` + ((e.used_in || []).map(recipeHtml).join("") || `<p class="muted">暂无</p>`);
      if (e.lore?.length) {
        html += `<h3>相关说明</h3>` + e.lore.slice(0, 4).map((s) => `<div class="body"><strong>${escapeHtml(s.title || "")}</strong><pre style="white-space:pre-wrap;font:inherit">${escapeHtml(s.text || "")}</pre></div>`).join("");
      }
    } else if (e.kind === "mob") {
      const kv = e.lore_kv || {};
      html += `<h3>信息</h3>` + (Object.keys(kv).length ? Object.entries(kv).map(([k, v]) => `<p><strong>${escapeHtml(k)}</strong>：${escapeHtml(v)}</p>`).join("") : `<p class="muted">暂无结构化属性</p>`);
      if (e.loot_item_links?.length) html += `<h3>掉落</h3><div class="chip-row">` + e.loot_item_links.map((x) => `<button type="button" class="chip wiki-jump" data-id="${escapeHtml(x.id)}">${escapeHtml(x.title)}</button>`).join("") + `</div>`;
    } else if (e.kind === "structure") {
      html += `<h3>概述</h3><p>${escapeHtml(e.notes || "知识库未收录更多说明。")}</p>`;
      if (e.mob_links?.length) html += `<h3>相关生物</h3><div class="chip-row">` + e.mob_links.map((x) => `<button type="button" class="chip wiki-jump" data-id="${escapeHtml(x.id)}">${escapeHtml(x.title)}</button>`).join("") + `</div>`;
      if (e.loot_item_links?.length) html += `<h3>战利品</h3><div class="chip-row">` + e.loot_item_links.map((x) => `<button type="button" class="chip wiki-jump" data-id="${escapeHtml(x.id)}">${escapeHtml(x.title)}</button>`).join("") + `</div>`;
      else html += `<p class="muted">战利品明细：知识库未收录</p>`;
    } else if (e.kind === "lore") {
      html += `<div class="body" style="white-space:pre-wrap">${escapeHtml(e.text || "")}</div>`;
    }
    html += `<details style="margin-top:1rem"><summary>技术信息</summary><code>${escapeHtml(e.id)}</code></details>`;
    box.innerHTML = html;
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
async function runWikiSearch() {
  const q = document.getElementById("wiki-q").value.trim();
  const el = document.getElementById("wiki-results");
  if (!q) {
    if (!wikiKind) { el.innerHTML = `<p class="muted">输入关键词，或点类型浏览。</p>`; return; }
    const data = await fetchJSON(`/api/wiki/browse?kind=${encodeURIComponent(wikiKind)}&limit=80`);
    el.innerHTML = (data.entries || []).map((h) => `
      <article class="hit" style="cursor:pointer" data-open="${escapeHtml(h.id)}">
        <div class="hit-badge">${h.icon ? `<img src="${escapeHtml(h.icon)}" width="24" height="24" style="image-rendering:pixelated" />` : escapeHtml((h.kind || "?").slice(0, 1))}</div>
        <div><h3>${escapeHtml(h.title)}</h3><div class="meta">${escapeHtml(h.kind)}</div></div>
      </article>`).join("") || `<p class="muted">无条目</p>`;
    el.querySelectorAll("[data-open]").forEach((n) => { n.onclick = () => openWikiEntry(n.dataset.open); });
    return;
  }
  const kindQ = wikiKind ? `&kind=${encodeURIComponent(wikiKind)}` : "";
  const data = await fetchJSON(`/api/wiki/search?q=${encodeURIComponent(q)}&limit=40${kindQ}`);
  el.innerHTML = (data.hits || []).map((h) => `
    <article class="hit" style="cursor:pointer" data-open="${escapeHtml(h.id)}">
      <div class="hit-badge">${h.icon ? `<img src="${escapeHtml(h.icon)}" width="24" height="24" style="image-rendering:pixelated" />` : escapeHtml((h.kind || "?").slice(0, 1))}</div>
      <div><h3>${escapeHtml(h.title)}</h3><div class="meta">${escapeHtml(h.kind)}</div></div>
    </article>`).join("") || `<p class="muted">无命中</p>`;
  el.querySelectorAll("[data-open]").forEach((n) => { n.onclick = () => openWikiEntry(n.dataset.open); });
}
async function refreshStats() {
  const el = document.getElementById("stats");
  const built = document.getElementById("built");
  try {
    const h = await fetchJSON("/api/health");
    updateAskLlmHint(h);
    if (!h.db_exists) { el.innerHTML = `<span class="pill">知识库未构建</span>`; return; }
    const s = h.stats;
    el.innerHTML = `
      <span class="pill">文档 <strong>${s.total_docs}</strong></span>
      <span class="pill">物品名 <strong>${s.items}</strong></span>
      ${h.llm ? `<span class="pill">AI <strong>${escapeHtml(h.llm.provider)}/${escapeHtml(h.llm.model)}</strong></span>` : ""}`;
    built.textContent = s.meta?.built_at ? `索引 ${s.meta.built_at}` : "";
  } catch (e) { el.innerHTML = `<span class="pill">${escapeHtml(e.message || e)}</span>`; }
}

document.querySelectorAll(".tab").forEach((btn) => btn.addEventListener("click", () => switchTab(btn.dataset.tab)));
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
document.getElementById("btn-wiki-search").onclick = () => runWikiSearch();
document.getElementById("wiki-q").addEventListener("keydown", (e) => { if (e.key === "Enter") runWikiSearch(); });
document.querySelectorAll("#wiki-kinds .chip").forEach((b) => {
  b.onclick = () => {
    document.querySelectorAll("#wiki-kinds .chip").forEach((x) => x.classList.remove("active"));
    b.classList.add("active");
    wikiKind = b.dataset.kind || "";
    runWikiSearch().catch(console.error);
  };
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
refreshStats();

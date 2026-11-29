const SOURCE_ICON = {
  ftbquests: "📖",
  kubejs: "🧩",
  lang: "🔤",
  config: "⚙️",
  recipe: "🍳",
  tag: "🏷️",
  crash: "💥",
  mod_ondemand: "🔎",
};

const EXAMPLES = ["机制修改", "蜜蜂世界", "鞘翅", "以物易物", "BOSS"];

const ENTRIES = [
  { tab: "ask", ico: "💬", title: "智能问答", desc: "自然语言提问，答案带来源引用" },
  { tab: "browse", ico: "🔍", title: "全文检索", desc: "直接搜任务、配方、配置原文" },
  { tab: "quests", ico: "🗺️", title: "任务图鉴", desc: "按分组浏览整合包 Wiki 章节" },
  { tab: "items", ico: "🎒", title: "物品图鉴", desc: "中文名 / ID + 本机贴图" },
  { tab: "crash", ico: "🩹", title: "崩溃助手", desc: "粘贴日志，定位相关配置与提示" },
  { tab: "settings", ico: "🤖", title: "AI 设置", desc: "Ollama 本地 / DeepSeek API" },
];

async function fetchJSON(url, opts) {
  const r = await fetch(url, opts);
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(data.detail || data.message || r.statusText);
  return data;
}

function escapeHtml(s) {
  return String(s)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;");
}

function renderMarkdownLite(text) {
  const lines = String(text || "").split(/\n/);
  const html = [];
  let inList = false;
  for (let line of lines) {
    const bold = (t) =>
      escapeHtml(t)
        .replace(/`([^`]+)`/g, "<code>$1</code>")
        .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
    if (/^###\s+/.test(line)) {
      if (inList) { html.push("</ul>"); inList = false; }
      html.push(`<h3>${bold(line.replace(/^###\s+/, ""))}</h3>`);
      continue;
    }
    if (/^##\s+/.test(line)) {
      if (inList) { html.push("</ul>"); inList = false; }
      html.push(`<h3>${bold(line.replace(/^##\s+/, ""))}</h3>`);
      continue;
    }
    if (/^[-*]\s+/.test(line)) {
      if (!inList) { html.push("<ul>"); inList = true; }
      html.push(`<li>${bold(line.replace(/^[-*]\s+/, ""))}</li>`);
      continue;
    }
    if (inList) { html.push("</ul>"); inList = false; }
    if (!line.trim()) {
      html.push("<p></p>");
      continue;
    }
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
  if (name === "quests") loadQuests();
  if (name === "settings") loadLlmSettings();
}

function setProviderUi(provider) {
  const isOllama = provider === "ollama";
  document.getElementById("settings-ollama").classList.toggle("hidden", !isOllama);
  document.getElementById("settings-deepseek").classList.toggle("hidden", isOllama);
  document.querySelectorAll('input[name="llm-provider"]').forEach((r) => {
    r.checked = r.value === provider;
  });
}

async function refreshOllamaModels() {
  const status = document.getElementById("ollama-status");
  const list = document.getElementById("ollama-model-list");
  status.textContent = "正在连接 Ollama…";
  try {
    const data = await fetchJSON("/api/llm/ollama/models");
    if (!data.ok) throw new Error(data.error || "无法连接 Ollama");
    list.innerHTML = (data.models || [])
      .map((m) => `<option value="${escapeHtml(m.name)}"></option>`)
      .join("");
    status.textContent = data.models?.length
      ? `已检测到 ${data.models.length} 个模型`
      : "已连接，但未发现可用聊天模型";
  } catch (e) {
    status.textContent = `Ollama 不可用：${e.message || e}`;
  }
}

async function loadLlmSettings() {
  try {
    const s = await fetchJSON("/api/llm/settings");
    setProviderUi(s.provider || "ollama");
    const o = s.ollama || {};
    const d = s.deepseek || {};
    document.getElementById("ollama-base").value = o.base_url || "http://127.0.0.1:11434";
    document.getElementById("ollama-model").value = o.model || "qwen3:8b";
    document.getElementById("deepseek-base").value = d.base_url || "https://api.deepseek.com";
    document.getElementById("deepseek-model").value = d.model || "deepseek-chat";
    document.getElementById("deepseek-key").value = d.has_api_key ? "********" : "";
    document.getElementById("llm-save-msg").textContent = s.ready
      ? `当前生效：${s.provider} / ${s.active?.model || ""}`
      : "DeepSeek 尚未填写 API Key";
    if ((s.provider || "ollama") === "ollama") refreshOllamaModels();
  } catch (e) {
    document.getElementById("llm-save-msg").textContent = e.message || String(e);
  }
}

function updateAskLlmHint(health) {
  const el = document.getElementById("ask-llm-hint");
  if (!el) return;
  const llm = health?.llm;
  if (!llm) {
    el.textContent = "";
    return;
  }
  const ready = llm.ready ? "就绪" : "未就绪（需 API Key）";
  el.textContent = `当前 AI：${llm.provider} · ${llm.model} · ${ready}`;
}

function renderHits(el, hits) {
  if (!hits?.length) {
    el.innerHTML = `<article class="hit"><div class="hit-badge">∅</div><div><div class="meta">无命中</div></div></article>`;
    return;
  }
  el.innerHTML = hits
    .map((h) => {
      const chips = (h.item_chips || [])
        .slice(0, 6)
        .map(
          (c) =>
            `<button type="button" class="chip item-jump" data-id="${escapeHtml(c.item_id)}">
              <img src="${escapeHtml(c.icon)}" alt="" width="14" height="14" style="image-rendering:pixelated;vertical-align:-2px;margin-right:4px" />
              ${escapeHtml(c.item_id.split(":")[1] || c.item_id)}
            </button>`
        )
        .join("");
      return `
      <article class="hit">
        <div class="hit-badge">${SOURCE_ICON[h.source] || "📄"}</div>
        <div>
          <h3>${escapeHtml(h.title || "")}</h3>
          <div class="meta">${escapeHtml(h.source)} / ${escapeHtml(h.kind)} · ${escapeHtml(h.doc_id)}</div>
          <div class="body">${escapeHtml(h.text || "")}</div>
          <div class="hit-actions">
            <button type="button" class="copy-btn" data-copy="${escapeHtml(h.text || "")}">复制正文</button>
            ${chips}
          </div>
        </div>
      </article>`;
    })
    .join("");
  el.querySelectorAll(".copy-btn").forEach((btn) => {
    btn.onclick = async () => {
      try {
        await navigator.clipboard.writeText(btn.dataset.copy || "");
        btn.textContent = "已复制";
        setTimeout(() => (btn.textContent = "复制正文"), 1000);
      } catch (_) {}
    };
  });
  el.querySelectorAll(".item-jump").forEach((btn) => {
    btn.onclick = () => {
      switchTab("items");
      document.getElementById("item-q").value = btn.dataset.id;
      document.getElementById("btn-items").click();
    };
  });
}

function renderItems(el, items) {
  if (!items?.length) {
    el.innerHTML = `<div class="muted">无命中</div>`;
    return;
  }
  el.innerHTML = items
    .map(
      (it) => `
    <article class="item-card" title="${escapeHtml(it.item_id)}">
      <img src="${escapeHtml(it.icon || `/api/icon?id=${encodeURIComponent(it.item_id)}`)}" alt="" loading="lazy" />
      <strong>${escapeHtml(it.display_name)}</strong>
      <code>${escapeHtml(it.item_id)}</code>
      <button type="button" class="chip ask-item" data-id="${escapeHtml(it.item_id)}" data-name="${escapeHtml(it.display_name)}">问这个</button>
    </article>`
    )
    .join("");
  el.querySelectorAll(".ask-item").forEach((btn) => {
    btn.onclick = () => {
      switchTab("ask");
      document.getElementById("question").value = `${btn.dataset.name}（${btn.dataset.id}）是什么？怎么获得？`;
      document.getElementById("btn-ask").click();
    };
  });
}

async function refreshStats() {
  const el = document.getElementById("stats");
  const built = document.getElementById("built");
  try {
    const h = await fetchJSON("/api/health");
    updateAskLlmHint(h);
    if (!h.db_exists) {
      el.innerHTML = `<span class="pill">知识库未构建</span>`;
      return;
    }
    const s = h.stats;
    const llm = h.llm
      ? `<span class="pill">AI <strong>${escapeHtml(h.llm.provider)}/${escapeHtml(h.llm.model)}</strong></span>`
      : "";
    el.innerHTML = `
      <span class="pill">文档 <strong>${s.total_docs}</strong></span>
      <span class="pill">物品 <strong>${s.items}</strong></span>
      <span class="pill">任务 <strong>${s.by_source?.ftbquests || 0}</strong></span>
      <span class="pill">配方 <strong>${s.by_source?.recipe || 0}</strong></span>
      ${llm}
      ${h.icons_ready ? '<span class="pill">贴图 <strong>已启用</strong></span>' : '<span class="pill">贴图未配置 PACKLORE_PACK_ROOT</span>'}
    `;
    built.textContent = s.meta?.built_at ? `索引 ${s.meta.built_at}` : "";
  } catch (e) {
    el.innerHTML = `<span class="pill">${escapeHtml(e.message || e)}</span>`;
  }
}

async function loadQuests() {
  const el = document.getElementById("quest-groups");
  if (el.dataset.loaded === "1") return;
  el.innerHTML = `<p class="muted">加载任务分组…</p>`;
  try {
    const data = await fetchJSON("/api/quests/overview");
    el.innerHTML = (data.groups || [])
      .map(
        (g) => `
      <button type="button" class="quest-card" data-q="${escapeHtml(g.group)}">
        <div class="ico">${g.icon || "📌"}</div>
        <strong>${escapeHtml(g.group)}</strong>
        <span>${g.count} 个章节 · 点击检索该分组</span>
      </button>`
      )
      .join("");
    el.querySelectorAll(".quest-card").forEach((btn) => {
      btn.onclick = () => {
        switchTab("browse");
        document.getElementById("search-q").value = btn.dataset.q;
        document.getElementById("btn-search").click();
      };
    });
    el.dataset.loaded = "1";
  } catch (e) {
    el.innerHTML = `<p class="muted">${escapeHtml(e.message || e)}</p>`;
  }
}

function bootHome() {
  const chips = document.getElementById("example-chips");
  chips.innerHTML = EXAMPLES.map((x) => `<button type="button" class="chip" data-ex="${x}">${x}</button>`).join("");
  chips.querySelectorAll(".chip").forEach((b) => {
    b.onclick = () => {
      switchTab("browse");
      document.getElementById("search-q").value = b.dataset.ex;
      document.getElementById("btn-search").click();
    };
  });
  const grid = document.getElementById("entry-grid");
  grid.innerHTML = ENTRIES.map(
    (e) => `
    <button type="button" class="entry-card" data-tab="${e.tab}">
      <div class="ico">${e.ico}</div>
      <strong>${e.title}</strong>
      <span>${e.desc}</span>
    </button>`
  ).join("");
  grid.querySelectorAll(".entry-card").forEach((b) => {
    b.onclick = () => switchTab(b.dataset.tab);
  });
}

document.querySelectorAll(".tab").forEach((btn) => {
  btn.addEventListener("click", () => switchTab(btn.dataset.tab));
});

document.getElementById("home-go").onclick = () => {
  const q = document.getElementById("home-q").value.trim();
  if (!q) return;
  switchTab("browse");
  document.getElementById("search-q").value = q;
  document.getElementById("btn-search").click();
};
document.getElementById("home-q").addEventListener("keydown", (e) => {
  if (e.key === "Enter") document.getElementById("home-go").click();
});

document.getElementById("btn-ask").addEventListener("click", async () => {
  const q = document.getElementById("question").value.trim();
  if (!q) return;
  const btn = document.getElementById("btn-ask");
  const answer = document.getElementById("answer");
  btn.disabled = true;
  answer.classList.remove("empty");
  answer.innerHTML = `<p class="muted">检索并生成中…</p>`;
  try {
    const data = await fetchJSON("/api/ask", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question: q, sources: selectedSources(), limit: 8 }),
    });
    const meta =
      data.provider || data.model
        ? `<p class="muted">模型：${escapeHtml(data.provider || "")} / ${escapeHtml(data.model || "")}</p>`
        : "";
    answer.innerHTML = meta + renderMarkdownLite(data.answer || "");
    renderItems(document.getElementById("ask-items"), data.items || []);
    renderHits(document.getElementById("ask-hits"), data.hits || []);
  } catch (e) {
    answer.innerHTML = `<p>${escapeHtml(e.message || e)}</p>`;
  } finally {
    btn.disabled = false;
  }
});

document.querySelectorAll('input[name="llm-provider"]').forEach((r) => {
  r.addEventListener("change", () => {
    if (r.checked) {
      setProviderUi(r.value);
      if (r.value === "ollama") refreshOllamaModels();
    }
  });
});

document.getElementById("btn-refresh-ollama").addEventListener("click", () => refreshOllamaModels());

document.getElementById("btn-save-llm").addEventListener("click", async () => {
  const msg = document.getElementById("llm-save-msg");
  const provider = document.querySelector('input[name="llm-provider"]:checked')?.value || "ollama";
  const body = {
    provider,
    ollama: {
      base_url: document.getElementById("ollama-base").value.trim(),
      model: document.getElementById("ollama-model").value.trim(),
    },
    deepseek: {
      base_url: document.getElementById("deepseek-base").value.trim(),
      model: document.getElementById("deepseek-model").value.trim(),
      api_key: document.getElementById("deepseek-key").value,
    },
  };
  msg.textContent = "保存中…";
  try {
    await fetchJSON("/api/llm/settings", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    msg.textContent = "已保存";
    await refreshStats();
    await loadLlmSettings();
  } catch (e) {
    msg.textContent = e.message || String(e);
  }
});

document.getElementById("question").addEventListener("keydown", (e) => {
  if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) {
    e.preventDefault();
    document.getElementById("btn-ask").click();
  }
});

document.getElementById("btn-search").addEventListener("click", async () => {
  const q = document.getElementById("search-q").value.trim();
  if (!q) return;
  try {
    const data = await fetchJSON(`/api/search?q=${encodeURIComponent(q)}&limit=24`);
    renderHits(document.getElementById("search-hits"), data.hits || []);
  } catch (e) {
    document.getElementById("search-hits").innerHTML = `<p class="muted">${escapeHtml(e.message || e)}</p>`;
  }
});
document.getElementById("search-q").addEventListener("keydown", (e) => {
  if (e.key === "Enter") document.getElementById("btn-search").click();
});

document.getElementById("btn-items").addEventListener("click", async () => {
  const q = document.getElementById("item-q").value.trim();
  if (!q) return;
  try {
    const data = await fetchJSON(`/api/items?q=${encodeURIComponent(q)}&limit=48`);
    renderItems(document.getElementById("item-hits"), data.items || []);
  } catch (e) {
    document.getElementById("item-hits").innerHTML = `<p class="muted">${escapeHtml(e.message || e)}</p>`;
  }
});
document.getElementById("item-q").addEventListener("keydown", (e) => {
  if (e.key === "Enter") document.getElementById("btn-items").click();
});

document.getElementById("btn-crash").addEventListener("click", async () => {
  const text = document.getElementById("crash-text").value.trim();
  if (text.length < 20) return;
  const out = document.getElementById("crash-out");
  const btn = document.getElementById("btn-crash");
  btn.disabled = true;
  out.classList.remove("empty");
  out.innerHTML = `<p class="muted">分析中…</p>`;
  try {
    const data = await fetchJSON("/api/crash/analyze", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text }),
    });
    const a = data.analysis || {};
    out.innerHTML = `
      <h3>崩溃摘要</h3>
      <p><strong>描述</strong>：${escapeHtml(a.description || "（无）")}</p>
      <p><strong>异常</strong>：<code>${escapeHtml(a.exception || "（无）")}</code></p>
      <h3>助手建议</h3>
      ${renderMarkdownLite(data.advice?.answer || "")}
    `;
    renderHits(document.getElementById("crash-hits"), data.related || []);
  } catch (e) {
    out.innerHTML = `<p>${escapeHtml(e.message || e)}</p>`;
  } finally {
    btn.disabled = false;
  }
});

bootHome();
refreshStats();

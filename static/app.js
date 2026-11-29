async function fetchJSON(url, opts) {
  const r = await fetch(url, opts);
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(data.detail || data.message || r.statusText);
  return data;
}

function selectedSources() {
  return [...document.querySelectorAll('input[name="src"]:checked')].map((x) => x.value);
}

function renderHits(el, hits) {
  if (!hits || !hits.length) {
    el.innerHTML = '<div class="hit"><div class="meta">无命中</div></div>';
    return;
  }
  el.innerHTML = hits
    .map(
      (h) => `
    <article class="hit">
      <h3>${escapeHtml(h.title || "")}</h3>
      <div class="meta">${escapeHtml(h.source)} / ${escapeHtml(h.kind)} · ${escapeHtml(h.doc_id)}</div>
      <div class="body">${escapeHtml(h.text || "")}</div>
    </article>`
    )
    .join("");
}

function escapeHtml(s) {
  return String(s)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;");
}

document.querySelectorAll(".tab").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".tab").forEach((b) => b.classList.remove("active"));
    document.querySelectorAll(".panel").forEach((p) => p.classList.remove("active"));
    btn.classList.add("active");
    document.getElementById(`panel-${btn.dataset.tab}`).classList.add("active");
  });
});

async function refreshStats() {
  const el = document.getElementById("stats");
  const built = document.getElementById("built");
  try {
    const h = await fetchJSON("/api/health");
    if (!h.db_exists) {
      el.textContent = "知识库未构建。请先运行 build_index.py";
      return;
    }
    const s = h.stats;
    const parts = Object.entries(s.by_source || {})
      .map(([k, v]) => `${k}:${v}`)
      .join(" · ");
    el.textContent = `文档 ${s.total_docs} · 物品名 ${s.items}\n${parts}`;
    built.textContent = s.meta?.built_at ? `索引时间 ${s.meta.built_at}` : "";
  } catch (e) {
    el.textContent = String(e.message || e);
  }
}

document.getElementById("btn-ask").addEventListener("click", async () => {
  const q = document.getElementById("question").value.trim();
  if (!q) return;
  const btn = document.getElementById("btn-ask");
  const answer = document.getElementById("answer");
  btn.disabled = true;
  answer.classList.remove("empty");
  answer.textContent = "检索并生成中…";
  try {
    const data = await fetchJSON("/api/ask", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question: q, sources: selectedSources(), limit: 8 }),
    });
    answer.textContent = data.answer || "";
    renderHits(document.getElementById("ask-hits"), data.hits || []);
  } catch (e) {
    answer.textContent = "失败：" + (e.message || e);
  } finally {
    btn.disabled = false;
  }
});

document.getElementById("btn-search").addEventListener("click", async () => {
  const q = document.getElementById("search-q").value.trim();
  if (!q) return;
  try {
    const data = await fetchJSON(`/api/search?q=${encodeURIComponent(q)}&limit=20`);
    renderHits(document.getElementById("search-hits"), data.hits || []);
  } catch (e) {
    document.getElementById("search-hits").textContent = String(e.message || e);
  }
});

document.getElementById("btn-items").addEventListener("click", async () => {
  const q = document.getElementById("item-q").value.trim();
  if (!q) return;
  try {
    const data = await fetchJSON(`/api/items?q=${encodeURIComponent(q)}&limit=40`);
    const el = document.getElementById("item-hits");
    if (!data.items?.length) {
      el.innerHTML = '<div class="hit"><div class="meta">无命中</div></div>';
      return;
    }
    el.innerHTML = data.items
      .map(
        (it) => `
      <article class="hit">
        <h3>${escapeHtml(it.display_name)}</h3>
        <div class="meta"><code>${escapeHtml(it.item_id)}</code></div>
      </article>`
      )
      .join("");
  } catch (e) {
    document.getElementById("item-hits").textContent = String(e.message || e);
  }
});

document.getElementById("btn-crash").addEventListener("click", async () => {
  const text = document.getElementById("crash-text").value.trim();
  if (text.length < 20) return;
  const out = document.getElementById("crash-out");
  const btn = document.getElementById("btn-crash");
  btn.disabled = true;
  out.classList.remove("empty");
  out.textContent = "分析中…";
  try {
    const data = await fetchJSON("/api/crash/analyze", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text }),
    });
    out.textContent =
      JSON.stringify(data.analysis, null, 2) +
      "\n\n==== 助手建议 ====\n" +
      (data.advice?.answer || "");
  } catch (e) {
    out.textContent = String(e.message || e);
  } finally {
    btn.disabled = false;
  }
});

refreshStats();

(function () {
  const STORAGE_KEY = "advisor.ui.v1";
  const EXAMPLES = [
    { label: "对比手持终端", text: "HT-A100 和 HT-A200 的续航、防护等级有什么区别？" },
    { label: "冷链推荐", text: "冷链仓储场景有什么产品推荐？预算大概在 5000 以内。" },
    { label: "网关规格", text: "GW-G500 工业网关支持哪些接口和协议？" },
    { label: "解决方案", text: "冷链仓储应用解决方案的关键要点是什么？" },
    { label: "闲聊", text: "你好，你能帮我做什么？" },
  ];

  const INTENT_LABELS = {
    product_query: "产品查询",
    product_compare: "产品对比",
    recommendation: "个性化推荐",
    solution: "方案咨询",
    smalltalk: "闲聊",
    unknown: "未知",
  };

  const state = {
    userId: "demo-user",
    sessionId: null,
    messages: [],
    sessions: [],
    lastMeta: null,
    sending: false,
  };

  const el = {
    app: $("#app"),
    sidebar: $("#sidebar"),
    insight: $("#insight"),
    sidebarBackdrop: $("#sidebar-backdrop"),
    insightBackdrop: $("#insight-backdrop"),
    userId: $("#user-id"),
    sessionList: $("#session-list"),
    sessionEmpty: $("#session-empty"),
    sessionLabel: $("#session-label"),
    headerMeta: $("#header-meta"),
    messages: $("#messages"),
    scrollBottom: $("#btn-scroll-bottom"),
    composer: $("#composer"),
    input: $("#message-input"),
    send: $("#btn-send"),
    chips: $("#example-chips"),
    healthStatus: $("#health-status"),
    healthList: $("#health-list"),
    intentView: $("#intent-view"),
    citationsView: $("#citations-view"),
    productsView: $("#products-view"),
    metaSession: $("#meta-session"),
    metaTrace: $("#meta-trace"),
    metaLatency: $("#meta-latency"),
    modalProducts: $("#modal-products"),
    modalUpload: $("#modal-upload"),
    productKeyword: $("#product-keyword"),
    productResults: $("#product-results"),
    dropzone: $("#dropzone"),
    fileInput: $("#file-input"),
    uploadResult: $("#upload-result"),
    toasts: $("#toasts"),
  };

  function $(sel, root = document) {
    return root.querySelector(sel);
  }

  function uuid() {
    if (crypto.randomUUID) return crypto.randomUUID().replace(/-/g, "").slice(0, 24);
    return `r${Date.now().toString(16)}${Math.random().toString(16).slice(2, 10)}`;
  }

  function escapeHtml(str) {
    return String(str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  /** Minimal safe markdown: escape first, then allow **bold**, `code`, lists, paragraphs. */
  function renderMarkdown(text) {
    let s = escapeHtml(text || "");
    s = s.replace(/`([^`]+)`/g, "<code>$1</code>");
    s = s.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
    s = s.replace(/(^|\n)[*-] (.+)/g, "$1• $2");
    const blocks = s.split(/\n{2,}/).map((block) => {
      const lines = block.split("\n").join("<br>");
      return `<p>${lines}</p>`;
    });
    return blocks.join("");
  }

  function loadStore() {
    try {
      const raw = localStorage.getItem(STORAGE_KEY);
      if (!raw) return;
      const data = JSON.parse(raw);
      if (data.userId) state.userId = data.userId;
      if (Array.isArray(data.sessions)) state.sessions = data.sessions.slice(0, 20);
      if (data.sessionId) state.sessionId = data.sessionId;
    } catch {
      /* ignore */
    }
  }

  function saveStore() {
    localStorage.setItem(
      STORAGE_KEY,
      JSON.stringify({
        userId: state.userId,
        sessionId: state.sessionId,
        sessions: state.sessions.slice(0, 20),
      })
    );
  }

  function toast(message, type = "info") {
    const node = document.createElement("div");
    node.className = `toast ${type}`;
    node.textContent = message;
    el.toasts.appendChild(node);
    setTimeout(() => {
      node.style.opacity = "0";
      node.style.transition = "opacity .25s";
      setTimeout(() => node.remove(), 250);
    }, 3200);
  }

  function shortId(id) {
    if (!id) return "—";
    return id.length > 14 ? `${id.slice(0, 8)}…${id.slice(-4)}` : id;
  }

  function upsertSession(sessionId, preview) {
    if (!sessionId) return;
    const existing = state.sessions.find((s) => s.id === sessionId);
    if (existing) {
      existing.preview = preview || existing.preview;
      existing.updatedAt = Date.now();
    } else {
      state.sessions.unshift({
        id: sessionId,
        preview: preview || "新会话",
        updatedAt: Date.now(),
      });
    }
    state.sessions.sort((a, b) => b.updatedAt - a.updatedAt);
    state.sessions = state.sessions.slice(0, 20);
    saveStore();
    renderSessions();
  }

  function renderSessions() {
    el.sessionList.innerHTML = "";
    el.sessionEmpty.hidden = state.sessions.length > 0;
    for (const s of state.sessions) {
      const li = document.createElement("li");
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = `session-item${s.id === state.sessionId ? " active" : ""}`;
      btn.innerHTML = `<span class="sid">${escapeHtml(shortId(s.id))}</span><span class="preview">${escapeHtml(
        s.preview || ""
      )}</span>`;
      btn.addEventListener("click", () => switchSession(s.id));
      li.appendChild(btn);
      el.sessionList.appendChild(li);
    }
  }

  function updateSessionLabel() {
    if (!state.sessionId) {
      el.sessionLabel.textContent = "新会话 · 等待首条消息";
      el.headerMeta.textContent = "";
      return;
    }
    el.sessionLabel.textContent = `会话 ${shortId(state.sessionId)}`;
    el.headerMeta.textContent = state.userId;
  }

  function renderWelcome() {
    el.messages.innerHTML = `
      <div class="welcome">
        <div class="welcome-badge"><span class="logo-dot"></span>LangGraph · RAG · Agent</div>
        <h3>智能产品咨询推荐</h3>
        <p>混合检索与可溯源引用加持的产品顾问，支持参数对比、场景化推荐与方案咨询。</p>
        <div class="welcome-cards">
          <div class="welcome-card">
            <span class="wc-icon">⚡</span>
            <span class="wc-title">意图识别</span>
            <span class="wc-desc">查询 · 对比 · 推荐 · 方案</span>
          </div>
          <div class="welcome-card">
            <span class="wc-icon">◎</span>
            <span class="wc-title">混合检索</span>
            <span class="wc-desc">向量 + 关键词，引用可溯源</span>
          </div>
          <div class="welcome-card">
            <span class="wc-icon">▣</span>
            <span class="wc-title">多轮记忆</span>
            <span class="wc-desc">自动关联会话上下文</span>
          </div>
        </div>
        <div class="welcome-tip">↓ 点击下方示例快速开始，或直接输入你的问题</div>
      </div>`;
  }

  function isNearBottom(threshold = 120) {
    const m = el.messages;
    return m.scrollHeight - m.scrollTop - m.clientHeight < threshold;
  }

  function updateScrollBottomBtn() {
    const m = el.messages;
    const hasContent = m.children.length > 0;
    const show = hasContent && m.scrollHeight > m.clientHeight + 4 && !isNearBottom();
    el.scrollBottom.classList.toggle("show", show);
  }

  function scrollMessagesToBottom(smooth = true) {
    el.messages.scrollTo({ top: el.messages.scrollHeight, behavior: smooth ? "smooth" : "auto" });
    requestAnimationFrame(updateScrollBottomBtn);
  }

  function renderMessages(opts = {}) {
    const { forceScroll = false } = opts;
    if (!state.messages.length) {
      renderWelcome();
      updateScrollBottomBtn();
      return;
    }
    const wasNearBottom = isNearBottom();
    const prevTop = el.messages.scrollTop;
    el.messages.innerHTML = "";
    for (const m of state.messages) {
      el.messages.appendChild(buildMessageNode(m));
    }
    if (forceScroll) {
      scrollMessagesToBottom(true);
    } else if (wasNearBottom) {
      scrollMessagesToBottom(false);
    } else {
      el.messages.scrollTop = prevTop;
    }
    updateScrollBottomBtn();
  }

  function buildMessageNode(m) {
    const wrap = document.createElement("div");
    wrap.className = `msg ${m.role}`;
    const roleLabel =
      m.role === "user" ? "你" : m.role === "error" ? "错误" : m.role === "system" ? "系统" : "顾问";
    const avatar = document.createElement("div");
    avatar.className = "msg-avatar";
    avatar.textContent = m.role === "user" ? "你" : m.role === "error" ? "!" : "AI";
    wrap.appendChild(avatar);
    const bubble = document.createElement("div");
    bubble.className = "msg-bubble";
    bubble.innerHTML = `<div class="msg-role">${roleLabel}</div><div class="msg-content">${
      m.role === "assistant" ? renderMarkdown(m.content) : escapeHtml(m.content).replace(/\n/g, "<br>")
    }</div>`;
    if (m.meta) {
      const meta = document.createElement("div");
      meta.className = "msg-meta";
      if (m.meta.intent) {
        meta.innerHTML += `<span class="tag intent">${escapeHtml(
          INTENT_LABELS[m.meta.intent] || m.meta.intent
        )}</span>`;
      }
      if (m.meta.latency_ms != null) {
        meta.innerHTML += `<span class="tag latency">${m.meta.latency_ms} ms</span>`;
      }
      if (m.meta.citations?.length) {
        meta.innerHTML += `<span class="tag">${m.meta.citations.length} 条引用</span>`;
      }
      bubble.appendChild(meta);
    }
    wrap.appendChild(bubble);
    return wrap;
  }

  function setSending(flag) {
    state.sending = flag;
    el.send.disabled = flag || !el.input.value.trim();
    el.input.disabled = flag;
  }

  function showTyping() {
    const wrap = document.createElement("div");
    wrap.className = "msg assistant";
    wrap.id = "typing-indicator";
    wrap.innerHTML = `<div class="msg-bubble"><div class="msg-role">顾问</div><div class="typing"><span></span><span></span><span></span></div></div>`;
    el.messages.appendChild(wrap);
    scrollMessagesToBottom(false);
  }

  function hideTyping() {
    $("#typing-indicator")?.remove();
  }

  function renderInsight(meta) {
    state.lastMeta = meta;
    if (!meta) {
      el.intentView.innerHTML = `<div class="empty-soft">发送消息后显示意图识别结果</div>`;
      el.citationsView.innerHTML = `<div class="empty-soft">暂无引用</div>`;
      el.productsView.innerHTML = `<div class="empty-soft">暂无推荐</div>`;
      el.metaSession.textContent = state.sessionId || "—";
      el.metaTrace.textContent = "—";
      el.metaLatency.textContent = "—";
      return;
    }

    const intent = meta.intent || {};
    const conf = Math.round((intent.confidence ?? 0) * 100);
    const slots = intent.slots && Object.keys(intent.slots).length
      ? `<pre style="margin:8px 0 0;white-space:pre-wrap;font-size:11px;color:var(--text-dim)">${escapeHtml(
          JSON.stringify(intent.slots, null, 2)
        )}</pre>`
      : "";
    el.intentView.innerHTML = `
      <div class="intent-badge">${escapeHtml(INTENT_LABELS[intent.intent] || intent.intent || "unknown")}</div>
      <div class="confidence">
        <div class="hint">置信度 ${conf}%</div>
        <div class="confidence-bar"><i style="width:${conf}%"></i></div>
      </div>
      ${slots}`;

    const citations = meta.citations || [];
    if (!citations.length) {
      el.citationsView.innerHTML = `<div class="empty-soft">本次无引用</div>`;
    } else {
      el.citationsView.innerHTML = `<div class="citation-list">${citations
        .map(
          (c) => `
        <div class="citation-item">
          <div class="src">${escapeHtml(c.title || c.source || "未命名来源")}</div>
          <div class="meta">${escapeHtml(c.source || "")}${
            c.page != null ? ` · p.${c.page}` : ""
          }${c.score != null ? ` · score ${Number(c.score).toFixed(3)}` : ""}</div>
        </div>`
        )
        .join("")}</div>`;
    }

    const products = meta.recommended_products || [];
    if (!products.length) {
      el.productsView.innerHTML = `<div class="empty-soft">本次无推荐产品</div>`;
    } else {
      el.productsView.innerHTML = `<div class="product-cards">${products
        .map((p) => productCardHtml(p))
        .join("")}</div>`;
    }

    el.metaSession.textContent = meta.session_id || state.sessionId || "—";
    el.metaTrace.textContent = meta.trace_id || "—";
    el.metaLatency.textContent = meta.latency_ms != null ? `${meta.latency_ms} ms` : "—";
  }

  function productCardHtml(p) {
    const tags = []
      .concat(p.tags || [])
      .concat(p.scenarios || [])
      .slice(0, 6);
    const price =
      p.price != null && p.price !== ""
        ? `¥ ${Number(p.price).toLocaleString("zh-CN", { maximumFractionDigits: 2 })}`
        : "";
    const match =
      p.match_score != null ? `<span class="tag">匹配 ${Number(p.match_score).toFixed(2)}</span>` : "";
    return `
      <div class="product-card">
        <div class="sku">${escapeHtml(p.sku || "")}</div>
        <div class="name">${escapeHtml(p.name || "未命名产品")}</div>
        <div class="meta">${escapeHtml([p.brand, p.model, p.category].filter(Boolean).join(" · "))}</div>
        ${price ? `<div class="price">${price}</div>` : ""}
        ${p.description ? `<div class="hint" style="margin-top:6px">${escapeHtml(String(p.description).slice(0, 120))}</div>` : ""}
        <div class="tags">${match}${tags.map((t) => `<span class="tag">${escapeHtml(t)}</span>`).join("")}</div>
      </div>`;
  }

  async function refreshHealth() {
    try {
      const data = await AdvisorAPI.health();
      const status = data.status || "unknown";
      el.healthStatus.textContent = status;
      el.healthStatus.className = `pill ${status === "ok" ? "ok" : status === "degraded" ? "degraded" : "down"}`;
      const components = data.components || {};
      el.healthList.querySelectorAll("li").forEach((li) => {
        const key = li.dataset.key;
        const value = components[key] || "down";
        li.className = value;
        li.title = `${key}: ${value}`;
      });
    } catch (err) {
      el.healthStatus.textContent = "offline";
      el.healthStatus.className = "pill down";
      el.healthList.querySelectorAll("li").forEach((li) => {
        li.className = "down";
      });
    }
  }

  async function sendMessage(text) {
    const message = (text ?? el.input.value).trim();
    if (!message || state.sending) return;

    state.userId = (el.userId.value || "demo-user").trim().slice(0, 64) || "demo-user";
    el.userId.value = state.userId;
    saveStore();

    if (!state.messages.length) {
      el.messages.innerHTML = "";
    }

    state.messages.push({ role: "user", content: message });
    renderMessages({ forceScroll: true });
    el.input.value = "";
    autoResize();
    setSending(true);
    showTyping();

    try {
      const res = await AdvisorAPI.chat({
        user_id: state.userId,
        session_id: state.sessionId || undefined,
        message,
        request_id: uuid(),
      });

      state.sessionId = res.session_id;
      upsertSession(res.session_id, message);
      updateSessionLabel();

      const meta = {
        intent: res.intent,
        citations: res.citations || [],
        recommended_products: res.recommended_products || [],
        session_id: res.session_id,
        trace_id: res.trace_id,
        latency_ms: res.latency_ms,
      };

      state.messages.push({
        role: "assistant",
        content: res.answer || "(空响应)",
        meta: {
          intent: res.intent?.intent,
          latency_ms: res.latency_ms,
          citations: res.citations,
        },
      });
      hideTyping();
      renderMessages();
      renderInsight(meta);
    } catch (err) {
      hideTyping();
      const content = err?.message || "请求失败";
      state.messages.push({ role: "error", content });
      renderMessages();
      toast(content, "error");
    } finally {
      setSending(false);
      el.input.focus();
    }
  }

  async function switchSession(sessionId) {
    if (state.sending) return;
    state.sessionId = sessionId;
    saveStore();
    updateSessionLabel();
    renderSessions();
    closeSidebar();

    try {
      const data = await AdvisorAPI.history(sessionId, state.userId, 50);
      state.messages = (data.messages || []).map((m) => ({
        role: m.role === "assistant" ? "assistant" : "user",
        content: m.content,
        meta: m.citations?.length ? { citations: m.citations } : null,
      }));
      renderMessages({ forceScroll: true });
      const lastAssistant = [...(data.messages || [])].reverse().find((m) => m.role === "assistant");
      if (lastAssistant?.citations?.length) {
        renderInsight({
          intent: { intent: "unknown", confidence: 0, slots: {} },
          citations: lastAssistant.citations,
          recommended_products: [],
          session_id: sessionId,
          trace_id: null,
          latency_ms: null,
        });
      } else {
        renderInsight({
          intent: { intent: "unknown", confidence: 0, slots: {} },
          citations: [],
          recommended_products: [],
          session_id: sessionId,
          trace_id: null,
          latency_ms: null,
        });
      }
    } catch (err) {
      toast(err.message || "加载历史失败", "error");
      state.messages = [];
      renderMessages();
    }
  }

  function newSession() {
    if (state.sending) return;
    state.sessionId = null;
    state.messages = [];
    saveStore();
    updateSessionLabel();
    renderSessions();
    renderMessages();
    renderInsight(null);
    el.input.focus();
    closeSidebar();
    toast("已开始新会话", "success");
  }

  function autoResize() {
    const ta = el.input;
    ta.style.height = "auto";
    ta.style.height = `${Math.min(ta.scrollHeight, 160)}px`;
    el.send.disabled = state.sending || !ta.value.trim();
  }

  function openSidebar() {
    el.sidebar.classList.add("open");
    el.sidebarBackdrop.hidden = false;
  }

  function closeSidebar() {
    el.sidebar.classList.remove("open");
    el.sidebarBackdrop.hidden = true;
  }

  function openInsight() {
    el.insight.classList.add("open");
    el.insightBackdrop.hidden = false;
  }

  function closeInsight() {
    el.insight.classList.remove("open");
    el.insightBackdrop.hidden = true;
  }

  async function searchProducts() {
    const keyword = el.productKeyword.value.trim();
    el.productResults.innerHTML = `<div class="empty-soft">加载中…</div>`;
    try {
      const data = await AdvisorAPI.products({ keyword, limit: 50 });
      const items = data.items || [];
      if (!items.length) {
        el.productResults.innerHTML = `<div class="empty-soft">没有匹配的产品</div>`;
        return;
      }
      el.productResults.innerHTML = items.map((p) => productCardHtml(p)).join("");
    } catch (err) {
      el.productResults.innerHTML = `<div class="empty-soft">${escapeHtml(err.message)}</div>`;
    }
  }

  async function handleUpload(file) {
    if (!file) return;
    if (file.size > 30 * 1024 * 1024) {
      toast("文件不能超过 30MB", "error");
      return;
    }
    el.uploadResult.hidden = false;
    el.uploadResult.textContent = "上传并索引中…";
    try {
      const res = await AdvisorAPI.ingest(file);
      el.uploadResult.textContent = `✓ ${res.filename}\nchunks: ${res.chunks}\nsha: ${res.sha256}`;
      toast(`已索引 ${res.chunks} 个分块`, "success");
    } catch (err) {
      el.uploadResult.textContent = `✗ ${err.message}`;
      toast(err.message, "error");
    }
  }

  function bindEvents() {
    el.composer.addEventListener("submit", (e) => {
      e.preventDefault();
      sendMessage();
    });

    el.input.addEventListener("input", autoResize);
    el.input.addEventListener("keydown", (e) => {
      if (e.key === "Enter" && !e.shiftKey) {
        e.preventDefault();
        sendMessage();
      }
    });

    el.userId.addEventListener("change", () => {
      state.userId = el.userId.value.trim().slice(0, 64) || "demo-user";
      el.userId.value = state.userId;
      saveStore();
    });

    $("#btn-new-session").addEventListener("click", newSession);
    $("#btn-refresh-health").addEventListener("click", () => {
      refreshHealth();
      toast("已刷新健康状态");
    });

    $("#btn-open-sidebar")?.addEventListener("click", openSidebar);
    $("#btn-open-insight")?.addEventListener("click", openInsight);
    $("#btn-close-insight")?.addEventListener("click", closeInsight);
    el.sidebarBackdrop.addEventListener("click", closeSidebar);
    el.insightBackdrop.addEventListener("click", closeInsight);

    el.messages.addEventListener("scroll", updateScrollBottomBtn, { passive: true });
    el.scrollBottom.addEventListener("click", () => scrollMessagesToBottom(true));

    $("#btn-open-products").addEventListener("click", () => {
      el.modalProducts.showModal();
      searchProducts();
      closeSidebar();
    });

    $("#btn-search-products").addEventListener("click", searchProducts);
    el.productKeyword.addEventListener("keydown", (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        searchProducts();
      }
    });

    $("#btn-open-upload").addEventListener("click", () => {
      el.uploadResult.hidden = true;
      el.modalUpload.showModal();
      closeSidebar();
    });

    el.dropzone.addEventListener("click", () => el.fileInput.click());
    el.fileInput.addEventListener("change", () => handleUpload(el.fileInput.files?.[0]));

    ["dragenter", "dragover"].forEach((evt) => {
      el.dropzone.addEventListener(evt, (e) => {
        e.preventDefault();
        el.dropzone.classList.add("dragover");
      });
    });
    ["dragleave", "drop"].forEach((evt) => {
      el.dropzone.addEventListener(evt, (e) => {
        e.preventDefault();
        el.dropzone.classList.remove("dragover");
      });
    });
    el.dropzone.addEventListener("drop", (e) => {
      const file = e.dataTransfer?.files?.[0];
      handleUpload(file);
    });

    EXAMPLES.forEach((ex) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "chip";
      btn.textContent = ex.label;
      btn.title = ex.text;
      btn.addEventListener("click", () => {
        el.input.value = ex.text;
        autoResize();
        el.input.focus();
      });
      el.chips.appendChild(btn);
    });
  }

  async function init() {
    loadStore();
    el.userId.value = state.userId;
    bindEvents();
    renderSessions();
    updateSessionLabel();
    renderInsight(null);
    autoResize();

    if (state.sessionId && state.sessions.some((s) => s.id === state.sessionId)) {
      await switchSession(state.sessionId);
    } else {
      renderMessages();
    }

    await refreshHealth();
    setInterval(refreshHealth, 30000);
    el.input.focus();
  }

  init();
})();

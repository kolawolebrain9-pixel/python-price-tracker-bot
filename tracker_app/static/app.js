(() => {
  const state = {
    products: [],
    filter: "all",
    editingId: null,
    deletingId: null,
  };

  const els = {
    kpiTotalProducts: document.getElementById("kpi-total-products"),
    kpiTargetMet: document.getElementById("kpi-target-met"),
    kpiAvgDelta: document.getElementById("kpi-avg-delta"),
    kpiTotalAlerts: document.getElementById("kpi-total-alerts"),
    checkAllBtn: document.getElementById("check-all-btn"),
    themeToggle: document.getElementById("theme-toggle"),
    iconMoon: document.getElementById("icon-moon"),
    iconSun: document.getElementById("icon-sun"),
    tabWatchlist: document.getElementById("tab-watchlist"),
    tabAlerts: document.getElementById("tab-alerts"),
    tabChannels: document.getElementById("tab-channels"),
    errorBanner: document.getElementById("error-banner"),
    errorBannerText: document.getElementById("error-banner-text"),
    addForm: document.getElementById("add-product-form"),
    prodUrl: document.getElementById("prod-url"),
    prodTarget: document.getElementById("prod-target"),
    prodDrop: document.getElementById("prod-drop"),
    prodInterval: document.getElementById("prod-interval"),
    prodSelector: document.getElementById("prod-selector"),
    prodTitle: document.getElementById("prod-title"),
    trackSubmitBtn: document.getElementById("track-submit-btn"),
    trackDemoBtn: document.getElementById("track-demo-btn"),
    watchlistCountLabel: document.getElementById("watchlist-count-label"),
    productsList: document.getElementById("products-list"),
    productsEmpty: document.getElementById("products-empty"),
    alertsList: document.getElementById("alerts-list"),
    alertsEmpty: document.getElementById("alerts-empty"),
    channelsGrid: document.getElementById("channels-grid"),
    testAlertBtn: document.getElementById("test-alert-btn"),
    historyModal: document.getElementById("history-modal"),
    historyModalTitle: document.getElementById("history-modal-title"),
    historyModalSub: document.getElementById("history-modal-sub"),
    closeHistoryBtn: document.getElementById("close-history-btn"),
    hCurrent: document.getElementById("h-current"),
    hLow: document.getElementById("h-low"),
    hHigh: document.getElementById("h-high"),
    hTarget: document.getElementById("h-target"),
    historyChartBox: document.getElementById("history-chart-box"),
    historyLogList: document.getElementById("history-log-list"),
    editModal: document.getElementById("edit-modal"),
    closeEditBtn: document.getElementById("close-edit-btn"),
    cancelEditBtn: document.getElementById("cancel-edit-btn"),
    editForm: document.getElementById("edit-product-form"),
    editTarget: document.getElementById("edit-target"),
    editDrop: document.getElementById("edit-drop"),
    editInterval: document.getElementById("edit-interval"),
    editSelector: document.getElementById("edit-selector"),
    deleteModal: document.getElementById("delete-modal"),
    deleteModalCopy: document.getElementById("delete-modal-copy"),
    cancelDeleteBtn: document.getElementById("cancel-delete-btn"),
    confirmDeleteBtn: document.getElementById("confirm-delete-btn"),
    toastContainer: document.getElementById("toast-container"),
  };

  function showToast(msg) {
    const t = document.createElement("div");
    t.className = "toast";
    t.textContent = msg;
    els.toastContainer.appendChild(t);
    window.setTimeout(() => t.remove(), 2600);
  }

  function showError(msg) {
    els.errorBannerText.textContent = msg;
    els.errorBanner.hidden = false;
  }

  function clearError() {
    els.errorBanner.hidden = true;
    els.errorBannerText.textContent = "";
  }

  function applyTheme(theme) {
    document.documentElement.setAttribute("data-theme", theme);
    localStorage.setItem("pricehawk-theme", theme);
    const dark = theme === "dark";
    els.iconMoon.hidden = dark;
    els.iconSun.hidden = !dark;
  }
  applyTheme(localStorage.getItem("pricehawk-theme") || "light");

  els.themeToggle.addEventListener("click", () => {
    const curr = document.documentElement.getAttribute("data-theme") || "light";
    applyTheme(curr === "light" ? "dark" : "light");
  });

  async function apiFetch(url, options = {}) {
    const res = await fetch(url, {
      headers: { "Content-Type": "application/json", ...(options.headers || {}) },
      ...options,
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      throw new Error(data.detail || data.error || `Request failed (${res.status})`);
    }
    return data;
  }

  function formatMoney(currency, val) {
    if (val === null || val === undefined) return "—";
    const num = Number(val);
    const sym = { USD: "$", EUR: "€", GBP: "£", NGN: "₦", JPY: "¥", INR: "₹" }[currency] || `${currency} `;
    return `${sym}${num.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
  }

  // Tabs
  document.querySelectorAll(".tab-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".tab-btn").forEach((b) => {
        b.classList.remove("is-active");
        b.setAttribute("aria-selected", "false");
      });
      btn.classList.add("is-active");
      btn.setAttribute("aria-selected", "true");
      const tab = btn.dataset.tab;
      els.tabWatchlist.hidden = tab !== "watchlist";
      els.tabAlerts.hidden = tab !== "alerts";
      els.tabChannels.hidden = tab !== "channels";
      if (tab === "alerts") loadAlerts();
      if (tab === "channels") loadChannels();
    });
  });

  // Refresh Products & KPIs
  async function loadWatchlist() {
    const data = await apiFetch("/api/products");
    state.products = data.products || [];
    const stats = data.stats || {};
    els.kpiTotalProducts.textContent = String(stats.total_products ?? 0);
    els.kpiTargetMet.textContent = String(stats.target_met_count ?? 0);
    const avgD = Number(stats.avg_delta_percent ?? 0);
    els.kpiAvgDelta.textContent = `${avgD > 0 ? "+" : ""}${avgD.toFixed(1)}%`;
    els.kpiAvgDelta.className = `kpi-value ${avgD < 0 ? "accent-emerald" : avgD > 0 ? "accent-crimson" : ""}`;
    els.kpiTotalAlerts.textContent = String(stats.total_alerts ?? 0);
    renderWatchlist();
  }

  function renderSparklineSvg(prices) {
    if (!prices || prices.length < 2) {
      return `<svg width="96" height="28" viewBox="0 0 96 28"><line x1="4" y1="14" x2="92" y2="14" stroke="currentColor" stroke-opacity="0.2" stroke-width="1.5" stroke-dasharray="3 3"/></svg>`;
    }
    const min = Math.min(...prices);
    const max = Math.max(...prices);
    const span = max - min || 1;
    const pts = prices
      .map((val, idx) => {
        const x = 4 + (idx / (prices.length - 1)) * 88;
        const y = 24 - ((val - min) / span) * 20;
        return `${x.toFixed(1)},${y.toFixed(1)}`;
      })
      .join(" ");
    const stroke = prices[prices.length - 1] <= prices[0] ? "#047857" : "#DC2626";
    return `<svg width="96" height="28" viewBox="0 0 96 28" aria-hidden="true"><polyline fill="none" stroke="${stroke}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" points="${pts}"/></svg>`;
  }

  function filteredProducts() {
    return state.products.filter((p) => {
      if (state.filter === "target_met") return Boolean(p.target_met);
      if (state.filter === "dropped") return p.delta_percent !== null && p.delta_percent < 0;
      if (state.filter === "paused") return !p.active;
      return true;
    });
  }

  function demoSlugFromUrl(url) {
    const m = String(url || "").match(/\/demo\/product\/([A-Za-z0-9_-]+)/);
    return m ? m[1] : null;
  }

  function escapeHtml(text) {
    return String(text)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function renderWatchlist() {
    const items = filteredProducts();
    els.watchlistCountLabel.textContent = `${items.length} ${items.length === 1 ? "product" : "products"} shown`;
    els.productsList.innerHTML = "";
    els.productsEmpty.hidden = items.length > 0;

    items.forEach((p) => {
      const card = document.createElement("article");
      card.className = "product-card";
      const d = p.delta_percent;
      let deltaClass = "delta-flat";
      let deltaLabel = "0.0%";
      if (d !== null && d < 0) {
        deltaClass = "delta-drop";
        deltaLabel = `${d.toFixed(1)}%`;
      } else if (d !== null && d > 0) {
        deltaClass = "delta-up";
        deltaLabel = `+${d.toFixed(1)}%`;
      }

      const demoSlug = demoSlugFromUrl(p.url);
      card.innerHTML = `
        <div class="prod-main">
          <div class="prod-top">
            <span class="prod-title">${escapeHtml(p.title)}</span>
            ${p.target_met ? '<span class="status-badge badge-target">Target Hit</span>' : ""}
            ${!p.active ? '<span class="status-badge badge-paused">Paused</span>' : ""}
            ${p.strategy ? `<span class="status-badge badge-strategy">${escapeHtml(p.strategy)}</span>` : ""}
          </div>
          <a class="prod-url" href="${escapeHtml(p.url)}" target="_blank" rel="noopener">${escapeHtml(p.url)}</a>
          <div class="prod-metrics">
            <span class="price-now">${formatMoney(p.currency, p.current_price)}</span>
            <span class="delta-badge ${deltaClass}">${deltaLabel}</span>
            <span class="meta-pill">Low: ${formatMoney(p.currency, p.lowest_price)}</span>
            <span class="meta-pill">High: ${formatMoney(p.currency, p.highest_price)}</span>
            ${p.target_price ? `<span class="meta-pill">Target: ${formatMoney(p.currency, p.target_price)}</span>` : ""}
          </div>
        </div>
        <div class="prod-right">
          <div class="sparkline-wrap">${renderSparklineSvg(p.sparkline || [])}</div>
          <div class="prod-actions">
            ${demoSlug ? `<button class="secondary-btn" type="button" data-action="simulate-drop" data-slug="${demoSlug}">Simulate Drop</button>` : ""}
            <button class="secondary-btn" type="button" data-action="check">Check Now</button>
            <button class="ghost-btn" type="button" data-action="history">History</button>
            <button class="ghost-btn" type="button" data-action="edit">Edit</button>
            <button class="ghost-btn" type="button" data-action="toggle">${p.active ? "Pause" : "Resume"}</button>
            <button class="ghost-btn" type="button" data-action="delete">Delete</button>
          </div>
        </div>
      `;

      const simBtn = card.querySelector('[data-action="simulate-drop"]');
      if (simBtn) {
        simBtn.addEventListener("click", async () => {
          await apiFetch(`/api/demo/drop/${encodeURIComponent(demoSlug)}`, { method: "POST" });
          const res = await apiFetch(`/api/products/${p.id}/check`, { method: "POST" });
          showToast(res.alert_sent ? `Price dropped — alert triggered for ${p.title}` : "Simulated 15% drop & checked.");
          await loadWatchlist();
        });
      }

      card.querySelector('[data-action="check"]').addEventListener("click", async () => {
        const res = await apiFetch(`/api/products/${p.id}/check`, { method: "POST" });
        if (res.error) {
          showError(res.error);
        } else {
          showToast(res.alert_sent ? `Alert triggered for ${p.title}` : `Checked ${p.title}`);
        }
        await loadWatchlist();
      });

      card.querySelector('[data-action="history"]').addEventListener("click", () => openHistoryModal(p.id));
      card.querySelector('[data-action="edit"]').addEventListener("click", () => openEditModal(p));
      card.querySelector('[data-action="toggle"]').addEventListener("click", async () => {
        await apiFetch(`/api/products/${p.id}`, {
          method: "PATCH",
          body: JSON.stringify({ active: !p.active }),
        });
        await loadWatchlist();
      });
      card.querySelector('[data-action="delete"]').addEventListener("click", () => {
        state.deletingId = p.id;
        els.deleteModalCopy.textContent = `Stop tracking "${p.title}" and remove its price history?`;
        els.deleteModal.hidden = false;
      });

      els.productsList.appendChild(card);
    });
  }

  // Filters
  document.querySelectorAll(".filter-pill").forEach((pill) => {
    pill.addEventListener("click", () => {
      document.querySelectorAll(".filter-pill").forEach((p) => p.classList.remove("is-active"));
      pill.classList.add("is-active");
      state.filter = pill.dataset.filter || "all";
      renderWatchlist();
    });
  });

  // Add Product
  els.addForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    clearError();
    const payload = {
      url: els.prodUrl.value.trim(),
      target_price: els.prodTarget.value ? Number(els.prodTarget.value) : null,
      drop_percent: Number(els.prodDrop.value || 5),
      check_interval_minutes: Number(els.prodInterval.value || 30),
      custom_selector: els.prodSelector.value.trim(),
      title_override: els.prodTitle.value.trim(),
    };
    if (!payload.url) {
      showError("Product URL is required.");
      return;
    }
    els.trackSubmitBtn.disabled = true;
    try {
      const created = await apiFetch("/api/products", {
        method: "POST",
        body: JSON.stringify(payload),
      });
      els.addForm.reset();
      els.prodDrop.value = "5";
      els.prodInterval.value = "30";
      showToast(`Tracking ${created.title}`);
      await loadWatchlist();
    } catch (err) {
      showError(err.message);
    } finally {
      els.trackSubmitBtn.disabled = false;
    }
  });

  els.trackDemoBtn.addEventListener("click", async () => {
    clearError();
    const demoUrl = `${window.location.origin}/demo/product/sony-xm5`;
    try {
      const created = await apiFetch("/api/products", {
        method: "POST",
        body: JSON.stringify({
          url: demoUrl,
          target_price: 310.0,
          drop_percent: 5.0,
          check_interval_minutes: 15,
        }),
      });
      showToast(`Tracking demo item: ${created.title}`);
      await loadWatchlist();
    } catch (err) {
      showError(err.message);
    }
  });

  els.checkAllBtn.addEventListener("click", async () => {
    clearError();
    els.checkAllBtn.disabled = true;
    try {
      const res = await apiFetch("/api/check-all", { method: "POST" });
      showToast(`Checked ${res.checked} product(s).`);
      await loadWatchlist();
    } catch (err) {
      showError(err.message);
    } finally {
      els.checkAllBtn.disabled = false;
    }
  });

  // History Modal
  function buildHistorySvg(points, targetPrice, currency) {
    if (!points || points.length === 0) {
      return '<p class="muted-small">No historical checkpoints recorded yet.</p>';
    }
    const w = 660;
    const h = 180;
    const padX = 22;
    const padY = 20;
    const vals = points.map((p) => p.price);
    if (targetPrice) vals.push(targetPrice);
    const min = Math.min(...vals) * 0.97;
    const max = Math.max(...vals) * 1.03;
    const span = max - min || 1;
    const plotW = w - padX * 2;
    const plotH = h - padY * 2;

    const coords = points.map((pt, idx) => {
      const x = points.length === 1 ? padX + plotW / 2 : padX + (idx / (points.length - 1)) * plotW;
      const y = padY + plotH - ((pt.price - min) / span) * plotH;
      return { x, y, pt };
    });

    const linePts = coords.map((c) => `${c.x.toFixed(1)},${c.y.toFixed(1)}`).join(" ");
    let targetLine = "";
    if (targetPrice) {
      const ty = padY + plotH - ((targetPrice - min) / span) * plotH;
      targetLine = `<line x1="${padX}" y1="${ty.toFixed(1)}" x2="${padX + plotW}" y2="${ty.toFixed(1)}" stroke="#B45309" stroke-dasharray="5 4" stroke-width="1.5" />`;
    }
    const dots = coords
      .map(
        (c) =>
          `<circle cx="${c.x.toFixed(1)}" cy="${c.y.toFixed(1)}" r="4" fill="#047857"><title>${c.pt.checked_at}: ${formatMoney(currency, c.pt.price)}</title></circle>`
      )
      .join("");

    return `
      <svg viewBox="0 0 ${w} ${h}" aria-label="Price history chart">
        <line x1="${padX}" y1="${padY + plotH}" x2="${padX + plotW}" y2="${padY + plotH}" stroke="currentColor" stroke-opacity="0.18" />
        ${targetLine}
        <polyline fill="none" stroke="#047857" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round" points="${linePts}" />
        ${dots}
      </svg>
    `;
  }

  async function openHistoryModal(productId) {
    const data = await apiFetch(`/api/products/${productId}/history`);
    const p = data.product;
    const pts = data.history || [];
    els.historyModalTitle.textContent = p.title;
    els.historyModalSub.textContent = p.url;
    els.hCurrent.textContent = formatMoney(p.currency, p.current_price);
    els.hLow.textContent = formatMoney(p.currency, p.lowest_price);
    els.hHigh.textContent = formatMoney(p.currency, p.highest_price);
    els.hTarget.textContent = p.target_price ? formatMoney(p.currency, p.target_price) : "—";
    els.historyChartBox.innerHTML = buildHistorySvg(pts, p.target_price, p.currency);
    els.historyLogList.innerHTML = pts
      .slice()
      .reverse()
      .map(
        (pt) =>
          `<div class="history-log-item"><span>${pt.checked_at}</span><strong>${formatMoney(p.currency, pt.price)}</strong></div>`
      )
      .join("");
    els.historyModal.hidden = false;
  }

  els.closeHistoryBtn.addEventListener("click", () => {
    els.historyModal.hidden = true;
  });

  // Edit & Delete Modals
  function openEditModal(p) {
    state.editingId = p.id;
    els.editTarget.value = p.target_price ?? "";
    els.editDrop.value = p.drop_percent ?? 5;
    els.editInterval.value = p.check_interval_minutes ?? 30;
    els.editSelector.value = p.custom_selector || "";
    els.editModal.hidden = false;
  }

  [els.closeEditBtn, els.cancelEditBtn].forEach((b) => {
    b.addEventListener("click", () => {
      els.editModal.hidden = true;
    });
  });

  els.editForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!state.editingId) return;
    await apiFetch(`/api/products/${state.editingId}`, {
      method: "PATCH",
      body: JSON.stringify({
        target_price: els.editTarget.value ? Number(els.editTarget.value) : null,
        drop_percent: Number(els.editDrop.value || 5),
        check_interval_minutes: Number(els.editInterval.value || 30),
        custom_selector: els.editSelector.value.trim(),
      }),
    });
    els.editModal.hidden = true;
    showToast("Thresholds updated.");
    await loadWatchlist();
  });

  els.cancelDeleteBtn.addEventListener("click", () => {
    els.deleteModal.hidden = true;
    state.deletingId = null;
  });
  els.confirmDeleteBtn.addEventListener("click", async () => {
    if (!state.deletingId) return;
    await apiFetch(`/api/products/${state.deletingId}`, { method: "DELETE" });
    els.deleteModal.hidden = true;
    state.deletingId = null;
    showToast("Product removed.");
    await loadWatchlist();
  });

  // Alerts & Channels
  async function loadAlerts() {
    const data = await apiFetch("/api/alerts");
    const items = data.alerts || [];
    els.alertsList.innerHTML = "";
    els.alertsEmpty.hidden = items.length > 0;
    items.forEach((a) => {
      const row = document.createElement("div");
      row.className = "alert-row";
      row.innerHTML = `
        <div>
          <strong>${escapeHtml(a.title)}</strong>
          <div class="muted-small">${escapeHtml(a.reason)}</div>
        </div>
        <div class="meta-pill">${formatMoney(a.currency, a.new_price)} · ${a.created_at}</div>
      `;
      els.alertsList.appendChild(row);
    });
  }

  async function loadChannels() {
    const data = await apiFetch("/api/channels");
    els.channelsGrid.innerHTML = "";
    (data.channels || []).forEach((ch) => {
      const card = document.createElement("div");
      card.className = "channel-card";
      card.innerHTML = `
        <div class="channel-head">
          <span>${escapeHtml(ch.name)}</span>
          <span class="status-badge ${ch.enabled ? "badge-target" : "badge-strategy"}">${ch.enabled ? "Ready" : "Not Set"}</span>
        </div>
        <p class="muted-small">${escapeHtml(ch.detail)}</p>
      `;
      els.channelsGrid.appendChild(card);
    });
  }

  els.testAlertBtn.addEventListener("click", async () => {
    const res = await apiFetch("/api/channels/test", {
      method: "POST",
      body: JSON.stringify({ message: "Test alert from PriceHawk Commerce Watch" }),
    });
    showToast(`Dispatched test to: ${(res.sent || []).join(", ") || "none (configure .env)"}`);
  });

  loadWatchlist();
})();

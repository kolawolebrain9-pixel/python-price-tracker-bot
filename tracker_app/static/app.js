(() => {
  const $ = (s) => document.querySelector(s);
  const $$ = (s) => Array.from(document.querySelectorAll(s));

  function esc(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function fmtPrice(val, currency = "USD") {
    if (val === null || val === undefined) return "—";
    return `${currency} ${Number(val).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
  }

  function toast(msg) {
    const el = $("#toast");
    el.textContent = msg;
    el.classList.remove("hidden");
    clearTimeout(el._t);
    el._t = setTimeout(() => el.classList.add("hidden"), 3000);
  }

  async function api(url, opts = {}) {
    const res = await fetch(url, {
      headers: { "Content-Type": "application/json", ...(opts.headers || {}) },
      ...opts,
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
    return data;
  }

  async function refresh() {
    const [pRes, aRes, cRes] = await Promise.all([
      api("/api/products"),
      api("/api/alerts"),
      api("/api/notifiers"),
    ]);

    $("#cnt-products").textContent = pRes.products.length;
    $("#cnt-alerts").textContent = aRes.alerts.length;
    renderProducts(pRes.products);
    renderAlerts(aRes.alerts);
    renderChannels(cRes.channels);
  }

  function renderProducts(products) {
    const box = $("#panel-products");
    if (!products.length) {
      box.innerHTML = `<div class="card"><p class="muted">No products tracked yet — paste any product URL above to start monitoring.</p></div>`;
      return;
    }

    box.innerHTML = products
      .map(
        (p) => `
      <article class="prod-card ${p.target_met ? "deal" : ""}">
        <div class="prod-head">
          ${p.image_url ? `<img class="prod-thumb" src="${esc(p.image_url)}" alt="" />` : ""}
          <div>
            <div class="prod-title"><a href="${esc(p.url)}" target="_blank" rel="noopener">${esc(p.title)}</a></div>
            <div class="muted">Every ${p.check_interval_minutes}m · ${esc(p.strategy || "auto")}</div>
          </div>
        </div>
        <div class="price-big">${esc(fmtPrice(p.current_price, p.currency))}</div>
        <div class="pills">
          ${p.target_price ? `<span class="pill ${p.target_met ? "pill-good" : ""}">🎯 Target: ${esc(fmtPrice(p.target_price, p.currency))}</span>` : ""}
          ${p.lowest_price !== null ? `<span class="pill">Low: ${esc(fmtPrice(p.lowest_price, p.currency))}</span>` : ""}
          ${p.delta_percent !== null ? `<span class="pill ${p.delta_percent < 0 ? "pill-good" : p.delta_percent > 0 ? "pill-bad" : ""}">${p.delta_percent > 0 ? "+" : ""}${p.delta_percent}%</span>` : ""}
          <span class="pill ${p.in_stock ? "pill-good" : "pill-bad"}">${p.in_stock ? "In Stock" : "Out of Stock"}</span>
        </div>
        ${p.last_error ? `<div class="muted" style="color:var(--danger)">Last error: ${esc(p.last_error)}</div>` : ""}
        <div class="actions">
          <button class="btn btn-primary btn-sm" data-check="${p.id}">🔄 Check</button>
          <button class="btn btn-ghost btn-sm" data-chart="${p.id}">📈 History</button>
          <button class="btn btn-ghost btn-sm" data-toggle="${p.id}" data-active="${p.active ? "1" : "0"}">${p.active ? "⏸ Pause" : "▶ Resume"}</button>
          <button class="btn btn-ghost btn-sm" data-del="${p.id}">🗑️</button>
        </div>
      </article>`
      )
      .join("");
  }

  function renderAlerts(alerts) {
    const box = $("#panel-alerts");
    if (!alerts.length) {
      box.innerHTML = `<p class="muted">No price alerts fired yet.</p>`;
      return;
    }
    box.innerHTML = `
      <table>
        <thead><tr><th>Time</th><th>Product</th><th>Reason</th><th>Channels</th></tr></thead>
        <tbody>
          ${alerts
            .map(
              (a) => `
            <tr>
              <td class="muted">${esc(a.created_at.replace("T", " "))}</td>
              <td><a href="${esc(a.url)}" target="_blank" rel="noopener">${esc(a.title)}</a></td>
              <td>${esc(a.reason)}</td>
              <td class="muted">${esc(a.channels || "dashboard")}</td>
            </tr>`
            )
            .join("")}
        </tbody>
      </table>`;
  }

  function renderChannels(channels) {
    $("#panel-channels").innerHTML = `
      <h2 style="margin-bottom:10px;">Configured Alert Channels (.env)</h2>
      <table>
        <thead><tr><th>Channel</th><th>Status</th><th>Configuration</th></tr></thead>
        <tbody>
          ${channels
            .map(
              (c) => `
            <tr>
              <td><strong>${esc(c.name)}</strong></td>
              <td><span class="pill ${c.enabled ? "pill-good" : ""}">${c.enabled ? "Active" : "Not Configured"}</span></td>
              <td class="muted">${esc(c.detail)}</td>
            </tr>`
            )
            .join("")}
        </tbody>
      </table>`;
  }

  function renderHistorySVG(points, currency) {
    if (!points.length) return `<p class="muted">No history points yet.</p>`;
    const w = 600;
    const h = 200;
    const pad = 28;
    const prices = points.map((p) => p.price);
    const minP = Math.min(...prices);
    const maxP = Math.max(...prices);
    const span = maxP - minP || 1;

    const coords = points.map((p, idx) => {
      const x = points.length === 1 ? w / 2 : pad + (idx / (points.length - 1)) * (w - pad * 2);
      const y = h - pad - ((p.price - minP) / span) * (h - pad * 2);
      return [x, y, p.price];
    });
    const poly = coords.map(([x, y]) => `${x.toFixed(1)},${y.toFixed(1)}`).join(" ");
    const dots = coords
      .map(
        ([x, y, pr]) =>
          `<circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="4" fill="#f59e0b"><title>${fmtPrice(pr, currency)}</title></circle>`
      )
      .join("");

    return `
      <svg viewBox="0 0 ${w} ${h}" style="width:100%;height:auto;background:var(--bg);border:1px solid var(--border);border-radius:10px;">
        <polyline fill="none" stroke="#f59e0b" stroke-width="2.5" points="${poly}" />
        ${dots}
        <text x="10" y="18" fill="#94a3b8" font-size="11">High: ${esc(fmtPrice(maxP, currency))}</text>
        <text x="10" y="${h - 6}" fill="#94a3b8" font-size="11">Low: ${esc(fmtPrice(minP, currency))}</text>
      </svg>`;
  }

  async function openChart(pid) {
    const data = await api(`/api/products/${pid}/history`);
    const p = data.product;
    $("#chart-title").textContent = p.title;
    $("#chart-sub").textContent = `Current: ${fmtPrice(p.current_price, p.currency)} · Low: ${fmtPrice(p.lowest_price, p.currency)} · High: ${fmtPrice(p.highest_price, p.currency)}`;
    $("#chart-svg-wrap").innerHTML = renderHistorySVG(data.history, p.currency);
    $("#chart-table").innerHTML = `
      <table>
        <thead><tr><th>Checked At</th><th>Price</th><th>Stock</th></tr></thead>
        <tbody>
          ${data.history
            .slice()
            .reverse()
            .slice(0, 30)
            .map(
              (pt) => `
            <tr>
              <td class="muted">${esc(pt.checked_at.replace("T", " "))}</td>
              <td><strong>${esc(fmtPrice(pt.price, p.currency))}</strong></td>
              <td>${pt.in_stock ? "In Stock" : "Out of Stock"}</td>
            </tr>`
            )
            .join("")}
        </tbody>
      </table>`;
    $("#chart-modal").classList.remove("hidden");
  }

  // Events
  $$("#main-tabs .tab").forEach((tab) => {
    tab.addEventListener("click", () => {
      $$("#main-tabs .tab").forEach((t) => t.classList.remove("active"));
      tab.classList.add("active");
      ["products", "alerts", "channels"].forEach((k) =>
        $(`#panel-${k}`).classList.toggle("hidden", k !== tab.dataset.tab)
      );
    });
  });

  $("#add-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const btn = $("#btn-add");
    btn.disabled = true;
    btn.textContent = "Fetching price...";
    try {
      const prod = await api("/api/products", {
        method: "POST",
        body: JSON.stringify({
          url: $("#p-url").value.trim(),
          target_price: $("#p-target").value || null,
          drop_percent: Number($("#p-drop").value) || 5,
          check_interval_minutes: Number($("#p-interval").value) || 30,
          title: $("#p-title").value.trim(),
          custom_selector: $("#p-sel").value.trim(),
        }),
      });
      $("#add-form").reset();
      toast(`Tracking "${prod.title}" at ${fmtPrice(prod.current_price, prod.currency)}`);
      refresh();
    } catch (err) {
      toast(`Error: ${err.message}`);
    } finally {
      btn.disabled = false;
      btn.textContent = "+ Track Product";
    }
  });

  $("#panel-products").addEventListener("click", async (e) => {
    const chk = e.target.closest("[data-check]");
    if (chk) {
      chk.disabled = true;
      try {
        const res = await api(`/api/products/${chk.dataset.check}/check`, { method: "POST" });
        toast(res.alert_sent ? "🔔 Price drop alert triggered!" : "Price checked & updated");
        refresh();
      } catch (err) {
        toast(err.message);
      } finally {
        chk.disabled = false;
      }
      return;
    }

    const ch = e.target.closest("[data-chart]");
    if (ch) return openChart(ch.dataset.chart);

    const tog = e.target.closest("[data-toggle]");
    if (tog) {
      const next = tog.dataset.active !== "1";
      await api(`/api/products/${tog.dataset.toggle}`, {
        method: "PATCH",
        body: JSON.stringify({ active: next }),
      });
      toast(next ? "Monitoring resumed" : "Monitoring paused");
      refresh();
      return;
    }

    const del = e.target.closest("[data-del]");
    if (del) {
      await api(`/api/products/${del.dataset.del}`, { method: "DELETE" });
      toast("Removed from tracker");
      refresh();
    }
  });

  $("#btn-check-all").addEventListener("click", async () => {
    const btn = $("#btn-check-all");
    btn.disabled = true;
    try {
      const res = await api("/api/products/check-all", { method: "POST" });
      toast(`Checked ${res.checked} active product(s)`);
      refresh();
    } catch (err) {
      toast(err.message);
    } finally {
      btn.disabled = false;
    }
  });

  $("#btn-test-notify").addEventListener("click", async () => {
    const res = await api("/api/notifiers/test", { method: "POST" });
    toast(
      res.sent_channels.length
        ? `Sent test alert via: ${res.sent_channels.join(", ")}`
        : "No external channels configured yet — see Notification Channels tab."
    );
  });

  $("#btn-close-chart").addEventListener("click", () => $("#chart-modal").classList.add("hidden"));
  $("#chart-modal .modal-backdrop").addEventListener("click", () => $("#chart-modal").classList.add("hidden"));

  const savedTheme = localStorage.getItem("ph_theme") || "dark";
  document.documentElement.setAttribute("data-theme", savedTheme);
  $("#btn-theme").textContent = savedTheme === "dark" ? "☀️" : "🌙";
  $("#btn-theme").addEventListener("click", () => {
    const next = document.documentElement.getAttribute("data-theme") === "dark" ? "light" : "dark";
    document.documentElement.setAttribute("data-theme", next);
    localStorage.setItem("ph_theme", next);
    $("#btn-theme").textContent = next === "dark" ? "☀️" : "🌙";
  });

  refresh();
})();

/* =====================================================================
   OrderPulse - shared front-end toolkit (API client, toasts, modals, charts,
   notifications, global search, theme). Page scripts use the global `App`.
   No inline event handlers are used anywhere (strict Content-Security-Policy).
   ===================================================================== */
const App = (() => {
  const meta = document.querySelector('meta[name="csrf-token"]');
  const csrf = meta ? meta.content : "";

  // ------------------------------------------------------------ helpers
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const icon = (name, cls = "") => `<svg class="i ${cls}"><use href="#i-${name}"/></svg>`;
  const money = (n, d = 0) => "₹" + Number(n || 0).toLocaleString("en-IN", { minimumFractionDigits: d, maximumFractionDigits: d });
  const num = (n, d = 0) => Number(n || 0).toLocaleString("en-IN", { minimumFractionDigits: d, maximumFractionDigits: d });
  const MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const date = (s) => { if (!s) return "-"; const m = String(s).match(/^(\d{4})-(\d{2})-(\d{2})/); return m ? `${+m[3]} ${MON[+m[2] - 1]} ${m[1]}` : esc(s); };
  const time = (s) => { const m = String(s || "").match(/[ T](\d{2}):(\d{2})/); return m ? `${m[1]}:${m[2]}` : ""; };
  const datetime = (s) => (s ? `${date(s)}, ${time(s)}` : "-");
  const pad = (n) => String(n).padStart(2, "0");
  const iso = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
  const todayStr = () => iso(new Date());
  const addDays = (d, n) => { const x = new Date(d); x.setDate(x.getDate() + n); return x; };
  const nowLocal = () => { const d = new Date(); return `${iso(d)}T${pad(d.getHours())}:${pad(d.getMinutes())}`; };
  const pct = (n) => (n === null || n === undefined ? "-" : `${n > 0 ? "+" : ""}${n}%`);
  const debounce = (fn, ms = 300) => { let t; return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); }; };
  const qs = (k) => new URLSearchParams(location.search).get(k);
  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];
  const params = (obj) => { const p = new URLSearchParams(); Object.entries(obj).forEach(([k, v]) => { if (v !== "" && v !== null && v !== undefined) p.set(k, v); }); return p.toString(); };

  const STATUS_CLASS = { "Order Placed": "b-placed", Processing: "b-processing", Shipped: "b-shipped", "Out for Delivery": "b-ofd", Delivered: "b-delivered", Cancelled: "b-cancelled",
    Paid: "b-ok", Pending: "b-warn", Refunded: "b-gray", Failed: "b-bad", "In Stock": "b-ok", "Low Stock": "b-warn", "Out of Stock": "b-bad", Inactive: "b-gray" };
  const badge = (s) => `<span class="badge ${STATUS_CLASS[s] || "b-gray"}">${esc(s)}</span>`;
  const TIER_CLASS = { Platinum: "b-plat", Gold: "b-gold", Silver: "b-silver", Bronze: "b-bronze", New: "b-gray" };
  const tier = (t) => `<span class="badge ${TIER_CLASS[t] || "b-gray"}">${esc(t)}</span>`;
  const trend = (v) => (v === null || v === undefined ? "" : `<span class="trend ${v > 0 ? "up" : v < 0 ? "down" : "flat"}">${icon(v >= 0 ? "trend" : "trend-down", "i-sm")}${Math.abs(v)}%</span>`);
  const empty = (title, msg = "", ic = "box") => `<div class="empty">${icon(ic)}<b>${esc(title)}</b>${esc(msg)}</div>`;
  const loader = () => `<div class="loader"><div class="spinner"></div></div>`;
  const initials = (name) => String(name || "?").split(/\s+/).slice(0, 2).map((w) => w[0]).join("").toUpperCase();
  const productImg = (p, cls = "") => p.image_url ? `<img class="prod-img ${cls}" src="${esc(p.image_url)}" alt="" loading="lazy">` : `<div class="prod-img ph ${cls}">${icon("package")}</div>`;

  // ------------------------------------------------------------ API client
  class ApiError extends Error { constructor(message, field, status) { super(message); this.field = field; this.status = status; } }
  async function api(url, opts = {}) {
    const headers = { "X-CSRF-Token": csrf, "X-Requested-With": "fetch" };
    const init = { method: opts.method || "GET", headers, credentials: "same-origin" };
    if (opts.json !== undefined) { headers["Content-Type"] = "application/json"; init.body = JSON.stringify(opts.json); }
    if (opts.form) init.body = opts.form;
    let res;
    try { res = await fetch(url, init); } catch (e) { throw new ApiError("Cannot reach the server. Is the Flask app still running?", null, 0); }
    if (opts.blob && res.ok) return res.blob();
    let data = null;
    try { data = await res.json(); } catch (e) { /* not json */ }
    if (res.status === 401) { location.href = "/login?next=" + encodeURIComponent(location.pathname + location.search); throw new ApiError("Please sign in again.", null, 401); }
    if (!res.ok) throw new ApiError((data && data.error) || `Request failed (${res.status}).`, data && data.field, res.status);
    return data;
  }

  // ------------------------------------------------------------ toasts
  function toast(message, type = "ok", ms = 4200) {
    const root = $("#toasts");
    const el = document.createElement("div");
    el.className = `toast ${type}`;
    el.innerHTML = `${icon(type === "ok" ? "check-circle" : type === "err" ? "alert" : "info", "i-lg")}<div>${esc(message)}</div>`;
    root.appendChild(el);
    const close = () => { el.classList.add("out"); setTimeout(() => el.remove(), 260); };
    el.addEventListener("click", close);
    setTimeout(close, ms);
  }
  const ok = (m) => toast(m, "ok");
  const fail = (e) => toast(e && e.message ? e.message : String(e), "err", 6000);

  // ------------------------------------------------------------ modal
  function modal({ title, body = "", footer = [], size = "", onClose } = {}) {
    const root = document.createElement("div");
    root.className = "modal-root";
    root.innerHTML = `<div class="modal ${size}" role="dialog" aria-modal="true"><div class="modal-head"><h3>${esc(title)}</h3>
      <button class="btn btn-ghost btn-icon" data-close aria-label="Close">${icon("x")}</button></div>
      <div class="modal-body">${body}</div>${footer.length ? '<div class="modal-foot"></div>' : ""}</div>`;
    document.body.appendChild(root);
    document.body.style.overflow = "hidden";
    const ctl = { el: root, body: $(".modal-body", root), close() { root.remove(); document.removeEventListener("keydown", onKey); if (!$(".modal-root")) document.body.style.overflow = ""; if (onClose) onClose(); } };
    const onKey = (e) => { if (e.key === "Escape") ctl.close(); };
    document.addEventListener("keydown", onKey);
    root.addEventListener("mousedown", (e) => { if (e.target === root) ctl.close(); });
    $("[data-close]", root).addEventListener("click", ctl.close);
    const foot = $(".modal-foot", root);
    footer.forEach((f) => {
      const b = document.createElement("button");
      b.type = "button"; b.className = `btn ${f.cls || ""}`; b.innerHTML = f.label;
      b.addEventListener("click", async () => {
        if (f.close) return ctl.close();
        b.classList.add("loading");
        try { await f.onClick(ctl, b); } catch (e) { fail(e); } finally { b.classList.remove("loading"); }
      });
      foot.appendChild(b);
    });
    const first = $("input:not([type=hidden]), select, textarea", ctl.body);
    if (first) setTimeout(() => first.focus(), 60);
    return ctl;
  }
  function confirmBox({ title = "Are you sure?", message, confirmLabel = "Confirm", danger = false }) {
    return new Promise((resolve) => {
      let done = false;
      const finish = (v) => { if (!done) { done = true; resolve(v); } };
      modal({ title, size: "narrow", body: `<p class="muted">${esc(message)}</p>`, onClose: () => finish(false),
        footer: [{ label: "Cancel", close: true }, { label: confirmLabel, cls: danger ? "btn-danger" : "btn-primary", onClick: (c) => { finish(true); c.close(); } }] });
    });
  }

  // ------------------------------------------------------------ forms
  function formData(form) {
    const out = {};
    new FormData(form).forEach((v, k) => { if (!(v instanceof File)) out[k] = typeof v === "string" ? v.trim() : v; });
    return out;
  }
  function valid(form) {
    $$(".invalid", form).forEach((e) => e.classList.remove("invalid"));
    if (!form.checkValidity()) { form.reportValidity(); return false; }
    return true;
  }
  function markInvalid(form, err) {
    if (!err || !err.field) return;
    const el = $(`[data-label="${CSS.escape(err.field)}"]`, form);
    if (el) { el.classList.add("invalid"); el.addEventListener("input", () => el.classList.remove("invalid"), { once: true }); el.focus(); }
  }
  function pager(el, data, onPage) {
    if (!data || data.total === 0) { el.innerHTML = ""; return; }
    const { page, pages, total, per_page } = data;
    const from = (page - 1) * per_page + 1, to = Math.min(total, page * per_page);
    let nums = [];
    for (let p = 1; p <= pages; p++) if (p === 1 || p === pages || Math.abs(p - page) <= 1) nums.push(p);
    const html = nums.map((p, i) => (i && p - nums[i - 1] > 1 ? "<span class='faint'>…</span>" : "") + `<button data-p="${p}" class="${p === page ? "active" : ""}">${p}</button>`).join("");
    el.innerHTML = `<div>Showing ${from}-${to} of ${num(total)}</div><div class="pages"><button data-p="${page - 1}" ${page <= 1 ? "disabled" : ""}>‹</button>${html}<button data-p="${page + 1}" ${page >= pages ? "disabled" : ""}>›</button></div>`;
    $$("button[data-p]", el).forEach((b) => b.addEventListener("click", () => onPage(+b.dataset.p)));
  }
  const countUp = (el, value, opts = {}) => {
    const target = Number(value || 0), dur = 900, start = performance.now();
    const fmt = (v) => (opts.money ? money(v, opts.decimals || 0) : num(v, opts.decimals || 0));
    if (matchMedia("(prefers-reduced-motion: reduce)").matches) { el.textContent = fmt(target); return; }
    const tick = (t) => { const k = Math.min(1, (t - start) / dur), e = 1 - Math.pow(1 - k, 3); el.textContent = fmt(target * e); if (k < 1) requestAnimationFrame(tick); };
    requestAnimationFrame(tick);
  };

  // ------------------------------------------------------------ charts
  const colors = ["#8b5cf6", "#38bdf8", "#f472b6", "#34d399", "#fbbf24", "#818cf8", "#fb923c", "#22d3ee"];
  const css = (v) => getComputedStyle(document.documentElement).getPropertyValue(v).trim();
  const charts = {};
  const themeCallbacks = [];
  function chartDefaults() {
    if (!window.Chart) return;
    Chart.defaults.color = css("--text-2");
    Chart.defaults.borderColor = css("--grid");
    Chart.defaults.font.family = css("--font");
    Chart.defaults.plugins.legend.labels.usePointStyle = true;
    Chart.defaults.plugins.legend.labels.boxWidth = 8;
    Chart.defaults.plugins.tooltip.backgroundColor = css("--surface-3");
    Chart.defaults.plugins.tooltip.titleColor = css("--text");
    Chart.defaults.plugins.tooltip.bodyColor = css("--text-2");
    Chart.defaults.plugins.tooltip.borderColor = css("--border-strong");
    Chart.defaults.plugins.tooltip.borderWidth = 1;
    Chart.defaults.plugins.tooltip.padding = 10;
    Chart.defaults.plugins.tooltip.cornerRadius = 10;
  }
  function chart(id, config) {
    const canvas = document.getElementById(id);
    if (!canvas) return null;
    if (charts[id]) { charts[id].destroy(); delete charts[id]; }
    const box = canvas.parentElement;
    const old = $(".chart-fallback", box); if (old) old.remove();
    if (!window.Chart) {
      box.insertAdjacentHTML("beforeend", `<div class="chart-fallback"><div>${icon("alert", "i-lg")}<br>Chart.js could not be loaded.<br><span class="small">Check your internet connection (it loads from a CDN) and refresh.</span></div></div>`);
      return null;
    }
    chartDefaults();
    config.options = Object.assign({ responsive: true, maintainAspectRatio: false, interaction: { mode: "index", intersect: false } }, config.options || {});
    charts[id] = new Chart(canvas, config);
    return charts[id];
  }
  const gradient = (id, c1, c2) => { const ctx = document.getElementById(id).getContext("2d"); const g = ctx.createLinearGradient(0, 0, 0, 320); g.addColorStop(0, c1); g.addColorStop(1, c2); return g; };
  const onTheme = (fn) => themeCallbacks.push(fn);
  const moneyAxis = (v) => (v >= 10000000 ? "₹" + v / 10000000 + "Cr" : v >= 100000 ? "₹" + v / 100000 + "L" : v >= 1000 ? "₹" + v / 1000 + "k" : "₹" + v);

  // ------------------------------------------------------------ theme / layout / notifications / search
  function initTheme() {
    const btn = $("#themeToggle");
    const paint = () => { const dark = document.documentElement.getAttribute("data-theme") !== "light"; btn.innerHTML = icon(dark ? "sun" : "moon"); btn.title = dark ? "Switch to light mode" : "Switch to dark mode"; };
    paint();
    btn.addEventListener("click", async () => {
      const next = document.documentElement.getAttribute("data-theme") === "light" ? "dark" : "light";
      document.documentElement.setAttribute("data-theme", next);
      try { localStorage.setItem("orderpulse-theme", next); } catch (e) { /* ignore */ }
      paint();
      themeCallbacks.forEach((fn) => { try { fn(next); } catch (e) { console.error(e); } });
      try { await api("/api/settings", { method: "PUT", json: { theme: next } }); } catch (e) { /* non-critical */ }
    });
  }
  function initLayout() {
    const sb = $("#sidebar"), bd = $("#backdrop");
    const toggle = (open) => { sb.classList.toggle("open", open); bd.classList.toggle("show", open); };
    $("#menuBtn").addEventListener("click", () => toggle(!sb.classList.contains("open")));
    bd.addEventListener("click", () => toggle(false));
    $$("#sidebar a").forEach((a) => a.addEventListener("click", () => toggle(false)));
    // highlight analytics sub-links by ?tab=
    const tab = qs("tab") || "sales";
    $$("#sidebar a.sub").forEach((a) => { const t = new URL(a.href).searchParams.get("tab"); a.classList.toggle("active", location.pathname === "/analytics" && t === tab); });
  }
  const NOTIF_ICON = { stock: ["layers", "warn"], delay: ["clock", "bad"], order: ["cart", "info"] };
  async function loadNotifications() {
    try {
      const d = await api("/api/notifications");
      const dot = $("#notifDot");
      dot.textContent = d.unread > 99 ? "99+" : d.unread; dot.classList.toggle("hidden", !d.unread);
      const list = $("#notifList");
      list.innerHTML = d.items.length ? d.items.map((n) => { const [ic, c] = NOTIF_ICON[n.type] || ["bell", "info"];
        return `<div class="notif ${n.is_read ? "" : "unread"}" data-id="${n.id}" data-link="${esc(n.link || "")}"><div class="notif-ico" style="background:var(--${c}-soft);color:var(--${c})">${icon(ic)}</div>
          <div><div>${esc(n.message)}</div><div class="small faint">${datetime(n.created_at)}</div></div></div>`; }).join("") : empty("You're all caught up", "No notifications right now.", "bell");
      $$(".notif", list).forEach((el) => el.addEventListener("click", async () => {
        try { await api("/api/notifications/read", { method: "POST", json: { ids: [+el.dataset.id] } }); } catch (e) { /* ignore */ }
        if (el.dataset.link) location.href = el.dataset.link; else loadNotifications();
      }));
      const count = (t) => d.items.filter((n) => n.type === t && !n.is_read).length;
      const setBadge = (id, v) => { const b = $(id); if (b) { b.textContent = v; b.classList.toggle("hidden", !v); } };
      setBadge("#navTracking", count("delay")); setBadge("#navInventory", count("stock"));
    } catch (e) { /* notifications are non-critical */ }
  }
  function initNotifications() {
    const btn = $("#notifBtn"), panel = $("#notifPanel");
    btn.addEventListener("click", (e) => { e.stopPropagation(); panel.classList.toggle("hidden"); });
    document.addEventListener("click", (e) => { if (!panel.contains(e.target)) panel.classList.add("hidden"); });
    $("#notifReadAll").addEventListener("click", async () => { try { await api("/api/notifications/read", { method: "POST", json: {} }); loadNotifications(); } catch (e) { fail(e); } });
    $("#notifClear").addEventListener("click", async () => { try { await api("/api/notifications", { method: "DELETE" }); loadNotifications(); } catch (e) { fail(e); } });
    loadNotifications();
    setInterval(loadNotifications, 60000);
  }
  function initSearch() {
    const input = $("#globalSearch"), box = $("#searchResults");
    const hide = () => box.classList.add("hidden");
    const run = debounce(async () => {
      const q = input.value.trim();
      if (q.length < 2) return hide();
      try {
        const d = await api("/api/search?q=" + encodeURIComponent(q));
        const group = (title, items, fn) => (items.length ? `<div class="search-group">${title}</div>` + items.map(fn).join("") : "");
        const html = group("Orders", d.orders, (o) => `<div class="search-item" data-href="/orders?open=${o.id}"><span><b>${esc(o.order_number)}</b> · ${esc(o.customer_name)}</span><span>${badge(o.status)}</span></div>`)
          + group("Products", d.products, (p) => `<div class="search-item" data-href="/products?q=${encodeURIComponent(p.name)}"><span><b>${esc(p.name)}</b> · ${esc(p.category)}</span><span class="muted">${money(p.price)}</span></div>`)
          + group("Customers", d.customers, (c) => `<div class="search-item" data-href="/customers?open=${c.id}"><span><b>${esc(c.name)}</b></span><span class="muted small">${esc(c.email)}</span></div>`);
        box.innerHTML = html || `<div class="empty">No results for “${esc(q)}”</div>`;
        box.classList.remove("hidden");
        $$(".search-item", box).forEach((it) => it.addEventListener("click", () => (location.href = it.dataset.href)));
      } catch (e) { hide(); }
    }, 250);
    input.addEventListener("input", run);
    input.addEventListener("keydown", (e) => { if (e.key === "Escape") { hide(); input.blur(); } if (e.key === "Enter") { const f = $(".search-item", box); if (f) f.click(); } });
    document.addEventListener("click", (e) => { if (!e.target.closest(".search-wrap")) hide(); });
    document.addEventListener("keydown", (e) => { if (e.key === "/" && !/INPUT|TEXTAREA|SELECT/.test(document.activeElement.tagName)) { e.preventDefault(); input.focus(); } });
  }
  async function download(url, filename) {
    const blob = await api(url, { blob: true });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob); a.download = filename; document.body.appendChild(a); a.click();
    setTimeout(() => { URL.revokeObjectURL(a.href); a.remove(); }, 500);
  }

  document.addEventListener("DOMContentLoaded", () => {
    if ($("#themeToggle")) { initTheme(); initLayout(); initNotifications(); initSearch(); }
  });

  return { esc, icon, money, num, date, time, datetime, iso, todayStr, addDays, nowLocal, pct, debounce, qs, $, $$, params, badge, tier, trend, empty, loader,
    initials, productImg, api, ApiError, toast, ok, fail, modal, confirm: confirmBox, formData, valid, markInvalid, pager, countUp, chart, colors, css,
    gradient, onTheme, moneyAxis, loadNotifications, download };
})();

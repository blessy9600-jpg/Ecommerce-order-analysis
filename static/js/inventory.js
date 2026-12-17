(function () {
  const { $, $$, esc, money, num, icon, api, fail } = App;
  const first = App.qs("filter");
  const state = { tab: ["low", "out"].includes(first) ? first : "all", page: 1, q: "", product_id: "", start: "", end: "" };

  async function summary() {
    try {
      const s = await api("/api/inventory/summary");
      const cards = [["Units in stock", num(s.units), "layers", "c-purple", `${s.products} products`], ["Stock value (cost)", money(s.cost_value), "rupee", "c-green", `retail ${money(s.retail_value)}`],
        ["Low stock", num(s.low), "alert", "c-amber", "at or below reorder level"], ["Out of stock", num(s.out_of_stock), "x", "c-red", "cannot be ordered"],
        ["Units in (7 days)", "+" + num(s.units_in_7d), "trend", "c-blue", "restocks & returns"], ["Units out (7 days)", "-" + num(s.units_out_7d), "truck", "c-pink", "sales & adjustments"]];
      $("#invKpis").innerHTML = cards.map(([l, v, ic, c, f]) => `<div class="card hover kpi ${c}"><div class="kpi-ico">${icon(ic, "i-lg")}</div><div><div class="kpi-label">${l}</div><div class="kpi-value" style="font-size:22px">${v}</div><div class="kpi-foot">${f}</div></div></div>`).join("");
      $("#invAlert").innerHTML = s.low + s.out_of_stock ? `<div class="alert warn">${icon("alert")}<div class="txt"><b>${s.low} product(s) are low and ${s.out_of_stock} are out of stock.</b> Automatic notifications were created - check the bell icon.</div></div>` : `<div class="alert ok">${icon("check-circle")}<div class="txt"><b>All active products are above their reorder level.</b></div></div>`;
    } catch (e) { fail(e); }
  }

  async function load() {
    const hist = state.tab === "history";
    $("#stockTools").classList.toggle("hidden", hist); $("#histTools").classList.toggle("hidden", !hist);
    $("#thead").innerHTML = hist ? `<tr><th>When</th><th>Product</th><th class="num">Change</th><th class="num">Stock after</th><th>Reason</th></tr>`
      : `<tr><th>Product</th><th>Category</th><th class="num">Stock</th><th class="num">Reorder at</th><th>Status</th><th class="num">Sold (30d)</th><th class="num">Days left</th><th class="num">Suggested reorder</th><th class="num">Stock value</th><th></th></tr>`;
    const cols = hist ? 5 : 10;
    $("#rows").innerHTML = `<tr><td colspan="${cols}">${App.loader()}</td></tr>`;
    try {
      const d = hist ? await api("/api/inventory/history?" + App.params({ page: state.page, product_id: state.product_id, start: state.start, end: state.end }))
        : await api("/api/inventory/stock?" + App.params({ page: state.page, q: state.q, filter: state.tab }));
      const empty = state.tab === "low" ? ["No low-stock products", "Everything is above its reorder level.", "check-circle"] : state.tab === "out" ? ["Nothing is out of stock", "", "check-circle"] : ["Nothing found", "", "layers"];
      $("#rows").innerHTML = d.items.length ? d.items.map(hist ? histRow : stockRow).join("") : `<tr><td colspan="${cols}">${App.empty(...empty)}</td></tr>`;
      App.pager($("#pager"), d, (p) => { state.page = p; load(); });
      $$("#rows [data-adjust]").forEach((b) => b.addEventListener("click", () => adjust(JSON.parse(b.dataset.adjust))));
    } catch (e) { $("#rows").innerHTML = `<tr><td colspan="${cols}">${App.empty("Could not load", e.message, "alert")}</td></tr>`; }
  }
  const stockRow = (p) => `<tr><td><div class="cell-main">${esc(p.name)}</div></td><td><span class="pill">${esc(p.category)}</span></td>
    <td class="num"><b>${num(p.stock)}</b></td><td class="num muted">${p.reorder_level}</td><td>${App.badge(p.status)}</td><td class="num">${num(p.sold_30d)}</td>
    <td class="num">${p.days_left === null ? "-" : p.days_left + " d"}</td><td class="num">${p.suggested_reorder ? `<b style="color:var(--warn)">+${num(p.suggested_reorder)}</b>` : "-"}</td>
    <td class="num">${money(p.stock_value)}</td><td><div class="actions"><button class="btn btn-sm" data-adjust='${esc(JSON.stringify({ id: p.id, name: p.name, stock: p.stock, suggested: p.suggested_reorder }))}'>${icon("edit", "i-sm")} Adjust</button></div></td></tr>`;
  const histRow = (h) => `<tr><td class="nowrap">${App.datetime(h.created_at)}</td><td class="cell-main">${esc(h.product_name)}</td>
    <td class="num"><b style="color:var(${h.change_qty > 0 ? "--ok" : "--bad"})">${h.change_qty > 0 ? "+" : ""}${h.change_qty}</b></td><td class="num">${num(h.stock_after)}</td>
    <td>${esc(h.reason)}${h.order_number ? ` <a href="/orders?open=${h.order_id}" style="color:var(--primary)">${esc(h.order_number)}</a>` : ""}</td></tr>`;

  function adjust(p) {
    const body = `<form id="adjForm"><p class="muted" style="margin-bottom:14px">Current stock: <b style="color:var(--text)">${p.stock}</b>${p.suggested ? ` · suggested reorder: <b style="color:var(--warn)">+${p.suggested}</b>` : ""}</p>
      <div class="field" style="margin-bottom:14px"><label>Adjustment type</label><div class="seg" id="adjMode"><button type="button" data-m="add" class="active">Add stock</button><button type="button" data-m="remove">Remove</button><button type="button" data-m="set">Set exact</button></div></div>
      <div class="form-grid"><div class="field"><label class="req" for="aQty" id="aQtyL">Quantity to add</label><input class="input" id="aQty" type="number" min="1" step="1" required value="${p.suggested || ""}"></div>
      <div class="field"><label for="aReason">Reason</label><input class="input" id="aReason" maxlength="120" list="reasons" placeholder="e.g. Supplier delivery"><datalist id="reasons"><option>Supplier delivery</option><option>Stock count correction</option><option>Damaged goods</option><option>Customer return</option></datalist></div></div></form>`;
    let mode = "add";
    const ctl = App.modal({ title: `Adjust stock · ${p.name}`, size: "narrow", body, footer: [{ label: "Cancel", close: true },
      { label: "Update stock", cls: "btn-primary", onClick: async (c) => {
        const f = $("#adjForm", c.el); if (!App.valid(f)) return;
        const r = await api(`/api/inventory/${p.id}/adjust`, { method: "POST", json: { mode, quantity: $("#aQty", c.el).value, reason: $("#aReason", c.el).value.trim() } });
        App.ok(r.message); c.close(); summary(); load(); App.loadNotifications(); } }] });
    $$("#adjMode button", ctl.el).forEach((b) => b.addEventListener("click", () => {
      mode = b.dataset.m; $$("#adjMode button", ctl.el).forEach((x) => x.classList.toggle("active", x === b));
      $("#aQtyL", ctl.el).textContent = { add: "Quantity to add", remove: "Quantity to remove", set: "New stock level" }[mode];
      $("#aQty", ctl.el).min = mode === "set" ? 0 : 1; if (mode === "remove") $("#aQty", ctl.el).max = p.stock; else $("#aQty", ctl.el).removeAttribute("max");
    }));
  }

  $$("#invTabs button").forEach((b) => b.addEventListener("click", () => { state.tab = b.dataset.tab; state.page = 1; markTab(); load(); }));
  const markTab = () => $$("#invTabs button").forEach((b) => b.classList.toggle("active", b.dataset.tab === state.tab));
  $("#fQ").addEventListener("input", App.debounce((e) => { state.q = e.target.value.trim(); state.page = 1; load(); }));
  const hist = () => { state.product_id = $("#hProduct").value; state.start = $("#hStart").value; state.end = $("#hEnd").value; if (state.start && state.end && state.start > state.end) return App.toast("'From' must be before 'To'.", "err"); state.page = 1; load(); };
  ["#hProduct", "#hStart", "#hEnd"].forEach((s) => $(s).addEventListener("change", hist));
  $("#hClear").addEventListener("click", () => { ["#hProduct", "#hStart", "#hEnd"].forEach((s) => ($(s).value = "")); hist(); });
  api("/api/products?per_page=200&sort=name").then((d) => { $("#hProduct").innerHTML += d.items.map((p) => `<option value="${p.id}">${esc(p.name)}</option>`).join(""); }).catch(() => {});
  markTab(); summary(); load();
})();

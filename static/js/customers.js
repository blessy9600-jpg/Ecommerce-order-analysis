(function () {
  const { $, $$, esc, money, num, icon, api, fail } = App;
  const state = { page: 1, q: "", tier: "", frequent: "", sort: "name", dir: "asc" };

  async function load() {
    $("#rows").innerHTML = `<tr><td colspan="7">${App.loader()}</td></tr>`;
    try {
      const d = await api("/api/customers?" + App.params({ page: state.page, q: state.q, tier: state.tier, frequent: state.frequent, sort: state.sort, dir: state.dir }));
      $("#rows").innerHTML = d.items.length ? d.items.map(row).join("") : `<tr><td colspan="7">${App.empty("No customers found", "Try a different search or add a customer.", "users")}</td></tr>`;
      App.pager($("#pager"), d, (p) => { state.page = p; load(); });
      $$("#rows [data-act]").forEach((b) => b.addEventListener("click", () => act(b.dataset.act, +b.dataset.id)));
    } catch (e) { $("#rows").innerHTML = `<tr><td colspan="7">${App.empty("Could not load customers", e.message, "alert")}</td></tr>`; }
  }
  const row = (c) => `<tr><td><div style="display:flex;gap:12px;align-items:center"><div class="avatar" style="width:38px;height:38px;font-size:14px">${esc(App.initials(c.name))}</div>
      <div><div class="cell-main">${esc(c.name)} ${c.frequent ? `<span class="badge b-gold" title="${c.total_orders} orders">${icon("star", "i-sm")} Frequent</span>` : ""}</div><div class="cell-sub">${esc(c.city || "")}</div></div></div></td>
    <td>${esc(c.email)}<div class="cell-sub">${esc(c.phone)}</div></td><td><b>${c.total_orders}</b></td><td><b>${money(c.total_spent)}</b><div class="cell-sub">avg ${money(c.avg_order)}</div></td>
    <td class="nowrap">${c.last_order ? App.date(c.last_order) : "<span class='faint'>No orders</span>"}</td><td>${App.tier(c.tier)}</td>
    <td><div class="actions"><button class="btn btn-sm btn-icon" data-act="view" data-id="${c.id}" title="View">${icon("eye", "i-sm")}</button>
      <button class="btn btn-sm btn-icon" data-act="edit" data-id="${c.id}" title="Edit">${icon("edit", "i-sm")}</button>
      <button class="btn btn-sm btn-icon btn-danger" data-act="delete" data-id="${c.id}" title="Delete">${icon("trash", "i-sm")}</button></div></td></tr>`;

  async function act(a, id) {
    try {
      if (a === "view") view(await api("/api/customers/" + id));
      else if (a === "edit") openForm(await api("/api/customers/" + id));
      else remove(id);
    } catch (e) { fail(e); }
  }

  function view(c) {
    const body = `<div style="display:flex;gap:16px;align-items:center;margin-bottom:18px"><div class="avatar" style="width:60px;height:60px;font-size:22px">${esc(App.initials(c.name))}</div>
      <div><h3 style="font-size:20px">${esc(c.name)} ${App.tier(c.tier)} ${c.frequent ? '<span class="badge b-gold">Frequent</span>' : ""}</h3>
      <div class="muted small">${esc(c.email)} · ${esc(c.phone)}<br>${esc([c.address, c.city].filter(Boolean).join(", ") || "No address")}</div></div></div>
      <div class="grid g-4 mb" style="grid-template-columns:repeat(4,minmax(0,1fr))"><div class="mini-stat"><div class="l">Orders</div><div class="v">${c.total_orders}</div></div>
        <div class="mini-stat"><div class="l">Total spent</div><div class="v">${money(c.total_spent)}</div></div>
        <div class="mini-stat"><div class="l">Avg order</div><div class="v">${money(c.avg_order)}</div></div>
        <div class="mini-stat"><div class="l">Cancelled</div><div class="v">${c.cancelled_orders}</div></div></div>
      <div class="grid g-2 mb"><div><h4 style="margin-bottom:8px">Favourite categories</h4>${c.favourite_categories.length ? c.favourite_categories.map((x) => `<div class="stat-row"><span>${esc(x.name)}</span><b>${num(x.units)} units</b></div>`).join("") : '<span class="faint">No purchases yet</span>'}</div>
        <div><h4 style="margin-bottom:8px">Most bought products</h4>${c.top_products.length ? c.top_products.map((x) => `<div class="stat-row"><span>${esc(x.name)}</span><b>${num(x.units)}</b></div>`).join("") : '<span class="faint">No purchases yet</span>'}</div></div>
      <h4 style="margin-bottom:8px">Purchase history</h4>
      <div class="table-wrap"><table class="t"><thead><tr><th>Order</th><th>Date</th><th>Items</th><th>Status</th><th class="num">Total</th></tr></thead><tbody>${c.orders.length ? c.orders.map((o) => `<tr>
        <td><a href="/orders?open=${o.id}" style="color:var(--primary)" class="cell-main">${esc(o.order_number)}</a></td><td>${App.date(o.order_date)}</td><td>${o.item_count}</td><td>${App.badge(o.status)}</td><td class="num">${money(o.total_amount)}</td></tr>`).join("") : `<tr><td colspan="5">${App.empty("No orders yet", "", "cart")}</td></tr>`}</tbody></table></div>`;
    App.modal({ title: "Customer details", size: "wide", body, footer: [{ label: "Close", close: true },
      { label: `${icon("cart", "i-sm")} View orders`, onClick: () => { location.href = "/orders?q=" + encodeURIComponent(c.email); } },
      { label: `${icon("edit", "i-sm")} Edit`, cls: "btn-primary", onClick: (m) => { m.close(); openForm(c); } }] });
  }

  function openForm(c) {
    const editing = !!c; c = c || {};
    const body = `<form id="custForm"><div class="form-grid">
      <div class="field"><label class="req" for="cName">Full name</label><input class="input" id="cName" name="name" data-label="Name" required maxlength="100" value="${esc(c.name || "")}"></div>
      <div class="field"><label class="req" for="cEmail">Email</label><input class="input" id="cEmail" name="email" data-label="Email" type="email" required maxlength="120" value="${esc(c.email || "")}"></div>
      <div class="field"><label class="req" for="cPhone">Phone</label><input class="input" id="cPhone" name="phone" data-label="Phone" required maxlength="20" pattern="\\+?[0-9][0-9 \\-]{7,17}" title="8-15 digits, may start with +" value="${esc(c.phone || "")}"></div>
      <div class="field"><label for="cCity">City</label><input class="input" id="cCity" name="city" data-label="City" maxlength="60" value="${esc(c.city || "")}"></div>
      <div class="field full"><label for="cAddr">Address</label><input class="input" id="cAddr" name="address" data-label="Address" maxlength="255" value="${esc(c.address || "")}"></div></div></form>`;
    App.modal({ title: editing ? "Edit customer" : "Add customer", body, footer: [{ label: "Cancel", close: true },
      { label: editing ? "Save changes" : "Add customer", cls: "btn-primary", onClick: async (m) => {
        const f = $("#custForm", m.el); if (!App.valid(f)) return;
        try { const r = await api(editing ? "/api/customers/" + c.id : "/api/customers", { method: editing ? "PUT" : "POST", json: App.formData(f) }); App.ok(r.message); m.close(); load(); }
        catch (e) { App.markInvalid(f, e); throw e; } } }] });
  }

  async function remove(id) {
    if (!(await App.confirm({ title: "Delete customer?", message: "Customers who have orders cannot be deleted. This cannot be undone.", confirmLabel: "Delete", danger: true }))) return;
    try { const r = await api("/api/customers/" + id, { method: "DELETE" }); App.ok(r.message); load(); } catch (e) { fail(e); }
  }

  const apply = () => { state.page = 1; load(); };
  $("#fQ").addEventListener("input", App.debounce((e) => { state.q = e.target.value.trim(); apply(); }));
  $("#fTier").addEventListener("change", (e) => { state.tier = e.target.value; apply(); });
  $("#fFreq").addEventListener("change", (e) => { state.frequent = e.target.checked ? "1" : ""; apply(); });
  $("#fClear").addEventListener("click", () => { Object.assign(state, { q: "", tier: "", frequent: "", page: 1 }); $("#fQ").value = ""; $("#fTier").value = ""; $("#fFreq").checked = false; load(); });
  $$("th.sortable").forEach((th) => th.addEventListener("click", () => { const k = th.dataset.sort; state.dir = state.sort === k && state.dir === "asc" ? "desc" : "asc"; state.sort = k; apply(); }));
  $("#newCustomer").addEventListener("click", () => openForm(null));
  load();
  const open = App.qs("open"); if (open) act("view", +open);
})();

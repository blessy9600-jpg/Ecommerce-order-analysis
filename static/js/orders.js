(function () {
  const { $, $$, esc, money, num, icon, api, fail } = App;
  const state = { page: 1, q: "", status: "", start: "", end: "", sort: "date", dir: "desc" };
  let formData = null;

  // ------------------------------------------------------------ list
  async function load() {
    $("#rows").innerHTML = `<tr><td colspan="9">${App.loader()}</td></tr>`;
    try {
      const d = await api("/api/orders?" + App.params({ page: state.page, q: state.q, status: state.status, start: state.start, end: state.end, sort: state.sort, dir: state.dir }));
      $("#rows").innerHTML = d.items.length ? d.items.map(row).join("") : `<tr><td colspan="9">${App.empty("No orders found", "Try changing your search or filters.", "cart")}</td></tr>`;
      App.pager($("#pager"), d, (p) => { state.page = p; load(); });
      $$("#rows [data-act]").forEach((b) => b.addEventListener("click", () => act(b.dataset.act, +b.dataset.id)));
    } catch (e) { $("#rows").innerHTML = `<tr><td colspan="9">${App.empty("Could not load orders", e.message, "alert")}</td></tr>`; }
  }
  const row = (o) => `<tr class="${o.delayed ? "row-delayed" : ""}">
    <td><div class="cell-main">${esc(o.order_number)}</div><div class="cell-sub">${esc(o.tracking_id)}</div></td>
    <td><div class="cell-main">${esc(o.customer_name)}</div><div class="cell-sub">${esc(o.customer_email)}</div></td>
    <td class="nowrap">${App.date(o.order_date)}<div class="cell-sub">${App.time(o.order_date)}</div></td>
    <td>${num(o.item_count)}</td><td class="num"><b>${money(o.total_amount)}</b></td>
    <td>${esc(o.payment_method || "-")}<div>${o.payment_status ? App.badge(o.payment_status) : ""}</div></td>
    <td>${App.badge(o.status)}${o.delayed ? `<div class="small" style="color:var(--bad);margin-top:3px">${o.days_overdue}d overdue</div>` : ""}</td>
    <td class="nowrap">${App.date(o.expected_delivery)}</td>
    <td><div class="actions"><button class="btn btn-sm btn-icon" data-act="view" data-id="${o.id}" title="View">${icon("eye", "i-sm")}</button>
      <button class="btn btn-sm btn-icon" data-act="edit" data-id="${o.id}" title="Edit">${icon("edit", "i-sm")}</button>
      <button class="btn btn-sm btn-icon btn-danger" data-act="delete" data-id="${o.id}" title="Delete">${icon("trash", "i-sm")}</button></div></td></tr>`;

  function act(a, id) { if (a === "view") view(id); else if (a === "edit") edit(id); else remove(id); }

  // ------------------------------------------------------------ view
  async function view(id) {
    let o;
    try { o = await api("/api/orders/" + id); } catch (e) { return fail(e); }
    const items = o.items.map((i) => `<tr><td><div style="display:flex;gap:10px;align-items:center">${App.productImg({ image_url: i.image ? "/static/uploads/products/" + i.image : null })}<span class="cell-main">${esc(i.product_name)}</span></div></td>
      <td class="num">${money(i.unit_price, 2)}</td><td class="num">${i.quantity}</td><td class="num"><b>${money(i.line_total, 2)}</b></td></tr>`).join("");
    const pay = o.payment || {};
    const body = `<div class="grid g-2 mb">
      <div class="mini-stat"><div class="l">Customer</div><div class="cell-main" style="font-size:16px">${esc(o.customer_name)}</div>
        <div class="small muted">${esc(o.customer_email)}<br>${esc(o.customer_phone)}<br>${esc(o.customer_city || "")}</div></div>
      <div class="mini-stat"><div class="l">Order</div><div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap"><b style="font-size:16px">${esc(o.order_number)}</b>${App.badge(o.status)}</div>
        <div class="small muted">Placed ${App.datetime(o.order_date)}<br>Tracking ${esc(o.tracking_id)}<br>Expected ${App.date(o.expected_delivery)}${o.delivered_date ? ` · Delivered ${App.date(o.delivered_date)}` : ""}</div></div></div>
      ${o.delayed ? `<div class="alert bad">${icon("clock")}<div class="txt"><b>Delayed</b> - ${o.days_overdue} day(s) past the expected delivery date.</div></div>` : ""}
      <div class="table-wrap mb"><table class="t"><thead><tr><th>Product</th><th class="num">Price</th><th class="num">Qty</th><th class="num">Total</th></tr></thead><tbody>${items}</tbody>
        <tfoot><tr><td colspan="3" class="right"><b>Order total</b></td><td class="num"><b style="font-size:16px">${money(o.total_amount, 2)}</b></td></tr></tfoot></table></div>
      <div class="grid g-2"><div class="mini-stat"><div class="l">Payment</div><div>${esc(pay.method || "-")} ${pay.status ? App.badge(pay.status) : ""}</div></div>
        <div class="mini-stat"><div class="l">Shipping address</div><div class="small">${esc(o.shipping_address || "-")}</div></div></div>
      ${o.notes ? `<div class="mini-stat" style="margin-top:14px"><div class="l">Notes</div>${esc(o.notes)}</div>` : ""}
      <h4 style="margin:20px 0 12px">Delivery timeline</h4><div class="timeline">${o.tracking.slice().reverse().map((t) => `<div class="tl-item"><b>${esc(t.status)}</b> <span class="small faint">${App.datetime(t.updated_at)}</span><div class="small muted">${esc(t.note || "")}</div></div>`).join("")}</div>`;
    App.modal({ title: `Order ${o.order_number}`, size: "wide", body, footer: [
      { label: "Close", close: true },
      { label: `${icon("truck", "i-sm")} Track`, onClick: () => { location.href = "/tracking?order=" + o.id; } },
      { label: `${icon("edit", "i-sm")} Edit`, cls: "btn-primary", onClick: (c) => { c.close(); edit(id); } }] });
  }

  // ------------------------------------------------------------ create / edit
  async function ensureForm() { if (!formData) formData = await api("/api/orders/form-data"); return formData; }
  const opt = (v, t, sel) => `<option value="${esc(v)}" ${sel ? "selected" : ""}>${esc(t)}</option>`;

  async function openForm(existing) {
    let fd;
    try { fd = await ensureForm(); } catch (e) { return fail(e); }
    const o = existing || {}, editing = !!existing;
    const nowStr = App.nowLocal();
    const orderDt = editing ? String(o.order_date).slice(0, 16).replace(" ", "T") : nowStr;
    const expected = editing ? String(o.expected_delivery).slice(0, 10) : App.iso(App.addDays(new Date(), fd.default_shipping_days));
    const body = `<form id="orderForm" novalidate-off><div class="form-grid">
      <div class="field full"><label class="req" for="fCustomer">Customer</label><select class="select" id="fCustomer" name="customer_id" data-label="Customer" required>
        <option value="">Select a customer…</option>${fd.customers.map((c) => opt(c.id, `${c.name} - ${c.email}`, c.id === o.customer_id)).join("")}</select></div>
      <div class="field"><label class="req" for="fDate">Order date &amp; time</label><input class="input" type="datetime-local" id="fDate" name="order_date" data-label="Order date" value="${orderDt}" max="${nowStr}" required></div>
      <div class="field"><label class="req" for="fExp">Expected delivery</label><input class="input" type="date" id="fExp" name="expected_delivery" data-label="Expected delivery" value="${expected}" required></div>
      <div class="field"><label for="fSt">Order status</label><select class="select" id="fSt" name="status" data-label="Status">${fd.statuses.map((s) => opt(s, s, s === (o.status || "Order Placed"))).join("")}</select></div>
      <div class="field"><label for="fPm">Payment method</label><select class="select" id="fPm" name="payment_method" data-label="Payment method">${fd.payment_methods.map((s) => opt(s, s, s === ((o.payment || {}).method || "UPI"))).join("")}</select></div>
      <div class="field"><label for="fPs">Payment status</label><select class="select" id="fPs" name="payment_status" data-label="Payment status">${fd.payment_statuses.map((s) => opt(s, s, s === ((o.payment || {}).status || "Paid"))).join("")}</select></div>
      <div class="field"><label for="fAddr">Shipping address</label><input class="input" id="fAddr" name="shipping_address" maxlength="255" data-label="Shipping address" value="${esc(o.shipping_address || "")}"></div>
      <div class="field full"><label>Order items</label><div id="items" style="display:grid;gap:8px"></div>
        <div style="display:flex;justify-content:space-between;align-items:center;margin-top:6px"><button type="button" class="btn btn-sm" id="addItem">${icon("plus", "i-sm")} Add product</button>
        <div>Total: <b id="grand" style="font-size:18px">₹0</b></div></div><div class="err" id="itemsErr"></div></div>
      <div class="field full"><label for="fNotes">Notes (optional)</label><textarea class="textarea" id="fNotes" name="notes" maxlength="500" data-label="Notes" style="min-height:60px">${esc(o.notes || "")}</textarea></div>
    </div></form>`;
    const ctl = App.modal({ title: editing ? `Edit order ${o.order_number}` : "New order", size: "wide", body, footer: [
      { label: "Cancel", close: true },
      { label: editing ? "Save changes" : "Create order", cls: "btn-primary", onClick: (c) => submit(c, editing ? o.id : null) }] });
    wireForm(ctl.el, fd, existing);
  }

  function wireForm(root, fd, existing) {
    const items = $("#items", root);
    const oldQty = {};
    if (existing && existing.status !== "Cancelled") existing.items.forEach((i) => { oldQty[i.product_id] = i.quantity; });
    const productOptions = fd.products.slice();
    if (existing) existing.items.forEach((i) => { if (!productOptions.find((p) => p.id === i.product_id)) productOptions.push({ id: i.product_id, name: i.product_name + " (inactive)", price: i.unit_price, stock: 0 }); });

    function addRow(item) {
      const div = document.createElement("div");
      div.className = "item-row";
      div.style.cssText = "display:grid;grid-template-columns:minmax(0,1fr) 78px 100px 36px;gap:8px;align-items:center";
      div.innerHTML = `<select class="select it-prod" required aria-label="Product"><option value="">Select product…</option>${productOptions.map((p) => `<option value="${p.id}" ${item && item.product_id === p.id ? "selected" : ""}>${esc(p.name)} - ${money(p.price)}</option>`).join("")}</select>
        <input class="input it-qty" type="number" min="1" step="1" value="${item ? item.quantity : 1}" required aria-label="Quantity">
        <div class="right it-total small">₹0</div><button type="button" class="btn btn-icon btn-danger it-del" aria-label="Remove">${icon("x", "i-sm")}</button>`;
      items.appendChild(div);
      $(".it-prod", div).addEventListener("change", recalc);
      $(".it-qty", div).addEventListener("input", recalc);
      $(".it-del", div).addEventListener("click", () => { if ($$(".item-row", items).length > 1) { div.remove(); recalc(); } else App.toast("An order needs at least one product.", "err"); });
      recalc();
    }
    function recalc() {
      let total = 0;
      $$(".item-row", items).forEach((r) => {
        const p = productOptions.find((x) => x.id === +$(".it-prod", r).value);
        const q = parseInt($(".it-qty", r).value, 10) || 0;
        const price = p ? ((existing && existing.items.find((i) => i.product_id === p.id)) || {}).unit_price ?? p.price : 0;
        const avail = p ? p.stock + (oldQty[p.id] || 0) : 0;
        const t = p ? q * price : 0; total += t;
        $(".it-total", r).innerHTML = p ? `${money(t)}<div class="faint" style="font-size:11px">${avail} in stock</div>` : "₹0";
        const qty = $(".it-qty", r);
        qty.max = p ? Math.max(1, avail) : "";
      });
      $("#grand", root).textContent = money(total, 2);
    }
    if (existing) existing.items.forEach(addRow); else addRow();
    $("#addItem", root).addEventListener("click", () => addRow());

    const cust = $("#fCustomer", root), addr = $("#fAddr", root), date = $("#fDate", root), exp = $("#fExp", root);
    let touchedExp = !!existing;
    exp.addEventListener("input", () => { touchedExp = true; });
    date.addEventListener("change", () => { if (!touchedExp && date.value) exp.value = App.iso(App.addDays(new Date(date.value), fd.default_shipping_days)); });
    cust.addEventListener("change", () => { const c = fd.customers.find((x) => x.id === +cust.value); if (c && (!addr.value || addr.dataset.auto)) { addr.value = c.address || ""; addr.dataset.auto = "1"; } });
    addr.addEventListener("input", () => delete addr.dataset.auto);
    $("#fPm", root).addEventListener("change", (e) => { if (!existing) $("#fPs", root).value = e.target.value === "Cash on Delivery" ? "Pending" : "Paid"; });
  }

  async function submit(ctl, id) {
    const form = $("#orderForm", ctl.el);
    if (!App.valid(form)) return;
    const items = $$(".item-row", form).map((r) => ({ product_id: +$(".it-prod", r).value, quantity: parseInt($(".it-qty", r).value, 10) }));
    if (!items.length || items.some((i) => !i.product_id || !(i.quantity >= 1))) { $("#itemsErr", form).textContent = "Choose a product and a quantity of at least 1 for every line."; return; }
    $("#itemsErr", form).textContent = "";
    const payload = Object.assign(App.formData(form), { items });
    payload.customer_id = +payload.customer_id;
    try {
      const r = await api(id ? "/api/orders/" + id : "/api/orders", { method: id ? "PUT" : "POST", json: payload });
      App.ok(r.message); ctl.close(); formData = null; load(); App.loadNotifications();
    } catch (e) { App.markInvalid(form, e); if (e.field === "Items") $("#itemsErr", form).textContent = e.message; throw e; }
  }

  async function edit(id) { try { openForm(await api("/api/orders/" + id)); } catch (e) { fail(e); } }
  async function remove(id) {
    if (!(await App.confirm({ title: "Delete order?", message: "This permanently deletes the order and returns its items to stock. This cannot be undone.", confirmLabel: "Delete order", danger: true }))) return;
    try { const r = await api("/api/orders/" + id, { method: "DELETE" }); App.ok(r.message); formData = null; load(); } catch (e) { fail(e); }
  }

  // ------------------------------------------------------------ filters
  const apply = () => { state.page = 1; load(); };
  $("#fQ").addEventListener("input", App.debounce((e) => { state.q = e.target.value.trim(); apply(); }));
  $("#fStatus").addEventListener("change", (e) => { state.status = e.target.value; apply(); });
  const dates = () => {
    const s = $("#fStart").value, e = $("#fEnd").value;
    if (s && e && s > e) return App.toast("'From' date must be before 'To' date.", "err");
    state.start = s; state.end = e; apply();
  };
  $("#fStart").addEventListener("change", dates); $("#fEnd").addEventListener("change", dates);
  $("#fClear").addEventListener("click", () => { Object.assign(state, { q: "", status: "", start: "", end: "", page: 1 }); ["#fQ", "#fStatus", "#fStart", "#fEnd"].forEach((s) => ($(s).value = "")); load(); });
  $$("th.sortable").forEach((th) => th.addEventListener("click", () => { const k = th.dataset.sort; state.dir = state.sort === k && state.dir === "desc" ? "asc" : "desc"; state.sort = k; apply(); }));
  $("#newOrder").addEventListener("click", () => openForm(null));

  const preset = App.qs("status"); if (preset) { state.status = preset; $("#fStatus").value = preset; }
  load();
  const open = App.qs("open"); if (open) view(+open);
})();

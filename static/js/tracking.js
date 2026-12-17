(function () {
  const { $, $$, esc, money, icon, api, fail } = App;
  const STEP_ICONS = ["cart", "box", "package", "truck", "check-circle"];
  let view = "all", q = "", selected = +App.qs("order") || null;

  // responsive: stack columns on small screens
  const grid = $("#trackGrid");
  const fit = () => { grid.style.gridTemplateColumns = innerWidth < 992 ? "minmax(0,1fr)" : "minmax(280px,360px) minmax(0,1fr)"; };
  fit(); addEventListener("resize", fit);

  async function loadList(autoSelect) {
    $("#tList").innerHTML = App.loader();
    try {
      const d = await api("/api/tracking/orders?" + App.params({ view, q }));
      $("#delayBanner").innerHTML = d.delayed ? `<div class="alert bad">${icon("clock")}<div class="txt"><b>${d.delayed} delayed shipment${d.delayed > 1 ? "s" : ""}</b> out of ${d.open} open orders are past their estimated delivery date.
        <a href="#" id="showDelayed" style="text-decoration:underline">Show delayed only</a></div></div>` : `<div class="alert ok">${icon("check-circle")}<div class="txt"><b>All ${d.open} open shipments are on schedule.</b></div></div>`;
      const sd = $("#showDelayed"); if (sd) sd.addEventListener("click", (e) => { e.preventDefault(); setView("delayed"); });
      $("#tList").innerHTML = d.items.length ? d.items.map((o) => `<div class="track-item ${o.id === selected ? "active" : ""}" data-id="${o.id}">
        <div style="display:flex;justify-content:space-between;gap:8px"><b>${esc(o.order_number)}</b>${App.badge(o.status)}</div>
        <div class="small muted">${esc(o.customer_name)} · ${esc(o.tracking_id)}</div>
        <div class="small ${o.delayed ? "" : "faint"}" style="${o.delayed ? "color:var(--bad)" : ""}">${o.delayed ? `${icon("clock", "i-sm")} ${o.days_overdue}d overdue · ` : ""}ETA ${App.date(o.expected_delivery)}</div></div>`).join("") : App.empty("No shipments", "Nothing matches this filter.", "truck");
      $$(".track-item", $("#tList")).forEach((el) => el.addEventListener("click", () => select(+el.dataset.id)));
      if (autoSelect && !selected && d.items.length) select(d.items[0].id);
    } catch (e) { $("#tList").innerHTML = App.empty("Could not load", e.message, "alert"); }
  }

  function setView(v) { view = v; $$("#tView button").forEach((b) => b.classList.toggle("active", b.dataset.v === v)); loadList(false); }

  async function select(id) {
    selected = id;
    $$(".track-item").forEach((el) => el.classList.toggle("active", +el.dataset.id === id));
    $("#tDetail").innerHTML = `<div class="card">${App.loader()}</div>`;
    try { render(await api("/api/tracking/" + id)); } catch (e) { $("#tDetail").innerHTML = `<div class="card">${App.empty("Could not load order", e.message, "alert")}</div>`; }
  }

  function etaCard(t) {
    const e = t.eta;
    const map = { on_track: ["ok", `On track · ${e.days_left} day(s) left`], due_soon: ["warn", e.days_left === 0 ? "Due today" : `Due in ${e.days_left} day(s)`], delayed: ["bad", `Delayed by ${Math.abs(e.days_left)} day(s)`],
      on_time: ["ok", e.diff_days < 0 ? `Delivered ${Math.abs(e.diff_days)} day(s) early` : "Delivered on time"], late: ["bad", `Delivered ${e.diff_days} day(s) late`], cancelled: ["gray", "Order cancelled"] };
    const [cls, text] = map[e.state];
    return `<div class="mini-stat"><div class="l">Estimated delivery</div><div class="v">${App.date(e.expected)}</div><span class="badge b-${cls === "gray" ? "gray" : cls}" style="margin-top:6px">${esc(text)}</span>${e.delivered ? `<div class="small muted" style="margin-top:6px">Delivered ${App.date(e.delivered)}</div>` : ""}</div>`;
  }

  function render(t) {
    const doneCount = t.steps.filter((s) => s.done).length;
    const fill = t.cancelled ? 0 : ((Math.max(doneCount - 1, 0)) / 4) * 84;
    const stepper = t.cancelled ? `<div class="alert bad">${icon("x")}<div class="txt"><b>This order was cancelled.</b> Stock was returned to inventory.</div></div>` :
      `<div class="stepper"><div class="fill" style="width:${fill}%"></div>${t.steps.map((s, i) => `<div class="step ${s.done ? "done" : ""} ${s.current ? "current" : ""}"><div class="node">${icon(STEP_ICONS[i], "i-lg")}</div>
        <div class="nm">${esc(s.name)}</div><div class="tm">${s.time ? App.date(s.time) + " " + App.time(s.time) : "Pending"}</div></div>`).join("")}</div>`;
    const statusOpts = ["Order Placed", "Processing", "Shipped", "Out for Delivery", "Delivered", "Cancelled"].map((s) => `<option ${s === t.status ? "selected" : ""}>${s}</option>`).join("");
    $("#tDetail").innerHTML = `<div class="card mb"><div class="card-head"><div><h3 style="font-size:20px">${esc(t.order_number)} ${App.badge(t.status)}</h3>
        <div class="sub">Tracking ID <b style="color:var(--text)">${esc(t.tracking_id)}</b> · ${esc(t.customer_name)}${t.customer_city ? ", " + esc(t.customer_city) : ""}</div></div>
        <a class="btn btn-sm" href="/orders?open=${t.id}">View order</a></div>
      <div class="grid g-3 mb" style="grid-template-columns:repeat(3,minmax(0,1fr))">${etaCard(t)}<div class="mini-stat"><div class="l">Order total</div><div class="v">${money(t.total_amount)}</div><div class="small muted">${t.items.reduce((a, i) => a + i.quantity, 0)} item(s) · placed ${App.date(t.order_date)}</div></div>
        <div class="mini-stat"><div class="l">Ship to</div><div class="small">${esc(t.shipping_address || "-")}</div></div></div>
      ${stepper}</div>
      <div class="grid g-2"><div class="card"><div class="card-head"><h3>Post an update</h3></div>
        <form id="updForm"><div class="field" style="margin-bottom:12px"><label for="uStatus">Status</label><select class="select" id="uStatus">${statusOpts}</select></div>
          <div class="field" style="margin-bottom:14px"><label for="uNote">Delivery note</label><input class="input" id="uNote" maxlength="255" placeholder="e.g. Arrived at Pune hub"></div>
          <div style="display:flex;gap:10px;flex-wrap:wrap"><button class="btn btn-primary" type="submit">${icon("send", "i-sm")} Save update</button>
          ${t.next_status ? `<button class="btn" type="button" id="advance">Advance to ${esc(t.next_status)} ${icon("check", "i-sm")}</button>` : ""}</div></form></div>
        <div class="card"><div class="card-head"><h3>Delivery updates</h3></div><div class="timeline">${t.events.map((ev) => `<div class="tl-item"><b>${esc(ev.status)}</b> <span class="small faint">${App.datetime(ev.updated_at)}</span>${ev.note ? `<div class="small muted">${esc(ev.note)}</div>` : ""}</div>`).join("") || App.empty("No updates yet")}</div></div></div>`;
    $("#updForm").addEventListener("submit", (e) => { e.preventDefault(); post(t.id, $("#uStatus").value, $("#uNote").value.trim(), t.status); });
    const adv = $("#advance"); if (adv) adv.addEventListener("click", () => post(t.id, t.next_status, $("#uNote").value.trim(), t.status));
  }

  async function post(id, status, note, current) {
    const body = {}; if (status !== current) body.status = status; if (note) body.note = note;
    if (!body.status && !body.note) return App.toast("Choose a new status or write a delivery note.", "err");
    if (body.status === "Cancelled" && !(await App.confirm({ title: "Cancel this order?", message: "The order will be cancelled and its items returned to stock.", confirmLabel: "Cancel order", danger: true }))) return;
    try { const r = await api(`/api/tracking/${id}/update`, { method: "POST", json: body }); App.ok(r.message); await select(id); loadList(false); App.loadNotifications(); } catch (e) { fail(e); }
  }

  $$("#tView button").forEach((b) => b.addEventListener("click", () => setView(b.dataset.v)));
  $("#tQ").addEventListener("input", App.debounce((e) => { q = e.target.value.trim(); loadList(false); }));
  loadList(true);
  if (selected) select(selected);
})();

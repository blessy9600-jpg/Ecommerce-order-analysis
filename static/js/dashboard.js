(function () {
  const { $, $$, esc, money, num, icon, api, fail } = App;
  let data = null, seriesKey = "daily", query = { range: $("#dash").dataset.range || "30" };

  const KPIS = [
    ["Total orders", "cart", "c-purple", (c) => num(c.total_orders), (c) => trendFoot(c.orders_change, "vs previous"), "total_orders"],
    ["Total revenue", "rupee", "c-green", (c) => money(c.total_revenue), (c) => trendFoot(c.revenue_change, "vs previous"), "total_revenue", true],
    ["Customers", "users", "c-blue", (c) => num(c.total_customers), () => "registered customers", "total_customers"],
    ["Products", "package", "c-indigo", (c) => num(c.total_products), (c) => `${c.active_products} active`, "total_products"],
    ["Pending orders", "clock", "c-amber", (c) => num(c.pending_orders), () => "not yet delivered", "pending_orders"],
    ["Completed orders", "check-circle", "c-green", (c) => num(c.completed_orders), () => "delivered", "completed_orders"],
    ["Cancelled orders", "x", "c-red", (c) => num(c.cancelled_orders), () => "excluded from revenue", "cancelled_orders"],
    ["Low-stock products", "alert", "c-pink", (c) => num(c.low_stock), (c) => `${c.out_of_stock} out of stock`, "low_stock"],
  ];
  const trendFoot = (v, text) => (v === null || v === undefined ? text : `${App.trend(v)} ${text}`);

  async function load() {
    $("#kpis").innerHTML = KPIS.map(() => `<div class="card"><div class="skeleton" style="height:64px"></div></div>`).join("");
    try {
      data = await api("/api/dashboard?" + App.params(query));
      render();
    } catch (e) { fail(e); }
  }

  function render() {
    const d = data, c = d.cards;
    $("#rangeText").textContent = d.range.start ? `Showing ${App.date(d.range.start)} – ${App.date(d.range.end)}` : "Showing all time";
    $("#dashAlerts").innerHTML = alerts(d);
    $("#kpis").innerHTML = KPIS.map(([label, ic, cls, , foot, key]) => `<div class="card hover kpi ${cls}"><div class="kpi-ico">${icon(ic, "i-lg")}</div>
      <div><div class="kpi-label">${label}</div><div class="kpi-value" data-k="${key}">0</div><div class="kpi-foot">${foot(c)}</div></div></div>`).join("");
    KPIS.forEach(([, , , fmt, , key, isMoney]) => { const el = $(`[data-k="${key}"]`); App.countUp(el, c[key], { money: !!isMoney }); });
    charts(); lists();
  }

  function alerts(d) {
    let html = "";
    if (!d.has_data) html += `<div class="alert info">${icon("info")}<div class="txt"><b>No orders yet.</b> Add your first order on the <a href="/orders" style="text-decoration:underline">Orders</a> page and this dashboard will fill up automatically.</div></div>`;
    if (d.delayed_orders) html += `<div class="alert bad">${icon("clock")}<div class="txt"><b>${d.delayed_orders} delayed order${d.delayed_orders > 1 ? "s" : ""}</b> past the expected delivery date. <a href="/analytics?tab=delays" style="text-decoration:underline">Review delays</a></div></div>`;
    if (d.cards.low_stock || d.cards.out_of_stock) html += `<div class="alert warn">${icon("alert")}<div class="txt"><b>Stock alert:</b> ${d.cards.low_stock} low-stock and ${d.cards.out_of_stock} out-of-stock product(s). <a href="/inventory?filter=low" style="text-decoration:underline">Open inventory</a></div></div>`;
    return html;
  }

  function charts() {
    drawSales();
    const dist = data.status_distribution, palette = { "Order Placed": "#38bdf8", Processing: "#818cf8", Shipped: "#8b5cf6", "Out for Delivery": "#fbbf24", Delivered: "#34d399", Cancelled: "#f87171" };
    if (!dist.length) App.chart("statusChart", { type: "doughnut", data: { labels: ["No orders in this period"], datasets: [{ data: [1], backgroundColor: ["rgba(148,163,255,.15)"], borderWidth: 0 }] },
      options: { cutout: "68%", plugins: { legend: { position: "bottom" }, tooltip: { enabled: false } } } });
    else App.chart("statusChart", { type: "doughnut", data: { labels: dist.map((x) => x.status), datasets: [{ data: dist.map((x) => x.count), backgroundColor: dist.map((x) => palette[x.status]), borderWidth: 0, hoverOffset: 8 }] },
      options: { cutout: "68%", plugins: { legend: { position: "bottom" } }, interaction: { mode: "nearest" } } });
    const g = data.growth;
    App.chart("growthChart", { data: { labels: g.map((m) => m.label), datasets: [
      { type: "bar", label: "Revenue", data: g.map((m) => m.revenue), backgroundColor: "rgba(139,92,246,.75)", borderRadius: 8, yAxisID: "y", order: 2 },
      { type: "line", label: "MoM growth %", data: g.map((m) => m.growth), borderColor: "#f472b6", backgroundColor: "#f472b6", tension: .35, yAxisID: "y1", pointRadius: 4, order: 1, spanGaps: true } ] },
      options: { scales: { y: { ticks: { callback: App.moneyAxis }, beginAtZero: true }, y1: { position: "right", grid: { drawOnChartArea: false }, ticks: { callback: (v) => v + "%" } } },
        plugins: { tooltip: { callbacks: { label: (i) => (i.dataset.yAxisID === "y1" ? `Growth: ${i.raw === null ? "-" : i.raw + "%"}` : `Revenue: ${money(i.raw)}`) } } } } });
  }

  function drawSales() {
    const s = data.series[seriesKey] || [];
    if (!s.length) return;
    App.chart("salesChart", { type: "line", data: { labels: s.map((p) => p.label), datasets: [
      { label: "Revenue", data: s.map((p) => p.revenue), borderColor: "#8b5cf6", backgroundColor: App.gradient("salesChart", "rgba(139,92,246,.45)", "rgba(139,92,246,0)"), fill: true, tension: .38, pointRadius: s.length > 40 ? 0 : 3, pointHoverRadius: 6, yAxisID: "y" },
      { label: "Orders", data: s.map((p) => p.orders), borderColor: "#38bdf8", borderDash: [5, 5], tension: .38, pointRadius: 0, yAxisID: "y1" } ] },
      options: { scales: { y: { beginAtZero: true, ticks: { callback: App.moneyAxis } }, y1: { position: "right", beginAtZero: true, grid: { drawOnChartArea: false }, ticks: { precision: 0 } }, x: { ticks: { maxTicksLimit: 10 } } },
        plugins: { tooltip: { callbacks: { label: (i) => (i.datasetIndex === 0 ? `Revenue: ${money(i.raw)}` : `Orders: ${i.raw}`) } } } } });
  }

  function lists() {
    const d = data;
    $("#topProducts").innerHTML = d.top_products.length ? d.top_products.map((p, i) => { const max = d.top_products[0].units || 1;
      return `<div class="list-item"><div class="rank ${i === 0 ? "r1" : ""}">${i + 1}</div><div style="flex:1;min-width:0"><div class="cell-main" style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${esc(p.name)}</div>
        <div class="bar" style="margin-top:6px"><span style="width:${(p.units / max) * 100}%"></span></div></div><div class="right nowrap"><b>${num(p.units)}</b><div class="small faint">${money(p.revenue)}</div></div></div>`; }).join("")
      : App.empty("No sales in this period", "", "package");
    $("#recentOrders").innerHTML = d.recent_orders.length ? d.recent_orders.map((o) => `<tr><td><a class="cell-main" href="/orders?open=${o.id}" style="color:var(--primary)">${esc(o.order_number)}</a></td>
      <td>${esc(o.customer_name)}</td><td class="muted nowrap">${App.date(o.order_date)}</td><td>${App.badge(o.status)}</td><td class="num">${money(o.total_amount)}</td></tr>`).join("")
      : `<tr><td colspan="5">${App.empty("No orders yet", "", "cart")}</td></tr>`;
    const p = d.performance, row = (l, v) => `<div class="stat-row"><span class="muted">${l}</span><b>${v}</b></div>`, pc = (v) => (v === null ? "-" : v + "%");
    $("#performance").innerHTML = row("Average order value", money(p.avg_order_value)) + row("Gross profit", money(p.gross_profit)) + row("Profit margin", pc(p.profit_margin))
      + row("Units sold", num(p.units_sold)) + row("Fulfilment rate", pc(p.fulfilment_rate)) + row("On-time delivery", pc(p.on_time_rate))
      + row("Cancellation rate", pc(p.cancellation_rate)) + row("Repeat-customer rate", pc(p.repeat_rate));
    $("#summary").innerHTML = `<ul style="margin-left:18px;display:grid;gap:8px">${d.summary.map((s) => `<li>${esc(s)}</li>`).join("")}</ul>`;
    $("#activity").innerHTML = d.activity.length ? d.activity.map((a) => `<div class="list-item"><div class="rank">${icon("activity", "i-sm")}</div><div style="flex:1">${esc(a.description)}</div><div class="small faint nowrap">${App.datetime(a.created_at)}</div></div>`).join("")
      : App.empty("No activity yet", "", "activity");
  }

  // ---- controls
  function markRange() { $$("#rangeSeg button").forEach((b) => b.classList.toggle("active", !query.start && b.dataset.range === query.range)); }
  $$("#rangeSeg button").forEach((b) => b.addEventListener("click", () => { query = { range: b.dataset.range }; $("#startDate").value = ""; $("#endDate").value = ""; markRange(); load(); }));
  $("#applyRange").addEventListener("click", () => {
    const s = $("#startDate").value, e = $("#endDate").value;
    if (!s || !e) return App.toast("Choose both a start and an end date.", "err");
    if (s > e) return App.toast("Start date must be before the end date.", "err");
    query = { start: s, end: e }; markRange(); load();
  });
  $$("#seriesSeg button").forEach((b) => b.addEventListener("click", () => { seriesKey = b.dataset.s; $$("#seriesSeg button").forEach((x) => x.classList.toggle("active", x === b)); drawSales(); }));
  App.onTheme(() => data && charts());
  markRange(); load();
})();

(function () {
  const { $, $$, esc, money, num, icon, api, fail, colors } = App;
  const TITLES = {
    sales: ["Sales analysis", "Daily, weekly, monthly and yearly revenue with period comparison."],
    products: ["Product performance", "Best sellers, profit leaders, declining products and category mix."],
    customers: ["Customer behaviour", "Who buys, how often, what they buy and when - plus loyalty insights."],
    delays: ["Order delay detection", "Expected vs actual delivery dates, warnings and delayed-order statistics."],
    forecast: ["AI sales prediction", "Statistical forecasts clearly separated from actual history."],
    recommend: ["Smart recommendations", "Popular, trending and related products based on real purchase data."],
  };
  const LOADERS = { sales, products, customers, delays, forecast, recommend };
  let tab = TITLES[App.qs("tab")] ? App.qs("tab") : "sales", rerender = null;

  const kpi = (label, value, ic, cls, foot = "") => `<div class="card hover kpi ${cls}"><div class="kpi-ico">${icon(ic, "i-lg")}</div><div style="min-width:0"><div class="kpi-label">${label}</div><div class="kpi-value" style="font-size:22px">${value}</div><div class="kpi-foot">${foot}</div></div></div>`;
  const card = (title, sub, inner, extra = "") => `<div class="card ${extra}"><div class="card-head"><div><h3>${title}</h3>${sub ? `<div class="sub">${sub}</div>` : ""}</div></div>${inner}</div>`;
  const cbox = (id, cls = "") => `<div class="chart-box ${cls}"><canvas id="${id}"></canvas></div>`;
  const tbl = (head, rows, empty = "No data") => `<div class="table-wrap"><table class="t"><thead><tr>${head.map((h) => `<th class="${h.startsWith(">") ? "num" : ""}">${esc(h.replace(/^>/, ""))}</th>`).join("")}</tr></thead><tbody>${rows.length ? rows.join("") : `<tr><td colspan="${head.length}">${App.empty(empty)}</td></tr>`}</tbody></table></div>`;
  const panel = $("#panel");
  const busy = () => { panel.innerHTML = `<div class="grid g-4 mb">${"<div class='card'><div class='skeleton' style='height:60px'></div></div>".repeat(4)}</div><div class="card">${App.loader()}</div>`; };
  const money0 = (v) => money(v);

  async function show(t) {
    tab = t; rerender = null;
    $$("#anTabs button").forEach((b) => b.classList.toggle("active", b.dataset.tab === t));
    $("#anTitle").textContent = TITLES[t][0]; $("#anSub").textContent = TITLES[t][1];
    document.title = TITLES[t][0] + " · OrderPulse";
    history.replaceState(null, "", "/analytics?tab=" + t);
    $$("#sidebar a.sub").forEach((a) => a.classList.toggle("active", new URL(a.href).searchParams.get("tab") === t));
    busy();
    try { await LOADERS[t](); } catch (e) { panel.innerHTML = `<div class="card">${App.empty("Could not load this analysis", e.message, "alert")}</div>`; }
  }
  App.onTheme(() => rerender && rerender());

  // ======================================================== SALES
  async function sales() {
    const st = { gran: "monthly", start: "", end: "", prev: true };
    let cmpA = { start: App.iso(App.addDays(new Date(), -29)), end: App.todayStr() };
    const draw = async () => {
      const d = await api("/api/analytics/sales?" + App.params({ granularity: st.gran, start: st.start, end: st.end }));
      const t = d.totals, g = d.growth, pv = d.previous_totals;
      const foot = (v, text) => (v === null || v === undefined ? text : `${App.trend(v)} vs previous`);
      $("#salesBody").innerHTML = `<div class="grid g-4 mb">${kpi("Total revenue", money(t.revenue), "rupee", "c-green", foot(g.revenue, "selected period"))}
        ${kpi("Orders", num(t.orders), "cart", "c-purple", foot(g.orders, `${t.cancelled} cancelled excluded`))}${kpi("Average order value", money(t.aov), "chart", "c-blue", foot(g.aov, "revenue ÷ orders"))}
        ${kpi("Best " + ({ daily: "day", weekly: "week", monthly: "month", yearly: "year" })[st.gran], d.best_period ? money(d.best_period.revenue) : "-", "star", "c-amber", d.best_period ? esc(d.best_period.label) : "no sales yet")}</div>
        <div class="grid g-main mb">${card("Revenue", `${App.date(d.range.start)} – ${App.date(d.range.end)} · average ${money(d.avg_per_period)} per period`, cbox("sRevenue", "lg"))}
        ${card("Growth & order value", "Period-over-period revenue growth and average order value", cbox("sGrowth", "lg"))}</div>
        ${card("Period breakdown", "Revenue growth is compared with the period immediately before it", tbl(["Period", ">Orders", ">Revenue", ">Avg order", ">Growth"], d.series.slice().reverse().map((p) => `<tr><td class="cell-main">${esc(p.label)}</td><td class="num">${p.orders}</td><td class="num">${money(p.revenue)}</td><td class="num">${p.orders ? money(p.aov) : "-"}</td><td class="num">${p.growth === null ? "-" : App.trend(p.growth)}</td></tr>`), "No sales in this range"))}`;
      rerender = () => charts(d);
      charts(d);
    };
    const charts = (d) => {
      const s = d.series;
      const prevData = st.prev && d.previous.length ? s.map((_, i) => (d.previous[i] ? d.previous[i].revenue : null)) : null;
      App.chart("sRevenue", { data: { labels: s.map((p) => p.label), datasets: [
        { type: "bar", label: "Revenue", data: s.map((p) => p.revenue), backgroundColor: "rgba(139,92,246,.78)", borderRadius: 7, order: 2 },
        ...(prevData ? [{ type: "line", label: "Previous period", data: prevData, borderColor: "#fbbf24", borderDash: [6, 5], pointRadius: 0, tension: .3, order: 1 }] : [])] },
        options: { scales: { y: { beginAtZero: true, ticks: { callback: App.moneyAxis } }, x: { ticks: { maxTicksLimit: 12 } } }, plugins: { tooltip: { callbacks: { label: (i) => `${i.dataset.label}: ${money(i.raw)}` } } } } });
      App.chart("sGrowth", { type: "line", data: { labels: s.map((p) => p.label), datasets: [
        { label: "Growth %", data: s.map((p) => p.growth), borderColor: "#f472b6", backgroundColor: "#f472b6", tension: .3, yAxisID: "y", spanGaps: true },
        { label: "Avg order value", data: s.map((p) => (p.orders ? p.aov : null)), borderColor: "#38bdf8", tension: .3, yAxisID: "y1", spanGaps: true }] },
        options: { scales: { y: { ticks: { callback: (v) => v + "%" } }, y1: { position: "right", grid: { drawOnChartArea: false }, ticks: { callback: App.moneyAxis } }, x: { ticks: { maxTicksLimit: 8 } } } } });
    };
    panel.innerHTML = `<div class="card mb"><div class="toolbar" style="margin:0"><div class="seg" id="gran">${["daily", "weekly", "monthly", "yearly"].map((g) => `<button data-g="${g}" class="${g === st.gran ? "active" : ""}">${g[0].toUpperCase() + g.slice(1)}</button>`).join("")}</div>
        <input class="input" type="date" id="sStart" aria-label="Start"><input class="input" type="date" id="sEnd" aria-label="End"><button class="btn btn-primary" id="sApply">Apply range</button><button class="btn" id="sReset">Reset</button>
        <label class="small muted" style="display:flex;gap:6px;align-items:center;margin-left:auto"><input type="checkbox" id="sPrev" checked style="accent-color:var(--primary)"> Compare with previous period</label></div></div>
      <div id="salesBody">${App.loader()}</div>
      <div class="card" style="margin-top:18px"><div class="card-head"><div><h3>Compare two periods</h3><div class="sub">Pick any two date ranges and see how revenue, orders and categories changed</div></div></div>
        <div class="grid g-3 mb" style="align-items:end;grid-template-columns:repeat(auto-fit,minmax(170px,1fr))">
          <div class="field"><label>Period A - from</label><input class="input" type="date" id="aS"></div><div class="field"><label>Period A - to</label><input class="input" type="date" id="aE"></div>
          <div class="field"><label>Period B - from</label><input class="input" type="date" id="bS"></div><div class="field"><label>Period B - to</label><input class="input" type="date" id="bE"></div>
          <button class="btn btn-primary" id="cmpGo">${icon("refresh", "i-sm")} Compare</button></div><div id="cmpOut"></div></div>`;
    $$("#gran button").forEach((b) => b.addEventListener("click", () => { st.gran = b.dataset.g; $$("#gran button").forEach((x) => x.classList.toggle("active", x === b)); draw().catch(fail); }));
    $("#sApply").addEventListener("click", () => { const s = $("#sStart").value, e = $("#sEnd").value; if (!s || !e) return App.toast("Choose both dates.", "err"); if (s > e) return App.toast("Start must be before end.", "err"); st.start = s; st.end = e; draw().catch(fail); });
    $("#sReset").addEventListener("click", () => { st.start = st.end = ""; $("#sStart").value = $("#sEnd").value = ""; draw().catch(fail); });
    $("#sPrev").addEventListener("change", (e) => { st.prev = e.target.checked; draw().catch(fail); });
    $("#aS").value = cmpA.start; $("#aE").value = cmpA.end;
    $("#cmpGo").addEventListener("click", () => compare($("#aS").value, $("#aE").value, $("#bS").value, $("#bE").value));
    await draw();
    compare(cmpA.start, cmpA.end, "", "", true);
  }

  async function compare(aS, aE, bS, bE, quiet) {
    if (!aS || !aE) return App.toast("Choose both dates for Period A.", "err");
    const out = $("#cmpOut"); out.innerHTML = App.loader();
    try {
      const d = await api("/api/analytics/compare?" + App.params({ a_start: aS, a_end: aE, b_start: bS, b_end: bE }));
      if (!$("#bS").value) { $("#bS").value = d.b.start; $("#bE").value = d.b.end; }
      const rows = [["Revenue", "revenue", money], ["Orders", "orders", num], ["Average order value", "aov", money], ["Units sold", "units", num], ["Gross profit", "profit", money], ["Unique customers", "customers", num], ["Cancelled orders", "cancelled", num]]
        .map(([l, k, f]) => `<tr><td class="cell-main">${l}</td><td class="num">${f(d.a.totals[k])}</td><td class="num">${f(d.b.totals[k])}</td><td class="num">${d.changes[k] === null ? "-" : App.trend(d.changes[k])}</td></tr>`);
      const cats = [...new Set([...Object.keys(d.a.categories), ...Object.keys(d.b.categories)])];
      out.innerHTML = `<div class="grid g-2"><div>${tbl(["Metric", `>A: ${App.date(d.a.start)} – ${App.date(d.a.end)}`, `>B: ${App.date(d.b.start)} – ${App.date(d.b.end)}`, ">Change"], rows)}</div>
        <div>${cbox("cCum", "sm")}</div></div><div style="margin-top:16px">${cbox("cCat", "sm")}</div>`;
      const draw = () => {
        const n = Math.max(d.a.days, d.b.days);
        App.chart("cCum", { type: "line", data: { labels: Array.from({ length: n }, (_, i) => "Day " + (i + 1)), datasets: [
          { label: "Period A (cumulative)", data: d.a.cumulative, borderColor: "#8b5cf6", backgroundColor: "#8b5cf6", pointRadius: 0, tension: .25 },
          { label: "Period B (cumulative)", data: d.b.cumulative, borderColor: "#fbbf24", backgroundColor: "#fbbf24", pointRadius: 0, tension: .25, borderDash: [6, 5] }] },
          options: { scales: { y: { ticks: { callback: App.moneyAxis } }, x: { ticks: { maxTicksLimit: 8 } } }, plugins: { title: { display: true, text: "Cumulative revenue", color: App.css("--text-2") } } } });
        App.chart("cCat", { type: "bar", data: { labels: cats, datasets: [{ label: "Period A", data: cats.map((c) => d.a.categories[c] || 0), backgroundColor: "#8b5cf6", borderRadius: 6 }, { label: "Period B", data: cats.map((c) => d.b.categories[c] || 0), backgroundColor: "#fbbf24", borderRadius: 6 }] },
          options: { scales: { y: { ticks: { callback: App.moneyAxis } } }, plugins: { title: { display: true, text: "Revenue by category", color: App.css("--text-2") } } } });
      };
      draw();
    } catch (e) { out.innerHTML = ""; if (!quiet) fail(e); }
  }

  // ======================================================== PRODUCTS
  async function products() {
    let days = "90";
    const draw = async () => {
      const d = await api("/api/analytics/products?days=" + days), s = d.summary;
      const prodRow = (p, i, extra) => `<tr><td><div class="rank ${i === 0 ? "r1" : ""}">${i + 1}</div></td><td><div class="cell-main">${esc(p.name)}</div><div class="cell-sub">${esc(p.category)}</div></td>${extra(p)}</tr>`;
      $("#prodBody").innerHTML = `<div class="grid g-4 mb">${kpi("Units sold", num(s.units), "package", "c-purple", `${s.products_sold} of ${s.products_total} products sold`)}${kpi("Revenue", money(s.revenue), "rupee", "c-green", "selected window")}
        ${kpi("Gross profit", money(s.profit), "trend", "c-blue", s.revenue ? Math.round((s.profit / s.revenue) * 100) + "% margin" : "")}${kpi("Top category", esc(s.top_category || "-"), "star", "c-amber", "by revenue")}</div>
        <div class="grid g-3 mb" style="grid-template-columns:repeat(auto-fit,minmax(300px,1fr))">${card("Category-wise sales", "Revenue share", cbox("pCat"))}${card("Best-selling products", "Units sold", cbox("pBest"))}${card("Product demand trends", "Monthly units · top 5 products", cbox("pTrend"))}</div>
        <div class="grid g-2 mb">${card("Best-selling products", "Highest units sold", tbl(["#", "Product", ">Units", ">Revenue"], d.best_selling.slice(0, 8).map((p, i) => prodRow(p, i, (x) => `<td class="num"><b>${x.units}</b></td><td class="num">${money(x.revenue)}</td>`))))}
          ${card("Least-selling products", "Active products with the fewest sales (including zero)", tbl(["#", "Product", ">Units", ">Stock"], d.least_selling.slice(0, 8).map((p, i) => prodRow(p, i, (x) => `<td class="num"><b>${x.units}</b></td><td class="num">${x.stock}</td>`))))}</div>
        <div class="grid g-2 mb">${card("Most profitable products", "Highest gross profit", tbl(["#", "Product", ">Profit", ">Margin"], d.most_profitable.slice(0, 8).map((p, i) => prodRow(p, i, (x) => `<td class="num"><b>${money(x.profit)}</b></td><td class="num">${x.margin === null ? "-" : x.margin + "%"}</td>`))))}
          ${card("Products with declining sales", "Units in the second half of the window vs the first half", tbl(["Product", ">Earlier", ">Recent", ">Change"], d.declining.map((p) => `<tr><td><div class="cell-main">${esc(p.name)}</div><div class="cell-sub">${esc(p.category)}</div></td><td class="num">${p.earlier_units}</td><td class="num">${p.recent_units}</td><td class="num"><span class="trend down">${p.change_pct}%</span></td></tr>`), "No declining products in this window"))}</div>
        ${card("Top-performing product ranking", "Ranked by revenue", `<div class="list">${d.ranking.map((p, i) => `<div class="list-item"><div class="rank ${i === 0 ? "r1" : ""}">${i + 1}</div><div style="flex:1;min-width:0"><div class="cell-main">${esc(p.name)}</div><div class="bar" style="margin-top:6px"><span style="width:${d.ranking[0].revenue ? (p.revenue / d.ranking[0].revenue) * 100 : 0}%"></span></div></div><div class="right nowrap"><b>${money(p.revenue)}</b><div class="small faint">${p.units} units</div></div></div>`).join("")}</div>`)}`;
      const charts = () => {
        App.chart("pCat", { type: "doughnut", data: { labels: d.categories.map((c) => c.category), datasets: [{ data: d.categories.map((c) => c.revenue), backgroundColor: colors, borderWidth: 0 }] }, options: { cutout: "62%", plugins: { legend: { position: "bottom" }, tooltip: { callbacks: { label: (i) => `${i.label}: ${money(i.raw)}` } } }, interaction: { mode: "nearest" } } });
        App.chart("pBest", { type: "bar", data: { labels: d.best_selling.slice(0, 8).map((p) => p.name), datasets: [{ label: "Units", data: d.best_selling.slice(0, 8).map((p) => p.units), backgroundColor: "#8b5cf6", borderRadius: 6 }] }, options: { indexAxis: "y", plugins: { legend: { display: false } } } });
        App.chart("pTrend", { type: "line", data: { labels: d.demand_trends.months, datasets: d.demand_trends.series.map((s, i) => ({ label: s.name, data: s.data, borderColor: colors[i], backgroundColor: colors[i], tension: .3, pointRadius: 3 })) }, options: { plugins: { legend: { position: "bottom", labels: { boxWidth: 8 } } } } });
      };
      rerender = charts; charts();
    };
    panel.innerHTML = `<div class="card mb"><div class="toolbar" style="margin:0"><span class="muted">Analysis window:</span><div class="seg" id="win">${[["30", "30 days"], ["90", "90 days"], ["180", "6 months"], ["365", "1 year"], ["all", "All time"]].map(([v, l]) => `<button data-d="${v}" class="${v === days ? "active" : ""}">${l}</button>`).join("")}</div></div></div><div id="prodBody">${App.loader()}</div>`;
    $$("#win button").forEach((b) => b.addEventListener("click", () => { days = b.dataset.d; $$("#win button").forEach((x) => x.classList.toggle("active", x === b)); draw().catch(fail); }));
    await draw();
  }

  // ======================================================== CUSTOMERS
  async function customers() {
    const d = await api("/api/analytics/customers");
    if (!d.has_data) { panel.innerHTML = `<div class="card">${App.empty("No customer orders yet", "Behaviour insights appear after the first orders.", "users")}</div>`; return; }
    const s = d.summary, L = d.loyalty;
    const cRow = (c) => `<tr><td><div class="cell-main">${esc(c.name)} ${c.frequent ? '<span class="badge b-gold">Frequent</span>' : ""}</div></td><td class="num">${c.orders}</td><td class="num">${money(c.spent)}</td><td class="num">${money(c.avg_order)}</td><td>${App.tier(c.tier)}</td><td class="nowrap">${App.date(c.last_order)}</td></tr>`;
    panel.innerHTML = `<div class="grid g-4 mb">${kpi("Avg spend / customer", money(s.avg_spend_per_customer), "rupee", "c-green", `across ${s.customers_with_orders} customers`)}${kpi("Repeat customers", s.repeat_rate + "%", "refresh", "c-purple", `${s.repeat_customers} repeat · ${s.one_time_customers} one-time`)}
      ${kpi("Purchase frequency", s.avg_days_between_orders === null ? "-" : s.avg_days_between_orders + " days", "clock", "c-blue", "average gap between orders")}${kpi("Frequent customers", s.frequent_customers, "star", "c-amber", `${s.frequent_min_orders}+ orders`)}</div>
      <div class="grid g-3 mb" style="grid-template-columns:repeat(auto-fit,minmax(300px,1fr))">${card("Popular shopping days", "Orders by weekday", cbox("cWeek", "sm"))}${card("Popular shopping times", "Orders by time of day", cbox("cSlot", "sm"))}${card("Seasonality", "Orders by calendar month", cbox("cMonth", "sm"))}</div>
      <div class="grid g-2 mb">${card("Frequently purchased categories", "Units sold per category", cbox("cCats", "sm"))}${card("Purchase frequency", "Customers by number of orders", cbox("cFreq", "sm"))}</div>
      <div class="grid g-main mb">${card("Most active customers", `Ranked by number of orders`, tbl(["Customer", ">Orders", ">Spent", ">Avg order", "Tier", "Last order"], d.most_active.map(cRow)))}
        ${card("Customer loyalty tiers", `Platinum ${money(L.thresholds.Platinum)}+ · Gold ${money(L.thresholds.Gold)}+ · Silver ${money(L.thresholds.Silver)}+ lifetime spend`, cbox("cTier", "sm"))}</div>
      <div class="grid g-2">${card("Top loyal customers", "Highest lifetime spend", tbl(["Customer", ">Orders", ">Spent", ">Avg order", "Tier", "Last order"], L.top.map(cRow)))}
        ${card("At-risk customers", `Repeat buyers with no order for ${L.churn_days}+ days - consider a win-back offer`, tbl(["Customer", ">Orders", ">Spent", ">Avg order", "Tier", "Last order"], L.at_risk.map(cRow), "No customers at risk"))}</div>`;
    const charts = () => {
      const bar = (id, labels, data, color, fmt) => App.chart(id, { type: "bar", data: { labels, datasets: [{ data, backgroundColor: color, borderRadius: 7 }] }, options: { plugins: { legend: { display: false }, tooltip: { callbacks: { label: (i) => (fmt ? fmt(i.raw) : i.raw) } } }, scales: { y: { beginAtZero: true, ticks: { precision: 0 } } } } });
      bar("cWeek", d.by_weekday.map((x) => x.label), d.by_weekday.map((x) => x.orders), "#8b5cf6");
      App.chart("cSlot", { type: "doughnut", data: { labels: d.by_slot.map((x) => x.label), datasets: [{ data: d.by_slot.map((x) => x.orders), backgroundColor: colors, borderWidth: 0 }] }, options: { cutout: "60%", plugins: { legend: { position: "bottom" } }, interaction: { mode: "nearest" } } });
      App.chart("cMonth", { type: "line", data: { labels: d.by_month.map((x) => x.label), datasets: [{ label: "Orders", data: d.by_month.map((x) => x.orders), borderColor: "#f472b6", backgroundColor: "rgba(244,114,182,.15)", fill: true, tension: .35 }] }, options: { plugins: { legend: { display: false } }, scales: { y: { beginAtZero: true, ticks: { precision: 0 } } } } });
      App.chart("cCats", { type: "bar", data: { labels: d.categories.map((x) => x.category), datasets: [{ data: d.categories.map((x) => x.units), backgroundColor: colors, borderRadius: 7 }] }, options: { indexAxis: "y", plugins: { legend: { display: false } } } });
      bar("cFreq", d.order_frequency.map((x) => x.label), d.order_frequency.map((x) => x.customers), "#38bdf8");
      const tiers = Object.entries(L.tiers);
      App.chart("cTier", { type: "doughnut", data: { labels: tiers.map(([k]) => k), datasets: [{ data: tiers.map(([, v]) => v), backgroundColor: ["#a78bfa", "#f59e0b", "#94a3b8", "#fb923c", "#475569"], borderWidth: 0 }] }, options: { cutout: "60%", plugins: { legend: { position: "bottom" } }, interaction: { mode: "nearest" } } });
    };
    rerender = charts; charts();
  }

  // ======================================================== DELAYS
  async function delays() {
    const d = await api("/api/analytics/delays");
    if (!d.has_data) { panel.innerHTML = `<div class="card">${App.empty("No orders yet", "", "truck")}</div>`; return; }
    const s = d.stats, oRow = (o, mode) => `<tr class="${o.days_overdue > 0 ? "row-delayed" : ""}"><td><a class="cell-main" style="color:var(--primary)" href="/tracking?order=${o.id}">${esc(o.order_number)}</a><div class="cell-sub">${esc(o.tracking_id)}</div></td><td>${esc(o.customer)}</td><td>${App.badge(o.status)}</td>
      <td class="nowrap">${App.date(o.expected)}</td><td class="num">${mode === "age" ? `${o.age} d` : o.days_overdue > 0 ? `<b style="color:var(--bad)">${o.days_overdue} d late</b>` : `<span class="muted">due ${o.days_overdue === 0 ? "today" : "in " + Math.abs(o.days_overdue) + " d"}</span>`}</td><td class="num">${money(o.amount)}</td></tr>`;
    const head = ["Order", "Customer", "Status", "Expected", ">Delay", ">Value"];
    panel.innerHTML = `${d.warnings.map((w) => `<div class="alert ${/past their/.test(w) ? "bad" : "warn"}">${icon("alert")}<div class="txt">${esc(w)}</div></div>`).join("") || `<div class="alert ok">${icon("check-circle")}<div class="txt"><b>No delivery warnings.</b> All open orders are on schedule.</div></div>`}
      <div class="grid g-4 mb">${kpi("Open (pending) orders", s.open_orders, "clock", "c-amber", "not delivered or cancelled")}${kpi("Delayed orders", s.delayed, "alert", "c-red", `${s.delayed_pct}% of open · avg ${s.avg_days_overdue} d overdue`)}
        ${kpi("On-time delivery rate", s.on_time_rate === null ? "-" : s.on_time_rate + "%", "check-circle", "c-green", `${s.delivered_late} of ${s.delivered} delivered late`)}${kpi("Avg delivery time", s.avg_transit_days === null ? "-" : s.avg_transit_days + " days", "truck", "c-blue", `late orders arrive ${s.avg_late_days} d late on average`)}</div>
      <div class="grid g-2 mb">${card("Delayed orders", "Open orders past the expected delivery date", tbl(head, d.delayed.map((o) => oRow(o)), "No delayed orders 🎉"))}${card("Due soon", "Expected within the warning window", tbl(head, d.due_soon.map((o) => oRow(o)), "Nothing due in the next day"))}</div>
      <div class="grid g-main mb">${card("Late deliveries by month", "Share of delivered orders that arrived after the expected date", cbox("dMonth", "sm"))}${card("Pending orders", "Open orders by age", tbl(["Order", "Customer", "Status", "Expected", ">Age", ">Value"], d.pending.slice(0, 10).map((o) => oRow(o, "age"))))}</div>
      ${card("Expected vs actual delivery", "Most recent delivered orders", tbl(["Order", "Customer", "Expected", "Delivered", ">Difference"], d.comparison.map((c) => `<tr><td class="cell-main">${esc(c.order_number)}</td><td>${esc(c.customer)}</td><td>${App.date(c.expected)}</td><td>${App.date(c.delivered)}</td><td class="num">${c.diff > 0 ? `<span class="trend down">${c.diff} d late</span>` : c.diff < 0 ? `<span class="trend up">${Math.abs(c.diff)} d early</span>` : `<span class="trend flat">on time</span>`}</td></tr>`)))}`;
    const charts = () => App.chart("dMonth", { type: "bar", data: { labels: d.monthly.map((m) => m.label), datasets: [{ type: "bar", label: "Delivered", data: d.monthly.map((m) => m.delivered), backgroundColor: "rgba(139,92,246,.6)", borderRadius: 6, yAxisID: "y" },
      { type: "line", label: "Late %", data: d.monthly.map((m) => m.late_pct), borderColor: "#f87171", backgroundColor: "#f87171", yAxisID: "y1", tension: .3 }] },
      options: { scales: { y: { beginAtZero: true, ticks: { precision: 0 } }, y1: { position: "right", min: 0, max: 100, grid: { drawOnChartArea: false }, ticks: { callback: (v) => v + "%" } } } } });
    rerender = charts; charts();
  }

  // ======================================================== AI FORECAST
  async function forecast() {
    const d = await api("/api/analytics/forecast?horizon=3");
    const P = d.products || {};
    const demandRow = (p) => `<tr><td><div class="cell-main">${esc(p.name)}</div><div class="cell-sub">${esc(p.category)}</div></td><td class="num">${p.recent_avg}</td><td class="num"><b>${p.forecast_next_month}</b></td>
      <td class="num">${p.change_pct === null ? "-" : `<span class="trend ${p.change_pct >= 0 ? "up" : "down"}">${p.change_pct > 0 ? "+" : ""}${p.change_pct}%</span>`}</td><td><span class="badge ${p.trend === "Increasing" ? "b-ok" : p.trend === "Decreasing" ? "b-bad" : "b-gray"}">${p.trend}</span>${p.low_volume ? ' <span class="small faint">low volume</span>' : ""}</td><td class="num">${p.stock ?? "-"}</td></tr>`;
    let top = `<div class="est"><b>How to read this page:</b> <span class="tag-actual">Actual</span> numbers are real orders from your database. <span class="tag-est">Estimate</span> numbers are statistical projections - they are never guaranteed and are always drawn dashed/amber.</div>`;
    if (!d.available) { panel.innerHTML = top + `<div class="card">${App.empty("Not enough history to predict", d.reason, "zap")}</div>`; return; }
    const st = d.stats, f = d.forecast;
    panel.innerHTML = `${top}<div class="grid g-4 mb">${kpi("Trend", st.trend, st.trend === "Falling" ? "trend-down" : "trend", st.trend === "Falling" ? "c-red" : "c-green", `${st.slope_per_month >= 0 ? "+" : ""}${money(st.slope_per_month)} per month`)}
      ${kpi("Next month <span class='tag-est'>estimate</span>", money(f[0].revenue), "zap", "c-amber", `${esc(f[0].label)} · range ${money(f[0].lower)} – ${money(f[0].upper)}`)}
      ${kpi("Model fit (R²)", st.r2, "chart", "c-blue", `${st.months_used} months of history used`)}${kpi("Back-test error", st.backtest ? st.backtest.mape + "%" : "n/a", "check-circle", "c-purple", st.backtest ? `on last ${st.backtest.months} known months` : "needs more history")}</div>
      <div class="grid g-main mb">${card("Revenue: actual history vs forecast", esc(d.method), cbox("fChart", "lg"))}
        ${card("Statistical insights", "Generated from the numbers - no AI guesswork", `<ul style="margin-left:18px;display:grid;gap:10px">${d.insights.map((i) => `<li>${esc(i)}</li>`).join("")}</ul>`)}</div>
      <div class="card mb"><div class="card-head"><div><h3>${icon("zap", "i-sm")} AI commentary (Gemini)</h3><div class="sub">Gemini writes plain-language advice on the numbers above. It cannot change the figures.</div></div><button class="btn btn-primary" id="aiBtn">Generate commentary</button></div>
        <div id="aiOut" class="muted">${d.gemini_configured ? "Click the button to ask Gemini." : "Gemini is not configured (no API key in .env). Statistical insights above are fully functional without it."}</div></div>
      <div class="grid g-2 mb">${card("Increasing demand", "Products selling more in recent months", tbl(["Product", ">Recent avg", ">Next month", ">Change", "Trend", ">Stock"], (P.rising || []).map(demandRow), "No clearly rising products"))}
        ${card("Decreasing demand", "Products selling less in recent months", tbl(["Product", ">Recent avg", ">Next month", ">Change", "Trend", ">Stock"], (P.falling || []).map(demandRow), "No clearly falling products"))}</div>
      ${card("Estimated demand for every product", `<span class="tag-est">Estimate</span> units next month, from a linear trend over ${(P.months || []).length} months (${esc((P.months || []).join(", "))}). Products with fewer than 3 selling months are skipped.`, tbl(["Product", ">Recent avg / mo", ">Next month (est.)", ">Change", "Trend", ">In stock"], (P.items || []).map(demandRow), "Not enough product history"))}`;
    const charts = () => {
      const hist = d.history, labels = [...hist.map((h) => h.label + (h.partial ? " (so far)" : "")), ...f.map((x) => x.label)];
      const lastReal = hist.map((h, i) => [h, i]).filter(([h]) => !h.partial).pop()[1];
      const pad = (arr, n) => [...Array(n).fill(null), ...arr];
      const actual = [...hist.map((h) => h.revenue), ...f.map(() => null)];
      const fc = [...hist.map((h, i) => (i === lastReal ? h.revenue : null)), ...f.map((x) => x.revenue)];
      App.chart("fChart", { type: "line", data: { labels, datasets: [
        { label: "Actual revenue", data: actual, borderColor: "#8b5cf6", backgroundColor: "#8b5cf6", tension: .3, pointRadius: 3, segment: { borderDash: (c) => (hist[c.p1DataIndex] && hist[c.p1DataIndex].partial ? [3, 4] : undefined) } },
        { label: "Estimate (lower)", data: [...hist.map(() => null), ...f.map((x) => x.lower)], borderColor: "transparent", pointRadius: 0, backgroundColor: "transparent" },
        { label: "Estimate range (80%)", data: [...hist.map(() => null), ...f.map((x) => x.upper)], borderColor: "transparent", pointRadius: 0, fill: "-1", backgroundColor: "rgba(251,191,36,.2)" },
        { label: "Forecast (estimate)", data: fc, borderColor: "#fbbf24", backgroundColor: "#fbbf24", borderDash: [7, 5], tension: .3, pointRadius: 4, pointStyle: "rectRot" }] },
        options: { scales: { y: { beginAtZero: true, ticks: { callback: App.moneyAxis } }, x: { ticks: { maxTicksLimit: 14 } } },
          plugins: { legend: { labels: { filter: (i) => i.text !== "Estimate (lower)" } }, tooltip: { callbacks: { label: (i) => (i.raw === null ? null : `${i.dataset.label}: ${money(i.raw)}`) } } } } });
    };
    rerender = charts; charts();
    $("#aiBtn").addEventListener("click", async (e) => {
      const b = e.currentTarget; b.classList.add("loading"); $("#aiOut").textContent = "Asking Gemini…";
      try {
        const r = await api("/api/analytics/ai-insights");
        if (r.source === "gemini") $("#aiOut").innerHTML = `<div class="small faint" style="margin-bottom:8px"><span class="tag-est">AI-written</span> by ${esc(r.model)} from the statistics above</div><div style="white-space:pre-wrap;color:var(--text)">${esc(r.text)}</div>`;
        else $("#aiOut").innerHTML = `<div class="alert ${r.source === "error" ? "warn" : "info"}" style="margin:0">${icon("info")}<div class="txt">${esc(r.message)}</div></div>`;
      } catch (err) { $("#aiOut").textContent = ""; fail(err); } finally { b.classList.remove("loading"); }
    });
  }

  // ======================================================== RECOMMENDATIONS
  async function recommend() {
    const st = { product: "", customer: "" };
    const prodItem = (p, extra = "") => `<div class="list-item"><div class="rank">${icon("gift", "i-sm")}</div><div style="flex:1;min-width:0"><div class="cell-main">${esc(p.name)}</div><div class="small faint">${esc(p.category)} · ${esc(p.reason || "")}</div></div><div class="right nowrap"><b>${money(p.price)}</b><div class="small faint">${p.stock} in stock</div></div></div>`;
    const draw = async () => {
      const d = await api("/api/recommendations?" + App.params({ product_id: st.product, customer_id: st.customer }));
      const opts = (arr, sel) => arr.map((x) => `<option value="${x.id}" ${String(x.id) === String(sel) ? "selected" : ""}>${esc(x.name)}</option>`).join("");
      panel.innerHTML = `<div class="grid g-2 mb">${card(`${icon("star", "i-sm")} Popular products`, "Most units sold (in stock only)", `<div class="list">${d.popular.map((p) => prodItem(p)).join("") || App.empty("No sales yet")}</div>`)}
        ${card(`${icon("trend", "i-sm")} Trending now`, "Growth in the last 30 days vs the 30 days before", `<div class="list">${d.trending.map((p) => prodItem(p)).join("") || App.empty("Nothing trending yet", "Needs at least 2 recent sales per product")}</div>`)}</div>
        ${card("Frequently bought together", "Products that appear in the same order (lift &gt; 1 means they are bought together more often than by chance)", tbl(["Product A", "Product B", ">Orders together", ">Confidence", ">Lift"], d.together.map((t) => `<tr><td class="cell-main">${esc(t.a)}</td><td class="cell-main">${esc(t.b)}</td><td class="num"><b>${t.orders}</b></td><td class="num">${t.confidence_a}%</td><td class="num">${t.lift}</td></tr>`), "Not enough multi-item orders yet"), "mb")}
        <div class="grid g-2">${card("Related products", "Pick a product to see what customers buy with it", `<div class="field" style="margin-bottom:12px"><select class="select" id="rProd" aria-label="Product"><option value="">Choose a product…</option>${opts(d.products, st.product)}</select></div>
          ${st.product ? `<div class="list">${(d.related || []).map((p) => prodItem(p)).join("") || App.empty("No related products found")}</div>` : '<div class="faint">Select a product above.</div>'}`)}
          ${card("Recommended for a customer", "Based on that customer's purchase history and similar customers", `<div class="field" style="margin-bottom:12px"><select class="select" id="rCust" aria-label="Customer"><option value="">Choose a customer…</option>${opts(d.customers, st.customer)}</select></div>
          ${st.customer && d.customer ? `${d.customer.note ? `<div class="alert info">${icon("info")}<div class="txt">${esc(d.customer.note)}</div></div>` : `<div class="small muted" style="margin-bottom:8px">Based on purchases of: ${d.customer.based_on.map(esc).join(", ")}</div>`}<div class="list">${d.customer.items.map((p) => prodItem(p)).join("") || App.empty("No recommendations")}</div>` : '<div class="faint">Select a customer above.</div>'}`)}</div>`;
      $("#rProd").addEventListener("change", (e) => { st.product = e.target.value; draw().catch(fail); });
      $("#rCust").addEventListener("change", (e) => { st.customer = e.target.value; draw().catch(fail); });
    };
    await draw();
  }

  $$("#anTabs button").forEach((b) => b.addEventListener("click", () => show(b.dataset.tab)));
  show(tab);
})();

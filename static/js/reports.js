(function () {
  const { $, $$, esc, money, num, icon, api, fail } = App;
  const ICONS = { sales: "rupee", orders: "cart", customers: "users", products: "package", inventory: "box", monthly: "calendar" };
  let kind = null, loading = 0;
  const setRange = (days) => { $("#rEnd").value = App.todayStr(); $("#rStart").value = App.iso(App.addDays(new Date(), -(days - 1))); };
  const range = () => ({ start: $("#rStart").value, end: $("#rEnd").value });
  function check() {
    const r = range();
    if (!r.start || !r.end) { App.toast("Choose both dates.", "err"); return false; }
    if (r.start > r.end) { App.toast("Start date must be before the end date.", "err"); return false; }
    return true;
  }
  const fmtCell = (c, v) => v === null || v === undefined || v === "" || v === "-" ? "-" : c.type === "money" ? money(v) : c.type === "int" ? num(v) : c.type === "date" ? App.date(String(v).slice(0, 10)) : esc(v);

  async function preview() {
    if (!kind || !check()) return;
    const id = ++loading; $("#pvBody").innerHTML = App.loader();
    try {
      const d = await api("/api/reports/preview?" + App.params({ type: kind, ...range() }));
      if (id !== loading) return;
      $("#pvTitle").textContent = d.title; $("#pvSub").textContent = d.subtitle;
      $("#pvSummary").innerHTML = (d.summary || []).map(([l, v]) => `<div class="card" style="padding:14px"><div class="small faint">${esc(l)}</div><div style="font-size:18px;font-weight:700">${esc(v)}</div></div>`).join("");
      $("#pvBody").innerHTML = `<div class="table-wrap"><table class="t"><thead><tr>${d.columns.map((c) => `<th class="${c.type === "money" || c.type === "int" ? "num" : ""}">${esc(c.label)}</th>`).join("")}</tr></thead><tbody>${
        d.rows.length ? d.rows.map((r) => `<tr>${d.columns.map((c, i) => `<td class="${c.type === "money" || c.type === "int" ? "num" : ""}">${fmtCell(c, r[i])}</td>`).join("")}</tr>`).join("") : `<tr><td colspan="${d.columns.length}">${App.empty("No data in this period", "Try a wider date range.")}</td></tr>`}</tbody></table></div>
        ${d.total_rows > d.rows.length ? `<p class="small faint" style="margin-top:10px">Showing the first ${d.rows.length} of ${d.total_rows} rows. Download the file for the full report.</p>` : ""}`;
      $("#dlPdf").disabled = $("#dlXlsx").disabled = false;
    } catch (e) { if (id === loading) $("#pvBody").innerHTML = App.empty("Could not build the report", e.message, "alert"); fail(e); }
  }
  async function dl(fmt, btn) {
    if (!kind || !check()) return;
    btn.classList.add("loading");
    try { await App.download("/reports/download?" + App.params({ type: kind, format: fmt, ...range() }), `${kind}_report.${fmt}`); App.toast(`${fmt.toUpperCase()} report downloaded.`); }
    catch (e) { fail(e); } finally { btn.classList.remove("loading"); }
  }
  function pick(k) { kind = k; $$("#types .rtype").forEach((c) => c.classList.toggle("active", c.dataset.k === k)); preview(); }

  api("/api/reports/types").then((types) => {
    $("#types").innerHTML = types.map((t) => `<button type="button" class="card hover rtype" data-k="${t.key}" style="text-align:left;cursor:pointer;display:flex;gap:14px;align-items:flex-start"><div class="kpi-ico c-purple">${icon(ICONS[t.key] || "file", "i-lg")}</div><div><div style="font-weight:700">${esc(t.title)}</div><div class="small muted" style="margin-top:4px">${esc(t.description)}</div></div></button>`).join("");
    $$("#types .rtype").forEach((c) => c.addEventListener("click", () => pick(c.dataset.k)));
    pick(types[0].key);
  }).catch(fail);
  setRange(30);
  $$("#quick button").forEach((b) => b.addEventListener("click", () => { $$("#quick button").forEach((x) => x.classList.toggle("active", x === b)); setRange(+b.dataset.d); preview(); }));
  ["rStart", "rEnd"].forEach((id) => $("#" + id).addEventListener("change", () => { $$("#quick button").forEach((x) => x.classList.remove("active")); preview(); }));
  $("#dlPdf").addEventListener("click", (e) => dl("pdf", e.currentTarget));
  $("#dlXlsx").addEventListener("click", (e) => dl("xlsx", e.currentTarget));
})();

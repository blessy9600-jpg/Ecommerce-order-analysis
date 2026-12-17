(function () {
  const { $, esc, api, fail } = App;
  async function submit(form, url, method, body, okMsg) {
    if (!App.valid(form)) return null;
    const btn = form.querySelector("button[type=submit]"); btn.classList.add("loading");
    try { const r = await api(url, { method, json: body }); App.toast(r.message || okMsg); return r; }
    catch (e) { App.markInvalid(form, e); fail(e); return null; } finally { btn.classList.remove("loading"); }
  }
  api("/api/profile").then((p) => {
    $("#pfUser").value = p.username; $("#pfName").value = p.full_name || ""; $("#pfEmail").value = p.email || "";
    $("#pfMeta").textContent = `Member since ${App.date(p.created_at)} · last login ${p.last_login ? App.datetime(p.last_login) : "-"}`;
    $("#stRange").value = p.default_range; $("#stRecent").value = p.recent_orders_count; $("#stTheme").value = p.theme;
  }).catch(fail);
  $("#profileForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    if (await submit(e.target, "/api/profile", "PUT", App.formData(e.target))) setTimeout(() => location.reload(), 700);
  });
  $("#pwForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const d = App.formData(e.target);
    if (d.new_password !== d.confirm_password) { App.markInvalid(e.target, { field: "confirm_password" }); return App.toast("New password and confirmation do not match.", "err"); }
    if (await submit(e.target, "/api/change-password", "POST", d)) e.target.reset();
  });
  $("#prefForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const d = App.formData(e.target); d.recent_orders_count = parseInt(d.recent_orders_count, 10);
    if (await submit(e.target, "/api/settings", "PUT", d)) {
      try { localStorage.setItem("orderpulse-theme", d.theme); } catch (x) { /* ignore */ }
      document.documentElement.dataset.theme = d.theme;
    }
  });
  api("/api/system-info").then((s) => {
    const rows = [["Application", s.app], ["Python", s.python], ["Flask", s.flask], ["pandas", s.pandas], ["Database server", s.database_server], ["Database", s.database],
      ["Gemini AI", s.gemini_configured ? `Connected (${s.gemini_model})` : "Not configured (optional)"], ["Server time", App.datetime(s.server_time)]];
    $("#sysInfo").innerHTML = `<table class="t"><tbody>${rows.map(([k, v]) => `<tr><td class="muted">${esc(k)}</td><td><b>${esc(v)}</b></td></tr>`).join("")}</tbody></table>
      <div class="small faint" style="margin:14px 0 8px">Records stored</div><div style="display:flex;flex-wrap:wrap;gap:8px">${Object.entries(s.tables).map(([k, v]) => `<span class="badge b-gray">${esc(k)}: ${v}</span>`).join("")}</div>`;
  }).catch(fail);
})();

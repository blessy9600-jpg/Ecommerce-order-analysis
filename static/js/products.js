(function () {
  const { $, $$, esc, money, num, icon, api, fail } = App;
  const state = { page: 1, q: "", category_id: "", status: "", sort: "id", dir: "asc" };
  let categories = [];

  async function loadCategories() {
    categories = await api("/api/categories");
    const sel = $("#fCat"), cur = sel.value;
    sel.innerHTML = `<option value="">All categories</option>` + categories.map((c) => `<option value="${c.id}">${esc(c.name)} (${c.product_count})</option>`).join("");
    sel.value = cur;
  }

  async function load() {
    $("#rows").innerHTML = `<tr><td colspan="8">${App.loader()}</td></tr>`;
    try {
      const d = await api("/api/products?" + App.params({ page: state.page, q: state.q, category_id: state.category_id, status: state.status, sort: state.sort, dir: state.dir }));
      $("#rows").innerHTML = d.items.length ? d.items.map(row).join("") : `<tr><td colspan="8">${App.empty("No products found", "Try different filters or add a product.", "package")}</td></tr>`;
      App.pager($("#pager"), d, (p) => { state.page = p; load(); });
      $$("#rows [data-act]").forEach((b) => b.addEventListener("click", () => act(b.dataset.act, +b.dataset.id)));
    } catch (e) { $("#rows").innerHTML = `<tr><td colspan="8">${App.empty("Could not load products", e.message, "alert")}</td></tr>`; }
  }
  const row = (p) => `<tr><td class="muted">#${p.id}</td>
    <td><div style="display:flex;gap:12px;align-items:center">${App.productImg(p)}<div><div class="cell-main">${esc(p.name)}</div><div class="cell-sub">Reorder at ${p.reorder_level}</div></div></div></td>
    <td><span class="pill">${esc(p.category)}</span></td><td><b>${money(p.price, 2)}</b><div class="cell-sub">cost ${money(p.cost_price, 2)}</div></td>
    <td><b>${num(p.stock)}</b></td><td><b>${num(p.units_sold)}</b> units<div class="cell-sub">${money(p.revenue)}</div></td><td>${App.badge(p.status)}</td>
    <td><div class="actions"><button class="btn btn-sm btn-icon" data-act="price" data-id="${p.id}" title="Update price">${icon("rupee", "i-sm")}</button>
      <button class="btn btn-sm btn-icon" data-act="edit" data-id="${p.id}" title="Edit">${icon("edit", "i-sm")}</button>
      <button class="btn btn-sm btn-icon btn-danger" data-act="delete" data-id="${p.id}" data-name="${esc(p.name)}" title="Delete">${icon("trash", "i-sm")}</button></div></td></tr>`;

  async function act(a, id) {
    try {
      if (a === "edit") openForm(await api("/api/products/" + id));
      else if (a === "price") priceModal(await api("/api/products/" + id));
      else remove(id);
    } catch (e) { fail(e); }
  }

  function priceModal(p) {
    App.modal({ title: `Update price · ${p.name}`, size: "narrow", body: `<form id="priceForm"><div class="field"><label class="req" for="newPrice">New price (₹)</label>
      <input class="input" id="newPrice" type="number" min="0.01" step="0.01" required value="${p.price}"><div class="small faint">Current price ${money(p.price, 2)} · cost ${money(p.cost_price, 2)}. Existing orders keep their original price.</div></div></form>`,
      footer: [{ label: "Cancel", close: true }, { label: "Update price", cls: "btn-primary", onClick: async (c) => {
        const f = $("#priceForm", c.el); if (!App.valid(f)) return;
        const r = await api(`/api/products/${p.id}/price`, { method: "PATCH", json: { price: $("#newPrice", c.el).value } });
        App.ok(r.message); c.close(); load(); } }] });
  }

  function openForm(p) {
    const editing = !!p; p = p || {};
    const body = `<form id="prodForm"><div class="form-grid">
      <div class="field full"><label class="req" for="pName">Product name</label><input class="input" id="pName" name="name" data-label="Product name" required maxlength="150" value="${esc(p.name || "")}"></div>
      <div class="field"><label class="req" for="pCat">Category</label><select class="select" id="pCat" name="category_id" data-label="Category" required><option value="">Select…</option>
        ${categories.map((c) => `<option value="${c.id}" ${c.id === p.category_id ? "selected" : ""}>${esc(c.name)}</option>`).join("")}</select></div>
      <div class="field"><label for="pReorder">Reorder level</label><input class="input" id="pReorder" name="reorder_level" data-label="Reorder level" type="number" min="0" step="1" value="${p.reorder_level ?? 10}"></div>
      <div class="field"><label class="req" for="pPrice">Selling price (₹)</label><input class="input" id="pPrice" name="price" data-label="Price" type="number" min="0.01" step="0.01" required value="${p.price ?? ""}"></div>
      <div class="field"><label class="req" for="pCost">Cost price (₹)</label><input class="input" id="pCost" name="cost_price" data-label="Cost price" type="number" min="0" step="0.01" required value="${p.cost_price ?? ""}"></div>
      ${editing ? `<div class="field"><label>Available stock</label><input class="input" value="${p.stock}" disabled><div class="small faint">Change stock from the Inventory page.</div></div>`
        : `<div class="field"><label for="pStock">Opening stock</label><input class="input" id="pStock" name="stock" data-label="Initial stock" type="number" min="0" step="1" value="0"></div>`}
      <div class="field"><label for="pActive">Status</label><select class="select" id="pActive" name="is_active"><option value="1" ${p.is_active !== 0 && p.is_active !== false ? "selected" : ""}>Active (can be ordered)</option><option value="0" ${p.is_active === 0 || p.is_active === false ? "selected" : ""}>Inactive</option></select></div>
      <div class="field full"><label for="pDesc">Description</label><textarea class="textarea" id="pDesc" name="description" maxlength="1000" data-label="Description" style="min-height:70px">${esc(p.description || "")}</textarea></div>
      <div class="field full"><label for="pImg">Product image (PNG, JPG, GIF or WEBP · max 2 MB)</label>
        <div style="display:flex;gap:14px;align-items:center"><div id="imgPrev">${App.productImg(p, "lg")}</div>
          <div style="flex:1"><input class="input" id="pImg" name="image" type="file" accept="image/png,image/jpeg,image/gif,image/webp" data-label="Image">
          ${p.image_url ? `<label style="display:flex;gap:8px;margin-top:8px;align-items:center" class="small"><input type="checkbox" name="remove_image" value="1"> Remove current image</label>` : ""}</div></div></div>
    </div></form>`;
    const ctl = App.modal({ title: editing ? `Edit ${p.name}` : "Add product", size: "wide", body, footer: [{ label: "Cancel", close: true },
      { label: editing ? "Save changes" : "Add product", cls: "btn-primary", onClick: async (c) => {
        const form = $("#prodForm", c.el); if (!App.valid(form)) return;
        const file = $("#pImg", form).files[0];
        if (file && file.size > 2 * 1024 * 1024) return App.toast("Image must be smaller than 2 MB.", "err");
        const fd = new FormData(form);
        if (!file) fd.delete("image");
        try { const r = await api(editing ? "/api/products/" + p.id : "/api/products", { method: editing ? "PUT" : "POST", form: fd }); App.ok(r.message); c.close(); await loadCategories(); load(); }
        catch (e) { App.markInvalid(form, e); throw e; } } }] });
    $("#pImg", ctl.el).addEventListener("change", (e) => {
      const f = e.target.files[0]; if (!f) return;
      const url = URL.createObjectURL(f); $("#imgPrev", ctl.el).innerHTML = `<img class="prod-img lg" src="${url}" alt="Preview">`;
    });
  }

  async function remove(id) {
    if (!(await App.confirm({ title: "Delete product?", message: "The product will be permanently removed. Products that already appear in orders cannot be deleted (mark them Inactive instead).", confirmLabel: "Delete", danger: true }))) return;
    try { const r = await api("/api/products/" + id, { method: "DELETE" }); App.ok(r.message); await loadCategories(); load(); } catch (e) { fail(e); }
  }

  // ------------------------------------------------------------ categories manager
  function categoriesModal() {
    const ctl = App.modal({ title: "Manage categories", size: "wide", body: `<div id="catList"></div>
      <form id="catForm" class="form-grid" style="margin-top:18px;padding-top:18px;border-top:1px solid var(--border)">
        <div class="field"><label class="req" for="cName">New category name</label><input class="input" id="cName" name="name" maxlength="80" required data-label="Category name"></div>
        <div class="field"><label for="cDesc">Description</label><input class="input" id="cDesc" name="description" maxlength="255" data-label="Description"></div>
        <div class="full"><button class="btn btn-primary" type="submit">${icon("plus", "i-sm")} Add category</button></div></form>`, footer: [{ label: "Done", close: true }] });
    const draw = () => {
      $("#catList", ctl.el).innerHTML = `<div class="table-wrap"><table class="t"><thead><tr><th>Name</th><th>Description</th><th class="num">Products</th><th></th></tr></thead><tbody>${categories.map((c) => `<tr>
        <td><input class="input" data-f="name" data-id="${c.id}" value="${esc(c.name)}" maxlength="80" aria-label="Category name"></td>
        <td><input class="input" data-f="description" data-id="${c.id}" value="${esc(c.description || "")}" maxlength="255" aria-label="Description"></td><td class="num">${c.product_count}</td>
        <td><div class="actions"><button class="btn btn-sm" data-save="${c.id}">Save</button><button class="btn btn-sm btn-danger btn-icon" data-del="${c.id}" aria-label="Delete">${icon("trash", "i-sm")}</button></div></td></tr>`).join("")}</tbody></table></div>`;
      $$("[data-save]", ctl.el).forEach((b) => b.addEventListener("click", async () => {
        const id = b.dataset.save, get = (f) => $(`[data-f="${f}"][data-id="${id}"]`, ctl.el).value;
        try { const r = await api("/api/categories/" + id, { method: "PUT", json: { name: get("name"), description: get("description") } }); App.ok(r.message); await refresh(); } catch (e) { fail(e); } }));
      $$("[data-del]", ctl.el).forEach((b) => b.addEventListener("click", async () => {
        if (!(await App.confirm({ title: "Delete category?", message: "Only empty categories can be deleted.", confirmLabel: "Delete", danger: true }))) return;
        try { const r = await api("/api/categories/" + b.dataset.del, { method: "DELETE" }); App.ok(r.message); await refresh(); } catch (e) { fail(e); } }));
    };
    const refresh = async () => { await loadCategories(); draw(); load(); };
    draw();
    $("#catForm", ctl.el).addEventListener("submit", async (e) => {
      e.preventDefault(); const f = e.target; if (!App.valid(f)) return;
      try { const r = await api("/api/categories", { method: "POST", json: App.formData(f) }); App.ok(r.message); f.reset(); await refresh(); } catch (err) { App.markInvalid(f, err); fail(err); }
    });
  }

  // ------------------------------------------------------------ filters
  const apply = () => { state.page = 1; load(); };
  $("#fQ").addEventListener("input", App.debounce((e) => { state.q = e.target.value.trim(); apply(); }));
  $("#fCat").addEventListener("change", (e) => { state.category_id = e.target.value; apply(); });
  $("#fStatus").addEventListener("change", (e) => { state.status = e.target.value; apply(); });
  $("#fClear").addEventListener("click", () => { Object.assign(state, { q: "", category_id: "", status: "", page: 1 }); ["#fQ", "#fCat", "#fStatus"].forEach((s) => ($(s).value = "")); load(); });
  $$("th.sortable").forEach((th) => th.addEventListener("click", () => { const k = th.dataset.sort; state.dir = state.sort === k && state.dir === "asc" ? "desc" : "asc"; state.sort = k; apply(); }));
  $("#newProduct").addEventListener("click", () => openForm(null));
  $("#manageCats").addEventListener("click", categoriesModal);

  const preset = App.qs("q"); if (preset) { state.q = preset; $("#fQ").value = preset; }
  loadCategories().then(load).catch(fail);
})();

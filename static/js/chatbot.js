(function () {
  const { $, esc, icon, api, fail } = App;
  const KEY = "orderpulse-chat", log = $("#log"), input = $("#msg");
  let history = [];
  try { history = JSON.parse(localStorage.getItem(KEY) || "[]"); } catch (e) { history = []; }
  const save = () => { try { localStorage.setItem(KEY, JSON.stringify(history.slice(-60))); } catch (e) { /* ignore */ } };

  // Safe markdown-lite: escape first, then add **bold**, bullets and line breaks.
  function md(text) {
    const lines = esc(text).replace(/\*\*(.+?)\*\*/g, "<b>$1</b>").split("\n");
    let html = "", inList = false;
    for (const l of lines) {
      const m = l.match(/^\s*[-•*]\s+(.*)$/);
      if (m) { if (!inList) { html += '<ul style="margin:6px 0 6px 18px">'; inList = true; } html += `<li>${m[1]}</li>`; }
      else { if (inList) { html += "</ul>"; inList = false; } html += l ? `<div>${l}</div>` : '<div style="height:6px"></div>'; }
    }
    return html + (inList ? "</ul>" : "");
  }
  const SRC = { database: "Answered from your database", gemini: "Answered by Gemini using your data", fallback: "Help" };
  function add(role, text, source, store = true) {
    const el = document.createElement("div");
    el.className = "msg " + role;
    el.innerHTML = (role === "bot" ? `<div class="bot-ava">${icon("zap")}</div>` : "") +
      `<div><div class="bubble">${role === "bot" ? md(text) : esc(text)}</div>${source && SRC[source] ? `<div class="src">${SRC[source]}</div>` : ""}</div>`;
    log.appendChild(el); log.scrollTop = log.scrollHeight;
    if (store) { history.push({ role, text, source }); save(); }
  }
  function welcome() {
    add("bot", "Hi! I'm your order assistant. I answer from your real data - sales, orders, stock, customers and delays.\nTry one of the suggestions below.", "fallback", false);
  }
  function render() { log.innerHTML = ""; if (!history.length) welcome(); history.forEach((m) => add(m.role, m.text, m.source, false)); }

  async function ask(text) {
    text = text.trim(); if (!text) return;
    add("user", text); input.value = "";
    const t = document.createElement("div");
    t.className = "msg bot"; t.innerHTML = `<div class="bot-ava">${icon("zap")}</div><div class="bubble typing"><span></span><span></span><span></span></div>`;
    log.appendChild(t); log.scrollTop = log.scrollHeight;
    $("#send").disabled = true;
    try { const r = await api("/api/chatbot", { method: "POST", json: { message: text } }); t.remove(); add("bot", r.reply, r.source); }
    catch (e) { t.remove(); add("bot", "Sorry, something went wrong: " + e.message, "fallback", false); }
    finally { $("#send").disabled = false; input.focus(); }
  }
  $("#chatForm").addEventListener("submit", (e) => { e.preventDefault(); ask(input.value); });
  $("#clearChat").addEventListener("click", async () => {
    if (!(await App.confirm({ title: "Clear chat", message: "This only removes messages stored in this browser.", confirmLabel: "Clear", danger: true }))) return;
    history = []; save(); render();
  });
  api("/api/chatbot/suggestions").then((list) => {
    $("#chips").innerHTML = list.map((s) => `<button type="button" class="chip">${esc(s)}</button>`).join("");
    App.$$(".chip").forEach((c) => c.addEventListener("click", () => ask(c.textContent)));
  }).catch(fail);
  render(); input.focus();
})();

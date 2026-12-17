/* Applies the saved theme before the page paints (prevents a dark/light flash). */
(function () {
  try {
    var saved = localStorage.getItem("orderpulse-theme");
    if (saved === "dark" || saved === "light") document.documentElement.setAttribute("data-theme", saved);
  } catch (e) { /* storage blocked - keep the server-provided theme */ }
})();

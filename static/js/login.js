(function () {
  var pw = document.getElementById("password");
  var toggle = document.getElementById("pwToggle");
  toggle.addEventListener("click", function () {
    var show = pw.type === "password";
    pw.type = show ? "text" : "password";
    toggle.innerHTML = '<svg class="i"><use href="#i-' + (show ? "eye-off" : "eye") + '"/></svg>';
    toggle.setAttribute("aria-label", show ? "Hide password" : "Show password");
  });
  document.getElementById("loginForm").addEventListener("submit", function () {
    var b = document.getElementById("loginBtn");
    b.classList.add("loading");
    b.textContent = "Signing in…";
  });
})();

// Runs before first paint (the CSP forbids inline scripts): apply the saved theme without a flash.
try {
  var t = localStorage.getItem("golpograph_theme");
  if (t !== "light" && t !== "dark") t = matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  document.documentElement.setAttribute("data-theme", t);
} catch (e) { /* storage blocked: keep the default theme */ }

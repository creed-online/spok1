/* Palette: six themes, device default (Highlighter in light, Sakura night in dark), saved in localStorage. */
(function () {
  var KEY = "hq-pal2";
  var PAL = [
    ["highlighter", "Highlighter", ["#f4f4f1", "#111111", "#9fd400", "#ff2d75"]],
    ["pico", "Pico night", ["#1d2b53", "#fff1e8", "#29adff", "#ff004d"]],
    ["gameboy", "Game Boy", ["#0f380f", "#cfe89a", "#c8f03c", "#ff8c5a"]],
    ["sakura", "Sakura night", ["#16131d", "#f3eaf0", "#5fd3c4", "#ff8fb7"]],
    ["ice", "Ice", ["#e9f1f6", "#0d1b2a", "#00a6a0", "#ff6f59"]],
    ["matcha", "Matcha", ["#e8ede0", "#1d2a22", "#7b2d6b", "#e0531f"]]
  ];
  var root = document.documentElement;
  var dark = matchMedia("(prefers-color-scheme: dark)");
  function saved() { try { return localStorage.getItem(KEY) || ""; } catch (e) { return ""; } }
  function valid(k) { return PAL.some(function (p) { return p[0] === k; }); }
  function device() { return dark.matches ? "sakura" : "highlighter"; }
  function mark(k) {
    document.querySelectorAll("[data-pals]").forEach(function (host) {
      host.querySelectorAll("button").forEach(function (b) { b.setAttribute("aria-pressed", String(b.dataset.pp === k)); });
    });
  }
  function apply(k) {
    root.dataset.pal = k;
    mark(k);
    document.dispatchEvent(new CustomEvent("hq:palette"));
  }
  var cur = saved();
  apply(valid(cur) ? cur : device());
  dark.addEventListener("change", function () { if (!valid(saved())) apply(device()); });
  document.addEventListener("DOMContentLoaded", function () {
    document.querySelectorAll("[data-pals]").forEach(function (host) {
      PAL.forEach(function (p) {
        var b = document.createElement("button");
        b.type = "button";
        b.dataset.pp = p[0];
        var sw = document.createElement("i");
        p[2].forEach(function (c) { var s = document.createElement("b"); s.style.background = c; sw.appendChild(s); });
        b.append(sw, p[1]);
        b.addEventListener("click", function () {
          try { localStorage.setItem(KEY, p[0]); } catch (e) { /* private mode */ }
          apply(p[0]);
        });
        host.appendChild(b);
      });
      var rv = host.closest(".rv");
      if (rv && rv.firstElementChild) rv.firstElementChild.addEventListener("click", function () { rv.classList.toggle("open"); });
    });
    mark(root.dataset.pal || device());
  });
})();

/* Pixel-tile agent tree (laptop), list collapse (phone), clickable table rows. */
(function () {
  var GL = {
    hub: ["..##..", ".####.", "######", "######", ".####.", "..##.."],
    code: ["##..##", "#....#", "#.##.#", "#.##.#", "#....#", "##..##"],
    check: ["......", ".....#", "....#.", "#..#..", ".##...", "......"],
    eye: ["......", ".####.", "#.##.#", "#.##.#", ".####.", "......"],
    stack: ["######", "......", "######", "......", "######", "......"]
  };
  var reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
  var wide = matchMedia("(min-width: 901px)");
  var live = [];
  var tick = 0;
  function css(n) { return getComputedStyle(document.documentElement).getPropertyValue(n).trim(); }

  function mount(host) {
    if (host.dataset.ready || !wide.matches) return;
    var data;
    try { data = JSON.parse(host.dataset.tree || ""); } catch (e) { return; }
    host.dataset.ready = "1";
    var cv = document.createElement("canvas");
    cv.setAttribute("aria-label", "Agent tree");
    host.appendChild(cv);
    var cx = cv.getContext("2d"), GW = data.gw || 128, GH = data.gh || 24, T = 12;
    var pos = {};
    data.nodes.forEach(function (n) { pos[n.id] = n; });
    function P(id) { return [Math.round(pos[id].x * GW / 100) - T / 2, pos[id].y]; }
    function px(x, y, c, u) { cx.fillStyle = c; cx.fillRect(x * u, y * u, u, u); }
    function draw() {
      if (!host.isConnected) return false;
      var u = Math.max(1, Math.floor(host.clientWidth / GW));
      cv.width = GW * u; cv.height = GH * u;
      var ink = css("--ink"), ult = css("--ult"), idle = css("--idle"), ver = css("--ver"),
          mute = css("--mute"), card = css("--card"), rule = css("--rule");
      data.edges.forEach(function (e) {
        var a = P(e[0]), b = P(e[1]);
        var ax = a[0] + T / 2, bx = b[0] + T / 2, ay = a[1] + T + 2, by = b[1] - 1, my = Math.round((ay + by) / 2), y, x;
        for (y = ay; y <= my; y++) px(ax, y, mute, u);
        for (x = Math.min(ax, bx); x <= Math.max(ax, bx); x++) px(x, my, mute, u);
        for (y = my; y <= by; y++) px(bx, y, mute, u);
      });
      data.nodes.forEach(function (n) {
        var xy = P(n.id), x = xy[0], y = xy[1];
        var edge = n.status === "running" ? ult : n.status === "failed" ? ver : n.status === "done" ? ink : idle;
        var gl = n.status === "waiting" ? idle : ink;
        var k, j;
        for (k = 0; k < T; k++) for (j = 0; j < T; j++) px(x + k, y + j, (k === 0 || j === 0 || k === T - 1 || j === T - 1) ? edge : card, u);
        (GL[n.glyph] || GL.hub).forEach(function (r, ry) {
          r.split("").forEach(function (ch, rx) { if (ch === "#") px(x + 3 + rx, y + 3 + ry, gl, u); });
        });
        if (n.status === "failed") for (k = 1; k < 4; k++) px(x + T - 1 - k, y + k, ver, u);
        if (n.status === "running") {
          var h = tick % (T + 3);
          for (k = 0; k < T; k++) px(x + k, y + T + 2, (k >= h - 3 && k < h) ? ult : rule, u);
        }
      });
      return true;
    }
    data.nodes.forEach(function (n) {
      var b = document.createElement("a");
      b.className = "sp";
      b.href = n.url;
      b.style.left = n.x + "%";
      b.style.top = ((n.y + T + 2) * 100 / GH).toFixed(2) + "%";  /* label: tile bottom + 2 grid units */
      b.style.textDecoration = "none";
      b.style.color = "inherit";
      var s = document.createElement("span"); s.textContent = n.title;
      var m = document.createElement("small"); m.textContent = n.model;
      b.append(s, m);
      host.appendChild(b);
    });
    live.push(draw);
    if (window.ResizeObserver) new ResizeObserver(draw).observe(host);
    draw();
  }

  function init(scope) {
    (scope || document).querySelectorAll("[data-tree]").forEach(mount);
  }
  document.addEventListener("DOMContentLoaded", function () { init(); });
  document.addEventListener("htmx:afterSettle", function (e) { init(e.target); });
  document.addEventListener("hq:palette", function () { live = live.filter(function (f) { return f(); }); });
  if (!reduce) {
    setInterval(function () {
      if (document.hidden) return;
      tick++;
      live = live.filter(function (f) { return f(); });
    }, 140);
  }

  document.addEventListener("click", function (e) {
    var t = e.target;
    if (!(t instanceof Element)) return;
    var tog = t.closest("[data-tog]");
    if (tog) {
      var ul = tog.nextElementSibling;
      if (ul) {
        var hide = !ul.hidden;
        ul.hidden = hide;
        var n = ul.children.length;
        tog.textContent = (hide ? "Show " : "Hide ") + n + " sub-agent" + (n === 1 ? "" : "s");
      }
      return;
    }
    var row = t.closest("tr[data-go]");
    if (row && !t.closest("a")) location.href = row.dataset.go;
  });
})();

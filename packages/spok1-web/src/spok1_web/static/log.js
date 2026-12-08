/* Live log: server-sent events with resume, attention shading, "denoise" on new lines, jump-to-latest. */
(function () {
  var reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
  var NOISE = "░▒▓█▚▞";

  function follow(L) { if (L.dataset.f !== "0") L.scrollTop = L.scrollHeight; }

  function jumpPill(L) {
    var j = L.nextElementSibling;
    if (!j || !j.classList.contains("jump")) {
      j = document.createElement("button");
      j.type = "button";
      j.className = "jump";
      j.textContent = "↓ Jump to latest";
      j.hidden = true;
      L.after(j);
      j.addEventListener("click", function () {
        L.dataset.f = "1";
        L.scrollTo({ top: L.scrollHeight, behavior: reduce ? "auto" : "smooth" });
        j.hidden = true;
      });
    }
    L.addEventListener("scroll", function () {
      var at = L.scrollHeight - L.scrollTop - L.clientHeight < 24;
      L.dataset.f = at ? "1" : "0";
      j.hidden = at;
    });
  }

  /* wrap each word in a span whose background shows how much the agent weighed it */
  function shade(textEl, animate) {
    var text = textEl.textContent || "";
    textEl.textContent = "";
    var spans = text.split(" ").map(function (w, k) {
      var s = document.createElement("span");
      s.dataset.w = w;
      s.style.background = "color-mix(in srgb, var(--ult) " + Math.round(((w.length * 7 + k * 13) % 10) * 3.5) + "%, transparent)";
      s.textContent = w;
      textEl.append(s, " ");
      return s;
    });
    if (!animate || reduce) return;
    var st = 0;
    (function step() {
      spans.forEach(function (s) {
        var w = s.dataset.w || "";
        s.textContent = w.split("").map(function (c, j) { return j < w.length * st / 8 ? c : NOISE[(j + st) % NOISE.length]; }).join("");
      });
      if (st++ < 8) setTimeout(step, 45);
    })();
  }

  function addLine(L, d) {
    var empty = document.querySelector("[data-empty]");
    if (empty) empty.remove();
    var p = document.createElement("p");
    if (d.cls) p.className = d.cls;
    p.dataset.seq = String(d.seq);
    var t = document.createElement("span"), m = document.createElement("span");
    t.textContent = d.t;
    m.textContent = d.text;
    p.append(t, m);
    L.append(p);
    shade(m, true);
    follow(L);
  }

  function setStatus(d) {
    document.querySelectorAll("[data-live-status]").forEach(function (el) { el.textContent = d.label; });
    document.querySelectorAll("[data-stat=turns]").forEach(function (el) { el.textContent = String(d.turns); });
    document.querySelectorAll("[data-stat=tokens]").forEach(function (el) {
      el.textContent = d.tokens >= 1000 ? Math.round(d.tokens / 1000) + "k" : String(d.tokens);
    });
  }

  function init(L) {
    var last = parseInt(L.dataset.last || "-1", 10);
    if (isNaN(last)) last = -1;
    L.dataset.f = "1";
    L.querySelectorAll("p > span:last-child").forEach(function (m) { shade(m, false); });
    jumpPill(L);
    follow(L);
    var url = L.dataset.stream;
    if (!url || !window.EventSource) return;
    var es = null, timer = 0;
    function open() {
      timer = 0;
      es = new EventSource(url + "?after=" + last);
      es.addEventListener("line", function (e) {
        var d = JSON.parse(e.data);
        if (d.seq <= last) return;  /* never repeat a line after a reconnect (seq only ever grows) */
        last = d.seq;
        addLine(L, d);
      });
      es.addEventListener("status", function (e) { setStatus(JSON.parse(e.data)); });
      es.addEventListener("end", function () {
        es.close();
        timer = setTimeout(open, 30000);  /* a finished agent may be resumed: look again later */
      });
    }
    open();
    window.addEventListener("pagehide", function () { if (es) es.close(); if (timer) clearTimeout(timer); });
  }

  document.addEventListener("DOMContentLoaded", function () {
    document.querySelectorAll("[data-live]").forEach(init);
  });
})();

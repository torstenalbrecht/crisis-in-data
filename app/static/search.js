// Ortssuche: Vorschlaege beim Tippen (/api/orte). Ohne JavaScript funktioniert das Formular als normale Suche.
(function () {
  "use strict";
  var input = document.getElementById("ps-q");
  if (input) {
    var list = document.getElementById("ps-list");
    var api = input.getAttribute("data-api");
    var timer = null, last = "", active = -1;

    function close() { list.hidden = true; list.innerHTML = ""; active = -1; input.setAttribute("aria-expanded", "false"); }
    function items() { return list.querySelectorAll("a"); }
    function mark(i) {
      var a = items();
      if (!a.length) return;
      active = (i + a.length) % a.length;
      for (var k = 0; k < a.length; k++) a[k].setAttribute("aria-selected", k === active ? "true" : "false");
      a[active].focus();
    }
    function render(rows) {
      list.innerHTML = "";
      if (!rows.length) { close(); return; }
      rows.forEach(function (r) {
        var li = document.createElement("li"), a = document.createElement("a");
        li.setAttribute("role", "option");
        a.href = r.url;
        a.textContent = r.name;
        if (r.context) {
          var s = document.createElement("span");
          s.className = "meta";
          s.textContent = " " + r.context;
          a.appendChild(s);
        }
        li.appendChild(a);
        list.appendChild(li);
      });
      list.hidden = false;
      input.setAttribute("aria-expanded", "true");
    }
    function lookup() {
      var q = input.value.trim();
      if (q === last) return;
      last = q;
      if (q.length < 2) { close(); return; }
      fetch(api + (api.indexOf("?") < 0 ? "?" : "&") + "q=" + encodeURIComponent(q), { headers: { Accept: "application/json" } })
        .then(function (r) { return r.ok ? r.json() : []; })
        .then(function (rows) { if (input.value.trim() === q) render(rows); })
        .catch(close);
    }
    input.addEventListener("input", function () { clearTimeout(timer); timer = setTimeout(lookup, 180); });
    input.addEventListener("keydown", function (e) {
      if (e.key === "ArrowDown" && !list.hidden) { e.preventDefault(); mark(0); }
      if (e.key === "Escape") close();
    });
    list.addEventListener("keydown", function (e) {
      if (e.key === "ArrowDown") { e.preventDefault(); mark(active + 1); }
      if (e.key === "ArrowUp") { e.preventDefault(); if (active <= 0) { input.focus(); active = -1; } else mark(active - 1); }
      if (e.key === "Escape") { close(); input.focus(); }
    });
    document.addEventListener("click", function (e) { if (!e.target.closest(".placesearch")) close(); });
  }

})();

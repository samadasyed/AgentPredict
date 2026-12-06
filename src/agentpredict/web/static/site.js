// Progressive enhancement only: every page is complete without this file.
(function () {
  "use strict";

  // Theme toggle: OS preference by default, an explicit choice is remembered.
  var root = document.documentElement;
  try {
    var saved = localStorage.getItem("theme");
    if (saved === "light" || saved === "dark") root.setAttribute("data-theme", saved);
  } catch (e) { /* storage unavailable: follow the OS */ }
  var toggle = document.getElementById("theme-toggle");
  if (toggle) {
    toggle.hidden = false;
    toggle.addEventListener("click", function () {
      var dark = root.getAttribute("data-theme")
        ? root.getAttribute("data-theme") === "dark"
        : window.matchMedia("(prefers-color-scheme: dark)").matches;
      var next = dark ? "light" : "dark";
      root.setAttribute("data-theme", next);
      try { localStorage.setItem("theme", next); } catch (e) { /* ignore */ }
    });
  }

  // Chart hover: a crosshair that snaps to the nearest bout, one tooltip.
  document.querySelectorAll(".chart-wrap[data-hover]").forEach(function (wrap) {
    var points;
    try { points = JSON.parse(wrap.getAttribute("data-hover")); } catch (e) { return; }
    if (!points || !points.length) return;
    var svg = wrap.querySelector("svg");
    var line = wrap.querySelector(".crosshair");
    var dot = wrap.querySelector(".focus");
    var tip = wrap.querySelector(".tooltip");
    var index = points.length - 1;

    function show(i) {
      index = Math.max(0, Math.min(points.length - 1, i));
      var p = points[index];
      var width = svg.getBoundingClientRect().width;
      var x = (p.x / 100) * width;
      line.setAttribute("x1", x); line.setAttribute("x2", x);
      dot.setAttribute("cx", x); dot.setAttribute("cy", p.y);
      tip.textContent = "";
      var value = document.createElement("b");
      value.textContent = p.v;
      tip.appendChild(value);
      tip.appendChild(document.createTextNode(p.t));
      tip.hidden = false;
      var half = tip.offsetWidth / 2;
      var inset = svg.getBoundingClientRect().left - wrap.getBoundingClientRect().left;
      tip.style.left = inset + Math.max(half - inset, Math.min(width - half, x)) + "px";
      tip.style.top = Math.max(tip.offsetHeight + 4, p.y - 10) + "px";
      wrap.classList.add("on");
    }
    function hide() { wrap.classList.remove("on"); tip.hidden = true; }

    wrap.addEventListener("pointermove", function (event) {
      var box = svg.getBoundingClientRect();
      var at = ((event.clientX - box.left) / box.width) * 100;
      var best = 0;
      for (var i = 1; i < points.length; i++) {
        if (Math.abs(points[i].x - at) < Math.abs(points[best].x - at)) best = i;
      }
      show(best);
    });
    wrap.addEventListener("pointerleave", hide);
    wrap.addEventListener("focus", function () { show(index); });
    wrap.addEventListener("blur", hide);
    wrap.addEventListener("keydown", function (event) {
      if (event.key === "ArrowLeft") { show(index - 1); event.preventDefault(); }
      if (event.key === "ArrowRight") { show(index + 1); event.preventDefault(); }
    });
  });
})();

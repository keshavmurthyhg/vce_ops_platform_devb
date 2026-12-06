// Ops Platform Help Center — client-side nav search filter (no server).
(function () {
  // Every nav click is a full page load (this is a static multi-page site,
  // not a SPA) — with no scroll-position handling, the sidebar always
  // re-renders scrolled to the very top, so a currently-active link further
  // down the list (e.g. "Word Compare") silently scrolls out of view. That
  // reads as "the list jumps/scrolls up" the instant you land on the new
  // page. Fix: jump the sidebar to the active link before the user notices,
  // with no smooth/animated scrolling (none is configured in the CSS, so
  // this is an instant position-set, not a visible scroll).
  var active = document.querySelector(".hc-nav-group li a.active");
  if (active) {
    active.scrollIntoView({ block: "center" });
  }

  var input = document.getElementById("hc-search-input");
  if (!input) return;
  input.addEventListener("input", function () {
    var q = input.value.trim().toLowerCase();
    document.querySelectorAll(".hc-nav-group li").forEach(function (li) {
      var link = li.querySelector("a");
      var title = link ? (link.getAttribute("data-title") || link.textContent.toLowerCase()) : "";
      li.classList.toggle("hc-hidden", q.length > 0 && title.indexOf(q) === -1);
    });
    document.querySelectorAll(".hc-nav-group").forEach(function (group) {
      var anyVisible = Array.from(group.querySelectorAll("li")).some(function (li) {
        return !li.classList.contains("hc-hidden");
      });
      group.style.display = anyVisible ? "" : "none";
    });
  });
})();

/* Adds the reveal-on-scroll hook before first paint, with a safety fallback
   in case the main app script fails to load. */
(function () {
  "use strict";
  var root = document.documentElement;
  root.classList.add("js");
  window.__nexlogRevealTimer = window.setTimeout(function () {
    if (!window.__nexlogReady) {
      root.classList.add("reveal-fallback");
    }
  }, 1800);
})();

/* NEXLOG control room runtime: confirm dialog, password toggles, flash toasts. */
(function () {
  "use strict";

  /* Confirmation dialog for destructive POST forms. */
  var dialog = document.getElementById("admin-confirm");
  var pendingForm = null;

  document.addEventListener("submit", function (event) {
    var form = event.target;
    if (!(form instanceof HTMLFormElement)) return;
    if (form.getAttribute("method") && form.getAttribute("method").toLowerCase() !== "post") return;

    var message = form.getAttribute("data-confirm");
    if (!message) return;

    if (form.dataset.confirmed === "1") {
      delete form.dataset.confirmed;
      return;
    }

    if (!dialog || typeof dialog.showModal !== "function") {
      if (!window.confirm(message)) event.preventDefault();
      return;
    }

    event.preventDefault();
    pendingForm = form;

    var copy = dialog.querySelector("[data-confirm-message]");
    if (copy) copy.textContent = message;

    var ok = dialog.querySelector("[data-confirm-ok]");
    if (ok) ok.textContent = form.getAttribute("data-confirm-label") || "Delete";

    dialog.returnValue = "";
    dialog.showModal();
  });

  if (dialog) {
    dialog.addEventListener("close", function () {
      if (dialog.returnValue === "confirm" && pendingForm) {
        var form = pendingForm;
        pendingForm = null;
        form.dataset.confirmed = "1";
        form.submit();
      } else {
        pendingForm = null;
      }
    });

    dialog.addEventListener("click", function (event) {
      if (event.target === dialog) {
        dialog.close("cancel");
      }
    });
  }

  /* Password visibility toggles. */
  var toggles = document.querySelectorAll("[data-toggle-password]");
  Array.prototype.forEach.call(toggles, function (button) {
    button.addEventListener("click", function () {
      var wrap = button.closest(".input-icon");
      var input = wrap ? wrap.querySelector("input") : null;
      if (!input) return;
      var show = input.type === "password";
      input.type = show ? "text" : "password";
      button.setAttribute("aria-label", show ? "Hide password" : "Show password");
      button.setAttribute("title", show ? "Hide password" : "Show password");
      button.setAttribute("aria-pressed", String(show));
      input.focus({ preventScroll: true });
    });
  });

  /* Flash messages. */
  var flashes = document.querySelectorAll("[data-admin-flash]");
  Array.prototype.forEach.call(flashes, function (flash) {
    var timer = null;

    function dismiss() {
      if (!flash.isConnected) return;
      window.clearTimeout(timer);
      flash.classList.add("is-leaving");
      window.setTimeout(function () {
        if (flash.parentNode) flash.parentNode.removeChild(flash);
      }, 260);
    }

    function schedule() {
      window.clearTimeout(timer);
      timer = window.setTimeout(dismiss, 7000);
    }

    var close = flash.querySelector("[data-dismiss-flash]");
    if (close) close.addEventListener("click", dismiss);
    flash.addEventListener("mouseenter", function () { window.clearTimeout(timer); });
    flash.addEventListener("mouseleave", schedule);
    schedule();
  });
})();

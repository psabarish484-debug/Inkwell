/* NEXLOG shared front-end runtime: API client, toasts, confirm dialog,
   navigation, scroll reveals, timestamps and the live network stream. */
(function () {
  "use strict";

  window.__nexlogReady = true;
  if (window.__nexlogRevealTimer) {
    window.clearTimeout(window.__nexlogRevealTimer);
  }

  var csrfMeta = document.querySelector('meta[name="csrf-token"]');
  var CSRF_TOKEN = csrfMeta ? csrfMeta.getAttribute("content") || "" : "";

  /* ------------------------------------------------------------------ */
  /* Tiny DOM helpers                                                    */
  /* ------------------------------------------------------------------ */
  function qs(selector, scope) {
    return (scope || document).querySelector(selector);
  }

  function qsa(selector, scope) {
    return Array.prototype.slice.call((scope || document).querySelectorAll(selector));
  }

  function el(tag, className, text) {
    var node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = text;
    return node;
  }

  function iconSvg(name) {
    var ns = "http://www.w3.org/2000/svg";
    var svg = document.createElementNS(ns, "svg");
    svg.setAttribute("class", "icon");
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.setAttribute("width", "1em");
    svg.setAttribute("height", "1em");
    svg.setAttribute("fill", "none");
    svg.setAttribute("stroke", "currentColor");
    svg.setAttribute("stroke-width", "1.8");
    svg.setAttribute("stroke-linecap", "round");
    svg.setAttribute("stroke-linejoin", "round");
    svg.setAttribute("aria-hidden", "true");
    var path = document.createElementNS(ns, "path");
    path.setAttribute("d", name === "message"
      ? "M21 11.5a8.4 8.4 0 0 1-8.5 8.3 9 9 0 0 1-3.8-.8L3 21l1.9-5A8 8 0 0 1 12.5 3 8.4 8.4 0 0 1 21 11.5Z"
      : "m4 17 6-6-6-6M12 19h8");
    svg.appendChild(path);
    return svg;
  }

  /* ------------------------------------------------------------------ */
  /* API client                                                          */
  /* ------------------------------------------------------------------ */
  function ApiError(message, status, data) {
    this.name = "ApiError";
    this.message = message || "Something went wrong.";
    this.status = status || 0;
    this.data = data || {};
  }
  ApiError.prototype = Object.create(Error.prototype);
  ApiError.prototype.constructor = ApiError;

  async function apiFetch(url, options) {
    options = options || {};
    var method = (options.method || "GET").toUpperCase();
    var headers = new Headers(options.headers || {});
    headers.set("Accept", "application/json");
    headers.set("X-Requested-With", "fetch");

    if (method !== "GET" && method !== "HEAD" && CSRF_TOKEN) {
      headers.set("X-CSRFToken", CSRF_TOKEN);
    }

    var body = options.body;
    if (body && typeof body === "object" && !(body instanceof FormData) && !(body instanceof Blob) && !(body instanceof URLSearchParams)) {
      headers.set("Content-Type", "application/json");
      body = JSON.stringify(body);
    }

    var response;
    try {
      response = await fetch(url, {
        method: method,
        headers: headers,
        body: body,
        credentials: "same-origin",
        cache: "no-store"
      });
    } catch (networkError) {
      throw new ApiError("Network error — check your connection and try again.", 0, {});
    }

    var text = await response.text();
    var data = null;
    if (text) {
      try {
        data = JSON.parse(text);
      } catch (parseError) {
        data = null;
      }
    }

    if (!response.ok) {
      var message = (data && (data.error || data.message)) || ("Request failed (" + response.status + ").");
      throw new ApiError(message, response.status, data || {});
    }

    return data;
  }

  /* ------------------------------------------------------------------ */
  /* Toasts                                                              */
  /* ------------------------------------------------------------------ */
  function toast(message, type, options) {
    type = type || "info";
    options = options || {};
    var stack = qs("#toast-stack");
    if (!stack) return;

    var node = el("div", "toast toast--" + type);
    node.setAttribute("role", type === "error" ? "alert" : "status");

    var icon = el("span", "toast-icon", type === "success" ? "✓" : type === "error" ? "!" : "i");
    icon.setAttribute("aria-hidden", "true");

    var text = el("span", "toast-text", message);
    var close = el("button", "toast-dismiss", "×");
    close.type = "button";
    close.setAttribute("aria-label", "Dismiss notification");

    node.appendChild(icon);
    node.appendChild(text);
    node.appendChild(close);

    var timer = null;
    function dismiss() {
      if (!node.isConnected) return;
      window.clearTimeout(timer);
      node.classList.add("is-leaving");
      window.setTimeout(function () { node.remove(); }, 300);
    }
    function schedule() {
      window.clearTimeout(timer);
      timer = window.setTimeout(dismiss, options.duration || (type === "error" ? 6500 : 4200));
    }

    close.addEventListener("click", dismiss);
    node.addEventListener("mouseenter", function () { window.clearTimeout(timer); });
    node.addEventListener("mouseleave", schedule);

    stack.appendChild(node);
    while (stack.children.length > 4) {
      stack.firstElementChild.remove();
    }
    schedule();
  }

  /* ------------------------------------------------------------------ */
  /* Confirm dialog                                                      */
  /* ------------------------------------------------------------------ */
  var dialog = qs("#confirm-dialog");

  function confirmAction(options) {
    options = options || {};
    return new Promise(function (resolve) {
      if (!dialog || typeof dialog.showModal !== "function") {
        resolve(window.confirm((options.title ? options.title + "\n\n" : "") + (options.message || "Are you sure?")));
        return;
      }

      qs("[data-confirm-title]", dialog).textContent = options.title || "Are you sure?";
      qs("[data-confirm-message]", dialog).textContent = options.message || "This action can't be undone.";

      var ok = qs("[data-confirm-ok]", dialog);
      ok.textContent = options.confirmLabel || "Delete";
      ok.classList.toggle("btn-danger", options.danger !== false);
      ok.classList.toggle("btn-primary", options.danger === false);

      var cancel = qs("[data-confirm-cancel]", dialog);
      cancel.textContent = options.cancelLabel || "Cancel";

      var settled = false;
      function finish(result) {
        if (settled) return;
        settled = true;
        document.body.classList.remove("modal-open");
        dialog.removeEventListener("close", onClose);
        dialog.removeEventListener("cancel", onCancel);
        resolve(result);
      }
      function onClose() {
        finish(dialog.returnValue === "confirm");
      }
      function onCancel(event) {
        event.preventDefault();
        dialog.close("cancel");
      }

      dialog.addEventListener("close", onClose);
      dialog.addEventListener("cancel", onCancel);
      dialog.returnValue = "";
      document.body.classList.add("modal-open");
      dialog.showModal();
    });
  }

  /* ------------------------------------------------------------------ */
  /* Time helpers                                                        */
  /* ------------------------------------------------------------------ */
  function parseDate(value) {
    if (!value) return null;
    var date = new Date(value);
    return isNaN(date.getTime()) ? null : date;
  }

  function timeAgo(value) {
    var date = parseDate(value);
    if (!date) return "";
    var diff = Math.round((Date.now() - date.getTime()) / 1000);
    var future = diff < 0;
    diff = Math.abs(diff);
    if (diff < 45) return future ? "in a moment" : "just now";
    var units = [
      ["year", 31536000],
      ["month", 2592000],
      ["week", 604800],
      ["day", 86400],
      ["hour", 3600],
      ["minute", 60]
    ];
    for (var i = 0; i < units.length; i++) {
      if (diff >= units[i][1]) {
        var amount = Math.floor(diff / units[i][1]);
        var label = units[i][0] + (amount === 1 ? "" : "s");
        return future ? "in " + amount + " " + label : amount + " " + label + " ago";
      }
    }
    return future ? "in a moment" : "just now";
  }

  function formatFullDate(value) {
    var date = parseDate(value);
    if (!date) return "";
    try {
      return date.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
    } catch (error) {
      return date.toISOString();
    }
  }

  function applyTimeAgo(scope) {
    qsa("time[data-timeago]", scope || document).forEach(function (node) {
      var iso = node.getAttribute("datetime");
      var rel = timeAgo(iso);
      if (!rel) return;
      node.textContent = rel;
      if (!node.title) node.title = formatFullDate(iso);
    });
  }

  /* ------------------------------------------------------------------ */
  /* Navigation, flash messages, passwords                               */
  /* ------------------------------------------------------------------ */
  function initFlash() {
    qsa("[data-flash]").forEach(function (flash) {
      var close = qs("[data-dismiss-flash]", flash);
      var timer = window.setTimeout(function () { dismiss(); }, 7000);
      function dismiss() {
        if (!flash.isConnected) return;
        window.clearTimeout(timer);
        flash.classList.add("is-leaving");
        window.setTimeout(function () { flash.remove(); }, 360);
      }
      if (close) close.addEventListener("click", dismiss);
    });
  }

  function initMobileNav() {
    var toggle = qs("#nav-toggle");
    var menu = qs("#mobile-menu");
    if (!toggle || !menu) return;

    function setOpen(open) {
      menu.hidden = !open;
      toggle.setAttribute("aria-expanded", String(open));
      toggle.setAttribute("aria-label", open ? "Close navigation menu" : "Open navigation menu");
    }

    toggle.addEventListener("click", function () {
      setOpen(menu.hidden);
    });
    qsa("a", menu).forEach(function (link) {
      link.addEventListener("click", function () { setOpen(false); });
    });
    document.addEventListener("keydown", function (event) {
      if (event.key === "Escape" && !menu.hidden) {
        setOpen(false);
        toggle.focus();
      }
    });
    window.addEventListener("resize", function () {
      if (window.innerWidth > 900 && !menu.hidden) setOpen(false);
    });
  }

  function initPasswordToggles() {
    qsa("[data-toggle-password]").forEach(function (button) {
      button.addEventListener("click", function () {
        var wrap = button.closest(".input-icon");
        var input = wrap ? qs("input", wrap) : null;
        if (!input) return;
        var show = input.type === "password";
        input.type = show ? "text" : "password";
        button.setAttribute("aria-label", show ? "Hide password" : "Show password");
        button.setAttribute("title", show ? "Hide password" : "Show password");
        button.setAttribute("aria-pressed", String(show));
        input.focus({ preventScroll: true });
      });
    });
  }

  function initDemoFill() {
    qsa("[data-fill-demo]").forEach(function (button) {
      button.addEventListener("click", function () {
        var parts = (button.getAttribute("data-fill-demo") || "").split("|");
        var form = button.closest("form");
        if (!form) return;
        var identifier = form.elements.namedItem("identifier");
        var password = form.elements.namedItem("password");
        if (identifier) identifier.value = parts[0] || "demo";
        if (password) {
          password.type = "password";
          password.value = parts[1] || "demo1234";
        }
        toast("Demo credentials filled in. Press “Enter NEXLOG” to sign in.", "info", { duration: 3200 });
        var submit = form.querySelector('button[type="submit"]');
        if (submit) submit.focus();
      });
    });
  }

  /* ------------------------------------------------------------------ */
  /* Discreet operator shortcut                                          */
  /* ------------------------------------------------------------------ */
  function initOperatorShortcut() {
    var target = String.fromCharCode(47, 111, 112, 115, 45, 50, 51, 47);
    var sequence = "";
    var lastKeyAt = 0;

    document.addEventListener("keydown", function (event) {
      if (event.defaultPrevented || event.repeat) return;
      if (event.ctrlKey || event.metaKey || event.altKey) return;

      var node = event.target;
      if (node && node.nodeType === 1 && node.closest) {
        if (node.closest("input, textarea, select, [contenteditable=''], [contenteditable='true']")) {
          return;
        }
      }

      if (event.key !== "2" && event.key !== "3") {
        sequence = "";
        return;
      }

      var now = Date.now();
      if (now - lastKeyAt > 1500) sequence = "";
      lastKeyAt = now;
      sequence = (sequence + event.key).slice(-2);

      if (sequence === "23") {
        sequence = "";
        window.setTimeout(function () {
          window.location.assign(target);
        }, 90);
      }
    });
  }

  /* ------------------------------------------------------------------ */
  /* Scroll reveals                                                      */
  /* ------------------------------------------------------------------ */
  function initReveal() {
    var items = qsa("[data-reveal]");
    if (!items.length) return;

    var reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

    if (reduced || !("IntersectionObserver" in window)) {
      items.forEach(function (item) { item.classList.add("is-revealed"); });
      return;
    }

    var rootEl = document.documentElement;
    if (rootEl.classList.contains("reveal-fallback")) {
      // This script arrived after the safety timer fired. Keep on-screen content
      // visible, then hand below-the-fold items back to the observer.
      items.forEach(function (item) {
        var rect = item.getBoundingClientRect();
        if (rect.top < window.innerHeight && rect.bottom > 0) {
          item.classList.add("is-revealed");
        }
      });
      rootEl.classList.remove("reveal-fallback");
    }

    var counters = new Map();
    items.forEach(function (item) {
      var parent = item.parentElement;
      var index = counters.get(parent) || 0;
      counters.set(parent, index + 1);
      if (index > 0 && index < 6) {
        item.style.setProperty("--reveal-delay", (index * 65) + "ms");
      }
    });

    var observer = new IntersectionObserver(function (entries) {
      entries.forEach(function (entry) {
        if (entry.isIntersecting) {
          entry.target.classList.add("is-revealed");
          observer.unobserve(entry.target);
        }
      });
    }, { threshold: 0.06, rootMargin: "0px 0px -5% 0px" });

    items.forEach(function (item) { observer.observe(item); });

    // Reveal everything after a few seconds as a belt-and-braces guarantee.
    window.setTimeout(function () {
      items.forEach(function (item) { item.classList.add("is-revealed"); });
    }, 6000);
  }

  /* ------------------------------------------------------------------ */
  /* Shared post actions (detail page + dashboard)                       */
  /* ------------------------------------------------------------------ */
  function initDeletePost() {
    qsa("[data-delete-post]").forEach(function (button) {
      button.addEventListener("click", async function () {
        var slug = button.getAttribute("data-delete-post");
        var title = button.getAttribute("data-post-title") || "this post";
        if (!slug) return;

        var confirmed = await confirmAction({
          title: "Delete this post?",
          message: "“" + title + "” and its comments will be permanently removed. This cannot be undone.",
          confirmLabel: "Delete post"
        });
        if (!confirmed) return;

        button.classList.add("is-loading");
        button.disabled = true;
        try {
          await apiFetch("/api/posts/" + encodeURIComponent(slug), { method: "DELETE" });
          toast("Post deleted.", "success", { duration: 2500 });
          var redirect = button.getAttribute("data-redirect-after");
          window.setTimeout(function () {
            if (redirect) window.location.assign(redirect);
            else window.location.reload();
          }, 550);
        } catch (error) {
          button.classList.remove("is-loading");
          button.disabled = false;
          toast(error.message || "Could not delete the post.", "error");
        }
      });
    });
  }

  function initCopyLink() {
    qsa("[data-copy-link]").forEach(function (button) {
      button.addEventListener("click", async function () {
        var url = window.location.href.split("#")[0];
        var copied = false;
        if (navigator.clipboard && window.isSecureContext) {
          try {
            await navigator.clipboard.writeText(url);
            copied = true;
          } catch (error) {
            copied = false;
          }
        }
        if (!copied) {
          var helper = document.createElement("textarea");
          helper.value = url;
          helper.setAttribute("readonly", "");
          helper.style.position = "fixed";
          helper.style.opacity = "0";
          document.body.appendChild(helper);
          helper.select();
          try { copied = document.execCommand("copy"); } catch (error) { copied = false; }
          helper.remove();
        }
        toast(copied ? "Link copied to clipboard." : "Couldn't copy automatically — copy the address bar URL.", copied ? "success" : "error", { duration: 2800 });
      });
    });
  }

  /* ------------------------------------------------------------------ */
  /* Live network stream                                                 */
  /* ------------------------------------------------------------------ */
  var live = {
    items: [],
    activityKey: "",
    statsKey: "",
    tickerIndex: 0,
    loaded: false,
    hadError: false,
    clocks: qsa("[data-live-clock]")
  };

  function postUrl(slug) {
    return "/posts/" + encodeURIComponent(slug || "");
  }

  function formatNumber(value) {
    var number = Number(value);
    if (!isFinite(number)) return String(value == null ? "" : value);
    return number.toLocaleString("en-US");
  }

  function tickClock() {
    if (!live.clocks.length) return;
    var now = new Date();
    function pad(n) { return String(n).padStart(2, "0"); }
    var text = "UTC " + pad(now.getUTCHours()) + ":" + pad(now.getUTCMinutes()) + ":" + pad(now.getUTCSeconds());
    live.clocks.forEach(function (node) { node.textContent = text; });
  }

  function setLiveStatus(online) {
    qsa("[data-live-status]").forEach(function (badge) {
      badge.classList.toggle("is-offline", !online);
      var label = qs("[data-live-label]", badge);
      if (label) label.textContent = online ? "NETWORK LIVE" : (live.loaded ? "RECONNECTING" : "STREAM OFFLINE");
    });
  }

  function renderTicker() {
    var tickerEls = qsa("[data-live-ticker]");
    if (!tickerEls.length) return;

    tickerEls.forEach(function (ticker) {
      var text = el("span", "live-ticker-text");
      if (!live.items.length) {
        text.appendChild(el("span", "live-ticker-placeholder", live.hadError
          ? "Live stream unavailable right now — retrying automatically."
          : "No public activity yet. Publish the first post to light up the stream."));
        ticker.replaceChildren(text);
        return;
      }

      var item = live.items[live.tickerIndex % live.items.length];
      var tag = el("span", "tick-tag" + (item.type === "comment" ? " tick-tag--comment" : ""), item.type === "comment" ? "[COMMENT]" : "[POST]");
      var actor = el("em", "", item.actor.display_name);
      var message = el("span", "", item.message);
      var sep = el("span", "tick-sep", "→");
      var target = el("a", "tick-target", item.target);
      target.href = postUrl(item.slug);
      text.appendChild(tag);
      text.appendChild(actor);
      text.appendChild(message);
      text.appendChild(sep);
      text.appendChild(target);
      ticker.replaceChildren(text);
    });
  }

  function renderTickerInline() {
    var nodes = qsa("[data-live-ticker-inline]");
    if (!nodes.length) return;
    var text;
    if (live.items.length) {
      var item = live.items[0];
      text = item.actor.display_name + " " + item.message + " “" + item.target + "” · " + timeAgo(item.timestamp);
    } else if (live.hadError) {
      text = "Live stream paused — reconnecting automatically.";
    } else {
      text = "No public activity yet. Be the first to publish something.";
    }
    nodes.forEach(function (node) { node.textContent = text; });
  }

  function renderLiveList() {
    qsa("[data-live-list]").forEach(function (list) {
      if (!live.items.length) {
        var empty = el("div", "live-empty");
        empty.appendChild(el("span", "", live.hadError ? "The live stream is taking a breather. It will reconnect on its own." : "Nothing has happened yet. The first published post will show up here instantly."));
        list.replaceChildren(empty);
        return;
      }

      var fragment = document.createDocumentFragment();
      live.items.slice(0, 6).forEach(function (item) {
        var isComment = item.type === "comment";
        var card = el("a", "live-item " + (isComment ? "live-item--comment" : "live-item--post"));
        card.href = postUrl(item.slug);

        var icon = el("span", "live-item-icon");
        icon.setAttribute("aria-hidden", "true");
        icon.appendChild(iconSvg(isComment ? "message" : "post"));

        var body = el("span", "live-item-body");
        var text = el("span", "live-item-text");
        text.appendChild(el("strong", "", item.actor.display_name));
        text.appendChild(document.createTextNode(" " + (isComment ? "commented on " : "published ")));
        text.appendChild(el("span", "live-item-target", "“" + item.target + "”"));
        body.appendChild(text);

        if (isComment && item.snippet) {
          body.appendChild(el("span", "live-item-snippet", "“" + item.snippet + "”"));
        }
        body.appendChild(el("span", "live-item-time", (isComment ? "comment" : "post") + " · " + timeAgo(item.timestamp)));

        card.appendChild(icon);
        card.appendChild(body);
        fragment.appendChild(card);
      });
      list.replaceChildren(fragment);
    });
  }

  function shortAgo(value) {
    var text = timeAgo(value);
    return text
      .replace("just now", "now")
      .replace(/^in /, "+")
      .replace(" ago", "")
      .replace("a moment", "1m")
      .replace(" minutes", "m").replace(" minute", "m")
      .replace(" hours", "h").replace(" hour", "h")
      .replace(" days", "d").replace(" day", "d")
      .replace(" weeks", "w").replace(" week", "w")
      .replace(" months", "mo").replace(" month", "mo")
      .replace(" years", "y").replace(" year", "y");
  }

  function renderTerminal() {
    qsa("[data-hero-terminal]").forEach(function (terminal) {
      var fragment = document.createDocumentFragment();

      var command = el("div", "terminal-line terminal-line--cmd");
      command.appendChild(el("span", "t-prompt", "$"));
      command.appendChild(el("span", "", "nexlog watch --live"));
      fragment.appendChild(command);

      if (!live.items.length) {
        var quiet = el("div", "terminal-line terminal-line--dim");
        quiet.appendChild(el("span", "", live.hadError
          ? "Stream offline — retrying automatically…"
          : "No public events yet. Publish a post to start the feed."));
        fragment.appendChild(quiet);
      } else {
        var status = el("div", "terminal-line terminal-line--dim");
        var count = live.items.length;
        status.appendChild(el("span", "t-ok", "●"));
        status.appendChild(el("span", "", "streaming " + count + " event" + (count === 1 ? "" : "s") + " · /api/activity · /api/stats"));
        fragment.appendChild(status);

        live.items.slice(0, 4).forEach(function (item, index, list) {
          var isComment = item.type === "comment";
          var line = el("div", "terminal-line terminal-line--event");

          line.appendChild(el("span", "t-tag " + (isComment ? "t-tag--comment" : "t-tag--post"), isComment ? "[comment]" : "[post]"));
          line.appendChild(el("span", "t-actor", "@" + item.actor.username));

          var link = el("a", "t-title", "“" + item.target + "”");
          link.href = postUrl(item.slug);
          link.title = item.target;
          line.appendChild(link);
          line.appendChild(el("span", "t-slug", "· " + shortAgo(item.timestamp)));

          if (index === list.length - 1) {
            // Keep the last line visually quiet; newest activity sits at the bottom.
            line.style.opacity = "0.92";
          }
          fragment.appendChild(line);
        });
      }

      terminal.replaceChildren(fragment);
    });
  }

  function renderStats(stats) {
    if (!stats) return;
    var key = ["posts", "comments", "writers", "views", "tags"].map(function (k) { return stats[k]; }).join("|");
    if (key === live.statsKey) return;
    live.statsKey = key;

    qsa("[data-stat]").forEach(function (node) {
      var name = node.getAttribute("data-stat");
      if (name && Object.prototype.hasOwnProperty.call(stats, name)) {
        node.textContent = formatNumber(stats[name]);
      }
    });
  }

  function handleActivity(items, force) {
    var incoming = Array.isArray(items) ? items : [];
    var newKey = incoming.map(function (item) { return item.id; }).join("|");
    if (newKey === live.activityKey && !force) {
      live.items = incoming;
      return;
    }
    live.activityKey = newKey;
    live.items = incoming;
    live.tickerIndex = 0;
    renderTicker();
    renderTickerInline();
    renderLiveList();
    renderTerminal();
  }

  var polling = false;

  async function refreshLive() {
    if (polling) return;
    polling = true;
    try {
      var results = await Promise.all([
        apiFetch("/api/activity?limit=8"),
        apiFetch("/api/stats")
      ]);
      var activity = results[0] || {};
      var stats = results[1] || {};

      var hadError = live.hadError;
      live.loaded = true;
      live.hadError = false;
      setLiveStatus(true);
      renderStats(stats);
      handleActivity(activity.items, hadError);
    } catch (error) {
      live.hadError = true;
      setLiveStatus(false);
      if (!live.loaded) {
        renderTicker();
        renderTickerInline();
        renderLiveList();
        renderTerminal();
      }
    } finally {
      polling = false;
    }
  }

  function initLive() {
    tickClock();
    window.setInterval(tickClock, 1000);

    // Initial content is server-rendered; only fetch when live widgets exist
    // or we can fill the stats. The site header strip is always present.
    if (!document.querySelector("[data-live-ticker]")) return;

    refreshLive();
    window.setInterval(function () {
      if (!document.hidden) refreshLive();
    }, 20000);

    document.addEventListener("visibilitychange", function () {
      if (!document.hidden) refreshLive();
    });

    window.setInterval(function () {
      if (document.hidden || !live.items.length) return;
      live.tickerIndex = (live.tickerIndex + 1) % live.items.length;
      renderTicker();
    }, 4500);
  }

  function initRedirectFlash() {
    var raw = null;
    try {
      raw = window.sessionStorage.getItem("nexlog:flash");
      if (raw) window.sessionStorage.removeItem("nexlog:flash");
    } catch (error) {
      return;
    }
    if (!raw) return;
    try {
      var payload = JSON.parse(raw);
      if (payload && payload.message) {
        toast(payload.message, payload.type === "error" ? "error" : "success", { duration: 4200 });
      }
    } catch (error) { /* ignore malformed flash */ }
  }

  /* ------------------------------------------------------------------ */
  /* Boot                                                                */
  /* ------------------------------------------------------------------ */
  initRedirectFlash();
  initFlash();
  initMobileNav();
  initPasswordToggles();
  initDemoFill();
  initOperatorShortcut();
  initReveal();
  initDeletePost();
  initCopyLink();
  applyTimeAgo();
  window.setInterval(function () { applyTimeAgo(); }, 60000);
  initLive();

  window.Nexlog = {
    apiFetch: apiFetch,
    ApiError: ApiError,
    toast: toast,
    confirm: confirmAction,
    timeAgo: timeAgo,
    formatFullDate: formatFullDate,
    applyTimeAgo: applyTimeAgo,
    formatNumber: formatNumber,
    iconSvg: iconSvg,
    qs: qs,
    qsa: qsa,
    el: el
  };
})();

/* NEXLOG editor: Markdown toolbar, debounced server-rendered preview,
   live card preview, publish/draft switch, validation and local draft
   autosave for new posts. */
(function () {
  "use strict";

  var Nex = window.Nexlog;
  if (!Nex) return;

  var root = Nex.qs("[data-editor]");
  if (!root) return;

  var form = Nex.qs("#editor-form", root);
  if (!form) return;

  var mode = root.getAttribute("data-mode") === "edit" ? "edit" : "create";
  var slug = root.getAttribute("data-slug") || "";

  var titleEl = Nex.qs("[data-editor-title]", root);
  var excerptEl = Nex.qs("[data-editor-excerpt]", root);
  var tagsEl = Nex.qs("[data-editor-tags]", root);
  var coverEl = Nex.qs("[data-editor-cover]", root);
  var contentEl = Nex.qs("[data-editor-content]", root);
  var publishedEl = Nex.qs("[data-editor-published]", root);
  var previewEl = Nex.qs("[data-editor-preview]", root);
  var wordCountEl = Nex.qs("[data-word-count]", root);
  var toolbarEl = Nex.qs("[data-editor-toolbar]", root);
  var tabs = Nex.qsa("[data-editor-tab]", root);
  var submitBtn = Nex.qs("#editor-submit", root);
  var labelEl = Nex.qs("[data-submit-label]", root);
  var alertEl = Nex.qs("#editor-alert", root);
  var publishHint = Nex.qs("[data-publish-hint]", root);
  var publishStatus = Nex.qs("[data-publish-status]", root);
  var publishDot = Nex.qs("[data-publish-dot]", root);
  var localStatusEl = Nex.qs("[data-local-status]", root);
  var miniTitle = Nex.qs("[data-mini-title]", root);
  var miniExcerpt = Nex.qs("[data-mini-excerpt]", root);
  var miniCover = Nex.qs("[data-mini-cover]", root);
  var coverThumb = Nex.qs("[data-cover-thumb]", root);

  var DRAFT_KEY = "nexlog:draft:new:v1";
  var MAX_CONTENT = 30000;
  var MAX_TAGS = 5;

  var activeTab = "write";
  var previewToken = 0;
  var previewDirty = true;
  var submitting = false;
  var draftTimer = null;
  var savedDraftAt = null;
  var coverToken = 0;

  var fieldMap = {
    title: titleEl,
    excerpt: excerptEl,
    tags: tagsEl,
    cover_image: coverEl,
    content: contentEl,
    published: publishedEl
  };

  /* ------------------------------------------------------------------ */
  /* Preview card + word count                                           */
  /* ------------------------------------------------------------------ */
  function countWords(text) {
    var cleaned = (text || "").trim();
    if (!cleaned) return 0;
    var matches = cleaned.match(/[\p{L}\p{N}_'’-]+/gu);
    if (matches) return matches.length;
    return cleaned.split(/\s+/).filter(Boolean).length;
  }

  function updateWordCount() {
    if (!wordCountEl || !contentEl) return;
    var words = countWords(contentEl.value);
    var minutes = Math.max(1, Math.ceil(words / 200));
    wordCountEl.textContent = words.toLocaleString("en-US") + (words === 1 ? " word" : " words") + " · " + minutes + " min read";
  }

  function plainExcerpt(markdown, maxLength) {
    var text = (markdown || "")
      .replace(/```[\s\S]*?```/g, " ")
      .replace(/~~~[\s\S]*?~~~/g, " ")
      .replace(/`([^`]*)`/g, "$1")
      .replace(/!\[[^\]]*\]\([^)]*\)/g, " ")
      .replace(/\[([^\]]+)\]\([^)]*\)/g, "$1")
      .replace(/^\s{0,3}(?:#{1,6}|>|[-*+]|\d+\.)\s+/gm, "")
      .replace(/[*_~#>|]/g, "")
      .replace(/\s+/g, " ")
      .trim();
    if (text.length <= maxLength) return text;
    return text.slice(0, maxLength).replace(/\s+\S*$/, "") + "…";
  }

  function syncPreviewCard() {
    if (miniTitle) {
      miniTitle.textContent = (titleEl.value || "").trim() || "Your headline appears here";
    }
    if (miniExcerpt) {
      var excerpt = (excerptEl.value || "").trim();
      if (!excerpt) excerpt = plainExcerpt(contentEl.value, 150);
      miniExcerpt.textContent = excerpt || "A short excerpt helps readers decide what to open.";
    }
  }

  function syncPublishUI() {
    if (!publishedEl) return;
    var checked = publishedEl.checked;
    if (publishHint) publishHint.textContent = checked ? "Visible to everyone" : "Only you can see this draft";
    if (publishStatus) publishStatus.textContent = checked ? "Published — readers can comment" : "Draft — private to you";
    if (publishDot) publishDot.classList.toggle("status-dot--amber", !checked);
    if (labelEl) {
      if (mode === "edit") labelEl.textContent = checked ? "Update post" : "Save draft";
      else labelEl.textContent = checked ? "Publish post" : "Save draft";
    }
  }

  /* ------------------------------------------------------------------ */
  /* Cover preview                                                       */
  /* ------------------------------------------------------------------ */
  function safeCoverUrl(value) {
    var raw = (value || "").trim();
    if (!raw) return "";
    if (raw.indexOf("/static/") === 0 && raw.indexOf("..") === -1 && raw.indexOf("\\") === -1) return raw;
    if (raw.indexOf("://") !== -1) {
      try {
        var parsed = new URL(raw);
        if ((parsed.protocol === "https:" || parsed.protocol === "http:") && parsed.hostname) {
          return parsed.href;
        }
      } catch (error) {
        return "";
      }
    }
    return "";
  }

  function placeholderCoverThumb() {
    if (!coverThumb) return;
    coverThumb.replaceChildren(Nex.el("span", "cover-thumb-placeholder", "</>"));
  }

  function setCoverPreview() {
    if (!coverEl) return;
    var url = safeCoverUrl(coverEl.value);

    if (miniCover) {
      if (url) {
        miniCover.classList.add("has-image");
        miniCover.style.backgroundImage = 'url("' + encodeURI(url) + '")';
      } else {
        miniCover.classList.remove("has-image");
        miniCover.style.backgroundImage = "";
      }
    }

    if (!coverThumb) return;
    coverToken += 1;
    var token = String(coverToken);
    coverThumb.setAttribute("data-token", token);

    if (!url) {
      placeholderCoverThumb();
      return;
    }

    var img = new Image();
    img.alt = "";
    img.decoding = "async";
    img.onload = function () {
      if (coverThumb.getAttribute("data-token") === token) coverThumb.replaceChildren(img);
    };
    img.onerror = function () {
      if (coverThumb.getAttribute("data-token") === token) placeholderCoverThumb();
    };
    img.src = url;
  }

  /* ------------------------------------------------------------------ */
  /* Local draft autosave (new posts only)                               */
  /* ------------------------------------------------------------------ */
  function updateLocalStatus(text) {
    if (!localStatusEl) return;
    if (!text) {
      localStatusEl.hidden = true;
      localStatusEl.replaceChildren();
      return;
    }
    localStatusEl.hidden = false;
    var label = Nex.el("span", "", text);
    var clear = Nex.el("button", "link-btn", "Clear local copy");
    clear.type = "button";
    clear.addEventListener("click", function () {
      window.clearTimeout(draftTimer);
      try { window.localStorage.removeItem(DRAFT_KEY); } catch (error) { /* storage blocked */ }
      savedDraftAt = null;
      updateLocalStatus("");
    });
    localStatusEl.replaceChildren(label, clear);
  }

  function collectPayload() {
    var tags = (tagsEl.value || "")
      .split(",")
      .map(function (tag) { return tag.trim().replace(/^#+/, ""); })
      .filter(Boolean);
    return {
      title: titleEl.value,
      content: contentEl.value,
      excerpt: excerptEl.value,
      cover_image: coverEl.value.trim() ? coverEl.value.trim() : null,
      tags: tags,
      published: !!publishedEl.checked
    };
  }

  function saveDraft() {
    if (mode !== "create") return;
    var payload = collectPayload();
    var hasAnything = payload.title.trim() || payload.content.trim() || payload.excerpt.trim() || payload.tags.length || (payload.cover_image || "");
    if (!hasAnything) {
      try { window.localStorage.removeItem(DRAFT_KEY); } catch (error) { /* ignore */ }
      savedDraftAt = null;
      updateLocalStatus("");
      return;
    }
    savedDraftAt = new Date().toISOString();
    var draft = {
      title: payload.title,
      excerpt: payload.excerpt,
      tags: payload.tags.join(", "),
      cover_image: payload.cover_image || "",
      content: payload.content,
      published: payload.published,
      savedAt: savedDraftAt
    };
    try {
      window.localStorage.setItem(DRAFT_KEY, JSON.stringify(draft));
    } catch (error) {
      updateLocalStatus("Local autosave is unavailable in this browser");
      return;
    }
    updateLocalStatus("Local draft saved · " + Nex.timeAgo(savedDraftAt));
  }

  function scheduleDraftSave() {
    if (mode !== "create") return;
    window.clearTimeout(draftTimer);
    draftTimer = window.setTimeout(saveDraft, 800);
  }

  function restoreDraft() {
    if (mode !== "create") return;
    var draft = null;
    try {
      draft = JSON.parse(window.localStorage.getItem(DRAFT_KEY) || "null");
    } catch (error) {
      draft = null;
    }
    if (!draft || typeof draft !== "object") return;

    var hasContent = (typeof draft.title === "string" && draft.title.trim()) || (typeof draft.content === "string" && draft.content.trim());
    if (!hasContent) return;

    if (typeof draft.title === "string") titleEl.value = draft.title;
    if (typeof draft.excerpt === "string") excerptEl.value = draft.excerpt;
    if (typeof draft.tags === "string") tagsEl.value = draft.tags;
    if (typeof draft.cover_image === "string") coverEl.value = draft.cover_image;
    if (typeof draft.content === "string") contentEl.value = draft.content;
    if (typeof draft.published === "boolean" && publishedEl) publishedEl.checked = draft.published;
    savedDraftAt = typeof draft.savedAt === "string" ? draft.savedAt : null;

    updateLocalStatus("Restored local draft" + (savedDraftAt ? " · saved " + Nex.timeAgo(savedDraftAt) : ""));
    Nex.toast("We restored your unsaved local draft.", "info", { duration: 3600 });
  }

  /* ------------------------------------------------------------------ */
  /* Markdown preview via POST /api/markdown                             */
  /* ------------------------------------------------------------------ */
  function buildPreviewPlaceholder() {
    var box = Nex.el("div", "preview-placeholder");
    var icon = Nex.el("span", "");
    icon.appendChild(Nex.iconSvg("post"));
    box.appendChild(icon);
    box.appendChild(Nex.el("span", "", "Nothing to preview yet. Write in the Write tab and your formatted post will appear here."));
    return box;
  }

  function renderPreview(force) {
    if (!previewEl) return;
    var content = contentEl.value;

    if (!content.trim()) {
      previewToken += 1;
      previewDirty = false;
      previewEl.replaceChildren(buildPreviewPlaceholder());
      return;
    }
    if (!force && !previewDirty) return;

    previewToken += 1;
    var token = previewToken;
    previewDirty = false;

    if (!previewEl.firstElementChild) {
      previewEl.replaceChildren(Nex.el("div", "preview-placeholder", "Rendering preview…"));
    }

    Nex.apiFetch("/api/markdown", { method: "POST", body: { content: content } }).then(function (data) {
      if (token !== previewToken) return;
      previewEl.innerHTML = (data && data.html) || "";
      if (!previewEl.firstElementChild) previewEl.replaceChildren(buildPreviewPlaceholder());
    }).catch(function (error) {
      if (token !== previewToken) return;
      previewDirty = true;
      var message = error && error.status === 401
        ? "Your session expired. Log in again to preview your post."
        : "Preview is unavailable right now. Your content is safe — try the Preview tab again.";
      var box = Nex.el("div", "preview-placeholder", message);
      previewEl.replaceChildren(box);
    });
  }

  function setTab(name) {
    activeTab = name === "preview" ? "preview" : "write";
    tabs.forEach(function (tab) {
      var isActive = tab.getAttribute("data-editor-tab") === activeTab;
      tab.classList.toggle("is-active", isActive);
      tab.setAttribute("aria-selected", String(isActive));
    });

    var showPreview = activeTab === "preview";
    if (previewEl) previewEl.hidden = !showPreview;
    if (contentEl) contentEl.hidden = showPreview;

    if (toolbarEl) {
      Nex.qsa("button", toolbarEl).forEach(function (button) {
        button.disabled = showPreview;
      });
    }

    if (showPreview) {
      renderPreview(true);
    } else if (contentEl) {
      contentEl.focus({ preventScroll: true });
    }
  }

  tabs.forEach(function (tab) {
    tab.addEventListener("click", function () {
      setTab(tab.getAttribute("data-editor-tab"));
    });
  });

  /* ------------------------------------------------------------------ */
  /* Markdown toolbar                                                    */
  /* ------------------------------------------------------------------ */
  function replaceRange(start, end, text, selectionStart, selectionEnd) {
    contentEl.focus();
    contentEl.setRangeText(text, start, end, "end");
    if (typeof selectionStart === "number" && typeof selectionEnd === "number") {
      contentEl.setSelectionRange(selectionStart, selectionEnd);
    }
    contentEl.dispatchEvent(new Event("input", { bubbles: true }));
  }

  function wrapSelection(before, after, placeholder) {
    var start = contentEl.selectionStart;
    var end = contentEl.selectionEnd;
    var selected = contentEl.value.slice(start, end);
    var inner = selected || placeholder;
    replaceRange(start, end, before + inner + after, start + before.length, start + before.length + inner.length);
  }

  function prefixLines(prefix) {
    var value = contentEl.value;
    var start = contentEl.selectionStart;
    var end = contentEl.selectionEnd;

    // Expand the selection to full lines so every touched line gets the prefix.
    start = value.lastIndexOf("\n", start - 1) + 1;
    var nextBreak = value.indexOf("\n", end);
    end = nextBreak === -1 ? value.length : nextBreak;

    var block = value.slice(start, end);
    var lines = block.split("\n").map(function (line) { return prefix + line; }).join("\n");
    replaceRange(start, end, lines, start + prefix.length, start + lines.length);
  }

  function insertBlock(before, after, placeholder) {
    var value = contentEl.value;
    var start = contentEl.selectionStart;
    var end = contentEl.selectionEnd;
    var lead = start > 0 && value[start - 1] !== "\n" ? "\n\n" : "";
    var trail = end < value.length && value[end] !== "\n" ? "\n\n" : "\n";
    var text = lead + before + placeholder + after + trail;
    var innerStart = start + lead.length + before.length;
    replaceRange(start, end, text, innerStart, innerStart + placeholder.length);
  }

  var TOOLBAR = {
    heading: function () { prefixLines("## "); },
    bold: function () { wrapSelection("**", "**", "bold text"); },
    italic: function () { wrapSelection("*", "*", "italic text"); },
    link: function () { wrapSelection("[", "](https://)", "link text"); },
    code: function () { wrapSelection("`", "`", "code"); },
    codeblock: function () { insertBlock("```python\n", "\n```", "print('hello')"); },
    quote: function () { prefixLines("> "); },
    list: function () { prefixLines("- "); }
  };

  if (toolbarEl) {
    toolbarEl.addEventListener("click", function (event) {
      var button = event.target.closest("button[data-md-action]");
      if (!button || button.disabled) return;
      var action = TOOLBAR[button.getAttribute("data-md-action")];
      if (action) {
        action();
        contentEl.focus();
      }
    });
  }

  /* ------------------------------------------------------------------ */
  /* Validation + submit                                                 */
  /* ------------------------------------------------------------------ */
  function clearErrors() {
    Nex.qsa("[data-error-for]", root).forEach(function (node) {
      node.textContent = "";
      node.classList.remove("is-visible");
    });
    Nex.qsa(".is-invalid", root).forEach(function (node) { node.classList.remove("is-invalid"); });
    if (alertEl) {
      alertEl.hidden = true;
      alertEl.textContent = "";
    }
  }

  function showErrors(message, errors) {
    var firstField = null;
    Object.keys(errors || {}).forEach(function (key) {
      var node = root.querySelector('[data-error-for="' + key + '"]');
      if (node) {
        node.textContent = errors[key];
        node.classList.add("is-visible");
      }
      var field = fieldMap[key];
      if (field && field.classList) {
        field.classList.add("is-invalid");
        if (!firstField) firstField = field;
      }
    });
    if (alertEl) {
      alertEl.textContent = message || "Please fix the highlighted fields.";
      alertEl.hidden = false;
    }
    if (firstField && typeof firstField.focus === "function") {
      var previewVisible = activeTab === "preview";
      if (firstField === contentEl && previewVisible) setTab("write");
      firstField.focus({ preventScroll: false });
      if (firstField.scrollIntoView) firstField.scrollIntoView({ behavior: "smooth", block: "center" });
    } else if (alertEl && alertEl.scrollIntoView) {
      alertEl.scrollIntoView({ behavior: "smooth", block: "center" });
    }
  }

  function notifyRedirect(message) {
    try {
      window.sessionStorage.setItem("nexlog:flash", JSON.stringify({ message: message, type: "success" }));
    } catch (error) { /* storage blocked — redirect still works */ }
  }

  async function handleSubmit(event) {
    event.preventDefault();
    if (submitting) return;
    clearErrors();

    var payload = collectPayload();
    var titleValue = payload.title.replace(/\s+/g, " ").trim();
    var contentValue = payload.content.replace(/\r\n/g, "\n").replace(/\r/g, "\n").trim();

    var localErrors = {};
    if (titleValue.length < 3) localErrors.title = "Title must be 3–140 characters.";
    else if (titleValue.length > 140) localErrors.title = "Title must be 140 characters or fewer.";
    if (contentValue.length < 20) localErrors.content = "Write at least 20 characters of content.";
    else if (contentValue.length > MAX_CONTENT) localErrors.content = "Content must be 30,000 characters or fewer.";
    if (Object.keys(localErrors).length) {
      showErrors("Please fix the highlighted fields.", localErrors);
      Nex.toast("Please fix the highlighted fields.", "error", { duration: 3200 });
      return;
    }

    submitting = true;
    if (submitBtn) {
      submitBtn.disabled = true;
      submitBtn.classList.add("is-loading");
    }

    try {
      var data;
      if (mode === "edit") {
        data = await Nex.apiFetch("/api/posts/" + encodeURIComponent(slug), { method: "PATCH", body: payload });
      } else {
        data = await Nex.apiFetch("/api/posts", { method: "POST", body: payload });
      }
      var saved = data && data.post;

      if (mode === "create") {
        window.clearTimeout(draftTimer);
        try { window.localStorage.removeItem(DRAFT_KEY); } catch (error) { /* ignore */ }
      }

      var note;
      if (mode === "edit") note = saved && saved.published ? "Post updated." : "Draft saved.";
      else note = saved && saved.published ? "Post published." : "Draft saved — only you can see it.";
      notifyRedirect(note);

      var target = "/posts/" + encodeURIComponent(saved && saved.slug ? saved.slug : slug);
      window.location.assign(target);
    } catch (error) {
      submitting = false;
      if (submitBtn) {
        submitBtn.disabled = false;
        submitBtn.classList.remove("is-loading");
      }

      if (error && error.status === 401) {
        showErrors("Your session expired. Log in again — your text is still in the editor.", {});
        Nex.toast("Your session expired. Please log in again.", "error");
        return;
      }
      var errors = (error && error.data && error.data.errors) || {};
      showErrors((error && error.message) || "Could not save the post. Please try again.", errors);
      Nex.toast((error && error.message) || "Could not save the post.", "error");
    }
  }

  /* ------------------------------------------------------------------ */
  /* Wiring                                                              */
  /* ------------------------------------------------------------------ */
  restoreDraft();
  syncPublishUI();
  updateWordCount();
  syncPreviewCard();
  setCoverPreview();

  form.addEventListener("submit", handleSubmit);

  if (publishedEl) {
    publishedEl.addEventListener("change", function () {
      syncPublishUI();
      scheduleDraftSave();
    });
  }

  if (contentEl) {
    contentEl.addEventListener("input", function () {
      previewDirty = true;
      updateWordCount();
      syncPreviewCard();
      scheduleDraftSave();
    });
  }

  if (titleEl) {
    titleEl.addEventListener("input", syncPreviewCard);
    titleEl.addEventListener("input", scheduleDraftSave);
  }
  if (excerptEl) {
    excerptEl.addEventListener("input", syncPreviewCard);
    excerptEl.addEventListener("input", scheduleDraftSave);
  }
  if (tagsEl) tagsEl.addEventListener("input", scheduleDraftSave);
  if (coverEl) {
    coverEl.addEventListener("input", function () {
      setCoverPreview();
      scheduleDraftSave();
    });
  }

  [titleEl, excerptEl, tagsEl, coverEl, contentEl].forEach(function (field) {
    if (!field) return;
    field.addEventListener("input", function () {
      field.classList.remove("is-invalid");
      var node = root.querySelector('[data-error-for="' + field.name + '"]');
      if (node) {
        node.textContent = "";
        node.classList.remove("is-visible");
      }
    });
  });

  Nex.qsa("[data-suggest-tag]", root).forEach(function (button) {
    button.addEventListener("click", function () {
      var tag = button.getAttribute("data-suggest-tag") || "";
      if (!tag) return;
      var current = (tagsEl.value || "")
        .split(",")
        .map(function (item) { return item.trim().replace(/^#+/, ""); })
        .filter(Boolean);
      var exists = current.some(function (item) { return item.toLowerCase() === tag.toLowerCase(); });
      if (exists) {
        Nex.toast("“" + tag + "” is already in your tags.", "info", { duration: 2200 });
        tagsEl.focus({ preventScroll: true });
        return;
      }
      if (current.length >= MAX_TAGS) {
        Nex.toast("You can add up to " + MAX_TAGS + " tags.", "error", { duration: 2800 });
        tagsEl.focus({ preventScroll: true });
        return;
      }
      current.push(tag);
      tagsEl.value = current.join(", ");
      tagsEl.dispatchEvent(new Event("input", { bubbles: true }));
      tagsEl.focus({ preventScroll: true });
    });
  });
})();

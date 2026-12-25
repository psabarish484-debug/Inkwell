/* NEXLOG post page: comment loading, posting, editing and deleting.
   All user-provided strings are rendered through textContent / DOM nodes. */
(function () {
  "use strict";

  var Nex = window.Nexlog;
  if (!Nex) return;

  var root = Nex.qs("[data-post-page]");
  if (!root) return;

  var listEl = Nex.qs("[data-comment-list]", root);
  if (!listEl) return;

  var slug = root.getAttribute("data-post-slug") || "";
  var postTitle = root.getAttribute("data-post-title") || "this post";
  var isPublished = root.getAttribute("data-post-published") === "true";
  var currentUserId = root.getAttribute("data-current-user-id");
  currentUserId = currentUserId ? Number(currentUserId) : null;

  var form = Nex.qs("[data-comment-form]", root);
  var textarea = Nex.qs("[data-comment-input]", root);
  var counter = Nex.qs("[data-comment-count]", root);
  var submitBtn = form ? form.querySelector('button[type="submit"]') : null;

  var MAX_LENGTH = 2000;
  var comments = [];
  var editingId = null;
  var posting = false;

  /* ------------------------------------------------------------------ */
  /* Rendering                                                           */
  /* ------------------------------------------------------------------ */
  function setCount() {
    var total = String(comments.length);
    Nex.qsa("[data-comment-total]", document).forEach(function (node) {
      node.textContent = total;
    });
  }

  function updateCounter(input, output) {
    if (!input || !output) return;
    var length = input.value.length;
    output.textContent = length + " / " + MAX_LENGTH;
    output.classList.toggle("is-near-limit", length > MAX_LENGTH * 0.9);
  }

  function buildSkeleton() {
    var fragment = document.createDocumentFragment();
    for (var i = 0; i < 2; i++) {
      var row = Nex.el("div", "comment-skeleton");
      row.appendChild(Nex.el("span", "skeleton skeleton--avatar"));
      var body = Nex.el("div", "comment-skeleton-body");
      body.appendChild(Nex.el("span", "skeleton skeleton--line skeleton--short"));
      body.appendChild(Nex.el("span", "skeleton skeleton--line"));
      if (i === 0) body.appendChild(Nex.el("span", "skeleton skeleton--line"));
      row.appendChild(body);
      fragment.appendChild(row);
    }
    return fragment;
  }

  function emptyState() {
    var box = Nex.el("div", "comments-empty");
    var icon = Nex.el("span", "");
    icon.setAttribute("aria-hidden", "true");
    icon.appendChild(Nex.iconSvg("message"));
    box.appendChild(icon);
    box.appendChild(Nex.el("strong", "", "No comments yet"));
    box.appendChild(Nex.el("p", "", isPublished
      ? "Start the conversation — share a question, a counterpoint or something you learned."
      : "Publish this post to open the discussion."));
    return box;
  }

  function buildEditForm(comment) {
    var formEl = Nex.el("form", "comment-edit-form");
    formEl.setAttribute("data-comment-edit-form", String(comment.id));

    var input = Nex.el("textarea", "input");
    input.value = comment.body;
    input.maxLength = MAX_LENGTH;
    input.rows = 3;
    input.required = true;
    input.setAttribute("aria-label", "Edit your comment");

    var foot = Nex.el("div", "comment-edit-foot");
    var count = Nex.el("span", "comment-edit-count", input.value.length + " / " + MAX_LENGTH);
    var cancel = Nex.el("button", "btn btn-ghost btn-sm", "Cancel");
    cancel.type = "button";
    cancel.setAttribute("data-comment-cancel", "");
    var save = Nex.el("button", "btn btn-primary btn-sm", "Save changes");
    save.type = "submit";

    foot.appendChild(count);
    foot.appendChild(cancel);
    foot.appendChild(save);
    formEl.appendChild(input);
    formEl.appendChild(foot);

    input.addEventListener("input", function () {
      count.textContent = input.value.length + " / " + MAX_LENGTH;
    });

    return formEl;
  }

  function renderComment(comment) {
    var author = comment.author || {};
    var wrapper = Nex.el("article", "comment");
    wrapper.setAttribute("data-comment-id", String(comment.id));
    if (comment._fresh) wrapper.classList.add("is-new");

    var avatar = Nex.el("span", "avatar avatar--md " + (author.avatar_class || "avatar--c0"), author.initials || "??");
    avatar.setAttribute("aria-hidden", "true");
    wrapper.appendChild(avatar);

    var main = Nex.el("div", "comment-main");
    var head = Nex.el("div", "comment-head");

    var name = Nex.el("a", "comment-author", author.display_name || author.username || "Unknown writer");
    name.href = "/authors/" + encodeURIComponent(author.username || "");
    head.appendChild(name);
    head.appendChild(Nex.el("span", "comment-handle", "@" + (author.username || "unknown")));

    if (comment.edited) head.appendChild(Nex.el("span", "comment-edited", "edited"));

    var time = Nex.el("time", "comment-time", Nex.timeAgo(comment.created_at || ""));
    time.dateTime = comment.created_at || "";
    time.title = Nex.formatFullDate(comment.created_at);
    head.appendChild(time);
    main.appendChild(head);

    var isMine = currentUserId !== null && Number(author.id) === currentUserId;
    if (isMine && editingId === comment.id) {
      main.appendChild(buildEditForm(comment));
    } else {
      main.appendChild(Nex.el("p", "comment-body", comment.body));
      if (isMine) {
        var actions = Nex.el("div", "comment-actions");
        var editBtn = Nex.el("button", "comment-action", "Edit");
        editBtn.type = "button";
        editBtn.setAttribute("data-comment-edit", String(comment.id));
        var deleteBtn = Nex.el("button", "comment-action comment-action--danger", "Delete");
        deleteBtn.type = "button";
        deleteBtn.setAttribute("data-comment-delete", String(comment.id));
        actions.appendChild(editBtn);
        actions.appendChild(deleteBtn);
        main.appendChild(actions);
      }
    }

    wrapper.appendChild(main);
    return wrapper;
  }

  function renderComments() {
    if (!comments.length) {
      listEl.replaceChildren(emptyState());
    } else {
      var fragment = document.createDocumentFragment();
      comments.forEach(function (comment) {
        fragment.appendChild(renderComment(comment));
      });
      listEl.replaceChildren(fragment);
    }
    setCount();
  }

  function focusEditField(id) {
    var field = listEl.querySelector('[data-comment-edit-form="' + id + '"] textarea');
    if (!field) return;
    field.focus();
    field.setSelectionRange(field.value.length, field.value.length);
  }

  /* ------------------------------------------------------------------ */
  /* Error helper                                                        */
  /* ------------------------------------------------------------------ */
  function handleError(error, fallback) {
    if (error && error.status === 401) {
      Nex.toast("Your session expired. Log in again to join the discussion.", "error");
      return;
    }
    if (error && error.status === 0) {
      Nex.toast(error.message || fallback, "error");
      return;
    }
    Nex.toast((error && error.message) || fallback, "error");
  }

  /* ------------------------------------------------------------------ */
  /* Actions                                                             */
  /* ------------------------------------------------------------------ */
  async function loadComments() {
    try {
      var data = await Nex.apiFetch("/api/posts/" + encodeURIComponent(slug) + "/comments");
      comments = data && Array.isArray(data.items) ? data.items : [];
      renderComments();
    } catch (error) {
      var box = Nex.el("div", "comments-empty");
      var icon = Nex.el("span", "");
      icon.setAttribute("aria-hidden", "true");
      icon.appendChild(Nex.iconSvg("message"));
      box.appendChild(icon);
      box.appendChild(Nex.el("strong", "", "Couldn't load the discussion."));
      box.appendChild(Nex.el("p", "", "Check your connection and try again."));
      var retry = Nex.el("button", "btn btn-ghost btn-sm", "Try again");
      retry.type = "button";
      retry.addEventListener("click", function () {
        listEl.replaceChildren(buildSkeleton());
        loadComments();
      });
      box.appendChild(retry);
      listEl.replaceChildren(box);
    }
  }

  async function deleteComment(id) {
    var confirmed = await Nex.confirm({
      title: "Delete this comment?",
      message: "Your comment will be removed from the discussion on “" + postTitle + "”. This can't be undone.",
      confirmLabel: "Delete comment"
    });
    if (!confirmed) return;

    try {
      await Nex.apiFetch("/api/comments/" + id, { method: "DELETE" });
      comments = comments.filter(function (comment) { return comment.id !== id; });
      if (editingId === id) editingId = null;
      renderComments();
      Nex.toast("Comment deleted.", "success", { duration: 2800 });
    } catch (error) {
      handleError(error, "Could not delete the comment.");
    }
  }

  async function saveEdit(formEl) {
    var id = Number(formEl.getAttribute("data-comment-edit-form"));
    var field = formEl.querySelector("textarea");
    var saveBtn = formEl.querySelector('button[type="submit"]');
    var body = (field.value || "").trim();

    if (!body) {
      Nex.toast("Comment can't be empty.", "error");
      field.focus();
      return;
    }
    if (body.length > MAX_LENGTH) {
      Nex.toast("Comment must be 2,000 characters or fewer.", "error");
      field.focus();
      return;
    }

    saveBtn.disabled = true;
    saveBtn.classList.add("is-loading");
    try {
      var data = await Nex.apiFetch("/api/comments/" + id, { method: "PATCH", body: { body: body } });
      var updated = data && data.comment;
      comments = comments.map(function (comment) { return comment.id === id ? updated : comment; });
      editingId = null;
      renderComments();
      Nex.toast("Comment updated.", "success", { duration: 2800 });
    } catch (error) {
      saveBtn.disabled = false;
      saveBtn.classList.remove("is-loading");
      handleError(error, "Could not update the comment.");
    }
  }

  /* ------------------------------------------------------------------ */
  /* Event wiring                                                        */
  /* ------------------------------------------------------------------ */
  listEl.addEventListener("click", function (event) {
    var editBtn = event.target.closest("[data-comment-edit]");
    if (editBtn) {
      editingId = Number(editBtn.getAttribute("data-comment-edit"));
      renderComments();
      focusEditField(editingId);
      return;
    }
    var cancelBtn = event.target.closest("[data-comment-cancel]");
    if (cancelBtn) {
      editingId = null;
      renderComments();
      return;
    }
    var deleteBtn = event.target.closest("[data-comment-delete]");
    if (deleteBtn) {
      deleteComment(Number(deleteBtn.getAttribute("data-comment-delete")));
    }
  });

  listEl.addEventListener("submit", function (event) {
    var editForm = event.target.closest("[data-comment-edit-form]");
    if (!editForm) return;
    event.preventDefault();
    saveEdit(editForm);
  });

  if (form && textarea) {
    textarea.addEventListener("input", function () {
      updateCounter(textarea, counter);
    });
    updateCounter(textarea, counter);

    form.addEventListener("submit", async function (event) {
      event.preventDefault();
      if (posting) return;

      var body = (textarea.value || "").trim();
      if (!body) {
        Nex.toast("Write something before posting.", "error");
        textarea.focus();
        return;
      }
      if (body.length > MAX_LENGTH) {
        Nex.toast("Comment must be 2,000 characters or fewer.", "error");
        textarea.focus();
        return;
      }

      posting = true;
      if (submitBtn) {
        submitBtn.disabled = true;
        submitBtn.classList.add("is-loading");
      }

      try {
        var data = await Nex.apiFetch("/api/posts/" + encodeURIComponent(slug) + "/comments", {
          method: "POST",
          body: { body: body }
        });
        var created = data && data.comment;
        if (created) created._fresh = true;
        comments.push(created);
        textarea.value = "";
        updateCounter(textarea, counter);
        editingId = null;
        renderComments();
        Nex.toast("Comment posted.", "success", { duration: 2800 });

        var cards = listEl.querySelectorAll(".comment");
        var last = cards[cards.length - 1];
        if (last) {
          var rect = last.getBoundingClientRect();
          if (rect.top > window.innerHeight - 80 || rect.bottom < 0) {
            last.scrollIntoView({ behavior: "smooth", block: "center" });
          }
        }
      } catch (error) {
        handleError(error, "Could not post the comment.");
      } finally {
        posting = false;
        if (submitBtn) {
          submitBtn.disabled = false;
          submitBtn.classList.remove("is-loading");
        }
      }
    });
  }

  loadComments();
})();

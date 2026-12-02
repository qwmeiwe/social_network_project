(() => {
  "use strict";

  const IDENTITY_URL = `${window.location.protocol}//${window.location.hostname}:8000`;
  const clanNames = { "🦊": "Лиса", "🐸": "Лягушка", "🪼": "Медуза", "🦎": "Ящерица", "🦦": "Выдра", "👽": "Инопланетянин" };
  const legacyToken = localStorage.getItem("staia.token");
  if (legacyToken && !localStorage.getItem("krug.token")) {
    localStorage.setItem("krug.token", legacyToken);
  }
  localStorage.removeItem("staia.token");
  const state = {
    token: localStorage.getItem("krug.token") || "",
    user: null,
    profiles: new Map(),
    view: "feed",
    clan: "",
    profileId: "",
    page: 1,
    limit: 10,
    total: 0,
    loading: false,
    loadVersion: 0,
    more: false,
    authMode: "login",
  };

  const $ = (selector, root = document) => root.querySelector(selector);
  const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];
  const feed = $("#feed-list");
  const authDialog = $("#auth-dialog");

  function node(tag, className, text) {
    const element = document.createElement(tag);
    if (className) element.className = className;
    if (text !== undefined) element.textContent = text;
    return element;
  }

  function escapeHtml(value) {
    const element = document.createElement("span");
    element.textContent = value;
    return element.innerHTML;
  }

  function toast(message, error = false) {
    const item = node("div", `toast${error ? " error" : ""}`, message);
    $("#toast-region").append(item);
    window.setTimeout(() => item.remove(), 3800);
  }

  async function api(url, options = {}, identity = false) {
    const headers = new Headers(options.headers || {});
    if (options.body && !headers.has("Content-Type")) headers.set("Content-Type", "application/json");
    if (state.token && !headers.has("Authorization")) headers.set("Authorization", `Bearer ${state.token}`);
    let response;
    try {
      response = await fetch(`${identity ? IDENTITY_URL : ""}${url}`, { ...options, headers });
    } catch {
      throw new Error("Сервис временно недоступен. Проверьте, что оба сервера запущены.");
    }
    if (response.status === 204) return null;
    let data;
    try {
      data = await response.json();
    } catch {
      throw new Error(`Сервер вернул неожиданный ответ (${response.status}).`);
    }
    if (!response.ok) {
      const error = data.error;
      const details = error?.details?.length ? ` — ${error.details.join(", ")}` : "";
      if (response.status === 401 && state.token && url !== "/auth/me") {
        state.token = "";
        state.user = null;
        localStorage.removeItem("krug.token");
        document.body.classList.add("auth-required");
        updateProfile();
        openAuth("login");
      }
      throw new Error(`${error?.message || "Не удалось выполнить запрос"}${details}`);
    }
    return data;
  }

  function updateProfile() {
    const loggedIn = Boolean(state.user && state.token);
    $("#login-open").classList.toggle("hidden", loggedIn);
    $("#signup-open").classList.toggle("hidden", loggedIn);
    $("#logout-button").classList.toggle("hidden", !loggedIn);
    $("#composer-login").classList.toggle("hidden", loggedIn);
    $("#post-content").disabled = !loggedIn;
    $("#publish-button").disabled = !loggedIn;
    $("#composer-avatar").textContent = loggedIn ? state.user.clan_emoji : "✳";
    $("#sidebar-avatar").textContent = loggedIn ? state.user.clan_emoji : "✳";
    $("#sidebar-name").textContent = loggedIn ? state.user.nickname : "Гость";
    $("#sidebar-clan").textContent = loggedIn ? `Клан ${clanNames[state.user.clan_emoji] || state.user.clan_emoji}` : "Загляни к нам";
    $("#feature-emoji").textContent = loggedIn ? state.user.clan_emoji : "✳";
    $("#feature-clan").textContent = loggedIn ? `Клан ${clanNames[state.user.clan_emoji] || state.user.clan_emoji}` : "Найди своих";
    $("#feature-caption").textContent = loggedIn ? "Твои люди. Твои правила." : "Выбери клан при регистрации";
    $("#clan-signup").textContent = loggedIn ? "Твой выбор ✓" : "Выбрать клан →";
    $("#clan-signup").disabled = loggedIn;
    $("#admin-card").classList.toggle("hidden", !loggedIn || state.user.role !== "admin");
    $("#welcome-title").innerHTML = loggedIn
      ? 'Рады видеть,<br><span>свой круг.</span>'
      : 'Мысль дня.<br><span>Свои люди.</span>';
  }

  function clanLabel(emoji) {
    return clanNames[emoji] || "Клан";
  }

  function tokenClaims(token) {
    try {
      const payload = token.split(".")[1].replace(/-/g, "+").replace(/_/g, "/");
      const paddedPayload = payload.padEnd(Math.ceil(payload.length / 4) * 4, "=");
      const bytes = Uint8Array.from(atob(paddedPayload), character => character.charCodeAt(0));
      return JSON.parse(new TextDecoder().decode(bytes));
    } catch {
      return null;
    }
  }

  function formatDate(value) {
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) return "";
    const seconds = Math.max(0, Math.floor((Date.now() - date.getTime()) / 1000));
    if (seconds < 45) return "только что";
    if (seconds < 3600) return `${Math.floor(seconds / 60)} мин назад`;
    if (seconds < 86400) return `${Math.floor(seconds / 3600)} ч назад`;
    return date.toLocaleDateString("ru-RU", { day: "numeric", month: "short" });
  }

  function shortId(id) {
    if (state.user && id === state.user.id) return `${state.user.nickname} · ты`;
    return state.profiles.get(id)?.nickname || "Участник";
  }

  function resolveProfile(id, target, onResolved) {
    const applyProfile = profile => {
      target.textContent = profile.nickname;
      onResolved?.(profile);
    };
    if (state.user && id === state.user.id) {
      target.textContent = `${state.user.nickname} · ты`;
      onResolved?.(state.user);
    } else if (state.profiles.has(id)) {
      applyProfile(state.profiles.get(id));
    } else if (/^[0-9a-f-]{36}$/i.test(id)) {
      api(`/profiles/${id}`, {}, true)
        .then(result => {
          state.profiles.set(id, result.profile);
          applyProfile(result.profile);
        })
        .catch(() => {
          target.textContent = `Участник ${String(id).slice(0, 8)}`;
        });
    }
    target.addEventListener("click", () => openProfile(id));
  }

  function setView(view, profileId = "") {
    if (view === "profile") {
      state.profileId = profileId || state.user?.id || "";
    }
    if (view !== "feed") state.clan = "";
    state.view = view;
    state.page = 1;
    $$(".nav-link").forEach(button => button.classList.toggle("active", button.dataset.view === view));
    const titles = { feed: "Лента", profile: "Моя страница", bookmarks: "Сохранённое", "my-posts": "Мои посты" };
    $("#page-title").textContent = titles[view] || "Лента";
    $("#feed-heading").textContent = view === "bookmarks" ? "Сохранённое" : view === "my-posts" ? "Мои посты" : view === "profile" ? "Страница участника" : state.clan ? `Клан ${clanLabel(state.clan)}` : "Свежие мысли";
    $("#feed-subheading").textContent = view === "bookmarks"
      ? "Только то, что сохранил ты"
      : view === "my-posts" ? "Твои публикации и репосты" : view === "profile" ? "Публикации и репосты участника" : state.clan ? `Публикации клана ${clanLabel(state.clan)}` : "Хронологическая лента твоего сообщества";
    $(".composer").classList.toggle(
      "hidden",
      view === "profile" && state.profileId !== state.user?.id,
    );
    loadFeed(false);
    closeMobileNav();
  }

  function openProfile(userId) {
    if (!state.user) {
      openAuth("login");
      return;
    }
    state.profileId = userId;
    setView("profile", userId);
  }

  function getFeedUrl() {
    const params = new URLSearchParams({ page: String(state.page), limit: String(state.limit) });
    if (state.view === "bookmarks") return `/bookmarks?${params}`;
    if (state.view === "profile" && state.profileId) params.set("author_id", state.profileId);
    else if (state.view === "my-posts" && state.user) params.set("author_id", state.user.id);
    if (state.clan && state.view === "feed") params.set("clan_emoji", state.clan);
    return `/posts?${params}`;
  }

  async function loadFeed(append = false) {
    if (state.loading && append) return;
    const version = ++state.loadVersion;
    if ((state.view === "bookmarks" || state.view === "my-posts" || state.view === "profile") && !state.user) {
      state.loading = false;
      renderEmpty("Сначала загляни внутрь", "Войди или создай аккаунт, чтобы увидеть свою личную ленту.", true);
      return;
    }
    state.loading = true;
    if (!append) {
      feed.replaceChildren(node("div", "empty-state", "Собираем свежие мысли…"));
      $("#load-more").classList.add("hidden");
    }
    try {
      if (state.view === "profile") {
        const profile = await api(`/profiles/${state.profileId}`, {}, true);
        state.profiles.set(state.profileId, profile.profile);
        const isOwnProfile = state.profileId === state.user.id;
        $("#feed-heading").textContent = isOwnProfile
          ? "Моя страница"
          : `Страница ${profile.profile.nickname}`;
        $("#feed-subheading").textContent = `Клан ${clanLabel(profile.profile.clan_emoji)} · публикации и репосты`;
        $("#welcome-title").innerHTML = isOwnProfile
          ? 'Твоя страница.<br><span>Твои мысли.</span>'
          : `Страница участника.<br><span>${escapeHtml(profile.profile.nickname)}</span>`;
      }
      const result = await api(getFeedUrl());
      if (version !== state.loadVersion) return;
      const posts = result.data;
      state.total = result.total;
      state.more = state.page * state.limit < result.total;
      renderPosts(posts, append);
      $("#feed-count").textContent = state.total ? `${state.total} ${pluralPosts(state.total)}` : "";
      $("#load-more").classList.toggle("hidden", !state.more);
    } catch (error) {
      if (version !== state.loadVersion) return;
      if (!append) renderEmpty("Не удалось загрузить ленту", error.message);
      toast(error.message, true);
    } finally {
      if (version === state.loadVersion) state.loading = false;
    }
  }

  function pluralPosts(count) {
    const n = count % 10, nn = count % 100;
    if (n === 1 && nn !== 11) return "публикация";
    if (n >= 2 && n <= 4 && (nn < 12 || nn > 14)) return "публикации";
    return "публикаций";
  }

  function renderEmpty(title, message, authAction = false) {
    feed.replaceChildren();
    const empty = node("div", "empty-state");
    empty.append(node("span", "empty-state-mark", "✳"), node("strong", "", title), node("p", "", message));
    if (authAction) {
      const button = node("button", "text-button", "Войти или зарегистрироваться →");
      button.type = "button";
      button.addEventListener("click", () => openAuth("login"));
      empty.append(button);
    }
    feed.append(empty);
    $("#feed-count").textContent = "";
    $("#load-more").classList.add("hidden");
  }

  function renderPosts(posts, append = false) {
    if (!append) feed.replaceChildren();
    if (!posts.length && !append) {
      const copy = state.view === "bookmarks"
        ? ["Здесь будет то, что важно", "Сохраняй посты из ленты — они останутся здесь."]
        : state.view === "my-posts"
          ? ["Твоя первая заметка ждёт", "Поделись мыслью — она появится в твоей ленте."]
          : state.view === "profile"
            ? ["Пока нет публикаций", "Посты и репосты этого участника появятся здесь."]
          : ["Пока здесь тихо", "Будь первым, кто поделится мыслью с сообществом."];
      renderEmpty(copy[0], copy[1], false);
      return;
    }
    posts.forEach(post => feed.append(renderPost(post)));
  }

  function renderPost(post) {
    const card = node("article", "post-card");
    card.dataset.postId = post.id;
    const header = node("header", "post-head");
    const avatar = node("span", "avatar post-avatar", post.clan_emoji || "✳");
    const author = node("div", "post-author");
    const authorName = node("button", "profile-link", shortId(post.author_id));
    authorName.type = "button";
    resolveProfile(post.author_id, authorName);
    author.append(authorName, node("small", "", formatDate(post.created_at)));
    const clan = node("span", "post-clan", `${post.clan_emoji || "✳"} ${clanLabel(post.clan_emoji)}`);
    header.append(avatar, author, clan);
    const isOwner = state.user?.id === post.author_id;
    const isAdmin = state.user?.role === "admin";
    if (isOwner || isAdmin) {
      const menu = node("details", "post-menu");
      menu.append(node("summary", "", "···"));
      const actions = node("div", "post-menu-content");
      if (isOwner) {
        const edit = node("button", "", "Редактировать");
        edit.type = "button";
        edit.addEventListener("click", () => editPost(post));
        actions.append(edit);
      }
      const remove = node("button", "delete-action", "Удалить пост");
      remove.type = "button";
      remove.addEventListener("click", () => deletePost(post.id));
      actions.append(remove);
      menu.append(actions);
      header.append(menu);
    }
    card.append(header);
    if (post.repost_of_id) {
      const context = node("div", "repost-context");
      context.append(node("span", "", "↗"), document.createTextNode(` передал(а) мысль дальше · исходный пост ${String(post.repost_of_id).slice(0, 8)}`));
      card.append(context);
    }
    card.append(node("p", "post-content", post.content));
    if (post.top_comment) {
      const featured = node("div", "post-top-comment");
      featured.append(node("div", "top-comment-label", "Комментарий сообщества · " + post.top_comment.likes_count + " ♥"));
      featured.append(node("div", "top-comment-content", post.top_comment.content));
      card.append(featured);
    }
    if (post.liked_by_clans?.length) {
      const clans = node("div", "post-stat-clans");
      post.liked_by_clans.forEach(emoji => clans.append(node("span", "", emoji)));
      card.append(clans);
    }
    const actions = node("div", "post-actions");
    actions.append(actionButton("like", post.liked_by_me ? "♥" : "♡", post.likes_count || 0, Boolean(post.liked_by_me), "Нравится"));
    actions.append(actionButton("comments", "◌", post.comments_count || (post.top_comment ? "Обсудить" : "Ответить"), false, "Комментарии"));
    actions.append(node("span", "post-action-spacer"));
    actions.append(actionButton("repost", "↗", post.reposts_count || "Поделиться", false, "Репост"));
    actions.append(actionButton("bookmark", post.bookmarked_by_me ? "▣" : "▱", "", Boolean(post.bookmarked_by_me), "Сохранить"));
    card.append(actions);
    const comments = node("section", "comments-panel hidden");
    comments.append(node("div", "comments-list"));
    if (state.user) {
      const form = node("form", "comment-form");
      const input = document.createElement("input");
      input.name = "content";
      input.maxLength = 2000;
      input.placeholder = "Напиши что-нибудь доброе…";
      input.setAttribute("aria-label", "Текст комментария");
      const submit = node("button", "", "Ответить");
      submit.type = "submit";
      form.append(input, submit);
      form.addEventListener("submit", event => submitComment(event, post.id, comments));
      comments.append(form);
    } else {
      const signIn = node("button", "text-button", "Войди, чтобы оставить комментарий →");
      signIn.type = "button";
      signIn.addEventListener("click", () => openAuth("login"));
      comments.append(signIn);
    }
    card.append(comments);
    card.addEventListener("click", event => handleCardAction(event, card, post, comments));
    return card;
  }

  function actionButton(action, icon, count, active, label) {
    const button = node("button", `post-action${active ? " is-active" : ""}${action === "like" && active ? " is-liked" : ""}`);
    button.type = "button";
    button.dataset.action = action;
    button.setAttribute("aria-label", label);
    if (action === "like" || action === "bookmark") {
      button.setAttribute("aria-pressed", String(active));
    }
    button.title = label;
    button.append(node("span", "post-action-icon", icon));
    if (count !== "" && count !== undefined && count !== null) button.append(node("span", "post-action-count", String(count)));
    return button;
  }

  async function handleCardAction(event, card, post, commentsPanel) {
    const button = event.target.closest("[data-action]");
    if (!button) return;
    const action = button.dataset.action;
    if (action === "comments") {
      const opening = commentsPanel.classList.contains("hidden");
      commentsPanel.classList.toggle("hidden", !opening);
      if (opening) await loadComments(post.id, commentsPanel);
      return;
    }
    if (!state.user) {
      openAuth("login");
      return;
    }
    try {
      if (action === "like") {
        const method = button.classList.contains("is-liked") ? "DELETE" : "POST";
        const result = await api(`/posts/${post.id}/likes`, { method });
        const count = result?.likes_count ?? post.likes_count;
        const counter = button.querySelector(".post-action-count");
        if (counter) counter.textContent = String(count);
        else button.append(node("span", "post-action-count", String(count)));
        button.classList.toggle("is-liked", method === "POST");
        button.classList.toggle("is-active", method === "POST");
        button.setAttribute("aria-pressed", String(method === "POST"));
        const icon = button.querySelector(".post-action-icon");
        if (icon) icon.textContent = method === "POST" ? "♥" : "♡";
        toast(method === "POST" ? "Твой лайк отправился к автору ♥" : "Лайк убран");
      } else if (action === "bookmark") {
        const method = button.classList.contains("is-active") ? "DELETE" : "POST";
        await api(`/posts/${post.id}/bookmarks`, { method });
        button.classList.toggle("is-active", method === "POST");
        button.setAttribute("aria-pressed", String(method === "POST"));
        const icon = button.querySelector(".post-action-icon");
        if (icon) icon.textContent = method === "POST" ? "▣" : "▱";
        toast(method === "POST" ? "Сохранили. Найдёшь в закладках." : "Убрано из сохранённого");
        if (state.view === "bookmarks" && method === "DELETE") card.remove();
      } else if (action === "repost") {
        await api(`/posts/${post.id}/repost`, { method: "POST" });
        toast("Поделились со своим кругом ↗");
        await loadFeed(false);
      }
    } catch (error) {
      toast(error.message, true);
    }
  }

  async function loadComments(postId, panel) {
    const list = $(".comments-list", panel);
    list.replaceChildren(node("div", "comment-body", "Загружаем разговор…"));
    try {
      const comments = await api(`/posts/${postId}/comments`);
      list.replaceChildren();
      if (!comments.length) {
        list.append(node("div", "comment-body", "Пока без комментариев — можно начать разговор."));
        syncTopComment(panel.closest(".post-card"), comments);
        return;
      }
      comments.forEach(comment => list.append(renderComment(comment)));
      syncTopComment(panel.closest(".post-card"), comments);
    } catch (error) {
      list.replaceChildren(node("div", "comment-body", error.message));
    }
  }

  function syncTopComment(card, comments) {
    let featured = $(".post-top-comment", card);
    if (!comments.length) {
      featured?.remove();
      return;
    }
    if (!featured) {
      featured = node("div", "post-top-comment");
      const actions = $(".post-actions", card);
      card.insertBefore(featured, actions);
    }
    featured.replaceChildren(
      node("div", "top-comment-label", `Комментарий сообщества · ${comments[0].likes_count} ♥`),
      node("div", "top-comment-content", comments[0].content),
    );
  }

  function renderComment(comment) {
    const row = node("div", "comment-item");
    row.dataset.commentId = comment.id;
    const avatar = node("span", "comment-dot comment-avatar");
    avatar.setAttribute("aria-hidden", "true");
    row.append(avatar);
    const body = node("div", "comment-body");
    const authorName = node("button", "profile-link", shortId(comment.author_id));
    authorName.type = "button";
    resolveProfile(comment.author_id, authorName, profile => {
      avatar.textContent = profile.clan_emoji || "";
    });
    body.append(authorName, document.createTextNode(comment.content));
    const like = node("button", "comment-like", `♥ ${comment.likes_count}`);
    like.type = "button";
    like.dataset.commentLike = "true";
    like.classList.toggle("is-active", Boolean(comment.liked_by_me));
    like.setAttribute("aria-pressed", String(Boolean(comment.liked_by_me)));
    row.append(body, like);
    return row;
  }

  async function submitComment(event, postId, panel) {
    event.preventDefault();
    const input = $('input[name="content"]', event.currentTarget);
    const content = input.value.trim();
    if (!content) return;
    try {
      await api(`/posts/${postId}/comments`, { method: "POST", body: JSON.stringify({ content }) });
      input.value = "";
      await loadComments(postId, panel);
      await loadFeed(false);
      toast("Комментарий добавлен");
    } catch (error) {
      toast(error.message, true);
    }
  }

  document.addEventListener("click", async event => {
    const button = event.target.closest("[data-comment-like]");
    if (!button) return;
    if (!state.user) {
      openAuth("login");
      return;
    }
    const row = button.closest("[data-comment-id]");
    try {
      const method = button.classList.contains("is-active") ? "DELETE" : "POST";
      const result = await api(`/comments/${row.dataset.commentId}/likes`, { method });
      if (method === "POST") {
        button.textContent = `♥ ${result.likes_count}`;
        button.classList.add("is-active");
        button.setAttribute("aria-pressed", "true");
      }
      const card = button.closest(".post-card");
      const panel = $(".comments-panel", card);
      await loadComments(card.dataset.postId, panel);
    } catch (error) {
      toast(error.message, true);
    }
  });

  async function publishPost() {
    if (!state.user) return openAuth("login");
    const textarea = $("#post-content");
    const content = textarea.value.trim();
    if (!content) return toast("Напиши пару слов перед публикацией.", true);
    const button = $("#publish-button");
    button.disabled = true;
    try {
      await api("/posts", {
        method: "POST",
        body: JSON.stringify({ author_id: state.user.id, clan_emoji: state.user.clan_emoji, content }),
      });
      textarea.value = "";
      $("#char-count").textContent = "0 / 280";
      state.view = "feed";
      state.clan = "";
      state.page = 1;
      $$(".clan-link").forEach(item => item.classList.remove("selected"));
      state.profileId = "";
      setView("feed");
      toast("Опубликовано. Твоё сообщество увидит это первым ✨");
    } catch (error) {
      toast(error.message, true);
    } finally {
      button.disabled = false;
    }
  }

  async function editPost(post) {
    const content = window.prompt("Измени текст публикации (до 280 символов):", post.content);
    if (content === null) return;
    try {
      await api(`/posts/${post.id}`, { method: "PUT", body: JSON.stringify({ content }) });
      toast("Публикация обновлена");
      loadFeed(false);
    } catch (error) {
      toast(error.message, true);
    }
  }

  async function deletePost(postId) {
    if (!window.confirm("Удалить публикацию? Комментарии и лайки тоже будут удалены.")) return;
    try {
      await api(`/posts/${postId}`, { method: "DELETE" });
      toast("Публикация удалена");
      loadFeed(false);
    } catch (error) {
      toast(error.message, true);
    }
  }

  function openAuth(mode) {
    state.authMode = mode;
    const registering = mode === "register";
    $("#auth-title").textContent = registering ? "Найди своих." : "Рады видеть снова.";
    $("#auth-intro").textContent = registering ? "Создай аккаунт и выбери круг по интересам." : "Войди, чтобы продолжить разговор.";
    $("#auth-submit").innerHTML = registering ? 'Создать аккаунт <span>↗</span>' : 'Войти <span>↗</span>';
    $("#auth-switch-copy").textContent = registering ? "Уже с нами?" : "Впервые здесь?";
    $("#auth-switch").textContent = registering ? "Войти" : "Создать аккаунт";
    $("#clan-picker").classList.toggle("hidden", !registering);
    $("#nickname-field").classList.toggle("hidden", !registering);
    $("#auth-nickname").required = registering;
    $("#auth-nickname").disabled = !registering;
    $("#auth-password").autocomplete = registering ? "new-password" : "current-password";
    $("#auth-error").classList.add("hidden");
    if (!authDialog.open) authDialog.showModal();
  }

  async function submitAuth(event) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const payload = {
      email: String(form.get("email") || "").trim(),
      password: String(form.get("password") || ""),
    };
    if (state.authMode === "register") {
      payload.nickname = String(form.get("nickname") || "").trim();
      payload.clan_emoji = $(".clan-option.selected")?.dataset.emoji || "🦊";
    }
    const button = $("#auth-submit");
    button.disabled = true;
    try {
      const result = await api(state.authMode === "register" ? "/auth/register" : "/auth/login", {
        method: "POST",
        body: JSON.stringify(payload),
      }, true);
      state.token = result.access_token;
      state.user = result.user;
      localStorage.setItem("krug.token", state.token);
      document.body.classList.remove("auth-required");
      authDialog.close();
      updateProfile();
      toast(state.authMode === "register" ? `Добро пожаловать, ${state.user.nickname}! ✨` : "С возвращением!");
      loadFeed(false);
    } catch (error) {
      const message = $("#auth-error");
      message.textContent = error.message;
      message.classList.remove("hidden");
    } finally {
      button.disabled = false;
    }
  }

  async function restoreSession() {
    if (!state.token) {
      updateProfile();
      openAuth("login");
      return;
    }
    try {
      const result = await api("/auth/me", {}, true);
      const claims = tokenClaims(state.token);
      if (
        !claims
        || claims.sub !== result.user.id
        || claims.role !== result.user.role
        || claims.clan_emoji !== result.user.clan_emoji
      ) {
        state.token = "";
        localStorage.removeItem("krug.token");
        document.body.classList.add("auth-required");
        openAuth("login");
        toast("Данные прав аккаунта обновились. Войдите снова.");
        return;
      }
      state.user = result.user;
      document.body.classList.remove("auth-required");
    } catch {
      state.token = "";
      state.user = null;
      localStorage.removeItem("krug.token");
      openAuth("login");
    }
    updateProfile();
    if (state.user) loadFeed(false);
  }

  async function showAdminUsers() {
    try {
      const result = await api("/admin/users", {}, true);
      const list = $("#admin-user-list");
      list.replaceChildren();
      result.data.forEach(user => {
        const row = node("div", "admin-user-row");
        row.append(node("span", "", user.clan_emoji || "✳"));
        const meta = node("div", "admin-user-meta");
        meta.append(node("strong", "", user.email), node("small", "", `ID ${user.id}`));
        row.append(meta, node("span", "role-pill", user.role === "admin" ? "админ" : "участник"));
        list.append(row);
      });
      $("#admin-dialog").showModal();
    } catch (error) {
      toast(error.message, true);
    }
  }

  function closeMobileNav() {
    $(".sidebar").classList.remove("mobile-open");
    $("#mobile-overlay").classList.remove("active");
  }

  $$(".nav-link").forEach(button => button.addEventListener("click", () => setView(button.dataset.view)));
  $$(".clan-link").forEach(button => button.addEventListener("click", () => {
    state.clan = button.dataset.clan;
    state.view = "feed";
    state.page = 1;
    $$(".clan-link").forEach(item => item.classList.toggle("selected", item === button));
    setView("feed");
  }));
  $("#publish-button").addEventListener("click", publishPost);
  $("#post-content").addEventListener("input", event => {
    $("#char-count").textContent = `${event.target.value.length} / 280`;
    $("#char-count").classList.toggle("over-limit", event.target.value.length >= 280);
  });
  $("#load-more").addEventListener("click", () => {
    if (!state.more || state.loading) return;
    state.page += 1;
    loadFeed(true);
  });
  $("#refresh-feed").addEventListener("click", () => {
    state.page = 1;
    loadFeed(false);
  });
  $("#login-open").addEventListener("click", () => openAuth("login"));
  $("#signup-open").addEventListener("click", () => openAuth("register"));
  $("#composer-signup").addEventListener("click", () => openAuth("register"));
  $("#clan-signup").addEventListener("click", () => openAuth("register"));
  $("#profile-chip").addEventListener("click", () => state.user ? openProfile(state.user.id) : openAuth("login"));
  $("#logout-button").addEventListener("click", () => {
    state.token = "";
    state.user = null;
    localStorage.removeItem("krug.token");
    document.body.classList.add("auth-required");
    updateProfile();
    openAuth("login");
    toast("Ты вышел из аккаунта");
  });
  $("#auth-form").addEventListener("submit", submitAuth);
  $("#auth-switch").addEventListener("click", () => openAuth(state.authMode === "register" ? "login" : "register"));
  $("#dialog-close").addEventListener("click", () => {
    if (!document.body.classList.contains("auth-required")) authDialog.close();
  });
  $("#admin-close").addEventListener("click", () => $("#admin-dialog").close());
  $$(".clan-option").forEach(option => option.addEventListener("click", () => {
    $$(".clan-option").forEach(item => item.classList.toggle("selected", item === option));
  }));
  $("#admin-users").addEventListener("click", showAdminUsers);
  $("#mobile-nav-toggle").addEventListener("click", () => {
    $(".sidebar").classList.toggle("mobile-open");
    $("#mobile-overlay").classList.toggle("active");
  });
  $("#mobile-overlay").addEventListener("click", closeMobileNav);
  authDialog.addEventListener("click", event => {
    if (event.target === authDialog && !document.body.classList.contains("auth-required")) authDialog.close();
  });
  authDialog.addEventListener("cancel", event => {
    if (document.body.classList.contains("auth-required")) event.preventDefault();
  });
  $("#admin-dialog").addEventListener("click", event => {
    if (event.target === $("#admin-dialog")) $("#admin-dialog").close();
  });

  restoreSession();
})();

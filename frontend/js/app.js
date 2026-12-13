// frontend/js/app.js
// Mini App shell: Telegram login, the safety-notice popup (every open), bottom navigation, hash router.
// Later screens register themselves:  GA.register("wallet", function (root, ctx) { ... });
// All dynamic text goes through textContent / h(), never innerHTML, so player names cannot inject markup.
(function () {
  "use strict";

  var t = I18N.t;
  var tg = window.Telegram && window.Telegram.WebApp;
  var state = { user: null, balances: null, notice: null, unread: 0 };
  var views = {};
  var current = null;

  // ───────────── tiny DOM helpers ─────────────
  function h(tag, attrs, children) {
    var el = document.createElement(tag);
    Object.keys(attrs || {}).forEach(function (k) {
      var v = attrs[k];
      if (v === null || v === undefined || v === false) { return; }
      if (k === "class") { el.className = v; }
      else if (k === "text") { el.textContent = v; }
      else if (k.slice(0, 2) === "on" && typeof v === "function") { el.addEventListener(k.slice(2), v); }
      else { el.setAttribute(k, v === true ? "" : v); }
    });
    [].concat(children || []).forEach(function (c) {
      if (c === null || c === undefined || c === false) { return; }
      el.appendChild(typeof c === "string" ? document.createTextNode(c) : c);
    });
    return el;
  }

  var ICON = {
    home: "M3 11l9-8 9 8v9a1 1 0 0 1-1 1h-5v-6H9v6H4a1 1 0 0 1-1-1z",
    games: "M6 9h12a4 4 0 0 1 4 4v1a3 3 0 0 1-5.2 2L15 14H9l-1.8 2A3 3 0 0 1 2 14v-1a4 4 0 0 1 4-4zm2 2v2m-1-1h2m7 0h.01m2 0h.01",
    trophy: "M8 21h8m-4-4v4M7 4h10v5a5 5 0 0 1-10 0zM7 6H4v2a3 3 0 0 0 3 3m10-5h3v2a3 3 0 0 1-3 3",
    wallet: "M3 7a2 2 0 0 1 2-2h13v4M3 7v10a2 2 0 0 0 2 2h14a1 1 0 0 0 1-1v-9a1 1 0 0 0-1-1H5a2 2 0 0 1-2-2zm13 6h.01",
    more: "M5 12h.01M12 12h.01M19 12h.01",
    bell: "M6 9a6 6 0 0 1 12 0c0 6 2 7 2 7H4s2-1 2-7zm4 10a2 2 0 0 0 4 0",
    support: "M4 13v-1a8 8 0 0 1 16 0v1m-16 0a2 2 0 0 0 2 2h1v-5H6a2 2 0 0 0-2 2zm16 0a2 2 0 0 1-2 2h-1v-5h1a2 2 0 0 1 2 2zm-3 5a4 4 0 0 1-4 3",
    user: "M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8zm-8 9a8 8 0 0 1 16 0",
    users: "M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8zm-7 10a7 7 0 0 1 14 0m1-17a4 4 0 0 1 0 7m3 10a7 7 0 0 0-4-6",
    plane: "M2 16l20-8-8 14-3-6zm9 0l11-8",
    chart: "M3 3v18h18M7 15l4-4 3 3 5-6",
    warn: "M12 3l10 18H2zm0 7v5m0 3h.01"
  };
  function icon(name) {
    var ns = "http://www.w3.org/2000/svg";
    var svg = document.createElementNS(ns, "svg");
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.setAttribute("fill", "none");
    svg.setAttribute("stroke", "currentColor");
    svg.setAttribute("stroke-width", "1.8");
    svg.setAttribute("stroke-linecap", "round");
    svg.setAttribute("stroke-linejoin", "round");
    svg.setAttribute("aria-hidden", "true");
    var p = document.createElementNS(ns, "path");
    p.setAttribute("d", ICON[name] || ICON.home);
    svg.appendChild(p);
    return svg;
  }

  function toast(msg, kind) {
    var box = document.getElementById("toasts");
    var el = h("div", { class: "toast" + (kind ? " toast--" + kind : ""), text: msg });
    box.appendChild(el);
    setTimeout(function () { el.remove(); }, 3500);
  }

  function errorText(e) {
    if (!e) { return t("err.generic"); }
    if (e.code === "network") { return t("err.network"); }
    if (e.status === 429 || e.code === "rate_limited") { return t("err.rate_limited"); }
    var key = "err." + e.code;
    var s = t(key);
    return s === key ? t("err.generic") : s;
  }

  function haptic(kind) {
    try { if (tg && tg.HapticFeedback) { tg.HapticFeedback.notificationOccurred(kind || "success"); } } catch (e) { /* ignore */ }
  }

  // ───────────── full-page states ─────────────
  function showFullPage(titleKey, bodyText, retry) {
    var app = document.getElementById("app");
    app.replaceChildren(h("div", { class: "boot" }, [
      h("div", { class: "boot__logo", "aria-hidden": "true", text: "GA" }),
      h("h1", { text: t(titleKey) }),
      h("p", { text: bodyText }),
      retry ? h("button", { class: "btn", type: "button", onclick: retry, text: t("boot.fail.retry") }) : null
    ]));
  }

  // ───────────── safety notice (every open) ─────────────
  function showNotice(notice) {
    return new Promise(function (resolve) {
      var lang = I18N.lang;
      var points = (notice.points && (notice.points[lang] || notice.points.bn)) || [];
      var btn = h("button", { class: "btn btn--block", type: "button", text: (notice.button && notice.button[lang]) || "OK" });
      var list = h("ul", {}, points.map(function (p) { return h("li", { text: p }); }));
      var body = h("div", { class: "modal__body" }, [list]);
      var box = h("div", { class: "modal__box", role: "dialog", "aria-modal": "true", "aria-labelledby": "noticeTitle" }, [
        h("h2", { class: "modal__title", id: "noticeTitle" }, [icon("warn"), (notice.title && notice.title[lang]) || t("notice.title")]),
        body,
        h("div", { class: "modal__foot" }, [btn])
      ]);
      var modal = h("div", { class: "modal" }, [box]);
      document.getElementById("overlay").replaceChildren(modal);
      btn.focus();
      btn.addEventListener("click", async function () {
        btn.disabled = true;
        btn.textContent = t("notice.saving");
        try {
          await API.post("/api/v1/auth/notice-ack", { version: notice.version });
        } catch (e) {
          // The popup is a reminder, not a lock: a failed save must not trap the player, but we say so.
          toast(errorText(e), "error");
        }
        modal.remove();
        resolve();
      });
    });
  }

  // ───────────── login ─────────────
  async function login() {
    var initData = tg && tg.initData;
    if (!initData) { return false; }
    var r = await API.login(initData);
    API.setToken(r.token);
    state.user = r.user;
    state.balances = r.balances;
    state.notice = r.notice;
    return true;
  }

  // The token lasts 12h. If the server says 401, quietly log in again once.
  API.onUnauthorized(async function () {
    try { return await login(); } catch (e) { return false; }
  });

  // ───────────── router ─────────────
  var NAV = [
    { id: "home", icon: "home", label: "nav.home" },
    { id: "games", icon: "games", label: "nav.games" },
    { id: "tournaments", icon: "trophy", label: "nav.tournaments" },
    { id: "wallet", icon: "wallet", label: "nav.wallet" },
    { id: "more", icon: "more", label: "nav.more" }
  ];
  var MORE = [
    { id: "notifications", icon: "bell", label: "nav.notifications" },
    { id: "support", icon: "support", label: "nav.support" },
    { id: "referrals", icon: "users", label: "nav.referrals" },
    { id: "profile", icon: "user", label: "nav.profile" }
  ];
  var TAB_OF = { plane: "games", trading: "games", notifications: "more", support: "more", referrals: "more", profile: "more" };

  function route() {
    var raw = (location.hash || "#/home").replace(/^#\/?/, "");
    var parts = raw.split("/");
    var name = parts[0] || "home";
    return { name: name, args: parts.slice(1).map(decodeURIComponent) };
  }

  function go(path) { location.hash = "#/" + path; }

  function renderShell() {
    var app = document.getElementById("app");
    var main = h("main", { class: "view", id: "view", tabindex: "-1" });
    var langBtn = h("button", { class: "chip", type: "button", text: t("lang.switch"), onclick: function () {
      I18N.setLang(I18N.lang === "bn" ? "en" : "bn");
      renderShell();
      render();
    } });
    var top = h("header", { class: "top" }, [
      h("div", { class: "top__title", text: t("app.name") }),
      h("div", { class: "top__right" }, [langBtn])
    ]);
    var nav = h("nav", { class: "nav", "aria-label": "Main" }, NAV.map(function (n) {
      var b = h("button", { class: "nav__item", type: "button", "data-tab": n.id, onclick: function () {
        if (n.id === "more") { openMore(); } else { go(n.id); }
      } }, [icon(n.icon), h("span", { text: t(n.label) })]);
      if (n.id === "more" && state.unread > 0) { b.appendChild(h("span", { class: "dot nav__badge", text: String(Math.min(state.unread, 99)) })); }
      return b;
    }));
    app.replaceChildren(top, main, nav);
  }

  function openMore() {
    var items = MORE.map(function (m) {
      return h("button", { class: "sheet-item", type: "button", onclick: function () {
        document.getElementById("overlay").replaceChildren();
        go(m.id);
      } }, [icon(m.icon), h("span", { text: t(m.label) }),
        m.id === "notifications" && state.unread > 0 ? h("span", { class: "dot", text: String(state.unread) }) : null]);
    });
    var modal = h("div", { class: "modal", onclick: function (e) { if (e.target === modal) { modal.remove(); } } }, [
      h("div", { class: "modal__box", role: "dialog", "aria-modal": "true" }, [
        h("div", { class: "modal__body" }, [h("div", { class: "sheet-list" }, items)]),
        h("div", { class: "modal__foot" }, [h("button", { class: "btn btn--ghost btn--block", type: "button", text: t("action.close"), onclick: function () { modal.remove(); } })])
      ])
    ]);
    document.getElementById("overlay").replaceChildren(modal);
  }

  function markTab(name) {
    var tab = TAB_OF[name] || name;
    document.querySelectorAll(".nav__item").forEach(function (b) {
      if (b.getAttribute("data-tab") === tab) { b.setAttribute("aria-current", "page"); } else { b.removeAttribute("aria-current"); }
    });
  }

  function soon(root) {
    root.replaceChildren(h("div", { class: "empty" }, [h("h2", { text: t("soon.title") }), h("p", { text: t("soon.body") })]));
  }

  function render() {
    var r = route();
    var root = document.getElementById("view");
    if (!root) { return; }
    if (current && typeof current.destroy === "function") { try { current.destroy(); } catch (e) { /* ignore */ } }
    current = null;
    markTab(r.name);
    var view = views[r.name];
    root.replaceChildren();
    if (!view) { soon(root); }
    else { current = view(root, { args: r.args, state: state, go: go }) || null; }
    window.scrollTo(0, 0);
    try {
      if (tg && tg.BackButton) { if (r.name === "home") { tg.BackButton.hide(); } else { tg.BackButton.show(); } }
    } catch (e) { /* ignore */ }
  }

  // ───────────── home ─────────────
  function homeView(root) {
    var bal = state.balances || {};
    var cards = ["coins", "bonus", "reward_pts"].map(function (k) {
      return h("div", { class: "bal bal--" + k }, [
        h("div", { class: "bal__v", text: I18N.num(bal[k] || 0) }),
        h("div", { class: "bal__l", text: t("bal." + k) })
      ]);
    });
    var balBox = h("div", { class: "balances" }, cards);
    var unreadText = h("span", { id: "homeUnread", text: state.unread > 0 ? t("home.unread", { n: I18N.num(state.unread) }) : t("home.noUnread") });
    function game(ic, tk, route) {
      return h("button", { class: "game", type: "button", onclick: function () { go(route); } }, [
        h("div", { class: "game__icon" }, [icon(ic)]),
        h("div", {}, [h("div", { class: "game__t", text: t(tk) }), h("div", { class: "game__d", text: t(tk + ".d") })])
      ]);
    }
    root.replaceChildren(
      h("div", { class: "hello", text: t("home.hello", { name: state.user ? state.user.first_name || "Player" : "" }) }),
      h("div", { class: "section" }, [h("div", { class: "section__title", text: t("home.balances") }), balBox]),
      h("div", { class: "section" }, [
        h("div", { class: "section__title", text: t("home.play") }),
        game("plane", "home.game.plane", "plane"),
        game("chart", "home.game.trading", "trading"),
        game("trophy", "home.game.ff", "tournaments")
      ]),
      h("div", { class: "section" }, [h("button", { class: "card notice-line", type: "button", style: "width:100%;color:inherit;text-align:left", onclick: function () { go("notifications"); } },
        [icon("bell"), unreadText])])
    );
    // refresh balances quietly in case they changed since login
    API.get("/api/v1/wallet").then(function (w) {
      state.balances = w.balances;
      ["coins", "bonus", "reward_pts"].forEach(function (k) {
        var el = root.querySelector(".bal--" + k + " .bal__v");
        if (el) { el.textContent = I18N.num(w.balances[k] || 0); }
      });
    }).catch(function () { /* the login values are still shown */ });
  }

  // ───────────── unread badge (polls rarely: Firestore free plan) ─────────────
  var pollTimer = null;
  async function refreshUnread() {
    if (document.hidden) { return; }
    try {
      var r = await API.get("/api/v1/notifications/unread-count");
      var n = Number(r.count !== undefined ? r.count : r.unread) || 0;
      if (n !== state.unread) {
        state.unread = n;
        var hu = document.getElementById("homeUnread");
        if (hu) { hu.textContent = n > 0 ? t("home.unread", { n: I18N.num(n) }) : t("home.noUnread"); }
        var nav = document.querySelector(".nav");
        if (nav) {
          var more = nav.querySelector('[data-tab="more"]');
          var old = more && more.querySelector(".nav__badge");
          if (old) { old.remove(); }
          if (more && n > 0) { more.appendChild(h("span", { class: "dot nav__badge", text: String(Math.min(n, 99)) })); }
        }
      }
    } catch (e) { /* a missed poll is harmless */ }
  }
  function startPolling() {
    refreshUnread();
    pollTimer = setInterval(refreshUnread, 60000);
    document.addEventListener("visibilitychange", function () { if (!document.hidden) { refreshUnread(); } });
  }

  // ───────────── boot ─────────────
  async function boot() {
    document.getElementById("bootText") && (document.getElementById("bootText").textContent = t("boot.login"));
    try {
      if (tg) {
        tg.ready();
        tg.expand();
        try { tg.setHeaderColor("#0a0e1a"); tg.setBackgroundColor("#0a0e1a"); } catch (e) { /* older clients */ }
        if (tg.BackButton) { tg.BackButton.onClick(function () { history.length > 1 ? history.back() : go("home"); }); }
      }
      var ok = await login();
      if (!ok) { showFullPage("boot.outside.title", t("boot.outside.body")); return; }
    } catch (e) {
      var body = errorText(e);
      if (e && /^account_/.test(e.code || "")) { showFullPage("boot.fail.title", body); return; }
      showFullPage("boot.fail.title", body, boot);
      return;
    }

    renderShell();
    if (!location.hash) { location.hash = "#/home"; }
    render();
    window.addEventListener("hashchange", render);
    startPolling();
    haptic("success");
    await showNotice(state.notice);      // shown on EVERY open
  }

  window.GA = {
    h: h, icon: icon, toast: toast, errorText: errorText, haptic: haptic, go: go, state: state,
    register: function (name, fn) { views[name] = fn; if (document.getElementById("view") && route().name === name) { render(); } }
  };
  views.home = homeView;

  if (document.readyState === "loading") { document.addEventListener("DOMContentLoaded", boot); } else { boot(); }
})();

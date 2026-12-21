// frontend/js/app.js
// Mini App shell: Telegram login, the safety-notice popup (every open), bottom navigation, hash router.
// Later screens register themselves:  GA.register("wallet", function (root, ctx) { ... });
// All dynamic text goes through textContent / h(), never innerHTML, so player names cannot inject markup.
(function () {
  "use strict";

  var t = I18N.t;
  var tg = window.Telegram && window.Telegram.WebApp;
  function avatar(u) {            // Telegram profile photo, or the first letter of the name
    u = u || {};
    var first = (u.first_name || u.username || "?").trim().charAt(0).toUpperCase();
    var ph = h("div", { class: "avatar avatar--ph", text: first });
    if (!u.photo_url) { return ph; }
    var img = h("img", { class: "avatar", src: u.photo_url, alt: "", width: "64", height: "64", referrerpolicy: "no-referrer" });
    img.addEventListener("error", function () { img.replaceWith(ph); });
    return img;
  }
  var state = { user: null, balances: null, notice: null, unread: 0 };
  var views = {};
  var current = null;
  var BOOT_AT = Date.now();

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
    var isKv = /(^|\s)kv(\s|$)/.test(attrs && attrs.class || "");
    [].concat(children || []).forEach(function (c) {
      if (c === null || c === undefined || c === false) { return; }
      // In a "kv" grid every plain string must be its own cell, or two strings would merge into one line.
      if (typeof c === "string") { c = isKv ? h("span", { text: c }) : document.createTextNode(c); }
      el.appendChild(c);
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
    chart: "M3 3v18h18M7 15l4-4 3 3 5-6",
    warn: "M12 3l10 18H2zm0 7v5m0 3h.01",
    dice: "M5 3h14a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2zm3.5 5.5h.01m7 0h.01m-3.5 3.5h.01m-3.5 3.5h.01m7 0h.01"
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

  // Money is stored as integer US cents. 1 USD = 130 BDT, fixed (same rule as the server).
  function usd(c) {
    c = Number(c) || 0;
    var neg = c < 0; c = Math.abs(c);
    return (neg ? "-" : "") + "$" + (c / 100).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  }
  function bdt(c) {
    c = Number(c) || 0;
    return "৳" + ((c * 13) / 10).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  }
  function dt(iso) {
    if (!iso) { return ""; }
    try {
      return new Date(iso).toLocaleString(I18N.lang === "bn" ? "bn-BD" : "en-GB", { dateStyle: "medium", timeStyle: "short" });
    } catch (e) { return iso; }
  }
  function pick(o) { return I18N.lang === "bn" ? (o.bn || o.en) : (o.en || o.bn); }

  // Form helpers shared by every screen.
  function field(label, input, hint) {
    var id = "f" + Math.random().toString(36).slice(2, 8);
    input.id = id;
    return h("div", { class: "field" }, [h("label", { for: id, text: label }), input, hint ? h("div", { class: "field__hint", text: hint }) : null]);
  }
  function copy(text) {
    function done() { toast(I18N.lang === "bn" ? "কপি হয়েছে" : "Copied", "ok"); }
    try {
      if (navigator.clipboard && navigator.clipboard.writeText) { navigator.clipboard.writeText(text).then(done, fallback); return; }
    } catch (e) { /* fall through */ }
    fallback();
    function fallback() {
      var ta = h("textarea", { style: "position:fixed;opacity:0" }); ta.value = text;
      document.body.appendChild(ta); ta.select();
      try { document.execCommand("copy"); done(); } catch (e) { /* ignore */ }
      ta.remove();
    }
  }
  function badge(status, label) { return h("span", { class: "badge badge--" + status, text: label || status }); }
  // Turns Bangla digits into ASCII so "১৩০" works in number fields.
  function asciiDigits(s) { return String(s || "").replace(/[০-৯]/g, function (d) { return "০১২৩৪৫৬৭৮৯".indexOf(d); }); }
  function setBusy(btn, busy, label) { btn.disabled = busy; if (label) { btn.textContent = label; } }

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
    if (e.status === 413) { return t("err.upload_too_big"); }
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
      h("img", { class: "boot__logo boot__logo--still", src: "/img/logo.webp", width: "96", height: "96", alt: "GAME ARENA" }),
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
    state.channelUrl = r.channel_url || null;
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
    { id: "tournaments", icon: "trophy", label: "nav.tournaments" },
    { id: "wallet", icon: "wallet", label: "nav.wallet" },
    { id: "notifications", icon: "bell", label: "nav.notifications" },
    { id: "profile", icon: "user", label: "nav.profile" }
  ];
  var MORE = [
    { id: "support", icon: "support", label: "nav.support" },
    { id: "referrals", icon: "users", label: "nav.referrals" },
    { id: "profile", icon: "user", label: "nav.profile" }
  ];
  var TAB_OF = { support: "home", referrals: "home" };

  function route() {
    // Telegram opens the app with "#tgWebAppData=..." in the address: that is not a screen, so show home.
    var hash = /^#\//.test(location.hash || "") ? location.hash : "#/home";
    var raw = hash.replace(/^#\/?/, "");
    var parts = raw.split("/");
    var name = parts[0] || "home";
    if (state.user && state.user.restricted) { name = "support"; parts = ["support"]; }   // banned/suspended: Support only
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
      h("div", { class: "top__title" }, [h("img", { class: "top__logo", src: "/img/logo-192.png", width: "32", height: "32", alt: "" }), h("span", { text: t("app.name") })]),
      h("div", { class: "top__right" }, [langBtn])
    ]);
    var restricted = !!(state.user && state.user.restricted);
    var navItems = restricted ? [{ id: "support", icon: "support", label: "nav.support" }] : NAV;
    var nav = h("nav", { class: "nav", "aria-label": "Main" }, navItems.map(function (n) {
      var b = h("button", { class: "nav__item", type: "button", "data-tab": n.id, onclick: function () {
        go(n.id);
      } }, [icon(n.icon), h("span", { text: t(n.label) })]);
      if (n.id === "notifications" && state.unread > 0) { b.appendChild(h("span", { class: "dot nav__badge", text: String(Math.min(state.unread, 99)) })); }
      return b;
    }));
    var banner = restricted ? h("div", { class: "ban-banner", role: "alert" }, [
      h("b", { text: t(state.user.status === "suspended" ? "ban.titleSuspended" : "ban.title") }),
      h("span", { text: t("ban.body") })]) : null;
    app.replaceChildren.apply(app, [top, banner, main, nav].filter(Boolean));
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

  I18N.add({
    bn: { "home.seeAll": "সব দেখুন ›", "home.rail.ff": "🔥 ফ্রি ফায়ার ম্যাচ", "home.rail.ludo": "🎲 লুডু কিং ম্যাচ", "home.noMatch": "এখন কোনো আসন্ন ম্যাচ নেই। শীঘ্রই নতুন ম্যাচ আসবে।",
      "home.how": "কীভাবে খেলবেন", "home.s1": "ম্যাচ বেছে জয়েন করুন", "home.s2": "টিম শুরু করলে রুম আইডি পান", "home.s3": "গেমে ঢুকে খেলুন", "home.s4": "প্রমাণ দিন, পুরস্কার জিতুন",
      "home.ref": "বন্ধুকে আমন্ত্রণ করুন", "home.ref.d": "রেফার করে পুরস্কার পান", "home.sup": "সাপোর্ট", "home.sup.d": "কোনো সমস্যা হলে আমাদের জানান" },
    en: { "home.seeAll": "See all ›", "home.rail.ff": "🔥 Free Fire matches", "home.rail.ludo": "🎲 Ludo King matches", "home.noMatch": "No upcoming match right now. New matches are coming soon.",
      "home.how": "How to play", "home.s1": "Pick a match and join", "home.s2": "Get the Room ID when the team starts", "home.s3": "Open the game and play", "home.s4": "Send proof, win the prize",
      "home.ref": "Invite a friend", "home.ref.d": "Refer and earn a reward", "home.sup": "Support", "home.sup.d": "Tell us if something is wrong" }
  });

  // ───────────── home ─────────────
  function homeView(root) {
    var bal = (state.balances && state.balances.balance) || 0;
    var balV = h("div", { class: "wallet-card__usd", text: usd(bal) });
    var balB = h("div", { class: "wallet-card__bdt", text: "≈ " + bdt(bal) });
    var unreadText = h("span", { id: "homeUnread", text: state.unread > 0 ? t("home.unread", { n: I18N.num(state.unread) }) : t("home.noUnread") });
    function rail(game, titleKey) {
      return h("div", { class: "section" }, [
        h("div", { class: "section__head" }, [h("div", { class: "section__title", text: t(titleKey) }),
          h("button", { class: "chip", type: "button", text: t("home.seeAll"), onclick: function () { go("tournaments/" + game); } })]),
        window.GA && GA.homeMatches ? GA.homeMatches(game) : null]);
    }
    var steps = [t("home.s1"), t("home.s2"), t("home.s3"), t("home.s4")].map(function (s, i) {
      return h("div", { class: "how__step" }, [h("span", { class: "how__n", text: I18N.num(i + 1) }), h("span", { text: s })]);
    });
    root.replaceChildren(
      h("div", { class: "profile-head" }, [avatar(state.user), h("div", {}, [h("b", { text: t("home.hello", { name: state.user ? state.user.first_name || "Player" : "" }) }),
        h("span", { text: (state.user && state.user.player_id) ? state.user.player_id : "" })])]),
      h("button", { class: "card wallet-card wallet-card--tap", type: "button", style: "width:100%;color:inherit", onclick: function () { go("wallet"); } }, [
        h("div", { class: "bal__l", text: t("home.balance") }), balV, balB]),
      h("div", { class: "section" }, [h("button", { class: "card notice-line", type: "button", style: "width:100%;color:inherit;text-align:left", onclick: function () { go("notifications"); } },
        [icon("bell"), unreadText])]),
      h("div", { class: "card how" }, [h("div", { class: "item__t", text: t("home.how") }), h("div", { class: "how__steps" }, steps)]),
      rail("freefire", "home.rail.ff"),
      rail("ludo", "home.rail.ludo"),
      h("div", { class: "section" }, [
        h("button", { class: "game", type: "button", onclick: function () { go("referrals"); } }, [
          h("div", { class: "game__icon" }, [icon("users")]),
          h("div", {}, [h("div", { class: "game__t", text: t("home.ref") }), h("div", { class: "game__d", text: t("home.ref.d") })])]),
        h("button", { class: "game", type: "button", onclick: function () { go("support"); } }, [
          h("div", { class: "game__icon" }, [icon("support")]),
          h("div", {}, [h("div", { class: "game__t", text: t("home.sup") }), h("div", { class: "game__d", text: t("home.sup.d") })])])
      ])
    );
    API.get("/api/v1/wallet").then(function (w) {
      state.balances = w.balances;
      balV.textContent = usd(w.balances.balance || 0);
      balB.textContent = "≈ " + bdt(w.balances.balance || 0);
    }).catch(function () { /* the login value is still shown */ });
  }

  // ───────────── unread badge (polls rarely: Firestore free plan) ─────────────
  var pollTimer = null;
  async function refreshUnread() {
    if (document.hidden || (state.user && state.user.restricted)) { return; }
    try {
      var r = await API.get("/api/v1/notifications/unread-count");
      var n = Number(r.count !== undefined ? r.count : r.unread) || 0;
      if (n !== state.unread) {
        state.unread = n;
        var hu = document.getElementById("homeUnread");
        if (hu) { hu.textContent = n > 0 ? t("home.unread", { n: I18N.num(n) }) : t("home.noUnread"); }
        var nav = document.querySelector(".nav");
        if (nav) {
          var more = nav.querySelector('[data-tab="notifications"]');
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
        try { tg.setHeaderColor("#050203"); tg.setBackgroundColor("#050203"); } catch (e) { /* older clients */ }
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

    // Let the logo animation play for a moment even when login is instant.
    var wait = 1700 - (Date.now() - BOOT_AT);
    if (wait > 0) { await new Promise(function (r) { setTimeout(r, wait); }); }
    var boot = document.getElementById("boot");
    if (boot) { boot.classList.add("boot--out"); await new Promise(function (r) { setTimeout(r, 260); }); }
    if (!/^#\//.test(location.hash || "")) { try { history.replaceState(null, "", location.pathname + location.search + "#/home"); } catch (e) { location.hash = "#/home"; } }
    renderShell();
    render();
    window.addEventListener("hashchange", render);
    startPolling();
    haptic("success");
    if (!(state.user && state.user.restricted)) { await showNotice(state.notice); }      // shown on EVERY open
  }

  window.GA = {
    h: h, icon: icon, toast: toast, field: field, copy: copy, badge: badge, avatar: avatar, asciiDigits: asciiDigits, setBusy: setBusy, usd: usd, bdt: bdt, dt: dt, pick: pick, errorText: errorText, haptic: haptic, go: go, state: state,
    register: function (name, fn) { views[name] = fn; if (document.getElementById("view") && route().name === name) { render(); } }
  };
  views.home = homeView;

  if (document.readyState === "loading") { document.addEventListener("DOMContentLoaded", boot); } else { boot(); }
})();

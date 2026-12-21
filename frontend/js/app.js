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
    var restricted0 = !!(state.user && state.user.restricted);
    var top = h("header", { class: "top" }, [
      h("div", { class: "top__title" }, [h("img", { class: "top__logo", src: "/img/logo-192.png", width: "32", height: "32", alt: "" }), h("span", { text: t("app.name") })]),
      h("div", { class: "top__right" }, [restricted0 ? null : h("button", { class: "top-bal", id: "topBal", type: "button", "aria-label": t("home.balance"), onclick: function () { go("wallet"); } }, [
        h("span", { class: "top-bal__usd", id: "topBalUsd" }), h("span", { class: "top-bal__bdt", id: "topBalBdt" })]), restricted0 ? null : h("button", { class: "bell", id: "topBell", type: "button", "aria-label": t("nav.notifications"), onclick: function () { go("notifications"); } }, [icon("bell")])])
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

  // Red number on the bell in the header (and on the bottom tab) = how many unread notifications.
  function paintBell() {
    var n = state.unread || 0, txt = n > 99 ? "99+" : String(n);
    var bell = document.getElementById("topBell");
    if (bell) {
      var old = bell.querySelector(".bell__n"); if (old) { old.remove(); }
      if (n > 0) { bell.appendChild(h("span", { class: "bell__n", text: I18N.num(txt) })); }
    }
    var tab = document.querySelector('.nav [data-tab="notifications"]');
    if (tab) {
      var o2 = tab.querySelector(".nav__badge"); if (o2) { o2.remove(); }
      if (n > 0) { tab.appendChild(h("span", { class: "dot nav__badge", text: txt })); }
    }
  }

  // Balance card in the header (right side), same on every page.
  function paintBal() {
    var u = document.getElementById("topBalUsd"), b = document.getElementById("topBalBdt");
    var bal = (state.balances && state.balances.balance) || 0;
    if (u) { u.textContent = usd(bal); }
    if (b) { b.textContent = "≈ " + bdt(bal); }
  }

  function render() {
    var r = route();
    var root = document.getElementById("view");
    if (!root) { return; }
    if (current && typeof current.destroy === "function") { try { current.destroy(); } catch (e) { /* ignore */ } }
    current = null;
    markTab(r.name);
    paintBell(); paintBal();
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
      "home.how": "কীভাবে খেলবেন", "home.howTap": "প্রতিটি ধাপে চাপ দিলে বিস্তারিত দেখতে পাবেন।",
      "home.s1": "ম্যাচ বেছে জয়েন করুন", "home.s2": "টিম শুরু করলে রুম আইডি পান", "home.s3": "গেমে ঢুকে খেলুন", "home.s4": "প্রমাণ দিন, পুরস্কার জিতুন",
      "home.d1": "১) নিচের \"টুর্নামেন্ট\" ট্যাব থেকে ফ্রি ফায়ার বা লুডু কিং বেছে একটি ম্যাচ খুলুন।\n২) আগে ওয়ালেট ট্যাবে ডিপোজিট করে ব্যালেন্সে টাকা রাখুন। জয়েনের ফি ব্যালেন্স থেকে কাটা হয়।\n৩) \"জয়েন নাউ\" চাপুন। ফ্রি ফায়ারে আপনার গেম UID দুইবার ও গেমের নাম দিন। লুডুতে লুডু কিং-এর প্রোফাইল নাম দিন।\n৪) নিয়ম পড়ে টিক দিয়ে নিশ্চিত করুন। ফ্রি টুর্নামেন্টে (যেমন শুক্রবারের ফ্রি ম্যাচ) জয়েন করতে আগে অন্তত একবার টাকা দিয়ে কোনো ম্যাচে জয়েন করা থাকতে হবে।",
      "home.d2": "ম্যাচ শুরুর আগে রুম আইডি দেখা যায় না। টিম ম্যাচ শুরু করলেই আপনি একটি নোটিফিকেশন পাবেন এবং ম্যাচের পেজে রুম আইডি দেখা যাবে। ফ্রি ফায়ারে রুম আইডির সাথে পাসওয়ার্ডও পাবেন, লুডুতে শুধু রুম আইডি। \"কপি\" বাটন চেপে কপি করে নিন। সময়মতো অ্যাপটি খুলে রাখুন।",
      "home.d3": "গেম খুলে রুম আইডি (ও পাসওয়ার্ড) দিয়ে রুমে ঢুকুন। জয়েনের সময় যে নাম বা UID দিয়েছেন ঠিক সেটাই গেমে ব্যবহার করুন, নাহলে প্রমাণ গ্রহণ হবে না। ফ্রি ফায়ারে কিল ও বুইয়ার জন্য পুরস্কার, লুডুতে প্রথম হলে পুরস্কার। হ্যাক, চিট বা অন্যের হয়ে খেলা নিষিদ্ধ।",
      "home.d4": "ম্যাচ শেষ হলে টিম \"ম্যাচ শেষ\" করবে এবং আপনি নোটিফিকেশন পাবেন। এরপর ২০ মিনিটের মধ্যে ম্যাচের পেজ থেকে প্রমাণের স্ক্রিনশট জমা দিন: ফ্রি ফায়ারে কিল সংখ্যা বা বুইয়া, লুডুতে বিজয়ীর স্ক্রিন। টিম যাচাই করে পুরস্কার আপনার ব্যালেন্সে দেবে। ২০ মিনিট পার হলে প্রমাণ নেওয়া হবে না।",
      "home.ref": "বন্ধুকে আমন্ত্রণ করুন", "home.ref.d": "রেফার করে পুরস্কার পান", "home.sup": "সাপোর্ট", "home.sup.d": "কোনো সমস্যা হলে আমাদের জানান" },
    en: { "home.seeAll": "See all ›", "home.rail.ff": "🔥 Free Fire matches", "home.rail.ludo": "🎲 Ludo King matches", "home.noMatch": "No upcoming match right now. New matches are coming soon.",
      "home.how": "How to play", "home.howTap": "Tap a step to see the details.",
      "home.s1": "Pick a match and join", "home.s2": "Get the Room ID when the team starts", "home.s3": "Open the game and play", "home.s4": "Send proof, win the prize",
      "home.d1": "1) In the Tournaments tab pick Free Fire or Ludo King and open a match.\n2) Deposit in the Wallet tab first so you have a balance. The entry fee is taken from it.\n3) Press Join. For Free Fire enter your game UID twice and your in-game name. For Ludo enter your Ludo King profile name.\n4) Read the rules and tick to confirm. For a free tournament (like the Friday free match) you must have joined at least one paid match before.",
      "home.d2": "The Room ID is hidden before the match. When the team starts the match you get a notification and the Room ID shows on the match page. Free Fire also gives a password, Ludo only a Room ID. Press Copy. Keep the app handy.",
      "home.d3": "Open the game and enter the room with the Room ID (and password). Use exactly the name or UID you gave when joining, or your proof will not be accepted. Free Fire pays for kills and Booyah, Ludo pays the first place. Hacks, cheats and playing for someone else are banned.",
      "home.d4": "When the match ends the team finishes it and you get a notification. Within 20 minutes send your proof screenshot from the match page: kills or Booyah in Free Fire, the winner screen in Ludo. The team checks it and adds the prize to your balance. After 20 minutes proof is not accepted.",
      "home.ref": "Invite a friend", "home.ref.d": "Refer and earn a reward", "home.sup": "Support", "home.sup.d": "Tell us if something is wrong" }
  });

  // ───────────── home ─────────────
  function homeView(root) {
    function rail(game, titleKey) {
      return h("div", { class: "section" }, [
        h("div", { class: "section__head" }, [h("div", { class: "section__title", text: t(titleKey) }),
          h("button", { class: "chip", type: "button", text: t("home.seeAll"), onclick: function () { go("tournaments/" + game); } })]),
        window.GA && GA.homeMatches ? GA.homeMatches(game) : null]);
    }
    function tile(ic, titleKey, descKey, to) {
      return h("button", { class: "tile", type: "button", onclick: function () { go(to); } }, [
        h("div", { class: "tile__ic" }, [icon(ic)]), h("div", { class: "tile__txt" }, [h("div", { class: "tile__t", text: t(titleKey) }), h("div", { class: "tile__d", text: t(descKey) })])]);
    }
    var how = [1, 2, 3, 4].map(function (i) {
      return h("details", { class: "how__item" }, [
        h("summary", {}, [h("span", { class: "how__n", text: I18N.num(i) }), h("span", { class: "how__h", text: t("home.s" + i) })]),
        h("div", { class: "how__d", text: t("home.d" + i) })]);
    });
    root.replaceChildren(
      h("div", { class: "home-head" }, [
        h("div", { class: "profile-head", style: "margin:0" }, [avatar(state.user), h("div", {}, [h("b", { text: t("home.hello", { name: state.user ? state.user.first_name || "Player" : "" }) }),
          h("span", { text: (state.user && state.user.player_id) ? state.user.player_id : "" })])])]),
      h("div", { class: "tile-row" }, [tile("users", "home.ref", "home.ref.d", "referrals"), tile("support", "home.sup", "home.sup.d", "support")]),
      rail("freefire", "home.rail.ff"),
      rail("ludo", "home.rail.ludo"),
      h("div", { class: "card how" }, [h("div", { class: "item__t", text: t("home.how") }), h("div", { class: "how__list" }, how),
        h("div", { class: "field__hint", text: t("home.howTap") })])
    );
    API.get("/api/v1/wallet").then(function (w) {
      state.balances = w.balances;
      paintBal();
    }).catch(function () { /* the login value is still shown */ });
  }

  // ───────────── unread badge (polls rarely: Firestore free plan) ─────────────
  var pollTimer = null;
  async function refreshUnread() {
    if (document.hidden || (state.user && state.user.restricted)) { return; }
    try {
      var r = await API.get("/api/v1/notifications/unread-count");
      var n = Number(r.count !== undefined ? r.count : r.unread) || 0;
      if (n !== state.unread) { state.unread = n; paintBell(); }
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

// frontend/staff/js/core.js
// Team dashboard core: helpers, API client (Bearer token), sign-in (with 2FA), side menu, hash router.
// All text goes through textContent, so names typed by players can never inject markup.
(function () {
  "use strict";

  var S = window.S = { views: {}, perms: [], staff: null };
  function tr(x) { return (window.SBN && typeof x === "string" && Object.prototype.hasOwnProperty.call(window.SBN, x)) ? window.SBN[x] : x; }
  S.tr = tr;
  var ROLE_BN = { management: "সুপার অ্যাডমিন (মালিক)", admin: "অ্যাডমিন (টুর্নামেন্ট ও রুম)", operations: "অপারেশন", support: "সাপোর্ট", team: "টিম" };
  var token = null;
  try { token = sessionStorage.getItem("ga_staff_token"); } catch (e) { token = null; }

  // ───────────── helpers ─────────────
  function h(tag, attrs, children) {
    var el = document.createElement(tag);
    Object.keys(attrs || {}).forEach(function (k) {
      var v = attrs[k];
      if (v === null || v === undefined || v === false) { return; }
      if (k === "class") { el.className = v; }
      else if (k === "text") { el.textContent = tr(v); }
      else if (k === "placeholder") { el.setAttribute(k, tr(v)); }
      else if (k.slice(0, 2) === "on" && typeof v === "function") { el.addEventListener(k.slice(2), v); }
      else { el.setAttribute(k, v === true ? "" : v); }
    });
    [].concat(children || []).forEach(function (c) {
      if (c === null || c === undefined || c === false) { return; }
      el.appendChild(typeof c === "string" ? document.createTextNode(tr(c)) : c);
    });
    return el;
  }
  function stack(el) {          // phone-friendly tables: every row becomes a small card with labels
    var tables = el.querySelectorAll ? el.querySelectorAll("table") : [];
    Array.prototype.forEach.call(tables, function (t) {
      var heads = Array.prototype.map.call(t.querySelectorAll("th"), function (th) { return th.textContent; });
      t.classList.add("stack");
      Array.prototype.forEach.call(t.querySelectorAll("tr"), function (tr) {
        Array.prototype.forEach.call(tr.querySelectorAll("td"), function (td, i) { td.setAttribute("data-label", heads[i] || ""); });
      });
    });
  }
  function fill(el, list) {
    el.replaceChildren.apply(el, [].concat(list).filter(function (x) { return x !== null && x !== undefined && x !== false; }));
    stack(el);
  }
  function usd(c) {
    c = Number(c) || 0; var n = c < 0; c = Math.abs(c);
    return (n ? "-" : "") + "$" + (c / 100).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  }
  function bdt(c) { return "৳" + (((Number(c) || 0) * 13) / 10).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 }); }
  function usdInput(c) { return ((Number(c) || 0) / 100).toFixed(2); }
  function dt(iso) { if (!iso) { return "—"; } try { return new Date(iso).toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "short" }); } catch (e) { return iso; } }
  function badge(status, label) { return h("span", { class: "badge b-" + status, text: tr(label || status) }); }
  function field(label, input, hint) {
    var id = "f" + Math.random().toString(36).slice(2, 8); input.id = id;
    return h("div", { class: "field" }, [h("label", { for: id, text: label }), input, hint ? h("div", { class: "hint", text: hint }) : null]);
  }
  function toast(msg, kind) {
    var el = h("div", { class: "toast " + (kind || ""), text: msg });
    document.getElementById("toasts").appendChild(el); setTimeout(function () { el.remove(); }, 4500);
  }
  function copy(text) {
    try { navigator.clipboard.writeText(text).then(function () { toast("Copied", "ok"); }); } catch (e) { toast("Copy failed", "error"); }
  }
  function can(perm) { return S.perms.indexOf("*") >= 0 || S.perms.indexOf(perm) >= 0; }
  function err(e) {
    if (!e) { return "error"; }
    if (e.code === "network") { return "No connection to the server."; }
    var d = e.detail;
    if (d && typeof d === "object" && !Array.isArray(d) && d.message_bn) { return d.message_bn; }
    var BN = { room_credentials_missing: "আগে রুম আইডি (ও পাসওয়ার্ড) দিন, তারপর ম্যাচ শুরু করুন।", tournament_not_editable: "ম্যাচ শেষ বা বাতিল হয়ে গেছে, তাই আর বদলানো যায় না।",
      start_time_too_soon: "নতুন সময় এখন থেকে অন্তত ৫ মিনিট পরে হতে হবে।", tournament_not_found: "ম্যাচটি পাওয়া যায়নি (হয়তো ডিলেট হয়েছে)।", invalid_status_transition: "এই অবস্থায় এই কাজ করা যায় না।",
      free_needs_paid_entry: "ফ্রি ম্যাচে শুধু তারাই খেলবে যারা আগে টাকা দিয়ে জয়েন করেছে।", email_already_exists: "এই ইমেইল দিয়ে আগেই অ্যাকাউন্ট আছে।", telegram_id_in_use: "এই টেলিগ্রাম আইডি অন্য কারো অ্যাকাউন্টে আছে।",
      invalid_telegram_id: "টেলিগ্রাম আইডি ঠিক নয় (শুধু সংখ্যা)।", password_too_short: "পাসওয়ার্ড কমপক্ষে ১২ অক্ষরের হতে হবে।", invalid_email: "ইমেইল ঠিক নয়।", forbidden: "এই কাজ আপনার দায়িত্বে নেই।" };
    if (BN[e.code]) { return BN[e.code]; }
    return e.code || "error";
  }

  // Modal that asks for one or more values. Resolves with {name: value} or null if cancelled.
  function ask(opts) {
    return new Promise(function (resolve) {
      var inputs = {};
      var fields = (opts.fields || []).map(function (f) {
        var inp;
        if (f.type === "select") { inp = h("select"); (f.options || []).forEach(function (o) { inp.appendChild(h("option", { value: o[0], text: o[1] })); }); }
        else if (f.type === "textarea") { inp = h("textarea", { placeholder: f.placeholder || "" }); }
        else { inp = h("input", { type: f.type || "text", placeholder: f.placeholder || "" }); }
        if (f.value !== undefined) { inp.value = f.value; }
        inputs[f.name] = inp; return field(f.label, inp, f.hint);
      });
      var ok = h("button", { class: "btn " + (opts.danger ? "btn--bad" : ""), type: "button", text: opts.ok || "OK" });
      var no = h("button", { class: "btn btn--ghost", type: "button", text: "Cancel" });
      var modal = h("div", { class: "modal" }, [h("div", { class: "modal__box", role: "dialog", "aria-modal": "true" }, [
        h("h2", { text: opts.title }), opts.text ? h("p", { class: "hint", text: opts.text }) : null].concat(fields, [h("div", { class: "row", style: "margin-top:14px" }, [ok, no])]))]);
      function close(v) { modal.remove(); resolve(v); }
      ok.addEventListener("click", function () {
        var out = {}; Object.keys(inputs).forEach(function (k) { out[k] = inputs[k].value.trim(); });
        for (var i = 0; i < (opts.fields || []).length; i++) { var f = opts.fields[i]; if (f.required && !out[f.name]) { toast(f.label + " required", "error"); return; } }
        close(out);
      });
      no.addEventListener("click", function () { close(null); });
      document.getElementById("overlay").appendChild(modal);
      var first = modal.querySelector("input,textarea"); if (first) { first.focus(); } else { ok.focus(); }
    });
  }

  // ───────────── API ─────────────
  function ApiError(status, code, detail) { this.status = status; this.code = code; this.detail = detail; }
  async function api(method, path, body) {
    var headers = { Accept: "application/json" };
    if (token) { headers.Authorization = "Bearer " + token; }
    var init = { method: method, headers: headers, cache: "no-store" };
    if (body !== undefined) { headers["Content-Type"] = "application/json"; init.body = JSON.stringify(body); }
    var res;
    try { res = await fetch("/api/v1/staff" + path, init); } catch (e) { throw new ApiError(0, "network", null); }
    var text = await res.text(), data = null;
    if (text) { try { data = JSON.parse(text); } catch (e) { data = null; } }
    if (res.status === 401 && path !== "/auth/login" && token) { signOut(true); }
    if (!res.ok) {
      var d = data && data.detail;
      throw new ApiError(res.status, typeof d === "string" ? d : (d && d.code) || "error", d);
    }
    return data;
  }
  S.h = h; S.fill = fill; S.usd = usd; S.bdt = bdt; S.usdInput = usdInput; S.dt = dt; S.badge = badge; S.field = field;
  S.toast = toast; S.copy = copy; S.can = can; S.err = err; S.ask = ask; S.api = api;
  S.get = function (p) { return api("GET", p); };
  S.post = function (p, b) { return api("POST", p, b === undefined ? {} : b); };
  S.patch = function (p, b) { return api("PATCH", p, b); };
  S.view = function (name, label, perm, fn, desc) { S.views[name] = { label: label, perm: perm, fn: fn, desc: desc || "" }; };
  S.role = function (r) { return ROLE_BN[r] || r; };
  S.tabs = function (names, current, onPick) {
    return h("div", { class: "tabs", role: "tablist" }, names.map(function (n) {
      return h("button", { class: "tab", type: "button", role: "tab", "aria-selected": String(n[0] === current), text: n[1], onclick: function () { onPick(n[0]); } });
    }));
  };
  // In-app image viewer (links with target=_blank do not open inside the Telegram WebView).
  S.lightbox = function (url) {
    if (!url) { return; }
    var box = h("div", { style: "position:fixed;inset:0;z-index:9999;background:rgba(0,0,0,.92);display:flex;flex-direction:column;align-items:center;justify-content:center;padding:10px" });
    function close() { box.remove(); }
    var img = h("img", { src: url, alt: "", referrerpolicy: "no-referrer", style: "max-width:100%;max-height:78vh;object-fit:contain;border-radius:8px" });
    var bar = h("div", { class: "row", style: "margin-top:12px;justify-content:center" }, [
      h("button", { class: "btn", type: "button", text: "✕ বন্ধ করুন", onclick: close }),
      h("a", { class: "btn btn--ghost", href: url, target: "_blank", rel: "noopener noreferrer", text: "নতুন ট্যাবে খুলুন" })]);
    box.addEventListener("click", function (ev) { if (ev.target === box) { close(); } });
    box.appendChild(img); box.appendChild(bar); document.body.appendChild(box);
  };
  // Runs an action button: disables it, reports errors, reloads on success.
  S.act = async function (btn, fn, okMsg, reload) {
    btn.disabled = true;
    try { await fn(); if (okMsg) { toast(okMsg, "ok"); } if (reload) { reload(); } }
    catch (e) { toast(err(e), "error"); btn.disabled = false; }
  };

  // ───────────── sign-in ─────────────
  var TG = (window.Telegram && window.Telegram.WebApp && window.Telegram.WebApp.initData) ? window.Telegram.WebApp : null;
  S.inTelegram = !!TG;
  var manualSignOut = false;
  function signOut(expired) {
    token = null; S.staff = null; S.perms = []; S.dash = null; stopPolling();
    try { sessionStorage.removeItem("ga_staff_token"); } catch (e) { /* ignore */ }
    manualSignOut = !expired;
    showLogin(expired ? "সেশন শেষ হয়েছে। আবার সাইন ইন করুন।" : "");
  }
  // Inside the Admin bot's Mini App the team member is recognised by Telegram: no password needed.
  async function telegramSignIn() {
    var r = await api("POST", "/auth/telegram", { init_data: TG.initData });
    token = r.token;
    try { sessionStorage.setItem("ga_staff_token", token); } catch (e) { /* ignore */ }
    await start();
  }
  var TG_ERR = { not_authorized: "এই টেলিগ্রাম অ্যাকাউন্টের টিম প্যানেলে ঢোকার অনুমতি নেই।", admin_bot_not_configured: "অ্যাডমিন বট এখনো সেটআপ হয়নি (ADMIN_BOT_TOKEN নেই)।",
    invalid_init_data: "টেলিগ্রামের পরিচয় যাচাই হয়নি। অ্যাপ বন্ধ করে আবার খুলুন।", no_staff_account: "কোনো ম্যানেজমেন্ট অ্যাকাউন্ট নেই। আগে ইমেইল-পাসওয়ার্ড দিয়ে একবার ঢুকে অ্যাকাউন্ট বানান।" };
  function showLogin(note) {
    var tgNote = null;
    if (TG && !manualSignOut) {
      fill(document.getElementById("root"), h("div", { class: "login" }, [h("div", { style: "text-align:center" }, [h("img", { src: "/img/logo.webp", width: "96", height: "96", alt: "", style: "border-radius:50%" })]),
        h("p", { class: "hint", style: "text-align:center", text: "টেলিগ্রামের মাধ্যমে ঢোকা হচ্ছে…" })]));
      telegramSignIn().catch(function (e) {
        manualSignOut = true;
        var uid = TG.initDataUnsafe && TG.initDataUnsafe.user ? TG.initDataUnsafe.user.id : "";
        showLogin((TG_ERR[e.code] || S.err(e)) + (uid ? " আপনার টেলিগ্রাম আইডি: " + uid : ""));
      });
      return;
    }
    if (TG) { tgNote = "চাইলে ইমেইল ও পাসওয়ার্ড দিয়েও ঢুকতে পারেন।"; }
    var email = h("input", { type: "email", autocomplete: "username" });
    var pass = h("input", { type: "password", autocomplete: "current-password" });
    var code = h("input", { type: "text", inputmode: "numeric", autocomplete: "one-time-code", maxlength: "10" });
    var codeWrap = h("div", { style: "display:none" }, [field("2FA code", code)]);
    var go = h("button", { class: "btn", type: "button", text: "Sign in", style: "margin-top:14px;width:100%" });
    var msg = h("div", { class: "hint", text: note || tgNote || "" });
    async function submit() {
      go.disabled = true; msg.textContent = "";
      try {
        var body = { email: email.value.trim(), password: pass.value };
        if (code.value.trim()) { body.code = code.value.trim(); }
        var r = await api("POST", "/auth/login", body);
        token = r.token;
        try { sessionStorage.setItem("ga_staff_token", token); } catch (e) { /* ignore */ }
        pass.value = "";
        await start();
      } catch (e) {
        go.disabled = false;
        if (e.code === "totp_required") { codeWrap.style.display = "block"; code.focus(); msg.textContent = tr("Enter the 6-digit code from your authenticator app."); }
        else { msg.textContent = tr(e.code === "invalid_credentials" ? "Wrong email, password or code." : e.code === "account_locked" ? "Too many failures. Try again in 15 minutes." : err(e)); }
      }
    }
    go.addEventListener("click", submit);
    [email, pass, code].forEach(function (i) { i.addEventListener("keydown", function (ev) { if (ev.key === "Enter") { submit(); } }); });
    fill(document.getElementById("root"), h("div", { class: "login" }, [
      h("div", { style: "text-align:center" }, [h("img", { src: "/img/logo.webp", width: "96", height: "96", alt: "", style: "border-radius:50%" })]), h("h2", { text: "GAME ARENA টিম প্যানেল", style: "text-align:center" }), field("Email", email), field("Password", pass), codeWrap, go, msg]));
  }

  // ───────────── shell and router ─────────────
  // [group, short Bangla help shown on the Home cards and at the top of each page]
  var META = {
    overview: ["", "আজকের কাজের সারসংক্ষেপ। নিচের কার্ডে চাপ দিয়ে সরাসরি কাজে যান।"],
    payments: ["টাকা", "প্লেয়ারদের ডিপোজিট অ্যাপ্রুভ/বাতিল করুন এবং উইথড্রের টাকা পাঠিয়ে \"পেইড\" করুন। এখানে প্রতিটি কাজ ভালো করে মিলিয়ে করুন।"],
    freefire: ["টুর্নামেন্ট", "শুধু ফ্রি ফায়ার ম্যাচ। বানান, সময় বদলান, রুম আইডি ও পাসওয়ার্ড দিন, ম্যাচ শুরু ও শেষ করুন, প্রয়োজনে ডিলেট করুন।"],
    ludo: ["টুর্নামেন্ট", "শুধু লুডু কিং ম্যাচ। বানান, সময় বদলান, রুম আইডি দিন, ম্যাচ শুরু ও শেষ করুন, প্রয়োজনে ডিলেট করুন।"],
    tournaments: ["", ""],
    proofs: ["টুর্নামেন্ট", "প্লেয়াররা ম্যাচ শেষে যে স্ক্রিনশট দিয়েছে তা দেখে কিল ও বুইয়া ঠিক থাকলে অ্যাপ্রুভ করুন। অ্যাপ্রুভ করলে পুরস্কার ব্যালেন্সে যোগ হয়।"],
    players: ["প্লেয়ার", "যেকোনো Free Fire UID দিয়ে প্লেয়ারের নাম, লেভেল ইত্যাদি দেখুন।"],
    users: ["প্লেয়ার", "প্লেয়ারকে খুঁজুন, ব্যালেন্স ও লেনদেন দেখুন, ব্যান বা সমন্বয় করুন।"],
    support: ["প্লেয়ার", "প্লেয়ারদের পাঠানো সমস্যার টিকিটে উত্তর দিন।"],
    notify: ["প্লেয়ার", "সব প্লেয়ার বা একজনকে নোটিফিকেশন পাঠান (টেলিগ্রামেও যায়)।"],
    referrals: ["প্লেয়ার", "রেফারেল যাচাই করে পুরস্কার অনুমোদন বা বাতিল করুন।"],
    settings: ["সেটআপ", "আপনার bKash/Nagad নম্বর ও USDT ঠিকানা, লিমিট এবং সব টুর্নামেন্টের জন্য ডিফল্ট নিয়ম এখানে ঠিক করুন।"],
    accounts: ["সেটআপ", "নতুন অ্যাডমিন বা টিম সদস্য যোগ করুন, দায়িত্ব ঠিক করুন, প্রয়োজনে বন্ধ করুন।"],
    audit: ["সেটআপ", "কে কখন কী করেছে তার লগ।"],
    security: ["সেটআপ", "নিজের পাসওয়ার্ড বদলান এবং ২-ধাপ নিরাপত্তা (2FA) চালু করুন।"]
  };
  var ORDER = ["overview", "payments", "freefire", "ludo", "proofs", "players", "users", "support", "notify", "settings", "accounts", "audit", "security"];
  function route() { return (location.hash || "#/overview").replace(/^#\/?/, "").split("/")[0] || "overview"; }
  function allowed() { return ORDER.filter(function (n) { var v = S.views[n]; return v && (!v.perm || can(v.perm)); }); }
  S.meta = META; S.allowed = allowed;
  function closeMenu() { document.body.classList.remove("menu-open"); }

  // ───────────── red badges: pending work and unread activity ─────────────
  // Numbers come from /dashboard (cached on the server, polled once a minute while the app is visible).
  var SEEN_KEY = "ga_staff_seen_at", pollTimer = null, lastPoll = 0, hooks = [];
  S.dash = null;
  function seenAt() { try { return localStorage.getItem(SEEN_KEY) || ""; } catch (e) { return ""; } }
  function newest() { var ev = S.dash && S.dash.events; return ev && ev.length ? ev[0].at || "" : ""; }
  S.markSeen = function () { var n = newest(); if (n) { try { localStorage.setItem(SEEN_KEY, n); } catch (e) { /* ignore */ } } updateBadges(); };
  S.unread = function () {
    var ev = S.dash && S.dash.events, s = seenAt();
    if (!ev) { return 0; }
    if (!s) { return Math.min(ev.length, 99); }
    return ev.filter(function (e) { return e.at && e.at > s; }).length;
  };
  S.isNew = function (e) { var s = seenAt(); return !!(e.at && (!s || e.at > s)); };
  function badgeCounts() {
    var c = (S.dash && S.dash.counts) || {};
    return { overview: S.unread(), payments: (c.pending_deposits || 0) + (c.pending_withdrawals || 0), proofs: c.pending_proofs || 0, support: c.open_tickets || 0 };
  }
  S.onDash = function (fn) { hooks = [fn]; };           // the Home page registers one listener; replaced each time it renders
  function updateBadges() {
    var b = badgeCounts(), total = b.payments + b.proofs + b.support + (route() === "overview" ? 0 : b.overview);
    var side = document.getElementById("side");
    if (side) { fill(side, sideContent()); }
    var btn = document.querySelector(".menu-btn");
    if (btn) { btn.classList.toggle("has-alert", total > 0); }
    try { document.title = (total > 0 ? "(" + total + ") " : "") + "GAME ARENA টিম"; } catch (e) { /* ignore */ }
  }
  async function refreshDash(force) {
    if (!S.staff || !can("overview.read") || (document.hidden && !force)) { return; }
    if (!force && Date.now() - lastPoll < 15000) { return; }
    lastPoll = Date.now();
    try {
      var before = S.unread() + badgeCounts().payments + badgeCounts().proofs + badgeCounts().support;
      S.dash = await S.get("/dashboard");
      if (route() === "overview") { S.markSeen(); }
      updateBadges();
      hooks.forEach(function (fn) { try { fn(S.dash); } catch (e) { /* ignore */ } });
      var after = S.unread() + badgeCounts().payments + badgeCounts().proofs + badgeCounts().support;
      if (before !== null && after > before && TG && TG.HapticFeedback) { try { TG.HapticFeedback.notificationOccurred("warning"); } catch (e) { /* ignore */ } }
    } catch (e) { /* badges are optional */ }
  }
  S.refreshDash = function () { return refreshDash(true); };
  function startPolling() { stopPolling(); refreshDash(true); pollTimer = setInterval(function () { refreshDash(false); }, 60000); }
  function stopPolling() { if (pollTimer) { clearInterval(pollTimer); pollTimer = null; } }
  document.addEventListener("visibilitychange", function () { if (!document.hidden) { refreshDash(false); } });

  function menu() {
    var cur = route(), items = [], group = null, b = badgeCounts();
    allowed().forEach(function (n) {
      var g = META[n] && META[n][0];
      if (g && g !== group) { items.push(h("div", { class: "side__group", text: g })); group = g; }
      var count = n === "overview" && cur === "overview" ? 0 : (b[n] || 0);
      items.push(h("a", { href: "#/" + n, "aria-current": n === cur ? "page" : null, onclick: closeMenu }, [h("span", { text: S.views[n].label }),
        count > 0 ? h("span", { class: "dot", text: count > 99 ? "99+" : String(count) }) : null]));
    });
    return items;
  }
  function sideContent() {
    return [h("div", { class: "side__brand" }, [h("img", { src: "/img/logo-192.png", alt: "", width: "34", height: "34" }), h("b", { text: "GAME ARENA" })])].concat(menu(), [
      h("div", { class: "who" }, [h("div", { text: S.staff.display_name }), h("div", { class: "hint", text: S.role(S.staff.role) })]),
      h("button", { class: "btn btn--ghost btn--sm", type: "button", style: "margin:8px 12px", text: "Sign out", onclick: async function () { try { await S.post("/auth/logout"); } catch (e) { /* ignore */ } signOut(false); } })]);
  }
  function render() {
    var main = document.getElementById("main"), side = document.getElementById("side");
    if (!main) { return; }
    closeMenu();
    var name = route(), v = S.views[name];
    document.getElementById("pageTitle").textContent = v ? tr(v.label) : "";
    hooks = [];
    fill(side, sideContent());
    if (!v) { if (location.hash !== "#/overview") { location.replace("#/overview"); } return; }
    if (v.perm && !can(v.perm)) { fill(main, h("div", { class: "card", text: "এই পেজটি আপনার দায়িত্বের মধ্যে নেই। বাঁ পাশের মেনু থেকে অন্য পেজ বেছে নিন।" })); return; }
    var holder = h("div");
    fill(main, [name === "overview" ? null : h("div", { class: "intro" }, [h("b", { text: v.label }), h("span", { text: (META[name] || [])[1] || "" })]), holder]);
    window.scrollTo(0, 0);
    try { v.fn(holder, location.hash.replace(/^#\/?/, "").split("/").slice(1)); } catch (e) { fill(holder, h("div", { class: "card", text: "Screen error: " + e.message })); }
    if (name === "overview" && S.dash) { S.markSeen(); }
  }
  async function start() {
    var me;
    try { me = await S.get("/auth/me"); } catch (e) { if (token) { signOut(true); } return; }
    S.staff = me.staff; S.perms = me.permissions || [];
    fill(document.getElementById("root"), h("div", { class: "layout" }, [
      h("header", { class: "topbar" }, [h("button", { class: "menu-btn", type: "button", "aria-label": "Menu", text: "☰ মেনু", onclick: function () { document.body.classList.toggle("menu-open"); } }), h("div", { class: "topbar__title", id: "pageTitle" })]),
      h("div", { class: "scrim", onclick: closeMenu }),
      h("nav", { class: "side", id: "side", "aria-label": "Menu" }), h("main", { class: "main", id: "main" })]));
    if (!location.hash) { location.hash = "#/overview"; }
    render();
    startPolling();
  }
  window.addEventListener("hashchange", function () { if (S.staff) { render(); refreshDash(false); } });
  window.addEventListener("load", function () {
    if (TG) { try { TG.ready(); TG.expand(); } catch (e) { /* ignore */ } }
    if (token) { start(); } else { showLogin(""); }
  });
})();

// frontend/staff/js/core.js
// Team dashboard core: helpers, API client (Bearer token), sign-in (with 2FA), side menu, hash router.
// All text goes through textContent, so names typed by players can never inject markup.
(function () {
  "use strict";

  var S = window.S = { views: {}, perms: [], staff: null };
  var token = null;
  try { token = sessionStorage.getItem("ga_staff_token"); } catch (e) { token = null; }

  // ───────────── helpers ─────────────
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
  function fill(el, list) { el.replaceChildren.apply(el, [].concat(list).filter(function (x) { return x !== null && x !== undefined && x !== false; })); }
  function usd(c) {
    c = Number(c) || 0; var n = c < 0; c = Math.abs(c);
    return (n ? "-" : "") + "$" + (c / 100).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  }
  function bdt(c) { return "৳" + (((Number(c) || 0) * 13) / 10).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 }); }
  function usdInput(c) { return ((Number(c) || 0) / 100).toFixed(2); }
  function dt(iso) { if (!iso) { return "—"; } try { return new Date(iso).toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "short" }); } catch (e) { return iso; } }
  function badge(status, label) { return h("span", { class: "badge b-" + status, text: label || status }); }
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
    return e.code || "error";
  }

  // Modal that asks for one or more values. Resolves with {name: value} or null if cancelled.
  function ask(opts) {
    return new Promise(function (resolve) {
      var inputs = {};
      var fields = (opts.fields || []).map(function (f) {
        var inp = f.type === "textarea" ? h("textarea", { placeholder: f.placeholder || "" }) : h("input", { type: f.type || "text", placeholder: f.placeholder || "" });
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
  S.view = function (name, label, perm, fn) { S.views[name] = { label: label, perm: perm, fn: fn }; };
  S.tabs = function (names, current, onPick) {
    return h("div", { class: "tabs", role: "tablist" }, names.map(function (n) {
      return h("button", { class: "tab", type: "button", role: "tab", "aria-selected": String(n[0] === current), text: n[1], onclick: function () { onPick(n[0]); } });
    }));
  };
  // Runs an action button: disables it, reports errors, reloads on success.
  S.act = async function (btn, fn, okMsg, reload) {
    btn.disabled = true;
    try { await fn(); if (okMsg) { toast(okMsg, "ok"); } if (reload) { reload(); } }
    catch (e) { toast(err(e), "error"); btn.disabled = false; }
  };

  // ───────────── sign-in ─────────────
  function signOut(expired) {
    token = null; S.staff = null; S.perms = [];
    try { sessionStorage.removeItem("ga_staff_token"); } catch (e) { /* ignore */ }
    showLogin(expired ? "Session ended. Sign in again." : "");
  }
  function showLogin(note) {
    var email = h("input", { type: "email", autocomplete: "username" });
    var pass = h("input", { type: "password", autocomplete: "current-password" });
    var code = h("input", { type: "text", inputmode: "numeric", autocomplete: "one-time-code", maxlength: "10" });
    var codeWrap = h("div", { style: "display:none" }, [field("2FA code", code)]);
    var go = h("button", { class: "btn", type: "button", text: "Sign in", style: "margin-top:14px;width:100%" });
    var msg = h("div", { class: "hint", text: note || "" });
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
        if (e.code === "totp_required") { codeWrap.style.display = "block"; code.focus(); msg.textContent = "Enter the 6-digit code from your authenticator app."; }
        else { msg.textContent = e.code === "invalid_credentials" ? "Wrong email, password or code." : e.code === "account_locked" ? "Too many failures. Try again in 15 minutes." : err(e); }
      }
    }
    go.addEventListener("click", submit);
    [email, pass, code].forEach(function (i) { i.addEventListener("keydown", function (ev) { if (ev.key === "Enter") { submit(); } }); });
    fill(document.getElementById("root"), h("div", { class: "login" }, [
      h("h2", { text: "GAME ARENA Team" }), field("Email", email), field("Password", pass), codeWrap, go, msg]));
  }

  // ───────────── shell and router ─────────────
  var ORDER = ["overview", "payments", "tournaments", "proofs", "players", "users", "support", "notify", "referrals", "settings", "accounts", "audit", "security"];
  function route() { return (location.hash || "#/overview").replace(/^#\/?/, "").split("/")[0] || "overview"; }
  function menu() {
    var cur = route();
    return ORDER.filter(function (n) { var v = S.views[n]; return v && (!v.perm || can(v.perm)); }).map(function (n) {
      return h("a", { href: "#/" + n, "aria-current": n === cur ? "page" : null, text: S.views[n].label });
    });
  }
  function render() {
    var main = document.getElementById("main"), side = document.getElementById("side");
    if (!main) { return; }
    var name = route(), v = S.views[name];
    var links = menu(); fill(side, [h("h1", { text: "GAME ARENA" })].concat(links, [h("div", { class: "who", text: S.staff.display_name + " · " + S.staff.role }),
      h("button", { class: "btn btn--ghost btn--sm", type: "button", style: "margin:8px", text: "Sign out", onclick: async function () { try { await S.post("/auth/logout"); } catch (e) { /* ignore */ } signOut(false); } })]));
    if (!v || (v.perm && !can(v.perm))) { fill(main, h("div", { class: "card", text: "Not available for your role." })); return; }
    fill(main, h("div", { class: "hint", text: "Loading…" }));
    var holder = h("div"); fill(main, holder);
    try { v.fn(holder, location.hash.replace(/^#\/?/, "").split("/").slice(1)); } catch (e) { fill(holder, h("div", { class: "card", text: "Screen error: " + e.message })); }
  }
  async function start() {
    var me;
    try { me = await S.get("/auth/me"); } catch (e) { signOut(false); return; }
    S.staff = me.staff; S.perms = me.permissions || [];
    fill(document.getElementById("root"), h("div", { class: "layout" }, [h("nav", { class: "side", id: "side", "aria-label": "Menu" }), h("main", { class: "main", id: "main" })]));
    if (!location.hash) { location.hash = "#/overview"; }
    render();
  }
  window.addEventListener("hashchange", function () { if (S.staff) { render(); } });
  window.addEventListener("load", function () { if (token) { start(); } else { showLogin(""); } });
})();

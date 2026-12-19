// frontend/staff/js/players.js
// Players: account search and actions, Free Fire UID checker (GamesKinbo), tournament bulk check.
(function () {
  "use strict";
  var S = window.S, h = S.h;
  var LABELS = { nickname: "নাম", level: "লেভেল", exp: "EXP", region: "রিজিয়ন", likes: "লাইক", last_login: "শেষ লগইন", created_at: "অ্যাকাউন্ট খোলা", season_id: "সিজন",
    br_max_rank: "BR সর্বোচ্চ র‍্যাংক", br_rank_points: "BR পয়েন্ট", cs_max_rank: "CS সর্বোচ্চ র‍্যাংক", cs_rank_points: "CS পয়েন্ট" };
  var ERR = { api_not_configured: "সার্ভারে GamesKinbo কী সেট করা নেই।", quota_exhausted: "আজকের কোটা শেষ। পরে চেষ্টা করুন।", provider_rate_limited: "অনেক দ্রুত চেক হচ্ছে। এক মিনিট অপেক্ষা করুন।",
    provider_invalid_uid: "এই UID-তে কোনো প্লেয়ার পাওয়া যায়নি।", invalid_uid: "UID ৬ থেকে ১৪ সংখ্যার হতে হবে।", provider_timeout: "সার্ভিস সময়মতো উত্তর দেয়নি।", provider_unauthorized: "API কী গ্রহণ হয়নি।", rate_limited: "একটু আস্তে করুন।" };
  var PLAN_BN = { free: "ফ্রি প্ল্যান" };

  function playerCard(r) {
    var p = r.player, rows = [];
    Object.keys(LABELS).forEach(function (k) {
      var v = p[k]; rows.push(h("span", { text: LABELS[k] })); rows.push(h("span", { text: v === null || v === undefined ? "Not Available" : String(v) }));
    });
    var extra = p.extra && Object.keys(p.extra).length ? [h("details", { class: "xtra" }, [h("summary", { text: "অতিরিক্ত তথ্য দেখুন (যাচাই করা নয়)" })].concat(Object.keys(p.extra).map(function (k) { return h("div", { text: k + ": " + (typeof p.extra[k] === "object" ? JSON.stringify(p.extra[k]) : String(p.extra[k])) }); })))] : null;
    return h("div", { class: "card" }, [h("div", { class: "row" }, [h("b", { text: "UID " + p.uid }), h("span", { class: "badge", text: r.source === "cache" ? "cached " + Math.round(r.age_seconds / 60) + " min" : "live" }),
      r.stale ? h("span", { class: "badge b-pending", text: "stale" }) : null]), r.warning ? h("div", { class: "hint", text: "Note: " + (ERR[r.warning] || r.warning) }) : null,
      h("div", { class: "kv", style: "margin-top:8px" }, rows), ].concat(extra || []));
  }

  S.view("players", "UID checker", "players.lookup", function (root) {
    var uid = h("input", { inputmode: "numeric", placeholder: "Free Fire UID" }), region = h("select");
    region.appendChild(h("option", { value: "", text: "রিজিয়ন: অটো" }));
    var out = h("div"), hist = h("div"), tools = h("div");
    var go = h("button", { class: "btn", type: "button", text: "চেক করুন" }), fresh = h("label", { class: "row" });
    var cb = h("input", { type: "checkbox" }); fresh.appendChild(cb); fresh.appendChild(h("span", { class: "hint", text: "নতুন করে চেক (কোটা খরচ হবে)" }));
    async function run() {
      var u = uid.value.replace(/[^0-9০-৯]/g, "").replace(/[০-৯]/g, function (c) { return "০১২৩৪৫৬৭৮৯".indexOf(c); });
      if (!u) { S.toast("Enter a UID", "error"); return; }
      go.disabled = true; S.fill(out, h("div", { class: "hint", text: "চেক হচ্ছে…" }));
      try {
        var r = await S.get("/players/lookup?uid=" + encodeURIComponent(u) + (region.value ? "&region=" + region.value : "") + (cb.checked ? "&refresh=true" : ""));
        S.fill(out, playerCard(r)); loadHist();
      } catch (e) { S.fill(out, h("div", { class: "card", text: ERR[e.code] || S.err(e) })); }
      go.disabled = false;
    }
    go.addEventListener("click", run); uid.addEventListener("keydown", function (e) { if (e.key === "Enter") { run(); } });
    async function loadHist() {
      try {
        var r = await S.get("/players/history?limit=30");
        S.fill(hist, h("div", { class: "scroll" }, [h("table", {}, [h("tr", {}, ["কখন", "UID", "রিজিয়ন", "উৎস", "কে", "সফল"].map(function (x) { return h("th", { text: x }); }))].concat(r.items.map(function (x) {
          return h("tr", {}, [h("td", { text: S.dt(x.created_at) }), h("td", { class: "mono", text: x.uid }), h("td", { text: x.region || "—" }), h("td", { text: x.source || "—" }), h("td", { text: x.staff_name || "—" }), h("td", { text: x.ok ? "yes" : (x.error || "no") })]);
        })))]));
      } catch (e) { S.fill(hist, h("div", { class: "hint", text: S.err(e) })); }
    }
    async function loadStatus() {
      if (!S.can("api.manage")) { return; }
      try {
        var s = await S.get("/players/api-status"), ch = h("input", { value: String(s.cache_hours), style: "width:80px" });
        var save = h("button", { class: "btn btn--ghost btn--sm", type: "button", text: "সেভ", onclick: function () { S.act(save, function () { return S.post("/players/settings", { cache_hours: Number(ch.value) }); }, "সেভ হয়েছে", function () { save.disabled = false; }); } });
        var q = s.provider_quota, quotaText = "পাওয়া যায়নি";
        if (q && typeof q === "object" && q.limit !== undefined) {
          quotaText = "ব্যবহার " + q.used + "/" + q.limit + " · বাকি " + q.remaining + (q.plan ? " (" + (PLAN_BN[q.plan] || q.plan) + ")" : "");
        } else if (s.provider_quota_note) { quotaText = String(s.provider_quota_note); }
        var warn = s.warnings && s.warnings.length ? s.warnings.join(", ") : "কোনো সমস্যা নেই";
        S.fill(tools, h("div", { class: "card" }, [h("b", { text: "UID চেকার সার্ভিসের অবস্থা" }), h("div", { class: "kv" }, [
          "API কী", s.configured ? "সেট করা আছে ✔ (" + s.key_hint + ")" : "সেট করা নেই ✘", "প্রতি মিনিটে সর্বোচ্চ", s.per_minute_limit + " বার",
          "আজকের কোটা", quotaText, "সতর্কতা", warn].map(function (x) { return h("span", { text: x }); })),
          h("div", { class: "row", style: "margin-top:8px" }, [h("span", { text: "পুরোনো ফলাফল কত ঘণ্টা মনে রাখবে" }), ch, save])]));
        (s.regions || []).forEach(function (r) { region.appendChild(h("option", { value: r, text: r })); });
      } catch (e) { S.fill(tools, h("div", { class: "hint", text: S.err(e) })); }
    }
    S.fill(root, [h("h2", { text: "Free Fire UID চেকার" }), h("div", { class: "card" }, [h("div", { class: "row" }, [h("div", { class: "grow" }, [uid]), region, go]), fresh]), out, tools,
      h("h3", { text: "পুরো টুর্নামেন্টের সবাইকে চেক" }), bulk(), h("h3", { text: "সাম্প্রতিক চেক" }), hist]);
    loadStatus(); loadHist();
  });

  function bulk() {
    var tid = h("input", { placeholder: "Tournament ID, e.g. T00001" }), out = h("div");
    var plan = h("button", { class: "btn btn--ghost", type: "button", text: "Plan" });
    plan.addEventListener("click", async function () {
      if (!tid.value.trim()) { return; }
      try {
        var p = await S.get("/players/check-tournament/" + encodeURIComponent(tid.value.trim()) + "/plan");
        var max = h("input", { type: "number", min: "1", value: String(Math.max(1, p.api_calls_needed)), style: "width:90px" });
        var start = h("button", { class: "btn", type: "button", text: "Start", onclick: async function () {
          start.disabled = true;
          try { var j = await S.post("/players/check-tournament/" + encodeURIComponent(tid.value.trim()) + "/start", { max_calls: Number(max.value) }); poll(j.job_id); } catch (e) { S.toast(S.err(e), "error"); start.disabled = false; }
        } });
        var status = h("div", { class: "hint" });
        function poll(id) {
          var t = setInterval(async function () {
            try { var j = await S.get("/players/jobs/" + id); status.textContent = j.state + ": " + j.done + "/" + j.total + " done, " + j.failed + " failed" + (j.stopped_reason ? " (" + j.stopped_reason + ")" : ""); if (j.state !== "running") { clearInterval(t); } }
            catch (e) { clearInterval(t); status.textContent = S.err(e); }
          }, 4000);
        }
        var csv = h("button", { class: "btn btn--ghost", type: "button", text: "Download CSV", onclick: async function () {
          try {
            var res = await fetch("/api/v1/staff/players/check-tournament/" + encodeURIComponent(tid.value.trim()) + "/report.csv", { headers: { Authorization: "Bearer " + sessionStorage.getItem("ga_staff_token") } });
            if (!res.ok) { throw new Error("failed"); }
            var url = URL.createObjectURL(await res.blob()), a = document.createElement("a"); a.href = url; a.download = "players-" + tid.value.trim() + ".csv"; a.click(); URL.revokeObjectURL(url);
          } catch (e) { S.toast("Download failed", "error"); }
        } });
        S.fill(out, h("div", { class: "card" }, [h("div", { class: "kv" }, ["Participants", String(p.participants), "Unique UIDs", String(p.unique_uids), "Already cached", String(p.already_cached), "API calls needed", String(p.api_calls_needed),
          "Estimated time", p.estimated_minutes + " min"].map(function (x) { return h("span", { text: x }); })),
          h("div", { class: "row", style: "margin-top:8px" }, [h("span", { text: "Max API calls" }), max, start, csv]), status]));
      } catch (e) { S.fill(out, h("div", { class: "card", text: S.err(e) })); }
    });
    return h("div", {}, [h("div", { class: "row" }, [h("div", { class: "grow" }, [tid]), plan]), out]);
  }

  // ───────────── player accounts ─────────────
  var STATUS_BN = { active: "সক্রিয়", suspended: "সাময়িক বন্ধ", banned: "ব্যান" };
  function ago(iso) {
    if (!iso) { return "—"; }
    var sec = Math.max(0, Math.round((Date.now() - new Date(iso).getTime()) / 1000));
    var D = "০১২৩৪৫৬৭৮৯", bn = function (n) { return String(n).replace(/[0-9]/g, function (d) { return D[Number(d)]; }); };
    if (sec < 120) { return "এইমাত্র"; }
    if (sec < 3600) { return bn(Math.floor(sec / 60)) + " মিনিট আগে"; }
    if (sec < 86400) { return bn(Math.floor(sec / 3600)) + " ঘণ্টা আগে"; }
    return bn(Math.floor(sec / 86400)) + " দিন আগে";
  }
  function nameOf(u) { return (u.first_name || "প্লেয়ার") + (u.username ? " @" + u.username : ""); }

  async function setStatus(uid, status, done) {
    var word = { banned: "ব্যান করুন", suspended: "সাময়িক বন্ধ করুন", active: "আনব্যান করুন" }[status];
    var a = await S.ask({ title: word, text: status === "active" ? "প্লেয়ার আবার সব সেবা পাবে।" : "প্লেয়ার অ্যাপে শুধু সাপোর্টে যোগাযোগ করতে পারবে, আর কোনো সেবা পাবে না। বটে তাকে জানানো হবে।",
      fields: [{ name: "reason", label: status === "active" ? "কারণ (লিখে রাখা হবে)" : "ব্যানের কারণ", value: status === "active" ? "আবার চালু করা হলো" : "", required: true }], ok: "নিশ্চিত", danger: status !== "active" });
    if (!a) { return; }
    try { await S.post("/users/" + uid + "/status", { status: status, reason: a.reason }); S.toast("হয়েছে", "ok"); if (done) { done(); } } catch (e) { S.toast(S.err(e), "error"); }
  }

  S.view("users", "প্লেয়ার", "users.read", function (root, args) {
    if (args[0]) { return userDetail(root, args[0]); }
    var tab = "all", items = [], next = null, loading = false, done = false, total = null;
    var q = h("input", { placeholder: "নাম, GA আইডি, @ইউজারনেম বা UID লিখে ছাঁকুন", type: "search" });
    var list = h("div"), more = h("div", { class: "hint", style: "text-align:center;padding:14px" }), serverBtn = h("button", { class: "btn btn--ghost btn--sm", type: "button", text: "সার্ভারে খুঁজুন" });
    var tabs = h("div"), serverOut = h("div");
    var obs = null;

    function matches(u) {
      var t = q.value.trim().toLowerCase().replace(/^@/, "");
      if (!t) { return true; }
      return [u.first_name, u.username, u.player_id, String(u.uid), u.ff_uid].some(function (x) { return x && String(x).toLowerCase().indexOf(t) >= 0; });
    }
    function row(u) {
      var banned = u.status !== "active";
      var kids = [h("div", { class: "row" }, [h("a", { class: "grow ulist__name", href: "#/users/" + u.uid, text: nameOf(u) }), S.badge(u.status, STATUS_BN[u.status] || u.status)]),
        h("div", { class: "hint", text: (u.player_id || u.uid) + " · যোগ দিয়েছে " + ago(u.created_at) + " · শেষ দেখা " + ago(u.last_seen_at) })];
      if (banned) {
        kids.push(h("div", { class: "ulist__reason" }, [h("b", { text: "কারণ: " }), h("span", { text: u.ban_reason || "লেখা নেই" })]));
        kids.push(h("div", { class: "hint", text: (u.banned_at ? ago(u.banned_at) + " · " : "") + (u.banned_by ? "কে: " + u.banned_by : "") }));
        if (S.can("users.manage")) {
          var b = h("button", { class: "btn btn--ok btn--sm", type: "button", text: "আনব্যান করুন", onclick: function () { setStatus(u.uid, "active", function () { load(true); }); } });
          kids.push(h("div", { class: "row", style: "margin-top:8px" }, [b]));
        }
      }
      return h("div", { class: "card ulist" + (banned ? " ulist--banned" : "") }, kids);
    }
    function draw() {
      var shown = items.filter(matches);
      S.fill(list, shown.length ? shown.map(row) : h("div", { class: "hint", style: "padding:14px", text: items.length ? "এই লেখা দিয়ে লোড করা তালিকায় কেউ নেই। নিচের বোতামে সার্ভারে খুঁজুন।" : (loading ? "" : (tab === "all" ? "এখনো কোনো প্লেয়ার নেই।" : "কেউ নেই।")) }));
      more.textContent = loading ? "লোড হচ্ছে…" : (done ? (items.length ? "সব দেখানো হয়েছে (" + items.length + " জন)" : "") : "");
      serverBtn.style.display = q.value.trim().length >= 3 ? "" : "none";
    }
    async function load(reset) {
      if (loading) { return; }
      if (reset) { items = []; next = null; done = false; }
      if (done) { return; }
      loading = true; draw();
      try {
        var r = await S.get("/users/list?status=" + tab + (next ? "&after=" + next : ""));
        items = items.concat(r.items); next = r.next; done = !r.next;
        if (tab !== "all") { total = r.items.length; }
      } catch (e) { S.toast(S.err(e), "error"); done = true; }
      loading = false; draw();
      if (!done && sentinelVisible()) { load(false); }
    }
    function sentinelVisible() { var r = more.getBoundingClientRect(); return r.top < window.innerHeight + 300; }
    function drawTabs() {
      S.fill(tabs, S.tabs([["all", "সব প্লেয়ার"], ["banned", "🚫 ব্যান করা" + (S.dash && S.dash.counts ? " (" + S.dash.counts.banned + ")" : "")], ["suspended", "সাময়িক বন্ধ"]], tab, function (t) { tab = t; q.value = ""; serverOut.replaceChildren(); drawTabs(); load(true); }));
    }
    q.addEventListener("input", draw);
    serverBtn.addEventListener("click", async function () {
      try {
        var r = await S.get("/users?q=" + encodeURIComponent(q.value.trim()));
        S.fill(serverOut, r.items.length ? r.items.map(row) : h("div", { class: "hint", text: "কোনো প্লেয়ার পাওয়া যায়নি।" }));
      } catch (e) { S.fill(serverOut, h("div", { class: "card", text: S.err(e) })); }
    });
    // Scrolling down loads the next 40 players automatically.
    function onScroll() { if (!loading && !done && document.body.contains(more) && sentinelVisible()) { load(false); } }
    window.addEventListener("scroll", onScroll, { passive: true });
    window.addEventListener("hashchange", function off() { window.removeEventListener("scroll", onScroll); window.removeEventListener("hashchange", off); });
    var moreBtn = h("button", { class: "btn btn--ghost btn--sm", type: "button", text: "আরও দেখুন", onclick: function () { load(false); } });
    S.fill(root, [h("h2", { text: "সব প্লেয়ার" }), tabs, h("div", { class: "row" }, [h("div", { class: "grow" }, [q]), serverBtn]), serverOut, list, more, h("div", { style: "text-align:center" }, [moreBtn])]);
    drawTabs(); load(true);
  });

  function userDetail(root, uid) {
    var box = h("div");
    S.fill(root, [h("a", { href: "#/users", text: "← সব প্লেয়ার" }), box]);
    async function load() {
      try {
        var r = await S.get("/users/" + encodeURIComponent(uid)), u = r.user, acts = [];
        if (S.can("users.manage")) {
          if (u.status === "active") {
            acts.push(h("button", { class: "btn btn--bad btn--sm", type: "button", text: "🚫 ব্যান করুন", onclick: function () { setStatus(uid, "banned", load); } }));
            acts.push(h("button", { class: "btn btn--ghost btn--sm", type: "button", text: "সাময়িক বন্ধ", onclick: function () { setStatus(uid, "suspended", load); } }));
          } else {
            acts.push(h("button", { class: "btn btn--ok btn--sm", type: "button", text: "আনব্যান করুন", onclick: function () { setStatus(uid, "active", load); } }));
          }
          acts.push(h("button", { class: "btn btn--ghost btn--sm", type: "button", text: "FF UID রিসেট", onclick: async function () {
            var a = await S.ask({ title: "FF UID রিসেট", text: "UID মুক্ত হবে, প্লেয়ার অন্য UID বাঁধতে পারবে। যাচাই করে তারপর করুন।", ok: "রিসেট", danger: true });
            if (!a) { return; }
            try { await S.post("/users/" + uid + "/reset-ff-uid"); S.toast("রিসেট হয়েছে", "ok"); load(); } catch (e) { S.toast(S.err(e), "error"); }
          } }));
        }
        if (S.can("wallet.adjust")) {
          acts.push(h("button", { class: "btn btn--sm", type: "button", text: "ব্যালেন্স সমন্বয়", onclick: async function () {
            var a = await S.ask({ title: "ব্যালেন্স সমন্বয়", text: "কাজের লগে লেখা থাকবে।", fields: [{ name: "direction", label: "credit (যোগ) নাকি debit (কাটা)", type: "select", options: [["credit", "যোগ করুন"], ["debit", "কাটুন"]], required: true }, { name: "amount_usd", label: "পরিমাণ ($)", required: true }, { name: "reason", label: "কারণ", required: true }], ok: "প্রয়োগ", danger: true });
            if (!a) { return; }
            var rid = (window.crypto && crypto.randomUUID) ? crypto.randomUUID() : String(Date.now()) + "-" + Math.random().toString(16).slice(2);
            try { await S.post("/users/" + uid + "/adjust", { direction: a.direction, amount_usd: a.amount_usd, reason: a.reason, request_id: rid }); S.toast("হয়েছে", "ok"); load(); } catch (e) { S.toast(S.err(e), "error"); }
          } }));
        }
        var bal = r.balances && r.balances.balance !== undefined ? r.balances.balance : 0;
        S.fill(box, [h("h2", { text: (u.player_id || u.uid) + " · " + (u.first_name || "") }),
          u.status !== "active" ? h("div", { class: "card ulist--banned" }, [h("b", { text: STATUS_BN[u.status] + " করা আছে" }), h("div", { text: "কারণ: " + (u.ban_reason || "লেখা নেই") }),
            h("div", { class: "hint", text: (u.banned_at ? S.dt(u.banned_at) + " · " : "") + (u.banned_by ? "কে: " + u.banned_by : "") })]) : null,
          h("div", { class: "card" }, [h("div", { class: "kv" }, ["অবস্থা", STATUS_BN[u.status] || u.status, "টেলিগ্রাম", String(u.uid) + (u.username ? " @" + u.username : ""), "FF UID", u.ff_uid || "—", "যোগ দিয়েছে", S.dt(u.created_at),
            "শেষ দেখা", S.dt(u.last_seen_at), "বট চালু করেছে", u.bot_started ? "হ্যাঁ" : "না", "ব্যালেন্স", S.usd(bal) + " (" + S.bdt(bal) + ")"].map(function (x) { return h("span", { text: x }); })),
            h("div", { class: "row", style: "margin-top:10px" }, acts)]),
          h("h3", { text: "ম্যাচে জয়েন" }), h("div", { class: "scroll" }, [h("table", {}, [h("tr", {}, ["টুর্নামেন্ট", "ম্যাচ", "UID / লুডু নাম", "অবস্থা"].map(function (x) { return h("th", { text: x }); }))].concat((r.registrations || []).map(function (g) {
            var rg = g.registration || {}, tt = g.tournament || {};
            return h("tr", {}, [h("td", { text: (tt.id || "") + " " + (tt.title_bn || tt.title_en || "") }), h("td", { text: rg.match_code || "" }), h("td", { class: "mono", text: rg.ff_uid || rg.ff_name || "" }), h("td", { text: rg.status || "" })]);
          })))]),
          h("h3", { text: "সাম্প্রতিক লেনদেন" }), h("div", { class: "scroll" }, [h("table", {}, [h("tr", {}, ["কখন", "ধরন", "পরিমাণ", "ব্যালেন্স", "নোট"].map(function (x) { return h("th", { text: x }); }))].concat(r.ledger.map(function (l) {
            return h("tr", {}, [h("td", { text: S.dt(l.created_at) }), h("td", { text: l.kind }), h("td", { class: l.amount >= 0 ? "pos" : "neg", text: S.usd(l.amount) }), h("td", { text: S.usd(l.balance_after) }), h("td", { text: l.note || "" })]);
          })))])]);
      } catch (e) { S.fill(box, h("div", { class: "card", text: S.err(e) })); }
    }
    load();
  }
})();

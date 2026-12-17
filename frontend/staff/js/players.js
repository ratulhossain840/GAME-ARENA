// frontend/staff/js/players.js
// Players: account search and actions, Free Fire UID checker (GamesKinbo), tournament bulk check.
(function () {
  "use strict";
  var S = window.S, h = S.h;
  var LABELS = { nickname: "Nickname", level: "Level", exp: "EXP", region: "Region", likes: "Likes", last_login: "Last login", created_at: "Created", season_id: "Season",
    br_max_rank: "BR max rank", br_rank_points: "BR points", cs_max_rank: "CS max rank", cs_rank_points: "CS points" };
  var ERR = { api_not_configured: "GamesKinbo key is not set on the server.", quota_exhausted: "Provider quota is used up. Try later.", provider_rate_limited: "Too many requests. Wait a minute.",
    provider_invalid_uid: "No player found for this UID.", invalid_uid: "UID must be 6 to 14 digits.", provider_timeout: "Provider timed out.", provider_unauthorized: "Provider rejected the API key.", rate_limited: "Slow down a little." };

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
    region.appendChild(h("option", { value: "", text: "Region: auto" }));
    var out = h("div"), hist = h("div"), tools = h("div");
    var go = h("button", { class: "btn", type: "button", text: "Check" }), fresh = h("label", { class: "row" });
    var cb = h("input", { type: "checkbox" }); fresh.appendChild(cb); fresh.appendChild(h("span", { class: "hint", text: "Force fresh (uses API quota)" }));
    async function run() {
      var u = uid.value.replace(/[^0-9০-৯]/g, "").replace(/[০-৯]/g, function (c) { return "০১২৩৪৫৬৭৮৯".indexOf(c); });
      if (!u) { S.toast("Enter a UID", "error"); return; }
      go.disabled = true; S.fill(out, h("div", { class: "hint", text: "Checking…" }));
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
        S.fill(hist, h("div", { class: "scroll" }, [h("table", {}, [h("tr", {}, ["When", "UID", "Region", "Source", "By", "OK"].map(function (x) { return h("th", { text: x }); }))].concat(r.items.map(function (x) {
          return h("tr", {}, [h("td", { text: S.dt(x.created_at) }), h("td", { class: "mono", text: x.uid }), h("td", { text: x.region || "—" }), h("td", { text: x.source || "—" }), h("td", { text: x.staff_name || "—" }), h("td", { text: x.ok ? "yes" : (x.error || "no") })]);
        })))]));
      } catch (e) { S.fill(hist, h("div", { class: "hint", text: S.err(e) })); }
    }
    async function loadStatus() {
      if (!S.can("api.manage")) { return; }
      try {
        var s = await S.get("/players/api-status"), ch = h("input", { value: String(s.cache_hours), style: "width:80px" });
        var save = h("button", { class: "btn btn--ghost btn--sm", type: "button", text: "Save cache hours", onclick: function () { S.act(save, function () { return S.post("/players/settings", { cache_hours: Number(ch.value) }); }, "Saved", function () { save.disabled = false; }); } });
        var q = s.provider_quota;
        S.fill(tools, h("div", { class: "card" }, [h("b", { text: "API status" }), h("div", { class: "kv" }, [
          "Key", s.configured ? "set (" + s.key_hint + ")" : "NOT SET", "Per-minute limit", String(s.per_minute_limit),
          "Provider quota", q ? JSON.stringify(q) : (s.provider_quota_note || "—"), "Warnings", s.warnings.length ? s.warnings.join(", ") : "none"].map(function (x) { return h("span", { text: x }); })),
          h("div", { class: "row", style: "margin-top:8px" }, [h("span", { text: "Cache hours" }), ch, save])]));
        (s.regions || []).forEach(function (r) { region.appendChild(h("option", { value: r, text: r })); });
      } catch (e) { S.fill(tools, h("div", { class: "hint", text: S.err(e) })); }
    }
    S.fill(root, [h("h2", { text: "Free Fire UID checker" }), h("div", { class: "card" }, [h("div", { class: "row" }, [h("div", { class: "grow" }, [uid]), region, go]), fresh]), out, tools,
      h("h3", { text: "Bulk check a tournament" }), bulk(), h("h3", { text: "Recent searches" }), hist]);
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
  S.view("users", "Players", "users.read", function (root, args) {
    if (args[0]) { return userDetail(root, args[0]); }
    var q = h("input", { placeholder: "GA123456, Telegram ID, FF UID or @username (3+ characters)" }), out = h("div");
    var go = h("button", { class: "btn", type: "button", text: "Search" });
    async function run() {
      if (q.value.trim().length < 3) { S.toast("Type at least 3 characters", "error"); return; }
      try {
        var r = await S.get("/users?q=" + encodeURIComponent(q.value.trim()));
        S.fill(out, r.items.length ? r.items.map(function (u) {
          return h("div", { class: "card row" }, [h("a", { class: "grow", href: "#/users/" + u.uid, text: (u.player_id || u.uid) + " · " + (u.first_name || "") + (u.username ? " @" + u.username : "") }), S.badge(u.status), h("span", { class: "mono", text: u.ff_uid || "no FF UID" })]);
        }) : h("div", { class: "hint", text: "No player found." }));
      } catch (e) { S.fill(out, h("div", { class: "card", text: S.err(e) })); }
    }
    go.addEventListener("click", run); q.addEventListener("keydown", function (e) { if (e.key === "Enter") { run(); } });
    S.fill(root, [h("h2", { text: "Players" }), h("div", { class: "row" }, [h("div", { class: "grow" }, [q]), go]), out]);
  });

  function userDetail(root, uid) {
    var box = h("div");
    S.fill(root, [h("a", { href: "#/users", text: "← Back" }), box]);
    async function load() {
      try {
        var r = await S.get("/users/" + encodeURIComponent(uid)), u = r.user, acts = [];
        if (S.can("users.manage")) {
          ["active", "suspended", "banned"].filter(function (s) { return s !== u.status; }).forEach(function (s) {
            acts.push(h("button", { class: "btn btn--ghost btn--sm", type: "button", text: "Set " + s, onclick: async function () {
              var a = await S.ask({ title: "Set " + s, fields: [{ name: "reason", label: "Reason", required: true }], ok: "Confirm", danger: s !== "active" });
              if (!a) { return; }
              try { await S.post("/users/" + uid + "/status", { status: s, reason: a.reason }); S.toast("Updated", "ok"); load(); } catch (e) { S.toast(S.err(e), "error"); }
            } }));
          });
          acts.push(h("button", { class: "btn btn--ghost btn--sm", type: "button", text: "Reset FF UID", onclick: async function () {
            var a = await S.ask({ title: "Reset FF UID", text: "Frees the UID so the player can bind another one. Use only after checking.", ok: "Reset", danger: true });
            if (!a) { return; }
            try { await S.post("/users/" + uid + "/reset-ff-uid"); S.toast("Reset", "ok"); load(); } catch (e) { S.toast(S.err(e), "error"); }
          } }));
        }
        if (S.can("wallet.adjust")) {
          acts.push(h("button", { class: "btn btn--sm", type: "button", text: "Adjust balance", onclick: async function () {
            var a = await S.ask({ title: "Adjust balance", text: "Recorded in the audit log.", fields: [{ name: "direction", label: "credit or debit", value: "credit", required: true }, { name: "amount_usd", label: "Amount $", required: true }, { name: "reason", label: "Reason", required: true }], ok: "Apply", danger: true });
            if (!a) { return; }
            var rid = (window.crypto && crypto.randomUUID) ? crypto.randomUUID() : String(Date.now()) + "-" + Math.random().toString(16).slice(2);
            try { await S.post("/users/" + uid + "/adjust", { direction: a.direction, amount_usd: a.amount_usd, reason: a.reason, request_id: rid }); S.toast("Done", "ok"); load(); } catch (e) { S.toast(S.err(e), "error"); }
          } }));
        }
        var bal = r.balances && r.balances.balance !== undefined ? r.balances.balance : 0;
        S.fill(box, [h("h2", { text: (u.player_id || u.uid) + " " + (u.first_name || "") }),
          h("div", { class: "card" }, [h("div", { class: "kv" }, ["Status", u.status, "Telegram", String(u.uid) + (u.username ? " @" + u.username : ""), "FF UID", u.ff_uid || "—", "Joined", S.dt(u.created_at),
            "Bot started", String(!!u.bot_started), "Notice accepted", String(u.notice_accepted), "Balance", S.usd(bal) + " (" + S.bdt(bal) + ")"].map(function (x) { return h("span", { text: x }); })),
            h("div", { class: "row", style: "margin-top:10px" }, acts)]),
          h("h3", { text: "Registrations" }), h("div", { class: "scroll" }, [h("table", {}, [h("tr", {}, ["Tournament", "Match", "FF UID", "Status"].map(function (x) { return h("th", { text: x }); }))].concat((r.registrations || []).map(function (g) {
            var rg = g.registration || {}, tt = g.tournament || {};
            return h("tr", {}, [h("td", { text: (tt.id || "") + " " + (tt.title_en || "") }), h("td", { text: rg.match_code || "" }), h("td", { class: "mono", text: rg.ff_uid || "" }), h("td", { text: rg.status || "" })]);
          })))]),
          h("h3", { text: "Last wallet entries" }), h("div", { class: "scroll" }, [h("table", {}, [h("tr", {}, ["When", "Kind", "Amount", "Balance", "Note"].map(function (x) { return h("th", { text: x }); }))].concat(r.ledger.map(function (l) {
            return h("tr", {}, [h("td", { text: S.dt(l.created_at) }), h("td", { text: l.kind }), h("td", { class: l.amount >= 0 ? "pos" : "neg", text: S.usd(l.amount) }), h("td", { text: S.usd(l.balance_after) }), h("td", { text: l.note || "" })]);
          })))])]);
      } catch (e) { S.fill(box, h("div", { class: "card", text: S.err(e) })); }
    }
    load();
  }
})();

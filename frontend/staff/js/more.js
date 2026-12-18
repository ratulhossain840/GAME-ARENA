// frontend/staff/js/more.js
// Overview, notifications, referrals, staff accounts, audit log, own security (password and 2FA).
(function () {
  "use strict";
  var S = window.S, h = S.h;

  S.view("overview", "Overview", null, function (root) {
    var tiles = h("div", { class: "grid" }), links = h("div", { class: "cards" });
    S.fill(root, [h("h2", { text: "স্বাগতম, " + S.staff.display_name }), h("p", { class: "hint", text: S.meta.overview[1] }), tiles,
      h("h3", { text: "কী করতে চান?" }), links]);
    S.fill(links, S.allowed().filter(function (n) { return n !== "overview"; }).map(function (n) {
      return h("a", { class: "navcard", href: "#/" + n }, [h("b", { text: S.views[n].label }), h("span", { text: (S.meta[n] || [])[1] || "" })]);
    }));
    if (!S.can("overview.read")) { return; }
    S.get("/overview").then(function (o) {
      var items = [["অপেক্ষমাণ ডিপোজিট", o.pending_deposits, "payments"], ["অপেক্ষমাণ উইথড্র", o.pending_withdrawals, "payments"], ["অপেক্ষমাণ রেজাল্ট", o.pending_proofs, "proofs"],
        ["খোলা সাপোর্ট টিকিট", o.open_tickets, "support"], ["আসন্ন টুর্নামেন্ট", o.upcoming_tournaments, "tournaments"], ["চলমান টুর্নামেন্ট", o.live_tournaments, "tournaments"],
        ["মোট প্লেয়ার", o.users, "users"], ["অপেক্ষমাণ রেফারেল", o.pending_referrals, "referrals"]];
      S.fill(tiles, items.filter(function (i) { return i[1] !== undefined && S.views[i[2]] && (!S.views[i[2]].perm || S.can(S.views[i[2]].perm)); }).map(function (i) {
        return h("a", { class: "stat" + (i[1] > 0 && i[2] !== "users" ? " stat--hot" : ""), href: "#/" + i[2], style: "text-decoration:none;color:inherit" }, [h("b", { text: String(i[1]) }), h("span", { class: "hint", text: i[0] })]);
      }));
    }).catch(function () { /* tiles are optional */ });
  });

  S.view("notify", "Notifications", "notify.send", function (root) {
    var aud = h("select"), pid = h("input", { placeholder: "GA123456" }), cat = h("select");
    [["all", "All players"], ["user", "One player"]].forEach(function (o) { aud.appendChild(h("option", { value: o[0], text: o[1] })); });
    [["announcement", "Announcement"], ["bonus", "Bonus"]].forEach(function (o) { cat.appendChild(h("option", { value: o[0], text: o[1] })); });
    var chCk = h("input", { type: "checkbox", id: "chCk" });
    var f = { tb: h("input"), te: h("input"), bb: h("textarea"), be: h("textarea") }, status = h("div", { class: "hint" });
    var send = h("button", { class: "btn", type: "button", text: "Send", onclick: async function () {
      var a = await S.ask({ title: "Send notification", text: aud.value === "all" ? "This goes to ALL players." : "Sends to " + pid.value, ok: "Send", danger: aud.value === "all" });
      if (!a) { return; }
      send.disabled = true;
      try {
        var body = { audience: aud.value, category: cat.value, title_bn: f.tb.value, title_en: f.te.value, body_bn: f.bb.value, body_en: f.be.value, channel: chCk.checked && aud.value === "all" };
        if (aud.value === "user") { body.player_id = pid.value.trim().toUpperCase(); }
        var r = await S.post("/notify", body);
        if (r.job_id) {
          var t = setInterval(async function () {
            try { var j = await S.get("/notify/jobs/" + r.job_id); status.textContent = JSON.stringify(j); if (j.state && j.state !== "running" && j.state !== "queued") { clearInterval(t); send.disabled = false; } } catch (e) { clearInterval(t); send.disabled = false; }
          }, 3000);
        } else { S.toast("Sent", "ok"); send.disabled = false; }
      } catch (e) { S.toast(S.err(e), "error"); send.disabled = false; }
    } });
    S.fill(root, [h("h2", { text: "Send notification" }), h("div", { class: "card" }, [S.field("To", aud), S.field("Player ID (if one player)", pid), S.field("Type", cat),
      S.field("Title (Bangla)", f.tb), S.field("Title (English)", f.te), S.field("Message (Bangla)", f.bb), S.field("Message (English)", f.be),
      h("div", { class: "check row", style: "margin-top:10px" }, [chCk, h("label", { for: "chCk", text: "টেলিগ্রাম চ্যানেলেও পোস্ট করুন (শুধু সব প্লেয়ারকে পাঠালে, বাংলা লেখাটা যাবে)" })]),
      h("div", { style: "margin-top:12px" }, [send]), status])]);
  });

  S.view("referrals", "Referrals", "referrals.manage", function (root) {
    var status = "pending", body = h("div");
    function draw() { S.fill(root, [h("h2", { text: "Referrals" }), S.tabs([["pending", "Pending"], ["qualified", "Qualified"], ["rejected", "Rejected"]], status, function (s) { status = s; draw(); }), body]); load(); }
    async function load() {
      try {
        var r = await S.get("/referrals?status=" + status);
        S.fill(body, r.items.length ? r.items.map(function (x) {
          var acts = [];
          if (status === "pending") {
            ["approve", "reject"].forEach(function (d) {
              var b = h("button", { class: "btn btn--sm " + (d === "approve" ? "btn--ok" : "btn--bad"), type: "button", text: d, onclick: async function () {
                var a = await S.ask({ title: d + " referral", fields: [{ name: "reason", label: "Reason", required: true }], ok: d });
                if (!a) { return; }
                S.act(b, function () { return S.post("/referrals/" + x.referred_uid + "/decision", { decision: d, reason: a.reason }); }, "Done", load);
              } }); acts.push(b);
            });
          }
          return h("div", { class: "card" }, [h("div", { class: "row" }, [h("b", { text: "Referred " + x.referred_uid }), h("span", { class: "hint", text: "by " + x.referrer_id + " · " + S.dt(x.created_at) }), h("span", { class: "hint", text: "reward " + S.usd(x.reward_cents) })]),
            x.flags && x.flags.length ? h("div", { class: "hint", text: "Flags: " + x.flags.join(", ") }) : null, h("div", { class: "row", style: "margin-top:8px" }, acts)]);
        }) : h("div", { class: "hint", text: "Nothing here." }));
      } catch (e) { S.fill(body, h("div", { class: "card", text: S.err(e) })); }
    }
    draw();
  });

  S.view("accounts", "Team accounts", "staff.manage", function (root) {
    var box = h("div");
    var add = h("button", { class: "btn", type: "button", text: "+ New team member", onclick: async function () {
      var a = await S.ask({ title: "New team member", text: "যাকে অ্যাডমিন করবেন তাকে এই ইমেইল ও পাসওয়ার্ড দিন। সে /staff/ পেজে লগইন করবে।", fields: [{ name: "email", label: "Email", required: true }, { name: "display_name", label: "Name", required: true },
        { name: "role", label: "Role", type: "select", options: [["admin", "অ্যাডমিন — শুধু টুর্নামেন্ট বানাবে ও রুম আইডি/পাসওয়ার্ড দেবে"], ["support", "সাপোর্ট — শুধু টিকিটের উত্তর"], ["team", "টিম — রেজাল্ট যাচাই ও টিকিট"], ["operations", "অপারেশন — টুর্নামেন্ট, প্লেয়ার, রেজাল্ট (টাকা ছাড়া)"], ["management", "সুপার অ্যাডমিন — সব ক্ষমতা"]], required: true },
        { name: "password", label: "Temporary password (12+ chars)", type: "password", required: true }], ok: "Create" });
      if (!a) { return; }
      try { await S.post("/accounts", a); S.toast("Created", "ok"); load(); } catch (e) { S.toast(S.err(e), "error"); }
    } });
    S.fill(root, [h("div", { class: "row" }, [h("h2", { class: "grow", text: "Team accounts" }), add]), box]);
    async function load() {
      try {
        var r = await S.get("/accounts");
        S.fill(box, h("div", { class: "scroll" }, [h("table", {}, [h("tr", {}, ["Name", "Email", "Role", "Active", "2FA", ""].map(function (x) { return h("th", { text: x }); }))].concat(r.items.map(function (a) {
          var tog = h("button", { class: "btn btn--ghost btn--sm", type: "button", text: a.is_active ? "Disable" : "Enable", onclick: function () { S.act(tog, function () { return S.patch("/accounts/" + a.id, { is_active: !a.is_active }); }, "Updated", load); } });
          return h("tr", {}, [h("td", { text: a.display_name }), h("td", { text: a.email }), h("td", { text: S.role(a.role) }), h("td", { text: String(a.is_active) }), h("td", { text: String(!!a.totp_enabled) }), h("td", {}, [tog])]);
        })))]));
      } catch (e) { S.fill(box, h("div", { class: "card", text: S.err(e) })); }
    }
    load();
  });

  S.view("audit", "Audit log", "audit.read", function (root) {
    var box = h("div");
    var NAMES = { "staff.login": "লগইন করেছেন", "deposit.approve": "ডিপোজিট অ্যাপ্রুভ", "deposit.reject": "ডিপোজিট বাতিল", "withdrawal.paid": "উইথড্র পেইড করেছেন",
      "withdrawal.reject": "উইথড্র বাতিল", "tournament.create": "টুর্নামেন্ট বানিয়েছেন", "tournament.create_bulk": "অনেকগুলো লুডু ম্যাচ বানিয়েছেন", "tournament.status": "ম্যাচের অবস্থা বদলেছেন", "tournament.cancel": "টুর্নামেন্ট বাতিল",
      "tournament.prices": "দাম/পুরস্কার বদলেছেন", "room.credentials": "রুম আইডি/পাসওয়ার্ড দিয়েছেন", "user.status": "প্লেয়ারের অবস্থা বদলেছেন", "system_settings": "সেটিংস বদলেছেন",
      "players.lookup.refresh": "UID চেক করেছেন", "gameskinbo.settings": "GamesKinbo সেটিং বদলেছেন", "proof.review": "রেজাল্ট যাচাই করেছেন" };
    function nice(d) {
      var keys = Object.keys(d || {});
      if (!keys.length) { return ""; }
      return keys.map(function (k) { var v = d[k]; return k + ": " + (v !== null && typeof v === "object" ? JSON.stringify(v) : String(v)); }).join("\n");
    }
    S.fill(root, [h("h2", { text: "কাজের লগ" }), box]);
    S.get("/audit?limit=100").then(function (r) {
      S.fill(box, r.items.length ? r.items.map(function (a) {
        return h("div", { class: "card" }, [h("div", { class: "logrow" }, [
          h("b", { text: NAMES[a.action] || a.action }),
          h("span", { class: "hint", text: S.dt(a.created_at) + " · " + (a.staff_email || "—") }),
          (a.target_type || a.target_id) ? h("span", { class: "hint", text: "বিষয়: " + (a.target_type || "") + " " + (a.target_id || "") }) : null,
          nice(a.detail) ? h("span", { class: "hint mono", style: "white-space:pre-wrap", text: nice(a.detail) }) : null,
          a.ip ? h("span", { class: "hint", text: "IP: " + a.ip }) : null])]);
      }) : h("div", { class: "hint", text: "কিছু নেই।" }));
    }).catch(function (e) { S.fill(box, h("div", { class: "card", text: S.err(e) })); });
  });

  S.view("security", "My security", null, function (root) {
    var oldp = h("input", { type: "password", autocomplete: "current-password" }), newp = h("input", { type: "password", autocomplete: "new-password" });
    var chg = h("button", { class: "btn", type: "button", text: "Change password", onclick: function () {
      S.act(chg, function () { return S.post("/auth/password", { old_password: oldp.value, new_password: newp.value }); }, "Password changed. Sign in again.", function () { setTimeout(function () { location.reload(); }, 1200); });
    } });
    var tfa = h("div");
    var setup = h("button", { class: "btn btn--ghost", type: "button", text: "Set up 2FA", onclick: async function () {
      try {
        var r = await S.post("/auth/2fa/setup"), code = h("input", { inputmode: "numeric", maxlength: "10" });
        var en = h("button", { class: "btn", type: "button", text: "Enable", onclick: function () { S.act(en, function () { return S.post("/auth/2fa/enable", { code: code.value.trim() }); }, "2FA enabled", function () { S.fill(tfa, h("div", { class: "hint", text: "2FA is on." })); }); } });
        S.fill(tfa, [h("p", { class: "hint", text: "Add this key in Google Authenticator (or any TOTP app), then type the 6-digit code." }), h("div", { class: "mono card", text: r.secret }), S.field("Code", code), h("div", { style: "margin-top:8px" }, [en])]);
      } catch (e) { S.toast(S.err(e), "error"); }
    } });
    S.fill(tfa, [setup]);
    S.fill(root, [h("h2", { text: "My security" }), h("div", { class: "card" }, [h("h3", { text: "Password", style: "margin-top:0" }), S.field("Old password", oldp), S.field("New password (12+ chars)", newp), h("div", { style: "margin-top:10px" }, [chg])]),
      h("div", { class: "card" }, [h("h3", { text: "Two-factor (2FA)", style: "margin-top:0" }), tfa])]);
  });
})();

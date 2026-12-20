// frontend/staff/js/more.js
// Overview, notifications, referrals, staff accounts, audit log, own security (password and 2FA).
(function () {
  "use strict";
  var S = window.S, h = S.h;

  var BN_DIGITS = "০১২৩৪৫৬৭৮৯";
  function bn(n) { return String(n).replace(/[0-9]/g, function (d) { return BN_DIGITS[Number(d)]; }); }
  function ago(iso) {
    if (!iso) { return ""; }
    var sec = Math.max(0, Math.round((Date.now() - new Date(iso).getTime()) / 1000));
    if (sec < 60) { return "এইমাত্র"; }
    if (sec < 3600) { return bn(Math.floor(sec / 60)) + " মিনিট আগে"; }
    if (sec < 86400) { return bn(Math.floor(sec / 3600)) + " ঘণ্টা আগে"; }
    return bn(Math.floor(sec / 86400)) + " দিন আগে";
  }

  // ───────────── Home: what needs doing, today's numbers, and who did what ─────────────
  S.view("overview", "হোম", null, function (root) {
    var work = h("div", { class: "grid" }), today = h("div", { class: "grid" }), totals = h("div", { class: "grid" }), feed = h("div", { class: "feed" });
    var links = h("div", { class: "cards" }), soon = h("div", { class: "feed" });
    S.fill(links, S.allowed().filter(function (n) { return n !== "overview"; }).map(function (n) {
      return h("a", { class: "navcard", href: "#/" + n }, [h("b", { text: S.views[n].label }), h("span", { text: (S.meta[n] || [])[1] || "" })]);
    }));
    var refresh = h("button", { class: "btn btn--ghost btn--sm", type: "button", text: "↻ রিফ্রেশ", onclick: function () { refresh.disabled = true; S.refreshDash().then(function () { refresh.disabled = false; }); } });
    var canSee = S.can("overview.read");
    S.fill(root, [h("div", { class: "row" }, [h("h2", { class: "grow", text: "স্বাগতম, " + S.staff.display_name }), canSee ? refresh : null]),
      canSee ? h("h3", { text: "⏰ শীঘ্রই শুরু হবে" }) : null, canSee ? soon : null, canSee ? h("h3", { text: "এখন কী কাজ বাকি" }) : null, canSee ? work : null, canSee ? h("h3", { text: "আজকের হিসাব" }) : null, canSee ? today : null,
      canSee ? h("h3", { text: "সাম্প্রতিক কার্যক্রম" }) : null, canSee ? feed : null, canSee ? h("h3", { text: "সব মিলিয়ে" }) : null, canSee ? totals : null,
      h("h3", { text: "কী করতে চান?" }), links]);

    function tile(label, value, page, hot) {
      if (page && S.views[page] && S.views[page].perm && !S.can(S.views[page].perm)) { return null; }
      return h(page ? "a" : "div", { class: "stat" + (hot && value > 0 ? " stat--hot" : ""), href: page ? "#/" + page : null, style: "text-decoration:none;color:inherit" },
        [h("b", { text: bn(value) }), h("span", { class: "hint", text: label })]);
    }
    function draw(d) {
      if (!d) { return; }
      var c = d.counts || {}, t = d.today || {};
      S.fill(work, [tile("অপেক্ষমাণ ডিপোজিট", c.pending_deposits || 0, "payments", true), tile("অপেক্ষমাণ উইথড্র", c.pending_withdrawals || 0, "payments", true),
        tile("রেজাল্ট প্রুফ যাচাই বাকি", c.pending_proofs || 0, "proofs", true), tile("সাপোর্টে নতুন মেসেজ", c.open_tickets || 0, "support", true)]);
      S.fill(today, [tile("নতুন প্লেয়ার", t.signups || 0, "users"), tile("ম্যাচে জয়েন", t.joins || 0, "freefire"),
        tile("ডিপোজিট অনুরোধ", t.deposit_requests || 0, "payments"), tile("ডিপোজিট অ্যাপ্রুভ " + S.usd(t.deposits_approved_cents || 0), t.deposits_approved || 0, "payments"),
        tile("উইথড্র অনুরোধ", t.withdraw_requests || 0, "payments"), tile("উইথড্র পেইড " + S.usd(t.withdrawals_paid_cents || 0), t.withdrawals_paid || 0, "payments"),
        tile("রেজাল্ট প্রুফ জমা", t.proofs || 0, "proofs"), tile("সাপোর্ট মেসেজ", t.tickets || 0, "support")]);
      S.fill(totals, [tile("মোট প্লেয়ার", c.users || 0, "users"), tile("ব্যান করা", c.banned || 0, "users"),
        tile("আসন্ন ম্যাচ", c.upcoming_tournaments || 0, "freefire"), tile("চলমান ম্যাচ", c.live_tournaments || 0, "freefire")]);
      S.fill(soon, (d.soon || []).length ? d.soon.map(function (m) {
        var lu = m.game_id === "ludo";
        return h("a", { class: "feed__row", href: "#/" + (m.page || (m.game_id || "freefire") + "/" + m.id) }, [h("span", { class: "feed__ico", text: lu ? "🎲" : "🔥" }),
          h("span", { class: "feed__body" }, [h("b", { text: (m.title || m.id) + " — " + (m.status === "live" ? "চলছে" : S.dt(m.starts_at)) }), h("span", { text: m.joined + " জন জয়েন। চাপ দিয়ে রুম আইডি দিন / ম্যাচ শুরু করুন।" })])]);
      }) : h("div", { class: "hint", text: "আগামী ৯০ মিনিটে কোনো ম্যাচ নেই। ম্যাচ শুরুর ৩০ মিনিট আগে এখানে ও বটে মনে করিয়ে দেওয়া হবে।" }));
      var seen = null;
      S.fill(feed, (d.events || []).length ? d.events.map(function (e) {
        var fresh = S.isNewAtOpen ? S.isNewAtOpen(e) : false;
        return h("a", { class: "feed__row" + (fresh ? " feed__row--new" : ""), href: "#/" + e.page }, [h("span", { class: "feed__ico", text: e.emoji }),
          h("span", { class: "feed__body" }, [h("b", { text: e.label }), h("span", { text: e.text })]), h("span", { class: "feed__time", text: ago(e.at) })]);
      }) : h("div", { class: "hint", text: "এখনো কোনো কার্যক্রম নেই। প্লেয়াররা ডিপোজিট, জয়েন বা সাপোর্টে মেসেজ করলে এখানে দেখা যাবে।" }));
    }
    if (!canSee) { return; }
    // Which rows are "new" is decided ONCE when the page opens (before they are marked as seen).
    var seenBefore = (function () { try { return localStorage.getItem("ga_staff_seen_at") || ""; } catch (e) { return ""; } })();
    S.isNewAtOpen = function (e) { return !!(e.at && (!seenBefore || e.at > seenBefore)); };
    S.onDash(draw);
    if (S.dash) { draw(S.dash); } else { S.refreshDash(); }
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

  S.view("accounts", "Team accounts", "staff.manage", function (root) {
    var box = h("div");
    var add = h("button", { class: "btn", type: "button", text: "+ New team member", onclick: async function () {
      var a = await S.ask({ title: "New team member", text: "যাকে অ্যাডমিন করবেন তাকে এই ইমেইল ও পাসওয়ার্ড দিন। সে /staff/ পেজে লগইন করবে।", fields: [{ name: "email", label: "Email", required: true }, { name: "display_name", label: "Name", required: true },
        { name: "role", label: "Role", type: "select", options: [["admin", "অ্যাডমিন — শুধু টুর্নামেন্ট বানাবে ও রুম আইডি/পাসওয়ার্ড দেবে"], ["support", "সাপোর্ট — শুধু টিকিটের উত্তর"], ["team", "টিম — রেজাল্ট যাচাই ও টিকিট"], ["operations", "অপারেশন — টুর্নামেন্ট, প্লেয়ার, রেজাল্ট (টাকা ছাড়া)"], ["management", "সুপার অ্যাডমিন — সব ক্ষমতা"]], required: true },
        { name: "password", label: "Temporary password (12+ chars)", type: "password", required: true },
        { name: "telegram_id", label: "টেলিগ্রাম আইডি (শুধু সংখ্যা, না থাকলে ফাঁকা রাখুন)", hint: "টেলিগ্রামে অ্যাডমিন বটে /myid লিখলে নিজের আইডি পাওয়া যায়। এটি দিলে সে বটের মিনি অ্যাপে সরাসরি ঢুকবে ও অ্যালার্ট পাবে।" }], ok: "Create" });
      if (!a) { return; }
      var tgv = String(a.telegram_id || "").trim();
      if (tgv && !/^\d{5,15}$/.test(tgv)) { S.toast("টেলিগ্রাম আইডি শুধু সংখ্যা হবে", "error"); return; }
      a.telegram_id = tgv ? Number(tgv) : null;
      try { await S.post("/accounts", a); S.toast("Created", "ok"); load(); } catch (e) { S.toast(S.err(e), "error"); }
    } });
    S.fill(root, [h("div", { class: "row" }, [h("h2", { class: "grow", text: "Team accounts" }), add]), box]);
    async function load() {
      try {
        var r = await S.get("/accounts");
        S.fill(box, h("div", { class: "scroll" }, [h("table", {}, [h("tr", {}, ["Name", "Email", "Role", "Active", "টেলিগ্রাম আইডি", ""].map(function (x) { return h("th", { text: x }); }))].concat(r.items.map(function (a) {
          var tog = h("button", { class: "btn btn--ghost btn--sm", type: "button", text: a.is_active ? "Disable" : "Enable", onclick: function () { S.act(tog, function () { return S.patch("/accounts/" + a.id, { is_active: !a.is_active }); }, "Updated", load); } });
          var tgb = h("button", { class: "btn btn--ghost btn--sm", type: "button", text: "টেলিগ্রাম আইডি", onclick: async function () {
            var v = await S.ask({ title: a.display_name + " — টেলিগ্রাম আইডি", text: "এই আইডি দিলে সে অ্যাডমিন বটের মিনি অ্যাপে সরাসরি ঢুকতে পারবে এবং বটে অ্যালার্ট পাবে। আইডি জানতে সে অ্যাডমিন বটে /myid লিখবে। মুছতে ফাঁকা রেখে OK চাপুন।",
              fields: [{ name: "tg", label: "টেলিগ্রাম আইডি (শুধু সংখ্যা)", value: a.telegram_id ? String(a.telegram_id) : "" }], ok: "সেভ" });
            if (!v) { return; }
            var body = v.tg ? { telegram_id: Number(v.tg) } : { clear_telegram: true };
            S.act(tgb, function () { return S.patch("/accounts/" + a.id, body); }, "সেভ হয়েছে", load);
          } });
          return h("tr", {}, [h("td", { text: a.display_name }), h("td", { text: a.email }), h("td", { text: S.role(a.role) }), h("td", { text: a.is_active ? "চালু" : "বন্ধ" }), h("td", { class: "mono", text: a.telegram_id ? String(a.telegram_id) : "—" }), h("td", {}, [tog, tgb])]);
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

// frontend/staff/js/payments.js
// Deposits and withdrawals review (Approve / Reject / Paid) and payment method settings.
(function () {
  "use strict";
  var S = window.S, h = S.h;

  S.view("payments", "Payments", "payments.review", function (root) {
    var kind = "deposits", status = "pending";
    function okStatus() { return kind === "deposits" ? ["pending", "approved", "rejected"] : ["pending", "paid", "rejected"]; }
    var body = h("div");
    function draw() {
      S.fill(root, [h("h2", { text: "Deposits & Withdrawals" }),
        S.tabs([["deposits", "Deposits"], ["withdrawals", "Withdrawals"]], kind, function (k) { kind = k; if (okStatus().indexOf(status) < 0) { status = "pending"; } draw(); }),
        S.tabs([["pending", "Pending"], [kind === "deposits" ? "approved" : "paid", kind === "deposits" ? "Approved" : "Paid"], ["rejected", "Rejected"]], status, function (s) { status = s; draw(); }),
        body]);
      load();
    }
    async function load() {
      S.fill(body, h("div", { class: "hint", text: "Loading…" }));
      try {
        var r = await S.get("/payments/" + kind + "?status=" + status);
        S.fill(body, r.items.length ? r.items.map(kind === "deposits" ? depCard : wdCard) : h("div", { class: "hint", text: "Nothing here." }));
      } catch (e) { S.fill(body, h("div", { class: "card", text: S.err(e) })); }
    }
    function who(r) { var p = r.player || {}; return (p.player_id || r.uid) + " · " + (p.name || "") + (p.username ? " @" + p.username : "") + (p.status && p.status !== "active" ? " [" + p.status + "]" : ""); }
    function depCard(r) {
      var actions = [];
      if (r.status === "pending") {
        var ok = h("button", { class: "btn btn--ok btn--sm", type: "button", text: "Approve", onclick: async function () {
          var a = await S.ask({ title: "Approve " + r.id, text: "Check that the money really arrived (TrxID " + r.txn_id + "). Amount to credit: " + S.usd(r.cents) + ". Leave empty to credit exactly this.",
            fields: [{ name: "credit", label: "Correct amount in USD (optional)", placeholder: "e.g. 9.50" }], ok: "Approve" });
          if (!a) { return; }
          S.act(ok, function () { return S.post("/payments/deposits/" + r.id + "/approve", a.credit ? { credit_usd: a.credit } : {}); }, "Approved", load);
        } });
        var no = h("button", { class: "btn btn--bad btn--sm", type: "button", text: "Reject", onclick: async function () {
          var a = await S.ask({ title: "Reject " + r.id, fields: [{ name: "reason", label: "Reason (the player sees this)", required: true }], ok: "Reject", danger: true });
          if (!a) { return; }
          S.act(no, function () { return S.post("/payments/deposits/" + r.id + "/reject", { reason: a.reason }); }, "Rejected", load);
        } });
        actions = [ok, no];
      }
      return h("div", { class: "card" }, [
        h("div", { class: "row" }, [h("b", { text: r.id }), S.badge(r.status), h("span", { class: "hint", text: S.dt(r.created_at) })]),
        h("div", { class: "kv" }, [
          h("span", { text: "Player" }), h("span", { text: who(r) }),
          h("span", { text: "Method" }), h("span", { text: r.method }),
          h("span", { text: "Sent" }), h("span", { text: r.amount_input + " → " + S.usd(r.cents) + " (" + S.bdt(r.cents) + ")" }),
          h("span", { text: "TrxID / Hash" }), h("span", { class: "mono", text: r.txn_id }),
          h("span", { text: "Sender" }), h("span", { class: "mono", text: r.sender || "—" }),
          r.reject_reason ? h("span", { text: "Reason" }) : null, r.reject_reason ? h("span", { text: r.reject_reason }) : null,
          r.credit_status ? h("span", { text: "Credit" }) : null, r.credit_status ? h("span", { text: r.credit_status }) : null]),
        h("div", { class: "row", style: "margin-top:8px" }, [h("button", { class: "btn btn--ghost btn--sm", type: "button", text: "Copy TrxID", onclick: function () { S.copy(r.txn_id); } })].concat(actions))]);
    }
    function wdCard(r) {
      var actions = [];
      if (r.status === "pending") {
        var paid = h("button", { class: "btn btn--ok btn--sm", type: "button", text: "Mark paid", onclick: async function () {
          var a = await S.ask({ title: "Paid " + r.id, text: "First send " + S.usd(r.cents) + " (" + S.bdt(r.cents) + ") to the account shown, THEN enter your payout transaction ID.",
            fields: [{ name: "ref", label: "Your payout TrxID / hash", required: true }], ok: "Mark paid" });
          if (!a) { return; }
          S.act(paid, function () { return S.post("/payments/withdrawals/" + r.id + "/paid", { payout_ref: a.ref }); }, "Marked paid", load);
        } });
        var no = h("button", { class: "btn btn--bad btn--sm", type: "button", text: "Reject & refund", onclick: async function () {
          var a = await S.ask({ title: "Reject " + r.id, text: "The held amount goes back to the player.", fields: [{ name: "reason", label: "Reason", required: true }], ok: "Reject", danger: true });
          if (!a) { return; }
          S.act(no, function () { return S.post("/payments/withdrawals/" + r.id + "/reject", { reason: a.reason }); }, "Rejected, refunded", load);
        } });
        actions = [paid, no];
      }
      return h("div", { class: "card" }, [
        h("div", { class: "row" }, [h("b", { text: r.id }), S.badge(r.status === "approved" ? "paid" : r.status, r.status === "approved" ? "paid" : r.status), h("span", { class: "hint", text: S.dt(r.created_at) })]),
        h("div", { class: "kv" }, [
          h("span", { text: "Player" }), h("span", { text: who(r) }),
          h("span", { text: "Method" }), h("span", { text: r.method }),
          h("span", { text: "Amount" }), h("span", { text: S.usd(r.cents) + " (" + S.bdt(r.cents) + ")" }),
          h("span", { text: "Send to" }), h("span", { class: "mono", text: r.account }),
          r.payout_ref ? h("span", { text: "Payout ref" }) : null, r.payout_ref ? h("span", { class: "mono", text: r.payout_ref }) : null,
          r.reject_reason ? h("span", { text: "Reason" }) : null, r.reject_reason ? h("span", { text: r.reject_reason }) : null]),
        h("div", { class: "row", style: "margin-top:8px" }, [h("button", { class: "btn btn--ghost btn--sm", type: "button", text: "Copy account", onclick: function () { S.copy(r.account); } })].concat(actions))]);
    }
    draw();
  });

  // Receiving accounts, limits and on/off per method
  S.view("settings", "Settings", "settings.manage", function (root) {
    var box = h("div");
    S.fill(root, [h("h2", { text: "Payment settings" }), h("p", { class: "hint", text: "Players pay to the account you enter here. 1 USD = ৳130 is fixed in code. USDT counts as 1 USD." }), box,
      h("h3", { text: "সব টুর্নামেন্টের ডিফল্ট নিয়ম" }), h("div", { id: "rules" }),
      h("h3", { text: "Bonuses (USD, 0 = off)" }), h("div", { id: "bonus" })]);
    async function load() {
      var r = await S.get("/payments/config");
      S.fill(box, Object.keys(r.methods).map(function (m) {
        var c = r.methods[m];
        var dep = h("input", { type: "checkbox" }), wd = h("input", { type: "checkbox" });
        dep.checked = !!c.deposit_enabled; wd.checked = !!c.withdraw_enabled;
        var acc = h("input", { value: c.deposit_account || "", maxlength: "120" });
        var f = { mind: h("input", { value: S.usdInput(c.min_deposit_cents) }), maxd: h("input", { value: S.usdInput(c.max_deposit_cents) }),
          minw: h("input", { value: S.usdInput(c.min_withdraw_cents) }), maxw: h("input", { value: S.usdInput(c.max_withdraw_cents) }) };
        var note = h("input", { value: c.note || "", maxlength: "300" });
        var save = h("button", { class: "btn", type: "button", text: "Save " + r.labels[m], onclick: function () {
          S.act(save, function () {
            return S.post("/payments/config/" + m, { deposit_enabled: dep.checked, withdraw_enabled: wd.checked, deposit_account: acc.value.trim(),
              min_deposit_usd: f.mind.value, max_deposit_usd: f.maxd.value, min_withdraw_usd: f.minw.value, max_withdraw_usd: f.maxw.value, note: note.value });
          }, "Saved", function () { save.disabled = false; });
        } });
        return h("div", { class: "card" }, [h("h3", { text: r.labels[m], style: "margin-top:0;color:inherit" }),
          h("label", { class: "row" }, [dep, h("span", { text: "Deposit on" })]), h("label", { class: "row" }, [wd, h("span", { text: "Withdraw on" })]),
          S.field(m === "usdt_bep20" ? "Your BEP20 wallet address (receive deposits)" : "Your " + r.labels[m] + " number (receive deposits)", acc),
          h("div", { class: "grid" }, [S.field("Min deposit $", f.mind), S.field("Max deposit $", f.maxd), S.field("Min withdraw $", f.minw), S.field("Max withdraw $", f.maxw)]),
          S.field("Note shown to players", note), h("div", { style: "margin-top:10px" }, [save])]);
      }));
    }
    load().catch(function (e) { S.fill(box, h("div", { class: "card", text: S.err(e) })); });
    (async function () {
      try {
        var a = await S.get("/app-settings");
        var rb = h("textarea", { style: "min-height:150px" }), re_ = h("textarea", { style: "min-height:150px" });
        var lb = h("textarea", { style: "min-height:150px" }), le = h("textarea", { style: "min-height:150px" });
        rb.value = a.rules_bn || ""; re_.value = a.rules_en || ""; lb.value = a.ludo_rules_bn || ""; le.value = a.ludo_rules_en || "";
        var rsave = h("button", { class: "btn", type: "button", text: "নিয়ম সেভ করুন", onclick: function () {
          S.act(rsave, function () { return S.post("/app-settings", { rules_bn: rb.value, rules_en: re_.value, ludo_rules_bn: lb.value, ludo_rules_en: le.value }); }, "Saved", function () { rsave.disabled = false; });
        } });
        S.fill(root.querySelector("#rules"), h("div", { class: "card" }, [h("p", { class: "hint", text: "প্রতি লাইনে একটি নিয়ম লিখুন। এগুলো প্রতিটি টুর্নামেন্টের পেজে এবং জয়েন করার সময় প্লেয়ারদের দেখানো হয়। (বোমা মারা যাবে না, AWM চলবে না ইত্যাদি।)" }),
          h("h3", { text: "🔥 ফ্রি ফায়ারের নিয়ম", style: "margin:8px 0;color:inherit" }), S.field("নিয়ম (বাংলায়)", rb), S.field("Rules (English)", re_),
          h("h3", { text: "🎲 লুডু কিংয়ের নিয়ম", style: "margin:14px 0 8px;color:inherit" }), S.field("নিয়ম (বাংলায়)", lb), S.field("Rules (English)", le), h("div", { style: "margin-top:10px" }, [rsave])]));
        var sb = h("input", { value: S.usdInput(a.signup_bonus_cents) });
        var b = h("button", { class: "btn", type: "button", text: "Save bonuses", onclick: function () {
          S.act(b, function () { return S.post("/app-settings", { signup_bonus_usd: sb.value }); }, "Saved", function () { b.disabled = false; });
        } });
        S.fill(root.querySelector("#bonus"), h("div", { class: "card" }, [S.field("Signup bonus $", sb), h("p", { class: "hint", text: "রেফারেল পুরস্কার কোডে ফিক্সড: প্রতি রেফারে $0.04 (≈ ৳5.20)।" }), h("div", { style: "margin-top:10px" }, [b])]));
      } catch (e) { S.fill(root.querySelector("#bonus"), h("div", { class: "hint", text: S.err(e) })); }
    })();
  });
})();

// frontend/js/views/wallet.js
// One balance in US dollars (1 USD = 130 BDT, fixed). Deposit and withdraw are reviewed by the team by hand.
(function () {
  "use strict";

  var h = GA.h, t = I18N.t;

  I18N.add({
    bn: {
      "w.title": "ওয়ালেট", "w.rate": "১ ডলার = ১৩০ টাকা (স্থির)",
      "w.deposit": "ডিপোজিট", "w.withdraw": "উইথড্র",
      "w.history": "লেনদেন", "w.deposits": "ডিপোজিট তালিকা", "w.withdrawals": "উইথড্র তালিকা",
      "w.empty": "কিছু নেই।", "w.more": "আরও দেখুন",
      "w.method": "মাধ্যম", "w.payTo": "এই নম্বর/ঠিকানায় পাঠান", "w.copy": "কপি",
      "w.amountBdt": "পাঠানো টাকা (৳)", "w.amountUsdt": "পাঠানো USDT",
      "w.willGet": "ব্যালেন্সে যোগ হবে", "w.txn": "ট্রানজেকশন আইডি (TrxID / TxHash)",
      "w.sender": "যে নম্বর/ঠিকানা থেকে পাঠিয়েছেন (ঐচ্ছিক)", "w.shot": "স্ক্রিনশট (ঐচ্ছিক)",
      "w.submitDep": "ডিপোজিট জমা দিন",
      "w.depSteps": ["নিচে দেখানো নম্বর/ঠিকানায় টাকা পাঠান।", "টাকা পাঠানোর পর পাওয়া ট্রানজেকশন আইডি (TrxID/TxHash) লিখে \"ডিপোজিট জমা দিন\" চাপুন।", "আমাদের টিম আপনার পাঠানো টাকা ও আইডি মিলিয়ে দেখবে। মিললে ডলারে আপনার ব্যালেন্সে যোগ হবে এবং আপনি নোটিফিকেশন পাবেন।"],
      "w.depNote": "ভুল বা মিথ্যা আইডি দিলে অনুরোধ বাতিল হবে।",
      "w.bepNote": "শুধু BEP20 (BNB Smart Chain) নেটওয়ার্কে পাঠান। অন্য নেটওয়ার্কে পাঠালে টাকা হারিয়ে যাবে। ১ USDT = $১ ধরা হয়।",
      "w.depOk": "ডিপোজিট জমা হয়েছে। টিম যাচাই করবে।",
      "w.amountUsd": "উইথড্রের পরিমাণ (USD)", "w.account": "যে নম্বর/ঠিকানায় নেবেন",
      "w.available": "আপনার ব্যালেন্স", "w.limits": "সর্বনিম্ন {min}, সর্বোচ্চ {max}",
      "w.submitWd": "উইথড্র অনুরোধ করুন",
      "w.wdSteps": ["মাধ্যম, পরিমাণ ও আপনার নম্বর/ঠিকানা দিয়ে অনুরোধ পাঠান।", "অনুরোধ পাঠালে ওই টাকা আপনার ব্যালেন্স থেকে আলাদা করে রাখা হয়, অন্য কাজে খরচ হয় না।", "আমাদের টিম আপনার দেওয়া নম্বরে/ঠিকানায় টাকা পাঠিয়ে \"পাঠানো হয়েছে\" করবে। তখন আপনি নোটিফিকেশন পাবেন।", "কোনো কারণে পাঠানো না গেলে অনুরোধ বাতিল হবে, টাকা ব্যালেন্সে ফেরত আসবে এবং কারণ জানানো হবে।"],
      "w.wdNote": "নম্বর/ঠিকানা ভালো করে মিলিয়ে নিন। ভুল জায়গায় পাঠানো টাকা ফেরত আনা সম্ভব নাও হতে পারে।",
      "w.how": "কীভাবে কাজ করে",
      "w.wdOk": "অনুরোধ জমা হয়েছে। টিম পাঠালে জানানো হবে।",
      "w.none": "এখন কোনো মাধ্যম চালু নেই।",
      "w.paidRef": "পেআউট রেফারেন্স",
      "k.deposit": "ডিপোজিট", "k.withdraw_hold": "উইথড্র (আটকানো)", "k.withdraw_refund": "উইথড্র ফেরত",
      "k.ff_entry": "টুর্নামেন্ট এন্ট্রি", "k.ff_entry_refund": "এন্ট্রি ফেরত", "k.ff_refund": "টুর্নামেন্ট ফেরত",
      "k.ff_reward": "ম্যাচ পুরস্কার", "k.referral": "রেফারেল", "k.signup_bonus": "স্বাগত বোনাস", "k.staff_adjust": "টিম সমন্বয়",
      "err.method_unavailable": "এই মাধ্যম এখন বন্ধ।",
      "err.invalid_account": "নম্বর বা ঠিকানা সঠিক নয়।",
      "err.invalid_txn_id": "ট্রানজেকশন আইডি সঠিক নয়।",
      "err.invalid_amount": "পরিমাণ সঠিক নয়।",
      "err.amount_below_minimum": "পরিমাণ সর্বনিম্নের কম।",
      "err.amount_above_maximum": "পরিমাণ সর্বোচ্চের বেশি।",
      "err.txn_already_used": "এই ট্রানজেকশন আইডি আগেই ব্যবহার হয়েছে।",
      "err.too_many_pending": "আগের অনুরোধগুলো যাচাই হওয়া পর্যন্ত অপেক্ষা করুন।",
      "err.unsupported_method": "এই মাধ্যম সমর্থিত নয়।"
    },
    en: {
      "w.title": "Wallet", "w.rate": "1 USD = 130 BDT (fixed)",
      "w.deposit": "Deposit", "w.withdraw": "Withdraw",
      "w.history": "History", "w.deposits": "Deposits", "w.withdrawals": "Withdrawals",
      "w.empty": "Nothing here.", "w.more": "Load more",
      "w.method": "Method", "w.payTo": "Send to this number/address", "w.copy": "Copy",
      "w.amountBdt": "Amount you sent (৳)", "w.amountUsdt": "USDT you sent",
      "w.willGet": "Will be added", "w.txn": "Transaction ID (TrxID / TxHash)",
      "w.sender": "Number/address you sent from (optional)", "w.shot": "Screenshot (optional)",
      "w.submitDep": "Submit deposit",
      "w.depSteps": ["Send the money to the number/address shown below.", "After sending, type the transaction ID (TrxID/TxHash) you received and press \"Submit deposit\".", "Our team matches your payment and the ID. If they match, the amount is added to your balance in dollars and you get a notification."],
      "w.depNote": "Wrong or false IDs are rejected.",
      "w.bepNote": "Send on the BEP20 (BNB Smart Chain) network ONLY. Other networks lose your money. 1 USDT is counted as $1.",
      "w.depOk": "Deposit submitted. The team will check it.",
      "w.amountUsd": "Amount to withdraw (USD)", "w.account": "Number/address to receive on",
      "w.available": "Your balance", "w.limits": "Minimum {min}, maximum {max}",
      "w.submitWd": "Request withdrawal",
      "w.wdSteps": ["Send a request with the method, amount and your number/address.", "The amount is set aside from your balance as soon as you send the request, so it cannot be spent elsewhere.", "Our team sends the money to your number/address and marks it as sent. You get a notification.", "If it cannot be sent, the request is cancelled, the amount returns to your balance and the reason is given."],
      "w.wdNote": "Check the number/address carefully. Money sent to a wrong place may not be recoverable.",
      "w.how": "How it works",
      "w.wdOk": "Request submitted. You will be told when it is sent.",
      "w.none": "No method is available right now.",
      "w.paidRef": "Payout reference",
      "k.deposit": "Deposit", "k.withdraw_hold": "Withdrawal (held)", "k.withdraw_refund": "Withdrawal returned",
      "k.ff_entry": "Tournament entry", "k.ff_entry_refund": "Entry returned", "k.ff_refund": "Tournament refund",
      "k.ff_reward": "Match reward", "k.referral": "Referral", "k.signup_bonus": "Welcome bonus", "k.staff_adjust": "Team adjustment",
      "err.method_unavailable": "This method is closed right now.",
      "err.invalid_account": "Invalid number or address.",
      "err.invalid_txn_id": "Invalid transaction ID.",
      "err.invalid_amount": "Invalid amount.",
      "err.amount_below_minimum": "Amount is below the minimum.",
      "err.amount_above_maximum": "Amount is above the maximum.",
      "err.txn_already_used": "This transaction ID was already used.",
      "err.too_many_pending": "Wait until your earlier requests are checked.",
      "err.unsupported_method": "This method is not supported."
    }
  });

  var STATUS = { pending: ["অপেক্ষায়", "Pending"], approved: ["অনুমোদিত", "Approved"], rejected: ["বাতিল", "Rejected"], paid: ["পাঠানো হয়েছে", "Sent"] };
  function statusLabel(s) { var x = STATUS[s]; return x ? x[I18N.lang === "bn" ? 0 : 1] : s; }

  function balanceCard() {
    var bal = (GA.state.balances && GA.state.balances.balance) || 0;
    var usd = h("div", { class: "wallet-card__usd", text: GA.usd(bal) });
    var bd = h("div", { class: "wallet-card__bdt", text: "≈ " + GA.bdt(bal) });
    API.get("/api/v1/wallet").then(function (w) {
      GA.state.balances = w.balances; usd.textContent = GA.usd(w.balances.balance); bd.textContent = "≈ " + GA.bdt(w.balances.balance);
    }).catch(function () { /* keep login value */ });
    return h("div", { class: "card wallet-card" }, [
      h("div", { class: "bal__l", text: t("w.available") }), usd, bd,
      h("div", { class: "bal__l", style: "margin-bottom:12px", text: t("w.rate") }),
      h("div", { class: "row" }, [
        h("button", { class: "btn", type: "button", text: t("w.deposit"), onclick: function () { GA.go("wallet/deposit"); } }),
        h("button", { class: "btn btn--ghost", type: "button", text: t("w.withdraw"), onclick: function () { GA.go("wallet/withdraw"); } })])
    ]);
  }

  // ───────────── main: history and request lists ─────────────
  function main(root) {
    var tab = "history", body = h("div"), tabs = h("div", { class: "tabs", role: "tablist" });
    var cursor = null;
    function drawTabs() {
      tabs.replaceChildren.apply(tabs, ["history", "deposits", "withdrawals"].map(function (k) {
        return h("button", { class: "tab", type: "button", role: "tab", "aria-selected": String(k === tab), text: t("w." + k),
          onclick: function () { tab = k; cursor = null; drawTabs(); load(false); } });
      }));
    }
    function empty() { return h("div", { class: "empty", text: t("w.empty") }); }
    function load(append) {
      if (!append) { body.replaceChildren(h("div", { class: "skeleton" })); }
      if (tab === "history") {
        API.get("/api/v1/wallet/history?limit=30" + (cursor ? "&before=" + encodeURIComponent(cursor) : "")).then(function (r) {
          var rows = (r.items || []).map(function (x) {
            var k = t("k." + x.kind); if (k === "k." + x.kind) { k = x.kind; }
            return h("div", { class: "item" }, [
              h("div", { class: "item__top" }, [h("div", { class: "item__t", text: k }),
                h("div", { class: "item__t " + (x.amount >= 0 ? "pos" : "neg"), text: (x.amount >= 0 ? "+" : "") + GA.usd(x.amount) })]),
              h("div", { class: "item__d", text: GA.dt(x.created_at) })]);
          });
          if (!append) { body.replaceChildren(); }
          if (!append && !rows.length) { body.appendChild(empty()); return; }
          var old = body.querySelector(".more"); if (old) { old.remove(); }
          rows.forEach(function (n) { body.appendChild(n); });
          cursor = r.next_before;
          if (cursor) { body.appendChild(h("button", { class: "btn btn--ghost btn--block more", type: "button", style: "margin-top:10px", text: t("w.more"), onclick: function () { load(true); } })); }
        }).catch(function (e) { body.replaceChildren(h("div", { class: "empty", text: GA.errorText(e) })); });
        return;
      }
      API.get("/api/v1/payments/" + tab).then(function (r) {
        var rows = (r.items || []).map(function (x) {
          var isDep = tab === "deposits";
          return h("div", { class: "item" }, [
            h("div", { class: "item__top" }, [
              h("div", { class: "item__t", text: (isDep ? "+" : "−") + GA.usd(isDep ? (x.credited_cents || x.cents) : x.cents) + " · " + x.id }),
              GA.badge(x.status, statusLabel(x.status))]),
            h("div", { class: "item__d", text: x.method + " · " + (isDep ? x.txn_id : x.account) }),
            x.payout_ref ? h("div", { class: "item__d", text: t("w.paidRef") + ": " + x.payout_ref }) : null,
            x.reject_reason ? h("div", { class: "item__d", text: x.reject_reason }) : null,
            h("div", { class: "item__d", text: GA.dt(x.created_at) })]);
        });
        body.replaceChildren.apply(body, rows.length ? rows : [empty()]);
      }).catch(function (e) { body.replaceChildren(h("div", { class: "empty", text: GA.errorText(e) })); });
    }
    root.replaceChildren(h("h1", { class: "hello", text: t("w.title") }), balanceCard(), h("div", { style: "height:14px" }), tabs, body);
    drawTabs(); load(false);
  }

  function methodSelect(methods, onChange) {
    var sel = h("select", {}, methods.map(function (m) { return h("option", { value: m.method, text: m.label }); }));
    sel.addEventListener("change", onChange);
    return sel;
  }

  // ───────────── deposit ─────────────
  function deposit(root) {
    root.replaceChildren(h("div", { class: "skeleton" }));
    API.get("/api/v1/payments/config").then(function (cfg) {
      var methods = (cfg.methods || []).filter(function (m) { return m.deposit_enabled; });
      if (!methods.length) { root.replaceChildren(back(), h("div", { class: "empty", text: t("w.none") })); return; }
      var info = h("div"), amountWrap = h("div");
      var sel = methodSelect(methods, draw);
      var amount = h("input", { type: "text", inputmode: "decimal", autocomplete: "off" });
      var txn = h("input", { type: "text", autocomplete: "off", maxlength: "80" });
      var sender = h("input", { type: "text", autocomplete: "off", maxlength: "40" });
      var file = h("input", { type: "file", accept: "image/jpeg,image/png,image/webp" });
      var preview = h("div", { class: "field__hint" });
      var send = h("button", { class: "btn btn--block", type: "button", style: "margin-top:16px", text: t("w.submitDep") });
      function cur() { return methods.filter(function (m) { return m.method === sel.value; })[0]; }
      function cents() {
        var v = GA.asciiDigits(amount.value).trim();
        if (!/^[0-9]+(\.[0-9]{1,2})?$/.test(v)) { return null; }
        var n = parseFloat(v);
        return cur().unit === "BDT" ? Math.floor((n * 100) / 130 + 1e-9) : Math.round(n * 100);
      }
      function showPreview() { var c = cents(); preview.textContent = c === null ? "" : t("w.willGet") + ": " + GA.usd(c); }
      amount.addEventListener("input", showPreview);
      function draw() {
        var m = cur();
        info.replaceChildren.apply(info, [
          h("div", { class: "field__hint", text: t("w.payTo") }),
          h("div", { class: "pay-box" }, [h("strong", { text: m.deposit_account }),
            h("button", { class: "chip", type: "button", text: t("w.copy"), onclick: function () { GA.copy(m.deposit_account); } })]),
          m.method === "usdt_bep20" ? h("div", { class: "warn-box", text: t("w.bepNote") }) : null,
          m.note ? h("div", { class: "field__hint", text: m.note }) : null].filter(Boolean));
        amountWrap.replaceChildren(GA.field(m.unit === "BDT" ? t("w.amountBdt") : t("w.amountUsdt"), amount,
          t("w.limits", { min: GA.usd(m.min_deposit_cents), max: m.max_deposit_cents ? GA.usd(m.max_deposit_cents) : "—" })), preview);
        showPreview();
      }
      send.addEventListener("click", async function () {
        var m = cur();
        if (cents() === null || !txn.value.trim()) { GA.toast(t("err.invalid_amount"), "error"); return; }
        var fd = new FormData();
        fd.append("method", m.method); fd.append("amount", GA.asciiDigits(amount.value).trim()); fd.append("txn_id", txn.value.trim());
        if (sender.value.trim()) { fd.append("sender", sender.value.trim()); }
        GA.setBusy(send, true);
        if (file.files[0]) { fd.append("image", await API.compressImage(file.files[0])); }
        API.post("/api/v1/payments/deposits", fd).then(function () { GA.haptic("success"); GA.toast(t("w.depOk"), "ok"); GA.go("wallet"); })
          .catch(function (e) { GA.setBusy(send, false); GA.toast(GA.errorText(e), "error"); });
      });
      root.replaceChildren(back(), h("h1", { class: "hello", text: t("w.deposit") }), h("div", { class: "card" }, [
        GA.field(t("w.method"), sel), info, amountWrap,
        GA.field(t("w.txn"), txn), GA.field(t("w.sender"), sender), GA.field(t("w.shot"), file),
        h("div", { class: "section__title", text: t("w.how") }), h("ol", { class: "steps" }, t("w.depSteps").map(function (x) { return h("li", { text: x }); })),
        h("div", { class: "warn-box", text: t("w.depNote") }), send]));
      draw();
    }).catch(function (e) { root.replaceChildren(back(), h("div", { class: "empty", text: GA.errorText(e) })); });
  }

  // ───────────── withdraw ─────────────
  function withdraw(root) {
    root.replaceChildren(h("div", { class: "skeleton" }));
    API.get("/api/v1/payments/config").then(function (cfg) {
      var methods = (cfg.methods || []).filter(function (m) { return m.withdraw_enabled; });
      if (!methods.length) { root.replaceChildren(back(), h("div", { class: "empty", text: t("w.none") })); return; }
      var bal = (GA.state.balances && GA.state.balances.balance) || 0;
      var hint = h("div", { class: "field__hint" });
      var sel = methodSelect(methods, draw);
      var amount = h("input", { type: "text", inputmode: "decimal", autocomplete: "off" });
      var account = h("input", { type: "text", autocomplete: "off", maxlength: "60" });
      var send = h("button", { class: "btn btn--block", type: "button", style: "margin-top:16px", text: t("w.submitWd") });
      function cur() { return methods.filter(function (m) { return m.method === sel.value; })[0]; }
      function draw() { var m = cur(); hint.textContent = t("w.limits", { min: GA.usd(m.min_withdraw_cents), max: m.max_withdraw_cents ? GA.usd(m.max_withdraw_cents) : "—" }); }
      send.addEventListener("click", function () {
        var v = GA.asciiDigits(amount.value).trim();
        if (!/^[0-9]+(\.[0-9]{1,2})?$/.test(v) || !account.value.trim()) { GA.toast(t("err.invalid_amount"), "error"); return; }
        GA.setBusy(send, true);
        API.post("/api/v1/payments/withdrawals", { method: sel.value, amount_usd: v, account: account.value.trim() })
          .then(function () { GA.haptic("success"); GA.toast(t("w.wdOk"), "ok"); GA.go("wallet"); })
          .catch(function (e) { GA.setBusy(send, false); GA.toast(GA.errorText(e), "error"); });
      });
      root.replaceChildren(back(), h("h1", { class: "hello", text: t("w.withdraw") }), h("div", { class: "card" }, [
        h("div", { class: "kv" }, [t("w.available"), GA.usd(bal)]),
        GA.field(t("w.method"), sel), GA.field(t("w.amountUsd"), amount), hint,
        GA.field(t("w.account"), account),
        h("div", { class: "section__title", text: t("w.how") }), h("ol", { class: "steps" }, t("w.wdSteps").map(function (x) { return h("li", { text: x }); })),
        h("div", { class: "warn-box", text: t("w.wdNote") }), send]));
      draw();
    }).catch(function (e) { root.replaceChildren(back(), h("div", { class: "empty", text: GA.errorText(e) })); });
  }

  function back() { return h("button", { class: "back chip", type: "button", text: t("tour.back"), onclick: function () { GA.go("wallet"); } }); }

  GA.register("wallet", function (root, ctx) {
    if (ctx.args[0] === "deposit") { deposit(root); }
    else if (ctx.args[0] === "withdraw") { withdraw(root); }
    else { main(root); }
  });
})();

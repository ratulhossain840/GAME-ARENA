// frontend/js/views/tournaments.js
// Free Fire tournaments: list, details, join form (type your Free Fire UID twice), room details, result screenshot.
(function () {
  "use strict";

  var h = GA.h, t = I18N.t;

  I18N.add({
    bn: {
      "tour.title": "ফ্রি ফায়ার টুর্নামেন্ট",
      "tour.upcoming": "আসন্ন", "tour.cancelled": "বাতিল", "tour.live": "চলমান", "tour.completed": "শেষ", "tour.mine": "আমার",
      "tour.empty": "এখানে কোনো টুর্নামেন্ট নেই।",
      "tour.free": "বিনামূল্যে", "tour.entry": "এন্ট্রি ফি", "tour.prize": "মোট পুরস্কার",
      "tour.kill": "প্রতি কিলে", "tour.booyah": "বুইয়া পুরস্কার", "tour.start": "শুরু",
      "tour.perRoom": "প্রতি রুমে খেলোয়াড়", "tour.joined": "যোগ দিয়েছেন",
      "tour.rules": "নিয়ম", "tour.join": "জয়েন করুন", "tour.closed": "নিবন্ধন বন্ধ", "tour.back": "← ফিরে যান",
      "tour.joinTitle": "টুর্নামেন্টে জয়েন",
      "tour.uid": "আপনার ফ্রি ফায়ার UID", "tour.uid2": "UID আবার লিখুন",
      "tour.uidHint": "শুধু সংখ্যা। একবার দিলে পরে বদলানো যাবে না, তাই সাবধানে লিখুন।",
      "tour.name": "ফ্রি ফায়ারে আপনার নাম",
      "tour.rulesCheck": "আমি নিয়ম পড়েছি এবং মানতে রাজি। বাইরের প্লেয়ার ঢোকালে বা চিটিং করলে আইডি ব্যান হবে ও পুরস্কার মিলবে না।",
      "tour.charge": "জয়েন করলে আপনার ব্যালেন্স থেকে {fee} কাটা হবে।",
      "tour.confirm": "নিশ্চিত করুন", "tour.cancel": "বাতিল",
      "tour.joinedOk": "আপনি টুর্নামেন্টে জয়েন করেছেন।",
      "tour.yourSlot": "আপনার রুম {room}, স্লট {slot}",
      "tour.roomHidden": "রুমের আইডি ও পাসওয়ার্ড {time}-এ দেখা যাবে।",
      "tour.roomId": "রুম আইডি", "tour.roomPass": "রুম পাসওয়ার্ড",
      "tour.proof": "ম্যাচের রেজাল্ট জমা দিন",
      "tour.proofHint": "ম্যাচ শেষে ফলাফলের স্ক্রিনশট দিন। টিম যাচাই করে পুরস্কার দেবে।",
      "tour.result": "ফলাফল", "tour.r.booyah": "বুইয়া", "tour.r.top5": "টপ ৫", "tour.r.participated": "অংশ নিয়েছি",
      "tour.kills": "কিল সংখ্যা", "tour.shot": "স্ক্রিনশট", "tour.send": "জমা দিন",
      "tour.proofOk": "রেজাল্ট জমা হয়েছে। টিম যাচাই করবে।",
      "tour.myProofs": "আপনার জমা দেওয়া রেজাল্ট", "tour.reward": "পুরস্কার",
      "tour.loadFail": "লোড করা যায়নি।",
      "err.insufficient_balance": "ব্যালেন্সে যথেষ্ট টাকা নেই। আগে ডিপোজিট করুন।",
      "err.registration_closed": "এই টুর্নামেন্টের নিবন্ধন বন্ধ।",
      "err.tournament_not_open": "এই টুর্নামেন্টে এখন জয়েন করা যায় না।",
      "err.already_joined": "আপনি আগেই জয়েন করেছেন।",
      "err.tournament_full": "সব স্লট পূর্ণ।",
      "err.price_changed": "এন্ট্রি ফি বদলেছে। পেজ রিফ্রেশ করে আবার চেষ্টা করুন। আপনার টাকা কাটা হয়নি।",
      "err.ff_uid_used_by_another_account": "এই UID অন্য একটি অ্যাকাউন্টে ব্যবহৃত।",
      "err.ff_uid_differs_from_your_registered_uid": "আপনি আগে অন্য UID দিয়েছেন। বদলাতে সাপোর্টে লিখুন।",
      "err.invalid_ff_uid": "UID সঠিক নয়। শুধু সংখ্যা দিন।",
      "err.ff_uid_confirmation_mismatch": "দুই জায়গায় UID মেলেনি।",
      "err.rules_not_accepted": "নিয়মে সম্মতি দিতে হবে।",
      "err.invalid_ff_name": "নাম সঠিক নয়।",
      "err.already_submitted": "এই ম্যাচের রেজাল্ট আগেই জমা হয়েছে।",
      "err.duplicate_image": "এই ছবি আগে ব্যবহার করা হয়েছে।",
      "err.not_registered": "আপনি এই টুর্নামেন্টে জয়েন করেননি।",
      "err.proof_window_closed": "রেজাল্ট জমার সময় শেষ।",
      "err.match_not_started": "ম্যাচ শুরুর পর রেজাল্ট জমা দিন।",
      "err.invalid_image": "ছবিটি সঠিক নয়। JPG, PNG বা WebP দিন।",
      "err.image_too_large": "ছবি অনেক বড়।",
      "err.image_upload_failed": "ছবি আপলোড হয়নি। আবার চেষ্টা করুন।"
    },
    en: {
      "tour.title": "Free Fire Tournaments",
      "tour.upcoming": "Upcoming", "tour.cancelled": "Cancelled", "tour.live": "Live", "tour.completed": "Finished", "tour.mine": "Mine",
      "tour.empty": "No tournaments here.",
      "tour.free": "Free", "tour.entry": "Entry fee", "tour.prize": "Total prize",
      "tour.kill": "Per kill", "tour.booyah": "Booyah reward", "tour.start": "Starts",
      "tour.perRoom": "Players per room", "tour.joined": "Joined",
      "tour.rules": "Rules", "tour.join": "Join", "tour.closed": "Registration closed", "tour.back": "← Back",
      "tour.joinTitle": "Join tournament",
      "tour.uid": "Your Free Fire UID", "tour.uid2": "Type the UID again",
      "tour.uidHint": "Digits only. It cannot be changed later, so type it carefully.",
      "tour.name": "Your name in Free Fire",
      "tour.rulesCheck": "I have read and accept the rules. Bringing outside players or cheating means a ban and no reward.",
      "tour.charge": "{fee} will be taken from your balance when you join.",
      "tour.confirm": "Confirm", "tour.cancel": "Cancel",
      "tour.joinedOk": "You have joined the tournament.",
      "tour.yourSlot": "Your room {room}, slot {slot}",
      "tour.roomHidden": "Room ID and password will appear at {time}.",
      "tour.roomId": "Room ID", "tour.roomPass": "Room password",
      "tour.proof": "Submit your match result",
      "tour.proofHint": "After the match, send a screenshot of the result. The team verifies it before any reward.",
      "tour.result": "Result", "tour.r.booyah": "Booyah", "tour.r.top5": "Top 5", "tour.r.participated": "Participated",
      "tour.kills": "Kills", "tour.shot": "Screenshot", "tour.send": "Submit",
      "tour.proofOk": "Result submitted. The team will verify it.",
      "tour.myProofs": "Your submitted results", "tour.reward": "Reward",
      "tour.loadFail": "Could not load.",
      "err.insufficient_balance": "Not enough balance. Please deposit first.",
      "err.registration_closed": "Registration for this tournament is closed.",
      "err.tournament_not_open": "You cannot join this tournament now.",
      "err.already_joined": "You have already joined.",
      "err.tournament_full": "All slots are full.",
      "err.price_changed": "The entry fee changed. Refresh and try again. You were not charged.",
      "err.ff_uid_used_by_another_account": "This UID is used by another account.",
      "err.ff_uid_differs_from_your_registered_uid": "You registered a different UID earlier. Contact Support to change it.",
      "err.invalid_ff_uid": "Invalid UID. Digits only.",
      "err.ff_uid_confirmation_mismatch": "The two UIDs do not match.",
      "err.rules_not_accepted": "You must accept the rules.",
      "err.invalid_ff_name": "Invalid name.",
      "err.already_submitted": "A result for this match was already submitted.",
      "err.duplicate_image": "This image was used before.",
      "err.not_registered": "You have not joined this tournament.",
      "err.proof_window_closed": "The time to submit a result has passed.",
      "err.match_not_started": "Submit the result after the match starts.",
      "err.invalid_image": "Invalid image. Use JPG, PNG or WebP.",
      "err.image_too_large": "The image is too large.",
      "err.image_upload_failed": "Image upload failed. Try again."
    }
  });

  function title(x) { return I18N.lang === "bn" ? x.title_bn : x.title_en; }
  function fee(c) { return c > 0 ? GA.usd(c) : t("tour.free"); }

  function card(x, joined) {
    return h("button", { class: "item", type: "button", onclick: function () { GA.go("tournaments/" + x.id); } }, [
      h("div", { class: "item__top" }, [
        h("div", { class: "item__t", text: title(x) }),
        GA.badge(joined ? "registered" : x.status, joined ? t("tour.joined") : t("tour." + x.status))
      ]),
      h("div", { class: "item__d", text: GA.dt(x.starts_at) }),
      h("div", { class: "item__d", text: t("tour.entry") + ": " + fee(x.entry_cents) + "  ·  " + t("tour.prize") + ": " + GA.usd(x.prize_cents) })
    ]);
  }

  // ───────────── list ─────────────
  function list(root) {
    var tab = "upcoming";
    var body = h("div");
    var tabs = h("div", { class: "tabs", role: "tablist" });
    function draw() {
      tabs.replaceChildren.apply(tabs, ["upcoming", "live", "completed", "mine"].map(function (k) {
        return h("button", { class: "tab", type: "button", role: "tab", "aria-selected": String(k === tab), text: t("tour." + k),
          onclick: function () { tab = k; draw(); load(); } });
      }));
    }
    function load() {
      body.replaceChildren(h("div", { class: "skeleton" }));
      var req = tab === "mine" ? API.get("/api/v1/tournaments/mine") : API.get("/api/v1/tournaments?status=" + tab);
      req.then(function (r) {
        var items = r.items || [];
        if (!items.length) { body.replaceChildren(h("div", { class: "empty", text: t("tour.empty") })); return; }
        body.replaceChildren.apply(body, items.map(function (it) {
          return tab === "mine" ? card(it.tournament, true) : card(it, it.joined);
        }));
      }).catch(function (e) { body.replaceChildren(h("div", { class: "empty", text: GA.errorText(e) })); });
    }
    root.replaceChildren(h("h1", { class: "hello", text: t("tour.title") }), tabs, body);
    draw(); load();
  }

  // ───────────── join form ─────────────
  function openJoin(x, done) {
    var uid = h("input", { type: "text", inputmode: "numeric", autocomplete: "off", maxlength: "14" });
    var uid2 = h("input", { type: "text", inputmode: "numeric", autocomplete: "off", maxlength: "14" });
    var name = h("input", { type: "text", maxlength: "30", autocomplete: "off" });
    var rules = h("input", { type: "checkbox", id: "rulesCk" });
    var ok = h("button", { class: "btn btn--block", type: "button", text: t("tour.confirm") });
    var cancel = h("button", { class: "btn btn--ghost btn--block", type: "button", text: t("tour.cancel") });
    var modal = h("div", { class: "modal" }, [h("div", { class: "modal__box", role: "dialog", "aria-modal": "true" }, [
      h("h2", { class: "modal__title", text: t("tour.joinTitle") }),
      h("div", { class: "modal__body" }, [
        GA.field(t("tour.uid"), uid, t("tour.uidHint")),
        GA.field(t("tour.uid2"), uid2),
        GA.field(t("tour.name"), name),
        h("div", { class: "check" }, [rules, h("label", { for: "rulesCk", text: t("tour.rulesCheck") })]),
        x.entry_cents > 0 ? h("div", { class: "warn-box", text: t("tour.charge", { fee: GA.usd(x.entry_cents) }) }) : null
      ]),
      h("div", { class: "modal__foot" }, [ok, h("div", { style: "height:8px" }), cancel])
    ])]);
    document.getElementById("overlay").replaceChildren(modal);
    cancel.addEventListener("click", function () { modal.remove(); });
    ok.addEventListener("click", function () {
      var a = GA.asciiDigits(uid.value).trim(), b = GA.asciiDigits(uid2.value).trim();
      if (!/^[0-9]{6,14}$/.test(a)) { GA.toast(t("err.invalid_ff_uid"), "error"); return; }
      if (a !== b) { GA.toast(t("err.ff_uid_confirmation_mismatch"), "error"); return; }
      if (name.value.trim().length < 2) { GA.toast(t("err.invalid_ff_name"), "error"); return; }
      if (!rules.checked) { GA.toast(t("err.rules_not_accepted"), "error"); return; }
      GA.setBusy(ok, true);
      API.post("/api/v1/tournaments/" + x.id + "/join",
        { ff_uid: a, ff_uid_confirm: b, ff_name: name.value.trim(), accepted_rules: true })
        .then(function () { modal.remove(); GA.haptic("success"); GA.toast(t("tour.joinedOk"), "ok"); API.get("/api/v1/wallet").then(function (w) { GA.state.balances = w.balances; }); done(); })
        .catch(function (e) { GA.setBusy(ok, false); GA.toast(GA.errorText(e), "error"); });
    });
  }

  // ───────────── room + proof ─────────────
  function roomBox(x, box) {
    API.get("/api/v1/tournaments/" + x.id + "/room").then(function (r) {
      var rows = [h("div", { class: "item__t", text: t("tour.yourSlot", { room: r.room_no, slot: r.slot_no }) })];
      if (r.revealed) {
        rows.push(h("div", { class: "kv", style: "margin-top:8px" }, [
          t("tour.roomId"), h("span", {}, [r.room_id + " ", h("button", { class: "chip", type: "button", text: "copy", onclick: function () { GA.copy(r.room_id); } })]),
          t("tour.roomPass"), h("span", {}, [r.room_password + " ", h("button", { class: "chip", type: "button", text: "copy", onclick: function () { GA.copy(r.room_password); } })])
        ]));
      } else {
        rows.push(h("div", { class: "item__d", text: t("tour.roomHidden", { time: GA.dt(r.reveal_at) }) }));
      }
      box.replaceChildren(h("div", { class: "card" }, rows));
      if (r.tournament_status === "live" || r.tournament_status === "completed") { proofBox(r.match_code, box); }
    }).catch(function () { box.replaceChildren(); });
  }

  function proofBox(matchCode, box) {
    var type = h("select", {}, ["booyah", "top5", "participated"].map(function (k) { return h("option", { value: k, text: t("tour.r." + k) }); }));
    var kills = h("input", { type: "number", min: "0", max: "60", value: "0", inputmode: "numeric" });
    var file = h("input", { type: "file", accept: "image/jpeg,image/png,image/webp" });
    var send = h("button", { class: "btn btn--block", type: "button", text: t("tour.send"), style: "margin-top:14px" });
    var mine = h("div", { style: "margin-top:12px" });
    send.addEventListener("click", function () {
      if (!file.files[0]) { GA.toast(t("tour.shot"), "error"); return; }
      var fd = new FormData();
      fd.append("match_code", matchCode); fd.append("result_type", type.value);
      fd.append("kills", String(parseInt(kills.value, 10) || 0)); fd.append("image", file.files[0]);
      GA.setBusy(send, true);
      API.post("/api/v1/proofs", fd).then(function () { GA.toast(t("tour.proofOk"), "ok"); file.value = ""; GA.setBusy(send, false); loadMine(); })
        .catch(function (e) { GA.setBusy(send, false); GA.toast(GA.errorText(e), "error"); });
    });
    function loadMine() {
      API.get("/api/v1/proofs/mine").then(function (r) {
        var rows = (r.items || []).filter(function (p) { return p.match_code === matchCode; });
        mine.replaceChildren.apply(mine, rows.length ? [h("div", { class: "section__title", text: t("tour.myProofs") })].concat(rows.map(function (p) {
          return h("div", { class: "item" }, [
            h("div", { class: "item__top" }, [h("div", { class: "item__t", text: t("tour.r." + p.result_type) + " · " + p.kills }), GA.badge(p.status, p.status)]),
            p.reject_reason ? h("div", { class: "item__d", text: p.reject_reason }) : null,
            p.status === "approved" ? h("div", { class: "item__d", text: t("tour.reward") + ": " + GA.usd(p.reward_cents) }) : null
          ]);
        })) : []);
      }).catch(function () { /* optional */ });
    }
    box.appendChild(h("div", { class: "card", style: "margin-top:12px" }, [
      h("div", { class: "item__t", text: t("tour.proof") }),
      h("div", { class: "item__d", text: t("tour.proofHint") }),
      GA.field(t("tour.result"), type), GA.field(t("tour.kills"), kills), GA.field(t("tour.shot"), file), send, mine]));
    loadMine();
  }

  // ───────────── detail ─────────────
  function detail(root, tid) {
    root.replaceChildren(h("div", { class: "skeleton" }));
    Promise.all([API.get("/api/v1/tournaments/" + tid), API.get("/api/v1/tournaments/mine").catch(function () { return { items: [] }; })])
      .then(function (res) {
        var x = res[0];
        var joined = (res[1].items || []).some(function (r) { return r.tournament.id === tid; });
        var roomHolder = h("div", { style: "margin-top:12px" });
        var action = null;
        if (joined) { action = h("div", { class: "warn-box", text: t("tour.joinedOk") }); }
        else if (x.joinable) { action = h("button", { class: "btn btn--block", type: "button", style: "margin-top:14px", text: t("tour.join") + " · " + fee(x.entry_cents),
          onclick: function () { openJoin(x, function () { detail(root, tid); }); } }); }
        else { action = h("div", { class: "warn-box", text: t("tour.closed") }); }
        root.replaceChildren.apply(root, [
          h("button", { class: "back chip", type: "button", text: t("tour.back"), onclick: function () { GA.go("tournaments"); } }),
          h("div", { class: "card" }, [
            h("div", { class: "item__top" }, [h("h1", { class: "item__t", style: "font-size:18px;margin:0", text: title(x) }), GA.badge(x.status, t("tour." + x.status))]),
            h("div", { class: "kv", style: "margin-top:12px" }, [
              t("tour.start"), GA.dt(x.starts_at),
              t("tour.entry"), fee(x.entry_cents),
              t("tour.prize"), GA.usd(x.prize_cents),
              t("tour.kill"), GA.usd(x.kill_cents),
              t("tour.booyah"), GA.usd(x.booyah_cents),
              t("tour.perRoom"), String(x.player_count),
              t("tour.joined"), String(x.joined_count)
            ]),
            action
          ]),
          roomHolder,
          (I18N.lang === "bn" ? x.rules_bn : x.rules_en) ? h("div", { class: "card", style: "margin-top:12px" }, [
            h("div", { class: "item__t", text: t("tour.rules") }),
            h("div", { class: "pre", text: I18N.lang === "bn" ? x.rules_bn : x.rules_en })]) : null
        ].filter(Boolean));
        if (joined) { roomBox(x, roomHolder); }
      }).catch(function (e) { root.replaceChildren(h("div", { class: "empty", text: GA.errorText(e) })); });
  }

  GA.register("tournaments", function (root, ctx) {
    if (ctx.args[0]) { detail(root, ctx.args[0]); } else { list(root); }
  });
})();

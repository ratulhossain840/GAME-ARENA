// frontend/js/views/profile.js
// Profile (player ID, language, notification choices) and the referral screen.
(function () {
  "use strict";

  var h = GA.h, t = I18N.t;
  I18N.add({
    bn: {
      "p.title": "প্রোফাইল", "p.id": "প্লেয়ার আইডি", "p.name": "নাম", "p.username": "ইউজারনেম", "p.lang": "ভাষা",
      "p.notif": "নোটিফিকেশন পছন্দ", "p.n.announcements": "ঘোষণা", "p.n.tournaments": "টুর্নামেন্ট", "p.n.support": "সাপোর্ট", "p.n.wallet": "ওয়ালেট",
      "p.n.security": "নিরাপত্তা বার্তা সবসময় চালু থাকে।", "p.saved": "সংরক্ষিত হয়েছে।",
      "r.title": "রেফারেল", "r.code": "আপনার কোড", "r.link": "আমন্ত্রণ লিংক", "r.copy": "কপি", "r.invited": "আমন্ত্রিত", "r.qualified": "সফল", "r.pending": "অপেক্ষায়",
      "r.each": "প্রতি রেফারে আপনি পাবেন", "r.list": "আপনার আমন্ত্রিতরা", "r.review": "যাচাই চলছে",
      "r.earned": "এ পর্যন্ত আয়", "r.rejected": "পুরস্কার ছাড়া", "r.share": "বন্ধুদের পাঠান", "r.shareText": "GAME ARENA-তে ফ্রি ফায়ার টুর্নামেন্ট খেলুন ও জিতুন! আমার লিংক দিয়ে যোগ দিন:",
      "r.tg": "টেলিগ্রাম", "r.wa": "হোয়াটসঅ্যাপ", "r.fb": "ফেসবুক", "r.ms": "মেসেঞ্জার", "r.more": "অন্য অ্যাপে", "r.copyLink": "লিংক কপি", "r.copied": "লিংক কপি হয়েছে। যেকোনো জায়গায় পেস্ট করুন।", "r.nolink": "রেফারেল লিংক এখনো চালু হয়নি। টিমকে জানান।",
      "r.status.qualified": "পুরস্কার পেয়েছেন", "r.status.rejected": "একই ফোন, পুরস্কার নেই", "r.status.pending": "অপেক্ষায়"
    },
    en: {
      "p.title": "Profile", "p.id": "Player ID", "p.name": "Name", "p.username": "Username", "p.lang": "Language",
      "p.notif": "Notification choices", "p.n.announcements": "Announcements", "p.n.tournaments": "Tournaments", "p.n.support": "Support", "p.n.wallet": "Wallet",
      "p.n.security": "Security messages are always on.", "p.saved": "Saved.",
      "r.title": "Referrals", "r.code": "Your code", "r.link": "Invite link", "r.copy": "Copy", "r.invited": "Invited", "r.qualified": "Qualified", "r.pending": "Pending",
      "r.each": "You earn per referral", "r.list": "Your invites", "r.review": "Under review",
      "r.earned": "Earned so far", "r.rejected": "No reward", "r.share": "Send to friends", "r.shareText": "Play and win Free Fire tournaments on GAME ARENA! Join with my link:",
      "r.tg": "Telegram", "r.wa": "WhatsApp", "r.fb": "Facebook", "r.ms": "Messenger", "r.more": "Other apps", "r.copyLink": "Copy link", "r.copied": "Link copied. Paste it anywhere.", "r.nolink": "The referral link is not set up yet. Tell the team.",
      "r.status.qualified": "Reward received", "r.status.rejected": "Same phone, no reward", "r.status.pending": "Pending"
    }
  });

  I18N.add({
    bn: { "p.stats": "আমার খেলা", "p.joined": "মোট জয়েন", "p.running": "চলমান / আসন্ন", "p.done": "শেষ হয়েছে", "p.bal": "ব্যালেন্স",
      "p.channel": "📢 আমাদের চ্যানেলে জয়েন করুন", "p.channel.d": "নতুন ম্যাচ, রেজাল্ট আর অফারের খবর সবার আগে", "p.history": "আমার ম্যাচের ইতিহাস", "p.noHistory": "এখনো কোনো ম্যাচে জয়েন করেননি।",
      "p.wallet": "ওয়ালেট খুলুন" },
    en: { "p.stats": "My games", "p.joined": "Total joined", "p.running": "Running / upcoming", "p.done": "Finished", "p.bal": "Balance",
      "p.channel": "📢 Join our channel", "p.channel.d": "New matches, results and offers first", "p.history": "My match history", "p.noHistory": "You have not joined any match yet.",
      "p.wallet": "Open wallet" }
  });

  GA.register("profile", function (root) {
    var u = GA.state.user || {};
    var statsBox = h("div", { class: "card", style: "margin-top:12px" }), histBox = h("div", { style: "margin-top:12px" });
    var chUrl = GA.state.channelUrl;
    var chBtn = chUrl ? h("button", { class: "game", type: "button", style: "margin-top:12px", onclick: function () { openExternal(chUrl); } }, [
      h("div", { class: "game__icon" }, [GA.icon ? GA.icon("bell") : null]),
      h("div", {}, [h("div", { class: "game__t", text: t("p.channel") }), h("div", { class: "game__d", text: t("p.channel.d") })])]) : null;
    var prefsBox = h("div", { class: "card", style: "margin-top:12px" });
    var langRow = h("div", { class: "row" }, ["bn", "en"].map(function (l) {
      return h("button", { class: "btn" + (I18N.lang === l ? "" : " btn--ghost"), type: "button", text: l === "bn" ? "বাংলা" : "English", onclick: function () {
        I18N.setLang(l); location.reload(); } });
    }));
    root.replaceChildren(h("h1", { class: "hello", text: t("p.title") }),
      h("div", { class: "profile-head" }, [GA.avatar(u), h("div", {}, [h("b", { text: u.first_name || "" }), h("span", { text: u.username ? "@" + u.username : "" })])]),
      h("div", { class: "card" }, [h("div", { class: "kv" }, [t("p.id"), u.player_id || "", t("p.name"), u.first_name || "", t("p.username"), u.username ? "@" + u.username : "—"]),
        GA.field(t("p.lang"), h("div", {}, [langRow]))]),
      h("button", { class: "card wallet-card wallet-card--tap", type: "button", style: "width:100%;color:inherit;margin-top:12px", onclick: function () { GA.go("wallet"); } }, [
        h("div", { class: "bal__l", text: t("p.bal") }), h("div", { class: "wallet-card__usd", text: GA.usd((GA.state.balances && GA.state.balances.balance) || 0) }),
        h("div", { class: "wallet-card__bdt", text: "≈ " + GA.bdt((GA.state.balances && GA.state.balances.balance) || 0) })]),
      statsBox, chBtn, histBox, prefsBox);
    API.get("/api/v1/tournaments/mine").then(function (r) {
      var items = r.items || [], run = 0, done = 0;
      items.forEach(function (it) { var s = it.tournament.status; if (s === "upcoming" || s === "live") { run++; } else if (s === "completed") { done++; } });
      statsBox.replaceChildren(h("div", { class: "item__t", text: t("p.stats") }), h("div", { class: "kv" }, [t("p.joined"), I18N.num(items.length), t("p.running"), I18N.num(run), t("p.done"), I18N.num(done)]));
      histBox.replaceChildren.apply(histBox, [h("div", { class: "section__title", text: t("p.history") })].concat(items.length ? items.slice(0, 15).map(function (it) {
        var x = it.tournament;
        return h("button", { class: "item", type: "button", style: "width:100%;text-align:left;color:inherit", onclick: function () { GA.go("tournaments/" + x.id); } }, [
          h("div", { class: "item__top" }, [h("div", { class: "item__t", text: (I18N.lang === "bn" ? x.title_bn : x.title_en) || x.id }), GA.badge(x.status, t("tour." + x.status))]),
          h("div", { class: "item__d", text: GA.dt(x.starts_at) })]);
      }) : [h("div", { class: "item__d", text: t("p.noHistory") })]));
    }).catch(function () { statsBox.remove(); histBox.remove(); });
    API.get("/api/v1/notifications/preferences").then(function (p) {
      var keys = ["announcements", "tournaments", "support", "wallet"], boxes = {};
      var rows = keys.map(function (k) {
        var cb = h("input", { type: "checkbox", id: "pf_" + k }); cb.checked = !!p[k]; boxes[k] = cb;
        return h("div", { class: "check" }, [cb, h("label", { for: "pf_" + k, text: t("p.n." + k) })]);
      });
      function save() {
        var body = {}; keys.forEach(function (k) { body[k] = boxes[k].checked; });
        API.put("/api/v1/notifications/preferences", body).then(function () { GA.toast(t("p.saved"), "ok"); }).catch(function (e) { GA.toast(GA.errorText(e), "error"); });
      }
      Object.keys(boxes).forEach(function (k) { boxes[k].addEventListener("change", save); });
      prefsBox.replaceChildren.apply(prefsBox, [h("div", { class: "item__t", text: t("p.notif") })].concat(rows, [h("div", { class: "field__hint", text: t("p.n.security") })]));
    }).catch(function () { prefsBox.remove(); });
  });

  function openExternal(url) {
    var tg = window.Telegram && window.Telegram.WebApp;
    try {
      if (tg && /^https:\/\/t\.me\//.test(url) && tg.openTelegramLink) { tg.openTelegramLink(url); return; }
      if (tg && /^https?:/.test(url) && tg.openLink) { tg.openLink(url); return; }
    } catch (e) { /* fall through */ }
    window.open(url, "_blank");
  }

  GA.register("referrals", function (root) {
    var body = h("div");
    root.replaceChildren(h("h1", { class: "hello", text: t("r.title") }), body);
    body.replaceChildren(h("div", { class: "skeleton" }));
    API.get("/api/v1/referrals").then(function (r) {
      var rows = (r.items || []).map(function (x) {
        return h("div", { class: "item" }, [h("div", { class: "item__top" }, [h("div", { class: "item__t", text: x.name }),
          GA.badge(x.status === "qualified" ? "approved" : x.status === "rejected" ? "rejected" : "pending", t("r.status." + x.status))]),
          h("div", { class: "item__d", text: GA.dt(x.joined_at) + (x.reward_cents > 0 ? " · +" + GA.usd(x.reward_cents) : "") })]);
      });
      var link = r.link, text = t("r.shareText");
      function share(name, mk) { return h("button", { class: "btn btn--ghost share-btn", type: "button", text: t(name), onclick: function () { openExternal(mk()); } }); }
      var buttons = link ? h("div", { class: "share-grid" }, [
        share("r.tg", function () { return "https://t.me/share/url?url=" + encodeURIComponent(link) + "&text=" + encodeURIComponent(text); }),
        share("r.wa", function () { return "https://wa.me/?text=" + encodeURIComponent(text + " " + link); }),
        share("r.fb", function () { return "https://www.facebook.com/sharer/sharer.php?u=" + encodeURIComponent(link); }),
        share("r.ms", function () { return "fb-messenger://share/?link=" + encodeURIComponent(link); }),
        h("button", { class: "btn share-btn", type: "button", text: t("r.copyLink"), onclick: function () { GA.copy(text + " " + link); GA.toast(t("r.copied"), "ok"); } })
      ]) : h("div", { class: "warn-box", text: t("r.nolink") });
      body.replaceChildren.apply(body, [
        h("div", { class: "card" }, [
          h("div", { class: "item__t", text: t("r.each") }),
          h("div", { class: "ref-reward", text: GA.usd(r.reward_cents_each) + "  ≈ " + GA.bdt(r.reward_cents_each) }),
          h("div", { class: "field__hint", text: GA.pick(r.rules) })]),
        h("div", { class: "section__title", text: t("r.share") }),
        h("div", { class: "card" }, [
          link ? h("div", { class: "pay-box" }, [h("span", { class: "mono-wrap", text: link }), h("button", { class: "chip", type: "button", text: t("r.copy"), onclick: function () { GA.copy(link); GA.toast(t("r.copied"), "ok"); } })]) : null,
          buttons]),
        h("div", { class: "card", style: "margin-top:12px" }, [
          h("div", { class: "kv" }, [t("r.invited"), String(r.total_invited), t("r.qualified"), String(r.qualified), t("r.rejected"), String(r.rejected || 0), t("r.earned"), GA.usd(r.earned_cents || 0)])]),
        rows.length ? h("div", { class: "section__title", text: t("r.list") }) : null,
        h("div", {}, rows)].filter(Boolean));
    }).catch(function (e) { body.replaceChildren(h("div", { class: "empty", text: GA.errorText(e) })); });
  });
})();

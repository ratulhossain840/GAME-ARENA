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
      "r.each": "প্রতি সফল রেফারেলে", "r.list": "আপনার আমন্ত্রিতরা", "r.review": "যাচাই চলছে"
    },
    en: {
      "p.title": "Profile", "p.id": "Player ID", "p.name": "Name", "p.username": "Username", "p.lang": "Language",
      "p.notif": "Notification choices", "p.n.announcements": "Announcements", "p.n.tournaments": "Tournaments", "p.n.support": "Support", "p.n.wallet": "Wallet",
      "p.n.security": "Security messages are always on.", "p.saved": "Saved.",
      "r.title": "Referrals", "r.code": "Your code", "r.link": "Invite link", "r.copy": "Copy", "r.invited": "Invited", "r.qualified": "Qualified", "r.pending": "Pending",
      "r.each": "Per qualified referral", "r.list": "Your invites", "r.review": "Under review"
    }
  });

  GA.register("profile", function (root) {
    var u = GA.state.user || {};
    var prefsBox = h("div", { class: "card", style: "margin-top:12px" });
    var langRow = h("div", { class: "row" }, ["bn", "en"].map(function (l) {
      return h("button", { class: "btn" + (I18N.lang === l ? "" : " btn--ghost"), type: "button", text: l === "bn" ? "বাংলা" : "English", onclick: function () {
        I18N.setLang(l); location.reload(); } });
    }));
    root.replaceChildren(h("h1", { class: "hello", text: t("p.title") }),
      h("div", { class: "profile-head" }, [GA.avatar(u), h("div", {}, [h("b", { text: u.first_name || "" }), h("span", { text: u.username ? "@" + u.username : "" })])]),
      h("div", { class: "card" }, [h("div", { class: "kv" }, [t("p.id"), u.player_id || "", t("p.name"), u.first_name || "", t("p.username"), u.username ? "@" + u.username : "—"]),
        GA.field(t("p.lang"), h("div", {}, [langRow]))]),
      prefsBox);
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

  GA.register("referrals", function (root) {
    var body = h("div");
    root.replaceChildren(h("h1", { class: "hello", text: t("r.title") }), body);
    body.replaceChildren(h("div", { class: "skeleton" }));
    API.get("/api/v1/referrals").then(function (r) {
      var rows = (r.items || []).map(function (x) {
        return h("div", { class: "item" }, [h("div", { class: "item__top" }, [h("div", { class: "item__t", text: x.name }),
          GA.badge(x.status, x.under_review ? t("r.review") : x.status)]), h("div", { class: "item__d", text: GA.dt(x.joined_at) })]);
      });
      body.replaceChildren.apply(body, [
        h("div", { class: "card" }, [
          h("div", { class: "pay-box" }, [h("strong", { text: r.code }), h("button", { class: "chip", type: "button", text: t("r.copy"), onclick: function () { GA.copy(r.code); } })]),
          r.link ? h("div", { class: "pay-box", style: "margin-top:8px" }, [h("span", { text: r.link }), h("button", { class: "chip", type: "button", text: t("r.copy"), onclick: function () { GA.copy(r.link); } })]) : null,
          h("div", { class: "kv", style: "margin-top:12px" }, [t("r.invited"), String(r.total_invited), t("r.qualified"), String(r.qualified), t("r.pending"), String(r.pending),
            t("r.each"), r.reward_cents_each > 0 ? GA.usd(r.reward_cents_each) : "—"]),
          h("div", { class: "field__hint", text: GA.pick(r.rules) })]),
        rows.length ? h("div", { class: "section__title", text: t("r.list") }) : null,
        h("div", {}, rows)].filter(Boolean));
    }).catch(function (e) { body.replaceChildren(h("div", { class: "empty", text: GA.errorText(e) })); });
  });
})();

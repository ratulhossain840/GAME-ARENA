// frontend/js/views/notifications.js
// In-app notifications. Opening one marks it read and, if it has a link, takes the player there.
(function () {
  "use strict";

  var h = GA.h, t = I18N.t;
  I18N.add({
    bn: { "n.title": "নোটিফিকেশন", "n.readAll": "সব পড়া হয়েছে", "n.empty": "কোনো নোটিফিকেশন নেই।" },
    en: { "n.title": "Notifications", "n.readAll": "Mark all read", "n.empty": "No notifications." }
  });

  // Links come from our own server ("/tournaments/T00001", "/wallet"). Only known screens are opened.
  var SCREENS = { tournaments: 1, wallet: 1, support: 1, notifications: 1, referrals: 1, profile: 1 };
  function target(link) {
    if (typeof link !== "string") { return null; }
    var p = link.replace(/^\/+/, "");
    return SCREENS[p.split("/")[0]] ? p : null;
  }

  GA.register("notifications", function (root) {
    var body = h("div");
    var readAll = h("button", { class: "chip", type: "button", text: t("n.readAll") });
    function load() {
      body.replaceChildren(h("div", { class: "skeleton" }));
      API.get("/api/v1/notifications?limit=50").then(function (r) {
        GA.state.unread = r.unread || 0;
        var items = r.items || [];
        if (!items.length) { body.replaceChildren(h("div", { class: "empty", text: t("n.empty") })); return; }
        body.replaceChildren.apply(body, items.map(function (n) {
          var el = h("button", { class: "item" + (n.is_read ? "" : " item--unread"), type: "button", onclick: function () {
            if (!n.is_read) { API.post("/api/v1/notifications/" + n.id + "/read").catch(function () {}); n.is_read = true; el.classList.remove("item--unread"); }
            var to = target(n.link);
            if (to) { GA.go(to); }
          } }, [
            h("div", { class: "item__t", text: I18N.lang === "bn" ? n.title_bn : n.title_en }),
            h("div", { class: "item__d", text: I18N.lang === "bn" ? n.body_bn : n.body_en }),
            h("div", { class: "item__d", text: GA.dt(n.created_at) })]);
          return el;
        }));
      }).catch(function (e) { body.replaceChildren(h("div", { class: "empty", text: GA.errorText(e) })); });
    }
    readAll.addEventListener("click", function () {
      API.post("/api/v1/notifications/read-all").then(function () { GA.state.unread = 0; load(); }).catch(function (e) { GA.toast(GA.errorText(e), "error"); });
    });
    root.replaceChildren(h("div", { class: "item__top" }, [h("h1", { class: "hello", text: t("n.title") }), readAll]), body);
    load();
  });
})();

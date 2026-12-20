// frontend/js/views/support.js
// Support Center: your tickets, open a new one (optional screenshot), and the conversation with the team.
(function () {
  "use strict";

  var h = GA.h, t = I18N.t;
  I18N.add({
    bn: {
      "s.title": "সাপোর্ট", "s.new": "নতুন টিকেট", "s.empty": "কোনো টিকেট নেই।",
      "s.category": "বিষয়ের ধরন", "s.subject": "শিরোনাম", "s.message": "বিস্তারিত লিখুন", "s.attach": "স্ক্রিনশট (ঐচ্ছিক)",
      "s.send": "পাঠান", "s.sent": "টিকেট খোলা হয়েছে।", "s.reply": "উত্তর লিখুন", "s.you": "আপনি", "s.team": "টিম",
      "s.replied": "পাঠানো হয়েছে।",
      "err.ticket_not_found": "টিকেট পাওয়া যায়নি।", "err.invalid_category": "বিষয়ের ধরন বেছে নিন।",
      "err.subject_invalid": "শিরোনাম ৩ থেকে ১২০ অক্ষরের হতে হবে।", "err.message_invalid": "বার্তা খুব ছোট বা খুব বড়।",
      "err.too_many_open_tickets": "আগের টিকেটগুলো সমাধান হওয়া পর্যন্ত অপেক্ষা করুন।", "err.conversation_full": "এই টিকেটে আর বার্তা যোগ করা যাবে না।"
    },
    en: {
      "s.title": "Support", "s.new": "New ticket", "s.empty": "No tickets yet.",
      "s.category": "Category", "s.subject": "Subject", "s.message": "Describe the problem", "s.attach": "Screenshot (optional)",
      "s.send": "Send", "s.sent": "Ticket opened.", "s.reply": "Write a reply", "s.you": "You", "s.team": "Team",
      "s.replied": "Sent.",
      "err.ticket_not_found": "Ticket not found.", "err.invalid_category": "Choose a category.",
      "err.subject_invalid": "Subject must be 3 to 120 characters.", "err.message_invalid": "The message is too short or too long.",
      "err.too_many_open_tickets": "Wait until your earlier tickets are resolved.", "err.conversation_full": "No more messages can be added to this ticket."
    }
  });

  function list(root) {
    var body = h("div");
    root.replaceChildren(h("div", { class: "item__top" }, [h("h1", { class: "hello", text: t("s.title") }),
      h("button", { class: "btn", type: "button", text: t("s.new"), onclick: function () { GA.go("support/new"); } })]), body);
    body.replaceChildren(h("div", { class: "skeleton" }));
    API.get("/api/v1/support/tickets").then(function (r) {
      var rows = r.tickets || [];
      if (!rows.length) { body.replaceChildren(h("div", { class: "empty", text: t("s.empty") })); return; }
      body.replaceChildren.apply(body, rows.map(function (x) {
        return h("button", { class: "item", type: "button", onclick: function () { GA.go("support/" + x.ticket_code); } }, [
          h("div", { class: "item__top" }, [h("div", { class: "item__t", text: x.subject }), GA.badge(x.status, GA.pick(x.status_label))]),
          h("div", { class: "item__d", text: x.ticket_code + " · " + GA.dt(x.updated_at) })]);
      }));
    }).catch(function (e) { body.replaceChildren(h("div", { class: "empty", text: GA.errorText(e) })); });
  }

  function create(root) {
    var cat = h("select"), subject = h("input", { type: "text", maxlength: "120" });
    var msg = h("textarea", { maxlength: "4000" }), file = h("input", { type: "file", accept: "image/jpeg,image/png,image/webp" });
    var send = h("button", { class: "btn btn--block", type: "button", style: "margin-top:16px", text: t("s.send") });
    API.get("/api/v1/support/categories").then(function (r) {
      (r.categories || []).forEach(function (c) { cat.appendChild(h("option", { value: c.id, text: GA.pick(c) })); });
    }).catch(function () {});
    send.addEventListener("click", async function () {
      var fd = new FormData();
      fd.append("category", cat.value); fd.append("subject", subject.value.trim()); fd.append("message", msg.value.trim());
      GA.setBusy(send, true);
      if (file.files[0]) { fd.append("attachment", await API.compressImage(file.files[0])); }
      API.post("/api/v1/support/tickets", fd).then(function (r) { GA.toast(t("s.sent"), "ok"); GA.go("support/" + r.ticket.ticket_code); })
        .catch(function (e) { GA.setBusy(send, false); GA.toast(GA.errorText(e), "error"); });
    });
    root.replaceChildren(h("button", { class: "back chip", type: "button", text: t("tour.back"), onclick: function () { GA.go("support"); } }),
      h("h1", { class: "hello", text: t("s.new") }),
      h("div", { class: "card" }, [GA.field(t("s.category"), cat), GA.field(t("s.subject"), subject), GA.field(t("s.message"), msg), GA.field(t("s.attach"), file), send]));
  }

  function conversation(root, code) {
    var thread = h("div"), msg = h("textarea", { maxlength: "4000", placeholder: t("s.reply") });
    var send = h("button", { class: "btn btn--block", type: "button", style: "margin-top:10px", text: t("s.send") });
    function load() {
      API.get("/api/v1/support/tickets/" + code).then(function (r) {
        thread.replaceChildren.apply(thread, [h("div", { class: "item__top", style: "margin-bottom:10px" }, [
          h("div", { class: "item__t", text: r.ticket.subject }), GA.badge(r.ticket.status, GA.pick(r.ticket.status_label))])].concat(r.messages.map(function (m) {
          return h("div", { class: "msg msg--" + m.from }, [h("small", { text: (m.from === "you" ? t("s.you") : t("s.team")) + " · " + GA.dt(m.created_at) }),
            document.createTextNode(m.body),
            m.attachment_url && /^https:\/\//.test(m.attachment_url) ? h("img", { src: m.attachment_url, alt: "attachment", loading: "lazy", referrerpolicy: "no-referrer" }) : null]);
        })));
      }).catch(function (e) { thread.replaceChildren(h("div", { class: "empty", text: GA.errorText(e) })); });
    }
    send.addEventListener("click", function () {
      if (!msg.value.trim()) { return; }
      var fd = new FormData(); fd.append("message", msg.value.trim());
      GA.setBusy(send, true);
      API.post("/api/v1/support/tickets/" + code + "/reply", fd).then(function () { msg.value = ""; GA.setBusy(send, false); GA.toast(t("s.replied"), "ok"); load(); })
        .catch(function (e) { GA.setBusy(send, false); GA.toast(GA.errorText(e), "error"); });
    });
    root.replaceChildren(h("button", { class: "back chip", type: "button", text: t("tour.back"), onclick: function () { GA.go("support"); } }),
      thread, h("div", { class: "card", style: "margin-top:12px" }, [msg, send]));
    load();
  }

  GA.register("support", function (root, ctx) {
    var a = ctx.args[0];
    if (a === "new") { create(root); } else if (a) { conversation(root, a); } else { list(root); }
  });
})();

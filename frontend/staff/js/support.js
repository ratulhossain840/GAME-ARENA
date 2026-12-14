// frontend/staff/js/support.js
// Support inbox and ticket conversation (reply, internal notes, status, priority, assignee).
(function () {
  "use strict";
  var S = window.S, h = S.h;
  var CATS = ["problem", "technical", "payment_info", "game", "tournament", "other"];

  S.view("support", "Support", "tickets.read", function (root, args) {
    if (args[0]) { return thread(root, args[0]); }
    var f = { status: "", priority: "" }, list = h("div");
    var st = h("select"), pr = h("select");
    [["", "All status"], ["open", "Open"], ["in_progress", "In progress"], ["waiting_user", "Waiting player"], ["resolved", "Resolved"]].forEach(function (o) { st.appendChild(h("option", { value: o[0], text: o[1] })); });
    [["", "All priority"], ["urgent", "Urgent"], ["high", "High"], ["normal", "Normal"], ["low", "Low"]].forEach(function (o) { pr.appendChild(h("option", { value: o[0], text: o[1] })); });
    async function load() {
      S.fill(list, h("div", { class: "hint", text: "Loading…" }));
      try {
        var r = await S.get("/tickets?" + (st.value ? "status=" + st.value + "&" : "") + (pr.value ? "priority=" + pr.value : ""));
        S.fill(list, r.items.length ? h("div", { class: "scroll" }, [h("table", {}, [h("tr", {}, ["Ticket", "Subject", "Status", "Priority", "Updated"].map(function (x) { return h("th", { text: x }); }))].concat(r.items.map(function (t) {
          return h("tr", {}, [h("td", {}, [h("a", { href: "#/support/" + t.ticket_code, text: t.ticket_code })]), h("td", { text: t.subject }), h("td", {}, [S.badge(t.status)]), h("td", {}, [S.badge(t.priority)]), h("td", { text: S.dt(t.updated_at) })]);
        })))]) : h("div", { class: "hint", text: "No tickets." }));
      } catch (e) { S.fill(list, h("div", { class: "card", text: S.err(e) })); }
    }
    st.addEventListener("change", load); pr.addEventListener("change", load);
    S.fill(root, [h("h2", { text: "Support" }), h("div", { class: "row", style: "margin-bottom:10px" }, [st, pr]), list]); load();
  });

  function thread(root, code) {
    var box = h("div");
    S.fill(root, [h("a", { href: "#/support", text: "← Back" }), box]);
    async function load() {
      try {
        var r = await S.get("/tickets/" + encodeURIComponent(code)), t = r.ticket, p = r.player || {}, manage = S.can("tickets.manage");
        var body = h("textarea", { placeholder: "Write a reply…", maxlength: "4000" }), internal = h("input", { type: "checkbox" });
        var send = h("button", { class: "btn", type: "button", text: "Send", onclick: function () {
          var txt = body.value.trim(); if (!txt) { return; }
          S.act(send, function () { return S.post("/tickets/" + encodeURIComponent(code) + "/reply", { body: txt, internal: internal.checked }); }, internal.checked ? "Note saved" : "Sent", load);
        } });
        var controls = [];
        if (manage) {
          var ss = h("select"), ps = h("select"), cs = h("select");
          ["open", "in_progress", "waiting_user", "resolved"].forEach(function (s) { ss.appendChild(h("option", { value: s, text: s })); }); ss.value = t.status;
          ["low", "normal", "high", "urgent"].forEach(function (s) { ps.appendChild(h("option", { value: s, text: s })); }); ps.value = t.priority || "normal";
          CATS.forEach(function (s) { cs.appendChild(h("option", { value: s, text: s })); }); cs.value = t.category;
          function bind(sel, path, key) { sel.addEventListener("change", async function () { var b = {}; b[key] = sel.value; try { await S.post("/tickets/" + encodeURIComponent(code) + path, b); S.toast("Updated", "ok"); } catch (e) { S.toast(S.err(e), "error"); load(); } }); }
          bind(ss, "/status", "status"); bind(ps, "/priority", "priority"); bind(cs, "/category", "category");
          controls = [ss, ps, cs];
          var as = h("select"); as.appendChild(h("option", { value: "", text: "Assign to…" }));
          S.get("/tickets/assignees").then(function (a) { a.items.forEach(function (x) { as.appendChild(h("option", { value: x.id, text: x.display_name + " (" + x.role + ")" })); if (x.id === t.assigned_to) { as.value = x.id; } }); }).catch(function () { /* ignore */ });
          as.addEventListener("change", async function () { if (!as.value) { return; } try { await S.post("/tickets/" + encodeURIComponent(code) + "/assign", { staff_id: as.value }); S.toast("Assigned", "ok"); } catch (e) { S.toast(S.err(e), "error"); } });
          controls.push(as);
        }
        S.fill(box, [h("h2", { text: t.ticket_code + " · " + t.subject }),
          h("div", { class: "card" }, [h("div", { class: "row" }, [S.badge(t.status), S.badge(t.priority || "normal"), h("span", { class: "hint", text: t.category }),
            h("a", { href: "#/users/" + (p.uid || t.uid), text: (p.player_id || t.uid) + " " + (p.first_name || "") })]), h("div", { class: "row", style: "margin-top:8px" }, controls)]),
          h("div", {}, r.messages.map(function (m) {
            var team = m.sender_type !== "user";
            return h("div", { class: "msg" + (team ? " msg--team" : "") + (m.internal ? " msg--internal" : "") }, [
              h("small", { text: (m.internal ? "Internal note · " : team ? "Team · " : "Player · ") + S.dt(m.created_at) }), document.createTextNode(m.body),
              m.attachment_url ? h("a", { href: m.attachment_url, target: "_blank", rel: "noopener noreferrer", text: " [attachment]" }) : null]);
          })),
          S.can("tickets.reply") ? h("div", { class: "card", style: "margin-top:12px" }, [body, h("div", { class: "row", style: "margin-top:8px" }, [h("label", { class: "row" }, [internal, h("span", { text: "Internal note (player cannot see)" })]), send])]) : null]);
      } catch (e) { S.fill(box, h("div", { class: "card", text: S.err(e) })); }
    }
    load();
  }
})();

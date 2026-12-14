// frontend/staff/js/tournaments.js
// Free Fire tournaments: create, change prices, rooms and credentials, status; and result proof review.
(function () {
  "use strict";
  var S = window.S, h = S.h;

  S.view("tournaments", "Tournaments", "tournaments.manage", function (root, args) {
    if (args[0]) { return detail(root, args[0]); }
    var list = h("div");
    var create = h("button", { class: "btn", type: "button", text: "+ New tournament", onclick: openCreate });
    S.fill(root, [h("div", { class: "row" }, [h("h2", { class: "grow", text: "Tournaments" }), create]), list]);
    async function load() {
      S.fill(list, h("div", { class: "hint", text: "Loading…" }));
      try {
        var r = await S.get("/tournaments");
        S.fill(list, r.items.length ? h("div", { class: "scroll" }, [h("table", {}, [h("tr", {}, ["ID", "Title", "Status", "Players", "Entry", "Prize", "Starts"].map(function (x) { return h("th", { text: x }); }))]
          .concat(r.items.map(function (t) {
            return h("tr", {}, [h("td", {}, [h("a", { href: "#/tournaments/" + t.id, text: t.id })]), h("td", { text: t.title_en }), h("td", {}, [S.badge(t.status)]),
              h("td", { text: t.joined_count + "/" + t.player_count + " ×rooms" }), h("td", { text: S.usd(t.entry_cents) }), h("td", { text: S.usd(t.prize_cents) }), h("td", { text: S.dt(t.starts_at) })]);
          })))]) : h("div", { class: "hint", text: "No tournaments yet." }));
      } catch (e) { S.fill(list, h("div", { class: "card", text: S.err(e) })); }
    }
    async function openCreate() {
      var tz = "+06:00";
      var a = await S.ask({ title: "New tournament", fields: [
        { name: "title_bn", label: "Title (Bangla)", required: true }, { name: "title_en", label: "Title (English)", required: true },
        { name: "player_count", label: "Players per room (4, 10 or 20)", value: "10", required: true },
        { name: "entry_usd", label: "Entry fee $", value: "1.00", required: true }, { name: "prize_usd", label: "Prize pool $", value: "10.00", required: true },
        { name: "kill_usd", label: "Per-kill reward $", value: "0.10", required: true }, { name: "booyah_usd", label: "Booyah reward $", value: "1.00", required: true },
        { name: "starts", label: "Start time (Bangladesh time)", type: "datetime-local", required: true },
        { name: "max_rooms", label: "Max rooms", value: "25", required: true },
        { name: "rules_bn", label: "Rules (Bangla)", type: "textarea" }, { name: "rules_en", label: "Rules (English)", type: "textarea" }], ok: "Create" });
      if (!a) { return; }
      try {
        await S.post("/tournaments", { title_bn: a.title_bn, title_en: a.title_en, player_count: Number(a.player_count), entry_usd: a.entry_usd, prize_usd: a.prize_usd,
          kill_usd: a.kill_usd, booyah_usd: a.booyah_usd, rules_bn: a.rules_bn, rules_en: a.rules_en, max_rooms: Number(a.max_rooms), starts_at: a.starts + ":00" + tz });
        S.toast("Created", "ok"); load();
      } catch (e) { S.toast(S.err(e), "error"); }
    }
    load();
  });

  function detail(root, tid) {
    var box = h("div");
    S.fill(root, [h("div", { class: "row" }, [h("a", { href: "#/tournaments", text: "← Back" }), h("h2", { class: "grow", text: "Tournament " + tid })]), box]);
    async function load() {
      try {
        var all = await S.get("/tournaments"), t = all.items.filter(function (x) { return x.id === tid; })[0];
        if (!t) { S.fill(box, h("div", { class: "card", text: "Not found" })); return; }
        var p = await S.get("/tournaments/" + tid + "/participants");
        var tools = [];
        if (t.status === "upcoming" || t.status === "live") {
          tools.push(h("button", { class: "btn btn--ghost btn--sm", type: "button", text: "Change prices", onclick: async function () {
            var f = [{ name: "prize_usd", label: "Prize pool $", value: S.usdInput(t.prize_cents) }, { name: "kill_usd", label: "Per-kill $", value: S.usdInput(t.kill_cents) }, { name: "booyah_usd", label: "Booyah $", value: S.usdInput(t.booyah_cents) }];
            if (t.status === "upcoming") { f.unshift({ name: "entry_usd", label: "Entry fee $", value: S.usdInput(t.entry_cents) }); }
            var a = await S.ask({ title: "Change prices", text: "Players already joined keep the fee they paid (refunds use that).", fields: f, ok: "Save" });
            if (!a) { return; }
            try { await S.patch("/tournaments/" + tid + "/prices", a); S.toast("Saved", "ok"); load(); } catch (e) { S.toast(S.err(e), "error"); }
          } }));
        }
        if (t.status === "upcoming") { tools.push(statusBtn("Set LIVE", "live")); }
        if (t.status === "live") { tools.push(statusBtn("Mark completed", "completed")); }
        if (t.status === "upcoming" || t.status === "live") {
          tools.push(h("button", { class: "btn btn--bad btn--sm", type: "button", text: "Cancel & refund", onclick: async function () {
            var a = await S.ask({ title: "Cancel tournament", text: "Every joined player is refunded their entry fee.", fields: [{ name: "reason", label: "Reason", required: true }], ok: "Cancel tournament", danger: true });
            if (!a) { return; }
            try { await S.post("/tournaments/" + tid + "/cancel", { reason: a.reason }); S.toast("Cancelled", "ok"); load(); } catch (e) { S.toast(S.err(e), "error"); }
          } }));
        }
        function statusBtn(label, st) {
          return h("button", { class: "btn btn--sm", type: "button", text: label, onclick: async function () {
            try { await S.post("/tournaments/" + tid + "/status", { status: st }); S.toast("Updated", "ok"); load(); } catch (e) { S.toast(S.err(e), "error"); }
          } });
        }
        S.fill(box, [
          h("div", { class: "card" }, [h("div", { class: "row" }, [h("b", { text: t.title_en }), S.badge(t.status)]),
            h("div", { class: "kv" }, ["Starts", S.dt(t.starts_at), "Entry", S.usd(t.entry_cents) + " (" + S.bdt(t.entry_cents) + ")", "Prize pool", S.usd(t.prize_cents),
              "Per kill", S.usd(t.kill_cents), "Booyah", S.usd(t.booyah_cents), "Players/room", String(t.player_count), "Joined", String(t.joined_count)].map(function (x) { return h("span", { text: x }); })),
            t.cancel_reason ? h("div", { class: "hint", text: "Cancel reason: " + t.cancel_reason }) : null, h("div", { class: "row", style: "margin-top:10px" }, tools)]),
          h("h3", { text: "Rooms" }), h("div", {}, p.rooms.map(roomCard)),
          h("h3", { text: "Players (" + p.participants.length + ")" }),
          h("div", { class: "scroll" }, [h("table", {}, [h("tr", {}, ["Room", "Slot", "Player", "FF UID", "FF name", "Status"].map(function (x) { return h("th", { text: x }); }))]
            .concat(p.participants.map(function (r) {
              return h("tr", {}, [h("td", { text: String(r.room_no) }), h("td", { text: String(r.slot_no) }), h("td", { text: (r.player_id || r.uid) + (r.telegram_username ? " @" + r.telegram_username : "") }),
                h("td", { class: "mono", text: r.ff_uid }), h("td", { text: r.ff_name }), h("td", {}, [S.badge(r.status)])]);
            })))])]);
      } catch (e) { S.fill(box, h("div", { class: "card", text: S.err(e) })); }
    }
    function roomCard(r) {
      return h("div", { class: "card" }, [h("div", { class: "row" }, [h("b", { text: "Room " + r.room_no + " · " + r.match_code }), S.badge(r.status), h("span", { class: "hint", text: r.filled + "/" + r.capacity }),
        h("span", { class: "hint", text: r.credentials_set ? "ID/password set · reveals " + S.dt(r.reveal_at) : "ID/password not set" }),
        h("button", { class: "btn btn--ghost btn--sm", type: "button", text: r.credentials_set ? "Change room ID" : "Set room ID", onclick: async function () {
          var a = await S.ask({ title: "Room " + r.room_no + " credentials", text: "Players see these 10 minutes before the start. Stored encrypted.", fields: [{ name: "room_id", label: "Room ID", required: true }, { name: "room_password", label: "Room password", required: true }], ok: "Save" });
          if (!a) { return; }
          try { await S.post("/rooms/" + r.room_code + "/credentials", a); S.toast("Saved", "ok"); load(); } catch (e) { S.toast(S.err(e), "error"); }
        } })])]);
    }
    load();
  }

  // ───────────── result proofs ─────────────
  S.view("proofs", "Result proofs", "proofs.review", function (root) {
    var status = "pending", body = h("div");
    function draw() { S.fill(root, [h("h2", { text: "Result proofs" }), S.tabs([["pending", "Pending"], ["approved", "Approved"], ["rejected", "Rejected"]], status, function (s) { status = s; draw(); }), body]); load(); }
    async function load() {
      S.fill(body, h("div", { class: "hint", text: "Loading…" }));
      try {
        var r = await S.get("/proofs?status=" + status);
        S.fill(body, r.items.length ? r.items.map(card) : h("div", { class: "hint", text: "Nothing here." }));
      } catch (e) { S.fill(body, h("div", { class: "card", text: S.err(e) })); }
    }
    function card(p) {
      var acts = [];
      if (p.status === "pending") {
        var kills = h("input", { type: "number", min: "0", value: String(p.kills || 0), style: "width:90px" }), by = h("input", { type: "checkbox" });
        by.checked = !!p.booyah;
        var ok = h("button", { class: "btn btn--ok btn--sm", type: "button", text: "Approve", onclick: function () {
          S.act(ok, function () { return S.post("/proofs/" + p.id + "/review", { decision: "approve", verified_kills: Number(kills.value), verified_booyah: by.checked }); }, "Approved", load);
        } });
        var no = h("button", { class: "btn btn--bad btn--sm", type: "button", text: "Reject", onclick: async function () {
          var a = await S.ask({ title: "Reject proof", fields: [{ name: "reason", label: "Reason (player sees this)", required: true }], ok: "Reject", danger: true });
          if (!a) { return; }
          S.act(no, function () { return S.post("/proofs/" + p.id + "/review", { decision: "reject", reason: a.reason }); }, "Rejected", load);
        } });
        acts = [h("label", { class: "row" }, [h("span", { text: "Verified kills" }), kills]), h("label", { class: "row" }, [by, h("span", { text: "Booyah" })]), ok, no];
      } else {
        var re = h("button", { class: "btn btn--ghost btn--sm", type: "button", text: "Reopen", onclick: function () { S.act(re, function () { return S.post("/proofs/" + p.id + "/review", { decision: "reopen" }); }, "Reopened", load); } });
        acts = [re];
      }
      return h("div", { class: "card" }, [h("div", { class: "row" }, [h("b", { text: p.match_code }), S.badge(p.status), h("span", { class: "hint", text: p.ff_name + " · UID " + p.ff_uid })]),
        h("div", { class: "hint", text: "Claimed: " + p.kills + " kills" + (p.booyah ? " + Booyah" : "") + " · " + p.result_type }),
        p.image_url ? h("a", { href: p.image_url, target: "_blank", rel: "noopener noreferrer" }, [h("img", { class: "thumb", src: p.thumb_url || p.image_url, alt: "proof", referrerpolicy: "no-referrer" })]) : null,
        h("div", { class: "row", style: "margin-top:8px" }, acts)]);
    }
    draw();
  });
})();

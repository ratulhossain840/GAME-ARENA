// frontend/staff/js/tournaments.js
// Free Fire and Ludo King matches in two separate pages: create, change time/prices, room ID, start, finish, delete; and result proof review.
(function () {
  "use strict";
  var S = window.S, h = S.h;
  var ST_BN = { upcoming: "আসন্ন", live: "চলমান", completed: "শেষ হয়েছে", cancelled: "বাতিল", all: "সব" };
  var GAME_BN = { ludo: "🎲 লুডু কিং", freefire: "🔥 ফ্রি ফায়ার" };

  function guide(title, lines) {
    return h("div", { class: "card", style: "border-left:4px solid #f5a623;background:rgba(245,166,35,.08)" },
      [h("b", { text: "📌 " + title })].concat(lines.map(function (l) { return h("div", { class: "hint", style: "margin-top:6px;line-height:1.5", text: l }); })));
  }
  function gameOf(t) { return t.game_id || "freefire"; }
  function dhakaLocal(iso) { return new Date(new Date(iso).getTime() + 6 * 3600 * 1000).toISOString().slice(0, 16); }
  function nextFriday8pm() {
    var d = new Date(), add = (5 - d.getDay() + 7) % 7;
    if (add === 0 && d.getHours() >= 19) { add = 7; }
    d.setDate(d.getDate() + add);
    var p = function (n) { return (n < 10 ? "0" : "") + n; };
    return d.getFullYear() + "-" + p(d.getMonth() + 1) + "-" + p(d.getDate()) + "T20:00";
  }

  // Old links (#/tournaments, #/tournaments/T00001) are sent to the right game page.
  S.view("tournaments", "Tournaments", "tournaments.read", function (root, args) {
    S.fill(root, h("div", { class: "hint", text: "লোড হচ্ছে…" }));
    if (!args[0]) { location.replace("#/freefire"); return; }
    S.get("/tournaments").then(function (r) {
      var t = r.items.filter(function (x) { return x.id === args[0]; })[0];
      location.replace("#/" + (t ? gameOf(t) : "freefire") + "/" + args[0]);
    }).catch(function (e) { S.fill(root, h("div", { class: "card", text: S.err(e) })); });
  });
  S.view("freefire", "🔥 ফ্রি ফায়ার ম্যাচ", "tournaments.read", function (root, args) { return args[0] ? detail(root, args[0], "freefire") : list(root, "freefire"); });
  S.view("ludo", "🎲 লুডু ম্যাচ", "tournaments.read", function (root, args) { return args[0] ? detail(root, args[0], "ludo") : list(root, "ludo"); });

  // ───────────── list of one game ─────────────
  function list(root, game) {
    var lu = game === "ludo", box = h("div"), tabsBox = h("div"), bar = h("div"), all = [], picked = {};
    var key = "tStatus_" + game, fStatus = S[key] || "upcoming";
    var mgr = S.can("tournaments.manage");
    S.fill(root, [guideFor(), S.can("tournaments.create") ? createButtons() : null, tabsBox, bar, box]);

    function guideFor() {
      return guide("এই পেজে কী করবেন (" + (lu ? "লুডু" : "ফ্রি ফায়ার") + ")", [
        "১) উপরের সবুজ বাটনে চাপ দিয়ে নতুন ম্যাচ বানান। বানানোর সময় সময়, ফি আর পুরস্কার দিন।",
        "২) ম্যাচের আইডি (যেমন T00012) চাপ দিন। ভিতরে গিয়ে ধাপে ধাপে করবেন: রুম আইডি দিন → ম্যাচ শুরু করুন → ম্যাচ শেষ করুন। প্রতি ধাপে ভিতরে লেখা থাকবে কী করবেন।",
        "৩) সময় বদলাতে হলে ম্যাচের ভিতরে ✏️ এডিট চাপুন (আরও প্লেয়ারের জন্য অপেক্ষা করতে চাইলে সময় বাড়ান)।",
        "৪) শেষ হওয়া ম্যাচ নিচের \"শেষ হয়েছে\" ট্যাবে আলাদা থাকে। দরকার না হলে ডিলেট করে দিন। ডিলেটে শুধু ম্যাচই মুছে যায়, কারো ব্যালেন্স বদলায় না।"]);
    }
    function createButtons() {
      var b = lu ? [h("button", { class: "btn", type: "button", text: "🎲 লুডু ম্যাচ (১টি)", onclick: function () { openLudo(false); } }),
        h("button", { class: "btn btn--ghost", type: "button", text: "🎲 অনেকগুলো একসাথে", onclick: function () { openLudo(true); } })]
        : [h("button", { class: "btn", type: "button", text: "+ ফ্রি ফায়ার ম্যাচ", onclick: function () { openCreate(false); } }),
          h("button", { class: "btn btn--ghost", type: "button", text: "ফ্রি শুক্রবার টুর্নামেন্ট", onclick: function () { openCreate(true); } })];
      return h("div", { class: "row", style: "margin:10px 0" }, b);
    }
    function mine() { return all.filter(function (t) { return gameOf(t) === game; }); }
    function shown() { return mine().filter(function (t) { return fStatus === "all" || t.status === fStatus; }); }
    function drawTabs() {
      var counts = {}; mine().forEach(function (t) { counts[t.status] = (counts[t.status] || 0) + 1; });
      S.fill(tabsBox, S.tabs(["upcoming", "live", "completed", "cancelled", "all"].map(function (k) { return [k, ST_BN[k] + (k !== "all" && counts[k] ? " (" + counts[k] + ")" : "")]; }), fStatus, function (st) { fStatus = S[key] = st; picked = {}; drawTabs(); draw(); }));
    }
    function pickedIds() { return Object.keys(picked).filter(function (k) { return picked[k]; }); }
    function drawBar(rows) {
      if (!mgr || !rows.length) { S.fill(bar, null); return; }
      var n = pickedIds().length;
      var selAll = h("button", { class: "btn btn--ghost btn--sm", type: "button", text: n === rows.length ? "☐ কোনোটাই না" : "☑ সব সিলেক্ট", onclick: function () {
        var on = n !== rows.length; picked = {}; if (on) { rows.forEach(function (t) { picked[t.id] = true; }); } draw(); } });
      var del = h("button", { class: "btn btn--bad btn--sm", type: "button", text: "🗑 সিলেক্ট করা " + n + "টি ডিলেট", disabled: n ? null : "disabled", onclick: function () { doDelete(pickedIds()); } });
      var delAll = h("button", { class: "btn btn--bad btn--sm", type: "button", text: "🗑 এই ট্যাবের সব " + rows.length + "টি ডিলেট", onclick: function () { doDelete(rows.map(function (t) { return t.id; })); } });
      S.fill(bar, h("div", { class: "row", style: "margin:8px 0" }, [selAll, del, delAll]));
    }
    async function doDelete(ids) {
      if (!ids.length) { return; }
      var a = await S.ask({ title: ids.length + "টি ম্যাচ চিরতরে ডিলেট", danger: true, ok: "হ্যাঁ, ডিলেট করুন",
        text: "ম্যাচ, তার রুম ও জয়েনের তালিকা মুছে যাবে এবং প্লেয়াররা আর দেখতে পাবে না। কারো ব্যালেন্স বাড়বে বা কমবে না, লেনদেনের হিসাব যেমন আছে তেমনই থাকবে। আর ফিরিয়ে আনা যাবে না।",
        fields: [{ name: "sure", label: "নিশ্চিত হতে লিখুন: ডিলেট", required: true }] });
      if (!a) { return; }
      if (String(a.sure).trim() !== "ডিলেট") { S.toast("\"ডিলেট\" লিখলে তবেই মুছবে", "error"); return; }
      try {
        var r = await S.post("/tournaments/delete-many", { ids: ids, force: false });
        if (r.blocked && r.blocked.length) {
          var c = await S.ask({ title: r.blocked.length + "টি ম্যাচে প্লেয়ার টাকা দিয়ে জয়েন করেছে", danger: true, ok: "তবুও ডিলেট করুন",
            text: "এই ম্যাচগুলো (" + r.blocked.map(function (b) { return b.id + " — " + b.players + " জন"; }).join(", ") + ") এখনো শেষ হয়নি। ডিলেট করলে প্লেয়ারদের ফি ফেরত যাবে না। ফি ফেরত দিতে চাইলে বাতিল করুন → \"বাতিল ও ফি ফেরত\", তারপর ডিলেট করুন।", fields: [] });
          if (c) {
            var r2 = await S.post("/tournaments/delete-many", { ids: r.blocked.map(function (b) { return b.id; }), force: true });
            r.deleted = (r.deleted || []).concat(r2.deleted || []);
          }
        }
        S.toast((r.deleted || []).length + "টি ম্যাচ ডিলেট হয়েছে", "ok"); picked = {}; load();
      } catch (e) { S.toast(S.err(e), "error"); }
    }
    function draw() {
      var rows = shown();
      rows.sort(function (x, y) { return fStatus === "upcoming" ? String(x.starts_at).localeCompare(String(y.starts_at)) : String(y.starts_at).localeCompare(String(x.starts_at)); });
      drawBar(rows);
      S.fill(box, rows.length ? h("div", { class: "scroll" }, [h("table", {}, [h("tr", {}, [mgr ? h("th", { text: "" }) : null].concat(["আইডি", "নাম", "অবস্থা", "জয়েন", "ফি", "পুরস্কার", "শুরু"].map(function (x) { return h("th", { text: x }); })))]
        .concat(rows.map(function (t) {
          var cb = mgr ? h("td", {}, [h("input", { type: "checkbox", checked: picked[t.id] ? "checked" : null, onchange: function (ev) { picked[t.id] = ev.target.checked; drawBar(rows); } })]) : null;
          return h("tr", {}, [cb, h("td", {}, [h("a", { href: "#/" + game + "/" + t.id, text: t.id })]), h("td", { text: t.title_bn || t.title_en }), h("td", {}, [S.badge(t.status, ST_BN[t.status])]),
            h("td", { text: t.joined_count + "/" + t.player_count + (lu ? "" : " (প্রতি রুমে)") }), h("td", { text: S.usd(t.entry_cents) }), h("td", { text: S.usd(lu ? (t.booyah_cents || t.prize_cents) : t.prize_cents) }), h("td", { text: S.dt(t.starts_at) })]);
        })))]) : h("div", { class: "hint", style: "padding:14px", text: "এই ট্যাবে কোনো ম্যাচ নেই।" }));
    }
    async function load() {
      S.fill(box, h("div", { class: "hint", text: "লোড হচ্ছে…" }));
      try { var r = await S.get("/tournaments"); all = r.items; drawTabs(); draw(); } catch (e) { S.fill(box, h("div", { class: "card", text: S.err(e) })); }
    }
    async function openLudo(many) {
      var tz = "+06:00";
      var base = [{ name: "title_bn", label: "Title (Bangla)", value: "লুডু কিং ম্যাচ", required: true }, { name: "title_en", label: "Title (English)", value: "Ludo King Match", required: true }];
      var money = [{ name: "entry_usd", label: "জয়েন ফি ($) — ৳১০০ = 0.77", value: "0.77", required: true, hint: "১ ডলার = ১৩০ টাকা। ১০০ টাকা ঠিক সেন্টে হয় না, তাই 0.77 ডলার (≈ ৳১০০.১০) রাখা হয়েছে। অ্যাপে প্লেয়ার ৳১০০ দেখবে।" },
        { name: "prize_usd", label: "প্রথম স্থানের পুরস্কার ($) — ৳৩০০ = 2.31", value: "2.31", required: true, hint: "শুধু বিজয়ী এটি পাবে, বাকিরা কিছু পাবে না। ২.৩১ ডলার ≈ ৳৩০০.৩০, অ্যাপে ৳৩০০ দেখাবে।" }];
      var rules = [{ name: "rules_bn", label: "Rules (Bangla)", type: "textarea", hint: "লুডুর সাধারণ নিয়ম Settings থেকে নিজে যুক্ত হয়। শুধু বিশেষ নিয়ম থাকলে লিখুন।" }, { name: "rules_en", label: "Rules (English)", type: "textarea" }];
      var fields = many
        ? base.concat([{ name: "count", label: "কয়টি ম্যাচ বানাবেন (সর্বোচ্চ ৬০)", value: "50", required: true },
            { name: "starts", label: "প্রথম ম্যাচের সময় (বাংলাদেশ সময়)", type: "datetime-local", required: true },
            { name: "interval", label: "প্রতি ম্যাচের মধ্যে কত মিনিট ব্যবধান", value: "15", required: true, hint: "যেমন ১৫ দিলে ম্যাচগুলো ১৫ মিনিট পরপর হবে।" }]).concat(money, rules)
        : base.concat([{ name: "starts", label: "শুরুর সময় (বাংলাদেশ সময়)", type: "datetime-local", required: true, hint: "পরে দরকার হলে ✏️ এডিট থেকে সময় বদলাতে পারবেন।" }], money, rules);
      var a = await S.ask({ title: many ? "লুডু কিং: অনেকগুলো ম্যাচ একসাথে" : "লুডু কিং ম্যাচ",
        text: "প্রতি ম্যাচে ৪ জন, একটি রুম। ম্যাচ বানানোর পরই ম্যাচের ভিতরে রুম আইডি দিতে পারবেন (শুরুর ৫-১০ মিনিট আগে দিলেই চলে)। পাসওয়ার্ড লাগে না।", fields: fields, ok: "বানান" });
      if (!a) { return; }
      try {
        if (many) {
          var r = await S.post("/tournaments/bulk", { title_bn: a.title_bn, title_en: a.title_en, entry_usd: a.entry_usd, prize_usd: a.prize_usd, rules_bn: a.rules_bn, rules_en: a.rules_en,
            count: Number(a.count), interval_minutes: Number(a.interval), starts_at: a.starts + ":00" + tz });
          S.toast(r.created.length + "টি ম্যাচ তৈরি হয়েছে" + (r.stopped_because ? " (থেমে গেছে: " + r.stopped_because + ")" : ""), r.stopped_because ? "error" : "ok");
        } else {
          var one = await S.post("/tournaments", { game_id: "ludo", title_bn: a.title_bn, title_en: a.title_en, player_count: 4, entry_usd: a.entry_usd, prize_usd: a.prize_usd, kill_usd: "0", booyah_usd: a.prize_usd,
            rules_bn: a.rules_bn, rules_en: a.rules_en, max_rooms: 1, starts_at: a.starts + ":00" + tz });
          S.toast("ম্যাচ তৈরি হয়েছে। এবার রুম আইডি দিন।", "ok");
          if (one && one.id) { location.hash = "#/ludo/" + one.id; return; }
        }
        load();
      } catch (e) { S.toast(S.err(e), "error"); }
    }
    async function openCreate(isFriday) {
      var tz = "+06:00", F = isFriday;
      var a = await S.ask({ title: F ? "ফ্রি শুক্রবার টুর্নামেন্ট" : "নতুন ফ্রি ফায়ার ম্যাচ",
        text: F ? "জয়েন ফি ০। শুধু তারাই জয়েন করতে পারবে যারা আগে অন্তত একবার টাকা দিয়ে কোনো ম্যাচে জয়েন করেছে। কিলের পুরস্কার নেই, শুধু বুইয়া জিতলে পুরস্কার।" : "সব টাকার অঙ্ক ডলারে লিখুন (১ ডলার = ১৩০ টাকা)।", fields: [
        { name: "title_bn", label: "Title (Bangla)", value: F ? "ফ্রি শুক্রবার টুর্নামেন্ট" : "", required: true }, { name: "title_en", label: "Title (English)", value: F ? "Free Friday Tournament" : "", required: true },
        { name: "player_count", label: "প্রতি রুমে কত জন প্লেয়ার (২ থেকে ১০০)", value: F ? "50" : "10", required: true },
        { name: "entry_usd", label: "জয়েন ফি ($)", value: F ? "0" : "1.00", required: true }, { name: "prize_usd", label: "মোট পুরস্কার ($)", value: F ? "1.00" : "10.00", required: true },
        { name: "kill_usd", label: "প্রতি কিলে পুরস্কার ($)", value: F ? "0" : "0.10", required: true }, { name: "booyah_usd", label: "বুইয়া পুরস্কার ($)", value: "1.00", required: true },
        { name: "starts", label: "শুরুর সময় (বাংলাদেশ সময়)", type: "datetime-local", value: F ? nextFriday8pm() : "", required: true, hint: "পরে ✏️ এডিট থেকে সময় বদলাতে পারবেন।" },
        { name: "max_rooms", label: "সর্বোচ্চ রুম", value: F ? "1" : "25", hint: "প্রতি রুমে যত জন, ততজন করে নতুন রুম খুলবে। ফ্রি শুক্রবারে ১টি রুম যথেষ্ট।", required: true },
        { name: "rules_bn", label: "Rules (Bangla)", type: "textarea", hint: "সাধারণ নিয়ম Settings থেকে সব ম্যাচে নিজে যুক্ত হয়। শুধু এই ম্যাচের বিশেষ নিয়ম এখানে লিখুন।" }, { name: "rules_en", label: "Rules (English)", type: "textarea" }], ok: "বানান" });
      if (!a) { return; }
      try {
        var one = await S.post("/tournaments", { title_bn: a.title_bn, title_en: a.title_en, player_count: Number(a.player_count), entry_usd: a.entry_usd, prize_usd: a.prize_usd,
          kill_usd: a.kill_usd, booyah_usd: a.booyah_usd, rules_bn: a.rules_bn, rules_en: a.rules_en, max_rooms: Number(a.max_rooms), starts_at: a.starts + ":00" + tz });
        S.toast("ম্যাচ তৈরি হয়েছে। এবার রুম আইডি ও পাসওয়ার্ড দিন।", "ok");
        if (one && one.id) { location.hash = "#/freefire/" + one.id; return; }
        load();
      } catch (e) { S.toast(S.err(e), "error"); }
    }
    load();
  }

  // ───────────── one match ─────────────
  function detail(root, tid, game) {
    var box = h("div");
    S.fill(root, [h("div", { class: "row" }, [h("a", { href: "#/" + game, text: "← সব ম্যাচ" }), h("h2", { class: "grow", text: "ম্যাচ " + tid })]), box]);
    async function load() {
      try {
        var all = await S.get("/tournaments"), t = all.items.filter(function (x) { return x.id === tid; })[0];
        if (!t) { S.fill(box, h("div", { class: "card", text: "ম্যাচটি পাওয়া যায়নি (হয়তো ডিলেট হয়েছে)।" })); return; }
        if (gameOf(t) !== game) { location.replace("#/" + gameOf(t) + "/" + tid); return; }
        var p = await S.get("/tournaments/" + tid + "/participants");
        var lu = game === "ludo", mgr = S.can("tournaments.manage"), canRoom = S.can("rooms.manage");
        var rooms = p.rooms || [];
        var needCreds = rooms.filter(function (r) { return r.filled > 0 && !r.credentials_set; });
        var anyCred = rooms.some(function (r) { return r.credentials_set; });
        var credsOk = needCreds.length === 0 && (t.joined_count > 0 || anyCred);
        var what = lu ? "রুম আইডি" : "রুম আইডি ও পাসওয়ার্ড";
        var tools = [];

        // ----- step guide, depends on the state -----
        var g;
        if (t.status === "upcoming") {
          g = guide("এখন কী করবেন", [
            "ধাপ ১ — " + what + " দিন: নিচে \"রুম\" অংশে বাটন আছে। " + (lu ? "লুডু কিং গেমে রুম বানিয়ে তার আইডি লিখুন। (পাসওয়ার্ড লাগে না। শুরুর ৫-১০ মিনিট আগে দিলেই চলে।)" : "Free Fire গেমে কাস্টম রুম বানিয়ে তার আইডি ও পাসওয়ার্ড লিখুন।") + " ম্যাচ বানানোর পর থেকে শুরুর আগে যেকোনো সময় দিতে বা বদলাতে পারবেন। ম্যাচ শুরু না করা পর্যন্ত প্লেয়াররা এটা দেখতে পাবে না।",
            "ধাপ ২ — ম্যাচ শুরু করুন: যখন চান (সময়ের আগেও) \"▶ ম্যাচ শুরু করুন\" চাপুন। জয়েন করা সবার কাছে নোটিফিকেশন যাবে: \"ম্যাচ শুরু হয়েছে, " + what + " কপি করে ম্যাচে জয়েন করুন\" এবং তারা অ্যাপে " + what + " দেখতে পাবে। " + what + " না দিলে বাটনটি কাজ করবে না।",
            "আরও প্লেয়ারের জন্য অপেক্ষা করতে চান? ✏️ এডিট চেপে শুরুর সময় পরে করে দিন। জয়েন করা প্লেয়াররা নতুন সময় নোটিফিকেশনে জানবে। (নতুন সময় এখন থেকে অন্তত ৫ মিনিট পরে হতে হবে।)",
            "ম্যাচ না করলে \"বাতিল ও ফি ফেরত\" চাপুন, সবার টাকা ফেরত যাবে। শুধু তালিকা থেকে সরাতে চাইলে \"ডিলেট\" (এতে কারো টাকা ফেরত যায় না)।"]);
        } else if (t.status === "live") {
          g = guide("ম্যাচ চলছে — এখন কী করবেন", [
            "প্লেয়াররা " + what + " দেখে ম্যাচে ঢুকছে। " + what + " ভুল হলে নিচে \"রুম\" অংশ থেকে বদলান, প্লেয়ারদের নতুন নোটিফিকেশন যাবে।",
            "খেলা শেষ হলে \"⏹ ম্যাচ শেষ করুন\" চাপুন। সবার কাছে নোটিফিকেশন যাবে: ম্যাচ শেষ, ২০ মিনিটের মধ্যে " + (lu ? "বিজয়ী হওয়ার স্ক্রিনশট" : "কিল/বুইয়ার প্রমাণ (স্ক্রিনশট)") + " দিন।"]);
        } else if (t.status === "completed") {
          g = guide("ম্যাচ শেষ — এখন কী করবেন", [
            "প্লেয়াররা ২০ মিনিটের মধ্যে প্রমাণ জমা দেবে। বাঁ মেনুর \"রেজাল্ট প্রুফ\" পেজে গিয়ে ছবি দেখে অ্যাপ্রুভ করলে পুরস্কার ব্যালেন্সে যাবে।",
            "সব প্রুফ দেখা শেষ হলে চাইলে এই ম্যাচ ডিলেট করতে পারেন। ডিলেটে কারো ব্যালেন্স বদলায় না।"]);
        } else {
          g = guide("ম্যাচ বাতিল হয়েছে", ["প্লেয়ারদের ফি ফেরত দেওয়া হয়েছে। তালিকা পরিষ্কার রাখতে চাইলে ডিলেট করতে পারেন। ডিলেটে কারো ব্যালেন্স বদলায় না।"]);
        }

        // ----- buttons -----
        if (mgr && t.status === "upcoming") { tools.push(h("button", { class: "btn btn--ghost btn--sm", type: "button", text: "✏️ এডিট (সময়, ফি, পুরস্কার)", onclick: function () { openEdit(t); } })); }
        if (mgr && t.status === "upcoming") {
          var go = h("button", { class: "btn btn--ok", type: "button", text: "▶ ম্যাচ শুরু করুন", onclick: async function () {
            if (!credsOk) { S.toast("আগে নিচে \"রুম\" অংশ থেকে " + what + " দিন, তারপর ম্যাচ শুরু করুন।", "error"); return; }
            var a = await S.ask({ title: "ম্যাচ শুরু করবেন?", text: "জয়েন করা " + t.joined_count + " জনের কাছে নোটিফিকেশন যাবে এবং তারা " + what + " দেখতে পাবে। শুরু করার পর আর সময়/ফি বদলানো যাবে না।", fields: [], ok: "হ্যাঁ, শুরু করুন" });
            if (!a) { return; }
            S.act(go, function () { return S.post("/tournaments/" + tid + "/status", { status: "live" }); }, "ম্যাচ শুরু হয়েছে, প্লেয়ারদের জানানো হয়েছে", load);
          } });
          tools.push(go);
        }
        if (mgr && t.status === "live") {
          var fin = h("button", { class: "btn btn--ok", type: "button", text: "⏹ ম্যাচ শেষ করুন", onclick: async function () {
            var a = await S.ask({ title: "ম্যাচ শেষ করবেন?", text: "সবার কাছে নোটিফিকেশন যাবে: ২০ মিনিটের মধ্যে প্রমাণ (স্ক্রিনশট) দিন। খেলা সত্যিই শেষ হলে তবেই চাপুন।", fields: [], ok: "হ্যাঁ, শেষ করুন" });
            if (!a) { return; }
            S.act(fin, function () { return S.post("/tournaments/" + tid + "/status", { status: "completed" }); }, "ম্যাচ শেষ, প্লেয়ারদের প্রমাণ দিতে বলা হয়েছে", load);
          } });
          tools.push(fin);
        }
        if (mgr && (t.status === "upcoming" || t.status === "live")) {
          tools.push(h("button", { class: "btn btn--bad btn--sm", type: "button", text: "বাতিল ও ফি ফেরত", onclick: async function () {
            var a = await S.ask({ title: "ম্যাচ বাতিল", text: "জয়েন করা প্রত্যেকে তার ফি ফেরত পাবে।", fields: [{ name: "reason", label: "কারণ (প্লেয়াররা দেখবে)", required: true }], ok: "বাতিল করুন", danger: true });
            if (!a) { return; }
            try { await S.post("/tournaments/" + tid + "/cancel", { reason: a.reason }); S.toast("বাতিল হয়েছে", "ok"); load(); } catch (e) { S.toast(S.err(e), "error"); }
          } }));
        }
        if (t.status === "completed") { tools.push(h("a", { class: "btn btn--sm", href: "#/proofs", text: "রেজাল্ট প্রুফ দেখুন" })); }
        if (mgr) {
          tools.push(h("button", { class: "btn btn--bad btn--sm", type: "button", text: "🗑 ডিলেট", onclick: async function () {
            var a = await S.ask({ title: "ম্যাচ " + tid + " চিরতরে ডিলেট", danger: true, ok: "ডিলেট করুন",
              text: "শুধু এই ম্যাচ, তার রুম ও জয়েনের তালিকা মুছবে। কারো ব্যালেন্স বাড়বে বা কমবে না। প্লেয়াররা আর এটি দেখবে না। ফিরিয়ে আনা যাবে না।" + ((t.status === "upcoming" || t.status === "live") && t.joined_count && t.entry_cents > 0 ? " ⚠️ প্লেয়াররা টাকা দিয়ে জয়েন করে থাকলে সিস্টেম ডিলেট করতে দেবে না; আগে \"বাতিল ও ফি ফেরত\" করুন।" : ""), fields: [] });
            if (!a) { return; }
            try {
              var r = await S.post("/tournaments/delete-many", { ids: [tid], force: false });
              if (r.blocked && r.blocked.length) { S.toast("এই ম্যাচে টাকা দিয়ে জয়েন আছে। আগে বাতিল ও ফি ফেরত দিন।", "error"); return; }
              S.toast("ডিলেট হয়েছে", "ok"); location.hash = "#/" + game;
            } catch (e) { S.toast(S.err(e), "error"); }
          } }));
        }

        S.fill(box, [g,
          h("div", { class: "card" }, [h("div", { class: "row" }, [h("b", { text: t.title_bn || t.title_en }), S.badge(t.status, ST_BN[t.status]), h("span", { class: "hint", text: GAME_BN[game] })]),
            h("div", { class: "kv" }, (lu
              ? ["শুরু", S.dt(t.starts_at), "জয়েন ফি", S.usd(t.entry_cents) + " (" + S.bdt(t.entry_cents) + ")", "প্রথম স্থানের পুরস্কার", S.usd(t.booyah_cents || t.prize_cents) + " (" + S.bdt(t.booyah_cents || t.prize_cents) + ")", "জয়েন", t.joined_count + "/" + t.player_count]
              : ["শুরু", S.dt(t.starts_at), "জয়েন ফি", S.usd(t.entry_cents) + " (" + S.bdt(t.entry_cents) + ")", "মোট পুরস্কার", S.usd(t.prize_cents),
                "প্রতি কিলে", S.usd(t.kill_cents), "বুইয়া", S.usd(t.booyah_cents), "প্রতি রুমে", String(t.player_count), "মোট জয়েন", String(t.joined_count)]).map(function (x) { return h("span", { text: x }); })),
            t.cancel_reason ? h("div", { class: "hint", text: "বাতিলের কারণ: " + t.cancel_reason }) : null, h("div", { class: "row", style: "margin-top:10px" }, tools)]),
          h("h3", { text: "রুম — " + what }), h("div", {}, rooms.map(function (r) { return roomCard(r, t, canRoom, what); })),
          p.participants.length ? h("h3", { text: "জয়েন করা প্লেয়ার (" + p.participants.length + ")" }) : h("div", { class: "hint", text: "এখনো কেউ জয়েন করেনি।" }),
          p.participants.length ? h("div", { class: "scroll" }, [h("table", {}, [h("tr", {}, ["রুম", "স্লট", "প্লেয়ার", lu ? "Telegram" : "FF UID", lu ? "গেমের নাম" : "FF নাম", "অবস্থা"].map(function (x) { return h("th", { text: x }); }))]
            .concat(p.participants.map(function (r) {
              return h("tr", {}, [h("td", { text: String(r.room_no) }), h("td", { text: String(r.slot_no) }), h("td", { text: (r.player_id || r.uid) + (r.telegram_username ? " @" + r.telegram_username : "") }),
                h("td", { class: "mono", text: r.ff_uid || "—" }), h("td", { text: r.ff_name || r.telegram_name || "—" }), h("td", {}, [S.badge(r.status)])]);
            })))]) : null]);
      } catch (e) { S.fill(box, h("div", { class: "card", text: S.err(e) })); }
    }
    async function openEdit(t) {
      var lu = game === "ludo", fresh = !t.joined_count;
      var f = [{ name: "title_bn", label: "নাম (বাংলা)", value: t.title_bn || "" }, { name: "title_en", label: "নাম (English)", value: t.title_en || "" },
        { name: "starts", label: "শুরুর সময় (বাংলাদেশ সময়)", type: "datetime-local", value: dhakaLocal(t.starts_at), hint: "আরও প্লেয়ারের জন্য অপেক্ষা করতে চাইলে সময় পরে করুন। জয়েন করা প্লেয়াররা নোটিফিকেশনে নতুন সময় জানবে। নতুন সময় এখন থেকে অন্তত ৫ মিনিট পরে হতে হবে।" },
        { name: "entry_usd", label: "জয়েন ফি ($)", value: S.usdInput(t.entry_cents), hint: lu ? "৳১০০ = 0.77। যারা আগে জয়েন করেছে তারা যা দিয়েছে সেটাই ফেরত পাবে।" : "যারা আগে জয়েন করেছে তারা যা দিয়েছে সেটাই ফেরত পাবে।" }];
      if (lu) { f.push({ name: "prize_usd", label: "প্রথম স্থানের পুরস্কার ($)", value: S.usdInput(t.booyah_cents || t.prize_cents), hint: "৳৩০০ = 2.31" }); }
      else {
        f.push({ name: "prize_usd", label: "মোট পুরস্কার ($)", value: S.usdInput(t.prize_cents) }, { name: "kill_usd", label: "প্রতি কিল ($)", value: S.usdInput(t.kill_cents) }, { name: "booyah_usd", label: "বুইয়া ($)", value: S.usdInput(t.booyah_cents) });
        if (fresh) { f.push({ name: "player_count", label: "প্রতি রুমে প্লেয়ার", value: String(t.player_count) }, { name: "max_rooms", label: "সর্বোচ্চ রুম", value: String(t.max_rooms || 1) }); }
      }
      f.push({ name: "rules_bn", label: "বিশেষ নিয়ম (বাংলা)", type: "textarea", value: t.rules_bn || "" }, { name: "rules_en", label: "Special rules (English)", type: "textarea", value: t.rules_en || "" });
      var a = await S.ask({ title: "ম্যাচ এডিট — " + t.id, text: "ম্যাচ শুরু করার আগ পর্যন্ত সময়, ফি, পুরস্কার সবই বদলানো যাবে।" + (fresh ? "" : " কেউ জয়েন করে ফেলেছে, তাই প্লেয়ার/রুম সংখ্যা বদলানো যাবে না।"), fields: f, ok: "সেভ করুন" });
      if (!a) { return; }
      var body = {};
      ["title_bn", "title_en", "rules_bn", "rules_en"].forEach(function (k) { if (a[k] !== undefined && a[k] !== (t[k] || "")) { body[k] = a[k]; } });
      if (a.starts && a.starts !== dhakaLocal(t.starts_at)) { body.starts_at = a.starts + ":00+06:00"; }
      var money = { entry_usd: t.entry_cents, prize_usd: lu ? (t.booyah_cents || t.prize_cents) : t.prize_cents, kill_usd: t.kill_cents, booyah_usd: t.booyah_cents };
      Object.keys(money).forEach(function (k) { if (a[k] !== undefined && a[k] !== S.usdInput(money[k])) { body[k] = a[k]; } });
      if (a.player_count !== undefined && Number(a.player_count) !== t.player_count) { body.player_count = Number(a.player_count); }
      if (a.max_rooms !== undefined && Number(a.max_rooms) !== (t.max_rooms || 1)) { body.max_rooms = Number(a.max_rooms); }
      if (!Object.keys(body).length) { S.toast("কিছু বদলায়নি", "error"); return; }
      try { await S.patch("/tournaments/" + t.id, body); S.toast("সেভ হয়েছে", "ok"); load(); } catch (e) { S.toast(S.err(e), "error"); }
    }
    function roomCard(r, t, canRoom, what) {
      var lu = r.game_id === "ludo" || game === "ludo", editable = t.status === "upcoming" || t.status === "live";
      var btn = canRoom && editable ? h("button", { class: "btn btn--sm", type: "button", text: r.credentials_set ? "✏️ " + what + " বদলান" : "➕ " + what + " দিন", onclick: async function () {
        var a = await S.ask({ title: "রুম " + r.room_no + " — " + what, text: (lu ? "লুডু কিং গেমের রুম আইডি লিখুন। পাসওয়ার্ড লাগে না। " : "Free Fire কাস্টম রুমের আইডি ও পাসওয়ার্ড লিখুন। ") + (t.status === "live" ? "ম্যাচ চলছে, তাই বদলালে প্লেয়ারদের নতুন নোটিফিকেশন যাবে।" : "ম্যাচ শুরু করুন না চাপা পর্যন্ত প্লেয়াররা এটা দেখবে না। এনক্রিপ্ট করে রাখা হয়।"),
          fields: lu ? [{ name: "room_id", label: "রুম আইডি", required: true }] : [{ name: "room_id", label: "রুম আইডি", required: true }, { name: "room_password", label: "রুম পাসওয়ার্ড", required: true }], ok: "সেভ" });
        if (!a) { return; }
        try { await S.post("/rooms/" + r.room_code + "/credentials", a); S.toast("সেভ হয়েছে", "ok"); load(); } catch (e) { S.toast(S.err(e), "error"); }
      } }) : null;
      return h("div", { class: "card" }, [h("div", { class: "row" }, [h("b", { text: "রুম " + r.room_no + " · " + r.match_code }), S.badge(r.status), h("span", { class: "hint", text: r.filled + "/" + r.capacity + " জন" }),
        h("span", { class: "hint", text: r.credentials_set ? "✔ " + what + " দেওয়া আছে" : "⚠️ " + what + " এখনো দেওয়া হয়নি" }), btn])]);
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
      var lu = p.game_id === "ludo";
      if (p.status === "pending" && lu) {
        var okl = h("button", { class: "btn btn--ok btn--sm", type: "button", text: "বিজয়ী নিশ্চিত করুন (পুরস্কার দিন)", onclick: function () {
          S.act(okl, function () { return S.post("/proofs/" + p.id + "/review", { decision: "approve", verified_kills: 0, verified_booyah: true }); }, "Approved", load);
        } });
        var nol = h("button", { class: "btn btn--bad btn--sm", type: "button", text: "Reject", onclick: async function () {
          var a = await S.ask({ title: "Reject proof", fields: [{ name: "reason", label: "Reason (player sees this)", required: true }], ok: "Reject", danger: true });
          if (!a) { return; }
          S.act(nol, function () { return S.post("/proofs/" + p.id + "/review", { decision: "reject", reason: a.reason }); }, "Rejected", load);
        } });
        acts = [okl, nol];
      } else if (p.status === "pending") {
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
      return h("div", { class: "card" }, [h("div", { class: "row" }, [h("b", { text: p.match_code }), S.badge(p.status), h("span", { class: "hint", text: lu ? "🎲 লুডু · " + (p.ff_name || "") + " · " + p.player_id : "🔥 " + p.ff_name + " · UID " + p.ff_uid })]),
        h("div", { class: "hint", text: lu ? "দাবি: এই ম্যাচের বিজয়ী। স্কিনশটে আসল জয় ও ম্যাচ মিলিয়ে দেখুন। একটি ম্যাচে শুধু একজনকে পুরস্কার দেওয়া যাবে।" : "Claimed: " + p.kills + " kills" + (p.booyah ? " + Booyah" : "") + " · " + p.result_type }),
        p.image_url ? h("div", {}, [h("img", { class: "thumb", src: p.thumb_url || p.image_url, alt: "proof", referrerpolicy: "no-referrer", style: "cursor:zoom-in", onclick: function () { S.lightbox(p.image_url); } }),
          h("button", { class: "btn btn--ghost btn--sm", type: "button", text: "🔍 বড় করে দেখুন", onclick: function () { S.lightbox(p.image_url); } })]) : h("div", { class: "hint", text: "ছবি পাওয়া যায়নি।" }),
        h("div", { class: "row", style: "margin-top:8px" }, acts)]);
    }
    draw();
  });
})();

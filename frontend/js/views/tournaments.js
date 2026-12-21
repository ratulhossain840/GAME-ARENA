// frontend/js/views/tournaments.js
// Free Fire and Ludo King tournaments: list (one game at a time), details, join, room details, result screenshot.
// Free Fire joins with a typed UID; Ludo has no UID (the Telegram identity is used) and no room password.
(function () {
  "use strict";

  var h = GA.h, t = I18N.t;

  I18N.add({
    bn: {
      "tour.title": "টুর্নামেন্ট",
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
      "tour.title": "Tournaments",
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

  I18N.add({
    bn: {
      "tour.today": "আজ", "tour.tomorrow": "আগামীকাল", "tour.slotsLeft": "এই রুমে ফাঁকা {n}টি", "tour.full": "পূর্ণ",
      "tour.noKill": "কিলের পুরস্কার নেই", "tour.freeNote": "ফ্রি টুর্নামেন্ট: জয়েন করতে টাকা লাগে না, তবে আগে অন্তত একবার টাকা দিয়ে কোনো ম্যাচে জয়েন করে থাকতে হবে। শুধু বুইয়া জিতলে পুরস্কার।",
      "tour.details": "বিস্তারিত", "tour.joinNow": "জয়েন নাউ",
      "tour.how": "কীভাবে কাজ করে",
      "tour.s1": "জয়েন করলে এন্ট্রি ফি আপনার ব্যালেন্স থেকে কেটে নেওয়া হবে (ফ্রি হলে কিছু কাটবে না)।",
      "tour.s2": "টিম ম্যাচ শুরু করলে এই পেজে রুম আইডি ও পাসওয়ার্ড দেখা যাবে। নোটিফিকেশনও যাবে।",
      "tour.s3": "রুমে ঢুকে ঠিক সময়ে ম্যাচ খেলুন। নিয়ম ভাঙলে পুরস্কার মিলবে না।",
      "tour.s4": "ম্যাচ শেষ হওয়ার {p} মিনিটের মধ্যে এই পেজে কিল সংখ্যা ও বুইয়ার স্ক্রিনশট জমা দিন। দেরিতে জমা নেওয়া হবে না।",
      "tour.s5": "টিম স্ক্রিনশট মিলিয়ে দেখবে। ঠিক হলে পুরস্কার আপনার ব্যালেন্সে যোগ হবে।",
      "tour.roomSoon": "রুম আইডি ও পাসওয়ার্ড: কামিং সুন",
      "tour.roomSoonBody": "ম্যাচ শুরুর {m} মিনিট আগে এখানে দেখা যাবে। তখন আইডি ও পাসওয়ার্ড কপি করে Free Fire-এ রুমে ঢুকবেন।",
      "tour.roomIn": "দেখা যাবে আর", "tour.roomWait": "রুম আইডি এখনো দেওয়া হয়নি",
      "tour.roomWaitBody": "টিম শীঘ্রই রুমের তথ্য দেবে। এই পেজ খোলা রাখুন, নিজে থেকেই আপডেট হবে। নোটিফিকেশনও পাবেন।",
      "tour.roomTeamBody": "টিম ম্যাচ শুরু করলেই এখানে রুম আইডি ও পাসওয়ার্ড দেখা যাবে এবং আপনি নোটিফিকেশন পাবেন। এই পেজ খোলা রাখুন, নিজে থেকেই আপডেট হবে।",
      "tour.roomTeamBodyLudo": "টিম ম্যাচ শুরু করলেই এখানে রুম আইডি দেখা যাবে এবং আপনি নোটিফিকেশন পাবেন। এই পেজ খোলা রাখুন, নিজে থেকেই আপডেট হবে।",
      "tour.roomReady": "আপনার রুম প্রস্তুত", "tour.startsIn": "ম্যাচ শুরু হবে আর",
      "tour.roomNeedJoin": "জয়েন করলে টিম ম্যাচ শুরু করার সাথে সাথে এখানে রুম আইডি ও পাসওয়ার্ড দেখতে পাবেন।",
      "tour.proofDeadline": "ম্যাচ শেষ হওয়ার {p} মিনিটের মধ্যে জমা দিতে হবে। এর পরে জমা নেওয়া হবে না।",
      "tour.rulesAll": "নিয়মাবলি", "tour.rulesThis": "এই টুর্নামেন্টের বিশেষ নিয়ম",
      "tour.rulesCheck2": "আমি সব নিয়ম পড়েছি এবং মানতে রাজি। ম্যাচ শেষের {p} মিনিটের মধ্যে রেজাল্ট জমা না দিলে পুরস্কার পাব না, এটাও জানি।",
      "tour.finished": "ম্যাচ শেষ", "tour.perKillShort": "প্রতি কিল", "tour.slot": "রুম", "tour.cancelledNote": "এই টুর্নামেন্ট বাতিল হয়েছে। এন্ট্রি ফি ব্যালেন্সে ফেরত দেওয়া হয়েছে।",
      "err.submission_window_closed": "রেজাল্ট জমার সময় শেষ।", "err.not_a_participant": "আপনি এই ম্যাচের খেলোয়াড় নন।",
      "err.invalid_kills": "কিল সংখ্যা সঠিক নয়।", "err.invalid_result_type": "ফলাফলের ধরন সঠিক নয়।"
    },
    en: {
      "tour.today": "Today", "tour.tomorrow": "Tomorrow", "tour.slotsLeft": "{n} slots left in this room", "tour.full": "Full",
      "tour.noKill": "No kill reward", "tour.freeNote": "Free tournament: no entry fee, but you must have joined at least one paid match before. Only a Booyah wins a prize.",
      "tour.details": "Details", "tour.joinNow": "Join now",
      "tour.how": "How it works",
      "tour.s1": "When you join, the entry fee is taken from your balance (nothing is taken if it is free).",
      "tour.s2": "When the team starts the match, the Room ID and password appear on this page. You also get a notification.",
      "tour.s3": "Enter the room and play on time. Breaking the rules means no reward.",
      "tour.s4": "Within {p} minutes after the match ends, submit your kill count and a Booyah screenshot on this page. Late proofs are not accepted.",
      "tour.s5": "The team checks the screenshot. If correct, the reward is added to your balance.",
      "tour.roomSoon": "Room ID and password: coming soon",
      "tour.roomSoonBody": "They appear here {m} minutes before the match starts. Then copy them and enter the room in Free Fire.",
      "tour.roomIn": "Shows in", "tour.roomWait": "Room ID not given yet",
      "tour.roomWaitBody": "The team will add the room details soon. Keep this page open, it updates by itself. You will also get a notification.",
      "tour.roomTeamBody": "As soon as the team starts the match, the Room ID and password show here and you get a notification. Keep this page open, it updates by itself.",
      "tour.roomTeamBodyLudo": "As soon as the team starts the match, the Room ID shows here and you get a notification. Keep this page open, it updates by itself.",
      "tour.roomReady": "Your room is ready", "tour.startsIn": "Match starts in",
      "tour.roomNeedJoin": "After you join, the Room ID and password show here as soon as the team starts the match.",
      "tour.proofDeadline": "Submit within {p} minutes after the match ends. Later submissions are not accepted.",
      "tour.rulesAll": "Rules", "tour.rulesThis": "Special rules for this tournament",
      "tour.rulesCheck2": "I have read and accept all the rules. I also know I get no reward if I do not submit my result within {p} minutes after the match ends.",
      "tour.finished": "Finished", "tour.perKillShort": "Per kill", "tour.slot": "Room", "tour.cancelledNote": "This tournament was cancelled. Entry fees were returned to balances.",
      "err.submission_window_closed": "The time to submit a result has passed.", "err.not_a_participant": "You are not a player of this match.",
      "err.invalid_kills": "Invalid kill count.", "err.invalid_result_type": "Invalid result type."
    }
  });

  I18N.add({
    bn: {
      "tour.g.freefire": "ফ্রি ফায়ার", "tour.g.ludo": "লুডু কিং",
      "tour.ludoPrize": "প্রথম স্থান", "tour.seatsLeft": "ফাঁকা সিট {n}টি", "tour.perMatch": "ম্যাচে খেলোয়াড়",
      "tour.ludoNote": "লুডু কিং: ম্যাচে ৪ জন খেলবে। শুধু প্রথম স্থান অধিকারী পুরস্কার পাবেন, অন্য কেউ কিছু পাবেন না।",
      "tour.l1": "জয়েন করার সময় আপনার Ludo King প্রোফাইলের নাম (বা আইডি) লিখবেন। জয়েন ফি আপনার ব্যালেন্স থেকে কেটে নেওয়া হবে।",
      "tour.l2": "টিম ম্যাচ শুরু করলে এই পেজে রুম আইডি দেখা যাবে। পাসওয়ার্ড লাগে না। নোটিফিকেশনও যাবে।",
      "tour.l3": "Ludo King অ্যাপে রুম আইডি দিয়ে ঢুকে ঠিক সময়ে ম্যাচ খেলুন।",
      "tour.l4": "ম্যাচ শেষে যিনি প্রথম হবেন, তিনি {p} মিনিটের মধ্যে এই পেজে জয়ের স্কিনশট জমা দেবেন। দেরিতে জমা নেওয়া হবে না।",
      "tour.l5": "টিম স্কিনশট মিলিয়ে দেখবে। ঠিক হলে পুরস্কার আপনার ব্যালেন্সে যোগ হবে।",
      "tour.roomSoonLudo": "রুম আইডি: কামিং সুন",
      "tour.roomSoonBodyLudo": "ম্যাচ শুরুর {m} মিনিট আগে এখানে রুম আইডি দেখা যাবে। তখন কপি করে Ludo King-এ রুমে ঢুকবেন।",
      "tour.rulesCheckLudo": "আমি সব নিয়ম পড়েছি এবং মানতে রাজি। জিতলে ম্যাচ শেষের {p} মিনিটের মধ্যে স্কিনশট জমা না দিলে পুরস্কার পাব না, এটাও জানি।",
      "tour.chargeLudo": "জয়েন করলে আপনার ব্যালেন্স থেকে {fee} ({usd}) কাটা হবে।",
      "tour.joinLudoNote": "Ludo King অ্যাপে আপনার প্রোফাইলে যে নাম দেখা যায় ঠিক সেটাই লিখুন। জিতলে স্কিনশটের নামের সাথে মিল থাকতে হবে, নইলে পুরস্কার মিলবে না।",
      "tour.ludoName": "Ludo King প্রোফাইলের নাম (বা আইডি)", "tour.ludoNameHint": "যেমন: Rafi King। এক ম্যাচে একই নাম দুজন দিতে পারবে না।",
      "err.ludo_name_taken_in_this_match": "এই নামে এই ম্যাচে আরেকজন জয়েন করেছেন। আপনার নিজের Ludo নামটি লিখুন।",
      "tour.lproof": "বিজয়ীর স্কিনশট জমা দিন",
      "tour.lproofHint": "ম্যাচে যিনি প্রথম হয়েছেন শুধু তিনিই স্কিনশট জমা দেবেন। স্কিনশটে জয়ের স্ক্রিন ও আপনার জয়েনের সময় দেওয়া নাম দেখা যেতে হবে। টিম মিলিয়ে দেখে পুরস্কার দেবে।",
      "tour.r.win": "বিজয়ী", "tour.noMatches": "এই গেমে এখন কোনো ম্যাচ নেই।",
      "err.winner_already_paid": "এই ম্যাচের বিজয়ী ঠিক হয়ে গেছে।",
      "err.invalid_credentials": "রুমের তথ্য সঠিক নয়।"
    },
    en: {
      "tour.g.freefire": "Free Fire", "tour.g.ludo": "Ludo King",
      "tour.ludoPrize": "First place", "tour.seatsLeft": "{n} seats left", "tour.perMatch": "Players per match",
      "tour.ludoNote": "Ludo King: 4 players per match. Only the first place wins a prize; nobody else gets anything.",
      "tour.l1": "When you join you type your Ludo King profile name (or ID). The entry fee is taken from your balance.",
      "tour.l2": "When the team starts the match, the Room ID appears on this page. No password is needed. You also get a notification.",
      "tour.l3": "Enter the room with the Room ID in the Ludo King app and play on time.",
      "tour.l4": "After the match, the winner submits the winning screenshot on this page within {p} minutes. Late proofs are not accepted.",
      "tour.l5": "The team checks the screenshot. If correct, the prize is added to your balance.",
      "tour.roomSoonLudo": "Room ID: coming soon",
      "tour.roomSoonBodyLudo": "It appears here {m} minutes before the match starts. Then copy it and enter the room in Ludo King.",
      "tour.rulesCheckLudo": "I have read and accept all the rules. I also know that if I win I get no prize unless I submit my screenshot within {p} minutes after the match ends.",
      "tour.chargeLudo": "{fee} ({usd}) will be taken from your balance when you join.",
      "tour.joinLudoNote": "Type exactly the name shown on your Ludo King profile. If you win, the name on your screenshot must match, or no prize is paid.",
      "tour.ludoName": "Ludo King profile name (or ID)", "tour.ludoNameHint": "Example: Rafi King. Two players cannot use the same name in one match.",
      "err.ludo_name_taken_in_this_match": "Another player in this match already used this name. Type your own Ludo name.",
      "tour.lproof": "Submit the winner screenshot",
      "tour.lproofHint": "Only the player who finished first submits a screenshot. It must show the winning screen and the name you gave when joining. The team verifies it before the prize is paid.",
      "tour.r.win": "Winner", "tour.noMatches": "No matches for this game right now.",
      "err.winner_already_paid": "The winner of this match is already decided.",
      "err.invalid_credentials": "Invalid room details."
    }
  });

  var timers = [];
  function later(fn, ms) { var id = setInterval(fn, ms); timers.push(id); return id; }
  function clearTimers() { timers.forEach(clearInterval); timers = []; }

  function title(x) { return I18N.lang === "bn" ? x.title_bn : x.title_en; }
  function isLudo(x) { return !!x && x.game_id === "ludo"; }
  // Ludo amounts are shown in whole taka (77 cents = ৳100, 231 cents = ৳300; 1 USD = 130 BDT). Free Fire stays in dollars.
  function money(x, c) { return isLudo(x) ? "৳" + I18N.num(Math.round((Number(c) || 0) * 130 / 100)) : GA.usd(c); }
  function fee(c, x) { return c > 0 ? money(x, c) : t("tour.free"); }
  var lastGame = "freefire";
  function loc() { return I18N.lang === "bn" ? "bn-BD" : "en-GB"; }
  function timeOnly(iso) { try { return new Date(iso).toLocaleTimeString(loc(), { hour: "numeric", minute: "2-digit" }); } catch (e) { return ""; } }
  function dayLabel(iso) {
    var d = new Date(iso), now = new Date(), key = function (x) { return x.getFullYear() + "-" + x.getMonth() + "-" + x.getDate(); };
    var tom = new Date(now.getTime() + 86400000);
    var base = d.toLocaleDateString(loc(), { weekday: "long", day: "numeric", month: "long" });
    if (key(d) === key(now)) { return t("tour.today") + " · " + base; }
    if (key(d) === key(tom)) { return t("tour.tomorrow") + " · " + base; }
    return base;
  }
  function dayKey(iso) { var d = new Date(iso); return d.getFullYear() + "-" + d.getMonth() + "-" + d.getDate(); }
  function hms(ms) {
    var s = Math.max(0, Math.floor(ms / 1000)), hh = Math.floor(s / 3600), mm = Math.floor((s % 3600) / 60), ss = s % 60;
    function p(n) { return (n < 10 ? "0" : "") + n; }
    return (hh > 0 ? p(hh) + ":" : "") + p(mm) + ":" + p(ss);
  }

  // ───────────── list: two cards per row, grouped by day, scrolls up and down ─────────────
  function card(x, joined) {
    var cr = x.current_room || {};
    var pct = x.status === "upcoming" && x.player_count ? Math.min(100, Math.round(((cr.filled || 0) / x.player_count) * 100)) : 100;
    return h("button", { class: "t-card", type: "button", onclick: function () { GA.go("tournaments/" + x.id); } }, [
      h("div", { class: "t-card__art t-card__art--" + (x.game_id || "freefire"), style: isLudo(x) ? "" : "--art:url(/img/logo.webp)" }, [
        h("img", { src: isLudo(x) ? "/img/ludo.webp" : "/img/logo.webp", alt: "", loading: "lazy", decoding: "async" }),
        h("span", { class: "t-game t-game--" + (x.game_id || "freefire"), text: t("tour.g." + (x.game_id || "freefire")) })]),
      h("div", { class: "t-card__time", text: timeOnly(x.starts_at) }),
      h("div", { class: "t-card__title", text: title(x) }),
      h("div", { class: "t-card__prize" }, [(isLudo(x) ? t("tour.ludoPrize") : t("tour.prize")) + " ", h("b", { text: money(x, x.prize_cents) })]),
      x.status === "upcoming" ? h("div", { class: "t-bar", title: String(pct) }, [h("i", { style: "width:" + pct + "%" })]) : null,
      x.status === "upcoming" ? h("div", { class: "t-card__prize", text: cr.full ? t("tour.full") : t(isLudo(x) ? "tour.seatsLeft" : "tour.slotsLeft", { n: I18N.num(cr.slots_left || 0) }) }) : null,
      h("div", { class: "t-card__foot" }, [
        h("span", { class: "t-card__fee" + (x.entry_cents > 0 ? "" : " t-card__fee--free"), text: fee(x.entry_cents, x) }),
        joined ? GA.badge("registered", t("tour.joined")) : GA.badge(x.status, t("tour." + x.status))])
    ]);
  }

  function list(root, startGame) {
    var tab = "upcoming", game = startGame || lastGame;
    var body = h("div", { class: "t-list-scroll" });
    var tabs = h("div", { class: "tabs", role: "tablist" });
    var games = h("div", { class: "tabs game-tabs", role: "tablist" });
    function draw() {
      games.replaceChildren.apply(games, ["freefire", "ludo"].map(function (g) {
        return h("button", { class: "tab tab--game tab--" + g, type: "button", role: "tab", "aria-selected": String(g === game), text: t("tour.g." + g),
          onclick: function () { game = g; lastGame = g; draw(); load(); } });
      }));
      tabs.replaceChildren.apply(tabs, ["upcoming", "live", "completed", "mine"].map(function (k) {
        return h("button", { class: "tab", type: "button", role: "tab", "aria-selected": String(k === tab), text: t("tour." + k),
          onclick: function () { tab = k; draw(); load(); } });
      }));
    }
    function load() {
      body.replaceChildren(h("div", { class: "skeleton" }));
      var req = tab === "mine" ? API.get("/api/v1/tournaments/mine") : API.get("/api/v1/tournaments?status=" + tab + "&game=" + game);
      req.then(function (r) {
        var items = (r.items || []).map(function (it) { return tab === "mine" ? { x: it.tournament, joined: true } : { x: it, joined: it.joined }; })
          .filter(function (o) { return (o.x.game_id || "freefire") === game; });         // the two games never mix
        if (!items.length) { body.replaceChildren(h("div", { class: "empty", text: t("tour.empty") })); return; }
        var cells = [], last = null;
        items.forEach(function (o) {
          var k = dayKey(o.x.starts_at);
          if (k !== last) { cells.push(h("div", { class: "t-day", text: dayLabel(o.x.starts_at) })); last = k; }
          cells.push(card(o.x, o.joined));
        });
        body.replaceChildren(h("div", { class: "t-grid" }, cells));
      }).catch(function (e) { body.replaceChildren(h("div", { class: "empty", text: GA.errorText(e) })); });
    }
    root.replaceChildren(h("h1", { class: "hello", text: t("tour.title") }), games, tabs, body);
    draw(); load();
  }

  function rulesList(text) {
    var lines = String(text || "").split("\n").map(function (l) { return l.trim(); }).filter(Boolean);
    return lines.length ? h("ul", { class: "rule-list" }, lines.map(function (l) {
      return l.indexOf("## ") === 0 ? h("li", { class: "rule-head", text: l.slice(3) }) : h("li", { text: l });
    })) : null;
  }

  // ───────────── join form ─────────────
  function openJoin(x, done) {
    var uid = h("input", { type: "text", inputmode: "numeric", autocomplete: "off", maxlength: "14" });
    var uid2 = h("input", { type: "text", inputmode: "numeric", autocomplete: "off", maxlength: "14" });
    var name = h("input", { type: "text", maxlength: "30", autocomplete: "off" });
    var rules = h("input", { type: "checkbox", id: "rulesCk" });
    var ludo = isLudo(x);
    if (ludo) { try { name.value = localStorage.getItem("ga_ludo_name") || ""; } catch (e) { /* ignore */ } }
    var ok = h("button", { class: "btn btn--block", type: "button", text: x.entry_cents > 0 ? t("tour.confirm") + " · " + money(x, x.entry_cents) : t("tour.confirm") });
    var cancel = h("button", { class: "btn btn--ghost btn--block", type: "button", text: t("tour.cancel") });
    var modal = h("div", { class: "modal" }, [h("div", { class: "modal__box", role: "dialog", "aria-modal": "true" }, [
      h("h2", { class: "modal__title", text: t("tour.joinTitle") }),
      h("div", { class: "modal__body" }, [
        ludo ? h("div", { class: "info-box", text: t("tour.joinLudoNote") }) : GA.field(t("tour.uid"), uid, t("tour.uidHint")),
        ludo ? GA.field(t("tour.ludoName"), name, t("tour.ludoNameHint")) : null,
        ludo ? null : GA.field(t("tour.uid2"), uid2),
        ludo ? null : GA.field(t("tour.name"), name),
        h("div", { class: "section__title", text: t("tour.rulesAll") }),
        rulesList((x.default_rules && (I18N.lang === "bn" ? x.default_rules.bn : x.default_rules.en)) || ""),
        rulesList(I18N.lang === "bn" ? x.rules_bn : x.rules_en),
        h("div", { class: "check" }, [rules, h("label", { for: "rulesCk", text: t(ludo ? "tour.rulesCheckLudo" : "tour.rulesCheck2", { p: I18N.num(x.proof_window_minutes || 20) }) })]),
        x.entry_cents > 0 ? h("div", { class: "warn-box", text: ludo ? t("tour.chargeLudo", { fee: money(x, x.entry_cents), usd: GA.usd(x.entry_cents) }) : t("tour.charge", { fee: GA.usd(x.entry_cents) }) }) : null
      ]),
      h("div", { class: "modal__foot" }, [ok, h("div", { style: "height:8px" }), cancel])
    ])]);
    document.getElementById("overlay").replaceChildren(modal);
    cancel.addEventListener("click", function () { modal.remove(); });
    ok.addEventListener("click", function () {
      var a = GA.asciiDigits(uid.value).trim(), b = GA.asciiDigits(uid2.value).trim();
      if (!ludo) {
        if (!/^[0-9]{6,14}$/.test(a)) { GA.toast(t("err.invalid_ff_uid"), "error"); return; }
        if (a !== b) { GA.toast(t("err.ff_uid_confirmation_mismatch"), "error"); return; }
        if (name.value.trim().length < 2) { GA.toast(t("err.invalid_ff_name"), "error"); return; }
      }
      if (ludo && name.value.trim().length < 2) { GA.toast(t("err.invalid_ff_name"), "error"); return; }
      if (!rules.checked) { GA.toast(t("err.rules_not_accepted"), "error"); return; }
      if (ludo) { try { localStorage.setItem("ga_ludo_name", name.value.trim()); } catch (e) { /* private mode */ } }
      GA.setBusy(ok, true);
      API.post("/api/v1/tournaments/" + x.id + "/join",
        ludo ? { ff_name: name.value.trim(), accepted_rules: true } : { ff_uid: a, ff_uid_confirm: b, ff_name: name.value.trim(), accepted_rules: true })
        .then(function () { modal.remove(); GA.haptic("success"); GA.toast(t("tour.joinedOk"), "ok"); API.get("/api/v1/wallet").then(function (w) { GA.state.balances = w.balances; }); done(); })
        .catch(function (e) { GA.setBusy(ok, false); GA.toast(GA.errorText(e), "error"); });
    });
  }

  function proofBox(matchCode, box, x) {
    var ludo = isLudo(x);
    var type = h("select", {}, ["booyah", "top5", "participated"].map(function (k) { return h("option", { value: k, text: t("tour.r." + k) }); }));
    var kills = h("input", { type: "number", min: "0", max: "60", value: "0", inputmode: "numeric" });
    var file = h("input", { type: "file", accept: "image/jpeg,image/png,image/webp" });
    var send = h("button", { class: "btn btn--block", type: "button", text: t("tour.send"), style: "margin-top:14px" });
    var mine = h("div", { style: "margin-top:12px" });
    send.addEventListener("click", async function () {
      if (!file.files[0]) { GA.toast(t("tour.shot"), "error"); return; }
      var fd = new FormData();
      fd.append("match_code", matchCode); fd.append("result_type", ludo ? "booyah" : type.value);
      fd.append("kills", ludo ? "0" : String(parseInt(kills.value, 10) || 0)); GA.setBusy(send, true);
      fd.append("image", await API.compressImage(file.files[0]));
      API.post("/api/v1/proofs", fd).then(function () { GA.toast(t("tour.proofOk"), "ok"); file.value = ""; GA.setBusy(send, false); loadMine(); })
        .catch(function (e) { GA.setBusy(send, false); GA.toast(GA.errorText(e), "error"); });
    });
    function loadMine() {
      API.get("/api/v1/proofs/mine").then(function (r) {
        var rows = (r.items || []).filter(function (p) { return p.match_code === matchCode; });
        mine.replaceChildren.apply(mine, rows.length ? [h("div", { class: "section__title", text: t("tour.myProofs") })].concat(rows.map(function (p) {
          return h("div", { class: "item" }, [
            h("div", { class: "item__top" }, [h("div", { class: "item__t", text: ludo ? t("tour.r.win") : t("tour.r." + p.result_type) + " · " + p.kills }), GA.badge(p.status, p.status)]),
            p.reject_reason ? h("div", { class: "item__d", text: p.reject_reason }) : null,
            p.status === "approved" ? h("div", { class: "item__d", text: t("tour.reward") + ": " + money(x, p.reward_cents) }) : null
          ]);
        })) : []);
      }).catch(function () { /* optional */ });
    }
    box.appendChild(h("div", { class: "card", style: "margin-top:12px" }, [
      h("div", { class: "item__t", text: t(ludo ? "tour.lproof" : "tour.proof") }),
      h("div", { class: "item__d", text: t(ludo ? "tour.lproofHint" : "tour.proofHint") }),
      h("div", { class: "info-box", text: t("tour.proofDeadline", { p: I18N.num((x && x.proof_window_minutes) || 20) }) }),
      ludo ? null : GA.field(t("tour.result"), type), ludo ? null : GA.field(t("tour.kills"), kills), GA.field(t("tour.shot"), file), send, mine].filter(Boolean)));
    loadMine();
  }

  // ───────────── room box: coming soon + countdown, then ID and password ─────────────
  function roomBox(x, box) {
    var revealMs = null, tick = null, pollId = null;
    function copyRow(label, value) {
      return h("div", { class: "cred" }, [h("div", {}, [h("div", { class: "item__d", text: label }), h("b", { text: value })]),
        h("button", { class: "chip", type: "button", text: t("w.copy"), onclick: function () { GA.copy(value); GA.haptic("success"); } })]);
    }
    function load() {
      API.get("/api/v1/tournaments/" + x.id + "/room").then(function (r) {
        if (tick) { clearInterval(tick); tick = null; }
        var slot = isLudo(x) ? null : h("div", { class: "item__d", text: t("tour.yourSlot", { room: r.room_no, slot: r.slot_no }) });
        if (r.revealed) {
          box.replaceChildren(h("div", { class: "room-live" }, [h("div", { class: "item__t", text: t("tour.roomReady") }), slot,
            copyRow(t("tour.roomId"), r.room_id), r.room_password ? copyRow(t("tour.roomPass"), r.room_password) : null,
            h("div", { class: "item__d", style: "margin-top:8px", text: t("tour.start") + ": " + GA.dt(x.starts_at) })]));
          if (r.tournament_status === "live" || r.tournament_status === "completed") { proofBox(r.match_code, box, x); }
          return;
        }
        var startCd = h("div", { class: "countdown" });
        box.replaceChildren(h("div", { class: "room-lock" }, [
          h("h3", { text: t("tour.roomWait") }), slot,
          h("p", { class: "item__d", text: t(isLudo(x) ? "tour.roomTeamBodyLudo" : "tour.roomTeamBody") }),
          h("div", { class: "item__d", text: t("tour.startsIn") }), startCd]));
        function paint() {
          var toStart = new Date(x.starts_at).getTime() - Date.now();
          startCd.textContent = toStart > 0 ? hms(toStart) : "";
        }
        paint(); tick = later(paint, 1000);
        // Quietly ask every 15 seconds; the room appears here as soon as the team presses "start match".
        if (!pollId) {
          pollId = later(function () {
            API.get("/api/v1/tournaments/" + x.id + "/room").then(function (q) { if (q.revealed) { clearInterval(pollId); pollId = null; load(); } }).catch(function () {});
          }, 15000);
        }
        if (r.tournament_status === "live" || r.tournament_status === "completed") { proofBox(r.match_code, box, x); }
      }).catch(function () { box.replaceChildren(); });
    }
    load();
  }

  // ───────────── detail ─────────────
  function detail(root, tid) {
    root.replaceChildren(h("div", { class: "skeleton" }));
    Promise.all([API.get("/api/v1/tournaments/" + tid), API.get("/api/v1/tournaments/mine").catch(function () { return { items: [] }; })])
      .then(function (res) {
        var x = res[0];
        var joined = (res[1].items || []).some(function (r) { return r.tournament.id === tid; });
        var roomHolder = h("div", { style: "margin-top:12px" });
        var action;
        if (x.status === "cancelled") { action = h("div", { class: "info-box", text: t("tour.cancelledNote") }); }
        else if (joined) { action = h("div", { class: "info-box", text: t("tour.joinedOk") }); }
        else if (x.joinable) { action = h("button", { class: "btn btn--block", type: "button", style: "margin-top:14px",
          text: t("tour.joinNow") + " · " + fee(x.entry_cents, x), onclick: function () { openJoin(x, function () { detail(root, tid); }); } }); }
        else { action = h("div", { class: "info-box", text: t("tour.closed") }); }
        var when = [t("tour.start"), timeOnly(x.starts_at) + " · " + new Date(x.starts_at).toLocaleDateString(loc(), { day: "numeric", month: "short" })];
        var pills = (isLudo(x) ? [
          when, [t("tour.entry"), fee(x.entry_cents, x)], [t("tour.ludoPrize"), money(x, x.booyah_cents || x.prize_cents)],
          [t("tour.perMatch"), I18N.num(x.player_count)]
        ] : [
          when, [t("tour.entry"), fee(x.entry_cents, x)], [t("tour.prize"), GA.usd(x.prize_cents)],
          [t("tour.perKillShort"), x.kill_cents > 0 ? GA.usd(x.kill_cents) : t("tour.noKill")],
          [t("tour.booyah"), GA.usd(x.booyah_cents)], [t("tour.perRoom"), I18N.num(x.player_count)]
        ]).map(function (p) { return h("div", { class: "pill" }, [h("b", { text: p[1] }), h("span", { text: p[0] })]); });
        var defaults = x.default_rules ? (I18N.lang === "bn" ? x.default_rules.bn : x.default_rules.en) : "";
        var own = I18N.lang === "bn" ? x.rules_bn : x.rules_en;
        root.replaceChildren.apply(root, [
          h("button", { class: "back chip", type: "button", text: t("tour.back"), onclick: function () { GA.go("tournaments"); } }),
          h("div", { class: "hero" }, [GA.badge(x.status, t("tour." + x.status)), h("h1", { text: title(x) }),
            isLudo(x) ? h("div", { class: "item__d", text: t("tour.ludoNote") }) : (x.entry_cents <= 0 ? h("div", { class: "item__d", text: t("tour.freeNote") }) : null),
            h("div", { class: "pills" }, pills), action]),
          joined ? roomHolder : h("div", { class: "info-box", text: t("tour.roomNeedJoin", { m: I18N.num(x.reveal_minutes || 15) }) }),
          h("div", { class: "card", style: "margin-top:12px" }, [h("div", { class: "item__t", text: t("tour.how") }),
            h("ol", { class: "steps" }, (isLudo(x)
              ? [t("tour.l1"), t("tour.l2", { m: I18N.num(x.reveal_minutes || 5) }), t("tour.l3"), t("tour.l4", { p: I18N.num(x.proof_window_minutes || 20) }), t("tour.l5")]
              : [t("tour.s1"), t("tour.s2", { m: I18N.num(x.reveal_minutes || 15) }), t("tour.s3"),
                 t("tour.s4", { p: I18N.num(x.proof_window_minutes || 20) }), t("tour.s5")]).map(function (s) { return h("li", { text: s }); }))]),
          h("div", { class: "card", style: "margin-top:12px" }, [h("div", { class: "item__t", text: t("tour.rulesAll") }), rulesList(defaults),
            own ? h("div", { class: "item__t", style: "margin-top:12px", text: t("tour.rulesThis") }) : null, own ? rulesList(own) : null])
        ].filter(Boolean));
        if (joined) { roomBox(x, roomHolder); }
      }).catch(function (e) { root.replaceChildren(h("div", { class: "empty", text: GA.errorText(e) })); });
  }

  // Home page showcase: a sideways row of the next matches of one game.
  GA.homeMatches = function (game) {
    var wrap = h("div", { class: "home-rail" }, [h("div", { class: "skeleton", style: "flex:1" })]);
    API.get("/api/v1/tournaments?status=upcoming&game=" + game).then(function (r) {
      var items = (r.items || []).filter(function (x) { return (x.game_id || "freefire") === game; }).slice(0, 6);
      if (!items.length) { wrap.classList.add("home-rail--empty"); wrap.replaceChildren(h("div", { class: "item__d", text: t("home.noMatch") })); return; }
      wrap.replaceChildren.apply(wrap, items.map(function (x) { return card(x, x.joined); }));
    }).catch(function () { wrap.replaceChildren(); });
    return wrap;
  };

  GA.register("tournaments", function (root, ctx) {
    clearTimers();
    var a0 = ctx.args[0];
    if (a0 === "ludo" || a0 === "freefire") { lastGame = a0; list(root, a0); }
    else if (a0) { detail(root, a0); }
    else { list(root); }
    return { destroy: clearTimers };
  });
})();

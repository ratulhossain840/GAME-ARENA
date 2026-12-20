// frontend/js/i18n.js
// Bangla / English text. Real text only (never text inside images), UTF-8.
// Later screens add their own strings with I18N.add({ bn: {...}, en: {...}}).
(function () {
  "use strict";

  var D = {
    bn: {
      "app.name": "GAME ARENA",
      "boot.loading": "লোড হচ্ছে…",
      "boot.login": "লগইন হচ্ছে…",
      "boot.outside.title": "টেলিগ্রাম থেকে খুলুন",
      "boot.outside.body": "GAME ARENA শুধু টেলিগ্রাম মিনি অ্যাপ হিসেবে চলে। বটের মেনু বাটন থেকে অ্যাপটি খুলুন।",
      "boot.fail.title": "অ্যাপ চালু করা যায়নি",
      "boot.fail.retry": "আবার চেষ্টা করুন",
      "nav.home": "হোম",
      "nav.tournaments": "টুর্নামেন্ট",
      "nav.wallet": "ওয়ালেট",
      "nav.more": "আরও",
      "nav.notifications": "নোটিফিকেশন",
      "nav.support": "সাপোর্ট",
      "nav.profile": "প্রোফাইল",
      "nav.referrals": "রেফারেল",
      "home.hello": "স্বাগতম, {name}",
      "home.balance": "আপনার ব্যালেন্স",
      "home.deposit": "ডিপোজিট",
      "home.withdraw": "উইথড্র",
      "home.play": "খেলুন",



      "home.game.ff": "ফ্রি ফায়ার টুর্নামেন্ট",
      "home.game.ff.d": "UID দিয়ে জয়েন করুন",
      "home.game.ludo": "লুডু কিং টুর্নামেন্ট",
      "home.game.ludo.d": "৪ জনের ম্যাচ · প্রথম হলেই পুরস্কার",
      "home.unread": "{n}টি নতুন নোটিফিকেশন",
      "home.noUnread": "নতুন নোটিফিকেশন নেই",
      "notice.title": "সতর্ক বার্তা",
      "notice.read": "নিচে সব পড়ে বোতামে চাপুন",
      "notice.saving": "সংরক্ষণ হচ্ছে…",
      "soon.title": "এই অংশ শীঘ্রই আসছে",
      "soon.body": "এই স্ক্রিনটি পরের ধাপে যুক্ত হবে।",
      "lang.switch": "English",
      "action.close": "বন্ধ করুন",
      "action.retry": "আবার চেষ্টা",
      "err.generic": "কিছু একটা সমস্যা হয়েছে। আবার চেষ্টা করুন।",
      "err.network": "ইন্টারনেট সংযোগ পাওয়া যায়নি।",
      "err.rate_limited": "অনেকগুলো অনুরোধ হয়েছে। কিছুক্ষণ পরে চেষ্টা করুন।",
      "err.free_needs_paid_entry": "ফ্রি টুর্নামেন্টে শুধু তারাই খেলতে পারবে যারা অন্তত একবার টাকা দিয়ে কোনো ম্যাচে জয়েন করেছে।",
      "err.match_not_found": "ম্যাচটি পাওয়া যায়নি। হয়তো মুছে ফেলা হয়েছে।", "err.tournament_not_found": "ম্যাচটি পাওয়া যায়নি। হয়তো মুছে ফেলা হয়েছে।", "err.room_not_found": "রুম পাওয়া যায়নি।",
      "err.user_not_found": "অ্যাকাউন্ট পাওয়া যায়নি। অ্যাপ বন্ধ করে আবার খুলুন।", "err.not_a_participant": "আপনি এই ম্যাচে জয়েন করেননি।",
      "err.submission_window_closed": "প্রমাণ জমা দেওয়ার ২০ মিনিট শেষ হয়ে গেছে।", "err.room_credentials_missing": "রুমের তথ্য এখনো দেওয়া হয়নি।",
      "err.corrupt_image": "ছবিটি পড়া যাচ্ছে না। অন্য একটি স্ক্রিনশট দিন।", "err.empty_file": "ফাইলটি খালি। আবার বেছে নিন।",
      "err.file_too_large": "ছবিটি অনেক বড়। ছোট করে আবার দিন।", "err.image_too_large": "ছবিটি অনেক বড়। ছোট করে আবার দিন।",
      "err.unsupported_file_type": "শুধু JPG, PNG বা WebP ছবি দেওয়া যাবে।", "err.image_service_not_configured": "ছবি আপলোড সেবা এখনো চালু হয়নি। সাপোর্টে জানান।",
      "err.image_upload_failed": "ছবি আপলোড হয়নি। আবার চেষ্টা করুন।", "err.validation_error": "দেওয়া তথ্যে ভুল আছে। দেখে আবার দিন।",
      "err.upload_too_big": "ছবিটি অনেক বড়। ছোট করে আবার দিন।",
      "err.invalid_init_data": "টেলিগ্রাম লগইন যাচাই হয়নি। অ্যাপটি বন্ধ করে আবার খুলুন।",
      "err.account_blocked": "আপনার অ্যাকাউন্ট ব্লক করা আছে। সাপোর্টে যোগাযোগ করুন।",
      "err.account_banned": "আপনার অ্যাকাউন্ট ব্যান করা হয়েছে।",
      "err.account_suspended": "আপনার অ্যাকাউন্ট সাময়িকভাবে বন্ধ।",
      "ban.title": "আপনার অ্যাকাউন্ট ব্যান করা হয়েছে", "ban.titleSuspended": "আপনার অ্যাকাউন্ট সাময়িকভাবে বন্ধ",
      "ban.body": "এখন শুধু সাপোর্টে যোগাযোগ করতে পারবেন। অন্য কোনো সেবা পাবেন না। কারণ জানতে বা আপিল করতে নিচে মেসেজ পাঠান।"
    },
    en: {
      "app.name": "GAME ARENA",
      "boot.loading": "Loading…",
      "boot.login": "Signing in…",
      "boot.outside.title": "Open from Telegram",
      "boot.outside.body": "GAME ARENA only runs as a Telegram Mini App. Open it from the bot's menu button.",
      "boot.fail.title": "Could not start the app",
      "boot.fail.retry": "Try again",
      "nav.home": "Home",
      "nav.tournaments": "Tournaments",
      "nav.wallet": "Wallet",
      "nav.more": "More",
      "nav.notifications": "Notifications",
      "nav.support": "Support",
      "nav.profile": "Profile",
      "nav.referrals": "Referrals",
      "home.hello": "Welcome, {name}",
      "home.balance": "Your balance",
      "home.deposit": "Deposit",
      "home.withdraw": "Withdraw",
      "home.play": "Play",



      "home.game.ff": "Free Fire Tournament",
      "home.game.ff.d": "Join with your UID",
      "home.game.ludo": "Ludo King Tournament",
      "home.game.ludo.d": "4 players per match · first place wins",
      "home.unread": "{n} new notifications",
      "home.noUnread": "No new notifications",
      "notice.title": "Important Notice",
      "notice.read": "Read everything, then press the button",
      "notice.saving": "Saving…",
      "soon.title": "This part is coming soon",
      "soon.body": "This screen will be added in the next step.",
      "lang.switch": "বাংলা",
      "action.close": "Close",
      "action.retry": "Retry",
      "err.generic": "Something went wrong. Please try again.",
      "err.network": "No internet connection.",
      "err.rate_limited": "Too many requests. Please wait a moment.",
      "err.free_needs_paid_entry": "Free tournaments are only for players who have joined at least one paid match before.",
      "err.match_not_found": "This match was not found. It may have been removed.", "err.tournament_not_found": "This match was not found. It may have been removed.", "err.room_not_found": "Room not found.",
      "err.user_not_found": "Account not found. Close and reopen the app.", "err.not_a_participant": "You did not join this match.",
      "err.submission_window_closed": "The 20-minute proof window is over.", "err.room_credentials_missing": "Room details have not been added yet.",
      "err.corrupt_image": "This image cannot be read. Try another screenshot.", "err.empty_file": "The file is empty. Pick it again.",
      "err.file_too_large": "The image is too large. Make it smaller and try again.", "err.image_too_large": "The image is too large. Make it smaller and try again.",
      "err.unsupported_file_type": "Only JPG, PNG or WebP images are allowed.", "err.image_service_not_configured": "Image upload is not set up yet. Tell support.",
      "err.image_upload_failed": "Image upload failed. Try again.", "err.validation_error": "Something you entered is not valid.",
      "err.upload_too_big": "The image is too large. Make it smaller and try again.",
      "err.invalid_init_data": "Telegram sign-in could not be verified. Close and reopen the app.",
      "err.account_blocked": "Your account is blocked. Contact support.",
      "err.account_banned": "Your account has been banned.",
      "err.account_suspended": "Your account is temporarily suspended.",
      "ban.title": "Your account has been banned", "ban.titleSuspended": "Your account is temporarily suspended",
      "ban.body": "You can only contact Support now. No other service is available. Send a message below to ask why or to appeal."
    }
  };

  var lang = "bn";
  try { lang = localStorage.getItem("ga_lang") === "en" ? "en" : "bn"; } catch (e) { /* storage may be blocked */ }

  function t(key, vars) {
    var s = (D[lang] && D[lang][key]) || (D.bn && D.bn[key]) || key;
    if (vars) {
      Object.keys(vars).forEach(function (k) { s = s.split("{" + k + "}").join(String(vars[k])); });
    }
    return s;
  }

  function setLang(l) {
    lang = l === "en" ? "en" : "bn";
    try { localStorage.setItem("ga_lang", lang); } catch (e) { /* ignore */ }
    document.documentElement.lang = lang;
  }

  function add(more) {
    ["bn", "en"].forEach(function (l) {
      if (more[l]) { Object.keys(more[l]).forEach(function (k) { D[l][k] = more[l][k]; }); }
    });
  }

  // Shows the Bangla digit style only when the player reads Bangla.
  function num(n) {
    var s = Number(n).toLocaleString(lang === "bn" ? "bn-BD" : "en-US");
    return s;
  }

  document.documentElement.lang = lang;
  window.I18N = { t: t, add: add, num: num, setLang: setLang, get lang() { return lang; } };
})();

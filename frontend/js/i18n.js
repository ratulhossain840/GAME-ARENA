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
      "nav.games": "গেম",
      "nav.tournaments": "টুর্নামেন্ট",
      "nav.wallet": "ওয়ালেট",
      "nav.more": "আরও",
      "nav.notifications": "নোটিফিকেশন",
      "nav.support": "সাপোর্ট",
      "nav.profile": "প্রোফাইল",
      "nav.referrals": "রেফারেল",
      "home.hello": "স্বাগতম, {name}",
      "home.balances": "আপনার ব্যালেন্স",
      "bal.coins": "কয়েন",
      "bal.bonus": "বোনাস",
      "bal.reward_pts": "রিওয়ার্ড পয়েন্ট",
      "home.play": "খেলুন",
      "home.game.plane": "প্লেন",
      "home.game.plane.d": "লাইভ রাউন্ড, সময়মতো ক্যাশআউট",
      "home.game.trading": "ট্রেডিং চ্যালেঞ্জ",
      "home.game.trading.d": "ডেমো ট্রেডে কয়েন জিতুন",
      "home.game.ff": "ফ্রি ফায়ার টুর্নামেন্ট",
      "home.game.ff.d": "UID দিয়ে জয়েন করুন",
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
      "err.invalid_init_data": "টেলিগ্রাম লগইন যাচাই হয়নি। অ্যাপটি বন্ধ করে আবার খুলুন।",
      "err.account_blocked": "আপনার অ্যাকাউন্ট ব্লক করা আছে। সাপোর্টে যোগাযোগ করুন।",
      "err.account_banned": "আপনার অ্যাকাউন্ট ব্যান করা হয়েছে।",
      "err.account_suspended": "আপনার অ্যাকাউন্ট সাময়িকভাবে বন্ধ।"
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
      "nav.games": "Games",
      "nav.tournaments": "Tournaments",
      "nav.wallet": "Wallet",
      "nav.more": "More",
      "nav.notifications": "Notifications",
      "nav.support": "Support",
      "nav.profile": "Profile",
      "nav.referrals": "Referrals",
      "home.hello": "Welcome, {name}",
      "home.balances": "Your balances",
      "bal.coins": "Coins",
      "bal.bonus": "Bonus",
      "bal.reward_pts": "Reward points",
      "home.play": "Play",
      "home.game.plane": "Plane",
      "home.game.plane.d": "Live rounds, cash out in time",
      "home.game.trading": "Trading Challenge",
      "home.game.trading.d": "Win coins with demo trades",
      "home.game.ff": "Free Fire Tournament",
      "home.game.ff.d": "Join with your UID",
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
      "err.invalid_init_data": "Telegram sign-in could not be verified. Close and reopen the app.",
      "err.account_blocked": "Your account is blocked. Contact support.",
      "err.account_banned": "Your account has been banned.",
      "err.account_suspended": "Your account is temporarily suspended."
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

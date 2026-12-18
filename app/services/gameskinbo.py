# app/services/gameskinbo.py
"""Free Fire player lookup through the GamesKinbo API, for the private team dashboard ONLY.

Written against the provider documentation (https://api.gameskinbo.com/documentation, read on
2026-12-13):  GET /ff-info/get?uid=...&region=...   header  x-api-key
Documented fields: AccountInfo{AccountName, AccountLevel, AccountEXP, AccountRegion, AccountLikes,
AccountLastLogin, AccountCreateTime, AccountSeasonId} and AccountProfileInfo{BrMaxRank, BrRankPoint,
CsMaxRank, CsRankPoint}. The documentation does not list guild field names, so none are invented:
anything else the provider returns is kept and shown as "extra" exactly as received.

A successful lookup only proves the provider returned a profile for that UID. It does not prove the
person typing the UID owns the account.

The API key is read from the environment, sent only in the request header, and never logged, stored
in the database or returned to any client.
"""
from __future__ import annotations

import json
import logging
import re
import time
import unicodedata
from datetime import datetime, timedelta, timezone

from app import db
from app.config import settings
from app.core.security import limiter
from app.services.tournaments import normalize_digits

log = logging.getLogger("game_arena.gameskinbo")

BASE_URL = "https://api.gameskinbo.com"
DEFAULT_REGIONS = ("BD", "IND", "BR", "US", "SAC", "NA", "TH", "ID", "SG", "PK")   # provider docs
UID_RE = re.compile(r"^[0-9]{6,14}$")
HTTP_TIMEOUT = 15.0
DEFAULT_CACHE_HOURS = 24
EXHAUSTED_PAUSE_SECONDS = 1800
MAX_EXTRA_CHARS = 20_000
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")

ACCOUNT_FIELDS = {"AccountName": "nickname", "AccountLevel": "level", "AccountEXP": "exp",
                  "AccountRegion": "region", "AccountLikes": "likes", "AccountLastLogin": "last_login",
                  "AccountCreateTime": "created_at", "AccountSeasonId": "season_id"}
PROFILE_FIELDS = {"BrMaxRank": "br_max_rank", "BrRankPoint": "br_rank_points",
                  "CsMaxRank": "cs_max_rank", "CsRankPoint": "cs_rank_points"}
FIELD_ORDER = [*ACCOUNT_FIELDS.values(), *PROFILE_FIELDS.values()]

MESSAGES = {
    "invalid_uid": ("UID সঠিক নয়। শুধু ৬ থেকে ১৪ অঙ্কের সংখ্যা দিন।", "Invalid UID. Use 6 to 14 digits."),
    "unsupported_region": ("এই রিজিয়ন সমর্থিত নয়।", "This region is not supported."),
    "api_not_configured": ("GamesKinbo API কী সেট করা নেই। সার্ভারের পরিবেশ ভেরিয়েবলে GAMESKINBO_API_KEY দিন।",
                           "The GamesKinbo API key is not configured. Set GAMESKINBO_API_KEY on the server."),
    "rate_limited_local": ("প্রতি মিনিটের সীমা পূর্ণ। কিছুক্ষণ পরে আবার চেষ্টা করুন।",
                           "Per-minute limit reached. Please try again shortly."),
    "provider_rate_limited": ("API সরবরাহকারী অনুরোধ ধীর করতে বলছে। এক মিনিট পরে চেষ্টা করুন।",
                              "The API provider asked us to slow down. Try again in a minute."),
    "quota_exhausted": ("API-এর কোটা শেষ। প্ল্যান আপগ্রেড করুন বা কোটা রিসেটের জন্য অপেক্ষা করুন। এই লুকআপ সম্পন্ন হয়নি।",
                        "The API quota is used up. Upgrade the plan or wait for the reset. This lookup did NOT complete."),
    "provider_unauthorized": ("API কী প্রত্যাখ্যাত হয়েছে। কী-টি যাচাই করুন।", "The API key was rejected. Check the key."),
    "provider_invalid_uid": ("সরবরাহকারী এই UID-র তথ্য দিতে পারেনি (UID ভুল অথবা সার্ভার সমস্যা)।",
                             "The provider returned no profile for this UID (wrong UID or a provider error)."),
    "provider_timeout": ("সরবরাহকারী সময়মতো উত্তর দেয়নি।", "The provider did not respond in time."),
    "provider_error": ("সরবরাহকারীর সার্ভারে সমস্যা হয়েছে।", "The provider reported a server error."),
    "invalid_provider_response": ("সরবরাহকারীর উত্তর বোঝা যায়নি। কিছু বানিয়ে দেখানো হয়নি।",
                                  "The provider's reply could not be understood. Nothing was invented."),
}


class GameskinboError(Exception):
    def __init__(self, code: str, http: int = 400, retry_after: int | None = None):
        super().__init__(code)
        self.code, self.http, self.retry_after = code, http, retry_after

    def detail(self) -> dict:
        bn, en = MESSAGES.get(self.code, (self.code, self.code))
        return {"code": self.code, "message_bn": bn, "message_en": en, "retry_after": self.retry_after}


class _Network(Exception):
    pass


# ───────────── pure helpers ─────────────
def regions() -> tuple[str, ...]:
    raw = getattr(settings, "gameskinbo_regions", "") or ""
    parsed = tuple(r.strip().upper() for r in raw.split(",") if r.strip())
    return parsed or DEFAULT_REGIONS


def normalize_uid(raw: str) -> str:
    uid = normalize_digits(str(raw or ""))
    if not UID_RE.match(uid):
        raise GameskinboError("invalid_uid")
    return uid


def normalize_region(raw: str | None) -> str | None:
    if not raw:
        return None
    r = str(raw).strip().upper()
    if r not in regions():
        raise GameskinboError("unsupported_region")
    return r


def _clean(v):
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return v
    if isinstance(v, str):
        s = _CONTROL.sub("", v).strip()[:200]
        return s or None
    return None


def parse_response(body) -> tuple[dict, dict]:
    """Returns (documented fields, everything else the provider sent). Missing fields stay None."""
    if not isinstance(body, dict) or not isinstance(body.get("AccountInfo"), dict):
        raise GameskinboError("invalid_provider_response", 502)
    info = body["AccountInfo"]
    prof = body.get("AccountProfileInfo") if isinstance(body.get("AccountProfileInfo"), dict) else {}
    fields = {ours: _clean(info.get(theirs)) for theirs, ours in ACCOUNT_FIELDS.items()}
    fields.update({ours: _clean(prof.get(theirs)) for theirs, ours in PROFILE_FIELDS.items()})
    extra = {}
    for key, val in body.items():
        if key not in ("AccountInfo", "AccountProfileInfo"):
            extra[key] = val
    unknown_info = {k: v for k, v in info.items() if k not in ACCOUNT_FIELDS}
    unknown_prof = {k: v for k, v in prof.items() if k not in PROFILE_FIELDS}
    if unknown_info:
        extra["AccountInfo"] = unknown_info
    if unknown_prof:
        extra["AccountProfileInfo"] = unknown_prof
    return fields, extra


def _extra_json(extra: dict) -> str:
    s = json.dumps(extra, ensure_ascii=False, default=str)
    return s if len(s) <= MAX_EXTRA_CHARS else json.dumps({"note": "extra data too large to store"})


def public_player(uid: str, fields: dict, extra: dict) -> dict:
    return {"uid": uid, **{k: fields.get(k) for k in FIELD_ORDER},
            "not_available": [k for k in FIELD_ORDER if fields.get(k) is None], "extra": extra}


def name_match(typed: str | None, api_name: str | None) -> str:
    """Only a hint for staff: players mistype, so 'mismatch' means 'look closer', not 'cheater'."""
    if not typed or not api_name:
        return "unknown"
    norm = lambda s: re.sub(r"\s+", "", unicodedata.normalize("NFKC", s).casefold())
    return "match" if norm(typed) == norm(api_name) else "mismatch"


def csv_safe(value) -> str:
    """Stops spreadsheet formula injection from names such as =HYPERLINK(...)."""
    s = "" if value is None else str(value)
    return "'" + s if s[:1] in ("=", "+", "-", "@", "\t", "\r") else s


# ───────────── settings (cache duration) ─────────────
_settings_cache: tuple[float, dict] | None = None


def get_settings() -> dict:
    global _settings_cache
    if _settings_cache and _settings_cache[0] > time.monotonic():
        return _settings_cache[1]
    snap = db.get_db().collection(db.SYSTEM_SETTINGS).document("gameskinbo").get()
    val = (snap.to_dict() or {}).get("value", {}) if snap.exists else {}
    out = {"cache_hours": int(val.get("cache_hours", DEFAULT_CACHE_HOURS))}
    _settings_cache = (time.monotonic() + 60, out)
    return out


def set_cache_hours(hours: int, staff_id: str) -> None:
    global _settings_cache
    from firebase_admin import firestore

    if not 1 <= hours <= 720:
        raise GameskinboError("invalid_cache_hours")
    db.get_db().collection(db.SYSTEM_SETTINGS).document("gameskinbo").set(
        {"value": {"cache_hours": hours}, "updated_by": staff_id, "updated_at": firestore.SERVER_TIMESTAMP})
    _settings_cache = None


# ───────────── storage seams (replaced in tests) ─────────────
def _read_cache(uid: str) -> dict | None:
    snap = db.get_db().collection(db.API_CACHE).document(uid).get()
    return snap.to_dict() if snap.exists else None


def _write_cache(uid: str, fields: dict, extra: dict, region_hint: str | None) -> None:
    from firebase_admin import firestore

    db.get_db().collection(db.API_CACHE).document(uid).set({
        "uid": uid, "player": fields, "extra_json": _extra_json(extra), "region_hint": region_hint,
        "fetched_at": firestore.SERVER_TIMESTAMP})


def _record(kind: str) -> None:
    """Counts one event in today's usage document. Failures never break a lookup."""
    try:
        from firebase_admin import firestore

        day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        db.get_db().collection(db.API_USAGE).document(day).set(
            {kind: firestore.Increment(1), "day": day}, merge=True)
    except Exception:                                                # noqa: BLE001
        log.warning("Could not record API usage '%s'", kind)


def _log_search(staff: dict | None, uid: str, region: str | None, source: str, error: str | None) -> None:
    if staff is None:
        return
    try:
        from firebase_admin import firestore

        db.get_db().collection(db.UID_SEARCH_LOGS).add({
            "uid": uid, "region": region, "source": source, "ok": error is None, "error": error,
            "staff_id": staff["id"], "staff_name": staff.get("display_name"),
            "created_at": firestore.SERVER_TIMESTAMP})
    except Exception:                                                # noqa: BLE001
        log.warning("Could not write the search log")


def _http_get(path: str, params: dict | None) -> tuple[int, dict | None]:
    import httpx

    try:
        r = httpx.get(BASE_URL + path, params=params, timeout=HTTP_TIMEOUT,
                      headers={"x-api-key": settings.gameskinbo_api_key, "Accept": "application/json"})
    except (httpx.TimeoutException, httpx.TransportError) as e:
        raise _Network(type(e).__name__) from None                  # the message never contains the key
    try:
        body = r.json()
    except ValueError:
        body = None
    return r.status_code, body


# ───────────── lookup ─────────────
_exhausted_until = 0.0


def _age(cached: dict) -> float:
    return (datetime.now(timezone.utc) - cached["fetched_at"]).total_seconds()


def _result(uid: str, cached: dict, source: str, warning: str | None = None, stale: bool = False) -> dict:
    extra = json.loads(cached.get("extra_json") or "{}")
    ts = cached["fetched_at"]
    return {"player": public_player(uid, cached["player"], extra), "source": source,
            "fetched_at": ts.isoformat(), "age_seconds": int(_age(cached)), "stale": stale, "warning": warning}


def _call_provider(uid: str, region: str | None) -> dict:
    """One provider request. Retries once, and only after a network failure or timeout."""
    params = {"uid": uid, **({"region": region} if region else {})}
    last = "provider_timeout"
    for attempt in (1, 2):
        try:
            status, body = _http_get("/ff-info/get", params)
            break
        except _Network:
            last = "provider_timeout"
            if attempt == 2:
                raise GameskinboError(last, 504) from None
    if status == 200:
        return body
    if status == 401:
        raise GameskinboError("provider_unauthorized", 502)
    if status == 429:
        if isinstance(body, dict) and ("limit" in body or "used" in body):
            raise GameskinboError("quota_exhausted", 503)
        raise GameskinboError("provider_rate_limited", 429, retry_after=60)
    if status in (402, 404):
        raise GameskinboError("provider_invalid_uid", 404)
    raise GameskinboError("provider_error", 502)


def lookup(uid_raw: str, region_raw: str | None = None, staff: dict | None = None,
           refresh: bool = False) -> dict:
    global _exhausted_until
    uid, region = normalize_uid(uid_raw), normalize_region(region_raw)
    cached = _read_cache(uid)
    ttl = timedelta(hours=get_settings()["cache_hours"]).total_seconds()
    _record("searches")

    if cached and not refresh and _age(cached) < ttl:
        _record("cache_hits")
        _log_search(staff, uid, region, "cache", None)
        return _result(uid, cached, "cache")

    def fail(err: GameskinboError, counter: str):
        _record(counter)
        _log_search(staff, uid, region, "error", err.code)
        if cached:                                                   # show old data, clearly marked
            return _result(uid, cached, "cache", warning=err.code, stale=True)
        raise err

    if not settings.gameskinbo_api_key:
        return fail(GameskinboError("api_not_configured", 503), "errors")
    if time.monotonic() < _exhausted_until:
        return fail(GameskinboError("quota_exhausted", 503), "quota_blocked")
    ok, retry = limiter.hit("gameskinbo:provider", max(1, settings.gameskinbo_rpm), 60)
    if not ok:
        err = GameskinboError("rate_limited_local", 429, retry_after=retry)
        _record("rate_limited")
        if cached:
            return _result(uid, cached, "cache", warning=err.code, stale=True)
        raise err

    _record("api_calls")
    try:
        body = _call_provider(uid, region)
        fields, extra = parse_response(body)
    except GameskinboError as err:
        if err.code == "quota_exhausted":
            _exhausted_until = time.monotonic() + EXHAUSTED_PAUSE_SECONDS
        return fail(err, "errors")
    _write_cache(uid, fields, extra, region)
    _log_search(staff, uid, region, "api", None)
    fresh = {"player": fields, "extra_json": _extra_json(extra), "fetched_at": datetime.now(timezone.utc)}
    return _result(uid, fresh, "api")


# ───────────── usage and provider quota ─────────────
_quota_cache: tuple[float, dict | None] | None = None


def fetch_quota() -> dict | None:
    """Asks the provider for its own numbers. Returns None when it does not answer clearly:
    the documentation is inconsistent about whether this endpoint accepts an API key."""
    global _quota_cache
    if _quota_cache and _quota_cache[0] > time.monotonic():
        return _quota_cache[1]
    out = None
    if settings.gameskinbo_api_key:
        try:
            status, body = _http_get("/api/usage", None)
            if status == 200 and isinstance(body, dict) and isinstance(body.get("limit"), (int, float)):
                out = {k: body.get(k) for k in ("used", "limit", "remaining", "plan")}
        except _Network:
            out = None
    _quota_cache = (time.monotonic() + 300, out)
    return out


def usage_summary(days: int = 31) -> dict:
    fs = db.get_db()
    now = datetime.now(timezone.utc)
    ids = [(now - timedelta(days=i)).strftime("%Y-%m-%d") for i in range(days)]
    docs = {s.id: s.to_dict() for s in fs.get_all([fs.collection(db.API_USAGE).document(i) for i in ids]) if s.exists}
    kinds = ("searches", "api_calls", "cache_hits", "errors", "rate_limited", "quota_blocked")
    month = now.strftime("%Y-%m")
    this_month = {k: sum(d.get(k, 0) for i, d in docs.items() if i.startswith(month)) for k in kinds}
    today = {k: docs.get(ids[0], {}).get(k, 0) for k in kinds}
    searches = this_month["searches"] or 0
    hit_rate = round(100 * this_month["cache_hits"] / searches, 1) if searches else None
    return {"month": month, "this_month": this_month, "today": today, "cache_hit_rate_percent": hit_rate,
            "last_days": [{"day": i, **{k: docs.get(i, {}).get(k, 0) for k in kinds}} for i in reversed(ids[:14])]}


def api_status() -> dict:
    key = settings.gameskinbo_api_key
    usage = usage_summary()
    quota = fetch_quota()
    warnings = []
    if not key:
        warnings.append("api_not_configured")
    if time.monotonic() < _exhausted_until:
        warnings.append("quota_exhausted")
    if quota and isinstance(quota.get("remaining"), (int, float)) and quota["remaining"] <= 5:
        warnings.append("quota_low")
    return {"configured": bool(key), "key_hint": ("••••" + key[-4:]) if len(key) >= 12 else ("••••" if key else None),
            "cache_hours": get_settings()["cache_hours"], "per_minute_limit": settings.gameskinbo_rpm,
            "regions": list(regions()), "usage": usage, "provider_quota": quota,
            "provider_quota_note": None if quota else "The provider did not report its quota. Check your GamesKinbo dashboard.",
            "warnings": warnings}


# ───────────── tournament participants ─────────────
def _cached_for(uids: list[str]) -> dict[str, dict]:
    fs = db.get_db()
    out: dict[str, dict] = {}
    for i in range(0, len(uids), 300):
        refs = [fs.collection(db.API_CACHE).document(u) for u in uids[i:i + 300]]
        out.update({s.id: s.to_dict() for s in fs.get_all(refs) if s.exists})
    return out


def participants_with_checks(tid: str) -> list[dict]:
    """Participants joined with whatever is ALREADY in the cache. Makes no provider requests."""
    from app.services import tournaments

    rows = [r for r in tournaments.participants_for_staff(tid) if r.get("ff_uid")]   # Ludo players have no UID
    cache = _cached_for(sorted({r["ff_uid"] for r in rows}))
    ttl = timedelta(hours=get_settings()["cache_hours"]).total_seconds()
    for r in rows:
        c = cache.get(r["ff_uid"])
        if not c:
            r["check"] = None
            continue
        p = c["player"]
        r["check"] = {"nickname": p.get("nickname"), "level": p.get("level"), "region": p.get("region"),
                      "likes": p.get("likes"), "br_max_rank": p.get("br_max_rank"),
                      "cs_max_rank": p.get("cs_max_rank"), "name_match": name_match(r["ff_name"], p.get("nickname")),
                      "checked_at": c["fetched_at"].isoformat(), "fresh": _age(c) < ttl}
    return rows


def plan_check(tid: str) -> dict:
    rows = participants_with_checks(tid)
    uids = {r["ff_uid"] for r in rows}
    needed = {r["ff_uid"] for r in rows if not r["check"] or not r["check"]["fresh"]}
    rpm = max(1, settings.gameskinbo_rpm)
    return {"participants": len(rows), "unique_uids": len(uids), "already_cached": len(uids) - len(needed),
            "api_calls_needed": len(needed), "estimated_minutes": round(len(needed) / rpm, 1)}


_jobs: dict[str, dict] = {}


def start_check_job(tid: str, max_calls: int, staff: dict) -> str:
    """Looks up uncached participants in the background, one at a time, inside the per-minute limit.
    Stops at max_calls so a large tournament cannot silently use up the monthly quota."""
    import threading
    import uuid

    needed = [r["ff_uid"] for r in participants_with_checks(tid) if not r["check"] or not r["check"]["fresh"]]
    needed = list(dict.fromkeys(needed))[:max_calls]
    job_id = uuid.uuid4().hex[:12]
    _jobs[job_id] = {"state": "running", "total": len(needed), "done": 0, "failed": 0, "stopped_reason": None}

    def run():
        job = _jobs[job_id]
        for uid in needed:
            while True:
                try:
                    lookup(uid, None, staff)
                    job["done"] += 1
                    break
                except GameskinboError as e:
                    if e.code == "rate_limited_local":
                        time.sleep((e.retry_after or 12) + 1)
                        continue
                    if e.code in ("quota_exhausted", "api_not_configured", "provider_unauthorized"):
                        job["state"], job["stopped_reason"] = "stopped", e.code
                        return
                    job["failed"] += 1
                    break
        job["state"] = "finished"

    threading.Thread(target=run, daemon=True).start()
    return job_id


def job_status(job_id: str) -> dict | None:
    return _jobs.get(job_id)


def recent_searches(limit: int = 50) -> list[dict]:
    from google.cloud.firestore import Query

    q = db.get_db().collection(db.UID_SEARCH_LOGS).order_by("created_at", direction=Query.DESCENDING).limit(min(limit, 200))
    out = []
    for s in q.stream():
        d = s.to_dict()
        ts = d.get("created_at")
        out.append({"uid": d["uid"], "region": d.get("region"), "source": d.get("source"), "ok": d.get("ok"),
                    "error": d.get("error"), "staff_name": d.get("staff_name"),
                    "created_at": ts.isoformat() if hasattr(ts, "isoformat") else None})
    return out

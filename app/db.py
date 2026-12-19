# app/db.py
"""Firestore access. The Admin SDK bypasses security rules, so every authorization
decision is made in our API layer, never in the client."""
from __future__ import annotations

import json
from functools import lru_cache

from app.config import settings

# Collection names live in one place so a typo can never create a stray collection.
USERS = "users"
WALLETS = "wallets"                # doc id = str(telegram_id)
LEDGER = "wallet_transactions"     # doc id = f"{uid}__{idempotency_key}" (see wallet.py)
COUNTERS = "counters"
TOURNAMENTS = "tournaments"
GAME_ROOMS = "game_rooms"
TOURNAMENT_PLAYERS = "tournament_players"
MATCHES = "matches"
BOT_CONTACTS = "bot_contacts"       # doc id = telegram id; written by the bot on /start and block events
PENDING_REFERRALS = "pending_referrals"  # doc id = telegram id; referral code from /start ref_CODE
FF_UID_LOCKS = "ff_uid_locks"       # doc id = ff_uid; value {uid}. One Free Fire UID belongs to one account
PROOF_HASHES = "proof_hashes"       # doc id = sha256 of the screenshot (duplicate-image detection)
MATCH_PROOFS = "match_proofs"
REWARDS = "rewards"
REFERRALS = "referrals"
DEVICES = "devices"                 # doc id = hash of the phone's random id; first account that used it
SUPPORT_TICKETS = "support_tickets"
SUPPORT_MESSAGES = "support_messages"
NOTIFICATIONS = "notifications"
NOTIFICATION_LOGS = "notification_logs"
CHANNEL_POSTS = "channel_posts"
STAFF_ACCOUNTS = "staff_accounts"
STAFF_ROLES = "staff_roles"
STAFF_SESSIONS = "staff_sessions"
AUDIT_LOGS = "audit_logs"
SYSTEM_SETTINGS = "system_settings"
API_CACHE = "api_cache"                 # doc id = Free Fire UID; latest GamesKinbo result
API_USAGE = "api_usage"                 # doc id = YYYY-MM-DD; daily counters
UID_SEARCH_LOGS = "uid_search_logs"     # one row per staff lookup
USER_NOTES = "user_notes"               # private moderation notes
DEPOSITS = "deposits"                   # doc id = D000123; reviewed by management
WITHDRAWALS = "withdrawals"             # doc id = W000123
PAYMENT_TXN_LOCKS = "payment_txn_locks" # doc id = {method}__{txn id}; one transaction id can be used once
STAFF_EVENTS = "staff_events"           # activity feed for the team dashboard and the admin bot
STAFF_STATS = "staff_stats"             # doc id = YYYY-MM-DD (Dhaka); daily counters


@lru_cache(maxsize=1)
def get_db():
    """Lazy import so unit tests of pure logic do not need firebase-admin installed."""
    import firebase_admin
    from firebase_admin import credentials, firestore

    if not firebase_admin._apps:
        if settings.firebase_credentials_json:
            cred = credentials.Certificate(json.loads(settings.firebase_credentials_json))
        elif settings.firebase_credentials_file:
            cred = credentials.Certificate(settings.firebase_credentials_file)
        else:
            raise RuntimeError("Firebase credentials are not configured")
        firebase_admin.initialize_app(cred)
    return firestore.client()


def next_sequence(name: str) -> int:
    """Atomic counter, used for human-friendly IDs (player IDs, ticket numbers, match IDs)."""
    from firebase_admin import firestore

    db = get_db()
    ref = db.collection(COUNTERS).document(name)

    @firestore.transactional
    def _bump(tx):
        snap = ref.get(transaction=tx)
        value = (snap.to_dict() or {}).get("value", 0) + 1
        tx.set(ref, {"value": value})
        return value

    return _bump(db.transaction())


def reserve_sequence(name: str, count: int) -> int:
    """Reserves `count` consecutive numbers in one transaction and returns the first (used for bulk creation)."""
    from firebase_admin import firestore

    db = get_db()
    ref = db.collection(COUNTERS).document(name)

    @firestore.transactional
    def _bump(tx):
        snap = ref.get(transaction=tx)
        start = (snap.to_dict() or {}).get("value", 0) + 1
        tx.set(ref, {"value": start + count - 1})
        return start

    return _bump(db.transaction())

from datetime import datetime, timedelta, timezone

import pytest

from app.config import settings
from app.routers import auth, referrals
from app.services import proofs, tournaments as T

NOW = datetime(2026, 12, 20, 12, 0, tzinfo=timezone.utc)


def tour(**kw):
    base = {"status": "upcoming", "starts_at": NOW + timedelta(hours=2), "player_count": 4,
            "joined_count": 0, "max_rooms": 3}
    return {**base, **kw}


def join(t, **kw):
    args = dict(uid=1, ff_uid="123456789", already_joined=False, lock_owner=None, bound_ff_uid=None)
    return T.plan_join(t, NOW, **{**args, **kw})


# ───────────── rooms fill and roll over ─────────────
def test_slots_roll_into_new_rooms():
    assert [T.slot_for(n, 4) for n in range(9)] == [
        (1, 1), (1, 2), (1, 3), (1, 4), (2, 1), (2, 2), (2, 3), (2, 4), (3, 1)]
    assert T.slot_for(19, 20) == (1, 20) and T.slot_for(20, 20) == (2, 1)


def test_room_progress_shown_before_joining():
    assert T.room_progress(0, 4, 3) == {"room_no": 1, "filled": 0, "slots_left": 4, "full": False}
    assert T.room_progress(3, 4, 3)["slots_left"] == 1
    assert T.room_progress(4, 4, 3) == {"room_no": 2, "filled": 0, "slots_left": 4, "full": False}
    assert T.room_progress(12, 4, 3)["full"] is True


def test_every_player_gets_a_unique_room_and_slot():
    seen = set()
    for n in range(12):
        plan = join(tour(joined_count=n))
        assert (plan["room_no"], plan["slot"]) not in seen
        seen.add((plan["room_no"], plan["slot"]))
    with pytest.raises(T.TournamentError, match="tournament_full"):
        join(tour(joined_count=12))


# ───────────── join rules ─────────────
@pytest.mark.parametrize("kw,code", [
    ({"t": tour(status="live")}, "tournament_not_open"),
    ({"t": tour(status="cancelled")}, "tournament_not_open"),
    ({"t": tour(starts_at=NOW - timedelta(minutes=1))}, "registration_closed"),
    ({"already_joined": True}, "already_joined"),
    ({"lock_owner": 99}, "ff_uid_used_by_another_account"),
    ({"bound_ff_uid": "999999999"}, "ff_uid_differs_from_your_registered_uid"),
])
def test_join_rejections(kw, code):
    t = kw.pop("t", tour())
    with pytest.raises(T.TournamentError, match=code):
        join(t, **kw)


def test_same_account_may_reuse_its_own_uid():
    assert join(tour(), lock_owner=1, bound_ff_uid="123456789")["slot"] == 1


@pytest.mark.parametrize("uid,ok", [("123456789", True), ("123456", True), ("12345", False),
                                     ("1234567890123456", False), ("12345678a", False),
                                     ("১২৩৪৫৬৭৮৯", False), ("123 456 789", False), ("", False)])
def test_ff_uid_format(uid, ok):
    assert bool(T.FF_UID_RE.match(uid)) is ok


def test_bengali_digits_become_the_same_uid_as_ascii_digits():
    assert T.normalize_digits("১২৩৪৫৬৭৮৯") == "123456789"
    assert T.normalize_digits(" 12৩456789 ") == "123456789"
    assert T.FF_UID_RE.match(T.normalize_digits("১২৩৪৫৬৭৮৯"))     # accepted, but stored as ASCII
    assert not T.FF_UID_RE.match("১২৩৪৫৬৭৮৯")                       # the raw form is never stored


def test_ff_name_cleaning_keeps_bangla_and_blocks_markup():
    assert T.clean_ff_name("  রাতুল   ভাই ") == "রাতুল ভাই"
    assert "<" not in T.clean_ff_name("Pro<script>X")
    for bad in ("", "a", "x" * 31, "<>"):
        with pytest.raises(T.TournamentError):
            T.clean_ff_name(bad)


def test_room_credentials_are_sealed_and_revealed_on_time(monkeypatch):
    from cryptography.fernet import Fernet
    monkeypatch.setattr(settings.__class__, "__eq__", object.__eq__, raising=False)
    object.__setattr__(settings, "field_encryption_key", Fernet.generate_key().decode())
    sealed = T.seal("RoomPass-টেস্ট-77")
    assert sealed.startswith("enc:") and "RoomPass" not in sealed
    assert T.unseal(sealed) == "RoomPass-টেস্ট-77"
    object.__setattr__(settings, "field_encryption_key", "any long passphrase typed on a phone 12345")
    s2 = T.seal("RoomPass-77")
    assert s2.startswith("enc:") and T.unseal(s2) == "RoomPass-77"
    object.__setattr__(settings, "field_encryption_key", "")
    assert T.unseal(T.seal("abc123")) == "abc123"
    assert T.reveal_time(NOW) == NOW - timedelta(minutes=15)


def test_public_view_exposes_no_secrets():
    d = {**tour(), "title_bn": "ক", "title_en": "A", "room_id_enc": "x", "created_by": "staff1"}
    out = T.public_tournament("T00001", d, NOW)
    assert "room_id_enc" not in out and "created_by" not in out
    assert out["joinable"] is True and out["current_room"]["slots_left"] == 4


# ───────────── proofs ─────────────
def ctx(**kw):
    start = NOW - timedelta(hours=1)
    base = dict(result_type="booyah", kills=5,
                match={"match_code": "M-T00001-1"},
                tournament={"status": "live", "starts_at": start},
                player={"match_code": "M-T00001-1", "status": "registered"},
                existing=None, now=NOW)
    return {**base, **kw}


def test_valid_submission_passes():
    proofs.plan_submit(**ctx())


@pytest.mark.parametrize("kw,code", [
    ({"result_type": "winner"}, "invalid_result_type"),
    ({"kills": -1}, "invalid_kills"), ({"kills": 61}, "invalid_kills"),
    ({"kills": True}, "invalid_kills"), ({"kills": 2.5}, "invalid_kills"),
    ({"match": None}, "match_not_found"),
    ({"player": None}, "not_a_participant"),
    ({"player": {"match_code": "M-T00001-2", "status": "registered"}}, "not_a_participant"),
    ({"player": {"match_code": "M-T00001-1", "status": "refunded"}}, "not_a_participant"),
    ({"tournament": {"status": "upcoming", "starts_at": NOW + timedelta(hours=1)}}, "match_not_started"),
    ({"tournament": {"status": "cancelled", "starts_at": NOW - timedelta(hours=1)}}, "match_not_started"),
    ({"tournament": {"status": "completed", "starts_at": NOW - timedelta(hours=80)}}, "submission_window_closed"),
    ({"existing": {"status": "pending"}}, "already_submitted"),
    ({"existing": {"status": "approved"}}, "already_submitted"),
])
def test_submission_rejections(kw, code):
    with pytest.raises(proofs.ProofError, match=code):
        proofs.plan_submit(**ctx(**kw))


def test_rejected_proof_can_be_resubmitted():
    proofs.plan_submit(**ctx(existing={"status": "rejected"}))


def test_reward_calculation():
    t = {"kill_cents": 10, "booyah_cents": 50}
    assert proofs.compute_reward(t, 7, True) == 120
    assert proofs.compute_reward(t, 7, False) == 70
    assert proofs.compute_reward(t, 0, False) == 0
    assert proofs.compute_reward({}, 9, True) == 0


def test_player_view_hides_internal_fields():
    d = {"match_code": "M-T00001-1", "result_type": "top5", "kills": 3, "booyah": False,
         "status": "rejected", "reject_reason": "Blurry", "thumb_url": "https://i.ibb.co/x.jpg",
         "sha256": "abc", "delete_url": "https://ibb.co/del", "reviewed_by": "staff7",
         "history": [{"by": "staff7"}], "submitted_at": None}
    v = proofs.public_proof("p1", d)
    for secret in ("sha256", "delete_url", "reviewed_by", "history", "image_url"):
        assert secret not in v
    assert v["reject_reason"] == "Blurry"


# ───────────── referrals ─────────────
def ev(**kw):
    base = dict(created_at=NOW - timedelta(days=2), now=NOW, bot_started=True, actions=3, burst=False)
    return referrals.evaluate(**{**base, **kw})


def test_referral_qualifies_only_when_genuinely_active():
    assert ev() == ("qualified", [])
    assert ev(actions=2)[0] == "pending"
    assert ev(bot_started=False)[0] == "pending"
    assert ev(created_at=NOW - timedelta(hours=3))[0] == "pending"


def test_burst_of_invitations_is_held_for_review():
    status, flags = ev(burst=True)
    assert status == "pending" and flags == ["burst_invites"]


def test_masked_name_hides_the_friends_identity():
    assert auth.mask_name("Rahim") == "R••••"
    assert auth.mask_name("রাতুল") == "র••••"
    assert auth.mask_name(None).startswith("P") and auth.mask_name("") .startswith("P")


def test_referral_link(monkeypatch):
    object.__setattr__(settings, "bot_username", "GameArenaBot")
    assert referrals.referral_link("ABCD2345") == "https://t.me/GameArenaBot?start=ref_ABCD2345"
    object.__setattr__(settings, "bot_username", "")
    assert referrals.referral_link("ABCD2345") is None


def test_proof_window_is_20_minutes_after_match_finished():
    base = NOW - timedelta(hours=1)
    def ctx2(done):
        c = {"tournament": {"status": "completed", "starts_at": base, "completed_at": done}}
        return ctx(**c)
    proofs.plan_submit(**ctx2(NOW - timedelta(minutes=19)))                 # inside 20 minutes
    with pytest.raises(proofs.ProofError) as e:
        proofs.plan_submit(**ctx2(NOW - timedelta(minutes=21)))             # too late
    assert e.value.code == "submission_window_closed"


def test_free_friday_style_tournament_and_50_players_allowed():
    assert T.MIN_PLAYERS <= 50 <= T.MAX_PLAYERS and T.MIN_PLAYERS <= 12 <= T.MAX_PLAYERS    # any number, typed by the team
    assert T.REVEAL_MINUTES_BEFORE == 15 and T.PROOF_WINDOW_MINUTES == 20


def test_proof_allowed_when_team_marked_live_before_start_time():
    """The team may press LIVE early; players must still be able to send proof then."""
    proofs.plan_submit(**ctx(tournament={"status": "live", "starts_at": NOW + timedelta(minutes=10)}))


# ───────────── channel / notice texts ─────────────
def test_new_tournament_post_has_date_time_fee_prize_and_escapes_html():
    from app.services import channel as C
    t = {"title_bn": "ফ্রি <b>ম্যাচ</b>", "title_en": "x", "starts_at": datetime(2026, 12, 18, 14, 30, tzinfo=timezone.utc),
         "player_count": 50, "entry_cents": 0, "prize_cents": 0, "kill_cents": 0, "booyah_cents": 100}
    txt = C.new_tournament_post(t)
    assert "&lt;b&gt;" in txt and "<b>ম্যাচ</b>" not in txt            # staff text cannot inject markup
    assert "শুক্রবার" in txt and "রাত ৮:৩০" in txt                   # 14:30 UTC = 20:30 in Bangladesh
    assert "ফ্রি" in txt and "শুধু বুইয়ায়" in txt and "১৫ মিনিট" in txt


def test_winner_and_withdraw_posts_show_no_private_data():
    from app.services import channel as C
    t = {"title_bn": "ম্যাচ"}
    w = C.winner_post(t, "Ratul", 100, 7, 3500)
    assert "Ratul" in w and "$1.00" in w and "৭" in w and "$35.00" in w
    p = C.withdraw_post("Ratul", "GA100001", 538, "bkash")
    assert "GA100001" in p and "$5.38" in p and "bKash" in p


def test_channel_enqueue_does_nothing_without_channel_id(monkeypatch):
    from app.services import channel as C
    from types import SimpleNamespace
    monkeypatch.setattr(C, "settings", SimpleNamespace(channel_id=""))
    assert C.enqueue("k", "text") is False


# ───────────── instant referral (fixed reward, one phone one referral) ─────────────
def test_referral_reward_is_fixed_four_cents():
    from app.core import money
    from app.services import appconfig
    assert money.REFERRAL_REWARD_CENTS == 4 and appconfig.referral_reward_cents() == 4


def test_referral_decision_rules():
    from app.services import referral as R
    assert R.decide(has_referrer=False, device_ok=True) == ("none", [])
    assert R.decide(has_referrer=True, device_ok=True) == ("qualified", [])
    assert R.decide(has_referrer=True, device_ok=False) == ("rejected", ["same_device"])
    assert R.decide(has_referrer=True, device_ok=None) == ("rejected", ["no_device_id"])


def test_device_hash_accepts_only_wellformed_ids():
    from app.services import referral as R
    good = "a1b2c3d4e5f60718293a4b5c6d7e8f90"
    assert R.device_hash(good) and R.device_hash(good) == R.device_hash(good) and good not in R.device_hash(good)
    for bad in (None, "", "short", "x" * 70, "has space in it 1234567", "<script>alert(1)</script>"):
        assert R.device_hash(bad) is None

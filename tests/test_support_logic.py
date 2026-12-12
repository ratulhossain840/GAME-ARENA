import io
import sys
import types

import pytest
from PIL import Image

from app.services import images, notifications, support


def _img(fmt="PNG", size=(40, 30), exif=False):
    buf = io.BytesIO()
    im = Image.new("RGB", size, (200, 30, 90))
    kw = {}
    if exif and fmt == "JPEG":
        e = Image.Exif(); e[0x010F] = "SecretPhoneMaker"; kw["exif"] = e
    im.save(buf, format=fmt, **kw)
    return buf.getvalue()


def test_valid_images_accepted_as_jpeg():
    for fmt in ("PNG", "JPEG", "WEBP"):
        c = images.clean_image(_img(fmt))
        assert c.mime == "image/jpeg" and len(c.sha256) == 64


def test_exif_removed():
    c = images.clean_image(_img("JPEG", exif=True))
    assert b"SecretPhoneMaker" not in c.data


def test_same_picture_same_hash_different_picture_different_hash():
    assert images.clean_image(_img()).sha256 == images.clean_image(_img()).sha256
    assert images.clean_image(_img(size=(41, 30))).sha256 != images.clean_image(_img()).sha256


@pytest.mark.parametrize("raw,code", [
    (b"", "empty_file"),
    (b"<?php system($_GET['x']); ?>", "unsupported_file_type"),
    (b"GIF89a" + b"\x00" * 50, "unsupported_file_type"),
    (b"<svg xmlns='http://www.w3.org/2000/svg'><script>alert(1)</script></svg>", "unsupported_file_type"),
    (b"\xff\xd8\xff" + b"garbage" * 20, "corrupt_image"),
    (b"\x89PNG\r\n\x1a\n" + b"junk", "corrupt_image"),
])
def test_bad_files_rejected(raw, code):
    with pytest.raises(images.ImageError) as e:
        images.clean_image(raw)
    assert e.value.code == code


def test_script_hidden_in_valid_png_is_stripped():
    raw = _img() + b"<script>alert(1)</script>"
    assert b"<script>" not in images.clean_image(raw).data


def test_size_limit():
    with pytest.raises(images.ImageError) as e:
        images.clean_image(_img(), max_bytes=10)
    assert e.value.code == "file_too_large"


def test_status_transitions():
    assert support.status_after_user_reply("resolved") == "open"
    assert support.status_after_user_reply("waiting_user") == "open"
    assert support.status_after_user_reply("in_progress") == "in_progress"
    assert support.status_after_staff_reply("open") == "waiting_user"
    assert support.status_after_staff_reply("in_progress") == "waiting_user"
    assert support.status_after_staff_reply("resolved") == "resolved"


def test_ticket_code_format_and_labels_complete():
    assert support.ticket_code(123) == "GA-T-000123"
    assert set(support.STATUS_LABEL) == set(support.STATUSES)
    for lbl in support.STATUS_LABEL.values():
        assert lbl["bn"] and lbl["en"]


def test_public_views_hide_internal_fields():
    t = support.public_ticket({"ticket_code": "GA-T-000001", "uid": 5, "category": "game",
                               "subject": "x", "status": "open", "assigned_to": "staff9",
                               "priority": "urgent", "created_at": None, "updated_at": None})
    assert "uid" not in t and "assigned_to" not in t and "priority" not in t
    m = support.public_message({"id": "a", "sender_type": "staff", "sender_staff_id": "staff9",
                                "body": "hi", "created_at": None})
    assert m["from"] == "team" and "sender_staff_id" not in m


def test_notification_preferences():
    off = {"support": False, "tournaments": False, "announcements": False, "wallet": False}
    assert notifications.telegram_allowed(off, "support") is False
    assert notifications.telegram_allowed(off, "account") is True          # security cannot be muted
    assert notifications.telegram_allowed({}, "match") is True
    assert notifications.telegram_allowed({"tournaments": False}, "match") is False


def test_retry_backoff_schedule():
    delays = [notifications.next_attempt_delay(i) for i in range(1, 7)]
    assert delays[0] == 120 and delays[-1] is None
    assert all(a < b for a, b in zip(delays[:4], delays[1:5]))


def test_telegram_text_escapes_markup_and_keeps_bangla():
    t = notifications.format_telegram_text(
        "bn", {"bn": "টিকেট <b>আপডেট</b>"}, {"bn": "ক্ষ জ্ঞ শ্রী দুর্গা & <script>"})
    assert "<script>" not in t and "&lt;script&gt;" in t
    assert "ক্ষ জ্ঞ শ্রী দুর্গা" in t and t.startswith("<b>টিকেট &lt;b&gt;")
    assert notifications.format_telegram_text("xx", {"en": "A"}, {"en": "B"}) == "<b>A</b>\n\nB"

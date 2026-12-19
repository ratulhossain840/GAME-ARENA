# app/routers/support.py
"""Player-facing Support Center API. Every route is scoped to the logged-in player."""
from __future__ import annotations

import re

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool

from app.config import settings
from app.deps import rate_limit_user
from app.services import images, support
from app.services.support import SupportError

router = APIRouter(prefix="/api/v1/support", tags=["support"])

_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_CODE = re.compile(r"^GA-T-[0-9]{6}$")


def clean_text(value: str, min_len: int, max_len: int, field: str) -> str:
    """Keeps Bangla and English intact (NFC-safe, only strips control characters)."""
    v = _CONTROL.sub("", value or "").strip()
    if not (min_len <= len(v) <= max_len):
        raise HTTPException(422, f"{field}_length_invalid")
    return v


def _check_code(code: str) -> str:
    if not _CODE.match(code):
        raise HTTPException(404, "ticket_not_found")
    return code


async def _read_attachment(file: UploadFile | None) -> str | None:
    if file is None or not file.filename:
        return None
    raw = await file.read(settings.upload_max_bytes + 1)      # never read more than the limit + 1
    try:
        clean = images.clean_image(raw)
        up = await run_in_threadpool(images.upload_to_imgbb, clean, "ga-support")
    except images.ImageError as e:
        raise HTTPException(400 if e.code != "image_upload_failed" else 502, e.code) from None
    return up["url"]


@router.get("/categories")
def categories(_: dict = Depends(rate_limit_user("support_meta", 30, 60, allow_inactive=True))):
    return {"categories": [
        {"id": "problem", "bn": "সমস্যা জানান", "en": "Report a Problem"},
        {"id": "technical", "bn": "প্রযুক্তিগত সমস্যা", "en": "Technical Issue"},
        {"id": "payment_info", "bn": "পেমেন্ট/একাউন্ট প্রশ্ন (শুধু তথ্যের জন্য)",
         "en": "Payment/Account Question (information only)"},
        {"id": "game", "bn": "গেম সংক্রান্ত সমস্যা", "en": "Game Issue"},
        {"id": "tournament", "bn": "টুর্নামেন্ট সংক্রান্ত সমস্যা", "en": "Tournament Issue"},
        {"id": "other", "bn": "অন্যান্য", "en": "Other"},
    ]}


@router.post("/tickets", status_code=201)
async def create_ticket(
    category: str = Form(...), subject: str = Form(...), message: str = Form(...),
    attachment: UploadFile | None = File(None),
    user: dict = Depends(rate_limit_user("ticket_create", 5, 600, allow_inactive=True)),
):
    subject = clean_text(subject, 3, 120, "subject")
    message = clean_text(message, 10, 4000, "message")
    url = await _read_attachment(attachment)
    try:
        return {"ticket": await run_in_threadpool(
            support.create_ticket, user["uid"], category, subject, message, url)}
    except SupportError as e:
        raise HTTPException(e.http, e.code) from None


@router.get("/tickets")
def my_tickets(user: dict = Depends(rate_limit_user("ticket_list", 30, 60, allow_inactive=True))):
    return {"tickets": support.list_tickets(user["uid"])}


@router.get("/tickets/{code}")
def conversation(code: str, user: dict = Depends(rate_limit_user("ticket_view", 60, 60, allow_inactive=True))):
    try:
        return support.get_conversation(user["uid"], _check_code(code))
    except SupportError as e:
        raise HTTPException(e.http, e.code) from None


@router.post("/tickets/{code}/reply")
async def reply(
    code: str, message: str = Form(...), attachment: UploadFile | None = File(None),
    user: dict = Depends(rate_limit_user("ticket_reply", 15, 300, allow_inactive=True)),
):
    message = clean_text(message, 1, 4000, "message")
    url = await _read_attachment(attachment)
    try:
        return await run_in_threadpool(support.user_reply, user["uid"], _check_code(code), message, url)
    except SupportError as e:
        raise HTTPException(e.http, e.code) from None

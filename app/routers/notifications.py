# app/routers/notifications.py
"""In-app notification center and Telegram notification preferences."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict

from app import db
from app.deps import invalidate_user, rate_limit_user
from app.services import notifications

router = APIRouter(prefix="/api/v1/notifications", tags=["notifications"])


class Prefs(BaseModel):
    model_config = ConfigDict(extra="forbid")      # unknown keys are rejected, not stored
    announcements: bool
    tournaments: bool
    support: bool
    wallet: bool


@router.get("")
def list_notifications(
    limit: int = Query(30, ge=1, le=100), unread_only: bool = False,
    user: dict = Depends(rate_limit_user("notif_list", 60, 60)),
):
    items = notifications.list_for_user(user["uid"], limit, unread_only)
    return {"items": items, "unread": notifications.unread_count(user["uid"])}


@router.get("/unread-count")
def unread(user: dict = Depends(rate_limit_user("notif_count", 60, 60))):
    return {"unread": notifications.unread_count(user["uid"])}


@router.post("/read-all")
def read_all(user: dict = Depends(rate_limit_user("notif_read", 30, 60))):
    return {"updated": notifications.mark_read(user["uid"])}


@router.post("/{notification_id}/read")
def read_one(notification_id: str, user: dict = Depends(rate_limit_user("notif_read", 30, 60))):
    if not (8 <= len(notification_id) <= 40) or not notification_id.isalnum():
        raise HTTPException(404, "not_found")
    return {"updated": notifications.mark_read(user["uid"], notification_id)}


@router.get("/preferences")
def get_prefs(user: dict = Depends(rate_limit_user("notif_prefs", 30, 60))):
    p = user.get("notif_prefs", {})
    return {"announcements": p.get("announcements", True), "tournaments": p.get("tournaments", True),
            "support": p.get("support", True), "wallet": p.get("wallet", True),
            "security": True, "security_locked": True}


@router.put("/preferences")
def set_prefs(body: Prefs, user: dict = Depends(rate_limit_user("notif_prefs", 30, 60))):
    new = {**body.model_dump(), "security": True}     # security alerts can never be disabled
    db.get_db().collection(db.USERS).document(str(user["uid"])).update({"notif_prefs": new})
    invalidate_user(user["uid"])
    return {**body.model_dump(), "security": True, "security_locked": True}

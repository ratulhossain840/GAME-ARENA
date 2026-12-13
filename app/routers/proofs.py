# app/routers/proofs.py
"""Player-facing screenshot proof API. Review happens in the private team dashboard."""
from __future__ import annotations

import re

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool

from app.config import settings
from app.deps import rate_limit_user
from app.services import proofs
from app.services.proofs import ProofError

router = APIRouter(prefix="/api/v1/proofs", tags=["proofs"])
_MATCH = re.compile(r"^M-T[0-9]{5,8}-[0-9]{1,3}$")


@router.post("", status_code=201)
async def submit(
    match_code: str = Form(..., max_length=30),
    result_type: str = Form(..., max_length=20),
    kills: int = Form(..., ge=0, le=proofs.MAX_KILLS),
    image: UploadFile = File(...),
    user: dict = Depends(rate_limit_user("proof_submit", 5, 600)),
):
    if not _MATCH.match(match_code):
        raise HTTPException(404, "match_not_found")
    raw = await image.read(settings.upload_max_bytes + 1)      # never read more than limit + 1 byte
    try:
        return await run_in_threadpool(proofs.submit, user["uid"], match_code, result_type, kills, raw)
    except ProofError as e:
        raise HTTPException(e.http, e.code) from None


@router.get("/mine")
async def my_proofs(user: dict = Depends(rate_limit_user("proof_mine", 30, 60))):
    return {"items": await run_in_threadpool(proofs.mine, user["uid"])}

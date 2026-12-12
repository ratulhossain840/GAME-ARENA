# app/services/images.py
"""Secure image intake + upload to imgbb (free). Used for support attachments and match screenshots.

Security rules:
  * The file type is decided by the actual bytes (magic numbers), never by the filename or the
    Content-Type header the client sends.
  * The image is fully decoded and re-encoded. That removes EXIF/GPS data and any payload hidden
    after the image, and proves the file really is an image.
  * The imgbb API key lives on the server only. The Mini App never sees it.
  * sha256 of the re-encoded pixels is returned so duplicate screenshots can be detected.
"""
from __future__ import annotations

import base64
import hashlib
import io
import logging
from dataclasses import dataclass

from app.config import settings

log = logging.getLogger("game_arena.images")

MAX_PIXELS = 25_000_000          # decompression-bomb guard (about 5000 x 5000)
MAX_SIDE = 2048                  # screenshots are downscaled to this before upload
IMGBB_URL = "https://api.imgbb.com/1/upload"


class ImageError(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class CleanImage:
    data: bytes
    mime: str
    sha256: str
    width: int
    height: int


def sniff_type(raw: bytes) -> str | None:
    """Returns 'jpeg', 'png', 'webp' or None, judged only from the leading bytes."""
    if raw[:3] == b"\xff\xd8\xff":
        return "jpeg"
    if raw[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return "webp"
    return None


def clean_image(raw: bytes, max_bytes: int | None = None) -> CleanImage:
    limit = max_bytes or settings.upload_max_bytes
    if not raw:
        raise ImageError("empty_file")
    if len(raw) > limit:
        raise ImageError("file_too_large")
    kind = sniff_type(raw)
    if kind is None:
        raise ImageError("unsupported_file_type")

    from PIL import Image, ImageOps, UnidentifiedImageError

    Image.MAX_IMAGE_PIXELS = MAX_PIXELS
    try:
        with Image.open(io.BytesIO(raw)) as probe:
            probe.verify()                                # structural check
        img = Image.open(io.BytesIO(raw))
        img.load()                                        # full decode
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
        raise ImageError("corrupt_image") from None

    img = ImageOps.exif_transpose(img)                    # honour phone rotation, then drop EXIF
    if img.width * img.height > MAX_PIXELS:
        raise ImageError("image_too_large")
    if img.mode not in ("RGB", "L"):
        img = img.convert("RGB")
    img.thumbnail((MAX_SIDE, MAX_SIDE))

    out = io.BytesIO()
    img.save(out, format="JPEG", quality=85, optimize=True)   # always JPEG: small and uniform
    data = out.getvalue()
    return CleanImage(data, "image/jpeg", hashlib.sha256(data).hexdigest(), img.width, img.height)


def upload_to_imgbb(image: CleanImage, name: str = "ga") -> dict:
    """Blocking call (run it in a threadpool). Returns {'url','thumb_url','delete_url'}."""
    if not settings.imgbb_api_key:
        raise ImageError("image_service_not_configured")
    import httpx

    try:
        r = httpx.post(
            IMGBB_URL,
            data={"key": settings.imgbb_api_key, "name": name[:40],
                  "image": base64.b64encode(image.data).decode()},
            timeout=30,
        )
        body = r.json()
    except (httpx.HTTPError, ValueError):
        log.warning("imgbb upload failed (network or bad response)")   # key is never logged
        raise ImageError("image_upload_failed") from None
    if r.status_code != 200 or not body.get("success"):
        log.warning("imgbb rejected upload: status=%s", r.status_code)
        raise ImageError("image_upload_failed")
    d = body["data"]
    url = d.get("url") or d.get("display_url")
    if not url or not url.startswith("https://"):
        raise ImageError("image_upload_failed")
    return {"url": url, "thumb_url": (d.get("thumb") or {}).get("url") or url,
            "delete_url": d.get("delete_url")}

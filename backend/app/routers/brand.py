"""Brand configuration endpoints (Curiosity.exe defaults, watermark, subtitle style, logo upload)."""

from __future__ import annotations

from io import BytesIO
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from PIL import Image

from app.config import get_settings
from app.database import db_session, utc_now_iso
from app.models import BrandSettingsModel
from app.security import require_admin_when_user_auth_enabled, write_audit_log
from app.services.project_repo import get_brand_settings
from app.services.storage_service import storage_manager

router = APIRouter(prefix="/brand", tags=["brand"])


@router.get("", response_model=BrandSettingsModel)
def read_brand_settings() -> BrandSettingsModel:
    return get_brand_settings()


@router.put(
    "",
    response_model=BrandSettingsModel,
    dependencies=[Depends(require_admin_when_user_auth_enabled)],
)
def update_brand_settings(payload: BrandSettingsModel, request: Request) -> BrandSettingsModel:
    now = utc_now_iso()
    with db_session() as conn:
        conn.execute(
            """
            UPDATE brand_settings
            SET brand_name = ?, positioning = ?, watermark_text = ?, watermark_enabled = ?,
                subtitle_style = ?, subtitle_primary_color = ?, subtitle_highlight_color = ?,
                default_voice = ?, default_voice_rate = ?, default_music_track = ?,
                outro_text = ?, cta_text = ?, updated_at = ?
            WHERE id = 1
            """,
            (
                payload.brand_name.strip(),
                payload.positioning.strip(),
                payload.watermark_text.strip(),
                int(payload.watermark_enabled),
                payload.subtitle_style,
                payload.subtitle_primary_color,
                payload.subtitle_highlight_color,
                payload.default_voice,
                payload.default_voice_rate,
                payload.default_music_track,
                payload.outro_text.strip(),
                payload.cta_text.strip(),
                now,
            ),
        )
    write_audit_log("brand.update", "brand_settings:1", f"brand={payload.brand_name.strip()}", request=request)
    return get_brand_settings()


@router.post(
    "/logo",
    response_model=BrandSettingsModel,
    dependencies=[Depends(require_admin_when_user_auth_enabled)],
)
async def upload_brand_logo(request: Request, file: UploadFile = File(...)) -> BrandSettingsModel:
    settings = get_settings()
    max_bytes = settings.max_upload_mb * 1024 * 1024
    raw = await file.read()
    if not raw or len(raw) > max_bytes:
        raise HTTPException(
            status_code=400,
            detail=f"Logo file must be non-empty and under {settings.max_upload_mb} MB.",
        )

    ext = Path(file.filename or "").suffix.lower()
    if ext not in {".png", ".jpg", ".jpeg", ".webp"}:
        raise HTTPException(status_code=400, detail="Logo must be PNG, JPG, or WebP.")

    try:
        with Image.open(BytesIO(raw)) as probe:
            probe.verify()
        with Image.open(BytesIO(raw)) as img:
            logo_rgba = img.convert("RGBA")
            logo_rgba.thumbnail((256, 256), Image.Resampling.LANCZOS)
            logo_dest = settings.uploads_dir / "brand_logo.png"
            logo_rgba.save(logo_dest, format="PNG")
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Invalid image file: {exc}") from exc

    storage_manager.upload_local_path(logo_dest, "image/png")

    with db_session() as conn:
        conn.execute(
            "UPDATE brand_settings SET logo_path = ?, updated_at = ? WHERE id = 1",
            (str(logo_dest), utc_now_iso()),
        )
    write_audit_log("brand.logo_upload", "brand_settings:1", logo_dest.name, request=request)
    return get_brand_settings()

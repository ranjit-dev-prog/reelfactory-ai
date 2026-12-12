"""Pipeline endpoints: scenes, visuals, voiceover, music, subtitles, and FFmpeg MP4 export."""

from __future__ import annotations

import json
import re
import uuid
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse

from app.config import get_settings
from app.database import db_session, safe_json_loads, utc_now_iso
from app.models import (
    CAMERA_MOVEMENTS,
    ChatbotGenerateRequest,
    ChatbotJobCreatedOut,
    ChatbotJobStatusOut,
    JobOut,
    ProjectOut,
    RenderRequest,
    ScenesGenerateRequest,
    SceneUpdateRequest,
    SceneVisualGenerateRequest,
    SubtitleGenerateRequest,
    VoiceoverRequest,
)
from app.security import GUEST_USER_ID, enforce_ai_rate_limit, require_resource_access, write_audit_log
from app.services.ai_provider import AIProviderError
from app.services.chatbot_pipeline import (
    create_chatbot_pipeline_job_record,
    create_retry_chatbot_job_record,
    dispatch_chatbot_job_worker,
    get_chatbot_job_status,
)
from app.services.job_manager import enqueue_render_job
from app.services.music_service import BUILTIN_TRACKS
from app.services.project_repo import get_brand_settings, get_project_out
from app.services.storage_service import storage_manager
from app.services.subtitle_service import generate_subtitles
from app.services.tts_service import CURATED_VOICES, generate_voiceover
from app.services.visual_service import (
    acquire_scene_visual,
    normalize_image_bytes_to_vertical,
    plan_scenes_for_script,
)

router = APIRouter(tags=["pipeline"])


def _authorize_project(project_id: str, request: Request) -> None:
    with db_session() as conn:
        row = conn.execute("SELECT user_id FROM projects WHERE id = ?", (project_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Project not found.")
    require_resource_access(request, row["user_id"])


@router.get("/audio/options")
def get_audio_options() -> dict[str, object]:
    settings = get_settings()
    custom_tracks = []
    for p in sorted(settings.music_dir.glob("custom_*.mp3")):
        custom_tracks.append({"id": p.stem, "label": f"Uploaded: {p.stem[7:]}", "bpm": 0})
    return {
        "voices": CURATED_VOICES,
        "music_tracks": [*BUILTIN_TRACKS, *custom_tracks],
        "camera_movements": CAMERA_MOVEMENTS,
    }


@router.post("/projects/{project_id}/scenes/generate", response_model=ProjectOut, dependencies=[Depends(enforce_ai_rate_limit)])
async def create_scene_storyboard(
    project_id: str, req: ScenesGenerateRequest, request: Request
) -> ProjectOut:
    _authorize_project(project_id, request)
    proj = get_project_out(project_id)
    if not proj:
        raise HTTPException(status_code=404, detail="Project not found.")
    if not proj.script:
        raise HTTPException(status_code=400, detail="Generate or save a script first.")

    try:
        planned = await plan_scenes_for_script(
            topic_title=proj.title,
            category=proj.category,
            script_parts=proj.script.model_dump(),
            scene_count=req.scene_count,
            visual_style=req.visual_style,
            provider=req.provider,
        )
    except AIProviderError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    now = utc_now_iso()
    with db_session() as conn:
        conn.execute("DELETE FROM scenes WHERE project_id = ?", (project_id,))
        for sc in planned:
            conn.execute(
                """
                INSERT INTO scenes (
                    id, project_id, scene_index, narration_segment, visual_description,
                    search_keywords, image_prompt, camera_movement, visual_style, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    str(uuid.uuid4()),
                    project_id,
                    sc["scene_index"],
                    sc["narration_segment"],
                    sc["visual_description"],
                    sc.get("search_keywords", ""),
                    sc["image_prompt"],
                    sc["camera_movement"],
                    sc["visual_style"],
                    now,
                ),
            )
        conn.execute(
            "UPDATE projects SET updated_at = ? WHERE id = ?",
            (now, project_id),
        )

    updated = get_project_out(project_id)
    assert updated is not None
    return updated


@router.put("/projects/{project_id}/scenes/{scene_index}", response_model=ProjectOut)
def update_scene_metadata(
    project_id: str, scene_index: int, req: SceneUpdateRequest, request: Request
) -> ProjectOut:
    _authorize_project(project_id, request)
    with db_session() as conn:
        row = conn.execute(
            "SELECT * FROM scenes WHERE project_id = ? AND scene_index = ?",
            (project_id, scene_index),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Scene not found.")
        conn.execute(
            """
            UPDATE scenes
            SET narration_segment = ?, visual_description = ?, image_prompt = ?,
                camera_movement = ?, visual_style = ?
            WHERE id = ?
            """,
            (
                (req.narration_segment if req.narration_segment is not None else row["narration_segment"]).strip(),
                (req.visual_description if req.visual_description is not None else row["visual_description"]).strip(),
                (req.image_prompt if req.image_prompt is not None else row["image_prompt"]).strip(),
                req.camera_movement if req.camera_movement in CAMERA_MOVEMENTS else row["camera_movement"],
                (req.visual_style if req.visual_style is not None else row["visual_style"]).strip(),
                row["id"],
            ),
        )
        conn.execute(
            "UPDATE projects SET updated_at = ? WHERE id = ?",
            (utc_now_iso(), project_id),
        )
    updated = get_project_out(project_id)
    assert updated is not None
    return updated


@router.post("/projects/{project_id}/scenes/visuals/generate", response_model=ProjectOut)
async def generate_scene_visuals(
    project_id: str, req: SceneVisualGenerateRequest, request: Request
) -> ProjectOut:
    _authorize_project(project_id, request)
    proj = get_project_out(project_id)
    if not proj:
        raise HTTPException(status_code=404, detail="Project not found.")
    if not proj.scenes:
        raise HTTPException(status_code=400, detail="Break the script into scenes first.")

    used_urls: set[str] = set()
    targets = [
        sc
        for sc in proj.scenes
        if req.scene_indices is None or sc.scene_index in req.scene_indices
    ]
    if not targets:
        raise HTTPException(status_code=400, detail="No matching scenes selected.")

    try:
        for sc in targets:
            dest_path, source_label, attribution = await acquire_scene_visual(
                project_id=project_id,
                scene=sc.model_dump(),
                total_scenes=len(proj.scenes),
                topic_title=proj.title,
                category=proj.category,
                source_mode=req.source,
                used_urls=used_urls,
            )
            storage_manager.upload_local_path(dest_path, "image/png")
            with db_session() as conn:
                conn.execute(
                    """
                    UPDATE scenes
                    SET image_path = ?, image_source = ?, attribution = ?
                    WHERE id = ?
                    """,
                    (str(dest_path), source_label, attribution, sc.id),
                )
    except AIProviderError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    with db_session() as conn:
        all_scenes = conn.execute(
            "SELECT image_path FROM scenes WHERE project_id = ?", (project_id,)
        ).fetchall()
        all_ready = all(
            bool(s["image_path"] and storage_manager.ensure_local_file(s["image_path"]))
            for s in all_scenes
        )
        if all_ready:
            conn.execute(
                "UPDATE projects SET status = CASE WHEN status IN ('draft', 'script_ready', 'script_approved') THEN 'visuals_ready' ELSE status END, updated_at = ? WHERE id = ?",
                (utc_now_iso(), project_id),
            )
    updated = get_project_out(project_id)
    assert updated is not None
    return updated


@router.post("/projects/{project_id}/scenes/{scene_index}/upload", response_model=ProjectOut)
async def upload_single_scene_image(
    project_id: str, scene_index: int, request: Request, file: UploadFile = File(...)
) -> ProjectOut:
    _authorize_project(project_id, request)
    settings = get_settings()
    max_bytes = settings.max_upload_mb * 1024 * 1024
    ext = Path(file.filename or "").suffix.lower()
    if ext not in {".png", ".jpg", ".jpeg", ".webp"}:
        raise HTTPException(status_code=400, detail="Supported image formats: PNG, JPG, JPEG, WebP.")
    raw = await file.read()
    if not raw or len(raw) > max_bytes:
        raise HTTPException(
            status_code=400,
            detail=f"Image must be non-empty and under {settings.max_upload_mb} MB.",
        )

    with db_session() as conn:
        sc = conn.execute(
            "SELECT * FROM scenes WHERE project_id = ? AND scene_index = ?",
            (project_id, scene_index),
        ).fetchone()
        if not sc:
            raise HTTPException(status_code=404, detail="Scene not found.")

    dest = settings.scenes_dir / project_id / f"scene_{scene_index + 1}.png"
    try:
        normalize_image_bytes_to_vertical(raw, dest)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    storage_manager.upload_local_path(dest, "image/png")

    with db_session() as conn:
        conn.execute(
            "UPDATE scenes SET image_path = ?, image_source = 'upload', attribution = ? WHERE id = ?",
            (str(dest), f"Uploaded: {file.filename}", sc["id"]),
        )
        all_scenes = conn.execute(
            "SELECT image_path FROM scenes WHERE project_id = ?", (project_id,)
        ).fetchall()
        if all(
            bool(s["image_path"] and storage_manager.ensure_local_file(s["image_path"]))
            for s in all_scenes
        ):
            conn.execute(
                "UPDATE projects SET status = CASE WHEN status IN ('draft', 'script_ready', 'script_approved') THEN 'visuals_ready' ELSE status END, updated_at = ? WHERE id = ?",
                (utc_now_iso(), project_id),
            )
    updated = get_project_out(project_id)
    assert updated is not None
    return updated


@router.post("/projects/{project_id}/scenes/upload-batch", response_model=ProjectOut)
async def upload_batch_scene_images(
    project_id: str, request: Request, files: list[UploadFile] = File(...)
) -> ProjectOut:
    """Import up to 8 images in order and assign them cleanly across scenes 1..N."""
    _authorize_project(project_id, request)
    settings = get_settings()
    max_bytes = settings.max_upload_mb * 1024 * 1024
    with db_session() as conn:
        scenes = conn.execute(
            "SELECT * FROM scenes WHERE project_id = ? ORDER BY scene_index ASC",
            (project_id,),
        ).fetchall()
    if not scenes:
        raise HTTPException(status_code=400, detail="Create scenes first before batch upload.")

    for idx, up in enumerate(files[: len(scenes)]):
        ext = Path(up.filename or "").suffix.lower()
        if ext not in {".png", ".jpg", ".jpeg", ".webp"}:
            raise HTTPException(
                status_code=400,
                detail=f"File '{up.filename}' must be PNG, JPG, JPEG, or WebP.",
            )
        raw = await up.read()
        if not raw or len(raw) > max_bytes:
            raise HTTPException(
                status_code=400,
                detail=f"File '{up.filename}' exceeds {settings.max_upload_mb} MB or is empty.",
            )
        sc = scenes[idx]
        dest = settings.scenes_dir / project_id / f"scene_{sc['scene_index'] + 1}.png"
        try:
            normalize_image_bytes_to_vertical(raw, dest)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        storage_manager.upload_local_path(dest, "image/png")
        with db_session() as conn:
            conn.execute(
                "UPDATE scenes SET image_path = ?, image_source = 'upload', attribution = ? WHERE id = ?",
                (str(dest), f"Uploaded: {up.filename}", sc["id"]),
            )

    with db_session() as conn:
        all_scenes = conn.execute(
            "SELECT image_path FROM scenes WHERE project_id = ?", (project_id,)
        ).fetchall()
        if all(
            bool(s["image_path"] and storage_manager.ensure_local_file(s["image_path"]))
            for s in all_scenes
        ):
            conn.execute(
                "UPDATE projects SET status = CASE WHEN status IN ('draft', 'script_ready', 'script_approved') THEN 'visuals_ready' ELSE status END, updated_at = ? WHERE id = ?",
                (utc_now_iso(), project_id),
            )
    updated = get_project_out(project_id)
    assert updated is not None
    return updated


@router.post("/projects/{project_id}/voiceover", response_model=ProjectOut)
async def create_voiceover(project_id: str, req: VoiceoverRequest, request: Request) -> ProjectOut:
    _authorize_project(project_id, request)
    proj = get_project_out(project_id)
    if not proj:
        raise HTTPException(status_code=404, detail="Project not found.")
    if not proj.script or not proj.script.full_narration.strip():
        raise HTTPException(status_code=400, detail="Generate or enter a script first.")

    try:
        vo_res = await generate_voiceover(
            project_id=project_id,
            text=proj.script.full_narration,
            voice_name=req.voice_name,
            rate=req.rate,
            engine=req.engine,
        )
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Voiceover generation failed: {exc}") from exc

    storage_manager.upload_local_path(vo_res["audio_path"], "audio/mpeg")

    with db_session() as conn:
        conn.execute(
            """
            UPDATE projects
            SET voice_name = ?, voice_rate = ?, voiceover_path = ?,
                voiceover_duration_sec = ?, voiceover_word_timings_json = ?,
                status = 'voiceover_ready', updated_at = ?
            WHERE id = ?
            """,
            (
                req.voice_name,
                req.rate,
                str(vo_res["audio_path"]),
                vo_res["duration_sec"],
                json.dumps(vo_res["word_timings"]),
                utc_now_iso(),
                project_id,
            ),
        )
    updated = get_project_out(project_id)
    assert updated is not None
    return updated


@router.post("/music/upload")
async def upload_custom_music(file: UploadFile = File(...)) -> dict[str, str]:
    settings = get_settings()
    max_bytes = settings.max_upload_mb * 1024 * 1024
    ext = Path(file.filename or "").suffix.lower()
    if ext not in {".mp3", ".wav", ".m4a"}:
        raise HTTPException(status_code=400, detail="Music file must be MP3, WAV, or M4A.")
    raw = await file.read()
    if not raw or len(raw) > max_bytes:
        raise HTTPException(
            status_code=400,
            detail=f"Music file must be non-empty and under {settings.max_upload_mb} MB.",
        )

    safe_stem = re.sub(r"[^A-Za-z0-9_-]+", "_", Path(file.filename or "track").stem)[:40]
    track_id = f"custom_{safe_stem}"
    dest = settings.music_dir / f"{track_id}{ext}"
    dest.write_bytes(raw)

    if ext != ".mp3":
        import subprocess
        from app.config import resolve_ffmpeg_executable

        ffmpeg_exe = resolve_ffmpeg_executable(settings.ffmpeg_path_override)
        if not ffmpeg_exe:
            dest.unlink(missing_ok=True)
            raise HTTPException(status_code=500, detail="FFmpeg required to convert audio.")
        mp3_dest = settings.music_dir / f"{track_id}.mp3"
        proc = subprocess.run(
            [ffmpeg_exe, "-y", "-i", str(dest), "-codec:a", "libmp3lame", "-b:a", "192k", str(mp3_dest)],
            capture_output=True,
            text=True,
            timeout=60,
        )
        dest.unlink(missing_ok=True)
        if proc.returncode != 0:
            raise HTTPException(status_code=400, detail="Failed to decode uploaded audio file.")
        storage_manager.upload_local_path(mp3_dest, "audio/mpeg")
    else:
        storage_manager.upload_local_path(dest, "audio/mpeg")

    return {"id": track_id, "label": f"Uploaded: {safe_stem}"}


@router.post("/projects/{project_id}/subtitles", response_model=ProjectOut)
async def create_subtitles(project_id: str, req: SubtitleGenerateRequest, request: Request) -> ProjectOut:
    _authorize_project(project_id, request)
    with db_session() as conn:
        row = conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Project not found.")
        vo_path_str = row["voiceover_path"]
        vo_dur = float(row["voiceover_duration_sec"] or 0.0)
        word_timings = safe_json_loads(row["voiceover_word_timings_json"], [])
        script_dict = safe_json_loads(row["script_json"], {})

    hydrated_vo = storage_manager.ensure_local_file(vo_path_str)
    if not hydrated_vo or not hydrated_vo.exists():
        raise HTTPException(status_code=400, detail="Generate a voiceover before generating subtitles.")

    narration_text = (
        script_dict.get("full_narration", "") if isinstance(script_dict, dict) else ""
    )
    brand = get_brand_settings()

    try:
        sub_res = await generate_subtitles(
            project_id=project_id,
            audio_path=hydrated_vo,
            narration_text=narration_text,
            audio_duration_sec=vo_dur,
            stored_word_timings=word_timings if isinstance(word_timings, list) else [],
            engine=req.engine,
            max_words_per_line=req.max_words_per_line,
            subtitle_style=brand.subtitle_style,
            primary_color_hex=brand.subtitle_primary_color,
            highlight_color_hex=brand.subtitle_highlight_color,
        )
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Subtitle generation failed: {exc}") from exc

    storage_manager.upload_local_path(sub_res["srt_path"], "text/plain; charset=utf-8")
    storage_manager.upload_local_path(sub_res["ass_path"], "text/plain; charset=utf-8")

    with db_session() as conn:
        conn.execute(
            """
            UPDATE projects
            SET subtitle_srt_path = ?, subtitle_ass_path = ?, subtitle_engine = ?,
                subtitle_segments_json = ?, status = 'subtitles_ready', updated_at = ?
            WHERE id = ?
            """,
            (
                str(sub_res["srt_path"]),
                str(sub_res["ass_path"]),
                sub_res["engine_used"],
                json.dumps(sub_res["segments"]),
                utc_now_iso(),
                project_id,
            ),
        )
    updated = get_project_out(project_id)
    assert updated is not None
    return updated


@router.post("/projects/{project_id}/render", response_model=JobOut, dependencies=[Depends(enforce_ai_rate_limit)])
def start_video_render(project_id: str, req: RenderRequest, request: Request) -> JobOut:
    _authorize_project(project_id, request)
    try:
        job = enqueue_render_job(project_id, req)
        write_audit_log("project.render", f"project:{project_id}", f"{req.aspect_ratio} / {req.export_preset}", request=request)
        return job
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/projects/{project_id}/job", response_model=JobOut | None)
def get_latest_job(project_id: str, request: Request) -> JobOut | None:
    _authorize_project(project_id, request)
    proj = get_project_out(project_id)
    if not proj:
        raise HTTPException(status_code=404, detail="Project not found.")
    return proj.latest_job


@router.get("/projects/{project_id}/download")
def download_rendered_video(project_id: str, request: Request) -> FileResponse:
    with db_session() as conn:
        row = conn.execute(
            "SELECT user_id, title, video_path FROM projects WHERE id = ?", (project_id,)
        ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Project not found.")
    require_resource_access(request, row["user_id"])
    video_path = storage_manager.ensure_local_file(row["video_path"])
    if not video_path or not video_path.exists():
        raise HTTPException(status_code=404, detail="Rendered MP4 does not exist yet.")

    safe_name = re.sub(r"[^A-Za-z0-9_-]+", "_", row["title"]).strip("_") or "reel"
    return FileResponse(
        path=str(video_path),
        media_type="video/mp4",
        filename=f"{safe_name}_1080x1920.mp4",
    )


@router.post(
    "/pipeline/generate",
    response_model=ChatbotJobCreatedOut,
    dependencies=[Depends(enforce_ai_rate_limit)],
)
def start_chatbot_pipeline(
    req: ChatbotGenerateRequest,
    background_tasks: BackgroundTasks,
    request: Request,
) -> ChatbotJobCreatedOut:
    """Create a 4-stage chatbot reel job, schedule BackgroundTasks worker, and return <300ms."""
    user = getattr(request.state, "user", None)
    user_id = user.get("id") if isinstance(user, dict) else GUEST_USER_ID
    created, req_data = create_chatbot_pipeline_job_record(req, user_id=user_id)
    background_tasks.add_task(dispatch_chatbot_job_worker, created.job_id, created.project_id, req_data)
    write_audit_log("pipeline.chatbot_generate", f"job:{created.job_id}", req.prompt[:120], request=request)
    return created


@router.get("/pipeline/jobs/{job_id}", response_model=ChatbotJobStatusOut)
def get_chatbot_pipeline_job(job_id: str, request: Request) -> ChatbotJobStatusOut:
    """Poll real-time 4-stage chatbot job progress, script, voiceover, clips, and final MP4."""
    job_status, owner_user_id = get_chatbot_job_status(job_id)
    if not job_status:
        raise HTTPException(status_code=404, detail="Pipeline job not found.")
    if owner_user_id is not None:
        require_resource_access(request, owner_user_id)
    return job_status


@router.post(
    "/pipeline/jobs/{job_id}/retry",
    response_model=ChatbotJobCreatedOut,
    dependencies=[Depends(enforce_ai_rate_limit)],
)
def retry_chatbot_pipeline_job(
    job_id: str,
    background_tasks: BackgroundTasks,
    request: Request,
) -> ChatbotJobCreatedOut:
    """Retry a failed job from the failed stage while preserving completed stage outputs."""
    try:
        created, req_data, resume_state, owner_user_id = create_retry_chatbot_job_record(job_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if owner_user_id is not None:
        require_resource_access(request, owner_user_id)
    background_tasks.add_task(
        dispatch_chatbot_job_worker,
        created.job_id,
        created.project_id,
        req_data,
        resume_state,
    )
    write_audit_log("pipeline.chatbot_retry", f"job:{created.job_id}", "retry preserved stages", request=request)
    return created

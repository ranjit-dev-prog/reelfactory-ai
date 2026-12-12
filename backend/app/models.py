"""Pydantic request/response schemas for ReelFactory AI."""

from __future__ import annotations

from typing import Any, Literal, Optional
from pydantic import BaseModel, Field, model_validator

TOPIC_CATEGORIES = [
    "Artificial Intelligence",
    "Future Technology",
    "Science",
    "Space",
    "Cybersecurity",
    "Human Psychology",
    "Historical Mysteries",
    "Interesting Facts",
]

CAMERA_MOVEMENTS = [
    "zoom_in",
    "zoom_out",
    "pan_left",
    "pan_right",
    "pan_up",
    "pan_down",
]


class FreeTierNotice(BaseModel):
    service: str
    status: str
    free_tier_limit: str
    notes: str


class SystemStatusResponse(BaseModel):
    app_name: str
    auth_required: bool = False
    storage_backend: str = "local_persistent"
    database_backend: str = "sqlite_wal"
    database_healthy: bool = True
    queue_backend: str = "local_threadpool"
    deployment_mode: str = "development"
    env_warnings: list[str] = Field(default_factory=list)
    ffmpeg_available: bool
    ffmpeg_path: Optional[str] = None
    ffprobe_available: bool
    gemini_configured: bool
    gemini_model: str
    ollama_reachable: bool
    ollama_configured_model: str = "qwen2.5:3b"
    ollama_model_ready: bool = False
    ollama_models: list[str] = Field(default_factory=list)
    hf_configured: bool
    edge_tts_installed: bool
    offline_tts_available: bool
    faster_whisper_installed: bool
    whisper_model: str
    free_tier_limitations: list[FreeTierNotice]


class AuthRegisterRequest(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    email: str = Field(min_length=5, max_length=160)
    password: str = Field(min_length=6, max_length=128)


class AuthLoginRequest(BaseModel):
    email: str = Field(min_length=5, max_length=160)
    password: str = Field(min_length=1, max_length=128)


class UserOut(BaseModel):
    id: str
    email: str
    name: str
    role: str
    created_at: str


class AuthResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=6, max_length=128)


class ForgotPasswordRequest(BaseModel):
    email: str = Field(min_length=5, max_length=160)


class ForgotPasswordResponse(BaseModel):
    message: str
    email_sent: bool = False


class AdminResetTokenRequest(BaseModel):
    user_id: str = Field(min_length=1, max_length=80)


class AdminResetTokenOut(BaseModel):
    email: str
    reset_token: str
    expires_at: str


class ResetPasswordRequest(BaseModel):
    email: str = Field(min_length=5, max_length=160)
    reset_token: str = Field(min_length=8, max_length=160)
    new_password: str = Field(min_length=6, max_length=128)


class UserRoleUpdateRequest(BaseModel):
    role: Literal["creator", "admin"]


class AuditLogOut(BaseModel):
    id: str
    user_id: Optional[str] = None
    user_email: Optional[str] = None
    action: str
    resource: str
    detail: str = ""
    ip_address: str = ""
    created_at: str


class ScheduledPostCreateRequest(BaseModel):
    project_id: Optional[str] = None
    title: str = Field(min_length=2, max_length=160)
    scheduled_date: str = Field(min_length=8, max_length=32)
    slot_label: str = Field(default="10:00 AM", max_length=40)
    platform: str = Field(default="Instagram Reels", max_length=60)
    notes: str = Field(default="", max_length=400)


class ScheduledPostOut(BaseModel):
    id: str
    user_id: Optional[str] = None
    project_id: Optional[str] = None
    title: str
    scheduled_date: str
    slot_label: str
    platform: str
    status: str
    notes: str = ""
    created_at: str
    updated_at: str


class AiProviderStatusOut(BaseModel):
    id: str
    name: str
    model: str
    capabilities: list[str]
    available: bool
    status: str
    estimated_cost: str
    notes: str


class OllamaHealthResponse(BaseModel):
    reachable: bool
    configured_model: str
    model_available: bool
    installed_models: list[str] = Field(default_factory=list)
    version: Optional[str] = None
    recommended_model: str = "qwen2.5:3b"
    error: Optional[str] = None


class AiGenerateRequest(BaseModel):
    prompt: str = Field(min_length=1, max_length=8000)
    system_instruction: Optional[str] = Field(default=None, max_length=2000)
    temperature: float = Field(default=0.7, ge=0.0, le=1.5)
    stream: bool = False


class AiGenerateResponse(BaseModel):
    model: str
    response: str
    engine_used: str
    done_reason: Optional[str] = None


class BrandSettingsModel(BaseModel):
    brand_name: str = Field(min_length=1, max_length=80)
    positioning: str = Field(min_length=1, max_length=250)
    logo_path: Optional[str] = None
    watermark_text: str = Field(default="", max_length=60)
    watermark_enabled: bool = False
    subtitle_style: Literal["bold_highlight", "clean_boxed", "minimal_caption"] = "bold_highlight"
    subtitle_primary_color: str = "#FFFFFF"
    subtitle_highlight_color: str = "#38BDF8"
    default_voice: str = "en-US-AndrewNeural"
    default_voice_rate: str = "+0%"
    default_music_track: str = "ambient_deep_space"
    outro_text: str = "Follow Curiosity.exe"
    cta_text: str = "Follow Curiosity.exe for daily discoveries in AI, science, and the future."


class TopicGenerateRequest(BaseModel):
    category: str = "Artificial Intelligence"
    count: int = Field(default=10, ge=1, le=10)
    seed_keyword: Optional[str] = Field(default=None, max_length=120)
    provider: Literal["auto", "gemini", "ollama", "wikipedia"] = "auto"


class TopicCreateRequest(BaseModel):
    title: str = Field(min_length=3, max_length=180)
    category: str = "Artificial Intelligence"
    hook: Optional[str] = None
    description: Optional[str] = None
    suggested_duration_sec: int = Field(default=38, ge=25, le=60)
    target_audience: str = "Curious global tech & science viewers"


class TopicOut(BaseModel):
    id: str
    title: str
    hook: str
    description: str
    category: str
    suggested_duration_sec: int
    target_audience: str
    source_engine: str
    status: str
    created_at: str


class ProjectCreateRequest(BaseModel):
    title: str = Field(min_length=3, max_length=180)
    category: str = "Artificial Intelligence"
    target_audience: str = "Curious global tech & science viewers"
    topic_id: Optional[str] = None


class ScriptStructure(BaseModel):
    title: str = ""
    hook_3s: str
    intro_5s: str
    main_body: str
    ending: str
    cta: str
    full_narration: str
    word_count: int
    estimated_duration_sec: float
    factual_notes: str
    engine_used: str
    on_screen_text: str = ""
    suggested_music_style: str = "ambient_deep_space"
    caption_text: str = ""
    hashtags: list[str] = Field(default_factory=list)


class GeminiScriptResponseSchema(BaseModel):
    title: str = Field(min_length=3, max_length=180)
    hook_3s: str = Field(min_length=4, max_length=240)
    intro_5s: str = Field(min_length=4, max_length=320)
    main_body: str = Field(min_length=12, max_length=2000)
    ending: str = Field(min_length=4, max_length=320)
    cta: str = Field(min_length=3, max_length=240)
    on_screen_text: str = Field(default="", max_length=100)
    suggested_music_style: str = Field(default="ambient_deep_space", max_length=80)
    factual_notes: str = Field(default="", max_length=500)
    caption_text: str = Field(default="", max_length=260)
    hashtags: list[str] = Field(default_factory=list)


class GeminiSceneItemSchema(BaseModel):
    narration_segment: str = Field(default="", max_length=400)
    visual_description: str = Field(min_length=4, max_length=320)
    search_keywords: str = Field(default="", max_length=160)
    image_prompt: str = Field(min_length=4, max_length=420)
    on_screen_text: str = Field(default="", max_length=80)
    camera_movement: str = Field(default="zoom_in", max_length=40)


class GeminiStoryboardSchema(BaseModel):
    scenes: list[GeminiSceneItemSchema] = Field(min_length=1, max_length=10)


class ScriptGenerateRequest(BaseModel):
    topic_title: Optional[str] = None
    category: Optional[str] = None
    target_duration_sec: int = Field(default=38, ge=30, le=45)
    provider: Literal["auto", "gemini", "ollama", "wikipedia"] = "auto"
    tone_notes: Optional[str] = None


class ScriptUpdateRequest(BaseModel):
    hook_3s: str
    intro_5s: str
    main_body: str
    ending: str
    cta: str
    factual_notes: Optional[str] = None
    caption_text: Optional[str] = None
    hashtags: Optional[list[str]] = None
    approved: bool = False


class SceneOut(BaseModel):
    id: str
    project_id: str
    scene_index: int
    narration_segment: str
    visual_description: str
    search_keywords: str = ""
    image_prompt: str
    camera_movement: str
    visual_style: str
    image_path: Optional[str] = None
    image_url: Optional[str] = None
    image_source: Optional[str] = None
    attribution: Optional[str] = None
    duration_sec: Optional[float] = None


class ScenesGenerateRequest(BaseModel):
    scene_count: int = Field(default=6, ge=5, le=8)
    visual_style: str = "cinematic dark futuristic editorial, moody neon cyan & slate lighting"
    provider: Literal["auto", "gemini", "ollama", "rule_based"] = "auto"


class SceneUpdateRequest(BaseModel):
    narration_segment: Optional[str] = None
    visual_description: Optional[str] = None
    image_prompt: Optional[str] = None
    camera_movement: Optional[str] = None
    visual_style: Optional[str] = None


class SceneVisualGenerateRequest(BaseModel):
    source: Literal["auto_free", "pillow_studio", "nasa", "wikimedia", "pexels", "huggingface", "gemini_imagen"] = "auto_free"
    scene_indices: Optional[list[int]] = None


class VoiceoverRequest(BaseModel):
    voice_name: str = "en-US-AndrewNeural"
    rate: str = "+0%"
    engine: Literal["auto", "edge_tts", "offline_sapi"] = "auto"


class SubtitleGenerateRequest(BaseModel):
    engine: Literal["auto", "faster_whisper", "word_timing"] = "auto"
    max_words_per_line: int = Field(default=4, ge=2, le=8)


ASPECT_RATIOS = ["9:16", "16:9", "1:1"]
EXPORT_PRESETS = ["high", "balanced", "compact"]
COLOR_PRESETS = ["none", "cinematic_cool", "warm_contrast", "vibrant_pop", "mono_noir"]
TEXT_POSITIONS = ["top", "center", "bottom"]


class RenderRequest(BaseModel):
    music_track: str = "ambient_deep_space"
    music_volume: float = Field(default=0.14, ge=0.0, le=0.5)
    sfx_enabled: bool = True
    burn_subtitles: bool = True
    include_watermark: bool = False
    aspect_ratio: Literal["9:16", "16:9", "1:1"] = "9:16"
    color_preset: Literal["none", "cinematic_cool", "warm_contrast", "vibrant_pop", "mono_noir"] = "none"
    export_preset: Literal["high", "balanced", "compact"] = "high"


class JobOut(BaseModel):
    id: str
    project_id: str
    job_type: str
    status: str
    progress: int
    current_step: str
    error_message: Optional[str] = None
    started_at: Optional[str] = None
    completed_at: Optional[str] = None
    created_at: str


class ProjectOut(BaseModel):
    id: str
    topic_id: Optional[str] = None
    title: str
    category: str
    target_audience: str
    status: str
    script: Optional[ScriptStructure] = None
    script_approved: bool = False
    voice_name: str
    voice_rate: str
    voiceover_url: Optional[str] = None
    voiceover_duration_sec: Optional[float] = None
    music_track: str
    music_volume: float
    sfx_enabled: bool
    subtitle_srt_url: Optional[str] = None
    subtitle_ass_url: Optional[str] = None
    subtitle_engine: Optional[str] = None
    subtitle_segments: list[dict] = Field(default_factory=list)
    video_url: Optional[str] = None
    thumbnail_url: Optional[str] = None
    video_duration_sec: Optional[float] = None
    caption_text: Optional[str] = None
    hashtags: list[str] = Field(default_factory=list)
    error_message: Optional[str] = None
    scenes: list[SceneOut] = Field(default_factory=list)
    latest_job: Optional[JobOut] = None
    created_at: str
    updated_at: str


class MediaClipOut(BaseModel):
    id: str
    title: str
    filename: str
    media_type: Literal["video", "image"]
    media_url: Optional[str] = None
    thumbnail_url: Optional[str] = None
    storage_key: Optional[str] = None
    duration_sec: float
    width: int
    height: int
    fps: float
    has_audio: bool
    tags: str = ""
    created_at: str


class TimelineClipSegment(BaseModel):
    clip_id: str
    trim_start: float = Field(default=0.0, ge=0.0)
    trim_end: Optional[float] = Field(default=None, gt=0.0)
    speed: float = Field(default=1.0, ge=0.5, le=2.0)
    transition: Literal["fade", "wipeleft", "smoothleft", "fadeblack", "slideleft"] = "fade"
    text_label: str = Field(default="", max_length=80)


class ClipAutoArrangeRequest(BaseModel):
    topic_title: str = Field(min_length=2, max_length=180)
    script_text: Optional[str] = Field(default=None, max_length=4000)
    clip_ids: list[str] = Field(min_length=1)
    target_duration_sec: int = Field(default=30, ge=6, le=90)
    provider: Literal["auto", "gemini", "ollama", "rule_based"] = "auto"


class EditorTimelineCreateRequest(BaseModel):
    title: str = Field(min_length=2, max_length=160)
    aspect_ratio: Literal["9:16", "16:9", "1:1"] = "9:16"
    export_preset: Literal["high", "balanced", "compact"] = "high"
    color_preset: Literal["none", "cinematic_cool", "warm_contrast", "vibrant_pop", "mono_noir"] = "none"
    text_overlay_text: str = Field(default="", max_length=120)
    text_overlay_position: Literal["top", "center", "bottom"] = "top"
    watermark_enabled: bool = False
    watermark_text: str = Field(default="", max_length=60)
    music_track: str = "ambient_deep_space"
    music_volume: float = Field(default=0.14, ge=0.0, le=0.5)
    clips: list[TimelineClipSegment] = Field(default_factory=list)


class EditorTimelineUpdateRequest(BaseModel):
    title: Optional[str] = Field(default=None, min_length=2, max_length=160)
    aspect_ratio: Optional[Literal["9:16", "16:9", "1:1"]] = None
    export_preset: Optional[Literal["high", "balanced", "compact"]] = None
    color_preset: Optional[Literal["none", "cinematic_cool", "warm_contrast", "vibrant_pop", "mono_noir"]] = None
    text_overlay_text: Optional[str] = Field(default=None, max_length=120)
    text_overlay_position: Optional[Literal["top", "center", "bottom"]] = None
    watermark_enabled: Optional[bool] = None
    watermark_text: Optional[str] = Field(default=None, max_length=60)
    music_track: Optional[str] = None
    music_volume: Optional[float] = Field(default=None, ge=0.0, le=0.5)
    clips: Optional[list[TimelineClipSegment]] = None


class EditorTimelineOut(BaseModel):
    id: str
    title: str
    aspect_ratio: str
    export_preset: str
    color_preset: str
    text_overlay_text: str
    text_overlay_position: str
    watermark_enabled: bool
    watermark_text: str
    music_track: str
    music_volume: float
    clips: list[TimelineClipSegment]
    status: str
    progress: int
    current_step: str
    output_url: Optional[str] = None
    thumbnail_url: Optional[str] = None
    storage_url: Optional[str] = None
    output_duration_sec: Optional[float] = None
    error_message: Optional[str] = None
    created_at: str
    updated_at: str


class ChatbotGenerateRequest(BaseModel):
    prompt: str = Field(default="", max_length=2000)
    topic: Optional[str] = Field(default=None, max_length=2000)
    tone: str = Field(default="Viral Hook", max_length=40)
    duration_seconds: Literal[15, 30, 60] = 30
    voice_name: str = Field(default="en-US-AndrewNeural", max_length=80)
    voice: Optional[str] = Field(default=None, max_length=80)
    voice_rate: str = Field(default="+0%", max_length=12)
    aspect_ratio: Literal["9:16", "16:9", "1:1"] = "9:16"
    include_watermark: bool = False
    music_track: str = Field(default="ambient_deep_space", max_length=60)

    @model_validator(mode="after")
    def _normalize_inputs(self) -> "ChatbotGenerateRequest":
        text = (self.prompt or self.topic or "").strip()
        if len(text) < 3:
            raise ValueError("Please provide a topic or prompt of at least 3 characters.")
        self.prompt = text
        if self.voice and self.voice.strip():
            self.voice_name = self.voice.strip()
        if not self.tone or not self.tone.strip():
            self.tone = "Viral Hook"
        return self


class ChatbotStageItem(BaseModel):
    key: str
    label: str
    status: Literal["pending", "running", "completed", "failed"] = "pending"


class ChatbotSceneOut(BaseModel):
    scene_index: int
    narration: str
    visual_prompt: str
    camera_movement: str = "zoom_in"
    image_url: Optional[str] = None
    duration_sec: float = 0.0
    source_attribution: str = ""


class ChatbotJobCreatedOut(BaseModel):
    job_id: str
    project_id: str
    status: str = "queued"
    progress: int = 0
    current_step: str = "Queued for story & script generation"


class ChatbotJobStatusOut(BaseModel):
    job_id: str
    project_id: Optional[str] = None
    status: str
    progress: int = 0
    current_step: str = ""
    tone: str = "Engaging"
    duration_seconds: int = 30
    voice_name: str = "en-US-AndrewNeural"
    stages: list[ChatbotStageItem] = Field(default_factory=list)
    script: Optional[dict[str, Any]] = None
    audio_url: Optional[str] = None
    clips: list[ChatbotSceneOut] = Field(default_factory=list)
    video_url: Optional[str] = None
    thumbnail_url: Optional[str] = None
    storage_url: Optional[str] = None
    duration_sec: Optional[float] = None
    error_message: Optional[str] = None
    created_at: Optional[str] = None
    updated_at: Optional[str] = None

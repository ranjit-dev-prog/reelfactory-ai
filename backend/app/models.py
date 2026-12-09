"""Pydantic request/response schemas for ReelFactory AI."""

from __future__ import annotations

from typing import Literal, Optional
from pydantic import BaseModel, Field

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
    ffmpeg_available: bool
    ffmpeg_path: Optional[str] = None
    ffprobe_available: bool
    gemini_configured: bool
    gemini_model: str
    ollama_reachable: bool
    ollama_models: list[str] = Field(default_factory=list)
    hf_configured: bool
    edge_tts_installed: bool
    offline_tts_available: bool
    faster_whisper_installed: bool
    whisper_model: str
    free_tier_limitations: list[FreeTierNotice]


class BrandSettingsModel(BaseModel):
    brand_name: str = Field(min_length=1, max_length=80)
    positioning: str = Field(min_length=1, max_length=250)
    logo_path: Optional[str] = None
    watermark_text: str = Field(default="Curiosity.exe", max_length=60)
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
    caption_text: str = ""
    hashtags: list[str] = Field(default_factory=list)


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
    source: Literal["auto_free", "pillow_studio", "nasa", "wikimedia", "huggingface"] = "auto_free"
    scene_indices: Optional[list[int]] = None


class VoiceoverRequest(BaseModel):
    voice_name: str = "en-US-AndrewNeural"
    rate: str = "+0%"
    engine: Literal["auto", "edge_tts", "offline_sapi"] = "auto"


class SubtitleGenerateRequest(BaseModel):
    engine: Literal["auto", "faster_whisper", "word_timing"] = "auto"
    max_words_per_line: int = Field(default=4, ge=2, le=8)


class RenderRequest(BaseModel):
    music_track: str = "ambient_deep_space"
    music_volume: float = Field(default=0.14, ge=0.0, le=0.5)
    sfx_enabled: bool = True
    burn_subtitles: bool = True
    include_watermark: bool = False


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

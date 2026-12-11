const rawDefaultApiBase =
  process.env.NEXT_PUBLIC_API_URL || process.env.NEXT_PUBLIC_API_BASE_URL;
const DEFAULT_API_BASE = (
  rawDefaultApiBase === "same-origin" || !rawDefaultApiBase
    ? ""
    : rawDefaultApiBase
).replace(/\/+$/, "");

const LEGACY_API_BASE_STORAGE_KEY = "reelfactory_api_base";
const API_TOKEN_STORAGE_KEY = "reelfactory_api_token";

export const API_BASE = DEFAULT_API_BASE;

function _isLocalOrInsecureOnHttps(url: string): boolean {
  if (typeof window === "undefined") return false;
  if (window.location.protocol !== "https:") return false;
  const trimmed = url.trim().toLowerCase();
  if (trimmed.startsWith("http://")) return true;
  try {
    const parsed = new URL(trimmed);
    const host = parsed.hostname;
    return (
      host === "localhost" ||
      host === "::1" ||
      host === "[::1]" ||
      /^\d{1,3}(?:\.\d{1,3}){3}$/.test(host)
    );
  } catch {
    return false;
  }
}

export function getApiBase(): string {
  // Always discard any stale client-saved backend URL overrides so all users stay on the production endpoint.
  if (typeof window !== "undefined") {
    try {
      window.localStorage.removeItem(LEGACY_API_BASE_STORAGE_KEY);
    } catch {
      // ignore storage errors
    }
  }
  if (_isLocalOrInsecureOnHttps(DEFAULT_API_BASE)) {
    return "";
  }
  return DEFAULT_API_BASE;
}

export function getApiToken(): string {
  if (typeof window !== "undefined") {
    try {
      return window.localStorage.getItem(API_TOKEN_STORAGE_KEY)?.trim() || "";
    } catch {
      return "";
    }
  }
  return "";
}

export function setApiToken(token: string): void {
  if (typeof window === "undefined") return;
  const cleaned = token.trim();
  if (cleaned) {
    window.localStorage.setItem(API_TOKEN_STORAGE_KEY, cleaned);
  } else {
    window.localStorage.removeItem(API_TOKEN_STORAGE_KEY);
  }
}

export function appendAuthQuery(url: string): string {
  const token = getApiToken();
  if (!token) return url;
  const sep = url.includes("?") ? "&" : "?";
  return `${url}${sep}token=${encodeURIComponent(token)}`;
}

export function mediaUrl(path?: string | null): string | null {
  if (!path) return null;
  const full = path.startsWith("http://") || path.startsWith("https://") ? path : `${getApiBase()}${path}`;
  if (full.includes("sig=")) return full;
  return appendAuthQuery(full);
}

export interface FreeTierNotice {
  service: string;
  status: string;
  free_tier_limit: string;
  notes: string;
}

export interface SystemStatus {
  app_name: string;
  auth_required?: boolean;
  storage_backend?: string;
  database_backend?: string;
  database_healthy?: boolean;
  queue_backend?: string;
  deployment_mode?: string;
  env_warnings?: string[];
  ffmpeg_available: boolean;
  ffmpeg_path?: string | null;
  ffprobe_available: boolean;
  gemini_configured: boolean;
  gemini_model: string;
  ollama_reachable: boolean;
  ollama_configured_model?: string;
  ollama_model_ready?: boolean;
  ollama_models: string[];
  hf_configured: boolean;
  edge_tts_installed: boolean;
  offline_tts_available: boolean;
  faster_whisper_installed: boolean;
  whisper_model: string;
  free_tier_limitations: FreeTierNotice[];
}

export interface OllamaHealth {
  reachable: boolean;
  configured_model: string;
  model_available: boolean;
  installed_models: string[];
  version?: string | null;
  recommended_model: string;
  error?: string | null;
}

export interface AiGenerateResult {
  model: string;
  response: string;
  engine_used: string;
  done_reason?: string | null;
}

export interface AuthUser {
  id: string;
  email: string;
  name: string;
  role: string;
  created_at: string;
}

export interface AuthStatusResponse {
  auth_required: boolean;
  user_auth_enabled: boolean;
  authenticated: boolean;
  user?: AuthUser | null;
}

export interface AuthResponse {
  access_token: string;
  token_type: string;
  user: AuthUser;
}

export interface AuditLogEntry {
  id: string;
  user_id?: string | null;
  user_email?: string | null;
  action: string;
  resource: string;
  detail: string;
  ip_address: string;
  created_at: string;
}

export interface ScheduledPost {
  id: string;
  user_id?: string | null;
  project_id?: string | null;
  title: string;
  scheduled_date: string;
  slot_label: string;
  platform: string;
  status: string;
  notes: string;
  created_at: string;
  updated_at: string;
}

export interface AiProviderStatus {
  id: string;
  name: string;
  model: string;
  capabilities: string[];
  available: boolean;
  status: string;
  estimated_cost: string;
  notes: string;
}

export interface MediaClip {
  id: string;
  title: string;
  filename: string;
  media_type: "video" | "image";
  media_url?: string | null;
  thumbnail_url?: string | null;
  storage_key?: string | null;
  duration_sec: number;
  width: number;
  height: number;
  fps: number;
  has_audio: boolean;
  tags: string;
  created_at: string;
}

export interface TimelineClipSegment {
  clip_id: string;
  trim_start: number;
  trim_end?: number | null;
  speed: number;
  transition: "fade" | "wipeleft" | "smoothleft" | "fadeblack" | "slideleft";
  text_label: string;
}

export interface EditorTimeline {
  id: string;
  title: string;
  aspect_ratio: "9:16" | "16:9" | "1:1";
  export_preset: "high" | "balanced" | "compact";
  color_preset: "none" | "cinematic_cool" | "warm_contrast" | "vibrant_pop" | "mono_noir";
  text_overlay_text: string;
  text_overlay_position: "top" | "center" | "bottom";
  watermark_enabled: boolean;
  watermark_text: string;
  music_track: string;
  music_volume: number;
  clips: TimelineClipSegment[];
  status: string;
  progress: number;
  current_step: string;
  output_url?: string | null;
  thumbnail_url?: string | null;
  storage_url?: string | null;
  output_duration_sec?: number | null;
  error_message?: string | null;
  created_at: string;
  updated_at: string;
}

export interface BrandSettings {
  brand_name: string;
  positioning: string;
  logo_path?: string | null;
  watermark_text: string;
  watermark_enabled: boolean;
  subtitle_style: "bold_highlight" | "clean_boxed" | "minimal_caption";
  subtitle_primary_color: string;
  subtitle_highlight_color: string;
  default_voice: string;
  default_voice_rate: string;
  default_music_track: string;
  outro_text: string;
  cta_text: string;
}

export interface Topic {
  id: string;
  title: string;
  hook: string;
  description: string;
  category: string;
  suggested_duration_sec: number;
  target_audience: string;
  source_engine: string;
  status: string;
  created_at: string;
}

export interface ScriptStructure {
  hook_3s: string;
  intro_5s: string;
  main_body: string;
  ending: string;
  cta: string;
  full_narration: string;
  word_count: number;
  estimated_duration_sec: number;
  factual_notes: string;
  engine_used: string;
  caption_text: string;
  hashtags: string[];
}

export interface SceneItem {
  id: string;
  project_id: string;
  scene_index: number;
  narration_segment: string;
  visual_description: string;
  image_prompt: string;
  camera_movement: string;
  visual_style: string;
  image_path?: string | null;
  image_url?: string | null;
  image_source?: string | null;
  attribution?: string | null;
  duration_sec?: number | null;
}

export interface JobStatus {
  id: string;
  project_id: string;
  job_type: string;
  status: "queued" | "running" | "completed" | "failed";
  progress: number;
  current_step: string;
  error_message?: string | null;
  started_at?: string | null;
  completed_at?: string | null;
  created_at: string;
}

export interface Project {
  id: string;
  topic_id?: string | null;
  title: string;
  category: string;
  target_audience: string;
  status: string;
  script?: ScriptStructure | null;
  script_approved: boolean;
  voice_name: string;
  voice_rate: string;
  voiceover_url?: string | null;
  voiceover_duration_sec?: number | null;
  music_track: string;
  music_volume: number;
  sfx_enabled: boolean;
  subtitle_srt_url?: string | null;
  subtitle_ass_url?: string | null;
  subtitle_engine?: string | null;
  subtitle_segments: Array<{ start: number; end: number; text: string }>;
  video_url?: string | null;
  thumbnail_url?: string | null;
  video_duration_sec?: number | null;
  caption_text?: string | null;
  hashtags: string[];
  error_message?: string | null;
  scenes: SceneItem[];
  latest_job?: JobStatus | null;
  created_at: string;
  updated_at: string;
}

export interface AudioOptions {
  voices: Array<{ id: string; label: string; gender: string; locale: string }>;
  music_tracks: Array<{ id: string; label: string; bpm: number }>;
  camera_movements: string[];
}

export const TOPIC_CATEGORIES = [
  "Artificial Intelligence",
  "Future Technology",
  "Science",
  "Space",
  "Cybersecurity",
  "Human Psychology",
  "Historical Mysteries",
  "Interesting Facts",
];

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const base = getApiBase();
  const token = getApiToken();
  const maxRetries = 3;
  const timeoutMs = 90000;
  let res: Response | null = null;
  let lastError: unknown = null;

  for (let attempt = 0; attempt <= maxRetries; attempt++) {
    const controller = new AbortController();
    const timer =
      typeof window !== "undefined" ? window.setTimeout(() => controller.abort(), timeoutMs) : null;
    try {
      res = await fetch(`${base}/api${path}`, {
        ...options,
        headers: {
          ...(options?.body instanceof FormData
            ? {}
            : { "Content-Type": "application/json" }),
          ...(token ? { Authorization: `Bearer ${token}` } : {}),
          ...(options?.headers || {}),
        },
        cache: "no-store",
        signal: options?.signal || controller.signal,
      });
      if ((res.status === 502 || res.status === 503 || res.status === 504) && attempt < maxRetries) {
        await new Promise((r) => setTimeout(r, 3000));
        continue;
      }
      break;
    } catch (err) {
      lastError = err;
      if (attempt < maxRetries) {
        await new Promise((r) => setTimeout(r, 3000));
        continue;
      }
    } finally {
      if (timer !== null) window.clearTimeout(timer);
    }
  }

  if (!res) {
    if (!base && typeof window !== "undefined" && window.location.protocol === "https:") {
      throw new Error(
        "ReelFactory cloud service is currently unavailable. Please try again shortly."
      );
    }
    const errMsg =
      lastError instanceof Error && lastError.name === "AbortError"
        ? "ReelFactory cloud server is waking up or busy right now. Please wait a few seconds and try again."
        : "Unable to reach ReelFactory cloud service right now. Please check your internet connection or try again in a few seconds.";
    throw new Error(errMsg);
  }
  const contentType = res.headers.get("content-type") || "";
  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    if (contentType.includes("application/json")) {
      try {
        const err = await res.json();
        if (err?.detail) detail = typeof err.detail === "string" ? err.detail : JSON.stringify(err.detail);
      } catch {
        // ignore parse failure
      }
    } else if (res.status >= 500 || (res.status === 404 && !base)) {
      detail = "ReelFactory backend service is temporarily unavailable. Please retry in a few seconds.";
    }
    throw new Error(detail);
  }
  if (!contentType.includes("application/json")) {
    throw new Error(
      "Unexpected response from ReelFactory cloud service. Please refresh and try again."
    );
  }
  return res.json() as Promise<T>;
}

export interface ChatbotStageItem {
  key: string;
  label: string;
  status: "pending" | "running" | "completed" | "failed";
}

export interface ChatbotSceneItem {
  scene_index: number;
  narration: string;
  visual_prompt: string;
  camera_movement?: string;
  image_url?: string | null;
  duration_sec?: number;
  source_attribution?: string;
}

export interface ChatbotScriptData {
  title?: string;
  hook_3s?: string;
  intro_5s?: string;
  main_body?: string;
  ending?: string;
  cta?: string;
  full_narration?: string;
  on_screen_text?: string;
  suggested_music_style?: string;
  caption_text?: string;
  hashtags?: string[];
  factual_notes?: string;
  ai_engine_used?: string;
  scenes?: ChatbotSceneItem[];
}

export interface ChatbotGeneratePayload {
  prompt: string;
  tone: "Engaging" | "Storytelling" | "Educational" | "Suspense";
  duration_seconds: 15 | 30 | 60;
  voice_name: string;
  voice_rate?: string;
  aspect_ratio?: "9:16" | "16:9" | "1:1";
  include_watermark?: boolean;
  music_track?: string;
}

export interface ChatbotJobCreated {
  job_id: string;
  project_id: string;
  status: string;
  progress: number;
  current_step: string;
}

export interface ChatbotJobStatus {
  job_id: string;
  project_id?: string | null;
  status: string;
  progress: number;
  current_step: string;
  tone: string;
  duration_seconds: number;
  voice_name: string;
  stages: ChatbotStageItem[];
  script?: ChatbotScriptData | null;
  audio_url?: string | null;
  clips: ChatbotSceneItem[];
  video_url?: string | null;
  thumbnail_url?: string | null;
  storage_url?: string | null;
  duration_sec?: number | null;
  error_message?: string | null;
  created_at?: string | null;
  updated_at?: string | null;
}

export async function wakeUpServer(): Promise<void> {
  const base = getApiBase();
  try {
    const controller = new AbortController();
    const timer =
      typeof window !== "undefined" ? window.setTimeout(() => controller.abort(), 15000) : null;
    try {
      await fetch(`${base}/health`, {
        method: "GET",
        cache: "no-store",
        signal: controller.signal,
      });
    } finally {
      if (timer !== null) window.clearTimeout(timer);
    }
  } catch {
    // Silent warmup ping should never surface UI errors
  }
}

export const api = {
  wakeUpServer,
  getSystemStatus: () => request<SystemStatus>("/system/status"),
  getOllamaHealth: () => request<OllamaHealth>("/system/ollama/health"),
  runCleanup: () => request<{ removed_temp_items: number }>("/system/cleanup", { method: "POST" }),
  backupDatabase: () => request<{ status: string; backup_path: string }>("/system/backup", { method: "POST" }),
  generateAiGateway: (payload: { prompt: string; system_instruction?: string; temperature?: number }) =>
    request<AiGenerateResult>("/ai/generate", {
      method: "POST",
      body: JSON.stringify({ ...payload, stream: false }),
    }),
  streamAiGateway: async (
    payload: { prompt: string; system_instruction?: string; temperature?: number },
    onChunk: (token: string, model: string) => void
  ): Promise<void> => {
    const base = getApiBase();
    const token = getApiToken();
    const res = await fetch(`${base}/api/ai/generate`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
      },
      body: JSON.stringify({ ...payload, stream: true }),
      cache: "no-store",
    });
    if (!res.ok) {
      let detail = `Stream request failed (${res.status})`;
      try {
        const err = await res.json();
        if (err?.detail) detail = typeof err.detail === "string" ? err.detail : JSON.stringify(err.detail);
      } catch {
        // ignore
      }
      throw new Error(detail);
    }
    const reader = res.body?.getReader();
    if (!reader) throw new Error("Streaming response body is unavailable.");
    const decoder = new TextDecoder();
    let buffer = "";
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const lines = buffer.split("\n");
      buffer = lines.pop() || "";
      for (const line of lines) {
        if (!line.startsWith("data: ")) continue;
        try {
          const parsed = JSON.parse(line.slice(6));
          if (parsed.error) throw new Error(parsed.error);
          if (parsed.token) onChunk(parsed.token, parsed.model || "");
        } catch (err) {
          if (err instanceof Error && !err.message.includes("JSON")) throw err;
        }
      }
    }
  },

  getBrand: () => request<BrandSettings>("/brand"),
  updateBrand: (payload: BrandSettings) =>
    request<BrandSettings>("/brand", { method: "PUT", body: JSON.stringify(payload) }),
  uploadBrandLogo: (file: File) => {
    const fd = new FormData();
    fd.append("file", file);
    return request<BrandSettings>("/brand/logo", { method: "POST", body: fd });
  },

  listTopics: (category?: string) =>
    request<Topic[]>(category ? `/topics?category=${encodeURIComponent(category)}` : "/topics"),
  generateTopics: (payload: {
    category: string;
    count: number;
    seed_keyword?: string;
    provider?: string;
  }) => request<Topic[]>("/topics/generate", { method: "POST", body: JSON.stringify(payload) }),
  createTopic: (payload: {
    title: string;
    category: string;
    hook?: string;
    description?: string;
  }) => request<Topic>("/topics", { method: "POST", body: JSON.stringify(payload) }),
  approveTopic: (topicId: string) =>
    request<Topic>(`/topics/${topicId}/approve`, { method: "POST" }),
  deleteTopic: (topicId: string) =>
    request<{ deleted: boolean }>(`/topics/${topicId}`, { method: "DELETE" }),

  listProjects: (status?: string) =>
    request<Project[]>(status ? `/projects?status=${encodeURIComponent(status)}` : "/projects"),
  getProject: (id: string) => request<Project>(`/projects/${id}`),
  createProject: (payload: {
    title: string;
    category: string;
    topic_id?: string | null;
    target_audience?: string;
  }) => request<Project>("/projects", { method: "POST", body: JSON.stringify(payload) }),
  deleteProject: (id: string) =>
    request<{ deleted: boolean }>(`/projects/${id}`, { method: "DELETE" }),

  generateScript: (
    projectId: string,
    payload: {
      topic_title?: string;
      category?: string;
      target_duration_sec?: number;
      provider?: string;
      tone_notes?: string;
    }
  ) =>
    request<Project>(`/projects/${projectId}/script/generate`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  saveScript: (
    projectId: string,
    payload: {
      hook_3s: string;
      intro_5s: string;
      main_body: string;
      ending: string;
      cta: string;
      factual_notes?: string;
      caption_text?: string;
      hashtags?: string[];
      approved: boolean;
    }
  ) =>
    request<Project>(`/projects/${projectId}/script`, {
      method: "PUT",
      body: JSON.stringify(payload),
    }),

  generateScenes: (
    projectId: string,
    payload: { scene_count?: number; visual_style?: string; provider?: string }
  ) =>
    request<Project>(`/projects/${projectId}/scenes/generate`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updateScene: (
    projectId: string,
    sceneIndex: number,
    payload: {
      narration_segment?: string;
      visual_description?: string;
      image_prompt?: string;
      camera_movement?: string;
      visual_style?: string;
    }
  ) =>
    request<Project>(`/projects/${projectId}/scenes/${sceneIndex}`, {
      method: "PUT",
      body: JSON.stringify(payload),
    }),
  generateSceneVisuals: (
    projectId: string,
    payload: { source: string; scene_indices?: number[] }
  ) =>
    request<Project>(`/projects/${projectId}/scenes/visuals/generate`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  uploadSceneImage: (projectId: string, sceneIndex: number, file: File) => {
    const fd = new FormData();
    fd.append("file", file);
    return request<Project>(`/projects/${projectId}/scenes/${sceneIndex}/upload`, {
      method: "POST",
      body: fd,
    });
  },
  uploadBatchSceneImages: (projectId: string, files: File[]) => {
    const fd = new FormData();
    files.forEach((f) => fd.append("files", f));
    return request<Project>(`/projects/${projectId}/scenes/upload-batch`, {
      method: "POST",
      body: fd,
    });
  },

  getAudioOptions: () => request<AudioOptions>("/audio/options"),
  generateVoiceover: (
    projectId: string,
    payload: { voice_name: string; rate: string; engine?: string }
  ) =>
    request<Project>(`/projects/${projectId}/voiceover`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  uploadCustomMusic: (file: File) => {
    const fd = new FormData();
    fd.append("file", file);
    return request<{ id: string; label: string }>("/music/upload", {
      method: "POST",
      body: fd,
    });
  },
  generateSubtitles: (
    projectId: string,
    payload: { engine?: string; max_words_per_line?: number }
  ) =>
    request<Project>(`/projects/${projectId}/subtitles`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  startRender: (
    projectId: string,
    payload: {
      music_track: string;
      music_volume: number;
      sfx_enabled: boolean;
      burn_subtitles: boolean;
      include_watermark: boolean;
      aspect_ratio?: "9:16" | "16:9" | "1:1";
      color_preset?: "none" | "cinematic_cool" | "warm_contrast" | "vibrant_pop" | "mono_noir";
      export_preset?: "high" | "balanced" | "compact";
    }
  ) =>
    request<JobStatus>(`/projects/${projectId}/render`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  getJob: (projectId: string) => request<JobStatus | null>(`/projects/${projectId}/job`),
  downloadUrl: (projectId: string) =>
    appendAuthQuery(`${getApiBase()}/api/projects/${projectId}/download`),

  getAuthStatus: () => request<AuthStatusResponse>("/auth/status"),
  register: (payload: { name: string; email: string; password: string }) =>
    request<AuthResponse>("/auth/register", { method: "POST", body: JSON.stringify(payload) }),
  login: (payload: { email: string; password: string }) =>
    request<AuthResponse>("/auth/login", { method: "POST", body: JSON.stringify(payload) }),
  logout: () => request<{ logged_out: boolean }>("/auth/logout", { method: "POST" }),
  changePassword: (payload: { current_password: string; new_password: string }) =>
    request<AuthResponse>("/auth/change-password", { method: "POST", body: JSON.stringify(payload) }),
  forgotPassword: (email: string) =>
    request<{ message: string; email_sent: boolean }>("/auth/forgot-password", {
      method: "POST",
      body: JSON.stringify({ email }),
    }),
  adminIssueResetToken: (userId: string) =>
    request<{ email: string; reset_token: string; expires_at: string }>("/auth/admin/reset-token", {
      method: "POST",
      body: JSON.stringify({ user_id: userId }),
    }),
  resetPassword: (payload: { email: string; reset_token: string; new_password: string }) =>
    request<AuthResponse>("/auth/reset-password", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  listUsersAdmin: () => request<AuthUser[]>("/auth/users"),
  updateUserRole: (userId: string, role: "creator" | "admin") =>
    request<AuthUser>(`/auth/users/${userId}/role`, {
      method: "PATCH",
      body: JSON.stringify({ role }),
    }),
  listAuditLogsAdmin: () => request<AuditLogEntry[]>("/auth/audit-logs"),

  listCalendar: () => request<ScheduledPost[]>("/calendar"),
  createSchedule: (payload: {
    project_id?: string | null;
    title: string;
    scheduled_date: string;
    slot_label?: string;
    platform?: string;
    notes?: string;
  }) => request<ScheduledPost>("/calendar", { method: "POST", body: JSON.stringify(payload) }),
  deleteSchedule: (scheduleId: string) =>
    request<{ deleted: boolean }>(`/calendar/${scheduleId}`, { method: "DELETE" }),

  listAiProviders: () => request<AiProviderStatus[]>("/ai/providers"),

  listClips: () => request<MediaClip[]>("/clips"),
  uploadClip: (file: File, title?: string, tags?: string) => {
    const fd = new FormData();
    fd.append("file", file);
    if (title) fd.append("title", title);
    if (tags) fd.append("tags", tags);
    return request<MediaClip>("/clips/upload", { method: "POST", body: fd });
  },
  autoArrangeClips: (payload: {
    topic_title: string;
    script_text?: string;
    clip_ids: string[];
    target_duration_sec?: number;
    provider?: string;
  }) =>
    request<{ engine_used: string; segments: TimelineClipSegment[] }>("/clips/auto-arrange", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  deleteClip: (clipId: string) =>
    request<{ deleted: boolean }>(`/clips/${clipId}`, { method: "DELETE" }),

  listTimelines: () => request<EditorTimeline[]>("/editor/timelines"),
  getTimeline: (timelineId: string) => request<EditorTimeline>(`/editor/timelines/${timelineId}`),
  createTimeline: (payload: {
    title: string;
    aspect_ratio?: EditorTimeline["aspect_ratio"];
    export_preset?: EditorTimeline["export_preset"];
    color_preset?: EditorTimeline["color_preset"];
    text_overlay_text?: string;
    text_overlay_position?: EditorTimeline["text_overlay_position"];
    watermark_enabled?: boolean;
    watermark_text?: string;
    music_track?: string;
    music_volume?: number;
    clips?: TimelineClipSegment[];
  }) =>
    request<EditorTimeline>("/editor/timelines", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updateTimeline: (timelineId: string, payload: Partial<EditorTimeline>) =>
    request<EditorTimeline>(`/editor/timelines/${timelineId}`, {
      method: "PUT",
      body: JSON.stringify(payload),
    }),
  deleteTimeline: (timelineId: string) =>
    request<{ deleted: boolean }>(`/editor/timelines/${timelineId}`, { method: "DELETE" }),
  renderTimeline: (timelineId: string) =>
    request<EditorTimeline>(`/editor/timelines/${timelineId}/render`, { method: "POST" }),
  timelineDownloadUrl: (timelineId: string) =>
    appendAuthQuery(`${getApiBase()}/api/editor/timelines/${timelineId}/download`),

  generateChatbotReel: (payload: ChatbotGeneratePayload) =>
    request<ChatbotJobCreated>("/pipeline/generate", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  getPipelineJob: (jobId: string) => request<ChatbotJobStatus>(`/pipeline/jobs/${jobId}`),
  retryPipelineJob: (jobId: string) =>
    request<ChatbotJobCreated>(`/pipeline/jobs/${jobId}/retry`, { method: "POST" }),
};

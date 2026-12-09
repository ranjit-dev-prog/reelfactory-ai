const DEFAULT_API_BASE = (
  process.env.NEXT_PUBLIC_API_BASE_URL || "http://127.0.0.1:8000"
).replace(/\/+$/, "");

const API_BASE_STORAGE_KEY = "reelfactory_api_base";

export const API_BASE = DEFAULT_API_BASE;

export function getApiBase(): string {
  if (typeof window !== "undefined") {
    try {
      const saved = window.localStorage.getItem(API_BASE_STORAGE_KEY);
      if (saved && saved.trim()) {
        return saved.trim().replace(/\/+$/, "");
      }
    } catch {
      // ignore storage errors
    }
  }
  return DEFAULT_API_BASE;
}

export function setApiBase(url: string): void {
  if (typeof window === "undefined") return;
  const cleaned = url.trim().replace(/\/+$/, "");
  if (cleaned) {
    window.localStorage.setItem(API_BASE_STORAGE_KEY, cleaned);
  } else {
    window.localStorage.removeItem(API_BASE_STORAGE_KEY);
  }
}

export function mediaUrl(path?: string | null): string | null {
  if (!path) return null;
  if (path.startsWith("http://") || path.startsWith("https://")) return path;
  return `${getApiBase()}${path}`;
}

export interface FreeTierNotice {
  service: string;
  status: string;
  free_tier_limit: string;
  notes: string;
}

export interface SystemStatus {
  app_name: string;
  ffmpeg_available: boolean;
  ffmpeg_path?: string | null;
  ffprobe_available: boolean;
  gemini_configured: boolean;
  gemini_model: string;
  ollama_reachable: boolean;
  ollama_models: string[];
  hf_configured: boolean;
  edge_tts_installed: boolean;
  offline_tts_available: boolean;
  faster_whisper_installed: boolean;
  whisper_model: string;
  free_tier_limitations: FreeTierNotice[];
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
  let res: Response;
  try {
    res = await fetch(`${base}/api${path}`, {
      ...options,
      headers: {
        ...(options?.body instanceof FormData
          ? {}
          : { "Content-Type": "application/json" }),
        ...(options?.headers || {}),
      },
      cache: "no-store",
    });
  } catch (err) {
    if (
      typeof window !== "undefined" &&
      window.location.protocol === "https:" &&
      base.startsWith("http://")
    ) {
      throw new Error(
        `Cannot connect from HTTPS site to insecure backend (${base}). Open http://localhost:3000 for local use, or set an HTTPS backend URL in Settings.`
      );
    }
    throw new Error(
      err instanceof Error ? `${err.message} (Backend: ${base})` : `Cannot reach backend API at ${base}.`
    );
  }
  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try {
      const err = await res.json();
      if (err?.detail) detail = typeof err.detail === "string" ? err.detail : JSON.stringify(err.detail);
    } catch {
      // ignore
    }
    throw new Error(detail);
  }
  return res.json() as Promise<T>;
}

export const api = {
  getSystemStatus: () => request<SystemStatus>("/system/status"),
  runCleanup: () => request<{ removed_temp_items: number }>("/system/cleanup", { method: "POST" }),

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
    }
  ) =>
    request<JobStatus>(`/projects/${projectId}/render`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  getJob: (projectId: string) => request<JobStatus | null>(`/projects/${projectId}/job`),
  downloadUrl: (projectId: string) => `${getApiBase()}/api/projects/${projectId}/download`,
};

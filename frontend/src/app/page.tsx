"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import {
  AlertCircle,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Clapperboard,
  Download,
  FileText,
  Film,
  LayoutDashboard,
  Loader2,
  Moon,
  Plus,
  RefreshCw,
  Send,
  Settings,
  Sparkles,
  Sun,
  Volume2,
} from "lucide-react";
import {
  api,
  type ChatbotGeneratePayload,
  type ChatbotJobStatus,
  getApiBase,
  mediaUrl,
} from "@/lib/api";
import { useSaaS } from "@/components/SaaSProvider";

type ToneOption = ChatbotGeneratePayload["tone"];
type DurationOption = ChatbotGeneratePayload["duration_seconds"];

const TONE_OPTIONS: ToneOption[] = ["Engaging", "Storytelling", "Educational", "Suspense"];
const DURATION_OPTIONS: DurationOption[] = [15, 30, 60];
const VOICE_OPTIONS = [
  { id: "en-US-AndrewNeural", label: "Andrew (Edge-TTS US)" },
  { id: "en-US-AriaNeural", label: "Aria (Edge-TTS US)" },
  { id: "en-GB-RyanNeural", label: "Ryan (Edge-TTS UK)" },
  { id: "en-IN-NeerjaNeural", label: "Neerja (Edge-TTS IN)" },
  { id: "en-AU-WilliamNeural", label: "William (Edge-TTS AU)" },
];
const SPEED_OPTIONS = [
  { value: "-10%", label: "0.9x" },
  { value: "+0%", label: "1.0x" },
  { value: "+10%", label: "1.1x" },
  { value: "+20%", label: "1.2x" },
];

const STARTER_PROMPTS: { title: string; tone: ToneOption; duration: DurationOption }[] = [
  { title: "3 psychology facts about sleep", tone: "Educational", duration: 30 },
  { title: "Why black holes slow down time", tone: "Engaging", duration: 30 },
  { title: "The mysterious deep ocean signal of 1997", tone: "Suspense", duration: 30 },
  { title: "How ancient Roman concrete self-heals", tone: "Storytelling", duration: 15 },
];

const DEFAULT_STAGES: ChatbotJobStatus["stages"] = [
  { key: "script", label: "1. Story & Script", status: "pending" },
  { key: "audio", label: "2. Voiceover & BGM", status: "pending" },
  { key: "clips", label: "3. Visual Clips & Subtitles", status: "pending" },
  { key: "render", label: "4. Final 9:16 Render", status: "pending" },
];

interface ChatTurn {
  id: string;
  prompt: string;
  params: ChatbotGeneratePayload;
  jobId?: string;
  job?: ChatbotJobStatus;
  error?: string | null;
  scriptExpanded: boolean;
}

export default function ReelFactoryChatbotPage() {
  const { theme, toggleTheme } = useSaaS();

  // Keep session state strictly in React memory only (no localStorage/sessionStorage writes)
  const [promptInput, setPromptInput] = useState("");
  const [tone, setTone] = useState<ToneOption>("Engaging");
  const [duration, setDuration] = useState<DurationOption>(30);
  const [voiceName, setVoiceName] = useState<string>(VOICE_OPTIONS[0].id);
  const [voiceRate, setVoiceRate] = useState<string>("+0%");
  const [turns, setTurns] = useState<ChatTurn[]>([]);
  const [submitting, setSubmitting] = useState(false);

  const pollTimersRef = useRef<Record<string, number>>({});
  const scrollAnchorRef = useRef<HTMLDivElement | null>(null);
  const configuredApiUrl = process.env.NEXT_PUBLIC_API_URL || getApiBase();

  useEffect(() => {
    void api.wakeUpServer();
  }, []);

  useEffect(() => {
    scrollAnchorRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [turns.length, turns[turns.length - 1]?.job?.status, turns[turns.length - 1]?.job?.progress]);

  useEffect(() => {
    return () => {
      Object.values(pollTimersRef.current).forEach((timerId) => window.clearTimeout(timerId));
    };
  }, []);

  const stopPolling = useCallback((turnId: string) => {
    const existing = pollTimersRef.current[turnId];
    if (existing) {
      window.clearTimeout(existing);
      delete pollTimersRef.current[turnId];
    }
  }, []);

  const startPollingJob = useCallback(
    (turnId: string, jobId: string) => {
      stopPolling(turnId);

      const pollOnce = async () => {
        try {
          const snapshot = await api.getPipelineJob(jobId);
          setTurns((prev) =>
            prev.map((t) =>
              t.id === turnId
                ? {
                    ...t,
                    job: snapshot,
                    error: snapshot.status === "failed" ? snapshot.error_message || "Generation failed." : null,
                  }
                : t
            )
          );
          if (snapshot.status === "completed" || snapshot.status === "failed") {
            stopPolling(turnId);
            return;
          }
          pollTimersRef.current[turnId] = window.setTimeout(pollOnce, 1200);
        } catch (err) {
          const msg = err instanceof Error ? err.message : "Failed to poll job status.";
          setTurns((prev) =>
            prev.map((t) => (t.id === turnId ? { ...t, error: msg } : t))
          );
          stopPolling(turnId);
        }
      };

      pollTimersRef.current[turnId] = window.setTimeout(pollOnce, 500);
    },
    [stopPolling]
  );

  const launchGeneration = useCallback(
    async (payload: ChatbotGeneratePayload, existingTurnId?: string) => {
      const turnId = existingTurnId || `turn_${Date.now()}_${Math.random().toString(36).slice(2, 7)}`;
      const initialJob: ChatbotJobStatus = {
        job_id: "pending",
        status: "queued",
        progress: 0,
        current_step: "Submitting prompt to ReelFactory pipeline...",
        tone: payload.tone,
        duration_seconds: payload.duration_seconds,
        voice_name: payload.voice_name,
        stages: DEFAULT_STAGES,
        clips: [],
      };

      setTurns((prev) => {
        if (existingTurnId) {
          return prev.map((t) =>
            t.id === existingTurnId
              ? { ...t, error: null, job: initialJob, jobId: undefined }
              : t
          );
        }
        return [
          ...prev,
          {
            id: turnId,
            prompt: payload.prompt,
            params: payload,
            job: initialJob,
            error: null,
            scriptExpanded: true,
          },
        ];
      });

      setSubmitting(true);
      try {
        const created = await api.generateChatbotReel(payload);
        setTurns((prev) =>
          prev.map((t) =>
            t.id === turnId
              ? {
                  ...t,
                  jobId: created.job_id,
                  job: {
                    ...initialJob,
                    job_id: created.job_id,
                    project_id: created.project_id,
                    status: created.status,
                    progress: created.progress,
                    current_step: created.current_step,
                  },
                }
              : t
          )
        );
        startPollingJob(turnId, created.job_id);
      } catch (err) {
        const msg = err instanceof Error ? err.message : "Unable to start generation.";
        setTurns((prev) =>
          prev.map((t) =>
            t.id === turnId
              ? {
                  ...t,
                  error: msg,
                  job: t.job ? { ...t.job, status: "failed", current_step: "Request error" } : undefined,
                }
              : t
          )
        );
      } finally {
        setSubmitting(false);
      }
    },
    [startPollingJob]
  );

  const retryFailedTurn = useCallback(
    async (turn: ChatTurn) => {
      if (!turn.jobId) {
        await launchGeneration(turn.params, turn.id);
        return;
      }
      setTurns((prev) =>
        prev.map((t) =>
          t.id === turn.id
            ? {
                ...t,
                error: null,
                job: t.job
                  ? {
                      ...t.job,
                      status: "queued",
                      current_step: "Retrying failed stage (preserving completed work)...",
                    }
                  : undefined,
              }
            : t
        )
      );
      try {
        const retried = await api.retryPipelineJob(turn.jobId);
        startPollingJob(turn.id, retried.job_id);
      } catch (err) {
        const msg = err instanceof Error ? err.message : "Failed to retry pipeline stage.";
        setTurns((prev) => prev.map((t) => (t.id === turn.id ? { ...t, error: msg } : t)));
      }
    },
    [launchGeneration, startPollingJob]
  );

  const handleSubmit = (e?: React.FormEvent) => {
    if (e) e.preventDefault();
    const cleaned = promptInput.trim();
    if (cleaned.length < 3 || submitting) return;
    setPromptInput("");
    void launchGeneration({
      prompt: cleaned,
      tone,
      duration_seconds: duration,
      voice_name: voiceName,
      voice_rate: voiceRate,
      aspect_ratio: "9:16",
      include_watermark: false,
    });
  };

  const handleNewChat = () => {
    Object.keys(pollTimersRef.current).forEach((id) => stopPolling(id));
    setTurns([]);
    setPromptInput("");
  };

  const toggleScriptCollapse = (turnId: string) => {
    setTurns((prev) =>
      prev.map((t) => (t.id === turnId ? { ...t, scriptExpanded: !t.scriptExpanded } : t))
    );
  };

  return (
    <div className="flex min-h-screen flex-col bg-obsidian text-slate-100">
      {/* Minimal Single-Page Chatbot Header */}
      <header className="sticky top-0 z-30 border-b border-panelBorder bg-obsidian/90 backdrop-blur-md">
        <div className="mx-auto flex h-14 max-w-4xl items-center justify-between gap-3 px-4">
          <div className="flex items-center gap-2.5">
            <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-sky-500/15 text-sky-400">
              <Sparkles className="h-4 w-4" />
            </div>
            <div>
              <h1 className="text-sm font-semibold tracking-tight text-slate-100 sm:text-base">
                ReelFactory AI Chatbot
              </h1>
              <p className="hidden text-[11px] text-slate-400 sm:block">
                100% Free Pipeline: Script → Voiceover → Clips & Subtitles → 9:16 MP4
              </p>
            </div>
          </div>

          <nav className="flex items-center gap-1 sm:gap-1.5">
            <Link
              href="/dashboard"
              className="hidden items-center gap-1 rounded-md px-2 py-1.5 text-xs font-medium text-slate-300 hover:bg-panel hover:text-white md:inline-flex"
            >
              <LayoutDashboard className="h-3.5 w-3.5" />
              <span>Dashboard</span>
            </Link>
            <Link
              href="/scripts"
              className="hidden items-center gap-1 rounded-md px-2 py-1.5 text-xs font-medium text-slate-300 hover:bg-panel hover:text-white md:inline-flex"
            >
              <FileText className="h-3.5 w-3.5" />
              <span>Scripts</span>
            </Link>
            <Link
              href="/studio"
              className="hidden items-center gap-1 rounded-md px-2 py-1.5 text-xs font-medium text-slate-300 hover:bg-panel hover:text-white sm:inline-flex"
            >
              <Clapperboard className="h-3.5 w-3.5" />
              <span>Studio</span>
            </Link>
            <Link
              href="/library"
              className="hidden items-center gap-1 rounded-md px-2 py-1.5 text-xs font-medium text-slate-300 hover:bg-panel hover:text-white sm:inline-flex"
            >
              <Film className="h-3.5 w-3.5" />
              <span>History</span>
            </Link>
            <Link
              href="/settings"
              className="hidden items-center gap-1 rounded-md px-2 py-1.5 text-xs font-medium text-slate-300 hover:bg-panel hover:text-white lg:inline-flex"
            >
              <Settings className="h-3.5 w-3.5" />
              <span>Settings</span>
            </Link>
            {turns.length > 0 && (
              <button
                type="button"
                onClick={handleNewChat}
                className="inline-flex items-center gap-1 rounded-md border border-panelBorder bg-panel px-2.5 py-1.5 text-xs font-medium text-slate-200 hover:bg-slate-800"
              >
                <Plus className="h-3.5 w-3.5" />
                <span>New Chat</span>
              </button>
            )}
            <button
              type="button"
              onClick={toggleTheme}
              aria-label="Toggle theme"
              className="rounded-md border border-panelBorder bg-panel p-1.5 text-slate-300 hover:text-white"
            >
              {theme === "dark" ? <Sun className="h-3.5 w-3.5" /> : <Moon className="h-3.5 w-3.5" />}
            </button>
          </nav>
        </div>
      </header>

      {/* Conversational Thread */}
      <main className="mx-auto flex w-full max-w-4xl flex-1 flex-col px-4 pb-48 pt-6">
        {turns.length === 0 ? (
          <div className="my-auto flex flex-col items-center py-8 text-center">
            <div className="mb-4 flex h-12 w-12 items-center justify-center rounded-2xl border border-sky-500/30 bg-sky-500/10 text-sky-400">
              <Sparkles className="h-6 w-6" />
            </div>
            <h2 className="text-2xl font-semibold tracking-tight text-slate-100 sm:text-3xl">
              One prompt to finished 9:16 Reel
            </h2>
            <p className="mt-2 max-w-xl text-sm text-slate-400">
              Enter any topic or custom script idea below. ReelFactory creates your story script,
              Edge-TTS voiceover, stock visuals, word-level subtitles, and FFmpeg MP4 right here.
            </p>

            <div className="mt-8 grid w-full max-w-2xl grid-cols-1 gap-2.5 sm:grid-cols-2">
              {STARTER_PROMPTS.map((item) => (
                <button
                  key={item.title}
                  type="button"
                  onClick={() => {
                    setTone(item.tone);
                    setDuration(item.duration);
                    void launchGeneration({
                      prompt: item.title,
                      tone: item.tone,
                      duration_seconds: item.duration,
                      voice_name: voiceName,
                      voice_rate: voiceRate,
                      aspect_ratio: "9:16",
                      include_watermark: false,
                    });
                  }}
                  className="flex flex-col items-start rounded-xl border border-panelBorder bg-panel p-3.5 text-left transition hover:border-sky-500/50 hover:bg-slate-900"
                >
                  <span className="text-sm font-medium text-slate-100">{item.title}</span>
                  <span className="mt-1 text-[11px] text-slate-400">
                    {item.tone} • {item.duration}s • Vertical 9:16
                  </span>
                </button>
              ))}
            </div>
          </div>
        ) : (
          <div className="space-y-6">
            {turns.map((turn) => {
              const job = turn.job;
              const stages = job?.stages?.length ? job.stages : DEFAULT_STAGES;
              const audioSrc = mediaUrl(job?.audio_url);
              const videoSrc = mediaUrl(job?.video_url);
              const posterSrc = mediaUrl(job?.thumbnail_url);

              return (
                <div key={turn.id} className="space-y-3">
                  {/* User Prompt Bubble */}
                  <div className="flex justify-end">
                    <div className="max-w-[85%] rounded-2xl border border-sky-500/30 bg-sky-500/15 px-4 py-3 text-sm text-slate-100">
                      <p className="whitespace-pre-wrap font-medium">{turn.prompt}</p>
                      <div className="mt-1.5 flex flex-wrap gap-1.5 text-[11px] text-sky-300/90">
                        <span className="rounded bg-obsidian/50 px-1.5 py-0.5">{turn.params.tone}</span>
                        <span className="rounded bg-obsidian/50 px-1.5 py-0.5">
                          {turn.params.duration_seconds}s
                        </span>
                        <span className="rounded bg-obsidian/50 px-1.5 py-0.5">
                          {turn.params.voice_name}
                        </span>
                      </div>
                    </div>
                  </div>

                  {/* Assistant Progress & Artifacts Bubble */}
                  <div className="rounded-2xl border border-panelBorder bg-panel p-4 sm:p-5">
                    <div className="flex flex-wrap items-center justify-between gap-2 border-b border-panelBorder pb-3">
                      <div className="flex items-center gap-2">
                        <Sparkles className="h-4 w-4 text-sky-400" />
                        <span className="text-sm font-semibold text-slate-100">
                          ReelFactory Assistant
                        </span>
                        {job && (
                          <span className="rounded-full border border-panelBorder bg-obsidian px-2 py-0.5 text-[11px] font-medium uppercase text-slate-300">
                            {job.status} • {job.progress}%
                          </span>
                        )}
                      </div>
                      <span className="text-xs text-slate-400">
                        {job?.current_step || "Initializing..."}
                      </span>
                    </div>

                    {/* 4-Stage Progress Tracker */}
                    <div
                      data-testid="pipeline-stage-tracker"
                      className="mt-4 grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-4"
                    >
                      {stages.map((stage, idx) => {
                        const isDone = stage.status === "completed";
                        const isRunning = stage.status === "running";
                        const isFailed = stage.status === "failed";
                        return (
                          <div
                            key={stage.key}
                            className={`flex items-center gap-2 rounded-lg border px-3 py-2 text-xs ${
                              isDone
                                ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-300"
                                : isRunning
                                ? "border-sky-500/40 bg-sky-500/10 text-sky-300"
                                : isFailed
                                ? "border-rose-500/40 bg-rose-500/10 text-rose-300"
                                : "border-panelBorder bg-obsidian/60 text-slate-400"
                            }`}
                          >
                            {isDone ? (
                              <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-400" />
                            ) : isRunning ? (
                              <Loader2 className="h-4 w-4 shrink-0 animate-spin text-sky-400" />
                            ) : isFailed ? (
                              <AlertCircle className="h-4 w-4 shrink-0 text-rose-400" />
                            ) : (
                              <span className="flex h-4 w-4 shrink-0 items-center justify-center rounded-full border border-slate-600 text-[10px]">
                                {idx + 1}
                              </span>
                            )}
                            <span className="line-clamp-2 font-medium">{stage.label}</span>
                          </div>
                        );
                      })}
                    </div>

                    {job && job.status !== "completed" && job.status !== "failed" && (
                      <div className="mt-3 h-1.5 w-full overflow-hidden rounded-full bg-obsidian">
                        <div
                          className="h-full bg-sky-500 transition-all duration-300"
                          style={{ width: `${Math.max(4, job.progress)}%` }}
                        />
                      </div>
                    )}

                    {/* Collapsible Script & Scenes */}
                    {job?.script && (
                      <div className="mt-4 rounded-xl border border-panelBorder bg-obsidian/60">
                        <button
                          type="button"
                          onClick={() => toggleScriptCollapse(turn.id)}
                          className="flex w-full items-center justify-between px-3.5 py-2.5 text-left text-xs font-semibold text-slate-200 hover:bg-obsidian"
                        >
                          <span>Generated Script & Scenes</span>
                          {turn.scriptExpanded ? (
                            <ChevronUp className="h-4 w-4 text-slate-400" />
                          ) : (
                            <ChevronDown className="h-4 w-4 text-slate-400" />
                          )}
                        </button>
                        {turn.scriptExpanded && (
                          <div className="space-y-3 border-t border-panelBorder px-3.5 py-3 text-xs text-slate-300">
                            {(job.script.title || job.script.on_screen_text || job.script.suggested_music_style) && (
                              <div className="flex flex-wrap gap-2 text-[11px]">
                                {job.script.title && (
                                  <span className="rounded-md border border-panelBorder bg-panel px-2 py-1 font-medium text-slate-100">
                                    Title: {job.script.title}
                                  </span>
                                )}
                                {job.script.on_screen_text && (
                                  <span className="rounded-md border border-sky-500/30 bg-sky-500/10 px-2 py-1 text-sky-300">
                                    On-Screen: {job.script.on_screen_text}
                                  </span>
                                )}
                                {job.script.suggested_music_style && (
                                  <span className="rounded-md border border-panelBorder bg-panel px-2 py-1 text-slate-300">
                                    BGM: {job.script.suggested_music_style}
                                  </span>
                                )}
                              </div>
                            )}
                            {job.script.full_narration && (
                              <p className="rounded-lg border border-panelBorder bg-panel/70 p-2.5 leading-relaxed text-slate-200">
                                {job.script.full_narration}
                              </p>
                            )}
                            {job.script.scenes && job.script.scenes.length > 0 && (
                              <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                                {job.script.scenes.map((sc) => (
                                  <div
                                    key={sc.scene_index}
                                    className="rounded-lg border border-panelBorder bg-panel/50 p-2.5"
                                  >
                                    <div className="mb-1 flex items-center justify-between text-[11px] font-semibold text-sky-400">
                                      <span>Scene {sc.scene_index + 1}</span>
                                      <span className="text-slate-400">{sc.camera_movement || "zoom_in"}</span>
                                    </div>
                                    <p className="text-slate-200">{sc.narration}</p>
                                    <p className="mt-1 text-[11px] text-slate-400">
                                      Visual: {sc.visual_prompt}
                                    </p>
                                  </div>
                                ))}
                              </div>
                            )}
                          </div>
                        )}
                      </div>
                    )}

                    {/* Voiceover Audio Player */}
                    {audioSrc && (
                      <div className="mt-4 rounded-xl border border-panelBorder bg-obsidian/60 p-3">
                        <div className="mb-2 flex items-center gap-2 text-xs font-medium text-slate-200">
                          <Volume2 className="h-4 w-4 text-sky-400" />
                          <span>Voiceover Audio ({job?.voice_name})</span>
                        </div>
                        <audio controls preload="metadata" src={audioSrc} className="w-full" />
                      </div>
                    )}

                    {/* Scene Visual Clips */}
                    {job?.clips && job.clips.length > 0 && (
                      <div className="mt-4">
                        <p className="mb-2 text-xs font-medium text-slate-300">
                          Scene Clips ({job.clips.length})
                        </p>
                        <div className="grid grid-cols-3 gap-2 sm:grid-cols-6">
                          {job.clips.map((clip) => {
                            const thumb = mediaUrl(clip.image_url);
                            return (
                              <div
                                key={clip.scene_index}
                                className="overflow-hidden rounded-lg border border-panelBorder bg-obsidian"
                              >
                                {thumb ? (
                                  <img
                                    src={thumb}
                                    alt={`Scene ${clip.scene_index + 1}`}
                                    className="aspect-[9/16] w-full object-cover"
                                  />
                                ) : (
                                  <div className="flex aspect-[9/16] items-center justify-center text-[11px] text-slate-500">
                                    Scene {clip.scene_index + 1}
                                  </div>
                                )}
                                <div className="truncate px-1.5 py-1 text-[10px] text-slate-400">
                                  #{clip.scene_index + 1} • {clip.duration_sec || 0}s
                                </div>
                              </div>
                            );
                          })}
                        </div>
                      </div>
                    )}

                    {/* Final 9:16 Video Player & Direct Download MP4 */}
                    {videoSrc && (
                      <div className="mt-4 flex flex-col items-start gap-4 rounded-xl border border-emerald-500/30 bg-obsidian/80 p-4 sm:flex-row">
                        <div className="w-full max-w-[240px] overflow-hidden rounded-xl border border-panelBorder bg-black">
                          <video
                            controls
                            playsInline
                            preload="metadata"
                            poster={posterSrc || undefined}
                            src={videoSrc}
                            className="aspect-[9/16] w-full object-contain"
                          />
                        </div>
                        <div className="flex flex-1 flex-col justify-between gap-3">
                          <div>
                            <h3 className="text-sm font-semibold text-emerald-300">
                              Final 9:16 Reel Ready
                            </h3>
                            <p className="mt-1 text-xs text-slate-400">
                              Auto-edited via FFmpeg with transitions, word-level subtitles,
                              Edge-TTS voiceover, and background mix
                              {job?.duration_sec ? ` (${job.duration_sec.toFixed(1)}s)` : ""}.
                            </p>
                          </div>
                          <div>
                            <a
                              href={videoSrc}
                              download={`reelfactory_${job?.project_id || "reel"}.mp4`}
                              className="inline-flex items-center gap-1.5 rounded-lg bg-sky-500 px-4 py-2 text-xs font-semibold text-white hover:bg-sky-400"
                            >
                              <Download className="h-4 w-4" />
                              Download MP4
                            </a>
                          </div>
                        </div>
                      </div>
                    )}

                    {/* Graceful Error & Retry */}
                    {turn.error && (
                      <div className="mt-4 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-rose-500/40 bg-rose-500/10 px-3.5 py-2.5 text-xs text-rose-200">
                        <div className="flex items-center gap-2">
                          <AlertCircle className="h-4 w-4 shrink-0 text-rose-400" />
                          <span>{turn.error}</span>
                        </div>
                        <button
                          type="button"
                          onClick={() => void retryFailedTurn(turn)}
                          className="inline-flex items-center gap-1.5 rounded-md bg-rose-500 px-3 py-1.5 text-xs font-semibold text-white hover:bg-rose-400"
                        >
                          <RefreshCw className="h-3.5 w-3.5" />
                          {turn.jobId ? "Retry Failed Stage" : "Retry"}
                        </button>
                      </div>
                    )}
                  </div>
                </div>
              );
            })}
            <div ref={scrollAnchorRef} />
          </div>
        )}
      </main>

      {/* Bottom Chat Composer */}
      <footer className="fixed bottom-0 left-0 right-0 z-30 border-t border-panelBorder bg-obsidian/95 backdrop-blur-md">
        <div className="mx-auto max-w-4xl px-4 py-3">
          <div className="mb-2 flex flex-wrap items-center gap-2 text-xs">
            <label className="flex items-center gap-1.5 rounded-full border border-panelBorder bg-panel px-2.5 py-1 text-slate-300">
              <span className="text-slate-400">Tone</span>
              <select
                aria-label="Tone"
                value={tone}
                onChange={(e) => setTone(e.target.value as ToneOption)}
                className="bg-transparent font-medium text-slate-100 focus:outline-none"
              >
                {TONE_OPTIONS.map((t) => (
                  <option key={t} value={t} className="bg-panel text-slate-100">
                    {t}
                  </option>
                ))}
              </select>
            </label>

            <div className="flex items-center gap-1 rounded-full border border-panelBorder bg-panel p-0.5">
              <span className="pl-2 text-slate-400">Duration</span>
              {DURATION_OPTIONS.map((sec) => (
                <button
                  key={sec}
                  type="button"
                  onClick={() => setDuration(sec)}
                  className={`rounded-full px-2 py-0.5 font-medium transition ${
                    duration === sec
                      ? "bg-sky-500 text-white"
                      : "text-slate-300 hover:text-white"
                  }`}
                >
                  {sec}s
                </button>
              ))}
            </div>

            <label className="flex items-center gap-1.5 rounded-full border border-panelBorder bg-panel px-2.5 py-1 text-slate-300">
              <span className="text-slate-400">Voice</span>
              <select
                aria-label="Voice"
                value={voiceName}
                onChange={(e) => setVoiceName(e.target.value)}
                className="bg-transparent font-medium text-slate-100 focus:outline-none"
              >
                {VOICE_OPTIONS.map((v) => (
                  <option key={v.id} value={v.id} className="bg-panel text-slate-100">
                    {v.label}
                  </option>
                ))}
              </select>
            </label>

            <label className="flex items-center gap-1.5 rounded-full border border-panelBorder bg-panel px-2.5 py-1 text-slate-300">
              <span className="text-slate-400">Speed</span>
              <select
                aria-label="Voice Speed"
                value={voiceRate}
                onChange={(e) => setVoiceRate(e.target.value)}
                className="bg-transparent font-medium text-slate-100 focus:outline-none"
              >
                {SPEED_OPTIONS.map((s) => (
                  <option key={s.value} value={s.value} className="bg-panel text-slate-100">
                    {s.label}
                  </option>
                ))}
              </select>
            </label>

            {configuredApiUrl && (
              <span className="ml-auto hidden text-[11px] text-slate-500 md:inline">
                Free Pipeline Ready
              </span>
            )}
          </div>

          <form
            onSubmit={handleSubmit}
            className="flex items-end gap-2 rounded-2xl border border-panelBorder bg-panel p-2 focus-within:border-sky-500/60"
          >
            <textarea
              rows={2}
              value={promptInput}
              onChange={(e) => setPromptInput(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.shiftKey) {
                  e.preventDefault();
                  handleSubmit();
                }
              }}
              placeholder="Enter a reel topic or custom story prompt (e.g., '3 psychology facts about sleep')..."
              className="max-h-36 flex-1 resize-none bg-transparent px-2 py-1.5 text-sm text-slate-100 placeholder-slate-500 focus:outline-none"
            />
            <button
              type="submit"
              disabled={submitting || promptInput.trim().length < 3}
              aria-label="Generate Reel"
              className="inline-flex h-9 items-center gap-1.5 rounded-xl bg-sky-500 px-3.5 text-xs font-semibold text-white transition hover:bg-sky-400 disabled:cursor-not-allowed disabled:opacity-45"
            >
              {submitting ? <Loader2 className="h-4 w-4 animate-spin" /> : <Send className="h-4 w-4" />}
              <span>Generate</span>
            </button>
          </form>
        </div>
      </footer>
    </div>
  );
}

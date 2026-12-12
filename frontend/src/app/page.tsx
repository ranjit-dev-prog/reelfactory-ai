"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import {
  AlertCircle,
  Check,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Copy,
  Download,
  Loader2,
  Plus,
  RefreshCw,
  Send,
  Sparkles,
  Volume2,
} from "lucide-react";
import {
  api,
  type ChatbotGeneratePayload,
  type ChatbotJobStatus,
  mediaUrl,
} from "@/lib/api";

type ToneOption = "Viral Hook" | "Storytelling" | "Educational" | "Dramatic";
type DurationOption = 15 | 30 | 60;

const DURATION_OPTIONS: DurationOption[] = [15, 30, 60];
const TONE_OPTIONS: ToneOption[] = ["Viral Hook", "Storytelling", "Educational", "Dramatic"];
const VOICE_OPTIONS = [
  { id: "en-US-AndrewNeural", label: "Male Deep" },
  { id: "en-US-AriaNeural", label: "Female Crisp" },
  { id: "en-GB-RyanNeural", label: "Narrator" },
];

const STARTER_PROMPTS: { title: string; tone: ToneOption; duration: DurationOption }[] = [
  { title: "3 dark psychology facts about human memory", tone: "Educational", duration: 30 },
  { title: "Why 99% of startups fail in year one", tone: "Viral Hook", duration: 30 },
  { title: "The mysterious deep ocean signal of 1997", tone: "Dramatic", duration: 30 },
  { title: "How ancient Roman concrete self-heals", tone: "Storytelling", duration: 15 },
];

const DEFAULT_STAGES: ChatbotJobStatus["stages"] = [
  { key: "script", label: "01 Story & Script", status: "pending" },
  { key: "audio", label: "02 Voiceover & Mix", status: "pending" },
  { key: "clips", label: "03 Visual Clips & Captions", status: "pending" },
  { key: "render", label: "04 9:16 Master Render", status: "pending" },
];

const STAGE_LABELS: Record<string, string> = {
  script: "01 Story & Script",
  audio: "02 Voiceover & Mix",
  clips: "03 Visual Clips & Captions",
  render: "04 9:16 Master Render",
};

interface ChatTurn {
  id: string;
  prompt: string;
  params: ChatbotGeneratePayload;
  voiceLabel: string;
  jobId?: string;
  job?: ChatbotJobStatus;
  error?: string | null;
  scriptExpanded: boolean;
}

export default function ReelFactoryChatbotPage() {
  // Keep conversation and form state strictly in React memory only (no localStorage/sessionStorage writes)
  const [promptInput, setPromptInput] = useState("");
  const [duration, setDuration] = useState<DurationOption>(30);
  const [tone, setTone] = useState<ToneOption>("Viral Hook");
  const [voiceId, setVoiceId] = useState<string>(VOICE_OPTIONS[0].id);
  const [turns, setTurns] = useState<ChatTurn[]>([]);
  const [submitting, setSubmitting] = useState(false);
  const [backendStatus, setBackendStatus] = useState<"checking" | "connected" | "waking">("checking");
  const [copiedTurnId, setCopiedTurnId] = useState<string | null>(null);

  const pollTimersRef = useRef<Record<string, number>>({});
  const scrollAnchorRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    let active = true;
    const ping = async () => {
      const ok = await api.wakeUpServer();
      if (active) setBackendStatus(ok ? "connected" : "waking");
    };
    void ping();
    const interval = window.setInterval(() => {
      void ping();
    }, 25000);
    return () => {
      active = false;
      window.clearInterval(interval);
    };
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
          setBackendStatus("connected");
          setTurns((prev) =>
            prev.map((t) =>
              t.id === turnId
                ? {
                    ...t,
                    job: snapshot,
                    error:
                      snapshot.status === "failed"
                        ? snapshot.error_message || "Generation failed."
                        : null,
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
    async (payload: ChatbotGeneratePayload, voiceLabel: string, existingTurnId?: string) => {
      const turnId =
        existingTurnId || `turn_${Date.now()}_${Math.random().toString(36).slice(2, 7)}`;
      const initialJob: ChatbotJobStatus = {
        job_id: "pending",
        status: "queued",
        progress: 0,
        current_step: "Queued for story & script generation...",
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
              ? { ...t, error: null, job: initialJob, jobId: undefined, params: payload, voiceLabel }
              : t
          );
        }
        return [
          ...prev,
          {
            id: turnId,
            prompt: payload.prompt,
            params: payload,
            voiceLabel,
            job: initialJob,
            error: null,
            scriptExpanded: true,
          },
        ];
      });

      setSubmitting(true);
      try {
        const created = await api.generateChatbotReel(payload);
        setBackendStatus("connected");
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
        await launchGeneration(turn.params, turn.voiceLabel, turn.id);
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
                      current_step: "Retrying from last completed stage...",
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

  const currentVoiceLabel =
    VOICE_OPTIONS.find((v) => v.id === voiceId)?.label || VOICE_OPTIONS[0].label;

  const handleSubmit = (e?: React.FormEvent) => {
    if (e) e.preventDefault();
    const cleaned = promptInput.trim();
    if (cleaned.length < 3 || submitting) return;
    setPromptInput("");
    void launchGeneration(
      {
        prompt: cleaned,
        topic: cleaned,
        tone,
        duration_seconds: duration,
        voice_name: voiceId,
        voice: voiceId,
        aspect_ratio: "9:16",
        include_watermark: false,
      },
      currentVoiceLabel
    );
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

  const handleCopyCaption = async (turnId: string, captionText?: string, hashtags?: string[]) => {
    const full = [captionText || "", (hashtags || []).join(" ")].filter(Boolean).join("\n\n");
    if (!full) return;
    try {
      await navigator.clipboard.writeText(full);
      setCopiedTurnId(turnId);
      window.setTimeout(() => {
        setCopiedTurnId((cur) => (cur === turnId ? null : cur));
      }, 2000);
    } catch {
      // ignore clipboard permission blocks
    }
  };

  return (
    <div className="flex min-h-screen flex-col bg-[#050505] text-white">
      {/* Minimal Glassy Monochrome Top Bar */}
      <header className="sticky top-0 z-30 border-b border-white/10 bg-[#050505]/75 backdrop-blur-2xl">
        <div className="mx-auto flex h-14 max-w-4xl items-center justify-between gap-3 px-4">
          <div className="flex items-center gap-3">
            <div className="flex h-8 w-8 items-center justify-center rounded-xl border border-white/15 bg-white/[0.06] text-white shadow-[0_8px_32px_rgba(0,0,0,0.8)]">
              <Sparkles className="h-4 w-4" />
            </div>
            <span className="font-mono text-xs font-semibold tracking-widest text-white sm:text-sm">
              REELFACTORY // STUDIO
            </span>
          </div>

          <div className="flex items-center gap-2.5">
            <span className="inline-flex items-center gap-1.5 rounded-full border border-white/10 bg-white/[0.04] px-2.5 py-1 text-[11px] font-medium text-zinc-300 backdrop-blur-xl">
              <span
                className={`h-2 w-2 rounded-full ${
                  backendStatus === "connected"
                    ? "bg-white"
                    : "animate-pulse bg-zinc-400"
                }`}
              />
              <span>{backendStatus === "connected" ? "Connected" : "Waking up..."}</span>
            </span>

            <button
              type="button"
              onClick={handleNewChat}
              className="inline-flex items-center gap-1.5 rounded-full border border-white/15 bg-white/[0.04] px-3 py-1.5 text-xs font-medium text-white transition hover:bg-white/[0.1]"
            >
              <Plus className="h-3.5 w-3.5" />
              <span>New Chat</span>
            </button>
          </div>
        </div>
      </header>

      {/* Main Conversational Thread */}
      <main className="mx-auto flex w-full max-w-4xl flex-1 flex-col px-4 pb-52 pt-6">
        {turns.length === 0 ? (
          <div className="my-auto flex flex-col items-center py-10 text-center">
            <div className="mb-5 flex h-14 w-14 items-center justify-center rounded-2xl border border-white/15 bg-white/[0.04] text-white shadow-[0_8px_32px_rgba(0,0,0,0.8)] backdrop-blur-2xl">
              <Sparkles className="h-6 w-6" />
            </div>
            <h1 className="text-2xl font-semibold tracking-tight text-white sm:text-4xl">
              Type a prompt. Export a 9:16 Reel.
            </h1>
            <p className="mt-3 max-w-xl text-sm leading-relaxed text-zinc-400">
              No sign-in required. Enter any topic below to automatically generate the script,
              voiceover mix, visual clips, captions, and final mastered MP4.
            </p>

            <div className="mt-8 grid w-full max-w-2xl grid-cols-1 gap-3 sm:grid-cols-2">
              {STARTER_PROMPTS.map((item) => (
                <button
                  key={item.title}
                  type="button"
                  onClick={() => {
                    setTone(item.tone);
                    setDuration(item.duration);
                    void launchGeneration(
                      {
                        prompt: item.title,
                        topic: item.title,
                        tone: item.tone,
                        duration_seconds: item.duration,
                        voice_name: voiceId,
                        voice: voiceId,
                        aspect_ratio: "9:16",
                        include_watermark: false,
                      },
                      currentVoiceLabel
                    );
                  }}
                  className="group flex flex-col items-start rounded-2xl border border-white/10 bg-white/[0.04] p-4 text-left shadow-[0_8px_32px_rgba(0,0,0,0.8)] backdrop-blur-2xl transition hover:border-white/25 hover:bg-white/[0.07]"
                >
                  <span className="text-sm font-medium text-white group-hover:text-white">
                    {item.title}
                  </span>
                  <span className="mt-1.5 text-[11px] text-zinc-400">
                    {item.tone} • {item.duration}s • 9:16 Vertical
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
                <div key={turn.id} className="space-y-4">
                  {/* User Prompt Bubble */}
                  <div className="flex justify-end">
                    <div className="max-w-[85%] rounded-2xl border border-white/15 bg-white/[0.07] px-4 py-3 text-sm text-white shadow-[0_8px_32px_rgba(0,0,0,0.8)] backdrop-blur-2xl">
                      <p className="whitespace-pre-wrap font-medium">{turn.prompt}</p>
                      <div className="mt-2 flex flex-wrap gap-1.5 text-[11px] text-zinc-300">
                        <span className="rounded-full border border-white/10 bg-black/50 px-2 py-0.5">
                          {turn.params.duration_seconds}s
                        </span>
                        <span className="rounded-full border border-white/10 bg-black/50 px-2 py-0.5">
                          {turn.params.tone}
                        </span>
                        <span className="rounded-full border border-white/10 bg-black/50 px-2 py-0.5">
                          {turn.voiceLabel}
                        </span>
                      </div>
                    </div>
                  </div>

                  {/* Frosted Glass Assistant Artifact Bubble */}
                  <div className="rounded-2xl border border-white/10 bg-white/[0.04] p-4 shadow-[0_8px_32px_rgba(0,0,0,0.8)] backdrop-blur-2xl sm:p-5">
                    <div className="flex flex-wrap items-center justify-between gap-2 border-b border-white/10 pb-3">
                      <div className="flex items-center gap-2">
                        <Sparkles className="h-4 w-4 text-white" />
                        <span className="font-mono text-xs font-semibold tracking-wider text-white">
                          REELFACTORY ASSISTANT
                        </span>
                        {job && (
                          <span className="rounded-full border border-white/15 bg-black/60 px-2.5 py-0.5 text-[11px] font-medium uppercase text-zinc-300">
                            {job.status} • {job.progress}%
                          </span>
                        )}
                      </div>
                      <span className="text-xs text-zinc-400">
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
                        const label = STAGE_LABELS[stage.key] || stage.label;
                        return (
                          <div
                            key={stage.key}
                            className={`flex items-center gap-2 rounded-xl border px-3 py-2.5 text-xs transition ${
                              isDone
                                ? "border-white/25 bg-white/[0.09] text-white"
                                : isRunning
                                ? "border-white/40 bg-white/[0.12] text-white"
                                : isFailed
                                ? "border-white/30 bg-white/[0.06] text-zinc-200"
                                : "border-white/10 bg-black/40 text-zinc-500"
                            }`}
                          >
                            {isDone ? (
                              <CheckCircle2 className="h-4 w-4 shrink-0 text-white" />
                            ) : isRunning ? (
                              <Loader2 className="h-4 w-4 shrink-0 animate-spin text-white" />
                            ) : isFailed ? (
                              <AlertCircle className="h-4 w-4 shrink-0 text-zinc-200" />
                            ) : (
                              <span className="flex h-4 w-4 shrink-0 items-center justify-center rounded-full border border-white/20 text-[10px] text-zinc-400">
                                {idx + 1}
                              </span>
                            )}
                            <span className="line-clamp-2 font-medium">{label}</span>
                          </div>
                        );
                      })}
                    </div>

                    {job && job.status !== "completed" && job.status !== "failed" && (
                      <div className="mt-3 h-1 w-full overflow-hidden rounded-full bg-white/10">
                        <div
                          className="h-full bg-white transition-all duration-300"
                          style={{ width: `${Math.max(4, job.progress)}%` }}
                        />
                      </div>
                    )}

                    {/* Expandable Story, Hook, Scenes & Copyable Caption/Hashtags */}
                    {job?.script && (
                      <div className="mt-4 rounded-xl border border-white/10 bg-black/40">
                        <button
                          type="button"
                          onClick={() => toggleScriptCollapse(turn.id)}
                          className="flex w-full items-center justify-between px-4 py-3 text-left text-xs font-semibold text-white hover:bg-white/[0.03]"
                        >
                          <span>Story, Hook &amp; Scene Breakdown</span>
                          {turn.scriptExpanded ? (
                            <ChevronUp className="h-4 w-4 text-zinc-400" />
                          ) : (
                            <ChevronDown className="h-4 w-4 text-zinc-400" />
                          )}
                        </button>
                        {turn.scriptExpanded && (
                          <div className="space-y-3 border-t border-white/10 px-4 py-3.5 text-xs text-zinc-300">
                            {(job.script.title || job.script.hook_3s || job.script.on_screen_text) && (
                              <div className="flex flex-wrap gap-2 text-[11px]">
                                {job.script.title && (
                                  <span className="rounded-lg border border-white/15 bg-white/[0.05] px-2.5 py-1 font-medium text-white">
                                    {job.script.title}
                                  </span>
                                )}
                                {job.script.on_screen_text && (
                                  <span className="rounded-lg border border-white/10 bg-black/60 px-2.5 py-1 text-zinc-300">
                                    Overlay: {job.script.on_screen_text}
                                  </span>
                                )}
                                {job.script.suggested_music_style && (
                                  <span className="rounded-lg border border-white/10 bg-black/60 px-2.5 py-1 text-zinc-400">
                                    Mood: {job.script.suggested_music_style}
                                  </span>
                                )}
                              </div>
                            )}

                            {job.script.hook_3s && (
                              <div className="rounded-lg border border-white/10 bg-white/[0.03] px-3 py-2 text-zinc-200">
                                <span className="font-mono text-[10px] uppercase tracking-wider text-zinc-400">
                                  Hook:{" "}
                                </span>
                                {job.script.hook_3s}
                              </div>
                            )}

                            {job.script.full_narration && (
                              <p className="rounded-lg border border-white/10 bg-black/50 p-3 leading-relaxed text-zinc-200">
                                {job.script.full_narration}
                              </p>
                            )}

                            {job.script.scenes && job.script.scenes.length > 0 && (
                              <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                                {job.script.scenes.map((sc) => (
                                  <div
                                    key={sc.scene_index}
                                    className="rounded-lg border border-white/10 bg-white/[0.03] p-2.5"
                                  >
                                    <div className="mb-1 flex items-center justify-between text-[11px] font-semibold text-white">
                                      <span>Scene {sc.scene_index + 1}</span>
                                      <span className="font-mono text-[10px] text-zinc-400">
                                        {sc.camera_movement || "zoom_in"}
                                      </span>
                                    </div>
                                    <p className="text-zinc-200">{sc.narration}</p>
                                    <p className="mt-1 text-[11px] text-zinc-400">
                                      Visual: {sc.visual_prompt}
                                    </p>
                                  </div>
                                ))}
                              </div>
                            )}

                            {(job.script.caption_text || (job.script.hashtags && job.script.hashtags.length > 0)) && (
                              <div className="rounded-lg border border-white/10 bg-white/[0.03] p-3">
                                <div className="mb-1.5 flex items-center justify-between gap-2">
                                  <span className="font-mono text-[10px] uppercase tracking-wider text-zinc-400">
                                    Caption &amp; Hashtags
                                  </span>
                                  <button
                                    type="button"
                                    onClick={() =>
                                      void handleCopyCaption(
                                        turn.id,
                                        job.script?.caption_text,
                                        job.script?.hashtags
                                      )
                                    }
                                    className="inline-flex items-center gap-1 rounded-md border border-white/15 bg-white/[0.05] px-2 py-1 text-[11px] font-medium text-white hover:bg-white/[0.1]"
                                  >
                                    {copiedTurnId === turn.id ? (
                                      <>
                                        <Check className="h-3 w-3" />
                                        <span>Copied</span>
                                      </>
                                    ) : (
                                      <>
                                        <Copy className="h-3 w-3" />
                                        <span>Copy</span>
                                      </>
                                    )}
                                  </button>
                                </div>
                                {job.script.caption_text && (
                                  <p className="text-zinc-200">{job.script.caption_text}</p>
                                )}
                                {job.script.hashtags && job.script.hashtags.length > 0 && (
                                  <p className="mt-1.5 font-mono text-[11px] text-zinc-400">
                                    {job.script.hashtags.join(" ")}
                                  </p>
                                )}
                              </div>
                            )}
                          </div>
                        )}
                      </div>
                    )}

                    {/* Inline Voiceover Audio Player */}
                    {audioSrc && (
                      <div className="mt-4 rounded-xl border border-white/10 bg-black/40 p-3">
                        <div className="mb-2 flex items-center gap-2 text-xs font-medium text-zinc-200">
                          <Volume2 className="h-4 w-4 text-white" />
                          <span>Voiceover Track ({job?.voice_name})</span>
                        </div>
                        <audio controls preload="metadata" src={audioSrc} className="w-full" />
                      </div>
                    )}

                    {/* Scene Visual Clips Strip */}
                    {job?.clips && job.clips.length > 0 && (
                      <div className="mt-4">
                        <p className="mb-2 text-xs font-medium text-zinc-400">
                          Visual Clips ({job.clips.length})
                        </p>
                        <div className="grid grid-cols-3 gap-2 sm:grid-cols-6">
                          {job.clips.map((clip) => {
                            const thumb = mediaUrl(clip.image_url);
                            return (
                              <div
                                key={clip.scene_index}
                                className="overflow-hidden rounded-xl border border-white/10 bg-black/50"
                              >
                                {thumb ? (
                                  <img
                                    src={thumb}
                                    alt={`Scene ${clip.scene_index + 1}`}
                                    className="aspect-[9/16] w-full object-cover"
                                  />
                                ) : (
                                  <div className="flex aspect-[9/16] items-center justify-center text-[11px] text-zinc-500">
                                    Scene {clip.scene_index + 1}
                                  </div>
                                )}
                                <div className="truncate px-1.5 py-1 text-[10px] text-zinc-400">
                                  #{clip.scene_index + 1} • {clip.duration_sec || 0}s
                                </div>
                              </div>
                            );
                          })}
                        </div>
                      </div>
                    )}

                    {/* Centered 9:16 Vertical Video Player, Download MP4 & Regenerate */}
                    {videoSrc && (
                      <div className="mt-5 flex flex-col items-center gap-4 rounded-2xl border border-white/15 bg-black/50 p-5 text-center">
                        <div className="w-full max-w-[260px] overflow-hidden rounded-2xl border border-white/15 bg-black shadow-[0_8px_32px_rgba(0,0,0,0.85)]">
                          <video
                            controls
                            playsInline
                            preload="metadata"
                            poster={posterSrc || undefined}
                            src={videoSrc}
                            className="aspect-[9/16] w-full object-contain"
                          />
                        </div>
                        <div className="space-y-1">
                          <h3 className="text-sm font-semibold text-white">
                            9:16 Master Reel Ready
                          </h3>
                          <p className="text-xs text-zinc-400">
                            1080×1920 H.264/AAC MP4 with word-level captions and ducked mix
                            {job?.duration_sec ? ` • ${job.duration_sec.toFixed(1)}s` : ""}
                          </p>
                        </div>
                        <div className="flex flex-wrap items-center justify-center gap-2.5">
                          <a
                            href={videoSrc}
                            download={`reelfactory_${job?.job_id || "reel"}.mp4`}
                            className="inline-flex items-center gap-1.5 rounded-xl bg-white px-5 py-2.5 text-xs font-semibold text-black transition hover:bg-neutral-200"
                          >
                            <Download className="h-4 w-4" />
                            Download MP4
                          </a>
                          <button
                            type="button"
                            onClick={() =>
                              void launchGeneration(turn.params, turn.voiceLabel)
                            }
                            className="inline-flex items-center gap-1.5 rounded-xl border border-white/15 bg-white/[0.05] px-4 py-2.5 text-xs font-medium text-white transition hover:bg-white/[0.1]"
                          >
                            <RefreshCw className="h-3.5 w-3.5" />
                            Regenerate
                          </button>
                        </div>
                      </div>
                    )}

                    {/* Graceful Error & Retry */}
                    {turn.error && (
                      <div className="mt-4 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-white/20 bg-white/[0.06] px-4 py-3 text-xs text-zinc-200">
                        <div className="flex items-center gap-2">
                          <AlertCircle className="h-4 w-4 shrink-0 text-white" />
                          <span>{turn.error}</span>
                        </div>
                        <button
                          type="button"
                          onClick={() => void retryFailedTurn(turn)}
                          className="inline-flex items-center gap-1.5 rounded-lg bg-white px-3 py-1.5 text-xs font-semibold text-black hover:bg-neutral-200"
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

      {/* Bottom Floating Glass Composer */}
      <footer className="fixed bottom-0 left-0 right-0 z-30 pb-4 pt-2">
        <div className="mx-auto max-w-4xl px-4">
          <div className="rounded-2xl border border-white/10 bg-[#0c0c0e]/85 p-3 shadow-[0_8px_32px_rgba(0,0,0,0.9)] backdrop-blur-2xl">
            <div className="mb-2.5 flex flex-wrap items-center gap-2 text-xs">
              {/* Duration Pill Group */}
              <div className="flex items-center gap-1 rounded-full border border-white/10 bg-white/[0.04] p-0.5">
                <span className="pl-2.5 pr-1 text-zinc-400">Duration</span>
                {DURATION_OPTIONS.map((sec) => (
                  <button
                    key={sec}
                    type="button"
                    onClick={() => setDuration(sec)}
                    className={`rounded-full px-2.5 py-0.5 font-medium transition ${
                      duration === sec
                        ? "bg-white text-black"
                        : "text-zinc-300 hover:text-white"
                    }`}
                  >
                    {sec}s
                  </button>
                ))}
              </div>

              {/* Tone Pill Selector */}
              <label className="flex items-center gap-1.5 rounded-full border border-white/10 bg-white/[0.04] px-3 py-1 text-zinc-300">
                <span className="text-zinc-400">Tone</span>
                <select
                  aria-label="Tone"
                  value={tone}
                  onChange={(e) => setTone(e.target.value as ToneOption)}
                  className="bg-transparent font-medium text-white focus:outline-none"
                >
                  {TONE_OPTIONS.map((t) => (
                    <option key={t} value={t} className="bg-[#0e0e10] text-white">
                      {t}
                    </option>
                  ))}
                </select>
              </label>

              {/* Voice Pill Selector */}
              <label className="flex items-center gap-1.5 rounded-full border border-white/10 bg-white/[0.04] px-3 py-1 text-zinc-300">
                <span className="text-zinc-400">Voice</span>
                <select
                  aria-label="Voice"
                  value={voiceId}
                  onChange={(e) => setVoiceId(e.target.value)}
                  className="bg-transparent font-medium text-white focus:outline-none"
                >
                  {VOICE_OPTIONS.map((v) => (
                    <option key={v.id} value={v.id} className="bg-[#0e0e10] text-white">
                      {v.label}
                    </option>
                  ))}
                </select>
              </label>
            </div>

            <form
              onSubmit={handleSubmit}
              className="flex items-end gap-2 rounded-xl border border-white/10 bg-black/50 p-2 focus-within:border-white/30"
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
                placeholder="Enter a topic or detailed prompt (e.g., '3 dark psychology facts about human memory')..."
                className="max-h-36 flex-1 resize-none bg-transparent px-2 py-1.5 text-sm text-white placeholder-zinc-500 focus:outline-none"
              />
              <button
                type="submit"
                disabled={submitting || promptInput.trim().length < 3}
                aria-label="Generate Reel"
                className="inline-flex h-10 items-center gap-1.5 rounded-xl bg-white px-4 text-xs font-semibold text-black transition hover:bg-neutral-200 disabled:cursor-not-allowed disabled:opacity-40"
              >
                {submitting ? (
                  <Loader2 className="h-4 w-4 animate-spin" />
                ) : (
                  <Send className="h-4 w-4" />
                )}
                <span>Generate</span>
              </button>
            </form>
          </div>
        </div>
      </footer>
    </div>
  );
}

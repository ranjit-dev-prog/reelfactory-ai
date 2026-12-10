"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import {
  AlertTriangle,
  ArrowDown,
  ArrowUp,
  CheckCircle2,
  Download,
  Film,
  Loader2,
  Play,
  Plus,
  Save,
  Scissors,
  Sparkles,
  Trash2,
} from "lucide-react";
import { AppShell } from "@/components/AppShell";
import {
  api,
  AudioOptions,
  EditorTimeline,
  MediaClip,
  mediaUrl,
  TimelineClipSegment,
} from "@/lib/api";
import { useSaaS } from "@/components/SaaSProvider";

export default function VideoEditorPage() {
  const { notify, confirm } = useSaaS();
  const [clips, setClips] = useState<MediaClip[]>([]);
  const [timelines, setTimelines] = useState<EditorTimeline[]>([]);
  const [audioOpts, setAudioOpts] = useState<AudioOptions | null>(null);
  const [active, setActive] = useState<EditorTimeline | null>(null);

  const [newTitle, setNewTitle] = useState("Product Showcase Edit");
  const [aiTopic, setAiTopic] = useState("");
  const [aiProvider, setAiProvider] = useState<"auto" | "ollama" | "gemini" | "rule_based">("auto");
  const [aiDuration, setAiDuration] = useState(20);

  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const loadAll = useCallback(async () => {
    setError(null);
    try {
      const [clipList, tlList, opts] = await Promise.all([
        api.listClips(),
        api.listTimelines(),
        api.getAudioOptions(),
      ]);
      setClips(clipList);
      setTimelines(tlList);
      setAudioOpts(opts);
      setActive((prev) => (prev ? tlList.find((t) => t.id === prev.id) || tlList[0] || null : tlList[0] || null));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to initialize Video Editor.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  // Poll active timeline render status while queued or rendering
  useEffect(() => {
    if (!active) return;
    if (active.status !== "queued" && active.status !== "rendering") return;
    const timer = setInterval(async () => {
      try {
        const updated = await api.getTimeline(active.id);
        setActive(updated);
        setTimelines((prev) => prev.map((t) => (t.id === updated.id ? updated : t)));
      } catch {
        // ignore transient poll hiccup
      }
    }, 1500);
    return () => clearInterval(timer);
  }, [active?.id, active?.status]);

  async function handleCreateTimeline(e: React.FormEvent) {
    e.preventDefault();
    if (!newTitle.trim()) return;
    setBusy("create");
    setError(null);
    try {
      const created = await api.createTimeline({
        title: newTitle.trim(),
        aspect_ratio: "9:16",
        export_preset: "high",
        color_preset: "none",
        watermark_enabled: false,
        clips: [],
      });
      setTimelines((prev) => [created, ...prev]);
      setActive(created);
      setNotice(`Created timeline "${created.title}". Add clips below or click AI Auto-Arrange.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create timeline.");
    } finally {
      setBusy(null);
    }
  }

  function addClipToTimeline(clip: MediaClip) {
    if (!active) return;
    const seg: TimelineClipSegment = {
      clip_id: clip.id,
      trim_start: 0,
      trim_end: Number(Math.min(clip.duration_sec, 6).toFixed(2)),
      speed: 1.0,
      transition: "fade",
      text_label: "",
    };
    setActive({ ...active, clips: [...active.clips, seg] });
  }

  function updateSegment(index: number, patch: Partial<TimelineClipSegment>) {
    if (!active) return;
    const next = active.clips.map((c, i) => (i === index ? { ...c, ...patch } : c));
    setActive({ ...active, clips: next });
  }

  function moveSegment(index: number, delta: number) {
    if (!active) return;
    const target = index + delta;
    if (target < 0 || target >= active.clips.length) return;
    const copy = [...active.clips];
    const [item] = copy.splice(index, 1);
    copy.splice(target, 0, item);
    setActive({ ...active, clips: copy });
  }

  function removeSegment(index: number) {
    if (!active) return;
    setActive({ ...active, clips: active.clips.filter((_, i) => i !== index) });
  }

  async function handleAutoArrange() {
    if (!active || clips.length === 0) return;
    setBusy("arrange");
    setError(null);
    setNotice(null);
    try {
      const res = await api.autoArrangeClips({
        topic_title: aiTopic.trim() || active.title,
        clip_ids: clips.map((c) => c.id),
        target_duration_sec: aiDuration,
        provider: aiProvider,
      });
      setActive({ ...active, clips: res.segments });
      setNotice(`Auto-arranged ${res.segments.length} clip segment(s) via ${res.engine_used}. Save & Export when ready.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Auto-arrange failed.");
    } finally {
      setBusy(null);
    }
  }

  async function handleSaveTimeline(): Promise<EditorTimeline | null> {
    if (!active) return null;
    setBusy("save");
    setError(null);
    try {
      const saved = await api.updateTimeline(active.id, {
        title: active.title,
        aspect_ratio: active.aspect_ratio,
        export_preset: active.export_preset,
        color_preset: active.color_preset,
        text_overlay_text: active.text_overlay_text,
        text_overlay_position: active.text_overlay_position,
        watermark_enabled: active.watermark_enabled,
        watermark_text: active.watermark_text,
        music_track: active.music_track,
        music_volume: active.music_volume,
        clips: active.clips,
      });
      setActive(saved);
      setTimelines((prev) => prev.map((t) => (t.id === saved.id ? saved : t)));
      setNotice("Timeline changes saved.");
      return saved;
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save timeline.");
      return null;
    } finally {
      setBusy(null);
    }
  }

  async function handleRenderExport() {
    if (!active) return;
    const saved = await handleSaveTimeline();
    if (!saved) return;
    setBusy("render");
    setError(null);
    setNotice(null);
    try {
      const queued = await api.renderTimeline(saved.id);
      setActive(queued);
      setTimelines((prev) => prev.map((t) => (t.id === queued.id ? queued : t)));
      setNotice(`Export queued (${queued.aspect_ratio}, ${queued.export_preset} preset).`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to start timeline export.");
    } finally {
      setBusy(null);
    }
  }

  async function handleDeleteTimeline(id: string) {
    const ok = await confirm({
      title: "Delete Timeline Edit?",
      description: "Delete this Video Editor timeline and its rendered MP4 output?",
      confirmLabel: "Delete Timeline",
      destructive: true,
    });
    if (!ok) return;
    setError(null);
    try {
      await api.deleteTimeline(id);
      const rest = timelines.filter((t) => t.id !== id);
      setTimelines(rest);
      if (active?.id === id) setActive(rest[0] || null);
      notify({ type: "info", title: "Timeline deleted" });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to delete timeline.");
    }
  }

  const clipById = new Map(clips.map((c) => [c.id, c]));
  const isRendering = active?.status === "queued" || active?.status === "rendering";

  return (
    <AppShell
      title="FFmpeg Video Editor"
      subtitle="Trim, speed-adjust, color-grade, overlay text, and merge multi-clip videos across 9:16, 16:9, or 1:1."
      actions={
        <Link
          href="/clips"
          className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-panel px-3.5 py-2 text-xs font-medium text-slate-200 hover:bg-slate-800"
        >
          <Plus className="h-3.5 w-3.5 text-sky-400" />
          Upload More Clips
        </Link>
      }
    >
      {error && (
        <div className="mb-4 flex items-center gap-2 rounded-lg border border-rose-500/30 bg-rose-500/10 px-4 py-3 text-sm text-rose-200">
          <AlertTriangle className="h-4 w-4 shrink-0 text-rose-400" />
          <span>{error}</span>
        </div>
      )}
      {notice && (
        <div className="mb-4 flex items-center gap-2 rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-4 py-3 text-sm text-emerald-200">
          <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-400" />
          <span>{notice}</span>
        </div>
      )}

      {/* Timeline Picker + New Timeline Form */}
      <section className="mb-6 rounded-xl border border-panelBorder bg-panel p-4">
        <div className="grid gap-4 lg:grid-cols-12">
          <div className="lg:col-span-5">
            <label className="mb-1 block text-xs font-medium text-slate-400">Active Timeline</label>
            <div className="flex gap-2">
              <select
                value={active?.id || ""}
                onChange={(e) => setActive(timelines.find((t) => t.id === e.target.value) || null)}
                className="flex-1 rounded-lg border border-slate-700 bg-obsidian px-3 py-2 text-sm text-white"
              >
                <option value="">-- Choose timeline --</option>
                {timelines.map((t) => (
                  <option key={t.id} value={t.id}>
                    {t.title} ({t.aspect_ratio} • {t.status})
                  </option>
                ))}
              </select>
              {active && (
                <button
                  type="button"
                  onClick={() => handleDeleteTimeline(active.id)}
                  className="rounded-lg border border-slate-700 px-2.5 text-slate-400 hover:text-rose-400"
                  title="Delete timeline"
                >
                  <Trash2 className="h-4 w-4" />
                </button>
              )}
            </div>
          </div>

          <form onSubmit={handleCreateTimeline} className="flex flex-wrap items-end gap-2 lg:col-span-7">
            <div className="flex-1 min-w-[200px]">
              <label className="mb-1 block text-xs font-medium text-slate-400">New Editor Project</label>
              <input
                type="text"
                value={newTitle}
                onChange={(e) => setNewTitle(e.target.value)}
                required
                minLength={2}
                className="w-full rounded-lg border border-slate-700 bg-obsidian px-3 py-2 text-sm text-white"
              />
            </div>
            <button
              type="submit"
              disabled={busy === "create"}
              className="inline-flex items-center gap-1.5 rounded-lg bg-sky-500 px-4 py-2 text-sm font-semibold text-slate-950 hover:bg-sky-400"
            >
              <Scissors className="h-4 w-4" />
              Create Timeline
            </button>
          </form>
        </div>
      </section>

      {loading ? (
        <div className="py-12 text-sm text-slate-400">Loading editor workspace...</div>
      ) : !active ? (
        <div className="rounded-xl border border-panelBorder bg-panel p-12 text-center text-sm text-slate-400">
          Create a timeline project above, upload clips in <Link href="/clips" className="text-sky-400 underline">Clip Library</Link>, and build multi-clip videos with FFmpeg.
        </div>
      ) : (
        <div className="grid gap-6 xl:grid-cols-12">
          <div className="space-y-6 xl:col-span-8">
            {/* Clip Source Drawer + AI Auto-Arrange */}
            <section className="rounded-xl border border-panelBorder bg-panel p-5 space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h2 className="text-sm font-semibold text-white">1. Clip Library &amp; AI Auto-Arrange</h2>
                  <p className="text-xs text-slate-400">Click any uploaded clip/image to append it or auto-arrange segments.</p>
                </div>
              </div>

              <div className="flex flex-wrap items-center gap-2 rounded-lg border border-slate-800 bg-obsidian p-3">
                <input
                  type="text"
                  value={aiTopic}
                  onChange={(e) => setAiTopic(e.target.value)}
                  placeholder="Topic/script focus for AI clip arrangement..."
                  className="min-w-[200px] flex-1 rounded-lg border border-slate-700 bg-panel px-3 py-1.5 text-xs text-white"
                />
                <select
                  value={aiDuration}
                  onChange={(e) => setAiDuration(Number(e.target.value))}
                  className="rounded-lg border border-slate-700 bg-panel px-2.5 py-1.5 text-xs text-white"
                >
                  <option value={15}>~15s</option>
                  <option value={20}>~20s</option>
                  <option value={30}>~30s</option>
                  <option value={45}>~45s</option>
                </select>
                <select
                  value={aiProvider}
                  onChange={(e) => setAiProvider(e.target.value as typeof aiProvider)}
                  className="rounded-lg border border-slate-700 bg-panel px-2.5 py-1.5 text-xs text-white"
                >
                  <option value="auto">Auto AI</option>
                  <option value="ollama">Ollama</option>
                  <option value="gemini">Gemini</option>
                  <option value="rule_based">Rule-Based Balanced</option>
                </select>
                <button
                  type="button"
                  onClick={handleAutoArrange}
                  disabled={busy === "arrange" || clips.length === 0}
                  className="inline-flex items-center gap-1.5 rounded-lg bg-sky-500/20 border border-sky-500/40 px-3 py-1.5 text-xs font-semibold text-sky-300 hover:bg-sky-500/30 disabled:opacity-50"
                >
                  {busy === "arrange" ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Sparkles className="h-3.5 w-3.5" />}
                  AI Auto-Arrange
                </button>
              </div>

              {clips.length === 0 ? (
                <div className="text-xs text-slate-500">No clips in Clip Library yet. <Link href="/clips" className="text-sky-400 underline">Upload clips here</Link>.</div>
              ) : (
                <div className="flex flex-wrap gap-2">
                  {clips.map((c) => (
                    <button
                      key={c.id}
                      type="button"
                      onClick={() => addClipToTimeline(c)}
                      className="inline-flex items-center gap-2 rounded-lg border border-slate-700 bg-obsidian px-3 py-1.5 text-xs text-slate-200 hover:border-sky-500/60"
                    >
                      <Plus className="h-3.5 w-3.5 text-sky-400" />
                      <span>{c.title}</span>
                      <span className="text-[10px] text-slate-500">({c.media_type} • {c.duration_sec.toFixed(1)}s)</span>
                    </button>
                  ))}
                </div>
              )}
            </section>

            {/* Timeline Track Editor */}
            <section className="rounded-xl border border-panelBorder bg-panel p-5 space-y-4">
              <div className="flex items-center justify-between">
                <h2 className="text-sm font-semibold text-white">2. Timeline Track ({active.clips.length} segment(s))</h2>
                <button
                  type="button"
                  onClick={handleSaveTimeline}
                  disabled={busy === "save"}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-obsidian px-3 py-1.5 text-xs text-slate-200 hover:bg-slate-800"
                >
                  <Save className="h-3.5 w-3.5" />
                  Save Timeline
                </button>
              </div>

              {active.clips.length === 0 ? (
                <div className="rounded-lg border border-dashed border-slate-800 p-8 text-center text-xs text-slate-500">
                  Timeline is empty. Click clips above to add them cleanly.
                </div>
              ) : (
                <div className="space-y-3">
                  {active.clips.map((seg, idx) => {
                    const meta = clipById.get(seg.clip_id);
                    const maxDur = meta?.duration_sec || 30;
                    return (
                      <div key={`${seg.clip_id}-${idx}`} className="rounded-lg border border-slate-800 bg-obsidian p-3.5 space-y-3">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="text-xs font-semibold text-white">
                            #{idx + 1} • {meta?.title || seg.clip_id}
                            <span className="ml-2 font-normal text-slate-400">
                              ({meta?.media_type || "clip"} • source {maxDur.toFixed(1)}s)
                            </span>
                          </div>
                          <div className="flex items-center gap-1">
                            <button type="button" onClick={() => moveSegment(idx, -1)} className="rounded border border-slate-800 p-1 text-slate-400 hover:text-white"><ArrowUp className="h-3.5 w-3.5" /></button>
                            <button type="button" onClick={() => moveSegment(idx, 1)} className="rounded border border-slate-800 p-1 text-slate-400 hover:text-white"><ArrowDown className="h-3.5 w-3.5" /></button>
                            <button type="button" onClick={() => removeSegment(idx)} className="rounded border border-slate-800 p-1 text-slate-400 hover:text-rose-400"><Trash2 className="h-3.5 w-3.5" /></button>
                          </div>
                        </div>

                        <div className="grid gap-3 sm:grid-cols-5 text-xs">
                          <div>
                            <label className="mb-1 block text-[11px] text-slate-400">Trim Start (s)</label>
                            <input
                              type="number"
                              min={0}
                              max={Math.max(0, maxDur - 0.5)}
                              step={0.1}
                              value={seg.trim_start}
                              onChange={(e) => updateSegment(idx, { trim_start: Number(e.target.value) })}
                              className="w-full rounded border border-slate-700 bg-panel px-2 py-1 text-white"
                            />
                          </div>
                          <div>
                            <label className="mb-1 block text-[11px] text-slate-400">Trim End (s)</label>
                            <input
                              type="number"
                              min={0.5}
                              max={maxDur}
                              step={0.1}
                              value={seg.trim_end ?? maxDur}
                              onChange={(e) => updateSegment(idx, { trim_end: Number(e.target.value) })}
                              className="w-full rounded border border-slate-700 bg-panel px-2 py-1 text-white"
                            />
                          </div>
                          <div>
                            <label className="mb-1 block text-[11px] text-slate-400">Speed</label>
                            <select
                              value={seg.speed}
                              onChange={(e) => updateSegment(idx, { speed: Number(e.target.value) })}
                              className="w-full rounded border border-slate-700 bg-panel px-2 py-1 text-white"
                            >
                              {[0.5, 0.75, 1.0, 1.25, 1.5, 2.0].map((spd) => (
                                <option key={spd} value={spd}>{spd}x</option>
                              ))}
                            </select>
                          </div>
                          <div>
                            <label className="mb-1 block text-[11px] text-slate-400">Transition</label>
                            <select
                              value={seg.transition}
                              onChange={(e) => updateSegment(idx, { transition: e.target.value as TimelineClipSegment["transition"] })}
                              className="w-full rounded border border-slate-700 bg-panel px-2 py-1 text-white"
                            >
                              {["fade", "wipeleft", "smoothleft", "fadeblack", "slideleft"].map((tr) => (
                                <option key={tr} value={tr}>{tr}</option>
                              ))}
                            </select>
                          </div>
                          <div>
                            <label className="mb-1 block text-[11px] text-slate-400">Lower-Third Label</label>
                            <input
                              type="text"
                              value={seg.text_label}
                              onChange={(e) => updateSegment(idx, { text_label: e.target.value })}
                              placeholder="Optional..."
                              className="w-full rounded border border-slate-700 bg-panel px-2 py-1 text-white"
                            />
                          </div>
                        </div>
                      </div>
                    );
                  })}
                </div>
              )}
            </section>

            {/* Export, Aspect Ratio, Color, Overlay & Audio Settings */}
            <section className="rounded-xl border border-panelBorder bg-panel p-5 space-y-4">
              <h2 className="text-sm font-semibold text-white">3. Color, Overlays, Audio &amp; FFmpeg Export</h2>
              <div className="grid gap-3 sm:grid-cols-3 text-xs">
                <div>
                  <label className="mb-1 block text-slate-400">Aspect Ratio</label>
                  <select
                    value={active.aspect_ratio}
                    onChange={(e) => setActive({ ...active, aspect_ratio: e.target.value as EditorTimeline["aspect_ratio"] })}
                    className="w-full rounded-lg border border-slate-700 bg-obsidian px-3 py-2 text-white"
                  >
                    <option value="9:16">9:16 Vertical (1080×1920 Reels)</option>
                    <option value="16:9">16:9 Widescreen (1920×1080)</option>
                    <option value="1:1">1:1 Square (1080×1080)</option>
                  </select>
                </div>
                <div>
                  <label className="mb-1 block text-slate-400">Color Correction</label>
                  <select
                    value={active.color_preset}
                    onChange={(e) => setActive({ ...active, color_preset: e.target.value as EditorTimeline["color_preset"] })}
                    className="w-full rounded-lg border border-slate-700 bg-obsidian px-3 py-2 text-white"
                  >
                    <option value="none">Original Colors</option>
                    <option value="cinematic_cool">Cinematic Cool Slate</option>
                    <option value="warm_contrast">Warm Documentary Contrast</option>
                    <option value="vibrant_pop">Vibrant Pop</option>
                    <option value="mono_noir">Monochrome Noir</option>
                  </select>
                </div>
                <div>
                  <label className="mb-1 block text-slate-400">Export Quality Preset</label>
                  <select
                    value={active.export_preset}
                    onChange={(e) => setActive({ ...active, export_preset: e.target.value as EditorTimeline["export_preset"] })}
                    className="w-full rounded-lg border border-slate-700 bg-obsidian px-3 py-2 text-white"
                  >
                    <option value="high">High Master (CRF 18)</option>
                    <option value="balanced">Balanced Fast (CRF 20)</option>
                    <option value="compact">Compact Web (CRF 24)</option>
                  </select>
                </div>
              </div>

              <div className="grid gap-3 sm:grid-cols-4 text-xs">
                <div className="sm:col-span-2">
                  <label className="mb-1 block text-slate-400">Animated Title Overlay</label>
                  <input
                    type="text"
                    value={active.text_overlay_text}
                    onChange={(e) => setActive({ ...active, text_overlay_text: e.target.value })}
                    placeholder="Optional animated fade-in banner..."
                    className="w-full rounded-lg border border-slate-700 bg-obsidian px-3 py-2 text-white"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-slate-400">Overlay Position</label>
                  <select
                    value={active.text_overlay_position}
                    onChange={(e) => setActive({ ...active, text_overlay_position: e.target.value as EditorTimeline["text_overlay_position"] })}
                    className="w-full rounded-lg border border-slate-700 bg-obsidian px-3 py-2 text-white"
                  >
                    <option value="top">Top Safe Zone</option>
                    <option value="center">Center</option>
                    <option value="bottom">Bottom</option>
                  </select>
                </div>
                <div>
                  <label className="mb-1 block text-slate-400">Background Music</label>
                  <select
                    value={active.music_track}
                    onChange={(e) => setActive({ ...active, music_track: e.target.value })}
                    className="w-full rounded-lg border border-slate-700 bg-obsidian px-3 py-2 text-white"
                  >
                    {(audioOpts?.music_tracks || []).map((t) => (
                      <option key={t.id} value={t.id}>{t.label}</option>
                    ))}
                  </select>
                </div>
              </div>

              <div className="rounded-lg border border-slate-800 bg-obsidian p-3">
                <div className="flex items-center justify-between text-xs">
                  <span className="text-slate-200">{active.current_step}</span>
                  <span className="font-mono text-sky-400">{active.progress}%</span>
                </div>
                <div className="mt-2 h-2 w-full overflow-hidden rounded-full bg-slate-800">
                  <div
                    className={`h-full transition-all ${
                      active.status === "failed"
                        ? "bg-rose-500"
                        : active.status === "completed"
                        ? "bg-emerald-500"
                        : "bg-sky-500"
                    }`}
                    style={{ width: `${active.progress}%` }}
                  />
                </div>
                {active.error_message && (
                  <p className="mt-2 text-xs text-rose-400">{active.error_message}</p>
                )}
              </div>

              <button
                type="button"
                onClick={handleRenderExport}
                disabled={busy === "render" || isRendering || active.clips.length === 0}
                className="inline-flex w-full items-center justify-center gap-2 rounded-lg bg-emerald-500 px-5 py-3 text-sm font-semibold text-slate-950 hover:bg-emerald-400 disabled:opacity-50"
              >
                {isRendering || busy === "render" ? <Loader2 className="h-4 w-4 animate-spin" /> : <Play className="h-4 w-4" />}
                {isRendering ? "Rendering Edited Video via FFmpeg..." : "Render & Export Edited MP4"}
              </button>
            </section>
          </div>

          <div className="xl:col-span-4">
            <div className="sticky top-20 rounded-xl border border-panelBorder bg-panel p-4">
              <div className="mb-3 flex items-center justify-between text-xs text-slate-400">
                <span className="font-medium text-slate-200">Edited Export Preview ({active.aspect_ratio})</span>
                {active.output_duration_sec && (
                  <span className="font-mono text-sky-400">{active.output_duration_sec.toFixed(1)}s</span>
                )}
              </div>
              <div className="aspect-video w-full overflow-hidden rounded-xl border border-slate-800 bg-black">
                {active.output_url ? (
                  <video
                    key={active.output_url}
                    src={mediaUrl(active.output_url) || undefined}
                    poster={mediaUrl(active.thumbnail_url) || undefined}
                    controls
                    className="h-full w-full object-contain"
                  />
                ) : (
                  <div className="flex h-full flex-col items-center justify-center gap-2 p-4 text-center text-xs text-slate-500">
                    <Film className="h-8 w-8 text-slate-600" />
                    <span>Render your timeline to preview and download the edited MP4.</span>
                  </div>
                )}
              </div>
              {active.output_url && (
                <a
                  href={api.timelineDownloadUrl(active.id)}
                  className="mt-4 inline-flex w-full items-center justify-center gap-2 rounded-lg bg-sky-500 px-4 py-2.5 text-sm font-semibold text-slate-950 hover:bg-sky-400"
                >
                  <Download className="h-4 w-4" />
                  Download Edited MP4
                </a>
              )}
            </div>
          </div>
        </div>
      )}
    </AppShell>
  );
}

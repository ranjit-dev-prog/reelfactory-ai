"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  Clapperboard,
  Download,
  Film,
  Loader2,
  Plus,
  Sparkles,
} from "lucide-react";
import { AppShell } from "@/components/AppShell";
import {
  api,
  EditorTimeline,
  MediaClip,
  Project,
  SystemStatus,
  TOPIC_CATEGORIES,
} from "@/lib/api";

export default function DashboardPage() {
  const router = useRouter();
  const [status, setStatus] = useState<SystemStatus | null>(null);
  const [projects, setProjects] = useState<Project[]>([]);
  const [clips, setClips] = useState<MediaClip[]>([]);
  const [timelines, setTimelines] = useState<EditorTimeline[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // Quick Milestone 1 Launcher
  const [topicTitle, setTopicTitle] = useState("");
  const [category, setCategory] = useState(TOPIC_CATEGORIES[0]);
  const [creating, setCreating] = useState(false);

  async function loadData() {
    try {
      setError(null);
      const [sys, projs, clipList, tlList] = await Promise.all([
        api.getSystemStatus(),
        api.listProjects(),
        api.listClips(),
        api.listTimelines(),
      ]);
      setStatus(sys);
      setProjects(projs);
      setClips(clipList);
      setTimelines(tlList);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to reach backend API.");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadData();
  }, []);

  async function handleQuickCreate(e: React.FormEvent) {
    e.preventDefault();
    if (!topicTitle.trim()) return;
    setCreating(true);
    setError(null);
    try {
      const created = await api.createProject({
        title: topicTitle.trim(),
        category,
      });
      router.push(`/studio?project=${created.id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create project.");
      setCreating(false);
    }
  }

  const completedCount = projects.filter((p) => p.status === "completed").length;
  const activeCount = projects.filter((p) => p.status === "rendering").length;

  return (
    <AppShell
      title="Production Dashboard"
      subtitle="Start a new vertical reel or monitor active production pipelines."
      actions={
        <Link
          href="/topics"
          className="inline-flex items-center gap-2 rounded-lg border border-slate-700 bg-panel px-3.5 py-2 text-xs font-medium text-slate-200 hover:bg-slate-800"
        >
          <Sparkles className="h-3.5 w-3.5 text-sky-400" />
          Discover Topics
        </Link>
      }
    >
      {error && (
        <div className="mb-6 flex items-center gap-2 rounded-lg border border-rose-500/30 bg-rose-500/10 px-4 py-3 text-sm text-rose-200">
          <AlertTriangle className="h-4 w-4 shrink-0 text-rose-400" />
          <span>{error}</span>
        </div>
      )}

      {/* Quick Milestone 1 Creator */}
      <section className="rounded-xl border border-sky-500/30 bg-panel p-6">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-base font-semibold text-white">
              Quick Create Vertical Reel (Milestone 1 Workflow)
            </h2>
            <p className="mt-1 text-xs text-slate-400">
              Enter any topic below to launch the automated Script → 6 Visuals → Voiceover →
              Subtitles → 1080×1920 MP4 studio.
            </p>
          </div>
          <span className="rounded-full border border-sky-500/30 bg-sky-500/10 px-2.5 py-1 text-[11px] font-medium text-sky-300">
            9:16 • H.264 • 30 FPS
          </span>
        </div>

        <form onSubmit={handleQuickCreate} className="mt-4 grid gap-3 md:grid-cols-12">
          <div className="md:col-span-6">
            <label className="mb-1 block text-xs font-medium text-slate-400">
              Video Topic
            </label>
            <input
              type="text"
              value={topicTitle}
              onChange={(e) => setTopicTitle(e.target.value)}
              placeholder="e.g., How the James Webb Telescope Sees Back in Time"
              required
              minLength={3}
              className="w-full rounded-lg border border-slate-700 bg-obsidian px-3.5 py-2.5 text-sm text-white placeholder-slate-500 focus:border-sky-500 focus:outline-none"
            />
          </div>
          <div className="md:col-span-3">
            <label className="mb-1 block text-xs font-medium text-slate-400">
              Category
            </label>
            <select
              value={category}
              onChange={(e) => setCategory(e.target.value)}
              className="w-full rounded-lg border border-slate-700 bg-obsidian px-3 py-2.5 text-sm text-white focus:border-sky-500 focus:outline-none"
            >
              {TOPIC_CATEGORIES.map((c) => (
                <option key={c} value={c}>
                  {c}
                </option>
              ))}
            </select>
          </div>
          <div className="flex items-end md:col-span-3">
            <button
              type="submit"
              disabled={creating}
              className="inline-flex w-full items-center justify-center gap-2 rounded-lg bg-sky-500 px-4 py-2.5 text-sm font-semibold text-slate-950 hover:bg-sky-400 disabled:opacity-60"
            >
              {creating ? (
                <Loader2 className="h-4 w-4 animate-spin" />
              ) : (
                <Plus className="h-4 w-4" />
              )}
              Open in Studio
            </button>
          </div>
        </form>
      </section>

      {/* Metrics + Engine Status */}
      <section className="mt-6 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <div className="rounded-xl border border-panelBorder bg-panel p-4">
          <div className="text-xs text-slate-400">AI Reels Projects</div>
          <div className="mt-1 text-2xl font-bold text-white">{projects.length}</div>
          <div className="mt-1 text-[11px] text-emerald-400">{completedCount} completed MP4(s)</div>
        </div>
        <div className="rounded-xl border border-panelBorder bg-panel p-4">
          <div className="text-xs text-slate-400">Clip Library &amp; Editor</div>
          <div className="mt-1 text-2xl font-bold text-sky-400">{clips.length} clips</div>
          <div className="mt-1 text-[11px] text-slate-400">{timelines.length} timeline edit(s)</div>
        </div>
        <div className="rounded-xl border border-panelBorder bg-panel p-4">
          <div className="text-xs text-slate-400">Active FFmpeg Renders</div>
          <div className="mt-1 text-2xl font-bold text-sky-400">
            {activeCount + timelines.filter((t) => t.status === "rendering" || t.status === "queued").length}
          </div>
        </div>
        <div className="rounded-xl border border-panelBorder bg-panel p-4">
          <div className="text-xs text-slate-400">Local Engine Readiness</div>
          <div className="mt-2 flex flex-wrap gap-1.5 text-[11px]">
            <span
              className={`rounded px-2 py-0.5 font-medium ${
                status?.ffmpeg_available
                  ? "bg-emerald-500/15 text-emerald-300"
                  : "bg-rose-500/15 text-rose-300"
              }`}
            >
              FFmpeg: {status?.ffmpeg_available ? "Ready" : "Missing"}
            </span>
            <span
              className={`rounded px-2 py-0.5 font-medium ${
                status?.gemini_configured || status?.ollama_reachable
                  ? "bg-sky-500/15 text-sky-300"
                  : "bg-amber-500/15 text-amber-300"
              }`}
            >
              AI:{" "}
              {status?.gemini_configured
                ? "Gemini"
                : status?.ollama_reachable
                ? "Ollama"
                : "Wikipedia/Manual"}
            </span>
          </div>
        </div>
      </section>

      {/* Recent Projects */}
      <section className="mt-8 rounded-xl border border-panelBorder bg-panel p-5">
        <div className="mb-4 flex items-center justify-between">
          <h2 className="text-base font-semibold text-white">Recent Reel Projects</h2>
          <Link
            href="/library"
            className="inline-flex items-center gap-1 text-xs font-medium text-sky-400 hover:text-sky-300"
          >
            View Video Library
            <ArrowRight className="h-3.5 w-3.5" />
          </Link>
        </div>

        {loading ? (
          <div className="flex items-center gap-2 py-8 text-sm text-slate-400">
            <Loader2 className="h-4 w-4 animate-spin" />
            Loading projects...
          </div>
        ) : projects.length === 0 ? (
          <div className="rounded-lg border border-dashed border-slate-800 p-8 text-center">
            <Film className="mx-auto h-8 w-8 text-slate-600" />
            <p className="mt-2 text-sm text-slate-300">No projects yet.</p>
            <p className="mt-1 text-xs text-slate-500">
              Enter a topic above or discover topics to create your first vertical MP4.
            </p>
          </div>
        ) : (
          <div className="divide-y divide-slate-800/80">
            {projects.slice(0, 8).map((p) => (
              <div
                key={p.id}
                className="flex flex-wrap items-center justify-between gap-4 py-3.5"
              >
                <div className="min-w-0 flex-1">
                  <div className="flex items-center gap-2">
                    <span className="truncate text-sm font-medium text-white">
                      {p.title}
                    </span>
                    <span className="rounded bg-slate-800 px-2 py-0.5 text-[11px] text-slate-300">
                      {p.category}
                    </span>
                  </div>
                  <div className="mt-1 flex flex-wrap items-center gap-3 text-xs text-slate-400">
                    <span className="inline-flex items-center gap-1">
                      {p.status === "completed" ? (
                        <CheckCircle2 className="h-3.5 w-3.5 text-emerald-400" />
                      ) : null}
                      Status: <span className="text-slate-200">{p.status}</span>
                    </span>
                    <span>Scenes: {p.scenes.length}</span>
                    {p.video_duration_sec ? (
                      <span>Duration: {p.video_duration_sec.toFixed(1)}s</span>
                    ) : null}
                  </div>
                </div>

                <div className="flex items-center gap-2">
                  <Link
                    href={`/studio?project=${p.id}`}
                    className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-obsidian px-3 py-1.5 text-xs font-medium text-slate-200 hover:bg-slate-800"
                  >
                    <Clapperboard className="h-3.5 w-3.5" />
                    Studio
                  </Link>
                  {p.video_url && (
                    <a
                      href={api.downloadUrl(p.id)}
                      className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-500/15 border border-emerald-500/30 px-3 py-1.5 text-xs font-medium text-emerald-300 hover:bg-emerald-500/25"
                    >
                      <Download className="h-3.5 w-3.5" />
                      MP4
                    </a>
                  )}
                </div>
              </div>
            ))}
          </div>
        )}
      </section>
    </AppShell>
  );
}

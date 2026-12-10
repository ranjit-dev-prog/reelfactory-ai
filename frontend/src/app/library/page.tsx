"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { AlertTriangle, Clapperboard, Download, Film, RefreshCw, Trash2 } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { api, EditorTimeline, mediaUrl, Project } from "@/lib/api";
import { useSaaS } from "@/components/SaaSProvider";

export default function LibraryPage() {
  const { notify, confirm } = useSaaS();
  const [projects, setProjects] = useState<Project[]>([]);
  const [timelines, setTimelines] = useState<EditorTimeline[]>([]);
  const [activePreview, setActivePreview] = useState<Project | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  async function load() {
    setLoading(true);
    setError(null);
    try {
      const [list, tlList] = await Promise.all([api.listProjects(), api.listTimelines()]);
      setProjects(list);
      setTimelines(tlList);
      const firstCompleted = list.find((p) => p.video_url) || list[0] || null;
      setActivePreview(firstCompleted);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load video library.");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    load();
  }, []);

  async function handleDelete(id: string) {
    const ok = await confirm({
      title: "Delete Video Project?",
      description: "Permanently delete this Reel project, generated scenes, voiceover, and rendered MP4?",
      confirmLabel: "Delete Project",
      destructive: true,
    });
    if (!ok) return;
    setError(null);
    try {
      await api.deleteProject(id);
      setProjects((prev) => prev.filter((p) => p.id !== id));
      if (activePreview?.id === id) setActivePreview(null);
      notify({ type: "info", title: "Project deleted" });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to delete project.");
    }
  }

  return (
    <AppShell
      title="Video Library"
      subtitle="Browse, preview, download, or regenerate your vertical 1080×1920 videos."
      actions={
        <Link
          href="/studio"
          className="inline-flex items-center gap-1.5 rounded-lg bg-sky-500 px-3.5 py-2 text-xs font-semibold text-slate-950 hover:bg-sky-400"
        >
          <Clapperboard className="h-3.5 w-3.5" />
          New Video
        </Link>
      }
    >
      {error && (
        <div className="mb-5 flex items-center gap-2 rounded-lg border border-rose-500/30 bg-rose-500/10 px-4 py-3 text-sm text-rose-200">
          <AlertTriangle className="h-4 w-4 shrink-0 text-rose-400" />
          <span>{error}</span>
        </div>
      )}
      {loading ? (
        <div className="py-12 text-sm text-slate-400">Loading library...</div>
      ) : projects.length === 0 ? (
        <div className="rounded-xl border border-panelBorder bg-panel p-12 text-center">
          <Film className="mx-auto h-9 w-9 text-slate-600" />
          <p className="mt-3 text-sm text-slate-300">Your video library is empty.</p>
          <Link
            href="/studio"
            className="mt-4 inline-flex rounded-lg bg-sky-500 px-4 py-2 text-xs font-semibold text-slate-950"
          >
            Create First Reel
          </Link>
        </div>
      ) : (
        <div className="grid gap-6 lg:grid-cols-12">
          <div className="grid gap-4 sm:grid-cols-2 lg:col-span-8">
            {projects.map((p) => {
              const thumb = mediaUrl(p.thumbnail_url);
              return (
                <div
                  key={p.id}
                  onClick={() => setActivePreview(p)}
                  className={`cursor-pointer rounded-xl border p-4 transition-colors ${
                    activePreview?.id === p.id
                      ? "border-sky-500/60 bg-panel"
                      : "border-panelBorder bg-panel hover:border-slate-700"
                  }`}
                >
                  <div className="flex gap-3">
                    <div className="h-28 w-16 shrink-0 overflow-hidden rounded-lg border border-slate-800 bg-obsidian">
                      {thumb ? (
                        <img
                          src={thumb}
                          alt={p.title}
                          className="h-full w-full object-cover"
                        />
                      ) : (
                        <div className="flex h-full items-center justify-center text-[10px] text-slate-600">
                          9:16
                        </div>
                      )}
                    </div>
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center justify-between gap-2">
                        <span className="rounded bg-slate-800 px-2 py-0.5 text-[10px] text-slate-300">
                          {p.category}
                        </span>
                        <span
                          className={`rounded px-2 py-0.5 text-[10px] font-medium ${
                            p.status === "completed"
                              ? "bg-emerald-500/15 text-emerald-300"
                              : p.status === "failed"
                              ? "bg-rose-500/15 text-rose-300"
                              : "bg-slate-800 text-slate-300"
                          }`}
                        >
                          {p.status}
                        </span>
                      </div>
                      <h3 className="mt-1.5 line-clamp-2 text-sm font-semibold text-white">
                        {p.title}
                      </h3>
                      <div className="mt-1 text-[11px] text-slate-400">
                        {new Date(p.created_at).toLocaleDateString()} •{" "}
                        {p.video_duration_sec ? `${p.video_duration_sec.toFixed(1)}s` : "Pending"}
                      </div>

                      <div className="mt-3 flex flex-wrap gap-2">
                        {p.video_url && (
                          <a
                            href={api.downloadUrl(p.id)}
                            onClick={(e) => e.stopPropagation()}
                            className="inline-flex items-center gap-1 rounded bg-sky-500 px-2.5 py-1 text-[11px] font-semibold text-slate-950 hover:bg-sky-400"
                          >
                            <Download className="h-3 w-3" />
                            Download
                          </a>
                        )}
                        <Link
                          href={`/studio?project=${p.id}`}
                          onClick={(e) => e.stopPropagation()}
                          className="inline-flex items-center gap-1 rounded border border-slate-700 px-2.5 py-1 text-[11px] text-slate-200 hover:bg-slate-800"
                        >
                          <RefreshCw className="h-3 w-3" />
                          Studio / Regenerate
                        </Link>
                        <button
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation();
                            handleDelete(p.id);
                          }}
                          className="rounded border border-slate-800 px-2 py-1 text-[11px] text-slate-500 hover:text-rose-400"
                          title="Delete project"
                        >
                          <Trash2 className="h-3 w-3" />
                        </button>
                      </div>
                    </div>
                  </div>
                </div>
              );
            })}
          </div>

          <div className="lg:col-span-4">
            {activePreview ? (
              <div className="sticky top-20 rounded-xl border border-panelBorder bg-panel p-4">
                <h3 className="text-sm font-semibold text-white">{activePreview.title}</h3>
                <p className="mt-1 text-xs text-slate-400">{activePreview.category}</p>
                <div className="mt-3 aspect-[9/16] w-full overflow-hidden rounded-xl border border-slate-800 bg-black">
                  {activePreview.video_url ? (
                    <video
                      key={activePreview.video_url}
                      src={mediaUrl(activePreview.video_url) || undefined}
                      poster={mediaUrl(activePreview.thumbnail_url) || undefined}
                      controls
                      className="h-full w-full object-contain"
                    />
                  ) : (
                    <div className="flex h-full items-center justify-center p-4 text-center text-xs text-slate-500">
                      Not yet rendered. Open in Studio to assemble the vertical MP4.
                    </div>
                  )}
                </div>
                {activePreview.video_url && (
                  <a
                    href={api.downloadUrl(activePreview.id)}
                    className="mt-3 inline-flex w-full items-center justify-center gap-2 rounded-lg bg-sky-500 px-4 py-2 text-xs font-semibold text-slate-950 hover:bg-sky-400"
                  >
                    <Download className="h-4 w-4" />
                    Download 1080×1920 MP4
                  </a>
                )}
              </div>
            ) : null}
          </div>
        </div>
      )}

      {timelines.length > 0 && (
        <section className="mt-8 rounded-xl border border-panelBorder bg-panel p-5">
          <div className="mb-4 flex items-center justify-between">
            <h2 className="text-sm font-semibold text-white">
              Video Editor Export History ({timelines.length})
            </h2>
            <Link href="/editor" className="text-xs text-sky-400 hover:underline">
              Open Video Editor
            </Link>
          </div>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {timelines.map((t) => (
              <div key={t.id} className="rounded-lg border border-slate-800 bg-obsidian p-4 flex flex-col justify-between gap-3">
                <div>
                  <div className="flex items-center justify-between text-[11px]">
                    <span className="rounded bg-slate-800 px-2 py-0.5 text-sky-300">{t.aspect_ratio}</span>
                    <span className="text-slate-400">{t.status}</span>
                  </div>
                  <h3 className="mt-2 text-sm font-semibold text-white">{t.title}</h3>
                  <div className="mt-1 text-[11px] text-slate-400">
                    {t.clips.length} clip(s) • {t.export_preset} preset
                    {t.output_duration_sec ? ` • ${t.output_duration_sec.toFixed(1)}s` : ""}
                  </div>
                </div>
                {t.output_url && (
                  <a
                    href={api.timelineDownloadUrl(t.id)}
                    className="inline-flex items-center justify-center gap-1.5 rounded bg-sky-500 px-3 py-1.5 text-xs font-semibold text-slate-950 hover:bg-sky-400"
                  >
                    <Download className="h-3.5 w-3.5" />
                    Download Edited MP4
                  </a>
                )}
              </div>
            ))}
          </div>
        </section>
      )}
    </AppShell>
  );
}

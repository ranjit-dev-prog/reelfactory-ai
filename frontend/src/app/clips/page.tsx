"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  Film,
  Image as ImageIcon,
  Loader2,
  Scissors,
  Trash2,
  Upload,
} from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { api, MediaClip, mediaUrl } from "@/lib/api";
import { useSaaS } from "@/components/SaaSProvider";

export default function ClipsPage() {
  const { notify, confirm } = useSaaS();
  const [clips, setClips] = useState<MediaClip[]>([]);
  const [loading, setLoading] = useState(true);
  const [uploading, setUploading] = useState(false);
  const [tagsInput, setTagsInput] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  async function loadClips() {
    setLoading(true);
    setError(null);
    try {
      const list = await api.listClips();
      setClips(list);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load clip library.");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadClips();
  }, []);

  async function handleUploadFiles(files: FileList | null) {
    if (!files || files.length === 0) return;
    setUploading(true);
    setError(null);
    setNotice(null);
    let uploadedCount = 0;
    try {
      for (const file of Array.from(files)) {
        const created = await api.uploadClip(file, file.name.replace(/\.[^.]+$/, ""), tagsInput.trim());
        setClips((prev) => [created, ...prev]);
        uploadedCount += 1;
      }
      setNotice(`Uploaded and analyzed ${uploadedCount} media asset(s).`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Clip upload failed.");
    } finally {
      setUploading(false);
    }
  }

  async function handleDelete(id: string) {
    const ok = await confirm({
      title: "Delete Media Clip?",
      description: "Remove this video or image clip from your cloud library?",
      confirmLabel: "Delete Clip",
      destructive: true,
    });
    if (!ok) return;
    setError(null);
    try {
      await api.deleteClip(id);
      setClips((prev) => prev.filter((c) => c.id !== id));
      notify({ type: "info", title: "Clip removed" });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to delete clip.");
    }
  }

  return (
    <AppShell
      title="Clip Library"
      subtitle="Upload multi-format video clips (MP4/MOV/WebM) and images for FFmpeg Video Editor timelines."
      actions={
        <Link
          href="/editor"
          className="inline-flex items-center gap-1.5 rounded-lg bg-sky-500 px-3.5 py-2 text-xs font-semibold text-slate-950 hover:bg-sky-400"
        >
          <Scissors className="h-3.5 w-3.5" />
          Open Video Editor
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

      <section className="mb-6 rounded-xl border border-sky-500/30 bg-panel p-5">
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div className="flex-1 min-w-[240px]">
            <h2 className="text-sm font-semibold text-white">Upload Video Clips or Images</h2>
            <p className="mt-1 text-xs text-slate-400">
              Each file is probed with FFmpeg/Pillow for real resolution, duration, FPS, and audio channels.
            </p>
            <input
              type="text"
              value={tagsInput}
              onChange={(e) => setTagsInput(e.target.value)}
              placeholder="Optional tags (e.g., broll, product, intro)"
              className="mt-3 w-full max-w-md rounded-lg border border-slate-700 bg-obsidian px-3 py-2 text-xs text-white placeholder-slate-500"
            />
          </div>
          <label className="inline-flex cursor-pointer items-center gap-2 rounded-lg bg-sky-500 px-4 py-2.5 text-sm font-semibold text-slate-950 hover:bg-sky-400">
            {uploading ? <Loader2 className="h-4 w-4 animate-spin" /> : <Upload className="h-4 w-4" />}
            {uploading ? "Analyzing Upload..." : "Select Clips / Images"}
            <input
              type="file"
              multiple
              accept="video/mp4,video/quicktime,video/webm,.mp4,.mov,.webm,.mkv,image/png,image/jpeg,image/webp"
              className="hidden"
              disabled={uploading}
              onChange={(e) => handleUploadFiles(e.target.files)}
            />
          </label>
        </div>
      </section>

      {loading ? (
        <div className="py-12 text-sm text-slate-400">Loading clip library...</div>
      ) : clips.length === 0 ? (
        <div className="rounded-xl border border-panelBorder bg-panel p-12 text-center text-sm text-slate-400">
          <Film className="mx-auto mb-3 h-9 w-9 text-slate-600" />
          No uploaded clips yet. Upload MP4/MOV/WebM clips or images above to start editing.
        </div>
      ) : (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
          {clips.map((clip) => (
            <div key={clip.id} className="rounded-xl border border-panelBorder bg-panel p-3.5 flex flex-col">
              <div className="relative aspect-video w-full overflow-hidden rounded-lg border border-slate-800 bg-black">
                {clip.media_type === "video" && clip.media_url ? (
                  <video
                    src={mediaUrl(clip.media_url) || undefined}
                    poster={mediaUrl(clip.thumbnail_url) || undefined}
                    controls
                    preload="metadata"
                    className="h-full w-full object-contain"
                  />
                ) : clip.thumbnail_url ? (
                  <img
                    src={mediaUrl(clip.thumbnail_url) || undefined}
                    alt={clip.title}
                    className="h-full w-full object-cover"
                  />
                ) : null}
              </div>
              <div className="mt-3 flex items-start justify-between gap-2">
                <div className="min-w-0">
                  <div className="flex items-center gap-1.5 text-xs font-semibold text-white truncate">
                    {clip.media_type === "video" ? (
                      <Film className="h-3.5 w-3.5 shrink-0 text-sky-400" />
                    ) : (
                      <ImageIcon className="h-3.5 w-3.5 shrink-0 text-emerald-400" />
                    )}
                    <span className="truncate">{clip.title}</span>
                  </div>
                  <div className="mt-1 flex flex-wrap gap-1.5 text-[11px] text-slate-400">
                    <span>{clip.width}×{clip.height}</span>
                    <span>•</span>
                    <span>{clip.duration_sec.toFixed(1)}s</span>
                    {clip.media_type === "video" && (
                      <>
                        <span>•</span>
                        <span>{clip.has_audio ? "Audio" : "Silent"}</span>
                      </>
                    )}
                  </div>
                </div>
                <button
                  type="button"
                  onClick={() => handleDelete(clip.id)}
                  className="rounded border border-slate-800 p-1.5 text-slate-500 hover:text-rose-400"
                  title="Delete clip"
                >
                  <Trash2 className="h-3.5 w-3.5" />
                </button>
              </div>
            </div>
          ))}
        </div>
      )}
    </AppShell>
  );
}

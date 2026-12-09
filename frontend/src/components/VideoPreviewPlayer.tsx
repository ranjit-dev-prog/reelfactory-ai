"use client";

import { Download, Film } from "lucide-react";
import { api, mediaUrl } from "@/lib/api";

export function VideoPreviewPlayer({
  projectId,
  videoUrl,
  thumbnailUrl,
  durationSec,
  title,
}: {
  projectId: string;
  videoUrl?: string | null;
  thumbnailUrl?: string | null;
  durationSec?: number | null;
  title: string;
}) {
  const src = mediaUrl(videoUrl);
  const poster = mediaUrl(thumbnailUrl) || undefined;

  return (
    <div className="flex flex-col items-center rounded-xl border border-panelBorder bg-panel p-4">
      <div className="mb-3 flex w-full items-center justify-between text-xs text-slate-400">
        <span className="font-medium text-slate-200">9:16 Vertical Preview (1080×1920)</span>
        {durationSec ? (
          <span className="font-mono text-sky-400">{durationSec.toFixed(1)}s • 30fps</span>
        ) : null}
      </div>

      <div className="relative aspect-[9/16] w-full max-w-[270px] overflow-hidden rounded-xl border border-slate-800 bg-black">
        {src ? (
          <video
            key={src}
            src={src}
            poster={poster}
            controls
            playsInline
            className="h-full w-full object-contain"
          />
        ) : (
          <div className="flex h-full flex-col items-center justify-center gap-2 p-4 text-center text-slate-500">
            <Film className="h-8 w-8 text-slate-600" />
            <div className="text-xs">
              Complete script, 6 images, and voiceover to render your MP4.
            </div>
          </div>
        )}
      </div>

      {src && (
        <a
          href={api.downloadUrl(projectId)}
          download={`${title.replace(/[^a-z0-9]+/gi, "_")}_1080x1920.mp4`}
          className="mt-4 inline-flex w-full max-w-[270px] items-center justify-center gap-2 rounded-lg bg-sky-500 px-4 py-2.5 text-sm font-semibold text-slate-950 hover:bg-sky-400"
        >
          <Download className="h-4 w-4" />
          Download Vertical MP4
        </a>
      )}
    </div>
  );
}

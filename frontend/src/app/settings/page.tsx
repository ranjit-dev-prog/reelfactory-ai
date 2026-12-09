"use client";

import { useEffect, useState } from "react";
import { CheckCircle2, Shield, Trash2, XCircle } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { api, SystemStatus } from "@/lib/api";

export default function SettingsPage() {
  const [status, setStatus] = useState<SystemStatus | null>(null);
  const [cleanupMsg, setCleanupMsg] = useState<string | null>(null);

  useEffect(() => {
    api.getSystemStatus().then(setStatus).catch(() => {});
  }, []);

  async function handleCleanup() {
    const res = await api.runCleanup();
    setCleanupMsg(`Removed ${res.removed_temp_items} expired temporary item(s).`);
  }

  return (
    <AppShell
      title="Account & Engine Settings"
      subtitle="Runtime diagnostics, environment variable status, and free-tier limitations."
    >
      {!status ? (
        <div className="py-12 text-sm text-slate-400">Checking backend diagnostics...</div>
      ) : (
        <div className="space-y-6 max-w-4xl">
          <section className="rounded-xl border border-panelBorder bg-panel p-5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-base font-semibold text-white">Local Runtime Health</h2>
              <button
                type="button"
                onClick={handleCleanup}
                className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-obsidian px-3 py-1.5 text-xs text-slate-200 hover:bg-slate-800"
              >
                <Trash2 className="h-3.5 w-3.5" />
                Clean Temp Files
              </button>
            </div>
            {cleanupMsg && (
              <div className="mt-2 text-xs text-emerald-300">{cleanupMsg}</div>
            )}

            <div className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-3 text-xs">
              {[
                {
                  name: "FFmpeg Video Engine",
                  ok: status.ffmpeg_available,
                  detail: status.ffmpeg_path || "Not found",
                },
                {
                  name: "Edge TTS (Free Neural)",
                  ok: status.edge_tts_installed,
                  detail: status.edge_tts_installed ? "Installed" : "Missing",
                },
                {
                  name: "Offline SAPI Fallback",
                  ok: status.offline_tts_available,
                  detail: status.offline_tts_available ? "Ready" : "Unavailable",
                },
                {
                  name: "faster-whisper (CPU int8)",
                  ok: status.faster_whisper_installed,
                  detail: `Model: ${status.whisper_model}`,
                },
                {
                  name: "Gemini API Key (Optional)",
                  ok: status.gemini_configured,
                  detail: status.gemini_configured
                    ? `Configured (${status.gemini_model})`
                    : "Not set in backend/.env",
                },
                {
                  name: "Local Ollama (Optional)",
                  ok: status.ollama_reachable,
                  detail: status.ollama_reachable
                    ? `Models: ${status.ollama_models.join(", ") || "Connected"}`
                    : "Not running on localhost:11434",
                },
              ].map((item) => (
                <div
                  key={item.name}
                  className="rounded-lg border border-slate-800 bg-obsidian p-3"
                >
                  <div className="flex items-center justify-between">
                    <span className="font-medium text-white">{item.name}</span>
                    {item.ok ? (
                      <CheckCircle2 className="h-4 w-4 text-emerald-400" />
                    ) : (
                      <XCircle className="h-4 w-4 text-slate-500" />
                    )}
                  </div>
                  <div className="mt-1 truncate text-[11px] text-slate-400">
                    {item.detail}
                  </div>
                </div>
              ))}
            </div>
          </section>

          <section className="rounded-xl border border-panelBorder bg-panel p-5">
            <h2 className="flex items-center gap-2 text-base font-semibold text-white">
              <Shield className="h-4 w-4 text-sky-400" />
              Free-Tier Limitations & Key Security
            </h2>
            <p className="mt-1 text-xs text-slate-400">
              API keys are stored only in server-side environment variables (`backend/.env`) and
              never exposed to the browser.
            </p>
            <div className="mt-4 space-y-3">
              {status.free_tier_limitations.map((item) => (
                <div
                  key={item.service}
                  className="rounded-lg border border-slate-800 bg-obsidian p-3.5 text-xs"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-semibold text-white">{item.service}</span>
                    <span className="rounded bg-slate-800 px-2 py-0.5 text-[11px] text-sky-300">
                      {item.status}
                    </span>
                  </div>
                  <p className="mt-1.5 text-slate-300">
                    <span className="text-slate-500">Free-tier limit: </span>
                    {item.free_tier_limit}
                  </p>
                  <p className="mt-1 text-slate-400">{item.notes}</p>
                </div>
              ))}
            </div>
          </section>
        </div>
      )}
    </AppShell>
  );
}
